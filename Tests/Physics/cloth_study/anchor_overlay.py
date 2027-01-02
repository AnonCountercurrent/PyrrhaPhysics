"""Create a local CUDA overlay for the point/triangle anchor experiment."""
import argparse
from pathlib import Path
import shutil

from isolated import isolated, modify


def include(s):
    return modify(s, "namespace uipc::backend::cuda\n{", '#include "study_anchor.cuh"\n\nnamespace uipc::backend::cuda\n{')


def engine(s):
    s = modify(s, "#include <utility>", '#include <utility>\n#include "study_anchor.cuh"')
    s = modify(s, "            record_friction_candidates();",
               "            study::start_step(int(m_current_frame), m_global_vertex_manager->prev_positions(), m_global_vertex_manager->rest_positions());\n"
               "            record_friction_candidates();")
    s = modify(s, "            m_frame_completed = true;",
                  "            study::accept_step(int(m_current_frame), m_global_vertex_manager->positions());\n"
                  "            m_frame_completed = true;")
    return s


def energy(s):
    s = include(s)
    s = modify(s, "        layout.pe_end,\n        pp_end);\n}",
               "        layout.pe_end,\n        pp_end);\n    study::freeze(info);\n}")
    s = modify(s, "        Float                                            eps_v,",
               "        const study::Frozen*                            anchors,\n"
               "        Float                                            eps_v,")
    s = modify(s, "        info.PP_energies,\n        info.eps_velocity,",
               "        info.PP_energies,\n        study::snapshot(),\n        info.eps_velocity,")
    s = modify(s, "            PT_Es(i)          = PT_friction_energy(L,", """            if(anchors && anchors[i].yield > 0.)
            {
                const auto& a = anchors[i];
                Float force;
                Vector2 beta, relative;
                Matrix<Float,3,2> basis;
                unpack_friction_lagged(L,force,beta,basis);
                if(a.moving)
                {
                    const study::Chart now(Ps(PT[1]),Ps(PT[2]),Ps(PT[3]));
                    const study::Chart old(prev_Ps(PT[1]),prev_Ps(PT[2]),prev_Ps(PT[3]));
                    relative = now.tangent_coords(study::offset(Ps(PT[0]),Ps(PT[1]),Ps(PT[2]),Ps(PT[3]),beta))
                             - old.tangent_coords(study::offset(prev_Ps(PT[0]),prev_Ps(PT[1]),prev_Ps(PT[2]),prev_Ps(PT[3]),beta));
                }
                else PT_friction_tan_rel_dx(relative,basis,beta,
                    prev_Ps(PT[0]),prev_Ps(PT[1]),prev_Ps(PT[2]),prev_Ps(PT[3]),
                    Ps(PT[0]),Ps(PT[1]),Ps(PT[2]),Ps(PT[3]));
                relative += Vector2{a.u,a.v};
                PT_Es(i) = study::potential(relative,mu*force,a.yield);
            }
            else PT_Es(i) = PT_friction_energy(L,""")
    return s + '\n#include "anchor_host.inl"\n'


def assembly(s):
    pos = s.index("namespace uipc::backend::cuda\n{")
    s = s[:pos]+'#include "study_anchor.cuh"\n'+s[pos:]
    s = modify(s, "        IndexT                                 h_offset)",
               "        IndexT                                 h_offset,\n"
               "        Float                                  elastic_length = 0.)")
    s = modify(s, "            friction_gradient(G2, mu, f, eps_vh, tan_rel_dx);",
               "            if(elastic_length > 0.) G2 = study::gradient(tan_rel_dx,mu*f,elastic_length);\n"
               "            else friction_gradient(G2, mu, f, eps_vh, tan_rel_dx);")
    s = modify(s, "                friction_hessian(H2x2, mu, f, eps_vh, tan_rel_dx);",
               "                if(elastic_length > 0.) H2x2 = study::tangent(tan_rel_dx,mu*f,elastic_length);\n"
               "                else friction_hessian(H2x2, mu, f, eps_vh, tan_rel_dx);")
    s = modify(s, "                                       Float                            eps_v,",
               "                                       const study::Frozen*              anchors,\n"
               "                                       Float                            eps_v,")
    pos = s.index("info.lagged,", s.index("auto      k          = do_assemble_kernel"))
    suffix = s[pos:]
    assert suffix.split(",")[1].strip() == "info.eps_velocity"
    s = s[:pos]+suffix.replace("info.lagged,", "info.lagged, study::snapshot(),", 1)
    s = modify(s, "            const Float w[4] = {Float(1), Float(-1) + beta[0] + beta[1], -beta[0], -beta[1]};",
               """            const Float radius = anchors ? anchors[i].yield : 0.;
            if(radius > 0. && anchors[i].moving)
            {
                const study::Chart now(T0,T1,T2);
                const study::Chart old(prev_T0,prev_T1,prev_T2);
                const Vector3 r = study::offset(P,T0,T1,T2,beta);
                const Vector3 previous = study::offset(prev_P,prev_T0,prev_T1,prev_T2,beta);
                Vector2 value = now.tangent_coords(r)-old.tangent_coords(previous)
                              + Vector2{anchors[i].u,anchors[i].v};
                const Vector2 g = study::gradient(value,mu*f,radius);
                Matrix<Float,3,2> J[4];
                now.jacobian(J,r,beta);
                for(int j=0; j<4; ++j) PT_Gs(i*4+j).write(PT[j], J[j]*g);
                if constexpr(!GradientOnly)
                {
                    // Gauss-Newton tangent of the moving chart, positive semidefinite.
                    const Matrix2x2 H = study::tangent(value,mu*f,radius);
                    int slot = i*SimplexFrictionalContact::PTHalfHessianSize;
                    for(int j=0; j<4; ++j)
                        for(int k=j; k<4; ++k)
                        {
                            const int a = PT[j] <= PT[k] ? j : k;
                            const int b = PT[j] <= PT[k] ? k : j;
                            const Matrix3x3 block = J[a]*H*J[b].transpose();
                            PT_Hs(slot++).write(PT[a],PT[b],block);
                        }
                }
                return;
            }
            if(radius > 0.) tan_rel_dx += Vector2{anchors[i].u,anchors[i].v};
            const Float w[4] = {Float(1), Float(-1) + beta[0] + beta[1], -beta[0], -beta[1]};""")
    s = modify(s, "PT_Hs, i * SimplexFrictionalContact::PTHalfHessianSize);",
               "PT_Hs, i * SimplexFrictionalContact::PTHalfHessianSize, radius);")
    s = modify(s, "    SizeT lagged_candidates_version = ~0ull;",
               "    int   anchor_step = -1;\n    SizeT lagged_candidates_version = ~0ull;")
    s = modify(s, "        if(candidates_version == lagged_candidates_version && tabular_version == lagged_tabular_version)\n"
               "            return false;",
               """        const int epoch = study::active() ? study::epoch() : -1;
        if(candidates_version == lagged_candidates_version && tabular_version == lagged_tabular_version
           && epoch == anchor_step)
            return false;
        anchor_step = epoch;""")
    return s


def build(sdk, target):
    isolated(sdk, target, {"advance_ipc.cu": engine, "ipc_simplex_frictional_contact.cu": assembly,
                           "ipc_simplex_frictional_contact_energy.cu": energy})
    for name in ("study_anchor.cuh", "anchor_host.inl"):
        shutil.copyfile(Path(__file__).with_name(name), target/name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    build(args.sdk, args.target)

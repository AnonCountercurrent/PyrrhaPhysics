"""Instrument only the existing CUDA line search and predictor.

Use --anchors to also include the independent history experiment. With the
unmodified policy, the mark is determined before the proposed update.
"""
import argparse
from pathlib import Path
import shutil

from isolated import isolated, modify


def instrument(s):
    def add(point, extra):
        nonlocal s
        s = modify(s, point, point+"\n"+extra)

    add("#include <utility>", '#include "prediction_log.h"')
    add("            bool prediction_bvh_ready = false;",
        "            study::Predictions log_predictions(static_cast<int>(m_current_frame));")
    add("                compute_animation_substep_ratio(0);", "                log_predictions.begin(0, substep_ratio());")
    s = modify(s, "                        return false;\n                }\n\n                Float step = feasible_step(1.0);",
               '                        return log_predictions.cancelled("motion");\n                }\n\n'
               '                Float step = feasible_step(1.0);\n                log_predictions.cap(step);')
    s = modify(s, "                    return false;\n                detect_trajectory_candidates(step,",
               '                    return log_predictions.cancelled("feasible");\n                detect_trajectory_candidates(step,')
    add("                step = filter_toi(step);", "                log_predictions.sweep(step);")
    s = modify(s, """                if(!(step > 0.0 && step <= 1.0))
                    return false;

                const Float initial""", """                log_predictions.bound(step);
                if(!(step > 0.0 && step <= 1.0))
                    return log_predictions.cancelled("bounded");

                const Float initial""")
    s = modify(s, "                if(!std::isfinite(initial))\n                    return false;",
               '                if(!std::isfinite(initial))\n                    return log_predictions.cancelled("baseline");')
    add("                const bool accepted = std::isfinite(trial_energy) && trial_energy < initial;",
        "                const Float raw_energy = trial_energy;")
    s = modify(s, "                return accepted;", """                log_predictions.complete(initial,raw_energy,trial_energy,step,accepted);
                return accepted;""")
    add("                    alpha = feasible_step(alpha, overlap);",
        "                    log_predictions.begin(int(newton_iter)+1,substep_ratio());\n"
        "                    log_predictions.cap(alpha);")
    add("                    alpha = filter_toi(alpha, overlap);", "                    log_predictions.sweep(alpha);")
    add("                    stepped = stepped && alpha == trial_alpha;", "                    log_predictions.bound(alpha);")
    add("                        last_E        = E;", "                        log_predictions.trial(int(line_search_iter)+1,alpha,E);")
    s = modify(s, "                                    if(refined_E <= E)",
               '                                    log_predictions.trial(int(line_search_iter)+2,refined_alpha,refined_E,"cubic");\n'
               "                                    if(refined_E <= E)")
    add("                    bool terminated = converged && (newton_iter + 1 >= newton_min_iter);",
        "                    log_predictions.regular(start_E,last_E,alpha,terminated,line_search_iter == max_trials);")
    s = modify(s, "                            if(weight > 0.0 && !try_prediction())",
               "                            log_predictions.proposal(weight);\n"
               "                            if(weight > 0.0 && !try_prediction())")
    s = modify(s, """                            predictor->extrapolate(fem.m_impl.dxs.view(),
                                                   fem.m_impl.x_temps.cview(), fem, weight);
                            log_predictions.proposal(weight);
                            if(weight > 0.0 && !try_prediction())
                                extrapolation.restart(newton_iter);""", """                            if(log_predictions.skip(weight))
                                extrapolation.restart(newton_iter);
                            else
                            {
                                const Float proposed = weight*log_predictions.factor();
                                predictor->extrapolate(fem.m_impl.dxs.view(),
                                                       fem.m_impl.x_temps.cview(), fem, proposed);
                                log_predictions.proposal(proposed);
                                if(proposed > 0.0 && !try_prediction())
                                    extrapolation.restart(newton_iter);
                            }""")
    return s


def translations(source):
    marker = "#include <uipc/geometry/attribute_slot.h>"
    source = modify(source, marker, marker+'\n#include "translation_log.h"')
    marker = "        info.converged(converged);"
    return modify(source, marker, marker+"""
        static study::TranslationLog log;
        // Read the engine step directly. The pinned checker dispatch
        // constructs a fresh PreNewtonInfo with a default frame.
        log.report(engine().frame(), newton_iter, res, abs_tol, dt_attr->view()[0], converged, *vertex_manager.view());""")


def build(sdk, target, anchors, history=False, residuals=False):
    overrides = {"advance_ipc.cu": instrument}
    headers = ["prediction_log.h"]
    if residuals:
        overrides["max_translation_checker.cu"] = translations
        headers.append("translation_log.h")
    if anchors:
        from anchor_overlay import assembly, energy, engine
        overrides.update({"advance_ipc.cu": lambda s: instrument(engine(s)),
                          "ipc_simplex_frictional_contact.cu": assembly,
                          "ipc_simplex_frictional_contact_energy.cu": energy})
        headers.extend(["study_anchor.cuh", "anchor_host.inl"])
    isolated(sdk, target, overrides)
    if history:
        from velocity_checkpoint import with_history
        name = "pyrrha_velocity_prediction.cuh"
        source = (sdk/"pyrrha-cuda/engine"/name).read_text("utf8")
        (target/name).write_text(with_history(source), "utf8")
    for name in headers:
        shutil.copyfile(Path(__file__).with_name(name), target/name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sdk", type=Path)
    parser.add_argument("target", type=Path)
    parser.add_argument("--anchors", action="store_true")
    parser.add_argument("--history", action="store_true", help="Save the acceleration predictor state")
    parser.add_argument("--residuals", action="store_true", help="Log Newton directions in pure trace mode")
    args = parser.parse_args()
    build(args.sdk, args.target, args.anchors, args.history, args.residuals)

#include "contact_loads.h"
#ifdef PYRRHA_CLOTH_STUDY
#include "contact_observer.h"
#endif

#include <uipc/core/contact_system_feature.h>
#include <uipc/geometry.h>
#include <Eigen/Geometry>

#include <array>
#include <iomanip>
#include <stdexcept>

namespace pyrrha::physics
{
namespace
{
using Point = Prestress::Point;

struct Wrench
{
    Point force = Point::Zero();
    Point torque = Point::Zero();
    std::array<std::size_t,4> pairs{};
};

const std::array<const char*,4> primitives = {"PT","EE","PE","PP"};
const std::array<int,4> vertices = {4,4,3,2};

void write(std::ostream& out, const Point& x)
{
    out << ',' << x.x() << ',' << x.y() << ',' << x.z();
}
}

ContactLoads::ContactLoads(const fs::path& directory, std::vector<VertexRange> blocks,
                           double dt, int lastStep)
    : summary(directory/"contact-loads.csv"), detail(directory/"contact-vertices.csv"),
      ranges(std::move(blocks)), scale(-1.0/(dt*dt)), last(lastStep)
{
    summary.exceptions(std::ios::badbit | std::ios::failbit);
    detail.exceptions(std::ios::badbit | std::ios::failbit);
    summary << "step,collider,kind,PT,EE,PE,PP,fx_N,fy_N,fz_N,tx_Nm,ty_Nm,tz_Nm\n"
            << std::setprecision(12);
    detail << "step,kind,vertex,fx_N,fy_N,fz_N\n" << std::setprecision(12);
}

void ContactLoads::sample(uipc::core::World& world, int step,
#ifdef PYRRHA_CLOTH_STUDY
                          std::span<const Point> x, const Point& center, ContactObserver* observer)
#else
                          std::span<const Point> x, const Point& center)
#endif
{
    using namespace uipc;
    const auto feature = world.features().find<core::ContactSystemFeature>();
    if(!feature) throw std::runtime_error("Missing IPC contact diagnostics");
    auto owner = [&](int index) -> std::size_t {
        for(std::size_t b=0; b < ranges.size(); ++b)
            if(index >= ranges[b].start && index-ranges[b].start < ranges[b].count)
                return b;
        throw std::runtime_error("Unexpected global contact vertex");
    };
    for(auto kind : {"+N","+F"})
    {
        // The IPC exporter exposes the last assembly of the incremental
        // potential, before the final Newton update. It need not coincide
        // with the momentum difference measured from retrieved positions.
        // Convert each global-coordinate gradient to force using -1/dt^2.
        // Include both sides of garment self contact only in its own row.
        std::vector<Wrench> result(ranges.size());
        Prestress::Vector forces;
        if(step == 1 || step == last) forces.assign(x.size(), Point::Zero());
        for(std::size_t k=0; k<primitives.size(); ++k)
        {
            geometry::Geometry rows;
            feature->contact_gradient(std::string(primitives[k])+kind, rows);
            if(!rows.instances().size()) continue;
            auto indices = rows.instances().find<IndexT>("i");
            auto values = rows.instances().find<Vector3>("grad");
            auto n = vertices[k];
            if(!indices || !values || rows.instances().size()%n)
                throw std::runtime_error("Unexpected IPC contact gradient layout");
            auto id = indices->view();
            auto gradient = values->view();
            for(std::size_t i=0; i<id.size(); i+=n)
            {
                std::size_t body = 0;
                bool cloth = false, active = false;
                for(int j=0; j<n; ++j)
                {
                    auto b = owner(id[i+j]);
                    cloth |= b == 0;
                    active |= gradient[i+j].squaredNorm() != 0;
                    if(b) body = b;
                }
#ifdef PYRRHA_CLOTH_STUDY
                if(observer && cloth && body)
                {
                    Point force = Point::Zero(), reaction = Point::Zero();
                    std::array<int,4> ids{-1,-1,-1,-1};
                    for(int j=0; j<n; ++j)
                    {
                        const auto b = owner(id[i+j]);
                        int local = id[i+j] - ranges[b].start;
                        for(std::size_t s=0; s<b; ++s) local += ranges[s].count;
                        ids[j] = local;
                        if(!b) force += scale*gradient[i+j];
                        else reaction += scale*gradient[i+j];
                    }
                    if(!force.allFinite() || !reaction.allFinite())
                        throw std::runtime_error("Non-finite contact observation");
                    observer->assembled(step, kind[1], static_cast<int>(k), ids, force, reaction);
                }
#endif
                if(!cloth || !active) continue;
                auto& row = result[body];
                ++row.pairs[k];
                for(int j=0; j<n; ++j)
                {
                    if(owner(id[i+j]) != 0) continue;
                    auto v = id[i+j]-ranges[0].start;
                    const Point f = scale*gradient[i+j];
                    if(!f.allFinite())
                        throw std::runtime_error("Invalid IPC gradient");
                    row.force += f;
                    row.torque += (x[v]-center).cross(f);
                    if(!forces.empty() && body) forces[v] += f;
                }
            }
        }
        for(std::size_t b=0; b<result.size(); ++b)
        {
            const auto& row = result[b];
            summary << step << ',' << static_cast<int>(b)-1 << ',' << kind[1];
            for(auto count : row.pairs) summary << ',' << count;
            write(summary,row.force);
            write(summary,row.torque);
            summary << '\n';
        }
        for(std::size_t i=0; i<forces.size(); ++i)
            if(forces[i].squaredNorm() > 0)
            {
                detail << step << ',' << kind[1] << ',' << i;
                write(detail,forces[i]);
                detail << '\n';
            }
    }
    summary.flush();
}
}

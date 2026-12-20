#include <pyrrha/wrap_check.h>
#include "surface_tree.h"

#include <tuple>

namespace pyrrha
{
namespace
{
using namespace geometry;

V unit(const V& v)
{
    return (1/std::sqrt(squared(v))) * v;
}

// Select a local separating plane. Always allow the obstacle face normal.
// At corners use a target plane or a cross product of two edges if that
// requires a smaller displacement. Reject nearly tangential escape axes.
struct Plane
{
    V axis, outward;
    double separation = -std::numeric_limits<double>::infinity();
    double height = 0;

    Plane(const Face& a, const Face& b) : outward(unit(b.normal))
    {
        auto consider = [&](V direction) {
            if(squared(direction) == 0) return;
            direction = unit(direction);
            if(dot(direction,outward) < 0) direction = -1.0*direction;
            if(dot(direction,outward) < 0.35) return;
            auto lower = dot(direction,a.p[0]);
            auto upper = dot(direction,b.p[0]);
            for(int i = 1; i < 3; ++i)
            {
                lower = std::min(lower, dot(direction,a.p[i]));
                upper = std::max(upper, dot(direction,b.p[i]));
            }
            if(lower-upper > separation)
            {
                separation = lower-upper;
                height = upper;
                axis = direction;
            }
        };
        consider(b.normal);
        consider(a.normal);
        for(int i = 0; i < 3; ++i)
        {
            auto u = a.p[(i+1)%3] - a.p[i];
            for(int j = 0; j < 3; ++j)
                consider(cross(u, b.p[(j+1)%3] - b.p[j]));
        }
    }
};

struct Push
{
    double depth = 0;
    V direction{};
    std::size_t object = 0, first = 0, second = 0;

    void include(double d, const V& axis, std::size_t body, std::size_t a, std::size_t b)
    {
        if(d > depth || (d == depth && std::tie(body,a,b) < std::tie(object,first,second)))
            *this = {d,axis,body,a,b};
    }
};

std::vector<Push> corrections(SurfaceView mesh, const std::vector<SurfaceTree>& trees,
                              const std::vector<WrapObstacle>& bodies,
                              const std::vector<Clearance>& distances)
{
    std::vector<Push> steps(mesh.positions.size()/3);
    for(std::size_t i = 0; i < trees.size(); ++i)
    {
        const double gap = bodies[i].gap;
        if(distances[i].distance >= gap) continue;
        auto bound = gap*gap;
        for(std::size_t f = 0; f < mesh.triangles.size()/3; ++f)
        {
            Face a(mesh,f);
            trees[i].visitClosest(Box(a),bound,[&](std::size_t j, const Face& b, double&) {
                if(distance2(a,b) >= bound) return;
                Plane plane(a,b);
                for(int k = 0; k < 3; ++k)
                {
                    // Leave a small guard for float rounding in the host.
                    auto d = plane.height+gap+1e-6-dot(plane.axis,a.p[k]);
                    if(d > 0) steps[mesh.triangles[3*f+k]].include(d,plane.axis,i,f,j);
                }
            });
        }
    }
    return steps;
}

std::optional<std::size_t> damaged(SurfaceView original, const Positions& candidate)
{
    for(std::size_t i = 0; i < original.triangles.size()/3; ++i)
    {
        Face before(original,i);
        auto a = point(candidate,original.triangles[3*i]);
        auto b = point(candidate,original.triangles[3*i+1]);
        auto c = point(candidate,original.triangles[3*i+2]);
        auto n = cross(b-a,c-a);
        auto maxEdge2 = std::max({squared(b-a),squared(c-a),squared(c-b)});
        if(dot(before.normal,n) <= 0 || squared(n) < 0.04*before.norm2 ||
           squared(n) <= maxEdge2*std::max(1e-14,maxEdge2*1e-12)) return i;
    }
    return {};
}
}

std::optional<std::size_t> damagedWrapFace(SurfaceView original, const Positions& candidate)
{
    if(original.positions.size()!=candidate.size()) throw std::invalid_argument("Changed target point count");
    return damaged(original,candidate);
}

WrapCheck checkWrap(SurfaceView target, const std::vector<WrapObstacle>& obstacles,
                    const WrapRepair& options)
{
    if(!std::isfinite(options.limit) || options.limit < 0 || options.passes == 0 || options.passes > 128)
        throw std::invalid_argument("Invalid wrap repair limits");
    validateSurface(target.positions,target.triangles);
    std::vector<bool> fixed(target.positions.size()/3);
    for(auto index : options.locked)
    {
        if(index >= fixed.size() || fixed[index]) throw std::invalid_argument("Invalid locked vertex");
        fixed[index] = true;
    }
    WrapCheck result;
    if(obstacles.empty()) return result;
    std::vector<SurfaceTree> trees;
    trees.reserve(obstacles.size());
    for(auto& obstacle : obstacles)
    {
        if(!std::isfinite(obstacle.gap) || obstacle.gap <= 0)
            throw std::invalid_argument("Expected positive wrap clearance");
        validateSurface(obstacle.mesh.positions,obstacle.mesh.triangles);
        trees.emplace_back(obstacle.mesh);
    }
    SurfaceTree subject(target);
    auto candidate = target.positions;
    bool limited = false, locked = false;
    for(;;)
    {
        result.after.clear();
        double deficit = 0;
        bool crossing = false;
        for(std::size_t i = 0; i < obstacles.size(); ++i)
        {
            auto pair = subject.distanceTo(trees[i]);
            result.after.push_back(pair);
            if(pair.distance == 0) crossing = true;
            auto d = obstacles[i].gap-pair.distance;
            if(d > deficit)
            {
                deficit = d;
                result.obstacle = i;
            }
        }
        if(!result.passes) result.before = result.after;
        result.displacement = trackingError(candidate,target.positions);
        if(result.displacement.distance > options.limit)
        {
            result.state = WrapState::limit;
            return result;
        }
        if(deficit == 0)
        {
            result.output = std::move(candidate);
            result.state = result.passes ? WrapState::adjusted : WrapState::clear;
            return result;
        }
        if(!options.limit)
        {
            result.state = crossing ? WrapState::intersection : WrapState::tooClose;
            return result;
        }
        if(result.passes == options.passes) break;

        auto steps = corrections({candidate,target.triangles},trees,obstacles,result.after);
        bool moved = false;
        for(std::size_t i = 0; i < steps.size(); ++i)
        {
            auto& push = steps[i];
            if(!push.depth) continue;
            if(fixed[i]) { locked = true; continue; }
            auto origin = point(target.positions,i);
            auto delta = (point(candidate,i) - origin) + push.depth*push.direction;
            if(squared(delta) > options.limit*options.limit)
            {
                limited = true;
                delta = std::max(0.0,options.limit-1e-6)*unit(delta);
            }
            auto position = origin + delta;
            for(int j = 0; j < 3; ++j)
            {
                auto value = static_cast<float>(position[j]);
                moved |= candidate[3*i+j] != value;
                candidate[3*i+j] = value;
            }
        }
        if(!moved) break;
        ++result.passes;
        result.damagedFace = damaged(target,candidate);
        if(result.damagedFace)
        {
            result.state = WrapState::deformation;
            return result;
        }
        subject.refit({candidate,target.triangles});
    }
    result.state = limited ? WrapState::limit : locked ? WrapState::locked : WrapState::stalled;
    return result;
}
}

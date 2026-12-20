#include "pose_proximity_internal.h"

namespace pyrrha
{
namespace
{
class OrderedSearch final : public fitting::guard::Strategy
{
    fitting::guard::Proximity query;

  public:
    OrderedSearch()
    {
        query.extra = .005;
        query.reuse = true;
        query.ordered = true;
    }
    std::vector<fitting::guard::Plane> find(const fitting::guard::Topology& mesh, const Positions& points,
                                            const std::vector<geometry::SurfaceTree>& bodies, double gap,
                                            const Checkpoint& check) override
    {
        return query(mesh, points, bodies, gap, check);
    }
};
}

PoseProjection projectPose(SurfaceView skin, const Positions& bind, const Positions& candidate,
                           const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                           const Checkpoint& check)
{
    PoseProjection result;
    PoseFit log;
    OrderedSearch search;
    result.positions =
        fitting::restrictTarget(skin, bind, candidate, obstacles, settings, log, check, &search, &result);
    result.steps = log.steps;
    result.initial = std::move(log.initial);
    result.final = std::move(log.final);
    result.correction = trackingError(candidate, result.positions);
    if (check) check();
    return result;
}
}

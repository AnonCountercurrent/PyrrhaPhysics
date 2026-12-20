#pragma once

#include <pyrrha/pose_fit.h>

namespace pyrrha::fitting
{
namespace guard
{
struct Strategy;
}
// Private entry points also used by independent numerical comparisons.
// A linear goal may intersect the body or itself. Never publish it.
MaterialError evaluate(const PoseSurfaces& surfaces, const Positions& points, const Checkpoint& check);
Positions solveTarget(const PoseSurfaces& surfaces, const PoseSettings& settings, PoseFit& report,
                      const Checkpoint& check);
Positions restrictTarget(SurfaceView start, const Positions& rest, const Positions& goal,
                         const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                         PoseFit& report, const Checkpoint& check, guard::Strategy* strategy = nullptr,
                         PoseProjection* projection = nullptr);
}

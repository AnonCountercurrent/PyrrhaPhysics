#pragma once
#include <pyrrha/pose_fit.h>

namespace pyrrha::substep
{
struct Repair
{
    Positions points;
    PoseLimits verified;
    TrackingError correction;
    std::size_t changed = 0, passes = 0;
};

// The caller first establishes positive separation of the
// unmodified path. Do not attempt to repair an interpenetration this way.
Repair project(SurfaceView skin, const Positions& bind, const Positions& linear,
               const std::vector<SurfaceView>& obstacles, const GuardSettings& settings, double cushion,
               double cap, const Checkpoint& check = {});
}

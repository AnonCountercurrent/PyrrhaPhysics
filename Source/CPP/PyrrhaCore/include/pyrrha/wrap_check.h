#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// Distances and displacement limits are in world metres. Repair assumes
// locally outward-facing obstacle triangles and an exterior starting pose.
struct WrapObstacle
{
    SurfaceView mesh;
    double gap;
};

struct WrapRepair
{
    double limit = 0; // zero is strict inspection only
    Indices locked;
    unsigned passes = 16;
};

enum class WrapState
{
    unchecked, clear, adjusted, intersection, tooClose, locked, limit, deformation, stalled
};

struct WrapCheck
{
    WrapState state = WrapState::unchecked;
    // One pair per obstacle on the input and the last intact candidate.
    // If deformation is reported, its rejected trial is never inspected.
    std::vector<Clearance> before, after;
    Positions output; // nonempty only for a verified frame
    unsigned passes = 0;
    TrackingError displacement;
    std::size_t obstacle = 0; // largest remaining gap deficit
    std::optional<std::size_t> damagedFace;
};

// Check a position round trip against an already validated input mesh.
std::optional<std::size_t> damagedWrapFace(SurfaceView original, const Positions& candidate);

// One discrete frame, unsigned triangle distance. This does not test
// containment, self collision, orientation of the obstacles, or motion.
WrapCheck checkWrap(SurfaceView target, const std::vector<WrapObstacle>& obstacles,
                    const WrapRepair& options = {});
}

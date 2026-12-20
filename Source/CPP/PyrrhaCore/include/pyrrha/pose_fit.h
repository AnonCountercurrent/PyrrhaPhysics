#pragma once

#include <pyrrha/material_map.h>
#include <optional>

namespace pyrrha
{
// One static frame. The two sets of animated positions use the exact ordered
// topologies at bind. All coordinates, distances and error limits are metres.
struct PoseSurfaces
{
    SurfaceView highBind, lowBind;
    const Positions& high;
    const Positions& low;
    MaterialGrid grid;
    std::vector<SurfaceView> obstacles;
};

struct GuardSettings
{
    double clearance = .001;    // non-incident triangles and every obstacle
    double budget = .080;       // max change from the animated low surface
    double projectedArea = .20; // fraction of the starting oriented area
    double bindArea = .21;      // lower bound, capped at 90% of starting area
    double bindEdge = .40;      // fraction of rest, limited by starting length
    double smooth = .20;        // penalty on changes in edge vectors vs goal
    int steps = 100;
    Indices locked; // distinct receiver indices, in any order
};

struct PoseSettings
{
    GuardSettings guard;
    double regularization = .03; // normalized graph Laplacian of displacement
    double tolerance = 1e-10;    // relative residual of the linear system
    int iterations = 256;
    double maximumP95 = .005; // unweighted material point distance, metres
    bool refine = false;      // preserve the original guard unless explicitly requested
};

struct MaterialError
{
    double rms = 0; // weighted by lumped bind area
    double p95 = 0, maximum = 0;
    std::size_t worst = 0; // source vertex
};

struct PoseLimits
{
    Clearance self;
    std::vector<Clearance> obstacles;
    double minimumProjectedArea = 1;
    double minimumBindEdge = 1, maximumBindEdge = 1;
    double movement = 0;
    std::size_t furthest = 0, atBudget = 0;
};

struct PoseRefinement
{
    MaterialError baseline;
    PoseLimits limits;
    int attempted = 0;
    int selected = 0; // zero keeps the first stage
};

struct PoseFit
{
    Positions positions; // empty if the verified pose misses maximumP95
    MaterialError before, unconstrained, after;
    PoseLimits initial, final;
    double relativeResidual = 0, cost = 0;
    std::optional<PoseRefinement> refinement;
    int iterations = 0, steps = 0;
    bool accepted() const { return !positions.empty(); }
};

// Throws on invalid inputs, unsafe starts, linear solver failure or failed
// post-check. The finite projected search need not find the constrained
// minimum. No inside/outside test, incident pair or temporal guarantee.
PoseFit fitPose(const PoseSurfaces& surfaces, const PoseSettings& settings, const Checkpoint& check = {});

struct PoseProjection
{
    Positions positions;
    PoseLimits initial, candidate, final;
    TrackingError correction; // largest change from candidate in metres
    std::string firstViolation;
    int steps = 0;
    bool adjusted() const { return !firstViolation.empty(); }
};

// Project a finite, nondegenerate single-frame low surface. The start must
// satisfy all limits. Preserve an eligible candidate byte for byte, otherwise
// return the checked outcome of a bounded search (possibly the start itself).
// This is an unsigned distance test at one instant with no volume inference.
PoseProjection projectPose(SurfaceView start, const Positions& rest, const Positions& candidate,
                           const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                           const Checkpoint& check = {});

// Measure an externally evaluated static candidate against the same constraints.
PoseLimits checkPose(SurfaceView start, const Positions& rest, const Positions& fitted,
                     const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                     const Checkpoint& check = {});
}

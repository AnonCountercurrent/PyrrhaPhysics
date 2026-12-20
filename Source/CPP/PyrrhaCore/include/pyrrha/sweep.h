#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// The two key samples have identical point order and topology. Restricting
// the time range avoids rounding interpolated positions to float at substeps.
struct LinearSurface
{
    const Positions& from;
    const Positions& to;
    const Indices& triangles;
    double begin = 0;
    double end = 1;
};

struct SweepOptions
{
    double clearance = .001;  // metres
    double tolerance = 1.e-6; // requested accuracy below the reporting cap
    int maxDepth = 16;
};

struct SweepResult
{
    // Lower bound on the minimum, capped at 1.25 * requested clearance.
    // A finite observation is an actual sample, not necessarily the minimum.
    double lower = 0;
    Clearance observed;
    double time = 0; // [0,1] within this interval
    std::uint64_t tested = 0, samples = 0;
    int depth = 0;
    double minProjectedArea = 1;
    std::size_t areaFace = 0;
    double areaTime = 0;
    bool safe(double gap) const { return lower >= gap; }
    bool violation(double gap) const { return observed.distance < gap; }
    bool intersects() const { return observed.distance == 0; }
};

// Unsigned distances between linearly moving triangles. If neither a
// violation nor a sufficient lower bound is available, treat as unresolved.
// Conservative with respect to the subdivision tolerance up to numerical
// roundoff. Throws on degeneracy or excessive rotation within one interval.
SweepResult sweptDistance(const LinearSurface& first, const LinearSurface& second,
                          const SweepOptions& options = {}, const Checkpoint& check = {});
SweepResult sweptSelfDistance(const LinearSurface& mesh, const SweepOptions& options = {},
                              const Checkpoint& check = {});
}

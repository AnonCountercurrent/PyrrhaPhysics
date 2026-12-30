#pragma once

#include <pyrrha/job.h>
#include <limits>

namespace pyrrha
{
// Only local, certain self-contact failures. Isolated triangles have no
// disjoint primitive pair of their own. Non-local pairs still need the engine.
struct ResolutionReport
{
    double thickness = 0; // full sheet thickness, metres
    double minimum = std::numeric_limits<double>::infinity(); // adjacent faces only
    std::uint32_t worst = 0;
    Indices conflicts;
    std::uint32_t borderline = 0;
    void requireClear() const;
};

// Includes full rest-surface validation, also for two material blocks.
void validateRest(const Positions& xyz, const Indices& triangles, const Physics& physics);
ResolutionReport inspectResolution(const Positions& xyz, const Indices& triangles, double thickness);
void validateRest(const Positions& xyz, const Indices& triangles, double thickness, bool selfContact);
}

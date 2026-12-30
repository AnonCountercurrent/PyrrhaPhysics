#pragma once

#include <cmath>

namespace pyrrha::maya
{
// Rounding a fraction before adding the first frame can select a different
// Maya tick at a half-tick tie. Use the same absolute numerator for capture,
// scans of any subrange and navigation. Preserve arbitrary off-grid origins.
inline double gridFrame(double first, double step, double subdivisions)
{
    return first == std::trunc(first) ? (first * subdivisions + step) / subdivisions
                                     : first + step / subdivisions;
}
}

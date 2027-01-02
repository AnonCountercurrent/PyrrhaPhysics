#pragma once

#include <pyrrha/job.h>
#include <array>

namespace pyrrha::seam
{
using Mark = std::array<std::uint32_t,2>;
using Marks = std::vector<Mark>;

struct Interval
{
    Mark begin, end;
    double lengthA, lengthB;
    unsigned first, last;
};

// Display-only remapping. Distances are cumulative in effective chain
// order. For old bindings these may be the recorded knots themselves.
struct Trial
{
    Stitch temporary;
    std::vector<Interval> intervals;
};

Trial tryMarks(const Stitch& seam, const std::vector<double>& a,
               const std::vector<double>& b, const Marks& marks);
void checkIncreases(const Indices& arc, const Indices& ids, char side);
void reverseSecond(Stitch& seam);
}

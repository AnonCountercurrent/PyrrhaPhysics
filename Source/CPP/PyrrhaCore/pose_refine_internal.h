#pragma once

#include "pose_guard_internal.h"

#include <functional>

namespace pyrrha::fitting::guard
{
struct Search
{
    int steps = 40;
    double radius = .0016;
    double rate = 1.;
    bool originalMargin = true;
};

struct Progress
{
    int step;
    double cost, radius, scale;
    std::size_t contacts, rows;
};

// Return a nonnegative cost. When requested, fill the negative gradient
// (up to a single positive scale) from the same objective.
using Loss = std::function<double(const Points&, Points*)>;
using Visit = std::function<void(const Positions&, const Progress&)>;

// The input is an already checked first-stage solution. Only quantized
// candidates satisfying the nonlinear constraints reach the callback.
void refine(const PoseSurfaces& surfaces, const GuardSettings& guard, Positions current, Search settings,
            const Loss& loss, const Visit& visit, const Checkpoint& check);
}

#pragma once

#include "backend.h"
#include "simulate.h"

namespace pyrrha::backend
{
physics::Environment settings(const Job& job);

struct SolveTiming
{
    physics::Runtime engine;
    double preflight = 0;
    double checks = 0; // Accumulated verification time, may overlap engine.advance.
};

// Keep the immutable input separate from mutable diagnostics. Experiments
// can use a new output directory without publishing a mountable result.
SolveTiming solve(const Job& job, const fs::path& modules, const fs::path& diagnostics,
           const physics::Environment& environment, const Append& append, const Checkpoint& cancel,
           const Intermediate& between = {});
}

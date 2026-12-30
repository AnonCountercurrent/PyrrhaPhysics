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
    double contacts = 0, drives = 0, pins = 0, output = 0, waiting = 0;
    double elapsed = 0;
    std::uint64_t newton = 0, overlapSteps = 0, activeChannels = 0;
    physics::IterationStats work;
    int slowestStep = 0, slowestFrame = 0;
    int peakNewtonIterations = 0, peakNewtonStep = 0;
    double stepPeak = 0, framePeak = 0, frameP95 = 0;
};

// Keep the immutable input separate from mutable diagnostics. Experiments
// can use a new output directory without publishing a mountable result.
SolveTiming solve(const Job& job, const fs::path& modules, const fs::path& diagnostics,
           const physics::Environment& environment, const Append& append, const Checkpoint& cancel,
           const Intermediate& between = {});
}

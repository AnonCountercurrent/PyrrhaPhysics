#include "solve.h"
#include <pyrrha/resolution.h>
#include "contacts.h"
#include "drives.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <future>
#include <iomanip>
#include <stdexcept>

namespace pyrrha::backend
{
physics::Environment settings(const Job& job)
{
    if(!job.spec.physics)
        throw std::runtime_error("Use the diagnostic worker for a diagnostic job.");
    const auto& p = *job.spec.physics;
    physics::Environment options;
    options.gravityY = p.gravityY;
    options.selfContact = p.selfContact;
    options.preconditioner = p.preconditioner;
    options.velocityPrediction = p.velocityPrediction;
    options.sagFree = p.hasPrestress();
    options.laggedMembrane = p.initialization == Initialization::laggedSagFree;
    options.animatedColliderStrainRate = p.animatedColliderStrainRate();
    if(p.initialization != Initialization::rest)
    {
        options.maximumIterations = contactStartNewtonLimit;
        options.recordStartSteps = p.substeps;
        options.inputHash = job.inputHash;
    }
    options.linearTolerance = p.legacy ? legacyLinearTolerance : linearTolerance;
    return options;
}

SolveTiming solve(const Job& job, const fs::path& modules, const fs::path& diagnostics,
           const physics::Environment& environment, const Append& append, const Checkpoint& cancel,
           const Intermediate& between)
{
    if(!job.spec.physics)
        throw std::runtime_error("Use the diagnostic worker for a diagnostic job.");
    const auto& p = *job.spec.physics;
    physics::Sheet sheet;
    sheet.rest = inputFrame(job, p.restFrame);
    sheet.triangles = job.triangles;
    if(environment.selfContact)
        inspectResolution(sheet.rest, sheet.triangles, p.thickness).requireClear();
    sheet.fixed = p.fixed;
    for(const auto& s : p.stitches)
        if(!s.peer.empty())
            throw std::runtime_error("Capture both stitched garments together.");
    sheet.stitches = p.stitches;
    sheet.stitchSubsteps = p.substeps;
    sheet.stretch = p.stretch;
    sheet.shear = p.shear;
    sheet.bending = p.bending;
    sheet.plasticity = p.plasticity;
    sheet.slideCount = job.spec.slidePoints();
    sheet.density = p.arealDensity / p.thickness;
    sheet.radius = 0.5 * p.thickness;
    const auto dt = 1.0 / (job.spec.fps * p.substeps);
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    SolveTiming timing;
    const int steps = static_cast<int>((job.spec.frames() - 1) * p.substeps);
    std::ofstream stats(diagnostics / "steps.csv");
    stats.exceptions(std::ios::badbit | std::ios::failbit);
    stats << "step,iterations,seconds,fixed_error_m\n" << std::setprecision(10);
    Contacts contacts(job, sheet, diagnostics, cancel);
    DriveTracking drives(job, diagnostics);
    {
        std::vector<ContactFrame> initial;
        for(const auto& body : contacts.bodies())
            initial.push_back({body.mesh.rest, body.mesh.rest});
        append(sheet.rest, initial);
    }
    timing.preflight = std::chrono::duration<double>(Clock::now()-start).count();
    auto verify = [&](int index, int iterations, double seconds, const Positions& positions,
                      const std::vector<ContactFrame>& bodies, const DriveSample& sample) {
        const auto checks = Clock::now();
        contacts.verify(index, positions, bodies);
        drives.measure(index, positions, sample);
        timing.checks += std::chrono::duration<double>(Clock::now()-checks).count();
        double error = 0;
        for(auto vertex : p.fixed)
            for(unsigned axis = 0; axis < 3; ++axis)
            {
                auto i = 3*vertex + axis;
                error = std::max(error, std::abs(double(positions.at(i)) - sheet.rest[i]));
            }
        stats << index << ',' << iterations << ',' << seconds << ',' << error << '\n';
        if(error > 1e-6)
            throw std::runtime_error("Fixed point drift at step " + std::to_string(index));
    };

    // Startup telemetry and layer callbacks must stop at the first failed
    // sample. Otherwise we can verify one intermediate step during the next
    // advance. Small meshes rarely repay the snapshot and scheduling cost.
    constexpr unsigned minOverlapVertices = 4096;
    const bool overlap = !between && job.spec.hasMotion() && job.spec.vertices >= minOverlapVertices;
    std::future<void> pending;
    auto onStep = [&](const physics::Step& step, const Positions& positions) {
        if(pending.valid()) pending.get();
        const bool frame = step.index % p.substeps == 0;
        if(overlap && !frame && step.index > environment.recordStartSteps)
        {
            // async copies all three buffers before the engine reuses them.
            pending = std::async(std::launch::async, verify, step.index, step.iterations, step.seconds,
                                 positions, step.bodies, drives.currentSample());
            return;
        }
        verify(step.index, step.iterations, step.seconds, positions, step.bodies, drives.currentSample());
        if(frame)
        {
            stats.flush();
            append(positions, step.bodies);
        }
        else if(between) between(step.index,positions);
    };
    try
    {
        timing.engine = physics::simulate(modules, diagnostics / "engine", sheet, dt, steps,
                                         onStep, cancel, contacts.bodies(), drives.driver(), environment);
    }
    catch(...)
    {
        // A rejected earlier contact takes precedence over a later engine error.
        if(pending.valid()) pending.get();
        throw;
    }
    drives.finish();
    stats.close();
    return timing;
}
}

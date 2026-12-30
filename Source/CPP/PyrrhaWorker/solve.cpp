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
    options.velocityTolerance = p.convergence();
    options.minimumIterations = p.minimumIterations();
    options.maximumIterations = p.maximumIterations();
    options.sagFree = p.hasPrestress();
    options.laggedMembrane = p.initialization == Initialization::laggedSagFree;
    options.animatedColliderStrainRate = p.animatedColliderStrainRate();
    if(p.initialization != Initialization::rest)
    {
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
    using Clock = std::chrono::steady_clock;
    using Seconds = std::chrono::duration<double>;
    const auto start = Clock::now();
    physics::Sheet sheet;
    sheet.rest = inputFrame(job, p.restFrame);
    sheet.triangles = job.triangles;
    if(environment.selfContact)
        validateRest(sheet.rest, sheet.triangles, p);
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
    for(const auto& d : p.drives)
        if(d.kind == "hold") sheet.holdCount += d.points;
    sheet.density = p.arealDensity / p.thickness;
    sheet.radius = 0.5 * p.thickness;
    sheet.secondMaterial = p.secondMaterial;
    const auto dt = 1.0 / (job.spec.fps * p.substeps);
    SolveTiming timing;
    const int steps = static_cast<int>((job.spec.frames() - 1) * p.substeps);
    std::ofstream stats(diagnostics / "steps.csv");
    stats.exceptions(std::ios::badbit | std::ios::failbit);
    stats << "step,iterations,seconds,fixed_error_m,linear_iterations,line_search_trials,"
             "advance_s,sync_s,retrieve_s,readback_s,contacts_s,drives_s,pins_s,active_channels\n"
          << std::setprecision(10);
    Contacts contacts(job, sheet, diagnostics, cancel);
    DriveTracking drives(job, sheet.rest, diagnostics);
    {
        std::vector<ContactFrame> initial;
        for(const auto& body : contacts.bodies())
            initial.push_back({body.mesh.rest, body.mesh.rest});
        timing.preflight = Seconds(Clock::now()-start).count();
        const auto writing = Clock::now();
        append(sheet.rest, initial);
        timing.output += Seconds(Clock::now()-writing).count();
    }
    auto verify = [&](int index, int iterations, double seconds, const physics::IterationStats& work,
                      const Positions& positions,
                      const std::vector<ContactFrame>& bodies, const DriveSample& sample) {
        const auto checks = Clock::now();
        contacts.verify(index, positions, bodies);
        const auto measured = Clock::now();
        drives.measure(index, positions, sample);
        const auto driven = Clock::now();
        const auto active = std::count_if(sample.strengths.begin(), sample.strengths.end(),
                                          [](float v) { return v > 0; });
        timing.activeChannels = std::max(timing.activeChannels, static_cast<std::uint64_t>(active));
        timing.newton += iterations;
        timing.work.advance += work.advance;
        timing.work.sync += work.sync;
        timing.work.retrieve += work.retrieve;
        timing.work.readback += work.readback;
        double error = 0;
        for(auto vertex : p.fixed)
            for(unsigned axis = 0; axis < 3; ++axis)
            {
                auto i = 3*vertex + axis;
                error = std::max(error, std::abs(double(positions.at(i)) - sheet.rest[i]));
            }
        const auto verified = Clock::now();
        const double contact = Seconds(measured-checks).count();
        const double drive = Seconds(driven-measured).count();
        const double pins = Seconds(verified-driven).count();
        timing.contacts += contact;
        timing.drives += drive;
        timing.pins += pins;
        timing.checks += contact + drive + pins;
        stats << index << ',' << iterations << ',' << seconds << ',' << error << ','
              << work.linearIterations << ',' << work.lineSearchTrials << ','
              << work.advance << ',' << work.sync << ',' << work.retrieve << ',' << work.readback << ','
              << contact << ',' << drive << ',' << pins << ',' << active << '\n';
        if(error > 1e-6)
            throw std::runtime_error("Fixed point drift at step " + std::to_string(index));
        if(between && index % p.substeps)
        {
            const auto writing = Clock::now();
            between(index, positions, bodies);
            timing.output += Seconds(Clock::now()-writing).count();
        }
    };

    // There is never more than one pending sample. Its contact, drive, pin
    // and layer checks run together and join before the next sample is used.
    // Startup telemetry and complete frames stay synchronous.
    const bool overlap = between || job.spec.hasMotion();
    std::future<void> pending;
    auto join = [&] {
        if(pending.valid())
        {
            const auto wait = Clock::now();
            pending.get();
            timing.waiting += Seconds(Clock::now()-wait).count();
        }
    };
    // Use one value per output interval. Only the engine's advance, sync and
    // retrieve are counted, even when validation overlaps the next interval.
    std::vector<double> advances;
    advances.reserve(job.spec.frames()-1);
    int previous = 0;
    double interval = 0;
    auto onStep = [&](const physics::Step& step, const Positions& positions) {
        join();
        if(step.index != ++previous || previous > steps)
            throw std::runtime_error("Missing or out-of-order simulation step");
        if(step.iterations > timing.peakNewtonIterations || !timing.peakNewtonStep)
        {
            timing.peakNewtonIterations = step.iterations;
            timing.peakNewtonStep = step.index;
        }
        if(step.seconds > timing.stepPeak || !timing.slowestStep)
        {
            timing.stepPeak = step.seconds;
            timing.slowestStep = step.index;
        }
        const bool frame = step.index % p.substeps == 0;
        interval += step.seconds;
        if(frame)
        {
            advances.push_back(interval);
            interval = 0;
        }
        if(overlap && !frame && step.index > environment.recordStartSteps)
        {
            // async copies all three buffers before the engine reuses them.
            ++timing.overlapSteps;
            pending = std::async(std::launch::async, verify, step.index, step.iterations, step.seconds, step.work,
                                 positions, step.bodies, drives.currentSample());
            return;
        }
        verify(step.index, step.iterations, step.seconds, step.work, positions, step.bodies, drives.currentSample());
        if(frame)
        {
            const auto writing = Clock::now();
            stats.flush();
            append(positions, step.bodies);
            timing.output += Seconds(Clock::now()-writing).count();
        }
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
    join();
    if(previous != steps || advances.empty()) throw std::runtime_error("Incomplete simulation steps");
    drives.finish();
    stats.close();
    const auto peak = std::max_element(advances.begin(), advances.end());
    timing.framePeak = *peak;
    timing.slowestFrame = job.spec.start + 1 + static_cast<int>(peak - advances.begin());
    const double index = .95 * (advances.size()-1);
    auto low = advances.begin() + static_cast<std::size_t>(index);
    std::nth_element(advances.begin(), low, advances.end());
    timing.frameP95 = *low;
    if(low+1 != advances.end())
        timing.frameP95 += (*std::min_element(low+1, advances.end())-*low)*(index-std::floor(index));
    timing.elapsed = Seconds(Clock::now()-start).count();
    return timing;
}
}

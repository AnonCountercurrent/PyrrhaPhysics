#include "solve.h"
#include <pyrrha/resolution.h>
#include "contacts.h"
#include "drives.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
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
    sheet.stretch = p.stretch;
    sheet.shear = p.shear;
    sheet.bending = p.bending;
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
    timing.engine = physics::simulate(modules, diagnostics / "engine", sheet, dt, steps,
        [&](const physics::Step& step, const Positions& positions) {
            const auto checks = Clock::now();
            contacts.verify(step, positions);
            drives.measure(step.index, positions);
            timing.checks += std::chrono::duration<double>(Clock::now()-checks).count();
            double error = 0;
            for(auto vertex : p.fixed)
                for(unsigned axis = 0; axis < 3; ++axis)
                {
                    auto i = 3*vertex + axis;
                    error = std::max(error, std::abs(double(positions.at(i)) - sheet.rest[i]));
                }
            stats << step.index << ',' << step.iterations << ',' << step.seconds << ','
                  << error << '\n';
            if(error > 1e-6)
                throw std::runtime_error("Fixed point drift at step " + std::to_string(step.index));
            if(step.index % p.substeps == 0)
            {
                stats.flush();
                append(positions, step.bodies);
            }
            else if(between) between(step.index,positions);
        }, cancel, contacts.bodies(), drives.driver(), environment);
    drives.finish();
    stats.close();
    return timing;
}
}

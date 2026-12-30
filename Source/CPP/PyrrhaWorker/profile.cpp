#include "task.h"
#include <nlohmann/json.hpp>

namespace pyrrha::worker
{
// Best effort, after publication. The task log is diagnostic data, never an
// input to a fingerprint, a completion receipt, or a cache validity decision.
void Task::summarize(const Job& job, LayerOutput::Timing layers) noexcept
{
    try
    {
        using Json = nlohmann::json;
        using Seconds = std::chrono::duration<double>;
        const auto end = Clock::now();
        const auto& spec = job.spec;
        const auto& p = spec.physics.value();
        const auto& engine = timing.engine;
        const auto& work = timing.work;
        Json profile = {
            {"schemaVersion", 1}, {"backend", spec.backend}, {"device", device},
            {"inputHash", job.inputHash}, {"frames", spec.frames()}, {"substeps", p.substeps},
            {"vertices", spec.vertices}, {"triangles", job.triangles.size()/3},
            {"colliderTriangles", spec.motionFaces()}, {"colliders", p.colliders.size()},
            {"channels", p.drives.size()}, {"peakActiveChannels", timing.activeChannels},
            {"preconditioner", p.preconditioner == Preconditioner::mas ? "mas" : "diagonal"},
            {"velocityPrediction", p.velocityPrediction}, {"velocityTolerance", p.convergence()},
            {"minimumIterations", p.minimumIterations()}, {"maximumIterations", p.maximumIterations()},
            {"peakNewtonIterations", timing.peakNewtonIterations}, {"peakNewtonStep", timing.peakNewtonStep},
            {"newton", timing.newton}, {"linearIterations", engine.linearIterations},
            {"lineSearchTrials", engine.lineSearchTrials}, {"overlapSteps", timing.overlapSteps},
            {"slowestStep", timing.slowestStep}, {"slowestFrame", timing.slowestFrame},
            {"seconds", {
                {"stepPeak", timing.stepPeak}, {"framePeak", timing.framePeak}, {"frameP95", timing.frameP95},
                {"worker", Seconds(end-start).count()}, {"input", Seconds(loaded-start).count()},
                {"backend", Seconds(ready-loaded).count()}, {"solve", timing.elapsed},
                {"publish", Seconds(end-finished).count()}, {"preflight", timing.preflight},
                {"setup", engine.setup}, {"worldInit", engine.initialize}, {"advance", engine.advance},
                {"submit", work.advance}, {"sync", work.sync}, {"retrieve", work.retrieve},
                {"readback", work.readback}, {"contact", timing.contacts}, {"drive", timing.drives},
                {"pin", timing.pins}, {"output", timing.output}, {"wait", timing.waiting}
            }}
        };
        if(layers.samples)
        {
            profile["layerSamples"] = layers.samples;
            auto& s = profile["seconds"];
            s["layerPrepare"] = layers.prepare;
            s["layerDistance"] = layers.distance;
            s["layerProbe"] = layers.probe;
            s["layerWrite"] = layers.write;
        }
        log.line("timing " + profile.dump());
    }
    catch(...)
    {
        // A completed result remains authoritative even on a diagnostic failure.
    }
}
}

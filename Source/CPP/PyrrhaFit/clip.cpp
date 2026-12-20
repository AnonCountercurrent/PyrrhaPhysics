#include "compute.h"
#include "trajectory.h"
#include "clip_io.h"
#include "fit_spec.h"
#include "fit_io.h"

#include <chrono>
#include <cstring>
#include <deque>
#include <future>

namespace pyrrha::fit
{
namespace
{
using fitSpec::require;

bool same(const Positions& a, const Positions& b)
{
    return a.size() == b.size() && std::memcmp(a.data(), b.data(), a.size() * sizeof(float)) == 0;
}

FrameFit compute(const Prepared& input, std::size_t index, const PoseSettings& settings,
                 const Checkpoint& check)
{
    using Clock = std::chrono::steady_clock;
    auto next = Clock::now();
    return input.fit(index, settings, [&] {
        const auto now = Clock::now();
        if (now >= next)
        {
            check();
            next = now + std::chrono::milliseconds(25);
        }
    });
}

Json record(int frame, FrameFit& fit)
{
    return {{"frame", frame},
            {"report", std::move(fit.report)},
            {"targets", std::move(fit.targets)},
            {"accepted", fit.accepted()},
            {"sourceSha256", fit.sourceHash},
            {"originalSha256", fitFiles::digest(fit.original)},
            {"fittedSha256", fit.accepted() ? Json(fitFiles::digest(fit.fitted)) : Json(nullptr)}};
}

void compare(const FitClip& saved, int frame, const FrameFit& fit)
{
    if (!saved.info().accepted) return;
    auto old = saved.sample(frame);
    require(same(fit.original, old.original) && same(fit.fitted, old.fitted),
            "Fit clip points differ on replay");
}

Json rows(const Prepared& input, const fitSpec::ClipSettings& config, const FitClip* saved,
          fitFiles::ClipWriter* writer, const ClipProgress& progress, const Checkpoint& check)
{
    const auto count = config.count();
    const auto offset = input.index(config.first);
    for (std::size_t i = 1; i < count; ++i)
        require(input.index(config.first + static_cast<int>(i)) == offset + i,
                "Nonconsecutive clip samples");
    const auto workers = input.parallelism(count);
    progress({{"phase", "fitting"}, {"completed", 0}, {"total", count}, {"workers", workers}});
    std::unique_ptr<Trajectory> trajectory;
    FrameFit previous;
    if (config.motion()) trajectory = std::make_unique<Trajectory>(input, config, saved, writer);
    Json frames = Json::array();
    Json firstRejected = nullptr;
    std::size_t next = 0, bytes = 0, totalBytes = 0;
    // Destroy outstanding futures before the shared inputs on every exit.
    std::deque<std::future<FrameFit>> queue;
    for (std::size_t i = 0; i < count; ++i)
    {
        check();
        const int frame = config.first + static_cast<int>(i);
        try
        {
            while (next < count && queue.size() < workers)
            {
                const auto index = offset + next++;
                queue.push_back(std::async(
                    std::launch::async, [&, index] { return compute(input, index, config.pose, check); }));
            }
            auto result = queue.front().get();
            queue.pop_front();
            check();
            if (saved) compare(*saved, frame, result);
            if (writer) writer->append(result.original, result.fitted);
            if (!result.accepted() && firstRejected.is_null()) firstRejected = frame;
            if (trajectory && firstRejected.is_null() && i)
                trajectory->segment(frame - 1, previous, result, check);
            bytes = result.original.size() * sizeof(float);
            frames.push_back(record(frame, result));
            totalBytes += frames.back().dump().size() + 1;
            require(totalBytes <= (32ull << 20), "Fit clip index exceeds document size limit");
            progress({{"phase", "fitting"},
                      {"frame", frame},
                      {"accepted", result.accepted()},
                      {"completed", i + 1},
                      {"total", count}});
            if (trajectory) previous = std::move(result);
        }
        catch (const std::exception& e)
        {
            throw std::runtime_error("Fit clip frame " + std::to_string(frame) + ": " + e.what());
        }
    }
    Json result = {
        {"frames", std::move(frames)},
        {"accepted", firstRejected.is_null()},
        {"firstRejectedFrame", firstRejected},
        {"bytesPerFrame", firstRejected.is_null() ? bytes : 0},
        {"sampling", config.motion() ? "checked-linear-substeps" : "independent-integer-frames"}};
    if (trajectory) trajectory->finish(result, firstRejected.is_null());
    return result;
}
}

Json runClip(const Task& task, const Json& options, const ClipProgress& progress, const Checkpoint& check)
{
    check();
    const bool replay = !task.verifyHash.empty();
    progress({{"phase", "checking"}});
    std::unique_ptr<FitClip> saved;
    std::unique_ptr<fitFiles::ClipWriter> writer;
    Json req = options;
    if (replay)
    {
        saved = std::make_unique<FitClip>(task.project, task.id, task.verifyHash);
        const auto& info = saved->info();
        require(info.snapshotHash == task.expected &&
                    info.snapshotId == task.snapshot.parent_path().filename().u8string(),
                "Wrong clip source snapshot");
        req = Json::parse(saved->metadata()).at("request");
    }
    const auto config = fitSpec::clipSettings(req);
    if (!replay) writer = std::make_unique<fitFiles::ClipWriter>(task.project, task.id);
    Prepared input(task, check, [&](const char* phase) { progress({{"phase", phase}}); });
    auto doc = input.describe("pyrrha.fitClip", task, req, config.pose);
    if (config.motion()) doc["version"] = 2;
    doc.update(rows(input, config, saved.get(), writer.get(), progress, check));
    progress({{"phase", replay ? "comparing" : "publishing"}});
    check();
    auto sha = task.verifyHash;
    const auto bytes = doc.dump() + "\n";
    if (replay)
    {
        require(saved->metadata() == bytes, "Fit clip differs on independent replay");
        FitClip current(task.project, task.id, sha);
        require(current.metadata() == bytes, "Fit clip changed during verification");
        if (current.info().accepted) current.verifySamples(check);
        check();
    }
    else
        sha = writer->publish(bytes, check);
    return {{"id", task.id},
            {"firstFrame", config.first},
            {"lastFrame", config.last},
            {"snapshotSha256", task.expected},
            {"manifestSha256", sha},
            {"accepted", doc.at("accepted")},
            {"firstRejectedFrame", doc.at("firstRejectedFrame")},
            {"verified", replay}};
}
}

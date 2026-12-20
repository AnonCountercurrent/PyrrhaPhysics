// Check the actual piecewise linear tracks of a caller-pinned fit clip.
#include <pyrrha/bake_job.h>
#include <pyrrha/fit_clip.h>
#include <pyrrha/fit_package.h>
#include "sweep_report.h"

#include <nlohmann/json.hpp>
#include <chrono>
#include <deque>
#include <fstream>
#include <future>
#include <iostream>

namespace
{
using namespace pyrrha;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;

void expect(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

Json measure(const FitSample& a, const FitSample& b, const Indices& faces, const Job& job, const Json& left,
             const Json& right, const SweepOptions& options)
{
    int steps = job.spec.physics->substeps;
    std::uint64_t start = std::uint64_t(a.frame - std::int64_t(job.spec.start)) * steps;
    auto first = motionSample(job, start);
    auto rows = Json::array();
    auto verify = [&](const Json& row, std::uint64_t index, const Positions& body) {
        const auto& target = row.at("targets").at(0);
        const auto& holder = job.spec.physics->colliders.at(0);
        expect(target.at("step") == index && target.at("id") == holder.id &&
                   target.at("topologyHash") == holder.topologyHash &&
                   fitPointsDigest(body) == target.at("targetSha256"),
               "Target data mismatch");
    };
    verify(left, start, first);
    for (int j = 0; j < steps; ++j)
    {
        auto next = motionSample(job, start + j + 1);
        LinearSurface body{first, next, job.colliderTriangles[0]};
        auto inspect = [&](const Positions& x, const Positions& y) {
            LinearSurface low{x, y, faces, double(j) / steps, double(j + 1) / steps};
            const auto self = sweptSelfDistance(low, options);
            const auto other = sweptDistance(low, body, options);
            return Json{{"self", trial::sweepReport(self, options.clearance)},
                        {"body", trial::sweepReport(other, options.clearance)}};
        };
        rows.push_back({{"frame", a.frame},
                        {"step", start + j},
                        {"substep", j},
                        {"skin", inspect(a.original, b.original)},
                        {"fit", inspect(a.fitted, b.fitted)}});
        first.swap(next);
    }
    verify(right, start + steps, first);
    return rows;
}

Json run(const fs::path& project, const std::string& key, const std::string& sha, SweepOptions options)
{
    FitClip clip(project, key, sha);
    const auto& m = clip.info();
    expect(m.accepted && m.first < m.last, "Expected a verified clip with two or more frames");
    const auto doc = Json::parse(clip.metadata());
    BakeInput input(project / "data/pyrrha/bakes" / m.snapshotId / "snapshot.json");
    const auto info = Json::parse(input.description());
    expect(m.snapshotHash == input.hash() && info.at("source") == doc.at("source") &&
               info.at("receiver") == doc.at("receiver") && doc.at("request").at("clearanceMm") == 1.,
           "Incompatible receiver, snapshot or clearance");
    auto job = loadJob(input.cache().directory / "job.json");
    expect(job.inputHash == m.inputHash && job.spec.physics && job.spec.physics->colliders.size() == 1 &&
               job.triangles == input.mesh().sourceFaces,
           "Different physical inputs");
    const auto& data = doc.at("frames");
    const auto start = Clock::now();
    Json frames = Json::array();
    std::deque<std::future<Json>> pending;
    auto consume = [&] {
        auto values = pending.front().get();
        pending.pop_front();
        for (auto& row : values)
            frames.push_back(std::move(row));
    };
    for (int frame = m.first; frame < m.last; ++frame)
    {
        pending.push_back(std::async(std::launch::async, [&, frame] {
            try
            {
                const auto index = frame - m.first;
                return measure(clip.sample(frame), clip.sample(frame + 1), input.mesh().receiverFaces, job,
                               data.at(index), data.at(index + 1), options);
            }
            catch (const std::exception& e)
            {
                throw std::runtime_error("Frame " + std::to_string(frame) + ": " + e.what());
            }
        }));
        if (pending.size() >= 4) consume();
    }
    while (!pending.empty())
        consume();
    expect(FitClip(project, key, sha).metadata() == clip.metadata() &&
               loadJob(input.cache().directory / "job.json").inputHash == job.inputHash,
           "Changed clip source");
    return {{"id", key},
            {"manifestSha256", sha},
            {"inputHash", m.inputHash},
            {"outputHash", m.outputHash},
            {"thresholdMm", 1000 * options.clearance},
            {"toleranceMm", 1000 * options.tolerance},
            {"maxDepth", options.maxDepth},
            {"substeps", job.spec.physics->substeps},
            {"start", m.first},
            {"end", m.last},
            {"intervals", std::move(frames)},
            {"seconds", std::chrono::duration<double>(Clock::now() - start).count()}};
}
}
int wmain(int argc, wchar_t** argv)
try
{
    expect(argc == 6, "ClipSweep project id manifestSha256 standard|fine new-folder");
    const auto mode = fs::path(argv[4]).u8string();
    expect(mode == "standard" || mode == "fine", "Expected standard or fine precision");
    SweepOptions options;
    if (mode == "fine")
    {
        options.tolerance = 1.e-7;
        options.maxDepth = 20;
    }
    const auto t0 = Clock::now();
    Json report =
        run(fs::canonical(argv[1]), fs::path(argv[2]).u8string(), fs::path(argv[3]).u8string(), options);
    report["totalSeconds"] = std::chrono::duration<double>(Clock::now() - t0).count();
    fs::path directory(argv[5]);
    expect(fs::create_directory(directory), "Choose a new folder");
    std::ofstream stream(directory / "sweep.json", std::ios::binary);
    stream << report.dump() << "\n";
    stream.close();
    expect(stream.good(), "Cannot write sweep results");
    std::cout << directory.filename().u8string() << " " << report.at("intervals").size() << " substeps in "
              << report.at("totalSeconds") << " seconds\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

// Reuse a checked input for a series of independent fits. This is a test probe:
// it writes no user install receipts and never fills gaps in the output.
#include "mesh_io.h"
#include <pyrrha/bake_job.h>
#include <pyrrha/pose_fit.h>
#include <nlohmann/json.hpp>

#include <chrono>
#include <deque>
#include <future>
#include <iostream>

namespace
{
using namespace pyrrha;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;

Json measure(const BakeInput& input, const Job& job, std::size_t index, const fs::path& directory)
{
    const auto start = Clock::now();
    const auto pose = input.sample(index);
    const auto& mesh = input.mesh();
    const auto step = std::uint64_t(std::int64_t(pose.frame) - job.spec.start) * job.spec.physics->substeps;
    auto body = motionSample(job, step);
    auto pack = [](const std::vector<double>& points) {
        Positions result;
        result.reserve(points.size());
        for (double value : points)
            result.push_back(static_cast<float>(value));
        return result;
    };
    const auto high = pack(pose.sourcePoints);
    const auto low = pack(pose.receiverPoints);
    PoseSurfaces scene{mesh.source(),
                       mesh.receiver(),
                       high,
                       low,
                       {input.spec().denominator},
                       {{body, job.colliderTriangles.at(0)}}};
    PoseSettings settings;
    settings.guard.budget = .120;
    settings.refine = true;
    Json doc = {{"frame", pose.frame}, {"step", step}, {"accepted", false}};
    PoseFit fit;
    try
    {
        fit = fitPose(scene, settings);
    }
    catch (const std::runtime_error& error)
    {
        doc["reason"] = error.what();
        return doc;
    }
    if (fit.accepted())
    {
        std::ofstream out(directory / (std::to_string(pose.frame) + ".f32"), std::ios::binary);
        fixture::write(out, fit.positions);
        out.close();
        if (!out) throw std::runtime_error("Cannot write measured positions");
    }
    doc.update({{"accepted", fit.accepted()},
                {"rmsMm", fit.after.rms * 1000},
                {"initialP95Mm", fit.before.p95 * 1000},
                {"baselineP95Mm", fit.refinement->baseline.p95 * 1000},
                {"p95Mm", fit.after.p95 * 1000},
                {"maxMm", fit.after.maximum * 1000},
                {"bodyMm", fit.final.obstacles.at(0).distance * 1000},
                {"selfMm", fit.final.self.distance * 1000},
                {"area", fit.final.minimumProjectedArea},
                {"movementMm", fit.final.movement * 1000},
                {"selected", fit.refinement->selected},
                {"steps", fit.steps},
                {"seconds", std::chrono::duration<double>(Clock::now() - start).count()}});
    return doc;
}
}

int wmain(int argc, wchar_t** argv)
try
{
    if (argc != 5)
        throw std::invalid_argument("FitMotionProbe snapshot.json sha256 new-directory parallelism");
    const int workers = std::stoi(argv[4]);
    if (workers < 1 || workers > 8) throw std::invalid_argument("Use 1 through 8 workers");
    const auto start = Clock::now();
    BakeInput input(argv[1]);
    const auto& cache = input.cache();
    const auto& frames = input.spec().frames;
    if (input.hash() != fs::path(argv[2]).u8string() || input.spec().kind != ReceiverKind::mesh ||
        frames.size() > 1024 || !cache.spec.physics)
        throw std::invalid_argument("Invalid clip, expected a direct mesh with matching digest");
    Job job = loadJob(cache.directory / "job.json");
    if (job.inputHash != cache.inputHash || job.colliderTriangles.size() != 1 ||
        job.triangles != input.mesh().sourceFaces || !job.spec.physics ||
        job.spec.physics->colliders.size() != 1)
        throw std::invalid_argument("Expected matching job with one body");
    const fs::path directory(argv[3]);
    if (!fs::create_directory(directory)) throw std::runtime_error("Choose an absent directory");
    const double setup = std::chrono::duration<double>(Clock::now() - start).count();
    std::deque<std::future<Json>> pending;
    Json rows = Json::array();
    for (std::size_t i = 0; i < frames.size(); ++i)
    {
        pending.push_back(
            std::async(std::launch::async, [&, i] { return measure(input, job, i, directory); }));
        if (pending.size() >= static_cast<std::size_t>(workers))
        {
            rows.push_back(pending.front().get());
            pending.pop_front();
        }
    }
    for (auto& task : pending)
        rows.push_back(task.get());
    Json report = {{"version", 1},
                   {"threads", workers},
                   {"snapshotSha256", input.hash()},
                   {"setupSeconds", setup},
                   {"totalSeconds", std::chrono::duration<double>(Clock::now() - start).count()},
                   {"frames", std::move(rows)}};
    std::ofstream out(directory / "fit.json");
    out << report.dump(2) << "\n";
    out.close();
    if (!out) throw std::runtime_error("Cannot save fit measurement");
    std::cout << frames.size() << " frames, " << report.at("totalSeconds") << " seconds\n";
    return 0;
}
catch (const std::exception& error)
{
    std::cerr << error.what() << '\n';
    return 1;
}

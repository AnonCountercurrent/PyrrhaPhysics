#include "substep_projection.h"
#include "fit_spec.h"
#include "sweep_report.h"

#include <pyrrha/bake_job.h>
#include <pyrrha/fit_clip.h>
#include <pyrrha/fit_package.h>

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
using fitSpec::require;
constexpr double radius = .0015;

struct Keys
{
    const FitSample a, b;
    const Positions previous, next;
    Keys(const FitClip& clip, int frame)
        : a(clip.sample(frame)), b(clip.sample(frame + 1)),
          previous(frame == clip.info().first ? Positions{} : clip.sample(frame - 1).fitted),
          next(frame + 1 == clip.info().last ? Positions{} : clip.sample(frame + 2).fitted)
    {
    }

    Positions cubic(double t) const
    {
        if (t == 0.) return a.fitted;
        if (t == 1.) return b.fitted;
        Positions x(a.fitted.size());
        for (std::size_t i = 0; i < x.size(); ++i)
        {
            double u = a.fitted[i], v = b.fitted[i];
            double f = previous.empty() ? v - u : .5 * (v - previous[i]);
            double g = next.empty() ? v - u : .5 * (next[i] - u);
            x[i] = static_cast<float>((1 - t) * (1 - t) * ((1 + 2 * t) * u + t * f) +
                                      t * t * ((3 - 2 * t) * v + (t - 1) * g));
        }
        return x;
    }
};

Positions linear(const Positions& a, const Positions& b, double t)
{
    if (t == 0.) return a;
    if (t == 1.) return b;
    Positions x(a.size());
    for (std::size_t i = 0; i < x.size(); ++i)
        x[i] = static_cast<float>((1. - t) * a[i] + t * b[i]);
    return x;
}

struct Record
{
    Json data = Json::array();
    std::vector<Positions> output;
    bool pass = true;
};

struct Inputs
{
    const FitClip& clip;
    const BakeLayout& mesh;
    const Job& job;
    const Json& doc;
    GuardSettings guard;
    SweepOptions options;
    double cushion;
};

Json limits(const PoseLimits& m)
{
    return {{"body", m.obstacles.at(0).distance * 1000},
            {"self", m.self.distance * 1000},
            {"movement", m.movement * 1000},
            {"area", m.minimumProjectedArea},
            {"shortest", m.minimumBindEdge},
            {"longest", m.maximumBindEdge}};
}

Record segment(const Inputs& input, int frame)
{
    const auto& config = input.options;
    const auto& job = input.job;
    const auto& faces = input.mesh.receiverFaces;
    const auto& other = job.colliderTriangles[0];
    const auto& bind = input.mesh.receiverBind;
    const int steps = job.spec.physics->substeps;
    const auto start = std::uint64_t(std::int64_t(frame) - job.spec.start) * steps;
    Keys keys(input.clip, frame);
    const auto& index = input.doc.at("frames");
    auto verify = [&](int at, std::uint64_t step, const Positions& points) {
        const auto& target = index.at(at - input.clip.info().first).at("targets").at(0);
        require(target.at("step") == step && target.at("targetSha256") == fitPointsDigest(points),
                "Wrong collision sample");
    };

    Record record;
    auto body = motionSample(job, start);
    verify(frame, start, body);
    Positions raw = keys.a.fitted, cubic = raw, repaired = raw;
    for (int j = 1; j <= steps; ++j)
    {
        const double t = double(j) / steps;
        auto next = motionSample(job, start + j);
        LinearSurface obstacle{body, next, other};
        const auto base = linear(keys.a.original, keys.b.original, t);
        const auto line = linear(keys.a.fitted, keys.b.fitted, t);
        const auto arc = keys.cubic(t);
        Json row = {{"frame", frame},
                    {"step", start + j},
                    {"substep", j},
                    {"targetSha256", fitPointsDigest(next)},
                    {"baseSha256", fitPointsDigest(base)}};
        const std::vector<SurfaceView> targets{{next, other}};
        const SurfaceView skin{base, faces};
        auto inspect = [&](const char* name, const Positions& a, const Positions& b) {
            LinearSurface path{a, b, faces};
            auto s = sweptSelfDistance(path, config), w = sweptDistance(path, obstacle, config);
            const auto offset = trackingError(line, b);
            row[name] = {{"self", trial::sweepReport(s, config.clearance)},
                         {"body", trial::sweepReport(w, config.clearance)},
                         {"mm", offset.distance * 1000},
                         {"vertex", offset.vertex},
                         {"sha256", fitPointsDigest(b)}};
            return std::min(s.lower, w.lower);
        };
        auto diagnostic = [&](const char* name, const Positions& x) {
            try
            {
                row[name]["limits"] = limits(checkPose(skin, bind, x, targets, input.guard));
            }
            catch (const std::runtime_error& e)
            {
                row[name]["failure"] = e.what();
            }
        };
        require(inspect("linear", raw, line) > 0, "Cannot repair from a possible intersection");
        diagnostic("linear", line);
        inspect("cubic", cubic, arc);
        diagnostic("cubic", arc);
        Positions update = line;
        if (j != steps)
        {
            try
            {
                auto out = trial::project(skin, bind, line, targets, input.guard, input.cushion, radius);
                update = std::move(out.points);
                row["adjust"] = {
                    {"passes", out.passes}, {"changed", out.changed}, {"limits", limits(out.verified)}};
            }
            catch (const std::runtime_error& e)
            {
                record.pass = false;
                row["failure"] = e.what();
            }
        }
        else
        {
            verify(frame + 1, start + j, next);
            require(!row["linear"].contains("failure") && update == keys.b.fitted, "Integer frame changed");
        }
        if (inspect("repaired", repaired, update) < config.clearance) record.pass = false;
        record.data.push_back(std::move(row));
        record.output.push_back(update);
        raw = line;
        cubic = arc;
        repaired = std::move(update);
        body.swap(next);
    }
    return record;
}
Json run(const fs::path& project, const std::string& key, const std::string& sha, SweepOptions options,
         double cushion, const fs::path& directory)
{
    FitClip clip(project, key, sha);
    const auto& m = clip.info();
    require(m.accepted && m.first < m.last, "Expected a verified clip with two or more frames");
    const auto doc = Json::parse(clip.metadata());
    BakeInput input(project / "data/pyrrha/bakes" / m.snapshotId / "snapshot.json");
    const auto info = Json::parse(input.description());
    require(m.snapshotHash == input.hash() && info.at("source") == doc.at("source") &&
                info.at("receiver") == doc.at("receiver") && doc.at("request").at("clearanceMm") == 1.,
            "Incompatible receiver, snapshot or clearance");
    auto job = loadJob(input.cache().directory / "job.json");
    require(job.inputHash == m.inputHash && job.spec.physics && job.spec.physics->colliders.size() == 1 &&
                job.triangles == input.mesh().sourceFaces,
            "Different physical inputs");
    require(std::int64_t(m.last) - m.first <= 500 && job.spec.physics->substeps <= 16 &&
                m.vertices * 12ull * job.spec.physics->substeps * (m.last - m.first) <= (512ull << 20),
            "Study clip too large");
    Inputs state{clip,    input.mesh(), job, doc, fitSpec::clipSettings(doc.at("request")).pose.guard,
                 options, cushion};
    std::vector<Positions> points;
    points.push_back(clip.sample(m.first).fitted);
    bool accepted = true;
    const auto start = Clock::now();
    Json frames = Json::array();
    std::deque<std::future<Record>> pending;
    auto consume = [&] {
        auto values = pending.front().get();
        pending.pop_front();
        accepted = accepted && values.pass;
        for (auto& x : values.output)
            points.push_back(std::move(x));
        for (auto& row : values.data)
            frames.push_back(std::move(row));
    };
    for (int frame = m.first; frame < m.last; ++frame)
    {
        pending.push_back(std::async(std::launch::async, [&, frame] {
            try
            {
                return segment(state, frame);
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
    require(FitClip(project, key, sha).metadata() == clip.metadata() &&
                loadJob(input.cache().directory / "job.json").inputHash == job.inputHash,
            "Changed clip source");
    require(fs::create_directory(directory), "Choose a fresh study folder");
    if (accepted)
    {
        std::ofstream out(directory / "samples.f32", std::ios::binary);
        for (const auto& p : points)
            out.write(reinterpret_cast<const char*>(p.data()), p.size() * sizeof(float));
        out.close();
        require(out.good(), "Cannot save trial substeps");
    }
    return {{"id", key},
            {"accepted", accepted},
            {"capMm", radius * 1000},
            {"cushionMm", cushion * 1000},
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
    require(argc == 7, "SubstepStudy project id sha256 standard|fine cushion-microns new-folder");
    const auto mode = fs::path(argv[4]).u8string();
    require(mode == "standard" || mode == "fine", "Expected standard or fine precision");
    SweepOptions options;
    if (mode == "fine")
    {
        options.tolerance = 1.e-7;
        options.maxDepth = 20;
    }
    const auto t0 = Clock::now();
    const fs::path directory(argv[6]);
    const auto cushion = std::stod(argv[5]) * 1.e-6;
    require(cushion > 0 && cushion < .0002, "Invalid substep cushion");
    Json report = run(fs::canonical(argv[1]), fs::path(argv[2]).u8string(), fs::path(argv[3]).u8string(),
                      options, cushion, directory);
    report["totalSeconds"] = std::chrono::duration<double>(Clock::now() - t0).count();
    std::ofstream stream(directory / "samples.json", std::ios::binary);
    stream << report.dump() << "\n";
    stream.close();
    require(stream.good(), "Cannot write sweep results");
    std::cout << directory.filename().u8string() << " " << report.at("intervals").size()
              << " substeps, accepted " << report.at("accepted") << " in " << report.at("totalSeconds")
              << " seconds\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

#include "trajectory.h"
#include "fit_io.h"
#include "substep.h"
#include <pyrrha/sweep.h>
#include <algorithm>
#include <cstring>
#include <cmath>

namespace pyrrha::fit
{
namespace
{
using fitSpec::require;
Positions linear(const Positions& a, const Positions& b, double t)
{
    if (t == 1.) return b;
    Positions x(a.size());
    for (std::size_t i = 0; i < x.size(); ++i)
        x[i] = static_cast<float>((1. - t) * a[i] + t * b[i]);
    return x;
}

struct Targets
{
    std::vector<Positions> values;
    std::vector<SurfaceView> surfaces;
    Json hashes = Json::array();

    Targets(const Job& job, std::uint64_t step)
    {
        if (!job.spec.hasMotion()) return;
        const auto combined = motionSample(job, step);
        auto cursor = combined.begin();
        const auto& list = job.spec.physics->colliders;
        values.reserve(list.size());
        for (const auto& config : list)
        {
            const auto end = cursor + 3ull * config.vertices;
            values.emplace_back(cursor, end);
            surfaces.push_back({values.back(), job.colliderTriangles.at(surfaces.size())});
            hashes.push_back(fitFiles::digest(values.back()));
            cursor = end;
        }
        require(cursor == combined.end(), "Invalid motion target sample");
    }
};

// The uncorrected track must stay separated. The corrected, stored path
// must meet the requested distance on the entire substep.
Json trace(const Indices& faces, const Positions& a, const Positions& b, const Targets& from,
           const Targets& to, double gap, bool before, const Checkpoint& check)
{
    const SweepOptions options{gap, 1.e-7, 20};
    const LinearSurface receiver{a, b, faces};
    auto inspect = [&](const SweepResult& r, const std::string& what) {
        if (before ? r.lower <= 0. : !r.safe(gap))
            throw std::runtime_error((before ? "Possible crossing in linear candidate, "
                                             : "Insufficient or unresolved corrected clearance, ") +
                                     what + ", receiver face " + std::to_string(r.observed.firstFace) +
                                     ", other face " + std::to_string(r.observed.secondFace) +
                                     ", lower bound mm " + std::to_string(1000 * r.lower));
        return 1000 * r.lower;
    };
    const auto self = sweptSelfDistance(receiver, options, check);
    const double selfLower = inspect(self, "self");
    auto targets = Json::array();
    for (std::size_t i = 0; i < from.surfaces.size(); ++i)
    {
        LinearSurface body{from.values[i], to.values.at(i), from.surfaces[i].triangles};
        targets.push_back(
            inspect(sweptDistance(receiver, body, options, check), "body " + std::to_string(i)));
    }
    return {{"selfLowerMm", selfLower},
            {"targetLowerMm", std::move(targets)},
            {"minimumAreaRatio", self.minProjectedArea}};
}
}

Trajectory::Trajectory(const Prepared& source, const fitSpec::ClipSettings& settings, const FitClip* replay,
                       fitFiles::ClipWriter* output)
    : input(source), config(settings), saved(replay), writer(output)
{
    require(input.job().spec.physics.has_value(), "Motion requires a physical result");
    steps = input.job().spec.physics->substeps;
    fitSpec::clipSize(config.count(), input.layout().receiverBind.size() / 3, steps);
    if (saved) require(saved->info().substeps == steps, "Different fit substep count");
}

void Trajectory::segment(int frame, const FrameFit& a, const FrameFit& b, const Checkpoint& check)
{
    const auto& job = input.job();
    const auto& mesh = input.layout();
    const auto& faces = mesh.receiverFaces;
    const auto& guard = config.pose.guard;
    const auto start = std::uint64_t(std::int64_t(frame) - job.spec.start) * steps;
    auto from = std::make_unique<Targets>(job, start);
    Positions raw = a.fitted, previous = a.fitted;
    for (int j = 1; j <= steps; ++j)
    {
        check();
        try
        {
            auto next = std::make_unique<Targets>(job, start + j);
            const double t = double(j) / steps;
            auto line = linear(a.fitted, b.fitted, t);
            const auto skin = linear(a.original, b.original, t);
            auto before = trace(faces, raw, line, *from, *next, guard.clearance, true, check);
            substep::Repair r;
            const auto number = records.size() + 1;
            if (j < steps)
            {
                r = substep::project({skin, faces}, mesh.receiverBind, line, next->surfaces, guard, .000027,
                                     config.correction, check);
            }
            else
                r.points = b.fitted;
            auto after = trace(faces, previous, r.points, *from, *next, guard.clearance, false, check);
            if (j < steps)
            {
                if (writer) writer->interior(r.points);
                if (saved && saved->info().accepted)
                {
                    auto old = saved->knot(number);
                    require(old.size() == r.points.size() &&
                                std::memcmp(old.data(), r.points.data(), old.size() * sizeof(float)) == 0,
                            "Fit substep differs on replay");
                }
            }
            Json row = {{"index", number},
                        {"step", start + j},
                        {"frame", frame},
                        {"substep", j},
                        {"targetSha256", std::move(next->hashes)},
                        {"originalSha256", fitFiles::digest(skin)},
                        {"fittedSha256", fitFiles::digest(r.points)},
                        {"linear", std::move(before)},
                        {"checked", std::move(after)},
                        {"changed", r.changed},
                        {"passes", r.passes},
                        {"correctionMm", r.correction.distance * 1000},
                        {"vertex", r.correction.vertex}};
            bytes += row.dump().size() + 1;
            require(bytes <= (32ull << 20), "Motion index too large");
            records.push_back(std::move(row));
            raw = std::move(line);
            previous = std::move(r.points);
            from = std::move(next);
        }
        catch (const std::exception& e)
        {
            throw std::runtime_error("Interval from frame " + std::to_string(frame) + ", substep " +
                                     std::to_string(j) + " of " + std::to_string(steps) + ": " + e.what());
        }
    }
}

void Trajectory::finish(Json& doc, bool accepted)
{
    if (accepted) require(records.size() == (config.count() - 1) * steps, "Incomplete fit trajectory");
    doc["trajectory"] = fitSpec::trajectory(steps);
    if (accepted)
        doc["intervals"] = std::move(records);
    else
        doc["intervals"] = nullptr;
}
}

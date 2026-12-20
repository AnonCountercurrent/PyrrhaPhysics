// Static measurement and optional repair of a single predicted test surface.
// Invalid starts are recorded and never treated as a usable fallback.
#include "mesh_io.h"
#include "pose_guard_internal.h"
#include "guard_proximity.h"

#include <nlohmann/json.hpp>

#include <chrono>
#include <iostream>

namespace
{
using namespace fixture;
using namespace pyrrha::fitting::guard;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;

Json pairValue(const Clearance& value)
{
    if (!std::isfinite(value.distance)) return nullptr;
    return {{"mm", 1000 * value.distance}, {"a", value.firstFace}, {"b", value.secondFace}};
}

Json audit(const Topology& mesh, const Positions& original, const Positions& points,
           const SurfaceTree& body, const GuardSettings& limits)
{
    SurfaceView surface{points, mesh.faces};
    SurfaceTree tree(surface);
    auto gap = tree.distanceTo(body);
    Clearance self;
    double best = std::numeric_limits<double>::infinity(), area = best, shortest = best, longest = 0.;
    std::size_t face = 0, reversed = 0, badArea = 0, badEdge = 0;
    for (std::size_t i = 0; i < mesh.faces.size() / 3; ++i)
    {
        Face f(surface, i);
        const double relative = dot(f.normal, mesh.scaledNormal[i]);
        if (relative < area)
        {
            area = relative;
            face = i;
        }
        if (relative <= 0.) ++reversed;
        if (relative < mesh.minimumArea[i]) ++badArea;
        tree.visitClosest(Box(f), best, [&](std::size_t j, const Face& g, double& bound) {
            if (j <= i || mesh.adjacent(i, j)) return;
            double d = distance2(f, g);
            if (d < bound)
            {
                bound = d;
                self = {std::sqrt(d), i, j};
            }
        });
    }
    for (const auto& e : mesh.edges)
    {
        double length = std::sqrt(squared(point(points, e.a) - point(points, e.b)));
        shortest = std::min(shortest, length / e.rest);
        longest = std::max(longest, length / e.rest);
        if (length < e.low || length > e.high) ++badEdge;
    }
    const auto peak = trackingError(original, points);
    const bool ok = gap.distance >= limits.clearance && self.distance >= limits.clearance && badArea == 0 &&
                    badEdge == 0 && peak.distance <= limits.budget;
    return {{"ok", ok},
            {"body", pairValue(gap)},
            {"self", pairValue(self)},
            {"reversed", reversed},
            {"area", area},
            {"areaFace", face},
            {"badAreas", badArea},
            {"badEdges", badEdge},
            {"minEdge", shortest},
            {"maxEdge", longest},
            {"movementMm", peak.distance * 1000},
            {"vertex", peak.vertex}};
}

double seconds(Clock::time_point begin)
{
    return std::chrono::duration<double>(Clock::now() - begin).count();
}
}

int wmain(int argc, wchar_t** argv)
try
{
    if (argc != 4 || fs::exists(argv[2]))
        throw std::runtime_error("MeasureTarget input.bin new-result.bin check|project|profile");
    const auto option = std::wstring(argv[3]);
    if (option != L"check" && option != L"project" && option != L"profile" && option != L"axes" &&
        option != L"pairs" && option != L"wide" && option != L"ordered" && option != L"api")
        throw std::runtime_error("Invalid mode");
    std::ifstream file(argv[1], std::ios::binary);
    Mesh skin(file), body(file);
    auto bind = readVector<float>(file, skin.points.size());
    auto goal = readVector<float>(file, skin.points.size());
    if (file.peek() != EOF) throw std::runtime_error("Unexpected input data");
    validateSurface(skin.points, skin.faces);
    validateSurface(body.points, body.faces);
    validateSurface(bind, skin.faces);
    validateSurface(goal, skin.faces);
    GuardSettings limits;
    limits.budget = .120;
    const auto t = Clock::now();
    Topology mesh(skin.view(), bind, limits);
    SurfaceTree obstacle(body.view());
    auto original = audit(mesh, skin.points, skin.points, obstacle, limits);
    auto raw = audit(mesh, skin.points, goal, obstacle, limits);
    Json doc = {{"skin", original}, {"goal", raw}, {"inspection", seconds(t)},
                {"projection", 0.}, {"steps", 0},  {"final", nullptr},
                {"error", ""}};
    Positions result;
    const bool safe = original.at("ok").get<bool>();
    const std::vector<SurfaceView> bodies{body.view()};
    if (option == L"api")
    {
        auto begin = Clock::now();
        try
        {
            auto output = projectPose(skin.view(), bind, goal, bodies, limits);
            if (!safe || output.adjusted() == raw.at("ok").get<bool>())
                throw std::logic_error("Unexpected projection decision");
            doc["status"] = output.adjusted() ? "adjusted" : "unchanged";
            doc["steps"] = output.steps;
            doc["reason"] = output.firstViolation;
            doc["correctionMm"] = output.correction.distance * 1000;
            result = std::move(output.positions);
        }
        catch (const std::runtime_error& e)
        {
            if (safe) throw;
            doc["status"] = "invalid-start";
            doc["error"] = e.what();
        }
        doc["projection"] = seconds(begin);
    }
    else if (!safe)
        doc["status"] = "invalid-start";
    else if (raw.at("ok").get<bool>())
    {
        result = goal;
        doc["status"] = "unchanged";
    }
    else if (option == L"check")
        doc["status"] = "invalid-target";
    else
    {
        auto begin = Clock::now();
        PoseFit report;
        try
        {
            Timing timing;
            timing.bounded = option != L"profile";
            timing.cache.ordered = option == L"ordered";
            timing.cache.reuse = option == L"pairs" || option == L"wide" || timing.cache.ordered;
            timing.cache.extra = option == L"wide" || timing.cache.ordered ? .005 : .0019;
            Strategy* plan = option == L"project" ? nullptr : &timing;
            result = fitting::restrictTarget(skin.view(), bind, goal, bodies, limits, report, {}, plan);
            if (plan) doc["timing"] = timing.summary();
            doc["status"] = "adjusted";
            doc["steps"] = report.steps;
        }
        catch (const std::runtime_error& e)
        {
            doc["status"] = "failed";
            doc["error"] = e.what();
            result.clear();
        }
        doc["projection"] = seconds(begin);
    }
    if (!result.empty())
    {
        auto begin = Clock::now();
        checkPose(skin.view(), bind, skin.points, bodies, limits);
        checkPose(skin.view(), bind, result, bodies, limits);
        doc["final"] = result == goal ? raw : audit(mesh, skin.points, result, obstacle, limits);
        if (!doc["final"]["ok"].get<bool>()) throw std::runtime_error("Contradictory final check");
        doc["recheck"] = seconds(begin);
        std::ofstream out(argv[2], std::ios::binary);
        write(out, result);
        out.close();
        if (!out) throw std::runtime_error("Incomplete result");
    }
    std::cout << doc.dump() << '\n';
    return 0;
}
catch (const std::exception& error)
{
    std::cerr << error.what() << '\n';
    return 1;
}

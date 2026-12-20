#include "support.h"
#include <pyrrha/layers.h>
#include <pyrrha/drives.h>
#include <pyrrha/contact_cache.h>
#include <pyrrha/contact_failure.h>

#include <iostream>
#include <map>
#include <string>

namespace
{
using namespace test_support;

constexpr int total = 216;
constexpr double rate = 180;

struct Patch
{
    const std::string id;
    physics::Sheet mesh;
    double force;
};

Patch inner()
{
    return {"inner", panel(9, 9, .012, -.048, -.048, 0), .35};
}

Patch outer()
{
    return {"outer", panel(7, 7, .010, -.02763, -.03183, .024), .65};
}

void sample(const Patch& patch, int index, bool up, bool tilt, DriveSample& values)
{
    const bool moving = (patch.id == "inner") == up;
    const double u = ease(index, 18, 102) - ease(index, 132, 204);
    values.strengths.push_back(static_cast<float>(patch.force));
    for (std::size_t j = 0; j < patch.mesh.rest.size(); j += 3)
    {
        const auto* p = &patch.mesh.rest[j];
        double dy = 0;
        if (moving) dy = u * ((up ? .036 : -.036) + (tilt ? .08 * p[0] : 0.));
        values.targets.insert(values.targets.end(), {p[0], float(p[1] + dy), p[2]});
    }
}

void write(const fs::path& directory, const std::string& name, bool separate = false,
           const std::string& id = {}, const std::wstring& fixture = {})
{
    Spec spec;
    spec.jobId = id.empty() ? name : id;
    const bool fail = fixture == L"miss" || fixture == L"missOuter";
    const bool body = fixture == L"shared" || fail;
    spec.clothId = separate ? (name == "quiet" ? "inner" : "outer") : "two-disconnected-sheets";
    spec.backend = "uipc.cuda";
    spec.start = 0;
    spec.vertices = 0;
    auto& options = spec.physics.emplace();
    options.restFrame = 0;
    options.gravityY = 0;
    options.selfContact = name != "pass" && name != "passUp";
    options.substeps = (body || name == "film") ? 6 : 1;
    spec.fps = rate / options.substeps;
    spec.end = total / options.substeps;
    if (name == "mas" || fixture == L"shared") options.preconditioner = Preconditioner::mas;
    const bool up = name == "up" || name == "passUp";
    const bool tilt = name != "flat";
    std::vector<Patch> pieces;
    if (name == "reverse") pieces.push_back(outer());
    if (name != "alone") pieces.push_back(inner());
    if (name != "reverse" && name != "quiet") pieces.push_back(outer());
    // Channels stay in stable ID order even when vertex blocks are reversed.
    std::map<std::string, unsigned> offsets;
    Positions initial;
    Indices triangles;
    for (const auto& part : pieces)
    {
        offsets.emplace(part.id, spec.vertices);
        initial.insert(initial.end(), part.mesh.rest.begin(), part.mesh.rest.end());
        for (auto v : part.mesh.triangles)
            triangles.push_back(spec.vertices + v);
        spec.vertices += static_cast<unsigned>(part.mesh.rest.size() / 3);
    }
    std::vector<const Patch*> channels;
    for (const auto& part : pieces)
        channels.push_back(&part);
    std::sort(channels.begin(), channels.end(), [](auto a, auto b) { return a->id < b->id; });
    DriveMap map;
    for (auto p : channels)
    {
        const unsigned size = static_cast<unsigned>(p->mesh.rest.size() / 3);
        options.drives.push_back({p->id, p->id == "outer" ? "grab" : "attach", 0, size});
        for (unsigned i = 0; i < size; ++i)
        {
            map.vertices.push_back(offsets.at(p->id) + i);
            map.weights.push_back(1);
        }
    }
    auto surface = panel(5, 5, .05, -.1, -.1, fixture == L"missOuter" ? .064 : -.04);
    std::vector<Indices> geometry;
    if (body)
    {
        geometry.emplace_back(surface.triangles);
        options.colliders.push_back({"shared-body", 25, 32, topologyHash(25, surface.triangles)});
        if (fail) options.colliders.back().strength = .1;
    }
    Capture out(directory / spec.jobId, spec, triangles, geometry, map);
    for (int step = 0; step <= total; ++step)
    {
        if (step % options.substeps == 0) out.append(initial);
        DriveSample aims;
        for (auto p : channels)
            sample(*p, step, up, tilt, aims);
        out.appendDrives(aims);
        if (body)
        {
            auto samples = surface.rest;
            const auto dy = fail ? (step >= 11 ? .007 : 0.) : .002 * ease(step, 25, 80);
            for (std::size_t i = 1; i < samples.size(); i += 3)
                samples[i] += float(dy);
            out.appendMotion(samples);
        }
    }
    auto job = out.finish();
    if (loadJob(job.directory / "job.json").inputHash != job.inputHash)
        throw std::runtime_error("Mismatched layer capture");
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if (argc != 3) return 1;
        const std::wstring mode(argv[1]);
        const fs::path path(argv[2]);
        if (mode == L"create")
        {
            for (auto name : {"press", "repeat", "reverse", "film", "flat", "up", "pass", "passUp", "alone",
                              "quiet", "mas"})
                write(path, name);
        }
        else if (mode == L"members" || mode == L"shared" || mode == L"miss" || mode == L"missOuter")
        {
            write(path, "quiet", true, std::string(32, 'b'), mode);
            write(path, "alone", true, std::string(32, 'a'), mode);
            if (mode == L"members") write(path, "press");
        }
        else if (mode == L"failure")
        {
            auto result = readContactFailure(path / "job.json");
            if (result.measurements.size() != 1 || !result.measurements[0].missed())
                throw std::runtime_error("Missing contact failure");
            std::cout << result.report << "\n";
        }
        else if (mode == L"pair")
        {
            write(path, "quiet", true);
            write(path, "alone", true);
            write(path, "press");
            const auto a = path / "quiet" / "job.json", b = path / "alone" / "job.json";
            auto joint = prepareLayers({b, a}, path / "coupled");
            auto verified = verifyLayers({a, b}, path / "coupled");
            if (joint.simulation.inputHash != verified.simulation.inputHash)
                throw std::runtime_error("Changed pair");
            // Independently build the two-block reference, then normalize only
            // the two internal channel labels before comparing all input bytes.
            auto manual = loadJob(path / "press" / "job.json");
            auto spec = manual.spec;
            spec.physics->drives.at(0).id = "layer0_000";
            spec.physics->drives.at(1).id = "layer1_000";
            Capture copy(spec, manual.triangles, {}, manual.driveMap);
            DriveReader reader(manual);
            for (int i = 0; i <= total; ++i)
            {
                DriveSample targets;
                reader.read(i, targets);
                copy.append(inputFrame(manual, i));
                copy.appendDrives(targets);
            }
            if (copy.finish().inputHash != joint.simulation.inputHash)
                throw std::runtime_error("Manual and assembled input differ");
            std::cout << joint.simulation.inputHash << "\n";
        }
        else if (mode == L"verify")
        {
            const auto actual = loadResult(path / "result.json");
            const auto request = loadJob(path / "job.json");
            if (actual.inputHash != request.inputHash || actual.topologyHash != request.topologyHash)
                throw std::runtime_error("Wrong result identity");
            if (actual.spec.hasMotion())
            {
                ContactCache bodies(actual);
                for (int f = actual.spec.start; f <= actual.spec.end; ++f)
                {
                    auto samples = bodies.read(f);
                    auto desired =
                        motionSample(request, (f - actual.spec.start) * actual.spec.physics->substeps);
                    if (samples.size() != 1 || samples[0].target != desired ||
                        trackingError(desired, samples[0].observed).distance > contactTrackingLimit)
                        throw std::runtime_error("Incorrect shared contact stream");
                }
            }
        }
        else
            return 1;
        return 0;
    }
    catch (const std::exception& error)
    {
        std::cerr << error.what() << '\n';
        return 1;
    }
}

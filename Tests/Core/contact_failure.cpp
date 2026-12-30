// CPU fixtures exercise the same contact gate as the CUDA worker.
#include "contacts.h"
#include "solve.h"
#include "../Physics/support.h"
#include <pyrrha/contact_failure.h>
#include <cmath>
#include <iostream>
#include <stdexcept>

// Reuse and overwrite the same buffers as the engine does. In the failure
// case the next advance throws before delivering its own sample.
namespace pyrrha::physics
{
Runtime simulate(const fs::path&, const fs::path& workspace, const Sheet& sheet, double, int steps,
                 const OnStep& onStep, const Checkpoint&, const std::vector<Body>& bodies,
                 const Drive& drive, const Environment&)
{
    const auto run = workspace.parent_path().filename();
    const bool fail = run == "early";
    auto xyz = sheet.rest;
    std::vector<ContactFrame> frames(1);
    DriveField goals;
    for(int i = 1; i <= steps; ++i)
    {
        goals.reset(xyz.size()/3);
        drive(i,goals);
        xyz[0] = .0001f*i;
        auto& frame = frames.front();
        frame.observed = frame.target = bodies.at(0).target(i);
        if(fail && i == 2) frame.observed[1] += .001f;
        if((fail || run == "layer-first") && i == 3) throw std::runtime_error("Later engine failure");
        onStep({i,1,.01*i,frames,goals},xyz);
        if(run == "short" && i == 2) return {};
    }
    return {};
}
}

namespace
{
using namespace pyrrha;

void expect(bool value)
{
    if (!value) throw std::runtime_error("Contact failure contract not satisfied");
}

const Indices faces{0, 1, 2, 3, 4, 5};

Positions fabric(float a, float b)
{
    return {0, 0, a, .04f, 0, a, 0, .04f, a, .10f, 0, b, .14f, 0, b, .10f, .04f, b};
}

Positions inset(Positions points, bool enabled)
{
    if (enabled)
    {
        for (std::size_t i = 0; i < points.size(); i += 3)
        {
            float base = i < 9 ? 0.f : .1f;
            points[i] = base + .005f + (points[i] - base) * .5f;
            points[i + 1] = .005f + points[i + 1] * .5f;
        }
    }
    return points;
}

Job capture(const fs::path& directory, bool gap)
{
    Spec s;
    s.backend = "uipc.cuda";
    s.jobId = directory.filename().u8string();
    s.clothId = "test-cloth";
    s.start = -2;
    s.end = 0;
    s.vertices = 6;
    auto& p = s.physics.emplace();
    p.restFrame = s.start;
    p.fixed = {0};
    p.substeps = 4;
    p.selfContact = !gap;
    const auto hash = topologyHash(6, faces);
    p.colliders = {{"A", 6, 2, hash}, {"B", 6, 2, hash}};
    Capture writer(directory, s, faces, {faces, faces});
    for (int i = s.start; i <= s.end; ++i)
        writer.append(fabric(0, 0));
    for (int step = 0; step <= 8; ++step)
    {
        auto target = inset(fabric(-.2f, -.2f), gap);
        const float z = step == 3 ? .05f : .08f;
        auto upper = inset(fabric(z, z), gap);
        target.insert(target.end(), upper.begin(), upper.end());
        writer.appendMotion(target);
    }
    writer.finish();
    return loadJob(directory / "job.json");
}

void overlappingChecks(const fs::path& path, bool fail, bool layers = false)
{
    const auto cloth = test_support::panel(64,64,.01,0,0,.05);
    const auto floor = test_support::panel(2,2,1,0,0,0);
    Spec spec;
    spec.backend = "uipc.cuda";
    spec.jobId = path.filename().u8string();
    spec.clothId = "test-cloth";
    spec.vertices = 4096;
    spec.end = 3;
    auto& p = spec.physics.emplace();
    p.substeps = 3;
    p.colliders = {{"floor",4,2,topologyHash(4,floor.triangles)}};
    p.drives = {{"hand","grab",1,1}};
    Capture capture(path,spec,cloth.triangles,{floor.triangles},{{0},{1}});
    for(int i = 0; i <= 6; ++i)
    {
        if(i%3 == 0) capture.append(cloth.rest);
        auto target = floor.rest;
        target[1] = -.001f*i;
        capture.appendMotion(target);
        capture.appendDrives({{1},{.0001f*i,.05f,0}});
    }
    auto job = capture.finish();
    unsigned frames = 0;
    std::vector<int> checked;
    backend::Intermediate between;
    if(layers)
        between = [&](int step, const Positions& xyz, const std::vector<ContactFrame>& bodies) {
            expect(xyz.at(0) == .0001f*step && bodies.at(0).target.at(1) == -.001f*step);
            checked.push_back(step);
            if(step == 2 && path.filename() == "layer-first") throw std::runtime_error("First gap");
        };
    try
    {
        const auto timing = backend::solve(job,{},path,backend::settings(job),
                       [&](const Positions&,const std::vector<ContactFrame>&) { ++frames; },{},between);
        expect(!fail && frames == 3 && timing.overlapSteps == 4);
        expect(timing.slowestStep == 6 && timing.slowestFrame == 3);
        expect(std::abs(timing.frameP95-.1455) < 1e-10 && std::abs(timing.framePeak-.15) < 1e-10);
        if(layers) expect(checked == std::vector<int>{1,2,4,5});
    }
    catch(const std::runtime_error& e)
    {
        if(!fail) throw;
        if(layers)
        {
            expect(checked == std::vector<int>{1,2} && frames == 1);
            const auto expected = path.filename() == "short" ? "Incomplete simulation steps" : "First gap";
            expect(std::string(e.what()) == expected);
            return;
        }
        expect(frames == 1 && std::string(e.what()).find("Collider floor, step 2 ") == 0);
        writeStatus(path,"failed",frames,spec.frames(),e.what());
        auto failure = readContactFailure(path/"job.json");
        expect(failure.fabric[0] == .0002f && failure.bodies[0].target[1] == -.002f);
    }
}

void sample(const fs::path& path, const std::string& mode)
{
    const bool gap = mode == "gap";
    auto job = capture(path, gap);
    physics::Sheet sheet;
    sheet.rest = fabric(0, 0);
    sheet.fixed = {0};
    sheet.triangles = faces;
    auto folder = path;
    if (mode == "replay")
    {
        folder /= "replay";
        fs::create_directory(folder);
    }
    backend::Contacts check(job, sheet, folder, {});
    const auto target = inset(fabric(.05f, .05f), gap);
    auto a = inset(fabric(-.20f, -.20f), gap);
    auto actual = fabric(.0504f, .04996f);
    auto cloth = fabric(.0492f, .0489f);
    cloth[2] = 0; // pin
    if (mode == "tracking" || mode == "both") actual = fabric(.0507f, .05f);
    if (mode == "tracking" || mode == "safe") cloth = fabric(0, 0);
    if (mode == "proxy")
    {
        cloth = fabric(.0488f, .0488f);
        cloth[2] = 0;
        actual = fabric(.0496f, .05f);
    }
    if (gap)
    {
        cloth = fabric(0, 0);
        actual = inset(fabric(.0507f, .05f), true);
    }
    const std::vector<ContactFrame> bodies{{a, a}, {target, actual}};
    if (mode == "blocked") fs::create_directory(path / "contact-failure.part");
    if (mode == "stale") std::ofstream(path / "contact-failure.bin") << "previous";
    if (mode == "cancel") std::ofstream(path / "cancel.request") << "stop";
    std::string error;
    try
    {
        check.verify(3, cloth, bodies);
    }
    catch (const std::exception& e)
    {
        error = e.what();
    }
    if (mode == "safe")
    {
        expect(error.empty() && !fs::exists(path / "contact-failure.bin"));
        expect(!saveContactFailure(job, 3, 1, cloth, bodies, "invented"));
        return;
    }
    expect(error.find("Collider B, step 3 (frame -1.250000): ") == 0);
    if (gap || mode == "tracking" || mode == "both")
        expect(error.find("tracking error") != std::string::npos);
    else
        expect(error.find("insufficient clearance") != std::string::npos);
    expect(!fs::exists(path / "result.json"));
    writeStatus(path, "failed", 1, 3, error);
    if (mode == "stale")
    {
        expect(fs::file_size(path / "contact-failure.bin") == 8);
        return;
    }
    if (mode == "blocked" || mode == "cancel" || mode == "replay")
    {
        expect(!fs::exists(path / "contact-failure.bin") && !fs::exists(folder / "contact-failure.bin"));
        return;
    }
    const auto result = readContactFailure(path / "job.json");
    expect(result.fabric == cloth && result.bodies.size() == 2 && result.bodies[1].target == target &&
           result.bodies[1].observed == actual);
    expect(!saveContactFailure(job, 3, 1, cloth, bodies, error));
}
}

int wmain(int argc, wchar_t** argv)
try
{
    expect(argc == 2);
    overlappingChecks(fs::path(argv[1]) / "overlap",false);
    overlappingChecks(fs::path(argv[1]) / "early",true);
    overlappingChecks(fs::path(argv[1]) / "layer-steps",false,true);
    overlappingChecks(fs::path(argv[1]) / "layer-first",true,true);
    overlappingChecks(fs::path(argv[1]) / "short",true,true);
    ContactMeasurement boundary{
        {contactTrackingLimit, 0}, {.001 - contactTolerance, 0, 0}, {.001, 0, 0}, .001};
    expect(!boundary.failed());
    for (const std::string mode :
         {"safe", "target", "copy", "tracking", "blocked", "cancel", "stale", "proxy", "both", "gap", "replay"})
    {
        std::cout << mode << std::endl;
        sample(fs::path(argv[1]) / mode, mode);
    }
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << std::endl;
    return 1;
}

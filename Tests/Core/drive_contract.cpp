#include "../Physics/support.h"
#include <pyrrha/drives.h>

#include <iostream>
#include <numeric>

namespace
{
using namespace pyrrha;
using test_support::panel;

void expect(bool ok)
{
    if(!ok) throw std::runtime_error("Unexpected drive contract result");
}

template<class F> void reject(F f)
{
    try { f(); }
    catch(const std::exception&) { return; }
    throw std::runtime_error("Expected invalid drive data to be rejected");
}

float ramp(int step, int begin, int end)
{
    return std::clamp(float(step - begin) / (end - begin), 0.f, 1.f);
}

void capture(const fs::path& root, bool contact)
{
    auto sheet = panel(7, 7, 0.02, 0, 0, 0.3);
    auto base = panel(7, 7, 0.08, -0.18, -0.18, 0.18);
    Spec spec;
    spec.jobId = contact ? "supported" : "driven";
    spec.clothId = "cloth";
    spec.backend = "uipc.cuda";
    spec.vertices = 49;
    spec.start = 0;
    spec.end = 23;
    spec.fps = 30;
    auto& p = spec.physics.emplace();
    p.legacy = true; // compatibility checks for schema 4
    p.restFrame = 0;
    p.substeps = 4;
    p.drives = {{"hand-A", "grab", 1.5, 28}, {"hand-B", "attach", 0, 21}};
    std::vector<Indices> surfaces;
    if(contact)
    {
        surfaces.push_back(base.triangles);
        p.colliders.push_back({"tray", 49, 72, topologyHash(49, base.triangles)});
    }
    DriveMap map;
    for(unsigned i = 0; i < 49; ++i)
    {
        map.vertices.push_back(i);
        map.weights.push_back(1);
    }
    expect(spec.stepSamples() == 93 && spec.drivePoints() == 49);
    reject([&] { Capture bad(spec, sheet.triangles, surfaces); });
    auto invalid = map;
    invalid.weights[0] = 0;
    reject([&] { Capture bad(spec, sheet.triangles, surfaces, invalid); });
    invalid.weights[0] = 1;
    invalid.vertices[1] = 0;
    reject([&] { Capture bad(spec, sheet.triangles, surfaces, invalid); });
    auto sample = [&](int i) {
        float s = ramp(i, 6, 12) * (1 - ramp(i, 54, 60));
        DriveSample targets{{s, s}, sheet.rest};
        for(unsigned j = 1; j < sheet.rest.size(); j += 3)
            targets.targets[j] += 0.12f * ramp(i, 18, 36);
        return targets;
    };
    auto fill = [&](Capture& out, bool retime, bool move) {
        for(int i = 0; i < 93; ++i)
        {
            if(i % 4 == 0) out.append(sheet.rest);
            auto target = sample(i);
            if(retime && i == 59) target.strengths[1] = 0;
            if(move && i == 7) target.targets[1] += 0.001f;
            out.appendDrives(target);
            if(contact) out.appendMotion(base.rest);
        }
        return out.finish();
    };
    auto make = [&](const DriveMap& properties, bool retime = false, bool move = false) {
        Capture out(spec, sheet.triangles, surfaces, properties);
        return fill(out, retime, move).inputHash;
    };
    Capture take(root / spec.jobId, spec, sheet.triangles, surfaces, map);
    auto job = fill(take, false, false);
    expect(job.inputHash == make(map));
    expect(job.inputHash != make(map, true) && job.inputHash != make(map, false, true));
    auto paint = map;
    paint.weights[2] = 0.8f;
    expect(job.inputHash != make(paint));
    auto loaded = loadJob(job.directory / "job.json");
    expect(loaded.inputHash == job.inputHash);
    DriveReader input(loaded);
    DriveSample targets;
    reject([&] { input.read(1, targets); });
    for(int i = 0; i < 93; ++i)
    {
        input.read(i, targets);
        expect(targets.strengths == sample(i).strengths && targets.targets == sample(i).targets);
        DriveField goals(49);
        accumulateGoals(loaded, targets, goals);
        expect(goals[0].influence == targets.strengths[0]);
    }
    reject([&] { input.read(93, targets); });
    Capture partial(spec, sheet.triangles, surfaces, map);
    for(int i = 0; i < 24; ++i) partial.append(sheet.rest);
    if(contact) for(int i = 0; i < 93; ++i) partial.appendMotion(base.rest);
    targets.strengths[1] = 1.1f;
    reject([&] { partial.appendDrives(targets); });
    targets.strengths[1] = 0;
    targets.targets[0] = std::numeric_limits<float>::infinity();
    reject([&] { partial.appendDrives(targets); });
    reject([&] { partial.finish(); });
    p.drives.front().slideRadius = 0.01;
    reject([&] { spec.validate(); });
    p.drives.front().kind = "surface";
    reject([&] { spec.validate(); });
    p.legacy = false;
    p.drives.front().slideRadius = -0.01;
    reject([&] { spec.validate(); });
    p.drives.front().slideRadius = 0.01;
    Capture slide(spec, sheet.triangles, surfaces, map);
    auto disk = sample(30);
    reject([&] { slide.appendDrives(disk); });
    disk.normals.resize(3 * 28);
    reject([&] { slide.appendDrives(disk); });
    for(std::size_t i = 0; i < disk.normals.size(); i += 3) disk.normals[i+1] = 1;
    disk.normals[0] = std::numeric_limits<float>::quiet_NaN();
    reject([&] { slide.appendDrives(disk); });
    disk.normals[0] = 0;
    slide.appendDrives(disk);
    DriveField field(49);
    auto mixed = loaded;
    mixed.spec = spec;
    accumulateGoals(mixed, disk, field);
    expect(field.slides.size() == 28 && field[0].influence == 0 && field[28].influence == 1);
    field.ignoreFixed({0, 28});
    expect(field.slides.front().influence == 0 && field[28].influence == 0);
    const auto& first = field.slides.front();
    auto x = first.center;
    x[0] += .008;
    auto delta = first.correction(x);
    expect(std::abs(delta[0]) < 1.e-12 && std::abs(delta[1]) < 1.e-12);
    x[0] += .007;
    x[1] += .003;
    delta = first.correction(x);
    expect(std::abs(delta[0]+.005) < 1.e-12 && std::abs(delta[1]+.003) < 1.e-12);
    std::swap(p.drives[0], p.drives[1]);
    reject([&] { spec.validate(); });
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if(argc != 3) return 1;
        const std::wstring option = argv[1];
        if(option == L"create")
        {
            capture(argv[2], false);
            capture(argv[2], true);
        }
        else if(option == L"read") pyrrha::loadJob(argv[2]);
        else if(option == L"verify")
        {
            auto result = pyrrha::loadResult(argv[2]);
            expect(result.spec.hasDrives() && result.spec.physics->fixed.empty());
            expect(pyrrha::outputFrame(result, 12).size() == 147);
        }
        else return 1;
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

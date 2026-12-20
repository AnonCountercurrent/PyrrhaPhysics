#include "../Physics/support.h"
#include <pyrrha/contact_cache.h>
#include <pyrrha/layers.h>

#include <fstream>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace test_support;
const std::string a(32, 'a'), b(32, 'b'), group(32, 'c');

void expect(bool value)
{
    if (!value) throw std::runtime_error("Layer output mismatch");
}

Positions obstacle(int frame)
{
    auto base = panel(5, 5, .08, -.12, -.12, -.1);
    base.rest[1] += .002f * frame;
    return base.rest;
}

fs::path capture(const fs::path& root, bool second, bool contacts, bool mas)
{
    auto first = panel(4, 4, .02, 0, 0, 0);
    auto outer = panel(3, 3, .02, .008, .007, .005);
    const auto& cloth = second ? outer : first;
    Spec spec;
    spec.jobId = second ? b : a;
    spec.clothId = second ? "over" : "base";
    spec.start = -2;
    spec.end = 1;
    spec.vertices = second ? 9 : 16;
    spec.fps = 30;
    spec.backend = "uipc.cuda";
    auto& p = spec.physics.emplace();
    p.restFrame = -2;
    p.substeps = 3;
    p.fixed = {0};
    if (mas) p.preconditioner = Preconditioner::mas;
    std::vector<Indices> surfaces;
    if (contacts)
    {
        surfaces.push_back(panel(5, 5, .08, -.12, -.12, -.1).triangles);
        p.colliders.push_back({"body", 25, 32, topologyHash(25, surfaces[0])});
    }
    Capture take(root / spec.jobId, spec, cloth.triangles, surfaces);
    for (int i = 0; i <= 9; ++i)
    {
        if (i % 3 == 0) take.append(cloth.rest);
        if (contacts) take.appendMotion(obstacle(i));
    }
    return take.finish().directory / "job.json";
}

void create(const fs::path& root, const std::wstring& mode)
{
    if (!fs::create_directories(root)) throw std::runtime_error("Use a fresh fixture");
    bool contacts = mode != L"bare", mas = mode == L"mas";
    auto left = capture(root, false, contacts, mas);
    auto right = capture(root, true, contacts, mas);
    const auto dir = root / group;
    auto pair = prepareLayers({right, left}, dir / "simulation");
    const auto result1 = root / a / "result.json", result2 = root / b / "result.json";
    if (mode == L"busy")
    {
        fs::create_directory(root / b / "output");
        std::ofstream(root / b / "output" / "saved") << "prior";
    }
    bool dense = mode == L"samples" || mode == L"stepcross" || mode == L"missing" || mode == L"stepfile";
    LayerOutput writer(pair, dense ? LayerSampling::everyStep : LayerSampling::frames);
    for (int f = -2; f <= 1; ++f)
    {
        auto points = inputFrame(pair.simulation, f);
        if (f > -2 || mode == L"rest") points[4] += .0002f;
        if (f == 0 && mode == L"cross")
            for (std::size_t i = 16 * 3 + 1; i < points.size(); i += 3)
                points[i] = .0002f;
        std::vector<ContactFrame> bodies;
        if (contacts)
        {
            auto target = obstacle((f + 2) * 3);
            auto proxy = target;
            if (f > -2) proxy[1] += .00001f;
            bodies.push_back({target, proxy});
        }
        if (mode == L"short" && f == 1) break;
        writer.append(points, bodies);
        if (dense && f < 1)
        {
            for (int k = 1; k < 3; ++k)
            {
                int step = (f + 2) * 3 + k;
                if (step == 4 && mode == L"missing") continue;
                auto midway = points;
                if (step == 4)
                    for (std::size_t i = 16 * 3 + 1; i < midway.size(); i += 3)
                        midway[i] = mode == L"stepcross" ? .0001f : .002f;
                writer.intermediate(step, midway);
            }
        }
    }
    bool changed = false;
    writer.finish("test.layers", [&] {
        if (mode == L"stop" && fs::exists(result1)) throw std::runtime_error("cancelled after first seal");
        if (mode == L"late" && fs::exists(dir / "complete.json.tmp"))
            throw std::runtime_error("late cancel");
        if (!changed && mode == L"stepfile" && fs::exists(result1))
        {
            fs::resize_file(dir / "substeps.csv", 5);
            changed = true;
        }
        if (!changed && mode == L"before" && fs::exists(result1))
        {
            fs::resize_file(root / a / "output/positions.bin", 4);
            changed = true;
        }
        if (!changed && mode == L"corrupt" && fs::exists(result2))
        {
            fs::resize_file(root / a / "output/positions.bin", 4);
            changed = true;
        }
    });
    expect(fs::exists(dir / "complete.json") && fs::exists(result1) && fs::exists(result2));
    bool rejected = false;
    try
    {
        LayerOutput duplicate(pair);
    }
    catch (const std::exception&)
    {
        rejected = true;
    }
    expect(rejected);
}

void verify(const fs::path& path, bool full, bool contacts)
{
    auto result = loadResult(path / "result.json", full);
    expect(result.layer.has_value());
    auto job = loadJob(path / "job.json");
    expect(job.spec.jobId == result.spec.jobId && job.inputHash == result.inputHash);
    expect(result.layer->peerJob == (result.spec.jobId == a ? b : a));
    expect(result.layer->index == (result.spec.jobId == a ? 0 : 1));
    expect(result.layer->groupId == group && result.layer->combinedInputHash.size() == 64);
    std::unique_ptr<ContactCache> seen;
    if (contacts) seen = std::make_unique<ContactCache>(result);
    for (int frame = -2; frame <= 1; ++frame)
    {
        auto expected = inputFrame(job, frame);
        if (frame > -2 && result.spec.jobId == a) expected[4] += .0002f;
        expect(outputFrame(result, frame) == expected);
        if (contacts)
        {
            auto data = seen->read(frame);
            auto target = obstacle((frame + 2) * 3);
            expect(data.size() == 1 && data[0].target == target);
            if (frame > -2) target[1] += .00001f;
            expect(data[0].observed == target);
        }
    }
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if (argc != 3) return 1;
        const std::wstring opt(argv[1]);
        if (opt == L"read" || opt == L"inspect" || opt == L"play")
            verify(argv[2], opt != L"play", opt == L"inspect");
        else
            create(argv[2], opt);
        return 0;
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

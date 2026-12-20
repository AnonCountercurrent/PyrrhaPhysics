// CPU fixtures exercise the same contact gate as the CUDA worker.
#include "contacts.h"
#include <pyrrha/contact_failure.h>
#include <iostream>
#include <stdexcept>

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
    const DriveField goals;
    const physics::Step step{3, 4, .01, bodies, goals};
    if (mode == "blocked") fs::create_directory(path / "contact-failure.part");
    if (mode == "stale") std::ofstream(path / "contact-failure.bin") << "previous";
    if (mode == "cancel") std::ofstream(path / "cancel.request") << "stop";
    std::string error;
    try
    {
        check.verify(step, cloth);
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

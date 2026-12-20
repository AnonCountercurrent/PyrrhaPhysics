// Only uses the small synthetic pose fixture or an unsealed research capture.
#include <pyrrha/clip_receiver.h>
#include "fit_io.h"
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <iostream>
#include <limits>

namespace
{
using namespace pyrrha;

void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

template <class F> void reject(F action)
{
    try
    {
        action();
    }
    catch (const std::exception&)
    {
        return;
    }
    throw std::runtime_error("Incorrect receiver capture accepted");
}

PoseSample preview(const BakeInput& snapshot, const FitClip& clip, int frame)
{
    const auto& frames = snapshot.spec().frames;
    const auto i = std::lower_bound(frames.begin(), frames.end(), frame) - frames.begin();
    auto p = snapshot.sample(i);
    auto points = clip.sample(frame).fitted;
    p.receiverPoints.assign(points.begin(), points.end());
    // Deliberately tilt the basis. A reader using the old axes will encode +Z.
    for (std::size_t i = 0; i < p.receiverNormals.size(); i += 3)
    {
        p.receiverNormals[i] = .6f;
        p.receiverNormals[i + 2] = .8f;
        p.tangents[i] = .8f;
        p.tangents[i + 2] = -.6f;
    }
    return p;
}

void create(const fs::path& project, const ClipReceiverSpec& spec)
{
    const auto dest = project / "data/pyrrha/clipReceivers" / spec.id;
    ClipReceiverCapture capture(project, spec);
    const auto& clip = capture.clip();
    const auto& m = clip.info();
    const auto& input = capture.snapshot();
    const auto& mesh = input.mesh();
    require(m.first >= -1 && m.first <= 0 && m.last == 1 && m.vertices == 4, "Expected panel");
    auto first = preview(input, clip, m.first);
    reject([&] { ClipReceiverCapture other(project, spec); });
    reject([&] { capture.finish(); });
    reject([&] { capture.append(m.first + 1, first.receiver(mesh)); });
    auto bad = [&](auto edit) {
        auto p = first;
        edit(p);
        reject([&] { capture.append(m.first, p.receiver(mesh)); });
    };
    bad([](auto& p) { p.receiverPoints[0] += .0000011; });
    bad([](auto& p) { p.receiverPoints.pop_back(); });
    bad([](auto& p) { p.receiverPoints[0] = std::numeric_limits<double>::quiet_NaN(); });
    bad([](auto& p) { p.receiverNormals[0] = std::numeric_limits<float>::infinity(); });
    bad([](auto& p) { p.bitangents.pop_back(); });
    bad([](auto& p) { p.tangents = p.receiverNormals; });
    bad([](auto& p) { p.bitangents[1] *= -1; });
    auto swapped = mesh;
    std::swap(swapped.receiverFaces[0], swapped.receiverFaces[2]);
    reject([&] { capture.append(m.first, first.receiver(swapped)); });
    for (int t = m.first; t <= m.last; ++t)
    {
        auto p = preview(input, clip, t);
        capture.append(t, p.receiver(mesh));
        reject([&] { capture.append(t, p.receiver(mesh)); });
        require(!fs::exists(dest), "Partial data became visible");
    }
    auto hash = capture.finish();
    reject([&] { capture.finish(); });
    reject([&] { ClipReceiverCapture other(project, spec); });
    std::cout << hash << std::endl;
}

void check(const fs::path& project, const std::string& id, const std::string& hash)
{
    reject(
        [&] { ClipReceiverInput stopped(project, id, hash, [] { throw std::runtime_error("cancel"); }); });
    ClipReceiverInput receiver(project, id, hash);
    const auto& clip = receiver.clip();
    const auto& m = clip.info();
    const auto& input = receiver.snapshot();
    const auto& mesh = input.mesh();
    require(m.first >= -1 && m.first <= 0 && m.last == 1 && m.vertices == 4, "Expected panel");
    require(receiver.spec().id == id && receiver.spec().clipId == m.id &&
                receiver.spec().previewId == "preview" && receiver.spec().readerId == "reader",
            "Changed capture input");
    reject([&] { receiver.sample(m.first - 1); });
    reject([&] { receiver.sample(m.last + 1); });
    MaterialRaster raster(MaterialMap(mesh.source(), mesh.receiver(), {input.spec().denominator}),
                          mesh.layout(), 32, 32);
    for (int t = m.last; t >= m.first; --t)
    {
        auto p = receiver.sample(t);
        auto expected = preview(input, clip, t);
        require(p.frame == t && p.receiverPoints == expected.receiverPoints &&
                    p.receiverNormals == expected.receiverNormals && p.tangents == expected.tangents &&
                    p.bitangents == expected.bitangents && p.sourcePoints == expected.sourcePoints &&
                    p.sourceNormals == expected.sourceNormals,
                "Mismatched combined frame");
        auto stats = bakePose(raster, p.source(mesh), p.receiver(mesh), {},
                              [](unsigned, const std::vector<BakedTexel>& texels) {
                                  for (const auto& x : texels)
                                      require(std::abs(x.direction[0] + .6f) < 1.e-6f &&
                                                  std::abs(x.direction[2] - .8f) < 1.e-6f,
                                              "Wrong basis used in bake");
                              });
        require(stats.covered == 1024, "Wrong coverage");
    }
}

// Reuse measured frame bytes only as a check of the writer. Drop the
// unfinished staging folder. No live host inspection was performed here.
void exercise(const fs::path& project, const ClipReceiverSpec& spec, const fs::path& file,
              const std::string& sha)
{
    const auto folder = fs::canonical(file.parent_path());
    const auto name = folder.filename().u8string();
    require(folder.parent_path() == fs::canonical(project) / "data" && name.find("sleeve-corners-") == 0 &&
                fitFiles::hex(name.substr(15), 8) && file.filename() == "axes.json",
            "Wrong research input");
    auto read = [](auto path, const std::string& hash) {
        auto raw = fitFiles::read(path, 2ull << 20);
        require(fitFiles::digest(raw) == hash, "Changed test file");
        return raw;
    };
    auto doc = nlohmann::json::parse(read(file, sha));
    ClipReceiverCapture capture(project, spec);
    const auto& mesh = capture.snapshot().mesh();
    const auto& m = capture.clip().info();
    require(m.first == 24 && m.last == 143 && m.vertices == 1702 &&
                doc.at("stack") == nlohmann::json({"preview", "skin"}),
            "Expected long sleeve");
    for (int t = m.first; t <= m.last; ++t)
    {
        const auto& row = doc.at("records").at(t - m.first);
        std::string n = std::to_string(t);
        auto label = "basis-" + std::string(4 - n.size(), '0') + n + ".bin";
        require(row.at("file") == label && row.at("frame") == t, "Wrong test order");
        const auto raw = read(folder / label, row.at("sha256"));
        std::size_t offset = 0;
        auto copy = [&](auto& v, std::size_t count) {
            auto bytes = count * sizeof(v[0]);
            require(bytes <= raw.size() - offset, "Short research input");
            v.resize(count);
            std::memcpy(v.data(), raw.data() + offset, bytes);
            offset += bytes;
        };
        PoseSample p;
        copy(p.receiverPoints, mesh.receiverBind.size());
        for (auto v : {&p.receiverNormals, &p.tangents, &p.bitangents})
            copy(*v, mesh.receiverFaces.size() * 3);
        require(2 * offset == raw.size(), "Incorrect research pair");
        capture.append(t, p.receiver(mesh));
    }
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        require(argc >= 5, "Expected mode, project, receiver ID and digest or clip");
        const std::wstring op(argv[1]);
        const fs::path project = fs::canonical(argv[2]);
        auto arg = [&](int i) { return fs::path(argv[i]).u8string(); };
        if (op == L"check" && argc == 5)
            check(project, arg(3), arg(4));
        else if (op == L"validate" && argc == 5)
        {
            ClipReceiverInput capture(project, arg(3), arg(4));
            const auto& m = capture.clip().info();
            for (int t = m.last;; --t)
            {
                require(capture.sample(t).frame == t, "Unexpected scene frame");
                if (t == m.first) break;
            }
            std::cout << m.id << " " << m.first << " " << m.last << " " << m.vertices << std::endl;
        }
        else
        {
            require(argc == 6 || argc == 8, "Expected clip ID and digest");
            ClipReceiverSpec spec{arg(3), arg(4), arg(5), "preview", "reader"};
            if (op == L"exercise" && argc == 8)
            {
                exercise(project, spec, argv[6], arg(7));
                auto base = project / "data/pyrrha/clipReceivers";
                require(!fs::exists(base / spec.id) && !fs::exists(base / (".partial-" + spec.id)),
                        "Staging directory survived");
                std::cout << "120 frames checked and discarded" << std::endl;
            }
            else if (op == L"create")
                create(project, spec);
            else if (op == L"abort")
            {
                ClipReceiverCapture capture(project, spec);
                auto t = capture.clip().info().first;
                auto p = preview(capture.snapshot(), capture.clip(), t);
                capture.append(t, p.receiver(capture.snapshot().mesh()));
                reject([&] { capture.finish(); });
            }
            else
                throw std::invalid_argument("Unknown receiver probe operation");
        }
        return 0;
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << std::endl;
        return 1;
    }
}

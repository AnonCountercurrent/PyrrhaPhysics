// Study the original high mesh on two measured Maya receivers. This fixture
// never creates a project bake snapshot or a production batch receipt.
#include "files.h"
#include "fit_io.h"
#include <pyrrha/bake_job.h>
#include <pyrrha/fit_clip.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <cstring>
#include <fstream>
#include <iostream>
#include <optional>

namespace
{
using namespace pyrrha;
using namespace pyrrha::bake;
using Json = nlohmann::json;

void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

std::string checked(const fs::path& file, const std::string& hash)
{
    auto bytes = fitFiles::read(file, 4ull << 20);
    require(fitFiles::digest(bytes) == hash, "Study file digest mismatch");
    return bytes;
}

struct CornerPair
{
    PoseSample preview, skin;
    CornerPair(const BakeLayout& layout, const std::string& raw)
    {
        size_t pos = 0;
        auto read = [&](auto& values, size_t count) {
            const size_t n = count * sizeof(values[0]);
            require(n <= raw.size() - pos, "Incomplete Maya axes");
            values.resize(count);
            std::memcpy(values.data(), raw.data() + pos, n);
            pos += n;
        };
        for (auto p : {&preview, &skin})
        {
            read(p->receiverPoints, layout.receiverBind.size());
            for (auto part : {&p->receiverNormals, &p->tangents, &p->bitangents})
                read(*part, 3 * layout.receiverFaces.size());
        }
        require(pos == raw.size(), "Extra Maya axes");
    }
};

template <class V> double compare(const std::vector<double>& x, const V& y)
{
    require(x.size() == y.size() && !x.empty() && x.size() % 3 == 0, "Different receiver point counts");
    double worst = 0;
    for (size_t i = 0; i < x.size(); i += 3)
    {
        double d2 = 0;
        for (size_t j = i; j < i + 3; ++j)
        {
            double gap = x[j] - y[j];
            d2 += gap * gap;
        }
        require(std::isfinite(d2) && d2 <= 1.e-12, "Receiver differs by more than 0.001 mm");
        worst = std::max(worst, d2);
    }
    return 1000 * std::sqrt(worst);
}

Json render(const fs::path& output, const MaterialRaster& grid, const BakeLayout& mesh,
            const PoseSample& high, const PoseSample& low, unsigned bits)
{
    PoseFormat format{grid.width(), grid.height(), high.frame, bits};
    auto stamp = publishPose(output, format, [&](const BakeRows& sink) {
        return bakePose(grid, high.source(mesh), low.receiver(mesh), BakeOptions{}, sink);
    });
    return {{"directory", output.filename().u8string()}, {"sha256", stamp}};
}

void run(const fs::path& file, const std::string& hash, const std::string& dest, bool trial,
         unsigned seamWidth)
{
    const auto folder = file.parent_path();
    const auto data = folder.parent_path();
    const auto project = data.parent_path();
    const auto name = folder.filename().u8string();
    require(data.filename() == "data" && file.filename() == "axes.json" &&
                name.find("sleeve-corners-") == 0 && fitFiles::hex(name.substr(15), 8) &&
                fitFiles::hex(dest, 8),
            "Expected a sleeve axes fixture");
    const auto doc = Json::parse(checked(file, hash));
    auto origin = fs::u8path(doc.at("source").get<std::string>());
    const auto jobName = origin.parent_path().filename().u8string();
    require(jobName.find("sleeve-task-") == 0 && fitFiles::hex(jobName.substr(12), 8) &&
                origin == fs::path("data") / jobName / "task.json",
            "Expected a sleeve task");
    fitFiles::regular(data / jobName, true);
    auto task = Json::parse(checked(project / origin, doc.at("sourceSha256")));
    const auto& proof = task.at("proof");
    const auto& summary = task.at("summary");
    FitClip clip(project, proof.at("id"), proof.at("manifestSha256"));
    const auto& m = clip.info();
    require(doc.at("version") == 1 && doc.at("space") == "world-m" &&
                doc.at("stack") == Json({"preview", "skin"}) && doc.at("records").size() == 120 &&
                !task.at("short").get<bool>() && proof.at("verified") == true && m.motion() &&
                m.first == 24 && m.last == 143 && m.substeps == 8 &&
                m.snapshotHash == proof.at("snapshotSha256") && m.snapshotId == summary.at("snapshotId") &&
                task.at("facts").at("sceneChecked") == true && task.at("facts").at("completed") == 953,
            "Unmatched motion audit");
    clip.verifySamples();
    BakeInput input(data / "pyrrha/bakes" / m.snapshotId / "snapshot.json");
    const auto& s = input.spec();
    const auto& mesh = input.mesh();
    const auto capture = Json::parse(input.description());
    require(input.hash() == m.snapshotHash && s.denominator == 7 && s.frames.size() == 120 &&
                s.uvSet == "map1" && s.bits == 16 && !s.invertGreen && s.padding == 8 &&
                s.deviationMm == 5 && capture.at("source") == summary.at("source") &&
                capture.at("receiver") == summary.at("receiver") && mesh.receiverBind.size() == 5106 &&
                mesh.sourceBind.size() == 242418,
            "Incompatible pose snapshot");
    auto gridFor = [&](unsigned width) {
        if (seamWidth == 1024)
            return MaterialRaster(MaterialMap(mesh.source(), mesh.receiver(), {s.denominator}),
                                  mesh.layout(), width, width, {}, SeamPadding{s.padding});
        MaterialRaster g(MaterialMap(mesh.source(), mesh.receiver(), {s.denominator}), mesh.layout(), width,
                         width);
        g.setPadding(s.padding);
        return g;
    };
    auto grid = gridFor(seamWidth ? seamWidth : 1024);
    std::optional<MaterialRaster> large;
    if (!seamWidth) large.emplace(gridFor(2048));
    const auto out = data / ((seamWidth ? "sleeve-seams-" : "sleeve-texels-") + dest);
    require(fs::create_directory(out), "Choose a new output directory");
    Json rows = Json::array();
    for (size_t i = 0; i < s.frames.size(); ++i)
    {
        const int frame = s.frames.at(i);
        require(frame == 24 + int(i), "Unexpected pose frame");
        const auto& r = doc.at("records").at(i);
        const std::string f = std::to_string(frame);
        const std::string label = "basis-" + std::string(4 - f.size(), '0') + f + ".bin";
        require(r.at("frame") == frame && r.at("file") == label, "Missing Maya frame");
        const bool witness = frame == 24 || frame == 37 || frame == 45 || frame == 54 || frame == 55 ||
                             frame == 56 || frame == 72 || frame == 100 || frame == 143;
        if (trial && frame != 45 && frame != 55) continue;
        if (seamWidth == 4096 && !witness && (frame < 30 || frame > 36)) continue;
        auto high = input.sample(i);
        auto stored = clip.sample(frame);
        CornerPair live(mesh, checked(folder / label, r.at("sha256")));
        Json row = {{"frame", frame},
                    {"previewMm", compare(live.preview.receiverPoints, stored.fitted)},
                    {"skinMm", compare(live.skin.receiverPoints, stored.original)},
                    {"snapshotMm", compare(live.skin.receiverPoints, high.receiverPoints)}};
        row["direct"] = render(out / ("direct-" + f), grid, mesh, high, live.preview, 16);
        if (!seamWidth) row["original"] = render(out / ("original-" + f), grid, mesh, high, live.skin, 16);
        if (!seamWidth && witness)
        {
            row["byte"] = render(out / ("byte-" + f), grid, mesh, high, live.preview, 8);
            row["large"] = render(out / ("large-" + f), *large, mesh, high, live.preview, 16);
        }
        rows.push_back(std::move(row));
        std::cout << "Frame " << frame << std::endl;
    }
    Json info = {{"version", 1},           {"axes", name},   {"axesSha256", hash},
                 {"clip", m.id},           {"trial", trial}, {"snapshotSha256", input.hash()},
                 {"rows", std::move(rows)}};
    if (seamWidth)
    {
        info["width"] = grid.width();
        info["coverage"] = grid.stats().covered;
        if (seamWidth == 1024)
        {
            info["method"] = "seamLinear";
            info["seamSamples"] = grid.seamSamples().size();
        }
        info["missedHighFaces"] = grid.stats().missedSource;
        info["contestedPadding"] = grid.padding().contested;
    }
    auto raw = info.dump() + "\n";
    std::ofstream fp(out / "textures.json", std::ios::binary);
    fp.exceptions(std::ios::failbit | std::ios::badbit);
    fp.write(raw.data(), raw.size());
    fp.close();
    std::cout << out.filename().u8string() << " " << fitFiles::digest(raw) << std::endl;
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        require(argc == 5, "Expected axes.json, SHA, new eight-digit output ID and experiment");
        std::wstring mode(argv[4]);
        unsigned width = 0;
        if (mode == L"collar") width = 1024;
        if (mode == L"seam512") width = 512;
        if (mode == L"seam2048") width = 2048;
        if (mode == L"seam4096") width = 4096;
        require(width || mode == L"trial" || mode == L"full",
                "Choose trial, full, collar, seam512, seam2048 or seam4096");
        run(fs::canonical(argv[1]), fs::path(argv[2]).u8string(), fs::path(argv[3]).u8string(),
            mode == L"trial", width);
        return 0;
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << std::endl;
        return 1;
    }
}

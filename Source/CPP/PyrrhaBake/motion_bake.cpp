#include "motion_bake.h"
#include "package.h"
#include "compute.h"
#include "fit_io.h"

#include <pyrrha/clip_receiver.h>
#include <pyrrha/version.h>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
constexpr std::uint64_t limit = 32ull << 20;
using Input = ClipReceiverInput;

void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

fs::path destination(const MotionRequest& task)
{
    require(fitFiles::hex(task.id, 32), "Expected a clip map ID");
    auto base = task.project / "data/pyrrha/clipMaps";
    if (task.operation == Operation::render) fs::create_directory(base);
    checkPackagePath(base);
    return base / task.id;
}

bool seamPadding(const Json& review)
{
    if (!review.contains("seamPadding")) return false;
    const auto& field = review.at("seamPadding");
    const auto& mapping = review.at("mapping");
    require(field.is_object() && field.size() == 3 && field.at("algorithm") == "cutLinear" &&
                field.at("version").is_number_unsigned() && field.at("version") == 1 &&
                field.at("pixels").is_number_unsigned() && field.at("pixels") > 0 &&
                mapping.at("padded").is_number_unsigned() && field.at("pixels") <= mapping.at("padded") &&
                mapping.at("seams").is_number_unsigned() && mapping.at("seams") > 0 &&
                review.at("texture").at("padding").is_number_unsigned() &&
                review.at("texture").at("padding") > 0,
            "Invalid clip seam padding");
    return true;
}

Json readIndex(const fs::path& folder, const std::string& id, const std::string& batch)
{
    checkPackagePath(folder);
    auto saved = readManifest(folder / "motion.json", batch, limit, true);
    const auto& review = saved.at("review");
    const auto& rows = saved.at("frames");
    require(saved.at("format") == "pyrrha.clipMaps" && saved.at("version") == 1 && saved.at("id") == id &&
                rows.is_array() && rows.size() >= 2 && rows.size() <= 4096 &&
                review.at("format") == "pyrrha.clipMapReview" && review.at("version") == 1 &&
                review.at("count") == rows.size() && saved.at("reviewSha256") == sha256(review.dump()),
            "Wrong motion package or review");
    seamPadding(review);
    return saved;
}

// Detect edits between initial validation and the final asset pass.
class Sources
{
    struct Stamp
    {
        fs::path path;
        fs::file_time_type written;
        std::uintmax_t size;
    };
    std::vector<Stamp> paths;

    void track(const fs::path& folder, std::initializer_list<const char*> files)
    {
        checkPackagePath(folder);
        for (auto name : files)
        {
            const auto file = folder / name;
            fitFiles::regular(file, false);
            paths.push_back({file, fs::last_write_time(file), fs::file_size(file)});
        }
    }

  public:
    Sources(const MotionRequest& task, const Input& in)
    {
        const auto& m = in.clip().info();
        const auto data = task.project / "data/pyrrha";
        track(data / "clipReceivers" / task.receiver, {"receiver.json", "receiver.sha256", "receiver.bin"});
        track(data / "fitClips" / m.id, {"clip.json", "clip.sha256", "original.bin", "points.bin"});
        if (m.substeps > 1) track(data / "fitClips" / m.id, {"substeps.bin"});
        track(data / "bakes" / m.snapshotId,
              {"snapshot.json", "snapshot.sha256", "poses.bin", "layout.bin"});
        const auto folder = in.snapshot().cache().directory;
        track(folder, {"result.json"});
        track(folder / "output", {"positions.bin"});
    }

    void check() const
    {
        for (auto& f : paths)
        {
            checkPackagePath(f.path.parent_path());
            fitFiles::regular(f.path, false);
            require(fs::last_write_time(f.path) == f.written && fs::file_size(f.path) == f.size,
                    "Motion inputs changed during baking");
        }
    }
};

void replay(const MotionRequest& task, const Input& in, const Progress& progress, const Checkpoint& cancel)
{
    const auto& m = in.clip().info();
    const auto source = task.project / "data/pyrrha/bakes" / m.snapshotId / "snapshot.json";
    fit::Task original{task.project, source, m.snapshotHash, m.id, in.spec().clipHash};
    const auto count = std::size_t(m.last - m.first + 1);
    progress("checkingFit", 0, count, m.first);
    auto proof = fit::runClip(
        original, nullptr,
        [&](const Json& event) {
            if (event.at("phase") == "fitting" && event.contains("frame"))
                progress("checkingFit", event.at("completed").get<std::size_t>(), count,
                         event.at("frame").get<int>());
        },
        cancel);
    require(proof.at("accepted") == true && proof.at("verified") == true && proof.at("id") == m.id &&
                proof.at("manifestSha256") == in.spec().clipHash,
            "Fit replay did not accept this motion");
}

Json describe(const MotionRequest& task, const Input& in, const MaterialRaster& grid)
{
    const auto& m = in.clip().info();
    const auto& s = in.snapshot().spec();
    const auto count = std::size_t(m.last - m.first + 1);
    const auto pixels = std::uint64_t(count) * s.width * s.height;
    const auto header = Json::parse(in.snapshot().description());
    return {{"format", "pyrrha.clipMapReview"},
            {"version", 1},
            {"toolVersion", version()},
            {"receiverId", task.receiver},
            {"receiverSha256", task.expected},
            {"clipId", m.id},
            {"clipSha256", in.spec().clipHash},
            {"snapshotId", m.snapshotId},
            {"snapshotSha256", m.snapshotHash},
            {"previewId", in.spec().previewId},
            {"readerId", in.spec().readerId},
            {"fps", m.fps},
            {"firstFrame", m.first},
            {"lastFrame", m.last},
            {"count", count},
            {"substeps", m.substeps},
            {"source", header.at("source")},
            {"template", header.at("receiver")},
            {"texture", header.at("texture")},
            {"mapping", mappingInfo(grid)},
            {"uncompressedBytes", pixels * (4 + 3 + 3 * s.bits / 8)},
            {"deviationBytes", pixels * 4},
            {"fileFrameStart", 1},
            {"paddingDigits", 4},
            {"origin", "upperLeft"},
            {"colorSpace", "linear"},
            {"normalChannels", {"tangent", s.invertGreen ? "negativeBitangent" : "bitangent", "normal"}},
            {"riskChannels", {"covered", "nonPositiveZ", "beyondThreshold"}}};
}

void measurements(Json& report, const Json& rows)
{
    auto& peaks = report["peaks"];
    Json samples = Json::array();
    for (const auto& row : rows)
    {
        const auto& stats = row.at("stats");
        for (auto name :
             {"nonPositiveZ", "opposedNormals", "beyondThreshold", "maxDistanceMm", "maxAngleDegrees"})
        {
            if (!peaks.contains(name) || peaks.at(name).at("value") < stats.at(name))
                peaks[name] = {{"frame", row.at("frame")}, {"value", stats.at(name)}};
        }
        samples.push_back({{"frame", row.at("frame")},
                           {"fileFrame", row.at("fileFrame")},
                           {"stats", stats},
                           {"normal", row.at("normal").at("decodedSha256")},
                           {"risk", row.at("risk").at("decodedSha256")},
                           {"deviation", row.at("deviation").at("sha256")}});
    }
    report["samplesSha256"] = sha256(samples.dump());
}
}

Json motionIndex(const fs::path& project, const std::string& id, const std::string& batch)
{
    require(fitFiles::hex(id, 32) && fitFiles::hex(batch, 64), "Invalid motion package reference");
    const auto saved = readIndex(project / "data/pyrrha/clipMaps" / id, id, batch);
    Json summary = {{"phase", "summary"},
                    {"verified", false},
                    {"id", id},
                    {"batchSha256", batch},
                    {"reviewSha256", saved.at("reviewSha256")},
                    {"report", saved.at("review")}};
    require(summary.dump(-1, ' ', true).size() < 32768, "Motion index summary too large");
    return summary;
}

Json runMotion(const MotionRequest& task, const Progress& progress, const Checkpoint& cancel)
{
    const bool render = task.operation == Operation::render;
    const bool verify = task.operation == Operation::verify;
    cancel();
    progress("validating", 0, 0, 0);
    Input in(task.project, task.receiver, task.expected, cancel);
    const auto& motion = in.clip().info();
    const auto& s = in.snapshot().spec();
    const auto& mesh = in.snapshot().mesh();
    const auto count = std::size_t(motion.last - motion.first + 1);
    Sources guard(task, in);
    Json saved;
    bool seams = task.seamPadding;
    fs::path folder;
    std::unique_ptr<Package> output;
    if (verify)
    {
        folder = destination(task);
        saved = readIndex(folder, task.id, task.proof);
        const auto& review = saved.at("review");
        seams = seamPadding(review);
        require(saved.at("frames").size() == count && review.at("receiverId") == task.receiver &&
                    review.at("receiverSha256") == task.expected,
                "Wrong motion package or input");
    }
    if (render)
    {
        auto target = destination(task);
        const auto minimum = 4ull * count * s.width * s.height;
        require(fs::space(target.parent_path()).available >= minimum,
                "Insufficient space for deviation maps");
        output = std::make_unique<Package>(
            target, std::initializer_list<const char*>{"motion.json", "motion.sha256"});
        folder = output->staging();
    }
    progress("mapping", 0, count, motion.first);
    MaterialMap map(mesh.source(), mesh.receiver(), {s.denominator}, cancel);
    progress("rasterizing", 0, count, motion.first);
    require(!seams || s.padding, "Seam padding needs a nonzero texture padding radius");
    MaterialRaster grid(std::move(map), mesh.layout(), s.width, s.height, cancel,
                        SeamPadding{seams ? s.padding : 0u});
    if (!seams) grid.setPadding(s.padding, cancel);
    Json report = describe(task, in, grid);
    if (seams)
    {
        require(grid.stats().seams > 0, "No UV cuts on the clip receiver");
        require(!grid.seamSamples().empty(), "No eligible seam padding pixels on the clip receiver");
        report["seamPadding"] = {
            {"algorithm", "cutLinear"}, {"version", 1}, {"pixels", grid.seamSamples().size()}};
    }
    Json rows = Json::array();
    for (std::size_t i = 0; i < count; ++i)
    {
        cancel();
        const int frame = motion.first + int(i);
        progress(render   ? "renderingMotion"
                 : verify ? "checkingMotion"
                          : "inspectingMotion",
                 i, count, frame);
        try
        {
            auto sample = in.sample(frame);
            PoseFormat f{s.width, s.height, frame, s.bits, s.invertGreen, s.deviationMm};
            const auto draw = [&](const BakeRows& sink) {
                return bakePose(grid, sample.source(mesh), sample.receiver(mesh),
                                {s.deviationMm, s.invertGreen}, sink, cancel);
            };
            auto row = motionFrame(folder, output.get(), static_cast<unsigned>(i + 1), f, draw, cancel);
            if (verify)
                require(row == saved.at("frames").at(i), "Recomputed clip map differs from receipt");
            rows.push_back(std::move(row));
        }
        catch (const std::exception& e)
        {
            throw std::runtime_error("Clip map frame " + std::to_string(frame) + ": " + e.what());
        }
    }
    cancel();
    guard.check();
    measurements(report, rows);
    const auto review = sha256(report.dump());
    Json response = {{"reviewSha256", review}, {"report", report}, {"verified", false}};
    if (!verify && !render) return response;
    if (render) require(task.proof == review, "Clip map review changed. Inspect the receiver again.");
    Json manifest = {{"format", "pyrrha.clipMaps"},
                     {"version", 1},
                     {"id", task.id},
                     {"reviewSha256", review},
                     {"review", std::move(report)},
                     {"frames", std::move(rows)}};
    const auto bytes = manifest.dump() + "\n";
    require(bytes.size() <= limit, "Clip map manifest too large");
    const auto hash = sha256(bytes);
    if (verify)
    {
        require(saved == manifest && hash == task.proof, "Inconsistent motion manifest");
        replay(task, in, progress, cancel);
    }
    else
    {
        require(writeText(folder / "motion.json", bytes) == hash, "Changed motion output");
        writeText(folder / "motion.sha256", hash + "\n");
    }
    const auto& frames = manifest.at("frames");
    checkMotionFiles(folder, frames, progress, cancel);
    std::uint64_t disk = bytes.size() + 65;
    for (const auto& row : frames)
        for (auto name : {"normal", "risk", "deviation"})
            disk += row.at(name).at("bytes").get<std::uint64_t>();
    require(readManifest(folder / "motion.json", hash, limit, true) == manifest, "Changed motion receipt");
    guard.check();
    response.update(Json{{"id", task.id}, {"batchSha256", hash}, {"bytes", disk}, {"verified", verify}});
    progress(verify ? "verifiedMotion" : "publishingMotion", count, count, motion.last);
    cancel();
    if (output) output->publish();
    return response;
}
}

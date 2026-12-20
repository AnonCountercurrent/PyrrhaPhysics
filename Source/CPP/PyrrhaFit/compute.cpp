#include "compute.h"
#include "fit_io.h"
#include "fit_spec.h"
#include <pyrrha/bake_job.h>
#include <pyrrha/pose_fit.h>
#include <pyrrha/version.h>

#include <windows.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <set>

namespace pyrrha::fit
{
namespace
{
void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

// Pin the exact inputs used for both verification and sampling. Other jobs
// may read them concurrently. No substitutions or in-place edits during fit.
class Guards
{
    std::vector<HANDLE> files;
    void hold(const fs::path& file)
    {
        fitFiles::regular(file, false);
        auto f = CreateFileW(file.c_str(), GENERIC_READ, FILE_SHARE_READ, nullptr, OPEN_EXISTING,
                             FILE_ATTRIBUTE_NORMAL, nullptr);
        if (f == INVALID_HANDLE_VALUE) throw std::runtime_error("Missing or edited fit input");
        files.push_back(f);
    }

  public:
    explicit Guards(const Task& task)
    {
        files.reserve(24);
        try
        {
            pin(task);
        }
        catch (...)
        {
            close();
            throw;
        }
    }
    void close() noexcept
    {
        for (auto file : files)
            CloseHandle(file);
        files.clear();
    }
    ~Guards() { close(); }
    Guards(const Guards&) = delete;
    Guards& operator=(const Guards&) = delete;

    void pin(const Task& task)
    {
        auto folder = task.snapshot.parent_path();
        for (auto dir = folder; dir != task.project; dir = dir.parent_path())
        {
            require(dir.has_parent_path() && dir != dir.parent_path(), "Snapshot outside project");
            fitFiles::regular(dir, true);
        }
        for (auto part : {"snapshot.json", "snapshot.sha256", "layout.bin", "poses.bin"})
            hold(folder / part);
        auto bytes = fitFiles::read(task.snapshot, 64ull << 20);
        require(fitFiles::digest(bytes) == task.expected, "Unexpected snapshot SHA-256");
        auto source = Json::parse(bytes).at("source").at("jobId").get<std::string>();
        require(!source.empty() && source.size() <= 128 &&
                    source.find_first_not_of(
                        "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-") ==
                        std::string::npos,
                "Invalid cache identifier");
        auto cache = task.project / "cache/pyrrha" / source;
        for (auto dir : {cache.parent_path().parent_path(), cache.parent_path(), cache, cache / "input",
                         cache / "output"})
            fitFiles::regular(dir, true);
        for (auto name : {"result.json", "job.json", "output/positions.bin", "input/samples.bin",
                          "input/triangles.bin"})
            hold(cache / name);
        auto job = Json::parse(fitFiles::read(cache / "job.json", 128ull << 20));
        auto output = Json::parse(fitFiles::read(cache / "result.json", 128ull << 20));
        for (auto key :
             {"jobId", "clothId", "physics", "backend", "schemaVersion", "vertexCount", "topologyHash",
              "inputHash", "startFrame", "endFrame", "fps", "byteOrder", "units", "upAxis", "space"})
            require(job.at(key) == output.at(key), "Result settings disagree with the original job");
        if (job.contains("motion"))
            for (auto name : {"motion.bin", "colliderTriangles.bin"})
                hold(cache / "input" / name);
        if (job.contains("driveStreams"))
            for (auto name : {"driveVertices.bin", "driveWeights.bin", "targets.bin", "strengths.bin"})
                hold(cache / "input" / name);
    }
};

Positions pack(const std::vector<double>& values)
{
    Positions out;
    out.reserve(values.size());
    for (auto x : values)
    {
        if (!std::isfinite(x) || std::abs(x) > std::numeric_limits<float>::max())
            throw std::runtime_error("Unrepresentable fit position");
        out.push_back(static_cast<float>(x));
    }
    return out;
}

Json pair(const Clearance& value)
{
    if (std::isinf(value.distance)) return nullptr;
    return {
        {"mm", value.distance * 1000}, {"receiverFace", value.firstFace}, {"otherFace", value.secondFace}};
}

Json limits(const PoseLimits& result)
{
    auto bodies = Json::array();
    for (auto& v : result.obstacles)
        bodies.push_back(pair(v));
    return {{"self", pair(result.self)},
            {"targets", std::move(bodies)},
            {"minimumProjectedArea", result.minimumProjectedArea},
            {"minimumBindEdge", result.minimumBindEdge},
            {"maximumBindEdge", result.maximumBindEdge},
            {"movementMm", result.movement * 1000},
            {"furthest", result.furthest},
            {"atBudget", result.atBudget}};
}

Json errors(const MaterialError& e)
{
    return {{"rmsMm", e.rms * 1000},
            {"p95Mm", e.p95 * 1000},
            {"maximumMm", e.maximum * 1000},
            {"worst", e.worst}};
}

Json diagnostics(const PoseFit& r)
{
    Json report = {{"before", errors(r.before)},
                   {"unconstrained", errors(r.unconstrained)},
                   {"after", errors(r.after)},
                   {"initial", limits(r.initial)},
                   {"final", limits(r.final)},
                   {"iterations", r.iterations},
                   {"relativeResidual", r.relativeResidual},
                   {"steps", r.steps},
                   {"costM2", r.cost}};
    if (r.refinement)
    {
        const auto& detail = *r.refinement;
        report["refinement"] = {{"baseline", errors(detail.baseline)},
                                {"limits", limits(detail.limits)},
                                {"attemptedSteps", detail.attempted},
                                {"selectedStep", detail.selected},
                                {"decision", detail.selected    ? "refined"
                                             : detail.attempted ? "baseline-error"
                                                                : "baseline-stationary"}};
    }
    return report;
}

struct Bodies
{
    std::vector<Positions> coordinates;
    std::vector<SurfaceView> views;
    Json info = Json::array();

    Bodies(const Job& job, int frame)
    {
        if (!job.spec.hasMotion()) return;
        const auto& config = *job.spec.physics;
        auto step = std::uint64_t(std::int64_t(frame) - job.spec.start) * config.substeps;
        auto all = motionSample(job, step);
        auto first = all.begin();
        coordinates.reserve(config.colliders.size());
        for (const auto& c : config.colliders)
        {
            auto end = first + 3ull * c.vertices;
            coordinates.emplace_back(first, end);
            auto& points = coordinates.back();
            views.push_back({points, job.colliderTriangles.at(views.size())});
            info.push_back({{"id", c.id},
                            {"topologyHash", c.topologyHash},
                            {"targetSha256", fitFiles::digest(points)},
                            {"step", step},
                            {"vertices", c.vertices},
                            {"faces", c.faces}});
            first = end;
        }
        require(first == all.end(), "Mismatch in collider target sample");
    }
};
}

Json request(std::istream& input, bool clip)
{
    std::string bytes;
    std::array<char, 65536> block;
    while (input.read(block.data(), block.size()) || input.gcount())
    {
        bytes.append(block.data(), static_cast<std::size_t>(input.gcount()));
        require(bytes.size() <= (112ull << 20), "Fit request too large");
    }
    std::set<std::string> names;
    auto doc = Json::parse(bytes, [&](int depth, Json::parse_event_t event, Json& value) {
        require(depth <= 2, "Nested fit fields are not supported");
        if (event == Json::parse_event_t::key)
            require(depth == 1 && names.insert(value.get<std::string>()).second,
                    "Repeated fit request field");
        return true;
    });
    if (clip)
        fitSpec::clipSettings(doc);
    else
        fitSpec::settings(doc);
    return doc;
}

struct Prepared::Inputs
{
    Guards locks;
    BakeInput input;
    Job job;
    Inputs(const Task& task, const Checkpoint& check, const Progress& progress)
        : locks(task), input(task.snapshot, check)
    {
        require(input.hash() == task.expected && input.spec().kind == ReceiverKind::mesh,
                "Fit requires a matching direct receiver mesh snapshot");
        if (progress) progress("targets");
        const auto& cache = input.cache();
        job = loadJob(cache.directory / "job.json", check);
        require(job.inputHash == cache.inputHash && job.spec.jobId == cache.spec.jobId &&
                    job.topologyHash == cache.topologyHash && job.triangles == input.mesh().sourceFaces,
                "Original fit input does not match the result");
    }
};

Prepared::Prepared(const Task& task, const Checkpoint& check, const Progress& progress)
    : data(std::make_unique<Inputs>(task, check, progress))
{
}
Prepared::~Prepared() = default;
const Job& Prepared::job() const
{
    return data->job;
}
const BakeLayout& Prepared::layout() const
{
    return data->input.mesh();
}

std::size_t Prepared::index(int frame) const
{
    const auto& frames = data->input.spec().frames;
    auto it = std::lower_bound(frames.begin(), frames.end(), frame);
    if (it == frames.end() || *it != frame)
        throw std::invalid_argument("Frame " + std::to_string(frame) + " is absent from snapshot");
    return it - frames.begin();
}

unsigned Prepared::parallelism(std::size_t frames) const
{
    // Allow for triangle trees, material correspondence, geometry buffers, sparse
    // assembly and solve vectors. This schedules work, it is not a hard heap cap.
    const auto& mesh = data->input.mesh();
    const auto& scene = data->job.spec;
    const std::uint64_t working =
        (32ull << 20) + 2048ull * (mesh.sourceBind.size() / 3) + 4096ull * (mesh.receiverBind.size() / 3) +
        256ull * (mesh.sourceFaces.size() / 3) + 2048ull * (mesh.receiverFaces.size() / 3) +
        128ull * scene.motionVertices() + 512ull * scene.motionFaces();
    require(working <= (2ull << 30), "Fit frame exceeds working set estimate");
    require(2ull * frames * mesh.receiverBind.size() * sizeof(float) <= (8ull << 30),
            "Fit clip exceeds 8 GiB of point data");
    return static_cast<unsigned>(std::min<std::uint64_t>({frames, 4, (2ull << 30) / working}));
}

Json Prepared::describe(const std::string& format, const Task& task, const Json& req,
                        const PoseSettings& opts) const
{
    const auto& input = data->input;
    const auto& spec = input.spec();
    const auto& cache = input.cache();
    auto meta = Json::parse(input.description());
    return {{"format", format},
            {"version", 1},
            {"toolVersion", version()},
            {"id", task.id},
            {"snapshotId", spec.id},
            {"snapshotSha256", input.hash()},
            {"space", "world"},
            {"units", "m"},
            {"encoding", "float32-le"},
            {"source", meta.at("source")},
            {"receiver", meta.at("receiver")},
            {"fps", cache.spec.fps},
            {"denominator", spec.denominator},
            {"request", req},
            {"method", fitSpec::method(opts)}};
}

FrameFit Prepared::fit(std::size_t index, const PoseSettings& opts, const Checkpoint& check) const
{
    const auto& input = data->input;
    const auto& mesh = input.mesh();
    const auto sample = input.sample(index);
    Bodies bodies(data->job, sample.frame);
    const auto high = pack(sample.sourcePoints);
    auto low = pack(sample.receiverPoints);
    PoseSurfaces s{mesh.source(), mesh.receiver(), high, low, {input.spec().denominator}, bodies.views};
    auto result = fitPose(s, opts, check);
    return {diagnostics(result), std::move(bodies.info), fitFiles::digest(high), std::move(low),
            std::move(result.positions)};
}

Json run(const Task& task, const Json& options, const Progress& progress, const Checkpoint& check)
{
    check();
    const bool replay = !task.verifyHash.empty();
    Json req = options;
    FitPackage saved;
    if (replay)
    {
        saved = loadFitPackage(task.project, task.id, task.verifyHash);
        require(saved.snapshotId == task.snapshot.parent_path().filename().u8string() &&
                    saved.snapshotHash == task.expected,
                "Wrong fit source snapshot");
        req = Json::parse(saved.metadata).at("request");
    }
    else
        require(!fs::exists(task.project / "data/pyrrha/fits" / task.id), "Fit ID already used");
    const int frame = fitSpec::integer(req.at("frame"));
    auto opts = fitSpec::settings(req);
    progress("checking");
    Prepared input(task, check, progress);
    auto idx = input.index(frame);
    progress("fitting");
    auto result = input.fit(idx, opts, check);
    auto doc = input.describe("pyrrha.poseFit", task, req, opts);
    doc["targets"] = std::move(result.targets);
    doc["report"] = std::move(result.report);
    doc["accepted"] = result.accepted();
    doc["arrays"] = nullptr;
    if (result.accepted())
        doc["arrays"] = {{"fittedSha256", fitFiles::digest(result.fitted)},
                         {"originalSha256", fitFiles::digest(result.original)},
                         {"bytesPerArray", result.original.size() * sizeof(float)}};
    auto bytes = doc.dump() + "\n";
    progress(replay ? "comparing" : "publishing");
    check();
    auto sha = task.verifyHash;
    if (replay)
    {
        require(saved.metadata == bytes && saved.fitted == result.fitted &&
                    (!result.accepted() || saved.original == result.original),
                "Fit differs on independent replay");
        check();
    }
    else
        sha = fitFiles::publish(task.project, task.id, bytes, result.original, result.fitted, check);
    return {{"id", task.id},
            {"frame", frame},
            {"snapshotSha256", task.expected},
            {"manifestSha256", sha},
            {"accepted", result.accepted()},
            {"verified", replay}};
}
}

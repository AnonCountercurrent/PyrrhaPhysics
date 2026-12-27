#include "pose.h"
#include "clip_node.h"
#include "clip_capture.h"
#include "fit_scene.h"
#include "incremental_export.h"
#include "mesh_utils.h"
#include "mounted.h"
#include "nodes.h"
#include "sequence_watch.h"

#include <pyrrha/fit_clip.h>
#include <pyrrha/fit_package.h>
#include <pyrrha/clearance.h>
#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MTime.h>
#include <maya/MStringArray.h>
#include <nlohmann/json.hpp>
#include <limits>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;
using fitScene::require;

MString option(const MArgDatabase& flags, const char* key)
{
    MString value;
    check(flags.getFlagArgument(key, 0, value), "Missing clip inspection argument");
    return value;
}

Positions pack(const std::vector<double>& values)
{
    Positions result;
    result.reserve(values.size());
    for (double x : values)
    {
        require(std::isfinite(x) && std::abs(x) <= std::numeric_limits<float>::max(),
                "Cannot represent Maya points in the clip encoding");
        result.push_back(static_cast<float>(x));
    }
    return result;
}

struct BodySample
{
    Positions xyz;
    double rounding = 0.;
};

struct MidpointReport
{
    std::size_t count = 0, direct = 0;
    double peak = 0, lower = std::numeric_limits<double>::infinity();
    Json witness = nullptr;

    void compare(const Positions& a, const Positions& b, const BodySample& mid, const Indices& triangles,
                 const FitClip& clip, const Indices& cloth, double linearLowerMm, double time,
                 const std::string& name)
    {
        require(a.size() == b.size() && a.size() == mid.xyz.size(), "Collider vertex count changed");
        TrackingError largest;
        for (std::size_t i = 0; i < a.size(); i += 3)
        {
            double d2 = 0;
            for (int j = 0; j < 3; ++j)
            {
                const auto v = .5 * (double(a[i + j]) + b[i + j]) - mid.xyz[i + j];
                d2 += v * v;
            }
            require(std::isfinite(d2), "Non-finite midpoint");
            if (d2 > largest.distance * largest.distance) largest = {std::sqrt(d2), i / 3};
        }
        if (witness.is_null() || largest.distance > peak)
        {
            peak = largest.distance;
            witness = {{"time", time}, {"target", name}, {"vertex", largest.vertex}};
        }
        // Vertex error bounds the error of every barycentric point.
        // If that bound is inconclusive, test the actual midpoint surface.
        auto bound = linearLowerMm * .001 - largest.distance - mid.rounding;
        if (bound < clip.info().clearance)
        {
            auto actual = clip.at(time);
            auto rounded = pack(actual);
            double error = fitScene::compare(actual, rounded, "Rounded midpoint") * .001;
            auto nearest = surfaceDistance({rounded, cloth}, {mid.xyz, triangles});
            bound = nearest.distance - error - mid.rounding;
            ++direct;
            if (!(bound >= clip.info().clearance))
                throw std::runtime_error("Insufficient midpoint clearance for " + name +
                                         ", receiver face " + std::to_string(nearest.firstFace) +
                                         ", target face " + std::to_string(nearest.secondFace) +
                                         ", lower bound mm " + std::to_string(1000 * bound));
        }
        lower = std::min(lower, bound);
        ++count;
    }

    Json report() const
    {
        return {{"samples", count},
                {"directChecks", direct},
                {"maxDeviationMm", peak * 1000},
                {"targetLowerMm", count ? Json(lower * 1000) : Json(nullptr)},
                {"worst", witness}};
    }
};

struct Stamp
{
    fs::path file;
    std::uintmax_t bytes;
    fs::file_time_type time;

    explicit Stamp(const fs::path& path)
        : file(path), bytes(fs::file_size(path)), time(fs::last_write_time(path))
    {
    }
    void verify() const
    {
        require(fs::file_size(file) == bytes && fs::last_write_time(file) == time,
                "Fit clip or snapshot changed during scene inspection");
    }
};

class Audit
{
    fs::path root;
    Network high, low;
    Mounted mounted;
    std::string sha;
    std::unique_ptr<FitClip> clip;
    std::unique_ptr<BakeInput> snapshot;
    Json meta;
    std::vector<Stamp> files;
    std::vector<ContactMesh> bodies;
    std::vector<BodySample> previous;
    std::unique_ptr<PreviewCapture> capture;
    SequenceWatch watch;
    MidpointReport middle;
    double knotLower = std::numeric_limits<double>::infinity();
    std::size_t exactKnots = 0;
    std::size_t count = 0, total = 0, keys = 0;
    double lowMm = 0., highMm = 0., roundingMm = 0., timeError = 0.;
    bool midpoints = false;
    bool comparing = false;

    void validate()
    {
        watch.verify();
        require(!MAnimControl::isPlaying(), "Stop playback during clip inspection");
        require(projectRoot() == root, "Project changed during fit clip inspection");
        const auto& info = clip->info();
        const auto& spec = mounted.result.spec;
        require(identity(high.cache) == info.cacheId &&
                    identity(high.result) == snapshot->spec().sourceId &&
                    identity(low.input) == info.receiverId && standaloneMesh(low.parent).input == low.input,
                "Changed receiver or mounted output");
        mounted.verify(high);
        auto cfg = settings(high);
        require(cfg.start == spec.start && cfg.end == spec.end &&
                    MPlug(high.solver, Solver::substeps).asInt() == info.substeps,
                "Solver range or substeps differ from the captured result");
    }

    void open(const MArgDatabase& args)
    {
        require(!MAnimControl::isPlaying(), "Stop playback before checking a motion clip");
        root = projectRoot();
        sha = option(args, "-sh").asUTF8();
        clip = std::make_unique<FitClip>(root, option(args, "-id").asUTF8(), sha);
        const auto& info = clip->info();
        require(info.motion(), "Choose an accepted checked-motion clip");
        high = network(option(args, "-cl"));
        low = standaloneMesh(named(option(args, "-tg")));
        require(identity(low.input) == info.receiverId && identity(high.cloth) == info.clothId &&
                    identity(high.cache) == info.cacheId,
                "Different low receiver, cloth or cache");
        require(destination(plug(low.input, "outMesh"), Cloth::id, Cloth::input).isNull() &&
                    destination(plug(low.input, "outMesh"), ColliderNode::id, ColliderNode::input).isNull(),
                "Choose an independent low receiver");
        mounted.read(high, true);
        const auto& result = mounted.result;
        const auto& spec = result.spec;
        require(spec.physics && spec.jobId == info.jobId && spec.physics->substeps == info.substeps &&
                    result.inputHash == info.inputHash && result.outputHash == info.outputHash &&
                    spec.fps == info.fps,
                "Different physical result, frame rate or substeps");
        auto source = root / "data/pyrrha/bakes" / info.snapshotId;
        auto folder = root / "data/pyrrha/fitClips" / info.id;
        for (auto file : {"clip.json", "clip.sha256", "points.bin", "original.bin"})
            files.emplace_back(folder / file);
        if (info.substeps > 1) files.emplace_back(folder / "substeps.bin");
        for (auto file : {"snapshot.json", "snapshot.sha256", "layout.bin", "poses.bin"})
            files.emplace_back(source / file);
        snapshot = std::make_unique<BakeInput>(source / "snapshot.json", Checkpoint{},
                                               BakeInput::Verification::sampled);
        const auto& config = snapshot->spec();
        require(snapshot->hash() == info.snapshotHash && config.kind == ReceiverKind::mesh &&
                    config.receiverId == info.receiverId && config.sourceId == identity(high.result) &&
                    config.cacheId == info.cacheId && snapshot->cache().spec.jobId == info.jobId &&
                    snapshot->cache().outputHash == info.outputHash,
                "Different pose snapshot");
        meta = Json::parse(clip->metadata());
        auto captured = Json::parse(snapshot->description());
        require(captured.at("source") == meta.at("source") &&
                    captured.at("receiver") == meta.at("receiver") &&
                    config.denominator == meta.at("denominator"),
                "Different captured meshes");
        midpoints = capture || args.isFlagSet("-mp");
        total = meta.at("intervals").size() + 1;
        MDGContext context(MTime(spec.start, MTime::uiUnit()));
        MDGContextGuard guard(context);
        mounted.verifyFrame(high, spec.start);
        auto bind = fitScene::receiver(low, *snapshot, spec.start);
        fitScene::compare(bind.xyz, snapshot->mesh().receiverBind, "Low receiver at bind");
        auto current = settings(high);
        current.physics.emplace();
        bodies = readColliders(current, high);
        const auto& refs = meta.at("frames").front().at("targets");
        require(bodies.size() == spec.physics->colliders.size() && bodies.size() == refs.size(),
                "Different number of active targets");
        for (std::size_t i = 0; i < refs.size(); ++i)
        {
            const auto& target = spec.physics->colliders.at(i);
            const auto& ref = refs.at(i);
            require(target.id == ref.at("id") && target.topologyHash == ref.at("topologyHash") &&
                        target.vertices == ref.at("vertices") && target.faces == ref.at("faces"),
                    "Fit clip and physical targets differ");
        }
    }

    void key(int frame)
    {
        mounted.verifyFrame(high, frame);
        const auto& times = snapshot->spec().frames;
        auto index = std::lower_bound(times.begin(), times.end(), frame);
        require(index != times.end() && *index == frame, "Missing frame in pose snapshot");
        auto captured = snapshot->sample(index - times.begin());
        auto record = clip->sample(frame);
        const auto& row = meta.at("frames").at(keys);
        const auto source = pack(captured.sourcePoints);
        const auto base = pack(captured.receiverPoints);
        require(fitPointsDigest(source) == row.at("sourceSha256") &&
                    fitPointsDigest(base) == row.at("originalSha256"),
                "Clip and pose frame differ");
        auto displayed = fitScene::receiver(low, *snapshot, frame);
        lowMm = std::max(lowMm, fitScene::compare(displayed.xyz, record.original, "Animated receiver"));
        SequenceFrame live;
        live.frame = frame;
        auto driver = sampleSequenceMesh(high, MObject::kNullObj, {}, false, live, false);
        require(driver.corners == snapshot->mesh().sourceFaces, "Mounted source topology changed");
        highMm = std::max(highMm, fitScene::compare(live.xyz, captured.sourcePoints, "Mounted source"));
        if (capture) capture->visit(frame, record.fitted);
        ++keys;
    }

    void timeCheck(double desired)
    {
        const auto evaluated = MPlug(high.cache, Cache::time).asMTime().as(MTime::uiUnit());
        const double delta = std::abs(evaluated - desired);
        require(delta <= 1.e-7, "Cache time differs from the requested Maya subframe");
        timeError = std::max(timeError, delta);
    }

    std::vector<BodySample> targets(bool midpoint)
    {
        auto cfg = settings(high);
        cfg.physics.emplace();
        auto active = readColliders(cfg, high);
        require(active.size() == bodies.size(), "Changed enabled collider count");
        std::vector<BodySample> points(active.size());
        for (std::size_t i = 0; i < points.size(); ++i)
        {
            const auto& ref = mounted.result.spec.physics->colliders.at(i);
            const auto& live = cfg.physics->colliders.at(i);
            const auto& mesh = active[i];
            if (!(live.id == ref.id && live.topologyHash == ref.topologyHash && live.radius == ref.radius &&
                  live.strength == ref.strength && live.friction == ref.friction &&
                  live.selfContact == ref.selfContact &&
                  mesh.node == bodies[i].node && mesh.input == bodies[i].input &&
                  mesh.parent == bodies[i].parent && mesh.topology == bodies[i].topology))
                throw std::runtime_error("Changed collider settings or topology for " + ref.id);
            auto data = MPlug(mesh.node, ColliderNode::input).asMObject();
            auto matrix = worldMatrix(MPlug(mesh.node, ColliderNode::matrix));
            auto& item = points[i];
            item.xyz = worldPoints(data, matrix, &item.rounding);
            roundingMm = std::max(roundingMm, 1000 * item.rounding);
            if (!midpoint)
            {
                const auto& expected =
                    count ? meta.at("intervals").at(count - 1).at("targetSha256").at(i)
                          : meta.at("frames").front().at("targets").at(i).at("targetSha256");
                if (fitPointsDigest(item.xyz) != expected)
                    throw std::runtime_error("Animated target differs from capture: " + ref.id);
            }
        }
        return points;
    }

    void checkKnot(const std::vector<BodySample>& current)
    {
        const auto& bounds =
            meta.at("intervals").at(count ? count - 1 : 0).at("checked").at("targetLowerMm");
        for (std::size_t i = 0; i < current.size(); ++i)
        {
            const auto& target = current[i];
            double lower = bounds.at(i).get<double>() * .001 - target.rounding;
            if (lower < clip->info().clearance)
            {
                const auto cloth = clip->knot(count);
                const auto pair = surfaceDistance({cloth, snapshot->mesh().receiverFaces},
                                                  {target.xyz, bodies[i].topology});
                lower = pair.distance - target.rounding;
                ++exactKnots;
                if (!(lower >= clip->info().clearance))
                    throw std::runtime_error(
                        "Insufficient target clearance after Maya rounding: " + identity(bodies[i].node) +
                        ", receiver face " + std::to_string(pair.firstFace) + ", target face " +
                        std::to_string(pair.secondFace));
            }
            knotLower = std::min(knotLower, lower);
        }
    }

    void visit(double time)
    {
        const auto& m = clip->info();
        std::vector<BodySample> current;
        {
            MDGContext context(MTime(time, MTime::uiUnit()));
            MDGContextGuard guard(context);
            timeCheck(time);
            if (count % m.substeps == 0)
                key(m.first + static_cast<int>(count / m.substeps));
            else
                clip->knot(count);
            current = targets(false);
            checkKnot(current);
        }
        if (count && midpoints && !current.empty())
        {
            double half = m.first + (double(count) - .5) / m.substeps;
            MDGContext context(MTime(half, MTime::uiUnit()));
            MDGContextGuard guard(context);
            timeCheck(half);
            const auto mid = targets(true);
            const auto& bounds = meta.at("intervals").at(count - 1).at("checked").at("targetLowerMm");
            for (std::size_t i = 0; i < mid.size(); ++i)
                middle.compare(previous.at(i).xyz, current[i].xyz, mid[i], bodies[i].topology, *clip,
                               snapshot->mesh().receiverFaces, bounds.at(i).get<double>(), half,
                               identity(bodies[i].node));
        }
        previous = std::move(current);
    }

    Json description() const
    {
        const auto& m = clip->info();
        Json doc = {{"id", m.id},
                    {"manifestSha256", sha},
                    {"job", m.jobId},
                    {"snapshot", m.snapshotId},
                    {"receiver", fitScene::pathOf(low.input).asUTF8()},
                    {"source", fitScene::pathOf(high.result).asUTF8()},
                    {"firstFrame", m.first},
                    {"lastFrame", m.last},
                    {"substeps", m.substeps},
                    {"targets", bodies.size()},
                    {"total", total},
                    {"completed", count},
                    {"checkMidpoints", midpoints}};
        if (capture) capture->describe(doc);
        return doc;
    }

  protected:
    void enableCapture(bool review)
    {
        comparing = review;
        capture = std::make_unique<PreviewCapture>();
    }

  public:
    std::string token;
    bool left() const { return watch.left; }

    MString begin(const MArgDatabase& flags, bool synchronous, const MString& id)
    {
        token = id.asUTF8();
        require(synchronous || (token.size() == 32 &&
                                token.find_first_not_of("0123456789abcdef") == std::string::npos),
                "Use a fresh 32-digit audit token");
        open(flags);
        watch.start([this] {
            if (capture) capture->abort();
        });
        if (comparing)
        {
            const std::string key = option(flags, "-ri").asUTF8();
            capture->compare(root, key, option(flags, "-rh").asUTF8());
            const auto source = root / "data/pyrrha/clipReceivers" / key;
            for (auto file : {"receiver.json", "receiver.sha256", "receiver.bin"})
                files.emplace_back(source / file);
        }
        if (capture)
            capture->open(root, {token, clip->info().id, sha, {}, {}}, named(option(flags, "-pv")),
                          low.input, watch);
        watchOutput(watch, high, low, MObject::kNullObj);
        watch.upstream(high.solver);
        for (const auto& contact : bodies)
        {
            watch.upstream(contact.node);
            watch.shape(contact.input);
        }
        validate();
        if (!synchronous) return utf8(description().dump());
        while (count < total)
            step();
        return finish();
    }

    int step()
    {
        require(count < total, "All motion samples already checked");
        const auto& info = clip->info();
        const double time = info.first + double(count) / info.substeps;
        try
        {
            validate();
            visit(time);
            watch.verify();
        }
        catch (const std::exception& e)
        {
            const auto start = count ? (count - 1) / info.substeps : 0;
            const auto sub = count ? (count - 1) % info.substeps + 1 : 0;
            throw std::runtime_error("Clip from frame " + std::to_string(info.first + int(start)) +
                                     ", substep " + std::to_string(sub) + " of " +
                                     std::to_string(info.substeps) + ": " + e.what());
        }
        return static_cast<int>(++count);
    }

    ClipSource consume()
    {
        require(midpoints, "Inspect the motion with midpoint checks before preview");
        finish();
        return {low.input, clip->info(), sha};
    }

    MString finish()
    {
        require(count == total && keys == meta.at("frames").size(), "Incomplete motion inspection");
        validate();
        for (const auto& f : files)
            f.verify();
        // Detect a newly enabled or newly created collider after the last slice.
        {
            MDGContext context(MTime(clip->info().last, MTime::uiUnit()));
            MDGContextGuard guard(context);
            targets(true);
        }
        watch.verify();
        FitClip fresh(root, clip->info().id, sha);
        require(fresh.metadata() == clip->metadata(), "Fit clip changed");
        auto result = description();
        result.update(Json{{"sceneChecked", true},
                           {"integerFrames", keys},
                           {"maxSourceErrorMm", highMm},
                           {"maxReceiverErrorMm", lowMm},
                           {"targetRoundingMm", roundingMm},
                           {"directKnotChecks", exactKnots},
                           {"targetLowerMm", bodies.empty() ? Json(nullptr) : Json(1000 * knotLower)},
                           {"timeErrorFrames", timeError},
                           {"midpoints", middle.report()}});
        if (capture) capture->finish(result);
        return utf8(result.dump());
    }
};

template <bool Compare> class CaptureAudit final : public Audit
{
    static MStatus restore(const MSelectionList& saved)
    {
        MSelectionList current;
        MStringArray a, b;
        if (MGlobal::getActiveSelectionList(current, true) && current.length() == saved.length() &&
            current.getSelectionStrings(a) && saved.getSelectionStrings(b) && a.length() == b.length())
        {
            unsigned i = 0;
            while (i < a.length() && a[i] == b[i])
                ++i;
            if (i == a.length()) return MS::kSuccess;
        }
        return MGlobal::setActiveSelectionList(saved);
    }

  public:
    int step()
    {
        // Evaluating a split-shading mesh can add the template's selected
        // components to the preview. Preserve selection per slice so edits
        // made by the user between calls are respected.
        MSelectionList saved;
        check(MGlobal::getActiveSelectionList(saved, true), "Read selection before preview sampling");
        int completed;
        try
        {
            completed = Audit::step();
        }
        catch (...)
        {
            restore(saved);
            throw;
        }
        check(restore(saved), "Restore selection after preview sampling");
        return completed;
    }

    MString begin(const MArgDatabase& flags, bool synchronous, const MString& id)
    {
        require(!synchronous, "Use a new begin ID for a preview capture");
        enableCapture(Compare);
        return Audit::begin(flags, false, id);
    }
};

using CheckClip = IncrementalExport<Audit, true>;
using CaptureClip = IncrementalExport<CaptureAudit<false>>;
using CheckReceiver = IncrementalExport<CaptureAudit<true>, true>;

MSyntax clipFlags(MSyntax syntax)
{
    syntax.addFlag("-cl", "-cloth", MSyntax::kString);
    syntax.addFlag("-tg", "-target", MSyntax::kString);
    syntax.addFlag("-id", "-clipId", MSyntax::kString);
    syntax.addFlag("-sh", "-manifestHash", MSyntax::kString);
    return syntax;
}
}

ClipSource consumeCheckedClip(const MString& token)
{
    auto session = CheckClip::take(token.asUTF8());
    return session->consume();
}

void* clipAuditCommand()
{
    return new CheckClip;
}
void closeClipAudit()
{
    CheckClip::close();
    CaptureClip::close();
    CheckReceiver::close();
}
MSyntax clipAuditSyntax()
{
    auto syntax = clipFlags(CheckClip::baseSyntax());
    syntax.addFlag("-mp", "-midpoints");
    return syntax;
}

void* checkReceiverCommand()
{
    return new CheckReceiver;
}

MSyntax checkReceiverSyntax()
{
    auto syntax = clipFlags(CheckReceiver::baseSyntax());
    syntax.addFlag("-pv", "-preview", MSyntax::kString);
    syntax.addFlag("-ri", "-receiverId", MSyntax::kString);
    syntax.addFlag("-rh", "-receiverHash", MSyntax::kString);
    return syntax;
}

void* clipCaptureCommand()
{
    return new CaptureClip;
}

MSyntax clipCaptureSyntax()
{
    auto syntax = clipFlags(CaptureClip::baseSyntax());
    syntax.addFlag("-pv", "-preview", MSyntax::kString);
    return syntax;
}
}

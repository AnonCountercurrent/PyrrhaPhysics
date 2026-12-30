#include "constraints.h"
#include "display_mesh.h"
#include "mounted.h"
#include "sample_grid.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/contact_cache.h>
#include <pyrrha/digest.h>
#include <pyrrha/grip_contact.h>
#include <pyrrha/drives.h>
#include <pyrrha/reach.h>
#include <nlohmann/json.hpp>

#include <maya/MAnimControl.h>
#include <maya/MArgList.h>
#include <maya/MComputation.h>
#include <maya/MDGContextGuard.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;
using Point = std::array<double, 3>;

void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

int integer(const Json& args, const char* key)
{
    const auto& x = args.at(key);
    require(x.is_number_integer() && x >= -100000000 && x <= 100000000, "Invalid grip index or frame");
    return x.get<int>();
}

Point point(const Positions& positions, unsigned index)
{
    Point p;
    for (int i = 0; i < 3; ++i) p[i] = positions.at(3ull*index+i);
    return p;
}

Point millimetres(Point p)
{
    for (auto& x : p)
    {
        x *= 1000;
        require(std::isfinite(x), "Invalid grip coordinate");
    }
    return p;
}

struct Progress
{
    MComputation m;
    Progress() { m.beginComputation(); }
    ~Progress() { m.endComputation(); }
    void check()
    {
        if (m.isInterruptRequested()) throw std::runtime_error("Grip check cancelled");
    }
};

struct Study
{
    Channel channel;
    Network n;
    Job job;
    Positions rest;
    ReachPaths paths;
    std::vector<double> areas;
    std::string id;
    std::size_t driver = 0, index = 0;
    unsigned local = 0;
    std::vector<Binding> live;
    Mounted cache;
    bool mounted;
    Json report;

    Study(const MString& name, const Json& args, Progress& progress)
        : channel(weightChannel(named(name))), n(weightMeshes(channel)), id(identity(channel.node)),
          mounted(args.at("cached").get<bool>())
    {
        require(!channel.followsInput(), "Choose a Grab or Attach channel");
        auto& spec = job.spec;
        spec = settings(n);
        spec.jobId = spec.clothId;
        job.triangles = meshIndices(inputMesh(n), spec.vertices);
        const auto hash = topologyHash(spec.vertices, job.triangles);
        if (mounted)
        {
            auto poll = [&] { progress.check(); };
            cache.read(n, false);
            const auto& source = cache.result;
            require(source.topologyHash == hash && source.spec.physics.has_value(), "Different grip cache topology");
            auto folder = cache.manifest.parent_path();
            auto root = fs::weakly_canonical(folder);
            for (auto file : {"job.json", "input", "input/triangles.bin", "input/samples.bin",
                              "input/motion.bin", "input/colliderTriangles.bin", "input/driveVertices.bin",
                              "input/driveWeights.bin", "input/targets.bin", "input/strengths.bin", "input/slideNormals.bin"})
                require(fs::weakly_canonical(folder/file) == root/file, "Redirected grip input");
            job = loadJob(folder/"job.json", poll);
            require(job.inputHash == source.inputHash && job.topologyHash == hash &&
                    spec.clothId == source.spec.clothId && spec.jobId == source.spec.jobId,
                    "Grip input differs from the mounted result");
            rest = inputFrame(job, spec.start);
            report["jobId"] = spec.jobId;
        }
        else
        {
            readPhysics(spec, n, job.triangles);
            require(spec.physics->restFrame == spec.start && spec.physics->substeps > 0,
                    "Bind the start frame before checking the grip");
            live = readDrives(spec, n, job.triangles, job.driveMap);
            const auto frame = MTime(spec.start, MTime::uiUnit());
            auto now = MAnimControl::currentTime();
            if (now != frame)
            {
                MDGContextGuard refresh{MDGContext(now)};
                inputMesh(n);
                MPlug(n.cloth, Cloth::matrix).asMObject();
            }
            MDGContextGuard guard{frame == now ? MDGContext::fsNormal : MDGContext(frame)};
            auto data = inputMesh(n);
            std::uint32_t count;
            require(meshIndices(data, count) == job.triangles && count == spec.vertices,
                    "Changed rest mesh for grip");
            rest = worldPoints(data, worldMatrix(MPlug(n.cloth, Cloth::matrix)));
            validateSurface(rest, job.triangles);
            job.topologyHash = hash;
        }
        const auto& p = *spec.physics;
        const auto vertex = integer(args, "vertex");
        require(vertex >= 0 && vertex < spec.vertices, "Choose an active grip vertex");
        for (; driver < p.drives.size() && p.drives[driver].id != id; ++driver)
            index += p.drives[driver].points;
        require(driver < p.drives.size(), "No weighted grip in this source");
        const auto& d = p.drives[driver];
        require(d.kind == "grab" || d.kind == "attach", "Choose a Grab or Attach channel");
        const auto end = index+d.points;
        const auto begin = index;
        while (index < end && job.driveMap.vertices.at(index) != vertex) ++index;
        require(index < end, "Choose an active grip vertex");
        local = static_cast<unsigned>(index - begin);
        paths = restPaths({rest, job.triangles}, p.fixed, vertex);
        areas = driveAreas({rest, job.triangles}, p.fixed);
        double area = 0;
        for(auto i = begin; i < end; ++i)
            area += areas.at(job.driveMap.vertices.at(i)) * job.driveMap.weights.at(i);
        report["areaMm2"] = area * 1.e6;
        if(d.kind == "grab") report["grabStiffness"] = d.grabStiffness;
        report.update(Json{{"nodeId", id}, {"clothId", spec.clothId}, {"topologyHash", hash},
                           {"vertex", vertex}, {"weight", job.driveMap.weights.at(index)},
                           {"paths", paths.paths}, {"restMm", 1000*paths.length}, {"bindFrame", d.bindFrame},
                           {"substeps", p.substeps}, {"start", spec.start}, {"end", spec.end},
                           {"pointCount", d.points}});
    }

    // The cached drive stream includes follow and every overlapping point target.
    // Disks and one-sided holds have separate energies. Exclude both here.
    Json combined(const DriveSample& sample, Point actual) const
    {
        Goal goal;
        std::size_t start = 0;
        unsigned contributors = 0, slides = 0, channelIndex = 0;
        const auto& map = job.driveMap;
        for(const auto& d : job.spec.physics->drives)
        {
            const auto first = map.vertices.begin()+start;
            const auto last = first+d.points;
            const auto it = std::lower_bound(first,last,paths.vertex);
            const auto strength = sample.strengths.at(channelIndex++);
            start += d.points;
            if(it==last || *it!=paths.vertex || strength<=0) continue;
            if(d.usesNormal()) { ++slides; continue; }
            const auto k = static_cast<unsigned>(it-map.vertices.begin());
            goal.add(map.weights.at(k),strength,point(sample.targets,k),d.grabStiffness);
            ++contributors;
        }
        Json result{{"channels",contributors},{"influence",goal.influence},{"slides",slides}};
        if(contributors)
        {
            result["targetMm"] = millimetres(goal.position);
            for(int k=0; k<3; ++k) actual[k] = goal.position[k]-actual[k];
            result["deltaMm"] = millimetres(actual);
        }
        return result;
    }

    void sweep(const Json& args, Progress& progress)
    {
        const auto& s = job.spec;
        const auto& p = *s.physics;
        const int first = integer(args, "firstFrame"), last = integer(args, "lastFrame");
        require(first >= s.start && first <= last && last <= s.end &&
                (std::int64_t(last)-first)*p.substeps < 4096, "Choose at most 4096 grip samples");
        const int low = (first-s.start)*p.substeps, high = (last-s.start)*p.substeps;
        std::optional<DriveReader> reader;
        DriveSample sample;
        const auto now = MAnimControl::currentTime();
        if (mounted)
        {
            reader.emplace(job);
            for (int i = 0; i < low; ++i)
            {
                progress.check();
                reader->read(i, sample);
            }
        }
        else
        {
            MDGContextGuard refresh{MDGContext(MTime(first == s.start ? first+1 : first-1, MTime::uiUnit()))};
            MPlug(channel.node, Constraint::target).asMObject();
            MPlug(channel.node, Constraint::strength).asDouble();
        }
        auto rows = Json::array();
        for (int step = low; step <= high; ++step)
        {
            progress.check();
            const double frame = gridFrame(s.start, step, p.substeps);
            Point target;
            double strength;
            if (mounted)
            {
                reader->read(step, sample);
                target = point(sample.targets, static_cast<unsigned>(index));
                strength = sample.strengths.at(driver);
            }
            else
            {
                const auto& binding = live.at(driver);
                const MTime time(frame, MTime::uiUnit());
                MDGContextGuard guard{now == time ? MDGContext::fsNormal : MDGContext(time)};
                const auto matrix = worldMatrix(MPlug(channel.node, Constraint::target));
                const auto x = binding.offsets[local] * matrix;
                for (int k = 0; k < 3; ++k) target[k] = static_cast<float>(x[k]*.01);
                strength = static_cast<float>(driveStrength(binding));
            }
            Json row = {{"frame", frame}, {"targetMm", millimetres(target)}, {"strength", strength}};
            if (paths.length)
                row["requiredMm"] = paths.required(rest, target)*1000;
            if (mounted && (!(step%p.substeps) || !cache.result.substepIndexHash.empty()))
            {
                const auto actual = point(outputSample(cache.result, frame), paths.vertex);
                Point error;
                for (int k = 0; k < 3; ++k) error[k] = target[k]-actual[k];
                row["observedMm"] = millimetres(actual);
                row["deltaMm"] = millimetres(error);
                row["combined"] = combined(sample, actual);
            }
            rows.push_back(std::move(row));
        }
        if (mounted) cache.verify(n);
        report["rows"] = std::move(rows);
    }

    std::vector<double> proximity(const Json& args, Progress& progress)
    {
        const auto& options = args.at("contact");
        const auto frame = integer(options,"frame"), side = integer(options,"side");
        const auto limit = options.at("limitMm").get<double>()*.001;
        const auto preserve = options.at("preserve").get<bool>();
        const auto vertex = paths.vertex;
        if(!mounted) cache.read(n,false);
        const auto& source = cache.result;
        const auto& s = source.spec;
        require(s.physics && s.clothId == job.spec.clothId && source.topologyHash == job.topologyHash &&
                options.at("jobId") == s.jobId && frame >= s.start && frame <= s.end,
                "Different grip contact version or frame");
        const auto& bodies = s.physics->colliders;
        auto found = std::find_if(bodies.begin(),bodies.end(),[&](const auto& body) {
            return options.at("body") == body.id;
        });
        require(found != bodies.end(), "Choose a recorded grip collider");
        const auto k = std::size_t(found-bodies.begin());
        const auto& folder = source.directory;
        require(fs::weakly_canonical(folder/"output/contact.bin") ==
                fs::weakly_canonical(folder)/"output/contact.bin", "Redirected grip recording");
        auto poll = [&] { progress.check(); };
        ContactCache recording(source,poll);
        const auto body = recording.read(frame);
        const auto xyz = outputFrame(source,frame);
        const auto radii = found->radius + .5*s.physics->thickness;
        const auto& physics = *job.spec.physics;
        std::vector<double> paint(s.vertices);
        if(mounted)
        {
            const auto start = index-local;
            for(unsigned j=0; j<physics.drives[driver].points; ++j)
                paint.at(job.driveMap.vertices.at(start+j)) = job.driveMap.weights.at(start+j);
        }
        else
        {
            const auto weights = readWeights(channel,job.topologyHash,s.vertices);
            for(unsigned i=0; i<s.vertices; ++i) paint.at(i) = weights[i];
        }
        auto result = gripContact({xyz,job.triangles},physics.fixed,paint,body.at(k),
                                  recording.triangles().at(k),radii,limit,side,preserve,poll);
        Indices accepted, excluded;
        std::array<unsigned,3> counts{};
        double nearest = std::numeric_limits<double>::infinity(), farthest = -nearest;
        std::uint32_t nearestVertex = 0, farthestVertex = 0;
        double area = 0;
        Json center;
        bool included = false;
        for(const auto& point : result.samples)
        {
            const auto v = point.vertex;
            const auto& b = point.proxy;
            if(b.margin <= limit) ++counts.at(b.side+1);
            (point.selected ? accepted : excluded).push_back(v);
            if(b.margin < nearest) { nearest = b.margin; nearestVertex = v; }
            if(b.margin > farthest) { farthest = b.margin; farthestVertex = v; }
            if(!result.weights.empty()) area += result.weights[v]*areas[v];
            if(v == vertex)
            {
                center = {{"proxyMm",b.margin*1000},{"targetMm",point.target.margin*1000},
                          {"proxyFace",b.face},{"targetFace",point.target.face},
                          {"proxySide",b.side},{"targetSide",point.target.side}};
                included = point.selected;
            }
        }
        require(!center.is_null(), "Choose a driven, non-fixed grip vertex");
        cache.verify(n);
        const bool possible = included && !result.weights.empty();
        Json summary{{"jobId",s.jobId},{"body",found->id},{"frame",frame},{"radiiMm",1000*radii},
                     {"center",std::move(center)},{"includesCenter",included},{"counts",counts},
                     {"nearestMm",nearest*1000},{"nearestVertex",nearestVertex},
                     {"farthestMm",farthest*1000},{"farthestVertex",farthestVertex},
                     {"weight",result.original},{"retained",result.retained},
                     {"canApply",possible && !mounted && !excluded.empty()},
                     {"accepted",std::move(accepted)},{"excluded",std::move(excluded)}};
        if(possible)
        {
            summary["sum"] = preserve ? result.original : result.retained;
            summary["areaMm2"] = area*1.e6;
        }
        // Recompute from both sources before selecting or replacing a patch.
        // Even a change of collider with an identical mask expires the preview.
        Json stamp{options,vertex,mounted,id,s.clothId,source.topologyHash,source.outputHash,
                   source.contactIndexHash,report.at("bindFrame"),physics.drives.at(driver).grabStiffness,summary};
        const auto text = stamp.dump();
        Digest token;
        token.update(text.data(),text.size());
        token.update(paint.data(),paint.size()*sizeof(double));
        token.update(areas.data(),areas.size()*sizeof(double));
        if(!result.weights.empty())
            token.update(result.weights.data(),result.weights.size()*sizeof(double));
        summary["token"] = token.finish();
        if(!summary.at("canApply").get<bool>()) result.weights.clear();
        report["contact"] = std::move(summary);
        return std::move(result.weights);
    }

    std::vector<double> patch(const Json& args)
    {
        require(!mounted, "Use the live rest mesh to edit grip weights");
        const double radius = args.at("radiusMm").get<double>();
        require(radius > 0 && radius <= 1.e6, "Invalid grip radius");
        auto weights = gripWeights(paths, job.spec.physics->fixed, radius*.001, args.at("normalize").get<bool>());
        auto previous = readWeights(channel, job.topologyHash, job.spec.vertices);
        unsigned active = 0;
        double sum = 0, area = 0;
        Digest token;
        token.update(id.data(), id.size());
        const auto scale = job.spec.physics->drives.at(driver).grabStiffness;
        token.update(&scale, sizeof(scale));
        token.update(job.topologyHash.data(), job.topologyHash.size());
        const auto cloth = job.spec.clothId;
        token.update(cloth.data(), cloth.size());
        for (unsigned i = 0; i < weights.size(); ++i)
        {
            const double old = previous[i];
            token.update(&old, sizeof(old));
            if (weights[i] > 0) ++active;
            sum += weights[i];
            area += areas[i]*weights[i];
        }
        token.update(weights.data(), weights.size()*sizeof(double));
        report["patch"] = {{"vertices", active}, {"weightSum", sum}, {"center", weights.at(paths.vertex)},
                           {"areaMm2", area * 1.e6}, {"token", token.finish()}};
        return weights;
    }
};

// Validate the stored low-resolution result itself before Maya detaches
// a sculptable copy. Never use a downstream shape or a held display edit.
class GoalPoseSource final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            require(args.length() == 1 || args.length() == 2, "Choose a Goal and an optional reference.");
            const auto channel = weightChannel(named(args.asString(0)));
            const auto node = channel.node;
            require(!channel.followsInput() && MPlug(node, Constraint::kind).asShort() == Constraint::Goal,
                    "Choose a Goal without a target.");
            require(MPlug(node, Constraint::target).source().isNull() &&
                    MPlug(node, Constraint::targetMesh).source().isNull() &&
                    !MPlug(node, Constraint::targetId).asString().length(),
                    "Choose a Goal without a target.");
            const double t = MAnimControl::currentTime().as(MTime::uiUnit());
            const double frame = std::round(t);
            require(std::isfinite(frame) && std::abs(frame-t) < 1e-7 && std::abs(frame) < 1.e8,
                    "Choose a whole frame of the mounted simulation.");
            const auto n = weightMeshes(channel);
            if(args.length() == 2)
            {
                auto ref = named(args.asString(1));
                targetSource(ref);
                rigidMatrix(ref);
            }
            Mounted cache;
            cache.read(n, false);
            cache.verifyFrame(n, frame);
            const auto& s = cache.result.spec;
            require(bool(s.physics), "Choose a mounted physical simulation.");
            const auto weights = readWeights(channel, cache.result.topologyHash, s.vertices);
            unsigned count = 0;
            Digest digest;
            for(unsigned i=0; i<weights.length(); ++i)
            {
                const double w = weights[i];
                if(w > 0) ++count;
                digest.update(&w,sizeof(w));
            }
            require(count > 0, "Choose a Goal with nonzero vertex weights.");
            cache.verify(n);
            Json data{{"goal",identity(node)},{"cloth",identity(n.cloth)},{"cache",identity(n.cache)},
                      {"source",identity(n.result)},{"job",s.jobId},{"output",cache.result.outputHash},
                      {"frame",static_cast<int>(frame)},{"end",s.end},{"count",count},{"weights",digest.finish()}};
            setResult(utf8(data.dump()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};

class Grip final : public MPxCommand
{
    MDGModifier edit;
    bool changed = false;
public:
    bool isUndoable() const override { return changed; }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto status = edit.doIt();
        if (!status) edit.undoIt();
        return status;
    }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            require(args.length() == 2, "Pass the channel and grip options");
            const std::string text = args.asString(1).asUTF8();
            require(text.size() < 2048, "Unexpected grip options");
            auto request = Json::parse(text);
            Progress progress;
            Study study(args.asString(0), request, progress);
            const bool contact = request.contains("contact");
            std::vector<double> weights;
            if (contact) weights = study.proximity(request,progress);
            else if (request.contains("apply")) weights = study.patch(request);
            else
            {
                study.sweep(request, progress);
                if (!study.mounted) study.patch(request);
            }
            if (request.contains("apply"))
            {
                const auto& preview = study.report.at(contact ? "contact" : "patch");
                require(!weights.empty() && !study.mounted && request.at("apply").is_string() &&
                        request.at("apply") == preview.at("token"),
                        "Grip preview changed");
                const auto& channel = study.channel;
                MFnDependencyNode owner(channel.node);
                require(!owner.isLocked() && !owner.isFromReferencedFile() &&
                        !MPlug(channel.node, channel.weights).isLocked() &&
                        !MPlug(channel.node, channel.topology).isLocked(), "Choose an editable grip map");
                MDoubleArray values(static_cast<unsigned>(weights.size()), 0.);
                for (unsigned i = 0; i < values.length(); ++i) values[i] = weights[i];
                storeWeights(edit, channel, study.job.topologyHash, values);
                check(redoIt(), "Store grip patch");
                changed = true;
            }
            setResult(utf8(study.report.dump()));
            return MS::kSuccess;
        }
        catch (const std::exception& e) { return error(e); }
    }
};
}
void* gripCommand() { return new Grip; }
void* goalPoseSourceCommand() { return new GoalPoseSource; }
}

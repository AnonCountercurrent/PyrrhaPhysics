#include "pose.h"
#include "fit_scene.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"
#include "sequence_mesh.h"
#include "mesh_utils.h"

#include <pyrrha/bake_job.h>
#include <pyrrha/fit_package.h>
#include <pyrrha/pose_fit.h>

#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MDagModifier.h>
#include <maya/MFnDagNode.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MPxCommand.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <limits>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;
void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

MString value(const MArgDatabase& args, const char* key)
{
    MString result;
    check(args.getFlagArgument(key, 0, result), "Missing fit parameter");
    return result;
}

using fitScene::compare;
using fitScene::pathOf;
using fitScene::receiver;

struct Inspection
{
    Network high, low;
    Mounted mounted;
    FitPackage fit;
    std::unique_ptr<BakeInput> snapshot;
    std::string id, sha;
    Json meta;
    GuardSettings options;
    std::vector<ContactMesh> contacts;
    std::vector<Positions> points;
    std::vector<SurfaceView> surfaces;
    double bodyRounding = 0;

    explicit Inspection(const MArgDatabase& args)
    {
        require(!MAnimControl::isPlaying(), "Stop playback before fitting");
        id = value(args, "-id").asUTF8();
        sha = value(args, "-sh").asUTF8();
        auto root = projectRoot();
        fit = loadFitPackage(root, id, sha);
        require(fit.accepted(), "Fit does not meet the error limit");
        require(std::abs(MAnimControl::currentTime().as(MTime::uiUnit()) - fit.frame) < 1.e-7,
                "Go to the chosen fit frame first");
        high = network(value(args, "-cl"));
        low = standaloneMesh(named(value(args, "-tg")));
        require(identity(low.input) == fit.receiverId && identity(high.cloth) == fit.clothId &&
                    identity(high.cache) == fit.cacheId,
                "Different receiver, cloth or cache");
        MDagPath path;
        check(MDagPath::getAPathTo(low.input, path), "Find receiver");
        requireEditableMesh(path);
        require(!plug(low.input, "inMesh").isLocked(), "Locked receiver input");
        require(destination(plug(low.input, "outMesh"), Cloth::id, Cloth::input).isNull() &&
                    destination(plug(low.input, "outMesh"), ColliderNode::id, ColliderNode::input).isNull(),
                "Choose an independent receiver, outside the simulation and colliders");
        mounted.read(high, true);
        auto& cache = mounted.result;
        require(cache.spec.jobId == fit.jobId && cache.inputHash == fit.inputHash &&
                    cache.outputHash == fit.outputHash,
                "Different mounted result");
        auto file = root / "data/pyrrha/bakes" / fit.snapshotId / "snapshot.json";
        snapshot = std::make_unique<BakeInput>(file, Checkpoint{}, BakeInput::Verification::sampled);
        require(snapshot->hash() == fit.snapshotHash && snapshot->spec().kind == ReceiverKind::mesh &&
                    snapshot->spec().receiverId == fit.receiverId &&
                    snapshot->spec().sourceId == identity(high.result) &&
                    snapshot->spec().cacheId == fit.cacheId && snapshot->cache().spec.jobId == fit.jobId &&
                    snapshot->cache().outputHash == fit.outputHash,
                "Different pose snapshot");
        meta = Json::parse(fit.metadata);
        auto source = Json::parse(snapshot->description());
        require(meta.at("source") == source.at("source") && meta.at("receiver") == source.at("receiver"),
                "Fit and captured meshes differ");
        const auto& request = meta.at("request");
        options.clearance = request.at("clearanceMm").get<double>() * .001;
        options.budget = request.at("budgetMm").get<double>() * .001;
        options.locked = request.at("locked").get<Indices>();
        {
            auto start = cache.spec.start;
            MDGContext context(MTime(start, MTime::uiUnit()));
            MDGContextGuard guard(context);
            mounted.verifyFrame(high, start);
            auto bind = receiver(low, *snapshot, start);
            compare(bind.xyz, snapshot->mesh().receiverBind, "Receiver at bind");
        }
        mounted.verifyFrame(high, fit.frame);
        const auto& frames = snapshot->spec().frames;
        auto item = std::find(frames.begin(), frames.end(), fit.frame);
        require(item != frames.end(), "Missing chosen fit frame");
        auto sample = snapshot->sample(item - frames.begin());
        compare(sample.receiverPoints, fit.original, "Captured low surface");
        SequenceFrame displayed;
        displayed.frame = fit.frame;
        auto driver = sampleSequenceMesh(high, MObject::kNullObj, {}, false, displayed, false);
        require(driver.corners == snapshot->mesh().sourceFaces, "Source polygon order changed");
        compare(displayed.xyz, sample.sourcePoints, "Mounted source");
    }

    void readTargets()
    {
        Spec current = settings(high);
        current.physics.emplace();
        surfaces.clear();
        points.clear();
        bodyRounding = 0;
        contacts = readColliders(current, high);
        const auto& targets = meta.at("targets");
        require(contacts.size() == targets.size(), "Enabled collision bodies changed");
        points.reserve(contacts.size());
        for (std::size_t i = 0; i < contacts.size(); ++i)
        {
            const auto& live = current.physics->colliders[i];
            const auto& row = targets.at(i);
            require(live.id == row.at("id") && live.topologyHash == row.at("topologyHash"),
                    "Different collision target");
            auto& c = contacts[i];
            double rounding = 0;
            auto data = MPlug(c.node, ColliderNode::input).asMObject();
            auto matrix = worldMatrix(MPlug(c.node, ColliderNode::matrix));
            points.push_back(worldPoints(data, matrix, &rounding));
            require(fitPointsDigest(points.back()) == row.at("targetSha256"),
                    "Animated collision target changed at this frame");
            surfaces.push_back({points.back(), c.topology});
            bodyRounding = std::max(bodyRounding, rounding);
        }
    }

    MObject target() const
    {
        auto data = plug(low.input, "outMesh").asMObject();
        auto inverse = worldMatrix(plug(low.parent, "worldInverseMatrix").elementByLogicalIndex(0));
        std::vector<double> weights(fit.fitted.size() / 3, 1.);
        for (auto id : options.locked)
            weights.at(id) = 0.;
        return positionedMesh(data, fit.fitted, inverse, weights);
    }

    Json validate(bool installed)
    {
        readTargets();
        mounted.verifyFrame(high, fit.frame);
        if (installed) checkHistory(true);
        auto frame = receiver(low, *snapshot, fit.frame);
        auto mismatch = compare(frame.xyz, installed ? fit.fitted : fit.original, "Animated receiver");
        const auto& ref = snapshot->mesh();
        double rounding = 0.;
        auto surface = fit.fitted;
        if (installed)
        {
            auto data = plug(low.input, "outMesh").asMObject();
            auto matrix = worldMatrix(plug(low.parent, "worldMatrix").elementByLogicalIndex(0));
            surface = worldPoints(data, matrix, &rounding);
        }
        auto limits =
            checkPose({fit.original, ref.receiverFaces}, ref.receiverBind, surface, surfaces, options);
        const auto self = limits.self.distance - 2 * rounding;
        require(self >= options.clearance, "Not enough self clearance after Maya rounding");
        Json body = Json::array();
        for (auto& pair : limits.obstacles)
        {
            const auto lower = pair.distance - rounding - bodyRounding;
            require(lower >= options.clearance, "Not enough target clearance after Maya rounding");
            body.push_back(lower * 1000.);
        }
        mounted.verify(high);
        return {{"id", id},
                {"frame", fit.frame},
                {"installed", installed},
                {"maxPointErrorMm", mismatch},
                {"receiver", pathOf(low.input).asUTF8()},
                {"source", pathOf(high.result).asUTF8()},
                {"selfLowerMm", std::isinf(self) ? Json(nullptr) : Json(self * 1000.)},
                {"targetLowerMm", std::move(body)},
                {"movementMm", limits.movement * 1000.},
                {"worstSource", meta.at("report").at("after").at("worst")},
                {"furthestReceiver", limits.furthest}};
    }

    void checkHistory(bool installed) const
    {
        bool found = false;
        auto root = low.input;
        MItDependencyGraph it(root, MFn::kBlendShape, MItDependencyGraph::kUpstream);
        for (; !it.isDone(); it.next())
        {
            auto obj = it.currentItem();
            MFnDependencyNode node(obj);
            if (node.hasAttribute("pyrrhaFitFrame") && plug(obj, "pyrrhaFitFrame").asInt() == fit.frame)
            {
                require(installed, "This receiver already has a correction at the chosen frame");
                require(!found && node.hasAttribute("pyrrhaFitId") &&
                            node.hasAttribute("pyrrhaFitManifest") &&
                            std::string(plug(obj, "pyrrhaFitId").asString().asUTF8()) == id &&
                            std::string(plug(obj, "pyrrhaFitManifest").asString().asUTF8()) == sha,
                        "Different correction at this frame");
                found = true;
            }
        }
        require(found == installed, "Expected a tagged correction at the chosen frame");
    }
};

MString quoted(const MObject& shape)
{
    const std::string path = pathOf(shape).asUTF8();
    if (path.find_first_of("\"\r\n\\`$") != std::string::npos)
        throw std::runtime_error("Unsupported receiver path for Maya blend shape");
    return utf8("\"" + path + "\"");
}

// Use a native, self-contained blendShape with a baked local-space target.
// Each stage has an inverse, including cleanup of the temporary target.
class Install : public MPxCommand
{
    MDagModifier nodes, remove;
    MDGModifier geometry, blend, metadata;
    MSelectionList selected;
    std::vector<MDGModifier*> stages;
    bool committed = false;
    MTime originalTime;

    void perform(MDGModifier& op, const char* step)
    {
        auto status = op.doIt();
        if (!status) op.undoIt();
        check(status, step);
        stages.push_back(&op);
    }

    void command(MDGModifier& op, const MString& code)
    {
        check(op.commandToExecute(code), "Queue corrective edit");
    }

    void tag(const MString& name, const Inspection& view)
    {
        auto add = [&](const char* attr, const std::string& value) {
            command(metadata, MString("addAttr -dt \"string\" -ln ") + attr + " " + name);
            command(metadata, MString("setAttr -type \"string\" ") + name + "." + attr + " \"" +
                                  value.c_str() + "\"");
        };
        add("pyrrhaFitId", view.id);
        add("pyrrhaFitManifest", view.sha);
        command(metadata, MString("addAttr -at long -ln pyrrhaFitFrame ") + name);
        command(metadata, MString("setAttr ") + name + ".pyrrhaFitFrame " + view.fit.frame);
        for (int k = -1; k <= 1; ++k)
        {
            auto time = std::to_string(static_cast<long long>(view.fit.frame) + k);
            command(metadata, MString("setKeyframe -inTangentType flat -outTangentType step -time ") +
                                  time.c_str() + " -value " + (k == 0 ? "1 " : "0 ") + name + ".weight[0]");
        }
    }

    Json apply(Inspection& view)
    {
        view.validate(false);
        view.checkHistory(false);
        int undo = 0;
        check(MGlobal::executeCommand("undoInfo -q -state", undo, false, true), "Query undo state");
        require(undo != 0, "Enable undo before installing a correction");
        auto target = view.target();
        MStatus status;
        // A root-qualified name also works within a user's current namespace.
        auto name = utf8(":pyrrhaPoseFit_" + view.id.substr(0, 12));
        MSelectionList existing;
        require(existing.add(name) != MS::kSuccess || !existing.length(), "Fit deformer name in use");
        auto transform = nodes.createNode("transform", MObject::kNullObj, &status);
        check(status, "Prepare fit target");
        check(nodes.renameNode(transform, "pyrrhaReceiverTarget#"), "Name fit target");
        auto shape = nodes.createNode("mesh", transform, &status);
        check(status, "Prepare fit target mesh");
        perform(nodes, "Create temporary target");
        check(geometry.newPlugValue(plug(shape, "cachedInMesh"), target), "Set temporary point data");
        perform(geometry, "Position temporary target");
        std::uint32_t count = 0;
        auto indices = meshIndices(plug(shape, "outMesh").asMObject(), count);
        require(count * 3ull == view.fit.fitted.size() && indices == view.snapshot->mesh().receiverFaces,
                "Temporary target topology differs from receiver");
        // Insert immediately before the visible shape, after the skin.
        // Maya's -after creates a new visible shape with another UUID.
        command(blend, MString("blendShape -before -origin local -name ") + name + " " + quoted(shape) +
                           " " + quoted(view.low.input));
        perform(blend, "Install receiver blend shape");
        auto result = named(name);
        require(result.hasFn(MFn::kBlendShape), "Maya did not create the requested blend shape");
        command(metadata, MString("setAttr ") + name + ".weight[0] 1");
        tag(name, view);
        perform(metadata, "Record fit identity and key pose");
        check(remove.deleteNode(transform), "Schedule fit target cleanup");
        perform(remove, "Remove temporary target");
        require(standaloneMesh(view.low.parent).input == view.low.input, "Receiver shape changed");
        requireOutputLink(plug(result, "outputGeometry").elementByLogicalIndex(0), view.low.input);
        auto report = view.validate(true);
        report["deformer"] = MFnDependencyNode(result).name().asUTF8();
        return report;
    }

    MStatus reverse(std::size_t count)
    {
        MStatus status = MS::kSuccess;
        while (count > 0)
            if (!stages[--count]->undoIt()) status = MS::kFailure;
        if (!MGlobal::setActiveSelectionList(selected)) status = MS::kFailure;
        return status;
    }

  public:
    bool isUndoable() const override { return committed; }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Parse fit options");
            Inspection view(flags);
            if (flags.isFlagSet("-ck") || flags.isFlagSet("-in"))
            {
                require(!flags.isFlagSet("-ck") || !flags.isFlagSet("-in"), "Choose one fit inspection");
                if (flags.isFlagSet("-ck")) view.checkHistory(false);
                setResult(utf8(view.validate(flags.isFlagSet("-in")).dump()));
                return MS::kSuccess;
            }
            check(MGlobal::getActiveSelectionList(selected), "Read Maya selection");
            originalTime = MAnimControl::currentTime();
            stages.reserve(5);
            auto result = apply(view);
            check(MGlobal::setActiveSelectionList(selected), "Restore Maya selection");
            setResult(utf8(result.dump()));
            setCommandString("pyrPoseFit");
            committed = true;
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            if (!stages.empty() && !reverse(stages.size()))
                MGlobal::displayError("Pyrrha: failed to roll back the complete pose modification");
            return error(e);
        }
    }
    MStatus undoIt() override { return reverse(stages.size()); }
    MStatus redoIt() override
    {
        // Maya reconstructs the local delta at the evaluation time when a
        // modifier replays blendShape. Scrubbing between undo and redo must
        // not change the base geometry used for that delta.
        const MTime current = MAnimControl::currentTime();
        const bool moved = current != originalTime;
        if (moved && !MAnimControl::setCurrentTime(originalTime)) return MS::kFailure;
        std::size_t i = 0;
        for (auto stage : stages)
        {
            auto status = stage->doIt();
            if (!status)
            {
                stage->undoIt();
                reverse(i);
                if (moved) MAnimControl::setCurrentTime(current);
                return status;
            }
            ++i;
        }
        if (moved && !MAnimControl::setCurrentTime(current))
        {
            reverse(i);
            return MS::kFailure;
        }
        return MGlobal::setActiveSelectionList(selected);
    }
};
}

void* fitCommand()
{
    return new Install;
}
MSyntax fitSyntax()
{
    MSyntax result;
    result.addFlag("-cl", "-cloth", MSyntax::kString);
    result.addFlag("-tg", "-target", MSyntax::kString);
    result.addFlag("-id", "-fitId", MSyntax::kString);
    result.addFlag("-sh", "-manifestHash", MSyntax::kString);
    result.addFlag("-ck", "-checkOnly");
    result.addFlag("-in", "-installed");
    return result;
}
}

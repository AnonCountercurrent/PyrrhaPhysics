#include "input.h"
#include "clip_node.h"
#include "mesh_utils.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MArgList.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MDGModifier.h>
#include <maya/MEventMessage.h>
#include <maya/MFnMesh.h>
#include <maya/MFnMeshData.h>
#include <maya/MMatrix.h>
#include <maya/MPointArray.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <cmath>
#include <mutex>

namespace pyrrha::maya
{
namespace
{
// Only main-thread commands and workspace events query Maya for the project.
// Evaluation threads see an independent path snapshot.
std::mutex rootMutex;
fs::path currentRoot;
MCallbackId workspaceCallback = 0;

void updateRoot(void*)
{
    fs::path root;
    try { root = projectRoot(); }
    catch(const std::exception&) { /* An invalid project disables playback. */ }
    {
        std::lock_guard<std::mutex> lock(rootMutex);
        if(currentRoot==root) return;
        currentRoot = std::move(root);
    }
    dirtyClipPreviews();
}

fs::path resolve(const MString& path, bool contacts = false)
{
    fs::path root;
    {
        std::lock_guard<std::mutex> lock(rootMutex);
        root = currentRoot;
    }
    if(root.empty()) throw std::runtime_error("Set the Maya project.");
    auto relative = fs::u8path(path.asUTF8());
    auto directory = relative.parent_path();
    const auto id = directory.filename().u8string();
    if(relative.filename() != "result.json" || directory.parent_path() != fs::path("cache/pyrrha")
       || id.empty() || id.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")
                            != std::string::npos)
        throw std::runtime_error("Expected cache/pyrrha/<jobId>/result.json");
    auto full = root / relative;
    auto canonical = fs::weakly_canonical(root);
    auto inside = [&](const fs::path& file) {
        auto resolved = fs::weakly_canonical(file).lexically_relative(canonical);
        if(resolved.empty() || *resolved.begin() == "..")
            throw std::runtime_error("Cache outside project.");
    };
    inside(full);
    inside(full.parent_path() / "output/positions.bin");
    if(contacts) inside(full.parent_path() / "output/contact.bin");
    return full;
}

}

void refreshPlaybackRoot() { updateRoot(nullptr); }

void validateCacheTarget(const Result& result, const std::string& clothId, const MObject& mesh)
{
    if(result.spec.clothId != clothId || result.spec.jobId != result.directory.filename().u8string())
        throw std::runtime_error("Cache identity mismatch.");
    std::uint32_t vertices = 0;
    auto triangles = meshIndices(mesh, vertices);
    if(vertices != result.spec.vertices || topologyHash(vertices, triangles) != result.topologyHash)
        throw std::runtime_error("Cache topology mismatch.");
}

namespace
{
class Attach final : public MPxCommand
{
    MDGModifier changes;
public:
    bool isUndoable() const override { return true; }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Pass one project-relative result path.");
            auto nodes = network(clothArgument(flags));
            updateRoot(nullptr);
            MString path;
            check(flags.getCommandArgument(0, path), "Read result path");
            auto result = loadResult(resolve(path));
            auto spec = settings(nodes);
            if(result.layer)
                throw std::runtime_error("Use pyrAttachLayers for a joint result.");
            if(MPlug(nodes.cache,Cache::group).asString().length())
                throw std::runtime_error("Detach both garments with pyrDetachLayers before switching to an independent version.");
            validateCacheTarget(result, spec.clothId, inputMesh(nodes));
            auto set = [&](const MObject& attr, const MString& value) {
                check(changes.newPlugValueString(MPlug(nodes.cache, attr), value), "Set cache reference");
            };
            set(Cache::path, path);
            set(Cache::identity, utf8(spec.clothId));
            set(Cache::checksum, utf8(result.outputHash));
            set(Cache::substepsHash, utf8(result.substepIndexHash));
            MPlug blend(nodes.cache, Cache::blendSubsteps);
            if(blend.isLocked()) throw std::runtime_error("Unlock substep playback before mounting.");
            check(changes.newPlugValueBool(blend, false), "Reset substep playback");
            check(changes.newPlugValueBool(MPlug(nodes.cache, Cache::enabled), true), "Enable cache");
            check(redoIt(), "Mount cache");
            setResult(utf8(result.spec.jobId));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus redoIt() override
    {
        auto status = changes.doIt();
        if(!status) changes.undoIt();
        return status;
    }
    MStatus undoIt() override { return changes.undoIt(); }
};


}

fs::path playbackRoot()
{
    std::lock_guard<std::mutex> lock(rootMutex);
    return currentRoot;
}

fs::path contactResultPath(const MString& path) { return resolve(path, true); }
fs::path mountedResultPath(const MString& path) { return resolve(path); }

void* attachCommand() { return new Attach; }

MStatus startWorkspaceWatch()
{
    updateRoot(nullptr);
    MStatus status;
    workspaceCallback = MEventMessage::addEventCallback("workspaceChanged", updateRoot, nullptr, &status);
    return status;
}

void stopWorkspaceWatch()
{
    if(workspaceCallback) MMessage::removeCallback(workspaceCallback);
    workspaceCallback = 0;
}

MStatus Cache::compute(const MPlug& plug, MDataBlock& data)
{
    if(plug != output && plug != status && plug != sampleFrame && plug != sampleRate &&
       plug != nextFrame && plug != sampleWeight)
        return MS::kUnknownParameter;
    MStatus read;
    MObject mesh = data.inputValue(input, &read).asMesh();
    if(!read) return read;
    MString state("input");
    CacheSample sampled;
    int rate = 0;
    if(data.inputValue(enabled).asBool())
    {
        try
        {
            auto pathValue = data.inputValue(path).asString();
            if(!pathValue.length()) throw std::runtime_error("No cache attached.");
            auto result = loadResult(resolve(pathValue), false);
            if(result.outputHash != data.inputValue(checksum).asString().asUTF8() ||
               result.substepIndexHash != data.inputValue(substepsHash).asString().asUTF8())
                throw std::runtime_error("Output changed. Validate and attach again.");
            if((result.layer ? result.layer->groupId : std::string()) != data.inputValue(group).asString().asUTF8())
                throw std::runtime_error("Layer group changed. Attach the garments again.");
            validateCacheTarget(result, data.inputValue(identity).asString().asUTF8(), mesh);
            const double value = data.inputValue(time).asTime().as(MTime::uiUnit());
            const auto pose = cacheSample(result, value, data.inputValue(blendSubsteps).asBool());
            auto points = pose.read(result);
            mesh = positionedMesh(mesh, points, data.inputValue(inverse).asMatrix());
            sampled = pose;
            rate = result.substepIndexHash.empty() ? 1 : result.spec.physics->substeps;
            state = "cache";
        }
        catch(const std::exception& e)
        {
            state = MString("input: ") + utf8(e.what());
        }
    }
    auto geometry = data.outputValue(output);
    auto report = data.outputValue(status);
    read = geometry.setMObject(mesh);
    if(!read) return read;
    report.setString(state);
    auto frame = data.outputValue(sampleFrame);
    auto count = data.outputValue(sampleRate);
    auto next = data.outputValue(nextFrame);
    auto weight = data.outputValue(sampleWeight);
    frame.setDouble(sampled.first);
    next.setDouble(sampled.second);
    weight.setDouble(sampled.weight);
    next.setClean();
    weight.setClean();
    count.setInt(rate);
    frame.setClean();
    count.setClean();
    geometry.setClean();
    report.setClean();
    return MS::kSuccess;
}
}

#include "input.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/layers.h>

#include <maya/MArgList.h>
#include <maya/MDGModifier.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MObjectHandle.h>
#include <maya/MPxCommand.h>
#include <maya/MUuid.h>

#include <array>
#include <algorithm>

namespace pyrrha::maya
{
namespace
{
void require(bool ok, const std::string& reason)
{
    if (!ok) throw std::runtime_error(reason);
}

std::string groupOf(const MObject& cache)
{
    return MPlug(cache, Cache::group).asString().asUTF8();
}

std::vector<MObject> members(const std::string& group)
{
    std::vector<MObject> found;
    if (group.empty()) return found;
    for (MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        const auto obj = it.thisNode();
        if (MFnDependencyNode(obj).typeId() == Cache::id && groupOf(obj) == group) found.push_back(obj);
    }
    require(found.size() <= 2, "Multiple caches claim the same joint version.");
    return found;
}

void writable(const MObject& node)
{
    const MFnDependencyNode owner(node);
    require(!owner.isLocked() && !owner.isFromReferencedFile(), "Both cache nodes must be editable.");
    for (auto attr : {Cache::path, Cache::enabled, Cache::identity, Cache::checksum,
                      Cache::substepsHash, Cache::group, Cache::blendSubsteps})
    {
        MPlug plug(node, attr);
        require(!plug.isLocked() && !plug.isDestination(),
                std::string("Unlock or disconnect ") + plug.name().asUTF8() + " first.");
    }
}

Network locate(const std::string& clothId)
{
    MObject found;
    for (MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        MFnDependencyNode node(it.thisNode());
        if (node.typeId() != Cloth::id || node.uuid().asString().asUTF8() != clothId) continue;
        require(found.isNull(), "More than one garment has the cached identity.");
        found = it.thisNode();
    }
    require(!found.isNull(), "Missing garment for joint cache: " + clothId);
    return network(MFnDependencyNode(found).name());
}

void plan(MDGModifier& edit, const MObject& cache, const Result* result)
{
    auto set = [&](const MObject& attr, const std::string& value) {
        check(edit.newPlugValueString(MPlug(cache, attr), utf8(value)), "Update joint cache reference");
    };
    set(Cache::path, result ? "cache/pyrrha/" + result->spec.jobId + "/result.json" : "");
    set(Cache::identity, result ? result->spec.clothId : "");
    set(Cache::checksum, result ? result->outputHash : "");
    set(Cache::substepsHash, result ? result->substepIndexHash : "");
    set(Cache::group, result ? result->layer->groupId : "");
    check(edit.newPlugValueBool(MPlug(cache, Cache::blendSubsteps), false), "Reset substep playback");
    check(edit.newPlugValueBool(MPlug(cache, Cache::enabled), result != nullptr),
          "Update joint cache playback");
}

class JointEdit : public MPxCommand
{
  protected:
    MDGModifier edit;
    bool applied = false;

    void apply()
    {
        auto status = edit.doIt();
        if (!status) edit.undoIt();
        check(status, "Change joint cache references");
        applied = true;
    }

  public:
    bool isUndoable() const override { return true; }
    MStatus undoIt() override
    {
        if (!applied) return MS::kSuccess;
        auto status = edit.undoIt();
        if (status) applied = false;
        return status;
    }
};

struct Target
{
    MObjectHandle cloth, cache;
    std::string source, output, substeps, previousGroup;

    bool matches(const Target& other) const
    {
        return cloth.isValid() && cache.isValid() && cloth == other.cloth && cache == other.cache &&
               source == other.source && output == other.output && substeps == other.substeps &&
               previousGroup == other.previousGroup;
    }
};

class AttachLayers final : public JointEdit
{
    MString path;
    std::string mapping;
    std::array<Target, 2> targets;

    void mount(bool first, const MString& requested)
    {
        refreshPlaybackRoot();
        auto results = loadLayerResults(mountedResultPath(path));
        std::array<Network, 2> scene{locate(results[0].spec.clothId), locate(results[1].spec.clothId)};
        if (requested.length())
            require(named(requested) == scene[0].cloth,
                    "Requested garment does not own this layer result.");
        require(scene[0].solver == scene[1].solver && scene[0].cache != scene[1].cache,
                "Expected distinct garments under the same solver.");
        const auto& pair = *results[0].layer;
        if (first) mapping = pair.mappingHash;
        require(mapping == pair.mappingHash, "The joint version changed since undo.");
        auto samePair = [&](const std::string& group) {
            for (const auto& obj : members(group))
                require(obj == scene[0].cache || obj == scene[1].cache,
                        "Detach the previous pair with pyrDetachLayers before changing partners.");
        };
        samePair(pair.groupId);
        for (unsigned i = 0; i < 2; ++i)
        {
            const auto& n = scene[i];
            const auto& result = results[i];
            const auto spec = settings(n);
            validateCacheTarget(result, spec.clothId, inputMesh(n));
            writable(n.cache);
            Target target{MObjectHandle(n.cloth), MObjectHandle(n.cache), result.inputHash,
                          result.outputHash, result.substepIndexHash, groupOf(n.cache)};
            samePair(target.previousGroup);
            if (first)
                targets[i] = target;
            else
                require(targets[i].matches(target), "The cached garments changed since undo.");
        }
        if (first)
            for (unsigned i = 0; i < 2; ++i)
                plan(edit, scene[i].cache, &results[i]);
        apply();
        setResult(utf8(pair.groupId));
    }

  public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Pass one project-relative layer path.");
            check(flags.getCommandArgument(0, path), "Read layer result path");
            mount(true, clothArgument(flags));
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }
    MStatus redoIt() override
    {
        try
        {
            mount(false, MString());
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }
};

// A joint version must change playback for both garments in one undo step.
// Turning the option off stays possible after a missing or damaged file.
class BlendSubsteps final : public JointEdit
{
    struct Entry
    {
        MObjectHandle node;
        MString hash;
    };
    std::vector<Entry> targets;
    std::string group;
    bool enabled = false;

    void change()
    {
        const auto pair = members(group);
        if (!group.empty()) require(pair.size() == 2, "Both joint garments must be present.");
        std::vector<Mounted> sources;
        for (const auto& target : targets)
        {
            require(target.node.isValid(), "The cache node changed since undo.");
            const auto node = target.node.object();
            require(groupOf(node) == group &&
                    (group.empty() || std::find(pair.begin(), pair.end(), node) != pair.end()) &&
                    MPlug(node, Cache::substepsHash).asString() == target.hash,
                    "The mounted version changed since undo.");
            const MFnDependencyNode owner(node);
            const MPlug plug(node, Cache::blendSubsteps);
            require(!owner.isFromReferencedFile() && !owner.isLocked() && !plug.isLocked() &&
                    !plug.isDestination(), "Unlock the playback settings of all garments first.");
            if (!enabled) continue;
            require(target.hash.length(), "Mount a version with recorded substeps first.");
            const auto n = locate(MPlug(node, Cache::identity).asString().asUTF8());
            require(n.cache == node, "The garment cache changed.");
            sources.emplace_back();
            sources.back().read(n, true);
        }
        if (sources.size() == 2)
        {
            const auto& a = sources[0].result;
            const auto& b = sources[1].result;
            require(a.layer && b.layer && a.layer->peerJob == b.spec.jobId &&
                    b.layer->peerJob == a.spec.jobId && a.layer->mappingHash == b.layer->mappingHash &&
                    a.spec.physics && b.spec.physics && a.spec.physics->substeps == b.spec.physics->substeps,
                    "Attach both garments of the same substep version.");
        }
        apply();
        setResult(static_cast<int>(targets.size()));
    }

  public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Choose a garment and a playback mode.");
            check(flags.getCommandArgument(0, enabled), "Read substep blend option");
            const auto node = network(clothArgument(flags)).cache;
            group = groupOf(node);
            const auto nodes = group.empty() ? std::vector<MObject>{node} : members(group);
            for (const auto& c : nodes)
            {
                targets.push_back({MObjectHandle(c), MPlug(c, Cache::substepsHash).asString()});
                check(edit.newPlugValueBool(MPlug(c, Cache::blendSubsteps), enabled), "Set substep playback");
            }
            change();
            return MS::kSuccess;
        }
        catch (const std::exception& e) { return error(e); }
    }

    MStatus redoIt() override
    {
        try
        {
            change();
            return MS::kSuccess;
        }
        catch (const std::exception& e) { return error(e); }
    }
};

class DetachLayers final : public JointEdit
{
    std::string group;
    std::vector<MObjectHandle> caches;

  public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Choose a garment with a joint cache.");
            auto n = network(clothArgument(flags));
            group = groupOf(n.cache);
            require(!group.empty(), "No joint version is attached to this garment.");
            // Only the scene binding matters here. Missing external files or a
            // deleted partner must not trap a garment in a broken group.
            for (const auto& obj : members(group))
            {
                writable(obj);
                caches.emplace_back(obj);
                plan(edit, obj, nullptr);
            }
            require(!caches.empty(), "No joint cache nodes were found.");
            apply();
            setResult(utf8(group));
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }
    MStatus redoIt() override
    {
        try
        {
            auto current = members(group);
            require(current.size() == caches.size(), "The joint cache membership changed since undo.");
            for (const auto& c : caches)
            {
                require(c.isValid() &&
                            std::find(current.begin(), current.end(), c.object()) != current.end(),
                        "The joint cache node changed since undo.");
                writable(c.object());
            }
            apply();
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }
};
}
MSyntax blendSubstepsSyntax()
{
    auto syntax = clothSyntax();
    syntax.addArg(MSyntax::kBoolean);
    return syntax;
}
void* blendSubstepsCommand()
{
    return new BlendSubsteps;
}
void* attachLayersCommand()
{
    return new AttachLayers;
}
void* detachLayersCommand()
{
    return new DetachLayers;
}
}

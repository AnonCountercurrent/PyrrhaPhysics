#include "clip_node.h"
#include "fit_scene.h"
#include "mesh_utils.h"
#include "mounted.h"
#include <maya/MDagModifier.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>
#include <nlohmann/json.hpp>

namespace pyrrha::maya
{
namespace
{
using fitScene::require;
using N = ClipNode;

void checkReceiver(const ClipSource& source, MDagPath& path)
{
    check(MDagPath::getAPathTo(source.shape, path), "Resolve clip receiver");
    requireEditableMesh(path);
    require(identity(source.shape) == source.info.receiverId, "Receiver changed after inspection");
    MPlugArray attached;
    plug(source.shape, "outMesh").destinations(attached);
    for (unsigned i = 0; i < attached.length(); ++i)
    {
        const auto dst = attached[i];
        if (dst.attribute() == N::input && MFnDependencyNode(dst.node()).typeId() == N::id &&
            MPlug(dst.node(), N::package).asString().asUTF8() == source.info.id)
            throw std::runtime_error("This receiver already has a preview of this clip");
    }
}

class Preview final : public MPxCommand
{
    MDagModifier create;
    MDGModifier links, shaders, clock;
    MSelectionList selection;
    std::vector<MDGModifier*> steps;
    bool installed = false;

    void perform(MDGModifier& op, const char* reason)
    {
        auto status = op.doIt();
        if (!status) op.undoIt();
        check(status, reason);
        steps.push_back(&op);
    }

    MStatus rewind(std::size_t count)
    {
        MStatus result = MS::kSuccess;
        while (count)
            if (!steps[--count]->undoIt()) result = MS::kFailure;
        if (!MGlobal::setActiveSelectionList(selection)) result = MS::kFailure;
        return result;
    }

    MString apply(const ClipSource& source)
    {
        MDagPath path;
        checkReceiver(source, path);
        MStatus status;
        auto transform = create.createNode("transform", MObject::kNullObj, &status);
        check(status, "Create preview transform");
        auto shape = create.createNode("mesh", transform, &status);
        check(status, "Create preview shape");
        auto node = create.MDGModifier::createNode(N::id, &status);
        check(status, "Create clip reader");
        check(create.renameNode(transform, "pyrrhaPreview#"), "Name preview transform");
        check(create.renameNode(shape, "pyrrhaPreviewShape#"), "Name preview shape");
        check(create.renameNode(node, "pyrrhaFitClip#"), "Name clip reader");
        perform(create, "Create motion preview nodes");

        auto connect = [&](const MPlug& a, const MPlug& b) {
            check(links.connect(a, b), "Link motion preview");
        };
        connect(plug(source.shape, "outMesh"), MPlug(node, N::input));
        connect(plug(transform, "worldInverseMatrix").elementByLogicalIndex(0), MPlug(node, N::inverse));
        connect(MPlug(node, N::output), plug(shape, "inMesh"));
        connect(MPlug(node, N::valid), plug(shape, "visibility"));
        const auto& m = source.info;
        auto set = [&](const MObject& attr, const std::string& text) {
            check(links.newPlugValueString(MPlug(node, attr), utf8(text)), "Store clip identity");
        };
        set(N::package, m.id);
        set(N::hash, source.hash);
        set(N::bound, m.receiverId);
        // Even when the current Maya time is outside the clip, create and
        // assign face sets against a real frame before connecting the clock.
        check(links.newPlugValueMTime(MPlug(node, N::time), MTime(m.first, MTime::uiUnit())),
              "Initialize clip time");
        perform(links, "Connect motion preview");
        const auto initial = MPlug(node, N::status).asString();
        if (initial != "clip")
            throw std::runtime_error(std::string("Preview first frame unavailable: ") + initial.asUTF8());
        assignShaders(shaders, path, shape);
        perform(shaders, "Transfer preview shading sets");
        check(clock.connect(plug(named(":time1"), "outTime"), MPlug(node, N::time)),
              "Set preview time input");
        perform(clock, "Connect preview clock");
        requireOutputLink(MPlug(node, N::output), shape);
        auto state = MPlug(node, N::status).asString();
        if (state != "clip" && state != "outside")
            throw std::runtime_error(std::string("Preview evaluation failed: ") + state.asUTF8());
        nlohmann::json result = {{"id", m.id},
                                 {"manifestSha256", source.hash},
                                 {"firstFrame", m.first},
                                 {"lastFrame", m.last},
                                 {"reader", MFnDependencyNode(node).name().asUTF8()},
                                 {"transform", fitScene::pathOf(transform).asUTF8()},
                                 {"shape", fitScene::pathOf(shape).asUTF8()},
                                 {"receiver", fitScene::pathOf(source.shape).asUTF8()},
                                 {"status", state.asUTF8()}};
        return utf8(result.dump());
    }

  public:
    bool isUndoable() const override { return installed; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read preview request");
            MString token;
            check(flags.getFlagArgument("-au", 0, token), "Supply a completed audit token");
            int undo = 0;
            check(MGlobal::executeCommand("undoInfo -q -state", undo, false, true),
                  "Check Maya undo state");
            require(undo != 0, "Enable undo before creating a clip preview");
            const auto source = consumeCheckedClip(token);
            check(MGlobal::getActiveSelectionList(selection), "Remember selection");
            steps.reserve(4);
            const auto result = apply(source);
            check(MGlobal::setActiveSelectionList(selection), "Restore selection after preview creation");
            setResult(result);
            setCommandString("pyrPreviewFitClip");
            installed = true;
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            if (!steps.empty() && !rewind(steps.size()))
                MGlobal::displayError("Pyrrha: could not roll back all clip preview changes");
            return error(e);
        }
    }
    MStatus undoIt() override { return rewind(steps.size()); }
    MStatus redoIt() override
    {
        std::size_t count = 0;
        for (auto op : steps)
        {
            auto status = op->doIt();
            if (!status)
            {
                op->undoIt();
                rewind(count);
                return status;
            }
            ++count;
        }
        auto status = MGlobal::setActiveSelectionList(selection);
        if (!status) rewind(count);
        return status;
    }
};
}

void* previewClipCommand()
{
    return new Preview;
}
MSyntax previewClipSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-au", "-audit", MSyntax::kString);
    return syntax;
}
}

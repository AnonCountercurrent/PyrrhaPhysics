#include "nodes.h"
#include "input.h"
#include "layer_start.h"
#include "constraints.h"
#include "brush.h"
#include "sequence_mesh.h"
#include "pose.h"
#include "clip_node.h"
#include "wrap_node.h"
#include "display_mesh.h"
#include "shape_hold.h"
#include "wrap_review.h"
#include <pyrrha/version.h>
#include <maya/MArgList.h>
#include <maya/MFnPlugin.h>
#include <maya/MGlobal.h>
#include "stitches.h"
#include <maya/MPxCommand.h>
#include <iterator>

static_assert(MAYA_API_VERSION / 10000 == PYRRHA_MAYA_YEAR, "Maya SDK does not match the selected preset");

namespace
{
using namespace pyrrha::maya;

struct Node
{
    const char* name;
    MTypeId id;
    MCreatorFunction create;
    MInitializeFunction initialize;
};
const Node nodes[] = {
    {Solver::name, Solver::id, Solver::create, Solver::initialize},
    {Constraint::name, Constraint::id, Constraint::create, Constraint::initialize},
    {StitchNode::name, StitchNode::id, StitchNode::create, StitchNode::initialize},
    {Material::name, Material::id, Material::create, Material::initialize},
    {Cloth::name, Cloth::id, Cloth::create, Cloth::initialize},
    {ColliderNode::name, ColliderNode::id, ColliderNode::create, ColliderNode::initialize},
    {WrapNode::name, WrapNode::id, WrapNode::create, WrapNode::initialize},
    {Cache::name, Cache::id, Cache::create, Cache::initialize},
    {ShapeHold::name, ShapeHold::id, ShapeHold::create, ShapeHold::initialize},
    {ClipNode::name, ClipNode::id, ClipNode::create, ClipNode::initialize},
};

class OpenPhysicsManager final : public MPxCommand
{
public:
    static void* create() { return new OpenPhysicsManager; }

    MStatus doIt(const MArgList& args) override
    {
        if(args.length())
        {
            MGlobal::displayError("pyrrha_physics_tools takes no arguments.");
            return MS::kInvalidParameter;
        }
        if(MGlobal::mayaState() != MGlobal::kInteractive)
        {
            MGlobal::displayError("pyrrha_physics_tools requires an interactive Maya session.");
            return MS::kFailure;
        }
        return MGlobal::executePythonCommand("import pyrrha_physics.menu; pyrrha_physics.menu.show()");
    }
};

struct Command
{
    const char* name;
    MCreatorFunction create;
    MCreateSyntaxFunction syntax;
};
const Command commands[] = {
    {"pyrrha_physics_tools", OpenPhysicsManager::create, nullptr},
    {"pyrCreateCloth", createClothCommand, nullptr},
    {"pyrCreateCollider", createColliderCommand, nullptr},
    {"pyrAttachCache", attachCommand, attachSyntax},
    {"pyrAttachLayers", attachLayersCommand, attachSyntax},
    {"pyrDetachLayers", detachLayersCommand, clothSyntax},
    {"pyrBlendSubsteps", blendSubstepsCommand, blendSubstepsSyntax},
    {"pyrSetMaterial", materialCommand, materialSyntax},
    {"pyrCaptureShape", holdPlanCommand, nullptr},
    {"pyrInspectDisplay", displayCommand, nullptr},
    {"pyrSetWrapContacts", wrapContactsCommand, wrapContactsSyntax},
    {"pyrBindWrap", bindWrapCommand, bindWrapSyntax},
    {"pyrWrapAnchors", wrapAnchorsCommand, nullptr},
    {"pyrUnbindWrap", unbindWrapCommand, unbindWrapSyntax},
    {"pyrBindRest", bindRestCommand, bindRestSyntax},
    {"pyrSetFixedVertices", setFixedVerticesCommand, setFixedVerticesSyntax},
    {"pyrCreateConstraint", createConstraintCommand, createConstraintSyntax},
    {"pyrCreateStitch", createStitchCommand, createStitchSyntax},
    {"pyrConstraintDisplay", constraintDisplayCommand, constraintDisplaySyntax},
    {"pyrPickTarget", pickTargetCommand, pickTargetSyntax},
    {"pyrRebindConstraint", rebindConstraintCommand, rebindConstraintSyntax},
    {"pyrSetWeights", setWeightsCommand, setWeightsSyntax},
    {"pyrGripStudy", gripCommand, nullptr},
    {"pyrPreviewMesh", previewMeshCommand, nullptr},
    {"pyrPreviewStitch", previewStitchCommand, previewStitchSyntax},
    {"pyrGoalPoseSource", goalPoseSourceCommand, nullptr},
    {"pyrClothForSelection", selectionCommand, nullptr},
    {"pyrValidate", validateCommand, validateSyntax},
    {"pyrCapture", captureCommand, captureSyntax},
    {"pyrInspectLayers", inspectLayersCommand, inspectLayersSyntax},
    {"pyrLayerOrder", layerOrderCommand, nullptr},
    {"pyrProbeLayerFrames", probeFramesCommand, nullptr},
    {"pyrProbeTargets", probeTargetsCommand, nullptr},
    {"pyrInspectSupport", inspectSupportCommand, inspectSupportSyntax},
    {"pyrExportSequence", sequenceCommand, sequenceSyntax},
    {"pyrBakePose", poseCommand, poseSyntax},
    {"pyrPoseFit", fitCommand, fitSyntax},
    {"pyrCheckFitClip", clipAuditCommand, clipAuditSyntax},
    {"pyrPreviewFitClip", previewClipCommand, previewClipSyntax},
    {"pyrCaptureFitClip", clipCaptureCommand, clipCaptureSyntax},
    {"pyrCheckMapPreview", checkReceiverCommand, checkReceiverSyntax},
};

MStatus unregister(MFnPlugin& plugin, size_t numNodes, size_t numCommands)
{
    MStatus status;
    while(numCommands && status) status = plugin.deregisterCommand(commands[--numCommands].name);
    while(numNodes && status) status = plugin.deregisterNode(nodes[--numNodes].id);
    return status;
}
}

MStatus initializePlugin(MObject object)
{
    MStatus status;
    MFnPlugin plugin(object, "PyrrhaPhysics", pyrrha::version(), "Any", &status);
    if(!status) return status;
    size_t numNodes = 0, numCommands = 0;
    for(const auto& node : nodes)
    {
        status = plugin.registerNode(node.name, node.id, node.create, node.initialize);
        if(!status) break;
        ++numNodes;
    }
    if(status) for(const auto& command : commands)
    {
        status = plugin.registerCommand(command.name, command.create, command.syntax);
        if(!status) break;
        ++numCommands;
    }
    if(status) status = plugin.registerContextCommand("pyrPaintContext", paintContextCommand,
                                                       "pyrBrushStroke", brushCommand, brushSyntax);
    const bool registeredContext = status;
    if(status) status = plugin.registerContextCommand("pyrContactContext", reviewCommand);
    const bool registeredReview = status;
    if(status) status = startWorkspaceWatch();
    if(status) status = plugin.registerUI("pyrrhaCreateMenu", "pyrrhaDeleteMenu");
    if(!status)
    {
        stopWorkspaceWatch();
        if(registeredReview) plugin.deregisterContextCommand("pyrContactContext");
        if(registeredContext) plugin.deregisterContextCommand("pyrPaintContext", "pyrBrushStroke");
        unregister(plugin, numNodes, numCommands);
    }
    return status;
}

MStatus uninitializePlugin(MObject object)
{
    if(!pyrrha::maya::stopConstraintDisplay()) return MS::kFailure;
    pyrrha::maya::closeLayerOrder();
    pyrrha::maya::closeCapture();
    pyrrha::maya::closeSequence();
    pyrrha::maya::closePose();
    pyrrha::maya::closeClipAudit();
    pyrrha::maya::stopWorkspaceWatch();
    MFnPlugin plugin(object);
    auto status = plugin.deregisterContextCommand("pyrContactContext");
    if(status) status = plugin.deregisterContextCommand("pyrPaintContext", "pyrBrushStroke");
    if(!status) return status;
    return unregister(plugin, std::size(nodes), std::size(commands));
}

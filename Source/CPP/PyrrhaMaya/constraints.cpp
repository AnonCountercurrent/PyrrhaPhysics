#include "constraints.h"
#include "nodes.h"
#include "wrap_node.h"
#include <pyrrha/wrap_codec.h>
#include "scene.h"

#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMatrixData.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMesh.h>
#include <maya/MFnPointArrayData.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>
#include <maya/MUuid.h>

#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
MPlug targetSource(const MObject& node)
{
    if(node.isNull() || !node.hasFn(MFn::kTransform) || MFnDagNode(node).isInstanced(true))
        throw std::runtime_error("Pick a non-instanced transform or joint as the target.");
    auto world = plug(node, "worldMatrix").elementByLogicalIndex(0);
    for(MItDependencyGraph it(world, MFn::kInvalid, MItDependencyGraph::kUpstream,
                              MItDependencyGraph::kDepthFirst, MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
    {
        auto type = MFnDependencyNode(it.currentItem()).typeId();
        if(type == Cache::id || type == Constraint::id)
            throw std::runtime_error("Choose a target independent of cloth caches and constraints.");
    }
    return world;
}

MObject independentMesh(const MObject& selected)
{
    MObject shape;
    if(selected.hasFn(MFn::kTransform))
    {
        MFnDagNode transform(selected);
        for(unsigned i = 0; i < transform.childCount(); ++i)
        {
            auto child = transform.child(i);
            if(!child.hasFn(MFn::kMesh) || MFnDagNode(child).isIntermediateObject()) continue;
            if(!shape.isNull()) throw std::runtime_error("Pick one independent target mesh.");
            shape = child;
        }
    }
    else shape = selected;
    if(shape.isNull() || !shape.hasFn(MFn::kMesh) || MFnDagNode(shape).isIntermediateObject() ||
       MFnDagNode(shape).isInstanced(true) ||
       !destination(plug(shape, "outMesh"), Cloth::id, Cloth::input).isNull() ||
       !destination(plug(shape, "message"), Cache::id, Cache::resultShape).isNull())
        throw std::runtime_error("Pick one independent target mesh.");
    requireIndependentTarget(shape);
    for(MItDependencyGraph it(plug(shape, "outMesh"), MFn::kInvalid, MItDependencyGraph::kUpstream,
                              MItDependencyGraph::kDepthFirst, MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
    {
        const auto type = MFnDependencyNode(it.currentItem()).typeId();
        if(type == Cache::id || type == WrapNode::id || type == Constraint::id)
            throw std::runtime_error("Pick one independent target mesh.");
    }
    return shape;
}

namespace
{
class Edit final : public MDGModifier
{
public:
    MStatus apply()
    {
        auto status = doIt();
        if(!status) undoIt();
        return status;
    }
};

}

MObject displayedPositions(const Network& n, unsigned count, const Indices& triangles)
{
    auto visible = plug(n.result, "outMesh").asMObject();
    if(MPlug(n.cache, Cache::enabled).asBool() && MPlug(n.cache, Cache::status).asString() != "cache")
        throw std::runtime_error("Switch to input or a valid cached frame before creating a constraint.");
    std::uint32_t displayed = 0;
    if(meshIndices(visible, displayed) != triangles || displayed != count)
        throw std::runtime_error("Input and output must have identical topology.");
    MPointArray points;
    check(MFnMesh(visible).getPoints(points, MSpace::kObject), "Read displayed vertices");
    const auto frame = worldMatrix(MPlug(n.cloth, Cloth::matrix));
    for(unsigned i = 0; i < points.length(); ++i) points[i] *= frame;
    MStatus status;
    auto result = MFnPointArrayData().create(points, &status);
    check(status, "Build constraint positions");
    return result;
}

namespace
{
class CreateConstraint final : public MPxCommand
{
    Edit edit;
public:
    bool isUndoable() const override { return true; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read constraint options");
            MString kind;
            check(flags.getFlagArgument("-k", 0, kind), "Choose pin, attach, grab, goal, surface or hold");
            short mode;
            if(kind == "pin") mode = Constraint::Pin;
            else if(kind == "attach") mode = Constraint::Attach;
            else if(kind == "grab") mode = Constraint::Grab;
            else if(kind == "goal") mode = Constraint::Goal;
            else if(kind == "surface") mode = Constraint::Surface;
            else if(kind == "hold") mode = Constraint::Hold;
            else throw std::runtime_error("Choose pin, attach, grab, goal, surface or hold.");
            auto n = network(clothArgument(flags));
            auto ids = selectedVertices(n);
            std::uint32_t count = 0;
            auto triangles = meshIndices(inputMesh(n), count);
            if(ids.empty() || ids.back() >= count)
                throw std::runtime_error("Select vertices from one cloth to create a constraint.");
            auto topology = topologyHash(count, triangles);
            MDoubleArray weights(count, 0.0);
            for(auto id : ids) weights[id] = 1.0;
            auto node = edit.createNode(Constraint::id, &status);
            check(status, "Create constraint");
            check(edit.connect(plug(n.cloth, "message"), MPlug(node, Constraint::cloth)), "Link cloth");
            check(edit.newPlugValueString(MPlug(node, Constraint::ownerId),
                                          MFnDependencyNode(n.cloth).uuid().asString()), "Bind owner");
            check(edit.newPlugValueShort(MPlug(node, Constraint::kind), mode), "Set constraint type");
            check(edit.newPlugValueDouble(MPlug(node, Constraint::bindFrame),
                 MAnimControl::currentTime().as(MTime::uiUnit())), "Set binding frame");
            check(edit.newPlugValueDouble(MPlug(node, Constraint::strength),
                                          (mode == Constraint::Grab || mode == Constraint::Hold) ? 0.0 : 1.0), "Set strength");
            if(mode != Constraint::Goal)
                check(edit.newPlugValue(MPlug(node, Constraint::bindPositions),
                                        displayedPositions(n, count, triangles)), "Bind positions");
            storeWeights(edit, {node, n.cloth, Constraint::weights, Constraint::topology}, topology, weights);
            check(redoIt(), "Create constraint");
            setResult(MFnDependencyNode(node).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override { return edit.apply(); }
};

// Use the original creation frame for both halves of the binding even if
// the artist picks the target later. Store every vertex for future painting.
void bindTargetSurface(Edit& edit, const MObject& node, const MPlug& mesh, const MPlug& matrix)
{
    MPlug records(node, Constraint::surfaceRecords), checksum(node, Constraint::surfaceChecksum);
    if(records.isLocked() || checksum.isLocked())
        throw std::runtime_error("Unlock the surface binding.");
    const auto frame = MPlug(node, Constraint::bindFrame).asDouble();
    if(!std::isfinite(frame)) throw std::runtime_error("Invalid binding frame.");
    MStatus status;
    auto data = MPlug(node, Constraint::bindPositions).asMObject();
    MFnPointArrayData bound(data, &status);
    check(status, "Read surface binding positions");
    Positions cloth(3ull * bound.length());
    for(unsigned i = 0; i < bound.length(); ++i)
        for(int k = 0; k < 3; ++k)
            cloth[3*i+k] = static_cast<float>(bound[i][k] * 0.01);
    PackedWrap packed;
    {
        MDGContext context(MTime(frame, MTime::uiUnit()));
        MDGContextGuard guard(context);
        auto target = mesh.asMObject();
        std::uint32_t count;
        const auto triangles = meshIndices(target, count);
        auto p = worldPoints(target, worldMatrix(matrix));
        packed = packWrap({topologyHash(count, triangles),
                           MPlug(node, Constraint::topology).asString().asUTF8(),
                           bindSurface({p, triangles}, cloth)});
    }
    auto array = MFnIntArrayData().create(MIntArray(packed.words.data(),
                                         static_cast<unsigned>(packed.words.size())), &status);
    check(status, "Pack surface binding");
    check(edit.newPlugValue(records, array), "Store surface binding");
    check(edit.newPlugValueString(checksum, utf8(packed.hash)), "Sign surface binding");
}

class PickTarget final : public MPxCommand
{
    Edit edit;
public:
    bool isUndoable() const override { return true; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read target options");
            MString name, target;
            check(flags.getFlagArgument("-ct", 0, name), "Specify a constraint");
            check(flags.getFlagArgument("-t", 0, target), "Specify a constraint target");
            auto node = named(name);
            auto channel = weightChannel(node);
            MFnDependencyNode owner(node);
            if(channel.followsInput() || MPlug(node, Constraint::kind).asShort() == Constraint::Pin)
                throw std::runtime_error("Only Attach and Grab use a transform target.");
            auto dst = MPlug(node, Constraint::target);
            if(owner.isFromReferencedFile() || owner.isLocked() || dst.isLocked() ||
               MPlug(node, Constraint::bindInverse).isLocked() || MPlug(node, Constraint::targetId).isLocked())
                throw std::runtime_error("Choose an editable constraint and unlock its target.");
            auto transform = named(target);
            const auto kind = MPlug(node, Constraint::kind).asShort();
            if(kind == Constraint::Goal || kind == Constraint::Surface)
            {
                auto shape = independentMesh(transform);
                auto mesh = plug(shape, "outMesh");
                auto matrix = targetSource(MFnDagNode(shape).parent(0));
                if(kind == Constraint::Surface) bindTargetSurface(edit, node, mesh, matrix);
                else
                {
                    std::uint32_t count;
                    auto triangles = meshIndices(mesh.asMObject(), count);
                    if(topologyHash(count, triangles) != MPlug(node, Constraint::topology).asString().asUTF8())
                        throw std::runtime_error("Goal topology must match the original cloth.");
                    worldMatrix(matrix);
                }
                auto input = MPlug(node, Constraint::targetMesh);
                if(input.isLocked()) throw std::runtime_error("Unlock the target mesh.");
                for(const auto& pair : {std::make_pair(input, mesh), std::make_pair(dst, matrix)})
                {
                    auto old = pair.first.source();
                    if(old == pair.second) continue;
                    if(!old.isNull()) check(edit.disconnect(old, pair.first), "Disconnect old goal");
                    check(edit.connect(pair.second, pair.first), "Connect goal");
                }
                check(edit.newPlugValueString(MPlug(node, Constraint::targetId),
                      MFnDependencyNode(shape).uuid().asString()), "Bind goal mesh");
                check(redoIt(), "Pick goal");
                setResult(owner.name());
                return MS::kSuccess;
            }
            auto source = targetSource(transform);
            const auto time = MPlug(node, Constraint::bindFrame).asDouble();
            if(!std::isfinite(time)) throw std::runtime_error("Invalid binding frame.");
            MMatrix inverse;
            {
                MDGContext context(MTime(time, MTime::uiUnit()));
                MDGContextGuard guard(context);
                const auto matrix = worldMatrix(source);
                if(kind == Constraint::Hold) holdNormal(matrix);
                inverse = matrix.inverse();
            }
            auto data = MFnMatrixData().create(inverse, &status);
            check(status, "Store target inverse");
            auto old = dst.source();
            if(old != source)
            {
                if(!old.isNull()) check(edit.disconnect(old, dst), "Disconnect old target");
                check(edit.connect(source, dst), "Connect target");
            }
            check(edit.newPlugValueString(MPlug(node, Constraint::targetId),
                                          MFnDependencyNode(transform).uuid().asString()), "Bind target");
            check(edit.newPlugValue(MPlug(node, Constraint::bindInverse), data), "Bind target matrix");
            check(redoIt(), "Pick target");
            setResult(owner.name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override { return edit.apply(); }
};
}

MSyntax createConstraintSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-k", "-kind", MSyntax::kString);
    return syntax;
}

MSyntax pickTargetSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-ct", "-constraint", MSyntax::kString);
    syntax.addFlag("-t", "-target", MSyntax::kString);
    return syntax;
}

void* createConstraintCommand() { return new CreateConstraint; }
void* pickTargetCommand() { return new PickTarget; }
}

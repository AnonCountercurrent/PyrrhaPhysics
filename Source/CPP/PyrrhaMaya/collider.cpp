#include "input.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "scene.h"
#include "wrap_node.h"

#include <maya/MDGModifier.h>
#include <maya/MFnDagNode.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MPxCommand.h>
#include <maya/MUuid.h>

#include <map>

namespace pyrrha::maya
{
namespace
{
void ensureIndependent(MObject shape)
{
    if(shape.isNull() || !shape.hasFn(MFn::kMesh) || MFnDagNode(shape).isIntermediateObject()
       || MFnDagNode(shape).isInstanced(true))
        throw std::runtime_error("Choose one non-intermediate, non-instanced mesh.");
    requireIndependentTarget(shape);
    if(!destination(plug(shape, "outMesh"), Cloth::id, Cloth::input).isNull()
       || !destination(plug(shape, "message"), Cache::id, Cache::resultShape).isNull())
        throw std::runtime_error("The cloth cannot act as its own collider.");
    for(MItDependencyGraph it(shape, MFn::kInvalid, MItDependencyGraph::kUpstream,
                              MItDependencyGraph::kDepthFirst, MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
        if(MFnDependencyNode(it.currentItem()).typeId() == Cache::id)
            throw std::runtime_error("A collider cannot depend on cached cloth output.");
}

class CreateCollider final : public MPxCommand
{
    MDGModifier graph;
    bool created = false;
public:
    bool isUndoable() const override { return created; }

    MStatus doIt(const MArgList&) override
    {
        try
        {
            auto path = selectedMesh();
            auto solver = sceneSolver();
            if(solver.isNull()) throw std::runtime_error("Create cloth first.");
            auto input = path.node();
            ensureIndependent(input);
            auto source = plug(input, "outMesh");
            auto existing = destination(source, ColliderNode::id, ColliderNode::input);
            if(!existing.isNull())
            {
                if(MPlug(existing, ColliderNode::solver).source() != plug(solver, "message"))
                    throw std::runtime_error("This mesh already has a collider. Check its solver link.");
                setResult(MFnDependencyNode(existing).name());
                return MS::kSuccess;
            }
            std::uint32_t vertices;
            auto indices = meshIndices(source.asMObject(), vertices);
            topologyHash(vertices, indices);
            MStatus status;
            auto node = graph.createNode(ColliderNode::id, &status);
            check(status, "Create collider");
            check(graph.connect(plug(solver, "message"), MPlug(node, ColliderNode::solver)),
                  "Link collider to solver");
            check(graph.connect(source, MPlug(node, ColliderNode::input)), "Link animated mesh");
            check(graph.connect(plug(path.transform(), "worldMatrix").elementByLogicalIndex(0),
                                MPlug(node, ColliderNode::matrix)), "Link transform");
            check(redoIt(), "Create collider");
            created = true;
            setResult(MFnDependencyNode(node).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return graph.undoIt(); }
    MStatus redoIt() override
    {
        auto result = graph.doIt();
        if(!result) graph.undoIt();
        return result;
    }
};
}

void* createColliderCommand() { return new CreateCollider; }

Positions sampleCollider(const MObject& node, const Collider& spec, const Indices& triangles)
{
    auto data = MPlug(node, ColliderNode::input).asMObject();
    std::uint32_t count = 0;
    auto indices = meshIndices(data, count);
    if(count != spec.vertices || indices != triangles)
        throw std::runtime_error(std::string(MFnDependencyNode(node).name().asUTF8())
                                 + ": collider topology changed.");
    return worldPoints(data, worldMatrix(MPlug(node, ColliderNode::matrix)));
}

std::vector<ContactMesh> readColliders(Spec& spec, const Network& n)
{
    // Message links follow renames and references. A deleted collider leaves
    // an unconnected array entry which cannot affect any other body.
    std::map<std::string, double> overrides;
    MPlug pairs(n.cloth, Cloth::contactPairs);
    for(unsigned i = 0; i < pairs.numElements(); ++i)
    {
        auto item = pairs.elementByPhysicalIndex(i);
        auto link = item.child(Cloth::pairCollider).source();
        if(link.isNull()) continue;
        MFnDependencyNode source(link.node());
        if(source.typeId() != ColliderNode::id || link != plug(link.node(), "message") ||
           MPlug(link.node(), ColliderNode::solver).source() != plug(n.solver, "message"))
            throw std::runtime_error("Contact override requires a collider on this solver.");
        auto id = source.uuid().asString();
        if(!overrides.emplace(id.asUTF8(), item.child(Cloth::pairFriction).asDouble()).second)
            throw std::runtime_error("Duplicate cloth contact override.");
    }
    std::map<std::string, MObject> ordered;
    for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        MFnDependencyNode fn(it.thisNode());
        if(fn.typeId() == ColliderNode::id && MPlug(it.thisNode(), ColliderNode::enabled).asBool() &&
           !ordered.emplace(fn.uuid().asString().asUTF8(), it.thisNode()).second)
            throw std::runtime_error("Duplicate collider identity");
    }
    std::vector<ContactMesh> result;
    for(auto& [id, node] : ordered)
    {
        try
        {
            if(MPlug(node, ColliderNode::solver).source() != plug(n.solver, "message"))
                throw std::runtime_error("Reconnect collider to the current solver.");
            auto mesh = MPlug(node, ColliderNode::input);
            MObject shape = mesh.source().node();
            ensureIndependent(shape);
            auto parent = MFnDagNode(shape).parent(0);
            if(mesh.source() != plug(shape, "outMesh") ||
               MPlug(node, ColliderNode::matrix).source() !=
                    plug(parent, "worldMatrix").elementByLogicalIndex(0))
                throw std::runtime_error("Repair collider shape and parent transform connections.");
            for(auto& known : result)
                if(known.input == shape) throw std::runtime_error("Duplicate collider mesh.");
            auto& c = spec.physics->colliders.emplace_back();
            c.id = id;
            c.radius = MPlug(node, ColliderNode::radius).asDouble() * 0.001;
            c.strength = MPlug(node, ColliderNode::strength).asDouble();
            const auto setting = overrides.find(id);
            c.friction = setting == overrides.end() ? MPlug(node, ColliderNode::friction).asDouble() : setting->second;
            c.selfContact = MPlug(node, ColliderNode::selfContact).asBool();
            auto indices = meshIndices(mesh.asMObject(), c.vertices);
            c.faces = static_cast<std::uint32_t>(indices.size()/3);
            c.topologyHash = topologyHash(c.vertices, indices);
            result.push_back({node, shape, parent, std::move(indices)});
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error(std::string(MFnDependencyNode(node).name().asUTF8()) +
                                     ": " + e.what());
        }
    }
    return result;
}
}

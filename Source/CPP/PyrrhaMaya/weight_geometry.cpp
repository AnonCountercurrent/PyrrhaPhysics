#include "constraints.h"
#include "nodes.h"
#include "wrap_node.h"
#include "scene.h"

#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MUuid.h>

namespace pyrrha::maya
{
Channel editableChannel(const MObject& node)
{
    if(MFnDependencyNode(node).typeId()!=WrapNode::id) return weightChannel(node);
    auto src = MPlug(node,WrapNode::cloth).source();
    if(src.isNull() || MFnDependencyNode(src.node()).typeId()!=Cloth::id ||
       src!=plug(src.node(),"message") ||
       MPlug(node,WrapNode::ownerId).asString()!=MFnDependencyNode(src.node()).uuid().asString())
        throw std::runtime_error("Restore the original driver cloth.");
    return {node,src.node(),WrapNode::weights,WrapNode::targetTopology,true};
}

Network weightMeshes(const Channel& channel)
{
    auto n = network(MFnDependencyNode(channel.cloth).name());
    if(!channel.display) return n;

    using W = WrapNode;
    const auto& node = channel.node;
    if(MPlug(node,W::driver).source()!=MPlug(n.cache,Cache::output) ||
       MPlug(node,W::driverStatus).source()!=MPlug(n.cache,Cache::status) ||
       MPlug(node,W::driverId).source()!=MPlug(n.cache,Cache::identity) ||
       MPlug(node,W::driverMatrix).source()!=MPlug(n.cloth,Cloth::matrix).source() ||
       MPlug(node,W::sourceParent).asString()!=MFnDependencyNode(n.parent).uuid().asString() ||
       MPlug(node,W::cacheId).asString()!=MFnDependencyNode(n.cache).uuid().asString())
        throw std::runtime_error("Restore the wrap driver before editing the wrap.");
    n.input = MPlug(node,W::input).source().node();
    n.result = MPlug(node,W::resultShape).source().node();
    if(!n.input.hasFn(MFn::kMesh) || !n.result.hasFn(MFn::kMesh) || n.result==n.input ||
       MPlug(node,W::targetId).asString()!=MFnDependencyNode(n.input).uuid().asString() ||
       MPlug(node,W::input).source()!=plug(n.input,"outMesh") ||
       MPlug(node,W::resultShape).source()!=plug(n.result,"message") ||
       !plug(n.input,"intermediateObject").asBool() || plug(n.result,"intermediateObject").asBool())
        throw std::runtime_error("Restore the original display mesh before editing the wrap.");
    // Scenes saved before the display brush have no persisted result ID.
    // In that case the graph must still connect both ends of the same shape.
    auto resultId = MPlug(node,W::resultId).asString();
    if(resultId.length() && resultId!=MFnDependencyNode(n.result).uuid().asString())
        throw std::runtime_error("Restore the original wrap output before editing the wrap.");
    MFnDagNode input(n.input), output(n.result);
    n.parent = input.parent(0);
    if(input.isInstanced(true) || output.isInstanced(true) || output.parent(0)!=n.parent ||
       MPlug(node,W::targetParent).asString()!=MFnDependencyNode(n.parent).uuid().asString() ||
       MPlug(node,W::matrix).source()!=plug(n.parent,"worldMatrix").elementByLogicalIndex(0))
        throw std::runtime_error("Restore the original display transform before editing the wrap.");
    requireOutputLink(MPlug(node,W::output),n.result);
    return n;
}

WeightSurface weightSurface(const Channel& channel, const Network& n)
{
    WeightSurface info;
    const auto visible = plug(n.result,"outMesh").asMObject();
    if(!channel.display)
    {
        info.triangles = meshIndices(inputMesh(n),info.count);
        std::uint32_t shown;
        if(meshIndices(visible,shown)!=info.triangles || info.count!=shown)
            throw std::runtime_error("Paint on the corresponding simulation mesh.");
        info.hash = topologyHash(info.count,info.triangles);
        return info;
    }

    using W = WrapNode;
    const auto& node = channel.node;
    auto binding = readWrapBinding(MPlug(node,W::records).asMObject(),MPlug(node,W::checksum).asString(),
                                   MPlug(node,W::sourceTopology).asString(),
                                   MPlug(node,W::targetTopology).asString());
    std::uint32_t driverCount;
    auto source = meshIndices(inputMesh(n),driverCount);
    if(binding.sourceTopology!=topologyHash(driverCount,source))
        throw std::runtime_error("Driver topology changed. Rebind before editing the wrap.");
    auto target = readWrapMesh(MPlug(node,W::input).asMObject(),MMatrix::identity);
    auto shown = readWrapMesh(visible,MMatrix::identity);
    info.count = static_cast<std::uint32_t>(target.xyz.size()/3);
    info.hash = wrapTopology(target.view());
    if(binding.points.size()!=info.count || binding.targetTopology!=info.hash ||
       wrapTopology(shown.view())!=info.hash)
        throw std::runtime_error("Display topology changed. Recreate the wrap.");
    MIntArray counts, ids;
    check(MFnMesh(visible).getTriangles(counts,ids),"Read current brush tessellation");
    info.start.push_back(0);
    for(unsigned i = 0; i < counts.length(); ++i)
    {
        if(counts[i]<=0) throw std::runtime_error("Invalid display polygon.");
        info.start.push_back(info.start.back()+counts[i]);
    }
    if(ids.length()!=info.start.back()*3ull) throw std::runtime_error("Invalid display tessellation.");
    for(unsigned i = 0; i < ids.length(); ++i) info.triangles.push_back(ids[i]);
    return info;
}
}

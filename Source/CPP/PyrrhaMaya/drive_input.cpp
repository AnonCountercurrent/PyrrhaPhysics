#include "constraints.h"
#include "display_mesh.h"
#include "nodes.h"
#include "wrap_node.h"
#include "scene.h"

#include <maya/MFnPointArrayData.h>
#include <maya/MFnMesh.h>
#include <maya/MFnDagNode.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MUuid.h>

#include <algorithm>
#include <cmath>
#include <map>

namespace pyrrha::maya
{
double driveStrength(const Binding& binding)
{
    // A muted constraint still captures its binding, weights and target samples.
    // It must produce exactly the same input as a constant zero strength.
    if(binding.strength == Constraint::strength)
    {
        bool muted;
        check(MPlug(binding.node, Constraint::muteStrength).getValue(muted), "Read constraint mute");
        if(muted) return 0.0;
    }
    double value;
    check(MPlug(binding.node, binding.strength).getValue(value), "Read drive strength");
    if(!(value >= 0 && value <= 1))
        throw std::runtime_error("Set the strength curve within [0,1].");
    return value;
}

namespace
{
void requireIndependent(const Binding& binding)
{
    MPlug plug(binding.node, binding.strength);
    if(!plug.isDestination()) return;
    for(MItDependencyGraph it(plug, MFn::kInvalid, MItDependencyGraph::kUpstream,
                              MItDependencyGraph::kDepthFirst, MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
        if(MFnDependencyNode(it.currentItem()).typeId() == Cache::id)
            throw std::runtime_error("Keep strength animation independent of cached output.");
}

}

MVector holdNormal(const MMatrix& matrix)
{
    requireRigid(matrix);
    // Maya transforms row vectors. The second row is the target's local +Y.
    return MVector(matrix[1][0], matrix[1][1], matrix[1][2]).normal();
}

MPoint holdProjection(const MPoint& point, const MPoint& anchor, const MVector& normal)
{
    return point + normal * std::max(0.0, (anchor - point) * normal);
}

MMatrix constraintTarget(DriveChannel& info, Binding& binding)
{
    const auto& node = binding.node;
    auto source = MPlug(node, Constraint::target).source();
    MMatrix inverse;
    inverse.setToIdentity();
    const auto type = MPlug(node, Constraint::kind).asShort();
    info.bindFrame = MPlug(node, Constraint::bindFrame).asDouble();
    auto mesh = MPlug(node, Constraint::targetMesh).source();
    if(type == Constraint::Goal || type == Constraint::Surface)
    {
        if(mesh.isNull() || source.isNull())
            throw std::runtime_error(type == Constraint::Surface ? "Pick an independent surface mesh."
                                                                 : "Pick one independent target mesh.");
        if(type == Constraint::Surface)
        {
            info.kind = "surface";
            auto& surface = binding.surface.emplace();
            surface.radius = info.slideRadius = 0.001 * MPlug(node, Constraint::slideRadius).asDouble();
            surface.offset = 0.001 * MPlug(node, Constraint::surfaceOffset).asDouble();
            if(!(surface.radius >= 0 && surface.radius <= 1000 && std::abs(surface.offset) <= 1000))
                throw std::runtime_error("Invalid surface slide radius or normal offset.");
        }
        else info.kind = "goal";
        binding.mesh = independentMesh(mesh.node());
        binding.target = MFnDagNode(binding.mesh).parent(0);
        if(plug(binding.mesh, "outMesh") != mesh || targetSource(binding.target) != source ||
           MPlug(node, Constraint::targetId).asString() != MFnDependencyNode(binding.mesh).uuid().asString())
            throw std::runtime_error(type == Constraint::Surface ? "Pick the surface again to renew its binding."
                                                                 : "Goal connections changed. Pick one independent target mesh.");
        return inverse;
    }
    if(!mesh.isNull()) throw std::runtime_error("Unexpected constraint target mesh.");
    if(type == Constraint::Pin)
    {
        if(!source.isNull()) throw std::runtime_error("A world pin cannot have a target.");
        info.kind = "pin";
    }
    else
    {
        binding.hold = type == Constraint::Hold;
        if(type != Constraint::Grab && type != Constraint::Attach && !binding.hold)
            throw std::runtime_error("Unknown constraint type.");
        info.kind = binding.hold ? "hold" : (type == Constraint::Grab ? "grab" : "attach");
        if(type == Constraint::Grab)
            info.grabStiffness = MPlug(node, Constraint::grabStiffness).asDouble();
        if(source.isNull())
            throw std::runtime_error("Missing constraint target. Pick a transform.");
        binding.target = source.node();
        if(targetSource(binding.target) != source ||
           MPlug(node, Constraint::targetId).asString() != MFnDependencyNode(binding.target).uuid().asString())
            throw std::runtime_error("Target changed. Pick the transform again to bind its offset.");
        inverse = worldMatrix(MPlug(node, Constraint::bindInverse));
        const auto target = worldMatrix(MPlug(node, Constraint::target));
        if(binding.hold)
        {
            requireRigid(inverse);
            requireRigid(target);
        }
    }
    return inverse;
}

void resolveSurface(Binding& binding, unsigned count)
{
    auto& s = binding.surface.value();
    auto node = binding.node;
    auto target = MPlug(node, Constraint::targetMesh).asMObject();
    s.triangles = meshIndices(target, s.vertices);
    try
    {
        const auto packed = readWrapBinding(MPlug(node, Constraint::surfaceRecords).asMObject(),
                               MPlug(node, Constraint::surfaceChecksum).asString(),
                               utf8(topologyHash(s.vertices, s.triangles)),
                               MPlug(node, Constraint::topology).asString());
        if(packed.points.size() != count) throw std::runtime_error("Invalid vertex count");
        s.anchors.reserve(binding.indices.size());
        for(auto id : binding.indices) s.anchors.push_back(packed.points.at(id));
    }
    catch(const std::exception&)
    {
        throw std::runtime_error("Surface topology or binding changed. Pick the surface again.");
    }
}

Positions goalPositions(const Binding& binding, const Indices& topology, unsigned count)
{
    auto data = MPlug(binding.node, Constraint::targetMesh).asMObject();
    std::uint32_t vertices;
    if(meshIndices(data, vertices) != topology || vertices != count)
        throw std::runtime_error("Goal topology must match the original cloth.");
    return worldPoints(data, worldMatrix(MPlug(binding.node, Constraint::target)));
}

namespace
{
void resolveTarget(DriveChannel& info, Binding& binding, const Indices& topology, unsigned count)
{
    const auto inverse = constraintTarget(info, binding);
    if(binding.surface)
    {
        resolveSurface(binding, count);
        return;
    }
    if(!binding.mesh.isNull())
    {
        goalPositions(binding, topology, count);
        return;
    }
    auto data = MPlug(binding.node, Constraint::bindPositions).asMObject();
    MStatus status;
    MFnPointArrayData array(data, &status);
    check(status, "Read bound positions");
    if(array.length() != count)
        throw std::runtime_error("Recreate the constraint to bind vertex positions.");
    check(binding.offsets.setLength(static_cast<unsigned>(binding.indices.size())), "Prepare offsets");
    for(unsigned i = 0; i < binding.offsets.length(); ++i)
        binding.offsets[i] = array[binding.indices[i]] * inverse;
}

std::map<std::string, MObject> owners(const Spec& spec, const Network& n)
{
    std::map<std::string, MObject> nodes;
    if(MPlug(n.cloth, Cloth::followTopology).asString().length())
        nodes.emplace("follow", n.cloth);
    else if(MPlug(n.cloth, Cloth::followStrength).isDestination()
            || MPlug(n.cloth, Cloth::followStrength).asDouble() != 0)
        throw std::runtime_error("Set the input follow weights before animating follow strength.");
    for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        auto node = it.thisNode();
        MFnDependencyNode fn(node);
        if(fn.typeId() != Constraint::id) continue;
        if(MPlug(node, Constraint::cloth).source().node() != n.cloth &&
           MPlug(node, Constraint::ownerId).asString().asUTF8() != spec.clothId) continue;
        if(!nodes.emplace(fn.uuid().asString().asUTF8(), node).second)
            throw std::runtime_error("Duplicate constraint identity.");
    }
    return nodes;
}
}

std::vector<Binding> readDrives(Spec& spec, const Network& n, const Indices& topology, DriveMap& map)
{
    auto nodes = owners(spec, n);
    if(nodes.empty()) return {};
    const auto signature = topologyHash(spec.vertices, topology);
    std::vector<Binding> result;
    for(const auto& [id, node] : nodes)
    {
        try
        {
            auto channel = weightChannel(node);
            auto weights = readWeights(channel, signature, spec.vertices);
            DriveChannel info{id, "follow", double(spec.start)};
            Binding binding;
            binding.node = node;
            binding.strength = channel.followsInput() ? Cloth::followStrength : Constraint::strength;
            requireIndependent(binding);
            driveStrength(binding);
            for(unsigned i = 0; i < weights.length(); ++i)
            {
                if(!weights[i]) continue;
                binding.indices.push_back(i);
                map.vertices.push_back(i);
                map.weights.push_back(static_cast<float>(weights[i]));
            }
            if(!channel.followsInput()) resolveTarget(info, binding, topology, spec.vertices);
            if(binding.indices.empty()) continue;
            info.points = static_cast<std::uint32_t>(binding.indices.size());
            spec.physics->drives.push_back(std::move(info));
            result.push_back(std::move(binding));
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error(std::string(MFnDependencyNode(node).name().asUTF8()) +
                                     ": " + e.what());
        }
    }
    return result;
}

namespace
{
// For a small painted patch on a dense driver, transform just the vertices
// read by its anchors. Include every channel sharing this mesh, even Goals.
Positions sampleTarget(const std::vector<Binding>& bindings, const Binding& b,
                       const MObject& data, unsigned count)
{
    const auto matrix = worldMatrix(MPlug(b.node, Constraint::target));
    std::size_t work = 0;
    for(const auto& other : bindings)
        if(other.mesh == b.mesh) work += other.indices.size() * (other.surface ? 3 : 1);
    if(work > count/16) return worldPoints(data, matrix);

    MFnMesh mesh(data);
    Positions points(3ull * count);
    auto sample = [&](unsigned id) {
        if(id >= count) throw std::runtime_error("Target topology changed during capture.");
        MPoint point;
        check(mesh.getPoint(id, point, MSpace::kObject), "Read animated target vertex");
        point *= matrix;
        for(unsigned k = 0; k < 3; ++k) points[3*id+k] = static_cast<float>(point[k] * 0.01);
    };
    for(const auto& other : bindings)
    {
        if(other.mesh != b.mesh) continue;
        if(!other.surface)
        {
            for(auto id : other.indices) sample(id);
            continue;
        }
        const auto& s = *other.surface;
        for(const auto& a : s.anchors)
            for(unsigned k = 0; k < 3; ++k)
                sample(s.triangles.at(3ull * a.support.face + k));
    }
    return points;
}
}

DriveSample sampleDrives(const std::vector<Binding>& bindings, const Positions& inputs,
                         const Indices& topology, unsigned vertices)
{
    DriveSample sample;
    std::size_t count = 0, slides = 0;
    for(const auto& b : bindings)
    {
        count += b.indices.size();
        if(b.hold || (b.surface && b.surface->radius > 0)) slides += b.indices.size();
    }
    sample.normals.reserve(3 * slides);
    sample.targets.reserve(3 * count);
    sample.strengths.reserve(bindings.size());
    // Reuse only inside this evaluation. Equal target IDs in a later substep
    // may refer to completely different deformed positions.
    struct Sampled
    {
        MObject mesh;
        Indices triangles;
        std::uint32_t vertices = 0;
        Positions points;
    };
    std::vector<Sampled> sampled;
    for(const auto& b : bindings)
    {
        try
        {
            sample.strengths.push_back(static_cast<float>(driveStrength(b)));
            if(b.strength == Cloth::followStrength || !b.mesh.isNull())
            {
                const auto* points = &inputs;
                if(!b.mesh.isNull())
                {
                    auto found = std::find_if(sampled.begin(), sampled.end(),
                                             [&](const auto& item) { return item.mesh == b.mesh; });
                    if(found == sampled.end())
                    {
                        auto& entry = sampled.emplace_back();
                        entry.mesh = b.mesh;
                        auto data = MPlug(b.node, Constraint::targetMesh).asMObject();
                        entry.triangles = meshIndices(data, entry.vertices);
                        entry.points = sampleTarget(bindings, b, data, entry.vertices);
                        found = sampled.end() - 1;
                    }
                    if(b.surface)
                    {
                        const auto& s = *b.surface;
                        if(found->vertices != s.vertices || found->triangles != s.triangles)
                            throw std::runtime_error("Surface topology changed during capture.");
                        sampleSurface({found->points, s.triangles}, s.anchors, s.offset, sample.targets,
                                      s.radius > 0 ? &sample.normals : nullptr);
                        continue;
                    }
                    if(found->vertices != vertices || found->triangles != topology)
                        throw std::runtime_error("Goal topology must match the original cloth.");
                    points = &found->points;
                }
                for(auto id : b.indices)
                    for(unsigned k = 0; k < 3; ++k)
                        sample.targets.push_back(points->at(id*3+k));
                continue;
            }
            MMatrix matrix;
            matrix.setToIdentity();
            if(!b.target.isNull()) matrix = worldMatrix(MPlug(b.node, Constraint::target));
            const auto normal = b.hold ? holdNormal(matrix) : MVector();
            for(unsigned i = 0; i < b.offsets.length(); ++i)
            {
                auto point = b.offsets[i] * matrix;
                for(unsigned k = 0; k < 3; ++k)
                    sample.targets.push_back(static_cast<float>(point[k] * 0.01));
                if(b.hold)
                    for(unsigned k = 0; k < 3; ++k)
                        sample.normals.push_back(static_cast<float>(normal[k]));
            }
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error(std::string(MFnDependencyNode(b.node).name().asUTF8()) +
                                     ": " + e.what());
        }
    }
    return sample;
}
}

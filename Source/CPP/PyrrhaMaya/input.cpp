#include "input.h"
#include "constraints.h"
#include "collider_start.h"
#include <maya/MAnimControl.h>
#include "nodes.h"
#include "scene.h"
#include <pyrrha/resolution.h>
#include <nlohmann/json.hpp>

#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>

#include <maya/MArgDatabase.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MPxCommand.h>
#include <maya/MStringArray.h>
#include <maya/MTime.h>
#include <maya/MUuid.h>
#include <maya/MVector.h>
#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
namespace
{
void requireLink(const MPlug& source, const MPlug& target)
{
    if(target.source() != source)
        throw std::runtime_error(std::string("Repair connection to ") + target.name().asUTF8());
}

MObject owner(const MPlug& target, const MTypeId& type)
{
    auto source = target.source();
    if(source.isNull() || MFnDependencyNode(source.node()).typeId() != type)
        throw std::runtime_error(std::string("Missing owner of ") + target.name().asUTF8());
    return source.node();
}

MObject selectedCloth()
{
    MSelectionList active;
    check(MGlobal::getActiveSelectionList(active), "Read the active cloth selection");
    MObject answer;
    if(!active.length()) return answer;
    for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        auto cloth = it.thisNode();
        if(MFnDependencyNode(cloth).typeId() != Cloth::id) continue;
        auto shape = MPlug(cloth, Cloth::input).source().node();
        auto cache = destination(plug(cloth, "message"), Cache::id, Cache::cloth);
        MObject result, parent;
        if(!cache.isNull()) result = MPlug(cache, Cache::resultShape).source().node();
        if(shape.hasFn(MFn::kMesh)) parent = MFnDagNode(shape).parent(0);
        for(unsigned i = 0; i < active.length(); ++i)
        {
            MObject item;
            if(!active.getDependNode(i, item) || item.isNull()) continue;
            if(item != cloth && item != shape && item != cache && item != result && item != parent)
            {
                auto type = MFnDependencyNode(item).typeId();
                if(type == StitchNode::id)
                {
                    if(MPlug(item, StitchNode::clothA).source().node() != cloth) continue;
                }
                else if(type != Constraint::id || MPlug(item, Constraint::cloth).source().node() != cloth)
                    continue;
            }
            if(!answer.isNull() && answer != cloth) return MObject::kNullObj;
            answer = cloth;
        }
    }
    return answer;
}

class Selection final : public MPxCommand
{
public:
    MStatus doIt(const MArgList&) override
    {
        try
        {
            auto cloth = selectedCloth();
            setResult(cloth.isNull() ? MString() : MFnDependencyNode(cloth).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};

// Use the same world-space float data and face order as Capture::append.
// The advisory mode returns conflicts to the panel so it can offer selection.
MString inspectStart(const Network& nodes, const Spec& spec, const Indices& topology,
                     bool advisory, bool faces, const std::vector<ContactMesh>& bodies)
{
    const auto& p = *spec.physics;
    const MTime frame(spec.start, MTime::uiUnit());
    const auto now = MAnimControl::currentTime();
    if(now != frame)
    {
        // Refresh the timed context after key edits, as in pyrInspectLayers.
        const auto other = spec.end > spec.start ? MTime(spec.start+1, MTime::uiUnit()) : now;
        MDGContextGuard refresh{MDGContext(other)};
        for(const auto& body : bodies)
        {
            MPlug(body.node, ColliderNode::input).asMObject();
            MPlug(body.node, ColliderNode::matrix).asMObject();
        }
    }
    MDGContextGuard guard{now == frame ? MDGContext::fsNormal : MDGContext(frame)};
    auto data = inputMesh(nodes);
    std::uint32_t vertices;
    if(meshIndices(data, vertices) != topology || vertices != spec.vertices)
        throw std::runtime_error("Triangle indices changed at start. Use a fixed topology.");
    auto xyz = worldPoints(data, worldMatrix(MPlug(nodes.cloth, Cloth::matrix)));
    ResolutionReport report;
    if(p.selfContact)
    {
        report = inspectResolution(xyz, topology, p.thickness);
        if(!advisory) report.requireClear();
    }
    else validateSurface(xyz, topology);
    auto checks = nlohmann::json::array();
    for(std::size_t i = 0; i < bodies.size(); ++i)
    {
        const auto& c = p.colliders.at(i);
        const auto& body = bodies[i];
        const auto points = sampleCollider(body.node, c, body.topology);
        const IndexedSurface surface({points, body.topology});
        const auto check = colliderSelfCheck(surface, c);
        if(advisory)
            checks.push_back(colliderStartRow(body.node, c, body.topology, check));
        else
            check.requireClear(std::string(MFnDependencyNode(body.node).name().asUTF8()) + ": ");
    }
    if(!advisory) return {};
    nlohmann::json result = {{"selfContact", p.selfContact}, {"thicknessMm", p.thickness*1000},
                             {"count", report.conflicts.size()}, {"borderline", report.borderline}};
    result["colliderSelf"] = std::move(checks);
    if(p.velocityPrediction) result["velocityPrediction"] = true;
    if(p.strictConvergence) result["strictConvergence"] = true;
    if(p.extendNewtonLimit) result["extendNewtonLimit"] = true;
    if(std::isfinite(report.minimum))
    {
        result["minimumMm"] = report.minimum*1000;
        result["worst"] = report.worst;
    }
    if(faces)
    {
        auto displayed = plug(nodes.result, "outMesh").asMObject();
        if(meshIndices(displayed, vertices) != topology || vertices != spec.vertices)
            throw std::runtime_error("Displayed face indices differ from input at the start frame.");
        result["faces"] = report.conflicts;
    }
    return utf8(result.dump());
}

class Validate final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus parsed;
            MArgDatabase flags(syntax(), args, &parsed);
            check(parsed, "Read validation flags");
            if((flags.isFlagSet("-rs") && !flags.isFlagSet("-p"))
                || (flags.isFlagSet("-cf") && !flags.isFlagSet("-rs")))
                throw std::invalid_argument("Use -conflictFaces with -resolution and -physics.");
            auto nodes = network(clothArgument(flags));
            auto spec = settings(nodes);
            auto indices = meshIndices(inputMesh(nodes), spec.vertices);
            std::vector<ContactMesh> bodies;
            if(flags.isFlagSet("-p"))
            {
                readPhysics(spec, nodes, indices);
                bodies = readColliders(spec, nodes);
                DriveMap map;
                readDrives(spec, nodes, indices, map);
            }
            spec.validate();
            MStringArray info;
            for(auto value : {spec.clothId, std::to_string(spec.vertices), std::to_string(indices.size()/3),
                              topologyHash(spec.vertices, indices), std::to_string(spec.start),
                              std::to_string(spec.end), std::to_string(spec.fps)})
                info.append(utf8(value));
            info.append(MFnDependencyNode(nodes.cloth).name());
            info.append(MFnDagNode(nodes.input).fullPathName());
            info.append(MFnDagNode(nodes.result).fullPathName());
            if(spec.physics)
            {
                const bool advisory = flags.isFlagSet("-rs");
                auto report = inspectStart(nodes, spec, indices, advisory, flags.isFlagSet("-cf"), bodies);
                if(advisory) info.append(report);
            }
            setResult(info);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

MObject sceneSolver()
{
    MObject solver;
    for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        if(MFnDependencyNode(it.thisNode()).typeId() != Solver::id) continue;
        if(!solver.isNull()) throw std::runtime_error("Multiple solvers. Keep a single solver in this scene.");
        solver = it.thisNode();
    }
    return solver;
}

Network network(const MString& requested)
{
    Network n;
    if(requested.length())
    {
        n.cloth = named(requested);
        if(MFnDependencyNode(n.cloth).typeId() != Cloth::id)
            throw std::runtime_error("Specify a pyrCloth node.");
    }
    else
    {
        for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
        {
            auto obj = it.thisNode();
            if(MFnDependencyNode(obj).typeId() != Cloth::id) continue;
            if(!n.cloth.isNull())
            {
                n.cloth = selectedCloth();
                if(n.cloth.isNull())
                    throw std::runtime_error("Select exactly one cloth or choose it in Physics Manager.");
                break;
            }
            n.cloth = obj;
        }
    }
    if(n.cloth.isNull()) throw std::runtime_error("Select a triangulated mesh and create cloth.");
    n.solver = owner(MPlug(n.cloth, Cloth::solver), Solver::id);
    if(n.solver != sceneSolver()) throw std::runtime_error("Repair the solver link.");
    n.cache = destination(plug(n.cloth, "message"), Cache::id, Cache::cloth);
    if(n.cache.isNull()) throw std::runtime_error("Missing cache connection on cloth.");
    n.input = MPlug(n.cloth, Cloth::input).source().node();
    n.result = MPlug(n.cache, Cache::resultShape).source().node();
    if(n.input.isNull() || !n.input.hasFn(MFn::kMesh) ||
       n.result.isNull() || !n.result.hasFn(MFn::kMesh) || n.input == n.result)
        throw std::runtime_error("Connect distinct input and output mesh shapes.");
    MFnDagNode input(n.input), result(n.result);
    n.parent = input.parent(0);
    if(input.isInstanced(true) || result.isInstanced(true) || n.parent != result.parent(0))
        throw std::runtime_error("Input and result must share a non-instanced transform.");
    requireLink(plug(n.input, "outMesh"), MPlug(n.cloth, Cloth::input));
    requireLink(plug(n.input, "outMesh"), MPlug(n.cache, Cache::input));
    requireLink(plug(n.parent, "worldMatrix").elementByLogicalIndex(0), MPlug(n.cloth, Cloth::matrix));
    requireLink(plug(n.parent, "worldInverseMatrix").elementByLogicalIndex(0), MPlug(n.cache, Cache::inverse));
    requireLink(plug(named("time1"), "outTime"), MPlug(n.cache, Cache::time));
    requireOutputLink(MPlug(n.cache, Cache::output), n.result);
    return n;
}

MPlug displayMeshSource(const MObject& shape)
{
    // Maya inserts groupParts nodes for per-face shading assignments.
    auto upstream = plug(shape, "inMesh").source();
    for(unsigned depth = 0; !upstream.isNull() && upstream.node().hasFn(MFn::kGroupParts); ++depth)
    {
        if(depth >= 4096) throw std::runtime_error("Invalid shading group chain.");
        upstream = plug(upstream.node(), "inputGeometry").source();
    }
    return upstream;
}

void requireOutputLink(const MPlug& driver, const MObject& shape)
{
    if(displayMeshSource(shape) != driver)
        throw std::runtime_error("The result shape no longer receives the expected mesh output.");
}

Spec settings(const Network& nodes)
{
    if(!MGlobal::upAxis().isEquivalent(MVector::yAxis))
        throw std::runtime_error("This backend requires a Y-up scene.");
    Spec spec;
    spec.jobId = "validation";
    spec.clothId = MFnDependencyNode(nodes.cloth).uuid().asString().asUTF8();
    spec.start = MPlug(nodes.solver, Solver::start).asInt();
    spec.end = MPlug(nodes.solver, Solver::end).asInt();
    spec.fps = MTime(1.0, MTime::kSeconds).as(MTime::uiUnit());
    return spec;
}

MObject inputMesh(const Network& n)
{
    MStatus status;
    auto mesh = MPlug(n.cloth, Cloth::input).asMObject(&status);
    check(status, "Read animated input mesh");
    if(mesh.isNull()) throw std::runtime_error("No geometry on cloth input.");
    return mesh;
}

Indices meshIndices(const MObject& data, std::uint32_t& vertices)
{
    MStatus status;
    MFnMesh mesh(data, &status);
    check(status, "Read mesh");
    vertices = mesh.numVertices();
    MIntArray counts, ids;
    check(mesh.getVertices(counts, ids), "Read ordered triangles");
    // A large animated driver is checked at every substep. Bulk reads
    // avoid a Maya API call for every corner without weakening validation.
    std::vector<int> buffer(counts.length());
    if(!buffer.empty()) check(counts.get(buffer.data()), "Read face sizes");
    if(!std::all_of(buffer.begin(), buffer.end(), [](int n) { return n == 3; }))
        throw std::runtime_error("Triangulate the input mesh.");
    buffer.resize(ids.length());
    if(!buffer.empty()) check(ids.get(buffer.data()), "Read triangle indices");
    return Indices(buffer.begin(), buffer.end());
}

fs::path projectRoot()
{
    MStatus status;
    auto path = MGlobal::executeCommandStringResult("workspace -q -rootDirectory", false, false, &status);
    check(status, "Get current project");
    auto root = fs::u8path(path.asUTF8());
    if(!root.is_absolute() || !fs::is_directory(root))
        throw std::runtime_error("Set a valid Maya project before capture.");
    return root;
}

MString clothArgument(const MArgDatabase& flags)
{
    MString name;
    if(flags.isFlagSet("-cl"))
    {
        check(flags.getFlagArgument("-cl", 0, name), "Read cloth node");
        if(!name.length()) throw std::runtime_error("Provide a cloth node.");
    }
    return name;
}

void* selectionCommand() { return new Selection; }

MSyntax clothSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-cl", "-cloth", MSyntax::kString);
    return syntax;
}

MSyntax attachSyntax()
{
    auto syntax = clothSyntax();
    syntax.addArg(MSyntax::kString);
    return syntax;
}

MSyntax validateSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-p", "-physics");
    syntax.addFlag("-rs", "-resolution");
    syntax.addFlag("-cf", "-conflictFaces");
    return syntax;
}

void* validateCommand() { return new Validate; }
}

#include "input.h"
#include "nodes.h"
#include "stitches.h"
#include "scene.h"

#include <maya/MAnimControl.h>
#include <maya/MDGModifier.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnSingleIndexedComponent.h>
#include <maya/MIntArray.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
Indices selectedVertices(const Network& n)
{
    MSelectionList selection;
    check(MGlobal::getActiveSelectionList(selection), "Read selected vertices");
    Indices ids;
    for(unsigned i = 0; i < selection.length(); ++i)
    {
        MDagPath path;
        MObject component;
        if(!selection.getDagPath(i, path, component) || !component.hasFn(MFn::kMeshVertComponent))
            throw std::runtime_error("Choose vertices from the corresponding mesh only.");
        if(path.node() != n.input && path.node() != n.result)
            throw std::runtime_error(std::string("Expected only vertices of ") +
                MFnDependencyNode(n.result).name().asUTF8() + ". Remove " +
                path.fullPathName().asUTF8() + " from the selection.");
        MIntArray elements;
        check(MFnSingleIndexedComponent(component).getElements(elements), "Get vertex indices");
        for(unsigned j = 0; j < elements.length(); ++j) ids.push_back(elements[j]);
    }
    std::sort(ids.begin(), ids.end());
    ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
    return ids;
}

MSyntax bindRestSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-nf", "-noFixed");
    syntax.addFlag("-ro", "-restOnly");
    return syntax;
}

MSyntax setFixedVerticesSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-clr", "-clear");
    return syntax;
}

namespace
{
const char* topologyChanged = "Input topology changed. Clear old fixed vertices and bind the rest pose again.";

void requireEditable(const MObject& cloth, const MObject& attribute)
{
    MFnDependencyNode node(cloth);
    MPlug plug(cloth, attribute);
    if(node.isLocked() || node.isFromReferencedFile() || plug.isLocked() || plug.isDestination())
        throw std::runtime_error("Choose an editable cloth with unlocked binding attributes.");
}

Indices fixedSelection(const Network& n, unsigned vertices)
{
    auto ids = selectedVertices(n);
    if(ids.empty() || ids.size() >= vertices || ids.back() >= vertices)
        throw std::runtime_error("Select some, but not all, vertices as fixed.");
    return ids;
}

class BindingEdit : public MPxCommand
{
protected:
    MDGModifier changes;

    void setFixed(const MObject& cloth, const Indices& ids)
    {
        requireEditable(cloth, Cloth::fixed);
        requireEditable(cloth, Cloth::noFixed);
        MIntArray values;
        for(auto id : ids) values.append(static_cast<int>(id));
        MStatus status;
        auto array = MFnIntArrayData().create(values, &status);
        check(status, "Build pin array");
        check(changes.newPlugValue(MPlug(cloth, Cloth::fixed), array), "Set fixed vertices");
        check(changes.newPlugValueBool(MPlug(cloth, Cloth::noFixed), ids.empty()), "Record empty pin set");
    }

public:
    bool isUndoable() const override { return true; }
    MStatus undoIt() override { return changes.undoIt(); }
    MStatus redoIt() override
    {
        auto status = changes.doIt();
        if(!status) changes.undoIt();
        return status;
    }
};

class BindRest final : public BindingEdit
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read binding flags");
            const bool restOnly = flags.isFlagSet("-ro");
            if(restOnly && flags.isFlagSet("-nf"))
                throw std::runtime_error("Use either restOnly or noFixed.");
            auto n = network(clothArgument(flags));
            auto s = settings(n);
            if(std::abs(MAnimControl::currentTime().as(MTime::uiUnit()) - s.start) > 1e-6)
                throw std::runtime_error("Go to the solver start frame to bind the rest pose.");
            if(MPlug(n.cache, Cache::enabled).asBool())
                throw std::runtime_error("Switch playback to input before binding the rest pose.");
            auto triangles = meshIndices(inputMesh(n), s.vertices);
            auto hash = topologyHash(s.vertices, triangles);
            requireEditable(n.cloth, Cloth::restFrame);
            requireEditable(n.cloth, Cloth::restTopology);
            if(restOnly)
            {
                auto bound = MPlug(n.cloth, Cloth::restTopology).asString();
                if(!bound.length())
                {
                    // New cloth nodes default to noFixed=false for legacy scenes.
                    requireEditable(n.cloth, Cloth::noFixed);
                    check(changes.newPlugValueBool(MPlug(n.cloth, Cloth::noFixed), true), "Initialize empty pin set");
                }
                else if(bound.asUTF8() != hash && !MPlug(n.cloth, Cloth::noFixed).asBool())
                    throw std::runtime_error(topologyChanged);
                setResult(s.start);
            }
            else
            {
                // Keep the original combined operations for existing scripts.
                auto ids = flags.isFlagSet("-nf") ? Indices{} : fixedSelection(n, s.vertices);
                setFixed(n.cloth, ids);
                setResult(static_cast<int>(ids.size()));
            }
            check(changes.newPlugValueInt(MPlug(n.cloth, Cloth::restFrame), s.start), "Set rest frame");
            check(changes.newPlugValueString(MPlug(n.cloth, Cloth::restTopology), utf8(hash)),
                  "Bind topology");
            check(redoIt(), "Bind rest pose");
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

};

class SetFixedVertices final : public BindingEdit
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read fixed vertex options");
            auto n = network(clothArgument(flags));
            auto bound = MPlug(n.cloth, Cloth::restTopology).asString();
            if(!bound.length()) throw std::runtime_error("Bind the rest pose first.");
            Indices ids;
            // Allow clearing obsolete indices even when the input topology has changed.
            if(!flags.isFlagSet("-clr"))
            {
                std::uint32_t vertices;
                auto triangles = meshIndices(inputMesh(n), vertices);
                if(bound.asUTF8() != topologyHash(vertices, triangles))
                    throw std::runtime_error(topologyChanged);
                ids = fixedSelection(n, vertices);
            }
            setFixed(n.cloth, ids);
            check(redoIt(), "Edit fixed vertices");
            setResult(static_cast<int>(ids.size()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

void* bindRestCommand() { return new BindRest; }
void* setFixedVerticesCommand() { return new SetFixedVertices; }

void readPhysics(Spec& spec, const Network& n, const Indices& topology,
                 std::uint32_t peerVertices)
{
    auto bound = MPlug(n.cloth, Cloth::restTopology).asString();
    if(!bound.length()) throw std::runtime_error("Bind the rest pose first.");
    if(topologyHash(spec.vertices, topology) != bound.asUTF8())
        throw std::runtime_error(topologyChanged);
    spec.backend = "uipc.cuda";
    auto& p = spec.physics.emplace();
    p.gravityY = MPlug(n.solver, Solver::gravity).asDouble();
    p.strictConvergence = MPlug(n.solver, Solver::strictConvergence).asBool();
    switch(MPlug(n.solver, Solver::preconditioner).asShort())
    {
    case 0: p.preconditioner = Preconditioner::diagonal; break;
    case 1: p.preconditioner = Preconditioner::mas; break;
    default: throw std::invalid_argument("Select a supported FEM preconditioner.");
    }
    // Resolve the shared mode before hashing. Only cloth in this solve counts.
    switch(MPlug(n.solver, Solver::velocityPrediction).asShort())
    {
    case Solver::Off: p.velocityPrediction = false; break;
    case Solver::On: p.velocityPrediction = true; break;
    case Solver::Automatic:
        p.velocityPrediction = std::uint64_t{spec.vertices} + peerVertices >= 32'768;
        break;
    default: throw std::invalid_argument("Select a supported velocity prediction mode.");
    }
    p.selfContact = MPlug(n.cloth, Cloth::selfContact).asBool();
    switch(MPlug(n.cloth, Cloth::initialization).asShort())
    {
    case 0: p.initialization = Initialization::rest; break;
    case 1: p.initialization = Initialization::contactOnly; break;
    case 2: p.initialization = Initialization::sagFree; break;
    default: throw std::invalid_argument("Select a supported cloth initialization.");
    }
    // The other startup modes and tighter convergence already allow 320.
    // Ignore a dormant switch so it cannot invalidate an unchanged capture.
    if(!p.strictConvergence && p.initialization == Initialization::rest)
        p.extendNewtonLimit = MPlug(n.solver, Solver::extendNewtonLimit).asBool();
    p.substeps = MPlug(n.solver, Solver::substeps).asInt();
    p.restFrame = MPlug(n.cloth, Cloth::restFrame).asInt();
    readMaterial(p, n.cloth);
    p.thickness = MPlug(n.cloth, Cloth::thickness).asDouble() * 0.001;
    readStitches(spec, n);
    // Maya binary scenes may omit an empty Int32Array when saving.
    if(MPlug(n.cloth, Cloth::noFixed).asBool()) return;
    MStatus status;
    auto fixed = MPlug(n.cloth, Cloth::fixed).asMObject(&status);
    check(status, "Read fixed vertex array");
    MFnIntArrayData data(fixed, &status);
    check(status, "Missing fixed vertex array");
    auto ids = data.array();
    if(!ids.length()) throw std::runtime_error("Missing fixed vertex array. Set or clear fixed vertices.");
    p.fixed.reserve(ids.length());
    for(unsigned i = 0; i < ids.length(); ++i) p.fixed.push_back(ids[i]);
}
}

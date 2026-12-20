#include "input.h"
#include "nodes.h"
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
    return syntax;
}

namespace
{
class BindRest final : public MPxCommand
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
            check(status, "Read binding flags");
            auto n = network(clothArgument(flags));
            auto s = settings(n);
            if(std::abs(MAnimControl::currentTime().as(MTime::uiUnit()) - s.start) > 1e-6)
                throw std::runtime_error("Go to the solver start frame to bind the rest pose.");
            if(MPlug(n.cache, Cache::enabled).asBool())
                throw std::runtime_error("Switch playback to input before binding the rest pose.");
            auto triangles = meshIndices(inputMesh(n), s.vertices);
            auto hash = topologyHash(s.vertices, triangles);
            Indices ids;
            if(!flags.isFlagSet("-nf"))
            {
                ids = selectedVertices(n);
                if(ids.empty() || ids.size() >= s.vertices || ids.back() >= s.vertices)
                    throw std::runtime_error("Select some, but not all, vertices as fixed.");
            }
            MIntArray values;
            for(auto id : ids) values.append(static_cast<int>(id));
            MStatus result;
            auto array = MFnIntArrayData().create(values, &result);
            check(result, "Build pin array");
            check(changes.newPlugValue(MPlug(n.cloth, Cloth::fixed), array), "Bind fixed vertices");
            check(changes.newPlugValueBool(MPlug(n.cloth, Cloth::noFixed), ids.empty()), "Record free binding");
            check(changes.newPlugValueInt(MPlug(n.cloth, Cloth::restFrame), s.start), "Set rest frame");
            check(changes.newPlugValueString(MPlug(n.cloth, Cloth::restTopology), utf8(hash)),
                  "Bind topology");
            check(redoIt(), "Bind rest pose");
            setResult(values.length());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus undoIt() override { return changes.undoIt(); }
    MStatus redoIt() override
    {
        auto status = changes.doIt();
        if(!status) changes.undoIt();
        return status;
    }
};
}

void* bindRestCommand() { return new BindRest; }

void readPhysics(Spec& spec, const Network& n, const Indices& topology)
{
    auto bound = MPlug(n.cloth, Cloth::restTopology).asString();
    if(!bound.length()) throw std::runtime_error("Select fixed vertices and bind a resting pose first.");
    if(topologyHash(spec.vertices, topology) != bound.asUTF8())
        throw std::runtime_error("Input topology changed. Rebind the fixed vertices.");
    spec.backend = "uipc.cuda";
    auto& p = spec.physics.emplace();
    p.gravityY = MPlug(n.solver, Solver::gravity).asDouble();
    switch(MPlug(n.solver, Solver::preconditioner).asShort())
    {
    case 0: p.preconditioner = Preconditioner::diagonal; break;
    case 1: p.preconditioner = Preconditioner::mas; break;
    default: throw std::invalid_argument("Select a supported FEM preconditioner.");
    }
    p.selfContact = MPlug(n.cloth, Cloth::selfContact).asBool();
    p.substeps = MPlug(n.solver, Solver::substeps).asInt();
    p.restFrame = MPlug(n.cloth, Cloth::restFrame).asInt();
    readMaterial(p, n.cloth);
    p.thickness = MPlug(n.cloth, Cloth::thickness).asDouble() * 0.001;
    // Maya binary scenes may omit an empty Int32Array when saving.
    if(MPlug(n.cloth, Cloth::noFixed).asBool()) return;
    MStatus status;
    auto fixed = MPlug(n.cloth, Cloth::fixed).asMObject(&status);
    check(status, "Read fixed vertex array");
    MFnIntArrayData data(fixed, &status);
    check(status, "Missing fixed vertex array");
    auto ids = data.array();
    if(!ids.length()) throw std::runtime_error("Missing world pins. Rebind the rest pose.");
    p.fixed.reserve(ids.length());
    for(unsigned i = 0; i < ids.length(); ++i) p.fixed.push_back(ids[i]);
}
}

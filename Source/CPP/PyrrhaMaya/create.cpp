#include "nodes.h"
#include "input.h"
#include "mesh_utils.h"
#include "wrap_node.h"
#include "scene.h"

#include <maya/MAnimControl.h>
#include <maya/MDagModifier.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MObjectArray.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <cmath>
#include <limits>

namespace pyrrha::maya
{
MDagPath selectedMesh()
{
    MSelectionList selection;
    MGlobal::getActiveSelectionList(selection);
    MDagPath path;
    MObject component;
    if(selection.length() != 1 || !selection.getDagPath(0, path, component)
       || !component.isNull())
        throw std::runtime_error("Select one mesh object, without components.");
    if(path.hasFn(MFn::kTransform))
    {
        MObject shape;
        for(unsigned i = 0; i < path.childCount(); ++i)
        {
            auto child = path.child(i);
            if(!child.hasFn(MFn::kMesh) || MFnDagNode(child).isIntermediateObject()) continue;
            if(!shape.isNull()) throw std::runtime_error("Select a specific mesh shape.");
            shape = child;
        }
        if(shape.isNull()) throw std::runtime_error("No visible mesh shape on this transform.");
        check(path.push(shape), "Select mesh");
    }
    if(!path.hasFn(MFn::kMesh) || path.isInstanced())
        throw std::runtime_error("Select a non-instanced mesh.");
    return path;
}

namespace
{
MObject existingCloth(const MObject& shape)
{
    // Per-face shading can insert groupParts between cache and result.
    const auto cache = destination(plug(shape, "message"), Cache::id, Cache::resultShape);
    if(!cache.isNull() && MFnDependencyNode(cache).typeId() == Cache::id)
    {
        const auto cloth = MPlug(cache, Cache::cloth).source().node();
        if(cloth.isNull() || MFnDependencyNode(cloth).typeId() != Cloth::id)
            throw std::runtime_error("The cache has no cloth connection.");
        return cloth;
    }
    return destination(plug(shape, "outMesh"), Cloth::id, Cloth::input);
}

void validate(const MDagPath& path)
{
    requireEditableMesh(path);
    MIntArray counts, indices;
    check(MFnMesh(path).getVertices(counts, indices), "Read input faces");
    if(!counts.length()) throw std::runtime_error("Empty mesh.");
    for(unsigned i = 0; i < counts.length(); ++i)
        if(counts[i] != 3) throw std::runtime_error("Triangulate the mesh before creating cloth.");
}

int frame(MTime time)
{
    const double value = std::floor(time.as(MTime::uiUnit()));
    if(value < (std::numeric_limits<int>::min)() || value > (std::numeric_limits<int>::max)())
        throw std::runtime_error("Playback frame out of range.");
    return static_cast<int>(value);
}

class CreateCloth final : public MPxCommand
{
    MDagModifier nodes;
    MDGModifier links;
    bool created = false;

    void wire(const MDagPath& path, MObject solver, MObject cloth, MObject cache, MObject result,
              MObject material, bool initializeRange)
    {
        const MObject shape = path.node(), parent = path.transform();
        const auto connect = [&](MPlug a, MPlug b) { check(links.connect(a, b), "Connect cloth"); };
        connect(plug(material, "message"), MPlug(cloth, Cloth::material));
        check(links.newPlugValueBool(MPlug(cloth, Cloth::requiresMaterial), true), "Require material");
        connect(plug(solver, "message"), MPlug(cloth, Cloth::solver));
        connect(plug(cloth, "message"), MPlug(cache, Cache::cloth));
        connect(plug(shape, "outMesh"), MPlug(cloth, Cloth::input));
        connect(plug(parent, "worldMatrix").elementByLogicalIndex(0), MPlug(cloth, Cloth::matrix));
        connect(plug(shape, "outMesh"), MPlug(cache, Cache::input));
        connect(plug(parent, "worldInverseMatrix").elementByLogicalIndex(0),
                MPlug(cache, Cache::inverse));
        connect(plug(named("time1"), "outTime"), MPlug(cache, Cache::time));
        connect(MPlug(cache, Cache::output), plug(result, "inMesh"));
        connect(plug(result, "message"), MPlug(cache, Cache::resultShape));
        if(initializeRange)
        {
            check(links.newPlugValueInt(MPlug(solver, Solver::start), frame(MAnimControl::minTime())),
                  "Set start frame");
            check(links.newPlugValueInt(MPlug(solver, Solver::end), frame(MAnimControl::maxTime())),
                  "Set end frame");
        }
        assignShaders(links, path, result);
        check(links.newPlugValueBool(plug(shape, "intermediateObject"), true), "Hide source");
    }

public:
    bool isUndoable() const override { return created; }

    MStatus doIt(const MArgList&) override
    {
        try
        {
            auto path = selectedMesh();
            requireIndependentTarget(path.node());
            auto cloth = existingCloth(path.node());
            if(!cloth.isNull())
            {
                setResult(MFnDependencyNode(cloth).name());
                return MS::kSuccess;
            }
            if(!destination(plug(path.node(), "outMesh"), ColliderNode::id, ColliderNode::input).isNull())
                throw std::runtime_error("Remove the collider before creating a cloth on this mesh.");
            validate(path);
            MStatus status;
            auto solver = sceneSolver();
            const bool initializeRange = solver.isNull();
            if(initializeRange)
            {
                solver = nodes.MDGModifier::createNode(Solver::id, &status);
                check(status, "Create solver");
            }
            cloth = nodes.MDGModifier::createNode(Cloth::id, &status);
            check(status, "Create cloth");
            auto material = nodes.MDGModifier::createNode(Material::id, &status);
            check(status, "Create material");
            auto cache = nodes.MDGModifier::createNode(Cache::id, &status);
            check(status, "Create cache");
            auto result = nodes.createNode("mesh", path.transform(), &status);
            check(status, "Create output shape");
            check(nodes.renameNode(result, "pyrrhaResultShape#"), "Name result");
            check(nodes.doIt(), "Create nodes");
            try
            {
                wire(path, solver, cloth, cache, result, material, initializeRange);
                status = links.doIt();
                if(!status) links.undoIt();
                check(status, "Connect network");
            }
            catch(...)
            {
                nodes.undoIt();
                throw;
            }
            created = true;
            setResult(MFnDependencyNode(cloth).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus undoIt() override
    {
        auto result = links.undoIt();
        return result ? nodes.undoIt() : result;
    }

    MStatus redoIt() override
    {
        auto result = nodes.doIt();
        if(!result) return result;
        result = links.doIt();
        if(!result)
        {
            links.undoIt();
            nodes.undoIt();
        }
        return result;
    }
};
}

void* createClothCommand() { return new CreateCloth; }
}

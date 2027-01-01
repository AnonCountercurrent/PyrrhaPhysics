#include "wrap_node.h"
#include "constraints.h"
#include "scene.h"

#include <maya/MDagModifier.h>
#include <maya/MFnAttribute.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MObjectArray.h>
#include <maya/MObjectHandle.h>
#include <maya/MPxCommand.h>
#include <maya/MStringArray.h>

#include <algorithm>
#include <utility>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;

MString pathOf(const MObject& mesh)
{
    return MFnDagNode(mesh).fullPathName();
}

[[noreturn]] void reject(const MString& detail)
{
    throw std::runtime_error(detail.asUTF8());
}

void editable(const MObject& node, bool owned)
{
    MFnDependencyNode fn(node);
    if(fn.isLocked() || fn.isFromReferencedFile())
        reject(MString("Choose an editable local node. Check ")+fn.name());
    if(!owned) return;
    for(unsigned i = 0; i < fn.attributeCount(); ++i)
    {
        auto attr = fn.attribute(i);
        if(fn.attributeClass(attr)==MFnDependencyNode::kLocalDynamicAttr)
            reject(MString("Preserve custom attribute before unbinding: ")+fn.name()+
                   "."+MFnAttribute(attr).name());
    }
}

void requireNoTweaks(const MObject& shape)
{
    // Reading a component can create a zero-valued array element in Maya.
    auto tweaks = plug(shape,"pnts");
    for(unsigned i = 0; i < tweaks.numElements(); ++i)
    {
        auto entry = tweaks.elementByPhysicalIndex(i);
        for(unsigned k = 0; k < entry.numChildren(); ++k)
            if(entry.child(k).asFloat()!=0)
                reject(MString("Preserve result vertex edits before unbinding: ")+entry.name());
    }
}

struct Materials
{
    MObjectArray groups;
    MIntArray faces;

    explicit Materials(const MObject& shape)
    {
        check(MFnMesh(shape).getConnectedShaders(0,groups,faces),"Check material assignments");
    }

    MObject at(unsigned i) const
    {
        const auto id = faces[i];
        if(id<0) return MObject::kNullObj;
        if(static_cast<unsigned>(id)>=groups.length())
            throw std::runtime_error("Invalid face material. Inspect shading sets.");
        return groups[id];
    }

    bool contains(const MObject& group) const
    {
        for(unsigned i = 0; i < groups.length(); ++i)
            if(groups[i]==group) return true;
        return false;
    }
};

void matchingMaterials(const Materials& result, const MObject& input)
{
    Materials original(input);
    if(result.faces.length()!=original.faces.length())
        throw std::runtime_error("Input and result face counts differ. Inspect the result history.");
    for(unsigned i = 0; i < result.faces.length(); ++i)
        if(result.at(i)!=original.at(i))
            throw std::runtime_error("Different material on result face "+std::to_string(i)+
                                     ". Preserve the assignment and match the original before unbinding.");
}

bool sameAttribute(const MPlug& p, const char* name)
{
    return p.attribute()==plug(p.node(),name).attribute();
}

bool childOf(MPlug p, const char* name)
{
    while(p.isElement() || p.isChild()) p = p.isElement() ? p.array() : p.parent();
    return sameAttribute(p,name);
}

// A result mesh may own a private chain of groupParts and groupId nodes
// for per-face shading. Follow the actual data path, never node names.
struct Removal
{
    MObject node;
    Network target;
    std::vector<MObject> owned;
    std::vector<MObjectHandle> keep;
    std::vector<std::pair<MPlug,MPlug>> inputs;
    MStringArray curves;
    bool legacy;

    bool owns(const MObject& item) const
    {
        return std::find(owned.begin(),owned.end(),item)!=owned.end();
    }

    void include(const MObject& item)
    {
        if(owns(item)) throw std::runtime_error("Shared or cyclic result history. Inspect the wrap.");
        editable(item,true);
        owned.push_back(item);
    }

    void trace()
    {
        include(node);
        include(target.result);
        auto p = plug(target.result,"inMesh").sourceWithConversion();
        while(!p.isNull() && p.node().hasFn(MFn::kGroupParts))
        {
            const auto part = p.node();
            if(!sameAttribute(p,"outputGeometry"))
                reject(MString("Unexpected shading output: ")+p.name());
            include(part);
            const auto id = plug(part,"groupId").sourceWithConversion();
            if(id.isNull() || !id.node().hasFn(MFn::kGroupId) || !sameAttribute(id,"groupId"))
                reject(MString("Missing group ID on ")+MFnDependencyNode(part).name());
            include(id.node());
            p = plug(part,"inputGeometry").sourceWithConversion();
        }
        if(p!=MPlug(node,W::output))
            throw std::runtime_error("Preserve the downstream result history before unbinding.");
    }

    bool materialLink(const MPlug& local, const MPlug& external, bool source,
                      const Materials& materials) const
    {
        if(!external.node().hasFn(MFn::kShadingEngine) || !materials.contains(external.node()))
            return false;
        if(local.node()==target.result && childOf(local,"instObjGroups"))
            return source ? sameAttribute(external,"dagSetMembers")
                          : sameAttribute(external,"memberWireframeColor");
        return source && local.node().hasFn(MFn::kGroupId) && sameAttribute(local,"message") &&
               sameAttribute(external,"groupNodes");
    }

    bool privateLink(const MPlug& from, const MPlug& to) const
    {
        if(to==MPlug(node,W::resultShape))
            return from==plug(target.result,"message");
        if(from.node().hasFn(MFn::kGroupId) && sameAttribute(from,"groupId"))
            return (to.node()==target.result && sameAttribute(to,"objectGroupId")) ||
                   (to.node().hasFn(MFn::kGroupParts) && sameAttribute(to,"groupId"));
        if(from==MPlug(node,W::output) ||
           (from.node().hasFn(MFn::kGroupParts) && sameAttribute(from,"outputGeometry")))
            return to==plug(target.result,"inMesh") ||
                   (to.node().hasFn(MFn::kGroupParts) && sameAttribute(to,"inputGeometry"));
        return false;
    }

    void link(const MPlug& local, const MPlug& external, bool source, const Materials& materials)
    {
        if(local.isLocked() || external.isLocked())
            reject(MString("Unlock connection before unbinding: ")+local.name()+" / "+external.name());
        if(owns(external.node()))
        {
            if(source && !privateLink(local,external))
                reject(MString("Preserve the extra result connection: ")+local.name()+" / "+external.name());
            return;
        }
        keep.emplace_back(external.node());
        if(materialLink(local,external,source,materials)) return;
        if(local.node()==node && !source)
        {
            const auto attr = local.attribute();
            if((attr==W::envelope || attr==W::enabled) && external.node().hasFn(MFn::kAnimCurve))
            {
                curves.append(external.name());
                inputs.emplace_back(external,local);
                return;
            }
            for(auto allowed : {W::cloth,W::input,W::matrix,W::driver,W::driverId,
                                W::driverStatus,W::driverMatrix,W::bodyMesh,W::bodyMatrix})
                if(attr==allowed)
                {
                    inputs.emplace_back(external,local);
                    return;
                }
        }
        reject(MString("Preserve the external connection before unbinding: ")+
               local.name()+" / "+external.name());
    }

    explicit Removal(const MObject& wrap) : node(wrap)
    {
        if(MFnDependencyNode(node).typeId()!=W::id)
            throw std::runtime_error("Choose one pyrWrap node.");
        target = weightMeshes(editableChannel(node));
        legacy = !MPlug(node,W::resultId).asString().length();
        auto intermediate = plug(target.input,"intermediateObject");
        if(intermediate.isLocked() || intermediate.isDestination())
            reject(MString("Unlock the original mesh state: ")+intermediate.name());
        for(auto attr : {W::weights,W::records,W::enabled,W::envelope})
            if(MPlug(node,attr).isLocked())
                reject(MString("Unlock protected wrap data before unbinding: ")+MPlug(node,attr).name());
        editable(target.input,false);
        editable(target.parent,false);
        trace();
        requireNoTweaks(target.result);
        Materials materials(target.result);
        matchingMaterials(materials,target.input);
        for(auto item : owned)
        {
            MPlugArray connections;
            check(MFnDependencyNode(item).getConnections(connections),"Inspect result links");
            for(unsigned i = 0; i < connections.length(); ++i)
            {
                auto local = connections[i];
                if(local.isDestination()) link(local,local.sourceWithConversion(),false,materials);
                if(!local.isSource()) continue;
                MPlugArray edges;
                local.destinationsWithConversions(edges);
                for(unsigned j = 0; j < edges.length(); ++j)
                    link(local,edges[j],true,materials);
            }
        }
    }
};

class Unbind final : public MPxCommand
{
    MDagModifier disconnect, remove;
    MSelectionList before, after;
    bool selected = false, committed = false;

    void selection(const Removal& plan)
    {
        check(MGlobal::getActiveSelectionList(before),"Snapshot selection");
        after = before;
        for(unsigned i = before.length(); i>0; --i)
        {
            MObject item;
            if(before.getDependNode(i-1,item) && plan.owns(item))
            {
                check(after.remove(i-1),"Filter selection");
                selected = true;
            }
        }
        if(selected)
        {
            MDagPath path;
            check(MDagPath::getAPathTo(plan.target.input,path),"Find original mesh");
            check(after.add(path,MObject::kNullObj,true),"Choose restored mesh");
        }
    }

    void apply(const Removal& plan)
    {
        selection(plan);
        std::vector<MObjectHandle> deleted;
        for(auto item : plan.owned) deleted.emplace_back(item);
        check(disconnect.newPlugValueBool(plug(plan.target.input,"intermediateObject"),false),
              "Restore original mesh");
        for(const auto& edge : plan.inputs)
            check(disconnect.disconnect(edge.first,edge.second),"Isolate wrap input");

        // Deleting a DAG mesh can delete its upstream history immediately
        // when queued. Commit the cuts first, including any animation.
        auto status = disconnect.doIt();
        if(!status) disconnect.undoIt();
        check(status,"Isolate wrap for removal");
        try
        {
            check(remove.deleteNode(plan.target.result,false),"Remove private wrap output");
            check(remove.doIt(),"Commit removal");
            // Maya 2025 may keep per-face group IDs after deleting mesh history.
            // Only remove IDs verified as private by Removal, on the same undo stack.
            for(const auto& item : deleted)
            {
                if(!item.isValid() || !item.object().hasFn(MFn::kGroupId)) continue;
                check(remove.deleteNode(item.object(),false),"Remove private shading ID");
                check(remove.doIt(),"Commit private shading ID removal");
            }
            for(const auto& item : deleted)
                if(item.isValid())
                    throw std::runtime_error("Maya retained a private wrap node. Removal cancelled.");
            for(const auto& item : plan.keep)
                if(!item.isValid())
                    throw std::runtime_error("An upstream node would have been removed. Removal cancelled.");
            if(selected) check(MGlobal::setActiveSelectionList(after),"Select restored mesh");
        }
        catch(...)
        {
            remove.undoIt();
            disconnect.undoIt();
            if(selected) MGlobal::setActiveSelectionList(before);
            throw;
        }
    }

public:
    bool isUndoable() const override { return committed; }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read unbind arguments");
            MString name;
            check(flags.getFlagArgument("-nd",0,name),"Name the wrap to remove");
            Removal plan(named(name));
            const auto original = pathOf(plan.target.input);
            if(flags.isFlagSet("-rs"))
            {
                MString expected;
                check(flags.getFlagArgument("-rs",0,expected),"Read expected result");
                if(named(expected)!=plan.target.result)
                    throw std::runtime_error("The wrap result changed. Inspect the original and result.");
            }
            if(flags.isFlagSet("-ck"))
            {
                MStringArray info;
                info.append(original);
                info.append(pathOf(plan.target.result));
                info.append(plan.legacy ? "legacy" : "bound");
                for(unsigned i = 0; i < plan.curves.length(); ++i) info.append(plan.curves[i]);
                setResult(info);
                return MS::kSuccess;
            }
            if(plan.legacy && !flags.isFlagSet("-rs"))
                throw std::runtime_error("Legacy binding. Inspect checkOnly and confirm its resultShape.");
            if(MGlobal::mayaState()==MGlobal::kInteractive &&
               MGlobal::executeCommandStringResult("currentCtx")=="pyrWeightContext" &&
               MGlobal::executeCommandStringResult("pyrPaintContext -q -node pyrWeightContext")==
                   MFnDependencyNode(plan.node).name())
                throw std::runtime_error("Finish painting this wrap before unbinding.");
            apply(plan);
            committed = true;
            setResult(original);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus undoIt() override
    {
        auto status = remove.undoIt();
        if(!status) return status;
        status = disconnect.undoIt();
        if(status && selected) status = MGlobal::setActiveSelectionList(before);
        return status;
    }

    MStatus redoIt() override
    {
        auto status = disconnect.doIt();
        if(!status)
        {
            disconnect.undoIt();
            return status;
        }
        status = remove.doIt();
        if(!status)
        {
            remove.undoIt();
            disconnect.undoIt();
            return status;
        }
        return selected ? MGlobal::setActiveSelectionList(after) : MS::kSuccess;
    }
};
}

void* unbindWrapCommand() { return new Unbind; }
MSyntax unbindWrapSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-nd","-node",MSyntax::kString);
    syntax.addFlag("-rs","-resultShape",MSyntax::kString);
    syntax.addFlag("-ck","-checkOnly");
    return syntax;
}
}

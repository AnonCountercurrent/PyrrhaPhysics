#include "wrap_review.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MArgList.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MPxCommand.h>
#include <maya/MUuid.h>

#include <algorithm>
#include <maya/MIntArray.h>
#include <cmath>
#include <sstream>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;

MObject objectArgument(const MArgDatabase& flags)
{
    MString name;
    check(flags.getFlagArgument("-nd",0,name),"Specify a wrap node");
    auto obj = named(name);
    MFnDependencyNode fn(obj);
    if(fn.typeId()!=W::id || fn.isFromReferencedFile() || fn.isLocked())
        throw std::runtime_error("Select an editable pyrWrap.");
    return obj;
}

MObject visibleMesh(const MString& name)
{
    auto node = named(name);
    if(!node.hasFn(MFn::kTransform)) return node;
    MFnDagNode parent(node);
    MObject mesh;
    for(unsigned j = 0; j < parent.childCount(); ++j)
    {
        auto obj = parent.child(j);
        if(!obj.hasFn(MFn::kMesh) || MFnDagNode(obj).isIntermediateObject()) continue;
        if(!mesh.isNull()) throw std::runtime_error("Specify the exact obstacle shape.");
        mesh = obj;
    }
    return mesh;
}

void addSurface(std::vector<MObject>& list, MObject item, const MObject& node)
{
    if(!item.hasFn(MFn::kMesh) || MFnDagNode(item).isIntermediateObject() ||
       MFnDagNode(item).isInstanced(true) || item==MPlug(node,W::input).source().node() ||
       item==MPlug(node,W::resultShape).source().node())
        throw std::runtime_error("Expected an independent, non-instanced obstacle shape.");
    if(std::find(list.begin(),list.end(),item)!=list.end())
        throw std::runtime_error("Duplicate wrap obstacle.");
    for(MItDependencyGraph it(item,MFn::kInvalid,MItDependencyGraph::kUpstream,
                               MItDependencyGraph::kDepthFirst,MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
    {
        auto type = MFnDependencyNode(it.currentItem()).typeId();
        if(type==W::id || type==Cache::id)
            throw std::runtime_error("An obstacle cannot depend on a wrap or cache.");
    }
    list.push_back(item);
}

std::vector<MObject> obstacles(const MArgDatabase& flags, const MObject& node)
{
    std::vector<MObject> list;
    if(flags.isFlagSet("-sf"))
    {
        for(unsigned i = 0; i < flags.numberOfFlagUses("-sf"); ++i)
        {
            MArgList args;
            check(flags.getFlagArgumentList("-sf",i,args),"Read obstacle");
            addSurface(list,visibleMesh(args.asString(0)),node);
        }
    }
    else
    {
        auto source = MPlug(node,W::cloth).source().node();
        if(source.isNull()) throw std::runtime_error("Reconnect the wrap to its original cloth.");
        auto n = network(MFnDependencyNode(source).name());
        auto spec = settings(n);
        spec.physics.emplace();
        for(const auto& body : readColliders(spec,n)) addSurface(list,body.input,node);
    }
    if(list.empty()) throw std::runtime_error("Specify a surface or enable a collider.");
    return list;
}

class SetContacts final : public MPxCommand
{
    MDGModifier edit;

    void connect(const MObject& node, const std::vector<MObject>& items)
    {
        for(auto attr : {W::bodyMesh,W::bodyMatrix})
        {
            MPlug array(node,attr);
            if(array.isLocked()) throw std::runtime_error("Unlock the obstacle connections.");
            MIntArray used;
            array.getExistingArrayAttributeIndices(used);
            for(unsigned j = 0; j < used.length(); ++j)
            {
                auto dst = array.elementByLogicalIndex(used[j]);
                if(dst.isLocked()) throw std::runtime_error("Unlock the obstacle element.");
                auto src = dst.source();
                if(!src.isNull()) check(edit.disconnect(src,dst),"Disconnect previous obstacle");
            }
        }
        std::ostringstream description;
        for(unsigned i = 0; i < items.size(); ++i)
        {
            auto mesh = items[i];
            auto parent = MFnDagNode(mesh).parent(0);
            auto geometry = plug(mesh,"outMesh");
            auto matrix = plug(parent,"worldMatrix").elementByLogicalIndex(0);
            std::uint32_t count = 0;
            auto topology = meshIndices(geometry.asMObject(),count);
            validateSurface(worldPoints(geometry.asMObject(),worldMatrix(matrix)),topology);
            description << MFnDependencyNode(mesh).uuid().asString().asUTF8() << ' '
                        << MFnDependencyNode(parent).uuid().asString().asUTF8() << ' '
                        << topologyHash(count,topology) << '\n';
            check(edit.connect(geometry,MPlug(node,W::bodyMesh).elementByLogicalIndex(i)),
                  "Connect obstacle surface");
            check(edit.connect(matrix,MPlug(node,W::bodyMatrix).elementByLogicalIndex(i)),
                  "Connect obstacle matrix");
        }
        check(edit.newPlugValueString(MPlug(node,W::bodyList),utf8(description.str())),"Store obstacle list");
    }

public:
    bool isUndoable() const override { return true; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read contact settings");
            auto node = objectArgument(flags);
            for(auto attr : {W::contactMode,W::bodyList,W::clearance,W::limit})
                if(MPlug(node,attr).isLocked()) throw std::runtime_error("Unlock wrap contact settings.");
            MString mode;
            check(flags.getFlagArgument("-md",0,mode),"Specify off, inspect or correct");
            if(mode!="off" && mode!="inspect" && mode!="correct")
                throw std::runtime_error("Use off, inspect or correct.");
            if(mode=="off" && (flags.isFlagSet("-sf") || flags.isFlagSet("-gp")))
                throw std::runtime_error("No obstacle settings are needed in off mode.");
            if((mode=="correct") != flags.isFlagSet("-lm"))
                throw std::runtime_error("Specify limitMm only for correct mode.");
            double gap = 1, limit = 0;
            if(flags.isFlagSet("-gp")) check(flags.getFlagArgument("-gp",0,gap),"Read gap");
            if(flags.isFlagSet("-lm")) check(flags.getFlagArgument("-lm",0,limit),"Read correction limit");
            if(!std::isfinite(gap) || gap<=0 || !std::isfinite(limit) || (mode=="correct" && limit<=0))
                throw std::runtime_error("Specify positive finite distances in millimetres.");
            auto items = mode=="off" ? std::vector<MObject>{} : obstacles(flags,node);
            connect(node,items);
            check(edit.newPlugValueShort(MPlug(node,W::contactMode),
                  mode=="correct" ? 2 : mode=="inspect" ? 1 : 0),"Choose contact mode");
            check(edit.newPlugValueDouble(MPlug(node,W::clearance),gap),"Set clearance");
            check(edit.newPlugValueDouble(MPlug(node,W::limit),limit),"Set correction limit");
            check(redoIt(),"Set wrap contacts");
            setResult(static_cast<int>(items.size()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto result = edit.doIt();
        if(!result) edit.undoIt();
        return result;
    }
};
}

void* wrapContactsCommand() { return new SetContacts; }
MSyntax wrapContactsSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-nd","-node",MSyntax::kString);
    syntax.addFlag("-md","-mode",MSyntax::kString);
    syntax.addFlag("-gp","-gapMm",MSyntax::kDouble);
    syntax.addFlag("-lm","-limitMm",MSyntax::kDouble);
    syntax.addFlag("-sf","-surface",MSyntax::kString);
    syntax.makeFlagMultiUse("-sf");
    return syntax;
}
}

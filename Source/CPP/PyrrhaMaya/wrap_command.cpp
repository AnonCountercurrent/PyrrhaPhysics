#include "wrap_node.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MArgList.h>
#include <maya/MDagModifier.h>
#include <maya/MDoubleArray.h>
#include <maya/MIntArray.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MPxCommand.h>
#include <maya/MStringArray.h>
#include <maya/MTime.h>
#include <maya/MUuid.h>

#include <sstream>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;

MString identity(const MObject& node)
{
    return MFnDependencyNode(node).uuid().asString();
}

MPlug matrixSource(const MObject& parent)
{
    return plug(parent,"worldMatrix").elementByLogicalIndex(0);
}

void validateTarget(const MDagPath& path, const Network& n)
{
    requireEditableMesh(path);
    auto shape = path.node();
    requireIndependentTarget(shape);
    if(path.transform()==n.parent ||
       !destination(plug(shape,"outMesh"),Cloth::id,Cloth::input).isNull() ||
       !destination(plug(shape,"outMesh"),ColliderNode::id,ColliderNode::input).isNull() ||
       !destination(plug(shape,"message"),Cache::id,Cache::resultShape).isNull())
        throw std::runtime_error("Choose an independent target mesh outside the simulation.");
    for(MItDependencyGraph it(shape,MFn::kInvalid,MItDependencyGraph::kUpstream,
                               MItDependencyGraph::kDepthFirst,MItDependencyGraph::kNodeLevel);
        !it.isDone(); it.next())
    {
        auto type = MFnDependencyNode(it.currentItem()).typeId();
        if(type==Cache::id || type==W::id)
            throw std::runtime_error("Choose a target not driven by a cache or a wrap.");
    }
}

MDagPath existingTarget(const MObject& node, const Network& n)
{
    MFnDependencyNode wrap(node);
    if(wrap.typeId()!=W::id || wrap.isLocked() || wrap.isFromReferencedFile())
        throw std::runtime_error("Choose an editable pyrWrap node.");
    auto target = MPlug(node,W::input).source().node();
    auto result = MPlug(node,W::resultShape).source().node();
    if(!target.hasFn(MFn::kMesh) || !result.hasFn(MFn::kMesh) ||
       MFnDagNode(target).isInstanced(true) || MFnDagNode(result).isInstanced(true) ||
       MFnDagNode(target).parent(0)!=MFnDagNode(result).parent(0) ||
       MPlug(node,W::targetId).asString()!=identity(target) ||
       MPlug(node,W::cacheId).asString()!=identity(n.cache) ||
       MPlug(node,W::ownerId).asString()!=identity(n.cloth) ||
       MPlug(node,W::driver).source()!=MPlug(n.cache,Cache::output) ||
       MPlug(node,W::matrix).source()!=matrixSource(MFnDagNode(target).parent(0)) ||
       MPlug(node,W::driverMatrix).source()!=matrixSource(n.parent))
        throw std::runtime_error("Restore the original wrap connections before rebinding.");
    auto resultId = MPlug(node,W::resultId).asString();
    if(resultId.length() && resultId!=identity(result))
        throw std::runtime_error("Restore the original wrap output before rebinding.");
    requireOutputLink(MPlug(node,W::output),result);
    MDagPath path;
    check(MDagPath::getAPathTo(target,path),"Find wrap target");
    return path;
}

struct Options
{
    WrapOptions values;
    MString direction = "either";

    Options(const MArgDatabase& flags, const MObject& previous)
    {
        auto millimetres = [&](const char* name, MObject attr, double value) {
            double mm = previous.isNull() ? value*1000 : MPlug(previous,attr).asDouble();
            if(flags.isFlagSet(name)) check(flags.getFlagArgument(name,0,mm),"Read wrap limits");
            return mm*0.001;
        };
        values.maxDistance = millimetres("-md",W::distance,values.maxDistance);
        values.ambiguity = millimetres("-am",W::ambiguity,values.ambiguity);
        if(!previous.isNull()) direction = MPlug(previous,W::direction).asString();
        if(flags.isFlagSet("-sd"))
            check(flags.getFlagArgument("-sd",0,direction),"Read direction");
        if(direction=="aligned") values.side = WrapSide::aligned;
        else if(direction=="opposed") values.side = WrapSide::opposed;
        else if(direction!="either") throw std::runtime_error("Use either, aligned or opposed.");

        for(auto flag : {"-sr","-tr","-mp"})
            for(unsigned j = 0; j < flags.numberOfFlagUses(flag); ++j)
            {
                MArgList item;
                check(flags.getFlagArgumentList(flag,j,item),"Read correspondence");
                MStatus status;
                auto id = item.asInt(0,&status);
                check(status,"Read region or triangle number");
                if(id<0) throw std::runtime_error("Expected non-negative region and triangle numbers.");
                auto index = static_cast<std::uint32_t>(id);
                if(flag[1]=='s') values.sourceRegions.push_back(index);
                else if(flag[1]=='t') values.targetRegions.push_back(index);
                else
                {
                    MaterialPoint point{index};
                    for(int k=0; k<3; ++k)
                    {
                        point.barycentric[k] = item.asDouble(k+1,&status);
                        check(status,"Read material point");
                    }
                    values.known.push_back(point);
                }
            }
        if(!previous.isNull() && method()!=MPlug(previous,W::method).asString())
            throw std::runtime_error("Repeat the same binding method and any region or material arrays.");
    }

    MString method() const
    {
        MString value = values.known.empty() ? "closest" : "material";
        if(!values.sourceRegions.empty()) value += "+regions";
        return value;
    }
};

WrapReport measure(const Network& n, const MDagPath& path, int start, const WrapOptions& options)
{
    MDGContext context(MTime(start,MTime::uiUnit()));
    MDGContextGuard guard(context);
    const auto driver = inputMesh(n);
    std::uint32_t count;
    auto triangles = meshIndices(driver,count);
    auto source = worldPoints(driver,worldMatrix(MPlug(n.cloth,Cloth::matrix)));
    auto target = readWrapMesh(plug(path.node(),"outMesh").asMObject(),
                               worldMatrix(matrixSource(path.transform())));
    return bindWrap({source,triangles},target.view(),options);
}

MString describe(const WrapIssue& issue)
{
    std::ostringstream text;
    text << issue.vertex << " ";
    switch(issue.reason)
    {
    case WrapFailure::noRegion: text << "region"; break;
    case WrapFailure::noDirection: text << "direction"; break;
    case WrapFailure::tooFar: text << "distance"; break;
    case WrapFailure::ambiguous: text << "ambiguous"; break;
    }
    text << ' ' << (issue.face ? std::to_string(*issue.face) : "-")
         << ' ' << (issue.competitor ? std::to_string(*issue.competitor) : "-")
         << ' ' << (issue.distance<0 ? -1 : 1000*issue.distance)
         << ' ' << (issue.gap<0 ? -1 : 1000*issue.gap);
    return utf8(text.str());
}

class WrapAnchors final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            if(args.length()!=1) throw std::invalid_argument("Specify one display wrap.");
            const auto node = named(args.asString(0));
            if(MFnDependencyNode(node).typeId()!=W::id)
                throw std::invalid_argument("Choose a pyrWrap node.");
            const auto binding = readWrapBinding(MPlug(node,W::records).asMObject(),
                MPlug(node,W::checksum).asString(),MPlug(node,W::sourceTopology).asString(),
                MPlug(node,W::targetTopology).asString());
            MDoubleArray result;
            check(result.setLength(static_cast<unsigned>(6*binding.points.size())), "Prepare wrap correspondence");
            unsigned cursor = 0;
            for(const auto& p : binding.points)
            {
                result[cursor++] = p.support.face;
                for(double b : p.support.barycentric) result[cursor++] = b;
                result[cursor++] = 1000*p.distance;
                result[cursor++] = p.gap < 0 ? -1. : 1000*p.gap;
            }
            setResult(result);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};

class BindWrap final : public MPxCommand
{
    MDagModifier nodes;
    MDGModifier links;
    bool created = false, changed = false;

    void wire(const Network& n, const MDagPath& path, MObject wrap, MObject result)
    {
        auto connect = [&](MPlug a,MPlug b) { check(links.connect(a,b),"Connect wrap"); };
        auto id = [&](MObject field,MObject object) {
            check(links.newPlugValueString(MPlug(wrap,field),identity(object)),"Store wrap identity");
        };
        connect(plug(n.cloth,"message"),MPlug(wrap,W::cloth));
        connect(MPlug(n.cache,Cache::output),MPlug(wrap,W::driver));
        connect(MPlug(n.cache,Cache::status),MPlug(wrap,W::driverStatus));
        connect(MPlug(n.cache,Cache::identity),MPlug(wrap,W::driverId));
        connect(matrixSource(n.parent),MPlug(wrap,W::driverMatrix));
        connect(plug(path.node(),"outMesh"),MPlug(wrap,W::input));
        connect(matrixSource(path.transform()),MPlug(wrap,W::matrix));
        connect(MPlug(wrap,W::output),plug(result,"inMesh"));
        connect(plug(result,"message"),MPlug(wrap,W::resultShape));
        id(W::ownerId,n.cloth);
        id(W::targetId,path.node());
        id(W::resultId,result);
        id(W::cacheId,n.cache);
        id(W::sourceParent,n.parent);
        id(W::targetParent,path.transform());
    }

    void write(MObject node, int start, const Options& options, const WrapBinding& binding)
    {
        auto field = [&](MObject attr) {
            MPlug p(node,attr);
            if(p.isLocked() || p.isDestination()) throw std::runtime_error("Unlock the wrap binding.");
            return p;
        };
        if(!created && field(W::targetTopology).asString().asUTF8()!=binding.targetTopology)
            throw std::runtime_error("Target topology changed. Recreate the wrap and its weights.");
        auto data = packWrap(binding);
        MStatus status;
        auto array = MFnIntArrayData().create(MIntArray(data.words.data(),
                                                        static_cast<unsigned>(data.words.size())),&status);
        check(status,"Pack wrap data");
        check(links.newPlugValue(field(W::records),array),"Store wrap records");
        check(links.newPlugValueString(field(W::checksum),utf8(data.hash)),"Sign wrap records");
        check(links.newPlugValueString(field(W::sourceTopology),utf8(binding.sourceTopology)),"Bind driver");
        check(links.newPlugValueString(field(W::targetTopology),utf8(binding.targetTopology)),"Bind target");
        check(links.newPlugValueString(field(W::direction),options.direction),"Store direction");
        check(links.newPlugValueString(field(W::method),options.method()),"Store wrap method");
        check(links.newPlugValueInt(field(W::bindFrame),start),"Store wrap time");
        check(links.newPlugValueDouble(field(W::distance),options.values.maxDistance*1000),"Store distance");
        check(links.newPlugValueDouble(field(W::ambiguity),options.values.ambiguity*1000),"Store ambiguity");
        if(created)
        {
            MDoubleArray full(static_cast<unsigned>(binding.points.size()),1.0);
            auto weightData = MFnDoubleArrayData().create(full,&status);
            check(status,"Prepare wrap weights");
            check(links.newPlugValue(field(W::weights),weightData),"Store wrap weights");
        }
    }

public:
    bool isUndoable() const override { return changed; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read wrap settings");
            MObject node;
            auto requested = clothArgument(flags);
            if(flags.isFlagSet("-rb"))
            {
                MString name;
                check(flags.getFlagArgument("-rb",0,name),"Read wrap node");
                node = named(name);
                if(MFnDependencyNode(node).typeId()!=W::id)
                    throw std::runtime_error("Specify a pyrWrap to rebind.");
                auto owner = MPlug(node,W::cloth).source().node();
                if(owner.isNull()) throw std::runtime_error("Missing wrap owner.");
                if(!requested.length()) requested = MFnDependencyNode(owner).name();
            }
            auto n = network(requested);
            auto path = node.isNull() ? selectedMesh() : existingTarget(node,n);
            if(node.isNull()) validateTarget(path,n);
            Options options(flags,node);
            auto start = settings(n).start;
            auto report = measure(n,path,start,options.values);
            if(flags.isFlagSet("-ck"))
            {
                MStringArray issues;
                for(auto& issue : report.issues) issues.append(describe(issue));
                setResult(issues);
                return MS::kSuccess;
            }
            if(!report.binding)
                throw std::runtime_error(std::to_string(report.issues.size())+
                    " unbound vertices. First issue: "+describe(report.issues.at(0)).asUTF8());

            MObject result;
            if(node.isNull())
            {
                node = nodes.MDGModifier::createNode(W::id,&status);
                check(status,"Create wrap");
                result = nodes.createNode("mesh",path.transform(),&status);
                check(status,"Create wrap shape");
                check(nodes.renameNode(result,"pyrrhaWrapShape#"),"Name wrap shape");
                status = nodes.doIt();
                if(!status) nodes.undoIt();
                check(status,"Create wrap nodes");
                created = true;
            }
            try
            {
                if(created) wire(n,path,node,result);
                write(node,start,options,*report.binding);
                if(created)
                {
                    assignShaders(links,path,result);
                    check(links.newPlugValueBool(plug(path.node(),"intermediateObject"),true),
                          "Hide wrap source");
                }
                status = links.doIt();
                if(!status) links.undoIt();
                check(status,"Apply wrap binding");
            }
            catch(...)
            {
                if(created) nodes.undoIt();
                throw;
            }
            changed = true;
            setResult(MFnDependencyNode(node).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override
    {
        auto status = links.undoIt();
        return status && created ? nodes.undoIt() : status;
    }
    MStatus redoIt() override
    {
        if(created)
        {
            auto status = nodes.doIt();
            if(!status) return status;
        }
        auto status = links.doIt();
        if(!status)
        {
            links.undoIt();
            if(created) nodes.undoIt();
        }
        return status;
    }
};
}

void* bindWrapCommand() { return new BindWrap; }
void* wrapAnchorsCommand() { return new WrapAnchors; }

MSyntax bindWrapSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-ck","-checkOnly");
    syntax.addFlag("-rb","-rebind",MSyntax::kString);
    syntax.addFlag("-md","-maxDistanceMm",MSyntax::kDouble);
    syntax.addFlag("-am","-ambiguityMm",MSyntax::kDouble);
    syntax.addFlag("-sd","-side",MSyntax::kString);
    syntax.addFlag("-sr","-sourceRegion",MSyntax::kLong);
    syntax.addFlag("-tr","-targetRegion",MSyntax::kLong);
    syntax.addFlag("-mp","-materialPoint",MSyntax::kLong,MSyntax::kDouble,
                   MSyntax::kDouble,MSyntax::kDouble);
    for(auto flag : {"-sr","-tr","-mp"}) syntax.makeFlagMultiUse(flag);
    return syntax;
}
}

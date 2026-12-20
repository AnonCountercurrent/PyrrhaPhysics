#include "pose.h"
#include "constraints.h"
#include "incremental_export.h"
#include "mounted.h"
#include "nodes.h"
#include "sequence_mesh.h"
#include "sequence_watch.h"
#include "wrap_node.h"
#include <pyrrha/bake_job.h>

#include <maya/MArgList.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFloatVectorArray.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MPointArray.h>
#include <maya/MTime.h>

#include <algorithm>
#include <cmath>
#include <limits>

namespace pyrrha::maya
{
namespace
{
using W=WrapNode;

void require(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

}

Network standaloneMesh(MObject object)
{
    if(object.hasFn(MFn::kTransform))
    {
        MFnDagNode transform(object);
        MObject found;
        for(unsigned i=0;i<transform.childCount();++i)
        {
            auto child=transform.child(i);
            if(child.hasFn(MFn::kMesh) && !MFnDagNode(child).isIntermediateObject())
            {
                require(found.isNull(),"Select one receiver mesh shape under this transform.");
                found=child;
            }
        }
        object=found;
    }
    require(object.hasFn(MFn::kMesh),"Select one receiver triangle mesh.");
    MFnDagNode shape(object);
    require(!shape.isInstanced(true) && !shape.isIntermediateObject(),
            "Choose a non-instanced visible receiver shape.");
    requireIndependentTarget(object);
    require(destination(plug(object,"message"),Cache::id,Cache::resultShape).isNull(),
            "Choose an independent low mesh for the receiver.");
    Network n;
    n.input=object;
    n.parent=shape.parent(0);
    return n;
}

namespace
{
void triangles(const SequenceMesh& m)
{
    for(auto n : m.counts) require(n==3,"Triangulate the low receiver before capture.");
}

Positions cornerValues(const MFloatVectorArray& values, std::size_t corners, const MIntArray* ids)
{
    require((ids?ids->length():values.length())==corners,"Missing face corner axes.");
    Positions result(3*corners);
    for(unsigned i=0;i<corners;++i)
    {
        unsigned id=ids ? (*ids)[i] : i;
        require(id<values.length(),"Invalid face corner axis index.");
        const auto& value=values[id];
        result[3*i]=value.x;
        result[3*i+1]=value.y;
        result[3*i+2]=value.z;
    }
    return result;
}

// World-space axes must come from the same evaluated shape as its points.
// A DAG path gives the host access to its actual transform and hard normals.
void axes(const MObject& shape, const Indices& faces, const std::vector<double>& world,
          Positions& normals, const MString& uvSet, PoseSample* receiver)
{
    MDagPath path;
    check(MDagPath::getAPathTo(shape,path),"Read pose path");
    require(!path.isInstanced(),"Cannot sample instanced pose geometry.");
    MStatus status;
    MFnMesh mesh(path,&status);
    check(status,"Read pose shape");
    MPointArray points;
    check(mesh.getPoints(points,MSpace::kWorld),"Read world geometry for pose axes");
    require(3ull*points.length()==world.size(),"Pose shape point count changed.");
    for(unsigned i=0;i<points.length();++i)
        for(unsigned k=0;k<3;++k)
            require(std::abs(.01*points[i][k]-world[3*i+k])<=1.e-9,
                    "Maya returned pose axes from a different geometry context.");
    MIntArray counts,ids;
    MFloatVectorArray values;
    check(mesh.getNormals(values,MSpace::kWorld),"Read world normals");
    check(mesh.getNormalIds(counts,ids),"Read face corner normal IDs");
    require(3ull*counts.length()==faces.size(),"Invalid normal face count.");
    for(unsigned i=0;i<counts.length();++i) require(counts[i]==3,"Invalid corner normal count.");
    normals=cornerValues(values,faces.size(),&ids);
    if(receiver)
    {
        // Bulk tangents and binormals are already in face-vertex order.
        // They do not use the normal IDs, including along UV seams.
        check(mesh.getTangents(values,MSpace::kWorld,&uvSet),"Read world tangents");
        receiver->tangents=cornerValues(values,faces.size(),nullptr);
        check(mesh.getBinormals(values,MSpace::kWorld,&uvSet),"Read world bitangents");
        receiver->bitangents=cornerValues(values,faces.size(),nullptr);
    }
}

int integer(const MArgDatabase& args,const char* key,int fallback)
{
    if(!args.isFlagSet(key)) return fallback;
    int n=0;
    check(args.getFlagArgument(key,0,n),"Read bake parameter");
    return n;
}

void configure(BakeSpec& s,const MArgDatabase& args,const BakeLayout& m)
{
    const double ratio=double(m.sourceFaces.size())/std::max<std::size_t>(1,m.receiverFaces.size());
    int guess=static_cast<int>(std::ceil(std::sqrt(ratio)));
    s.denominator=integer(args,"-dn",guess);
    s.width=integer(args,"-wd",s.width);
    s.height=integer(args,"-ht",s.height);
    s.bits=integer(args,"-bt",s.bits);
    s.padding=integer(args,"-pd",s.padding);
    if(args.isFlagSet("-dv"))
        check(args.getFlagArgument("-dv",0,s.deviationMm),"Read deviation threshold");
    s.invertGreen=args.isFlagSet("-ig");
    auto count=args.numberOfFlagUses("-fr");
    require(count>0,"Choose one or more representative frames.");
    for(unsigned i=0;i<count;++i)
    {
        MArgList item;
        check(args.getFlagArgumentList("-fr",i,item),"Read pose frame");
        MStatus status;
        int frame=item.asInt(0,&status);
        check(status,"Expected an integer frame");
        s.frames.push_back(frame);
    }
}

class PoseSession
{
    Network high,low;
    MObject node,wrap,receiver;
    MString uvSet;
    BakeSpec spec;
    BakeLayout layout;
    Mounted mounted;
    std::unique_ptr<BakeCapture> writer;
    SequenceWatch watch;
    fs::path project;
    int completed=0;

    bool wrapped() const { return spec.kind==ReceiverKind::wrapOutput; }

    void identify(const MArgDatabase& args)
    {
        MString name;
        check(args.getFlagArgument("-nd",0,name),"Choose a pyrCloth or pyrWrap");
        node=named(name);
        auto type=MFnDependencyNode(node).typeId();
        if(type==W::id)
        {
            require(!args.isFlagSet("-tg"),"A wrap already identifies the low mesh.");
            wrap=node;
            low=weightMeshes(editableChannel(wrap));
            high=network(MFnDependencyNode(low.cloth).name());
            spec.kind=args.isFlagSet("-ri")?ReceiverKind::wrapInput:ReceiverKind::wrapOutput;
            spec.wrapId=identity(wrap);
            spec.bindingHash=MPlug(wrap,W::checksum).asString().asUTF8();
        }
        else
        {
            require(type==Cloth::id && !args.isFlagSet("-ri"),
                    "Use a display wrap or a cloth with its own independent receiver.");
            high=weightMeshes(editableChannel(node));
            MString target;
            check(args.getFlagArgument("-tg",0,target),"Choose a low mesh for this cloth");
            low=standaloneMesh(named(target));
        }
        receiver=wrapped()?low.result:low.input;
        spec.receiverId=identity(receiver);
        spec.cacheId=identity(high.cache);
        spec.sourceId=identity(high.result);
        if(args.isFlagSet("-uv"))
        {
            check(args.getFlagArgument("-uv",0,uvSet),"Read UV set name");
            require(uvSet.length()>0,"Choose an existing UV set.");
        }
    }

    void bind()
    {
        const auto& cache=mounted.result;
        require(cache.spec.physics.has_value(),"Choose a physical result for pose baking.");
        auto frame=cache.spec.start;
        MDGContext context(MTime(frame,MTime::uiUnit()));
        MDGContextGuard guard(context);
        mounted.verifyFrame(high,frame);
        if(!wrap.isNull())
            require(MPlug(wrap,W::bindFrame).asInt()==frame,
                    "Use a wrap bound at the physical start frame.");
        SequenceFrame a,b;
        a.frame=b.frame=frame;
        b.reference=true;
        auto src=sampleSequenceMesh(high,MObject::kNullObj,{},false,a,false);
        if(!uvSet.length() && wrapped())
        {
            auto data=plug(receiver,"outMesh").asMObject();
            uvSet=MFnMesh(data).currentUVSetName();
        }
        auto dst=sampleSequenceMesh(low,wrap,uvSet,false,b);
        triangles(src);
        triangles(dst);
        spec.uvSet=dst.uvSet;
        uvSet=utf8(spec.uvSet);
        layout.sourceBind=outputFrame(cache,frame);
        layout.receiverBind.reserve(b.xyz.size());
        for(double v : b.xyz) layout.receiverBind.push_back(static_cast<float>(v));
        layout.sourceFaces=std::move(src.corners);
        layout.receiverFaces=std::move(dst.corners);
        layout.uv=std::move(dst.uv);
        layout.uvIds=std::move(dst.uvIds);
    }

    void validate()
    {
        watch.verify();
        require(projectRoot()==project,"Project changed during capture.");
        auto source=weightMeshes(editableChannel(high.cloth));
        require(source.cloth==high.cloth && source.cache==high.cache &&
                source.parent==high.parent && source.input==high.input && source.result==high.result &&
                identity(source.cache)==spec.cacheId && identity(source.result)==spec.sourceId,
                "Source cloth changed during capture.");
        auto target=wrap.isNull()?standaloneMesh(low.input):weightMeshes(editableChannel(wrap));
        require(target.input==low.input && target.result==low.result && target.parent==low.parent &&
                identity(receiver)==spec.receiverId,"Receiver changed during capture.");
        if(!wrap.isNull())
            require(target.cloth==high.cloth && identity(wrap)==spec.wrapId &&
                    MPlug(wrap,W::checksum).asString().asUTF8()==spec.bindingHash,
                    "Wrap binding changed during capture.");
        mounted.verify(high);
    }

    PoseSample sample(int frame)
    {
        MDGContext context(MTime(frame,MTime::uiUnit()));
        MDGContextGuard guard(context);
        mounted.verifyFrame(high,frame);
        PoseSample p;
        p.frame=frame;
        if(wrapped())
        {
            auto state=MPlug(wrap,W::status).asString();
            if(state!="wrap" && state!="adjusted")
                throw std::runtime_error(std::string("Wrap unavailable: ")+state.asUTF8());
            auto contact=MPlug(wrap,W::contactState).asString();
            require((state=="adjusted" && contact=="adjusted") ||
                    (state=="wrap" && contact=="clear"),
                    "Inspect and resolve display contacts before capturing the wrap output.");
            p.review=MPlug(wrap,W::contactReport).asString().asUTF8();
        }
        SequenceFrame a,b;
        a.frame=b.frame=frame;
        b.reference=!wrapped();
        auto src=sampleSequenceMesh(high,MObject::kNullObj,{},false,a,false);
        auto dst=sampleSequenceMesh(low,wrap,uvSet,false,b);
        triangles(src);
        triangles(dst);
        require(src.corners==layout.sourceFaces && dst.corners==layout.receiverFaces &&
                layout.sourceBind.size()==a.xyz.size() && layout.receiverBind.size()==b.xyz.size(),
                "Pose topology changed.");
        require(dst.uvSet==spec.uvSet && dst.uv==layout.uv && dst.uvIds==layout.uvIds,
                "Receiver UV coordinates or assignments changed.");
        p.sourcePoints=std::move(a.xyz);
        p.receiverPoints=std::move(b.xyz);
        axes(high.result,layout.sourceFaces,p.sourcePoints,p.sourceNormals,{},nullptr);
        axes(receiver,layout.receiverFaces,p.receiverPoints,p.receiverNormals,uvSet,&p);
        return p;
    }

public:
    std::string token;
    bool left() const { return watch.left; }

    MString begin(const MArgDatabase& flags, bool preview, const MString& id)
    {
        project=projectRoot();
        identify(flags);
        // The standalone inspection verifies the entire cache. Maya only
        // reads the bound frame and each selected frame on the main thread.
        mounted.read(high,true);
        spec.id=token=preview?std::string(32,'0'):id.asUTF8();
        bind();
        configure(spec,flags,layout);
        auto info=bakeDescription(mounted.result,spec,layout);
        if(!preview)
        {
            watch.start([this]{writer.reset();});
            watchOutput(watch,high,low,wrap);
            writer=std::make_unique<BakeCapture>(project,mounted.result,spec,layout);
        }
        return utf8(info);
    }

    int step()
    {
        require(static_cast<std::size_t>(completed)<spec.frames.size(),"All pose frames sampled.");
        int t=spec.frames[completed];
        try
        {
            validate();
            auto p=sample(t);
            watch.verify();
            writer->append(p);
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error("Pose frame "+std::to_string(t)+": "+e.what());
        }
        return ++completed;
    }

    MString finish()
    {
        validate();
        return utf8(writer->finish().generic_u8string());
    }
};
using Command=IncrementalExport<PoseSession>;
}

void readReceiverAxes(const MObject& shape, const BakeInput& input, PoseSample& pose)
{
    axes(shape,input.mesh().receiverFaces,pose.receiverPoints,pose.receiverNormals,
         utf8(input.spec().uvSet),&pose);
}

void* poseCommand() { return new Command; }
void closePose() { Command::close(); }

MSyntax poseSyntax()
{
    auto syntax=Command::baseSyntax();
    syntax.addFlag("-nd","-node",MSyntax::kString);
    syntax.addFlag("-tg","-target",MSyntax::kString);
    syntax.addFlag("-ri","-receiveInput");
    syntax.addFlag("-uv","-uvSet",MSyntax::kString);
    syntax.addFlag("-fr","-frame",MSyntax::kLong);
    syntax.makeFlagMultiUse("-fr");
    syntax.addFlag("-dn","-denominator",MSyntax::kLong);
    syntax.addFlag("-wd","-width",MSyntax::kLong);
    syntax.addFlag("-ht","-height",MSyntax::kLong);
    syntax.addFlag("-bt","-bits",MSyntax::kLong);
    syntax.addFlag("-pd","-padding",MSyntax::kLong);
    syntax.addFlag("-ig","-invertGreen");
    syntax.addFlag("-dv","-deviationMm",MSyntax::kDouble);
    return syntax;
}
}

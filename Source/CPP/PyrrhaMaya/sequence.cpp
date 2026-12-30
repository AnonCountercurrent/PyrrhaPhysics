#include "sequence_mesh.h"
#include "held_output.h"
#include "mounted.h"
#include "incremental_export.h"
#include "sequence_watch.h"
#include "constraints.h"
#include "nodes.h"
#include "wrap_node.h"

#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MTime.h>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;

void require(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

class Session
{
    Network target;
    HeldOutput pose;
    MObject node, wrap;
    MString uvSet;
    SequenceSpec spec;
    Mounted mounted;
    std::unique_ptr<SequenceWriter> writer;
    SequenceWatch watch;
    fs::path project;
    int completed = 0;

    void ensureCurrent()
    {
        watch.verify();
        require(projectRoot()==project,"Project changed during sequence export.");
        auto current = weightMeshes(editableChannel(node));
        require(current.cloth==target.cloth && current.cache==target.cache &&
                current.input==target.input && current.parent==target.parent &&
                current.result==target.result && identity(current.input)==spec.inputId &&
                identity(current.parent)==spec.parentId && identity(current.result)==spec.resultId &&
                identity(current.cache)==spec.cacheId,"Sequence target changed.");
        if(!wrap.isNull())
            require(identity(wrap)==spec.wrapId &&
                    MPlug(wrap,W::checksum).asString().asUTF8()==spec.bindingHash,
                    "Wrap binding changed during export.");
        mounted.verify(target);
    }

    SequenceMesh evaluate(SequenceFrame& sample)
    {
        MDGContext context(MTime(sample.frame,MTime::uiUnit()));
        MDGContextGuard guard(context);
        if(sample.reference) sample.status = "input";
        else
        {
            mounted.verifyFrame(target,sample.frame);
            if(!wrap.isNull())
            {
                sample.status = MPlug(wrap,W::status).asString().asUTF8();
                if(sample.status!="wrap" && sample.status!="adjusted")
                    throw std::runtime_error("Wrap unavailable: "+sample.status);
                sample.review = MPlug(wrap,W::contactReport).asString().asUTF8();
            }
            else sample.status = "cache";
        }
        auto layout = sampleSequenceMesh(target,wrap,uvSet,spec.objectSpace,sample);
        if(sample.reference || pose.result.isNull()) return layout;
        // Always validate the unmodified upstream surface first.
        pose.verify(sample.frame);
        auto surface = target;
        surface.result = pose.result;
        auto held = sampleSequenceMesh(surface,wrap,uvSet,spec.objectSpace,sample,true,pose.driver());
        require(held.vertices==layout.vertices && held.counts==layout.counts && held.corners==layout.corners &&
                held.uvSet==layout.uvSet && held.uvIds==layout.uvIds && held.uv==layout.uv,
                "Display preview topology or UV data differs from the upstream result.");
        return held;
    }

public:
    std::string token;
    bool left() const { return watch.left; }

    MString begin(const MArgDatabase& flags, bool preview, const MString& id)
    {
        project = projectRoot();
        MString name;
        check(flags.getFlagArgument("-nd",0,name),"Supply the exact pyrCloth or pyrWrap");
        node = pose.source(named(name));
        const auto type = MFnDependencyNode(node).typeId();
        require(type==Cloth::id || type==W::id,"Choose the cloth or one of its display wraps.");
        if(type==W::id) wrap = node;
        target = weightMeshes(editableChannel(node));
        mounted.read(target,preview);
        const auto& src = mounted.result.spec;
        spec.id = token = preview ? std::string(32,'0') : id.asUTF8();
        spec.start = src.start;
        spec.end = src.end;
        spec.bindFrame = src.start;
        spec.cacheId = identity(target.cache);
        spec.inputId = identity(target.input);
        spec.resultId = identity(target.result);
        spec.parentId = identity(target.parent);
        if(!wrap.isNull())
        {
            spec.wrapId = identity(wrap);
            spec.bindingHash = MPlug(wrap,W::checksum).asString().asUTF8();
            spec.bindFrame = MPlug(wrap,W::bindFrame).asInt();
        }
        if(flags.isFlagSet("-sf")) check(flags.getFlagArgument("-sf",0,spec.start),"Read start frame");
        if(flags.isFlagSet("-ef")) check(flags.getFlagArgument("-ef",0,spec.end),"Read end frame");
        require(spec.start>=src.start && spec.end<=src.end && spec.start<=spec.end,
                "Choose an ordered frame range within the mounted cache.");
        spec.shapeHold = pose.open(target,wrap,spec.start,spec.end);
        MString space("world");
        if(flags.isFlagSet("-sp")) check(flags.getFlagArgument("-sp",0,space),"Read position space");
        require(space=="world" || space=="object","Choose world or object space.");
        spec.objectSpace = space=="object";
        spec.includeBindPose = flags.isFlagSet("-bp");
        spec.allowUnchecked = flags.isFlagSet("-au");
        if(flags.isFlagSet("-uv"))
        {
            check(flags.getFlagArgument("-uv",0,uvSet),"Read UV set name");
            require(uvSet.length()>0,"Provide a UV set name or omit the flag.");
        }
        SequenceFrame sample;
        sample.frame = spec.start;
        auto mesh = evaluate(sample);
        // Select once on the result. The intermediate input can have a
        // different active set even when it contains the exact same UVs.
        if(!uvSet.length() && !mesh.uvSet.empty()) uvSet = utf8(mesh.uvSet);
        const auto metadata = sequenceDescription(mounted.result,spec,mesh);
        if(!preview)
        {
            watch.start([this]{ writer.reset(); });
            auto driver = network(MFnDependencyNode(target.cloth).name());
            watchOutput(watch,driver,target,wrap);
            pose.watch(watch);
            writer = std::make_unique<SequenceWriter>(project,mounted.result,spec,mesh);
        }
        return utf8(metadata);
    }

    int step()
    {
        const auto index = completed-static_cast<int>(spec.includeBindPose);
        require(index<=spec.end-spec.start,"All sequence frames sampled.");
        SequenceFrame sample;
        sample.reference = index<0;
        sample.frame = sample.reference ? spec.bindFrame : spec.start+index;
        try
        {
            ensureCurrent();
            auto layout = evaluate(sample);
            watch.verify();
            writer->append(layout,sample);
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error(std::string(sample.reference?"Bind input ":"Frame ")+
                                     std::to_string(sample.frame)+": "+e.what());
        }
        return ++completed;
    }

    MString finish()
    {
        ensureCurrent();
        return utf8(writer->finish().generic_u8string());
    }
};

using ExportSequence = IncrementalExport<Session>;
}

void* sequenceCommand() { return new ExportSequence; }
void closeSequence() { ExportSequence::close(); }

MSyntax sequenceSyntax()
{
    auto syntax = ExportSequence::baseSyntax();
    syntax.addFlag("-nd","-node",MSyntax::kString);
    syntax.addFlag("-sf","-startFrame",MSyntax::kLong);
    syntax.addFlag("-ef","-endFrame",MSyntax::kLong);
    syntax.addFlag("-sp","-space",MSyntax::kString);
    syntax.addFlag("-uv","-uvSet",MSyntax::kString);
    syntax.addFlag("-bp","-includeBindPose");
    syntax.addFlag("-au","-allowUnchecked");
    return syntax;
}
}

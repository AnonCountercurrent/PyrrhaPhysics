#include "constraints.h"
#include "mesh_utils.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"
#include "sequence_mesh.h"

#include <pyrrha/digest.h>
#include <nlohmann/json.hpp>
#include <maya/MAnimControl.h>
#include <maya/MArgList.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MPxCommand.h>
#include <maya/MStringArray.h>

#include <algorithm>
#include <cmath>

namespace pyrrha::maya
{
namespace
{
using Json=nlohmann::json;

void require(bool ok, const char* message)
{
    if(!ok) throw std::invalid_argument(message);
}

template<class Values>
void append(Digest& d, const Values& data)
{
    const auto n=data.size();
    d.update(&n,sizeof(n));
    if(n) d.update(data.data(),n*sizeof(data[0]));
}

struct StartMesh
{
    Positions xyz;
    SequenceMesh mesh;
    Indices triangles, uv, polygons;
    double thickness;
    bool selfContact;
    std::string topology, stamp;

    void verify(const MObject& data) const
    {
        Indices unused;
        auto other=previewLayout(data,unused,false);
        require(other.vertices==mesh.vertices && other.counts==mesh.counts && other.corners==mesh.corners,
                "Displayed polygons differ from the original start mesh");
    }

    StartMesh(const Network& n, const Spec& spec)
    {
        const auto now=MAnimControl::currentTime();
        const MTime first(spec.start,MTime::uiUnit());
        if(now!=first)
        {
            MDGContextGuard refresh{MDGContext(spec.end>spec.start ?
                                    MTime(spec.start+1,MTime::uiUnit()) : now)};
            inputMesh(n);
            MPlug(n.cloth,Cloth::matrix).asMObject();
        }
        Indices offsets;
        thickness=MPlug(n.cloth,Cloth::thickness).asDouble()*.001;
        selfContact=MPlug(n.cloth,Cloth::selfContact).asBool();
        require(thickness>0 && std::isfinite(thickness),"Invalid cloth thickness");
        {
            MDGContextGuard guard{now==first ? MDGContext::fsNormal : MDGContext(first)};
            auto data=inputMesh(n);
            mesh=previewLayout(data,offsets,true);
            require(mesh.vertices<=500000 && offsets.size()<=3000000,"Mesh too large for preview");
            xyz=worldPoints(data,worldMatrix(MPlug(n.cloth,Cloth::matrix)));
        }
        verify(inputMesh(n));
        verify(plug(n.result,"outMesh").asMObject());
        for(auto i:offsets) triangles.push_back(mesh.corners.at(i));
        for(std::size_t i=0;i<mesh.counts.size();++i)
        {
            require(mesh.counts[i]>=3,"Invalid preview polygon");
            for(unsigned j=2;j<mesh.counts[i];++j) polygons.push_back(static_cast<unsigned>(i));
        }
        require(polygons.size()*3==triangles.size(),"Changed polygon mapping");
        if(!mesh.uv.empty() && std::find(mesh.uvIds.begin(),mesh.uvIds.end(),UINT32_MAX)==mesh.uvIds.end())
            for(auto i:offsets) uv.push_back(mesh.uvIds.at(i));
        topology=topologyHash(mesh.vertices,triangles);
        Digest digest;
        append(digest,spec.clothId);
        append(digest,identity(n.input));
        append(digest,identity(n.result));
        append(digest,identity(n.cache));
        append(digest,topology);
        append(digest,mesh.counts);
        append(digest,mesh.corners);
        append(digest,mesh.uvSet);
        append(digest,mesh.uv);
        append(digest,mesh.uvIds);
        append(digest,xyz);
        digest.update(&spec.start,sizeof(spec.start));
        digest.update(&thickness,sizeof(thickness));
        digest.update(&selfContact,sizeof(selfContact));
        stamp=digest.finish();
    }
};

// The bulk string goes directly to the review process. Only the small
// metadata record is needed again to validate a late result or a pick.
class PreviewMesh final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            require(args.length()==2 || args.length()==3,"Expected a cloth and preview mode");
            const std::string mode=args.asString(1).asUTF8();
            require((args.length()==2 && (mode=="snapshot" || mode=="describe")) ||
                    (args.length()==3 && mode=="grab"),"Unknown mesh preview mode");
            const auto n=network(args.asString(0));
            const auto s=settings(n);
            const StartMesh start(n,s);
            const auto& mesh=start.mesh;
            const auto uvCount=start.uv.empty() ? 0 : mesh.uv.size()/2;
            bool seams=false;
            if(uvCount)
            {
                Indices seen(mesh.vertices,UINT32_MAX);
                for(std::size_t i=0;i<mesh.corners.size();++i)
                {
                    auto& id=seen.at(mesh.corners[i]);
                    if(id!=UINT32_MAX && id!=mesh.uvIds[i]) { seams=true; break; }
                    id=mesh.uvIds[i];
                }
            }
            Json info={{"clothId",s.clothId},{"start",s.start},{"stamp",start.stamp},
                       {"source",MFnDagNode(n.input).fullPathName().asUTF8()},
                       {"result",MFnDagNode(n.result).fullPathName().asUTF8()},
                       {"vertices",mesh.vertices},{"polygons",mesh.counts.size()},
                       {"triangles",start.polygons.size()},{"topologyHash",start.topology},
                       {"thicknessMm",start.thickness*1000},{"selfContact",start.selfContact},
                       {"uvSet",mesh.uvSet},{"uvCount",uvCount},{"uvSeams",seams}};
            if(mode=="grab")
            {
                auto channel=weightChannel(named(args.asString(2)));
                require(channel.cloth==n.cloth && !channel.followsInput() &&
                        MPlug(channel.node,Constraint::kind).asShort()==Constraint::Grab,
                        "Choose a Grab belonging to this garment");
                const auto values=readWeights(channel,start.topology,mesh.vertices);
                Indices picked;
                for(unsigned i=0;i<values.length();++i) if(values[i]>0) picked.push_back(i);
                info["seeds"]=picked;
            }
            if(mode!="snapshot")
            {
                setResult(utf8(info.dump()));
                return MS::kSuccess;
            }
            if(start.polygons.size()!=mesh.counts.size()) info["polygonMap"]=start.polygons;
            Json data={{"stamp",start.stamp},{"positions",start.xyz},{"triangles",start.triangles},
                       {"thickness",start.thickness},{"selfContact",start.selfContact},
                       {"uvCount",uvCount},{"uvCorners",start.uv}};
            MStringArray output;
            output.append(utf8(info.dump()));
            output.append(utf8(data.dump()));
            setResult(output);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}
void* previewMeshCommand() { return new PreviewMesh; }
}

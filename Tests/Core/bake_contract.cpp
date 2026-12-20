#include <pyrrha/bake_job.h>
#include "files.h"
#include "pose_fixture.h"

#include <nlohmann/json.hpp>
#include <algorithm>
#include <iostream>

using namespace pyrrha;
using Json=nlohmann::json;

namespace
{
void require(bool good, const char* message)
{
    if(!good) throw std::runtime_error(message);
}

template<class F> void reject(F action)
{
    try { action(); }
    catch(const std::exception&) { return; }
    throw std::runtime_error("Invalid bake capture succeeded");
}

Json read(const fs::path& file)
{
    std::ifstream stream(file,std::ios::binary);
    return Json::parse(stream);
}

void roundTrip(const fs::path& project, const std::string& id, unsigned size, bool bodies=false, int substeps=4, int pulse=0)
{
    BakeLayout m;
    m.sourceBind=m.receiverBind={0,0,0, 1,0,0, 0,1,0, 1,1,0};
    m.sourceFaces=m.receiverFaces=m.uvIds={0,1,2, 2,1,3};
    m.uv={0,0, 1,0, 0,1, 1,1};
    Spec spec;
    spec.jobId=bodies ? "targets" : "contract";
    if(substeps!=4 || pulse) spec.jobId+="_"+std::to_string(substeps)+"_"+std::to_string(pulse);
    spec.clothId="panel";
    spec.backend="uipc.cuda";
    spec.vertices=4;
    spec.start=-1;
    spec.end=1;
    spec.physics.emplace().restFrame=spec.start;
    spec.physics->fixed={0};
    spec.physics->substeps=substeps;
    auto sheet=[&](float z) {
        Positions points=m.sourceBind;
        for(std::size_t i=2;i<points.size();i+=3) points[i]=z;
        return points;
    };
    std::vector<Indices> topology;
    if(bodies)
    {
        topology.assign(2,m.sourceFaces);
        auto hash=topologyHash(4,m.sourceFaces);
        spec.physics->colliders={{"floor",4,2,hash},{"roof",4,2,hash}};
    }
    auto dir=project/"cache/pyrrha"/spec.jobId;
    fs::create_directories(dir.parent_path());
    if(!fs::exists(dir))
    {
        // Construct a synthetic file-format fixture, never a simulation benchmark.
        Capture input(dir,spec,m.sourceFaces,topology);
        for(std::uint64_t s=0;s<spec.motionSamples();++s)
        {
            // A transient approach or crossing invisible at whole frames.
            auto x=sheet(s==1 && pulse ? (pulse==1?-.0005f:.005f) : -.01f);
            auto y=sheet(.01f-.0005f*static_cast<float>(s));
            x.insert(x.end(),y.begin(),y.end());
            input.appendMotion(x);
        }
        for(int t=-1;t<=1;++t) input.append(m.sourceBind);
        auto job=input.finish();
        Output out(job);
        for(int t=-1;t<=1;++t)
        {
            Positions pts=m.sourceBind;
            pts[11]=float(t+1)*0.01f;
            std::vector<ContactFrame> contact;
            if(bodies)
            {
                auto a=sheet(-.01f),b=sheet(.01f-.0005f*float((t+1)*spec.physics->substeps));
                contact={{a,a},{b,b}};
            }
            out.append(pts,contact);
        }
        out.finish("synthetic-contract");
    }
    auto cache=loadResult(dir/"result.json");
    BakeSpec b;
    b.id=id;
    b.frames={-1,0,1};
    b.cacheId="mount";
    b.sourceId="source";
    b.receiverId="receiver";
    b.uvSet="texture";
    b.width=b.height=size;
    PoseSample p;
    p.frame=-1;
    for(int k=0;k<6;++k)
    {
        p.sourceNormals.insert(p.sourceNormals.end(),{0,0,1});
        p.receiverNormals.insert(p.receiverNormals.end(),{0,0,1});
        p.tangents.insert(p.tangents.end(),{1,0,0});
        p.bitangents.insert(p.bitangents.end(),{0,1,0});
    }
    p.sourcePoints.assign(m.sourceBind.begin(),m.sourceBind.end());
    p.receiverPoints=p.sourcePoints;
    auto invalid=[&](const BakeSpec& cfg,const BakeLayout& mesh,const PoseSample& pose) {
        reject([&] { BakeCapture c(project,cache,cfg,mesh); c.append(pose); });
    };
    for(const std::vector<int>& frames : std::vector<std::vector<int>>{{},{-2,0},{0,2},{0,0},{1,0}})
    {
        auto bad=b;
        bad.frames=frames;
        invalid(bad,m,p);
    }
    auto diag=cache;
    diag.spec.backend="diagnostic.offset";
    reject([&] { BakeCapture c(project,diag,b,m); });
    auto bad=b;
    bad.id="../bad";
    invalid(bad,m,p);
    bad=b;
    bad.kind=ReceiverKind::wrapOutput;
    bad.bindingHash=std::string(64,'0');
    bad.wrapId="wrap";
    invalid(bad,m,p);
    auto moved=p;
    moved.review=R"({"state":"unresolved"})";
    invalid(bad,m,moved);
    moved.review=R"({"state":"clear","gapMm":1,"limitMm":2,"maxMm":0,"bodies":[{"id":"one","display":{"lowerMm":0.99}}]})";
    invalid(bad,m,moved);
    invalid(b,m,moved);
    auto geo=m;
    geo.sourceBind[1]+=.01f;
    invalid(b,geo,p);
    geo=m;
    std::swap(geo.sourceFaces[0],geo.sourceFaces[1]);
    invalid(b,geo,p);
    geo=m;
    geo.uvIds.back()=4;
    invalid(b,geo,p);
    moved=p;
    moved.receiverNormals.pop_back();
    invalid(b,m,moved);
    moved=p;
    moved.bitangents[1]=std::numeric_limits<float>::quiet_NaN();
    invalid(b,m,moved);
    moved=p;
    moved.sourcePoints[1]=.1;
    invalid(b,m,moved);
    moved=p;
    moved.frame=0;
    invalid(b,m,moved);
    reject([&] { BakeCapture c(project,cache,b,m); c.append(p); c.finish(); });
    auto base=project/"data/pyrrha/bakes";
    require(!fs::exists(base/(".partial-"+id)) && !fs::exists(base/id),"Partial snapshot survived");
    BakeCapture c(project,cache,b,m);
    reject([&] { BakeCapture other(project,cache,b,m); });
    for(auto t : b.frames)
    {
        p.frame=t;
        p.sourcePoints[11]=(t+1)*.01;
        c.append(p);
    }
    reject([&] { c.append(p); });
    auto path=c.finish();
    reject([&] { c.finish(); });
    reject([&] { BakeCapture other(project,cache,b,m); });
    BakeInput in(path);
    reject([&] { in.sample(3); });
    require(in.sample(2).sourcePoints==p.sourcePoints && in.sample(0).frame==-1 &&
            in.mesh().uv==m.uv && in.spec().frames==b.frames,"Round trip failed");
    reject([&] { BakeInput stopped(path,[]{ throw std::runtime_error("stop"); }); });
    std::cout<<in.hash()<<'\n';
}

void real(const fs::path& project, const std::string& id, const fs::path& map,
          const fs::path& uvs, const fs::path& audit, const std::string& name)
{
    require(name=="skin" || name=="low","Unknown receiver");
    auto meta=read(audit/"reference.json");
    auto sequences=project/"data/pyrrha/sequences";
    auto high=read(sequences/meta.at("high").get<std::string>()/"sequence.json");
    auto low=read(sequences/meta.at("low").get<std::string>()/"sequence.json");
    require(high.at("source")==low.at("source") && high.at("source").at("jobId")==meta.at("job"),
            "Mismatched sequence sources");
    auto cache=loadResult(project/"cache/pyrrha"/meta.at("job").get<std::string>()/"result.json");
    BakeSpec s;
    s.id=id;
    s.cacheId=high.at("source").at("cacheId");
    s.sourceId=high.at("target").at("resultId");
    auto& target=low.at("target");
    s.receiverId=target.at(name=="low"?"resultId":"inputId");
    s.kind=name=="low"?ReceiverKind::wrapOutput:ReceiverKind::wrapInput;
    s.wrapId=target.at("wrapId");
    s.bindingHash=target.at("bindingHash");
    s.uvSet=low.at("mesh").at("uvSet");
    s.frames=meta.at("frames").get<std::vector<int>>();
    std::ifstream data(map,std::ios::binary),uv(uvs,std::ios::binary);
    s.denominator=fixture::read<int>(data);
    fixture::Mesh a(data),b(data);
    auto count=fixture::read<std::uint32_t>(uv);
    BakeLayout m{a.points,b.points,a.faces,b.faces};
    m.uv=fixture::readVector<float>(uv,2ull*count);
    m.uvIds=fixture::readVector<std::uint32_t>(uv,b.faces.size());
    BakeCapture capture(project,cache,s,m);
    for(auto t : s.frames)
    {
        auto folder=audit/std::to_string(t);
        fixture::Pose h(folder,"high",a),l(folder,name,b);
        PoseSample p{t,{},h.xyz,l.xyz,h.normals,l.normals,l.tangent,l.across};
        if(name=="low")
        {
            auto& entry=low.at("samples").at(1+t-cache.spec.start);
            require(entry.at("frame")==t,"Wrong sequence frame");
            p.review=entry.at("contact").dump();
        }
        capture.append(p);
    }
    BakeInput in(capture.finish());
    for(std::size_t i=0; i<s.frames.size(); ++i) in.sample(i);
    std::cout<<in.hash()<<'\n';
}

void replay(const fs::path& path, int frame, const fs::path& dest)
{
    BakeInput data(path);
    const auto& m=data.mesh();
    const auto& s=data.spec();
    MaterialRaster grid(MaterialMap(m.source(),m.receiver(),{s.denominator}),m.layout(),s.width,s.height);
    grid.setPadding(s.padding);
    auto p=data.sample(std::find(s.frames.begin(),s.frames.end(),frame)-s.frames.begin());
    bake::PoseFormat fmt{s.width,s.height,p.frame,s.bits,s.invertGreen,s.deviationMm};
    std::cout<<bake::publishPose(dest,fmt,[&](const BakeRows& sink) {
        return bakePose(grid,p.source(m),p.receiver(m),{s.deviationMm,s.invertGreen},sink);
    })<<'\n';
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        require(argc>=3,"Missing bake contract options");
        auto mode=fs::path(argv[1]).u8string();
        if(mode=="singleStep" && argc==4)
            roundTrip(argv[2],fs::path(argv[3]).u8string(),32,true,1);
        else if((mode=="approach" || mode=="cross") && argc==4)
            roundTrip(argv[2],fs::path(argv[3]).u8string(),32,true,4,mode=="cross"?2:1);
        else if(mode=="targets" && argc==4)
            roundTrip(argv[2],fs::path(argv[3]).u8string(),32,true);
        else if(mode=="create" && argc==5)
            roundTrip(argv[2],fs::path(argv[3]).u8string(),static_cast<unsigned>(std::stoul(argv[4])));
        else if(mode=="real" && argc==8)
            real(argv[2],fs::path(argv[3]).u8string(),argv[4],argv[5],argv[6],fs::path(argv[7]).u8string());
        else if(mode=="replay" && argc==5) replay(argv[2],std::stoi(argv[3]),argv[4]);
        else if(mode=="check" && (argc==3 || argc==4))
        {
            BakeInput in(argv[2]);
            if(argc==4) in.sample(std::stoull(argv[3]));
            else for(std::size_t i=0;i<in.spec().frames.size();++i) in.sample(i);
            std::cout<<in.hash()<<'\n';
        }
        else throw std::invalid_argument("Wrong options");
        return 0;
    }
    catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}

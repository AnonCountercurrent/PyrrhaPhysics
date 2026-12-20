#include <pyrrha/bake_job.h>
#include <pyrrha/version.h>

#include "digest.h"
#include <nlohmann/json.hpp>
#include <windows.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <system_error>

namespace pyrrha
{
namespace
{
using Json = nlohmann::json;
using Size = std::uint64_t;
constexpr Size manifestLimit=64ull<<20;
static_assert(sizeof(int)==4 && sizeof(float)==4 && sizeof(double)==8);

void require(bool good, const char* reason)
{
    if(!good) throw std::invalid_argument(reason);
}

bool hex(const std::string& value, std::size_t size)
{
    return value.size()==size && value.find_first_not_of("0123456789abcdef")==std::string::npos;
}

bool key(const std::string& s)
{
    return !s.empty() && s.size()<=128 &&
        s.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")==std::string::npos;
}

const char* kind(ReceiverKind value)
{
    switch(value)
    {
    case ReceiverKind::mesh: return "mesh";
    case ReceiverKind::wrapInput: return "wrapInput";
    case ReceiverKind::wrapOutput: return "wrapOutput";
    default: throw std::invalid_argument("Unknown bake receiver kind");
    }
}

void settings(const Result& result, const BakeSpec& s)
{
    const auto& cache=result.spec;
    require(cache.backend=="uipc.cuda" && cache.physics && cache.physics->restFrame==cache.start,
            "Use a published physical cache with a rest frame");
    require(key(cache.jobId) && key(cache.clothId) && hex(result.inputHash,64) &&
            hex(result.outputHash,64) && hex(result.topologyHash,64),"Invalid bake cache identity");
    require(hex(s.id,32) && key(s.cacheId) && key(s.sourceId) && key(s.receiverId) &&
            s.sourceId!=s.receiverId,"Missing or conflicting bake identities");
    require(!s.uvSet.empty() && s.uvSet.size()<=4096 && s.uvSet.find('\0')==std::string::npos,
            "Choose a receiver UV set");
    require(s.kind==ReceiverKind::mesh ? s.wrapId.empty() && s.bindingHash.empty() :
            key(s.wrapId) && hex(s.bindingHash,64),"Invalid wrap identity");
    require(s.width>=1 && s.width<=8192 && s.height>=1 && s.height<=8192 &&
            (s.bits==8 || s.bits==16) && s.padding<=64,"Unsupported pose texture format");
    require(s.denominator>=1 && s.denominator<=65535,"Invalid subdivision denominator");
    require(s.deviationMm>0 && std::isfinite(s.deviationMm),"Invalid deviation threshold");
    require(!s.frames.empty() && s.frames.size()<=cache.frames(),"Choose pose frames inside the cache");
    for(std::size_t i=0; i<s.frames.size(); ++i)
    {
        require(s.frames[i]>=cache.start && s.frames[i]<=cache.end,"Selected pose outside cache");
        require(!i || s.frames[i]>s.frames[i-1],"Expected unique increasing pose frames");
    }
}

template<class T> void comparePositions(const std::vector<T>& points, const Result& cache, int frame)
{
    const auto expected=outputFrame(cache,frame);
    require(expected.size()==points.size(),"Wrong source point count");
    for(std::size_t i=0; i<points.size(); ++i)
        if(!(std::abs(double(expected[i])-points[i])<=1.e-6))
            throw std::invalid_argument("Source differs from cache at frame " + std::to_string(frame)
                                      + ", vertex " + std::to_string(i/3));
}

struct Counts
{
    Size a,b,f,g,u;
    Size layout() const { return 12*(a+b+f+2*g)+8*u; }
    Size sample() const { return 4+24*(a+b)+36*(f+3*g); }
};

Counts count(const BakeLayout& m)
{
    return {m.sourceBind.size()/3,m.receiverBind.size()/3,m.sourceFaces.size()/3,
            m.receiverFaces.size()/3,m.uv.size()/2};
}

Json description(const Result& result, const BakeSpec& s, const BakeLayout& m)
{
    settings(result,s);
    const auto& cache=result.spec;
    const auto q=count(m);
    require(q.a==cache.vertices,"Bake mesh does not match source vertices");
    validateSurface(m.sourceBind,m.sourceFaces);
    validateSurface(m.receiverBind,m.receiverFaces);
    require(topologyHash(cache.vertices,m.sourceFaces)==result.topologyHash,
            "Bake mesh does not match source topology");
    comparePositions(m.sourceBind,result,cache.start);
    require(m.uvIds.size()==m.receiverFaces.size() && m.uv.size()%2==0 && q.u>0 &&
            q.u<=90000000,"Incomplete receiver UV layout");
    for(auto id : m.uvIds) require(id<q.u,"Missing receiver UV assignment");
    for(float x : m.uv) require(std::isfinite(x),"Non-finite UV coordinate");
    return {{"format","pyrrha.bakeInput"},{"version",1},{"toolVersion",version()},{"id",s.id},
            {"space","world"},{"units","m"},{"byteOrder","little"},{"fps",cache.fps},
            {"source",{{"cacheId",s.cacheId},{"clothId",cache.clothId},{"shapeId",s.sourceId},
                       {"backend",cache.backend},{"jobId",cache.jobId},{"inputHash",result.inputHash},
                       {"outputHash",result.outputHash},{"topologyHash",result.topologyHash},
                       {"start",cache.start},{"end",cache.end},{"vertices",q.a},{"triangles",q.f}}},
            {"receiver",{{"kind",kind(s.kind)},{"shapeId",s.receiverId},{"wrapId",s.wrapId},
                         {"bindingHash",s.bindingHash},{"uvSet",s.uvSet},{"vertices",q.b},
                         {"triangles",q.g},{"uvCount",q.u},
                         {"topologyHash",topologyHash(static_cast<unsigned>(q.b),m.receiverFaces)}}},
            {"texture",{{"width",s.width},{"height",s.height},{"bits",s.bits},{"padding",s.padding},
                        {"invertGreen",s.invertGreen},{"deviationMm",s.deviationMm}}},
            {"denominator",s.denominator},{"frames",s.frames},
            {"layoutBytes",q.layout()},{"sampleBytes",q.sample()}};
}

Json validateSample(const Result& cache, ReceiverKind mode, const Counts& q, const PoseSample& p)
{
    require(p.sourcePoints.size()==q.a*3 && p.receiverPoints.size()==q.b*3 &&
            p.sourceNormals.size()==q.f*9 && p.receiverNormals.size()==q.g*9 &&
            p.tangents.size()==q.g*9 && p.bitangents.size()==q.g*9,"Wrong pose attribute lengths");
    comparePositions(p.sourcePoints,cache,p.frame);
    for(auto v : p.receiverPoints) require(std::isfinite(v),"Non-finite receiver sample");
    for(auto values : {&p.sourceNormals,&p.receiverNormals,&p.tangents,&p.bitangents})
        for(float x : *values) require(std::isfinite(x),"Non-finite pose axis");
    if(mode!=ReceiverKind::wrapOutput)
    {
        require(p.review.empty(),"Unexpected contact report");
        return nullptr;
    }
    require(!p.review.empty() && p.review.size()<=1048576,"Inspect wrap contacts before baking");
    auto report=Json::parse(p.review);
    const auto& state=report.at("state");
    require(state=="clear" || state=="adjusted","Unverified wrap output. Inspect contacts before baking.");
    double gap=report.at("gapMm"), limit=report.at("limitMm"), moved=report.at("maxMm");
    require(gap>=0 && limit>=0 && moved>=0 && moved<=limit &&
            (state=="adjusted" || moved==0),"Invalid wrap review limits");
    const auto& surfaces=report.at("bodies");
    require(surfaces.is_array() && !surfaces.empty(),"Missing inspected surfaces");
    for(const auto& surface : surfaces)
        require(key(surface.at("id").get<std::string>()) &&
                surface.at("display").at("lowerMm").get<double>()>=gap,
                "Unresolved display contact in pose");
    return report;
}

void inside(const fs::path& project, const fs::path& path)
{
    auto rel=fs::weakly_canonical(path).lexically_relative(project);
    require(!rel.empty() && *rel.begin()!="..","Bake path must stay inside the project");
}

struct Send
{
    std::ofstream& stream;
    Digest digest;
    void bytes(const void* data, std::size_t size)
    {
        digest.update(data,size);
        stream.write(static_cast<const char*>(data),size);
    }
    template<class T> void array(const std::vector<T>& v, Size) { bytes(v.data(),v.size()*sizeof(T)); }
};

struct Receive
{
    std::ifstream& stream;
    Digest digest;
    void bytes(void* data, std::size_t size)
    {
        require(bool(stream.read(static_cast<char*>(data),size)),"Truncated bake data");
        digest.update(data,size);
    }
    template<class T> void array(std::vector<T>& v, Size n)
    {
        v.resize(n);
        bytes(v.data(),n*sizeof(T));
    }
};

template<class Io, class Mesh>
std::string transferLayout(Io& io, Mesh& m, const Counts& q)
{
    io.array(m.sourceBind,3*q.a);
    io.array(m.sourceFaces,3*q.f);
    io.array(m.receiverBind,3*q.b);
    io.array(m.receiverFaces,3*q.g);
    io.array(m.uvIds,3*q.g);
    io.array(m.uv,2*q.u);
    return io.digest.finish();
}

template<class Io, class Pose>
std::string transferSample(Io& io, Pose& p, const Counts& q)
{
    io.bytes(&p.frame,sizeof(int));
    io.array(p.sourcePoints,3*q.a);
    io.array(p.sourceNormals,9*q.f);
    io.array(p.receiverPoints,3*q.b);
    io.array(p.receiverNormals,9*q.g);
    io.array(p.tangents,9*q.g);
    io.array(p.bitangents,9*q.g);
    return io.digest.finish();
}

std::string digest(const std::string& bytes)
{
    Digest hash;
    hash.update(bytes.data(),bytes.size());
    return hash.finish();
}

std::string text(const fs::path& path, Size limit)
{
    auto n=fs::file_size(path);
    require(n && n<=limit,"Invalid bake metadata length");
    std::ifstream input(path,std::ios::binary);
    std::string value(n,'\0');
    require(bool(input.read(value.data(),n)),"Cannot read bake metadata");
    return value;
}

void write(const fs::path& path, const std::string& bytes)
{
    std::ofstream output(path,std::ios::binary);
    output.exceptions(std::ios::badbit | std::ios::failbit);
    output.write(bytes.data(),bytes.size());
    output.close();
    require(text(path,manifestLimit)==bytes,"Bake metadata changed during capture");
}

int integer(const Json& v, int lo=1, int hi=std::numeric_limits<int>::max())
{
    require(v.is_number_integer() && v.get<double>()>=lo && v.get<double>()<=hi,
            "Invalid bake input integer");
    return v.get<int>();
}

BakeSpec readSpec(const Json& doc)
{
    BakeSpec s;
    const auto& src=doc.at("source");
    const auto& dst=doc.at("receiver");
    const auto& tex=doc.at("texture");
    s.id=doc.at("id").get<std::string>();
    s.cacheId=src.at("cacheId").get<std::string>();
    s.sourceId=src.at("shapeId").get<std::string>();
    s.receiverId=dst.at("shapeId").get<std::string>();
    s.wrapId=dst.at("wrapId").get<std::string>();
    s.bindingHash=dst.at("bindingHash").get<std::string>();
    s.uvSet=dst.at("uvSet").get<std::string>();
    const auto& type=dst.at("kind");
    if(type=="wrapInput") s.kind=ReceiverKind::wrapInput;
    else if(type=="wrapOutput") s.kind=ReceiverKind::wrapOutput;
    else require(type=="mesh","Unknown receiver kind");
    s.denominator=integer(doc.at("denominator"));
    s.width=integer(tex.at("width"));
    s.height=integer(tex.at("height"));
    s.bits=integer(tex.at("bits"));
    s.padding=integer(tex.at("padding"),0,64);
    s.deviationMm=tex.at("deviationMm").get<double>();
    s.invertGreen=tex.at("invertGreen").get<bool>();
    const auto& frames=doc.at("frames");
    require(frames.is_array(),"Expected pose frames");
    for(const auto& frame : frames) s.frames.push_back(integer(frame,std::numeric_limits<int>::min()));
    return s;
}

Size dimension(const Json& value, int cap)
{
    return static_cast<Size>(integer(value,1,cap));
}

Counts readCounts(const Json& doc)
{
    const auto& a=doc.at("source");
    const auto& b=doc.at("receiver");
    return {dimension(a.at("vertices"),10000000),dimension(b.at("vertices"),10000000),
            dimension(a.at("triangles"),30000000),dimension(b.at("triangles"),30000000),
            dimension(b.at("uvCount"),90000000)};
}

void verify(std::ifstream& input, Size n, const std::string& expected)
{
    Digest hash;
    std::array<char,65536> bytes;
    while(n)
    {
        auto length=std::min<Size>(n,bytes.size());
        require(bool(input.read(bytes.data(),length)),"Short bake input");
        hash.update(bytes.data(),length);
        n-=length;
    }
    require(hash.finish()==expected,"Bake capture checksum mismatch");
}
}

std::string bakeDescription(const Result& cache, const BakeSpec& spec, const BakeLayout& mesh)
{
    return description(cache,spec,mesh).dump();
}

struct BakeCapture::State
{
    fs::path project,pending,output;
    BakeSpec spec;
    Result cache;
    Counts q{};
    Json doc;
    std::ofstream samples;
    std::size_t next=0;
    bool owned=false;

    ~State()
    {
        if(!owned) return;
        samples.exceptions(std::ios::goodbit);
        samples.close();
        auto flags=GetFileAttributesW(pending.c_str());
        if(flags==INVALID_FILE_ATTRIBUTES || (flags&FILE_ATTRIBUTE_REPARSE_POINT)) return;
        for(auto filename : {L"layout.bin",L"poses.bin",L"snapshot.json",L"snapshot.sha256"})
            DeleteFileW((pending/filename).c_str());
        RemoveDirectoryW(pending.c_str());
    }
};

BakeCapture::BakeCapture(const fs::path& project, const Result& cache, const BakeSpec& spec,
                         const BakeLayout& mesh) : state(std::make_unique<State>())
{
    auto& s=*state;
    s.project=fs::canonical(project);
    s.spec=spec;
    s.cache=cache;
    s.doc=description(cache,spec,mesh);
    s.q=count(mesh);
    auto base=s.project/"data/pyrrha/bakes";
    auto result=s.project/"cache/pyrrha"/cache.spec.jobId;
    inside(s.project,base);
    inside(s.project,result);
    require(fs::equivalent(cache.directory,result),"Use a cache from this project");
    fs::create_directories(base);
    s.output=base/spec.id;
    s.pending=base/(".partial-"+spec.id);
    require(!fs::exists(s.output) && fs::create_directory(s.pending),"Choose a new bake ID");
    s.owned=true;
    auto free=fs::space(base).available;
    require(free>=s.q.layout() && spec.frames.size()<=(free-s.q.layout())/s.q.sample(),
            "Insufficient space for pose snapshot");
    std::ofstream file(s.pending/"layout.bin",std::ios::binary);
    file.exceptions(std::ios::failbit | std::ios::badbit);
    Send send{file};
    s.doc["layoutSha256"]=transferLayout(send,mesh,s.q);
    file.close();
    s.samples.exceptions(std::ios::failbit | std::ios::badbit);
    s.samples.open(s.pending/"poses.bin",std::ios::binary);
}

BakeCapture::~BakeCapture() = default;

void BakeCapture::append(const PoseSample& p)
{
    auto& s=*state;
    require(s.samples.is_open() && s.next<s.spec.frames.size() &&
            s.spec.frames[s.next]==p.frame,"Unexpected bake sample order");
    auto contact=validateSample(s.cache,s.spec.kind,s.q,p);
    Send send{s.samples};
    auto hash=transferSample(send,p,s.q);
    s.doc["samples"].push_back({{"frame",p.frame},{"sha256",hash},{"contact",std::move(contact)}});
    ++s.next;
}

fs::path BakeCapture::finish()
{
    auto& s=*state;
    require(s.samples.is_open() && s.next==s.spec.frames.size(),"Incomplete pose snapshot");
    s.samples.close();
    inside(s.project,s.pending);
    const auto layout=s.pending/"layout.bin",poses=s.pending/"poses.bin";
    require(fs::file_size(layout)==s.q.layout() && fs::file_size(poses)==s.q.sample()*s.next,
            "Incorrect pose capture size");
    {
        std::ifstream a(layout,std::ios::binary), b(poses,std::ios::binary);
        verify(a,s.q.layout(),s.doc.at("layoutSha256").get<std::string>());
        for(auto& sample : s.doc.at("samples")) verify(b,s.q.sample(),sample.at("sha256").get<std::string>());
    }
    auto bytes=s.doc.dump(2)+"\n";
    require(bytes.size()<=manifestLimit,"Choose fewer pose frames");
    write(s.pending/"snapshot.json",bytes);
    write(s.pending/"snapshot.sha256",digest(bytes)+"\n");
    if(!MoveFileW(s.pending.c_str(),s.output.c_str()))
        throw std::system_error(GetLastError(),std::system_category(),"Publish bake input");
    s.owned=false;
    return s.output/"snapshot.json";
}

struct BakeInput::State
{
    fs::path folder;
    std::string hash,summary;
    BakeSpec spec;
    BakeLayout mesh;
    Result cache;
    Counts q{};
    Json samples;
};

BakeInput::BakeInput(const fs::path& manifest, const Checkpoint& check, Verification verification)
    : state(std::make_unique<State>())
{
    auto& s=*state;
    require(manifest.filename()=="snapshot.json","Expected snapshot.json");
    s.folder=fs::canonical(manifest.parent_path());
    const auto base=s.folder.parent_path();
    const auto project=base.parent_path().parent_path().parent_path();
    require(base==project/"data/pyrrha/bakes","Expected a project bake directory");
    for(auto name : {"snapshot.json","snapshot.sha256","layout.bin","poses.bin"})
        inside(s.folder,s.folder/name);
    auto bytes=text(s.folder/"snapshot.json",manifestLimit);
    s.hash=digest(bytes);
    require(text(s.folder/"snapshot.sha256",65)==s.hash+"\n","Bake manifest checksum mismatch");
    auto doc=Json::parse(bytes);
    require(doc.at("format")=="pyrrha.bakeInput" && integer(doc.at("version"))==1,
            "Unsupported bake snapshot");
    s.spec=readSpec(doc);
    require(hex(s.spec.id,32) && s.spec.id==s.folder.filename().u8string(),"Wrong bake ID");
    auto id=doc.at("source").at("jobId").get<std::string>();
    require(key(id),"Invalid source cache key");
    const auto cache=project/"cache/pyrrha"/id;
    inside(project,cache/"result.json");
    inside(project,cache/"output/positions.bin");
    s.cache=loadResult(cache/"result.json",verification==Verification::full,check);
    require(s.cache.spec.jobId==id,"Source cache ID mismatch");
    settings(s.cache,s.spec);
    s.q=readCounts(doc);
    require(s.q.a==s.cache.spec.vertices,"Source vertex count mismatch");
    const auto layout=s.folder/"layout.bin",poses=s.folder/"poses.bin";
    auto total=s.spec.frames.size();
    require(total<=std::numeric_limits<Size>::max()/s.q.sample() &&
            fs::file_size(layout)==s.q.layout() && fs::file_size(poses)==total*s.q.sample(),
            "Wrong bake snapshot size");
    if(check) check();
    std::ifstream file(layout,std::ios::binary);
    Receive get{file};
    auto hash=transferLayout(get,s.mesh,s.q);
    require(hash==doc.at("layoutSha256"),"Bake layout checksum mismatch");
    s.samples=std::move(doc.at("samples"));
    require(s.samples.is_array() && s.samples.size()==total,"Incomplete bake sample index");
    doc.erase("samples");
    doc.erase("layoutSha256");
    const auto tool=doc.at("toolVersion").get<std::string>();
    require(!tool.empty(),"Missing capture version");
    auto expected=pyrrha::description(s.cache,s.spec,s.mesh);
    expected["toolVersion"]=tool;
    require(doc==expected,"Bake metadata inconsistent with snapshot or mounted result");
    s.summary=doc.dump();
    for(std::size_t i=0; i<total; ++i)
    {
        auto& entry=s.samples[i];
        require(entry.is_object() && entry.size()==3 && entry.contains("contact") &&
                integer(entry.at("frame"),std::numeric_limits<int>::min())==s.spec.frames[i] &&
                hex(entry.at("sha256").get<std::string>(),64),"Invalid bake sample index");
    }
}

BakeInput::~BakeInput() = default;

const BakeSpec& BakeInput::spec() const { return state->spec; }
const BakeLayout& BakeInput::mesh() const { return state->mesh; }
const Result& BakeInput::cache() const { return state->cache; }
const std::string& BakeInput::hash() const { return state->hash; }
const std::string& BakeInput::description() const { return state->summary; }

PoseSample BakeInput::sample(std::size_t i) const
{
    const auto& s=*state;
    require(i<s.spec.frames.size(),"Pose index outside sample list");
    auto path=s.folder/"poses.bin";
    inside(s.folder,path);
    require(fs::file_size(path)==s.spec.frames.size()*s.q.sample(),"Pose stream length changed");
    std::ifstream file(path,std::ios::binary);
    file.seekg(i*s.q.sample());
    Receive get{file};
    const auto& entry=s.samples.at(i);
    PoseSample out;
    auto hash=transferSample(get,out,s.q);
    require(out.frame==s.spec.frames[i] && hash==entry.at("sha256"),"Pose checksum or frame mismatch");
    const auto& report=entry.at("contact");
    if(!report.is_null()) out.review=report.dump();
    validateSample(s.cache,s.spec.kind,s.q,out);
    return out;
}
}

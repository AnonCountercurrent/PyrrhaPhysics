#include "batch.h"

#include <pyrrha/version.h>
#include <windows.h>
#include <objbase.h>

#include <algorithm>
#include <stdexcept>
#include <system_error>

namespace pyrrha::bake
{
namespace
{
constexpr std::uintmax_t limit=64ull<<20;

void require(bool ok, const char* reason)
{
    if(!ok) throw std::runtime_error(reason);
}

bool plain(const fs::path& path)
{
    const auto flags=GetFileAttributesW(path.c_str());
    return flags!=INVALID_FILE_ATTRIBUTES && (flags&FILE_ATTRIBUTE_DIRECTORY) &&
           !(flags&FILE_ATTRIBUTE_REPARSE_POINT);
}

std::string label(int frame) { return "frame-"+std::to_string(frame); }

class Lock
{
    HANDLE file;
public:
    explicit Lock(const fs::path& base)
    {
        file=CreateFileW((base/L".render.lock").c_str(),GENERIC_WRITE|DELETE,0,nullptr,
                         CREATE_NEW,FILE_FLAG_DELETE_ON_CLOSE,nullptr);
        require(file!=INVALID_HANDLE_VALUE,"Another bake is active or the snapshot is not writable");
    }
    ~Lock() { CloseHandle(file); }
    Lock(const Lock&)=delete;
    Lock& operator=(const Lock&)=delete;
};

// Each run owns exactly one new staging directory and a list of known files.
// A crashed run's orphaned directory is never adopted by a later process.
class Delivery
{
    Lock lock;
    fs::path output;
    std::vector<fs::path> children;
    bool committed=false;

public:
    fs::path pending;

    Delivery(const fs::path& base, const BakeSpec& spec) : lock(base),output(base/"textures")
    {
        require(!fs::exists(output),"Textures already published. Use verify or create a new snapshot.");
        const auto minimum=4ull*spec.width*spec.height;
        require(spec.frames.size()<=fs::space(base).available/minimum,
                "Insufficient space for deviation maps");
        GUID guid;
        wchar_t value[39]{};
        require(SUCCEEDED(CoCreateGuid(&guid)) && StringFromGUID2(guid,value,39)==39,
                "Cannot name texture staging directory");
        pending=base/(std::wstring(L".textures-")+value+L".partial");
        children.reserve(spec.frames.size());
        require(fs::create_directory(pending),"Cannot create texture staging directory");
    }

    fs::path next(int frame)
    {
        children.push_back(pending/label(frame));
        return children.back();
    }

    void publish()
    {
        if(!MoveFileExW(pending.c_str(),output.c_str(),MOVEFILE_WRITE_THROUGH))
            throw std::system_error(GetLastError(),std::system_category(),"Publish textures");
        committed=true;
    }

    ~Delivery()
    {
        if(committed || !plain(pending)) return;
        for(const auto& child : children)
        {
            if(!plain(child)) continue;
            for(auto name : {L"pose.json",L"pose.sha256",L"normal.png",L"risk.png",L"deviation.f32"})
                DeleteFileW((child/name).c_str());
            RemoveDirectoryW(child.c_str());
        }
        for(auto name : {L"batch.json",L"batch.sha256"}) DeleteFileW((pending/name).c_str());
        RemoveDirectoryW(pending.c_str());
    }
};

PoseFormat format(const BakeSpec& s, int frame)
{
    return {s.width,s.height,frame,s.bits,s.invertGreen,s.deviationMm};
}

}

Json mappingInfo(const MaterialRaster& raster)
{
    const auto& m=raster.map();
    const auto& uv=raster.stats();
    const auto& p=raster.padding();
    return {{"method","linearSubdivision"},{"denominator",m.denominator()},
            {"anchors",m.anchors().size()},{"cells",m.cells().size()},
            {"maxErrorMm",1000*m.maxError()},{"uvArea",uv.area},
            {"islands",uv.islands},{"seams",uv.seams},{"boundary",uv.boundary},
            {"mirrored",uv.mirrored},{"covered",uv.covered},{"padded",p.filled},
            {"contestedPadding",p.contested},{"missedSource",uv.missedSource},
            {"missedReceiver",uv.missedReceiver},{"missedIslands",uv.missedIslands}};
}

namespace
{
Json contact(const PoseSample& sample)
{
    if(sample.review.empty()) return nullptr;
    auto doc=Json::parse(sample.review);
    double lower=std::numeric_limits<double>::max();
    for(const auto& body : doc.at("bodies"))
        lower=std::min(lower,body.at("display").at("lowerMm").get<double>());
    return {{"state",doc.at("state")},{"maxMm",doc.at("maxMm")},{"gapMm",doc.at("gapMm")},
            {"lowerMm",lower},{"surfaces",doc.at("bodies").size()}};
}

Json description(const BakeInput& in)
{
    return Json::parse(in.description());
}

}

Json verifiedBatch(const fs::path& folder, const BakeInput& in, const std::string& hash,
            const Progress& progress, const Checkpoint& cancel)
{
    require(plain(folder),"Missing or redirected textures directory");
    auto doc=readManifest(folder/"batch.json",hash,limit);
    require(doc.at("format")=="pyrrha.bakeBatch" && doc.at("version")==1,
            "Unsupported texture batch");
    auto& report=doc.at("report");
    const auto& poses=doc.at("poses");
    const auto& s=in.spec();
    const auto& entries=report.at("samples");
    auto total=s.frames.size();
    auto capture=description(in);
    require(sha256(report.dump())==doc.at("reviewSha256") &&
            report.at("snapshotSha256")==in.hash() && report.at("capture")==capture &&
            entries.is_array() && entries.size()==total && poses.is_array() && poses.size()==total,
            "Texture batch does not match the reviewed snapshot");
    for(std::size_t i=0;i<total;++i)
    {
        cancel();
        int frame=s.frames[i];
        progress("verifying",i,total,frame);
        const auto& pose=poses.at(i);
        const auto& entry=entries.at(i);
        require(pose.at("frame")==frame && pose.at("directory")==label(frame) &&
                entry.at("frame")==frame && entry.at("contact")==contact(in.sample(i)),
                "Invalid texture index or contact record");
        verifyPose(folder/label(frame),format(s,frame),entry.at("stats"),
                   pose.at("sha256").get<std::string>(),cancel);
    }
    cancel();
    return doc;
}

namespace
{
Json verify(const fs::path& folder, const BakeInput& in, const std::string& hash,
            const Progress& progress, const Checkpoint& cancel)
{
    auto doc=verifiedBatch(folder,in,hash,progress,cancel);
    return {{"report",std::move(doc.at("report"))},{"reviewSha256",doc.at("reviewSha256")},{"batchSha256",hash}};
}
}

Json run(const Request& request, const Progress& progress, const Checkpoint& cancel)
{
    cancel();
    progress("validating",0,0,0);
    auto input=fs::canonical(request.input);
    BakeInput in(input,cancel);
    const auto base=input.parent_path();
    if(!request.expected.empty())
        require(in.hash()==request.expected,"Snapshot changed. Inspect the current version.");
    if(request.operation==Operation::verify)
        return verify(base/"textures",in,request.batch,progress,cancel);
    const auto& s=in.spec();
    const auto& m=in.mesh();
    auto total=s.frames.size();
    std::unique_ptr<Delivery> output;
    if(request.operation==Operation::render)
        output=std::make_unique<Delivery>(base,s);
    progress("mapping",0,total,0);
    MaterialMap map(m.source(),m.receiver(),{s.denominator},cancel);
    progress("rasterizing",0,total,0);
    MaterialRaster grid(std::move(map),m.layout(),s.width,s.height,cancel);
    grid.setPadding(s.padding,cancel);
    Json report={{"snapshotSha256",in.hash()},{"capture",description(in)},
                 {"toolVersion",version()},{"mapping",mappingInfo(grid)}};
    Json poses=Json::array();
    std::size_t index=0;
    for(int frame : s.frames)
    {
        cancel();
        progress(output?"rendering":"inspecting",index,total,frame);
        auto p=in.sample(index++);
        BakeStats stats;
        auto bake=[&](const BakeRows& sink) {
            stats=bakePose(grid,p.source(m),p.receiver(m),{s.deviationMm,s.invertGreen},sink,cancel);
            return stats;
        };
        if(output)
        {
            auto hash=publishPose(output->next(frame),format(s,frame),bake,cancel);
            poses.push_back({{"directory",label(frame)},{"frame",frame},{"sha256",hash}});
        }
        else bake([](std::uint32_t,const std::vector<BakedTexel>&){});
        report["samples"].push_back({{"frame",frame},{"contact",contact(p)},{"stats",fileStats(stats)}});
    }
    cancel();
    auto summary=report.dump();
    auto review=sha256(summary);
    require(summary.size()<=limit/2,"Too many poses for one delivery");
    readManifest(input,in.hash(),limit);
    if(!output) return {{"reviewSha256",review},{"report",std::move(report)}};
    require(request.review==review,"Review mismatch. Inspect the same snapshot with this worker.");
    Json batch={{"format","pyrrha.bakeBatch"},{"version",1},{"reviewSha256",review},
                {"report",std::move(report)},{"poses",std::move(poses)}};
    auto bytes=batch.dump()+"\n";
    require(bytes.size()<=limit,"Texture batch index too large");
    auto hash=writeText(output->pending/"batch.json",bytes);
    writeText(output->pending/"batch.sha256",hash+"\n");
    auto response=verify(output->pending,in,hash,progress,cancel);
    progress("publishing",total,total,s.frames.back());
    cancel();
    output->publish();
    return response;
}
}

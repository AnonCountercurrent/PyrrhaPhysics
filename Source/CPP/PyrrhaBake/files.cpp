#include "metadata.h"
#include "png.h"
#include "digest.h"

#include <pyrrha/version.h>
#include <windows.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <stdexcept>
#include <set>

namespace pyrrha::bake
{
namespace
{
void require(bool ok, const char* reason)
{
    if(!ok) throw std::runtime_error(reason);
}

struct Folder
{
    fs::path pending;
    bool published = false;
    explicit Folder(const fs::path& output) : pending(output)
    {
        require(output.has_filename() && output.filename()!=L"." && output.filename()!=L".." &&
                fs::is_directory(output.parent_path()) && !fs::exists(output),"Choose a new pose directory");
        pending+=L".partial";
        require(fs::create_directory(pending),"Pose staging directory exists");
    }

    ~Folder()
    {
        if(published) return;
        const DWORD flags=GetFileAttributesW(pending.c_str());
        if(flags==INVALID_FILE_ATTRIBUTES || (flags&FILE_ATTRIBUTE_REPARSE_POINT)) return;
        for(auto name : {L"normal.png",L"risk.png",L"deviation.f32",L"pose.json",L"pose.sha256",
                         L"normal.png.codec",L"risk.png.codec"})
            DeleteFileW((pending/name).c_str());
        RemoveDirectoryW(pending.c_str());
    }
};

std::string fileHash(const fs::path& path, const Checkpoint& check)
{
    std::ifstream input(path,std::ios::binary);
    input.exceptions(std::ios::badbit);
    require(input.is_open(),"Cannot verify pose output");
    auto size=fs::file_size(path);
    Digest digest;
    std::vector<char> bytes(1024*1024);
    while(size)
    {
        if(check) check();
        auto length=static_cast<std::streamsize>(std::min<std::uintmax_t>(size,bytes.size()));
        require(bool(input.read(bytes.data(),length)),"Truncated output");
        digest.update(bytes.data(),static_cast<std::size_t>(length));
        size-=length;
    }
    require(input.peek()==EOF,"Pose file changed");
    return digest.finish();
}

void noLinks(const fs::path& path)
{
    auto flags=GetFileAttributesW(path.c_str());
    require(flags!=INVALID_FILE_ATTRIBUTES && !(flags&FILE_ATTRIBUTE_REPARSE_POINT),
            "Missing or redirected bake output");
}

std::string readFile(const fs::path& path, std::uintmax_t limit)
{
    noLinks(path);
    auto size=fs::file_size(path);
    require(size && size<=limit,"Wrong bake metadata size");
    std::ifstream file(path,std::ios::binary);
    std::string value(size,'\0');
    require(bool(file.read(value.data(),size)) && file.peek()==EOF,"Cannot read bake metadata");
    return value;
}
}

std::string sha256(const std::string& value)
{
    Digest digest;
    digest.update(value.data(),value.size());
    return digest.finish();
}

Json readManifest(const fs::path& path, const std::string& expected, std::uintmax_t limit,bool strict)
{
    auto value=readFile(path,limit);
    auto hash=sha256(value);
    auto sidecar=path;
    sidecar.replace_extension(".sha256");
    require(hash==expected && readFile(sidecar,65)==hash+"\n","Wrong bake metadata checksum");
    if(!strict) return Json::parse(value);
    std::vector<std::set<std::string>> keys;
    return Json::parse(value,[&](int depth,Json::parse_event_t event,Json& token) {
        require(depth<=16,"Manifest nesting is too deep");
        if(event==Json::parse_event_t::object_start) keys.emplace_back();
        else if(event==Json::parse_event_t::object_end) keys.pop_back();
        else if(event==Json::parse_event_t::key)
            require(keys.back().insert(token.get<std::string>()).second,"Duplicate manifest key");
        return true;
    });
}

std::string writeText(const fs::path& path, const std::string& value)
{
    std::ofstream stream(path,std::ios::binary);
    stream.exceptions(std::ios::failbit|std::ios::badbit);
    stream.write(value.data(),value.size());
    stream.close();
    auto result=sha256(value);
    require(fileHash(path,{})==result,"Pose manifest changed");
    return result;
}

namespace
{
Json asset(const fs::path& folder, const std::string& name, const Checkpoint& check)
{
    const auto path=folder/name;
    return {{"path",name},{"bytes",fs::file_size(path)},{"sha256",fileHash(path,check)}};
}

}
unsigned encodeChannel(float value,unsigned bits)
{
    constexpr double half=0.5;
    return static_cast<unsigned>(std::floor((std::clamp(double(value),-1.,1.)+1.)*
                          half*(bits==8 ? 255 : 65535)+half));
}

namespace
{
void encode(std::vector<unsigned char>& output, float value, unsigned bits)
{
    auto code=encodeChannel(value,bits);
    output.push_back(static_cast<unsigned char>(code&255u));
    if(bits==16) output.push_back(static_cast<unsigned char>(code>>8));
}

}

Json checkedAsset(const fs::path& folder,const std::string& name,const Checkpoint& check)
{
    noLinks(folder/name);
    return asset(folder,name,check);
}

Json fileStats(const BakeStats& stats)
{
    for(double x : {stats.meanDistanceMm,stats.maxDistanceMm,stats.meanAngle,stats.maxAngle,
                    stats.minAbsDet,stats.maxRoundTrip})
        require(std::isfinite(x) && x>=0,"Invalid pose statistics");
    return {{"paddingRadius",stats.padding.radius},{"padded",stats.padding.filled},
            {"contestedPadding",stats.padding.contested},{"covered",stats.covered},{"nonPositiveZ",stats.back},{"beyondThreshold",stats.beyond},
            {"opposedNormals",stats.opposed},{"leftHanded",stats.leftHanded},
            {"meanDistanceMm",stats.meanDistanceMm},{"maxDistanceMm",stats.maxDistanceMm},
            {"meanAngleDegrees",stats.meanAngle},{"maxAngleDegrees",stats.maxAngle},
            {"minAbsDet",stats.minAbsDet},{"maxFloatErrorDegrees",stats.maxRoundTrip}};
}

void verifyPose(const fs::path& folder, const PoseFormat& f, const Json& stats,
                const std::string& expected, const Checkpoint& check)
{
    noLinks(folder);
    auto doc=readManifest(folder/"pose.json",expected,65536);
    require(doc.at("format")=="pyrrha.pose" && doc.at("version")==1 &&
            doc.at("frame")==f.frame && doc.at("width")==f.width && doc.at("height")==f.height &&
            doc.at("stats")==stats && doc.at("thresholdMm")==f.deviationMm &&
            doc.at("origin")=="upperLeft" && doc.at("byteOrder")=="little" &&
            doc.at("colorSpace")=="linear","Inconsistent pose metadata");
    auto verify=[&](const char* key, const char* name) {
        noLinks(folder/name);
        const auto& asset=doc.at(key);
        require(asset.at("path")==name && asset.at("bytes")==fs::file_size(folder/name) &&
                asset.at("sha256")==fileHash(folder/name,check),"Pose asset checksum or path mismatch");
    };
    verify("normal","normal.png");
    verify("risk","risk.png");
    verify("deviation","deviation.f32");
    const auto& rgb=doc.at("normal");
    const auto& flags=doc.at("risk");
    const auto& dist=doc.at("deviation");
    require(rgb.at("bitsPerChannel")==f.bits &&
            rgb.at("channels")==Json{"tangent",f.invertGreen?"negativeBitangent":"bitangent","normal"} &&
            flags.at("bitsPerChannel")==8 &&
            flags.at("channels")==Json{"covered","nonPositiveZ","beyondThreshold"} &&
            dist.at("bytes")==4ull*f.width*f.height && dist.at("unit")=="mm" &&
            dist.at("type")=="float32","Incorrect pose channel layout");
}

PosePixels::PosePixels(const std::vector<BakedTexel>& pixels, unsigned bits)
{
    color.reserve(pixels.size()*3*bits/8);
    mask.reserve(pixels.size()*3);
    distance.reserve(pixels.size());
    for(auto& sample : pixels)
    {
        auto flags=sample.flags;
        bool valid=flags&sampleValid;
        require(flags==samplePadded || (!(flags&~31u) && (valid || flags==0)),"Invalid pose flags");
        padded+=flags==samplePadded;
        double length=0;
        for(auto x : sample.direction)
        {
            length+=double(x)*x;
            require(std::isfinite(x),"Invalid pose direction");
            encode(color,x,bits);
        }
        require(std::abs(length-1)<1.e-5,"Expected normalized pose direction");
        require(std::isfinite(sample.distanceMm) && sample.distanceMm>=0 &&
                (valid || sample.distanceMm==0),"Invalid material deviation");
        mask.push_back(valid ? 255 : 0);
        mask.push_back(flags&sampleBack ? 255 : 0);
        mask.push_back(flags&sampleFar ? 255 : 0);
        distance.push_back(sample.distanceMm);
        covered+=valid;
        back+=bool(flags&sampleBack);
        beyond+=bool(flags&sampleFar);
        opposed+=bool(flags&sampleOpposed);
        left+=bool(flags&sampleLeftHanded);
    }
}

namespace
{
class Writer
{
    const PoseFormat& f;
    Png normal,risk;
    std::ofstream distances;
    Digest distanceHash;
    unsigned written=0,covered=0,padded=0,back=0,beyond=0,opposed=0,left=0;

public:
    Writer(const fs::path& folder, const PoseFormat& format)
        : f(format), normal(folder/"normal.png",f.width,f.height,f.bits),
          risk(folder/"risk.png",f.width,f.height,8),
          distances(folder/"deviation.f32",std::ios::binary)
    {
        distances.exceptions(std::ios::failbit|std::ios::badbit);
    }

    void append(unsigned first, const std::vector<BakedTexel>& pixels)
    {
        require(first==written && !pixels.empty() && pixels.size()%f.width==0 &&
                pixels.size()/f.width<=f.height-written,"Out-of-order pose samples");
        PosePixels block(pixels,f.bits);
        padded+=block.padded;
        covered+=block.covered;
        back+=block.back;
        beyond+=block.beyond;
        opposed+=block.opposed;
        left+=block.left;
        normal.append(block.color);
        risk.append(block.mask);
        auto size=block.distance.size()*sizeof(float);
        distances.write(reinterpret_cast<const char*>(block.distance.data()),size);
        distanceHash.update(block.distance.data(),size);
        written+=static_cast<unsigned>(pixels.size()/f.width);
    }

    Json finish(const fs::path& folder, const BakeStats& stats, const Checkpoint& check)
    {
        require(padded==stats.padding.filled && stats.padding.contested<=padded,"Incorrect padding count");
        require(written==f.height && covered>0 && covered==stats.covered && back==stats.back &&
                beyond==stats.beyond && opposed==stats.opposed && left==stats.leftHanded,
                "Incomplete or inconsistent pose output");
        auto normalDigest=normal.finish(check);
        auto riskDigest=risk.finish(check);
        distances.close();
        auto rgb=asset(folder,"normal.png",check);
        auto flags=asset(folder,"risk.png",check);
        auto mm=asset(folder,"deviation.f32",check);
        require(mm["sha256"]==distanceHash.finish() && mm["bytes"]==4ull*f.width*f.height,
                "Deviation data changed");
        rgb["decodedSha256"]=normalDigest;
        rgb["bitsPerChannel"]=f.bits;
        rgb["channels"]={"tangent",f.invertGreen?"negativeBitangent":"bitangent","normal"};
        flags["decodedSha256"]=riskDigest;
        flags["bitsPerChannel"]=8;
        flags["channels"]={"covered","nonPositiveZ","beyondThreshold"};
        mm["type"]="float32";
        mm["unit"]="mm";
        return {{"format","pyrrha.pose"},{"version",1},{"toolVersion",version()},
                {"width",f.width},{"height",f.height},{"frame",f.frame},{"origin","upperLeft"},
                {"byteOrder","little"},{"colorSpace","linear"},{"thresholdMm",f.deviationMm},
                {"normal",rgb},{"risk",flags},{"deviation",mm},{"stats",fileStats(stats)}};
    }
};
}

std::string publishPose(const fs::path& destination, const PoseFormat& format,
                        const Producer& produce, const Checkpoint& check)
{
    require(produce && std::isfinite(format.deviationMm) && format.deviationMm>0,"Invalid pose format");
    if(check) check();
    Folder folder(destination);
    Json doc;
    {
        Writer writer(folder.pending,format);
        auto stats=produce([&](std::uint32_t row, const std::vector<BakedTexel>& block) {
            if(check) check();
            writer.append(row,block);
        });
        doc=writer.finish(folder.pending,stats,check);
    }
    auto hash=writeText(folder.pending/"pose.json",doc.dump(2)+"\n");
    writeText(folder.pending/"pose.sha256",hash+"\n");
    if(check) check();
    if(!MoveFileExW(folder.pending.c_str(),destination.c_str(),MOVEFILE_WRITE_THROUGH))
        throw std::system_error(GetLastError(),std::system_category(),"Publish pose");
    folder.published=true;
    return hash;
}
}

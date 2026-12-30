#include <pyrrha/sequence.h>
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
constexpr Size manifestLimit = 128ull<<20;

void require(bool valid, const char* message)
{
    if(!valid) throw std::runtime_error(message);
}

bool hex(const std::string& value, std::size_t length)
{
    return value.size()==length && value.find_first_not_of("0123456789abcdef")==std::string::npos;
}

Size triangles(const SequenceMesh& mesh)
{
    return mesh.corners.size()-mesh.counts.size()*2;
}

Size stride(const SequenceMesh& mesh)
{
    return mesh.vertices*24ull+triangles(mesh)*12;
}

Size layoutBytes(const SequenceMesh& mesh)
{
    return 4ull*(mesh.counts.size()+mesh.corners.size()*2+mesh.uv.size());
}

void validate(const SequenceMesh& mesh)
{
    require(mesh.vertices>=3 && mesh.vertices<=10000000 && !mesh.counts.empty() &&
            mesh.corners.size()<=90000000 && mesh.uvIds.size()==mesh.corners.size(),
            "Unsupported sequence mesh size");
    require(mesh.uv.size()%2==0 && mesh.uv.size()<=180000000 &&
            (!mesh.uvSet.empty() || mesh.uv.empty()),"Invalid UV table");
    for(auto v : mesh.uv) require(std::isfinite(v),"Non-finite UV coordinate");
    std::size_t offset = 0;
    std::vector<std::uint32_t> visited(mesh.vertices,0);
    std::uint32_t stamp = 0;
    for(auto count : mesh.counts)
    {
        ++stamp;
        require(count>=3 && offset+count<=mesh.corners.size(),"Invalid polygon size");
        bool mapped = mesh.uvIds[offset]!=UINT32_MAX;
        for(std::size_t i = offset; i<offset+count; ++i)
        {
            auto v = mesh.corners[i], uv = mesh.uvIds[i];
            require(v<mesh.vertices && visited[v]!=stamp,"Invalid or repeated polygon vertex");
            visited[v] = stamp;
            require(mapped ? uv<mesh.uv.size()/2 : uv==UINT32_MAX,"Invalid polygon UV assignment");
        }
        offset += count;
    }
    require(offset==mesh.corners.size(),"Wrong corner count");
}

void validate(const SequenceMesh& mesh, const SequenceFrame& sample)
{
    require(sample.xyz.size()==mesh.vertices*3ull && sample.triangles.size()==3*triangles(mesh),
            "Sequence sample size changed");
    for(auto value : sample.xyz) require(std::isfinite(value),"Non-finite point");
    for(auto value : sample.objectToWorld) require(std::isfinite(value),"Non-finite matrix");
    const auto& m = sample.objectToWorld;
    require(m[3]==0 && m[7]==0 && m[11]==0 && m[15]==1,"Expected an affine transform");
    std::size_t offset = 0, index = 0;
    for(auto count : mesh.counts)
    {
        for(unsigned j = 2; j<count; ++j)
        {
            const auto a = sample.triangles[index++], b = sample.triangles[index++];
            const auto c = sample.triangles[index++];
            require(std::min({a,b,c})>=offset && std::max({a,b,c})<offset+count &&
                    a!=b && b!=c && a!=c,"Invalid Maya polygon triangulation");
        }
        offset += count;
    }
}

Json review(const SequenceSpec& spec, const SequenceFrame& sample)
{
    if(sample.reference || spec.wrapId.empty())
    {
        require(sample.status==(sample.reference?"input":"cache") && sample.review.empty(),
                "Wrong sequence transport state");
        return {{"state","notReviewed"}};
    }
    const auto contact = Json::parse(sample.review);
    const auto state = contact.at("state").get<std::string>();
    require(sample.status==(state=="adjusted"?"adjusted":"wrap"),"Invalid wrap output");
    if(state=="unchecked")
        require(spec.allowUnchecked,"Inspect wrap contacts or explicitly allow an unchecked wrap");
    else if(state!="clear" && state!="adjusted")
        throw std::runtime_error("Wrap contact review failed: "+state);
    return contact;
}

Json description(const Result& result, const SequenceSpec& spec, const SequenceMesh& mesh)
{
    validate(mesh);
    const auto& src = result.spec;
    require(hex(spec.id,32),"Expected a 32-character lowercase hex sequence ID");
    require(spec.start>=src.start && spec.end<=src.end && spec.end>=spec.start,
            "Choose a range inside the mounted cache");
    require(spec.wrapId.empty() ? spec.bindingHash.empty() && !spec.allowUnchecked :
            hex(spec.bindingHash,64),"Invalid wrap options");
    require(!spec.cacheId.empty() && !spec.inputId.empty() && !spec.resultId.empty() &&
            !spec.parentId.empty(),"Missing sequence identity");
    const Size total = static_cast<Size>(spec.end-spec.start)+1+spec.includeBindPose;
    auto unassigned = std::count(mesh.uvIds.begin(),mesh.uvIds.end(),UINT32_MAX);
    Json data{{"format","pyrrha.sequence"},{"version",1},{"toolVersion",version()},{"id",spec.id},
            {"byteOrder","little"},{"units","m"},{"upAxis","Y"},{"positionType","float64"},
            {"space",spec.objectSpace?"object":"world"},{"matrixConvention","row-vector"},
            {"fps",src.fps},{"startFrame",spec.start},{"endFrame",spec.end},
            {"bindFrame",spec.bindFrame},{"includeBindPose",spec.includeBindPose},
            {"allowUnchecked",spec.allowUnchecked},{"sampleCount",total},
            {"source",{{"jobId",src.jobId},{"backend",src.backend},{"clothId",src.clothId},
                       {"cacheId",spec.cacheId},{"inputHash",result.inputHash},
                       {"outputHash",result.outputHash},{"topologyHash",result.topologyHash},
                       {"startFrame",src.start},{"endFrame",src.end},{"vertexCount",src.vertices},
                       {"currentInput","uncompared"}}},
            {"target",{{"kind",spec.wrapId.empty()?"simulation":"wrap"},
                       {"wrapId",spec.wrapId},{"bindingHash",spec.bindingHash},
                       {"inputId",spec.inputId},{"resultId",spec.resultId},{"parentId",spec.parentId}}},
            {"mesh",{{"vertexCount",mesh.vertices},{"faceCount",mesh.counts.size()},
                     {"cornerCount",mesh.corners.size()},{"triangleCount",triangles(mesh)},
                     {"uvSet",mesh.uvSet},{"uvCount",mesh.uv.size()/2},{"missingUvCorners",unassigned},
                     {"bytes",layoutBytes(mesh)}}},
            {"sampleBytes",stride(mesh)}};
    if(!spec.shapeHold.empty())
    {
        const auto hold = Json::parse(spec.shapeHold);
        require(hold.at("sourceResultId")==spec.resultId && hold.at("sourceParentId")==spec.parentId &&
                hex(hold.at("shapeHash"),64) && hex(hold.at("reviewHash"),64),
                "Invalid confirmed pose provenance");
        data["target"]["shapeHold"] = hold;
        data["target"]["resultId"] = hold.at("resultId");
        data["target"]["parentId"] = hold.at("parentId");
    }
    return data;
}

class File
{
    std::ofstream stream;
public:
    explicit File(const fs::path& path)
    {
        stream.exceptions(std::ios::badbit|std::ios::failbit);
        stream.open(path,std::ios::binary);
    }
    template<class T>
    void write(const T& data,Digest& hash)
    {
        if(data.empty()) return;
        const auto bytes = data.size()*sizeof(typename T::value_type);
        hash.update(data.data(),bytes);
        stream.write(reinterpret_cast<const char*>(data.data()),bytes);
    }
    void close() { stream.close(); }
};

std::string checksum(std::ifstream& file, Size bytes)
{
    Digest hash;
    std::array<char,65536> block;
    while(bytes)
    {
        const auto n = std::min<Size>(bytes,block.size());
        file.read(block.data(),n);
        require(static_cast<Size>(file.gcount())==n,"Short sequence read");
        hash.update(block.data(),n);
        bytes -= n;
    }
    return hash.finish();
}

void verifyFile(const fs::path& path, Size length, const std::string& expected)
{
    std::ifstream input(path,std::ios::binary);
    require(fs::file_size(path)==length && checksum(input,length)==expected,"Sequence readback failed");
}

std::string textFile(const fs::path& path, const std::string& text)
{
    File file(path);
    Digest hash;
    file.write(text,hash);
    file.close();
    auto actual = hash.finish();
    verifyFile(path,text.size(),actual);
    return actual;
}

void inside(const fs::path& project, const fs::path& path)
{
    const auto rel = fs::weakly_canonical(path).lexically_relative(fs::canonical(project));
    require(!rel.empty() && *rel.begin()!="..","Sequence output must stay inside the project");
}
}

std::string sequenceDescription(const Result& source, const SequenceSpec& spec, const SequenceMesh& mesh)
{
    return description(source,spec,mesh).dump();
}

struct SequenceWriter::State
{
    fs::path project, pending, output;
    SequenceSpec spec;
    SequenceMesh mesh;
    Json doc;
    std::unique_ptr<File> file;
    Size index = 0, total = 0;
};

SequenceWriter::SequenceWriter(const fs::path& project, const Result& source, const SequenceSpec& spec,
                               const SequenceMesh& mesh) : state(std::make_unique<State>())
{
    auto& s = *state;
    s.doc = description(source,spec,mesh);
    s.total = s.doc.at("sampleCount").get<Size>();
    s.mesh = mesh;
    s.spec = spec;
    s.project = fs::canonical(project);
    const auto base = s.project/"data/pyrrha/sequences";
    inside(s.project,base);
    fs::create_directories(base);
    s.output = base/spec.id;
    s.pending = base/(".partial-"+spec.id);
    require(!fs::exists(s.output) && fs::create_directory(s.pending),"Choose a fresh sequence ID");
    require(fs::space(base).available>=layoutBytes(mesh)+s.total*stride(mesh),
            "Insufficient space for sequence data");
    Digest hash;
    File file(s.pending/"mesh.bin");
    file.write(mesh.counts,hash);
    file.write(mesh.corners,hash);
    file.write(mesh.uvIds,hash);
    file.write(mesh.uv,hash);
    file.close();
    s.doc["mesh"]["sha256"] = hash.finish();
    s.file = std::make_unique<File>(s.pending/"samples.bin");
}

SequenceWriter::~SequenceWriter() = default;

void SequenceWriter::append(const SequenceMesh& mesh, const SequenceFrame& sample)
{
    auto& s = *state;
    require(s.file && s.index<s.total,"No outstanding sequence frames");
    const bool reference = s.spec.includeBindPose && s.index==0;
    const int expected = reference ? s.spec.bindFrame :
        s.spec.start+static_cast<int>(s.index-s.spec.includeBindPose);
    require(sample.reference==reference && sample.frame==expected,"Out-of-order sequence sample");
    require(mesh.vertices==s.mesh.vertices && mesh.counts==s.mesh.counts &&
            mesh.corners==s.mesh.corners,"Output polygon order changed");
    require(mesh.uvSet==s.mesh.uvSet && mesh.uv==s.mesh.uv && mesh.uvIds==s.mesh.uvIds,
            "Output UV coordinates or assignments changed");
    validate(mesh,sample);
    auto contacts = review(s.spec,sample);
    Digest hash;
    s.file->write(sample.xyz,hash);
    s.file->write(sample.triangles,hash);
    s.doc["samples"].push_back({{"frame",sample.frame},{"role",reference?"bindInput":"motion"},
        {"status",sample.status},{"objectToWorld",sample.objectToWorld},{"contact",std::move(contacts)},
        {"sha256",hash.finish()}});
    ++s.index;
}

fs::path SequenceWriter::finish()
{
    auto& s = *state;
    require(s.file && s.index==s.total,"Incomplete sequence");
    s.file->close();
    s.file.reset();
    inside(s.project,s.pending);
    verifyFile(s.pending/"mesh.bin",layoutBytes(s.mesh),s.doc.at("mesh").at("sha256").get<std::string>());
    {
        std::ifstream input(s.pending/"samples.bin",std::ios::binary);
        require(fs::file_size(s.pending/"samples.bin")==s.total*stride(s.mesh),"Wrong samples.bin size");
        for(const auto& sample : s.doc.at("samples"))
            require(checksum(input,stride(s.mesh))==sample.at("sha256").get<std::string>(),
                    "Sequence sample checksum mismatch");
    }
    const auto text = s.doc.dump(2)+"\n";
    require(text.size()<=manifestLimit,"Export a shorter sequence");
    auto hash = textFile(s.pending/"sequence.json",text);
    textFile(s.pending/"sequence.sha256",hash+"\n");
    if(!MoveFileW(s.pending.c_str(),s.output.c_str()))
        throw std::system_error(GetLastError(),std::system_category(),"Publish sequence");
    return s.output/"sequence.json";
}
}

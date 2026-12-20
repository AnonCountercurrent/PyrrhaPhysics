#include <pyrrha/clip_receiver.h>

#include "clip_file.h"
#include "digest.h"
#include "fit_io.h"
#include <nlohmann/json.hpp>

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
using fitFiles::regular;
constexpr Size metadataLimit = 2ull << 20;
constexpr Size frameLimit = 256ull << 20;
constexpr Size streamLimit = 16ull << 30;
static_assert(sizeof(int) == 4 && sizeof(float) == 4 && sizeof(double) == 8);

void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

fs::path directory(const fs::path& project, const std::string& id, bool create)
{
    require(fitFiles::hex(id, 32), "Invalid receiver capture ID");
    auto p = fs::canonical(project);
    for (auto name : {"data", "pyrrha", "clipReceivers"})
    {
        p /= name;
        if (create) fs::create_directory(p);
        regular(p, true);
    }
    return p;
}

fs::path snapshotFile(const fs::path& project, const FitClipInfo& clip)
{
    require(clip.motion(), "A checked and accepted motion clip is required");
    auto p = fs::canonical(project);
    for (auto name : {"data", "pyrrha", "bakes", clip.snapshotId.c_str()})
    {
        p /= name;
        regular(p, true);
    }
    for (auto file : {"snapshot.json", "snapshot.sha256", "layout.bin", "poses.bin"})
        regular(p / file, false);
    return p / "snapshot.json";
}

bool identifier(const std::string& value)
{
    return !value.empty() && value.size() <= 128 &&
           value.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-") ==
               std::string::npos;
}

std::string packedHash(const std::vector<double>& values)
{
    Positions out;
    out.reserve(values.size());
    for (auto x : values)
    {
        require(std::isfinite(x) && std::abs(x) <= std::numeric_limits<float>::max(),
                "Invalid snapshot point");
        out.push_back(static_cast<float>(x));
    }
    return fitFiles::digest(out);
}

struct Sources
{
    FitClip clip;
    BakeInput snapshot;
    Size stride;
    std::size_t start, count;
    Json header;
    std::vector<std::string> sourceHashes;

    Sources(const fs::path& project, const ClipReceiverSpec& spec, BakeInput::Verification mode,
            const Checkpoint& check = {})
        : clip(project, spec.clipId, spec.clipHash),
          snapshot(snapshotFile(project, clip.info()), check, mode)
    {
        const auto& m = clip.info();
        const auto& s = snapshot.spec();
        const auto& mesh = snapshot.mesh();
        const auto& cache = snapshot.cache();
        const auto meta = Json::parse(clip.metadata());
        const auto summary = Json::parse(snapshot.description());
        require(
            m.snapshotHash == snapshot.hash() && m.snapshotId == s.id && s.kind == ReceiverKind::mesh &&
                m.fps == cache.spec.fps && cache.spec.physics &&
                m.substeps == cache.spec.physics->substeps && m.vertices * 3 == mesh.receiverBind.size() &&
                summary.at("source") == meta.at("source") &&
                summary.at("receiver") == meta.at("receiver") && s.denominator == meta.at("denominator"),
            "Fit clip differs from captured source or receiver");
        require(identifier(spec.previewId) && identifier(spec.readerId) && spec.previewId != spec.readerId,
                "Invalid fitted preview identity");
        for (auto& id : {s.receiverId, s.sourceId, s.cacheId, cache.spec.clothId})
            require(id != spec.previewId && id != spec.readerId,
                    "Preview must be independent of the source");
        count = std::size_t(std::int64_t(m.last) - m.first + 1);
        start = std::lower_bound(s.frames.begin(), s.frames.end(), m.first) - s.frames.begin();
        require(count <= s.frames.size() - start, "Incomplete motion snapshot");
        for (std::size_t i = 0; i < count; ++i)
        {
            require(s.frames[start + i] == m.first + int(i), "Missing captured clip frame");
            sourceHashes.push_back(meta.at("frames").at(i).at("sourceSha256").get<std::string>());
        }
        stride = 4 + 8ull * mesh.receiverBind.size() + 36ull * mesh.receiverFaces.size();
        require(stride <= frameLimit && count <= streamLimit / stride,
                "Receiver capture exceeds size limit");
        header = {{"format", "pyrrha.clipReceiver"},
                  {"version", 1},
                  {"id", spec.id},
                  {"clipId", m.id},
                  {"clipSha256", spec.clipHash},
                  {"snapshotId", m.snapshotId},
                  {"snapshotSha256", m.snapshotHash},
                  {"previewId", spec.previewId},
                  {"readerId", spec.readerId},
                  {"first", m.first},
                  {"last", m.last},
                  {"fps", m.fps},
                  {"substeps", m.substeps},
                  {"source", summary.at("source")},
                  {"template", summary.at("receiver")},
                  {"texture", summary.at("texture")},
                  {"denominator", s.denominator},
                  {"space", "world"},
                  {"units", "m"},
                  {"byteOrder", "little"},
                  {"attributes",
                   {"frame-i32", "vertexXYZ-f64", "cornerNormal-f32", "cornerTangent-f32",
                    "cornerBitangent-f32"}},
                  {"bytesPerFrame", stride},
                  {"samples", Json::array()}};
        if (mode == BakeInput::Verification::full) clip.verifySamples(check);
    }

    std::size_t index(int frame) const
    {
        require(frame >= clip.info().first && frame <= clip.info().last, "Outside receiver capture range");
        return static_cast<std::size_t>(frame - clip.info().first);
    }

    void validate(BakeReceiver preview, const Positions& fitted) const
    {
        const auto& p = preview.mesh.xyz;
        require(p.size() == fitted.size() && preview.mesh.triangles == snapshot.mesh().receiverFaces,
                "Changed preview vertex or triangle order");
        for (std::size_t i = 0; i < p.size(); i += 3)
        {
            double d2 = 0;
            for (auto j = i; j < i + 3; ++j)
            {
                const auto delta = p[j] - fitted[j];
                d2 += delta * delta;
            }
            if (!(d2 <= 1.e-12))
                throw std::invalid_argument("Preview differs from fit at vertex " + std::to_string(i / 3));
        }
        validateBakeReceiver(preview, clip.info().topologyHash);
    }

    PoseSample original(int frame, const FitSample& pair) const
    {
        const auto i = index(frame);
        auto pose = snapshot.sample(start + i);
        require(pose.frame == frame && packedHash(pose.sourcePoints) == sourceHashes.at(i) &&
                    packedHash(pose.receiverPoints) == fitFiles::digest(pair.original),
                "Fit sample and original position streams disagree");
        return pose;
    }
};

Json entry(int frame, const std::string& hash)
{
    require(fitFiles::hex(hash, 64), "Invalid receiver frame digest");
    return {{"frame", frame}, {"sha256", hash}};
}

std::ifstream stream(const fs::path& folder, Size offset, Size length)
{
    regular(folder, true);
    auto path = folder / "receiver.bin";
    regular(path, false);
    require(fs::file_size(path) == length, "Incorrect receiver stream size");
    std::ifstream file(path, std::ios::binary);
    file.exceptions(std::ios::failbit | std::ios::badbit);
    file.seekg(static_cast<std::streamoff>(offset));
    return file;
}

std::string readFrame(std::ifstream& file, PoseSample& pose)
{
    Digest hash;
    auto read = [&](void* data, std::size_t bytes) {
        file.read(static_cast<char*>(data), static_cast<std::streamsize>(bytes));
        hash.update(data, bytes);
    };
    read(&pose.frame, sizeof(int));
    read(pose.receiverPoints.data(), pose.receiverPoints.size() * sizeof(double));
    for (auto values : {&pose.receiverNormals, &pose.tangents, &pose.bitangents})
        read(values->data(), values->size() * sizeof(float));
    return hash.finish();
}

std::string writeFrame(fitFiles::NewFile& file, int frame, BakeReceiver receiver)
{
    Digest hash;
    auto write = [&](const void* data, std::size_t bytes) {
        file.append(data, bytes);
        hash.update(data, bytes);
    };
    write(&frame, sizeof(frame));
    write(receiver.mesh.xyz.data(), receiver.mesh.xyz.size() * sizeof(double));
    for (auto v : {&receiver.mesh.normals, &receiver.tangents, &receiver.bitangents})
        write(v->data(), v->size() * sizeof(float));
    return hash.finish();
}
}

struct ClipReceiverCapture::State
{
    Sources sources;
    fs::path pending, destination;
    fitFiles::NewFile data, manifest, checksum;
    bool owned = false, writable = false;

    State(const fs::path& root, const ClipReceiverSpec& spec)
        : sources(root, spec, BakeInput::Verification::sampled)
    {
    }

    ~State()
    {
        if (!owned) return;
        const auto attrs = GetFileAttributesW(pending.c_str());
        if (attrs == INVALID_FILE_ATTRIBUTES || (attrs & FILE_ATTRIBUTE_REPARSE_POINT)) return;
        data.discard();
        manifest.discard();
        checksum.discard();
        RemoveDirectoryW(pending.c_str());
    }
};

ClipReceiverCapture::ClipReceiverCapture(const fs::path& root, const ClipReceiverSpec& spec)
    : state(std::make_unique<State>(root, spec))
{
    auto& s = *state;
    auto base = directory(root, spec.id, true);
    require(fs::space(base).available >= s.sources.stride * s.sources.count + metadataLimit + 65,
            "Insufficient space for receiver capture");
    s.pending = base / (".partial-" + spec.id);
    s.destination = base / spec.id;
    require(!fs::exists(s.destination) && fs::create_directory(s.pending), "Receiver ID already in use");
    s.owned = true;
    regular(s.pending, true);
    s.data.open(s.pending / "receiver.bin");
    s.writable = true;
}

ClipReceiverCapture::~ClipReceiverCapture() = default;
const BakeInput& ClipReceiverCapture::snapshot() const
{
    return state->sources.snapshot;
}
const FitClip& ClipReceiverCapture::clip() const
{
    return state->sources.clip;
}

void ClipReceiverCapture::append(int frame, BakeReceiver preview)
{
    auto& s = *state;
    auto& src = s.sources;
    auto& rows = src.header.at("samples");
    require(s.writable && src.index(frame) == rows.size(), "Unexpected receiver frame or closed capture");
    auto pair = src.clip.sample(frame);
    src.validate(preview, pair.fitted);
    auto pose = src.original(frame, pair);
    s.writable = false;
    const auto hash = writeFrame(s.data, frame, preview);
    // Check this frame while the exclusive writer is open. Avoid a second
    // full-stream pass in the host application's final callback.
    const auto offset = rows.size() * src.stride;
    auto file = stream(s.pending, offset, offset + src.stride);
    require(readFrame(file, pose) == hash && pose.frame == frame, "Receiver read-back failed");
    rows.push_back(entry(frame, hash));
    s.writable = true;
}

std::string ClipReceiverCapture::finish()
{
    auto& s = *state;
    const auto& src = s.sources;
    require(s.writable && src.header.at("samples").size() == src.count, "Incomplete receiver capture");
    s.writable = false;
    const auto bytes = src.header.dump() + "\n";
    require(bytes.size() <= metadataLimit, "Receiver metadata too large");
    const auto hash = fitFiles::digest(bytes);
    regular(s.pending, true);
    const auto doc = s.pending / "receiver.json", side = s.pending / "receiver.sha256";
    s.manifest.save(doc, bytes);
    s.checksum.save(side, hash + "\n");
    require(fitFiles::read(doc, metadataLimit) == bytes && fitFiles::read(side, 65) == hash + "\n" &&
                fs::file_size(s.pending / "receiver.bin") == src.stride * src.count,
            "Receiver metadata changed");
    s.data.finish();
    if (!MoveFileW(s.pending.c_str(), s.destination.c_str()))
        throw std::system_error(GetLastError(), std::system_category(), "Cannot seal receiver capture");
    s.owned = false;
    return hash;
}

struct ClipReceiverInput::State
{
    ClipReceiverSpec spec;
    std::unique_ptr<Sources> sources;
    fs::path folder;
    std::vector<std::string> hashes;
};

ClipReceiverInput::ClipReceiverInput(const fs::path& root, const std::string& id, const std::string& sha256,
                                     const Checkpoint& check, BakeInput::Verification mode)
    : state(std::make_unique<State>())
{
    auto& s = *state;
    s.folder = directory(root, id, false) / id;
    regular(s.folder, true);
    if (check) check();
    const auto bytes = fitFiles::read(s.folder / "receiver.json", metadataLimit);
    require(fitFiles::digest(bytes) == sha256 &&
                fitFiles::read(s.folder / "receiver.sha256", 65) == sha256 + "\n",
            "Changed receiver manifest or checksum");
    const auto doc = Json::parse(bytes, [](int depth, Json::parse_event_t, Json&) {
        require(depth <= 8, "Receiver manifest nesting too deep");
        return true;
    });
    require(doc.at("format") == "pyrrha.clipReceiver" && doc.at("version") == 1 && doc.at("id") == id,
            "Unsupported or mismatched receiver capture");
    s.spec = {id, doc.at("clipId").get<std::string>(), doc.at("clipSha256").get<std::string>(),
              doc.at("previewId").get<std::string>(), doc.at("readerId").get<std::string>()};
    s.sources = std::make_unique<Sources>(root, s.spec, mode, check);
    auto& src = *s.sources;
    const auto& rows = doc.at("samples");
    require(rows.is_array() && rows.size() == src.count, "Wrong receiver sample count");
    for (std::size_t i = 0; i < src.count; ++i)
    {
        auto stamp = rows.at(i).at("sha256").get<std::string>();
        src.header.at("samples").push_back(entry(src.clip.info().first + int(i), stamp));
        s.hashes.push_back(std::move(stamp));
    }
    require(bytes == src.header.dump() + "\n", "Receiver manifest inconsistent with clip or snapshot");
    stream(s.folder, 0, src.stride * src.count);
}

ClipReceiverInput::~ClipReceiverInput() = default;
const ClipReceiverSpec& ClipReceiverInput::spec() const
{
    return state->spec;
}
const BakeInput& ClipReceiverInput::snapshot() const
{
    return state->sources->snapshot;
}
const FitClip& ClipReceiverInput::clip() const
{
    return state->sources->clip;
}

PoseSample ClipReceiverInput::sample(int frame) const
{
    const auto& s = *state;
    const auto& src = *s.sources;
    const auto i = src.index(frame);
    auto pair = src.clip.sample(frame);
    auto pose = src.original(frame, pair);
    auto file = stream(s.folder, i * src.stride, src.stride * src.count);
    require(readFrame(file, pose) == s.hashes.at(i) && pose.frame == frame,
            "Incorrect receiver frame or checksum");
    src.validate(pose.receiver(src.snapshot.mesh()), pair.fitted);
    return pose;
}
}

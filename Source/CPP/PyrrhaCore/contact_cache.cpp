#include "contact_io.h"
#include "digest.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
constexpr std::array<char,8> magic{'P','Y','R','C','N','T','0','1'};
constexpr std::uint64_t hashBytes = 64;

void require(bool ok, const char* reason)
{
    if(!ok) throw std::runtime_error(reason);
}

void expectFile(const fs::path& file, std::uint64_t bytes)
{
    require(fs::is_regular_file(file) && fs::file_size(file) == bytes,
            "Missing, truncated or oversized contact cache.");
}

std::string indexHash(const Result& result, const std::string& hashes)
{
    Digest digest;
    auto field = [&](const std::string& text) {
        const std::uint64_t length = text.size();
        digest.update(&length, sizeof(length));
        digest.update(text.data(), text.size());
    };
    digest.update(magic.data(), magic.size());
    const auto& spec = result.spec;
    field(spec.jobId);
    field(spec.clothId);
    field(result.inputHash);
    field(result.outputHash);
    field(result.topologyHash);
    digest.update(&spec.start, sizeof(spec.start));
    digest.update(&spec.end, sizeof(spec.end));
    digest.update(&spec.fps, sizeof(spec.fps));
    for(const auto& c : spec.physics->colliders)
    {
        field(c.id);
        field(c.topologyHash);
        digest.update(&c.vertices, sizeof(c.vertices));
        digest.update(&c.faces, sizeof(c.faces));
    }
    field(hashes);
    return digest.finish();
}

std::string frameHash(const std::vector<ContactFrame>& bodies,
                      const std::vector<std::uint32_t>& counts)
{
    require(bodies.size() == counts.size(), "Wrong contact body count.");
    Digest digest;
    for(std::size_t i = 0; i < bodies.size(); ++i)
    {
        for(auto* p : {&bodies[i].target, &bodies[i].observed})
        {
            require(p->size() == 3ull * counts[i] &&
                    std::all_of(p->begin(), p->end(), [](float x){ return std::isfinite(x); }),
                    "Invalid contact frame coordinates.");
            digest.update(p->data(), p->size()*sizeof(float));
        }
    }
    return digest.finish();
}

std::vector<ContactFrame> readBodies(std::ifstream& file,
                                    const std::vector<std::uint32_t>& counts)
{
    std::vector<ContactFrame> bodies(counts.size());
    for(std::size_t i = 0; i < counts.size(); ++i)
    {
        for(auto* p : {&bodies[i].target, &bodies[i].observed})
        {
            p->resize(3ull * counts[i]);
            file.read(reinterpret_cast<char*>(p->data()), p->size()*sizeof(float));
        }
    }
    return bodies;
}
}

std::uint64_t contactSize(const Spec& spec)
{
    // Validated specs have at most 10M points, 30M triangles and 1M frames.
    return magic.size() + 12ull*spec.motionFaces()
        + spec.frames() * (24ull*spec.motionVertices() + hashBytes);
}

ContactWriter::ContactWriter(const Job& job)
{
    const auto& colliders = job.spec.physics.value().colliders;
    require(!colliders.empty() && job.colliderTriangles.size() == colliders.size(),
            "Missing contact triangles.");
    file.exceptions(std::ios::badbit | std::ios::failbit);
    file.open(job.directory/contactTemp, std::ios::binary);
    file.write(magic.data(), magic.size());
    for(std::size_t i = 0; i < colliders.size(); ++i)
    {
        const auto& c = colliders[i];
        const auto& faces = job.colliderTriangles[i];
        require(faces.size() == 3ull*c.faces && topologyHash(c.vertices,faces) == c.topologyHash,
                "Invalid output contact topology.");
        counts.push_back(c.vertices);
        file.write(reinterpret_cast<const char*>(faces.data()), 12ull*c.faces);
    }
}

void ContactWriter::append(const std::vector<ContactFrame>& bodies)
{
    hashes += frameHash(bodies,counts);
    for(const auto& body : bodies)
        for(auto* p : {&body.target,&body.observed})
            file.write(reinterpret_cast<const char*>(p->data()), p->size()*sizeof(float));
}

void ContactWriter::finish(Result& result, const Checkpoint& check)
{
    require(hashes.size() == hashBytes*result.spec.frames(), "Missing contact samples.");
    file.write(hashes.data(), hashes.size());
    file.close();
    result.contactIndexHash = indexHash(result,hashes);
    const auto path = result.directory/contactTemp;
    ContactCache verify(result,path,check);
    std::ifstream stream(path,std::ios::binary);
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream.seekg(verify.offset);
    for(std::size_t i = 0; i < hashes.size(); i += hashBytes)
    {
        if(check) check();
        auto bodies = readBodies(stream,counts);
        require(hashes.compare(i,hashBytes,frameHash(bodies,counts)) == 0,
                "Contact output verification failed.");
    }
}

ContactCache::ContactCache(const Result& result, const Checkpoint& check)
    : ContactCache(result, result.directory/contactFile, check)
{
}

ContactCache::ContactCache(const Result& result, const fs::path& path, const Checkpoint& check)
    : file(path), first(result.spec.start), last(result.spec.end)
{
    const auto& spec = result.spec;
    spec.validate();
    require(spec.hasMotion() && result.contactIndexHash.size() == hashBytes,
            "No contact surface recording in this version.");
    bytes = contactSize(spec);
    expectFile(file,bytes);
    std::ifstream stream(file,std::ios::binary);
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    auto header = magic;
    stream.read(header.data(),header.size());
    require(header == magic, "Unsupported contact surface format.");
    offset = header.size() + 12ull*spec.motionFaces();
    stride = 24ull*spec.motionVertices();
    hashes.resize(hashBytes*spec.frames());
    stream.seekg(offset + stride*spec.frames());
    stream.read(hashes.data(),hashes.size());
    require(indexHash(result,hashes) == result.contactIndexHash,
            "Wrong contact cache identity or checksum table.");
    stream.seekg(header.size());
    for(const auto& c : spec.physics->colliders)
    {
        if(check) check();
        auto& indices = faces.emplace_back(3ull*c.faces);
        stream.read(reinterpret_cast<char*>(indices.data()),12ull*c.faces);
        require(topologyHash(c.vertices,indices) == c.topologyHash, "Contact topology mismatch.");
        counts.push_back(c.vertices);
    }
}

std::vector<ContactFrame> ContactCache::read(int frame) const
{
    require(frame >= first && frame <= last, "Frame outside contact cache range.");
    const auto index = static_cast<std::uint64_t>(std::int64_t(frame) - first);
    expectFile(file,bytes);
    std::ifstream stream(file,std::ios::binary);
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream.seekg(offset + index*stride);
    auto bodies = readBodies(stream,counts);
    require(hashes.compare(index*hashBytes,hashBytes,frameHash(bodies,counts)) == 0,
            "Contact frame checksum mismatch.");
    return bodies;
}
}

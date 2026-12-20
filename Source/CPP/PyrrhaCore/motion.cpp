#include "motion.h"
#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
std::uint64_t stride(const Spec& spec)
{
    return 12ull * spec.motionVertices();
}

void expectSize(const fs::path& path, std::uint64_t size)
{
    if(!fs::is_regular_file(path) || fs::file_size(path) != size)
        throw std::runtime_error("Missing or truncated collider data: " + path.filename().u8string());
}

void validateTopology(const Job& job)
{
    const auto& colliders = job.spec.physics->colliders;
    if(job.colliderTriangles.size() != colliders.size())
        throw std::invalid_argument("Missing collider topology");
    for(std::size_t i = 0; i < colliders.size(); ++i)
    {
        const auto& c = colliders[i];
        const auto& faces = job.colliderTriangles[i];
        if(faces.size() != c.faces*3ull || topologyHash(c.vertices, faces) != c.topologyHash)
            throw std::invalid_argument("Topology mismatch on collider " + c.id);
    }
}

void validateMotion(const Job& job, const Positions& points, std::uint64_t sample)
{
    if(points.size() != job.spec.motionVertices()*3ull)
        throw std::invalid_argument("Wrong number of moving points");
    if(!std::all_of(points.begin(), points.end(), [](float v) { return std::isfinite(v); }))
        throw std::invalid_argument("Non-finite collider position at step " + std::to_string(sample));
    if(sample != 0) return;
    auto first = points.begin();
    for(std::size_t i = 0; i < job.colliderTriangles.size(); ++i)
    {
        const auto& c = job.spec.physics->colliders[i];
        auto last = first + c.vertices*3ull;
        try { validateSurface(Positions(first, last), job.colliderTriangles[i]); }
        catch(const std::exception& e)
        {
            throw std::invalid_argument("Collider " + c.id + ": " + e.what());
        }
        first = last;
    }
}

std::string combine(const std::string& cloth, const std::string& motion)
{
    Digest hash;
    hash.update(cloth.data(), cloth.size());
    hash.update(motion.data(), motion.size());
    return hash.finish();
}
}

bool Spec::hasMotion() const { return physics && !physics->colliders.empty(); }
std::uint64_t Spec::motionSamples() const
{
    return hasMotion() ? stepSamples() : 0;
}

std::uint32_t Spec::motionVertices() const
{
    std::uint64_t n = 0;
    if(physics) for(auto& c : physics->colliders) n += c.vertices;
    if(n > 10000000) throw std::invalid_argument("Too many collider points");
    return static_cast<std::uint32_t>(n);
}

std::uint32_t Spec::motionFaces() const
{
    std::uint64_t n = 0;
    if(physics) for(auto& c : physics->colliders) n += c.faces;
    if(n > 30000000) throw std::invalid_argument("Too many collider faces");
    return static_cast<std::uint32_t>(n);
}

MotionWriter::MotionWriter(const Job& job) { validateTopology(job); }

void MotionWriter::open(const Job& job)
{
    std::ofstream indices(job.directory / colliderFile, std::ios::binary);
    indices.exceptions(std::ios::failbit | std::ios::badbit);
    for(auto& faces : job.colliderTriangles)
        indices.write(reinterpret_cast<const char*>(faces.data()), faces.size()*sizeof(std::uint32_t));
    indices.close();
    stream.exceptions(std::ios::failbit | std::ios::badbit);
    stream.open(job.directory / motionFile, std::ios::binary);
}

void MotionWriter::append(const Job& job, const Positions& points)
{
    if(written >= job.spec.motionSamples()) throw std::runtime_error("Too many collider samples");
    validateMotion(job, points, written);
    if(stream.is_open())
        stream.write(reinterpret_cast<const char*>(points.data()), stride(job.spec));
    digest.update(points.data(), stride(job.spec));
    ++written;
}

std::string MotionWriter::finish(const Job& job, const std::string& clothHash)
{
    if(written != job.spec.motionSamples()) throw std::runtime_error("Incomplete collider capture");
    if(stream.is_open())
    {
        stream.close();
        expectSize(job.directory / motionFile, written * stride(job.spec));
        expectSize(job.directory / colliderFile, 12ull * job.spec.motionFaces());
    }
    return combine(clothHash, digest.finish());
}

std::string verifyMotion(Job& job, const std::string& clothHash, const Checkpoint& check)
{
    const auto& spec = job.spec;
    expectSize(job.directory / colliderFile, 12ull * spec.motionFaces());
    expectSize(job.directory / motionFile, spec.motionSamples() * stride(spec));
    std::ifstream faces(job.directory / colliderFile, std::ios::binary);
    for(const auto& collider : spec.physics->colliders)
    {
        if(check) check();
        auto& indices = job.colliderTriangles.emplace_back(3ull * collider.faces);
        if(!faces.read(reinterpret_cast<char*>(indices.data()), 12ull * collider.faces))
            throw std::runtime_error("Incomplete collider triangles");
    }
    MotionWriter verify(job);
    Positions sample(spec.motionVertices()*3ull);
    std::ifstream data(job.directory / motionFile, std::ios::binary);
    for(std::uint64_t i = 0; i < spec.motionSamples(); ++i)
    {
        if(check) check();
        if(!data.read(reinterpret_cast<char*>(sample.data()), stride(spec)))
            throw std::runtime_error("Incomplete collider positions");
        verify.append(job, sample);
    }
    return verify.finish(job, clothHash);
}

Positions motionSample(const Job& job, std::uint64_t index)
{
    if(index >= job.spec.motionSamples()) throw std::invalid_argument("Motion step outside capture");
    auto path = job.directory / motionFile;
    auto bytes = stride(job.spec);
    expectSize(path, job.spec.motionSamples() * bytes);
    std::ifstream stream(path, std::ios::binary);
    Positions sample(job.spec.motionVertices()*3ull);
    stream.seekg(static_cast<std::streamoff>(index*bytes));
    if(!stream.read(reinterpret_cast<char*>(sample.data()), bytes))
        throw std::runtime_error("Cannot read collider positions");
    return sample;
}
}

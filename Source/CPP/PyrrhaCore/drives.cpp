#include "drive_io.h"

#include <algorithm>
#include <stdexcept>

namespace pyrrha
{
namespace
{
void require(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

void mapSizes(const Job& job)
{
    const auto bytes = 4ull * job.spec.drivePoints();
    require(fs::file_size(job.directory / driveIndexFile) == bytes, "Wrong drive index file size");
    require(fs::file_size(job.directory / weightFile) == bytes, "Wrong drive weight file size");
}

void animationSizes(const Job& job)
{
    const auto& spec = job.spec;
    require(fs::file_size(job.directory / strengthFile)
            == 4ull * spec.stepSamples() * spec.physics->drives.size(), "Wrong strength file size");
    require(fs::file_size(job.directory / targetFile)
            == 12ull * spec.stepSamples() * spec.drivePoints(), "Wrong target file size");
    if(auto n = spec.slidePoints())
        require(fs::file_size(job.directory / normalFile) == 12ull * spec.stepSamples() * n,
                "Wrong slide normal file size");
}

template<class T>
void readArray(std::ifstream& in, std::vector<T>& values, std::size_t size)
{
    values.resize(size);
    if(!in.read(reinterpret_cast<char*>(values.data()), sizeof(T) * size))
        throw std::runtime_error("Incomplete drive data");
}

template<class T>
void writeArray(std::ofstream& out, const std::vector<T>& data)
{
    out.write(reinterpret_cast<const char*>(data.data()), data.size() * sizeof(T));
}

template<class T>
void writeMap(const fs::path& path, const std::vector<T>& data)
{
    std::ofstream out(path, std::ios::binary);
    out.exceptions(std::ios::failbit | std::ios::badbit);
    writeArray(out, data);
    out.close();
}
}

bool Spec::hasDrives() const { return physics && !physics->drives.empty(); }

std::uint32_t Spec::drivePoints() const
{
    std::uint64_t n = 0;
    if(physics) for(const auto& channel : physics->drives) n += channel.points;
    require(n <= 10000000, "Too many driven points");
    return static_cast<std::uint32_t>(n);
}

std::uint32_t Spec::slidePoints() const
{
    std::uint64_t n = 0;
    if(physics) for(const auto& channel : physics->drives)
        if(channel.usesNormal()) n += channel.points;
    require(n <= 10000000, "Too many sliding points");
    return static_cast<std::uint32_t>(n);
}

std::uint64_t Spec::stepSamples() const
{
    return physics ? (frames() - 1) * physics->substeps + 1 : 0;
}

DriveWriter::DriveWriter(const Job& job)
{
    const auto& map = job.driveMap;
    auto n = job.spec.drivePoints();
    require(map.vertices.size() == n && map.weights.size() == n, "Invalid drive map dimensions");
    std::size_t i = 0;
    for(const auto& channel : job.spec.physics->drives)
    {
        for(std::uint32_t k = 0; k < channel.points; ++k, ++i)
        {
            require(map.vertices[i] < job.spec.vertices && (!k || map.vertices[i] > map.vertices[i-1]),
                    "Drive map indices must be unique, sorted and in range");
            require(map.weights[i] > 0 && map.weights[i] <= 1, "Sparse drive weights must be in (0,1]");
        }
    }
    digest.update(map.vertices.data(), n * sizeof(std::uint32_t));
    digest.update(map.weights.data(), n * sizeof(float));
}

void DriveWriter::open(const Job& job)
{
    writeMap(job.directory / driveIndexFile, job.driveMap.vertices);
    writeMap(job.directory / weightFile, job.driveMap.weights);
    strengths.exceptions(std::ios::badbit | std::ios::failbit);
    targets.exceptions(std::ios::badbit | std::ios::failbit);
    strengths.open(job.directory / strengthFile, std::ios::binary);
    targets.open(job.directory / targetFile, std::ios::binary);
    if(job.spec.slidePoints())
    {
        normals.exceptions(std::ios::badbit | std::ios::failbit);
        normals.open(job.directory / normalFile, std::ios::binary);
    }
}

std::array<double, 3> slideNormal(const DriveSample& sample, std::size_t index)
{
    const auto& n = sample.normals;
    std::array<double, 3> v{n.at(3*index), n.at(3*index+1), n.at(3*index+2)};
    const double length = std::sqrt(v[0]*v[0] + v[1]*v[1] + v[2]*v[2]);
    require(std::abs(length - 1) < 1e-5, "Expected a unit surface normal");
    for(auto& x : v) x /= length;
    return v;
}

void DriveWriter::append(const Spec& spec, const DriveSample& sample)
{
    require(count < spec.stepSamples(), "Too many drive samples");
    require(sample.strengths.size() == spec.physics->drives.size()
            && sample.targets.size() == 3ull * spec.drivePoints()
            && sample.normals.size() == 3ull * spec.slidePoints(), "Invalid drive sample dimensions");
    for(std::size_t i = 0; i < sample.normals.size()/3; ++i) slideNormal(sample, i);
    for(float s : sample.strengths) require(s >= 0 && s <= 1, "Drive strengths must be in [0,1]");
    for(float x : sample.targets) require(std::isfinite(x), "Invalid drive target");
    if(strengths.is_open())
    {
        writeArray(strengths, sample.strengths);
        writeArray(targets, sample.targets);
        if(normals.is_open()) writeArray(normals, sample.normals);
    }
    digest.update(sample.strengths.data(), sizeof(float) * sample.strengths.size());
    digest.update(sample.targets.data(), sizeof(float) * sample.targets.size());
    if(!sample.normals.empty()) digest.update(sample.normals.data(), sizeof(float) * sample.normals.size());
    ++count;
}

std::string DriveWriter::finish(const Job& job, const std::string& baseHash)
{
    require(count == job.spec.stepSamples(), "Incomplete drive capture");
    if(strengths.is_open())
    {
        strengths.close();
        targets.close();
        if(normals.is_open()) normals.close();
        mapSizes(job);
        animationSizes(job);
    }
    Digest combined;
    combined.update(baseHash.data(), baseHash.size());
    auto driveHash = digest.finish();
    combined.update(driveHash.data(), driveHash.size());
    return combined.finish();
}

DriveReader::DriveReader(const Job& job)
    : channels(job.spec.physics.value().drives.size()), points(job.spec.drivePoints()), slides(job.spec.slidePoints()),
      total(job.spec.stepSamples())
{
    require(job.spec.hasDrives(), "Expected drive channels");
    animationSizes(job);
    if(slides) normals.open(job.directory / normalFile, std::ios::binary);
    strengths.open(job.directory / strengthFile, std::ios::binary);
    targets.open(job.directory / targetFile, std::ios::binary);
}

void DriveReader::read(std::uint64_t index, DriveSample& output)
{
    require(index == next && index < total, "Read drive samples in time order");
    readArray(strengths, output.strengths, channels);
    readArray(targets, output.targets, 3 * points);
    if(slides) readArray(normals, output.normals, 3 * slides);
    else output.normals.clear();
    ++next;
}

std::string verifyDrives(Job& job, const std::string& baseHash, const Checkpoint& check)
{
    mapSizes(job);
    DriveReader input(job);
    auto n = job.spec.drivePoints();
    std::ifstream indices(job.directory / driveIndexFile, std::ios::binary);
    std::ifstream weights(job.directory / weightFile, std::ios::binary);
    readArray(indices, job.driveMap.vertices, n);
    readArray(weights, job.driveMap.weights, n);
    DriveWriter verify(job);
    DriveSample sample;
    for(std::uint64_t i = 0; i < job.spec.stepSamples(); ++i)
    {
        if(check) check();
        input.read(i, sample);
        verify.append(job.spec, sample);
    }
    return verify.finish(job, baseHash);
}

void DriveField::ignoreFixed(const Indices& fixed)
{
    for(auto v : fixed) points.at(v) = Goal{};
    if(!fixed.empty())
        for(auto& s : slides)
            if(std::binary_search(fixed.begin(), fixed.end(), s.vertex)) s.influence = 0;
}

void accumulateGoals(const Job& job, const DriveSample& sample, DriveField& goals)
{
    const auto& map = job.driveMap;
    std::size_t i = 0, normal = 0;
    for(std::size_t c = 0; c < job.spec.physics->drives.size(); ++c)
    {
        const auto& channel = job.spec.physics->drives[c];
        const double strength = sample.strengths.at(c);
        for(std::size_t k = 0; k < channel.points; ++k, ++i)
        {
            const auto vertex = map.vertices.at(i);
            auto& goal = goals.points.at(vertex);
            const auto& xyz = sample.targets;
            const std::array<double, 3> target{xyz.at(3*i), xyz.at(3*i+1), xyz.at(3*i+2)};
            if(channel.usesNormal())
                goals.slides.push_back({vertex, map.weights.at(i) * strength, channel.slideRadius,
                                        target, slideNormal(sample, normal++), channel.kind == "hold"});
            else goal.add(map.weights.at(i), strength, target, channel.grabStiffness);
        }
    }
}
}

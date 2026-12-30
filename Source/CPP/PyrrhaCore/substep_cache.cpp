#include "substep_io.h"
#include "digest.h"

#include <algorithm>
#include <cmath>
#include <memory>
#include <stdexcept>
#include <string_view>

namespace pyrrha
{
namespace
{
// Each interval contains just the interior poses, then one checksum per
// pose. A table at EOF binds each interval to the full-frame result. A
// random read needs the table, one interval's checksums and one mesh.
using Count = std::uint64_t;
constexpr std::string_view magic = "PYRSUB01";
constexpr Count width = 64;

void require(bool value, const char* message)
{
    if(!value) throw std::runtime_error(message);
}

Count interior(const Spec& s)
{
    require(s.physics && s.physics->substeps > 1 && s.frames() > 1,
            "Substep playback requires a physical job with at least two substeps per frame.");
    return s.physics->substeps - 1;
}

Count intervalBytes(const Spec& s) { return interior(s) * (s.frameBytes() + width); }

std::string digest(const void* data, std::size_t size)
{
    Digest d;
    d.update(data, size);
    return d.finish();
}

std::string signature(const Result& r, const std::string& table)
{
    Digest d;
    d.update(magic.data(), magic.size());
    for(auto field : {&r.spec.jobId, &r.spec.clothId, &r.topologyHash, &r.inputHash, &r.outputHash})
    {
        const Count size = field->size();
        d.update(&size, sizeof(size));
        d.update(field->data(), size);
    }
    const auto& s = r.spec;
    d.update(&s.start, sizeof(s.start));
    d.update(&s.end, sizeof(s.end));
    d.update(&s.fps, sizeof(s.fps));
    d.update(&s.vertices, sizeof(s.vertices));
    d.update(&s.physics->substeps, sizeof(s.physics->substeps));
    d.update(table.data(), table.size());
    return d.finish();
}

class Reader
{
    std::ifstream stream;
    std::string table;
    const Spec& spec;

    std::string readText(Count size)
    {
        std::string text(size, '\0');
        require(bool(stream.read(text.data(), size)), "Cannot read complete substep index.");
        return text;
    }

    Positions pose()
    {
        Positions points(3ull * spec.vertices);
        require(bool(stream.read(reinterpret_cast<char*>(points.data()), spec.frameBytes())),
                "Cannot read complete substep positions.");
        require(std::all_of(points.begin(), points.end(), [](float x){ return std::isfinite(x); }),
                "Non-finite substep coordinates.");
        return points;
    }

    void verify(Count interval, const std::string& hashes) const
    {
        require(table.compare(interval * width, width, digest(hashes.data(), hashes.size())) == 0,
                "Substep interval checksum mismatch.");
    }

public:
    Reader(const Result& r, const char* name) : spec(r.spec)
    {
        const auto file = r.directory / name;
        require(fs::is_regular_file(file) && fs::file_size(file) == substepSize(spec)
                && fs::canonical(file) == fs::canonical(r.directory) / name,
                "Invalid or missing substep cache.");
        stream.open(file, std::ios::binary);
        require(stream.good(), "Cannot open substep recording.");
        require(readText(magic.size()) == magic, "Invalid substep header.");
        stream.seekg(magic.size() + (spec.frames() - 1) * intervalBytes(spec));
        table = readText((spec.frames() - 1) * width);
        require(signature(r, table) == r.substepIndexHash, "Substep index checksum mismatch.");
    }

    void verifyAll(const Checkpoint& check)
    {
        stream.seekg(magic.size());
        for(Count i = 0; i < spec.frames() - 1; ++i)
        {
            std::string hashes;
            for(Count j = 0; j < interior(spec); ++j)
            {
                if(check) check();
                const auto points = pose();
                hashes += digest(points.data(), spec.frameBytes());
            }
            require(hashes == readText(hashes.size()), "Substep data checksum mismatch.");
            verify(i, hashes);
        }
    }

    Positions read(Count interval, Count offset)
    {
        require(interval < spec.frames() - 1 && offset < interior(spec), "Outside substep cache.");
        const Count start = magic.size() + interval * intervalBytes(spec);
        stream.seekg(start + interior(spec) * spec.frameBytes());
        auto hashes = readText(interior(spec) * width);
        verify(interval, hashes);
        stream.seekg(start + offset * spec.frameBytes());
        auto points = pose();
        require(hashes.compare(offset * width, width, digest(points.data(), spec.frameBytes())) == 0,
                "Substep data checksum mismatch.");
        return points;
    }
};
}

std::uint64_t substepSize(const Spec& spec)
{
    // Validated specs allow at most 1M frames, 128 steps and 10M vertices.
    return magic.size() + (spec.frames() - 1) * (intervalBytes(spec) + width);
}

SubstepWriter::SubstepWriter(const Job& job)
{
    const auto size = substepSize(job.spec);
    const auto available = fs::space(job.directory).available;
    require(available >= size + job.spec.bytes(), "Insufficient space for substep recording.");
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream.open(job.directory / substepTemp, std::ios::binary);
    stream.write(magic.data(), magic.size());
}

void SubstepWriter::expectFrame(std::size_t frame) const
{
    require(hashes.empty() && index.size() == frame * width, "Incomplete substeps before output frame.");
}

void SubstepWriter::append(const Result& result, Count step, const Positions& points)
{
    const auto& s = result.spec;
    const Count n = s.physics->substeps;
    const Count frame = result.frameHashes.size();
    require(frame > 0 && frame < s.frames() && index.size() == (frame - 1) * width
            && step == (frame - 1) * n + hashes.size() / width + 1, "Out-of-order substep sample.");
    stream.write(reinterpret_cast<const char*>(points.data()), s.frameBytes());
    hashes += digest(points.data(), s.frameBytes());
    if(hashes.size() == (n - 1) * width)
    {
        stream.write(hashes.data(), hashes.size());
        index += digest(hashes.data(), hashes.size());
        hashes.clear();
    }
}

void SubstepWriter::finish(Result& result, const Checkpoint& check)
{
    expectFrame(result.spec.frames() - 1);
    stream.write(index.data(), index.size());
    stream.close();
    result.substepIndexHash = signature(result, index);
    Reader(result, substepTemp).verifyAll(check);
}

void verifySubsteps(const Result& result, const Checkpoint& check)
{
    Reader(result, substepFile).verifyAll(check);
}

RecordedReader recordedReader(const Result& result, int rate)
{
    if(rate == 1)
        return [&result](int frame, int) { return outputFrame(result, frame); };
    const auto& s = result.spec;
    require(rate > 1 && !result.substepIndexHash.empty() && s.physics && s.physics->substeps % rate == 0,
            "The requested samples are not on the recorded grid.");
    // Read and authenticate the interval table once for the entire comparison.
    auto reader = std::make_shared<Reader>(result, substepFile);
    const int stride = s.physics->substeps / rate;
    return [&result, reader, stride, rate](int frame, int offset) {
        if(offset == 0) return outputFrame(result, frame);
        require(frame >= result.spec.start && frame < result.spec.end && offset > 0 && offset < rate,
                "Outside recorded sample range.");
        return reader->read(static_cast<Count>(frame - result.spec.start), offset * stride - 1);
    };
}

double outputSampleTime(const Result& result, double time)
{
    const auto& s = result.spec;
    const auto frame = std::floor(time + 1.e-9);
    require(std::isfinite(frame) && frame >= s.start && frame <= s.end, "Outside cached range.");
    if(result.substepIndexHash.empty() || frame == s.end) return frame;
    // Exact Maya sample times can round just below the requested substep.
    const double n = static_cast<double>(interior(s) + 1);
    return frame + std::floor(std::max(0., time - frame + 1.e-9) * n) / n;
}

Positions outputSample(const Result& result, double time)
{
    const auto sample = outputSampleTime(result, time);
    const double frame = std::floor(sample);
    if(frame == sample) return outputFrame(result, static_cast<int>(frame));
    const auto step = std::llround((sample - frame) * result.spec.physics->substeps);
    return Reader(result, substepFile).read(static_cast<Count>(frame - result.spec.start), step - 1);
}
}

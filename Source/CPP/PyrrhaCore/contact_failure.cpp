#include <pyrrha/contact_failure.h>
#include "digest.h"
#include "contact_io.h"

#include <nlohmann/json.hpp>
#include <windows.h>

#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <fstream>
#include <limits>
#include <stdexcept>

namespace pyrrha
{
std::string contactError(const Job& job, int step, std::size_t index, const ContactMeasurement& sample)
{
    const auto& p = job.spec.physics.value();
    auto message = "Collider " + p.colliders.at(index).id + ", step " + std::to_string(step) + " (frame " +
                   std::to_string(job.spec.start + double(step) / p.substeps) + "): ";
    if (sample.missed())
        return message + "tracking error " + std::to_string(1000 * sample.tracking.distance) +
               " mm at vertex " + std::to_string(sample.tracking.vertex) +
               ". Increase drive strength or substeps, or check available space.";
    if (!sample.failed()) throw std::invalid_argument("No contact failure");
    const auto& nearest = sample.target.distance - sample.required <= sample.proxy.distance - sample.forProxy()
                              ? sample.target : sample.proxy;
    return message + "insufficient clearance at cloth face " + std::to_string(nearest.firstFace) +
           ", collider face " + std::to_string(nearest.secondFace) + ". Check target spacing and substeps.";
}

namespace
{
using Json = nlohmann::json;
constexpr char magic[] = "PYRFAIL1";
constexpr char filename[] = "contact-failure.bin";
constexpr std::uint32_t maxReport = 1u << 20;

void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

void checkStep(const Job& job, std::uint32_t step)
{
    require(job.spec.hasMotion() && step && step < job.spec.motionSamples() &&
                step <= std::numeric_limits<int>::max(),
            "Invalid contact failure sample");
}

void points(const Positions& xyz, std::uint32_t vertices)
{
    require(xyz.size() == 3ull * vertices &&
                std::all_of(xyz.begin(), xyz.end(), [](float v) { return std::isfinite(v); }),
            "Invalid contact failure geometry");
}

Json pairInfo(const Clearance& value, double gap)
{
    require(std::isfinite(value.distance), "Unmeasurable surface pair");
    return {{"clothFace", value.firstFace},
            {"colliderFace", value.secondFace},
            {"distanceMm", value.distance * 1000},
            {"marginMm", (value.distance - gap) * 1000}};
}

struct Description
{
    std::size_t index;
    std::string error, text;
};

Description describe(const Job& job, int step, const Positions& cloth,
                     const std::vector<ContactFrame>& frames, const Checkpoint& cancel,
                     std::vector<ContactMeasurement>* measurements = nullptr)
{
    checkStep(job, step);
    const auto& s = job.spec;
    const auto& p = s.physics.value();
    points(cloth, s.vertices);
    require(frames.size() == p.colliders.size() && frames.size() == job.colliderTriangles.size(),
            "Contact failure collider count changed");
    // Keep the rest partitions used by the solver. Equidistant triangles can
    // otherwise have a different witness when a tree is rebuilt in this pose.
    auto rest = inputFrame(job, p.restFrame);
    ContactSurface garment({rest, job.triangles}, p);
    garment.refit(cloth);
    const auto initial = motionSample(job, 0);
    const auto goal = motionSample(job, step);
    auto list = Json::array();
    std::size_t first = frames.size(), offset = 0;
    std::string error, reason;
    for (std::size_t i = 0; i < frames.size(); ++i)
    {
        if (cancel) cancel();
        const auto& c = p.colliders[i];
        const auto& b = frames[i];
        points(b.target, c.vertices);
        points(b.observed, c.vertices);
        const auto count = b.target.size();
        require(offset + count <= goal.size() && offset + count <= initial.size() &&
                    std::memcmp(b.target.data(), goal.data() + offset, count * sizeof(float)) == 0,
                "Animation sample differs from the rejected target");
        Positions base(initial.begin() + offset, initial.begin() + offset + count);
        offset += count;
        IndexedSurface body({base, job.colliderTriangles[i]});
        body.refit(b.observed);
        const auto proxy = garment.minimumMargin(body, c.radius);
        body.refit(b.target);
        const auto target = garment.minimumMargin(body, c.radius);
        const auto drift = trackingError(b.observed, b.target);
        const ContactMeasurement sample{drift, target.closest, proxy.closest, target.required, proxy.required};
        if (measurements) measurements->push_back(sample);
        if (first == frames.size() && sample.failed())
        {
            first = i;
            reason = sample.missed() ? "tracking" : "clearance";
            error = contactError(job, step, i, sample);
        }
        list.push_back({{"id", c.id},
                        {"vertices", c.vertices},
                        {"triangles", c.faces},
                        {"topologyHash", c.topologyHash},
                        {"radiusMm", c.radius * 1000},
                        {"requiredMm", target.required * 1000},
                        {"trackingMm", drift.distance * 1000},
                        {"trackingVertex", drift.vertex},
                        {"target", pairInfo(target.closest, target.required)},
                        {"proxy", pairInfo(proxy.closest, proxy.required)},
                        {"failed", sample.failed()}});
        if(p.secondMaterial) list.back()["proxyRequiredMm"] = proxy.required * 1000;
    }
    require(first < frames.size() && offset == goal.size(), "No rejected surface pair");
    Json report = {{"schemaVersion", 1},
                   {"jobId", s.jobId},
                   {"clothId", s.clothId},
                   {"inputHash", job.inputHash},
                   {"topologyHash", job.topologyHash},
                   {"vertices", s.vertices},
                   {"triangles", job.triangles.size() / 3},
                   {"startFrame", s.start},
                   {"endFrame", s.end},
                   {"fps", s.fps},
                   {"step", step},
                   {"substeps", p.substeps},
                   {"frame", s.start + double(step) / p.substeps},
                   {"thicknessMm", 1000 * p.thickness},
                   {"trackingLimitMm", contactTrackingLimit * 1000},
                   {"toleranceMm", contactTolerance * 1000},
                   {"colliders", std::move(list)},
                   {"failedIndex", first},
                   {"reason", reason},
                   {"message", error}};
    if(p.secondMaterial)
    {
        report["schemaVersion"] = 2;
        report["secondThicknessMm"] = p.secondMaterial->thickness * 1000;
        report["secondFaceBase"] = p.secondMaterial->faceBase;
    }
    return {first, error, report.dump()};
}

class StagedFile
{
    fs::path temp;
    HANDLE handle;
    Digest digest;
    bool published = false;

    void write(const char* bytes, std::size_t size)
    {
        while (size)
        {
            DWORD count = static_cast<DWORD>(std::min<std::size_t>(size, 1u << 20)), written = 0;
            require(WriteFile(handle, bytes, count, &written, nullptr) && written == count,
                    "Cannot write contact failure record");
            size -= count;
            bytes += count;
        }
    }

  public:
    explicit StagedFile(const fs::path& folder) : temp(folder / "contact-failure.part")
    {
        handle = CreateFileW(temp.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL,
                             nullptr);
        require(handle != INVALID_HANDLE_VALUE, "Cannot create contact failure record");
    }
    ~StagedFile()
    {
        if (handle != INVALID_HANDLE_VALUE) CloseHandle(handle);
        if (!published) DeleteFileW(temp.c_str());
    }
    StagedFile(const StagedFile&) = delete;
    StagedFile& operator=(const StagedFile&) = delete;

    void append(const void* bytes, std::size_t size)
    {
        digest.update(bytes, size);
        write(static_cast<const char*>(bytes), size);
    }

    void coordinates(const Positions& xyz) { append(xyz.data(), xyz.size() * sizeof(float)); }

    void finish(const fs::path& destination)
    {
        const auto hash = digest.finish();
        write(hash.data(), hash.size());
        require(FlushFileBuffers(handle), "Cannot flush contact failure record");
        require(CloseHandle(handle), "Cannot close contact failure record");
        handle = INVALID_HANDLE_VALUE;
        const auto folder = destination.parent_path();
        require(!fs::exists(folder / "result.json") && !fs::exists(folder / "cancel.request"),
                "No failure record for published or cancelled jobs");
        // Do not replace any pre-existing report.
        require(MoveFileExW(temp.c_str(), destination.c_str(), MOVEFILE_WRITE_THROUGH),
                "Cannot finalize contact failure record");
        published = true;
    }
};

class Reader
{
    std::ifstream file;
    Digest digest;
    Checkpoint cancel;

  public:
    Reader(const fs::path& path, const Checkpoint& check) : file(path, std::ios::binary), cancel(check)
    {
        file.exceptions(std::ios::failbit | std::ios::badbit);
    }
    void get(void* bytes, std::size_t count)
    {
        auto p = static_cast<char*>(bytes);
        while (count)
        {
            if (cancel) cancel();
            const auto size = std::min<std::size_t>(count, 1u << 20);
            file.read(p, static_cast<std::streamsize>(size));
            digest.update(p, size);
            count -= size;
            p += size;
        }
    }
    Positions positions(std::uint32_t n)
    {
        Positions result(3ull * n);
        get(result.data(), sizeof(float) * result.size());
        return result;
    }
    std::string verify()
    {
        std::string recorded(64, '\0');
        file.read(recorded.data(), 64);
        require(recorded == digest.finish() && file.rdbuf()->sgetc() == std::char_traits<char>::eof(),
                "Contact failure digest or length mismatch");
        return recorded;
    }
};

}

void verifyContactStatus(const fs::path& folder, const Spec& spec, std::uint32_t step,
                         const std::string& error)
{
    const auto path = folder / "status.json";
    const auto length = fs::file_size(path);
    require(length <= (1u << 16), "Invalid status size");
    std::ifstream file(path, std::ios::binary);
    std::string data(static_cast<std::size_t>(length), '\0');
    file.exceptions(std::ios::failbit | std::ios::badbit);
    file.read(data.data(), static_cast<std::streamsize>(data.size()));
    const auto expected = 1ull + (step - 1) / spec.physics->substeps;
    int fields = 0;
    const auto status = Json::parse(data, [&](int depth, Json::parse_event_t type, Json&) {
        require(depth <= 1, "Unexpected nested job state");
        if (type == Json::parse_event_t::key) ++fields;
        return true;
    });
    require(fields == 4 && status.is_object() && status.at("phase") == "failed" &&
                status.at("message") == error && status.at("completed").is_number_unsigned() &&
                status.at("completed") == expected && status.at("total").is_number_unsigned() &&
                status.at("total") == spec.frames(),
            "Expected the matching terminal contact failure");
}

bool saveContactFailure(const Job& job, int step, std::size_t index, const Positions& fabric,
                        const std::vector<ContactFrame>& bodies, const std::string& error) noexcept
try
{
    const auto path = job.directory / filename;
    if (job.directory.empty() || fs::exists(path) || fs::exists(job.directory / "result.json") ||
        fs::exists(job.directory / "cancel.request"))
        return false;
    const auto data = describe(job, step, fabric, bodies, {});
    if (index != data.index || error != data.error || data.text.size() > maxReport) return false;
    StagedFile binary(job.directory);
    const std::uint32_t position = static_cast<std::uint32_t>(step);
    const std::uint32_t length = static_cast<std::uint32_t>(data.text.size());
    binary.append(magic, 8);
    binary.append(&position, 4);
    binary.append(&length, 4);
    binary.append(data.text.data(), length);
    binary.coordinates(fabric);
    for (const auto& frame : bodies)
    {
        binary.coordinates(frame.target);
        binary.coordinates(frame.observed);
    }
    binary.finish(path);
    return true;
}
catch (...)
{
    return false;
}

ContactFailure readContactFailure(const fs::path& manifest, const Checkpoint& cancel)
{
    if (cancel) cancel();
    require(manifest.filename() == "job.json" && !fs::exists(manifest.parent_path() / "result.json"),
            "Expected an unpublished job manifest");
    auto job = loadJob(manifest, cancel);
    const auto path = job.directory / filename;
    Reader source(path, cancel);
    std::array<char, 8> code{};
    std::uint32_t step = 0, length = 0;
    source.get(code.data(), 8);
    source.get(&step, 4);
    source.get(&length, 4);
    checkStep(job, step);
    const auto bytes = 16ull + length + job.spec.frameBytes() + 24ull * job.spec.motionVertices() + 64;
    require(!std::memcmp(code.data(), magic, 8) && length > 0 && length <= maxReport &&
                fs::file_size(path) == bytes,
            "Unexpected contact failure format or size");
    ContactFailure result;
    result.report.resize(length);
    source.get(result.report.data(), length);
    result.fabric = source.positions(job.spec.vertices);
    for (const auto& c : job.spec.physics->colliders)
        result.bodies.push_back({source.positions(c.vertices), source.positions(c.vertices)});
    result.digest = source.verify();
    // Compare exact canonical bytes. Do not parse or trust on-disk metadata.
    const auto computed = describe(job, static_cast<int>(step), result.fabric, result.bodies, cancel, &result.measurements);
    require(computed.text == result.report, "Contact failure measurement or identity mismatch");
    verifyContactStatus(job.directory, job.spec, step, computed.error);
    result.thickness = job.spec.physics->thickness;
    if(const auto& b = job.spec.physics->secondMaterial)
    {
        result.secondFaceBase = b->faceBase;
        result.secondThickness = b->thickness;
    }
    result.selfContact = job.spec.physics->selfContact;
    result.triangles = std::move(job.triangles);
    result.colliderTriangles = std::move(job.colliderTriangles);
    require(!fs::exists(job.directory / "result.json"), "Unexpected published result");
    if (cancel) cancel();
    return result;
}
}

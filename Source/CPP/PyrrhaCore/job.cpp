#include <pyrrha/job.h>
#include <pyrrha/resolution.h>
#include <pyrrha/version.h>
#include "digest.h"
#include "motion.h"
#include "drive_io.h"
#include "contact_io.h"
#include "substep_io.h"
#include "layer_io.h"
#include "input_change.h"

#include <nlohmann/json.hpp>
#include <windows.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <limits>
#include <stdexcept>
#include <system_error>

namespace pyrrha
{
namespace
{
using Json = nlohmann::json;
using Count = std::uint64_t;
constexpr char trianglesFile[] = "input/triangles.bin";
constexpr char samplesFile[] = "input/samples.bin";
constexpr char outputFile[] = "output/positions.bin";
constexpr Count maxManifestBytes = 128ull << 20;

void require(bool condition, const char* message)
{
    if(!condition) throw std::runtime_error(message);
}

void require(bool condition, const std::string& message)
{
    if(!condition) throw std::runtime_error(message);
}

void checkpoint(const Checkpoint& check)
{
    if(check) check();
}

Count product(Count a, Count b)
{
    require(b != 0 && a <= std::numeric_limits<std::int64_t>::max() / b, "Invalid array size");
    return a * b;
}

std::string hashField(const Json& doc, const char* key)
{
    auto hash = doc.at(key).get<std::string>();
    require(hash.size() == 64 && hash.find_first_not_of("0123456789abcdef") == std::string::npos,
            std::string("Invalid SHA-256 for ") + key);
    return hash;
}

int integer(const Json& value)
{
    require(value.is_number_integer() && (value.is_number_unsigned()
            ? value.get<Count>() <= std::numeric_limits<int>::max()
            : value.get<std::int64_t>() >= std::numeric_limits<int>::min()
              && value.get<std::int64_t>() <= std::numeric_limits<int>::max()), "Expected an int32 field");
    return value.get<int>();
}

void checkFile(const fs::path& path, Count size)
{
    require(fs::is_regular_file(path) && fs::file_size(path) == size,
            "Missing or invalid file size: " + path.filename().u8string());
}

void publish(const fs::path& temp, const fs::path& target, bool replace = false)
{
    const DWORD flags = MOVEFILE_WRITE_THROUGH | (replace ? MOVEFILE_REPLACE_EXISTING : 0);
    for(int attempt = 0; ; ++attempt)
    {
        if(MoveFileExW(temp.c_str(), target.c_str(), flags)) return;
        auto code = GetLastError();
        if(!replace || attempt >= 5 || (code != ERROR_SHARING_VIOLATION && code != ERROR_ACCESS_DENIED))
            throw std::system_error(static_cast<int>(code), std::system_category(),
                                    "Publish " + target.filename().u8string());
        Sleep(10);
    }
}

std::ofstream openBinary(const fs::path& path)
{
    std::ofstream out(path, std::ios::binary | std::ios::trunc);
    require(out.good(), "Cannot create " + path.filename().u8string());
    out.exceptions(std::ios::badbit | std::ios::failbit);
    return out;
}

void writeJson(const fs::path& path, const Json& doc, bool replace = false,
               const Checkpoint& beforePublish = {})
{
    auto temp = path;
    temp += ".tmp";
    auto out = openBinary(temp);
    out << doc.dump(2, ' ', false, Json::error_handler_t::replace) << '\n';
    out.close();
    checkpoint(beforePublish);
    publish(temp, path, replace);
}

Json readJson(const fs::path& path, std::string* rawHash = nullptr)
{
    require(fs::is_regular_file(path), "Missing or oversized manifest");
    const auto size = fs::file_size(path);
    require(size <= maxManifestBytes, "Missing or oversized manifest");
    std::ifstream file(path, std::ios::binary);
    require(file.good(), "Cannot open manifest");
    const auto checkDepth = [](int depth, Json::parse_event_t, Json&) {
        require(depth < 32, "Manifest nesting too deep");
        return true;
    };
    if(!rawHash) return Json::parse(file, checkDepth);
    // Verify bytes from the very same read that supplied the parser.
    std::string data(static_cast<size_t>(size), '\0');
    file.read(data.data(), static_cast<std::streamsize>(size));
    require(file.good() && file.peek() == std::char_traits<char>::eof() && !file.bad(),
            "Changed result manifest");
    Digest hash;
    hash.update(data.data(), data.size());
    *rawHash = hash.finish();
    return Json::parse(data, checkDepth);
}

Json physicsInfo(const Physics& p)
{
    Json settings = {{"restFrame", p.restFrame}, {"initialState", "rest"}, {"initialVelocity", "zero"},
            {"fixedWorldVertices", p.fixed}, {"substeps", p.substeps}, {"gravityY", p.gravityY},
            {"material", {{"arealDensity", p.arealDensity}, {"thickness", p.thickness},
                          {"stretch", p.stretch}, {"shear", p.shear}, {"bending", p.bending}}}};
    if(p.secondMaterial)
    {
        const auto& b = *p.secondMaterial;
        settings["secondMaterial"] = {{"vertexBase", b.vertexBase}, {"faceBase", b.faceBase},
            {"arealDensity", b.arealDensity}, {"thickness", b.thickness},
            {"stretch", b.stretch}, {"shear", b.shear}, {"bending", b.bending}};
    }
    for(const auto& c : p.colliders)
        settings["colliders"].push_back({{"id", c.id}, {"vertexCount", c.vertices},
                                          {"faceCount", c.faces}, {"radius", c.radius},
                                          {"strength", c.strength}, {"topologyHash", c.topologyHash}});
    if(!p.legacy)
    {
        settings["selfContact"] = p.selfContact;
        settings["solver"] = {{"integrator","bdf1"},
                              {"linearRelativeTolerance",linearTolerance},
                              {"velocityTolerance",p.convergence()}};
        // Omit optional settings when disabled to preserve existing fingerprints.
        if(p.plasticity.enabled())
        {
            auto& flow = settings["material"]["bendPlasticity"];
            flow = {{"ratePerSecond", p.plasticity.rate},
                    {"yieldCurvaturePerMetre", p.plasticity.yieldCurvature},
                    {"maxAngleDegrees", p.plasticity.maxAngle}};
            if(p.plasticity.duration > 0) flow["durationSeconds"] = p.plasticity.duration;
        }
        if(p.preconditioner == Preconditioner::mas)
            settings["solver"]["femPreconditioner"] = "mas";
        if(p.velocityPrediction)
            settings["solver"]["velocityPrediction"] = true;
        if(p.initialization != Initialization::rest)
        {
            const char* mode = "contact-only";
            if(p.initialization == Initialization::sagFree) mode = "sag-free-v2";
            if(p.initialization == Initialization::laggedSagFree) mode = "sag-free-v1";
            settings["initialization"] = mode;
            settings["solver"]["animatedColliderStrainRate"] = p.animatedColliderStrainRate();
            settings["solver"]["newtonLimit"] = contactStartNewtonLimit;
        }
        else if(p.extendNewtonLimit)
            settings["solver"]["newtonLimit"] = extendedNewtonLimit;
        for(std::size_t i = 0; i < p.colliders.size(); ++i)
        {
            auto& item = settings["colliders"][i];
            item["friction"] = p.colliders[i].friction;
            if(p.colliders[i].secondFriction) item["secondFriction"] = *p.colliders[i].secondFriction;
            // Keep the canonical JSON and hashes of existing jobs unchanged.
            if(!p.colliders[i].selfContact) item["selfContact"] = false;
        }
    }
    if(!p.drives.empty())
    {
        settings["driveFrequencyRadPerSec"] = defaultDriveFrequency;
        for(const auto& d : p.drives)
        {
            Json channel = {{"id", d.id}, {"kind", d.kind},
                            {"bindFrame", d.bindFrame}, {"pointCount", d.points}};
            if(d.slideRadius > 0) channel["slideRadiusMetres"] = d.slideRadius;
            if(d.grabStiffness != 1) channel["grabStiffness"] = d.grabStiffness;
            settings["drives"].push_back(std::move(channel));
        }
    }
    for(const auto& s : p.stitches)
    {
        Json item = {{"id", s.id}, {"peer", s.peer}, {"a", s.a}, {"b", s.b},
            {"stiffnessNPerMetre", s.stiffness}, {"gapMetres", s.gap}, {"delayFrames", s.delayFrames},
            {"closeFrames", s.closeFrames}, {"zipFrames", s.zipFrames}, {"holdFrames", s.holdFrames}};
        if(!s.arcA.empty())
        {
            item["arcA"] = s.arcA;
            item["arcB"] = s.arcB;
        }
        settings["stitches"].push_back(std::move(item));
    }
    return settings;
}

Physics parsePhysics(const Json& block, int version)
{
    Physics p;
    p.legacy = version < 5;
    if(!p.legacy)
    {
        require(block.at("gravityY").is_number() && block.at("selfContact").is_boolean(),
                "Expected gravityY and a boolean selfContact");
        p.gravityY = block.at("gravityY").get<double>();
        p.selfContact = block.at("selfContact").get<bool>();
        p.strictConvergence = version == 10;
        if(version == 8 || (version == 10 && block.contains("initialization")))
        {
            const auto& mode = block.at("initialization");
            if(mode == "sag-free-v2") p.initialization = Initialization::sagFree;
            else if(mode == "sag-free-v1") p.initialization = Initialization::laggedSagFree;
            else if(mode == "contact-only") p.initialization = Initialization::contactOnly;
            else throw std::runtime_error("Unknown cloth initialization");
        }
        const auto& solver = block.at("solver");
        if(p.initialization == Initialization::rest && solver.contains("newtonLimit"))
        {
            require(!p.strictConvergence && integer(solver.at("newtonLimit")) == extendedNewtonLimit,
                    "Unsupported Newton limit for regular startup");
            p.extendNewtonLimit = true;
        }
        if(solver.contains("velocityPrediction"))
        {
            const auto& prediction = solver.at("velocityPrediction");
            require(prediction.is_boolean() && prediction.get<bool>(),
                    "Expected velocityPrediction to be true or absent");
            p.velocityPrediction = true;
        }
        if(version == 6 || (version >= 8 && solver.contains("femPreconditioner")))
        {
            require(solver.at("femPreconditioner") == "mas",
                    "Unsupported FEM preconditioner for this schema");
            p.preconditioner = Preconditioner::mas;
        }
    }
    p.restFrame = integer(block.at("restFrame"));
    p.substeps = integer(block.at("substeps"));
    const auto& material = block.at("material");
    p.arealDensity = material.at("arealDensity").get<double>();
    p.thickness = material.at("thickness").get<double>();
    p.stretch = material.at("stretch").get<double>();
    p.shear = material.at("shear").get<double>();
    p.bending = material.at("bending").get<double>();
    if(version == 9 || (version == 10 && block.contains("secondMaterial")))
    {
        const auto& b = block.at("secondMaterial");
        const int vertex = integer(b.at("vertexBase")), face = integer(b.at("faceBase"));
        require(vertex >= 3 && face > 0, "Invalid material boundary");
        p.secondMaterial = LayerMaterial{static_cast<std::uint32_t>(vertex), static_cast<std::uint32_t>(face),
            b.at("arealDensity").get<double>(), b.at("thickness").get<double>(), b.at("stretch").get<double>(),
            b.at("shear").get<double>(), b.at("bending").get<double>()};
    }
    if(material.contains("bendPlasticity"))
    {
        const auto& flow = material.at("bendPlasticity");
        const bool limited = flow.contains("durationSeconds");
        require(flow.is_object() && flow.size() == (limited ? 4u : 3u) && flow.at("ratePerSecond").is_number()
                && flow.at("yieldCurvaturePerMetre").is_number() && flow.at("maxAngleDegrees").is_number(),
                "Expected numeric bending plasticity settings");
        p.plasticity = {flow.at("ratePerSecond").get<double>(),
                        flow.at("yieldCurvaturePerMetre").get<double>(),
                        flow.at("maxAngleDegrees").get<double>()};
        if(limited)
        {
            const auto& duration = flow.at("durationSeconds");
            require(duration.is_number() && duration.get<double>() > 0, "Expected positive flow duration");
            p.plasticity.duration = duration.get<double>();
        }
        require(p.plasticity.enabled(), "Omit inactive bending plasticity");
    }
    const auto& fixed = block.at("fixedWorldVertices");
    require(fixed.is_array(), "Expected fixed vertex indices");
    for(const auto& id : fixed)
    {
        auto vertex = integer(id);
        require(vertex >= 0, "Negative fixed vertex");
        p.fixed.push_back(static_cast<std::uint32_t>(vertex));
    }
    if(block.contains("colliders"))
    {
        const auto& colliders = block.at("colliders");
        require(colliders.is_array() && colliders.size() <= 128, "Expected at most 128 colliders");
        for(const auto& item : colliders)
        {
            auto& c = p.colliders.emplace_back();
            c.id = item.at("id").get<std::string>();
            c.vertices = static_cast<std::uint32_t>(integer(item.at("vertexCount")));
            c.faces = static_cast<std::uint32_t>(integer(item.at("faceCount")));
            c.radius = item.at("radius").get<double>();
            c.strength = item.at("strength").get<double>();
            if(!p.legacy)
            {
                require(item.at("friction").is_number(), "Expected numeric collider friction");
                c.friction = item.at("friction").get<double>();
                if(item.contains("secondFriction"))
                {
                    require(item.at("secondFriction").is_number(), "Expected numeric second contact friction");
                    c.secondFriction = item.at("secondFriction").get<double>();
                }
                if(item.contains("selfContact"))
                {
                    require(item.at("selfContact").is_boolean(), "Expected boolean collider selfContact");
                    c.selfContact = item.at("selfContact").get<bool>();
                }
            }
            c.topologyHash = hashField(item, "topologyHash");
        }
    }
    if(block.contains("drives"))
    {
        const auto& drives = block.at("drives");
        require(drives.is_array() && !drives.empty() && drives.size() <= 256, "Invalid drive channels");
        for(const auto& item : drives)
        {
            auto& d = p.drives.emplace_back();
            d.id = item.at("id").get<std::string>();
            d.kind = item.at("kind").get<std::string>();
            d.bindFrame = item.at("bindFrame").get<double>();
            d.points = static_cast<std::uint32_t>(integer(item.at("pointCount")));
            if(item.contains("grabStiffness"))
            {
                const auto& scale = item.at("grabStiffness");
                require(scale.is_number(), "Expected numeric grab stiffness");
                d.grabStiffness = scale.get<double>();
            }
            if(item.contains("slideRadiusMetres"))
            {
                const auto& r = item.at("slideRadiusMetres");
                require(r.is_number() && r.get<double>() > 0, "Expected positive surface slide radius");
                d.slideRadius = r.get<double>();
            }
        }
    }
    if(block.contains("stitches"))
    {
        const auto& stitches = block.at("stitches");
        require(!p.legacy && stitches.is_array() && !stitches.empty() && stitches.size() <= 4096,
                "Invalid stitch list");
        for(const auto& item : stitches)
        {
            auto& s = p.stitches.emplace_back();
            s.id = item.at("id").get<std::string>();
            s.peer = item.at("peer").get<std::string>();
            auto indices = [&](const char* key, Indices& ids)
            {
                const auto& side = item.at(key);
                require(side.is_array() && side.size() <= 250000, "Invalid stitch vertices");
                ids.reserve(side.size());
                for(const auto& v : side)
                {
                    const int index = integer(v);
                    require(index >= 0, "Negative stitch vertex");
                    ids.push_back(static_cast<std::uint32_t>(index));
                }
            };
            indices("a", s.a);
            indices("b", s.b);
            if(item.contains("arcA") || item.contains("arcB"))
            {
                indices("arcA", s.arcA);
                indices("arcB", s.arcB);
            }
            s.stiffness = item.at("stiffnessNPerMetre").get<double>();
            s.gap = item.at("gapMetres").get<double>();
            s.delayFrames = integer(item.at("delayFrames"));
            s.closeFrames = integer(item.at("closeFrames"));
            s.zipFrames = integer(item.at("zipFrames"));
            s.holdFrames = integer(item.at("holdFrames"));
        }
    }
    require(physicsInfo(p) == block, "Unknown or unsupported physics settings");
    return p;
}

int schema(const Spec& s)
{
    if(s.physics && s.physics->strictConvergence) return 10;
    if(s.physics && s.physics->secondMaterial) return 9;
    if(s.physics && s.physics->initialization != Initialization::rest) return 8;
    if(s.physics && !s.physics->legacy)
        return s.physics->preconditioner == Preconditioner::mas ? 6 : 5;
    if(s.hasDrives()) return 4;
    if(s.hasMotion()) return 3;
    return s.physics ? 2 : 1;
}

Json common(const Spec& s, const std::string& topology, const std::string& input)
{
    Json doc = {{"schemaVersion", schema(s)}, {"jobId", s.jobId}, {"clothId", s.clothId},
            {"backend", s.backend}, {"toolVersion", version()}, {"startFrame", s.start},
            {"endFrame", s.end}, {"fps", s.fps}, {"vertexCount", s.vertices},
            {"space", "world"}, {"units", "m"}, {"upAxis", "Y"}, {"byteOrder", "little"},
            {"topologyHash", topology}, {"inputHash", input}};
    if(s.physics) doc["physics"] = physicsInfo(*s.physics);
    return doc;
}

Spec parseSpec(const Json& doc, int version)
{
    require((version >= 1 && version <= 6) || (version >= 8 && version <= 10), "Unsupported schemaVersion");
    require(doc.contains("physics") == (version >= 2), "Wrong schema for physics input");
    require(doc.at("space") == "world" && doc.at("units") == "m" && doc.at("upAxis") == "Y"
            && doc.at("byteOrder") == "little", "Unsupported coordinate or byte convention");
    require(doc.at("toolVersion").is_string() && doc.at("fps").is_number(), "Missing version or fps");
    Spec s;
    s.jobId = doc.at("jobId").get<std::string>();
    s.clothId = doc.at("clothId").get<std::string>();
    s.backend = doc.at("backend").get<std::string>();
    if(version >= 2) s.physics = parsePhysics(doc.at("physics"), version);
    require(schema(s) == version, "Wrong schema for physics streams");
    s.start = integer(doc.at("startFrame"));
    s.end = integer(doc.at("endFrame"));
    s.fps = doc.at("fps").get<double>();
    auto count = integer(doc.at("vertexCount"));
    require(count > 0, "Invalid vertexCount");
    s.vertices = static_cast<std::uint32_t>(count);
    s.validate();
    return s;
}

Json arrayInfo(const char* path, const char* type, std::initializer_list<Count> shape, Count bytes)
{
    return {{"path", path}, {"type", type}, {"shape", std::vector<Count>(shape)}, {"bytes", bytes}};
}

Json positionsInfo(const Spec& s, const char* path)
{
    return arrayInfo(path, "float32", {s.frames(), s.vertices, 3}, s.bytes());
}

Json trianglesInfo(Count count)
{
    return arrayInfo(trianglesFile, "uint32", {count, 3}, product(count, 12));
}

Json motionInfo(const Spec& s)
{
    return arrayInfo(motionFile, "float32", {s.motionSamples(), s.motionVertices(), 3},
                     product(product(s.motionSamples(), s.motionVertices()), 12));
}

Json colliderInfo(const Spec& s)
{
    return arrayInfo(colliderFile, "uint32", {s.motionFaces(), 3}, product(s.motionFaces(), 12));
}

Json driveInfo(const Spec& s)
{
    auto n = s.drivePoints();
    auto steps = s.stepSamples();
    auto channels = s.physics->drives.size();
    Json streams = {
            {"indices", arrayInfo(driveIndexFile, "uint32", {n}, product(n, 4))},
            {"weights", arrayInfo(weightFile, "float32", {n}, product(n, 4))},
            {"strengths", arrayInfo(strengthFile, "float32", {steps, channels},
                                    product(product(steps, channels), 4))},
            {"targets", arrayInfo(targetFile, "float32", {steps, n, 3},
                                  product(product(steps, n), 12))}};
    if(auto count = s.slidePoints())
        streams["slideNormals"] = arrayInfo(normalFile, "float32", {steps, count, 3},
                                             product(product(steps, count), 12));
    return streams;
}

void validateArray(const Json& value, const Json& expected)
{
    require(value == expected && value.at("bytes").is_number_unsigned()
            && std::all_of(value.at("shape").begin(), value.at("shape").end(),
                           [](const Json& n) { return n.is_number_unsigned(); }),
            "Invalid array declaration for " + expected.at("path").get<std::string>());
}

void validatePoints(const Positions& points, const Spec& s)
{
    require(points.size() == 3ull * s.vertices, "Wrong number of coordinates");
    for(auto v : points) require(std::isfinite(v), "Non-finite vertex coordinate");
}

void readBytes(std::ifstream& file, void* bytes, Count count)
{
    require(static_cast<bool>(file.read(static_cast<char*>(bytes), static_cast<std::streamsize>(count))),
            "Cannot read complete array");
}

Positions readFrame(const fs::path& path, const Spec& s, int frame)
{
    require(frame >= s.start && frame <= s.end, "Frame outside cache range");
    const Count index = static_cast<std::int64_t>(frame) - s.start;
    checkFile(path, s.bytes());
    std::ifstream file(path, std::ios::binary);
    file.seekg(static_cast<std::streamoff>(index * s.frameBytes()));
    Positions points(3ull * s.vertices);
    readBytes(file, points.data(), s.frameBytes());
    validatePoints(points, s);
    return points;
}

void hashSpec(Digest& digest, const Spec& spec, const std::string& topology)
{
    digest.update(spec.backend.c_str(), spec.backend.size() + 1);
    digest.update(&spec.start, sizeof spec.start);
    digest.update(&spec.end, sizeof spec.end);
    digest.update(&spec.fps, sizeof spec.fps);
    digest.update(topology.data(), topology.size());
    if(spec.physics)
    {
        const auto settings = physicsInfo(*spec.physics).dump();
        digest.update(settings.c_str(), settings.size() + 1);
    }
}

std::string frameHash(const Positions& points)
{
    Digest digest;
    digest.update(points.data(), points.size() * sizeof(float));
    return digest.finish();
}

std::string verifyStream(const fs::path& path, const Spec& s, Digest& digest,
                         const std::vector<std::string>* hashes, const Checkpoint& check)
{
    checkFile(path, s.bytes());
    std::ifstream file(path, std::ios::binary);
    Positions points(3ull * s.vertices);
    for(Count i = 0; i < s.frames(); ++i)
    {
        checkpoint(check);
        readBytes(file, points.data(), s.frameBytes());
        validatePoints(points, s);
        digest.update(points.data(), s.frameBytes());
        if(hashes) require(frameHash(points) == hashes->at(i), "Frame checksum mismatch");
    }
    return digest.finish();
}
}

std::uint64_t Spec::frames() const
{
    require(start <= end, "Start frame must not exceed end frame");
    return static_cast<std::int64_t>(end) - start + 1;
}
std::uint64_t Spec::frameBytes() const { return product(vertices, 12); }
std::uint64_t Spec::bytes() const { return product(frames(), frameBytes()); }

void BendPlasticity::validate() const
{
    require(rate >= 0 && rate <= 1000 && yieldCurvature >= 0 && yieldCurvature <= 1e6
            && maxAngle >= 0.01 && maxAngle <= 180 && duration >= 0 && duration <= 1e6,
            "Invalid bending plasticity settings");
}

int Physics::minimumIterations() const
{
    // A small first step can leave a stiff support. Re-evaluate the active
    // side before accepting convergence, including in a joint solve.
    for(const auto& drive : drives)
        if(drive.kind == "hold") return 2;
    return 0;
}

void Physics::validateBlocks(const Indices& triangles) const
{
    if(!secondMaterial) return;
    const auto& b = *secondMaterial;
    const auto boundary = 3ull*b.faceBase;
    require(boundary < triangles.size(), "Missing second layer triangles");
    for(std::size_t i = 0; i < triangles.size(); ++i)
        require((i < boundary) == (triangles[i] < b.vertexBase), "Triangle crosses a material boundary");
    for(const auto& s : stitches)
    {
        auto single = [&](const Indices& edge) {
            return !edge.empty() && std::all_of(edge.begin(),edge.end(),[&](auto v) {
                return (v < b.vertexBase) == (edge.front() < b.vertexBase);
            });
        };
        require(s.peer.empty() && single(s.a) && single(s.b), "Stitch edge crosses a material boundary");
    }
}

void Physics::validate(int start, std::uint32_t vertices) const
{
    require(!legacy || !strictConvergence, "Legacy captures require standard convergence");
    require(!extendNewtonLimit || (!legacy && !strictConvergence && initialization == Initialization::rest),
            "An optional Newton limit requires standard convergence and regular startup");
    require(preconditioner == Preconditioner::diagonal || (!legacy && preconditioner == Preconditioner::mas),
            "Unsupported FEM preconditioner for this schema");
    require(!legacy || !velocityPrediction, "Legacy settings do not support velocity prediction.");
    plasticity.validate();
    require(!legacy || !plasticity.enabled(), "Legacy settings do not support bending plasticity.");
    require(std::isfinite(gravityY), "Gravity must be finite.");
    require(!legacy || (gravityY == defaultGravityY && selfContact),
            "Legacy settings require default gravity and self contact.");
    require(restFrame == start, "Bind the resting pose at the solver start frame.");
    require(substeps > 0 && substeps <= 128, "Substeps must be in the range 1..128");
    require(initialization == Initialization::rest || (!legacy &&
            (initialization == Initialization::contactOnly || hasPrestress())),
            "Unsupported cloth initialization for this schema");
    if(initialization == Initialization::contactOnly)
        require(fixed.empty() && drives.empty() && stitches.empty() && !colliders.empty(),
                "Contact-only startup needs an enabled collider and no pins, soft targets or stitches.");
    if(hasPrestress())
        require(!fixed.empty() || !colliders.empty() || gravityY == 0,
                "Sag-free startup needs fixed vertices or an enabled supporting collider.");
    require((initialization != Initialization::rest || !fixed.empty() || !drives.empty() || !stitches.empty()) && fixed.size() < vertices,
            "Bind some, but not all, vertices or provide soft targets.");
    require(fixed.empty() || (std::is_sorted(fixed.begin(), fixed.end()) && fixed.back() < vertices
            && std::adjacent_find(fixed.begin(), fixed.end()) == fixed.end()),
            "Fixed indices must be unique, ordered and in bounds.");
    require(!legacy || stitches.empty(), "Legacy settings do not support stitches.");
    require(stitches.size() <= 4096, "Too many stitches");
    std::string previousStitch;
    std::size_t pairs = 0;
    for(const auto& s : stitches)
    {
        s.validate(vertices);
        require(s.id > previousStitch, "Order stitches by unique identity");
        previousStitch = s.id;
        pairs += s.arcA.empty() ? s.a.size() : s.a.size() + s.b.size() - 2;
        require(pairs <= 250000, "Too many stitch pairs");
    }
    require(drives.size() <= 256, "Too many drive channels");
    std::string previousDrive;
    bool follow = false;
    for(const auto& d : drives)
    {
        require(d.id > previousDrive && d.id.size() <= 128 &&
                d.id.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
                    == std::string::npos, "Order drives by valid unique identity");
        require(d.kind == "follow" || d.kind == "pin" || d.kind == "attach" || d.kind == "grab"
                || d.kind == "goal" || ((d.kind == "surface" || d.kind == "hold") && !legacy), "Unknown drive kind");
        require(d.grabStiffness == 1 || (!legacy && d.kind == "grab" &&
                d.grabStiffness > 1 && d.grabStiffness <= maxGrabStiffness), "Invalid grab stiffness");
        require(d.slideRadius >= 0 && d.slideRadius <= 1e3 &&
                (d.slideRadius == 0 || d.kind == "surface"), "Invalid surface slide radius");
        if(d.kind == "follow")
        {
            require(!follow, "Only one input follow channel is allowed");
            follow = true;
        }
        require(d.points > 0 && d.points <= vertices && std::isfinite(d.bindFrame),
                "Expected valid drive point count and binding frame");
        previousDrive = d.id;
    }
    for(auto param : {arealDensity, thickness, stretch, shear, bending})
        require(std::isfinite(param) && param > 0, "Material values must be positive and finite");
    require(std::isfinite(arealDensity / thickness), "Invalid material density");
    if(secondMaterial)
    {
        const auto& b = *secondMaterial;
        require(!legacy && selfContact && initialization == Initialization::rest &&
                b.vertexBase >= 3 && b.vertexBase + 3ull <= vertices && b.faceBase > 0 && b.faceBase < 30000000,
                "Invalid joint material layout");
        for(auto param : {b.arealDensity, b.thickness, b.stretch, b.shear, b.bending})
            require(std::isfinite(param) && param > 0, "Invalid second material");
        require(std::isfinite(b.arealDensity / b.thickness) && std::isfinite(layerGap()), "Invalid second density or gap");
        require(b.arealDensity != arealDensity || b.thickness != thickness || b.stretch != stretch ||
                b.shear != shear || b.bending != bending ||
                std::any_of(colliders.begin(), colliders.end(), [](const Collider& c) {
                    return c.secondFriction.has_value();
                }), "Use the uniform layer format for identical materials and contacts");
    }
    require(colliders.size() <= 128, "Too many colliders");
    std::string previous;
    for(const auto& c : colliders)
    {
        require(c.id > previous && c.id.size() <= 128, "Order colliders by unique identity");
        require(c.vertices >= 3 && c.vertices <= 10000000 && c.faces > 0 && c.faces <= 30000000,
                "Invalid collider size");
        require(c.topologyHash.size() == 64 &&
                c.topologyHash.find_first_not_of("0123456789abcdef") == std::string::npos,
                "Invalid collider topology hash");
        require(std::isfinite(c.radius) && c.radius > 0 && std::isfinite(c.strength) && c.strength > 0,
                "Collider radius and drive strength must be positive and finite");
        require(std::isfinite(c.friction) && c.friction >= 0,
                "Collider friction must be finite and non-negative.");
        if(c.secondFriction)
            require(secondMaterial && std::isfinite(*c.secondFriction) && *c.secondFriction >= 0 &&
                        *c.secondFriction != c.friction, "Invalid second contact friction");
        require(!legacy || c.friction == defaultFriction, "Legacy settings require default friction.");
        require(!legacy || c.selfContact, "Legacy settings require collider self contact.");
        previous = c.id;
    }
}

void Spec::validate() const
{
    static_assert(sizeof(float) == 4 && sizeof(int) == 4 && sizeof(double) == 8);
    require(!jobId.empty() && jobId.size() <= 128 && !clothId.empty() && clothId.size() <= 128,
            "Missing or oversized identifiers");
    if(physics)
    {
        require(backend == "uipc.cuda", "Wrong backend for physics input");
        physics->validate(start, vertices);
        for(const auto& s : physics->stitches)
            require(s.peer != clothId, "Stitch peer must be a different garment");
        require(frames() > 1, "Physical simulation requires at least two frames.");
    }
    else require(backend == "diagnostic.offset", "Unsupported backend");
    require(std::isfinite(fps) && fps > 0, "Invalid fps");
    if(physics)
    {
        const double dt = 1.0 / (fps * physics->substeps);
        require(std::isfinite(dt) && dt > 0, "Invalid simulation timestep");
        if(hasDrives()) drivePoints();
    }
    require(vertices >= 3 && vertices <= 10000000 && frames() <= 1000000, "Unsupported mesh or frame count");
    bytes();
    if(hasMotion())
    {
        motionVertices();
        motionFaces();
        for(auto& collider : physics->colliders)
            require(collider.id != clothId, "Collider and fabric must be distinct");
    }
}

std::string topologyHash(std::uint32_t vertices, const Indices& triangles)
{
    require(!triangles.empty() && triangles.size() % 3 == 0 && triangles.size() <= 90000000,
            "Expected ordered triangle indices");
    for(std::size_t i = 0; i < triangles.size(); i += 3)
    {
        auto a = triangles[i], b = triangles[i+1], c = triangles[i+2];
        require(a < vertices && b < vertices && c < vertices, "Triangle index out of range");
        require(a != b && b != c && c != a, "Repeated triangle index");
    }
    Digest digest;
    digest.update(&vertices, sizeof vertices);
    digest.update(triangles.data(), triangles.size() * sizeof(std::uint32_t));
    return digest.finish();
}

nlohmann::json capturedPhysics(const Physics& physics) { return physicsInfo(physics); }

struct Capture::State
{
    std::unique_ptr<InputComparison> reference;
    Job job;
    std::ofstream samples;
    std::unique_ptr<MotionWriter> motion;
    std::unique_ptr<DriveWriter> drives;
    Digest hash;
    Count count = 0;
};

Capture::Capture(Spec spec, const Indices& triangles, const std::vector<Indices>& colliders,
                 DriveMap drives)
    : state(std::make_unique<State>())
{
    spec.validate();
    auto& job = state->job;
    job.spec = std::move(spec);
    if(job.spec.physics) job.spec.physics->validateBlocks(triangles);
    job.topologyHash = topologyHash(job.spec.vertices, triangles);
    job.triangles = triangles;
    job.colliderTriangles = colliders;
    if(job.spec.hasMotion()) state->motion = std::make_unique<MotionWriter>(job);
    else require(colliders.empty(), "Unexpected collider data");
    job.driveMap = std::move(drives);
    if(job.spec.hasDrives()) state->drives = std::make_unique<DriveWriter>(job);
    else require(job.driveMap.vertices.empty() && job.driveMap.weights.empty(), "Unexpected drive map");
    hashSpec(state->hash, job.spec, job.topologyHash);
}

Capture::Capture(fs::path directory, Spec spec, const Indices& triangles,
                 const std::vector<Indices>& colliders, DriveMap drives)
    : Capture(std::move(spec), triangles, colliders, std::move(drives))
{
    auto& job = state->job;
    job.directory = std::move(directory);
    require(fs::create_directories(job.directory), "Job directory already exists");
    fs::create_directory(job.directory / "input");
    auto file = openBinary(job.directory / trianglesFile);
    file.write(reinterpret_cast<const char*>(triangles.data()), triangles.size() * sizeof(std::uint32_t));
    file.close();
    state->samples = openBinary(job.directory / samplesFile);
    if(state->motion) state->motion->open(job);
    if(state->drives) state->drives->open(job);
}

Capture::~Capture() = default;

void Capture::compareTo(const fs::path& manifest)
{
    require(state->job.directory.empty() && !state->count && !state->reference,
            "Only a new read-only capture can compare inputs");
    state->reference = std::make_unique<InputComparison>(state->job, manifest);
}

std::string Capture::comparison(const std::string& hash) const
{
    return state->reference ? state->reference->result(hash) : hash;
}

void Capture::append(const Positions& points)
{
    const auto& s = state->job.spec;
    require(state->count < s.frames(), "Too many input frames");
    validatePoints(points, s);
    if(s.physics && state->count == 0)
        validateRest(points, state->job.triangles, *s.physics);
    if(state->samples.is_open())
        state->samples.write(reinterpret_cast<const char*>(points.data()), s.frameBytes());
    state->hash.update(points.data(), s.frameBytes());
    if(state->reference) state->reference->input(points, state->count);
    ++state->count;
}

void Capture::appendMotion(const Positions& points)
{
    require(bool(state->motion), "Job does not use moving geometry");
    state->motion->append(state->job, points);
    if(state->reference) state->reference->motion(points);
}

void Capture::appendDrives(const DriveSample& sample)
{
    require(bool(state->drives), "Job does not use soft targets");
    state->drives->append(state->job.spec, sample);
    if(state->reference) state->reference->drive(sample);
}

Job Capture::finish()
{
    auto& job = state->job;
    const auto& s = job.spec;
    require(state->count == s.frames(), "Incomplete input");
    job.inputHash = state->hash.finish();
    if(state->motion) job.inputHash = state->motion->finish(job, job.inputHash);
    if(state->drives) job.inputHash = state->drives->finish(job, job.inputHash);
    if(job.directory.empty()) return std::move(job);
    state->samples.close();
    checkFile(job.directory / samplesFile, s.bytes());
    checkFile(job.directory / trianglesFile, job.triangles.size() * sizeof(std::uint32_t));
    auto doc = common(s, job.topologyHash, job.inputHash);
    doc["triangles"] = trianglesInfo(job.triangles.size() / 3);
    doc["samples"] = positionsInfo(s, samplesFile);
    if(s.hasMotion())
    {
        doc["motion"] = motionInfo(s);
        doc["colliderTriangles"] = colliderInfo(s);
    }
    if(s.hasDrives()) doc["driveStreams"] = driveInfo(s);
    writeJson(job.directory / "job.json", doc);
    return std::move(job);
}

Job loadJob(const fs::path& manifest, const Checkpoint& check)
{
    require(manifest.filename() == "job.json", "Expected job.json");
    auto doc = readJson(manifest);
    Job job;
    job.directory = manifest.parent_path();
    job.spec = parseSpec(doc, integer(doc.at("schemaVersion")));
    job.inputHash = hashField(doc, "inputHash");
    job.topologyHash = hashField(doc, "topologyHash");
    const auto count = integer(doc.at("triangles").at("shape").at(0));
    require(count > 0 && count <= 30000000, "Unsupported triangle count");
    validateArray(doc.at("triangles"), trianglesInfo(count));
    validateArray(doc.at("samples"), positionsInfo(job.spec, samplesFile));
    require(doc.contains("motion") == job.spec.hasMotion()
            && doc.contains("colliderTriangles") == job.spec.hasMotion(), "Inconsistent collider streams");
    if(job.spec.hasMotion())
    {
        validateArray(doc.at("motion"), motionInfo(job.spec));
        validateArray(doc.at("colliderTriangles"), colliderInfo(job.spec));
    }
    require(doc.contains("driveStreams") == job.spec.hasDrives(), "Inconsistent drive streams");
    if(job.spec.hasDrives())
    {
        const auto& streams = doc.at("driveStreams");
        auto expected = driveInfo(job.spec);
        require(streams.size() == expected.size(), "Unexpected drive streams");
        for(auto it = expected.begin(); it != expected.end(); ++it)
            validateArray(streams.at(it.key()), it.value());
    }
    checkFile(job.directory / trianglesFile, product(count, 12));
    std::ifstream file(job.directory / trianglesFile, std::ios::binary);
    job.triangles.resize(3ull * count);
    readBytes(file, job.triangles.data(), product(count, 12));
    require(topologyHash(job.spec.vertices, job.triangles) == job.topologyHash, "Topology checksum mismatch");
    if(job.spec.physics) job.spec.physics->validateBlocks(job.triangles);
    Digest digest;
    hashSpec(digest, job.spec, job.topologyHash);
    auto hash = verifyStream(job.directory / samplesFile, job.spec, digest, nullptr, check);
    if(job.spec.hasMotion()) hash = verifyMotion(job, hash, check);
    if(job.spec.hasDrives()) hash = verifyDrives(job, hash, check);
    require(hash == job.inputHash, "Input checksum mismatch");
    return job;
}

Positions inputFrame(const Job& job, int frame)
{
    return readFrame(job.directory / samplesFile, job.spec, frame);
}

struct Output::State
{
    Result result;
    std::unique_ptr<ContactWriter> contacts;
    std::unique_ptr<SubstepWriter> substeps;
    std::ofstream file;
    Digest hash;
};

Output::Output(const Job& job, bool recordSubsteps) : state(std::make_unique<State>())
{
    job.spec.validate();
    auto& result = state->result;
    result.spec = job.spec;
    result.directory = job.directory;
    result.inputHash = job.inputHash;
    result.topologyHash = job.topologyHash;
    require(!fs::exists(job.directory / "result.json"), "Already published");
    require(fs::create_directory(job.directory / "output"), "Output already exists");
    state->file = openBinary(job.directory / "output/positions.tmp");
    if(job.spec.hasMotion()) state->contacts = std::make_unique<ContactWriter>(job);
    if(recordSubsteps) state->substeps = std::make_unique<SubstepWriter>(job);
}

Output::~Output() = default;

void Output::intermediate(std::uint64_t step, const Positions& points)
{
    require(state->substeps != nullptr, "Unexpected intermediate sample.");
    validatePoints(points, state->result.spec);
    state->substeps->append(state->result, step, points);
}

void Output::append(const Positions& points, const std::vector<ContactFrame>& bodies)
{
    auto& result = state->result;
    require(result.frameHashes.size() < result.spec.frames(), "Too many output frames");
    if(state->substeps) state->substeps->expectFrame(result.frameHashes.size());
    validatePoints(points, result.spec);
    if(state->contacts) state->contacts->append(bodies);
    else require(bodies.empty(), "Unexpected contact surfaces");
    state->file.write(reinterpret_cast<const char*>(points.data()), result.spec.frameBytes());
    state->hash.update(points.data(), result.spec.frameBytes());
    result.frameHashes.push_back(frameHash(points));
}

void Output::finish(const std::string& backendVersion, const Checkpoint& check)
{
    seal(backendVersion, check, nullptr);
}

std::string Output::seal(const std::string& backendVersion, const Checkpoint& check, const LayerVersion* layer)
{
    auto& result = state->result;
    require(result.frameHashes.size() == result.spec.frames(), "Incomplete output");
    state->file.close();
    const auto temp = result.directory / "output/positions.tmp";
    Digest digest;
    result.outputHash = state->hash.finish();
    require(verifyStream(temp, result.spec, digest, &result.frameHashes, check) == result.outputHash,
            "Output verification failed");
    auto doc = common(result.spec, result.topologyHash, result.inputHash);
    doc["workerVersion"] = version();
    doc["backendVersion"] = backendVersion;
    doc["positions"] = positionsInfo(result.spec, outputFile);
    doc["outputHash"] = result.outputHash;
    doc["frameHashes"] = result.frameHashes;
    if(state->substeps)
    {
        state->substeps->finish(result, check);
        doc["subframePositions"] = {{"schemaVersion", 1}, {"path", substepFile},
            {"bytes", substepSize(result.spec)}, {"indexHash", result.substepIndexHash}};
        checkpoint(check);
        publish(result.directory / substepTemp, result.directory / substepFile);
    }
    if(state->contacts)
    {
        state->contacts->finish(result,check);
        doc["contactSurfaces"] = {{"schemaVersion",1}, {"path",contactFile},
            {"bytes",contactSize(result.spec)}, {"indexHash",result.contactIndexHash}};
        checkpoint(check);
        publish(result.directory/contactTemp, result.directory/contactFile);
    }
    checkpoint(check);
    publish(temp, result.directory / outputFile);
    checkpoint(check);
    if(layer) layer_io::attach(doc, *layer);
    writeJson(result.directory / "result.json", doc, false, check);
    return layer ? layer_io::checksum(doc) : std::string();
}

layer_io::Json layer_io::read(const fs::path& file, std::string* rawHash)
{
    return readJson(file, rawHash);
}

void layer_io::publish(const fs::path& file, const Json& doc, const Checkpoint& check)
{
    require(!fs::exists(file) && !fs::exists(file.wstring()+L".tmp"), "Layer file already exists");
    writeJson(file, doc, false, check);
}

static Result readResult(const fs::path& manifest, bool verifyAll, const Checkpoint& check, Result* sibling)
{
    require(manifest.filename() == "result.json", "Expected result.json");
    std::string rawHash;
    auto doc = readJson(manifest, &rawHash);
    if(integer(doc.at("schemaVersion")) == 7)
    {
        auto peer = layer_io::verify(manifest, doc, rawHash);
        auto other = layer_io::decode(peer.path, peer.doc, verifyAll, check);
        auto result = layer_io::decode(manifest, doc, verifyAll, check);
        require(result.substepIndexHash.empty() == other.substepIndexHash.empty(),
                "Inconsistent substep playback between layer members.");
        require(result.spec.clothId != other.spec.clothId && result.spec.start == other.spec.start &&
                result.spec.end == other.spec.end && result.spec.fps == other.spec.fps,
                "Incompatible layer results");
        result.layer = peer.info;
        if(sibling)
        {
            other.layer = peer.info;
            other.layer->peerJob = result.spec.jobId;
            other.layer->index = 1 - peer.info.index;
            *sibling = std::move(other);
        }
        return result;
    }
    require(!sibling, "Expected a jointly simulated result.");
    require(!doc.contains("layers"), "Unexpected layer metadata");
    return layer_io::decode(manifest, doc, verifyAll, check);
}

Result loadResult(const fs::path& manifest, bool verifyAll, const Checkpoint& check)
{
    return readResult(manifest, verifyAll, check, nullptr);
}

std::array<Result,2> loadLayerResults(const fs::path& manifest, const Checkpoint& check)
{
    std::array<Result,2> pair;
    pair[0] = readResult(manifest, true, check, &pair[1]);
    return pair;
}

Result layer_io::decode(const fs::path& manifest, const Json& doc, bool verifyAll, const Checkpoint& check)
{
    Result r;
    r.directory = manifest.parent_path();
    if(integer(doc.at("schemaVersion")) == 7)
    {
        const int embedded = integer(doc.at("layers").at("memberSchema"));
        require(embedded == 5 || embedded == 6 || embedded == 10, "Invalid member schema");
        r.spec = parseSpec(doc, embedded);
    }
    else r.spec = parseSpec(doc, integer(doc.at("schemaVersion")));
    require(doc.at("workerVersion").is_string() && doc.at("backendVersion").is_string(),
            "Missing worker or backend version");
    r.topologyHash = hashField(doc, "topologyHash");
    r.inputHash = hashField(doc, "inputHash");
    r.outputHash = hashField(doc, "outputHash");
    validateArray(doc.at("positions"), positionsInfo(r.spec, outputFile));
    checkFile(r.directory / outputFile, r.spec.bytes());
    const auto& hashes = doc.at("frameHashes");
    require(hashes.is_array() && hashes.size() == r.spec.frames(), "Wrong frame count");
    r.frameHashes = hashes.get<std::vector<std::string>>();
    if(doc.contains("subframePositions"))
    {
        const auto& extra = doc.at("subframePositions");
        r.substepIndexHash = hashField(extra, "indexHash");
        require(extra.is_object() && extra.size() == 4 && extra.at("schemaVersion").is_number_integer()
                && extra.at("schemaVersion") == 1 && extra.at("path") == substepFile
                && extra.at("bytes").is_number_unsigned() && extra.at("bytes") == substepSize(r.spec),
                "Invalid substep cache declaration.");
        checkFile(r.directory / substepFile, substepSize(r.spec));
        if(verifyAll) verifySubsteps(r, check);
    }
    // Contact recordings are optional and checked on explicit inspection.
    // A bad recording cannot prevent access to an intact cloth result.
    if(r.spec.hasMotion() && doc.contains("contactSurfaces"))
    {
        const auto& c = doc.at("contactSurfaces");
        if(c.is_object() && c.contains("schemaVersion") && c.at("schemaVersion") == 1 &&
           c.contains("path") && c.at("path") == contactFile &&
           c.contains("bytes") && c.at("bytes") == contactSize(r.spec) &&
           c.contains("indexHash") && c.at("indexHash").is_string())
            r.contactIndexHash = c.at("indexHash").get<std::string>();
    }
    if(verifyAll)
    {
        Digest digest;
        require(verifyStream(r.directory / outputFile, r.spec, digest, &r.frameHashes, check)
                == r.outputHash, "Output checksum mismatch");
    }
    return r;
}

// One retained read handle for a verified, immutable sequence. Authenticate
// each requested frame as in outputFrame, including non-consecutive reads.
RecordedReader recordedFrames(const Result& result)
{
    const auto path = result.directory / outputFile;
    checkFile(path, result.spec.bytes());
    auto stream = std::make_shared<std::ifstream>(path, std::ios::binary);
    return [&result, stream, next = std::int64_t(-1)](int frame, int offset) mutable {
        const auto& s = result.spec;
        require(frame >= s.start && frame <= s.end && offset == 0, "Frame outside cache range");
        const auto index = std::int64_t(frame) - s.start;
        if(index != next) stream->seekg(static_cast<std::streamoff>(index * s.frameBytes()));
        Positions points(3ull * s.vertices);
        readBytes(*stream, points.data(), s.frameBytes());
        next = index+1;
        validatePoints(points, s);
        require(frameHash(points) == result.frameHashes.at(index), "Frame checksum mismatch");
        return points;
    };
}

Positions outputFrame(const Result& result, int frame)
{
    auto points = readFrame(result.directory / outputFile, result.spec, frame);
    const auto index = static_cast<std::int64_t>(frame) - result.spec.start;
    require(frameHash(points) == result.frameHashes.at(index), "Frame checksum mismatch");
    return points;
}

void writeStatus(const fs::path& directory, const std::string& phase, Count completed,
                 Count total, const std::string& message)
{
    writeJson(directory / "status.json", {{"phase", phase}, {"completed", completed},
                {"total", total}, {"message", message}}, true);
}
}

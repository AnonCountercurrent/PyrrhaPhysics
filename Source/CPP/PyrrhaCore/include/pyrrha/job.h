#pragma once

#include <cstdint>
#include <filesystem>
#include <functional>
#include <memory>
#include <optional>
#include <string>
#include <vector>

namespace pyrrha
{
namespace fs = std::filesystem;
using Indices = std::vector<std::uint32_t>;
using Positions = std::vector<float>; // xyz triplets, world space metres
using Checkpoint = std::function<void()>;

// Schema 5 makes the numerical settings explicit. Keep legacy jobs on
// their original parameters even when a newer build reads the capture.
inline constexpr double defaultFriction = 0.35;
inline constexpr double defaultGravityY = -9.81;
inline constexpr double legacyLinearTolerance = 1e-3;
inline constexpr double linearTolerance = 1e-7;
inline constexpr double velocityTolerance = 0.005;
inline constexpr double strictVelocityTolerance = 0.00025;
inline constexpr int defaultNewtonLimit = 100;
inline constexpr int extendedNewtonLimit = 320;
inline constexpr int contactStartNewtonLimit = extendedNewtonLimit;

struct Collider
{
    std::string id;
    std::uint32_t vertices = 0;
    std::uint32_t faces = 0;
    std::string topologyHash;
    double radius = 0.0005;      // contact distance from the animated surface, m
    double strength = 1000;      // soft goal strength relative to vertex mass
    double friction = defaultFriction;
    bool selfContact = true;      // only this collider against itself
    std::optional<double> secondFriction; // only in a split joint capture, when different
};

struct DriveChannel
{
    std::string id, kind; // stable constraint identity, follow/pin/attach/grab/goal/surface/hold
    double bindFrame = 0;
    std::uint32_t points = 0;
    double slideRadius = 0; // metres, surface only. Zero drives a surface anchor directly.
    double grabStiffness = 1; // static multiplier on this Grab's point energy
    bool usesNormal() const { return slideRadius > 0 || kind == "hold"; }
};

// Concatenated in DriveChannel order, with sorted indices within each channel.
struct DriveMap
{
    Indices vertices;
    std::vector<float> weights;
};

struct DriveSample
{
    std::vector<float> strengths;
    Positions targets;
    Positions normals; // unit normals for sliding surfaces and holds, in channel order
};

enum class Preconditioner { diagonal, mas };
enum class Initialization { rest, contactOnly, sagFree, laggedSagFree };

struct BendPlasticity
{
    double rate = 0;             // 1/s, zero leaves every hinge elastic
    double yieldCurvature = 30;  // 1/m of elastic curvature before flow
    double maxAngle = 90;        // degrees relative to the initial natural angle
    double duration = 0;         // seconds from start, zero allows flow throughout

    bool enabled() const { return rate > 0; }
    void validate() const;
};

struct StitchLink
{
    std::uint32_t point, edge0, edge1;
    double mix, start; // position on the opposing edge, delay in frames
    bool fromB;        // point belongs to side b
};

// Each side is ordered along the seam. For a joint capture, a is local
// and b belongs to peer. Both jobs store a mirrored copy until assembly.
struct Stitch
{
    std::string id, peer;
    Indices a, b;
    double stiffness = 100; // N/m per pair
    double gap = 0;         // slack length in m, floored at the contact thickness
    int delayFrames = 0, closeFrames = 8, zipFrames = 0, holdFrames = 0;

    void validate(std::uint32_t vertices) const;
    // Optional normalized distances at bind, stored as integers so Maya
    // ASCII/Binary scenes and mirrored captures preserve the same knots.
    static constexpr std::uint32_t arcScale = 1000000000;
    Indices arcA, arcB;
    std::vector<StitchLink> links(std::vector<double>* progress = nullptr) const;
    int release() const; // last active frame since rest, zero holds indefinitely
};

// A second contiguous block is only present in a heterogeneous joint solve.
// Faces and vertices keep the order of the two original captures.
struct LayerMaterial
{
    std::uint32_t vertexBase = 0, faceBase = 0;
    double arealDensity, thickness, stretch, shear, bending;
};

struct Physics
{
    int restFrame = 1, substeps = 4;
    Indices fixed;               // world-space pins at the explicitly bound rest pose
    std::vector<Collider> colliders; // sorted by persistent identity
    std::vector<DriveChannel> drives;
    std::vector<Stitch> stitches;
    double arealDensity = 0.2;   // kg/m^2
    double thickness = 0.001;    // full material thickness, m
    double stretch = 100000.0;   // Pa
    double shear = 100.0;        // membrane shear parameter
    double bending = 0.00001;    // edge coefficient, N m
    double gravityY = defaultGravityY;
    bool selfContact = true;
    Preconditioner preconditioner = Preconditioner::diagonal;
    bool legacy = false;         // read or reproduce schema 2..4 only
    Initialization initialization = Initialization::rest;
    bool velocityPrediction = false;
    bool strictConvergence = false;
    bool extendNewtonLimit = false; // Optional extra iterations at standard tolerance and rest startup.
    double convergence() const { return strictConvergence ? strictVelocityTolerance : velocityTolerance; }
    int minimumIterations() const;
    int maximumIterations() const
    {
        return (strictConvergence || extendNewtonLimit || initialization != Initialization::rest)
            ? extendedNewtonLimit : defaultNewtonLimit;
    }
    BendPlasticity plasticity;
    // Empty for a standalone garment and for the original uniform pair format.
    std::optional<LayerMaterial> secondMaterial;

    double layerGap() const
    {
        return secondMaterial ? 0.5 * (thickness + secondMaterial->thickness) : thickness;
    }

    double thicknessAt(std::uint32_t vertex) const
    {
        return secondMaterial && vertex >= secondMaterial->vertexBase ? secondMaterial->thickness : thickness;
    }

    void validateBlocks(const Indices& triangles) const;


    bool hasPrestress() const
    {
        return initialization == Initialization::sagFree || initialization == Initialization::laggedSagFree;
    }

    // In schema 8, a skinned body can stretch independently of the
    // garment. Older captures keep the original cubic proxy response.
    double animatedColliderStrainRate() const
    {
        return initialization == Initialization::rest ? 100.0 : 0.0;
    }

    void validate(int start, std::uint32_t vertices) const;
};

struct Spec
{
    std::string jobId, clothId;
    std::string backend = "diagnostic.offset";
    int start = 1, end = 1;
    double fps = 24;
    std::uint32_t vertices = 0;
    std::optional<Physics> physics;

    std::uint64_t frames() const;
    bool hasMotion() const;
    bool hasDrives() const;
    std::uint32_t drivePoints() const;
    std::uint32_t slidePoints() const;
    std::uint64_t stepSamples() const;
    std::uint64_t motionSamples() const;
    std::uint32_t motionVertices() const;
    std::uint32_t motionFaces() const;
    std::uint64_t frameBytes() const;
    std::uint64_t bytes() const;
    void validate() const;
};

struct Job
{
    Spec spec;
    std::string topologyHash, inputHash;
    fs::path directory;
    Indices triangles;
    std::vector<Indices> colliderTriangles;
    DriveMap driveMap;
};

struct LayerVersion
{
    std::string groupId, peerJob, combinedInputHash, mappingHash;
    unsigned index = 0;
};

struct Result
{
    Spec spec;
    std::string topologyHash, inputHash, outputHash;
    fs::path directory;
    std::vector<std::string> frameHashes;
    std::optional<LayerVersion> layer;
    std::string substepIndexHash; // empty for whole-frame playback
    std::string contactIndexHash; // empty for legacy results and jobs without contact data
};

struct ContactFrame
{
    Positions target, observed;
};

std::string topologyHash(std::uint32_t vertices, const Indices& triangles);
void validateSurface(const Positions& xyz, const Indices& triangles);
Job loadJob(const fs::path& manifest, const Checkpoint& check = {});
Result loadResult(const fs::path& manifest, bool verifyAll = true, const Checkpoint& check = {});
Positions inputFrame(const Job& job, int frame);
Positions motionSample(const Job& job, std::uint64_t index);
Positions outputFrame(const Result& result, int frame);
// Hold the last recorded pose at or before time, without interpolating.
double outputSampleTime(const Result& result, double time);
Positions outputSample(const Result& result, double time);

// The writer owns a new directory. Only finish() publishes a manifest.
class Capture
{
public:
    // Without a directory the same stream only computes the input fingerprint.
    Capture(Spec spec, const Indices& triangles, const std::vector<Indices>& colliderTriangles = {},
            DriveMap drives = {});
    Capture(fs::path directory, Spec spec, const Indices& triangles,
            const std::vector<Indices>& colliderTriangles = {}, DriveMap drives = {});
    ~Capture();
    void append(const Positions& points);
    // Optional reference for read-only input comparisons. The regular hash
    // is authoritative even when the old input files are no longer present.
    void compareTo(const fs::path& manifest);
    std::string comparison(const std::string& hash) const;
    void appendMotion(const Positions& points);
    void appendDrives(const DriveSample& sample);
    Job finish();

private:
    struct State;
    std::unique_ptr<State> state;
};

class Output
{
public:
    explicit Output(const Job& job, bool recordSubsteps = false);
    void intermediate(std::uint64_t step, const Positions& points);
    ~Output();
    void append(const Positions& points, const std::vector<ContactFrame>& bodies = {});
    void finish(const std::string& backendVersion, const Checkpoint& check = {});

private:
    friend class LayerOutput;
    std::string seal(const std::string& backendVersion, const Checkpoint& check, const LayerVersion* layer);
    struct State;
    std::unique_ptr<State> state;
};

void writeStatus(const fs::path& directory, const std::string& phase, std::uint64_t completed,
                 std::uint64_t total, const std::string& message = {});
}

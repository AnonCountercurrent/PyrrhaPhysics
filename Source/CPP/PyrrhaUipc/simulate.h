#pragma once

#include <pyrrha/drive.h>
#include <pyrrha/job.h>

namespace pyrrha::physics
{
enum class FitStage { support, factorize, project, complete };
using FitProgress = std::function<void(FitStage, int, int)>;

#ifdef PYRRHA_CLOTH_STUDY
class ContactObserver;
class ContactWindow;
#endif
struct Environment
{
    double gravityY = defaultGravityY;
    bool selfContact = true;
    double velocityTolerance = pyrrha::velocityTolerance;
    double linearTolerance = legacyLinearTolerance;
    int minimumIterations = 0;
    int maximumIterations = pyrrha::defaultNewtonLimit;
    Preconditioner preconditioner = Preconditioner::diagonal;
    bool sagFree = false;
    bool laggedMembrane = false; // only to rerun sag-free-v1 captures
    double animatedColliderStrainRate = 100.0;
    int recordStartSteps = 0;
    std::string inputHash;
    FitProgress fitProgress;
    bool velocityPrediction = false;
#ifdef PYRRHA_CLOTH_STUDY
    // Contact regularization (m/s), independent of the Newton stop criterion.
    // Only native probes override this value. Published jobs keep the original setting.
    double frictionVelocity = 0.005;
    // Requested common kappa. The SDK still enforces its scene bounds.
    double contactResistance = 1e8;
    ContactObserver* contactObserver = nullptr; // Borrowed during recordStartSteps.
    ContactWindow* contactWindow = nullptr; // Optional native study, independent of startup telemetry.
#endif
};

struct Sheet
{
    Positions rest;
    Indices triangles, fixed;
    double stretch = 100000.0;
    double shear = 100.0;
    double bending = 0.00001;
    double density = 200.0;
    double radius = 0.0005;
    double driveFrequency = defaultDriveFrequency; // full-strength angular frequency in rad/s
    // Optional known material geometry for native reference experiments.
    // Initial positions, pinned coordinates and lumped masses stay at rest.
    Positions reference;
    BendPlasticity plasticity;
    std::size_t slideCount = 0;
    std::size_t holdCount = 0; // subset of the normal-bearing targets
    std::vector<Stitch> stitches;
    int stitchSubsteps = 1;
    std::optional<LayerMaterial> secondMaterial;
};

// A missing target function denotes an ordinary simulated (or fixed) mesh.
struct Body
{
    Sheet mesh;
    double strength = 1000;
    std::function<Positions(int)> target;
    double friction = defaultFriction; // only the fabric-to-body pair
    bool selfContact = true;
    std::optional<double> secondFriction;
};

using BodyState = ContactFrame;

struct IterationStats
{
    std::uint64_t linearIterations = 0, lineSearchTrials = 0;
    // Host wall intervals, not exclusive device kernel or transfer time.
    double advance = 0, sync = 0, retrieve = 0, readback = 0;
};

struct Step
{
    int index;
    int iterations;
    double seconds;
    const std::vector<BodyState>& bodies;
    const DriveField& goals;
    IterationStats work{};
};

using OnStep = std::function<void(const Step&, const Positions&)>;

struct Runtime
{
    double setup = 0;
    double initialize = 0;
    double advance = 0;
    std::uint64_t linearIterations = 0;
    std::uint64_t lineSearchTrials = 0;
};

// One engine and one world per independent worker job. All positions are in metres.
Runtime simulate(const fs::path& modules, const fs::path& workspace,
              const Sheet& sheet, double dt, int steps, const OnStep& onStep,
              const Checkpoint& cancel = {}, const std::vector<Body>& bodies = {},
              const Drive& drive = {}, const Environment& environment = {});
}

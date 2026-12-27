#pragma once

#include <pyrrha/clearance.h>
#include <pyrrha/drive.h>

namespace pyrrha
{
inline constexpr double activationDistance = 0.0005;

struct SupportSheet
{
    SurfaceView surface;
    const Indices& fixed;
    double radius, density; // metres and kg/m^3
    double gravityY;
    double driveFrequency = defaultDriveFrequency;
};

struct SupportBody
{
    SurfaceView surface;
    double radius;
    bool supported = true; // exclude free-floating obstacles
};

struct SupportPart
{
    std::uint32_t first = 0;
    std::size_t vertices = 0, pins = 0, candidates = 0;
    double mass = 0;
    std::array<double, 3> center{}, fixedReaction{};
    bool balanced = false;
    double residual = 0; // force and moment divided by component radius, N
};

struct SupportDirection
{
    int vertex, body;
    std::array<double, 3> normal;
    double pressure; // minimum-norm rigid estimate, N, only valid on a balanced part
};

struct SupportCheck
{
    std::vector<SupportPart> parts;
    Indices partAt;
    std::vector<double> mass;
    std::vector<std::array<double, 3>> load;
    std::vector<SupportDirection> normals;
    void requireBalanced() const;
};

// Same CPU test for Maya and the material fit. Initial mesh/mesh clearance
// is checked separately. No friction, self-contact or inferred attachments.
SupportCheck inspectSupport(const SupportSheet&, const std::vector<SupportBody>&,
                            const DriveField& initial = {}, const Checkpoint& cancel = {});
}

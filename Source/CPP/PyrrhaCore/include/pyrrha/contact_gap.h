#pragma once

#include <pyrrha/contact_section.h>

namespace pyrrha
{
enum class GapState
{
    Measured,
    Empty,
    Coincident,
    Endpoint,
    Grazing,
    Ambiguous,
    Crowded
};

struct GapHit
{
    std::size_t face = 0;
    std::array<std::uint32_t, 3> vertices{};
    Point3d barycentric{};
    double distanceMm = 0; // from pair.first
    int sign = 0;
};

struct GapLimits
{
    // Metres. Each outer distance includes half the FIRST fabric thickness.
    // When a second block exists, re-evaluate the offset at each selected hit.
    double first, second, thickness;
    bool selfContact;
    std::size_t secondFaceBase = 0;
    double secondThickness = 0;
};

struct GapLine
{
    GapState state = GapState::Empty;
    ContactPair pair{};
    std::size_t firstFace = 0, secondFace = 0;
    double spanMm = 0;
    // Only populated for Measured. Indices of a vertex-disjoint subset of hits.
    std::vector<GapHit> hits;
    std::vector<std::size_t> selected;
    double requiredMm = 0, slackMm = 0;
};

// Conditional bound along one segment, assuming that the selected faces keep
// covering it. Unsigned geometry only. A positive slack does not prove clearance.
GapLine measureGap(SurfaceView fabric, ContactPair line, GapLimits limits, const Checkpoint& cancel = {});

struct ContactGap
{
    GapLimits limits;
    GapLine target, proxy;
};

// Two independent shortest segments. Witnesses on tied minima can be non-unique.
ContactGap contactGap(const ContactFailure& record, std::size_t first, std::size_t second,
                      const Checkpoint& cancel = {});
}

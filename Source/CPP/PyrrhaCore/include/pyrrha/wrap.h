#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// Polygon connectivity is independent of any frame's triangulation or UVs.
struct PolygonView
{
    const Positions& positions;
    const Indices& counts;
    const Indices& corners;
};

enum class WrapSide { either, aligned, opposed };

struct MaterialPoint
{
    std::uint32_t face;
    std::array<double, 3> barycentric;
};

struct WrapOptions
{
    double maxDistance = 0.03; // metres, includes out-of-plane and edge offsets
    double ambiguity = 0.0005; // reject a nearby, non-neighbouring competitor
    WrapSide side = WrapSide::either;
    Indices sourceRegions, targetRegions; // per triangle and per target vertex
    // Optional explicit material correspondence, one entry per target.
    // Bypasses the search but still enforces distance, region and side.
    std::vector<MaterialPoint> known;
};

struct WrapPoint
{
    MaterialPoint support;
    std::uint32_t edge;           // oriented by winding, fixed at bind time
    std::array<double, 3> offset; // metres in the face's orthonormal frame
    double distance;
    double gap; // second distance minus first, or -1 if no competitor
};

struct WrapBinding
{
    std::string sourceTopology, targetTopology;
    std::vector<WrapPoint> points;
};

enum class WrapFailure { noRegion, noDirection, tooFar, ambiguous };

struct WrapIssue
{
    std::uint32_t vertex;
    WrapFailure reason;
    std::optional<std::uint32_t> face, competitor;
    double distance = -1, gap = -1;
};

// No partial binding on failure. For well-formed geometry, collect every
// unbound target vertex so interactive clients can select the problem area.
struct WrapReport
{
    std::optional<WrapBinding> binding;
    std::vector<WrapIssue> issues;
};

std::string wrapTopology(PolygonView target);
WrapReport bindWrap(SurfaceView source, PolygonView target, const WrapOptions& options = {});

// Bind once on an independent triangle mesh. Sampling a subset never
// searches again, including when another surface moves closer.
std::vector<WrapPoint> bindSurface(SurfaceView source, const Positions& points);
void sampleSurface(SurfaceView source, const std::vector<WrapPoint>& anchors,
                   double normalOffset, Positions& targets, Positions* normals = nullptr);

// Both current inputs and the result use world metres. Weights, when set,
// blend from the current target pose to the transported point.
Positions evaluateWrap(const WrapBinding& binding, SurfaceView source, PolygonView target,
                       const std::vector<double>& weights = {}, double envelope = 1.0);
}

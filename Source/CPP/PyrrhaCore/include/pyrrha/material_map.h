#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// A material point is (n-u-v,u,v)/n in the ordered receiver triangle.
// Its coordinates are independent of textures and of all animated samples.
struct GridPoint
{
    std::int32_t u, v;
};

struct MaterialCell
{
    std::uint32_t receiver;
    std::array<GridPoint, 3> corners; // in source triangle corner order
};

struct MaterialGrid
{
    std::int32_t denominator;
    double tolerance = 5.e-7; // maximum distance in world metres at bind
};

// Complete, oriented piecewise-linear subdivision of the receiver. Build once
// at bind and keep both ordered topologies fixed for every animation sample.
class MaterialMap
{
public:
    MaterialMap(SurfaceView source, SurfaceView receiver, MaterialGrid grid, const Checkpoint& check = {});
    const std::vector<MaterialCell>& cells() const { return entries; }
    const Indices& anchors() const { return vertices; } // receiver vertex -> source vertex
    std::int32_t denominator() const { return n; }
    double maxError() const { return error; } // metres
    const std::string& sourceHash() const { return high; }
    const std::string& receiverHash() const { return low; }

private:
    std::int32_t n;
    double error = 0;
    std::vector<MaterialCell> entries;
    Indices vertices;
    std::string high, low;
};
}

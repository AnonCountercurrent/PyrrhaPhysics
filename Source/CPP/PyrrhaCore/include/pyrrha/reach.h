#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// One third of each incident rest triangle in square metres per vertex.
// Fixed vertices contribute zero to drives. Their area stays excluded.
std::vector<double> driveAreas(SurfaceView rest, const Indices& fixed);

// Shortest rest-edge paths stop on the first fixed vertex. Two paths to
// opposite sides give a necessary length bound, not a force prediction.
struct ReachPaths
{
    std::uint32_t vertex = 0;
    std::vector<double> distance;
    std::array<Indices, 2> paths; // centre to fixed vertex, inclusive
    double length = 0; // sum of the two rest path lengths in metres
    double required(const Positions& rest, const std::array<double, 3>& target) const;
};

ReachPaths restPaths(SurfaceView rest, const Indices& fixed, std::uint32_t vertex);

// Fixed vertices are excluded. Normalizing preserves the sum of weights,
// not momentum or energy. Otherwise the central vertex has unit weight.
std::vector<double> gripWeights(const ReachPaths& paths, const Indices& fixed,
                                double radius, bool normalize);
}

#pragma once

#include <pyrrha/material_raster.h>

namespace pyrrha
{
// Animated world-space data. Axes are face-varying and follow triangle
// corner order. They are normalized before interpolation.
struct BakeSurface
{
    const std::vector<double>& xyz; // metres
    const Indices& triangles;
    const Positions& normals;
};

struct BakeReceiver
{
    BakeSurface mesh;
    const Positions& tangents;
    const Positions& bitangents;
};

// Check topology, deformed triangles and the face-corner basis without a raster.
// Interpolated directions are checked at actual sample locations by bakePose.
void validateBakeReceiver(BakeReceiver output, const std::string& topology);

struct BakeOptions
{
    double deviationMm = 5; // risk marker only, never clamps displacement
    bool invertGreen = false;
    std::uint32_t blockRows = 32;
};

enum BakeFlag : std::uint32_t
{
    sampleValid = 1,
    sampleBack = 2,      // tangent-space Z <= 0, lost by positive-Z reconstruction
    sampleFar = 4,       // material points farther apart than the threshold
    sampleOpposed = 8,   // normals have nonpositive world-space dot product
    sampleLeftHanded = 16,
    samplePadded = 32   // color only, outside the true footprint
};

struct BakedTexel
{
    std::array<float,3> direction{0,0,1}; // signed linear tangent space
    float distanceMm = 0;
    std::uint32_t flags = 0;
};

struct BakeStats
{
    PaddingStats padding;
    std::uint32_t covered = 0, back = 0, beyond = 0, opposed = 0, leftHanded = 0;
    double minAbsDet = 1, meanDistanceMm = 0, maxDistanceMm = 0;
    double meanAngle = 0, maxAngle = 0; // degrees between world-space normals
    double maxRoundTrip = 0; // degrees after float conversion
};

using BakeRows = std::function<void(std::uint32_t firstRow, const std::vector<BakedTexel>&)>;

// The sink receives complete rows in top-to-bottom order. Retain output
// privately until successful return. The row buffer is reused on each call.
BakeStats bakePose(const MaterialRaster& grid, BakeSurface source, BakeReceiver receiver,
                   const BakeOptions& options, const BakeRows& sink, const Checkpoint& check = {});
}

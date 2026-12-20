#pragma once

#include <pyrrha/material_raster.h>
#include <pyrrha/normal_rotation.h>

namespace pyrrha
{
using NormalImage = std::vector<NormalRgb16>;
using RegionCoefficients = std::vector<std::vector<double>>; // region, then non-neutral layer

struct NormalRegions
{
    std::uint32_t count = 1;
    // One partition of unity per receiver vertex. Empty for a single region.
    std::vector<double> weights;
};

enum NormalArea : std::uint8_t
{
    outsideAtlas = 0,
    coveredAtlas = 1,
    paddedAtlas = 2
};
enum RotationRisk : std::uint8_t
{
    rotationBack = 1,
    rotationNearPole = 2,
    rotationPole = 4,
    rotationSideChange = 8
};

struct NormalLayout
{
    std::uint32_t width, height, regions;
    bool invertGreen;
    NormalImage neutral;
    std::vector<std::uint8_t> area;
    Indices donors; // one row-major source index per padded texel
    // UNORM16 per texel, interleaved. The final region is the remainder.
    std::vector<std::uint16_t> weights;
};

struct RotationLayer
{
    std::vector<RotationCode> codes;
    std::vector<std::uint8_t> risk; // covered texels only
};

enum MixFlag : std::uint8_t
{
    mixCovered = 1,
    mixBack = 2,
    mixLong = 4
};

struct MixedNormals
{
    NormalImage image;
    std::vector<std::uint8_t> flags;            // one byte per pixel, zero outside true coverage
    std::uint32_t back = 0, beyondHalfTurn = 0; // covered pixels only
};

// Images must share one material layout, orientation and color convention.
// Build and add layers before concurrent evaluation. Indices start at zero.
class NormalAtlas
{
  public:
    NormalAtlas(const MaterialRaster& raster, const Indices& triangles, const NormalRegions& regions,
                NormalImage neutral, bool invertGreen, const Checkpoint& check = {});
    const NormalLayout& layout() const { return data; }
    const std::vector<RotationLayer>& layers() const { return planes; }
    void add(const NormalImage& image, const Checkpoint& check = {});
    MixedNormals mix(const RegionCoefficients& table, const Checkpoint& check = {}) const;

  private:
    friend struct NormalArchive;
    NormalAtlas() = default;
    NormalLayout data;
    std::vector<RotationLayer> planes;
};
}

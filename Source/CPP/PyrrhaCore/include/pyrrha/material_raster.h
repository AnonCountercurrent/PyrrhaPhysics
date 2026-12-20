#pragma once

#include <pyrrha/material_map.h>

namespace pyrrha
{
struct UvLayout
{
    const Indices& triangles; // ordered receiver vertex IDs
    const std::vector<float>& uv; // interleaved receiver UVs in [0,1]
    const Indices& ids; // UV ID per receiver corner
};

struct UvStats
{
    double area = 0; // summed unsigned receiver triangle areas
    std::uint32_t islands = 0, seams = 0, boundary = 0, mirrored = 0;
    std::uint32_t covered = 0, missedSource = 0, missedReceiver = 0, missedIslands = 0;
};

struct PaddingStats
{
    std::uint32_t radius=0, filled=0, contested=0;
};

struct Texel
{
    static constexpr std::uint32_t empty = std::numeric_limits<std::uint32_t>::max();
    std::uint32_t triangle = empty; // source face
    float u = 0, v = 0; // source barycentrics (1-u-v,u,v)
    bool valid() const { return triangle != empty; }
    std::array<double,3> weights() const;
};

// Opt in when constructing the raster. Zero retains the legacy unpadded path.
struct SeamPadding
{
    unsigned radius = 0;
};

struct SeamSample
{
    std::uint32_t pixel; // outside coverage, sorted in output order
    Texel edge;          // material coordinates on this side of a UV cut
    float fraction;      // donor to boundary in units of a first-ring step
};

class MaterialRaster
{
public:
    // Own the immutable material map. The layout is needed only at setup.
    MaterialRaster(MaterialMap map, UvLayout uv, std::uint32_t width, std::uint32_t height,
                   const Checkpoint& check = {}, SeamPadding seams = {});
    // Donors are actual texels. Blank and already covered pixels have no donor.
    // Calling setPadding selects nearest-color padding. Changes take effect
    // only after successful computation, including clearing any seam samples.
    void setPadding(unsigned radius, const Checkpoint& check = {});
    const PaddingStats& padding() const { return paddingInfo; }
    std::uint32_t donor(std::uint32_t i) const;
    bool contested(std::uint32_t i) const;
    const std::vector<SeamSample>& seamSamples() const { return border; }
    const MaterialMap& map() const { return material; }
    const UvStats& stats() const { return counts; }
    const Indices& islands() const { return charts; } // per receiver triangle
    std::uint32_t width() const { return w; }
    std::uint32_t height() const { return h; }
    const std::vector<Texel>& pixels() const { return texels; } // top row first
    std::array<double,3> receiverWeights(const Texel& texel) const;

private:
    MaterialMap material;
    UvStats counts;
    Indices charts, donors;
    PaddingStats paddingInfo;
    std::vector<SeamSample> border;
    std::uint32_t w, h;
    std::vector<Texel> texels;
};
}

#include <pyrrha/normal_atlas.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>
#include <utility>

namespace pyrrha
{
namespace
{
using Index = std::uint32_t;
constexpr NormalRgb16 flat{32768, 32768, 65535};

void require(bool valid, const char* what)
{
    if (!valid) throw std::invalid_argument(what);
}

void checkpoint(const Checkpoint& check, std::size_t index = 0)
{
    if (check && index % 8192 == 0) check();
}

void verifyRegions(const NormalRegions& regions, std::size_t vertices, const Checkpoint& check)
{
    const auto count = regions.count;
    require(count > 0 && count <= 16, "Expected 1 to 16 normal regions");
    require(regions.weights.size() == (count == 1 ? 0 : count * vertices), "Wrong vertex region count");
    if (count == 1) return;
    for (std::size_t i = 0; i < vertices; ++i)
    {
        checkpoint(check, i);
        double sum = 0;
        for (Index k = 0; k < count; ++k)
        {
            const double x = regions.weights[count * i + k];
            require(x >= 0 && x <= 1, "Invalid region weight");
            sum += x;
        }
        require(std::abs(sum - 1) <= 1.e-6, "Region weights must sum to one");
    }
}

void assignWeights(const MaterialRaster& raster, const Indices& triangles, const NormalRegions& regions,
                   Index pixel, std::uint16_t* output)
{
    const auto& texel = raster.pixels()[pixel];
    const auto face = raster.map().cells()[texel.triangle].receiver;
    const auto bary = raster.receiverWeights(texel);
    const auto count = regions.count;
    double weights[16]{};
    double sum = 0;
    for (Index v = 0; v < 3; ++v)
    {
        const auto base = std::size_t(triangles[3 * face + v]) * count;
        for (Index k = 0; k < count; ++k)
        {
            const double x = bary[v] * regions.weights[base + k];
            weights[k] += x;
            sum += x;
        }
    }
    // Quantize cumulative weights, then difference. Every prefix is within
    // half a code and there can be no negative final remainder.
    unsigned last = 0;
    double cumulative = 0;
    for (Index k = 0; k < count - 1; ++k)
    {
        cumulative += weights[k];
        const auto prefix =
            static_cast<unsigned>(std::lround(std::clamp(cumulative / sum, 0., 1.) * 65535));
        require(prefix >= last, "Invalid region interpolation");
        output[k] = static_cast<std::uint16_t>(prefix - last);
        last = prefix;
    }
}

void checkImage(const NormalLayout& data, const NormalImage& pixels, const Checkpoint& check)
{
    require(pixels.size() == data.area.size(), "Wrong normal image size");
    std::size_t n = 0;
    for (Index i = 0; i < data.area.size(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] == outsideAtlas) require(pixels[i] == flat, "Invalid normal background");
        if (data.area[i] == paddedAtlas)
            require(pixels[i] == pixels[data.donors[n++]], "Changed normal padding");
    }
}

std::uint8_t flags(const EncodedRotation& delta)
{
    return (delta.back ? rotationBack : 0) | (delta.nearAntipode() ? rotationNearPole : 0) |
           (delta.antipodal ? rotationPole : 0) | (delta.sideChanged ? rotationSideChange : 0);
}

void validate(const RegionCoefficients& table, Index regions, std::size_t layers)
{
    require(table.size() == regions, "Wrong normal region table size");
    for (const auto& row : table)
    {
        require(row.size() == layers, "Wrong normal layer table size");
        double total = 0;
        for (auto x : row)
            total += std::abs(x);
        require(total <= 16., "Invalid normal coefficients");
    }
}
}

NormalAtlas::NormalAtlas(const MaterialRaster& raster, const Indices& triangles,
                         const NormalRegions& regions, NormalImage neutral, bool invertGreen,
                         const Checkpoint& check)
{
    checkpoint(check);
    const auto vertices = static_cast<Index>(raster.map().anchors().size());
    require(vertices && topologyHash(vertices, triangles) == raster.map().receiverHash(),
            "Changed normal receiver");
    const auto& stats = raster.stats();
    require(stats.covered && !stats.missedIslands && !stats.missedReceiver && !stats.missedSource,
            "Incomplete normal coverage");
    require(raster.seamSamples().empty(), "Normal atlas requires nearest-color padding");
    require(!raster.padding().contested, "Overlapping normal padding");
    verifyRegions(regions, vertices, check);
    const auto count = raster.pixels().size();
    require(count == neutral.size() && count == std::size_t(raster.width()) * raster.height(),
            "Wrong neutral size");
    data.width = raster.width();
    data.height = raster.height();
    data.invertGreen = invertGreen;
    data.regions = regions.count;
    data.neutral = std::move(neutral);
    data.area.resize(count);
    data.donors.reserve(raster.padding().filled);
    const auto stride = data.regions - 1;
    data.weights.resize(stride * count);
    for (Index i = 0; i < count; ++i)
    {
        checkpoint(check, i);
        if (raster.pixels()[i].valid())
        {
            data.area[i] = coveredAtlas;
            decodeNormal(data.neutral[i], invertGreen);
            if (stride) assignWeights(raster, triangles, regions, i, &data.weights[stride * i]);
        }
        else if (raster.donor(i) != Texel::empty)
        {
            data.area[i] = paddedAtlas;
            data.donors.push_back(raster.donor(i));
        }
    }
    checkImage(data, data.neutral, check);
    if (stride)
    {
        std::size_t donor = 0;
        for (Index i = 0; i < count; ++i)
        {
            checkpoint(check, i);
            if (data.area[i] == paddedAtlas)
                std::copy_n(&data.weights[stride * data.donors[donor++]], stride,
                            &data.weights[stride * i]);
        }
    }
    checkpoint(check);
}

void NormalAtlas::add(const NormalImage& image, const Checkpoint& check)
{
    checkpoint(check);
    checkImage(data, image, check);
    RotationLayer layer;
    layer.codes.resize(image.size());
    layer.risk.resize(image.size());
    for (Index i = 0; i < image.size(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] != coveredAtlas) continue;
        NormalFrame frame(data.neutral[i], data.invertGreen);
        auto delta = frame.encode(image[i]);
        layer.codes[i] = delta.code;
        layer.risk[i] = flags(delta);
    }
    std::size_t donor = 0;
    for (Index i = 0; i < image.size(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] == paddedAtlas) layer.codes[i] = layer.codes[data.donors[donor++]];
    }
    checkpoint(check);
    planes.push_back(std::move(layer));
}

MixedNormals NormalAtlas::mix(const RegionCoefficients& table, const Checkpoint& check) const
{
    checkpoint(check);
    validate(table, data.regions, planes.size());
    MixedNormals output;
    output.image = data.neutral;
    output.flags.resize(data.area.size());
    const auto stride = data.regions - 1;
    std::vector<std::size_t> active;
    for (std::size_t layer = 0; layer < planes.size(); ++layer)
        if (std::any_of(table.begin(), table.end(), [&](const auto& row) { return row[layer] != 0; }))
            active.push_back(layer);
    for (Index i = 0; i < data.area.size(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] != coveredAtlas) continue;
        NormalMix blend;
        for (auto layer : active)
        {
            const double last = table.back()[layer];
            double factor = last;
            for (Index k = 0; k < stride; ++k)
                factor += (table[k][layer] - last) * (data.weights[i * stride + k] / 65535.);
            blend.add(planes[layer].codes[i], factor);
        }
        if (blend.radians() != 0)
        {
            NormalFrame frame(data.neutral[i], data.invertGreen);
            output.image[i] = encodeNormal(frame.direction(blend), data.invertGreen);
        }
        auto& bits = output.flags[i];
        bits = mixCovered;
        if (output.image[i][2] < 32768)
        {
            bits |= mixBack;
            ++output.back;
        }
        if (blend.exceedsHalfTurn())
        {
            bits |= mixLong;
            ++output.beyondHalfTurn;
        }
    }
    std::size_t donor = 0;
    for (Index i = 0; i < data.area.size(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] == paddedAtlas) output.image[i] = output.image[data.donors[donor++]];
    }
    checkpoint(check);
    return output;
}
}

#include "atlas.h"
#include "png.h"
#include "digest.h"

#include <array>
#include <stdexcept>

namespace pyrrha::bake
{
NormalImage checkPixels(const fs::path& directory, const Json& metadata, const MaterialRaster& grid,
                        const BakeInput& input, std::size_t frameIndex, const Checkpoint& cancel)
{
    const auto& s = input.spec();
    const auto& m = input.mesh();
    const auto normal = decodedPngHash(directory / "normal.png", s.width, s.height, 16, cancel);
    const auto risk = decodedPngHash(directory / "risk.png", s.width, s.height, 8, cancel);
    if (normal != metadata.at("normal").at("decodedSha256") ||
        risk != metadata.at("risk").at("decodedSha256"))
        throw std::runtime_error("Atlas PNG differs from its reviewed pixel digest");

    // Re-evaluate the exact sampled frame. The baked float-to-code rule also
    // applies to background and padded values. No normalization at this step.
    const auto sample = input.sample(frameIndex);
    Digest mask, distance, color;
    NormalImage result(grid.pixels().size());
    auto capture = [&](unsigned int first, const std::vector<BakedTexel>& block) {
        auto i = std::size_t(first) * s.width;
        std::vector<unsigned char> flags;
        std::vector<float> mm;
        flags.reserve(block.size() * 3);
        mm.reserve(block.size());
        for (const auto& texel : block)
        {
            auto& rgb = result.at(i++);
            for (unsigned k = 0; k < 3; ++k)
                rgb[k] = static_cast<std::uint16_t>(encodeChannel(texel.direction[k], 16));
            for (auto bit : {sampleValid, sampleBack, sampleFar})
                flags.push_back((texel.flags & bit) ? 255 : 0);
            mm.push_back(texel.distanceMm);
        }
        mask.update(flags.data(), flags.size());
        distance.update(mm.data(), mm.size() * sizeof(float));
        color.update(&result[first * s.width], sizeof(NormalRgb16) * block.size());
    };
    const auto stats = bakePose(grid, sample.source(m), sample.receiver(m), {s.deviationMm, s.invertGreen},
                                capture, cancel);
    if (normal != color.finish() || risk != mask.finish() ||
        distance.finish() != metadata.at("deviation").at("sha256") ||
        fileStats(stats) != metadata.at("stats"))
        throw std::runtime_error("Atlas source differs from the baked pose");
    return result;
}
}

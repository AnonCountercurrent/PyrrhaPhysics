#include "mix.h"
#include "package.h"
#include "png.h"
#include "digest.h"

#include <cstdlib>

#include <algorithm>
#include <cstring>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
void require(bool ok, const char* reason)
{
    if (!ok) throw std::runtime_error(reason);
}

std::string number(int frame, std::size_t width)
{
    auto value = std::to_string(std::abs(std::int64_t(frame)));
    if (value.size() < width) value.insert(0, width - value.size(), '0');
    return (frame < 0 ? "-" : "") + value;
}

Json raster(Package* output, const fs::path& folder, const std::string& label, const NormalLayout& base,
            const MixedNormals& samples, bool risk, const Checkpoint& cancel)
{
    const auto path = folder / label;
    const unsigned bits = risk ? 8 : 16;
    std::unique_ptr<Png> writer;
    if (output)
    {
        output->track(label);
        output->track(label + ".codec");
        writer = std::make_unique<Png>(path, base.width, base.height, bits);
    }
    const auto stride = base.width * (risk ? 3 : 6);
    Digest expected;
    std::vector<unsigned char> block;
    for (unsigned y = 0; y < base.height; y += 32)
    {
        cancel();
        const auto first = std::size_t(y) * base.width;
        const auto rows = std::min(32u, base.height - y);
        block.resize(stride * rows);
        if (!risk)
            std::memcpy(block.data(), &samples.image[first], block.size());
        else
            for (unsigned i = 0; i < rows * base.width; ++i)
            {
                const auto flag = samples.flags[first + i];
                block[3 * i] = (flag & mixCovered) ? 255 : 0;
                block[3 * i + 1] = (flag & mixBack) ? 255 : 0;
                block[3 * i + 2] = (flag & mixLong) ? 255 : 0;
            }
        expected.update(block.data(), block.size());
        if (writer) writer->append(block);
    }
    const auto raw = expected.finish();
    if (writer) require(writer->finish(cancel) == raw, "PNG writer changed mixed pixels");
    auto info = checkedAsset(folder, label, cancel);
    if (!writer)
        require(decodedPngHash(path, base.width, base.height, bits, cancel) == raw,
                "Mixed PNG does not reproduce the requested pixel values");
    info["bitsPerChannel"] = bits;
    info["decodedSha256"] = raw;
    return info;
}

Json description(const LoadedAtlas& loaded, const MixRequest& request, const std::string& stamp)
{
    const auto& base = loaded.atlas.layout();
    return {{"format", "pyrrha.normalMixOutput"},
            {"version", request.source.at("version")},
            {"requestSha256", stamp},
            {"request", request.source},
            {"width", base.width},
            {"height", base.height},
            {"colorSpace", "linear"},
            {"origin", "upperLeft"},
            {"normalChannels", {"tangent", base.invertGreen ? "negativeBitangent" : "bitangent", "normal"}},
            {"riskChannels", {"covered", "nonPositiveZ", "beyondHalfTurn"}},
            {"covered", loaded.report.at("covered")},
            {"padded", loaded.report.at("padded")},
            {"uvSet", loaded.report.at("material").at("uvSet")},
            {"layoutSha256", loaded.report.at("material").at("layoutSha256")},
            {"outputs", Json::array()}};
}
}

Json runMix(bool verify, const fs::path& input, const std::string& expected, const fs::path& atlas,
            const Progress& progress, const Checkpoint& cancel)
{
    cancel();
    require(input.filename() == (verify ? "mixed.json" : "mix.json"), "Expected mix.json or mixed.json");
    auto parent = input.parent_path();
    checkPackagePath(parent);
    progress("validating", 0, 0, 0);
    auto source = readManifest(input, expected, verify ? (32ull << 20) : (16ull << 20), true);
    auto& options = verify ? source.at("request") : source;
    const auto atlasHash = atlasToken(options.at("atlasSha256"), 64);
    auto loaded = readAtlas(atlas, atlasHash, cancel);
    const auto stamp = verify ? atlasToken(source.at("requestSha256"), 64) : expected;
    auto request = parseMix(verify ? options : std::move(options), loaded);
    auto report = description(loaded, request, stamp);
    const auto total = request.frames.size();
    std::unique_ptr<Package> delivery;
    auto folder = parent;
    if (verify)
    {
        require(source.at("outputs").is_array() && source.at("outputs").size() == total,
                "Incomplete mix output list");
    }
    else
    {
        require(parent.filename().u8string() == request.source.at("id"), "Wrong mix folder");
        folder = parent / "textures";
        delivery = std::make_unique<Package>(
            folder, std::initializer_list<const char*>{"mixed.json", "mixed.sha256"});
        folder = delivery->staging();
    }

    const auto& base = loaded.atlas.layout();
    for (std::size_t k = 0; k < total; ++k)
    {
        cancel();
        int frame = request.frames[k];
        progress(verify ? "checkingMix" : "mixing", k, total, frame);
        auto maps = loaded.atlas.mix(request.coefficients[k], cancel);
        // Maya 2022 can miss six-digit single frames and interpret a leading minus
        // as a filename prefix. Preserve scene time separately from the image index.
        const auto index = request.sequential ? static_cast<int>(k + 1) : frame;
        const auto suffix = "." + number(index, request.sequential ? 4 : 6) + ".png";
        auto image = raster(delivery.get(), folder, "normal" + suffix, base, maps, false, cancel);
        auto flags = raster(delivery.get(), folder, "risk" + suffix, base, maps, true, cancel);
        Json output = {{"frame", frame},
                       {"normal", std::move(image)},
                       {"risk", std::move(flags)},
                       {"nonPositiveZ", maps.back},
                       {"beyondHalfTurn", maps.beyondHalfTurn}};
        if (request.sequential) output["fileFrame"] = index;
        if (verify) require(output == source.at("outputs").at(k), "Mix frame or asset verification failed");
        report["outputs"].push_back(std::move(output));
    }
    cancel();
    std::string hash = expected;
    if (verify)
        require(source == report, "Inconsistent mixed texture metadata");
    else
    {
        const auto contents = report.dump() + "\n";
        require(contents.size() <= (32ull << 20), "Mix manifest exceeds 32 MiB");
        hash = writeText(folder / "mixed.json", contents);
        writeText(folder / "mixed.sha256", hash + "\n");
        require(readManifest(folder / "mixed.json", hash, 32ull << 20, true) == report,
                "Changed mixed texture manifest");
    }
    readManifest(input, expected, verify ? (32ull << 20) : (16ull << 20), true);
    readManifest(atlas, atlasHash, 4ull << 20, true);
    Json response = {{"mixSha256", hash}, {"report", std::move(report)}};
    progress(verify ? "checkedMix" : "publishingMix", total, total, request.frames.back());
    cancel();
    if (delivery) delivery->publish();
    return response;
}
}

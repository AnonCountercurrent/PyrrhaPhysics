#include "mix.h"

#include <cmath>
#include <limits>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
void require(bool good, const char* why)
{
    if (!good) throw std::invalid_argument(why);
}

int frameNumber(const Json& value)
{
    require(value.is_number_integer(), "Expected an integer mix frame");
    if (value.is_number_unsigned())
        require(value.get<std::uint64_t>() <= std::uint64_t(std::numeric_limits<int>::max()),
                "Invalid mix frame");
    const auto n = value.get<std::int64_t>();
    require(n >= std::numeric_limits<int>::min() && n <= std::numeric_limits<int>::max(),
            "Invalid mix frame");
    return static_cast<int>(n);
}

RegionCoefficients table(const Json& values, std::size_t regions, std::size_t layers)
{
    require(values.is_array() && values.size() == regions, "Incorrect number of mix regions");
    RegionCoefficients result;
    for (const auto& row : values)
    {
        require(row.is_array() && row.size() == layers, "Incorrect number of mix layers");
        auto& weights = result.emplace_back();
        double total = 0;
        for (const auto& value : row)
        {
            require(value.is_number(), "Expected a numeric layer coefficient");
            const auto weight = value.get<double>();
            total += std::abs(weight);
            weights.push_back(weight);
        }
        require(total <= 16, "Layer coefficients exceed the allowed range");
    }
    return result;
}
}

MixRequest parseMix(Json request, const LoadedAtlas& source)
{
    require(request.is_object() && request.at("format") == "pyrrha.normalMix" &&
                request.at("version").is_number_integer(),
            "Unsupported mix request");
    const bool sequential = request.at("version") == 2;
    require((request.at("version") == 1 && request.size() == 8) ||
                (sequential && request.size() == 9 && request.at("naming") == "sequence"),
            "Unsupported mix version or file naming");
    atlasToken(request.at("id"), 32);
    auto& poses = source.report.at("poses");
    auto& names = request.at("layers");
    require(request.at("atlasSha256") == source.hash &&
                request.at("regions") == source.report.at("regions") &&
                request.at("neutral") == poses[0].at("name") && names.is_array() &&
                names.size() == poses.size() - 1,
            "Mix request does not match the selected atlas");
    for (std::size_t i = 0; i < names.size(); ++i)
        require(names.at(i) == poses.at(i + 1).at("name"), "Incorrect layer name or order");
    const auto& samples = request.at("samples");
    require(samples.is_array() && !samples.empty() && samples.size() <= 4096,
            "Expected 1 to 4096 mix frames");
    MixRequest result;
    result.sequential = sequential;
    for (const auto& item : samples)
    {
        require(item.is_object() && item.size() == 2, "Invalid mix frame record");
        auto frame = frameNumber(item.at("frame"));
        require(result.frames.empty() || result.frames.back() < frame,
                "Expected strictly increasing mix frames");
        result.frames.push_back(frame);
        result.coefficients.push_back(
            table(item.at("coefficients"), request.at("regions").size(), names.size()));
    }
    result.source = std::move(request);
    return result;
}
}

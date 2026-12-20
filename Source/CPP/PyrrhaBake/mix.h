#pragma once

#include "atlas.h"

namespace pyrrha::bake
{
struct MixRequest
{
    Json source;
    bool sequential = false;
    std::vector<int> frames;
    std::vector<RegionCoefficients> coefficients;
};

MixRequest parseMix(Json request, const LoadedAtlas& source);
Json runMix(bool verify, const fs::path& input, const std::string& expected, const fs::path& atlas,
            const Progress& progress, const Checkpoint& cancel);
}

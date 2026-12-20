#pragma once

#include "files.h"
#include <nlohmann/json.hpp>

namespace pyrrha::bake
{
using Json = nlohmann::json;
std::string sha256(const std::string& data);
std::string writeText(const fs::path& path, const std::string& value);
Json readManifest(const fs::path& path, const std::string& expected, std::uintmax_t limit,
                  bool strict=false);
unsigned encodeChannel(float value,unsigned bits);
// Shared signed-RGB quantization, risk channels and deviation encoding.
struct PosePixels
{
    std::vector<unsigned char> color, mask;
    std::vector<float> distance;
    unsigned covered=0,padded=0,back=0,beyond=0,opposed=0,left=0;
    PosePixels(const std::vector<BakedTexel>& pixels, unsigned bits);
};

Json checkedAsset(const fs::path& folder,const std::string& name,const Checkpoint& check);
Json fileStats(const BakeStats& stats);
void verifyPose(const fs::path& folder, const PoseFormat& format, const Json& stats,
                const std::string& expected, const Checkpoint& check);
}

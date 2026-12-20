#include "atlas.h"

#include <algorithm>
#include <cmath>
#include <limits>
#include <map>
#include <set>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
void require(bool test, const char* error)
{
    if (!test) throw std::invalid_argument(error);
}

}

std::string atlasToken(const Json& value, std::size_t n)
{
    auto token = value.get<std::string>();
    require(token.size() == n && token.find_first_not_of("0123456789abcdef") == std::string::npos,
            "Expected a lowercase hexadecimal atlas identifier or digest");
    return token;
}

std::string atlasLabel(const Json& value)
{
    const auto name = value.get<std::string>();
    require(!name.empty() && name.size() <= 128 && name.front() != ' ' && name.back() != ' ' &&
                name.find_first_of("/\\") == std::string::npos &&
                std::none_of(name.begin(), name.end(), [](unsigned char c) { return c < 32 || c == 127; }),
            "Invalid region or pose label");
    return name;
}

AtlasPose atlasPose(const Json& doc)
{
    require(doc.is_object() && doc.size() == 5 && doc.at("frame").is_number_integer(),
            "Invalid atlas pose selection");
    const auto& frame = doc.at("frame");
    require(frame.is_number_unsigned()
                ? frame.get<std::uint64_t>() <= std::uint64_t(std::numeric_limits<int>::max())
                : (frame.get<std::int64_t>() >= std::numeric_limits<int>::min() &&
                   frame.get<std::int64_t>() <= std::numeric_limits<int>::max()),
            "Invalid atlas frame");
    return {atlasLabel(doc.at("name")), atlasToken(doc.at("snapshotId"), 32),
            atlasToken(doc.at("snapshotSha256"), 64), atlasToken(doc.at("batchSha256"), 64),
            frame.get<int>()};
}

void validateAtlasSources(const std::vector<AtlasPose>& poses)
{
    std::set<std::string> names;
    std::set<std::pair<std::string, int>> frames;
    std::map<std::string, std::pair<std::string, std::string>> digests;
    for (const auto& entry : poses)
    {
        require(names.insert(entry.name).second && frames.emplace(entry.id, entry.frame).second,
                "Duplicate atlas name or pose");
        const auto keys = std::make_pair(entry.snapshotHash, entry.batchHash);
        require(digests.emplace(entry.id, keys).first->second == keys,
                "Conflicting digests for one snapshot");
    }
}

AtlasSelection readSelection(const fs::path& file, const std::string& hash)
{
    require(file.filename() == "selection.json", "Expected selection.json");
    const auto dir = fs::canonical(file.parent_path());
    const auto root = dir.parent_path().parent_path();
    require(dir.parent_path() == root / "atlases" && root.filename() == "pyrrha" &&
                root.parent_path().filename() == "data" && fs::canonical(file) == dir / "selection.json",
            "Expected a project atlas directory");
    auto doc = readManifest(file, hash, 32ull << 20, true);
    require(doc.is_object() && doc.size() == 8 && doc.at("format") == "pyrrha.normalSelection" &&
                doc.at("version").is_number_integer() && doc.at("version") == 1 &&
                doc.at("allowDistinctNodes").is_boolean(),
            "Unsupported atlas selection");
    AtlasSelection selection;
    selection.root = root;
    selection.id = atlasToken(doc.at("id"), 32);
    require(dir.filename().u8string() == selection.id, "Wrong atlas folder");
    selection.allowDistinctNodes = doc.at("allowDistinctNodes").get<bool>();
    const auto& layers = doc.at("layers");
    require(layers.is_array() && !layers.empty() && layers.size() <= 64, "Expected 1 to 64 atlas layers");
    selection.poses.push_back(atlasPose(doc.at("neutral")));
    for (const auto& entry : layers)
        selection.poses.push_back(atlasPose(entry));
    validateAtlasSources(selection.poses);
    const auto& regions = doc.at("regions");
    const auto& weights = doc.at("weights");
    require(regions.is_array() && !regions.empty() && regions.size() <= 16 && weights.is_array() &&
                (regions.size() == 1) == weights.empty() && weights.size() % regions.size() == 0,
            "Invalid atlas regions or partition");
    std::set<std::string> names;
    for (const auto& r : regions)
    {
        const auto name = atlasLabel(r);
        require(names.insert(name).second, "Duplicate atlas region name");
        selection.regions.push_back(name);
    }
    selection.partition.count = static_cast<std::uint32_t>(regions.size());
    selection.partition.weights.reserve(weights.size());
    for (const auto& w : weights)
    {
        require(w.is_number() && w >= 0 && w <= 1, "Invalid atlas weight");
        selection.partition.weights.push_back(w.get<double>());
    }
    return selection;
}
}

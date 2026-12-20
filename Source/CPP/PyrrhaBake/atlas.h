#pragma once

#include "batch.h"
#include <pyrrha/normal_archive.h>

namespace pyrrha::bake
{
struct AtlasPose
{
    std::string name, id, snapshotHash, batchHash;
    int frame;
};

struct AtlasSelection
{
    fs::path root; // project data/pyrrha
    std::string id;
    bool allowDistinctNodes;
    std::vector<AtlasPose> poses; // neutral first
    std::vector<std::string> regions;
    NormalRegions partition;
};

struct AtlasReview
{
    Json report;
    std::string hash;
    NormalArchive archive;
};

struct LoadedAtlas
{
    Json report;
    std::string review, hash;
    NormalAtlas atlas;
};

std::string atlasToken(const Json& value, std::size_t n);
std::string atlasLabel(const Json& value);
AtlasPose atlasPose(const Json& doc);
void validateAtlasSources(const std::vector<AtlasPose>& poses);
Json rotationStats(const RotationLayer& layer, const Checkpoint& cancel);
LoadedAtlas readAtlas(const fs::path& file, const std::string& expected, const Checkpoint& cancel);
Json verifyAtlas(const fs::path& file, const std::string& expected, const Progress& progress,
                 const Checkpoint& cancel);
Json publishAtlas(const fs::path& file, const std::string& expected, const std::string& review,
                  const Progress& progress, const Checkpoint& cancel);

AtlasSelection readSelection(const fs::path& file, const std::string& hash);
AtlasReview inspectAtlas(const fs::path& file, const std::string& hash, const Progress& progress,
                         const Checkpoint& cancel);
NormalImage checkPixels(const fs::path& directory, const Json& metadata, const MaterialRaster& grid,
                        const BakeInput& input, std::size_t frameIndex, const Checkpoint& cancel);
}

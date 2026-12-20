#include "atlas.h"
#include <pyrrha/version.h>

#include <algorithm>
#include <memory>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
void require(bool test, const char* error)
{
    if (!test) throw std::runtime_error(error);
}

Json identity(const Json& snapshot)
{
    const auto& source = snapshot.at("source");
    const auto& receiver = snapshot.at("receiver");
    return {{"sourceId", source.at("shapeId")},
            {"clothId", source.at("clothId")},
            {"receiverId", receiver.at("shapeId")},
            {"wrapId", receiver.at("wrapId")},
            {"bindingHash", receiver.at("bindingHash")}};
}

Json material(const Json& snapshot)
{
    const auto& src = snapshot.at("source");
    const auto& low = snapshot.at("receiver");
    return {{"layoutSha256", snapshot.at("layoutSha256")},
            {"fps", snapshot.at("fps")},
            {"receiverKind", low.at("kind")},
            {"receiverTopology", low.at("topologyHash")},
            {"vertices", low.at("vertices")},
            {"uvSet", low.at("uvSet")},
            {"sourceTopology", src.at("topologyHash")},
            {"denominator", snapshot.at("denominator")},
            {"texture", snapshot.at("texture")}};
}

struct Source
{
    fs::path folder;
    std::unique_ptr<BakeInput> input;
    Json snapshot, batch;
    void open(const fs::path& root, const AtlasPose& item, const Progress& progress,
              const Checkpoint& cancel)
    {
        if (input && input->spec().id == item.id) return;
        input.reset();
        batch.clear();
        folder = root / "bakes" / item.id;
        require(fs::canonical(folder) == folder, "Redirected atlas source");
        auto path = folder / "snapshot.json";
        snapshot = readManifest(path, item.snapshotHash, 64ull << 20, true);
        input = std::make_unique<BakeInput>(path, cancel);
        require(input->spec().id == item.id && input->hash() == item.snapshotHash, "Wrong source snapshot");
        require(input->spec().bits == 16, "Atlas requires linear RGB16 maps");
        batch = verifiedBatch(folder / "textures", *input, item.batchHash, progress, cancel);
    }
    std::size_t index(int frame) const
    {
        const auto& frames = input->spec().frames;
        auto pos = std::lower_bound(frames.begin(), frames.end(), frame);
        require(pos != frames.end() && *pos == frame, "Frame is missing from the atlas source");
        return pos - frames.begin();
    }
};

}

Json rotationStats(const RotationLayer& layer, const Checkpoint& cancel)
{
    unsigned back = 0, pole = 0, nearby = 0, changed = 0;
    for (std::size_t i = 0; i < layer.risk.size(); ++i)
    {
        if (i % 65536 == 0) cancel();
        auto flag = layer.risk[i];
        back += bool(flag & rotationBack);
        pole += bool(flag & rotationPole);
        nearby += bool(flag & rotationNearPole);
        changed += bool(flag & rotationSideChange);
    }
    return {
        {"nonPositiveZ", back}, {"antipodal", pole}, {"nearAntipode", nearby}, {"sideChanged", changed}};
}

namespace
{
std::unique_ptr<MaterialRaster> prepare(const BakeInput& input, const AtlasSelection& choice,
                                        const Checkpoint& cancel)
{
    const auto& s = input.spec();
    const auto& m = input.mesh();
    const auto count = std::size_t(s.width) * s.height;
    const auto planes = 7 + 2 * (choice.regions.size() - 1) + 5 * (choice.poses.size() - 1);
    // Upper bound includes an index per texel for an unknown padding footprint.
    require(count * (planes + 4) <= (1ull << 30),
            "Atlas exceeds 1 GiB plane budget. Reduce size or layers.");
    MaterialMap map(m.source(), m.receiver(), {s.denominator}, cancel);
    auto grid = std::make_unique<MaterialRaster>(std::move(map), m.layout(), s.width, s.height, cancel);
    grid->setPadding(s.padding, cancel);
    return grid;
}
}

AtlasReview inspectAtlas(const fs::path& file, const std::string& hash, const Progress& progress,
                         const Checkpoint& cancel)
{
    cancel();
    progress("validating", 0, 0, 0);
    auto selection = readSelection(file, hash);
    const auto total = selection.poses.size();
    std::unique_ptr<MaterialRaster> grid;
    std::unique_ptr<NormalAtlas> atlas;
    Source source;
    Json common, nodes, poses = Json::array();
    bool distinct = false;
    for (std::size_t i = 0; i < total; ++i)
    {
        cancel();
        const auto& item = selection.poses[i];
        progress("checkingSource", i, total, item.frame);
        source.open(selection.root, item, progress, cancel);
        const auto index = source.index(item.frame);
        const auto surface = material(source.snapshot);
        const auto owners = identity(source.snapshot);
        if (!i)
        {
            common = surface;
            nodes = owners;
            progress("mapping", i, total, item.frame);
            grid = prepare(*source.input, selection, cancel);
        }
        require(surface == common, "Different atlas material layout, UV set or sampling");
        distinct |= owners != nodes;
        require(!distinct || selection.allowDistinctNodes, "Atlas inputs refer to different scene nodes");
        const auto& entry = source.batch.at("poses").at(index);
        const auto directory = source.folder / "textures" / ("frame-" + std::to_string(item.frame));
        const auto stamp = entry.at("sha256").get<std::string>();
        const auto meta = readManifest(directory / "pose.json", stamp, 65536, true);
        progress("checkingPixels", i, total, item.frame);
        auto image = checkPixels(directory, meta, *grid, *source.input, index, cancel);
        const auto& s = source.input->spec();
        verifyPose(directory, {s.width, s.height, item.frame, 16, s.invertGreen, s.deviationMm},
                   meta.at("stats"), stamp, cancel);
        progress("encoding", i, total, item.frame);
        Json risk = nullptr;
        if (!i)
            atlas =
                std::make_unique<NormalAtlas>(*grid, source.input->mesh().receiverFaces,
                                              selection.partition, std::move(image), s.invertGreen, cancel);
        else
        {
            atlas->add(image, cancel);
            risk = rotationStats(atlas->layers().back(), cancel);
        }
        const auto& origin = source.snapshot.at("source");
        poses.push_back({{"name", item.name},
                         {"frame", item.frame},
                         {"nodes", owners},
                         {"snapshotId", item.id},
                         {"snapshotSha256", item.snapshotHash},
                         {"batchSha256", item.batchHash},
                         {"poseSha256", stamp},
                         {"normalSha256", meta.at("normal").at("decodedSha256")},
                         {"cacheId", origin.at("cacheId")},
                         {"jobId", origin.at("jobId")},
                         {"inputHash", origin.at("inputHash")},
                         {"outputHash", origin.at("outputHash")},
                         {"sampleSha256", source.snapshot.at("samples").at(index).at("sha256")},
                         {"stats", meta.at("stats")},
                         {"rotation", risk}});
    }
    progress("packing", total, total, selection.poses.back().frame);
    source.input.reset();
    const auto covered = grid->stats().covered, padded = grid->padding().filled;
    grid.reset();
    auto archive = NormalArchive::pack(*atlas, cancel);
    const auto& base = atlas->layout();
    const auto dense =
        std::size_t(base.width) * base.height * (7 + 2 * (base.regions - 1) + 5 * atlas->layers().size()) +
        4ull * padded;
    Json report = {{"format", "pyrrha.normalReview"},
                   {"version", 1},
                   {"toolVersion", version()},
                   {"id", selection.id},
                   {"selectionSha256", hash},
                   {"material", common},
                   {"regions", selection.regions},
                   {"poses", std::move(poses)},
                   {"distinctNodes", distinct},
                   {"allowDistinctNodes", selection.allowDistinctNodes},
                   {"covered", covered},
                   {"padded", padded},
                   {"planeBytes", dense},
                   {"archiveBytes", archive.bytes.size()},
                   {"archiveSha256", archive.hash}};
    auto review = sha256(report.dump());
    readManifest(file, hash, 32ull << 20, true);
    cancel();
    return {std::move(report), std::move(review), std::move(archive)};
}
}

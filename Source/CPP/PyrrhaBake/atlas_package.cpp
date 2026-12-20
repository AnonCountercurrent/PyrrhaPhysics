#include "atlas.h"
#include "package.h"
#include "digest.h"

#include <algorithm>
#include <map>
#include <set>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
constexpr std::size_t limit = 1ull << 30;
void require(bool ok, const char* reason)
{
    if (!ok) throw std::invalid_argument(reason);
}

Json contract()
{
    return {{"file", "layers.bin"},
            {"codec", "PYRNORM1"},
            {"origin", "upperLeft"},
            {"colorSpace", "linear"},
            {"neutral", 0},
            {"direction", "signedTangent"},
            {"weights", "regionByLayer"},
            {"rotation", "axisAngleRadians"},
            {"filter", "decodeBeforeFiltering"}};
}

std::string neutralHash(const NormalImage& pixels, const Checkpoint& check)
{
    Digest receipt;
    constexpr auto width = 65536u;
    for (std::size_t i = 0; i < pixels.size(); i += width)
    {
        check();
        receipt.update(&pixels[i], std::min<std::size_t>(width, pixels.size() - i) * sizeof(NormalRgb16));
    }
    return receipt.finish();
}

void checkPoses(const Json& report, const NormalAtlas& atlas, const Checkpoint& check)
{
    const auto& items = report.at("poses");
    require(items.is_array() && items.size() > 1 && items.size() == atlas.layers().size() + 1,
            "Inconsistent atlas layer count");
    std::vector<AtlasPose> sources;
    bool distinct = false;
    std::map<std::string, Json> identities;
    for (std::size_t i = 0; i < items.size(); ++i)
    {
        check();
        const auto& item = items.at(i);
        require(item.is_object() && item.size() == 15, "Invalid atlas source record");
        auto pose = atlasPose({{"name", item.at("name")},
                               {"frame", item.at("frame")},
                               {"snapshotId", item.at("snapshotId")},
                               {"snapshotSha256", item.at("snapshotSha256")},
                               {"batchSha256", item.at("batchSha256")}});
        sources.push_back(pose);
        const auto& nodes = item.at("nodes");
        require(nodes.is_object() && nodes.size() == 5 && nodes.at("wrapId").is_string() &&
                    nodes.at("bindingHash").is_string(),
                "Invalid atlas node identities");
        for (const auto* field : {"sourceId", "clothId", "receiverId"})
            require(nodes.at(field).is_string() && !nodes.at(field).get_ref<const std::string&>().empty(),
                    "Missing atlas node identity");
        for (const auto* field : {"cacheId", "jobId"})
            require(item.at(field).is_string() && !item.at(field).get_ref<const std::string&>().empty(),
                    "Missing atlas cache identity");
        for (const auto* field : {"inputHash", "outputHash", "poseSha256", "sampleSha256", "normalSha256"})
            atlasToken(item.at(field), 64);
        const Json group = {nodes, item.at("jobId"), item.at("cacheId"), item.at("inputHash"),
                            item.at("outputHash")};
        require(identities.emplace(pose.id, group).first->second == group,
                "Inconsistent atlas source identity");
        distinct |= nodes != items.at(0).at("nodes");
        const auto& stats = item.at("stats");
        require(stats.at("covered") == report.at("covered") && stats.at("padded") == report.at("padded") &&
                    stats.at("paddingRadius") == report.at("material").at("texture").at("padding") &&
                    stats.at("contestedPadding") == 0,
                "Inconsistent source footprint");
        if (i)
            require(item.at("rotation") == rotationStats(atlas.layers()[i - 1], check),
                    "Different rotation statistics");
        else
            require(item.at("rotation").is_null() &&
                        item.at("normalSha256") == neutralHash(atlas.layout().neutral, check),
                    "Inconsistent neutral pixels");
    }
    validateAtlasSources(sources);
    require(report.at("distinctNodes") == distinct && report.at("allowDistinctNodes").is_boolean() &&
                (!distinct || report.at("allowDistinctNodes") == true),
            "Unapproved source identity difference");
}

void checkReport(const Json& report, const NormalAtlas& atlas, const Checkpoint& check)
{
    const auto& base = atlas.layout();
    require(report.is_object() && report.size() == 15 && report.at("version") == 1 &&
                report.at("format") == "pyrrha.normalReview" && report.at("toolVersion").is_string(),
            "Unsupported normal atlas report");
    atlasToken(report.at("id"), 32);
    atlasToken(report.at("selectionSha256"), 64);
    const auto& groups = report.at("regions");
    require(groups.is_array() && groups.size() == base.regions, "Incorrect atlas regions");
    std::set<std::string> seen;
    for (const auto& name : groups)
        require(seen.insert(atlasLabel(name)).second, "Duplicate atlas region");
    const auto& shape = report.at("material");
    for (const auto* key : {"layoutSha256", "receiverTopology", "sourceTopology"})
        atlasToken(shape.at(key), 64);
    const auto& texture = shape.at("texture");
    require(texture.at("width") == base.width && texture.at("height") == base.height &&
                texture.at("invertGreen") == base.invertGreen && texture.at("bits") == 16 &&
                texture.at("padding").is_number_unsigned() && texture.at("padding") <= 64 &&
                shape.at("uvSet").is_string() && !shape.at("uvSet").get_ref<const std::string&>().empty() &&
                shape.at("receiverKind").is_string() && shape.at("fps").is_number() &&
                shape.at("fps") > 0 && shape.at("vertices").is_number_unsigned() &&
                shape.at("vertices") > 0 && shape.at("denominator").is_number_unsigned() &&
                shape.at("denominator") > 0,
            "Inconsistent atlas material or texture");
    const auto dense = base.area.size() * (7 + 2 * (base.regions - 1) + 5 * atlas.layers().size()) +
                       4ull * base.donors.size();
    const auto count = std::count(base.area.begin(), base.area.end(), coveredAtlas);
    require(report.at("planeBytes") == dense && report.at("covered") == count &&
                report.at("padded") == base.donors.size(),
            "Inconsistent atlas footprint");
    checkPoses(report, atlas, check);
}

Json receipt(LoadedAtlas result)
{
    return {{"report", std::move(result.report)},
            {"reviewSha256", result.review},
            {"atlasSha256", result.hash}};
}
}

LoadedAtlas readAtlas(const fs::path& file, const std::string& expected, const Checkpoint& cancel)
{
    cancel();
    require(file.filename() == "atlas.json", "Expected atlas.json");
    const auto folder = file.parent_path();
    checkPackagePath(folder);
    auto doc = readManifest(file, expected, 4ull << 20, true);
    require(doc.is_object() && doc.size() == 5 && doc.at("format") == "pyrrha.normalAtlas" &&
                doc.at("version").is_number_integer() && doc.at("version") == 1 &&
                doc.at("contract") == contract(),
            "Unsupported atlas package");
    auto& report = doc.at("report");
    const auto review = atlasToken(doc.at("reviewSha256"), 64);
    require(review == sha256(report.dump()), "Wrong atlas review digest");
    const auto size = report.at("archiveBytes");
    require(size.is_number_unsigned() && size <= limit, "Atlas file too large");
    auto archiveHash = atlasToken(report.at("archiveSha256"), 64);
    NormalArchive data{readPacket(folder / "layers.bin", size.get<std::size_t>(), cancel), archiveHash};
    auto atlas = data.unpack(limit, cancel);
    checkReport(report, atlas, cancel);
    cancel();
    return {std::move(report), review, expected, std::move(atlas)};
}

Json verifyAtlas(const fs::path& file, const std::string& expected, const Progress& progress,
                 const Checkpoint& cancel)
{
    progress("verifyingAtlas", 0, 1, 0);
    auto response = receipt(readAtlas(file, expected, cancel));
    progress("verifyingAtlas", 1, 1, 0);
    cancel();
    return response;
}

Json publishAtlas(const fs::path& file, const std::string& expected, const std::string& review,
                  const Progress& progress, const Checkpoint& cancel)
{
    cancel();
    auto selection = readSelection(file, expected);
    const auto parent = selection.root / "atlases" / selection.id;
    Package delivery(parent / "atlas", {"atlas.json", "atlas.sha256", "layers.bin"});
    auto result = inspectAtlas(file, expected, progress, cancel);
    require(result.hash == review, "Review mismatch. Check this atlas selection again.");
    const auto& folder = delivery.staging();
    progress("writingAtlas", 0, 1, 0);
    writePacket(folder / "layers.bin", result.archive.bytes, cancel);
    result.archive = {};
    const Json document = {{"format", "pyrrha.normalAtlas"},
                           {"version", 1},
                           {"contract", contract()},
                           {"reviewSha256", review},
                           {"report", std::move(result.report)}};
    auto hash = writeText(folder / "atlas.json", document.dump() + "\n");
    writeText(folder / "atlas.sha256", hash + "\n");
    auto response = verifyAtlas(folder / "atlas.json", hash, progress, cancel);
    readManifest(file, expected, 32ull << 20, true);
    progress("publishingAtlas", 1, 1, 0);
    cancel();
    delivery.publish();
    return response;
}
}

#include "compare.h"
#include "read_guard.h"
#include <pyrrha/stability.h>

#include <algorithm>
#include <cmath>
#include <deque>
#include <iostream>
#include <set>

namespace pyrrha::review
{
namespace
{
using Json = nlohmann::json;

std::string hex(const Json& value, std::size_t length)
{
    auto id = value.get<std::string>();
    require(id.size() == length && id.find_first_not_of("0123456789abcdef") == std::string::npos,
            "Expected a lowercase job identifier or digest");
    return id;
}

Json options(const Checkpoint& cancel)
{
    std::array<char, 65536> block;
    std::string text;
    while (std::cin.read(block.data(), block.size()) || std::cin.gcount())
    {
        cancel();
        text.append(block.data(), static_cast<std::size_t>(std::cin.gcount()));
        require(text.size() <= (128ull << 20), "Oversize comparison request");
    }
    require(std::cin.eof() && !text.empty() && text.find('\0') == std::string::npos,
            "Expected a comparison request");
    std::set<std::string> keys = {"schemaVersion", "jobId", "otherJobId", "clothId",
                                  "manifestSha256", "otherManifestSha256", "thresholdMm", "samplesPerFrame",
                                  "selectedVertices"};
    auto doc = Json::parse(text, [&](int depth, Json::parse_event_t e, Json& v) {
        require(depth <= 2, "Nested comparison options");
        if (e == Json::parse_event_t::key)
            require(depth == 1 && keys.erase(v.get<std::string>()) == 1, "Unexpected or duplicate comparison field");
        return true;
    });
    require(doc.is_object() && doc.contains("schemaVersion") && doc.at("schemaVersion").is_number_unsigned(),
            "Missing comparison schema");
    const auto& schema = doc.at("schemaVersion");
    if (schema != 3)
    {
        require(keys.erase("selectedVertices") == 1, "Unexpected vertex selection");
        require(text.size() <= 4096, "Expected at most 4096 bytes of cache comparison options");
    }
    if (schema == 1)
        require(keys.erase("samplesPerFrame") == 1, "Unexpected rate in integer-frame comparison");
    else
    {
        require((schema == 2 || schema == 3) && doc.contains("samplesPerFrame"), "Unsupported comparison options");
        const auto& rate = doc.at("samplesPerFrame");
        require(rate.is_number_unsigned() && rate >= (schema == 3 ? 1 : 2) && rate <= 128, "Invalid comparison rate");
    }
    require(keys.empty(), "Incomplete comparison options");
    const auto id = doc.at("clothId").get<std::string>();
    require(!id.empty() && id.size() <= 128, "Expected a cloth identity");
    const auto& threshold = doc.at("thresholdMm");
    require(threshold.is_number() && threshold.get<double>() >= 0.0 && std::isfinite(threshold.get<double>()),
            "Expected a non-negative threshold in millimetres");
    return doc;
}

// The selection is a sorted list of simulation output IDs. Keep the compact
// JSON digest in the final event so a different set of equal size cannot
// be mistaken for this measurement.
Indices selection(Json& request, std::string& digest, const Checkpoint& cancel)
{
    if (!request.contains("selectedVertices")) return {};
    auto& list = request.at("selectedVertices");
    require(list.is_array() && !list.empty() && list.size() <= 10000000, "Invalid comparison selection");
    Indices ids;
    ids.reserve(list.size());
    for (const auto& item : list)
    {
        if ((ids.size() & 65535) == 0) cancel();
        require(item.is_number_unsigned() && item < 10000000, "Invalid simulation vertex");
        ids.push_back(item.get<std::uint32_t>());
    }
    const auto data = list.dump();
    Digest hash;
    hash.update(data.data(), data.size());
    digest = hash.finish();
    request.erase("selectedVertices");
    return ids;
}

// Pin the entire publication before checking all positions. For a joint
// result the peer and the publication receipt belong to the same snapshot.
struct Snapshot
{
    std::deque<ReadGuard> guards;
    Result result;
    std::string hash;

    void hold(const fs::path& folder)
    {
        guards.emplace_back(folder, true);
        guards.emplace_back(folder / "output", true);
        guards.emplace_back(folder / "output/positions.bin");
        guards.emplace_back(folder / "result.json");
    }

    Snapshot(const fs::path& root, const std::string& job, const std::string& digest,
             const std::string& cloth, const Checkpoint& cancel)
        : hash(digest)
    {
        const auto path = root / job / "result.json";
        hold(path.parent_path());
        require(guards.back().manifestHash(cancel) == digest, "Cache manifest has changed");
        const auto info = loadResult(path, false, cancel);
        require(info.spec.jobId == job && info.spec.clothId == cloth, "Unexpected cache identity");
        if (info.layer)
        {
            const auto group = root / info.layer->groupId;
            guards.emplace_back(group, true);
            guards.emplace_back(group / "complete.json");
            guards.emplace_back(group / "mapping.json");
            hold(root / info.layer->peerJob);
        }
        if (!info.substepIndexHash.empty())
        {
            guards.emplace_back(path.parent_path() / "output/substeps.bin");
            if (info.layer)
                guards.emplace_back(root / info.layer->peerJob / "output/substeps.bin");
        }
        result = loadResult(path, true, cancel);
    }

    Json identity() const
    {
        const auto& s = result.spec;
        const auto& layer = result.layer;
        return {{"jobId", s.jobId},
                {"backend", s.backend},
                {"startFrame", s.start},
                {"endFrame", s.end},
                {"manifestSha256", hash},
                {"outputHash", result.outputHash},
                {"inputHash", result.inputHash},
                {"groupId", layer ? Json(layer->groupId) : Json(nullptr)},
                {"combinedInputHash", layer ? Json(layer->combinedInputHash) : Json(nullptr)}};
    }
};
}

void compare(const fs::path& input, const Checkpoint& cancel, const Event& send)
{
    cancel();
    auto request = options(cancel);
    std::string selectionHash;
    const auto ids = selection(request, selectionHash, cancel);
    const auto first = hex(request.at("jobId"), 32);
    const auto second = hex(request.at("otherJobId"), 32);
    const auto cloth = request.at("clothId").get<std::string>();
    const auto threshold = request.at("thresholdMm").get<double>();
    require(first != second, "Choose two different versions");
    const auto manifest = fs::absolute(input).lexically_normal();
    const auto root = manifest.parent_path().parent_path();
    require(manifest == root / first / "result.json", "Unexpected comparison manifest");
    ReadGuard directory(root, true);
    send({{"phase", "verifying"}, {"index", 0}});
    Snapshot a(root, first, hex(request.at("manifestSha256"), 64), cloth, cancel);
    cancel();
    send({{"phase", "verifying"}, {"index", 1}});
    Snapshot b(root, second, hex(request.at("otherManifestSha256"), 64), cloth, cancel);
    const int rate = request.value("samplesPerFrame", 1);
    const bool recorded = rate > 1;
    const int end = std::min(a.result.spec.end, b.result.spec.end);
    Json chunk = Json::array();
    auto visit = [&](int index, const PositionDifference& sample) {
        const auto& p = sample.maximum;
        chunk.push_back({p.mm, p.vertex, sample.percentile, sample.rms, sample.over});
        if (chunk.size() == 128 || p.frame == end)
        {
            cancel();
            send({{"phase", "comparing"}, {recorded ? "lastIndex" : "last", recorded ? index : p.frame},
                  {"rows", std::move(chunk)}});
            chunk = Json::array();
        }
    };
    const auto summary = compareSamples(a.result, b.result, threshold, rate, visit, cancel, ids);
    const auto left = a.identity(), right = b.identity();
    const bool same = a.result.inputHash == b.result.inputHash;
    const auto& worst = summary.worst;
    cancel();
    Json report = {{"phase", "complete"},
                   {"schemaVersion", request.at("schemaVersion")},
                   {"a", left},
                   {"b", right},
                   {"clothId", cloth},
                   {"topologyHash", a.result.topologyHash},
                   {"fps", a.result.spec.fps},
                   {"vertices", a.result.spec.vertices},
                   {"sameMemberInput", same},
                   {"sameSolveInput", same && left.at("combinedInputHash") == right.at("combinedInputHash")},
                   {"startFrame", summary.start},
                   {"endFrame", summary.end},
                   {"thresholdMm", threshold},
                   {"worst", {{"vertex", worst.vertex}, {"mm", worst.mm}}}};
    if (recorded)
    {
        report["samplesPerFrame"] = rate;
        report["samplesOver"] = summary.samplesOver;
        report["firstOverIndex"] = summary.firstOverIndex ? Json(*summary.firstOverIndex) : Json(nullptr);
        report["worst"]["index"] = summary.worstIndex;
    }
    else
    {
        report["framesOver"] = summary.samplesOver;
        report["firstOver"] = summary.firstOverIndex ? Json(summary.start + *summary.firstOverIndex) : Json(nullptr);
        report["worst"]["frame"] = worst.frame;
    }
    if (!ids.empty())
    {
        report["samplesPerFrame"] = rate;
        report["selectionSha256"] = selectionHash;
        report["selectedCount"] = ids.size();
    }
    send(report);
}
}

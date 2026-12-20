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

Json options()
{
    std::array<char, 4097> bytes;
    std::cin.read(bytes.data(), bytes.size());
    auto size = std::cin.gcount();
    require(std::cin.eof() && size > 0 && size < static_cast<std::streamsize>(bytes.size()),
            "Expected at most 4096 bytes of cache comparison options");
    std::set<std::string> keys = {"schemaVersion", "jobId", "otherJobId", "clothId",
                                  "manifestSha256", "otherManifestSha256", "thresholdMm"};
    auto doc = Json::parse(bytes.begin(), bytes.begin() + size, [&](int depth, Json::parse_event_t e, Json& v) {
        require(depth <= 1, "Nested comparison options");
        if (e == Json::parse_event_t::key)
            require(keys.erase(v.get<std::string>()) == 1, "Unexpected or duplicate comparison field");
        return true;
    });
    require(keys.empty() && doc.is_object() && doc.at("schemaVersion").is_number_unsigned() &&
                doc.at("schemaVersion") == 1,
            "Missing or unsupported comparison options");
    const auto id = doc.at("clothId").get<std::string>();
    require(!id.empty() && id.size() <= 128, "Expected a cloth identity");
    const auto& threshold = doc.at("thresholdMm");
    require(threshold.is_number() && threshold.get<double>() >= 0.0 && std::isfinite(threshold.get<double>()),
            "Expected a non-negative threshold in millimetres");
    return doc;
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
    const auto request = options();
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
    const int end = std::min(a.result.spec.end, b.result.spec.end);
    Json chunk = Json::array();
    auto visit = [&](const PositionDifference& sample) {
        const auto& p = sample.maximum;
        chunk.push_back({p.mm, p.vertex, sample.percentile, sample.rms, sample.over});
        if (chunk.size() == 128 || p.frame == end)
        {
            cancel();
            send({{"phase", "comparing"}, {"last", p.frame}, {"rows", std::move(chunk)}});
            chunk = Json::array();
        }
    };
    const auto summary = comparePositions(a.result, b.result, threshold, visit, cancel);
    const auto left = a.identity(), right = b.identity();
    const bool same = a.result.inputHash == b.result.inputHash;
    const auto& worst = summary.worst;
    cancel();
    send({{"phase", "complete"},
          {"schemaVersion", 1},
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
          {"framesOver", summary.framesOver},
          {"firstOver", summary.firstOver ? Json(*summary.firstOver) : Json(nullptr)},
          {"worst", {{"frame", worst.frame}, {"vertex", worst.vertex}, {"mm", worst.mm}}}});
}
}

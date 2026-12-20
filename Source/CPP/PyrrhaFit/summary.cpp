#include "compute.h"
#include "fit_io.h"

#include <pyrrha/fit_clip.h>

namespace pyrrha::fit
{
namespace
{
// Keep ties at the first observed frame. The vertex belongs to the
// measured mesh, not necessarily to the preview mesh.
void peak(Json& dst, const Json& mm, const Json& row, const Json& vertex = nullptr)
{
    if (!dst.is_null() && dst.at("mm") >= mm) return;
    dst = {{"mm", mm}, {"frame", row.at("frame")}};
    if (!vertex.is_null()) dst["vertex"] = vertex;
    if (row.contains("substep")) dst["substep"] = row.at("substep");
}

void lower(Json& dst, const Json& mm, const Json& row, int target = -1)
{
    if (!dst.is_null() && dst.at("mm") <= mm) return;
    dst = {{"mm", mm}, {"frame", row.at("frame")}, {"substep", row.at("substep")}};
    if (target >= 0) dst["target"] = target;
}

Json metrics(const Json& doc)
{
    Json result = Json::object();
    for (const auto& row : doc.at("frames"))
    {
        const auto& r = row.at("report");
        const auto& after = r.at("after");
        const auto& final = r.at("final");
        peak(result["beforeP95"], r.at("before").at("p95Mm"), row);
        peak(result["p95"], after.at("p95Mm"), row);
        peak(result["maximum"], after.at("maximumMm"), row, after.at("worst"));
        peak(result["movement"], final.at("movementMm"), row, final.at("furthest"));
    }
    if (doc.at("intervals").is_null()) return result;
    Json motion;
    motion["targetLower"] = nullptr;
    int corrected = 0;
    for (const auto& row : doc.at("intervals"))
    {
        const auto& check = row.at("checked");
        if (row.at("changed") > 0) ++corrected;
        peak(motion["correction"], row.at("correctionMm"), row, row.at("vertex"));
        lower(motion["selfLower"], check.at("selfLowerMm"), row);
        int i = 0;
        for (const auto& target : check.at("targetLowerMm"))
            lower(motion["targetLower"], target, row, i++);
    }
    motion["corrected"] = corrected;
    result["motion"] = std::move(motion);
    return result;
}
}

// This is bounded display metadata. Only verify-clip validates the inputs,
// reproduces the solution and checks the complete streams.
Json inspectClip(const fs::path& project, const std::string& id, const std::string& hash)
{
    const FitClip clip(project, id, hash);
    if (!clip.info().substeps) throw std::invalid_argument("Motion preview requires a version 2 fit clip");
    auto doc = Json::parse(clip.metadata());
    auto& req = doc.at("request");
    const auto& locked = req.at("locked");
    req["lockedCount"] = locked.size();
    req["lockedSha256"] = fitFiles::digest(locked.dump());
    req.erase("locked");
    Json result = {{"phase", "summary"},
                   {"manifestSha256", hash},
                   {"substeps", clip.info().substeps},
                   {"metrics", metrics(doc)}};
    for (auto name : {"version", "id", "snapshotId", "snapshotSha256", "fps", "source", "receiver",
                      "accepted", "firstRejectedFrame", "request"})
        result[name] = doc.at(name);
    if (result.dump(-1, ' ', true).size() > 32768)
        throw std::invalid_argument("Motion summary exceeds limit");
    return result;
}
}

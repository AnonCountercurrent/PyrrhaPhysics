#pragma once

#include <pyrrha/pose_fit.h>
#include <nlohmann/json.hpp>

#include <limits>
#include <stdexcept>

namespace pyrrha::fitSpec
{
using Json = nlohmann::json;

inline void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

inline int integer(const Json& value)
{
    require(value.is_number_integer() && value.get<double>() >= std::numeric_limits<int>::min() &&
                value.get<double>() <= std::numeric_limits<int>::max(),
            "Expected an integer frame or vertex");
    return value.get<int>();
}

inline double metres(const Json& v, double max)
{
    require(v.is_number(), "Expected a length in millimetres");
    auto x = v.get<double>();
    require(x > 0 && x <= max, "Fit distance outside supported limits");
    return x * .001;
}

inline PoseSettings settings(const Json& doc)
{
    PoseSettings result;
    require(doc.is_object(), "Expected a fit request");
    const int schema = integer(doc.at("schemaVersion"));
    if (schema == 2)
    {
        require(doc.size() == 7 && doc.at("refinement") == "bind-area", "Expected bind-area refinement");
        result.refine = true;
    }
    else
        require(schema == 1 && doc.size() == 6, "Expected all six fit request fields");
    integer(doc.at("frame"));
    result.guard.clearance = metres(doc.at("clearanceMm"), 1000.);
    result.guard.budget = metres(doc.at("budgetMm"), 10000.);
    result.maximumP95 = metres(doc.at("maximumP95Mm"), 10000.);
    const auto& locked = doc.at("locked");
    require(locked.is_array() && locked.size() <= 10000000, "Expected a list of locked receiver vertices");
    for (const auto& item : locked)
    {
        int i = integer(item);
        require(i >= 0 && (result.guard.locked.empty() || result.guard.locked.back() < unsigned(i)),
                "Use strictly increasing receiver vertex indices");
        result.guard.locked.push_back(i);
    }
    return result;
}

struct ClipSettings
{
    int first, last;
    PoseSettings pose;
    double correction = 0;
    bool motion() const { return correction > 0; }
    std::size_t count() const { return static_cast<std::size_t>(std::int64_t(last) - first + 1); }
};

inline ClipSettings clipSettings(const Json& doc)
{
    require(doc.is_object(), "Expected a clip request");
    const int version = integer(doc.at("schemaVersion"));
    const bool path = version == 2;
    require((version == 1 && doc.size() == 8) || (path && doc.size() == 9),
            "Invalid clip request version or fields");
    int first = integer(doc.at("firstFrame")), last = integer(doc.at("lastFrame"));
    require(first <= last && std::int64_t(last) - first < 4096 && (!path || first < last),
            "Expected up to 4096 consecutive frames, at least two for checked motion");
    const auto& mode = doc.at("refinement");
    require(mode == "none" || mode == "bind-area", "Unknown clip refinement");
    double cap = 0;
    Json one = doc;
    if (path)
    {
        cap = metres(doc.at("maxCorrectionMm"), 1.5);
        require(cap >= 1.e-6, "Minimum motion correction budget is 0.001 mm");
        one.erase("maxCorrectionMm");
    }
    one.erase("firstFrame");
    one.erase("lastFrame");
    one["frame"] = first;
    one["schemaVersion"] = mode == "none" ? 1 : 2;
    if (mode == "none") one.erase("refinement");
    auto options = settings(one);
    if (path)
        require(options.guard.budget >= 1.e-6 && options.guard.clearance >= 1.e-6,
                "Motion requires at least 0.001 mm clearance and displacement budget");
    return {first, last, std::move(options), cap};
}

inline void clipSize(std::size_t count, std::size_t vertices, int steps)
{
    require(count >= 2 && count <= 4096 && steps > 0 && steps <= 128 && (count - 1) * steps <= 16384,
            "Too many motion intervals or unsupported substep count");
    require((count * 2 + (count - 1) * (steps - 1)) * 12ull * vertices <= (8ull << 30),
            "Fit clip exceeds 8 GiB of point data");
}

inline Json trajectory(int steps)
{
    return {{"algorithm", "separated-local-projection-1"},
            {"substeps", steps},
            {"cushionMm", .027},
            {"maximumPasses", 384},
            {"maxDepth", 20},
            {"toleranceMm", .0001},
            {"scope", "linear-targets-and-nonincident-receiver-faces"}};
}

void validateReport(const PoseSettings& options, const Json& report);

inline Json method(const PoseSettings& s)
{
    Json method = {{"algorithm", "material-projection-1"},
                   {"regularization", s.regularization},
                   {"relativeTolerance", s.tolerance},
                   {"maxIterations", s.iterations},
                   {"steps", s.guard.steps},
                   {"projectedArea", s.guard.projectedArea},
                   {"bindEdge", s.guard.bindEdge},
                   {"bindArea", s.guard.bindArea},
                   {"edgePenalty", s.guard.smooth},
                   {"scope", "static-nonincident-and-captured-targets"}};
    if (s.refine)
    {
        method["algorithm"] = "material-projection-2";
        method["refinement"] = {{"loss", "bind-area-squared"},
                                {"steps", 40},
                                {"initialRadiusMm", 1.6},
                                {"projectionSweeps", 96},
                                {"selection", "minimum-rms-without-increasing-p95-or-maximum"}};
    }
    return method;
}

}

#pragma once
#include <pyrrha/sweep.h>
#include <nlohmann/json.hpp>

namespace pyrrha::trial
{
using Json = nlohmann::json;
inline Json sweepReport(const SweepResult& r, double gap)
{
    const auto& closest = r.observed;
    Json sample = nullptr;
    if (std::isfinite(closest.distance))
        sample = {{"receiver", closest.firstFace},
                  {"other", closest.secondFace},
                  {"mm", closest.distance * 1000},
                  {"u", r.time}};
    return {{"lowerMm", r.lower * 1000},
            {"sample", sample},
            {"tests", r.tested},
            {"depth", r.depth},
            {"samples", r.samples},
            {"area", r.minProjectedArea},
            {"areaFace", r.areaFace},
            {"areaTime", r.areaTime},
            {"state", r.intersects()     ? "intersection"
                      : r.violation(gap) ? "below"
                      : r.safe(gap)      ? "safe"
                                         : "unresolved"}};
}

}

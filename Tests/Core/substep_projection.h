#pragma once
#include "pose_guard_internal.h"

namespace pyrrha::trial
{
struct Repair
{
    Positions points;
    PoseLimits verified;
    TrackingError correction;
    std::size_t changed = 0, passes = 0;
};

// Test only. The caller first establishes positive separation of the
// unmodified path. Do not attempt to repair an interpenetration this way.
inline Repair project(SurfaceView skin, const Positions& bind, const Positions& linear,
                      const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                      double cushion, double cap, const Checkpoint& check = {})
{
    using namespace fitting::guard;
    if (!(settings.clearance > 0 && cap > 1.e-7 && settings.budget > 1.e-7 && cushion >= 0 &&
          cap < trust) ||
        linear.size() != skin.positions.size() || bind.size() != linear.size())
        throw std::invalid_argument("Invalid local projection bounds");
    validateSurface(linear, skin.triangles);
    validateSurface(skin.positions, skin.triangles);
    validateSurface(bind, skin.triangles);
    Topology topology(skin, bind, settings);
    std::vector<SurfaceTree> fixed;
    for (auto body : obstacles)
        fixed.emplace_back(body);
    // A separating plane for each close pair at the linearly interpolated
    // surface. The near radius covers the new gap plus the correction cap
    // (two caps for self pairs). Keep the side of every separation fixed.
    constexpr double positive = 1.e-10;
    auto planes = contacts(topology, linear, fixed, positive, check, settings.clearance + cushion);
    const auto count = linear.size() / 3;
    Points x(count), base(count), anchor(count);
    for (std::size_t i = 0; i < count; ++i)
    {
        x[i] = anchor[i] = point(linear, i);
        base[i] = point(skin.positions, i);
        if (topology.locked[i] && anchor[i] != base[i])
            throw std::invalid_argument("Moved locked vertex in interpolant");
    }
    Repair result;
    std::vector<double> dual(planes.size());
    bool shapeActive = false;
    for (std::size_t k = 0; k < 384; ++k)
    {
        if (check) check();
        const bool invalid = topology.shape(x, false) > 0;
        shapeActive = shapeActive || invalid;
        double change = shapeActive ? topology.shape(x, true, .0003, 8.e-7) : 0.;
        // Dual coordinate step for the half-spaces. Release earlier
        // corrections when later constraints make them redundant.
        for (std::size_t index = 0; index < planes.size(); ++index)
        {
            const auto& plane = planes[index];
            const bool a = !topology.locked[plane.first];
            const bool b = plane.second >= 0 && !topology.locked[plane.second];
            if (!a && !b) continue;
            V v = x[plane.first];
            if (plane.second >= 0) v = v - x[plane.second];
            double delta = (plane.lower - dot(v, plane.normal)) / (a && b ? 2. : 1.);
            delta = std::max(-dual[index], delta);
            if (delta == 0.) continue;
            if (a) x[plane.first] = x[plane.first] + delta * plane.normal;
            if (b) x[plane.second] = x[plane.second] - delta * plane.normal;
            dual[index] += delta;
            change = std::max(change, std::abs(delta));
        }
        for (std::size_t i = 0; i < count; ++i)
        {
            auto limit = [&](const V& pivot, double radius) {
                const auto d = x[i] - pivot;
                if (squared(d) > radius * radius)
                {
                    change = std::max(change, std::sqrt(squared(d)) - radius);
                    x[i] = pivot + capped(d, radius);
                }
            };
            limit(base[i], settings.budget - 1.e-7);
            limit(anchor[i], cap - 1.e-7);
        }
        result.passes = k + 1;
        if (change < 1.e-9 && !invalid)
        {
            auto saved = pack(x);
            Points rounded(count);
            for (std::size_t j = 0; j < count; ++j)
                rounded[j] = point(saved, j);
            if (topology.shape(rounded, false) == 0.) break;
            shapeActive = true;
        }
    }
    result.points = pack(x);
    result.correction = trackingError(result.points, linear);
    if (result.correction.distance > cap) throw std::runtime_error("Exceeded substep correction cap");
    result.verified = checkPose(skin, bind, result.points, obstacles, settings, check);
    for (std::size_t i = 0; i < count; ++i)
        if (point(result.points, i) != anchor[i]) ++result.changed;
    return result;
}
}

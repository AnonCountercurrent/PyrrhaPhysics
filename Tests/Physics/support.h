#pragma once

#include "simulate.h"
#include <pyrrha/clearance.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace test_support
{
using namespace pyrrha;

constexpr int steps = 64;
constexpr double dt = 1.0/120;
constexpr double radiusSum = 0.001;  // two 1 mm thick shells
constexpr float trayStart = 0.22f;
constexpr float clothStart = 0.30f;

inline physics::Sheet panel(int width, int depth, double dx, double x0, double z0, double y)
{
    physics::Sheet sheet;
    for(int z = 0; z < depth; ++z)
        for(int x = 0; x < width; ++x)
        {
            sheet.rest.insert(sheet.rest.end(), {float(x0+x*dx), float(y), float(z0+z*dx)});
            if(!x || !z) continue;
            const auto c = static_cast<std::uint32_t>(z*width+x), a = c-width-1;
            sheet.triangles.insert(sheet.triangles.end(), {a,c-1,a+1, c,a+1,c-1});
        }
    return sheet;
}

inline physics::Sheet cloth()
{
    auto sheet = panel(17, 21, 0.02, 0, 0, clothStart);
    sheet.fixed = {0,16};
    return sheet;
}

inline physics::Sheet tray()
{
    return panel(11, 11, 0.08, -0.24, -0.20, trayStart);
}

enum class Mode { free, fixed, lift, impossible };

inline double ease(int step, int start, int end)
{
    const double t = std::clamp(double(step - start) / (end - start), 0.0, 1.0);
    return t*t*(3-2*t);
}

inline float level(Mode mode, int step)
{
    if(mode == Mode::fixed || mode == Mode::free) return trayStart;
    double rise = mode == Mode::impossible ? 0.082 : 0.055;
    return float(trayStart + rise * ease(step, 23, 40) - 0.10 * ease(step, 46, 54));
}

inline Positions targetAt(const physics::Sheet& tray, Mode mode, int step)
{
    auto result = tray.rest;
    for(size_t i = 1; i < result.size(); i += 3) result[i] = level(mode, step);
    return result;
}

struct Sample
{
    TrackingError tracking;
    Clearance proxy, target;
    double signedHeight;
    std::size_t lowestPoint;
};

inline Sample measure(const physics::Sheet& panel, const Positions& fabric,
                      const physics::Sheet& tray, const Positions& proxy, const Positions& target)
{
    if(fabric.size() != panel.rest.size() || proxy.size() != tray.rest.size() ||
       target.size() != tray.rest.size()) throw std::runtime_error("Wrong point count");
    auto lowest = std::size_t{0};
    for(std::size_t i = 0; i < fabric.size(); i += 3)
    {
        if(!(fabric[i] > target[0] && fabric[i] < target[target.size()-3] &&
             fabric[i+2] > target[2] && fabric[i+2] < target.back()))
            throw std::runtime_error("Cloth exited the horizontal test area");
        if(fabric[i+1] < fabric[3*lowest+1]) lowest = i/3;
    }
    for(auto v : panel.fixed)
        for(unsigned k = 0; k < 3; ++k)
            if(std::abs(double(fabric[3*v+k]) - panel.rest[3*v+k]) > 1e-6)
                throw std::runtime_error("Fixed point moved");
    return {trackingError(proxy, target),
            surfaceDistance({fabric, panel.triangles}, {proxy, tray.triangles}),
            surfaceDistance({fabric, panel.triangles}, {target, tray.triangles}),
            double(fabric[3*lowest+1]) - target[1], lowest};
}

// The tray covers all world pins throughout this fixture. An infeasible
// target must be detected before it can force a point through the support.
inline int firstConflict(const physics::Sheet& fabric, Mode mode)
{
    if(mode == Mode::free) return -1;
    for(int step = 0; step <= steps; ++step)
        for(auto v : fabric.fixed)
            if(double(fabric.rest[3*v+1]) - level(mode, step) <= radiusSum) return step;
    return -1;
}
}

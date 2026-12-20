#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <functional>
#include <stdexcept>
#include <vector>

namespace pyrrha
{
// Four substeps per frame at 24 fps give a full-strength ratio of 100.
inline constexpr double defaultDriveFrequency = 960.0;

// The sum of mass-scaled quadratic point energies equals one energy at
// the weighted centre plus a constant independent of the unknown position.
struct Goal
{
    double influence = 0;
    std::array<double, 3> position{};

    void add(double weight, double strength, const std::array<double, 3>& target)
    {
        if(!(weight >= 0 && weight <= 1 && strength >= 0 && strength <= 1))
            throw std::invalid_argument("Drive weight and strength must be in [0, 1]");
        for(double value : target)
            if(!std::isfinite(value)) throw std::invalid_argument("Non-finite drive target");
        const double contribution = weight * strength;
        if(!contribution) return;
        influence += contribution;
        const double ratio = contribution / influence;
        for(std::size_t i = 0; i < position.size(); ++i)
            position[i] += ratio * (target[i] - position[i]);
    }
};

using DriveField = std::vector<Goal>;
using Drive = std::function<void(int, DriveField&)>;
}

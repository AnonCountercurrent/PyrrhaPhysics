#pragma once

#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <functional>
#include <stdexcept>
#include <vector>

namespace pyrrha
{
// Four substeps per frame at 24 fps give a full-strength ratio of 100.
inline constexpr double defaultDriveFrequency = 960.0;
inline constexpr double maxGrabStiffness = 4.0;

// The sum of mass-scaled quadratic point energies equals one energy at
// the weighted centre plus a constant independent of the unknown position.
struct Goal
{
    double influence = 0;
    std::array<double, 3> position{};

    void add(double weight, double strength, const std::array<double, 3>& target,
             double stiffnessScale = 1)
    {
        if(!(weight >= 0 && weight <= 1 && strength >= 0 && strength <= 1))
            throw std::invalid_argument("Drive weight and strength must be in [0, 1]");
        for(double value : target)
            if(!std::isfinite(value)) throw std::invalid_argument("Non-finite drive target");
        if(!(stiffnessScale >= 1 && stiffnessScale <= maxGrabStiffness))
            throw std::invalid_argument("Invalid grab stiffness scale");
        const double contribution = weight * strength * stiffnessScale;
        if(!contribution) return;
        influence += contribution;
        const double ratio = contribution / influence;
        for(std::size_t i = 0; i < position.size(); ++i)
            position[i] += ratio * (target[i] - position[i]);
    }
};

struct SlideGoal
{
    std::size_t vertex;
    double influence, radius;
    std::array<double, 3> center, normal;
    bool oneSided = false; // half-space above center along normal, instead of a disk

    // Signed vector to the closest allowed point. Free tangential travel
    // must not appear in the reported error or the initial force estimate.
    std::array<double, 3> correction(const std::array<double, 3>& x) const
    {
        std::array<double, 3> d, tangent;
        double height = 0, length2 = 0;
        for(int k = 0; k < 3; ++k)
        {
            d[k] = center[k] - x[k];
            height += d[k] * normal[k];
        }
        if(oneSided)
        {
            if(height <= 0) return {};
            for(int k = 0; k < 3; ++k) d[k] = height * normal[k];
            return d;
        }
        for(int k = 0; k < 3; ++k)
        {
            tangent[k] = d[k] - height * normal[k];
            length2 += tangent[k] * tangent[k];
        }
        const double scale = length2 <= radius * radius ? 1.0 : radius / std::sqrt(length2);
        for(int k = 0; k < 3; ++k) d[k] -= scale * tangent[k];
        return d;
    }
};

// Multiple weighted point goals reduce to one per vertex. Sliding goals
// remain sparse and independent even where several constraints overlap.
struct DriveField
{
    std::vector<Goal> points;
    std::vector<SlideGoal> slides;

    DriveField() = default;
    explicit DriveField(std::size_t count) : points(count) {}
    std::size_t size() const { return points.size(); }
    Goal& operator[](std::size_t i) { return points[i]; }
    const Goal& operator[](std::size_t i) const { return points[i]; }
    void reset(std::size_t count)
    {
        points.assign(count, Goal{});
        slides.clear();
    }
    void ignoreFixed(const std::vector<std::uint32_t>& fixed);
};
using Drive = std::function<void(int, DriveField&)>;
}

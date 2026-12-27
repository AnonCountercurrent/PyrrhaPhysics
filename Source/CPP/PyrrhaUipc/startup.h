#pragma once

#include "prestress.h"

#include <fstream>

namespace pyrrha::physics
{
// Measure the first frame from retrieved positions, before float conversion.
// A difference of total momentum estimates the combined non-gravity force,
// including pins or drives if any. It does not identify individual contacts.
class Startup
{
    using Point = Prestress::Point;
    const Sheet& sheet;
    std::ofstream file;
    double dt, gravity, totalMass = 0;
    std::vector<double> mass, offsets;
    Prestress::Vector last;
    Point momentum = Point::Zero();
    std::vector<bool> fixed;
public:
    Startup(const Sheet&, const fs::path& path, double dt, double gravity);
    Point sample(int step, std::span<const Point> x);
};
}

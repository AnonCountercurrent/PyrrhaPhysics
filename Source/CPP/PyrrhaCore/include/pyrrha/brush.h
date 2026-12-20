#pragma once

#include <pyrrha/job.h>
#include <array>

namespace pyrrha
{
enum class BrushMode { Replace, Add, Smooth };

struct Brush
{
    BrushMode mode = BrushMode::Replace;
    double radius = 0.05; // metres
    double value = 1;
    double opacity = 1;
    double hardness = 0.5;
};

class BrushSurface
{
    friend class Stroke;
    Positions points;
    Indices triangles;
    std::vector<Indices> adjacent;
public:
    BrushSurface(Positions positions, Indices faces);
    void update(Positions positions);
    std::size_t size() const { return adjacent.size(); }
    const Positions& positions() const { return points; }
    const Indices& indices() const { return triangles; }
    std::array<double,3> point(std::uint32_t face, double u, double v) const;
};

// A stroke always evaluates against its starting values. Repeated dabs
// at the same point cannot build up opacity or smooth in visitation order.
class Stroke
{
    const BrushSurface& surface;
    Brush brush;
    std::vector<double> original, result, coverage, distances;
    std::vector<unsigned char> mask;
    Indices visited, touched;
    double distance(std::uint32_t id, const std::array<double,3>& point) const;
    void paint(std::uint32_t id, double distance);
public:
    Stroke(const BrushSurface& mesh, const Brush& settings, std::vector<double> values,
           const Indices& selection = {});
    void dab(std::uint32_t face, const std::array<double,3>& hit);
    const std::vector<double>& before() const { return original; }
    const std::vector<double>& values() const { return result; }
    const Indices& changes() const { return touched; }
};
}

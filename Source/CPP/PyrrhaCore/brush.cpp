#include <pyrrha/brush.h>

#include <algorithm>
#include <cmath>
#include <limits>
#include <queue>
#include <stdexcept>

namespace pyrrha
{
namespace
{
bool unit(double v) { return v >= 0 && v <= 1; }
constexpr double farAway = std::numeric_limits<double>::infinity();
}

BrushSurface::BrushSurface(Positions positions, Indices faces) : triangles(std::move(faces))
{
    if(positions.empty() || positions.size() % 3 || positions.size() > 30000000 ||
       triangles.empty() || triangles.size() % 3 || triangles.size() > 90000000)
        throw std::invalid_argument("Invalid brush mesh dimensions");
    adjacent.resize(positions.size() / 3);
    update(std::move(positions));
    for(std::size_t i = 0; i < triangles.size(); i += 3)
    {
        for(unsigned j = 0; j < 3; ++j)
        {
            auto a = triangles[i+j], b = triangles[i+(j+1)%3];
            if(a == b || a >= size() || b >= size())
                throw std::invalid_argument("Invalid brush triangle");
            adjacent[a].push_back(b);
            adjacent[b].push_back(a);
        }
    }
    for(auto& group : adjacent)
    {
        std::sort(group.begin(), group.end());
        group.erase(std::unique(group.begin(), group.end()), group.end());
    }
}

void BrushSurface::update(Positions positions)
{
    if(positions.size() != 3 * size() ||
       !std::all_of(positions.begin(), positions.end(), [](float x) { return std::isfinite(x); }))
        throw std::invalid_argument("Invalid brush mesh positions");
    points = std::move(positions);
}

std::array<double,3> BrushSurface::point(std::uint32_t face, double u, double v) const
{
    if(face >= triangles.size()/3 || !unit(u) || !unit(v) || u+v > 1.0)
        throw std::invalid_argument("Expected a hit within a brush triangle");
    std::array<double,3> xyz;
    const auto* ids = triangles.data() + 3*face;
    for(unsigned i = 0; i < 3; ++i)
        xyz[i] = (1-u-v)*points[3*ids[0]+i] + u*points[3*ids[1]+i] + v*points[3*ids[2]+i];
    return xyz;
}

Stroke::Stroke(const BrushSurface& mesh, const Brush& settings, std::vector<double> values,
               const Indices& selection)
    : surface(mesh), brush(settings), original(std::move(values)), result(original),
      coverage(mesh.size()), distances(mesh.size(), farAway)
{
    if(!std::isfinite(brush.radius) || brush.radius <= 0 || !unit(brush.hardness) ||
       !unit(brush.opacity) || !unit(std::abs(brush.value)) ||
       (brush.mode != BrushMode::Add && brush.value < 0))
        throw std::invalid_argument("Invalid brush radius, opacity, value or hardness");
    if(original.size() != mesh.size() || !std::all_of(original.begin(), original.end(), unit))
        throw std::invalid_argument("Invalid source weight map");
    if(!selection.empty())
    {
        mask.resize(mesh.size());
        for(auto id : selection) mask.at(id) = 1;
    }
}

double Stroke::distance(std::uint32_t id, const std::array<double,3>& point) const
{
    double sum = 0;
    for(unsigned k = 0; k < 3; ++k)
    {
        double delta = surface.points[3*id+k] - point[k];
        sum += delta*delta;
    }
    return std::sqrt(sum);
}

void Stroke::paint(std::uint32_t id, double distance)
{
    if(!mask.empty() && !mask[id]) return;
    const double normalized = distance / brush.radius;
    double opacity = brush.opacity;
    if(normalized > brush.hardness)
    {
        double t = std::max(0.0, (1 - normalized) / (1 - brush.hardness));
        opacity *= t*t*(3 - 2*t);
    }
    if(opacity <= coverage[id]) return;
    const double start = original[id];
    double goal = brush.value;
    if(brush.mode == BrushMode::Add) goal += start;
    if(brush.mode == BrushMode::Smooth)
    {
        goal = 0;
        for(auto other : surface.adjacent[id]) goal += original[other];
        goal /= surface.adjacent[id].size();
    }
    const double value = std::clamp(start + (goal - start) * opacity, 0.0, 1.0);
    if(value != start && result[id] == start) touched.push_back(id);
    result[id] = value;
    coverage[id] = opacity;
}

void Stroke::dab(std::uint32_t face, const std::array<double,3>& hit)
{
    if(face >= surface.triangles.size()/3 ||
       !std::all_of(hit.begin(), hit.end(), [](double x) { return std::isfinite(x); }))
        throw std::invalid_argument("Invalid brush hit");
    if(!brush.opacity) return;
    using Entry = std::pair<double, std::uint32_t>;
    std::priority_queue<Entry, std::vector<Entry>, std::greater<Entry>> queue;
    auto add = [&](std::uint32_t id, double d) {
        if(d > brush.radius || d >= distances[id]) return;
        if(distances[id] == farAway) visited.push_back(id);
        distances[id] = d;
        queue.emplace(d, id);
    };
    for(unsigned j = 0; j < 3; ++j)
    {
        auto id = surface.triangles[3*face+j];
        add(id, distance(id, hit));
    }
    while(!queue.empty())
    {
        auto [d, id] = queue.top();
        queue.pop();
        if(d > distances[id]) continue;
        paint(id, d);
        const auto* v = surface.points.data() + 3*id;
        const std::array<double,3> p{v[0], v[1], v[2]};
        for(auto other : surface.adjacent[id]) add(other, d + distance(other, p));
    }
    for(auto id : visited) distances[id] = farAway;
    visited.clear();
}
}

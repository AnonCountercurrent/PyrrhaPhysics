#include <pyrrha/resolution.h>
#include <sstream>
#include <iomanip>

#include <algorithm>
#include <array>
#include <cmath>
#include <numeric>
#include <stdexcept>

namespace pyrrha
{
namespace
{
using Index = std::uint32_t;
using Point = std::array<double, 3>;

Point difference(const Positions& xyz, Index a, Index b)
{
    Point result;
    for(int i = 0; i < 3; ++i) result[i] = double(xyz[3*a+i]) - xyz[3*b+i];
    return result;
}

double squared(const Point& a)
{
    return a[0]*a[0] + a[1]*a[1] + a[2]*a[2];
}

Index next(Index corner)
{
    return corner % 3 == 2 ? corner - 2 : corner + 1;
}

// An edge joins the two incident face corners at each endpoint. Each vertex
// must have a single connected fan, even on an open surface.
class Fans
{
    Indices parent;
public:
    explicit Fans(size_t n) : parent(n) { std::iota(parent.begin(), parent.end(), 0u); }
    Index root(Index i)
    {
        while(parent[i] != i)
        {
            parent[i] = parent[parent[i]];
            i = parent[i];
        }
        return i;
    }
    void join(Index a, Index b) { parent[root(a)] = root(b); }
};

void inspect(const Positions& xyz, const Indices& triangles, ResolutionReport* report)
{
    if(xyz.size() % 3 || xyz.size() < 9 || xyz.size() > 30000000)
        throw std::invalid_argument("A surface needs 3 to 10000000 xyz points.");
    const auto count = static_cast<Index>(xyz.size() / 3);
    topologyHash(count, triangles);
    struct Edge { Index a, b, corner; };
    std::vector<Edge> edges;
    edges.reserve(triangles.size());
    std::vector<double> heights;
    std::vector<bool> adjacent;
    if(report)
    {
        heights.reserve(triangles.size()/3);
        adjacent.resize(triangles.size()/3);
    }
    for(Index i = 0; i < triangles.size(); i += 3)
    {
        const auto* t = triangles.data() + i;
        auto u = difference(xyz, t[1], t[0]);
        auto v = difference(xyz, t[2], t[0]);
        auto longest2 = std::max({squared(u), squared(v), squared(difference(xyz, t[2], t[1]))});
        auto area2 = squared({u[1]*v[2] - u[2]*v[1], u[2]*v[0] - u[0]*v[2], u[0]*v[1] - u[1]*v[0]});
        // Reject a minimum altitude below 0.1 micrometre or 1e-6 of the longest edge.
        if(!std::isfinite(area2) || area2 <= longest2 * std::max(1e-14, longest2 * 1e-12))
            throw std::invalid_argument("Degenerate triangle " + std::to_string(i/3) + " in rest mesh.");
        if(report) heights.push_back(std::sqrt(area2 / longest2));
        for(Index j = i; j < i + 3; ++j)
        {
            const auto a = triangles[j], b = triangles[next(j)];
            edges.push_back({std::min(a, b), std::max(a, b), j});
        }
    }
    std::sort(edges.begin(), edges.end(), [](const Edge& a, const Edge& b) {
        return a.a < b.a || (a.a == b.a && a.b < b.b);
    });
    Fans fans(triangles.size());
    for(size_t i = 0; i < edges.size();)
    {
        const auto& edge = edges[i];
        auto end = i + 1;
        while(end < edges.size() && edges[end].a == edge.a && edges[end].b == edge.b) ++end;
        if(end - i > 2)
            throw std::invalid_argument("Non-manifold edge at vertex " + std::to_string(edge.a));
        if(end - i == 2)
        {
            const auto a = edge.corner, b = edges[i+1].corner;
            if(triangles[next(next(a))] == triangles[next(next(b))])
                throw std::invalid_argument("Duplicate triangle " + std::to_string(b/3));
            if(triangles[a] == triangles[b])
                throw std::invalid_argument("Inconsistent face orientation at triangle " + std::to_string(b/3));
            if(report) adjacent[a/3] = adjacent[b/3] = true;
            fans.join(a, next(b));
            fans.join(next(a), b);
        }
        i = end;
    }
    const auto unused = static_cast<Index>(triangles.size());
    Indices fan(count, unused);
    for(Index i = 0; i < triangles.size(); ++i)
    {
        auto& previous = fan[triangles[i]];
        auto root = fans.root(i);
        if(previous != unused && previous != root)
            throw std::invalid_argument("Disconnected face fans at vertex " + std::to_string(triangles[i]));
        previous = root;
    }
    auto isolated = std::find(fan.begin(), fan.end(), unused);
    if(isolated != fan.end())
        throw std::invalid_argument("Unused surface vertex " + std::to_string(isolated - fan.begin()));
    // Let p be opposite the longest edge e. Its perpendicular foot is on e.
    // A neighbour across e gives a disjoint point/triangle test. Across either
    // other edge it contributes a new edge through p, disjoint from e. Either
    // candidate distance is at most the altitude. Leave ties to the backend.
    if(!report) return;
    const double tolerance = report->thickness * 1e-6;
    for(Index i = 0; i < heights.size(); ++i)
    {
        if(!adjacent[i]) continue;
        const double h = heights[i];
        if(h < report->minimum)
        {
            report->minimum = h;
            report->worst = i;
        }
        if(h < report->thickness - tolerance) report->conflicts.push_back(i);
        else if(h <= report->thickness + tolerance) ++report->borderline;
    }
}
}

void validateSurface(const Positions& xyz, const Indices& triangles)
{
    inspect(xyz, triangles, nullptr);
}

ResolutionReport inspectResolution(const Positions& xyz, const Indices& triangles, double thickness)
{
    if(!std::isfinite(thickness) || thickness <= 0)
        throw std::invalid_argument("Invalid sheet thickness.");
    ResolutionReport report;
    report.thickness = thickness;
    inspect(xyz, triangles, &report);
    return report;
}

void ResolutionReport::requireClear() const
{
    if(conflicts.empty()) return;
    std::ostringstream message;
    message << std::setprecision(9) << "Rest self-contact: " << conflicts.size()
            << " faces, minimum altitude " << minimum*1000 << " mm at face " << worst
            << ", thickness " << thickness*1000 << " mm. Inspect resolution before solving.";
    throw std::invalid_argument(message.str());
}

void validateRest(const Positions& xyz, const Indices& triangles, double thickness, bool selfContact)
{
    if(selfContact) inspectResolution(xyz, triangles, thickness).requireClear();
    else validateSurface(xyz, triangles);
}

// The blocks share one dynamics stream, but resolution is strictly local.
void validateRest(const Positions& xyz, const Indices& triangles, const Physics& p)
{
    if(!p.secondMaterial)
        return validateRest(xyz, triangles, p.thickness, p.selfContact);
    p.validateBlocks(triangles);
    const auto& b = *p.secondMaterial;
    if(3ull*b.vertexBase >= xyz.size())
        throw std::invalid_argument("Missing second layer vertices");
    auto positions = xyz.begin() + 3ull*b.vertexBase;
    auto split = triangles.begin() + 3ull*b.faceBase;
    validateRest(Positions(xyz.begin(), positions), Indices(triangles.begin(), split), p.thickness, true);
    Indices other(split, triangles.end());
    for(auto& v : other) v -= b.vertexBase;
    validateRest(Positions(positions, xyz.end()), other, b.thickness, true);
}
}

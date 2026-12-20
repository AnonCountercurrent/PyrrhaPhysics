#pragma once

// Private geometry used by the guarded search and offline optimization probes.
#include "pose_fit_internal.h"
#include "surface_tree.h"

#include <set>

namespace pyrrha::fitting::guard
{
using namespace geometry;
using Points = std::vector<V>;
constexpr double trust = .0018;

V capped(V v, double maxLength);

struct Plane
{
    V normal;
    double lower, accepted;
    int first, second; // fixed obstacle has second = -1

    double project(Points& x, const std::vector<bool>& locked) const
    {
        const V diff = second < 0 ? x[first] : x[first] - x[second];
        double missing = lower - dot(normal, diff);
        if (missing > 0)
        {
            const bool a = !locked[first], b = second >= 0 && !locked[second];
            if (!a && !b) return 0.;
            auto move = (a && b ? .5 * missing : missing) * normal;
            if (a) x[first] = x[first] + move;
            if (b) x[second] = x[second] - move;
        }
        return missing;
    }
};

struct Topology
{
    const Indices& faces;
    std::vector<Indices> neighbors;
    std::vector<bool> locked;
    struct Edge
    {
        unsigned a, b;
        double low, high, rest;
    };
    std::vector<Edge> edges;
    std::vector<V> scaledNormal;
    std::vector<double> minimumArea;

    Topology(SurfaceView skin, const Positions& rest, const GuardSettings& settings)
        : faces(skin.triangles), neighbors(skin.positions.size() / 3), locked(neighbors.size())
    {
        for (auto i : settings.locked)
        {
            if (i >= locked.size() || locked[i])
                throw std::invalid_argument("Invalid or duplicate locked vertex");
            locked[i] = true;
        }
        std::set<std::pair<unsigned, unsigned>> pairs;
        for (std::size_t t = 0; t < faces.size(); t += 3)
        {
            Face f(skin, t / 3);
            scaledNormal.push_back((1 / f.norm2) * f.normal);
            Face initial({rest, faces}, t / 3);
            const double scale = std::sqrt(initial.norm2 / f.norm2);
            minimumArea.push_back(
                std::max(settings.projectedArea, std::min(.90, settings.bindArea * scale)));
            for (int j = 0; j < 3; ++j)
            {
                auto a = faces[t + j], b = faces[t + (j + 1) % 3];
                if (a > b) std::swap(a, b);
                if (!pairs.emplace(a, b).second) continue;
                double d0 = std::sqrt(squared(point(rest, a) - point(rest, b)));
                double d1 = std::sqrt(squared(point(skin.positions, a) - point(skin.positions, b)));
                edges.push_back(
                    {a, b, std::max(.45 * std::min(d0, d1), .995 * std::min(settings.bindEdge * d0, d1)),
                     std::max(1.2 * d0, 1.01 * d1), d0});
                neighbors[a].push_back(b);
                neighbors[b].push_back(a);
            }
        }
    }

    bool adjacent(std::size_t i, std::size_t j) const
    {
        for (int a = 0; a < 3; ++a)
            for (int b = 0; b < 3; ++b)
                if (faces[i * 3 + a] == faces[j * 3 + b]) return true;
        return false;
    }

    double shape(Points& x, bool adjust, double areaBuffer = .012, double edgeBuffer = 1.e-5) const
    {
        double worst = 0;
        for (auto e : edges)
        {
            V dir = x[e.a] - x[e.b];
            double len = std::sqrt(squared(dir));
            if (!(len > 0)) return std::numeric_limits<double>::infinity();
            if (adjust && locked[e.a] && locked[e.b]) continue;
            const double cushion = adjust ? std::min(edgeBuffer, (e.high - e.low) * .01) : 0.;
            const double delta = std::clamp(len, e.low + cushion, e.high - cushion) - len;
            if (delta == 0) continue;
            worst = std::max(worst, std::abs(delta));
            if (!adjust) continue;
            const double fraction = locked[e.a] || locked[e.b] ? 1. : .5;
            V d = (fraction * delta / len) * dir;
            if (!locked[e.a]) x[e.a] = x[e.a] + d;
            if (!locked[e.b]) x[e.b] = x[e.b] - d;
        }
        for (std::size_t i = 0; i < scaledNormal.size(); ++i)
        {
            auto& a = x[faces[i * 3]];
            auto& b = x[faces[i * 3 + 1]];
            auto& c = x[faces[i * 3 + 2]];
            const auto n = scaledNormal[i];
            const double gap = minimumArea[i] + (adjust ? areaBuffer : 0.) - dot(n, cross(b - a, c - a));
            if (gap <= 0) continue;
            if (!adjust) return std::numeric_limits<double>::infinity();
            auto u = cross(b - c, n), v = cross(c - a, n), w = cross(a - b, n);
            if (locked[faces[i * 3]]) u = {};
            if (locked[faces[i * 3 + 1]]) v = {};
            if (locked[faces[i * 3 + 2]]) w = {};
            double gradient = squared(u) + squared(v) + squared(w);
            if (gradient == 0) continue;
            double inv = 1 / gradient;
            worst = std::max(worst, gap * std::sqrt(inv));
            a = a + (gap * inv) * u;
            b = b + (gap * inv) * v;
            c = c + (gap * inv) * w;
        }
        return worst;
    }
};

Positions pack(const Points& x);

void addSupport(std::vector<Plane>& planes, const Topology& mesh, const Face& a, std::size_t i,
                const Face& b, std::size_t j, bool fixed, double minimum, double radius,
                double separationGoal = 0.);

std::vector<Plane> contacts(const Topology& mesh, const Positions& packed,
                            const std::vector<SurfaceTree>& bodies, double minimum,
                            const Checkpoint& check, double separationGoal = 0.);
enum class Phase
{
    Initial,
    Proximity,
    Direction,
    Projection,
    Acceptance,
    Final,
    Done
};

// Optional per-search state for experimenting with broad-phase strategies.
// The standard material fitting methods always use the original traversal.
struct Strategy
{
    virtual ~Strategy() = default;
    virtual void enter(Phase) {}
    virtual std::vector<Plane> find(const Topology& mesh, const Positions& packed,
                                    const std::vector<SurfaceTree>& bodies, double minimum,
                                    const Checkpoint& check) = 0;
};

double objective(const Topology& mesh, const Points& x, const Points& target, double smooth);
}

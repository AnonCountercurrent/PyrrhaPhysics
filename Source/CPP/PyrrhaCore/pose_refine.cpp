#include "pose_refine_internal.h"

namespace pyrrha::fitting::guard
{
namespace
{
// Each linear inequality touches at most three vertices. Retaining its
// dual correction allows later rows to undo an unnecessarily strong move.
struct Row
{
    std::array<unsigned, 3> ids;
    std::array<V, 3> gradient;
    double gap, dual = 0., inverse = 0.;

    Row(unsigned a, unsigned b, unsigned c, V u, V v, V w, double bound, const Topology& mesh)
        : ids{a, b, c}, gradient{u, v, w}, gap(bound)
    {
        double norm = 0;
        for (int i = 0; i < 3; ++i)
        {
            if (mesh.locked[ids[i]]) gradient[i] = {};
            norm += squared(gradient[i]);
        }
        inverse = norm > 0 ? 1. / norm : 0.;
    }

    double project(Points& d)
    {
        double delta = gap;
        for (int i = 0; i < 3; ++i)
            delta -= dot(gradient[i], d[ids[i]]);
        if (delta <= 0 && !dual) return 0.;
        const double step = std::max(-dual, delta * inverse);
        dual += step;
        for (int i = 0; i < 3; ++i)
            d[ids[i]] = d[ids[i]] + step * gradient[i];
        return std::abs(step * delta);
    }
};

std::vector<Row> buildRows(const Topology& mesh, const Points& x, const std::vector<Plane>& planes,
                           double radius, bool originalMargin, const Checkpoint& check)
{
    std::vector<Row> rows;
    std::size_t count = 0;
    auto checkpoint = [&]() {
        if (check && ++count % 16384 == 0) check();
        if (rows.size() >= 4000000) throw std::runtime_error("Too many pose refinement constraints");
    };
    for (auto e : mesh.edges)
    {
        checkpoint();
        const auto u = x[e.a] - x[e.b];
        const double length = std::sqrt(squared(u));
        const auto n = (1. / length) * u;
        const double epsilon = originalMargin ? std::min(1.e-5, .01 * (e.high - e.low))
                                              : std::min(3.e-6, .002 * (e.high - e.low));
        if (length - 2 * radius < e.low + epsilon)
            rows.emplace_back(e.a, e.b, 0, n, -1. * n, V{}, e.low + epsilon - length, mesh);
        if (length + 2 * radius > e.high - epsilon)
            rows.emplace_back(e.a, e.b, 0, -1. * n, n, V{}, length - e.high + epsilon, mesh);
    }
    for (std::size_t i = 0; i < mesh.scaledNormal.size(); ++i)
    {
        checkpoint();
        auto a = mesh.faces[3 * i], b = mesh.faces[3 * i + 1], c = mesh.faces[3 * i + 2];
        const auto n = mesh.scaledNormal[i];
        const double gap =
            mesh.minimumArea[i] + (originalMargin ? .012 : .003) - dot(n, cross(x[b] - x[a], x[c] - x[a]));
        const auto u = cross(x[b] - x[c], n), v = cross(x[c] - x[a], n), w = cross(x[a] - x[b], n);
        if (gap + radius * std::sqrt(3. * (squared(u) + squared(v) + squared(w))) >= 0)
            rows.emplace_back(a, b, c, u, v, w, gap, mesh);
    }
    for (const auto& p : planes)
    {
        checkpoint();
        const V y = p.second < 0 ? x[p.first] : x[p.first] - x[p.second];
        const double gap = p.lower - dot(y, p.normal);
        if (gap < -radius * (p.second < 0 ? 1. : 2.)) continue;
        rows.emplace_back(p.first, p.second < 0 ? 0 : p.second, 0, p.normal,
                          p.second < 0 ? V{} : -1. * p.normal, V{}, gap, mesh);
    }
    return rows;
}

void project(const Topology& mesh, const Points& x, const Points& skin, Points& d, std::vector<Row>& rows,
             double radius, double budget, const Checkpoint& check)
{
    Points stepReaction(d.size()), capReaction(d.size());
    auto enforce = [](V& displacement, V& reaction, V relative, double r) {
        const auto trial = displacement + reaction + relative;
        const auto correction = capped(trial, r);
        const auto next = correction - relative;
        double update = squared(next - displacement);
        reaction = trial - correction;
        displacement = next;
        return update;
    };
    for (int n = 0; n < 96; ++n)
    {
        if (check && n % 4 == 0) check();
        double change = 0;
        for (auto& row : rows)
            change = std::max(change, row.project(d));
        for (std::size_t i = 0; i < x.size(); ++i)
        {
            if (mesh.locked[i]) continue;
            change = std::max(change, enforce(d[i], stepReaction[i], V{}, radius));
            change = std::max(change, enforce(d[i], capReaction[i], x[i] - skin[i], budget));
        }
        if (change < 1.e-19) break;
    }
}

bool valid(const Points& x, Points& candidate, const Points& start, const Topology& mesh,
           const std::vector<Plane>& planes, double budget)
{
    if (mesh.shape(candidate, false) > 0) return false;
    for (std::size_t i = 0; i < x.size(); ++i)
        if (squared(candidate[i] - x[i]) > trust * trust ||
            squared(candidate[i] - start[i]) > budget * budget ||
            (mesh.locked[i] && candidate[i] != start[i]))
            return false;
    for (const auto& p : planes)
    {
        auto d = p.second < 0 ? candidate[p.first] : candidate[p.first] - candidate[p.second];
        if (dot(p.normal, d) < p.accepted) return false;
    }
    return true;
}

void boundStep(Points& gradient, const Topology& mesh, double radius, double rate)
{
    double maximum = 0.;
    for (std::size_t i = 0; i < gradient.size(); ++i)
    {
        if (mesh.locked[i]) gradient[i] = {};
        const double q = squared(gradient[i]);
        if (!std::isfinite(q)) throw std::runtime_error("Invalid pose refinement gradient");
        maximum = std::max(maximum, q);
    }
    if (!maximum) return;
    // Use one scale so the relative forces on neighbouring vertices survive.
    const double scale = std::min(.94 * radius / std::sqrt(maximum), rate);
    for (auto& v : gradient)
        v = scale * v;
}
}

void refine(const PoseSurfaces& s, const GuardSettings& guard, Positions packed, Search opt,
            const Loss& loss, const Visit& visit, const Checkpoint& check)
{
    if (check) check();
    if (!(opt.radius > 0 && opt.radius <= trust) || opt.steps < 1 || opt.steps > 500 ||
        !(opt.rate > 0 && std::isfinite(opt.rate)))
        throw std::invalid_argument("Invalid refinement limits");
    SurfaceView skin{s.low, s.lowBind.triangles};
    checkPose(skin, s.lowBind.positions, packed, s.obstacles, guard, check);
    Topology mesh(skin, s.lowBind.positions, guard);
    std::vector<SurfaceTree> bodies;
    for (auto v : s.obstacles)
        bodies.emplace_back(v);
    Points x, start;
    for (std::size_t i = 0; i < packed.size() / 3; ++i)
    {
        x.push_back(point(packed, i));
        start.push_back(point(s.low, i));
    }
    auto score = [&](const Points& values, Points* gradient) {
        auto cost = loss(values, gradient);
        if (!(cost >= 0 && std::isfinite(cost))) throw std::runtime_error("Invalid refinement cost");
        return cost;
    };
    const double cap = guard.budget - std::min(1.e-6, guard.budget * 1.e-4);
    double radius = opt.radius;
    for (int k = 0; k < opt.steps; ++k)
    {
        if (check) check();
        Points d(x.size());
        const double previous = score(x, &d);
        if (previous == 0.) break;
        boundStep(d, mesh, radius, opt.rate);
        auto planes = contacts(mesh, packed, bodies, guard.clearance, check);
        auto constraints = buildRows(mesh, x, planes, radius, opt.originalMargin, check);
        project(mesh, x, start, d, constraints, radius, cap, check);
        Points candidate(x.size());
        double scale = 1.;
        bool moved = false;
        for (int attempt = 0; attempt < 16; ++attempt, scale *= .5)
        {
            if (check) check();
            for (std::size_t i = 0; i < x.size(); ++i)
                candidate[i] = x[i] + scale * d[i];
            auto bytes = pack(candidate);
            for (std::size_t i = 0; i < x.size(); ++i)
                candidate[i] = point(bytes, i);
            if (!valid(x, candidate, start, mesh, planes, guard.budget)) continue;
            auto cost = score(candidate, nullptr);
            if (cost >= previous * (1. - 1.e-9)) continue;
            visit(bytes, {k + 1, cost, radius, scale, planes.size(), constraints.size()});
            packed.swap(bytes);
            x.swap(candidate);
            moved = true;
            break;
        }
        if (!moved) break;
        if (scale < .25) radius = std::min(opt.radius, std::max(.0001, .5 * radius));
        if (scale == 1.) radius = std::min(opt.radius, 1.15 * radius);
    }
    if (check) check();
}
}

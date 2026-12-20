#include "pose_guard_internal.h"

namespace pyrrha::fitting
{
namespace guard
{

void validate(const GuardSettings& s)
{
    if (!(s.clearance > 0 && s.clearance <= 1.) || !(s.budget > 0 && s.budget <= 10.) ||
        !(s.projectedArea > 0 && s.projectedArea < 1.) || !(s.bindArea >= 0 && s.bindArea <= 1.) ||
        !(s.bindEdge >= 0 && s.bindEdge <= 1.) || !(s.smooth >= 0 && s.smooth <= 10.) || s.steps < 1 ||
        s.steps > 500)
        throw std::invalid_argument("Invalid pose guard settings");
}

V capped(V v, double maxLength)
{
    double length = std::sqrt(squared(v));
    return length > maxLength ? (maxLength / length) * v : v;
}

// Try normals, edge cross products, point to edge and point to point
// directions. Keep the largest actual projected separation. Any positive
// gap on the selected axis supplies a lower bound on Euclidean distance.
struct Support
{
    V axis;
    double separation = -1;

    Support(const Face& a, const Face& b, double minimum)
    {
        auto tryAxis = [&](V n) {
            const double size = std::sqrt(squared(n));
            if (!size) return;
            n = (1 / size) * n;
            double la = dot(n, a.p[0]), ha = la, lb = dot(n, b.p[0]), hb = lb;
            for (int k = 1; k < 3; ++k)
            {
                double ca = dot(n, a.p[k]), cb = dot(n, b.p[k]);
                la = std::min(la, ca);
                ha = std::max(ha, ca);
                lb = std::min(lb, cb);
                hb = std::max(hb, cb);
            }
            if (la - hb > separation)
            {
                separation = la - hb;
                axis = n;
            }
            if (lb - ha > separation)
            {
                separation = lb - ha;
                axis = -1. * n;
            }
        };
        tryAxis(a.normal);
        tryAxis(b.normal);
        for (int i = 0; i < 3; ++i)
        {
            V u = a.p[(i + 1) % 3] - a.p[i];
            for (int j = 0; j < 3; ++j)
            {
                V v = b.p[(j + 1) % 3] - b.p[j], d = a.p[i] - b.p[j];
                tryAxis(cross(u, v));
                tryAxis(d);
                tryAxis(d - (dot(u, d) / squared(u)) * u);
                tryAxis(d - (dot(v, d) / squared(v)) * v);
            }
        }
        if (!(separation >= minimum))
            throw std::runtime_error("No valid separating plane at requested clearance");
    }
};

Positions pack(const Points& x)
{
    Positions data;
    data.reserve(x.size() * 3);
    for (auto& v : x)
        for (double a : v)
            data.push_back(static_cast<float>(a));
    return data;
}

void addSupport(std::vector<Plane>& planes, const Topology& mesh, const Face& a, std::size_t i,
                const Face& b, std::size_t j, bool fixed, double minimum, double radius,
                double separationGoal)
{
    const double guard = separationGoal > 0. ? separationGoal : minimum + 3.e-5;
    Support support(a, b, minimum);
    auto axis = support.axis;
    auto safe = std::min(guard - 1.e-5, support.separation);
    for (int u = 0; u < 3; ++u)
    {
        const int first = static_cast<int>(mesh.faces[3 * i + u]);
        if (fixed)
        {
            auto hi = std::max({dot(axis, b.p[0]), dot(axis, b.p[1]), dot(axis, b.p[2])});
            if (dot(axis, a.p[u]) - hi < radius) planes.push_back({axis, hi + guard, hi + safe, first, -1});
        }
        else
            for (int v = 0; v < 3; ++v)
            {
                int second = static_cast<int>(mesh.faces[3 * j + v]);
                if (dot(axis, a.p[u] - b.p[v]) < radius)
                    planes.push_back({axis, guard, safe, first, second});
            }
    }
    if (planes.size() > 4000000) throw std::runtime_error("Too many simultaneous pose contact constraints");
}

std::vector<Plane> contacts(const Topology& mesh, const Positions& packed,
                            const std::vector<SurfaceTree>& bodies, double minimum, const Checkpoint& check,
                            double separationGoal)
{
    const double guard = separationGoal > 0. ? separationGoal : minimum + 3.e-5;
    std::vector<Plane> planes;
    SurfaceView view{packed, mesh.faces};
    SurfaceTree moving(view);
    for (std::size_t i = 0; i < mesh.faces.size() / 3; ++i)
    {
        if (check && i % 256 == 0) check();
        Face a(view, i);
        auto near = [&](const SurfaceTree& tree, bool fixed) {
            // Omitted pairs cannot close the gap within the trust radius.
            double radius = guard + (fixed ? 1 : 2) * trust + 1.e-6;
            double r2 = radius * radius;
            tree.visitClosest(Box(a), r2, [&](std::size_t j, const Face& b, double&) {
                if (!fixed && (j <= i || mesh.adjacent(i, j))) return;
                if (distance2(a, b) >= r2) return;
                addSupport(planes, mesh, a, i, b, j, fixed, minimum, radius, separationGoal);
            });
        };
        for (const auto& body : bodies)
            near(body, true);
        near(moving, false);
    }
    return planes;
}

// Rebuild the spatial index and measure global minima independently of
// the separating planes and pair list used by the optimizer.
PoseLimits measure(const Topology& mesh, const Positions& packed, const Points& start,
                   const std::vector<SurfaceTree>& bodies, const GuardSettings& settings,
                   const Checkpoint& check, std::string* firstViolation = nullptr)
{
    // In diagnostic mode only explicit limit failures are collected.
    // Malformed surfaces, cancellation and internal errors still propagate.
    auto violation = [&](const std::string& reason) {
        if (!firstViolation) throw std::runtime_error(reason);
        if (firstViolation->empty()) *firstViolation = reason;
    };
    validateSurface(packed, mesh.faces);
    SurfaceView view{packed, mesh.faces};
    SurfaceTree tree(view);
    PoseLimits result;
    for (const auto& body : bodies)
    {
        if (check) check();
        auto pair = tree.distanceTo(body);
        if (!(pair.distance >= settings.clearance))
            violation("Insufficient obstacle " + std::to_string(result.obstacles.size()) +
                      " clearance at receiver face " + std::to_string(pair.firstFace) + ", obstacle face " +
                      std::to_string(pair.secondFace));
        result.obstacles.push_back(pair);
    }
    double best = std::numeric_limits<double>::infinity();
    result.minimumProjectedArea = result.minimumBindEdge = best;
    result.maximumBindEdge = 0;
    for (std::size_t i = 0; i < mesh.faces.size() / 3; ++i)
    {
        if (check && i % 256 == 0) check();
        Face a(view, i);
        double value = dot(mesh.scaledNormal[i], a.normal);
        if (!(value >= mesh.minimumArea[i])) violation("Pose area failure at face " + std::to_string(i));
        result.minimumProjectedArea = std::min(result.minimumProjectedArea, value);
        tree.visitClosest(Box(a), best, [&](std::size_t j, const Face& b, double& bound) {
            if (j <= i || mesh.adjacent(i, j)) return;
            double d = distance2(a, b);
            if (d < bound)
            {
                bound = d;
                result.self = {std::sqrt(d), i, j};
            }
        });
    }
    if (!(result.self.distance >= settings.clearance))
        violation("Insufficient self clearance at receiver faces " + std::to_string(result.self.firstFace) +
                  " and " + std::to_string(result.self.secondFace));
    for (const auto& e : mesh.edges)
    {
        auto len = std::sqrt(squared(point(packed, e.a) - point(packed, e.b)));
        if (!(len >= e.low && len <= e.high)) violation("Pose edge outside limits");
        result.minimumBindEdge = std::min(result.minimumBindEdge, len / e.rest);
        result.maximumBindEdge = std::max(result.maximumBindEdge, len / e.rest);
    }
    for (std::size_t i = 0; i < start.size(); ++i)
    {
        double delta = std::sqrt(squared(point(packed, i) - start[i]));
        if (!(delta <= settings.budget) || (mesh.locked[i] && delta != 0))
            violation("Displacement or lock violation at vertex " + std::to_string(i));
        if (delta >= .999 * settings.budget) ++result.atBudget;
        if (delta > result.movement)
        {
            result.movement = delta;
            result.furthest = i;
        }
    }
    return result;
}
double objective(const Topology& mesh, const Points& x, const Points& target, double smooth)
{
    double sum = 0;
    for (std::size_t i = 0; i < x.size(); ++i)
        sum += squared(x[i] - target[i]);
    for (auto e : mesh.edges)
        sum += smooth * squared((x[e.a] - target[e.a]) - (x[e.b] - target[e.b]));
    return sum;
}

}

using namespace guard;

Positions restrictTarget(SurfaceView skin, const Positions& rest, const Positions& goal,
                         const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                         PoseFit& report, const Checkpoint& check, guard::Strategy* strategy,
                         PoseProjection* projection)
{
    if (strategy) strategy->enter(Phase::Initial);
    if (check) check();
    validate(settings);
    if (skin.positions.size() != rest.size() || rest.size() != goal.size())
        throw std::invalid_argument("Guarded target size mismatch");
    validateSurface(skin.positions, skin.triangles);
    validateSurface(rest, skin.triangles);
    const double smooth = settings.smooth;
    Topology mesh(skin, rest, settings);
    std::vector<SurfaceTree> fixed;
    fixed.reserve(obstacles.size());
    for (auto body : obstacles)
    {
        validateSurface(body.positions, body.triangles);
        fixed.emplace_back(body);
    }
    Points x, target;
    for (std::size_t i = 0; i < goal.size() / 3; ++i)
    {
        x.push_back(point(skin.positions, i));
        target.push_back(point(goal, i));
    }
    const Points start = x;
    Positions packed = skin.positions;
    report.initial = measure(mesh, packed, start, fixed, settings, check);
    if (projection)
    {
        projection->candidate =
            measure(mesh, goal, start, fixed, settings, check, &projection->firstViolation);
        if (!projection->adjusted())
        {
            report.final = projection->candidate;
            if (strategy) strategy->enter(Phase::Done);
            if (check) check();
            return goal;
        }
    }
    // Reserve a small margin for conversion to float at the displacement cap.
    const double cap = settings.budget - std::min(settings.budget * 1.e-4, 1.e-6);
    double score = objective(mesh, x, target, smooth);
    int iterations = 0;
    for (int k = 0; k < settings.steps; ++k)
    {
        if (strategy) strategy->enter(Phase::Proximity);
        auto planes = strategy ? strategy->find(mesh, packed, fixed, settings.clearance, check)
                               : contacts(mesh, packed, fixed, settings.clearance, check);
        if (strategy) strategy->enter(Phase::Direction);
        Points trial(x);
        for (std::size_t i = 0; i < x.size(); ++i)
        {
            if (mesh.locked[i]) continue;
            auto& adj = mesh.neighbors[i];
            V d = target[i] - x[i];
            V bias{};
            for (auto j : adj)
                bias = bias + ((x[j] - target[j]) + d);
            const auto delta = (1. / (1. + 2. * smooth * adj.size())) * (d + smooth * bias);
            trial[i] = x[i] + capped(delta, .94 * trust);
        }
        if (strategy) strategy->enter(Phase::Projection);
        for (int pass = 0; pass < 96; ++pass)
        {
            if (check && pass % 16 == 0) check();
            auto worst = mesh.shape(trial, true);
            for (auto& p : planes)
                worst = std::max(worst, p.project(trial, mesh.locked));
            for (std::size_t i = 0; i < x.size(); ++i)
            {
                if (mesh.locked[i]) continue;
                auto total = trial[i] - start[i];
                const double over = std::sqrt(squared(total)) - cap;
                if (over > 0)
                {
                    trial[i] = start[i] + capped(total, cap);
                    worst = std::max(worst, over);
                }
                auto d = trial[i] - x[i];
                double excess = std::sqrt(squared(d)) - (trust - 1.e-6);
                if (excess <= 0) continue;
                trial[i] = x[i] + capped(d, trust - 1.e-6);
                worst = std::max(worst, excess);
            }
            if (worst < 1.e-8) break;
        }
        if (strategy) strategy->enter(Phase::Acceptance);
        // Line search after quantization to the actual output precision.
        // Both the original and accepted endpoints must respect the planes.
        double scale = 1.;

        bool accepted = false;
        Points candidate(x.size());
        for (int attempt = 0; attempt < 16; ++attempt, scale *= .5)
        {
            for (std::size_t i = 0; i < x.size(); ++i)
                candidate[i] = x[i] + scale * (trial[i] - x[i]);
            auto actual = pack(candidate);
            for (std::size_t i = 0; i < x.size(); ++i)
                candidate[i] = point(actual, i);
            if (mesh.shape(candidate, false) > 0) continue;
            bool safe = true;
            for (std::size_t i = 0; i < x.size(); ++i)
            {
                if (squared(candidate[i] - x[i]) > trust * trust ||
                    squared(candidate[i] - start[i]) > settings.budget * settings.budget ||
                    (mesh.locked[i] && candidate[i] != start[i]))
                {
                    safe = false;
                    break;
                }
            }
            if (!safe) continue;
            for (auto& p : planes)
            {
                V d = candidate[p.first];
                if (p.second >= 0) d = d - candidate[p.second];
                if (dot(p.normal, d) < p.accepted)
                {
                    safe = false;
                    break;
                }
            }
            if (!safe) continue;
            const double cost = objective(mesh, candidate, target, smooth);
            if (cost >= score - std::min(1.e-12, 1.e-8 * score)) continue;
            score = cost;
            x.swap(candidate);
            packed.swap(actual);
            accepted = true;
            ++iterations;
            break;
        }
        if (!accepted || score < 1.e-15) break;
    }
    if (strategy) strategy->enter(Phase::Final);
    report.steps = iterations;
    report.cost = score;
    report.final = measure(mesh, packed, start, fixed, settings, check);
    if (check) check();
    if (strategy) strategy->enter(Phase::Done);
    return packed;
}
}

namespace pyrrha
{
PoseLimits checkPose(SurfaceView skin, const Positions& rest, const Positions& fitted,
                     const std::vector<SurfaceView>& obstacles, const GuardSettings& settings,
                     const Checkpoint& check)
{
    using namespace fitting::guard;
    validate(settings);
    if (skin.positions.size() != rest.size() || fitted.size() != rest.size())
        throw std::invalid_argument("Mismatched pose vertex count");
    validateSurface(skin.positions, skin.triangles);
    validateSurface(rest, skin.triangles);
    Topology mesh(skin, rest, settings);
    std::vector<geometry::SurfaceTree> fixed;
    for (auto body : obstacles)
    {
        validateSurface(body.positions, body.triangles);
        fixed.emplace_back(body);
    }
    Points start;
    for (std::size_t i = 0; i < fitted.size() / 3; ++i)
        start.push_back(geometry::point(skin.positions, i));
    return measure(mesh, fitted, start, fixed, settings, check);
}
}

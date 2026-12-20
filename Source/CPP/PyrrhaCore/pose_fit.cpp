#include "pose_fit_internal.h"
#include "pose_refine_internal.h"

namespace pyrrha::fitting
{
namespace
{
using namespace geometry;
using Points = std::vector<V>;

struct Sample
{
    std::array<std::uint32_t, 3> indices;
    V weights;
    double mass = 0;

    V at(const Points& x) const
    {
        V value{};
        for (int j = 0; j < 3; ++j)
            value = value + weights[j] * x[indices[j]];
        return value;
    }

    void distribute(V delta, Points& result) const
    {
        for (int j = 0; j < 3; ++j)
        {
            auto& v = result[indices[j]];
            v = v + (mass * weights[j]) * delta;
        }
    }
};

Points unpack(const Positions& positions)
{
    Points points(positions.size() / 3);
    for (std::size_t i = 0; i < points.size(); ++i)
        points[i] = point(positions, i);
    return points;
}

double inner(const Points& left, const Points& right)
{
    double sum = 0;
    for (std::size_t i = 0; i < left.size(); ++i)
        sum += dot(left[i], right[i]);
    if (!std::isfinite(sum)) throw std::runtime_error("Non-finite pose fit residual");
    return sum;
}

// W maps receiver points to the bind material coordinates of every source
// vertex. M is the lumped bind area, normalized to receiver vertex count.
// Apply W' M W + lambda L' L to xyz together without forming a dense matrix.
struct System
{
    const PoseSurfaces& surfaces;
    double lambda;
    std::vector<Sample> rows;
    std::vector<Indices> graph;
    std::vector<double> diagonal;
    Points rhs;

    System(const PoseSurfaces& s, const PoseSettings& options, const Checkpoint& check)
        : surfaces(s), lambda(options.regularization)
    {
        if (check) check();
        if (!(lambda >= 0 && lambda <= 100) || !(options.tolerance >= 1e-14 && options.tolerance <= 1e-3) ||
            options.iterations < 1 || options.iterations > 4096 ||
            !(options.maximumP95 > 0 && std::isfinite(options.maximumP95)))
            throw std::invalid_argument("Invalid pose fit settings");
        if (s.high.size() != s.highBind.positions.size() || s.low.size() != s.lowBind.positions.size())
            throw std::invalid_argument("Pose vertex counts do not match the bind meshes");
        validateSurface(s.high, s.highBind.triangles);
        validateSurface(s.low, s.lowBind.triangles);
        MaterialMap map(s.highBind, s.lowBind, s.grid, check);
        const auto& faces = s.lowBind.triangles;
        const auto n = s.low.size() / 3;
        rows.resize(s.high.size() / 3);
        double total = 0;
        for (std::size_t t = 0; t < map.cells().size(); ++t)
        {
            if (check && t % 4096 == 0) check();
            const auto& cell = map.cells()[t];
            const double area = std::sqrt(Face(s.highBind, t).norm2);
            total += area;
            for (int c = 0; c < 3; ++c)
            {
                auto& row = rows[s.highBind.triangles[3 * t + c]];
                const auto p = cell.corners[c];
                double d = map.denominator();
                row.weights = {(d - p.u - p.v) / d, p.u / d, p.v / d};
                for (int j = 0; j < 3; ++j)
                    row.indices[j] = faces[cell.receiver * 3 + j];
                row.mass += area / 3;
            }
        }
        rhs.resize(n);
        diagonal.resize(n);
        const auto initial = unpack(s.low);
        for (std::size_t i = 0; i < rows.size(); ++i)
        {
            auto& row = rows[i];
            row.mass *= n / total;
            row.distribute(point(s.high, i) - row.at(initial), rhs);
            for (int j = 0; j < 3; ++j)
                diagonal[row.indices[j]] += row.mass * row.weights[j] * row.weights[j];
        }
        graph.resize(n);
        for (std::size_t i = 0; i < faces.size(); ++i)
        {
            auto a = faces[i], b = faces[i % 3 == 2 ? i - 2 : i + 1];
            graph[a].push_back(b);
            graph[b].push_back(a);
        }
        for (std::size_t i = 0; i < n; ++i)
        {
            auto& adj = graph[i];
            std::sort(adj.begin(), adj.end());
            adj.erase(std::unique(adj.begin(), adj.end()), adj.end());
            diagonal[i] += lambda;
            for (auto j : adj)
                diagonal[j] += lambda / adj.size() / adj.size();
        }
        for (double d : diagonal)
            if (!(d > 0 && std::isfinite(d))) throw std::runtime_error("Singular pose fit diagonal");
    }

    Points apply(const Points& x) const
    {
        Points y(x.size());
        for (const auto& row : rows)
            row.distribute(row.at(x), y);
        if (lambda == 0) return y;
        for (std::size_t i = 0; i < x.size(); ++i)
        {
            double w = 1. / graph[i].size();
            V delta = x[i];
            for (auto j : graph[i])
                delta = delta - w * x[j];
            y[i] = y[i] + lambda * delta;
            for (auto j : graph[i])
                y[j] = y[j] - (lambda * w) * delta;
        }
        return y;
    }

    Points precondition(Points residual) const
    {
        for (std::size_t i = 0; i < residual.size(); ++i)
            residual[i] = (1. / diagonal[i]) * residual[i];
        return residual;
    }

    double materialCost(const Points& x, Points* gradient, const Checkpoint& check) const
    {
        double sum = 0;
        for (std::size_t i = 0; i < rows.size(); ++i)
        {
            if (check && i % 8192 == 0) check();
            const auto& row = rows[i];
            auto delta = point(surfaces.high, i) - row.at(x);
            sum += row.mass * squared(delta);
            if (gradient) row.distribute(delta, *gradient);
        }
        return sum;
    }

    MaterialError error(const Positions& low) const
    {
        auto x = unpack(low);
        std::vector<double> distances(rows.size());
        MaterialError result;
        double integral = 0;
        for (std::size_t i = 0; i < rows.size(); ++i)
        {
            const auto& row = rows[i];
            const double d2 = squared(row.at(x) - point(surfaces.high, i));
            integral += row.mass * d2;
            distances[i] = std::sqrt(d2);
            if (distances[i] > result.maximum)
            {
                result.maximum = distances[i];
                result.worst = i;
            }
        }
        result.rms = std::sqrt(integral / x.size());
        std::sort(distances.begin(), distances.end());
        const double index = (distances.size() - 1) * .95;
        auto l = static_cast<std::size_t>(index);
        result.p95 = distances[l] + (index - l) * (distances[l + 1] - distances[l]);
        return result;
    }
};

Positions solve(const System& system, const PoseSettings& settings, PoseFit& report,
                const Checkpoint& check)
{
    const auto& rhs = system.rhs;
    Points displacement(rhs.size()), residual = rhs, p = system.precondition(rhs);
    const double norm2 = inner(rhs, rhs);
    double rho = inner(p, residual);
    report.iterations = 0;
    report.relativeResidual = norm2 > 0 ? 1. : 0.;
    while (report.relativeResidual > settings.tolerance)
    {
        if (check) check();
        if (report.iterations == settings.iterations)
            throw std::runtime_error("Pose fitting did not reach the requested relative residual");
        ++report.iterations;
        auto q = system.apply(p);
        double den = inner(p, q);
        if (den <= 0 || rho <= 0) throw std::runtime_error("Ill-conditioned pose fit");
        for (std::size_t i = 0; i < rhs.size(); ++i)
        {
            displacement[i] = displacement[i] + (rho / den) * p[i];
            residual[i] = residual[i] - (rho / den) * q[i];
        }
        report.relativeResidual = std::sqrt(inner(residual, residual) / norm2);
        // Verify against the original system, then restart if rounding
        // has separated the recursive residual from the actual one.
        const bool verify = report.relativeResidual <= settings.tolerance;
        if (verify)
        {
            auto a = system.apply(displacement);
            for (std::size_t i = 0; i < rhs.size(); ++i)
                residual[i] = rhs[i] - a[i];
            report.relativeResidual = std::sqrt(inner(residual, residual) / norm2);
            if (report.relativeResidual <= settings.tolerance) break;
        }
        auto z = system.precondition(residual);
        double next = inner(z, residual);
        for (std::size_t i = 0; i < p.size(); ++i)
            p[i] = verify ? z[i] : z[i] + (next / rho) * p[i];
        rho = next;
    }
    Positions result = system.surfaces.low;
    for (std::size_t i = 0; i < rhs.size(); ++i)
        for (int c = 0; c < 3; ++c)
        {
            auto& value = result[3 * i + c];
            value = static_cast<float>(value + displacement[i][c]);
            if (!std::isfinite(value)) throw std::runtime_error("Non-finite fitted position");
        }
    return result;
}
}

MaterialError evaluate(const PoseSurfaces& s, const Positions& points, const Checkpoint& check)
{
    if (s.low.size() != points.size()) throw std::invalid_argument("Wrong candidate size");
    validateSurface(points, s.lowBind.triangles);
    return System(s, {}, check).error(points);
}

Positions solveTarget(const PoseSurfaces& s, const PoseSettings& settings, PoseFit& report,
                      const Checkpoint& check)
{
    return solve(System(s, settings, check), settings, report, check);
}
}

namespace pyrrha
{
PoseFit fitPose(const PoseSurfaces& s, const PoseSettings& settings, const Checkpoint& check)
{
    PoseFit report;
    fitting::System system(s, settings, check);
    auto target = fitting::solve(system, settings, report, check);
    report.before = system.error(s.low);
    report.unconstrained = system.error(target);
    auto fitted = fitting::restrictTarget({s.low, s.lowBind.triangles}, s.lowBind.positions, target,
                                          s.obstacles, settings.guard, report, check);
    report.after = system.error(fitted);
    if (settings.refine)
    {
        using namespace fitting::guard;
        auto& detail = report.refinement.emplace();
        detail.baseline = report.after;
        detail.limits = report.final;
        auto loss = [&](const Points& x, Points* gradient) {
            return system.materialCost(x, gradient, check);
        };
        auto visit = [&](const Positions& candidate, const Progress& step) {
            detail.attempted = step.step;
            const auto error = system.error(candidate);
            if (error.rms < report.after.rms && error.p95 <= detail.baseline.p95 &&
                error.maximum <= detail.baseline.maximum)
            {
                report.after = error;
                detail.selected = step.step;
                fitted = candidate;
            }
        };
        refine(s, settings.guard, fitted, {}, loss, visit, check);
        const SurfaceView original{s.low, s.lowBind.triangles};
        report.final = checkPose(original, s.lowBind.positions, fitted, s.obstacles, settings.guard, check);
        if (detail.selected)
        {
            Topology mesh(original, s.lowBind.positions, settings.guard);
            report.cost =
                objective(mesh, fitting::unpack(fitted), fitting::unpack(target), settings.guard.smooth);
        }
    }
    if (check) check();
    if (report.after.p95 <= settings.maximumP95) report.positions = std::move(fitted);
    return report;
}
}

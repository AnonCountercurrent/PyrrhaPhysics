#pragma once

// Test-only objective variants. All use the production geometry and step search.
#include "pose_refine_internal.h"

namespace refinement
{
using namespace pyrrha;
using namespace pyrrha::fitting::guard;

struct Metric
{
    struct Material
    {
        V high{}, weights{};
        std::array<unsigned, 3> ids{};
        double area = 0.;
    };
    std::vector<Material> rows;

    Metric(const PoseSurfaces& s, int mode)
    {
        if (mode < 3) return;
        MaterialMap map(s.highBind, s.lowBind, s.grid);
        rows.resize(s.high.size() / 3);
        const double den = map.denominator();
        double total = 0;
        for (std::size_t t = 0; t < map.cells().size(); ++t)
        {
            const auto& cell = map.cells()[t];
            const double area = std::sqrt(Face(s.highBind, t).norm2);
            for (int j = 0; j < 3; ++j)
            {
                auto index = s.highBind.triangles[3 * t + j];
                auto& row = rows[index];
                const auto p = cell.corners[j];
                row.high = point(s.high, index);
                row.weights = {(den - p.u - p.v) / den, p.u / den, p.v / den};
                for (int c = 0; c < 3; ++c)
                    row.ids[c] = s.lowBind.triangles[3 * cell.receiver + c];
                row.area += area;
                total += area;
            }
        }
        for (auto& row : rows)
            row.area =
                mode == 4 ? s.low.size() / 3 * row.area / total : double(s.low.size() / 3) / rows.size();
    }

    double value(const Points& x, int mode, Points* descent = nullptr) const
    {
        double sum = 0;
        for (const auto& row : rows)
        {
            V d = row.high;
            for (int c = 0; c < 3; ++c)
                d = d - row.weights[c] * x[row.ids[c]];
            double r = squared(d);
            double scale = row.area;
            if (mode == 5) scale *= std::sqrt(r);
            if (mode == 6) scale *= r;
            sum += scale * r;
            if (descent)
                for (int c = 0; c < 3; ++c)
                {
                    auto& g = descent->at(row.ids[c]);
                    g = g + (scale * row.weights[c]) * d;
                }
        }
        return sum;
    }
};

struct Control
{
    double penalty;
    int power;
    double radius;
    int steps;
    bool originalMargin = false;
};

double energy(const Metric& metric, const Points& x, const Points& target, const Topology& mesh,
              const Control& opt)
{
    if (opt.power >= 3) return metric.value(x, opt.power);
    if (opt.power == 0) return objective(mesh, x, target, opt.penalty);
    double sum = 0;
    for (std::size_t i = 0; i < x.size(); ++i)
    {
        const double d2 = squared(target[i] - x[i]);
        sum += d2 * d2;
    }
    return sum;
}

Positions improve(const PoseSurfaces& s, const GuardSettings& guard, const Positions& goal,
                  Positions packed, const Control& opt, PoseFit& report, std::ostream& trace)
{
    if (goal.size() != s.low.size() || s.high.size() != s.highBind.positions.size())
        throw std::invalid_argument("Invalid sample size");
    SurfaceView skin{s.low, s.lowBind.triangles};
    Topology mesh(skin, s.lowBind.positions, guard);
    Points target;
    for (std::size_t i = 0; i < goal.size() / 3; ++i)
        target.push_back(point(goal, i));
    Metric metric(s, opt.power);
    Search limits{opt.steps, opt.radius,
                  (opt.power == 2 || opt.power >= 5) ? 1.e9 : 1. / (1. + opt.penalty * 12),
                  opt.originalMargin};
    auto loss = [&](const Points& x, Points* gradient) {
        if (opt.power >= 3) return metric.value(x, opt.power, gradient);
        if (gradient)
            for (std::size_t i = 0; i < x.size(); ++i)
            {
                const auto diff = target[i] - x[i];
                if (opt.power == 2)
                    (*gradient)[i] = squared(diff) * diff;
                else
                {
                    V bias{};
                    for (auto j : mesh.neighbors[i])
                        bias = bias + (diff + (x[j] - target[j]));
                    (*gradient)[i] = diff + opt.penalty * bias;
                }
            }
        return energy(metric, x, target, mesh, opt);
    };
    report.steps = 0;
    Points current;
    for (std::size_t i = 0; i < packed.size() / 3; ++i)
        current.push_back(point(packed, i));
    report.cost = loss(current, nullptr);
    trace << "step,cost,radius,contacts,rows,scale\n";
    refine(s, guard, packed, limits, loss,
           [&](const Positions& candidate, const Progress& state) {
               report.steps = state.step;
               report.cost = state.cost;
               packed = candidate;
               trace << state.step - 1 << ',' << state.cost << ',' << state.radius << ',' << state.contacts
                     << ',' << state.rows << ',' << state.scale << '\n';
           },
           {});
    report.final = checkPose(skin, s.lowBind.positions, packed, s.obstacles, guard);
    return packed;
}
}

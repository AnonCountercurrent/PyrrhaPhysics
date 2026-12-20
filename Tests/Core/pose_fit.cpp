#include <pyrrha/pose_fit.h>

#include <cmath>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;

void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

template <class F> void rejects(const char* part, F operation)
{
    try
    {
        operation();
    }
    catch (const std::exception& e)
    {
        if (std::string(e.what()).find(part) != std::string::npos) return;
        throw;
    }
    throw std::runtime_error(std::string("Missing pose fit failure: ") + part);
}

Positions moved(Positions x, double dz, double scale = 1.)
{
    for (std::size_t i = 0; i < x.size(); ++i)
        x[i] = static_cast<float>(scale * x[i] + (i % 3 == 2 ? dz : 0.));
    return x;
}

void test()
{
    // A nonuniform subdivision with a differently ordered, shared edge.
    const Positions low{0, 0, 0, .04f, 0, 0, 0, .04f, 0, 0, 0, .04f};
    const Indices faces{0, 1, 2, 1, 0, 3};
    const Positions fine{0, 0, .04f, 0, .04f, 0, .04f, 0, 0, 0, 0, 0, .02f, 0, 0, 0, .02f, 0};
    const Indices cells{4, 3, 0, 3, 4, 5, 2, 4, 0, 1, 5, 4, 4, 2, 1};
    const SurfaceView target{low, faces}, source{fine, cells};
    Positions current = low, high = moved(fine, .012);
    PoseSurfaces s{source, target, high, current, {2}, {}};
    PoseSettings opts;
    auto a = fitPose(s, opts), b = fitPose(s, opts);
    require(a.accepted() && a.positions == b.positions && a.steps == b.steps, "Determinism");
    require(a.after.maximum < 1e-6 && a.unconstrained.maximum < 1e-7, "Rigid translation");
    require(a.relativeResidual <= opts.tolerance && a.iterations > 0 && a.steps > 0, "PCG");
    require(std::abs(a.before.rms - .012) < 1e-7 && std::isinf(a.final.self.distance), "Material weights");
    require(high == moved(fine, .012) && current == low, "Source arrays were modified");

    require(!a.refinement, "Unexpected precision pass");
    opts.guard.steps = 1;
    int baselineCalls = 0;
    auto limited = fitPose(s, opts, [&] { ++baselineCalls; });
    require(!limited.accepted() && limited.after.p95 > .005, "Expected a limited first pass");
    opts.refine = true;
    int preciseCalls = 0;
    auto improved = fitPose(s, opts, [&] { ++preciseCalls; });
    require(improved.accepted() && improved.refinement && improved.refinement->selected > 0 &&
                improved.refinement->selected <= improved.refinement->attempted &&
                improved.refinement->attempted <= 40 &&
                improved.refinement->baseline.rms == limited.after.rms &&
                improved.after.maximum < limited.after.maximum && improved.after.rms < limited.after.rms &&
                improved.after.p95 < .005 && improved.positions == fitPose(s, opts).positions,
            "Refinement failed to recover a feasible pose");
    require(preciseCalls > baselineCalls + 4, "No refinement checkpoints");
    int counter = 0;
    rejects("cancel refinement", [&] {
        fitPose(s, opts, [&] {
            if (++counter == (baselineCalls + preciseCalls) / 2)
                throw std::runtime_error("cancel refinement");
        });
    });
    require(high == moved(fine, .012) && current == low, "Refinement changed input");
    high = fine;
    auto kept = fitPose(s, opts);
    require(kept.refinement && !kept.refinement->selected && !kept.refinement->attempted &&
                kept.positions == low && kept.after.p95 == 0,
            "Stationary point");
    opts = {};
    a = fitPose(s, opts);
    require(a.accepted() && a.positions == low && a.iterations == 0 && a.steps == 0, "Zero residual");
    high = moved(fine, .006, 1.1);
    opts.regularization = 0;
    a = fitPose(s, opts);
    require(a.after.maximum < 1e-6 && a.final.maximumBindEdge < 1.101 && a.final.minimumBindEdge > 1.099,
            "Uniform scale");
    opts.iterations = 1;
    rejects("residual", [&] { fitPose(s, opts); });
    opts = {};
    high = moved(fine, .012);
    opts.guard.budget = .0001;
    a = fitPose(s, opts);
    require(!a.accepted() && a.after.p95 > .011 && a.final.movement <= .0001 && a.final.atBudget == 4,
            "Budget and error rejection");
    opts.refine = true;
    auto denied = fitPose(s, opts);
    require(!denied.accepted() && denied.refinement && denied.positions.empty() &&
                denied.after.p95 <= a.after.p95 && denied.final.movement <= opts.guard.budget,
            "Refinement ignored the movement or error limit");
    opts.maximumP95 = .03;
    opts.guard.budget = .03;
    opts.guard.locked = {0, 2};
    a = fitPose(s, opts);
    require(a.accepted() && a.final.movement > .001 && a.positions[2] == low[2] && a.positions[8] == low[8],
            "Selective locks");
    opts.refine = false;
    require(fitPose(s, opts).accepted(), "Baseline selective locks");
    opts.refine = true;
    opts.guard.locked = {3, 2, 1, 0};
    require(fitPose(s, opts).positions == low, "All vertices locked");
    opts.guard.locked = {1, 1};
    rejects("locked", [&] { fitPose(s, opts); });
    opts.guard.locked = {4};
    rejects("locked", [&] { fitPose(s, opts); });
    opts = {};
    opts.guard.clearance = 0;
    rejects("guard", [&] { fitPose(s, opts); });
    opts = {};
    opts.regularization = std::numeric_limits<double>::quiet_NaN();
    rejects("settings", [&] { fitPose(s, opts); });
    opts = {};
    opts.maximumP95 = 0;
    rejects("settings", [&] { fitPose(s, opts); });
    opts = {};
    int calls = 0;
    rejects("stop", [&] {
        fitPose(s, opts, [&] {
            if (++calls == 12) throw std::runtime_error("stop");
        });
    });
    s.grid.denominator = 3;
    rejects("matching", [&] { fitPose(s, opts); });
    s.grid.denominator = 2;
    high.pop_back();
    rejects("counts", [&] { fitPose(s, opts); });
    high.assign(fine.size(), 0);
    rejects("Degenerate", [&] { fitPose(s, opts); });

    const Positions plane{0, 0, 0, .04f, 0, 0, 0, .04f, 0};
    const Indices tri{0, 1, 2};
    const SurfaceView flat{plane, tri};
    const Positions base = moved(plane, .01), through = moved(plane, -.01);
    Positions ceiling = moved(plane, .03);
    PoseSurfaces cloth{flat, flat, through, base, {1}, {flat, {ceiling, tri}}};
    opts.maximumP95 = .02;
    opts.guard.clearance = .002;
    auto result = fitPose(cloth, opts);
    require(result.accepted() && result.final.obstacles.size() == 2 &&
                result.final.obstacles[0].distance >= .002 && result.final.obstacles[0].distance < .0021 &&
                result.final.obstacles[1].distance > .027,
            "Two obstacles");
    opts.refine = true;
    auto fineCloth = fitPose(cloth, opts);
    require(fineCloth.accepted() && fineCloth.refinement && fineCloth.final.obstacles[0].distance >= .002 &&
                fineCloth.final.obstacles[1].distance > .027 && fineCloth.after.p95 <= result.after.p95,
            "Refined clearance");
    ceiling = moved(plane, .0105);
    rejects("obstacle 1", [&] { fitPose(cloth, opts); });
    ceiling = base;
    rejects("obstacle 1", [&] { fitPose(cloth, opts); });
}
}

int main()
try
{
    test();
    std::cout << "Static material fit verified.\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

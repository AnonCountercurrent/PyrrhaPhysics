#include "guard_refine.h"

#include <iostream>
#include <sstream>

namespace
{
using namespace pyrrha;

void expect(bool ok, const char* test)
{
    if (!ok) throw std::runtime_error(test);
}

template <typename F> void rejects(F fn)
{
    try
    {
        fn();
    }
    catch (const std::exception&)
    {
        return;
    }
    throw std::runtime_error("Invalid refinement accepted");
}

Positions shift(Positions a, double delta)
{
    for (std::size_t k = 2; k < a.size(); k += 3)
        a[k] = float(a[k] + delta);
    return a;
}

void test()
{
    Positions flat{0, 0, 0, .05f, 0, 0, .05f, .05f, 0, 0, .05f, 0};
    Indices faces{0, 1, 2, 0, 2, 3};
    auto start = shift(flat, .01), goal = shift(flat, -.006), ceiling = shift(flat, .027);
    auto original = goal;
    SurfaceView rest{flat, faces};
    PoseSurfaces scene{rest, rest, goal, start, {1}, {rest, {ceiling, faces}}};
    GuardSettings guard;
    PoseFit report;
    std::ostringstream out;
    auto project = [&](int mode = 0) {
        return refinement::improve(scene, guard, goal, start, {0., mode, .0016, 50}, report, out);
    };
    for (auto mode : {0, 2, 3, 4, 5, 6})
    {
        const auto x = project(mode);
        expect(x == project(mode), "Non-repeatable refinement");
        expect(report.final.obstacles.at(0).distance >= guard.clearance &&
                   report.final.obstacles.at(0).distance < .0011 &&
                   report.final.obstacles.at(1).distance >= .025,
               "Contact");
        expect(report.final.movement <= guard.budget && report.steps > 0, "Movement");
    }
    expect(goal == original, "Original goal changed");
    guard.budget = .0025;
    auto a = project();
    expect(report.final.atBudget == 4 && report.final.movement <= guard.budget, "Displacement cap");
    guard.locked = {0, 3};
    a = project();
    expect(a[2] == start[2] && a[11] == start[11] && a[5] < .008, "Locks");
    std::swap(faces[0], faces[1]);
    std::swap(faces[3], faces[5]);
    auto b = project();
    expect(b == a, "Index order");
    guard.locked = {0, 1, 2, 3};
    expect(project() == start, "Fixed mesh");
    guard.locked = {4};
    rejects([&] { project(); });
    guard = {};
    goal = shift(start, .006);
    goal[3] += .001f;
    a = project();
    const Indices order{2, 0, 3, 1};
    auto reorder = [&](Positions& points) {
        const auto ref = points;
        for (unsigned i = 0; i < order.size(); ++i)
            for (unsigned c = 0; c < 3; ++c)
                points[3 * order[i] + c] = ref[i * 3 + c];
    };
    for (auto* array : {&start, &goal, &flat, &ceiling})
        reorder(*array);
    for (auto& id : faces)
        id = order.at(id);
    reorder(a);
    expect(project() == a, "Vertex permutation");
    auto swap = goal;
    for (int i = 0; i < 3; ++i)
        std::swap(swap[i], swap[i + 6]);
    goal = swap;
    project();
    expect(report.final.minimumProjectedArea >= .2, "Projected area");
    goal.pop_back();
    rejects([&] { project(); });
    goal = swap;
    goal[3] = std::numeric_limits<float>::infinity();
    rejects([&] { project(); });
    goal = start;
    ceiling = start;
    rejects([&] { project(); });
}
}

int main()
try
{
    test();
    std::cout << "Static search, multiple obstacles, locks, order and validation passed.\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

#include "mesh_io.h"
#include "pose_proximity_internal.h"
using namespace pyrrha::fitting::guard;

#include <iostream>
#include <tuple>

namespace
{
using namespace fixture;

void require(bool value, const char* what)
{
    if (!value) throw std::runtime_error(what);
}

Positions plane(double x, double z)
{
    Positions p;
    for (auto q : std::array<V, 3>{{{x, 0., z}, {x + .04, 0., z}, {x, .04, z}}})
        for (double v : q)
            p.push_back(float(v));
    return p;
}

Positions sheets(double x, double a, double b)
{
    Positions p = plane(x, a);
    auto second = plane(x, b);
    p.insert(p.end(), second.begin(), second.end());
    return p;
}

auto sorted(const std::vector<Plane>& planes)
{
    std::vector<std::tuple<int, int, V, double, double>> list;
    for (const auto& p : planes)
        list.emplace_back(p.first, p.second, p.normal, p.lower, p.accepted);
    std::sort(list.begin(), list.end());
    return list;
}

void trial(bool reuse, double x)
{
    GuardSettings limits;
    Proximity search;
    search.extra = .0019;
    search.reuse = reuse;
    search.ordered = reuse;
    Indices f{0, 1, 2, 3, 4, 5}, side{0, 1, 2};
    const auto low = sheets(x, 0, .008);
    Topology mesh({low, f}, low, limits);
    const auto down = plane(x, -.0045), up = plane(x, .0125);
    std::vector<SurfaceTree> obstacles;
    obstacles.emplace_back(SurfaceView{up, side});
    obstacles.emplace_back(SurfaceView{down, side});
    int calls = 0;
    auto compare = [&](const Positions& points) {
        auto ref = contacts(mesh, points, obstacles, limits.clearance, {});
        auto actual = search(mesh, points, obstacles, limits.clearance, [&] { ++calls; });
        require(sorted(ref) == sorted(actual), "Missing, extra or changed separating plane");
        for (std::size_t i = 0; i < ref.size(); ++i)
            require(sorted({ref[i]}) == sorted({actual[i]}), "Changed contact order");
        return actual;
    };
    require(compare(low).empty(), "Unexpected initial pairs");
    auto self = compare(sheets(x, .0018, .0062));
    require(!self.empty() && self.front().second >= 0, "Discarded approaching self pair");
    auto bodies = compare(sheets(x, -.0018, .0098));
    require(bodies.size() == 6 && bodies.front().second < 0, "Discarded approaching body pairs");
    if (reuse) require(search.refresh == 1, "Expected cached queries");
    compare(sheets(x, .00191, .00609));
    if (reuse) require(search.refresh == 2, "Missed travel threshold");
    for (int i = 0; i < 100; ++i)
    {
        auto p = sheets(x, .002 * std::sin(i * .13), .008 - .00195 * std::sin(i * .27));
        p[1] += .001 * std::cos(i * .21);
        p[8] += .00015 * std::cos(i * .29);
        p[13] += .004 * std::cos(i * .1);
        compare(p);
    }
    require(calls > 0, "No checkpoints");
    bool stopped = false;
    try
    {
        search(mesh, low, obstacles, limits.clearance, [&] { throw 1; });
    }
    catch (int)
    {
        stopped = true;
    }
    require(stopped, "Cancellation ignored");
}
void layers(double spacing)
{
    Positions bind;
    Indices faces;
    for (unsigned i = 0; i < 64; ++i)
    {
        auto u = plane(.0008 * std::sin(i), i * spacing);
        bind.insert(bind.end(), u.begin(), u.end());
        for (unsigned j = 0; j < 3; ++j)
            faces.push_back(3 * i + j);
    }
    GuardSettings cfg;
    Topology mesh({bind, faces}, bind, cfg);
    Proximity query;
    query.extra = .005;
    query.reuse = query.ordered = true;
    for (int k = 0; k < 12; ++k)
    {
        auto sample = bind;
        for (std::size_t v = 0; v < bind.size() / 3; ++v)
        {
            sample[3 * v] += .0025 * std::sin(.4 * k + double(v) / 3);
            sample[3 * v + 2] += .00003 * std::cos(.6 * k + double(v));
        }
        auto a = contacts(mesh, sample, {}, cfg.clearance, {});
        auto b = query(mesh, sample, {}, cfg.clearance, {});
        require(a.size() == b.size() && a.empty() == (spacing > .1), "Missing layer pairs");
        for (std::size_t j = 0; j < a.size(); ++j)
            require(sorted({a[j]}) == sorted({b[j]}), "Layer traversal changed");
    }
    require(query.refresh < 12, "No reuse in layer test");
}
}

int main()
try
{
    layers(.0011);
    layers(.3);
    for (bool reuse : {false, true})
        for (double shift : {0., -1.0, 36.5})
            trial(reuse, shift);
    std::cout << "Fresh, retained and expired two-sided proximity checks passed.\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

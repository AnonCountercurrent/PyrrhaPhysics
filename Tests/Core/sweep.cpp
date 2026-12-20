#include <pyrrha/sweep.h>

#include <cmath>
#include <iostream>
#include <random>
#include <stdexcept>

namespace
{
using namespace pyrrha;
void expect(bool ok, const char* reason)
{
    if (!ok) throw std::runtime_error(reason);
}

template <class F> void invalid(F fn)
{
    try
    {
        fn();
    }
    catch (const std::invalid_argument&)
    {
        return;
    }
    throw std::runtime_error("Unusable motion accepted");
}

Positions plane(float z)
{
    return {0, 0, z, .25f, 0, z, 0, .25f, z};
}

Positions append(Positions a, const Positions& b)
{
    a.insert(a.end(), b.begin(), b.end());
    return a;
}

void run()
{
    Indices one{0, 1, 2}, two{0, 1, 2, 3, 4, 5};
    auto floor = plane(0), top = plane(.004f), bottom = plane(-.004f);
    const LinearSurface flat{floor, floor, one};
    auto hit = sweptDistance(flat, {top, bottom, one});
    expect(hit.intersects() && hit.time == .5 && hit.depth == 0 && hit.lower == 0,
           "Missed contact between safe endpoints");
    auto miss = sweptDistance(flat, {top, bottom, one, 0, .125});
    expect(miss.safe(.001) && !miss.violation(.001), "Wrong tested range");
    auto split = sweptDistance({top, bottom, one, 0, .25}, {bottom, top, one, .75, 1.});
    expect(split.intersects() && split.time == .5, "Different time domains");
    const auto first = append(floor, top), last = append(floor, bottom);
    auto own = sweptSelfDistance({first, last, two});
    expect(own.intersects() && own.observed.firstFace == 0 && own.observed.secondFace == 1,
           "Missed moving self contact");
    auto incident = sweptSelfDistance({first, first, Indices{0, 1, 2, 0, 1, 5}}, {.001, 1.e-6, 0});
    expect(!incident.tested && incident.safe(.001), "Incorrect incident pair");
    auto near = plane(.0009f), far = plane(.0011f);
    auto tight = sweptDistance(flat, {far, near, one});
    expect(tight.violation(.001) && !tight.intersects() && tight.lower > 0 &&
               tight.observed.distance - tight.lower < 1.1e-6,
           "Wrong near miss");
    auto start = plane(.0011f), end = plane(.0051f);
    auto co = sweptDistance({floor, top, one}, {start, end, one});
    expect(co.safe(.001) && co.depth == 0 && co.samples == 2, "Rigid translation not cancelled");
    auto incomplete = sweptDistance(flat, {top, bottom, one}, {.001, 1.e-6, 0});
    expect(!incomplete.violation(.001) && !incomplete.safe(.001) && incomplete.lower == 0,
           "Unresolved interval claimed safe");
    auto behind = plane(-.002f);
    auto needle = sweptDistance(flat, {top, behind, one}, {.001, 1.e-8, 11});
    expect(needle.lower == 0 && needle.violation(.001) && !needle.intersects(),
           "Non-dyadic possible crossing hidden");
    auto swapped = floor;
    std::swap(swapped[3], swapped[6]);
    std::swap(swapped[4], swapped[7]);
    invalid([&] { sweptSelfDistance({floor, swapped, one}); });
    invalid([&] { sweptDistance(flat, {top, bottom, one, .6, .1}); });
    invalid([&] { sweptDistance(flat, flat, {0, 0, 99}); });
    invalid([&] { sweptDistance(flat, {top, bottom, Indices{0, 1, 3}}); });
    invalid([&] { sweptDistance(flat, {first, last, Indices{0, 0, 1}}); });
    invalid([&] { sweptSelfDistance(flat, {}, [] { throw std::invalid_argument("stop"); }); });
    // Analytic minima of parallel plates. Change the relative and common
    // speeds independently, including endpoints that cross in either order.
    std::mt19937 rng(199);
    std::uniform_real_distribution<float> value(-.005f, .005f);
    for (int i = 0; i < 512; ++i)
    {
        auto a = plane(value(rng)), b = plane(value(rng)), c = plane(value(rng)), d = plane(value(rng));
        const double da = double(a[2]) - c[2], db = double(b[2]) - d[2];
        const double exact = (da * db <= 0) ? 0 : std::min(std::abs(da), std::abs(db));
        auto test = sweptDistance({a, b, one}, {c, d, one});
        expect(test.lower <= exact + 1.e-12 && test.observed.distance + 1.e-12 >= exact,
               "Invalid bound on analytic motion");
        expect((exact >= .001 || !test.safe(.001)) && (exact <= .001 || !test.violation(.001)),
               "Incorrect analytic threshold classification");
    }
}
}

int main()
try
{
    run();
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

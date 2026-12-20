#include "substep.h"
#include <iostream>

namespace
{
using namespace pyrrha;
void expect(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}
template <class F> void refuses(const F& fn)
{
    try
    {
        fn();
    }
    catch (const std::exception&)
    {
        return;
    }
    throw std::runtime_error("Invalid repair accepted");
}
Positions panel(float z)
{
    return {0, 0, z, .1f, 0, z, 0, .1f, z};
}
Positions stack(Positions a, const Positions& b)
{
    a.insert(a.end(), b.begin(), b.end());
    return a;
}
void test()
{
    const Indices f{0, 1, 2}, doubled{0, 1, 2, 3, 4, 5};
    const auto base = panel(.002f), valid = panel(.0011f), under = panel(.0008f), floor = panel(0);
    const std::vector<SurfaceView> fixed{{floor, f}};
    const SurfaceView skin{base, f};
    auto check = [&](const Positions& p, GuardSettings g = GuardSettings{}) {
        return substep::project(skin, base, p, fixed, g, .000015, .0005);
    };
    auto same = check(valid);
    expect(same.points == valid && !same.changed, "Moved free vertices");
    auto up = check(under);
    expect(up.verified.obstacles[0].distance > .001 && up.changed == 3 && up.correction.distance < .00022 &&
               up.points == check(under).points,
           "Incorrect repair");
    auto a = stack(floor, base), b = stack(floor, under);
    auto layers = substep::project({a, doubled}, a, b, {}, {}, .000015, .0005);
    expect(layers.verified.self.distance > .001 && layers.correction.distance < .00012, "Self correction");
    GuardSettings settings;
    settings.locked = {0, 1, 2};
    auto pinned = substep::project({a, doubled}, a, b, {}, settings, .000015, .0005);
    expect(pinned.verified.self.distance > .001 && pinned.changed == 3, "Pinned sheet changed");
    refuses([&] { check(under, settings); });
    refuses([&] { substep::project({under, f}, base, under, fixed, settings, .000015, .0005); });
    refuses([&] { check(floor); });
    refuses([&] { check(panel(.0001f)); });
    refuses([&] { check(Positions(9)); });
    refuses([&] { check(Positions(6)); });
    auto level = check(panel(.001f));
    expect(level.verified.obstacles[0].distance >= .001 && level.correction.distance < .000016, "At limit");
    auto roof = panel(.0018f);
    refuses([&] { substep::project(skin, base, under, {{floor, f}, {roof, f}}, {}, .000015, .0005); });
    refuses([&] {
        substep::project(skin, base, under, fixed, {}, .000015, .0005,
                       [] { throw std::runtime_error("stop"); });
    });
}
}
int main()
try
{
    test();
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

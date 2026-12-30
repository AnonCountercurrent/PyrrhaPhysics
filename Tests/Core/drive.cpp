#include <pyrrha/drive.h>

#include <iostream>
#include <limits>

namespace
{
void check(bool ok)
{
    if(!ok) throw std::runtime_error("Unexpected soft target energy");
}

template<class Operation> void invalid(Operation op)
{
    try { op(); }
    catch(const std::invalid_argument&) { return; }
    check(false);
}
}

int main()
{
    using Point = std::array<double,3>;
    pyrrha::SlideGoal hold{0, .7, 0., {3., 4., 5.}, {0., 1., 0.}, true};
    check(hold.correction({7., 4., -8.}) == Point{});
    check(hold.correction({7., 6., -8.}) == Point{});
    check(hold.correction({7., 2., -8.}) == Point{0., 2., 0.});
    hold.normal = {-.6, .8, 0.};
    check(hold.correction({-7., 2., 9.}) == Point{});
    const auto normal = hold.correction({9., -4., 9.});
    check(std::abs(normal[0]+6.)<1.e-12 && std::abs(normal[1]-8.)<1.e-12 && !normal[2]);
    pyrrha::Goal g;
    g.add(1, 0, {0, 0, 0});
    check(g.influence == 0);
    g.add(0.8, 0.5, {1, -2, 0});
    check(g.influence == 0.4 && g.position[1] == -2);
    g.add(0.6, 1, {3, -2, 5});
    check(g.influence == 1 && std::abs(g.position[0] - 2.2) < 1e-12 && g.position[2] == 3);
    g.add(0.5, 1, {4, 1, 0});
    check(g.influence == 1.5 && std::abs(g.position[0] - 2.8) < 1e-12);
    check(g.position[1] == -1 && g.position[2] == 2);
    // Same point energy as two identical pulls, including in a competing blend.
    pyrrha::Goal scaled, repeated;
    scaled.add(1, 1, {3, 1, 0});
    repeated = scaled;
    scaled.add(.5, .5, {0, 1, 6}, 2);
    for(int i = 0; i < 2; ++i) repeated.add(.5, .5, {0, 1, 6});
    check(scaled.influence == repeated.influence && scaled.influence == 1.5);
    for(int i = 0; i < 3; ++i)
        check(std::abs(scaled.position[i] - repeated.position[i]) < 1.e-12);
    check(scaled.position == Point{2, 1, 2});
    const double nan = std::numeric_limits<double>::quiet_NaN();
    invalid([&] { g.add(1, 1, {}, nan); });
    invalid([&] { g.add(1, 1, {}, .99); });
    invalid([&] { g.add(1, 1, {}, 4.01); });
    invalid([&] { g.add(nan, 1, {}); });
    invalid([&] { g.add(1, 1.001, {}); });
    invalid([&] { g.add(-1, 0, {}); });
    invalid([&] { g.add(0, 1, {0, nan, 0}); });
    std::cout << "Drive weights and quadratic superposition accepted\n";
}

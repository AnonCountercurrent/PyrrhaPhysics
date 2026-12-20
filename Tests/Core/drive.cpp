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
    const double nan = std::numeric_limits<double>::quiet_NaN();
    invalid([&] { g.add(nan, 1, {}); });
    invalid([&] { g.add(1, 1.001, {}); });
    invalid([&] { g.add(-1, 0, {}); });
    invalid([&] { g.add(0, 1, {0, nan, 0}); });
    std::cout << "Drive weights and quadratic superposition accepted\n";
}

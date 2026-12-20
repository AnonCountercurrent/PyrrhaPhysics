#include <pyrrha/brush.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;

void expect(bool ok)
{
    if(!ok) throw std::runtime_error("Weight brush regression");
}

template<class F> void reject(F op)
{
    try { op(); }
    catch(const std::exception&) { return; }
    throw std::runtime_error("Expected invalid brush data to be rejected");
}

void twoLayers()
{
    Positions layers{0,0,0, 1,0,0, 0,1,0, 1,1,0, 0,0,0.001f, 1,0,0.001f, 0,1,0.001f};
    BrushSurface mesh(layers, {0,1,2, 1,3,2, 4,5,6});
    auto origin = mesh.point(0,0,0);
    Brush settings;
    settings.hardness = 0;
    settings.radius = 2;
    std::vector<double> initial(7);
    Stroke replace(mesh, settings, initial);
    replace.dab(0, origin);
    expect(replace.values() == std::vector<double>({1,0.5,0.5,0,0,0,0}));
    expect(replace.changes().size() == 3);
    replace.dab(0, origin);
    expect(replace.changes().size() == 3 && replace.values()[1] == 0.5);
    replace.dab(0, mesh.point(0, 1, 0));
    expect(replace.values()[1] == 1 && replace.values()[3] == 0.5);
    expect(replace.values()[4] == 0 && replace.values()[5] == 0);
    Stroke subset(mesh, settings, initial, {1, 4});
    subset.dab(0, origin);
    expect(subset.changes() == Indices{1} && subset.values()[1] == 0.5);
    settings.mode = BrushMode::Add;
    settings.opacity = 0.75;
    settings.value = -0.6;
    settings.hardness = 1;
    Stroke subtract(mesh, settings, replace.values());
    subtract.dab(0, origin);
    expect(std::abs(subtract.values()[0] - 0.55) < 1e-10);
    settings.value = 1;
    Stroke increase(mesh, settings, replace.values());
    increase.dab(0, origin);
    expect(increase.values()[1] == 1 && increase.values()[3] == 1);
    settings.opacity = 1;
    settings.mode = BrushMode::Smooth;
    initial[1] = 1;
    Stroke smooth(mesh, settings, initial);
    smooth.dab(0, origin);
    expect(smooth.values()[0] == 0.5 && smooth.values()[1] == 0 && smooth.values()[3] == 0.5);
    expect(std::abs(smooth.values()[2] - 1.0/3) < 1e-9);
    settings.radius = 0.01;
    Stroke empty(mesh, settings, initial);
    empty.dab(0, mesh.point(0, 0.3, 0.3));
    expect(empty.changes().empty());
    reject([&] { Stroke bad(mesh, settings, initial, {81}); });
    reject([&] { mesh.point(0, 1, 1); });
    reject([&] { mesh.point(4, 0, 0); });
    reject([&] { smooth.dab(42, origin); });
    reject([&] { mesh.update({1,2,3}); });
    reject([&] { BrushSurface bad(layers, {2, 3, 7}); });
    settings.radius = -1;
    reject([&] { Stroke bad(mesh, settings, initial); });
}

void benchmark()
{
    using Clock = std::chrono::steady_clock;
    constexpr int nx = 400, nz = 250;
    Positions points;
    Indices ids;
    for(int z = 0; z < nz; ++z)
        for(int x = 0; x < nx; ++x)
        {
            points.insert(points.end(), {x*0.002f, 0, z*0.002f});
            if(!x || !z) continue;
            auto i = static_cast<std::uint32_t>(z*nx+x);
            ids.insert(ids.end(), {i-nx-1, i-1, i-nx, i, i-nx, i-1});
        }
    auto begin = Clock::now();
    BrushSurface mesh(std::move(points), std::move(ids));
    auto ready = Clock::now();
    Brush settings;
    settings.radius = 0.02;
    Stroke stroke(mesh, settings, std::vector<double>(nx*nz));
    auto start = Clock::now();
    std::vector<double> times;
    for(unsigned i = 0; i < 1000; ++i)
    {
        const auto face = 2 * ((100 + i/330) * (nx-1) + 20 + i%330);
        auto hit = mesh.point(face, 0.25, 0.25);
        auto before = Clock::now();
        stroke.dab(face, hit);
        times.push_back(std::chrono::duration<double, std::micro>(Clock::now()-before).count());
    }
    auto ms = [](auto d) { return std::chrono::duration<double, std::milli>(d).count(); };
    std::sort(times.begin(), times.end());
    expect(stroke.changes().size() > 3000 && stroke.changes().size() < 15000);
    std::cout << "vertices=" << mesh.size() << " topology_ms=" << ms(ready-begin)
              << " begin_ms=" << ms(start-ready) << " median_dab_us=" << times[500]
              << " p95_dab_us=" << times[949] << " affected=" << stroke.changes().size() << '\n';
}
}

int main()
{
    twoLayers();
    benchmark();
}

#include <pyrrha/reach.h>
#include <numeric>
#include <stdexcept>

using namespace pyrrha;

static void require(bool ok)
{
    if (!ok) throw std::runtime_error("Invalid rest path or grip patch");
}

int main()
{
    Positions x;
    Indices triangles;
    for (unsigned i = 0; i < 41; ++i)
    {
        for (int j = 0; j < 3; ++j)
        {
            x.insert(x.end(), {.004f*i-.08f, .004f*j, 0});
            if (i && j)
            {
                const auto a = 3*i+j-4;
                triangles.insert(triangles.end(), {a,a+3,a+4,a,a+4,a+1});
            }
        }
    }
    // A second disconnected island almost coincides with the centre.
    x.insert(x.end(), {0,.004f,.0001f, .001f,.004f,.0001f, 0,.005f,.0001f});
    triangles.insert(triangles.end(), {123,124,125});
    const Indices pins{0,1,2,120,121,122};
    SurfaceView view{x, triangles};
    const auto area = driveAreas(view, {});
    require(std::abs(std::accumulate(area.begin(),area.end(),0.)-(.16*.008+.5e-6))<1.e-9);
    const auto active = driveAreas(view,pins);
    require(std::abs(active[61]-16.e-6) < 1.e-10);
    for(auto pin : pins) require(area[pin] > 0 && active[pin] == 0);
    // Linear midpoint interpolation preserves integrated painted area.
    const auto coarse = driveAreas({{0,0,0, 2,0,0, 0,1,0},{0,1,2}}, {});
    const auto fine = driveAreas({{0,0,0, 2,0,0, 0,1,0, 1,0,0},{0,3,2, 3,1,2}}, {});
    require(std::abs(coarse[0]+.25*coarse[1]-(fine[0]+.25*fine[1]+.625*fine[3])) < 1.e-14);
    auto test = restPaths(view, pins, 61);
    require(std::abs(test.length-.16) < 1.e-7);
    require(test.paths[0].front() == 61 && test.paths[1].front() == 61);
    require(test.paths[0].back()+test.paths[1].back() == 122);
    require(std::abs(test.required(x, {0,.004,.02}) - 2*std::hypot(.08,.02)) < 1.e-7);
    auto one = gripWeights(test, pins, .1, true);
    require(std::abs(std::accumulate(one.begin(), one.end(), 0.)-1) < 1.e-9);
    auto patch = gripWeights(test, pins, .012, false);
    require(patch[61] == 1. && patch[58] > patch[55] && patch[55] > 0);
    require(patch[123] == 0 && one[123] == 0 && one[121] == 0);
    require(restPaths(view, {0,1,2}, 61).length == 0);
    require(restPaths(view, {}, 61).length == 0);
    bool refused = false;
    try { restPaths(view, pins, 121); }
    catch (const std::invalid_argument&) { refused = true; }
    require(refused);
}

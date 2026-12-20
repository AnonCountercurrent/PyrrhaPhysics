#include <pyrrha/clearance.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>

namespace
{
using namespace pyrrha;
const Indices face{0,1,2};

void close(double actual, double expected)
{
    if(!std::isfinite(actual) || std::abs(actual - expected) > 1e-8)
        throw std::runtime_error(std::to_string(actual) + " != " + std::to_string(expected));
}

void check(const Positions& a, const Positions& b, double expected)
{
    close(surfaceDistance({a, face}, {b, face}).distance, expected);
    close(IndexedSurface({a,face}).distanceTo(IndexedSurface({b,face})).distance, expected);
    close(surfaceDistance({b, face}, {a, face}).distance, expected);
    close(surfaceDistance({b, {0,2,1}}, {a, {2,0,1}}).distance, expected);
}

template<class Fn>
void reject(Fn fn)
{
    try { fn(); } catch(const std::invalid_argument&) { return; }
    throw std::runtime_error("Expected invalid geometry");
}

void analytic()
{
    const Positions a{0,0,0, 4,0,0, 0,4,0};
    check(a, {1,1,2, 2,1,3, 1,2,3}, 2); // projected interior
    check(a, {1,1,-2, 1,1,2, 5,5,0}, 0); // edge pierces a face
    check(a, {1,1,0, 3,1,0, 1,3,0}, 0); // coplanar overlap
    check(a, {4,0,0, 8,0,0, 8,4,0}, 0); // shared point
    check(a, {5,0,0, 8,0,0, 8,4,0}, 1);
    check(a, {3,3,0, 4,3,0, 4,4,0}, std::sqrt(2.0)); // vertex-edge
    check({-2,0,0, 2,0,0, 0,-2,0},
          {0,-2,1, 0,2,1, 0,0,3}, 1); // interior edge-edge
    check({-3,-1,0, 3,-1,0, 0,3,0}, {-3,1,0, 3,1,0, 0,-3,0}, 0);
    auto pin = pinDistance({1,1,2, 2,1,-1}, {0,1}, {a, face});
    close(pin.distance, 1);
    if(pin.vertex != 1 || pin.face != 0) throw std::runtime_error("Wrong closest pin");
    reject([&] { pinDistance(a, {3}, {a, face}); });
    const Positions before{0,0,-2, 4,0,-2, 0,4,-2}, after{0,0,1, 4,0,1, 0,4,1};
    auto hit = sweptPinConflict({1,1,0}, {0}, before, {after,face}, 0.001);
    if(!hit || hit->vertex || hit->face) throw std::runtime_error("Missed substep crossing");
    if(sweptPinConflict({3,3,0}, {0}, before, {after,face}, 0.001))
        throw std::runtime_error("False positive outside a triangle");
    if(!sweptPinConflict({4.0005f,0,0}, {0}, before, {after,face}, 0.001))
        throw std::runtime_error("Missed grazing contact");
    if(sweptPinConflict({4.0015f,0,0}, {0}, before, {after,face}, 0.001))
        throw std::runtime_error("False positive on separated motion");
    auto measured = trackingError(a, {0,0,0, 4,3,4, 0,4,1});
    close(measured.distance, 5);
    if(measured.vertex != 1) throw std::runtime_error("Wrong tracking point");
    reject([&] { surfaceDistance({a, {0,2,3}}, {a, face}); });
    reject([&] { surfaceDistance({a, {0,1,2}}, {a, {}}); });
    reject([&] { surfaceDistance({a, face}, {Positions(9), face}); });
    reject([&] { trackingError(a, {}); });
    reject([&] { trackingError(a, Positions(9, std::numeric_limits<float>::infinity())); });
}

void repositioned()
{
    const Positions a{0,0,0, 4,0,0, 0,4,0};
    const Positions b{1,1,1, 2,1,2, 1,2,3};
    const Positions flipped{1,1,2, 1,2,4, 2,1,6};
    const Positions far{0,0,1000, 4,0,1000, 0,4,1000};
    IndexedSurface one({a,face}), two({b,face});
    close(one.distanceTo(two).distance, 1);
    two.refit(flipped);
    close(two.distanceTo(one).distance, 2);
    two.refit(far);
    close(one.distanceTo(two).distance, 1000);
    two.refit(a);
    close(two.distanceTo(one).distance, 0);
    reject([&] { IndexedSurface invalid({a,{0,3,1}}); });
    reject([&] { IndexedSurface invalid({a,{}}); });
    for(auto xyz : {Positions(9,0), Positions(6,0),
                    Positions(9,std::numeric_limits<float>::quiet_NaN())})
    {
        reject([&] { two.refit(xyz); });
        bool refused = false;
        try { one.distanceTo(two); } catch(const std::logic_error&) { refused = true; }
        if(!refused) throw std::runtime_error("Partial refit remained queryable");
        two.refit(b);
        close(two.distanceTo(one).distance, 1);
    }
    Indices repeated{0,1,2,1,2,0};
    IndexedSurface both({a,repeated});
    repeated.clear();
    both.refit(far);
    close(both.distanceTo(one).distance,1000);
    both.refit(a);
    close(both.distanceTo(two).distance,1);
}

void compareWithExhaustiveSearch()
{
    std::optional<IndexedSurface> first, second;
    std::mt19937 rng(12345);
    std::uniform_real_distribution<float> range(-2, 2);
    for(int run = 0; run < 64; ++run)
    {
        Positions a, b;
        Indices triangles;
        for(unsigned i = 0; i < 3*17; ++i)
        {
            triangles.push_back(i);
            a.insert(a.end(), {range(rng),range(rng),range(rng)});
            b.insert(b.end(), {range(rng),range(rng),range(rng) + (run%2 ? 4.5f : 0.0f)});
        }
        Clearance fast = surfaceDistance({a, triangles}, {b, triangles});
        double slow = std::numeric_limits<double>::infinity();
        for(unsigned i = 0; i < triangles.size(); i += 3)
            for(unsigned j = 0; j < triangles.size(); j += 3)
                slow = std::min(slow, surfaceDistance({a,{i,i+1,i+2}}, {b,{j,j+1,j+2}}).distance);
        if(!first)
        {
            first.emplace(SurfaceView{a,triangles});
            second.emplace(SurfaceView{b,triangles});
        }
        else
        {
            first->refit(a);
            second->refit(b);
        }
        for(auto measured : {fast, first->distanceTo(*second),
            IndexedSurface({a,triangles}).distanceTo(IndexedSurface({b,triangles}))})
        {
            close(measured.distance, slow);
            const auto i = static_cast<std::uint32_t>(3 * measured.firstFace);
            const auto j = static_cast<std::uint32_t>(3 * measured.secondFace);
            close(surfaceDistance({a,{i,i+1,i+2}}, {b,{j,j+1,j+2}}).distance, slow);
        }
        close(second->distanceTo(*first).distance, slow);
    }
}
}

int main()
{
    try { analytic(); repositioned(); compareWithExhaustiveSearch(); }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
    return 0;
}

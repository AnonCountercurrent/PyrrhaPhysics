#include <pyrrha/clearance.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>
#include <string>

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
    if(sweptPinConflict({1,1,0}, {}, before, {after,face}, 0.001))
        throw std::runtime_error("A garment without pins cannot have a pin conflict");
    reject([&] { sweptPinConflict({1,1,0}, {}, before, {after,{0,0,2}}, 0.001); });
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

void selfContact()
{
    const Positions x{0,0,0, 2,0,0, 2,2,0, 0,2,0,
                      .5f,.5f,1, 1.5f,.5f,1, .5f,1.5f,1};
    const Indices indices{0,1,2, 0,2,3, 4,5,6};
    IndexedSurface surface({x,indices});
    auto outside = surface.selfClearance(.5,.25);
    if(outside.pairs || outside.conflicts || std::isfinite(outside.closest.distance))
        throw std::runtime_error("Shared corners counted as contacts");
    outside.requireClear();
    auto near = surface.selfClearance(.75,.25);
    near.requireClear();
    close(near.closest.distance,1);
    if(near.pairs != 2 || near.closest.firstFace != 0 || near.closest.secondFace != 2)
        throw std::runtime_error("Expected two distinct pairs on the search boundary");
    auto equal = surface.selfClearance(1,0);
    if(equal.conflicts != 2) throw std::runtime_error("Equality must be a conflict");
    reject([&] { equal.requireClear(); });
    auto y = x;
    y[14] = -1;
    surface.refit(y);
    auto crossed = surface.selfClearance(.001,.0005);
    close(crossed.closest.distance,0);
    reject([&] { crossed.requireClear(); });
    reject([&] { surface.selfClearance(-1,1); });
    reject([&] { surface.selfClearance(.1,-.01); });
    // Repeated ties across partitions must give the same ordered pair.
    Positions stack;
    Indices faces;
    for(unsigned i = 0; i < 411; ++i)
    {
        float z = float(i);
        stack.insert(stack.end(),{0,0,z, 2,0,z, 0,2,z});
        faces.insert(faces.end(),{3*i,3*i+1,3*i+2});
    }
    IndexedSurface layers({stack,faces});
    auto result = layers.selfClearance(1,.125);
    if(result.pairs != 410 || result.conflicts != 410 || result.closest.firstFace != 0
       || result.closest.secondFace != 1)
        throw std::runtime_error("Parallel self-contact mismatch");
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

void colliderStart()
{
    const Indices faces{0,1,2,3,4,5};
    Positions points{0,0,0, 1,0,0, 0,1,0, 0,0,.125f, 1,0,.125f, 0,1,.125f};
    IndexedSurface mesh({points,faces});
    Collider spec;
    spec.radius = .0625;
    auto tie = colliderSelfCheck(mesh,spec);
    if(!tie.borderline() || tie.blocked() || tie.band.conflicts != 1)
        throw std::runtime_error("Exact self-contact boundary should warn");
    spec.radius = .1;
    auto hit = colliderSelfCheck(mesh,spec);
    if(!hit.blocked() || hit.band.closest.firstFace != 0 || hit.band.closest.secondFace != 1)
        throw std::runtime_error("Missed proxy self-contact");
    bool refused = false;
    try { hit.requireClear("Body: "); } catch(const std::invalid_argument& e)
    {
        refused = std::string(e.what()).find("Body: collider self gap on faces 0 and 1") == 0;
    }
    if(!refused) throw std::runtime_error("Missing proxy failure location");
    spec.selfContact = false;
    if(colliderSelfCheck(mesh,spec).checked()) throw std::runtime_error("Disabled self contact");
    spec.selfContact = true;
    spec.radius = 0;
    if(colliderSelfCheck(mesh,spec).checked()) throw std::runtime_error("Zero radius");
    spec.radius = .01;
    auto free = colliderSelfCheck(mesh,spec);
    if(!free.checked() || free.blocked() || free.borderline() || free.band.pairs)
        throw std::runtime_error("False positive on separated faces");
}

void smallerCollider()
{
    // Reverse face numbering so the first near-first witness is not the lowest ID.
    // All coordinates are exact binary fractions. A serial query in the opposite
    // direction also has a unique first witness at the left end of this strip.
    auto strip = [](unsigned count, unsigned stride, float y, Positions& points, Indices& faces) {
        for(unsigned i = 0; i < count; ++i)
        {
            float x = float((count - i - 1) * stride);
            faces.insert(faces.end(), {3*i,3*i+1,3*i+2});
            points.insert(points.end(), {x,y,0, x+.25f,y,0, x,y,.5f});
        }
    };
    constexpr unsigned count = 4096;
    Positions a;
    Indices ta;
    strip(count,1,0,a,ta);
    IndexedSurface cloth({a,ta});
    for(unsigned size : {511U,512U,913U})
    {
        const unsigned stride = count / size;
        Positions b;
        Indices tb;
        strip(size,stride,.0625f,b,tb);
        IndexedSurface body({b,tb});
        auto checkPair = [&](unsigned id, double expected) {
            const auto nearest = cloth.distanceTo(body);
            const auto reverse = body.distanceTo(cloth);
            if(nearest.distance != expected || reverse.distance != expected ||
               nearest.firstFace != count-1-(size-1-id)*stride || nearest.secondFace != id ||
               reverse.firstFace != id || reverse.secondFace != nearest.firstFace)
                throw std::runtime_error("Wrong clearance or witness on an asymmetric pair");
        };
        checkPair(size-1,.0625);
        for(unsigned id : {0U,size/2,size-1})
        {
            auto moved = b;
            for(unsigned k : {1U,4U,7U}) moved[9*id+k] = .03125f;
            body.refit(moved);
            checkPair(id,.03125);
            body.refit(b);
            checkPair(size-1,.0625);
        }
    }
}

void roundedWitness()
{
    // Equal gaps on separate branches, below the old parallel threshold.
    // The later face can round just below its box bound. The first witness
    // has already pruned that branch in a serial query.
    constexpr unsigned count = 4095;
    constexpr unsigned first = 2730, later = 3185;
    constexpr float dz = 0.003f;
    Positions a,b;
    Indices triangles;
    for(unsigned i = 0; i < count; ++i)
    {
        const float x = float(i);
        const float h = i == later ? .339f : .25f;
        const float gap = i == first || i == later ? dz : float(.31 - .15*i/(count-1));
        const float z = i%2 ? gap : -gap;
        triangles.insert(triangles.end(), {3*i,3*i+1,3*i+2});
        a.insert(a.end(), {x,0,0, x+.5f,0,0, x,h,0});
        b.insert(b.end(), {x,0,z, x+.5f,0,z, x,h,z});
    }
    IndexedSurface cloth({a,triangles});
    IndexedSurface body({b,triangles});
    auto checkWitness = [&](unsigned id, double gap) {
        const auto contact = initialContact(cloth,body,.5*dz,.25*dz);
        if(contact.clear() != (id == first) || initialContact(cloth,body,.5*dz,.5*dz).clear())
            throw std::runtime_error("Wrong margin at a rounded box bound");
        const auto& nearest = contact.closest;
        if(nearest.firstFace != id || nearest.secondFace != id
           || !std::isfinite(nearest.distance) || std::abs(nearest.distance - gap) > 1e-15)
            throw std::runtime_error("Clearance changed at a rounded box bound");
    };
    checkWitness(first,dz);
    auto moved = b;
    for(unsigned k : {2U,5U,8U}) moved[9*later+k] *= .5f;
    body.refit(moved);
    checkWitness(later,.5*dz);
    body.refit(b);
    checkWitness(first,dz);
}

void partitioned()
{
    // The closest patch migrates across several independent search tasks.
    // Coplanar ties must still select a deterministic witness.
    Positions a,b;
    Indices t;
    constexpr unsigned count = 16387; // Uneven partitions in the parallel refit.
    for(unsigned i = 0; i < count; ++i)
    {
        float x = float(i%64), z = float(i/64);
        t.insert(t.end(),{3*i,3*i+1,3*i+2});
        a.insert(a.end(),{x,0,z, x+.45f,0,z, x,0,z+.65f});
    }
    b = a;
    for(unsigned i = 1; i < b.size(); i+=3) b[i] = .02f;
    IndexedSurface first({a,t}), second({b,t});
    auto tied = first.distanceTo(second);
    close(tied.distance,.02);
    for(unsigned id : {102U,count-1,3087U,0U})
    {
        auto moved = b;
        moved[9*id+1] = .002f;
        second.refit(moved);
        auto candidate = first.distanceTo(second);
        close(candidate.distance,surfaceDistance({a,t},{moved,t}).distance);
        if(candidate.firstFace!=id || candidate.secondFace!=id)
            throw std::runtime_error("Lost the moving minimum in a different partition");
        second.refit(b);
        auto again = first.distanceTo(second);
        if(tied.firstFace!=again.firstFace || tied.secondFace!=again.secondFace)
            throw std::runtime_error("Non-deterministic parallel clearance");
    }
    auto broken = b;
    for(auto id : {count-1, 2049U}) broken[9*id+3] = broken[9*id];
    try
    {
        second.refit(broken);
        throw std::runtime_error("Parallel refit accepted collapsed faces");
    }
    catch(const std::invalid_argument& error)
    {
        if(std::string(error.what()) != "Collapsed triangle 2049") throw;
    }
    bool refused = false;
    try { first.distanceTo(second); } catch(const std::logic_error&) { refused = true; }
    if(!refused) throw std::runtime_error("Partial parallel refit remained queryable");
    second.refit(b);
    close(first.distanceTo(second).distance,.02);
}
}

int main()
{
    try
    {
        analytic();
        colliderStart();
        selfContact();
        repositioned();
        compareWithExhaustiveSearch();
        partitioned();
        smallerCollider();
        roundedWitness();
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
    return 0;
}

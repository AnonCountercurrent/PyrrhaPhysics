#include <pyrrha/contact_gap.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <random>
#include <stdexcept>

namespace
{
using namespace pyrrha;
using V = Point3d;

void expect(bool ok, int line)
{
    if (!ok) throw std::runtime_error("Unexpected gap result on line " + std::to_string(line));
}
#define CHECK(test) expect((test), __LINE__)

void near(double value, double expected)
{
    CHECK(std::isfinite(value) && std::abs(value - expected) < 1.e-5);
}

template <class Fn> void refuse(Fn test)
{
    try
    {
        test();
    }
    catch (const std::invalid_argument&)
    {
        return;
    }
    throw std::runtime_error("Accepted invalid geometry");
}

constexpr GapLimits limits{.001, .001, .001, true};
constexpr ContactPair ray{{0, 0, 0}, {0, 0, .004}};
const Indices tri{0, 1, 2};

Positions face(float z)
{
    return {-.01f, -.01f, z, .01f, -.01f, z, 0, .01f, z};
}

struct Sheet
{
    Positions points;
    Indices faces;
    void layer(float z, bool flip = false)
    {
        auto v = face(z);
        auto n = static_cast<std::uint32_t>(points.size() / 3);
        points.insert(points.end(), v.begin(), v.end());
        faces.insert(faces.end(), {n, n + 1, n + 2});
        if (flip) std::swap(faces[faces.size() - 1], faces[faces.size() - 2]);
    }
    GapLine scan(ContactPair line = ray, GapLimits rules = limits) const
    {
        return measureGap({points, faces}, line, rules);
    }
};

void span()
{
    Sheet s;
    s.layer(.006f);
    CHECK(s.scan().state == GapState::Empty);
    s.layer(.003f);
    auto a = s.scan();
    CHECK(a.state == GapState::Measured && a.hits.size() == 1 && a.hits[0].sign == 1 &&
          a.hits[0].face == 1);
    near(a.requiredMm, 1.998);
    near(a.hits[0].distanceMm, 3.);
    near(a.hits[0].barycentric[0], .25);
    s.layer(.001f);
    s.layer(.002f, true);
    a = s.scan();
    CHECK(a.hits.size() == 3 && a.selected.size() == 3 && a.hits[1].sign == -1);
    near(a.slackMm, .004);
    // Faces in the order 2, 3, 1. The two thin sheets need their own radii
    // at the left endpoint and at both of the internal contacts.
    constexpr GapLimits mixed{.001, .001, .001, true, 2, .0006};
    near(s.scan(ray, mixed).requiredMm, 3.196);
    near(s.scan({ray.second, ray.first}, mixed).requiredMm, 3.196);
    refuse([&] { s.scan(ray, {.001, .001, .001, true, 2, 0}); });
    refuse([&] { s.scan(ray, {.001, .001, .001, true, 4, .0006}); });
    near(s.scan({ray.first, {0, 0, .0035}}).slackMm, -.496);
    auto reversed = s.scan({ray.second, ray.first});
    CHECK(reversed.hits[0].face == a.hits[2].face && reversed.hits[0].sign == -1);
    near(a.slackMm, reversed.slackMm);
    auto off = s.scan(ray, {.0015, .002, .001, false});
    CHECK(off.hits.size() == 3 && off.selected.size() == 1);
    near(off.requiredMm, 3.498);
    near(s.scan(ray, {.0000004, .0000003, .0000001, true}).requiredMm, 0);
    CHECK(s.scan({ray.first, ray.first}).state == GapState::Coincident);
    s.layer(.004f);
    CHECK(s.scan().state == GapState::Endpoint);
    Sheet many;
    for (int i = 1; i <= 13; ++i)
        many.layer(i * .0002f);
    auto tooMany = many.scan();
    CHECK(tooMany.state == GapState::Crowded && tooMany.hits.empty() && tooMany.selected.empty());
}

void topology()
{
    constexpr float z = .002f;
    Sheet s{{-1, -1, z, 1, -1, z, 1, 1, z, -1, 1, z}, {0, 1, 2, 0, 2, 3}};
    CHECK(s.scan().hits.size() == 1);
    s.faces = {0, 1, 2, 0, 3, 2};
    CHECK(s.scan().state == GapState::Ambiguous);
    s.faces = tri;
    CHECK(s.scan().state == GapState::Ambiguous);
    s.points.insert(s.points.end(), {0, 0, z});
    s.faces = {4, 0, 1, 4, 1, 2, 4, 2, 3, 4, 3, 0};
    CHECK(s.scan().hits.size() == 1);
    s.faces.resize(9);
    CHECK(s.scan().state == GapState::Ambiguous);
    Sheet tangent{{-1, 0, z, 1, 0, z, 0, 1, z, 0, 1, .003f}, {0, 1, 2, 1, 0, 3}};
    CHECK(tangent.scan().state == GapState::Ambiguous);
    Sheet coplanar{{-1, 0, z, 1, 0, z, 0, 0, .003f}, tri};
    CHECK(coplanar.scan().state == GapState::Grazing);
    CHECK(coplanar.scan({{0, .001, 0}, {0, .001, .005}}).state == GapState::Empty);
    CHECK(coplanar.scan({{0, 0, 0}, {0, 0, .001}}).state == GapState::Empty);
    Sheet duplicate;
    duplicate.layer(z);
    duplicate.layer(z);
    CHECK(duplicate.scan().state == GapState::Ambiguous);
    // Central crossing shares one vertex with each of the other two faces.
    Sheet adjacent{{-1, -1, z, 1, -1, z, 0, 1, z, 1, -1, .001f, 0, 1, .001f, -1, -1, .003f, 0, 1, .003f},
                   {0, 1, 2, 0, 3, 4, 5, 1, 6}};
    auto middle = adjacent.scan();
    CHECK(middle.hits.size() == 3 && middle.selected == std::vector<std::size_t>({0, 2}));
    near(middle.requiredMm, 2.997);
    // Now make the central face first along the line. A greedy choice would fail.
    adjacent.points[11] = adjacent.points[14] = .0025f;
    auto first = adjacent.scan();
    CHECK(first.hits.size() == 3 && first.selected == std::vector<std::size_t>({1, 2}));
    near(first.requiredMm, 2.997);
}

void recorded()
{
    ContactFailure record;
    record.thickness = .001;
    record.selfContact = true;
    auto a = face(0), b = face(.003f), c = face(.0025f);
    record.bodies = {{a, a}, {b, c}};
    record.colliderTriangles = {tri, tri};
    record.measurements.resize(2);
    for (auto& d : record.measurements)
        d.required = .001;
    record.fabric = {-.2f, -.1f, .001f, .2f, -.1f, .001f, 0, .2f, .001f};
    record.triangles = tri;
    auto result = contactGap(record, 0, 1);
    near(result.target.spanMm, 3.);
    near(result.proxy.spanMm, 2.5);
    near(result.target.slackMm, 1.002);
    near(result.proxy.slackMm, .502);
    auto reverse = contactGap(record, 1, 0);
    CHECK(reverse.target.pair.first == result.target.pair.second);
    CHECK(reverse.proxy.pair.second == result.proxy.pair.first);
    near(reverse.proxy.hits.at(0).distanceMm, 1.5);
    refuse([&] { contactGap(record, 1, 1); });
    refuse([&] { contactGap(record, 0, 2); });
    int checks = 0;
    try
    {
        contactGap(record, 0, 1, [&] {
            if (++checks == 4) throw 123;
        });
        CHECK(false);
    }
    catch (int code)
    {
        CHECK(code == 123);
    }
    record.bodies[1].target = a;
    CHECK(contactGap(record, 0, 1).target.state == GapState::Coincident);
    record.triangles[1] = 10;
    refuse([&] { contactGap(record, 0, 1); });
    refuse([&] { measureGap({a, tri}, ray, {.001, .001, -1, false}); });
    refuse([&] {
        measureGap({a, tri}, {{0, 0, 0}, {0, 0, std::numeric_limits<double>::infinity()}}, limits);
    });
}

void randomized()
{
    // A random oblique segment that goes through a known barycentric point.
    std::mt19937 engine(135);
    std::uniform_real_distribution<float> pick(-1.f, 1.f);
    for (int trial = 0; trial < 2000; ++trial)
    {
        Positions xyz = {-1, -1, pick(engine), 1, -1, pick(engine), 0, 1, pick(engine)};
        V p{}, d{pick(engine) * .1, pick(engine) * .1, 1.};
        double b = .2 + .15 * pick(engine), c = .3 + .18 * pick(engine), a = 1 - b - c;
        ContactPair line;
        for (int i = 0; i < 3; ++i)
        {
            p[i] = a * xyz[i] + b * xyz[i + 3] + c * xyz[i + 6];
            line.first[i] = p[i] - .002 * d[i];
            line.second[i] = p[i] + .005 * d[i];
        }
        auto result = measureGap({xyz, tri}, line, limits);
        CHECK(result.state == GapState::Measured && result.hits.size() == 1);
        auto hit = result.hits[0];
        near(hit.distanceMm / result.spanMm, 2. / 7.);
        near(hit.barycentric[0], a);
        near(hit.barycentric[1], b);
        near(hit.barycentric[2], c);
    }
}
}

int main()
try
{
    span();
    topology();
    recorded();
    randomized();
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

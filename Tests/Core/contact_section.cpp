#include <pyrrha/contact_section.h>
#include <algorithm>
#include <cmath>
#include <iostream>
#include <random>
#include <stdexcept>

namespace
{
using namespace pyrrha;
using V = Point3d;

void expect(bool ok)
{
    if (!ok) throw std::runtime_error("Unexpected contact section");
}
template <class F> void refuse(F check)
{
    try
    {
        check();
    }
    catch (const std::invalid_argument&)
    {
        return;
    }
    throw std::runtime_error("Invalid section request accepted");
}

const Indices indices{0, 1, 2};
V vertex(const Positions& a, int i)
{
    return {a[i * 3], a[i * 3 + 1], a[i * 3 + 2]};
}
V sub(V a, const V& b)
{
    for (int i = 0; i < 3; ++i)
        a[i] -= b[i];
    return a;
}
double inner(const V& a, const V& b)
{
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

void certify(const Positions& triangle, const V& p, const V& q)
{
    V a = vertex(triangle, 0);
    auto u = sub(vertex(triangle, 1), a), v = sub(vertex(triangle, 2), a), w = sub(p, a);
    // Recover barycentric coordinates from the Gram matrix.
    double uu = inner(u, u), uv = inner(u, v), vv = inner(v, v);
    double den = uu * vv - uv * uv;
    double b = (inner(w, u) * vv - inner(w, v) * uv) / den;
    double c = (inner(w, v) * uu - inner(w, u) * uv) / den;
    expect(b >= -1.e-8 && c >= -1.e-8 && b + c <= 1 + 1.e-8);
    for (int i = 0; i < 3; ++i)
    {
        expect(std::abs(w[i] - u[i] * b - v[i] * c) < 1.e-8);
        // The nearest vector must support both convex triangles.
        expect(inner(sub(p, q), sub(vertex(triangle, i), p)) >= -1.e-9);
    }
}

double sample(const Positions& a, const Positions& b)
{
    auto pair = closestPoints({a, indices}, 0, {b, indices}, 0);
    certify(a, pair.first, pair.second);
    certify(b, pair.second, pair.first);
    auto delta = sub(pair.second, pair.first);
    return std::sqrt(inner(delta, delta));
}

void witnesses()
{
    Positions tri{-1, 0, 0, 1, 0, 0, 0, -1, 0};
    expect(sample(tri, {0, -.5f, 1, 0, -.4f, 2, 1, 0, 2}) == 1); // vertex-face
    expect(sample(tri, {0, 1, -1, 0, 1, 1, 0, 2, 0}) == 1);      // edge-edge
    expect(sample(tri, {0, -.5f, -1, 0, -.5f, 1, 0, 1, 0}) == 0);
    expect(sample(tri, {-.2f, .1f, 0, .2f, .1f, 0, 0, -2, 0}) < 1.e-12);
    expect(sample(tri, tri) == 0);
    expect(sample(tri, {-1, 0, 2, 1, 0, 2, 0, -1, 2}) == 2);
    refuse([&] { sample(tri, Positions(9, 0)); });
    refuse([&] { closestPoints({tri, indices}, std::size_t(-1), {tri, indices}, 0); });
    std::mt19937 random(0x19325);
    std::uniform_real_distribution<float> coordinate(-1.f, 1.f);
    for (int i = 0; i < 10000; ++i)
    {
        Positions a(9), b(9);
        for (auto& x : a)
            x = coordinate(random);
        for (auto& x : b)
            x = coordinate(random);
        expect(std::abs(sample(a, b) - sample(b, a)) < 1.e-10);
    }
}

ContactFailure example()
{
    ContactFailure r{};
    r.bodies.push_back({{0, -.001f, 0, .002f, 0, 0, 0, 0, .001f}, {0, .001f, 0, .002f, 0, 0, 0, 0, .001f}});
    r.colliderTriangles.push_back(indices);
    r.measurements.push_back({{.002, 0}, {}, {}, 0});
    r.fabric = {
        -.02f, 0,      -.01f, -.02f, 0,      .01f, .02f,  0,     0,    // clipped through a vertex
        0,     .003f,  0,     0,     0,      .01f, .01f,  0,     .01f, // one point
        0,     0,      0,     0,     -.003f, 0,    .01f,  0,     .01f, // edge
        0,     0,      0,     .004f, 0,      0,    0,     .004f, 0,    // coplanar
        1,     1,      0,     2,     1,      0,    2,     2,     0,    // outside
        .003f, -.004f, .01f,  .003f, .004f,  .01f, .003f, 0,     -.01f // interior cut
    };
    for (std::size_t i = 0; i < r.fabric.size() / 3; ++i)
        r.triangles.push_back(static_cast<std::uint32_t>(i));
    return r;
}

void cuts()
{
    auto r = example();
    auto section = [&](int angle = 0, double radius = 5) {
        return contactSection(r, 0, ContactFocus::Tracking, angle, radius);
    };
    auto s = section();
    expect(s.surfaces.size() == 3 && s.surfaces[0].size() == 7);
    const auto& lines = s.surfaces.front();
    using Kind = SectionLine::Kind;
    expect(lines[0].kind == Kind::Cut && std::abs(lines[0].first[0] - lines[0].second[0]) == 10);
    expect(lines[1].kind == Kind::Tangent && lines[1].first == lines[1].second);
    expect(lines[2].kind == Kind::Edge && lines[2].first != lines[2].second);
    for (int i = 3; i < 6; ++i)
        expect(lines[i].kind == Kind::Coplanar && lines[i].face == 3);
    expect(lines.back().face == 5 && lines.back().kind == Kind::Cut);
    expect(section(90).surfaces[0].size() != lines.size());
    expect(section(45, .01).radiusMm > 1);
    for (int degrees = 0; degrees < 180; ++degrees)
    {
        auto rolled = section(degrees);
        expect(std::abs(inner(rolled.vertical, rolled.normal)) < 1.e-12);
        expect(std::abs(inner(rolled.horizontal, rolled.horizontal) - 1) < 1.e-12);
    }
    refuse([&] { section(180); });
    refuse([&] { section(-1); });
    refuse([&] { section(0, 0); });
    refuse([&] { section(0, std::numeric_limits<double>::quiet_NaN()); });
    refuse([&] { contactSection(r, 1, ContactFocus::Tracking, 90, 2); });
    r.measurements[0].tracking.distance = 1;
    refuse([&] { section(); });
    r.measurements[0].tracking.distance = 0;
    r.bodies[0].observed = r.bodies[0].target;
    expect(section().distanceMm == 0 && section().vertical[1] == 1);
    r.triangles.clear();
    for (int i = 0; i < 33000; ++i)
        r.triangles.insert(r.triangles.end(), indices.begin(), indices.end());
    refuse([&] { section(); });
    int checks = 0;
    refuse([&] {
        contactSection(r, 0, ContactFocus::Tracking, 0, 1, [&] {
            if (++checks == 3) throw std::invalid_argument("stop");
        });
    });
    expect(checks == 3);
}
}

int main()
try
{
    witnesses();
    cuts();
    std::cout << "Contact witnesses and sections OK\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

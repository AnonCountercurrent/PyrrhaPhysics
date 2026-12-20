#include <pyrrha/contact_section.h>
#include "surface_tree.h"

namespace pyrrha
{
using namespace geometry;

namespace
{
void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

V unit(const V& direction)
{
    const double length = std::sqrt(squared(direction));
    require(length > 0 && std::isfinite(length), "Undefined section axis");
    return (1.0 / length) * direction;
}

struct Witness
{
    ContactPair pair{};
    double best = std::numeric_limits<double>::infinity();

    void offer(const V& a, const V& b)
    {
        const double d = squared(b - a);
        if (d < best)
        {
            best = d;
            pair = {a, b};
        }
    }

    void project(const Face& f, const V& p, bool reverse)
    {
        auto accept = [&](const V& q) {
            if (reverse)
                offer(q, p);
            else
                offer(p, q);
        };
        if (f.projectsInside(p))
        {
            accept(p - (f.side(p) / f.norm2) * f.normal);
            return;
        }
        for (int i = 0; i < 3; ++i)
        {
            auto a = f.p[i], d = f.p[(i + 1) % 3] - a;
            accept(a + std::clamp(dot(p - a, d) / squared(d), 0.0, 1.0) * d);
        }
    }
};

std::optional<V> pierce(const Face& f, const V& a, const V& b)
{
    double u = f.side(a), v = f.side(b);
    if ((u > 0 && v > 0) || (u < 0 && v < 0) || u == v) return {};
    const auto p = a + (u / (u - v)) * (b - a);
    if (f.projectsInside(p)) return p;
    return {};
}

ContactPair witness(const Face& a, const Face& b)
{
    Witness best;
    for (int i = 0; i < 3; ++i)
    {
        if (auto p = pierce(a, b.p[i], b.p[(i + 1) % 3])) return {*p, *p};
        if (auto p = pierce(b, a.p[i], a.p[(i + 1) % 3])) return {*p, *p};
        best.project(b, a.p[i], false);
        best.project(a, b.p[i], true);
    }
    // The remaining candidates are interior points of two non-parallel edges.
    for (int i = 0; i < 3; ++i)
    {
        auto u = a.p[(i + 1) % 3] - a.p[i];
        for (int j = 0; j < 3; ++j)
        {
            auto v = b.p[(j + 1) % 3] - b.p[j], w = b.p[j] - a.p[i], n = cross(u, v);
            const double scale = squared(n);
            if (scale == 0) continue;
            const double s = dot(cross(w, v), n) / scale, t = dot(cross(w, u), n) / scale;
            if (s > 0 && s < 1 && t > 0 && t < 1) best.offer(a.p[i] + s * u, b.p[j] + t * v);
        }
    }
    require(std::isfinite(best.best), "No representable contact witness");
    return best.pair;
}

void orient(ContactSection& section, const V& fallback, int angleDegrees, double radiusMm)
{
    const auto& pair = section.pair;
    section.center = .5 * (pair.first + pair.second);
    const auto delta = pair.second - pair.first;
    const double actual = 1000 * std::sqrt(squared(delta));
    require(std::isfinite(actual) && std::abs(actual - section.distanceMm) <= 1.e-7 + actual * 1.e-10,
            "Witness does not match verified clearance");
    section.radiusMm = std::max(radiusMm, .65 * actual);
    const V up = section.vertical = unit(actual > 1.e-9 ? delta : fallback);
    V axis = std::abs(up[0]) < .85 ? V{1, 0, 0} : V{0, 1, 0};
    const auto base = unit(axis - dot(axis, up) * up);
    double angle = std::acos(-1.) * angleDegrees / 180.;
    section.horizontal = unit(std::cos(angle) * base + std::sin(angle) * cross(up, base));
    section.normal = unit(cross(section.horizontal, up));
}

void select(ContactSection& section, const ContactFailure& record, std::size_t index, ContactFocus focus,
            int angleDegrees, double radiusMm)
{
    const auto& sample = record.measurements.at(index);
    const auto& body = record.bodies.at(index);
    V fallback{0, 1, 0};
    if (focus == ContactFocus::Tracking)
    {
        auto vertex = sample.tracking.vertex;
        section.pair = {point(body.target, vertex), point(body.observed, vertex)};
        section.distanceMm = 1000 * sample.tracking.distance;
    }
    else
    {
        require(focus == ContactFocus::Target || focus == ContactFocus::Proxy, "Invalid contact focus");
        const auto& pair = focus == ContactFocus::Target ? sample.target : sample.proxy;
        const auto& surface = focus == ContactFocus::Target ? body.target : body.observed;
        SurfaceView cloth{record.fabric, record.triangles};
        section.pair = closestPoints(cloth, pair.firstFace, {surface, record.colliderTriangles.at(index)},
                                     pair.secondFace);
        section.distanceMm = 1000 * pair.distance;
        fallback = Face(cloth, pair.firstFace).normal;
    }
    orient(section, fallback, angleDegrees, radiusMm);
}

// Parametric clipping to the requested square. Keep one point for a tangent.
bool clip(Point2d& a, Point2d& b, double radius)
{
    double lo = 0, hi = 1;
    for (int i = 0; i < 2; ++i)
    {
        const double d = b[i] - a[i];
        if (d == 0)
        {
            if (std::abs(a[i]) > radius) return false;
            continue;
        }
        double u = (-radius - a[i]) / d, v = (radius - a[i]) / d;
        if (u > v) std::swap(u, v);
        lo = std::max(lo, u);
        hi = std::min(hi, v);
        if (lo > hi) return false;
    }
    for (int i = 0; i < 2; ++i)
    {
        const double d = b[i] - a[i];
        b[i] = std::clamp(a[i] + hi * d, -radius, radius);
        a[i] = std::clamp(a[i] + lo * d, -radius, radius);
    }
    return true;
}

class Slicer
{
    using Kind = SectionLine::Kind;
    ContactSection& output;
    std::size_t count = 0;

    Point2d project(const V& v) const
    {
        auto d = v - output.center;
        return {1000 * dot(output.horizontal, d), 1000 * dot(output.vertical, d)};
    }

    void write(std::size_t face, Kind kind, const V& start, const V& end)
    {
        auto a = project(start), b = project(end);
        if (!clip(a, b, output.radiusMm)) return;
        require(++count <= 32768,
                "Contact section exceeds 32768 lines. Reduce the radius or change the angle.");
        output.surfaces.back().push_back({face, kind, a, b});
    }

    void slice(const Triangle& p, std::size_t face)
    {
        double d[3]{};
        int on[3]{}, n = 0;
        for (int i = 0; i < 3; ++i)
        {
            d[i] = dot(p[i] - output.center, output.normal);
            // The coordinates were captured as binary32. Allow only the much
            // smaller roundoff of the double-precision plane evaluation.
            const double magnitude = std::max({1., squared(output.center), squared(p[i])});
            double tol = 128 * std::numeric_limits<double>::epsilon() * std::sqrt(magnitude);
            if (std::abs(d[i]) <= tol)
            {
                d[i] = 0;
                on[n++] = i;
            }
        }
        if (n == 3)
        {
            for (int i = 0; i < 3; ++i)
                write(face, Kind::Coplanar, p[i], p[(i + 1) % 3]);
            return;
        }
        if (n == 2)
        {
            write(face, Kind::Edge, p[on[0]], p[on[1]]);
            return;
        }
        V cuts[2]{};
        if (n == 1) cuts[0] = p[on[0]];
        for (int i = 0; i < 3; ++i)
        {
            int j = (i + 1) % 3;
            if ((d[i] < 0 && d[j] > 0) || (d[i] > 0 && d[j] < 0))
            {
                require(n < 2, "Unexpected plane crossing");
                cuts[n++] = p[i] + (d[i] / (d[i] - d[j])) * (p[j] - p[i]);
            }
        }
        if (n == 1) write(face, Kind::Tangent, cuts[0], cuts[0]);
        if (n == 2) write(face, Kind::Cut, cuts[0], cuts[1]);
    }

  public:
    explicit Slicer(ContactSection& section) : output(section) {}

    void add(SurfaceView surface, const Checkpoint& cancel)
    {
        require(!surface.triangles.empty() && surface.triangles.size() % 3 == 0 &&
                    surface.positions.size() % 3 == 0,
                "Invalid section mesh");
        output.surfaces.emplace_back();
        for (std::size_t i = 0; i < surface.triangles.size() / 3; ++i)
        {
            if (cancel && i % 4096 == 0) cancel();
            Triangle p;
            for (std::size_t k = 0; k < 3; ++k)
                p[k] = point(surface.positions, surface.triangles[i * 3 + k]);
            slice(p, i);
        }
    }
};
}

ContactPair closestPoints(SurfaceView a, std::size_t i, SurfaceView b, std::size_t j)
{
    require(i < a.triangles.size() / 3 && j < b.triangles.size() / 3, "Missing contact face");
    return witness(Face(a, i), Face(b, j));
}

ContactSection contactSection(const ContactFailure& record, std::size_t body, ContactFocus focus,
                              int angleDegrees, double radiusMm, const Checkpoint& cancel)
{
    if (cancel) cancel();
    require(body < record.bodies.size() && record.bodies.size() == record.colliderTriangles.size() &&
                record.bodies.size() == record.measurements.size(),
            "Unknown contact body");
    require(angleDegrees >= 0 && angleDegrees < 180 && std::isfinite(radiusMm) && radiusMm >= .01 &&
                radiusMm <= 10000,
            "Section angle or radius out of range");
    ContactSection result{};
    select(result, record, body, focus, angleDegrees, radiusMm);
    Slicer slicer(result);
    slicer.add({record.fabric, record.triangles}, cancel);
    for (std::size_t i = 0; i < record.bodies.size(); ++i)
    {
        const auto& triangles = record.colliderTriangles[i];
        slicer.add({record.bodies[i].target, triangles}, cancel);
        slicer.add({record.bodies[i].observed, triangles}, cancel);
    }
    if (cancel) cancel();
    return result;
}
}

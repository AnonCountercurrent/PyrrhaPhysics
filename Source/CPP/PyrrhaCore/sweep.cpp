#include <pyrrha/sweep.h>
#include "surface_tree.h"

namespace pyrrha
{
namespace
{
using namespace geometry;

void require(bool test, const char* reason)
{
    if (!test) throw std::invalid_argument(reason);
}

Triangle interpolate(const Triangle& a, const Triangle& b, double t)
{
    Triangle p;
    for (int i = 0; i < 3; ++i)
        p[i] = a[i] + t * (b[i] - a[i]);
    return p;
}

struct Track
{
    Face first, last;
    Box swept;

    Track(const Triangle& a, const Triangle& b, double start, double end)
        : first(interpolate(a, b, start)), last(interpolate(a, b, end)), swept(first)
    {
        for (const auto& v : last.p)
            swept.include(v);
    }

    // The signed projection of the moving area onto its initial normal is
    // quadratic. A strictly positive minimum rules out a collapsed face.
    std::pair<double, double> area() const
    {
        V x = first.p[1] - first.p[0], y = first.p[2] - first.p[0];
        V dx = last.p[1] - last.p[0] - x, dy = last.p[2] - last.p[0] - y;
        const auto& n = first.normal;
        double a = dot(n, cross(dx, dy)) / first.norm2;
        double b = dot(n, cross(dx, y) + cross(x, dy)) / first.norm2;
        double t = a > 0 ? std::clamp(-b / (2 * a), 0., 1.) : (a + b < 0 ? 1. : 0.);
        return {1 + t * (b + t * a), t};
    }
};

struct Path
{
    const Indices& faces;
    std::vector<Track> tracks;
    double radius = 0;
    double area = 1, areaTime = 0;
    std::size_t areaFace = 0;

    explicit Path(const LinearSurface& mesh) : faces(mesh.triangles)
    {
        require(!mesh.from.empty() && mesh.from.size() == mesh.to.size() && mesh.from.size() % 3 == 0 &&
                    !faces.empty() && faces.size() % 3 == 0 && mesh.begin >= 0 && mesh.begin <= mesh.end &&
                    mesh.end <= 1,
                "Invalid swept surface or time range");
        tracks.reserve(faces.size() / 3);
        for (std::size_t i = 0; i < faces.size() / 3; ++i)
        {
            Triangle a, b;
            for (int j = 0; j < 3; ++j)
            {
                auto v = faces[3 * i + j];
                a[j] = point(mesh.from, v);
                b[j] = point(mesh.to, v);
                radius = std::max(radius, squared(b[j] - a[j]));
            }
            auto& track = tracks.emplace_back(a, b, mesh.begin, mesh.end);
            auto minimum = track.area();
            if (!(minimum.first > 1.e-10))
                throw std::invalid_argument("Collapse or excessive rotation in moving face " +
                                            std::to_string(i));
            if (minimum.first < area)
            {
                area = minimum.first;
                areaTime = minimum.second;
                areaFace = i;
            }
        }
        // The search tree uses original, unrounded keys. Bound the entire
        // motion of any point relative to its triangle at the first key.
        radius = std::sqrt(radius) * mesh.end;
    }

    bool share(std::size_t a, std::size_t b) const
    {
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                if (faces[3 * a + i] == faces[3 * b + j]) return true;
        return false;
    }
};

struct Pair
{
    const Track& a;
    const Track& b;
    std::size_t first, second;
    const SweepOptions& opts;
    SweepResult& result;
    double cap;

    double at(const Face& x, const Face& y, double time)
    {
        ++result.samples;
        const auto d = std::sqrt(distance2(x, y));
        require(std::isfinite(d), "Invalid moving triangle distance");
        if (d < result.observed.distance)
        {
            result.observed = {d, first, second};
            result.time = time;
        }
        return d;
    }

    double descend(double start, double end, double d0, double d1, double travel, int depth)
    {
        result.depth = std::max(result.depth, depth);
        // Relative velocity of any pair of barycentric points is a convex
        // combination of the nine pairwise vertex velocity differences.
        // The distance is Lipschitz with this same constant. Combine cones
        // from the two endpoints and allow a small roundoff margin.
        const double lower = std::max(0., .5 * (d0 + d1 - travel) - 1.e-11);
        const double best = std::min(result.observed.distance, cap);
        if (result.intersects() || depth >= opts.maxDepth || travel < 1.e-12 ||
            (lower >= best - opts.tolerance &&
             (lower >= opts.clearance || (best < opts.clearance && lower > 0))))
            return lower;
        const double mid = .5 * (start + end);
        Face x(interpolate(a.first.p, a.last.p, mid));
        Face y(interpolate(b.first.p, b.last.p, mid));
        const auto dm = at(x, y, mid);
        if (result.intersects()) return 0;
        const auto l = descend(start, mid, d0, dm, .5 * travel, depth + 1);
        const auto r = descend(mid, end, dm, d1, .5 * travel, depth + 1);
        return std::min(l, r);
    }

    double bound()
    {
        ++result.tested;
        const auto d0 = at(a.first, b.first, 0);
        const auto d1 = at(a.last, b.last, 1);
        if (result.intersects()) return 0;
        double speed2 = 0;
        for (int i = 0; i < 3; ++i)
            for (int j = 0; j < 3; ++j)
                speed2 =
                    std::max(speed2, squared((a.last.p[i] - a.first.p[i]) - (b.last.p[j] - b.first.p[j])));
        return descend(0, 1, d0, d1, std::sqrt(speed2), 0);
    }
};

SweepResult sweep(const LinearSurface& mesh, const LinearSurface* other, const SweepOptions& options,
                  const Checkpoint& check)
{
    require(options.clearance > 0 && options.clearance <= 1. && options.tolerance > 0 &&
                options.tolerance <= options.clearance && options.maxDepth >= 0 && options.maxDepth <= 22,
            "Invalid sweep precision or clearance");
    if (check) check();
    Path a(mesh);
    std::optional<Path> next;
    if (other) next.emplace(*other);
    const Path& b = other ? *next : a;
    const auto& keys = other ? *other : mesh;
    SurfaceTree tree({keys.from, keys.triangles});
    SweepResult result;
    result.minProjectedArea = a.area;
    result.areaFace = a.areaFace;
    result.areaTime = a.areaTime;
    const double cap = options.clearance * 1.25;
    result.lower = cap;
    const double range = cap + 1.e-11;
    double bound = (range + b.radius) * (range + b.radius);
    for (std::size_t i = 0; i < a.tracks.size() && !result.intersects(); ++i)
    {
        if (check && i % 64 == 0) check();
        const auto& track = a.tracks[i];
        tree.visitClosest(track.swept, bound, [&](std::size_t j, const Face&, double&) {
            if (result.intersects() || (!other && (j <= i || a.share(i, j)))) return;
            const auto& target = b.tracks[j];
            if (track.swept.separation2(target.swept) > range * range) return;
            Pair pair{track, target, i, j, options, result, cap};
            result.lower = std::min(result.lower, pair.bound());
        });
    }
    if (result.intersects()) result.lower = 0;
    if (check) check();
    return result;
}
}

SweepResult sweptDistance(const LinearSurface& a, const LinearSurface& b, const SweepOptions& options,
                          const Checkpoint& check)
{
    return sweep(a, &b, options, check);
}

SweepResult sweptSelfDistance(const LinearSurface& mesh, const SweepOptions& options,
                              const Checkpoint& check)
{
    return sweep(mesh, nullptr, options, check);
}
}

#include "seam_internal.h"

#include <algorithm>
#include <cmath>
#include <unordered_map>

namespace pyrrha
{
namespace
{
using Index = std::uint32_t;
using Point = std::array<double, 2>;

double cross(const Point& p, const Point& q)
{
    return p[0] * q[1] - p[1] * q[0];
}

Point operator-(Point p, const Point& q)
{
    return {p[0] - q[0], p[1] - q[1]};
}

struct Segment
{
    Point start, delta;
    Index high, corner;
    bool cut;
};

// Only visit pixels in a small strip around a boundary, including diagonals.
// The slope on the minor axis is at most one, even for rectangular textures.
template <class Visitor> void visitStrip(const Segment& side, int width, int height, Visitor&& visit)
{
    int i = std::abs(side.delta[0]) >= std::abs(side.delta[1]) ? 0 : 1, j = 1 - i;
    int dims[] = {width, height};
    const auto a = side.start[i], b = a + side.delta[i];
    const int lo = std::max(0, int(std::floor(std::min(a, b))) - 2);
    const int hi = std::min(dims[i] - 1, int(std::ceil(std::max(a, b))) + 2);
    if (side.delta[i] == 0.) return;
    int p[2];
    for (p[i] = lo; p[i] <= hi; ++p[i])
    {
        const auto t = std::clamp((p[i] - a) / side.delta[i], 0., 1.);
        int center = int(std::floor(side.start[j] + t * side.delta[j]));
        int last = std::min(dims[j] - 1, center + 3);
        for (p[j] = std::max(0, center - 3); p[j] <= last; ++p[j])
            visit(p[0], p[1]);
    }
}

struct Trace
{
    const MaterialRaster& grid;
    std::unordered_map<Index, SeamSample> table;

    void visit(const Segment& side, int x, int y)
    {
        const Index w = grid.width(), pixel = y * w + x, donor = grid.donor(pixel);
        if (donor == Texel::empty || grid.contested(pixel)) return;
        int u = donor % w, v = donor / w, dx = x - u, dy = y - v;
        const int ring = std::max(std::abs(dx), std::abs(dy));
        if (ring > 2 || (ring == 2 && dx && dy)) return;
        if (ring == 2)
        {
            const Index first = (v + dy / 2) * w + (u + dx / 2);
            if (grid.donor(first) != donor || grid.contested(first)) return;
        }

        const Point direction{double(dx), double(dy)};
        const Point offset = side.start - Point{double(u), double(v)};
        const auto den = cross(direction, side.delta);
        // A parallel path along a chart boundary is ambiguous.
        constexpr double epsilon = 1.e-9;
        if (std::abs(den) <= 1.e-10)
        {
            if (std::abs(cross(offset, direction)) > epsilon) return;
            const int k = dx != 0 ? 0 : 1;
            const double a = offset[k] / direction[k], b = a + side.delta[k] / direction[k];
            if (std::max(a, b) >= -epsilon && std::min(a, b) <= 1. + epsilon) table[pixel] = {pixel, {}, 0};
            return;
        }
        const auto t = cross(offset, side.delta) / den;
        const auto along = cross(offset, direction) / den;
        if (t < -epsilon || t > 1. + epsilon || along < -epsilon || along > 1. + epsilon) return;
        // Competing crossings, open borders, exact vertices and ambiguous
        // traces keep the closest original color, independently of traversal order.
        auto [where, fresh] = table.try_emplace(pixel, SeamSample{pixel, {}, 0});
        auto& out = where->second;
        if (!fresh)
        {
            out.edge = {};
            return;
        }
        const double fraction = t * ring;
        if (!side.cut || fraction <= 1.e-8 || fraction > 1. + epsilon || along <= 1.e-8 ||
            along >= 1. - 1.e-8)
            return;
        const auto& cell = grid.map().cells();
        const auto source = grid.pixels()[donor].triangle;
        if (grid.islands()[cell[source].receiver] != grid.islands()[cell[side.high].receiver]) return;
        double a[3]{};
        a[side.corner] = 1. - along;
        a[(side.corner + 1) % 3] = along;
        out.edge = {side.high, float(a[1]), float(a[2])};
        out.fraction = float(std::min(1., fraction));
    }

    std::vector<SeamSample> sorted() const
    {
        std::vector<SeamSample> output;
        output.reserve(table.size());
        for (const auto& entry : table)
        {
            const auto& s = entry.second;
            if (!s.edge.valid()) continue;
            const auto w = grid.width(), donor = grid.donor(s.pixel);
            const int dx = int(s.pixel % w) - int(donor % w), dy = int(s.pixel / w) - int(donor / w);
            if (std::abs(dx) == 2 || std::abs(dy) == 2)
            {
                auto first = table.find((s.pixel + donor) / 2);
                if (first == table.end() || first->second.edge.triangle != s.edge.triangle) continue;
                // The wider ring must be a copy, including on a floating-point tie.
                output.push_back({s.pixel, first->second.edge, first->second.fraction});
            }
            else
                output.push_back(s);
        }
        std::sort(output.begin(), output.end(),
                  [](const auto& a, const auto& b) { return a.pixel < b.pixel; });
        return output;
    }
};

std::array<int, 3> bary(GridPoint p, int n)
{
    return {n - p.u - p.v, p.u, p.v};
}
}

std::vector<SeamSample> traceSeams(const MaterialRaster& raster, UvLayout layout,
                                   const std::vector<BorderSide>& sides, const Checkpoint& check)
{
    // A complete material tiling was validated at construction. Its boundary
    // cells give both the segment endpoints and the source triangle directly.
    std::vector<unsigned char> marks(layout.triangles.size());
    for (auto& side : sides)
        marks[3 * side.face + side.opposite] = side.cut ? 2 : 1;
    Trace trace{raster, {}};
    const auto& cells = raster.map().cells();
    const int n = raster.map().denominator();
    const int width = raster.width(), height = raster.height();
    for (Index high = 0; high < cells.size(); ++high)
    {
        if (check && high % 1024 == 0) check();
        auto& cell = cells[high];
        const auto base = 3 * cell.receiver;
        if (!(marks[base] || marks[base + 1] || marks[base + 2])) continue;
        auto pixel = [&](const std::array<int, 3>& b) {
            double u = 0., v = 0.;
            for (int i = 0; i < 3; ++i)
            {
                auto j = 2 * layout.ids[base + i];
                u += double(b[i]) * layout.uv[j];
                v += double(b[i]) * layout.uv[j + 1];
            }
            return Point{u / n * width - .5, (1. - v / n) * height - .5};
        };
        for (Index a = 0; a < 3; ++a)
        {
            auto from = bary(cell.corners[a], n), to = bary(cell.corners[(a + 1) % 3], n);
            for (int k = 0; k < 3; ++k)
            {
                const auto kind = marks[base + k];
                if (!kind || from[k] || to[k]) continue;
                const auto start = pixel(from);
                Segment line{start, pixel(to) - start, high, a, kind == 2};
                visitStrip(line, width, height, [&](int x, int y) { trace.visit(line, x, y); });
            }
        }
    }
    if (check) check();
    auto result = trace.sorted();
    if (check) check();
    return result;
}
}

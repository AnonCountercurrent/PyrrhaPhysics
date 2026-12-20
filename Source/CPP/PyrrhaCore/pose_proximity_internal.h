#pragma once

#include "pose_guard_internal.h"

namespace pyrrha::fitting::guard
{

// Face and in-plane edge directions. A gap along any unit direction
// bounds the true minimum from below. Only discard proven distant pairs.
struct Slabs
{
    struct Interval
    {
        V n;
        double lo, hi;
        void build(const Face& f, const V& d)
        {
            const double length = std::sqrt(squared(d));
            n = length > 0 ? (1. / length) * d : V{};
            lo = hi = dot(n, f.p[0]);
            for (int i = 1; i < 3; ++i)
            {
                auto p = dot(n, f.p[i]);
                lo = std::min(lo, p);
                hi = std::max(hi, p);
            }
        }
        bool separates(const Face& f, double threshold) const
        {
            const double a = dot(n, f.p[0]);
            if (a - hi > threshold)
                return dot(n, f.p[1]) - hi > threshold && dot(n, f.p[2]) - hi > threshold;
            if (lo - a > threshold)
                return lo - dot(n, f.p[1]) > threshold && lo - dot(n, f.p[2]) > threshold;
            return false;
        }
    };
    std::array<Interval, 4> axes;
    Box box;
    explicit Slabs(const Face& f) : box(f)
    {
        axes[0].build(f, f.normal);
        for (int i = 0; i < 3; ++i)
            axes[i + 1].build(f, cross(f.normal, f.p[(i + 1) % 3] - f.p[i]));
    }
    bool separates(const Face& b, double threshold) const
    {
        for (auto& a : axes)
            if (a.separates(b, threshold)) return true;
        return false;
    }
    double roundoff() const
    {
        return 1.e-9 + 64 * std::numeric_limits<double>::epsilon() *
                           std::sqrt(std::max(squared(box.lo), squared(box.hi)) * 3.);
    }
};

// Local to one projection with a fixed mesh topology and rigid obstacles.
// Between refreshes each triangle point moves at most the largest vertex
// change from the anchor (convex interpolation). Pad body searches by one
// such bound and self searches by two. Keep only indices across steps.
struct Proximity
{
    struct Pair
    {
        unsigned i, j;
        int body;
    };
    double extra = 0.;
    bool reuse = false, ordered = false;
    std::vector<Pair> pairs;
    Positions anchor;
    std::vector<std::vector<Slabs>> fixed;
    std::size_t refresh = 0, visited = 0, skipped = 0, exact = 0, active = 0, peakPairs = 0;
    std::vector<Plane> operator()(const Topology& mesh, const Positions& packed,
                                  const std::vector<SurfaceTree>& bodies, double minimum,
                                  const pyrrha::Checkpoint& check)
    {
        if (check) check();
        if (mesh.faces.size() / 3 > 4000000 || bodies.size() > 65536)
            throw std::runtime_error("Projection exceeds proximity limits");
        if (fixed.empty())
        {
            std::size_t count = 0;
            for (auto& b : bodies)
            {
                if (b.faceCount() > 4000000 - count)
                    throw std::runtime_error("Too many obstacle faces for projection");
                count += b.faceCount();
                auto& all = fixed.emplace_back();
                all.reserve(b.faceCount());
                for (std::size_t j = 0; j < b.faceCount(); ++j)
                {
                    if (check && j % 16384 == 0) check();
                    all.emplace_back(b.face(j));
                }
            }
        }
        const auto count = mesh.faces.size() / 3;
        std::vector<Plane> planes;
        const SurfaceView view{packed, mesh.faces};
        bool rebuild = !reuse || anchor.empty() || pyrrha::trackingError(anchor, packed).distance > extra;
        std::vector<Face> now;
        std::unique_ptr<SurfaceTree> fresh;
        if (rebuild)
        {
            ++refresh;
            fresh = std::make_unique<SurfaceTree>(view);
            if (reuse)
            {
                anchor = packed;
                pairs.clear();
            }
        }
        else
        {
            now.reserve(count);
            for (std::size_t i = 0; i < count; ++i)
                now.emplace_back(view, i);
        }
        auto current = [&](std::size_t i) -> const Face& { return fresh ? fresh->face(i) : now[i]; };
        std::vector<Slabs> slabs;
        slabs.reserve(count);
        for (std::size_t i = 0; i < count; ++i)
            slabs.emplace_back(current(i));
        std::vector<Pair> hits;
        auto test = [&](std::size_t i, std::size_t j, int id, const Face& b) {
            if (check && ++counter % 16384 == 0) check();
            ++visited;
            const bool rigid = id >= 0;
            const double mult = rigid ? 1. : 2.;
            const double r = minimum + 3.e-5 + mult * trust + 1.e-6;
            const double reach = r + (rebuild && reuse ? mult * extra + 1.e-8 : 0.);
            const auto& a = current(i);
            const auto& u = slabs[i];
            const auto& v = rigid ? fixed[id][j] : slabs[j];
            if (!rebuild && u.box.separation2(v.box) > r * r) return;
            const double bound = reach + u.roundoff() + v.roundoff();
            if (u.separates(b, bound) || v.separates(a, bound))
            {
                ++skipped;
                return;
            }
            if (reuse && rebuild)
            {
                if (pairs.size() >= 4000000) throw std::runtime_error("Too many retained pairs");
                pairs.push_back({static_cast<unsigned>(i), static_cast<unsigned>(j), id});
                peakPairs = std::max(peakPairs, pairs.size());
                if (u.box.separation2(v.box) > r * r || u.separates(b, r + u.roundoff() + v.roundoff()) ||
                    v.separates(a, r + u.roundoff() + v.roundoff()))
                    return;
            }
            ++exact;
            if (distance2(a, b) >= r * r) return;
            ++active;
            if (ordered && !rebuild)
            {
                if (hits.size() >= 4000000) throw std::runtime_error("Too many projected pairs");
                hits.push_back({static_cast<unsigned>(i), static_cast<unsigned>(j), id});
            }
            else
                addSupport(planes, mesh, a, i, b, j, rigid, minimum, r);
        };
        if (!rebuild)
        {
            for (auto p : pairs)
                test(p.i, p.j, p.body, p.body < 0 ? current(p.j) : bodies[p.body].face(p.j));
            // The order of visits inside a query changes as the faces move.
            // Replay only ambiguous groups against the current bounds. Never
            // reuse a separating plane or its previous projected interval.
            std::unique_ptr<SurfaceTree> moving;
            std::vector<unsigned> visible(count, 0);
            std::size_t base = 0;
            while (base < hits.size())
            {
                if (check && base % 256 == 0) check();
                const auto first = hits[base];
                const int id = first.body;
                auto end = base + 1;
                while (end < hits.size() && hits[end].i == first.i && hits[end].body == id)
                    ++end;
                auto r = minimum + 3.e-5 + (id < 0 ? 2. : 1.) * trust + 1.e-6;
                auto emit = [&](std::size_t j, const Face& b) {
                    addSupport(planes, mesh, current(first.i), first.i, b, j, id >= 0, minimum, r);
                };
                if (end == base + 1)
                    emit(first.j, id < 0 ? current(first.j) : bodies[id].face(first.j));
                else
                {
                    if (id < 0 && !moving) moving = std::make_unique<SurfaceTree>(view);
                    const auto& tree = id < 0 ? *moving : bodies[id];
                    if (visible.size() < tree.faceCount()) visible.resize(tree.faceCount());
                    auto stamp = static_cast<unsigned>(base + 1);
                    for (auto k = base; k < end; ++k)
                        visible[hits[k].j] = stamp;
                    std::size_t n = 0;
                    auto r2 = r * r;
                    tree.visitClosest(slabs[first.i].box, r2, [&](std::size_t j, const Face& b, double&) {
                        if (visible[j] == stamp)
                        {
                            ++n;
                            emit(j, b);
                        }
                    });
                    if (n != end - base)
                        throw std::runtime_error("Contact traversal changed the candidate set");
                }
                base = end;
            }
            return planes;
        }
        const double padding = reuse ? extra : 0.;
        for (std::size_t i = 0; i < count; ++i)
        {
            if (check && i % 256 == 0) check();
            auto scan = [&](const SurfaceTree& tree, int id) {
                auto r =
                    minimum + 3.e-5 + (id < 0 ? 2. : 1.) * (trust + padding) + 1.e-6 + (reuse ? 1.e-8 : 0.);
                auto r2 = r * r;
                tree.visitClosest(slabs[i].box, r2, [&](std::size_t j, const Face& b, double&) {
                    if (id < 0 && (j <= i || mesh.adjacent(i, j))) return;
                    test(i, j, id, b);
                });
            };
            for (std::size_t j = 0; j < bodies.size(); ++j)
                scan(bodies[j], static_cast<int>(j));
            scan(*fresh, -1);
        }
        return planes;
    }
    std::size_t counter = 0;
};
}

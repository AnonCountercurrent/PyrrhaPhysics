#pragma once

#include <pyrrha/clearance.h>

#include <algorithm>
#include <cmath>
#include <numeric>
#include <stdexcept>
#include <vector>

namespace pyrrha::geometry
{
using V = std::array<double, 3>;
using Triangle = std::array<V, 3>;

inline V point(const Positions& xyz, std::size_t vertex)
{
    if(vertex >= xyz.size()/3) throw std::invalid_argument("Surface index out of range");
    V v{xyz[3*vertex], xyz[3*vertex+1], xyz[3*vertex+2]};
    for(double x : v)
        if(!std::isfinite(x)) throw std::invalid_argument("Invalid surface coordinate");
    return v;
}

inline V operator+(V v, const V& w)
{
    for(int i = 0; i < 3; ++i) v[i] += w[i];
    return v;
}
inline V operator-(V v, const V& w)
{
    for(int i = 0; i < 3; ++i) v[i] -= w[i];
    return v;
}
inline V operator*(double s, V v)
{
    for(auto& x : v) x *= s;
    return v;
}
inline double dot(const V& v, const V& w)
{
    return v[0]*w[0] + v[1]*w[1] + v[2]*w[2];
}
inline V cross(const V& v, const V& w)
{
    return {v[1]*w[2] - v[2]*w[1], v[2]*w[0] - v[0]*w[2], v[0]*w[1] - v[1]*w[0]};
}
inline double squared(const V& v) { return dot(v, v); }

struct Face
{
    Triangle p;
    V normal;
    double norm2;

    Face(SurfaceView mesh, std::size_t face)
    {
        for(int k = 0; k < 3; ++k) p[k] = point(mesh.positions, mesh.triangles.at(3*face+k));
        initialize(face);
    }

    explicit Face(Triangle triangle) : p(triangle) { initialize({}); }

    void initialize(std::optional<std::size_t> face)
    {
        normal = cross(p[1] - p[0], p[2] - p[0]);
        norm2 = squared(normal);
        if(norm2 == 0)
            throw std::invalid_argument(face ? "Collapsed triangle " + std::to_string(*face)
                                             : "Triangle collapsed between motion samples");
    }

    double side(const V& v) const { return dot(v - p[0], normal); }

    bool projectsInside(const V& v) const
    {
        for(int i = 0; i < 3; ++i)
        {
            auto edge = p[(i+1)%3] - p[i];
            if(dot(cross(edge, v - p[i]), normal) < -1e-12 * norm2) return false;
        }
        return true;
    }

    V closestPoint(const V& v) const
    {
        if(projectsInside(v))
            return v - (side(v) / norm2) * normal;
        V result = p[0];
        for(int i = 0; i < 3; ++i)
        {
            const auto& a = p[i];
            auto e = p[(i+1)%3] - a;
            auto q = a + std::clamp(dot(e, v - a) / squared(e), 0.0, 1.0) * e;
            if(squared(q - v) < squared(result - v)) result = q;
        }
        return result;
    }

    double pointDistance2(const V& v) const
    {
        if(projectsInside(v))
        {
            double d = side(v);
            return d*d / norm2;
        }
        double result = squared(v - p[0]);
        for(int i = 0; i < 3; ++i)
        {
            auto edge = p[(i+1)%3] - p[i], delta = v - p[i];
            double t = std::clamp(dot(edge, delta) / squared(edge), 0.0, 1.0);
            result = std::min(result, squared(delta - t * edge));
        }
        return result;
    }

    bool crosses(const V& a, const V& b) const
    {
        double u = side(a), v = side(b);
        if((u > 0 && v > 0) || (u < 0 && v < 0) || u == v) return false;
        return projectsInside(a + (u / (u - v)) * (b - a));
    }
};

inline double distance2(const V& v, const Face& face) { return face.pointDistance2(v); }

inline double distance2(const Face& a, const Face& b)
{
    double best = std::numeric_limits<double>::infinity();
    for(int i = 0; i < 3; ++i)
    {
        if(b.crosses(a.p[i], a.p[(i+1)%3]) || a.crosses(b.p[i], b.p[(i+1)%3]))
            return 0;
        best = std::min({best, b.pointDistance2(a.p[i]), a.pointDistance2(b.p[i])});
    }
    // Vertex-face distances include all edge endpoints. The only remaining
    // closest pair has both points strictly inside nonparallel segments.
    for(int i = 0; i < 3; ++i)
    {
        auto u = a.p[(i+1)%3] - a.p[i];
        for(int j = 0; j < 3; ++j)
        {
            auto v = b.p[(j+1)%3] - b.p[j], w = b.p[j] - a.p[i];
            auto n = cross(u, v);
            double scale = squared(n);
            if(scale == 0) continue;
            double s = dot(cross(w, v), n), t = dot(cross(w, u), n);
            if(0 < s && s < scale && 0 < t && t < scale)
            {
                double h = dot(w, n);
                best = std::min(best, h*h / scale);
            }
        }
    }
    return best;
}

struct Box
{
    V lo, hi;
    explicit Box(const V& p) : lo(p), hi(p) {}
    explicit Box(const Face& face) : Box(face.p[0])
    {
        include(face.p[1]);
        include(face.p[2]);
    }
    void include(const V& p)
    {
        for(int i = 0; i < 3; ++i)
        {
            lo[i] = std::min(lo[i], p[i]);
            hi[i] = std::max(hi[i], p[i]);
        }
    }
    double separation2(const Box& b) const
    {
        double d = 0;
        for(int i = 0; i < 3; ++i)
        {
            double gap = std::max({0.0, lo[i] - b.hi[i], b.lo[i] - hi[i]});
            d += gap * gap;
        }
        return d;
    }
};

inline std::size_t checkedFaceCount(SurfaceView mesh)
{
    if(mesh.positions.size() % 3 || mesh.triangles.size() % 3 || mesh.triangles.empty())
        throw std::invalid_argument("Expected xyz and triangle triplets");
    return mesh.triangles.size()/3;
}

// Median splits at construction. One triangle per leaf allows both point
// and surface queries to prune before running the triangle distance kernel.
class SurfaceTree
{
    struct Node
    {
        Box box;
        std::size_t begin, end;
        std::size_t left = 0, right = 0;
    };
    std::vector<Face> faces;
    std::vector<std::size_t> order;
    std::vector<Node> nodes;

    std::size_t build(std::size_t begin, std::size_t end)
    {
        Box bounds(faces[order[begin]]);
        for(auto i = begin + 1; i < end; ++i)
            for(auto& v : faces[order[i]].p) bounds.include(v);
        auto index = nodes.size();
        nodes.push_back({bounds, begin, end});
        if(end - begin == 1) return index;
        auto size = bounds.hi - bounds.lo;
        auto axis = std::max_element(size.begin(), size.end()) - size.begin();
        auto center = [&](std::size_t id) {
            const auto& p = faces[id].p;
            return p[0][axis] + p[1][axis] + p[2][axis];
        };
        auto middle = begin + (end - begin)/2;
        std::nth_element(order.begin()+begin, order.begin()+middle, order.begin()+end,
                         [&](auto a, auto b) { return center(a) < center(b); });
        auto left = build(begin, middle);
        auto right = build(middle, end);
        nodes[index].left = left;
        nodes[index].right = right;
        return index;
    }

    // The parent evaluated both child bounds to order the search. Recheck
    // the saved distance against the current limit after visiting a sibling.
    template<class Visitor>
    void visitBranch(const Box& box, double& bound2, const Visitor& visit, std::size_t index) const
    {
        const auto& node = nodes[index];
        if(!node.left)
        {
            const auto id = order[node.begin];
            visit(id, faces[id], bound2);
            return;
        }
        auto a = node.left, b = node.right;
        auto first = box.separation2(nodes[a].box), second = box.separation2(nodes[b].box);
        if(first > second)
        {
            std::swap(a,b);
            std::swap(first,second);
        }
        if(first <= bound2) visitBranch(box,bound2,visit,a);
        if(second <= bound2) visitBranch(box,bound2,visit,b);
    }

    struct Search
    {
        std::size_t i, j;
        double best2;
        Clearance pair;
    };

    struct Partition
    {
        std::vector<Search> tasks;
        // Visit this many leaves before emitting disjoint subtree pairs.
        // Continue in traversal order even when the split depth was reached.
        unsigned serialLeaves = 0;
    };

    void nearest(const SurfaceTree& other, std::size_t i, std::size_t j,
                 double& best2, Clearance& pair,
                 Partition* split = nullptr, int depth = 0) const
    {
        const auto& a = nodes[i];
        const auto& b = other.nodes[j];
        if(split && depth <= 0 && !split->serialLeaves)
        {
            split->tasks.push_back({i,j,best2,pair});
            return;
        }
        if(!a.left && !b.left)
        {
            if(split && split->serialLeaves) --split->serialLeaves;
            const auto first = order[a.begin], second = other.order[b.begin];
            const auto value = distance2(faces[first], other.faces[second]);
            if(value < best2)
            {
                best2 = value;
                pair.firstFace = first;
                pair.secondFace = second;
            }
            return;
        }
        // Split the larger box. Visit the nearer child first so the other
        // branch can use the improved bound. No distance threshold is assumed.
        const bool splitFirst = !b.left || (a.left &&
            squared(a.box.hi - a.box.lo) >= squared(b.box.hi - b.box.lo));
        const auto& parent = splitFirst ? a : b;
        const auto& tree = splitFirst ? nodes : other.nodes;
        const auto& fixed = splitFirst ? b.box : a.box;
        auto left = parent.left, right = parent.right;
        auto near2 = tree[left].box.separation2(fixed);
        auto far2 = tree[right].box.separation2(fixed);
        if(near2 > far2)
        {
            std::swap(left, right);
            std::swap(near2, far2);
        }
        if(near2 < best2)
            nearest(other, splitFirst ? left : i, splitFirst ? j : left, best2, pair, split, depth-1);
        if(far2 < best2)
            nearest(other, splitFirst ? right : i, splitFirst ? j : right, best2, pair, split, depth-1);
    }

public:
    std::size_t faceCount() const { return faces.size(); }
    const Face& face(std::size_t index) const { return faces.at(index); }

    explicit SurfaceTree(SurfaceView mesh)
    {
        order.resize(checkedFaceCount(mesh));
        std::iota(order.begin(), order.end(), 0);
        faces.reserve(order.size());
        for(auto id : order) faces.emplace_back(mesh, id);
        nodes.reserve(order.size()*2-1);
        build(0, order.size());
    }

    void refit(SurfaceView mesh);

    Clearance distanceTo(const SurfaceTree& other) const
    {
        Clearance result;
        double best2 = std::numeric_limits<double>::infinity();
        nearest(other, 0, 0, best2, result);
        result.distance = std::sqrt(best2);
        return result;
    }

    Clearance partitionedDistance(const SurfaceTree& other) const;

    template<class Visitor>
    bool visitNear(const V& pin, double range2, const Visitor& visit, std::size_t index = 0) const
    {
        const auto& node = nodes[index];
        if(Box(pin).separation2(node.box) > range2) return false;
        if(node.left)
            return visitNear(pin, range2, visit, node.left) || visitNear(pin, range2, visit, node.right);
        for(auto i = node.begin; i < node.end; ++i)
            if(visit(order[i], faces[order[i]])) return true;
        return false;
    }

    // Callers may reject candidates and tighten their bound. Keep equal
    // distances so the choice of face at a shared edge is deterministic.
    template<class Visitor>
    void visitClosest(const Box& box, double& bound2, const Visitor& visit) const
    {
        if(box.separation2(nodes.front().box) <= bound2) visitBranch(box,bound2,visit,0);
    }

    // Walk the upper triangle of the leaf product once. The two subtrees
    // of a diagonal node are disjoint, so their cross product is unique.
    template<class Visitor>
    void visitOverlaps(const Visitor& visit, std::size_t i = 0, std::size_t j = 0) const
    {
        const auto& a = nodes[i];
        const auto& b = nodes[j];
        if(i == j)
        {
            if(!a.left) return;
            visitOverlaps(visit,a.left,a.left);
            visitOverlaps(visit,a.left,a.right);
            visitOverlaps(visit,a.right,a.right);
            return;
        }
        if(a.box.separation2(b.box)>0) return;
        if(!a.left && !b.left)
        {
            auto first=order[a.begin], second=order[b.begin];
            if(first>second) std::swap(first,second);
            visit(first,second);
        }
        else if(a.end-a.begin >= b.end-b.begin)
        {
            visitOverlaps(visit,a.left,j);
            visitOverlaps(visit,a.right,j);
        }
        else
        {
            visitOverlaps(visit,i,b.left);
            visitOverlaps(visit,i,b.right);
        }
    }

    template<class Feature>
    void query(const Feature& face, const Box& box, double& best2, std::size_t& id,
               std::size_t index = 0) const
    {
        const auto& node = nodes[index];
        if(box.separation2(node.box) >= best2) return;
        if(node.left == 0)
        {
            for(auto i = node.begin; i < node.end; ++i)
            {
                const auto candidate = order[i];
                const auto value = distance2(face, faces[candidate]);
                if(value < best2) { best2 = value; id = candidate; }
            }
            return;
        }
        auto a = node.left, b = node.right;
        if(box.separation2(nodes[a].box) > box.separation2(nodes[b].box)) std::swap(a, b);
        query(face, box, best2, id, a);
        query(face, box, best2, id, b);
    }
};
}

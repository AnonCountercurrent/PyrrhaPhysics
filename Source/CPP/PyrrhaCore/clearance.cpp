#include "surface_tree.h"
#include <exception>
#include <execution>

namespace pyrrha
{
using namespace geometry;

void geometry::SurfaceTree::refit(SurfaceView mesh)
{
    auto refitBox = [&](std::size_t i) {
        auto& node = nodes[i];
        if(node.left)
        {
            node.box = nodes[node.left].box;
            node.box.include(nodes[node.right].box.lo);
            node.box.include(nodes[node.right].box.hi);
        }
        else node.box = Box(faces[order[node.begin]]);
    };
    if(faces.size() < 16384)
    {
        for(std::size_t i = 0; i < faces.size(); ++i) faces[i] = Face(mesh, i);
        for(auto i = nodes.size(); i > 0; --i) refitBox(i-1);
        return;
    }

    // Each subtree is a contiguous preorder range with one leaf per face.
    // Refit those ranges independently, then join their parents bottom up.
    struct Block
    {
        std::size_t root, end;
        std::exception_ptr error;
    };
    std::vector<Block> blocks;
    std::vector<std::size_t> parents;
    for(std::size_t i = 0; i < nodes.size();)
    {
        auto count = nodes[i].end - nodes[i].begin;
        if(count > 2048) parents.push_back(i++);
        else
        {
            auto end = i + 2*count - 1;
            blocks.push_back({i,end,{}});
            i = end;
        }
    }
    // Update in original face order for contiguous writes and deterministic
    // validation errors. Exceptions cannot escape parallel callbacks.
    std::for_each(std::execution::par,blocks.begin(),blocks.end(),[&](Block& block) {
        const auto& range = nodes[block.root];
        try
        {
            for(auto i = range.begin; i < range.end; ++i) faces[i] = Face(mesh,i);
        }
        catch(...) { block.error = std::current_exception(); }
    });
    for(const auto& block : blocks)
        if(block.error) std::rethrow_exception(block.error);
    std::for_each(std::execution::par,blocks.begin(),blocks.end(),[&](const Block& block) {
        for(auto i = block.end; i > block.root; --i) refitBox(i-1);
    });
    for(auto it = parents.rbegin(); it != parents.rend(); ++it) refitBox(*it);
}

Clearance geometry::SurfaceTree::partitionedDistance(const SurfaceTree& other) const
{
    if(faceCount() < 4096 || other.faceCount() < 1024)
        return distanceTo(other);

    // A truncated near-first traversal partitions the same search into
    // disjoint products of subtrees. Reduce in traversal order so ties
    // select the same witness as the serial implementation.
    std::vector<Search> tasks;
    tasks.reserve(1024);
    Clearance pair;
    double best2 = std::numeric_limits<double>::infinity();
    nearest(other,0,0,best2,pair,&tasks,10);
    const auto& initial = tasks.front();
    nearest(other,initial.i,initial.j,best2,pair);
    std::for_each(std::execution::par,tasks.begin()+1,tasks.end(),[&](Search& task) {
        task.best2 = best2;
        if(nodes[task.i].box.separation2(other.nodes[task.j].box) < best2)
            nearest(other,task.i,task.j,task.best2,task.pair);
    });
    for(auto it = tasks.begin()+1; it != tasks.end(); ++it)
        if(it->best2 < best2)
        {
            pair = it->pair;
            best2 = it->best2;
        }
    pair.distance = std::sqrt(best2);
    return pair;
}

namespace
{
// For linear vertex trajectories the distance to a triangle is Lipschitz
// with constant no greater than its fastest vertex speed. Bounds from both
// endpoints can exclude an interval even when the triangle is moving.
bool checkInterval(const V& point, const Face& a, const Face& b, double da, double db,
                   double displacement, double gap, int depth, double& observed)
{
    observed = std::min({observed, da, db});
    if(observed <= gap) return true;
    if(da + db > 2 * gap + displacement) return false;
    if(displacement <= 1e-7 || depth == 18) return true; // conservative near contact
    Triangle p;
    for(int i = 0; i < 3; ++i) p[i] = 0.5 * (a.p[i] + b.p[i]);
    Face mid(p);
    double dm = std::sqrt(mid.pointDistance2(point));
    return checkInterval(point, a, mid, da, dm, 0.5*displacement, gap, depth+1, observed)
        || checkInterval(point, mid, b, dm, db, 0.5*displacement, gap, depth+1, observed);
}
}

struct IndexedSurface::State
{
    Indices triangles;
    std::size_t coordinates;
    SurfaceTree tree;
    bool valid = true;

    explicit State(SurfaceView surface)
        : triangles(surface.triangles), coordinates(surface.positions.size()), tree(surface)
    {}
};

IndexedSurface::IndexedSurface(SurfaceView mesh) : state(std::make_unique<State>(mesh)) {}
IndexedSurface::~IndexedSurface() = default;
IndexedSurface::IndexedSurface(IndexedSurface&&) noexcept = default;
IndexedSurface& IndexedSurface::operator=(IndexedSurface&&) noexcept = default;

void IndexedSurface::refit(const Positions& xyz)
{
    state->valid = false;
    if(xyz.size() != state->coordinates) throw std::invalid_argument("Different surface point count");
    state->tree.refit({xyz, state->triangles});
    state->valid = true;
}

Clearance IndexedSurface::distanceTo(const IndexedSurface& other) const
{
    if(!state->valid || !other.state->valid) throw std::logic_error("Surface refit required");
    return state->tree.partitionedDistance(other.state->tree);
}

SelfClearance IndexedSurface::selfClearance(double thickness, double activation) const
{
    if(!state->valid) throw std::logic_error("Surface refit required");
    const double range = thickness + activation;
    if(!(thickness > 0 && activation >= 0 && std::isfinite(range*range)))
        throw std::invalid_argument("Invalid self-contact range");
    const auto& t = state->triangles;
    const auto& tree = state->tree;
    const auto count = tree.faceCount();
    auto adjacent = [&](std::size_t i, std::size_t j) {
        for(int a = 0; a < 3; ++a)
            for(int b = 0; b < 3; ++b)
                if(t[i*3+a] == t[j*3+b]) return true;
        return false;
    };
    // Count unordered face pairs, not contact primitives. Keep the range
    // fixed so finding a closer pair does not prune later contacts.
    struct Block
    {
        std::size_t first = 0, pairs = 0, conflicts = 0;
        Clearance closest;
    };
    constexpr std::size_t batch = 128;
    std::vector<Block> jobs((count+batch-1)/batch);
    for(std::size_t i = 0; i < jobs.size(); ++i) jobs[i].first = i*batch;
    std::for_each(std::execution::par,jobs.begin(),jobs.end(),[&](Block& block) {
        for(auto i = block.first; i < std::min(count,block.first+batch); ++i)
        {
            const auto& f = tree.face(i);
            double limit = range*range;
            tree.visitClosest(Box(f),limit,[&](std::size_t j, const Face& other, double&) {
                if(j <= i || adjacent(i,j)) return;
                const double d2 = distance2(f,other);
                if(d2 > limit) return;
                const double d = std::sqrt(d2);
                ++block.pairs;
                if(d <= thickness) ++block.conflicts;
                auto& nearest = block.closest;
                if(d < nearest.distance || (d == nearest.distance && i == nearest.firstFace
                                             && j < nearest.secondFace))
                    nearest = {d,i,j};
            });
        }
    });
    SelfClearance result;
    result.thickness = thickness;
    result.range = range;
    for(const auto& group : jobs)
    {
        result.pairs += group.pairs;
        result.conflicts += group.conflicts;
        if(group.closest.distance < result.closest.distance)
            result.closest = group.closest;
    }
    return result;
}

void SelfClearance::requireClear() const
{
    if(!conflicts) return;
    throw std::invalid_argument("Initial self overlap on cloth faces "
        + std::to_string(closest.firstFace) + " and " + std::to_string(closest.secondFace)
        + ". Separate non-adjacent surfaces by more than the full thickness.");
}

InitialContact initialContact(const IndexedSurface& cloth, const IndexedSurface& body,
                              double clothRadius, double bodyRadius)
{
    return {cloth.distanceTo(body), clothRadius + bodyRadius};
}

Clearance surfaceDistance(SurfaceView first, SurfaceView second)
{
    for(auto surface : {first, second})
        if(surface.positions.size() % 3 || surface.triangles.empty() || surface.triangles.size() % 3)
            throw std::invalid_argument("Expected xyz and triangle triplets");
    SurfaceTree tree(second);
    Clearance result;
    double best2 = std::numeric_limits<double>::infinity();
    for(std::size_t i = 0; i < first.triangles.size()/3; ++i)
    {
        Face face(first, i);
        double old = best2;
        tree.query(face, Box(face), best2, result.secondFace);
        if(best2 < old) result.firstFace = i;
    }
    result.distance = std::sqrt(best2);
    return result;
}

PinClearance pinDistance(const Positions& cloth, const Indices& pins, SurfaceView surface)
{
    SurfaceTree tree(surface);
    PinClearance result;
    double best2 = std::numeric_limits<double>::infinity();
    for(auto pin : pins)
    {
        auto v = point(cloth, pin);
        double old = best2;
        tree.query(v, Box(v), best2, result.face);
        if(best2 < old) result.vertex = pin;
    }
    result.distance = std::sqrt(best2);
    return result;
}

std::optional<PinClearance> sweptPinConflict(const Positions& cloth, const Indices& pins,
                                             const Positions& previous, SurfaceView current,
                                             double clearance)
{
    if(!(clearance >= 0 && std::isfinite(clearance)))
        throw std::invalid_argument("Invalid contact distance");
    const auto maxTravel = trackingError(current.positions, previous).distance;
    if(pins.empty())
    {
        // A moving collider must still have valid faces, even when no pin
        // can obstruct it. Avoid building a tree for an empty query set.
        if(current.triangles.empty() || current.triangles.size() % 3)
            throw std::invalid_argument("Expected xyz and triangle triplets");
        for(std::size_t i = 0; i < current.triangles.size()/3; ++i)
            (void)Face(current, i);
        return {};
    }
    const double range = clearance + maxTravel;
    SurfaceTree tree(current);
    for(auto id : pins)
    {
        auto pin = point(cloth, id);
        PinClearance hit;
        bool found = tree.visitNear(pin, range*range, [&](std::size_t index, const Face& end) {
            Face start({previous, current.triangles}, index);
            double bound = 0;
            for(int i = 0; i < 3; ++i)
                bound = std::max(bound, squared(end.p[i] - start.p[i]));
            hit = {std::numeric_limits<double>::infinity(), id, index};
            return checkInterval(pin, start, end, std::sqrt(start.pointDistance2(pin)),
                                 std::sqrt(end.pointDistance2(pin)), std::sqrt(bound),
                                 clearance, 0, hit.distance);
        });
        if(found) return hit;
    }
    return {};
}

TrackingError trackingError(const Positions& observed, const Positions& target)
{
    if(observed.size() != target.size() || observed.empty() || observed.size() % 3)
        throw std::invalid_argument("Different or invalid target point count");
    TrackingError worst;
    for(std::size_t i = 0; i < observed.size()/3; ++i)
    {
        const double error = std::sqrt(squared(point(observed, i) - point(target, i)));
        if(error > worst.distance) worst = {error, i};
    }
    return worst;
}
}

#include "surface_tree.h"

namespace pyrrha
{
using namespace geometry;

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
    return state->tree.distanceTo(other.state->tree);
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

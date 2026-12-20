#include <pyrrha/material_map.h>

#include "surface_tree.h"

namespace pyrrha
{
namespace
{
using namespace geometry;
using Index = std::uint32_t;
using Wide = std::int64_t;
using Weights = std::array<int, 3>;
using Address = std::array<std::uint64_t, 3>;
constexpr Index unset = std::numeric_limits<Index>::max();

[[noreturn]] void fail(const char* reason, Index id)
{
    throw std::invalid_argument(std::string(reason) + std::to_string(id));
}

Weights weights(GridPoint p, int n) { return {n-p.u-p.v, p.u, p.v}; }

Wide area(const MaterialCell& cell)
{
    const auto& p = cell.corners;
    return Wide(p[1].u-p[0].u)*(p[2].v-p[0].v) - Wide(p[2].u-p[0].u)*(p[1].v-p[0].v);
}

bool project(const Face& f, const V& position, MaterialGrid grid, GridPoint& result, double& worst)
{
    // Signed projected barycentrics. The separation check at bind guarantees
    // a displacement within tolerance cannot move a weight by half a step.
    Weights w;
    V predicted{};
    for(int i = 0; i < 3; ++i)
    {
        auto a = f.p[(i+1)%3];
        auto axis = f.p[(i+2)%3] - a;
        double value = grid.denominator * dot(cross(axis, position - a), f.normal) / f.norm2;
        if(!(value > -0.5 && value < grid.denominator+0.5)) return false;
        w[i] = static_cast<int>(std::round(value));
        predicted = predicted + (double(w[i])/grid.denominator) * f.p[i];
    }
    if(w[0]+w[1]+w[2] != grid.denominator) return false;
    auto distance = squared(position-predicted);
    if(distance > grid.tolerance*grid.tolerance) return false;
    worst = std::max(worst, distance);
    result = {w[1],w[2]};
    return true;
}

MaterialCell match(const SurfaceTree& tree, const Face& child, Index id,
                   MaterialGrid grid, double& maxError2)
{
    MaterialCell result{unset, {}};
    auto center = (1./3) * (child.p[0] + child.p[1] + child.p[2]);
    const double radius = grid.tolerance * 1.000001 + 1.e-12;
    tree.visitNear(center, radius*radius, [&](std::size_t parent, const Face& f) {
        double worst = 0;
        MaterialCell candidate{static_cast<Index>(parent), {}};
        for(int j = 0; j < 3; ++j)
            if(!project(f,child.p[j],grid,candidate.corners[j],worst)) return false;
        if(result.receiver != unset) fail("Ambiguous receiver for source triangle ",id);
        result = candidate;
        maxError2 = std::max(maxError2, worst);
        return false;
    });
    if(result.receiver == unset) fail("No matching receiver grid for source triangle ",id);
    if(area(result) <= 0) fail("Reversed or collapsed material triangle ",id);
    return result;
}

// A sparse, canonical address on the receiver also works at a shared edge.
// Each nonzero weight carries a receiver vertex ID, never a UV or source ID.
void record(const MaterialCell& cell, Index triangle, const Indices& source, const Indices& target,
            int n, std::vector<Address>& assigned, Indices& anchors)
{
    for(int c = 0; c < 3; ++c)
    {
        const auto v = source[3*triangle+c];
        Address key{};
        auto w = weights(cell.corners[c], n);
        for(int k = 0; k < 3; ++k)
        {
            if(!w[k]) continue;
            auto low = target[3*cell.receiver+k];
            key[k] = (std::uint64_t(low)<<16) | static_cast<unsigned>(w[k]);
            if(w[k] == n)
            {
                if(anchors[low]!=unset && anchors[low]!=v)
                    fail("Multiple anchors for receiver vertex ",low);
                anchors[low] = v;
            }
        }
        std::sort(key.begin(),key.end());
        auto& address = assigned[v];
        if(address.back() && address != key) fail("Inconsistent address at source vertex ",v);
        address = key;
    }
}

struct Interior
{
    Index face, a, b;
    bool operator<(const Interior& s) const
    {
        if(face != s.face) return face < s.face;
        return a < s.a || (a==s.a && b < s.b);
    }
};

struct Span
{
    Index a, b, face;
    int start, end;
    bool operator<(const Span& s) const
    {
        if(a != s.a) return a < s.a;
        if(b != s.b) return b < s.b;
        return face < s.face || (face==s.face && start < s.start);
    }
};

void checkSides(std::vector<Span>& sides, int n, std::size_t expected)
{
    std::sort(sides.begin(),sides.end());
    std::size_t count = 0, previous = 0;
    for(std::size_t i = 0; i < sides.size();)
    {
        auto first = sides[i];
        auto j = i;
        int cursor = 0;
        while(j<sides.size() && sides[j].a==first.a && sides[j].b==first.b &&
              sides[j].face==first.face)
        {
            if(sides[j].start != cursor || sides[j].end <= cursor)
                fail("Gap or overlap on boundary of receiver triangle ",first.face);
            cursor = sides[j++].end;
        }
        if(cursor!=n) fail("Incomplete boundary of receiver triangle ",first.face);
        if(i && first.a==sides[previous].a && first.b==sides[previous].b)
        {
            if(i-previous != j-i) fail("Different edge partitions at receiver triangle ",first.face);
            for(auto k = i; k < j; ++k)
                if(sides[k].end != sides[previous+(k-i)].end)
                    fail("Misaligned edge partition at receiver triangle ",first.face);
        }
        ++count;
        previous = i;
        i = j;
    }
    if(count != expected) throw std::invalid_argument("Missing receiver boundaries");
}

// Positive winding and exact cancellation of interior edges leave the single
// oriented boundary of each triangle. The winding count inside it is one.
void verifyTiling(const std::vector<MaterialCell>& entries, const Indices& source,
                  const Indices& target, int n, const Checkpoint& check)
{
    std::vector<Wide> areas(target.size()/3);
    std::vector<Interior> interior;
    std::vector<Span> sides;
    interior.reserve(source.size());
    sides.reserve(target.size());
    for(Index t = 0; t < entries.size(); ++t)
    {
        if(check && t%4096==0) check();
        const auto& cell = entries[t];
        const Index f = cell.receiver;
        areas[f] += area(cell);
        for(int c = 0; c < 3; ++c)
        {
            auto p = weights(cell.corners[c],n);
            auto q = weights(cell.corners[(c+1)%3],n);
            int k = 0;
            while(k<3 && (p[k] || q[k])) ++k;
            if(k==3)
            {
                auto a = source[3*t+c], b = source[3*t+(c+1)%3];
                interior.push_back({f,std::min(a,b),std::max(a,b)});
                continue;
            }
            Index a = target[3*f+(k+1)%3], b = target[3*f+(k+2)%3];
            int x = p[(k+2)%3], y = q[(k+2)%3];
            if(x>=y) fail("Wrong boundary direction at receiver triangle ",f);
            if(a<b) sides.push_back({a,b,f,x,y});
            else sides.push_back({b,a,f,n-y,n-x});
        }
    }
    for(Index i = 0; i < areas.size(); ++i)
        if(areas[i] != Wide(n)*n) fail("Incorrect coverage of receiver triangle ",i);
    checkSides(sides,n,target.size());
    if(check) check();
    // Both input meshes were checked for manifoldness and directed winding.
    std::sort(interior.begin(),interior.end());
    for(std::size_t i = 0; i < interior.size(); i += 2)
        if(i+1==interior.size() || interior[i] < interior[i+1])
            fail("Unpaired interior edge at receiver triangle ",interior[i].face);
}
}

MaterialMap::MaterialMap(SurfaceView source, SurfaceView receiver, MaterialGrid grid,
                         const Checkpoint& check) : n(grid.denominator)
{
    if(n<1 || n>65535 || !(grid.tolerance>0) || !std::isfinite(grid.tolerance))
        throw std::invalid_argument("Invalid material grid or bind tolerance");
    validateSurface(source.positions,source.triangles);
    validateSurface(receiver.positions,receiver.triangles);
    if(check) check();
    const Index count = static_cast<Index>(source.positions.size()/3);
    const Index targets = static_cast<Index>(receiver.positions.size()/3);
    high = topologyHash(count,source.triangles);
    low = topologyHash(targets,receiver.triangles);
    entries.reserve(source.triangles.size()/3);
    vertices.resize(targets,unset);
    for(Index i = 0; i < receiver.triangles.size()/3; ++i)
    {
        Face face(receiver,i);
        for(int j = 0; j < 3; ++j)
        {
            double step = std::sqrt(face.norm2 / squared(face.p[j]-face.p[(j+1)%3]))/n;
            if(step <= 2.000001*grid.tolerance)
                fail("Bind tolerance too large for receiver grid at triangle ",i);
        }
    }
    {
        SurfaceTree tree(receiver);
        double maximum = 0;
        std::vector<Address> addresses(count);
        for(Index i = 0; i < source.triangles.size()/3; ++i)
        {
            if(check && i%4096==0) check();
            auto cell = match(tree,Face(source,i),i,grid,maximum);
            record(cell,i,source.triangles,receiver.triangles,n,addresses,vertices);
            entries.push_back(cell);
        }
        error = std::sqrt(maximum);
        for(Index i = 0; i < vertices.size(); ++i)
            if(vertices[i]==unset) fail("No anchor for receiver vertex ",i);
        std::sort(addresses.begin(),addresses.end());
        auto duplicate = std::adjacent_find(addresses.begin(),addresses.end());
        if(duplicate != addresses.end())
            fail("Duplicate source material point near receiver vertex ",Index(duplicate->back()>>16));
    }
    verifyTiling(entries,source.triangles,receiver.triangles,n,check);
}
}

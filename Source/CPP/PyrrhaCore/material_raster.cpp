#include <pyrrha/material_raster.h>

#include "surface_tree.h"
#include "seam_internal.h"

namespace pyrrha
{
namespace
{
using Index = std::uint32_t;
using Point = std::array<double,2>;
using Tri = std::array<Point,3>;

[[noreturn]] void bad(const char* message, Index face)
{
    throw std::invalid_argument(std::string(message) + std::to_string(face));
}

// Coordinates for rasterization are integers of at most 51 bits carried
// exactly by double. When rounded products nearly cancel, recover their
// rounding errors. Reversing an edge negates its comparison at every pixel.
double edge(const Point& a, const Point& b, const Point& p)
{
    double x = b[0]-a[0], y = b[1]-a[1];
    double u = p[0]-a[0], v = p[1]-a[1];
    const double left = x*v, right = y*u;
    double d = left-right;
    if(std::abs(d) <= 1.e-8*(std::abs(left)+std::abs(right)))
        d += std::fma(x,v,-left) - std::fma(y,u,-right);
    return d;
}

// Two full-dimensional convex triangles have no positive-area overlap iff
// one of their six oriented edges separates their interiors.
bool separated(const Tri& a, const Tri& b)
{
    const bool positive = edge(a[0],a[1],a[2])>0;
    for(int i = 0; i < 3; ++i)
    {
        bool outside = true;
        for(auto& p : b)
        {
            const double s = edge(a[i],a[(i+1)%3],p);
            if(positive ? s>0 : s<0) { outside=false; break; }
        }
        if(outside) return true;
    }
    return false;
}

constexpr double scale = 34359738368.; // 2^35 normalized UV units

Tri layoutTriangle(UvLayout layout, Index face, bool fixed)
{
    Tri t;
    for(unsigned c = 0; c < 3; ++c)
    {
        auto i = layout.ids[face*3+c];
        if(i>=layout.uv.size()/2) bad("Missing UV on receiver triangle ",face);
        for(int k = 0; k < 2; ++k)
        {
            double x = layout.uv[2ull*i+k];
            if(!(x>=0 && x<=1)) bad("Expected a single UV tile on receiver triangle ",face);
            t[c][k] = fixed ? std::round(x*scale) : x;
        }
    }
    return t;
}

void validateLayout(UvLayout layout, UvStats& counts, const Checkpoint& check)
{
    if(layout.uv.size()%2 || layout.uv.size()>180000000 || layout.ids.size()!=layout.triangles.size())
        throw std::invalid_argument("Invalid receiver UV table");
    const auto faces = layout.triangles.size()/3;
    // Most float UVs (including all >= 1/4096) are already exact on the grid.
    // Check both the original and raster domains if any corner moved.
    bool same = true;
    for(Index i = 0; i < faces; ++i)
    {
        const auto tri = layoutTriangle(layout,i,false);
        double area2 = edge(tri[0],tri[1],tri[2]);
        if(std::abs(area2)<=1.e-14) bad("Degenerate UVs on receiver triangle ",i);
        const auto fixed = layoutTriangle(layout,i,true);
        double snapped = edge(fixed[0],fixed[1],fixed[2]);
        if(area2*snapped<=0) bad("UVs too small for raster grid on receiver triangle ",i);
        counts.mirrored += area2<0;
        counts.area += 0.5*std::abs(area2);
        for(int c = 0; c < 3; ++c)
            for(int k = 0; k < 2; ++k)
                same = same && tri[c][k]*scale==fixed[c][k];
    }
    Positions xyz;
    xyz.reserve(layout.uv.size()/2*3);
    for(std::size_t i = 0; i < layout.uv.size(); i+=2)
        xyz.insert(xyz.end(),{layout.uv[i],layout.uv[i+1],0});
    geometry::SurfaceTree tree({xyz,layout.ids});
    for(Index i = 0; i < faces; ++i)
    {
        if(check && i%1024==0) check();
        auto box = geometry::Box(geometry::Face({xyz,layout.ids},i));
        const auto a = layoutTriangle(layout,i,false);
        const auto fixed = layoutTriangle(layout,i,true);
        double bound = same ? 0 : 4/(scale*scale);
        tree.visitClosest(box,bound,[&](std::size_t j, const geometry::Face&, double&) {
            if(j>=i) return;
            auto b = layoutTriangle(layout,static_cast<Index>(j),false);
            bool overlap = !separated(a,b) && !separated(b,a);
            if(!same)
            {
                auto other = layoutTriangle(layout,static_cast<Index>(j),true);
                overlap |= !separated(fixed,other) && !separated(other,fixed);
            }
            if(overlap)
                throw std::invalid_argument("Overlapping receiver UVs at triangles " +
                                            std::to_string(j) + " and " + std::to_string(i));
        });
    }
}

Indices identifyIslands(UvLayout layout, UvStats& counts, std::vector<BorderSide>* borders)
{
    struct Side { Index a,b,u,v,face,opposite; };
    std::vector<Side> sides;
    sides.reserve(layout.ids.size());
    const auto total = layout.ids.size()/3;
    Indices parent(total);
    std::iota(parent.begin(),parent.end(),0u);
    auto root = [&](Index i) {
        while(i!=parent[i]) { parent[i]=parent[parent[i]]; i=parent[i]; }
        return i;
    };
    for(Index f = 0; f < total; ++f)
        for(Index j = 0; j < 3; ++j)
        {
            Index a = 3*f+j, b = 3*f+(j+1)%3;
            if(layout.triangles[a]>layout.triangles[b]) std::swap(a,b);
            sides.push_back({layout.triangles[a],layout.triangles[b],layout.ids[a],layout.ids[b],f,(j+2)%3});
        }
    std::sort(sides.begin(),sides.end(),[](const Side& a,const Side& b) {
        return a.a<b.a || (a.a==b.a && a.b<b.b);
    });
    for(std::size_t i=0; i<sides.size();)
    {
        const auto& a = sides[i++];
        if(i==sides.size() || a.a!=sides[i].a || a.b!=sides[i].b)
        {
            ++counts.boundary;
            if(borders) borders->push_back({a.face,a.opposite,false});
            continue;
        }
        const auto& b = sides[i++];
        if(a.u!=b.u || a.v!=b.v)
        {
            ++counts.seams;
            if(borders)
            {
                borders->push_back({a.face,a.opposite,true});
                borders->push_back({b.face,b.opposite,true});
            }
        }
        else parent[root(a.face)] = root(b.face);
    }
    Indices charts(total), ids(total,Texel::empty);
    for(Index f=0; f<total; ++f)
    {
        auto& id = ids[root(f)];
        if(id==Texel::empty) id=counts.islands++;
        charts[f]=id;
    }
    return charts;
}

Tri sampleTriangle(UvLayout uv, const MaterialCell& cell, int n)
{
    const auto base = layoutTriangle(uv,cell.receiver,true);
    Tri tri;
    for(int j = 0; j < 3; ++j)
    {
        auto p = cell.corners[j];
        for(int k = 0; k < 2; ++k)
            tri[j][k] = (n-p.u-p.v)*base[0][k] + p.u*base[1][k] + p.v*base[2][k];
    }
    return tri;
}

struct Edge
{
    Point a, b;
    bool inclusive;

    // Y grows upward in UV space. For counterclockwise edges the top edge
    // runs left and the left edge runs down. Apply the same rule to mirrors.
    Edge(Point start, Point end, bool mirrored) : a(start), b(end)
    {
        if(mirrored) std::swap(a,b);
        inclusive = b[1]<a[1] || (b[1]==a[1] && b[0]<a[0]);
    }
    bool accepts(double d) const { return d>0 || (d==0 && inclusive); }
};

std::vector<double> centers(Index count, int n)
{
    std::vector<double> v(count);
    for(Index i = 0; i < count; ++i) v[i] = n*std::round((i+.5)*scale/count);
    return v;
}

Index first(const std::vector<double>& c, double x)
{
    return static_cast<Index>(std::lower_bound(c.begin(),c.end(),x)-c.begin());
}

Index last(const std::vector<double>& c, double x)
{
    return static_cast<Index>(std::upper_bound(c.begin(),c.end(),x)-c.begin());
}

// Integer corners share an exact denominator including the original grid
// refinement. Even unequal transition triangles agree on their common edge.
Index rasterize(const Tri& t, Index id, const std::vector<double>& xs, const std::vector<double>& ys,
                std::vector<Texel>& data, const Checkpoint& check)
{
    auto [xmin,xmax] = std::minmax({t[0][0],t[1][0],t[2][0]});
    auto [ymin,ymax] = std::minmax({t[0][1],t[1][1],t[2][1]});
    Index left = first(xs,xmin), right = last(xs,xmax);
    Index bottom = first(ys,ymin), top = last(ys,ymax);
    if(left==right || bottom==top) return 0;
    const double det = edge(t[0],t[1],t[2]);
    Edge a(t[1],t[2],det<0), b(t[2],t[0],det<0), c(t[0],t[1],det<0);
    Index covered = 0;
    for(Index y = bottom; y < top; ++y)
    {
        if(check && (y-bottom)%64==63) check();
        Texel* row = data.data() + (ys.size()-1-y)*xs.size();
        for(Index x = left; x < right; ++x)
        {
            Point p{xs[x],ys[y]};
            double u = edge(b.a,b.b,p);
            if(!b.accepts(u)) continue;
            double v = edge(c.a,c.b,p);
            if(!c.accepts(v)) continue;
            double w = edge(a.a,a.b,p);
            if(!a.accepts(w)) continue;
            if(row[x].valid()) bad("Duplicate UV coverage at source triangle ",id);
            const double inverse = 1.0/(u+v+w);
            row[x] = {id,static_cast<float>(u*inverse),static_cast<float>(v*inverse)};
            ++covered;
        }
    }
    return covered;
}
}

std::array<double,3> Texel::weights() const
{
    if(!valid()) throw std::invalid_argument("Uncovered texel");
    const double sum = double(u)+v;
    if(sum>1) return {0,u/sum,v/sum}; // rounding at the opposite edge
    return {1-sum,u,v};
}

MaterialRaster::MaterialRaster(MaterialMap map, UvLayout uv, Index width, Index height,
                               const Checkpoint& check, SeamPadding seams)
    : material(std::move(map)), w(width), h(height)
{
    if(!w || !h || w>8192 || h>8192)
        throw std::invalid_argument("Expected image dimensions from 1 to 8192");
    if(topologyHash(static_cast<Index>(material.anchors().size()),uv.triangles)!=material.receiverHash())
        throw std::invalid_argument("Changed receiver topology");
    if(check) check();
    validateLayout(uv,counts,check);
    std::vector<BorderSide> borders;
    charts = identifyIslands(uv,counts,seams.radius ? &borders : nullptr);
    if(check) check();
    std::vector<bool> hit(charts.size()), islands(counts.islands);
    const int n = material.denominator();
    const auto xs = centers(w,n), ys = centers(h,n);
    texels.resize(std::size_t(w)*h);
    for(Index i = 0; i < material.cells().size(); ++i)
    {
        if(check && i%2048==0) check();
        const auto& cell = material.cells()[i];
        auto added = rasterize(sampleTriangle(uv,cell,n),i,xs,ys,texels,check);
        if(added)
        {
            counts.covered += added;
            hit[cell.receiver] = true;
            islands[charts[cell.receiver]] = true;
        }
        else ++counts.missedSource;
    }
    counts.missedReceiver = static_cast<Index>(std::count(hit.begin(),hit.end(),false));
    counts.missedIslands = static_cast<Index>(std::count(islands.begin(),islands.end(),false));
    if(seams.radius)
    {
        setPadding(seams.radius,check);
        if(counts.seams && paddingInfo.filled) border=traceSeams(*this,uv,borders,check);
    }
}

std::array<double,3> MaterialRaster::receiverWeights(const Texel& texel) const
{
    auto b = texel.weights();
    const auto& coords = material.cells().at(texel.triangle).corners;
    const int n = material.denominator();
    std::array<double,3> result{};
    for(int i = 0; i < 3; ++i)
    {
        auto p = coords[i];
        const double s = b[i]/n;
        result[0] += (n-p.u-p.v)*s;
        result[1] += p.u*s;
        result[2] += p.v*s;
    }
    return result;
}
}

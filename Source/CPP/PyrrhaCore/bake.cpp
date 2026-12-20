#include <pyrrha/bake.h>

#include "surface_tree.h"

namespace pyrrha
{
namespace
{
using namespace geometry;
using Index = std::uint32_t;

void require(bool valid, const std::string& reason)
{
    if(!valid) throw std::invalid_argument(reason);
}

V position(const BakeSurface& mesh, std::size_t corner)
{
    const auto base = 3ull*mesh.triangles[corner];
    return {mesh.xyz[base],mesh.xyz[base+1],mesh.xyz[base+2]};
}

V unit(V v)
{
    return (1./std::sqrt(squared(v)))*v;
}

double angle(const V& a, const V& b)
{
    constexpr double degrees = 57.29577951308232;
    return degrees*std::acos(std::clamp(dot(a,b),-1.,1.));
}

std::vector<V> axes(const Positions& values, std::size_t count, const std::string& name)
{
    require(values.size()==3*count,"Wrong corner count for " + name);
    std::vector<V> out;
    out.reserve(count);
    for(std::size_t i=0; i<count; ++i)
    {
        V axis{values[3*i],values[3*i+1],values[3*i+2]};
        if(!(squared(axis)>1.e-20) || !std::isfinite(squared(axis)))
            throw std::invalid_argument("Invalid " + name + " at triangle " + std::to_string(i/3)
                                        + " corner " + std::to_string(i%3));
        out.push_back(unit(axis));
    }
    return out;
}

struct Surface
{
    BakeSurface mesh;
    std::vector<V> normal;
    Surface(BakeSurface sample, const std::string& hash, const std::string& name) : mesh(sample)
    {
        require(mesh.xyz.size()%3==0 && mesh.xyz.size()<=30000000,"Invalid " + name + " point count");
        require(topologyHash(static_cast<Index>(mesh.xyz.size()/3),mesh.triangles)==hash,
                "Changed " + name + " topology");
        for(std::size_t i=0; i<mesh.triangles.size(); i+=3)
        {
            const V a = position(mesh,i), b = position(mesh,i+1), c = position(mesh,i+2);
            const double area2 = squared(cross(b-a,c-a));
            const double side2 = std::max({squared(b-a),squared(c-b),squared(a-c)});
            if(!(area2 > side2*std::max(1.e-24,side2*1.e-20)) || !std::isfinite(area2))
                throw std::invalid_argument("Collapsed or invalid " + name + " triangle " + std::to_string(i/3));
        }
        normal = axes(mesh.normals,mesh.triangles.size(),name+" normal");
    }

    V point(Index f, const V& w) const
    {
        return w[0]*position(mesh,3*f)+w[1]*position(mesh,3*f+1)+w[2]*position(mesh,3*f+2);
    }
};

V blend(const std::vector<V>& axes, Index f, const V& w)
{
    auto i = 3*f;
    return w[0]*axes[i]+w[1]*axes[i+1]+w[2]*axes[i+2];
}

constexpr double determinantLimit = 1.e-7;

struct ReceiverBasis
{
    Surface target;
    std::vector<V> tangents, bitangents;

    ReceiverBasis(BakeReceiver output, const std::string& topology)
        : target(output.mesh,topology,"receiver"),
          tangents(axes(output.tangents,output.mesh.triangles.size(),"tangent")),
          bitangents(axes(output.bitangents,output.mesh.triangles.size(),"bitangent"))
    {
        bool positive = false;
        for(std::size_t i = 0; i < tangents.size(); ++i)
        {
            const double det = dot(tangents[i],cross(bitangents[i],target.normal[i]));
            if(i%3==0) positive = det>0;
            if(std::abs(det)<determinantLimit || positive!=(det>0))
                throw std::invalid_argument("Singular or mixed-handed basis at receiver triangle "
                                            + std::to_string(i/3));
        }
    }

};

struct Frame : ReceiverBasis
{
    Surface source;

    Frame(const MaterialMap& map, BakeSurface input, BakeReceiver output)
        : ReceiverBasis(output,map.receiverHash()), source(input,map.sourceHash(),"source") {}

    V seamDirection(const MaterialRaster& grid, const SeamSample& sample, const V& inside,
                    double donorDet) const
    {
        const auto& edge = sample.edge;
        const auto low = grid.map().cells()[edge.triangle].receiver;
        const auto weights = grid.receiverWeights(edge);
        const auto t = blend(tangents,low,weights);
        const auto s = blend(bitangents,low,weights);
        const auto n = blend(target.normal,low,weights);
        const auto y = blend(source.normal,edge.triangle,edge.weights());
        const auto dual = cross(s,n);
        const double det = dot(t,dual);
        if(std::abs(det)<determinantLimit || (det<0)!=(donorDet<0) || squared(y)<1.e-16)
            return inside;
        const V solved{dot(y,dual),dot(y,cross(n,t)),dot(y,cross(t,s))};
        const auto boundary = (det>0 ? 1. : -1.)*unit(solved);
        if(dot(boundary,inside)<=.95) return inside;
        // Undo part of the inward shift of the bilinear footprint. Limit
        // both the slope multiplier and the length of the extra vector.
        const auto delta = boundary-inside;
        const double tEdge = sample.fraction;
        const double limit = .16/std::max(1.e-15,std::sqrt(squared(delta)));
        double slope = std::min({1.,(1.-tEdge)/tEdge,limit});
        return unit(boundary+slope*delta);
    }

    BakedTexel evaluate(const MaterialRaster& grid, Index index, BakeOptions options, BakeStats& stats,
                        const SeamSample* seam) const
    {
        bool padded = !grid.pixels()[index].valid();
        if(padded)
        {
            index = grid.donor(index);
            if(index==Texel::empty) return {};
        }
        const auto& texel = grid.pixels()[index];
        auto high = texel.triangle;
        auto low = grid.map().cells()[high].receiver;
        const auto a = texel.weights(), b = grid.receiverWeights(texel);
        auto reject = [&](const char* why) {
            throw std::invalid_argument(std::string(why) + " at pixel (" + std::to_string(index%grid.width())
                + "," + std::to_string(index/grid.width()) + "), receiver triangle " + std::to_string(low)
                + ", source triangle " + std::to_string(high));
        };

        const auto t = blend(tangents,low,b);
        const auto s = blend(bitangents,low,b);
        const auto n = blend(target.normal,low,b);
        const auto y = blend(source.normal,high,a);
        const auto dual = cross(s,n);
        const double det = dot(t,dual);
        if(std::abs(det)<determinantLimit) reject("Singular interpolated basis");
        if(squared(y)<1.e-16) reject("Vanishing interpolated source normal");
        const auto world = unit(y);
        // Solve [T B N] x = world. The raw interpolated frame is generally
        // nonorthogonal. Its negative determinant reverses all cofactors.
        V solved{dot(world,dual),dot(world,cross(n,t)),dot(world,cross(t,s))};
        auto direction = (det>0 ? 1. : -1.)*unit(solved);
        if(seam) direction = seamDirection(grid,*seam,direction,det);
        BakedTexel result;
        for(int j=0; j<3; ++j) result.direction[j]=static_cast<float>(direction[j]);
        if(padded)
        {
            if(options.invertGreen) result.direction[1] *= -1;
            result.flags = samplePadded;
            return result;
        }
        const double distance = 1000.*std::sqrt(squared(source.point(high,a)-target.point(low,b)));
        if(!(distance<=std::numeric_limits<float>::max())) reject("Invalid material distance");
        const double deviation = angle(world,unit(n));
        result.distanceMm = static_cast<float>(distance);
        result.flags = sampleValid;
        if(direction[2]<=0) { result.flags |= sampleBack; ++stats.back; }
        if(distance>options.deviationMm) { result.flags |= sampleFar; ++stats.beyond; }
        if(dot(world,n)<=0) { result.flags |= sampleOpposed; ++stats.opposed; }
        if(det<0) { result.flags |= sampleLeftHanded; ++stats.leftHanded; }

        const auto& d = result.direction;
        auto restored = d[0]*t+d[1]*s+d[2]*n;
        if(!(squared(restored)>1.e-24)) reject("Invalid decoded normal");
        double error = angle(world,unit(restored));
        if(error>0.001) reject("Unstable tangent basis");
        stats.maxRoundTrip = std::max(stats.maxRoundTrip,error);
        stats.minAbsDet = std::min(stats.minAbsDet,std::abs(det));
        stats.maxDistanceMm = std::max(stats.maxDistanceMm,distance);
        stats.meanDistanceMm += distance;
        stats.maxAngle = std::max(stats.maxAngle,deviation);
        stats.meanAngle += deviation;
        ++stats.covered;
        if(options.invertGreen) result.direction[1] *= -1;
        return result;
    }
};
}

void validateBakeReceiver(BakeReceiver output, const std::string& topology)
{
    ReceiverBasis checked(output,topology);
}

BakeStats bakePose(const MaterialRaster& grid, BakeSurface source, BakeReceiver receiver,
                   const BakeOptions& options, const BakeRows& sink, const Checkpoint& check)
{
    require(sink && options.blockRows && options.blockRows<=256,"Invalid pose output or row count");
    require(std::isfinite(options.deviationMm) && options.deviationMm>0,"Invalid risk threshold");
    require(grid.stats().covered>0,"No UV sample centers. Increase the texture size.");
    if(check) check();
    Frame frame(grid.map(),source,receiver);
    BakeStats stats;
    stats.padding=grid.padding();
    const auto& seams = grid.seamSamples();
    auto next = seams.begin();
    std::vector<BakedTexel> block;
    for(Index row = 0; row < grid.height(); row += options.blockRows)
    {
        if(check) check();
        auto size = std::min(grid.height()-row,options.blockRows)*grid.width();
        block.resize(size);
        Index start = row*grid.width();
        for(Index i=0; i<size; ++i)
        {
            const auto* sample = next!=seams.end() && next->pixel==start+i ? &*next++ : nullptr;
            block[i] = frame.evaluate(grid,start+i,options,stats,sample);
        }
        sink(row,block);
    }
    if(check) check();
    require(next==seams.end(),"Unvisited seam samples");
    require(stats.covered==grid.stats().covered,"Incomplete texture sampling");
    stats.meanDistanceMm /= stats.covered;
    stats.meanAngle /= stats.covered;
    return stats;
}
}

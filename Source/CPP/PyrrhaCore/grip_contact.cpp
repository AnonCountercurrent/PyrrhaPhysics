#include <pyrrha/grip_contact.h>
#include "surface_tree.h"

namespace pyrrha
{
namespace
{
using namespace geometry;

struct Normal
{
    V sum{};
    double area = 0;

    int side(const V& toBody) const
    {
        const auto n = squared(sum);
        if(n <= 1.e-16 * area * area) return 0;
        const double d = dot(toBody,sum);
        if(d*d <= 1.e-12 * n * squared(toBody)) return 0;
        return d > 0 ? 1 : -1;
    }
};

GripGap sample(const V& v, const Normal& normal, const SurfaceTree& tree, double radii)
{
    double best = std::numeric_limits<double>::infinity(), bound = best;
    GripGap result;
    tree.visitClosest(Box(v),bound,[&](std::size_t id, const Face& face, double& upper) {
        const V delta = face.closestPoint(v)-v;
        const double d = squared(delta);
        if(d > upper) return;
        // Equidistant surfaces on opposite sides cannot reliably orient a grab.
        const int side = normal.side(delta);
        if(d + 1.e-18 < best) result.side = side;
        else if(result.side != side) result.side = 0;
        if(d < best || (d == best && id < result.face))
        {
            best = d;
            upper = best + 1.e-18;
            result.face = id;
        }
    });
    if(!std::isfinite(best)) throw std::invalid_argument("Missing grip surface");
    result.margin = std::sqrt(best) - radii;
    return result;
}

// A rounded-up sum can incorrectly reject a fully saturated patch.
// Compensate both sums without relaxing the per-vertex capacity check.
struct WeightSum
{
    double value = 0;
    double correction = 0;

    void add(double w)
    {
        const double delta = w - correction;
        const double next = value + delta;
        correction = (next - value) - delta;
        value = next;
    }
};

// Scale the retained weights proportionally. Saturate the largest first,
// recomputing the scale on the remaining support without subtractive sums.
void redistribute(std::vector<double>& weights, Indices& kept, double total)
{
    if(total == kept.size())
    {
        for(auto v : kept) weights[v] = 1.;
        return;
    }
    std::sort(kept.begin(),kept.end(),[&](auto i, auto j) {
        return weights[i] == weights[j] ? i < j : weights[i] > weights[j];
    });
    std::vector<double> mass(kept.size()+1);
    for(std::size_t i=kept.size(); i>0; --i)
        mass[i-1] = mass[i]+weights[kept[i-1]];
    for(std::size_t i=0; i<kept.size(); ++i)
    {
        if(total*(weights[kept[i]]/mass[i]) >= 1.)
        {
            weights[kept[i]] = 1.;
            total -= 1.;
            continue;
        }
        for(std::size_t j=i; j<kept.size(); ++j)
            weights[kept[j]] = total*(weights[kept[j]]/mass[i]);
        break;
    }
}
}

GripContact gripContact(SurfaceView cloth, const Indices& fixed, const std::vector<double>& paint,
                        const ContactFrame& body, const Indices& triangles,
                        double radii, double limit, int side, bool preserve, const Checkpoint& check)
{
    if(paint.empty() || cloth.positions.size()!=3*paint.size() || cloth.triangles.empty() ||
       cloth.triangles.size()%3 || body.target.size()!=body.observed.size() ||
       !std::isfinite(radii) || radii < 0 || !std::isfinite(limit) || limit < 0 || side < -1 || side > 1)
        throw std::invalid_argument("Invalid grip contact request");

    std::vector<Normal> normals(paint.size());
    for(std::size_t i=0; i<cloth.triangles.size(); i+=3)
    {
        if(check && i%12288==0) check();
        const Face face(cloth,i/3);
        const double area = std::sqrt(face.norm2);
        for(unsigned j=0; j<3; ++j)
        {
            auto& n = normals.at(cloth.triangles[i+j]);
            n.sum = n.sum + face.normal;
            n.area += area;
        }
    }
    std::vector<bool> locked(paint.size());
    for(auto i : fixed) locked.at(i) = true;
    const SurfaceTree target({body.target,triangles});
    const SurfaceTree proxy({body.observed,triangles});
    GripContact result;
    result.weights = paint;
    WeightSum original, retained;
    Indices kept;
    for(std::size_t i=0; i<paint.size(); ++i)
    {
        if(check && i%1024==0) check();
        if(!(paint[i]>=0 && paint[i]<=1)) throw std::invalid_argument("Invalid grip weight");
        if(!paint[i] || locked[i]) continue;
        const auto v = point(cloth.positions,i);
        const auto a = sample(v,normals[i],target,radii);
        const auto b = sample(v,normals[i],proxy,radii);
        const bool use = b.margin <= limit && (!side || b.side == side);
        const auto id = static_cast<std::uint32_t>(i);
        result.samples.push_back({id,a,b,use});
        original.add(paint[i]);
        if(use)
        {
            retained.add(paint[i]);
            kept.push_back(id);
        }
        else result.weights[i] = 0;
    }
    result.original = original.value;
    result.retained = retained.value;
    result.selected = kept.size();
    if(kept.empty() || (preserve && result.original > kept.size()))
        result.weights.clear();
    else if(preserve && result.selected < result.samples.size())
        redistribute(result.weights,kept,result.original);
    return result;
}
}

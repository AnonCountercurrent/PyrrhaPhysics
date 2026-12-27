#include <pyrrha/wrap.h>

#include "digest.h"
#include "surface_tree.h"

#include <unordered_set>

namespace pyrrha
{
namespace
{
using namespace geometry;
using Index = std::uint32_t;

void require(bool ok, const char* reason)
{
    if(!ok) throw std::invalid_argument(reason);
}

Index vertexCount(const Positions& points)
{
    require(points.size() >= 9 && points.size() <= 30000000 && points.size()%3 == 0,
            "Expected 3 to 10000000 wrap vertices");
    for(float x : points) require(std::isfinite(x), "Non-finite wrap position");
    return static_cast<Index>(points.size()/3);
}

std::string polygonHash(PolygonView target)
{
    auto count = vertexCount(target.positions);
    require(!target.counts.empty() && target.counts.size() <= 30000000 &&
            target.corners.size() <= 90000000, "Invalid wrap target polygon array");
    const Index dimensions[] = {count, static_cast<Index>(target.counts.size()),
                                static_cast<Index>(target.corners.size())};
    Digest digest;
    digest.update(dimensions, sizeof dimensions);
    digest.update(target.counts.data(), target.counts.size() * sizeof(Index));
    digest.update(target.corners.data(), target.corners.size() * sizeof(Index));
    return digest.finish();
}

// Keep target polygons intact. Projected area accumulated over each vertex
// fan is needed only when the artist asks to filter by normal direction.
std::vector<V> validateTarget(PolygonView target, bool directional)
{
    const auto count = target.positions.size()/3;
    std::vector<V> normals(directional ? count : 0);
    Indices lastSeen(count, 0);
    std::size_t start = 0;
    Index polygon = 0;
    for(auto n : target.counts)
    {
        ++polygon;
        require(n >= 3 && n <= target.corners.size() - start, "Invalid target polygon size");
        V area{};
        for(Index j = 0; j < n; ++j)
        {
            const auto v = target.corners[start+j];
            require(v < count && lastSeen[v] != polygon, "Invalid target polygon vertex");
            lastSeen[v] = polygon;
            if(directional && j >= 2)
            {
                const auto a = point(target.positions, target.corners[start]);
                area = area + cross(point(target.positions, target.corners[start+j-1]) - a,
                                    point(target.positions, v) - a);
            }
        }
        if(directional)
            for(Index j = 0; j < n; ++j)
            {
                auto& normal = normals[target.corners[start+j]];
                normal = normal + area;
            }
        start += n;
    }
    require(start == target.corners.size(), "Extra target polygon vertices");
    require(std::find(lastSeen.begin(), lastSeen.end(), 0u) == lastSeen.end(),
            "Isolated wrap target vertex");
    return normals;
}

void validateSupport(const MaterialPoint& material, std::size_t faces)
{
    require(material.face < faces, "Invalid wrap triangle");
    double sum = 0;
    for(double x : material.barycentric)
    {
        require(x >= 0 && x <= 1, "Invalid wrap barycentric coordinate");
        sum += x;
    }
    require(std::abs(sum - 1.0) <= 1e-10, "Wrap barycentric sum differs from one");
}

V blend(const Triangle& p, const V& b)
{
    return b[0]*p[0] + b[1]*p[1] + b[2]*p[2];
}

// Signed subareas also give the projection coordinates off the plane.
// If the projection is outside, the closest point lies on a closed edge.
V closest(const V& point, const Face& f)
{
    V b;
    for(int i = 0; i < 3; ++i)
    {
        auto a = f.p[(i+1)%3];
        b[i] = dot(cross(f.p[(i+2)%3] - a, point - a), f.normal) / f.norm2;
    }
    if(*std::min_element(b.begin(), b.end()) >= 0)
    {
        const auto sum = b[0]+b[1]+b[2];
        for(auto& x : b) x /= sum;
        return b;
    }
    double best = std::numeric_limits<double>::infinity();
    for(int i = 0; i < 3; ++i)
    {
        auto j = (i+1)%3;
        auto u = f.p[j] - f.p[i], v = point - f.p[i];
        double t = std::clamp(dot(v, u)/squared(u), 0.0, 1.0);
        double d2 = squared(v - t*u);
        if(d2 < best)
        {
            b = {};
            b[i] = 1-t;
            b[j] = t;
            best = d2;
        }
    }
    return b;
}

bool adjacent(const Indices& indices, Index a, Index b)
{
    for(int i = 0; i < 3; ++i)
        for(int j = 0; j < 3; ++j)
            if(indices[3*a+i] == indices[3*b+j]) return true;
    return false;
}

Index longestEdge(const Triangle& p)
{
    Index edge = 0;
    for(Index i = 1; i < 3; ++i)
        if(squared(p[(i+1)%3] - p[i]) > squared(p[(edge+1)%3] - p[edge])) edge = i;
    return edge;
}

struct Frame
{
    V tangent, bitangent, normal;
    Frame(const Triangle& p, Index edge, Index face, Index vertex)
    {
        auto u = p[(edge+1)%3] - p[edge];
        auto n = cross(u, p[(edge+2)%3] - p[edge]);
        auto maxEdge = longestEdge(p);
        auto d2 = squared(p[(maxEdge+1)%3] - p[maxEdge]);
        if(squared(n) <= d2 * std::max(1e-14, d2*1e-12))
            throw std::invalid_argument("Collapsed wrap triangle " + std::to_string(face)
                                        + " at target vertex " + std::to_string(vertex));
        tangent = (1.0/std::sqrt(squared(u))) * u;
        normal = (1.0/std::sqrt(squared(n))) * n;
        bitangent = cross(normal, tangent);
    }

    V local(const V& delta) const
    {
        return {dot(delta, tangent), dot(delta, bitangent), dot(delta, normal)};
    }

    V world(const V& offset) const
    {
        return offset[0]*tangent + offset[1]*bitangent + offset[2]*normal;
    }
};

struct Candidate
{
    MaterialPoint support{};
    double distance2 = std::numeric_limits<double>::infinity();

    void consider(const V& v, const Triangle& p, MaterialPoint m)
    {
        const auto d2 = squared(v - blend(p, m.barycentric));
        if(d2 < distance2 || (d2 == distance2 && m.face < support.face))
        {
            support = m;
            distance2 = d2;
        }
    }
};

bool aligned(WrapSide side, const V& sourceNormal, const V& targetNormal)
{
    const auto d = dot(sourceNormal, targetNormal);
    return side == WrapSide::either || (side == WrapSide::aligned ? d > 0 : d < 0);
}
}

std::vector<WrapPoint> bindSurface(SurfaceView source, const Positions& points)
{
    validateSurface(source.positions, source.triangles);
    const auto count = vertexCount(points);
    SurfaceTree tree(source);
    std::vector<WrapPoint> result;
    result.reserve(count);
    for(Index i = 0; i < count; ++i)
    {
        const auto v = point(points, i);
        Candidate best;
        tree.visitClosest(Box(v), best.distance2, [&](std::size_t f, const Face& face, double&) {
            best.consider(v, face.p, {static_cast<Index>(f), closest(v, face)});
        });
        require(std::isfinite(best.distance2), "No usable triangle for surface attachment");
        const auto id = best.support.face;
        auto p = Face(source, id).p;
        auto edge = longestEdge(p);
        const auto offset = Frame(p, edge, id, i).local(v - blend(p, best.support.barycentric));
        result.push_back({best.support, edge, offset, std::sqrt(best.distance2), -1});
    }
    return result;
}

void sampleSurface(SurfaceView source, const std::vector<WrapPoint>& anchors,
                   double normalOffset, Positions& targets, Positions* normals)
{
    for(Index i = 0; i < anchors.size(); ++i)
    {
        const auto& a = anchors[i];
        validateSupport(a.support, source.triangles.size()/3);
        require(a.edge < 3, "Invalid surface anchor edge");
        const auto face = a.support.face;
        Triangle p;
        for(int k = 0; k < 3; ++k)
        {
            auto id = source.triangles.at(3*face+k);
            require(id < source.positions.size()/3, "Invalid surface vertex");
            p[k] = point(source.positions, id);
        }
        Frame frame(p, a.edge, face, i);
        const auto x = blend(p, a.support.barycentric) + frame.world(a.offset) + normalOffset*frame.normal;
        for(int k = 0; k < 3; ++k)
        {
            require(std::abs(x[k]) <= std::numeric_limits<float>::max(), "Invalid surface target");
            targets.push_back(static_cast<float>(x[k]));
            if(normals) normals->push_back(static_cast<float>(frame.normal[k]));
        }
    }
}

std::string wrapTopology(PolygonView target)
{
    return polygonHash(target);
}

WrapReport bindWrap(SurfaceView source, PolygonView target, const WrapOptions& opt)
{
    const auto sourceCount = vertexCount(source.positions);
    validateSurface(source.positions, source.triangles);
    WrapBinding binding;
    binding.sourceTopology = topologyHash(sourceCount, source.triangles);
    binding.targetTopology = polygonHash(target);
    const auto count = target.positions.size()/3, faces = source.triangles.size()/3;
    require(std::isfinite(opt.maxDistance) && opt.maxDistance > 0 &&
            std::isfinite(opt.ambiguity) && opt.ambiguity >= 0, "Invalid wrap search limits");
    require(opt.side == WrapSide::either || opt.side == WrapSide::aligned ||
            opt.side == WrapSide::opposed, "Invalid wrap direction");
    require((opt.sourceRegions.empty() && opt.targetRegions.empty()) ||
            (opt.sourceRegions.size() == faces && opt.targetRegions.size() == count),
            "Expected both source and target wrap regions");
    require(opt.known.empty() || opt.known.size() == count, "Incomplete material correspondence");
    auto normals = validateTarget(target, opt.side != WrapSide::either);
    std::unordered_set<Index> regions(opt.sourceRegions.begin(), opt.sourceRegions.end());
    std::optional<SurfaceTree> tree;
    if(opt.known.empty()) tree.emplace(source);

    WrapReport result;
    binding.points.reserve(count);
    for(Index i = 0; i < count; ++i)
    {
        const auto v = point(target.positions, i);
        const auto n = normals.empty() ? V{} : normals[i];
        auto matches = [&](Index id) {
            return regions.empty() || opt.sourceRegions[id] == opt.targetRegions[i];
        };
        if(!regions.empty() && !regions.count(opt.targetRegions[i]))
        {
            result.issues.push_back({i, WrapFailure::noRegion});
            continue;
        }
        Candidate first, second;
        if(tree)
        {
            auto search = [&](Candidate& best, bool competitor) {
                tree->visitClosest(Box(v), best.distance2,
                    [&](std::size_t f, const Face& face, double&) {
                        auto id = static_cast<Index>(f);
                        if(!matches(id) || !aligned(opt.side, face.normal, n)) return;
                        if(competitor && adjacent(source.triangles, first.support.face, id)) return;
                        best.consider(v, face.p, {id, closest(v, face)});
                    });
            };
            search(first, false);
            if(!std::isfinite(first.distance2))
            {
                result.issues.push_back({i, WrapFailure::noDirection});
                continue;
            }
            search(second, true);
        }
        else
        {
            auto m = opt.known[i];
            validateSupport(m, faces);
            Face f(source, m.face);
            if(!matches(m.face) || !aligned(opt.side, f.normal, n))
            {
                auto reason = matches(m.face) ? WrapFailure::noDirection : WrapFailure::noRegion;
                result.issues.push_back({i, reason, m.face});
                continue;
            }
            first.consider(v, f.p, m);
        }
        const auto distance = std::sqrt(first.distance2);
        const auto id = first.support.face;
        if(distance > opt.maxDistance)
        {
            result.issues.push_back({i, WrapFailure::tooFar, id, {}, distance});
            continue;
        }
        double gap = -1;
        if(std::isfinite(second.distance2))
        {
            const double next = std::sqrt(second.distance2);
            gap = next - distance;
            if(next <= opt.maxDistance && gap <= opt.ambiguity)
            {
                result.issues.push_back({i, WrapFailure::ambiguous, id, second.support.face,
                                         distance, gap});
                continue;
            }
        }
        const auto& b = first.support.barycentric;
        auto p = Face(source, id).p;
        auto edge = longestEdge(p);
        auto offset = Frame(p, edge, id, i).local(v - blend(p, b));
        binding.points.push_back({first.support, edge, offset, distance, gap});
    }
    if(result.issues.empty()) result.binding = std::move(binding);
    return result;
}

Positions evaluateWrap(const WrapBinding& binding, SurfaceView source, PolygonView target,
                       const std::vector<double>& weights, double envelope)
{
    auto sourceCount = vertexCount(source.positions);
    require(topologyHash(sourceCount, source.triangles) == binding.sourceTopology,
            "Wrap source topology changed");
    require(polygonHash(target) == binding.targetTopology, "Wrap target topology changed");
    const auto count = target.positions.size()/3;
    require(binding.points.size() == count, "Invalid wrap point count");
    require(weights.empty() || weights.size() == count, "Invalid wrap weight count");
    require(envelope >= 0 && envelope <= 1, "Invalid wrap envelope");
    Positions xyz(target.positions.size());
    for(Index i = 0; i < count; ++i)
    {
        const auto& entry = binding.points[i];
        validateSupport(entry.support, source.triangles.size()/3);
        require(entry.edge < 3 && std::isfinite(entry.distance) && entry.distance >= 0 &&
                (entry.gap == -1 || (std::isfinite(entry.gap) && entry.gap >= 0)) &&
                std::abs(std::sqrt(squared(entry.offset)) - entry.distance) <=
                    1e-10 * std::max(1.0, entry.distance), "Invalid wrap frame or offset");
        const auto weight = weights.empty() ? 1.0 : weights[i];
        require(weight >= 0 && weight <= 1, "Invalid wrap weight");
        const auto face = entry.support.face;
        Triangle p;
        for(int j = 0; j < 3; ++j) p[j] = point(source.positions, source.triangles[3*face+j]);
        Frame frame(p, entry.edge, face, i);
        auto driven = blend(p, entry.support.barycentric) + frame.world(entry.offset);
        auto value = (weight*envelope)*driven + (1-weight*envelope)*point(target.positions, i);
        for(int k = 0; k < 3; ++k)
        {
            require(std::abs(value[k]) <= std::numeric_limits<float>::max(), "Wrap coordinate overflow");
            xyz[3*i+k] = static_cast<float>(value[k]);
        }
    }
    return xyz;
}
}

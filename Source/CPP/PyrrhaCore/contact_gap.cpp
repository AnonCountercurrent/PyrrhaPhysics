#include <pyrrha/contact_gap.h>
#include "surface_tree.h"

#include <map>
#include <set>
#include <tuple>

namespace pyrrha
{
namespace
{
using namespace geometry;
constexpr double depthEps = 1.e-9; // m
constexpr double baryEps = 1.e-9;
constexpr double parallelEps = 1.e-10;
constexpr std::size_t maxLayers = 12;
constexpr std::size_t maxCandidates = 1024;

void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

// Oriented projected areas, including for a point off the triangle's plane.
V barycentric(const Face& face, const V& q)
{
    V weights;
    for (int i = 0; i < 3; ++i)
    {
        const auto a = face.p[(i + 1) % 3] - q, b = face.p[(i + 2) % 3] - q;
        weights[i] = dot(cross(a, b), face.normal) / face.norm2;
    }
    return weights;
}

bool covers(const V& weights)
{
    return *std::min_element(weights.begin(), weights.end()) >= -baryEps;
}

bool overlaps(const V& a, const V& b)
{
    double lo = 0, hi = 1;
    for (int i = 0; i < 3; ++i)
    {
        double delta = b[i] - a[i];
        if (delta == 0)
        {
            if (a[i] < -baryEps) return false;
            continue;
        }
        auto t = (-baryEps - a[i]) / delta;
        if (delta > 0)
            lo = std::max(lo, t);
        else
            hi = std::min(hi, t);
    }
    return lo <= hi;
}

// Do not count a grazing line, an endpoint, or a poorly conditioned
// intersection as a transverse crossing.
std::optional<GapState> intersect(SurfaceView fabric, ContactPair line, double length, std::size_t id,
                                  std::vector<GapHit>& candidates)
{
    Face face(fabric, id);
    const double norm = std::sqrt(face.norm2);
    const double a = face.side(line.first) / norm, b = face.side(line.second) / norm;
    if (std::min(a, b) > depthEps || std::max(a, b) < -depthEps) return {};
    if (std::abs(a - b) <= parallelEps * length)
    {
        if (overlaps(barycentric(face, line.first), barycentric(face, line.second)))
            return GapState::Grazing;
        return {};
    }
    const double fraction = a / (a - b);
    const V p = line.first + std::clamp(fraction, 0., 1.) * (line.second - line.first);
    const auto weights = barycentric(face, p);
    if (!covers(weights)) return {};
    const double depth = fraction * length;
    if (depth <= depthEps || length - depth <= depthEps) return GapState::Endpoint;
    const auto sum = weights[0] + weights[1] + weights[2];
    const auto rebuilt = weights[0] * face.p[0] + weights[1] * face.p[1] + weights[2] * face.p[2];
    if (std::abs(sum - 1) > baryEps || squared(rebuilt - p) > depthEps * depthEps)
        return GapState::Ambiguous;
    if (candidates.size() >= maxCandidates) return GapState::Crowded;
    GapHit hit;
    hit.face = id;
    std::copy_n(fabric.triangles.begin() + 3 * id, 3, hit.vertices.begin());
    hit.barycentric = weights;
    hit.sign = b > a ? 1 : -1;
    hit.distanceMm = 1000 * depth;
    candidates.push_back(hit);
    return {};
}

using Support = std::set<std::uint32_t>;

Support support(const GapHit& hit)
{
    Support v;
    for (int i = 0; i < 3; ++i)
        if (hit.barycentric[i] > baryEps) v.insert(hit.vertices[i]);
    return v;
}

bool edge(const GapHit& hit, std::uint32_t a, std::uint32_t b)
{
    for (int i = 0; i < 3; ++i)
        if (hit.vertices[i] == a && hit.vertices[(i + 1) % 3] == b) return true;
    return false;
}

// A single, consistently oriented cycle in the link of the vertex.
bool fan(const GapHit* begin, const GapHit* end, std::uint32_t center)
{
    if (end - begin < 3) return false;
    std::map<std::uint32_t, std::uint32_t> ring;
    for (auto h = begin; h != end; ++h)
    {
        auto& v = h->vertices;
        auto i = std::find(v.begin(), v.end(), center) - v.begin();
        if (i == 3 || !ring.emplace(v[(i + 1) % 3], v[(i + 2) % 3]).second) return false;
    }
    const auto start = ring.begin()->first;
    auto current = start;
    while (!ring.empty())
    {
        auto it = ring.find(current);
        if (it == ring.end()) return false;
        current = it->second;
        ring.erase(it);
    }
    return current == start;
}

bool consistent(const GapHit* begin, const GapHit* end)
{
    const auto ids = support(*begin);
    if (ids.size() == 3) return end - begin == 1;
    for (auto h = begin + 1; h != end; ++h)
        if (h->sign != begin->sign || support(*h) != ids) return false;
    if (ids.size() == 1) return fan(begin, end, *ids.begin());
    if (ids.size() != 2 || end - begin != 2) return false;
    const auto a = *ids.begin(), b = *ids.rbegin();
    return edge(*begin, a, b) != edge(*(begin + 1), a, b);
}

bool shares(const GapHit& a, const GapHit& b)
{
    for (auto i : a.vertices)
        for (auto j : b.vertices)
            if (i == j) return true;
    return false;
}

void subset(GapLine& line, std::size_t i, std::vector<std::size_t>& chosen)
{
    if (chosen.size() + line.hits.size() - i <= line.selected.size()) return;
    if (i == line.hits.size())
    {
        line.selected = chosen;
        return;
    }
    if (std::none_of(chosen.begin(), chosen.end(),
                     [&](auto j) { return shares(line.hits[j], line.hits[i]); }))
    {
        chosen.push_back(i);
        subset(line, i + 1, chosen);
        chosen.pop_back();
    }
    subset(line, i + 1, chosen);
}

GapState analyze(GapLine& line, std::vector<GapHit>& raw, GapLimits limits)
{
    if (raw.empty()) return GapState::Empty;
    std::sort(raw.begin(), raw.end(), [](const auto& a, const auto& b) {
        return std::tie(a.distanceMm, a.face) < std::tie(b.distanceMm, b.face);
    });
    for (std::size_t i = 0; i < raw.size();)
    {
        std::size_t n = i + 1;
        while (n < raw.size() && raw[n].distanceMm - raw[i].distanceMm <= 1000 * depthEps)
            ++n;
        if (!consistent(raw.data() + i, raw.data() + n)) return GapState::Ambiguous;
        if (line.hits.size() >= maxLayers) return GapState::Crowded;
        line.hits.push_back(raw[i]);
        i = n;
    }
    if (limits.selfContact)
    {
        std::vector<std::size_t> chosen;
        subset(line, 0, chosen);
    }
    else
        line.selected.push_back(0);
    // Relax each adjacent clearance by one acceptance tolerance. Internal
    // intervals are only a conditional geometric test of preserved thickness.
    auto relaxed = [](double value) { return std::max(0., value - contactTolerance); };
    if(limits.secondFaceBase)
    {
        double previous = limits.first - .5 * limits.thickness;
        double total = 0;
        for(auto index : line.selected)
        {
            const double radius = .5 * (line.hits[index].face >= limits.secondFaceBase
                                            ? limits.secondThickness : limits.thickness);
            total += relaxed(previous + radius);
            previous = radius;
        }
        line.requiredMm = 1000 * (total + relaxed(previous + (limits.second - .5 * limits.thickness)));
    }
    else
        line.requiredMm = 1000 * (relaxed(limits.first) + relaxed(limits.second) +
                                  (line.selected.size() - 1) * relaxed(limits.thickness));
    line.slackMm = line.spanMm - line.requiredMm;
    return GapState::Measured;
}
}

GapLine measureGap(SurfaceView fabric, ContactPair pair, GapLimits limits, const Checkpoint& cancel)
{
    if (cancel) cancel();
    require(!fabric.triangles.empty() && fabric.triangles.size() % 3 == 0 &&
                fabric.positions.size() % 3 == 0,
            "Expected a triangulated sheet");
    for (double v : {limits.first, limits.second, limits.thickness})
        require(std::isfinite(v) && v > 0 && v < std::numeric_limits<double>::max() / 1.e6,
                "Invalid layer thickness or clearance");
    if(limits.secondFaceBase)
        require(limits.secondFaceBase < fabric.triangles.size() / 3 && limits.secondThickness > 0 &&
                    limits.secondThickness < std::numeric_limits<double>::max() / 1.e6 &&
                    limits.first >= .5 * limits.thickness && limits.second >= .5 * limits.thickness,
                "Invalid second layer thickness or boundary");
    const double length = std::sqrt(squared(pair.second - pair.first));
    require(std::isfinite(length), "Invalid gap endpoints");
    GapLine result;
    result.pair = pair;
    result.spanMm = 1000 * length;
    if (length <= depthEps)
    {
        result.state = GapState::Coincident;
        return result;
    }
    std::vector<GapHit> raw;
    for (std::size_t i = 0; i < fabric.triangles.size() / 3; ++i)
    {
        if (cancel && i % 4096 == 0) cancel();
        if (auto state = intersect(fabric, pair, length, i, raw))
        {
            result.state = *state;
            return result;
        }
    }
    if (cancel) cancel();
    result.state = analyze(result, raw, limits);
    if (result.state != GapState::Measured) result.hits.clear();
    return result;
}

ContactGap contactGap(const ContactFailure& record, std::size_t first, std::size_t second,
                      const Checkpoint& cancel)
{
    if (cancel) cancel();
    const auto count = record.bodies.size();
    require(first != second && first < count && second < count && count == record.measurements.size() &&
                count == record.colliderTriangles.size(),
            "Expected two distinct recorded colliders");
    auto endpoint = [&](std::size_t i) {
        const auto& measured = record.measurements[i];
        if(record.secondFaceBase && measured.target.firstFace >= record.secondFaceBase)
            return measured.required - .5 * record.secondThickness + .5 * record.thickness;
        return measured.required;
    };
    ContactGap output{{endpoint(first), endpoint(second), record.thickness, record.selfContact,
                       record.secondFaceBase, record.secondThickness},
                      {},
                      {}};
    auto read = [&](bool observed) {
        // Always resolve a tie in the same input order, independent of the UI order.
        const auto i = std::min(first, second), j = std::max(first, second);
        auto view = [&](std::size_t k) -> SurfaceView {
            const auto& b = record.bodies[k];
            return {observed ? b.observed : b.target, record.colliderTriangles[k]};
        };
        const auto a = view(i), b = view(j);
        IndexedSurface left(a);
        if (cancel) cancel();
        IndexedSurface right(b);
        if (cancel) cancel();
        auto clearance = left.distanceTo(right);
        auto pair = closestPoints(a, clearance.firstFace, b, clearance.secondFace);
        if (first != i)
        {
            std::swap(pair.first, pair.second);
            std::swap(clearance.firstFace, clearance.secondFace);
        }
        auto line = measureGap({record.fabric, record.triangles}, pair, output.limits, cancel);
        require(std::abs(line.spanMm - 1000 * clearance.distance) <= 1.e-7 + line.spanMm * 1.e-10,
                "Closest endpoints disagree with the measured gap");
        line.firstFace = clearance.firstFace;
        line.secondFace = clearance.secondFace;
        return line;
    };
    output.target = read(false);
    output.proxy = read(true);
    if (cancel) cancel();
    return output;
}
}

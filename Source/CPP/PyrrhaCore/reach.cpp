#include <pyrrha/reach.h>
#include "surface_tree.h"

#include <queue>

namespace pyrrha
{
using namespace geometry;

std::vector<double> driveAreas(SurfaceView rest, const Indices& fixed)
{
    if(rest.positions.size()%3 || rest.triangles.size()%3)
        throw std::invalid_argument("Invalid rest mesh for drive areas");
    std::vector<double> area(rest.positions.size()/3);
    for(std::size_t i = 0; i < rest.triangles.size(); i += 3)
    {
        const auto share = std::sqrt(Face(rest, i/3).norm2) / 6;
        for(unsigned k = 0; k < 3; ++k) area.at(rest.triangles[i+k]) += share;
    }
    for(auto v : fixed) area.at(v) = 0.;
    return area;
}

double ReachPaths::required(const Positions& rest, const std::array<double, 3>& target) const
{
    double result = 0;
    for (const auto& path : paths)
    {
        if (path.empty()) throw std::invalid_argument("No opposing fixed paths");
        result += std::sqrt(squared(point(rest, path.back()) - target));
    }
    return result;
}

ReachPaths restPaths(SurfaceView rest, const Indices& fixed, std::uint32_t vertex)
{
    const auto& p = rest.positions;
    const auto& t = rest.triangles;
    const auto n = p.size()/3;
    if (p.size()%3 || vertex >= n || t.size()%3 || t.empty())
        throw std::invalid_argument("Invalid rest mesh or grip vertex");
    std::vector<bool> pinned(n);
    for (auto i : fixed) pinned.at(i) = true;
    if (pinned[vertex]) throw std::invalid_argument("The grip vertex is fixed");
    std::vector<Indices> graph(n);
    for (std::size_t i = 0; i < t.size(); i += 3)
        for (int j = 0; j < 3; ++j)
        {
            auto a = t.at(i+j), b = t.at(i+(j+1)%3);
            graph.at(a).push_back(b);
            graph.at(b).push_back(a);
        }

    ReachPaths result;
    result.vertex = vertex;
    auto& d = result.distance;
    d.assign(n, std::numeric_limits<double>::infinity());
    d[vertex] = 0;
    Indices previous(n, vertex);
    using Item = std::pair<double, std::uint32_t>;
    std::priority_queue<Item, std::vector<Item>, std::greater<Item>> queue;
    queue.emplace(0., vertex);
    Indices anchors;
    while (!queue.empty())
    {
        const auto [cost, a] = queue.top();
        queue.pop();
        if (cost != d[a]) continue;
        if (pinned[a])
        {
            anchors.push_back(a);
            continue;
        }
        const auto x = point(p, a);
        for (auto b : graph[a])
        {
            const auto step = std::sqrt(squared(point(p, b)-x));
            if (step == 0) throw std::invalid_argument("Collapsed edge on grip surface");
            if (cost + step < d[b])
            {
                d[b] = cost + step;
                previous[b] = a;
                queue.emplace(d[b], b);
            }
        }
    }
    if (anchors.size() < 2) return result;
    auto path = [&](std::uint32_t end) {
        Indices ids;
        for (auto i = end; i != vertex; i = previous[i]) ids.push_back(i);
        ids.push_back(vertex);
        std::reverse(ids.begin(), ids.end());
        return ids;
    };
    // Keep both paths disjoint after the centre. In particular, two
    // adjacent fixed vertices on the same cuff are not two ends of a band.
    const auto center = point(p, vertex);
    const auto first = anchors.front();
    const auto a = point(p, first)-center;
    const auto left = path(first);
    for (auto last : anchors)
    {
        const auto b = point(p, last)-center;
        if (dot(a, b) >= 0) continue;
        const auto right = path(last);
        if (left[1] == right[1]) continue;
        result.paths[0] = left;
        result.paths[1] = right;
        result.length = d[first]+d[last];
        break;
    }
    return result;
}

std::vector<double> gripWeights(const ReachPaths& paths, const Indices& fixed, double radius, bool normalize)
{
    if (!(radius > 0 && std::isfinite(radius))) throw std::invalid_argument("Invalid grip radius");
    std::vector<double> weights(paths.distance.size());
    for (std::size_t i = 0; i < weights.size(); ++i)
    {
        const double u = paths.distance[i]/radius;
        if (u < 1) weights[i] = (1-u*u)*(1-u*u);
    }
    for (auto i : fixed) weights.at(i) = 0;
    if (normalize)
    {
        double sum = 0;
        for (double w : weights) sum += w;
        if (!(sum > 0)) throw std::invalid_argument("Empty grip patch");
        for (auto& w : weights) w /= sum;
    }
    return weights;
}
}

#include "shell_order.h"

#include <Eigen/OrderingMethods>
#include <algorithm>
#include <limits>
#include <stdexcept>

namespace pyrrha::physics
{
namespace
{
using List = std::vector<int>;
using Sparse = EquilibriumFactor::Sparse;
using Permutation = Eigen::PermutationMatrix<Eigen::Dynamic>;

struct Cut
{
    double cost = std::numeric_limits<double>::infinity();
    int axis = -1;
    int level = 0;
    bool upperSide = false;
};

// Nested dissection with approximate minimum degree ordering inside the
// leaves. A fold can make distant material points close in world space.
// Only edges of the matrix graph determine which vertices separate a cut.
class Dissection
{
    std::span<const Eigen::Vector3d> x;
    const Checkpoint& cancel;
    std::vector<List> neighbors;
    List rank;
    List result;

    void sortAlong(List& sorted, int axis)
    {
        std::sort(sorted.begin(),sorted.end(),[&](int a,int b) {
            if(x[a][axis] != x[b][axis]) return x[a][axis] < x[b][axis];
            return a < b;
        });
        for(int i = 0; i < int(sorted.size()); ++i) rank[sorted[i]] = i;
    }

    void measure(List& sorted, int axis, Cut& best)
    {
        sortAlong(sorted,axis);
        const int n = int(sorted.size());
        List below(n), above(n);
        // A vertex at i borders the other side exactly when the cut falls
        // between i and its extreme neighbor. Count these intervals by a
        // prefix sum, so each axis needs just one sweep after sorting.
        for(int i = 0; i < n; ++i)
        {
            int first = i, last = i;
            for(int u : neighbors[sorted[i]])
            {
                if(rank[u] < 0) continue;
                first = std::min(first,rank[u]);
                last = std::max(last,rank[u]);
            }
            ++below[i];
            --below[last];
            ++above[first];
            --above[i];
        }
        int left = 0, right = 0;
        for(int i = 0; i < n; ++i)
        {
            left += below[i];
            right += above[i];
            const bool upper = right < left;
            const int lowSize = i+1 - (upper ? 0 : left);
            const int highSize = n-i-1 - (upper ? right : 0);
            if(std::min(lowSize,highSize) < (n+3)/4) continue;
            const double cost = (std::min(left,right)+0.25) / (double(lowSize)*highSize);
            if(cost < best.cost) best = {cost,axis,i,upper};
        }
    }

    void split(const List& group)
    {
        if(group.size() < 64)
        {
            result.insert(result.end(),group.begin(),group.end());
            return;
        }
        if(cancel && group.size() > 1024) cancel();
        Cut cut;
        List sorted = group;
        for(int axis = 0; axis < 3; ++axis) measure(sorted,axis,cut);
        if(cut.axis < 0)
        {
            for(int v : group) rank[v] = -1;
            result.insert(result.end(),group.begin(),group.end());
            return;
        }
        if(cut.axis != 2) sortAlong(sorted,cut.axis);
        List low, high, separator;
        for(int v : group)
        {
            const bool upper = rank[v] > cut.level;
            const bool border = upper == cut.upperSide
                && std::any_of(neighbors[v].begin(),neighbors[v].end(),[&](int u) {
                    return rank[u] >= 0 && (rank[u] > cut.level) != upper;
                });
            if(border) separator.push_back(v);
            else if(upper) high.push_back(v);
            else low.push_back(v);
        }
        for(int v : group) rank[v] = -1;
        split(low);
        split(high);
        result.insert(result.end(),separator.begin(),separator.end());
    }

public:
    Dissection(std::span<const Eigen::Vector3d> position, const Checkpoint& check)
        : x(position), cancel(check), neighbors(x.size()), rank(x.size(),-1) {}

    void apply(const Sparse& upper, Permutation& order)
    {
        const int n = int(x.size());
        for(int v = 0; v < n; ++v)
        {
            // At most one graph edge for a pair of 3x3 blocks.
            for(int j = 3*v; j < 3*v+3; ++j)
                for(Sparse::InnerIterator it(upper,j); it; ++it)
                {
                    if(it.row() > j) continue;
                    if(!std::isfinite(it.value()))
                        throw std::invalid_argument("Sag-free: invalid equilibrium coefficient");
                    const int u = int(it.row())/3;
                    if(u == v || rank[u] == v) continue;
                    rank[u] = v;
                    neighbors[u].push_back(v);
                    neighbors[v].push_back(u);
                }
        }
        std::fill(rank.begin(),rank.end(),-1);
        List vertices;
        vertices.reserve(n);
        for(int i = 0; i < 3*n; ++i)
            if(order.indices()[i]%3 == 0) vertices.push_back(order.indices()[i]/3);
        result.reserve(n);
        split(vertices);
        for(int i = 0; i < n; ++i)
            for(int k = 0; k < 3; ++k) order.indices()[3*i+k] = 3*result[i]+k;
    }
};
}

Permutation shellOrder(const Sparse& upper, std::span<const Eigen::Vector3d> position,
                       const Checkpoint& cancel)
{
    if(upper.rows() != upper.cols() || !upper.rows() || upper.rows()%3
       || position.size() != std::size_t(upper.rows()/3))
        throw std::invalid_argument("Sag-free: inconsistent equilibrium dimensions");
    for(const auto& p : position)
        if(!p.allFinite()) throw std::invalid_argument("Sag-free: invalid vertex position");
    Permutation order;
    Eigen::AMDOrdering<int> amd;
    amd(upper.selfadjointView<Eigen::Upper>(),order);
    if(cancel) cancel();
    Dissection(position,cancel).apply(upper,order);
    return order;
}
}

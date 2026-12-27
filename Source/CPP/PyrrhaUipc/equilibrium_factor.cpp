#include "equilibrium_factor.h"
#include "parallel.h"
#include "shell_order.h"

#include <Eigen/Cholesky>
#include <algorithm>
#include <atomic>
#include <future>
#include <limits>
#include <numeric>
#include <stdexcept>
#include <thread>

namespace pyrrha::physics
{
using Eigen::Lower;
using Eigen::Upper;
using Eigen::MatrixXd;
using Eigen::VectorXd;

void EquilibriumFactor::compute(const Sparse& upper, std::span<const Eigen::Vector3d> position,
                                const Checkpoint& cancel, const FitProgress& progress)
{
    ready = false;
    order = shellOrder(upper,position,cancel);
    Sparse lower;
    lower.selfadjointView<Lower>() = upper.selfadjointView<Upper>().twistedBy(order.inverse());
    if(cancel) cancel();
    analyze(lower,cancel);
    factor(lower,cancel,progress);
    if(!levels.empty()) planSolves();
    ready = true;
}

void EquilibriumFactor::analyze(const Sparse& lower, const Checkpoint& cancel)
{
    fronts.clear();
    levels.clear();
    updateStart.clear();
    rowStart.clear();
    rowUpdates.clear();
    workspace = 0;
    const int count = int(lower.cols());
    std::vector<std::vector<int>> children(count);
    std::vector<int> stamp(count,-1), rows;
    for(int j = 0; j < count; ++j)
    {
        if(j%8192 == 0 && cancel) cancel();
        // The sparsity of a column consists of its original entries and
        // all remaining rows of child fronts that update this column.
        rows.clear();
        auto include = [&](int row) {
            if(row > j && stamp[row] != j)
            {
                stamp[row] = j;
                rows.push_back(row);
            }
        };
        for(Sparse::InnerIterator it(lower,j); it; ++it) include(int(it.row()));
        for(int child : children[j])
            for(int row : fronts[child].remaining) include(row);
        std::sort(rows.begin(),rows.end());

        // Merge successive columns in a chain. Short panels can take a
        // few extra structural zeros in exchange for dense block solves.
        bool merge = false;
        if(children[j].size() == 1 && children[j].front() == int(fronts.size())-1)
        {
            const auto& prev = fronts.back();
            const int extra = int(rows.size()) + 1 - int(prev.remaining.size());
            merge = extra == 0 || (extra <= 4 && prev.width < 24);
        }
        if(merge) ++fronts.back().width;
        else fronts.push_back({j,1,{},std::move(children[j]),{}});
        fronts.back().remaining.assign(rows.begin(),rows.end());
        if(!rows.empty()) children[rows.front()].push_back(int(fronts.size())-1);
        workspace = std::max(workspace,int(rows.size()));
    }
}

double EquilibriumFactor::Front::cost() const
{
    // Approximate arithmetic work for the dense Cholesky, triangular solve
    // and trailing symmetric update. Column count understates the last cuts.
    const double w = width, n = double(remaining.size());
    return w*(w*w/3 + w*n + n*n);
}

void EquilibriumFactor::eliminate(const Sparse& a, int id, std::vector<int>& slot,
                                  std::vector<VectorXd>& updates)
{
    auto& node = fronts[id];
    const int w = node.width, n = int(node.remaining.size()), dim = w+n;
    for(int i = 0; i < w; ++i) slot[node.start+i] = i;
    for(int i = 0; i < n; ++i) slot[node.remaining[i]] = w+i;
    MatrixXd f = MatrixXd::Zero(dim,dim);
    for(int j = 0; j < w; ++j)
        for(Sparse::InnerIterator it(a,node.start+j); it; ++it)
            f(slot[it.row()],j) = it.value();

    // Each child contributes its Schur complement exactly once.
    // Sorted global row IDs preserve the lower triangle during scatter.
    for(int child : node.children)
    {
        const auto& rows = fronts[child].remaining;
        auto& update = updates[child];
        Eigen::Index offset = 0;
        for(int j = 0; j < int(rows.size()); ++j)
        {
            double* column = f.col(slot[rows[j]]).data();
            for(int i = j; i < int(rows.size()); ++i)
                column[slot[rows[i]]] += update[offset++];
        }
        update.resize(0);
    }

    auto diagonal = f.topLeftCorner(w,w);
    Eigen::LLT<decltype(diagonal)> decomp(diagonal);
    if(decomp.info() != Eigen::Success)
        throw std::runtime_error("Sag-free: singular shell equilibrium system");
    if(n)
    {
        auto cross = f.bottomLeftCorner(n,w);
        diagonal.transpose().triangularView<Upper>().solveInPlace<Eigen::OnTheRight>(cross);
        auto trailing = f.bottomRightCorner(n,n);
        trailing.selfadjointView<Lower>().rankUpdate(cross,-1.);
        auto& update = updates[id];
        update.resize(Eigen::Index(n)*(n+1)/2);
        Eigen::Index offset = 0;
        for(int j = 0; j < n; ++j)
        {
            update.segment(offset,n-j) = trailing.col(j).tail(n-j);
            offset += n-j;
        }
    }
    node.panel = f.leftCols(w);
}

void EquilibriumFactor::factor(const Sparse& a, const Checkpoint& cancel, const FitProgress& progress)
{
    // Several sibling updates can coexist. Keep only their lower triangles,
    // packed by column in the same order used by the parent below.
    std::vector<VectorXd> updates(fronts.size());

    if(a.rows() < 10000)
    {
        std::vector<int> slot(a.rows());
        for(int i = 0; i < int(fronts.size()); ++i)
        {
            const auto& node = fronts[i];
            if(cancel && (i%256 == 0 || node.width + node.remaining.size() > 480)) cancel();
            eliminate(a,i,slot,updates);
        }
        return;
    }

    // Each update has exactly one parent. Fronts at equal depth are
    // independent, and each parent still accumulates its children in order.
    std::vector<std::size_t> depth(fronts.size());
    double total = 0, done = 0;
    for(int i = int(fronts.size())-1; i >= 0; --i)
    {
        total += fronts[i].cost();
        if(depth[i] == levels.size()) levels.emplace_back();
        levels[depth[i]].push_back(i);
        for(int child : fronts[i].children) depth[child] = depth[i]+1;
    }
    // Limit simultaneous dense workspaces. Only the caller runs callbacks.
    const auto lanes = std::clamp(std::thread::hardware_concurrency(),1u,8u);
    std::vector<std::vector<int>> slots(lanes, std::vector<int>(a.rows()));
    int last = 0;
    for(auto it = levels.rbegin(); it != levels.rend(); ++it)
    {
        if(cancel) cancel();
        auto& level = *it;
        std::sort(level.begin(),level.end(),[&](int i, int j) {
            return fronts[i].cost() > fronts[j].cost();
        });
        std::atomic<std::size_t> next{0};
        auto work = [&](unsigned lane) {
            for(auto i = next++; i < level.size(); i = next++)
                eliminate(a,level[i],slots[lane],updates);
        };
        std::vector<std::future<void>> tasks;
        for(unsigned lane = 1; lane < std::min<std::size_t>(lanes,level.size()); ++lane)
            tasks.push_back(std::async(std::launch::async,work,lane));
        work(0);
        for(auto& task : tasks) task.get();
        for(int id : level) done += fronts[id].cost();
        const int percent = it+1 == levels.rend() ? 100 : std::min(99,int(100*done/total));
        if(progress && percent > last)
        {
            progress(FitStage::factorize,percent,100);
            if(cancel) cancel();
            last = percent;
        }
    }
}

void EquilibriumFactor::planSolves()
{
    // Independent fronts may contribute to the same ancestor row. Give
    // each front a private slice and gather at the destination in the
    // original elimination order, never in thread completion order.
    updateStart.reserve(fronts.size());
    Eigen::Index count = 0;
    for(const auto& node : fronts)
    {
        updateStart.push_back(count);
        count += node.remaining.size();
    }
    if(count > std::numeric_limits<int>::max())
    {
        levels.clear(); // The serial path does not need a flat update index.
        return;
    }
    rowStart.assign(order.size()+1,0);
    for(const auto& node : fronts)
        for(int row : node.remaining) ++rowStart[row+1];
    std::partial_sum(rowStart.begin(),rowStart.end(),rowStart.begin());
    rowUpdates.resize(count);
    auto cursor = rowStart;
    int index = 0;
    for(const auto& node : fronts)
        for(int row : node.remaining) rowUpdates[cursor[row]++] = index++;
}

void EquilibriumFactor::solveLevels(VectorXd& y) const
{
    VectorXd updates(rowUpdates.size());
    for(auto it = levels.rbegin(); it != levels.rend(); ++it)
        forIndependent(*it,[&](int id) {
            const auto& node = fronts[id];
            for(int row = node.start; row < node.start+node.width; ++row)
                for(auto k = rowStart[row]; k < rowStart[row+1]; ++k)
                    y[row] -= updates[rowUpdates[k]];
            auto x = y.segment(node.start,node.width);
            node.panel.topRows(node.width).triangularView<Lower>().solveInPlace(x);
            int n = int(node.remaining.size());
            if(n) updates.segment(updateStart[id],n).noalias() = node.panel.bottomRows(n)*x;
        });

    // On the way back all ancestor solutions are available. The same
    // private slices now serve as workspaces for the transposed products.
    for(const auto& level : levels)
        forIndependent(level,[&](int id) {
            const auto& node = fronts[id];
            auto x = y.segment(node.start,node.width);
            int n = int(node.remaining.size());
            if(n)
            {
                auto work = updates.segment(updateStart[id],n);
                for(int i = 0; i < n; ++i) work[i] = y[node.remaining[i]];
                x.noalias() -= node.panel.bottomRows(n).transpose()*work;
            }
            node.panel.topRows(node.width).transpose().triangularView<Upper>().solveInPlace(x);
        });
}

VectorXd EquilibriumFactor::solve(const VectorXd& load) const
{
    if(!ready) throw std::logic_error("Sag-free: incomplete equilibrium factorization");
    if(load.size() != order.size())
        throw std::invalid_argument("Sag-free: invalid equilibrium load size");
    VectorXd y = order.inverse()*load;
    if(!levels.empty())
    {
        solveLevels(y);
        return order*y;
    }
    VectorXd work(workspace);
    for(const auto& node : fronts)
    {
        auto x = y.segment(node.start,node.width);
        node.panel.topRows(node.width).triangularView<Lower>().solveInPlace(x);
        int n = int(node.remaining.size());
        if(n)
        {
            work.head(n).noalias() = node.panel.bottomRows(n)*x;
            for(int i = 0; i < n; ++i) y[node.remaining[i]] -= work[i];
        }
    }
    for(auto it = fronts.rbegin(); it != fronts.rend(); ++it)
    {
        auto x = y.segment(it->start,it->width);
        int n = int(it->remaining.size());
        if(n)
        {
            for(int i = 0; i < n; ++i) work[i] = y[it->remaining[i]];
            x.noalias() -= it->panel.bottomRows(n).transpose()*work.head(n);
        }
        it->panel.topRows(it->width).transpose().triangularView<Upper>().solveInPlace(x);
    }
    return order*y;
}
}

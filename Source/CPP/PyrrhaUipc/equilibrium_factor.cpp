#include "equilibrium_factor.h"
#include "shell_order.h"

#include <Eigen/Cholesky>
#include <algorithm>
#include <stdexcept>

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
    ready = true;
}

void EquilibriumFactor::analyze(const Sparse& lower, const Checkpoint& cancel)
{
    fronts.clear();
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

void EquilibriumFactor::factor(const Sparse& a, const Checkpoint& cancel, const FitProgress& progress)
{
    std::vector<int> slot(a.rows());
    std::vector<MatrixXd> updates(fronts.size());
    double total = 0, done = 0;
    for(const auto& f : fronts) total += f.cost();
    int last = 0;
    for(std::size_t id = 0; id < fronts.size(); ++id)
    {
        auto& node = fronts[id];
        const int w = node.width, n = int(node.remaining.size()), dim = w+n;
        if(cancel && (id%256 == 0 || dim > 480)) cancel();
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
            for(int j = 0; j < int(rows.size()); ++j)
            {
                double* column = f.col(slot[rows[j]]).data();
                for(int i = j; i < int(rows.size()); ++i)
                    column[slot[rows[i]]] += update(i,j);
            }
            update.resize(0,0);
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
            updates[id] = trailing;
        }
        node.panel = f.leftCols(w);
        done += node.cost();
        const int percent = id+1 == fronts.size() ? 100 : std::min(99,int(100*done/total));
        if(progress && percent > last && a.rows() >= 10000)
        {
            progress(FitStage::factorize,percent,100);
            if(cancel) cancel();
            last = percent;
        }
    }
}

VectorXd EquilibriumFactor::solve(const VectorXd& load) const
{
    if(!ready) throw std::logic_error("Sag-free: incomplete equilibrium factorization");
    if(load.size() != order.size())
        throw std::invalid_argument("Sag-free: invalid equilibrium load size");
    VectorXd y = order.inverse()*load, work(workspace);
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

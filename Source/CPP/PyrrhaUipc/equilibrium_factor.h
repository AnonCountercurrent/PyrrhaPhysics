#pragma once
#include "simulate.h"
#include <Eigen/SparseCore>
#include <span>

namespace pyrrha::physics
{
// A single factorization for all the load projections of one fit. Three
// consecutive rows describe one free vertex. Only the upper triangle is read.
class EquilibriumFactor
{
public:
    using Sparse = Eigen::SparseMatrix<double>;

    void compute(const Sparse& upper, std::span<const Eigen::Vector3d> position,
                 const Checkpoint& cancel, const FitProgress& progress);
    Eigen::VectorXd solve(const Eigen::VectorXd& load) const;

private:
    struct Front
    {
        int start, width;
        std::vector<int> remaining, children;
        Eigen::MatrixXd panel;
        double cost() const;
    };

    void analyze(const Sparse& lower, const Checkpoint&);
    void factor(const Sparse& lower, const Checkpoint&, const FitProgress&);
    void eliminate(const Sparse& lower, int id, std::vector<int>& slot,
                   std::vector<Eigen::VectorXd>& updates);
    void planSolves();
    void solveLevels(Eigen::VectorXd& y) const;

    Eigen::PermutationMatrix<Eigen::Dynamic> order;
    std::vector<Front> fronts;
    std::vector<std::vector<int>> levels;
    std::vector<Eigen::Index> updateStart, rowStart;
    std::vector<int> rowUpdates;
    int workspace = 0;
    bool ready = false;
};
}

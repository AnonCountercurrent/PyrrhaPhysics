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

    Eigen::PermutationMatrix<Eigen::Dynamic> order;
    std::vector<Front> fronts;
    int workspace = 0;
    bool ready = false;
};
}

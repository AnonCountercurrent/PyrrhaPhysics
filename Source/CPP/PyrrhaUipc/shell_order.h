#pragma once
#include "equilibrium_factor.h"

namespace pyrrha::physics
{
// Dissect a shell using the sparsity of the actual free-vertex equations.
// Positions guide the cuts. The order does not drop any matrix entries.
Eigen::PermutationMatrix<Eigen::Dynamic> shellOrder(
    const EquilibriumFactor::Sparse& upper, std::span<const Eigen::Vector3d> position,
    const Checkpoint& cancel);
}

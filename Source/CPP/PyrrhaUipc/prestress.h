#pragma once

#include "simulate.h"

#include <Eigen/Core>
#include <array>
#include <span>

namespace pyrrha::physics
{
// Intrinsic initial membrane stress and hinge moments. There are no world
// space targets here. The gradient follows the current material frame.
class Prestress
{
public:
    using Point = Eigen::Vector3d;
    using Vector = std::vector<Point>;

    static Prestress fit(const Sheet&, const std::vector<Body>&, double gravityY,
                         const fs::path& directory, const Checkpoint& cancel,
                         const DriveField& initialGoals = {}, const std::string& inputHash = {},
                         const FitProgress& progress = {});
    void forces(std::span<const Point> position, std::span<Point> force) const;
    double energy(std::span<const Point> position) const;

    // Assign each output vertex to a single writer, keeping edge order.
    void groupForces(std::vector<int> owner);

    struct Quadratic
    {
        int i, j;
        double weight;
    };
    // Transfer the convex squared-edge terms to the implicit solver. After
    // extraction forces() and energy() evaluate only the explicit remainder.
    std::vector<Quadratic> takeConvexTerms();

private:
    struct Edge
    {
        int i, j;
        int k, l; // wings, l < 0 for a boundary edge
        double stress, moment;
    };
    std::size_t vertices = 0;
    std::vector<Edge> edges;
    struct ForceGroup
    {
        int id;
        std::vector<std::size_t> edges;
    };
    std::vector<int> writer;
    std::vector<ForceGroup> groups;
};
}

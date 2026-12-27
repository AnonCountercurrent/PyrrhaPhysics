#pragma once

#include "prestress.h"

namespace pyrrha::physics
{
struct Support
{
    struct Candidate { int vertex, body; Prestress::Point normal; };
    std::vector<Candidate> normals;
    Prestress::Vector load;
    std::vector<double> mass;
    std::vector<Prestress::Point> reactions;
    std::size_t components = 0;
    std::size_t candidates = 0;
    std::size_t contacts = 0;
    double residual = 0;
};

// Balance rigid modes per connected component using non-negative normal
// pressure and explicitly declared fixed vertices. These ideal reactions
// are used only during fitting. IPC supplies the actual forces in motion.
Support supportFor(const Sheet&, const std::vector<Body>&,
                   double gravityY, const Checkpoint& cancel, const DriveField& initialGoals);
}

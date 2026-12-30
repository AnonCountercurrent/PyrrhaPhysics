#pragma once

#include "simulate.h"
#include <pyrrha/clearance.h>
#include <fstream>

namespace pyrrha::backend
{
class Contacts
{
    const Job& job;
    const physics::Sheet& cloth;
    std::ofstream csv;
    const bool captureFailure;
    std::vector<physics::Body> entries;
    std::vector<std::size_t> offsets;
    std::optional<ContactSurface> garment;
    std::vector<IndexedSurface> colliders;
    Positions current;
    int stepIndex = -1;

    Positions target(std::size_t index, int step);
    std::string location(std::size_t index, int step) const;
    void prepare(const Checkpoint& cancel);

public:
    Contacts(const Job& job, const physics::Sheet& cloth, const fs::path& diagnostics,
             const Checkpoint& cancel);
    Contacts(const Contacts&) = delete;
    Contacts& operator=(const Contacts&) = delete;
    const std::vector<physics::Body>& bodies() const { return entries; }
    void verify(int step, const Positions& fabric, const std::vector<ContactFrame>& bodies);
};
}

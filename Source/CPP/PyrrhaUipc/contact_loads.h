#pragma once

#include "prestress.h"
#include <uipc/core/world.h>
#include <fstream>

namespace pyrrha::physics
{
// Half-open ranges of global vertex indices reported by the running engine.
// Element zero is the garment. Remaining elements follow the manifest order.
struct VertexRange { int start, count; };

class ContactLoads
{
    std::ofstream summary, detail;
    std::vector<VertexRange> ranges;
    double scale;
    int last;
public:
    ContactLoads(const fs::path& directory, std::vector<VertexRange> ranges, double dt, int lastStep);
    void sample(uipc::core::World&, int step, std::span<const Prestress::Point> points,
#ifdef PYRRHA_CLOTH_STUDY
                const Prestress::Point& center, ContactObserver* observer);
#else
                const Prestress::Point& center);
#endif
};
}

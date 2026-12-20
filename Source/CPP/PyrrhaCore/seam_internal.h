#pragma once

#include <pyrrha/material_raster.h>

namespace pyrrha
{
// One low-mesh side in face-corner order, opposite the given corner.
// Include open borders to detect multiple crossings of a short segment.
struct BorderSide
{
    std::uint32_t face, opposite;
    bool cut;
};

std::vector<SeamSample> traceSeams(const MaterialRaster& raster, UvLayout layout,
                                   const std::vector<BorderSide>& sides, const Checkpoint& check);
}

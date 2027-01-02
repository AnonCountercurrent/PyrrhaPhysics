#pragma once

#include <pyrrha/contact_gap.h>

namespace pyrrha
{
// Two already validated rest surfaces. Order is requested explicitly.
// The global start clearance and its decision stay with inspectLayerStart.
struct OrderSurface
{
    std::string id;
    SurfaceView mesh;
    double thickness;
};

// One local region in world mm, with a direction, optional in-plane
// reference, half length and offset. Return all five finite line reports.
std::string inspectLayerOrder(const OrderSurface& inner, const OrderSurface& outer,
                              const std::string& parameters, const Checkpoint& cancel={});
}

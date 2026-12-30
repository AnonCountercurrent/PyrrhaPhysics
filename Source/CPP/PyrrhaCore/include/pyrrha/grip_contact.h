#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
// A positive side means the nearest point on the body lies on the positive
// side of the garment vertex normal. Zero includes tied or grazing directions.
struct GripGap
{
    double margin = 0; // metres after both contact radii
    std::size_t face = 0;
    int side = 0;
};

struct GripSample
{
    std::uint32_t vertex;
    GripGap target, proxy;
    bool selected;
};

struct GripContact
{
    std::vector<GripSample> samples; // Non-fixed, originally painted vertices
    std::vector<double> weights;     // Empty when the request is infeasible
    double original = 0;
    double retained = 0;            // Before optional redistribution
    std::size_t selected = 0;
};

// Restrict a painted patch to the solved proxy at one stored pose. The
// animated target is measured independently and never used to trim weights.
GripContact gripContact(SurfaceView cloth, const Indices& fixed, const std::vector<double>& paint,
                        const ContactFrame& body, const Indices& triangles,
                        double radii, double limit, int side, bool preserve,
                        const Checkpoint& check = {});
}

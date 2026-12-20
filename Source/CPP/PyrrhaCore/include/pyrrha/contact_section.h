#pragma once

#include <pyrrha/contact_failure.h>

namespace pyrrha
{
enum class ContactFocus
{
    Target,
    Proxy,
    Tracking
};
using Point3d = std::array<double, 3>;
using Point2d = std::array<double, 2>;

struct ContactPair
{
    Point3d first, second; // World metres. Cloth -> collider, or target -> proxy.
};

struct SectionLine
{
    enum class Kind
    {
        Cut,
        Tangent,
        Edge,
        Coplanar
    };
    std::size_t face;
    Kind kind;
    Point2d first, second; // millimetres relative to the section centre
};

struct ContactSection
{
    ContactPair pair;
    Point3d center, horizontal, vertical, normal;
    double distanceMm, radiusMm;
    // Cloth, then target and observed for each body in original order.
    std::vector<std::vector<SectionLine>> surfaces;
};

// Query only the two *specified* faces. One witness is returned on ties.
ContactPair closestPoints(SurfaceView first, std::size_t firstFace, SurfaceView second,
                          std::size_t secondFace);

// Slice the original, verified triangles by a plane containing the selected witness.
// The vertical axis points from the first point towards the second, when distinct.
ContactSection contactSection(const ContactFailure& record, std::size_t body, ContactFocus focus,
                              int angleDegrees, double radiusMm, const Checkpoint& cancel = {});
}

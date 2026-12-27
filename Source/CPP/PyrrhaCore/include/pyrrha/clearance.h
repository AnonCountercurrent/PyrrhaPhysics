#pragma once

#include <pyrrha/job.h>

#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <memory>

namespace pyrrha
{
struct SurfaceView
{
    const Positions& positions;
    const Indices& triangles;
};

struct Clearance
{
    double distance = std::numeric_limits<double>::infinity();
    std::size_t firstFace = 0;
    std::size_t secondFace = 0;
};

// Disjoint triangle pairs within the self-contact search band. Adjacent
// triangles are handled separately by the local resolution check.
struct SelfClearance
{
    double thickness = 0;
    double range = 0;
    std::size_t pairs = 0;
    std::size_t conflicts = 0;
    Clearance closest; // infinity if the band is empty
    void requireClear() const;
};

// A fixed triangle topology with replaceable coordinates. Construction copies
// the indices and builds spatial partitions. Refit keeps the partitions and
// recomputes every bound. A failed refit disables queries until a valid one.
class IndexedSurface
{
public:
    explicit IndexedSurface(SurfaceView surface);
    ~IndexedSurface();
    IndexedSurface(IndexedSurface&&) noexcept;
    IndexedSurface& operator=(IndexedSurface&&) noexcept;
    void refit(const Positions& positions);
    Clearance distanceTo(const IndexedSurface& other) const;
    SelfClearance selfClearance(double thickness, double activation) const;

private:
    struct State;
    std::unique_ptr<State> state;
};

// Static placement uses the exact sum of the radii. The running solver's
// residual tolerance is not used to accept an initially touching pair.
struct InitialContact
{
    Clearance closest;
    double required;
    bool clear() const { return std::isfinite(closest.distance) && closest.distance > required; }
};

InitialContact initialContact(const IndexedSurface& cloth, const IndexedSurface& body,
                              double clothRadius, double bodyRadius);

struct PinClearance
{
    double distance = std::numeric_limits<double>::infinity();
    std::size_t vertex = 0;
    std::size_t face = 0;
};

struct TrackingError
{
    double distance = 0;
    std::size_t vertex = 0;
};

// Unsigned 3D distance at one instant. Intersection returns zero. Does not
// determine inside/outside, thickness or crossings between sampled instants.
Clearance surfaceDistance(SurfaceView first, SurfaceView second);
PinClearance pinDistance(const Positions& cloth, const Indices& pins, SurfaceView surface);
// Test a world-fixed point against linearly interpolated vertices. Return
// the conflicting pin and face, including unresolved near-contact intervals.
std::optional<PinClearance> sweptPinConflict(const Positions& cloth, const Indices& pins,
                                             const Positions& previous, SurfaceView current,
                                             double clearance);
TrackingError trackingError(const Positions& observed, const Positions& target);
}

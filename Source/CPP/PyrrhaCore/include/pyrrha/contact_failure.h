#pragma once

#include <pyrrha/clearance.h>

namespace pyrrha
{
inline constexpr double contactTrackingLimit = .0005; // m
inline constexpr double contactTolerance = .000001;

struct ContactMeasurement
{
    TrackingError tracking;
    Clearance target, proxy;
    double required;
    double proxyRequired = 0; // Zero inherits the target requirement for older records and fixtures.

    double forProxy() const { return proxyRequired > 0 ? proxyRequired : required; }

    bool missed() const { return tracking.distance > contactTrackingLimit; }
    bool failed() const
    {
        return missed() || target.distance < required - contactTolerance ||
               proxy.distance < forProxy() - contactTolerance;
    }
};

std::string contactError(const Job& job, int step, std::size_t index,
                         const ContactMeasurement& measurement);

// Called only for the rejected sample of an unpublished job. Failure to write
// diagnostic data must not change the primary error reported by the solver.
bool saveContactFailure(const Job& job, int step, std::size_t index, const Positions& fabric,
                        const std::vector<ContactFrame>& bodies, const std::string& error) noexcept;

struct ContactFailure
{
    std::string report; // canonical UTF-8 JSON, recomputed from the sample
    std::string digest; // SHA-256 of the binary record excluding its footer
    Positions fabric;
    std::vector<ContactFrame> bodies;
    // Retain verified index streams and measurements for optional geometric inspection.
    Indices triangles;
    std::vector<Indices> colliderTriangles;
    std::vector<ContactMeasurement> measurements;
    // Taken only from the verified input job, outside the version 1 recording.
    double thickness = 0;
    bool selfContact = false;
    std::size_t secondFaceBase = 0;
    double secondThickness = 0;
};

// Loads and validates the original job and terminal status as well as the
// diagnostic. No output manifest, cache reader or partial stream is involved.
ContactFailure readContactFailure(const fs::path& manifest, const Checkpoint& cancel = {});
}

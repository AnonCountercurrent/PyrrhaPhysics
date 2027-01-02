#pragma once

#include <pyrrha/job.h>

#include <array>
#include <memory>

namespace pyrrha
{
// Metres. A band is a geometric test only. There is no inferred force here.
struct GripReading
{
    std::size_t face{}, targetFace{};
    std::array<double, 3> barycentric{};
    double gap{}, targetGap{};
    bool ambiguous = false, targetAmbiguous = false;
    int side{};
    std::optional<double> normal, tangent;
    const char* status = "away";
    unsigned segment = 0; // zero outside a usable segment
    struct Motion
    {
        std::array<double, 2> increment{}, net{};
        double path{};
    };
    std::optional<Motion> motion; // only at the end of a measured interval
};

// Feed adjacent, equally spaced observations of a single collider. Start a
// new tracker after missing observations. Only one previous patch is kept.
class GripTrack
{
public:
    GripTrack(Indices vertices, Indices triangles, double radii, double band);
    ~GripTrack();
    std::vector<GripReading> observe(const Positions& cloth, const ContactFrame& body,
                                     const Checkpoint& check = {});
private:
    struct State;
    std::unique_ptr<State> state;
};
}

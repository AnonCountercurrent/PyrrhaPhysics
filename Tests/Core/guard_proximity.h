#pragma once

#include "pose_proximity_internal.h"
#include <chrono>
#include <nlohmann/json.hpp>

namespace fixture
{
using namespace pyrrha::fitting::guard;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
struct Timing : Strategy
{
    Proximity cache;
    bool bounded = false;
    Phase previous = Phase::Done;
    Clock::time_point last;
    std::array<double, 6> totals{};
    std::size_t calls = 0, peak = 0, planes = 0;
    void enter(Phase stage) override
    {
        auto now = Clock::now();
        if (previous != Phase::Done)
            totals[static_cast<unsigned>(previous)] += std::chrono::duration<double>(now - last).count();
        previous = stage;
        last = now;
    }
    std::vector<Plane> find(const Topology& mesh, const Positions& positions,
                            const std::vector<SurfaceTree>& bodies, double gap,
                            const Checkpoint& check) override
    {
        auto found = bounded ? cache(mesh, positions, bodies, gap, check)
                             : contacts(mesh, positions, bodies, gap, check);
        ++calls;
        peak = std::max(peak, found.size());
        planes += found.size();
        return found;
    }
    Json summary() const
    {
        return {{"initial", totals[0]},
                {"near", totals[1]},
                {"direction", totals[2]},
                {"project", totals[3]},
                {"accept", totals[4]},
                {"final", totals[5]},
                {"calls", calls},
                {"refresh", cache.refresh},
                {"visited", cache.visited},
                {"culled", cache.skipped},
                {"exact", cache.exact},
                {"active", cache.active},
                {"peakPairs", cache.peakPairs},
                {"maxPlanes", peak},
                {"planes", planes}};
    }
};

}

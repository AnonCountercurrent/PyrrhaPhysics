#pragma once

#include <maya/MObject.h>
#include <nlohmann/json.hpp>
#include <vector>

namespace pyrrha::maya
{
// Follow the geometry wires of a managed output once. Query its actual
// playback clock in the same timed context as the mesh on every sample.
class DisplayPlayback
{
    int surface;
    MObject cache, wrap;
    std::vector<MObject> holds;

public:
    DisplayPlayback(MObject shape, int surface);
    void describe(nlohmann::json& row) const;
};
}

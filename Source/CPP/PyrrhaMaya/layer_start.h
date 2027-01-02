#pragma once

#include "input.h"

#include <nlohmann/json.hpp>

namespace pyrrha::maya
{
// Maya-only data. The asynchronous query takes just the two numerical
// surfaces after sampling and validating against a checked start.
struct StartGarment
{
    Job job;
    Network nodes;
    Positions points;
    std::vector<MObject> colliders;
    nlohmann::json info;

    explicit StartGarment(const MString& name);
    void readSettings(std::uint32_t peerVertices);
    void sample(bool validate);
};

struct CheckedPair
{
    StartGarment a,b;
    std::vector<Positions> targets;

    CheckedPair(const MString& first, const MString& second, bool validate);
    std::string stamp() const;
};

void* layerOrderCommand();
void closeLayerOrder();
}

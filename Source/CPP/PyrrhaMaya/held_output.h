#pragma once

#include "input.h"

namespace pyrrha::maya
{
class SequenceWatch;

// The original output remains the source of cache and bind-input checks.
class HeldOutput
{
    MObject node;
    std::string approved;
    std::vector<MObject> comparisons;
public:
    MObject result;
    MObject source(MObject chosen);
    std::string open(const Network& target, const MObject& wrap, int first, int last);
    void watch(SequenceWatch& watch) const;
    void verify(int frame) const;
    MPlug driver() const;
};
}

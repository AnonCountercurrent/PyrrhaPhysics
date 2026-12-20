#pragma once

#include "input.h"

namespace pyrrha::maya
{
class SequenceWatch;

std::string identity(const MObject& node);

struct Mounted
{
    fs::path manifest;
    fs::file_time_type stamp, samples;
    Result result;

    void read(const Network& n, bool preview);
    void verify(const Network& n) const;
    void verifyFrame(const Network& n, double frame) const;
};

void watchOutput(SequenceWatch& watch, const Network& driver,
                 const Network& receiver, const MObject& wrap);
}

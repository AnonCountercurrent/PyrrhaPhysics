#pragma once

#include "input.h"

namespace pyrrha::maya
{
class SequenceWatch;

std::string identity(const MObject& node);

// Source times are exact cache grid points. A zero weight reads only the first.
struct CacheSample
{
    double first = 0., second = 0., weight = 0.;
    Positions read(const Result& result) const;
};

CacheSample cacheSample(const Result& result, double time, bool interpolate);

struct Mounted
{
    fs::path manifest;
    fs::file_time_type stamp, samples;
    Result result;

    void read(const Network& n, bool preview);
    void verify(const Network& n) const;
    CacheSample verifyFrame(const Network& n, double frame) const;
};

void watchOutput(SequenceWatch& watch, const Network& driver,
                 const Network& receiver, const MObject& wrap);
}

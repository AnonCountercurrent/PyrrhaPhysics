#pragma once

#include <pyrrha/job.h>
#include <deque>

namespace pyrrha
{
// Endpoints are inclusive. An interval of length 12 needs 13 positions.
struct HoldRange
{
    int start = 0, end = 0, intervals = 12;
    double stepP95Mm = 0.2, peakMm = 1.0, driftP95Mm = 1.0;
};

struct Movement
{
    int frame = 0;
    std::uint32_t vertex = 0;
    double mm = 0;
};

// Same convention for solver probes and published-cache review. Partitions
// the input vector in place. Callers may reuse its storage on the next step.
double percentile95(std::vector<double>& values);

// Pointwise displacement at the same integer frame in two published versions.
struct PositionDifference
{
    Movement maximum;
    double percentile = 0, rms = 0;
    std::uint32_t over = 0;
};

struct DifferenceSummary
{
    int start = 0, end = 0, framesOver = 0;
    std::optional<int> firstOver;
    Movement worst;
};

using DifferenceVisitor = std::function<void(const PositionDifference&)>;

// Compare the full time intersection. Output streams must be verified before
// entry. Each frame read here is also checked against its individual hash.
DifferenceSummary comparePositions(const Result& a, const Result& b, double thresholdMm,
                                   const DifferenceVisitor& visit, const Checkpoint& cancel = {});

struct HoldWindow
{
    int end = 0;
    Movement peak;
    double stepP95Mm = 0, driftP95Mm = 0;
    bool passed = false;
};

struct EndRange { int first = 0, last = 0; };

struct InitialDisplacement
{
    int reference = 0, percentileFrame = 0;
    double maxP95Mm = 0, endP95Mm = 0;
    Movement peak;
    std::optional<Movement> drop, rise;
};

struct HoldReport
{
    std::uint32_t vertices = 0;
    int windows = 0, passed = 0, runs = 0;
    std::optional<int> firstPass, firstReturn;
    std::optional<Movement> lastOverPeak;
    Movement worst;
    HoldWindow tail;
    InitialDisplacement fromFirst;
    // Retain the most recent 64 runs. Report the total even when truncated.
    std::deque<EndRange> passingEnds;
    bool twoWindows = false;
};

struct HoldAnalysis
{
    HoldReport whole;
    std::optional<HoldReport> selection;
};

using HoldProgress = std::function<void(int frame)>;

// Requires a loaded result. Every frame used here is checksum verified on read.
// The caller verifies the full published position stream before entry.
HoldAnalysis inspectHold(const Result& result, HoldRange range, Indices selection = {},
                         const Checkpoint& check = {}, const HoldProgress& progress = {});
}

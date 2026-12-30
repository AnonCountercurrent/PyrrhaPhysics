#pragma once

#include <pyrrha/drives.h>

namespace pyrrha::backend
{
class DriveTracking
{
    const Job& job;
    std::optional<DriveReader> reader;
    DriveSample current;
    std::ofstream report;
    bool reportSupport = false;
    std::vector<bool> fixed;
    std::vector<double> area, coverage;
public:
    DriveTracking(const Job& source, const Positions& rest, const fs::path& diagnostics);
    Drive driver();
    const DriveSample& currentSample() const { return current; }
    void measure(int step, const Positions& observed, const DriveSample& sample);
    void finish();
};
}

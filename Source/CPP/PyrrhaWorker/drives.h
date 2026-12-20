#pragma once

#include <pyrrha/drives.h>

namespace pyrrha::backend
{
class DriveTracking
{
    const Job& job;
    std::optional<DriveReader> reader;
    DriveSample sample;
    std::ofstream report;
    std::vector<bool> fixed;
public:
    DriveTracking(const Job& source, const fs::path& diagnostics);
    Drive driver();
    void measure(int step, const Positions& observed);
    void finish();
};
}

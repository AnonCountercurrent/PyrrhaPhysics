#pragma once

#include <pyrrha/drive.h>
#include <pyrrha/job.h>
#include <fstream>

namespace pyrrha
{
// Sequential reader for one job. The first sample represents the rest instant.
class DriveReader
{
    std::ifstream strengths, targets;
    std::size_t channels, points;
    std::uint64_t next = 0, total;
public:
    explicit DriveReader(const Job& job);
    void read(std::uint64_t index, DriveSample& output);
};

void accumulateGoals(const Job& job, const DriveSample& sample, DriveField& goals);
}

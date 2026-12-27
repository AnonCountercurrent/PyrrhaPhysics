#pragma once

#include "digest.h"
#include <pyrrha/drives.h>

namespace pyrrha
{
inline constexpr char driveIndexFile[] = "input/driveVertices.bin";
inline constexpr char weightFile[] = "input/driveWeights.bin";
inline constexpr char strengthFile[] = "input/strengths.bin";
inline constexpr char targetFile[] = "input/targets.bin";
inline constexpr char normalFile[] = "input/slideNormals.bin";

class DriveWriter
{
    Digest digest;
    std::ofstream strengths, targets, normals;
    std::uint64_t count = 0;
public:
    explicit DriveWriter(const Job& job);
    void open(const Job& job);
    void append(const Spec& spec, const DriveSample& sample);
    std::string finish(const Job& job, const std::string& baseHash);
};

std::string verifyDrives(Job& job, const std::string& baseHash, const Checkpoint& check);
}

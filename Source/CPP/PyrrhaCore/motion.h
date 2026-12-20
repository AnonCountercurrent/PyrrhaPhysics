#pragma once

#include <pyrrha/job.h>
#include "digest.h"
#include <fstream>

namespace pyrrha
{
inline constexpr char motionFile[] = "input/motion.bin";
inline constexpr char colliderFile[] = "input/colliderTriangles.bin";

// Collider positions at each substep are contiguous in persistent-id order.
// The topology stream stores local indices for each collider in that order.
class MotionWriter
{
    Digest digest;
    std::ofstream stream;
    std::uint64_t written = 0;
public:
    explicit MotionWriter(const Job& job);
    void open(const Job& job);
    void append(const Job& job, const Positions& points);
    std::string finish(const Job& job, const std::string& clothHash);
};

std::string verifyMotion(Job& job, const std::string& clothHash, const Checkpoint& check);
}

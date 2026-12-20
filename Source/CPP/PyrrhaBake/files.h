#pragma once

#include <pyrrha/bake.h>

namespace pyrrha::bake
{
struct PoseFormat
{
    unsigned width, height;
    int frame;
    unsigned bits = 16;
    bool invertGreen = false;
    double deviationMm = 5;
};

using Producer = std::function<BakeStats(const BakeRows&)>;

// Writes one new directory. Hashes pixel data before and after PNG encoding,
// then publishes the complete package by renaming the private directory.
std::string publishPose(const fs::path& destination, const PoseFormat& format,
                        const Producer& produce, const Checkpoint& check = {});
}

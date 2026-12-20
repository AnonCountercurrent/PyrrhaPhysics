#pragma once

#include "batch.h"

namespace pyrrha::bake
{
class Package;

struct MotionRequest
{
    Operation operation;
    bool seamPadding = false; // verify reads the algorithm from the receipt
    fs::path project;
    std::string receiver, expected;
    std::string id, proof; // output ID with review (render) or manifest (verify)
};

Json motionFrame(const fs::path& folder, Package* package, unsigned number, const PoseFormat& format,
                 const Producer& bake, const Checkpoint& cancel);
void checkMotionFiles(const fs::path& folder, const Json& rows, const Progress& progress,
                      const Checkpoint& cancel);
Json motionIndex(const fs::path& project, const std::string& id, const std::string& batch);
Json runMotion(const MotionRequest& request, const Progress& progress, const Checkpoint& cancel);
}

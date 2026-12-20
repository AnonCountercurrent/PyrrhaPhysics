#pragma once

#include "metadata.h"
#include <pyrrha/bake_job.h>

namespace pyrrha::bake
{
enum class Operation { inspect, render, verify };

struct Request
{
    Operation operation = Operation::inspect;
    fs::path input;
    std::string expected, review, batch;
};

using Progress = std::function<void(const char* phase, std::size_t completed, std::size_t total, int frame)>;

Json mappingInfo(const MaterialRaster& raster);
Json verifiedBatch(const fs::path& folder, const BakeInput& in, const std::string& hash,
                   const Progress& progress, const Checkpoint& cancel);
Json run(const Request& request, const Progress& progress, const Checkpoint& cancel);
}

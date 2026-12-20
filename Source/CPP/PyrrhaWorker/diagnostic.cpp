#include "backend.h"
#include <stdexcept>

namespace pyrrha::backend
{
const char* workerName() { return "PyrrhaWorker"; }
const char* version() { return "1"; }
std::string check() { return "diagnostic.offset"; }

void compute(const Job& job, const Append& append, const Checkpoint& cancel)
{
    if(job.spec.physics)
        throw std::runtime_error("This worker has no CUDA backend. Use the physics build.");
    for(std::int64_t frame = job.spec.start; frame <= job.spec.end; ++frame)
    {
        cancel();
        auto points = inputFrame(job, static_cast<int>(frame));
        const float offset = static_cast<float>((frame - job.spec.start) * 0.01);
        for(std::size_t i = 1; i < points.size(); i += 3) points[i] += offset;
        append(points,{});
    }
}
}

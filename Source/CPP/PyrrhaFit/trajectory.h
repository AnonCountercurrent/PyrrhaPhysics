#pragma once

#include "compute.h"
#include "fit_spec.h"
#include "clip_io.h"

namespace pyrrha::fit
{
// Process in time order after individual fits, with only two adjacent
// integer keys and a single working substep resident in this pass.
class Trajectory
{
    const Prepared& input;
    const fitSpec::ClipSettings& config;
    const FitClip* saved;
    fitFiles::ClipWriter* writer;
    int steps;
    std::size_t bytes = 0;
    Json records = Json::array();

  public:
    Trajectory(const Prepared& input, const fitSpec::ClipSettings& config, const FitClip* saved,
               fitFiles::ClipWriter* writer);
    void segment(int frame, const FrameFit& a, const FrameFit& b, const Checkpoint& check);
    void finish(Json& doc, bool accepted);
};
}

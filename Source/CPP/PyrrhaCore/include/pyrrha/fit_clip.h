#pragma once

#include <pyrrha/job.h>

namespace pyrrha
{
namespace fitFiles
{
class ClipWriter;
}

struct FitClipInfo
{
    std::string id, snapshotId, snapshotHash;
    std::string jobId, clothId, cacheId, inputHash, outputHash;
    std::string receiverId, topologyHash;
    std::size_t vertices = 0;
    int first = 0, last = 0;
    int substeps = 0;                     // zero for integer-only clips
    double clearance = 0, correction = 0; // metres
    bool motion() const { return accepted && substeps > 0; }
    double fps = 0;
    bool accepted = false;
};

struct FitSample
{
    int frame;
    Positions original, fitted;
};

// Read a caller-pinned clip. Opening verifies the index and stream sizes.
// Each sample checks both point digests. Only the worker replays the solve.
class FitClip
{
  public:
    FitClip(const fs::path& project, const std::string& id, const std::string& manifestHash);
    ~FitClip();
    const FitClipInfo& info() const;
    const std::string& metadata() const;
    FitSample sample(int frame) const;
    // The first knot is numbered zero, independent of the shot start.
    // Only accepted version 2 packages have checked motion.
    Positions knot(std::size_t index) const;
    std::vector<double> at(double frame) const;
    void verifySamples(const Checkpoint& check = {}) const;

  private:
    friend class fitFiles::ClipWriter;
    FitClip(const fs::path& folder, const std::string& id, const std::string& hash, bool staged);
    struct State;
    std::unique_ptr<State> state;
};
}

#pragma once

#include <pyrrha/bake_job.h>
#include <pyrrha/fit_clip.h>

namespace pyrrha
{
struct ClipReceiverSpec
{
    std::string id, clipId, clipHash;
    std::string previewId, readerId;
};

// Capture the live preview only after a fresh scene inspection. This writer
// checks the pinned package, but cannot inspect a host or replay the fit.
class ClipReceiverCapture
{
  public:
    ClipReceiverCapture(const fs::path& project, const ClipReceiverSpec& spec);
    ~ClipReceiverCapture();
    const BakeInput& snapshot() const;
    const FitClip& clip() const;
    void append(int frame, BakeReceiver preview);
    std::string finish(); // SHA-256 of the sealed receiver.json

  private:
    struct State;
    std::unique_ptr<State> state;
};

// The default verifies all physical and clip files. For sliced Maya review,
// use sampled mode and visit every frame under a live scene watch.
// Open with a trusted digest. Validate the physical cache and clip files,
// then read one frame at a time. The caller still needs a verified fit.
class ClipReceiverInput
{
  public:
    ClipReceiverInput(const fs::path& project, const std::string& id, const std::string& sha256,
                      const Checkpoint& check = {},
                      BakeInput::Verification mode = BakeInput::Verification::full);
    ~ClipReceiverInput();
    const ClipReceiverSpec& spec() const;
    const BakeInput& snapshot() const;
    const FitClip& clip() const;
    // The argument is an absolute frame number, including for negative ranges.
    PoseSample sample(int frame) const;

  private:
    struct State;
    std::unique_ptr<State> state;
};
}

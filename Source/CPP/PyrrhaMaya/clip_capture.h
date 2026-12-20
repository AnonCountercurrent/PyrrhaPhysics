#pragma once

#include "input.h"
#include <pyrrha/clip_receiver.h>
#include <nlohmann/json.hpp>

namespace pyrrha::maya
{
class SequenceWatch;

// Companion to the scene audit. Capture and check the same integer DG context.
class PreviewCapture
{
    Network preview;
    MObject reader, original;
    ClipReceiverSpec spec;
    std::unique_ptr<ClipReceiverCapture> writer;
    std::unique_ptr<ClipReceiverInput> reference;
    std::string referenceHash;
    double peak = 0, maxPointMm = 0, maxAxis = 0;
    int worst = 0;

    void checkLinks() const;
    const BakeInput& snapshot() const;
    void compareFrame(int frame, const PoseSample& live);

  public:
    void compare(const fs::path& root, const std::string& id, const std::string& hash);
    void open(const fs::path& root, const ClipReceiverSpec& request, const MObject& shape,
              const MObject& target, SequenceWatch& watch);
    void visit(int frame, const Positions& expected);
    void describe(nlohmann::json& result) const;
    void finish(nlohmann::json& result);
    void abort()
    {
        writer.reset();
        reference.reset();
    }
};
}

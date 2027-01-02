#pragma once

#include <pyrrha/job.h>
#include <fstream>

namespace pyrrha
{
inline constexpr char substepFile[] = "output/substeps.bin";
inline constexpr char substepTemp[] = "output/substeps.tmp";

std::uint64_t substepSize(const Spec& spec);
void verifySubsteps(const Result& result, const Checkpoint& check);

// The caller keeps the verified result and its files alive and unchanged.
// Offset is zero based within a frame at the requested divisor of the recording.
using RecordedReader = std::function<Positions(int frame, int offset)>;
RecordedReader recordedFrames(const Result& result);
RecordedReader recordedReader(const Result& result, int rate);

class SubstepWriter
{
    std::ofstream stream;
    std::string hashes, index;
public:
    explicit SubstepWriter(const Job& job);
    void expectFrame(std::size_t frame) const;
    void append(const Result& result, std::uint64_t step, const Positions& points);
    void finish(Result& result, const Checkpoint& check);
};
}

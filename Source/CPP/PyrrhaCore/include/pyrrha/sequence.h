#pragma once

#include <pyrrha/job.h>
#include <array>

namespace pyrrha
{
// The ordered polygon corners and UV assignments never depend on the
// triangles chosen by the host to draw one particular frame.
struct SequenceMesh
{
    std::uint32_t vertices = 0;
    Indices counts, corners;
    std::string uvSet;
    std::vector<float> uv; // interleaved u,v
    Indices uvIds; // per corner, UINT32_MAX on a face with no UV assignment
};

struct SequenceSpec
{
    std::string id, cacheId, inputId, resultId, parentId;
    std::string wrapId, bindingHash;
    int start = 0, end = 0, bindFrame = 0;
    bool objectSpace = false, includeBindPose = false, allowUnchecked = false;
    std::string shapeHold; // optional, reviewed preview provenance
};

struct SequenceFrame
{
    int frame = 0;
    bool reference = false;
    std::array<double,16> objectToWorld; // row vectors, translation in metres
    std::vector<double> xyz; // metres
    Indices triangles; // offsets in SequenceMesh::corners
    std::string status; // input (reference only), cache, wrap or adjusted
    std::string review; // JSON from the wrap or empty for other samples
};

std::string sequenceDescription(const Result& source, const SequenceSpec& spec, const SequenceMesh& mesh);

// A new, private directory becomes a complete sequence only after verification.
class SequenceWriter
{
public:
    SequenceWriter(const fs::path& project, const Result& source, const SequenceSpec& spec,
                   const SequenceMesh& mesh);
    ~SequenceWriter();
    void append(const SequenceMesh& mesh, const SequenceFrame& sample);
    fs::path finish();
private:
    struct State;
    std::unique_ptr<State> state;
};
}

#pragma once

#include <pyrrha/bake.h>

namespace pyrrha
{
enum class ReceiverKind { mesh, wrapInput, wrapOutput };

struct BakeSpec
{
    std::string id, cacheId, sourceId, receiverId;
    std::string wrapId, bindingHash, uvSet;
    ReceiverKind kind = ReceiverKind::mesh;
    std::vector<int> frames; // strictly increasing, inside the mounted result
    int denominator = 1;
    unsigned width = 1024, height = 1024, bits = 16, padding = 8;
    double deviationMm = 5;
    bool invertGreen = false;
};

struct BakeLayout
{
    Positions sourceBind, receiverBind; // float metres
    Indices sourceFaces, receiverFaces, uvIds;
    std::vector<float> uv;
    UvLayout layout() const { return {receiverFaces,uv,uvIds}; }
    SurfaceView source() const { return {sourceBind,sourceFaces}; }
    SurfaceView receiver() const { return {receiverBind,receiverFaces}; }
};

struct PoseSample
{
    int frame = 0;
    std::string review; // raw contact report for wrap output only
    std::vector<double> sourcePoints, receiverPoints; // world metres
    Positions sourceNormals, receiverNormals, tangents, bitangents;
    BakeSurface source(const BakeLayout& mesh) const { return {sourcePoints,mesh.sourceFaces,sourceNormals}; }
    BakeReceiver receiver(const BakeLayout& mesh) const
    {
        return {{receiverPoints,mesh.receiverFaces,receiverNormals},tangents,bitangents};
    }
};

std::string bakeDescription(const Result& cache, const BakeSpec& spec, const BakeLayout& mesh);

// Publish a new snapshot only after all selected frames have been captured.
class BakeCapture
{
public:
    BakeCapture(const fs::path& project, const Result& cache, const BakeSpec& spec, const BakeLayout& mesh);
    ~BakeCapture();
    void append(const PoseSample& sample);
    fs::path finish();

private:
    struct State;
    std::unique_ptr<State> state;
};

// The worker verifies the referenced physical result and static data at open.
// A pose is loaded, checked against its cache frame and returned on demand.
class BakeInput
{
public:
    // Use sampled frames only for a previously verified receipt on the Maya
    // thread. Layout, bind, metadata and each requested frame stay checked.
    enum class Verification { full, sampled };
    explicit BakeInput(const fs::path& manifest, const Checkpoint& check = {},
                       Verification verification = Verification::full);
    ~BakeInput();
    const BakeSpec& spec() const;
    const BakeLayout& mesh() const;
    const Result& cache() const;
    const std::string& hash() const;
    const std::string& description() const;
    PoseSample sample(std::size_t index) const;

private:
    struct State;
    std::unique_ptr<State> state;
};
}

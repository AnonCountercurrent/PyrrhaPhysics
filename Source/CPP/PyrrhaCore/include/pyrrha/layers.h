#pragma once

#include <pyrrha/clearance.h>

#include <array>

namespace pyrrha
{
// The internal simulation contains two disconnected blocks in stable cloth-ID order.
// These offsets refer to the original streams, even if one block has no soft drives.
struct LayerBlock
{
    std::uint32_t vertex = 0, face = 0, channel = 0;
};

struct LayerAddress
{
    unsigned layer;
    std::uint32_t local;
};

struct LayerPair
{
    std::array<Job, 2> inputs;
    std::array<LayerBlock, 2> offsets;
    Job simulation;
    Clearance initial;

    LayerAddress vertex(std::uint32_t global) const;
    LayerAddress face(std::uint32_t global) const;
    LayerAddress channel(std::uint32_t global) const;
    Positions extract(unsigned layer, const Positions& positions) const;
};

struct LayerStart
{
    InitialContact layers;
    // One pair per shared collider, indexed in the supplied garment order.
    std::vector<std::array<InitialContact, 2>> contacts;
    std::vector<ColliderSelfCheck> colliderSelf;
    bool clear() const;
};

// Evaluate the supplied rest poses without creating any job directories.
// Both job specifications and their ordered topology must already be valid.
LayerStart inspectLayerStart(const Job& a, const Positions& first, const Job& b, const Positions& second,
                             const std::vector<Positions>& targets);

// Only a new directory may be used. Both snapshots are verified before and
// during assembly. No simulation manifest is published if validation fails.
LayerPair prepareLayers(const std::array<fs::path, 2>& manifests, const fs::path& directory,
                        const Checkpoint& cancel = {});

// Rebuild the expected fingerprint in memory and verify the stored simulation.
LayerPair verifyLayers(const std::array<fs::path, 2>& manifests, const fs::path& directory,
                       const Checkpoint& cancel = {});

// The requested garment is first, followed by its verified peer.
// Both streams are checked once during an explicit joint attachment.
std::array<Result, 2> loadLayerResults(const fs::path& manifest, const Checkpoint& check = {});

struct LayerProbeOptions
{
    std::string inner, collider;
    std::uint64_t first = 0, last = 0; // inclusive simulation steps, counted from zero
    int edgeVertex = -1; // optional outer boundary point
    std::array<double, 3> originMm{}, normal{0,0,1}, entry{0,1,0};
    double halfSpanMm = 50;
};

// Explicit review of published whole frames, using the verified contact cache.
std::string measureLayerFrames(const fs::path& manifest, const std::string& parameters,
                               const Checkpoint& cancel = {});

enum class LayerSampling
{
    frames,
    everyStep,
    recordEveryStep // check each step and store interior poses on both members
};

// One output per original garment, a single publication point for the pair.
// Keep the prepared LayerPair alive for the duration of the write.
class LayerOutput
{
  public:
    explicit LayerOutput(const LayerPair& pair, LayerSampling sampling = LayerSampling::frames,
                         const Checkpoint& claim = {});
    LayerOutput(LayerPair&&, LayerSampling = LayerSampling::frames, const Checkpoint& = {}) = delete;
    ~LayerOutput();
    struct Timing
    {
        double prepare = 0, distance = 0, probe = 0, write = 0;
        std::uint64_t samples = 0;
    };
    Timing timing() const;
    void enableProbe(const LayerProbeOptions& options);
    void append(const Positions& points, const std::vector<ContactFrame>& bodies = {});
    // In everyStep mode supply exactly the samples between consecutive output frames.
    void intermediate(std::uint64_t step, const Positions& points,
                      const std::vector<ContactFrame>& bodies = {});
    void finish(const std::string& backendVersion, const Checkpoint& cancel = {});

  private:
    struct State;
    std::unique_ptr<State> state;
};
}

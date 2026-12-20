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

enum class LayerSampling
{
    frames,
    everyStep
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
    void append(const Positions& points, const std::vector<ContactFrame>& bodies = {});
    // In everyStep mode supply exactly the samples between consecutive output frames.
    void intermediate(std::uint64_t step, const Positions& points);
    void finish(const std::string& backendVersion, const Checkpoint& cancel = {});

  private:
    struct State;
    std::unique_ptr<State> state;
};
}

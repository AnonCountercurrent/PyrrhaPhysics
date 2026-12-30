#pragma once

#include "layer_io.h"
#include <pyrrha/contact_gap.h>
#include <pyrrha/digest.h>

#include <fstream>

namespace pyrrha::layer_io
{
// The signed section is independent of the two unsigned closest pairs.
// Coordinates are world millimetres in the report and metres in the solver.
LayerProbeOptions probeOptions(const Json& value);
Json describeProbe(const LayerProbeOptions& options);

class LayerProbe
{
public:
    LayerProbe(const LayerPair& pair, const LayerProbeOptions& options);
    Json measure(std::uint64_t step, const std::array<Positions, 2>& parts,
                 const std::array<std::unique_ptr<IndexedSurface>, 2>& surfaces, const ContactFrame& body);
    std::size_t bodyIndex() const { return body; }

private:
    const LayerPair& pair;
    const LayerProbeOptions settings;
    unsigned inner;
    std::size_t body;
    ContactPair line;
    std::unique_ptr<IndexedSurface> proxy;
};

class ProbeTrace
{
public:
    ProbeTrace(const LayerPair& pair, const LayerProbeOptions& options);
    void add(std::uint64_t step, const std::array<Positions, 2>& parts,
             const std::array<std::unique_ptr<IndexedSurface>, 2>& surfaces,
             const std::vector<ContactFrame>& bodies);
    Json close();
    void verify(const Checkpoint& cancel) const;

private:
    LayerProbe probe;
    const LayerProbeOptions settings;
    fs::path path;
    std::ofstream stream;
    Digest digest;
    std::string hash;
    std::uint64_t count = 0;
};
}

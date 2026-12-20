#include <pyrrha/normal_archive.h>
#include "digest.h"

#include <algorithm>
#include <iostream>
#include <stdexcept>
#include <utility>

using namespace pyrrha;

namespace
{
void verify(bool value)
{
    if (!value) throw std::runtime_error("Normal archive test failure");
}

template <class F> void reject(F test, const std::string& marker)
{
    try
    {
        test();
    }
    catch (const std::invalid_argument& e)
    {
        if (std::string(e.what()).find(marker) == std::string::npos) throw;
        return;
    }
    throw std::runtime_error("Expected error " + marker);
}

void corrupt(NormalArchive packet, std::size_t offset, std::uint8_t value, const std::string& marker)
{
    verify(packet.bytes.at(offset) != value);
    packet.bytes[offset] = value;
    Digest hash;
    hash.update(packet.bytes.data(), packet.bytes.size());
    packet.hash = hash.finish();
    reject([&] { packet.unpack(); }, marker);
}

template <class F> void cancelled(F op)
{
    int steps = 0;
    try
    {
        op([&] {
            if (++steps == 5) throw 2;
        });
    }
    catch (int e)
    {
        verify(e == 2);
        return;
    }
    throw std::runtime_error("Expected cancellation");
}
}

int main()
try
{
    Positions p{0, 0, 0, 1, 0, 0, 0, 1, 0};
    Indices tri{0, 1, 2};
    SurfaceView mesh{p, tri};
    Positions uv{.01f, .01f, .52f, .01f, .01f, .52f};
    MaterialRaster grid(MaterialMap(mesh, mesh, {1}), {tri, uv, tri}, 3, 3);
    grid.setPadding(1);
    verify(grid.stats().covered == 1 && grid.padding().filled == 2);
    NormalImage flat(9, NormalRgb16{32768, 32768, 65535});
    auto painted = [&](NormalRgb16 pixel) {
        auto image = flat;
        for (unsigned i = 0; i < 9; ++i)
            if (grid.pixels()[i].valid() || grid.donor(i) != Texel::empty) image[i] = pixel;
        return image;
    };
    NormalRegions regions{3, {.2, .3, .5, .2, .3, .5, .2, .3, .5}};
    NormalAtlas atlas(grid, tri, regions, flat, false);
    verify(NormalArchive::pack(atlas).unpack().mix({{}, {}, {}}).image == flat);
    atlas.add(flat);
    atlas.add(painted({32767, 32767, 0}));
    auto packet = NormalArchive::pack(atlas);
    verify(packet.bytes.size() == 71 && packet.hash.size() == 64);
    constexpr std::size_t payload = 9 * (6 + 4 + 1 + 2 * 5) + 8;
    auto decoded = packet.unpack(payload);
    const auto& a = atlas.layout();
    const auto& b = decoded.layout();
    verify(a.neutral == b.neutral && a.weights == b.weights && a.donors == b.donors && a.area == b.area);
    verify(decoded.layers().size() == 2);
    for (int i = 0; i < 2; ++i)
        verify(decoded.layers()[i].codes == atlas.layers()[i].codes &&
               decoded.layers()[i].risk == atlas.layers()[i].risk);
    const auto clone = NormalArchive::pack(decoded);
    verify(clone.hash == packet.hash && clone.bytes == packet.bytes);
    RegionCoefficients table{{0, 1}, {.1, .2}, {0, .7}};
    verify(atlas.mix(table).image == decoded.mix(table).image);
    cancelled([&](auto check) { packet.unpack(payload, check); });
    cancelled([&](auto check) { NormalArchive::pack(atlas, check); });
    reject([&] { packet.unpack(payload - 1); }, "budget");
    corrupt(packet, 0, 0, "Unsupported");
    corrupt(packet, 11, 255, "dimensions");
    corrupt(packet, 16, 0, "dimensions");
    corrupt(packet, 20, 65, "dimensions");
    corrupt(packet, 24, 2, "dimensions");
    corrupt(packet, 28, 12, "counts");
    corrupt(packet, 36, 1, "reserved");
    corrupt(packet, 40, 3, "area flag");
    corrupt(packet, 40, 1, "area");
    corrupt(packet, 42, 64, "unused");
    corrupt(packet, 43, 0, "donor");
    corrupt(packet, 47, 255, "donor");
    corrupt(packet, 56, 0, "unit");
    corrupt(packet, 58, 255, "mask");
    corrupt(packet, 62, 128, "disk");
    corrupt(packet, 65, 16, "unused");
    corrupt(packet, 65, 2, "near-antipodal");
    corrupt(packet, 65, 1, "hemisphere");
    corrupt(packet, 66, 250, "antipodal rotation");
    auto bad = packet;
    bad.bytes.back() ^= 1;
    reject([&] { bad.unpack(); }, "checksum");
    bad.bytes.pop_back();
    reject([&] { bad.unpack(); }, "length");
    bad = packet;
    bad.bytes.push_back(0);
    reject([&] { bad.unpack(); }, "length");
    bad.bytes.resize(39);
    reject([&] { bad.unpack(); }, "header");
    NormalAtlas uniform(grid, tri, {}, flat, true);
    uniform.add(painted({43109, 18102, 60184}));
    auto one = NormalArchive::pack(uniform).unpack();
    verify(one.layout().invertGreen && one.layout().weights.empty() &&
           one.mix({{.8}}).image == uniform.mix({{.8}}).image);
    std::cout << "Normal archive dimensions, payload, flag checks and deterministic round-trip passed.\n";
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

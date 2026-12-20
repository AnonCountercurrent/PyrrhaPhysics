#include "mesh_io.h"
#include <pyrrha/bake_job.h>
#include <pyrrha/normal_archive.h>

#include <chrono>
#include <iomanip>
#include <iostream>
#include <utility>

using namespace pyrrha;

namespace
{
using Clock = std::chrono::steady_clock;
double elapsed(Clock::time_point t)
{
    return std::chrono::duration<double>(Clock::now() - t).count();
}

NormalImage readImage(std::ifstream& stream, std::size_t count)
{
    static_assert(sizeof(NormalRgb16) == 6);
    NormalImage out(count);
    if (!stream.read(reinterpret_cast<char*>(out.data()), out.size() * sizeof(NormalRgb16)))
        throw std::runtime_error("Truncated RGB16 fixture");
    return out;
}
}

int wmain(int argc, wchar_t** argv)
try
{
    if ((argc != 4 && argc != 5) || fs::exists(argv[3]) || (argc == 5 && fs::exists(argv[4])))
        throw std::invalid_argument("Expected snapshot, data and new output");
    auto started = Clock::now();
    BakeInput snapshot(fs::path(argv[1]), {}, BakeInput::Verification::sampled);
    const auto& s = snapshot.spec();
    const auto& mesh = snapshot.mesh();
    if (s.bits != 16 || s.width > 2048 || s.height > 2048) throw std::runtime_error("Unexpected test size");
    MaterialMap map(mesh.source(), mesh.receiver(), {s.denominator});
    MaterialRaster grid(std::move(map), mesh.layout(), s.width, s.height);
    grid.setPadding(s.padding);
    const auto size = grid.pixels().size();
    std::ifstream stream(fs::path(argv[2]), std::ios::binary);
    auto layers = fixture::read<unsigned>(stream);
    auto poses = fixture::read<unsigned>(stream);
    if (!layers || layers > 8 || !poses || poses > 32) throw std::runtime_error("Unexpected trial count");
    NormalRegions regions{3, fixture::readVector<double>(stream, mesh.receiverBind.size())};
    std::cout << std::setprecision(14) << elapsed(started) << ' ';
    started = Clock::now();
    NormalAtlas atlas(grid, mesh.receiverFaces, regions, readImage(stream, size), s.invertGreen);
    for (unsigned k = 0; k < layers; ++k)
        atlas.add(readImage(stream, size));
    std::cout << elapsed(started) << '\n';
    if (argc == 5)
    {
        started = Clock::now();
        const auto packet = NormalArchive::pack(atlas);
        std::cout << packet.hash << ' ' << elapsed(started) << ' ';
        const fs::path target(argv[4]);
        std::ofstream dest(target, std::ios::binary);
        dest.exceptions(std::ios::badbit | std::ios::failbit);
        fixture::write(dest, packet.bytes);
        dest.close();
        std::ifstream source(target, std::ios::binary);
        NormalArchive loaded{fixture::readVector<std::uint8_t>(source, packet.bytes.size()), packet.hash};
        if (source.peek() != EOF) throw std::runtime_error("Unexpected bytes");
        started = Clock::now();
        atlas = loaded.unpack();
        std::cout << elapsed(started) << '\n';
        const auto again = NormalArchive::pack(atlas);
        if (packet.bytes != again.bytes || packet.hash != again.hash)
            throw std::runtime_error("Non-reproducible archive");
    }
    const auto& base = atlas.layout();
    std::ofstream out(fs::path(argv[3]), std::ios::binary);
    out.exceptions(std::ios::badbit | std::ios::failbit);
    fixture::write(out, base.area);
    fixture::write(out, base.donors);
    fixture::write(out, base.weights);
    for (const auto& layer : atlas.layers())
    {
        fixture::write(out, layer.codes);
        fixture::write(out, layer.risk);
    }
    for (unsigned k = 0; k < poses; ++k)
    {
        RegionCoefficients table(regions.count);
        for (auto& row : table)
            row = fixture::readVector<double>(stream, layers);
        started = Clock::now();
        auto result = atlas.mix(table);
        std::cout << elapsed(started) << ' ' << result.back << ' ' << result.beyondHalfTurn << '\n';
        fixture::write(out, result.image);
    }
    if (stream.peek() != EOF) throw std::runtime_error("Unconsumed trial bytes");
    out.close();
    return 0;
}
catch (const std::exception& error)
{
    std::cerr << error.what() << '\n';
    return 1;
}

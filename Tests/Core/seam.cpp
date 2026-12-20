#include <pyrrha/bake.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;
using Index = std::uint32_t;

void check(bool ok, const char* why)
{
    if (!ok) throw std::runtime_error(why);
}

const Positions positions{0, 0, 0, 1, 0, 0, 0, 1, 0, 1, -1, 0};
const Indices triangles{0, 1, 2, 1, 0, 3};
const Indices uvIds{0, 1, 2, 3, 4, 5};
const Positions split{.08f, .226f, .42f, .226f, .08f, .86f, .91f, .233f, .58f, .233f, .91f, .86f};

MaterialRaster grid(const Positions& uv, unsigned radius, const Checkpoint& check = {})
{
    SurfaceView mesh{positions, triangles};
    return MaterialRaster(MaterialMap(mesh, mesh, {1}), {triangles, uv, uvIds}, 80, 48, check,
                          SeamPadding{radius});
}

std::vector<BakedTexel> draw(const MaterialRaster& raster, bool invert = false, unsigned rows = 13,
                             bool abrupt = false)
{
    std::vector<double> points(positions.begin(), positions.end());
    Positions n, tangent, bitangent, source;
    for (unsigned i = 0; i < 6; ++i)
    {
        const bool remote = (i % 3) == 2;
        n.insert(n.end(), {0, 0, 1});
        tangent.insert(tangent.end(), {1, 0, 0});
        bitangent.insert(bitangent.end(), {0, i < 3 ? 1.f : -1.f, 0});
        // Keep independent signed target normals on the two sides.
        const float sign = i < 3 ? -1.f : 1.f;
        if (abrupt)
            source.insert(source.end(), {0, 0, remote ? -1.f : 1.f});
        else
            source.insert(source.end(), {remote ? .55f : .08f, remote ? .42f : .06f, sign});
    }
    BakeOptions options;
    options.invertGreen = invert;
    options.blockRows = rows;
    std::vector<BakedTexel> out;
    auto stats = bakePose(raster, {points, triangles, source}, {{points, triangles, n}, tangent, bitangent},
                          options, [&](Index first, const auto& data) {
                              check(out.size() == first * raster.width(), "Wrong block");
                              out.insert(out.end(), data.begin(), data.end());
                          });
    check(stats.covered == raster.stats().covered && stats.leftHanded && !stats.maxDistanceMm,
          "Bad statistics");
    return out;
}

void compare(const Positions& uv)
{
    auto r = grid(uv, 5);
    auto original = grid(uv, 0);
    original.setPadding(5);
    check(r.stats().seams == 1 && r.stats().boundary == 4 && r.stats().mirrored == 1, "UV topology");
    check(r.padding().filled == original.padding().filled && !r.seamSamples().empty(), "Missing samples");
    auto base = draw(original), image = draw(r), green = draw(r, true), repeat = draw(r, false, 1);
    Index changes = 0, second = 0, last = 0;
    std::vector<bool> selected(image.size());
    for (auto& sample : r.seamSamples())
    {
        const auto i = sample.pixel, d = r.donor(i);
        check(i > last && !r.contested(i) && d != Texel::empty && r.pixels()[d].valid(), "Seam order");
        check(!r.pixels()[i].valid() && sample.fraction > 0 && sample.fraction <= 1, "Bad sample");
        check(r.pixels()[d].triangle == sample.edge.triangle, "Crossed to another island");
        const auto b = r.receiverWeights(sample.edge);
        check(std::abs(b[2]) < 1.e-7, "Wrong material edge");
        const auto dx = int(i % 80) - int(d % 80), dy = int(i / 80) - int(d / 80);
        if (std::max(std::abs(dx), std::abs(dy)) == 2)
        {
            ++second;
            check((dx == 0 || dy == 0) && image[i].direction == image[(i + d) / 2].direction,
                  "Wrong second ring");
        }
        check(std::signbit(image[i].direction[2]) == (sample.edge.triangle == 0), "Lost signed Z");
        check(std::abs(image[i].direction[0] - .08) < .035, "Wrong side");
        last = i;
        selected[i] = true;
    }
    for (Index i = 0; i < image.size(); ++i)
    {
        check(r.donor(i) == original.donor(i) && image[i].flags == base[i].flags &&
                  image[i].distanceMm == base[i].distanceMm,
              "Non-color change");
        auto inv = image[i].direction;
        inv[1] *= -1;
        check(green[i].direction == inv && image[i].direction == repeat[i].direction,
              "Non-repeatable direction");
        if (image[i].direction != base[i].direction)
        {
            ++changes;
            check(selected[i] && image[i].flags == samplePadded, "Non-seam change");
        }
    }
    check(changes > 12 && second > 3, "Insufficient seam coverage");
    const auto count = r.seamSamples().size();
    try
    {
        int calls = 0;
        r.setPadding(2, [&] {
            if (++calls == 3) throw std::runtime_error("cancel");
        });
        check(false, "Ignored cancellation");
    }
    catch (const std::runtime_error& e)
    {
        check(std::string(e.what()) == "cancel", "Unexpected cancellation");
    }
    check(r.seamSamples().size() == count && r.padding().radius == 5, "Lost prior plan");
    r.setPadding(5);
    check(r.seamSamples().empty(), "Stale seam plan");
    auto again = draw(r);
    for (size_t i = 0; i < base.size(); ++i)
        check(again[i].direction == base[i].direction, "Legacy replay");
}

void limits()
{
    auto single = grid(split, 1);
    check(!single.seamSamples().empty(), "Empty first ring");
    for (auto& s : single.seamSamples())
    {
        Index i = s.pixel, d = single.donor(i);
        check(std::abs(int(i % 80) - int(d % 80)) + std::abs(int(i / 80) - int(d / 80)) == 1,
              "Exceeded radius");
    }
    auto close = grid(split, 64);
    check(close.padding().contested > 0, "No conflicts");
    Index conflicts = 0;
    for (Index i = 0; i < close.pixels().size(); ++i)
        conflicts += close.contested(i);
    check(conflicts == close.padding().contested, "Lost conflicts");
    for (auto& s : close.seamSamples())
        check(!close.contested(s.pixel), "Changed a contested texel");

    // A thin border can have a sharp variation even across part of a pixel.
    auto thin = split;
    thin[5] = .241f;
    auto r = grid(thin, 4);
    auto image = draw(r, false, 8, true);
    unsigned negative = 0;
    for (auto& s : r.seamSamples())
    {
        Index d = r.donor(s.pixel);
        if (image[d].direction[2] < 0)
        {
            ++negative;
            check(image[s.pixel].direction == image[d].direction, "Extrapolated a discontinuity");
        }
    }
    check(negative > 0, "Missing abrupt case");
    int calls = 0;
    auto all = grid(split, 5, [&] { ++calls; });
    int again = 0;
    try
    {
        grid(split, 5, [&] {
            if (++again == calls) throw std::runtime_error("cancel");
        });
        check(false, "No checkpoint during trace");
    }
    catch (const std::runtime_error& e)
    {
        check(std::string(e.what()) == "cancel", "Late cancellation failed");
    }
}
}

int main()
{
    compare(split);
    auto slanted = split;
    slanted[3] = .43f;
    slanted[9] = .34f;
    compare(slanted);
    limits();
    std::cout << "Verified cut padding, signed bases, diagonals, conflicts and legacy replay.\n";
}

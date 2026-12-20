#include <pyrrha/normal_atlas.h>

#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace pyrrha;

namespace
{
void check(bool ok)
{
    if (!ok) throw std::runtime_error("Unexpected normal atlas result");
}

template <class F> void reject(F run)
{
    try
    {
        run();
    }
    catch (const std::invalid_argument&)
    {
        return;
    }
    throw std::runtime_error("Expected a rejected atlas");
}

template <class F> void cancel(F run)
{
    int calls = 0;
    try
    {
        run([&] {
            if (++calls == 3) throw 5;
        });
    }
    catch (int e)
    {
        check(e == 5 && calls == 3);
        return;
    }
    throw std::runtime_error("Expected cancellation");
}

NormalImage make(const MaterialRaster& grid, bool flip, unsigned pose)
{
    NormalImage pixels(grid.pixels().size(), NormalRgb16{32768, 32768, 65535});
    for (unsigned i = 0; i < pixels.size(); ++i)
    {
        auto owner = grid.pixels()[i].valid() ? i : grid.donor(i);
        if (owner == Texel::empty) continue;
        const double t = (owner % grid.width() + 1.) / grid.width();
        pixels[i] = encodeNormal({t, pose * .5, pose == 1 ? -1. : 1.}, flip);
    }
    return pixels;
}
}

int main()
try
{
    const Positions p{0, 0, 0, 1, 0, 0, 0, 1, 0, 1, 1, 0};
    const Indices tri{0, 1, 2, 1, 3, 2};
    const SurfaceView mesh{p, tri};
    const MaterialMap map(mesh, mesh, {1});
    const Indices ids{0, 1, 2, 3, 4, 5};
    const Positions uv{0, .1f, .4f, .1f, .4f, .9f, 1, .1f, .6f, .1f, .6f, .9f};
    MaterialRaster grid(map, {tri, uv, ids}, 25, 15);
    grid.setPadding(2);
    check(grid.stats().mirrored == 1 && grid.padding().filled && !grid.padding().contested);
    const NormalRegions part{2, {1, 0, 1, 0, 0, 1, 0, 1}};
    for (bool green : {false, true})
    {
        auto base = make(grid, green, 0), a = make(grid, green, 1), b = make(grid, green, 2);
        NormalAtlas atlas(grid, tri, part, base, green);
        check(atlas.mix({{}, {}}).image == base);
        cancel([&](auto c) { atlas.add(a, c); });
        check(atlas.layers().empty());
        atlas.add(a);
        reject([&] { atlas.add({}); });
        check(atlas.layers().size() == 1);
        atlas.add(b);
        const auto& layout = atlas.layout();
        check(layout.donors.size() == grid.padding().filled && layout.weights.size() == base.size());
        check(atlas.mix({{0, 0}, {0, 0}}).image == base);
        const auto all = atlas.mix({{1, 0}, {1, 0}});
        check(all.back == grid.stats().covered);
        const RegionCoefficients table{{1, 0}, {0, 1}};
        const auto result = atlas.mix(table);
        bool blank = false, filled = false, transition = false, bad = false;
        for (unsigned i = 0; i < base.size(); ++i)
        {
            if (!grid.pixels()[i].valid())
            {
                const auto src = grid.donor(i);
                check(!atlas.layers()[0].risk[i]);
                if (src == Texel::empty)
                {
                    check(result.image[i] == base[i] && layout.area[i] == outsideAtlas);
                    if (!blank)
                    {
                        auto x = a;
                        x[i] = {0, 0, 0};
                        reject([&] { atlas.add(x); });
                    }
                    blank = true;
                }
                else
                {
                    check(layout.area[i] == paddedAtlas && result.image[i] == result.image[src]);
                    check(layout.weights[i] == layout.weights[src]);
                    if (!filled)
                    {
                        auto x = b;
                        x[i] = {0, 0, 0};
                        reject([&] { atlas.add(x); });
                    }
                    filled = true;
                }
                continue;
            }
            check(layout.area[i] == coveredAtlas && (atlas.layers()[0].risk[i] & rotationBack));
            NormalFrame frame(base[i], green);
            double t = layout.weights[i] / 65535.;
            auto bary = grid.receiverWeights(grid.pixels()[i]);
            double expected = 0;
            for (unsigned c = 0; c < 3; ++c)
                if (tri[grid.pixels()[i].triangle * 3 + c] < 2) expected += bary[c];
            check(std::abs(t - expected) <= .50001 / 65535.);
            if (t > .1 && t < .9) transition = true;
            NormalMix mix;
            mix.add(frame.encode(a[i]).code, t);
            mix.add(frame.encode(b[i]).code, 1. - t);
            check(result.image[i] == encodeNormal(frame.direction(mix), green));
            if (!bad)
            {
                auto x = b;
                x[i] = {0, 0, 0};
                reject([&] { atlas.add(x); });
            }
            bad = true;
        }
        check(blank && filled && transition && bad && atlas.layers().size() == 2);
        cancel([&](auto c) { atlas.mix(table, c); });
        cancel([&](auto c) { NormalAtlas other(grid, tri, part, base, green, c); });
        reject([&] { atlas.mix({{0, 0}}); });
        reject([&] { atlas.mix({{0, 0}, {1}}); });
        reject([&] { atlas.mix({{0, 0}, {10, 9}}); });
        reject([&] { atlas.mix({{0, 0}, {1, std::nan("")}}); });
        reject([&] { NormalAtlas other(grid, tri, {2, {1, 0}}, base, green); });
        reject([&] { NormalAtlas other(grid, {0, 2, 1, 1, 3, 2}, part, base, green); });
        try
        {
            NormalAtlas other(grid, ids, part, base, green);
            check(false);
        }
        catch (const std::runtime_error& error)
        {
            check(std::string(error.what()) == "Triangle index out of range");
        }
        for (auto x : {-1., .99, 1.1, std::nan("")})
        {
            auto invalid = part;
            invalid.weights[0] = x;
            reject([&] { NormalAtlas other(grid, tri, invalid, base, green); });
        }
        NormalAtlas uniform(grid, tri, {}, base, green);
        uniform.add(a);
        check(uniform.layout().weights.empty() && uniform.mix({{1}}).image == all.image);
    }
    grid.setPadding(64);
    reject([&] { NormalAtlas invalid(grid, tri, {}, make(grid, false, 0), false); });
    std::cout << "Normal atlas coverage, regions, cancellation and padding passed.\n";
    return 0;
}
catch (const std::exception& error)
{
    std::cerr << error.what() << '\n';
    return 1;
}

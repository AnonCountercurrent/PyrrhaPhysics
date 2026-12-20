#include <pyrrha/fit_clip.h>
#include <cmath>
#include <iostream>
#include <limits>

namespace
{
using namespace pyrrha;
void expect(bool ok)
{
    if (!ok) throw std::runtime_error("Unexpected fit clip sample");
}

template <class F> void refuses(F fn)
{
    try
    {
        fn();
    }
    catch (const std::exception&)
    {
        return;
    }
    throw std::runtime_error("Invalid time or stream accepted");
}

void inspect(const FitClip& clip, int expected)
{
    const auto& m = clip.info();
    expect(m.motion() == (expected > 0));
    if (!m.accepted)
    {
        expect(expected < 0);
        refuses([&] { clip.sample(m.first); });
        refuses([&] { clip.verifySamples(); });
    }
    else
    {
        expect(m.substeps == expected);
        clip.verifySamples();
        refuses([&] { clip.verifySamples([] { throw std::runtime_error("cancel"); }); });
        refuses([&] { clip.sample(m.first - 1); });
        refuses([&] { clip.sample(m.last + 1); });
    }
    if (!m.motion())
    {
        refuses([&] { clip.knot(0); });
        refuses([&] { clip.at(m.first); });
        return;
    }
    const auto n = static_cast<std::size_t>(m.last - m.first) * m.substeps;
    refuses([&] { clip.knot(n + 1); });
    refuses([&] { clip.knot(std::numeric_limits<std::size_t>::max()); });
    for (double time : {m.first - .000001, m.last + .000001, std::numeric_limits<double>::quiet_NaN(),
                        std::numeric_limits<double>::infinity()})
        refuses([&] { clip.at(time); });
    Positions prev;
    for (std::size_t i = 0; i <= n; ++i)
    {
        const auto points = clip.knot(i);
        const double frame = m.first + double(i) / m.substeps;
        if (i % m.substeps == 0) expect(clip.sample(static_cast<int>(frame)).fitted == points);
        const auto actual = clip.at(frame);
        expect(actual.size() == m.vertices * 3);
        for (std::size_t j = 0; j < points.size(); ++j)
            expect(std::abs(actual[j] - points[j]) < 1.e-12);
        if (i)
        {
            const auto middle = clip.at(frame - .5 / m.substeps);
            for (std::size_t j = 0; j < points.size(); ++j)
                expect(std::abs(middle[j] - .5 * (double(points[j]) + prev[j])) < 1.e-12);
        }
        prev = points;
    }
}
}

int wmain(int argc, wchar_t** argv)
try
{
    if (argc != 5 && argc != 6) return 1;
    FitClip clip(argv[1], fs::path(argv[2]).u8string(), fs::path(argv[3]).u8string());
    if (argc == 6)
    {
        std::cout << "ready" << std::endl;
        std::string token;
        if (!(std::cin >> token) || token != "changed") return 1;
        refuses([&] { clip.knot(1); });
        refuses([&] { clip.at(clip.info().first + .5 / clip.info().substeps); });
        refuses([&] { clip.verifySamples(); });
    }
    else
        inspect(clip, std::stoi(argv[4]));
    return 0;
}
catch (const std::exception& e)
{
    std::cerr << e.what() << '\n';
    return 1;
}

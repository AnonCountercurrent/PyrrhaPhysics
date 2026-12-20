#include <pyrrha/normal_rotation.h>

#include <algorithm>
#include <cmath>
#include <iostream>
#include <limits>
#include <random>
#include <stdexcept>

using namespace pyrrha;
namespace
{
void check(bool ok)
{
    if (!ok) throw std::runtime_error("Normal rotation test failed");
}
template <class F> void rejected(F operation)
{
    try
    {
        operation();
    }
    catch (const std::invalid_argument&)
    {
        return;
    }
    throw std::runtime_error("Expected rejected rotation input");
}
double distance(NormalVector a, NormalVector b)
{
    double squared = 0;
    for (unsigned i = 0; i < 3; ++i)
        squared += (a[i] - b[i]) * (a[i] - b[i]);
    return std::sqrt(squared);
}
NormalRgb16 negative(NormalRgb16 n)
{
    for (auto& k : n)
        k = static_cast<std::uint16_t>(65535 - k);
    return n;
}
NormalRgb16 flipped(NormalRgb16 n)
{
    n[1] = static_cast<std::uint16_t>(65535 - n[1]);
    return n;
}
}

int main()
{
    const NormalRgb16 z{32767, 32768, 65535};
    const NormalFrame origin(z, false);
    check(origin.encode(z).code == RotationCode{0, 0} && origin.direction({}) == origin.base());
    const auto pole = origin.encode(negative(z));
    check(pole.code == RotationCode{32767, 0} && pole.antipodal && pole.nearAntipode() && pole.back);
    auto near = negative(z);
    near[0] += 1;
    const auto large = origin.encode(near);
    check(large.nearAntipode() && !large.antipodal && large.back);
    NormalMix turn;
    turn.add(pole.code, .5);
    const auto atHalf = origin.direction(turn);
    check(atHalf[0] > .99999 && !turn.exceedsHalfTurn());
    turn.add(pole.code, .5);
    check(distance(origin.direction(turn), decodeNormal(negative(z), false)) < 1.e-12);
    check(!turn.exceedsHalfTurn());
    turn.add(pole.code, .5);
    check(turn.exceedsHalfTurn());
    turn.add(pole.code, -1.5);
    check(turn.radians() == 0 && origin.direction(turn) == origin.base());
    const NormalFrame checkEquator({43109, 18102, 60184}, false);
    auto tangent = checkEquator.encode({58191, 12095, 32768});
    check(!tangent.back && tangent.sideChanged && !pole.sideChanged);
    NormalMix tiny;
    tiny.add(pole.code, 1.e-13);
    check(distance(origin.direction(tiny), origin.base()) < 4.e-13);
    const double nan = std::numeric_limits<double>::quiet_NaN();
    rejected([&] { turn.add({-32768, 0}, 1); });
    rejected([&] { turn.add({0, -32768}, 0); });
    rejected([&] { turn.add({32767, -32767}, 1); });
    rejected([&] { turn.add(pole.code, nan); });
    rejected([&] { turn.add(pole.code, 14.); });
    check(turn.radians() == 0);
    rejected([&] { origin.encode({0, 0, 0}); });
    rejected([&] { NormalFrame invalid({32768, 32768, 32768}, true); });
    rejected([&] { origin.turn(turn, {1, 0, nan}); });
    rejected([&] { encodeNormal({0, 0, 0}, false); });
    std::mt19937 random(82);
    std::uniform_real_distribution<double> scalar(-1, 1);
    auto randomNormal = [&]() {
        return encodeNormal({scalar(random), scalar(random), scalar(random)}, false);
    };
    double worst = 0;
    for (unsigned i = 0; i < 32000; ++i)
    {
        const auto a = randomNormal(), b = randomNormal();
        const NormalFrame first(a, false), second(flipped(a), true);
        const auto r = first.encode(b), s = second.encode(flipped(b));
        check(r.code == s.code && r.back == s.back && first.base() == second.base());
        NormalMix mix;
        mix.add(r.code, 1.);
        const auto result = first.direction(mix);
        const auto target = decodeNormal(b, false);
        const double error = distance(result, target);
        worst = std::max(worst, error);
        check(error < .000068 && distance(first.turn(mix, first.base()), result) < 1.e-12);
        check(encodeNormal(result, true) == flipped(encodeNormal(result, false)));
        const auto detail = decodeNormal(randomNormal(), false);
        mix.add(first.encode(randomNormal()).code, scalar(random));
        check(std::abs(distance(detail, first.base()) -
                       distance(first.turn(mix, detail), first.direction(mix))) < 1.e-12);
    }
    std::cout << "Verified normal rotation, branch, detail and 32000 pairs. Max chord " << worst << '\n';
}

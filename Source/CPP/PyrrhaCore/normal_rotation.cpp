#include <pyrrha/normal_rotation.h>

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
constexpr double pi = 3.14159265358979323846;
constexpr int peak = 32767;
constexpr double scale = pi / peak;
using V = NormalVector;

double dot(V a, V b)
{
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

V cross(V a, V b)
{
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}

V normalized(V a)
{
    const double s = std::sqrt(dot(a, a));
    if (!std::isfinite(s) || s < 1.e-10) throw std::invalid_argument("Invalid normal direction");
    for (auto& value : a)
        value /= s;
    return a;
}

int component(std::uint16_t value)
{
    return 2 * int(value) - 65535;
}

std::int16_t pack(double angle)
{
    return static_cast<std::int16_t>(std::lround(std::clamp(angle / pi, -1., 1.) * peak));
}
}

NormalVector decodeNormal(NormalRgb16 pixel, bool invertGreen)
{
    V result{};
    for (unsigned i = 0; i < 3; ++i)
        result[i] = component(pixel[i]) / 65535.;
    if (invertGreen) result[1] *= -1;
    const double s = std::sqrt(dot(result, result));
    if (std::abs(s - 1.) >= .00005) throw std::invalid_argument("Expected a unit linear RGB16 normal");
    for (auto& value : result)
        value /= s;
    return result;
}

NormalRgb16 encodeNormal(NormalVector direction, bool invertGreen)
{
    const auto value = normalized(direction);
    NormalRgb16 pixel{};
    for (unsigned i = 0; i < 3; ++i)
        pixel[i] = static_cast<std::uint16_t>(std::lround((std::clamp(value[i], -1., 1.) + 1) * 32767.5));
    if (invertGreen) pixel[1] = static_cast<std::uint16_t>(65535 - pixel[1]);
    return pixel;
}

bool EncodedRotation::nearAntipode() const
{
    return radians > pi * (170. / 180.);
}

void NormalMix::add(RotationCode code, double weight)
{
    // Rounding both components moves a point by at most sqrt(1/2) codes.
    constexpr double limit = peak + .7071067811865476;
    const double a = code[0], b = code[1];
    if (a * a + b * b > limit * limit) throw std::invalid_argument("Rotation code outside the signed disk");
    const double next = absoluteWeight + std::abs(weight);
    if (!std::isfinite(next) || next > 16) throw std::invalid_argument("Invalid normal rotation weight");
    absoluteWeight = next;
    x += a * weight;
    y += b * weight;
}

double NormalMix::radians() const
{
    return std::sqrt(x * x + y * y) * scale;
}
bool NormalMix::exceedsHalfTurn() const
{
    return x * x + y * y > double(peak) * peak;
}

NormalFrame::NormalFrame(NormalRgb16 neutral, bool invertGreen)
    : n(decodeNormal(neutral, invertGreen)), flip(invertGreen)
{
    // Exact integer tie-breaking is necessary even for opposite signs.
    unsigned axis = 0;
    for (unsigned i = 1; i < 3; ++i)
        if (std::abs(component(neutral[i])) < std::abs(component(neutral[axis]))) axis = i;
    V reference{};
    reference[axis] = 1;
    u = normalized(cross(n, reference));
    v = normalized(cross(n, u));
}

EncodedRotation NormalFrame::encode(NormalRgb16 sample) const
{
    auto target = decodeNormal(sample, flip);
    const V axis = cross(n, target);
    const double sine = std::sqrt(dot(axis, axis));
    const double cosine = std::clamp(dot(n, target), -1., 1.);
    const double angle = std::atan2(sine, cosine);
    const bool pole = cosine < 0 && sine < 1.e-10;
    const double factor = angle / std::max(sine, 1.e-14);
    const double a = pole ? angle : dot(axis, u) * factor;
    const double b = pole ? 0 : dot(axis, v) * factor;
    EncodedRotation result{{pack(a), pack(b)}, angle, pole, target[2] <= 0, false};
    // The maximum angular perturbation is sqrt(1/2) * pi / 32767.
    // Only directions within this distance of the equator can change side.
    if (std::abs(target[2]) < 0.00007)
    {
        NormalMix mix;
        mix.add(result.code, 1.);
        result.sideChanged = (direction(mix)[2] <= 0) != result.back;
    }
    return result;
}

NormalVector NormalFrame::turn(const NormalMix& mix, NormalVector detail) const
{
    const V base = normalized(detail);
    const double theta = mix.radians();
    if (theta == 0) return base;
    // A unit-axis form avoids division by a small angle squared.
    V axis{};
    for (unsigned i = 0; i < 3; ++i)
        axis[i] = (mix.x * u[i] + mix.y * v[i]) * (scale / theta);
    const V first = cross(axis, base), second = cross(axis, first);
    const double a = std::sin(theta), half = std::sin(.5 * theta), b = 2 * half * half;
    V result{};
    for (unsigned i = 0; i < 3; ++i)
        result[i] = base[i] + a * first[i] + b * second[i];
    return normalized(result);
}

NormalVector NormalFrame::direction(const NormalMix& mix) const
{
    const double angle = mix.radians();
    if (angle == 0) return n;
    const double c = std::cos(angle), factor = scale * std::sin(angle) / angle;
    V result{};
    for (unsigned i = 0; i < 3; ++i)
        result[i] = c * n[i] + factor * (mix.y * u[i] - mix.x * v[i]);
    return normalized(result);
}
}

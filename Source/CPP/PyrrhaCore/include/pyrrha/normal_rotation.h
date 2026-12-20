#pragma once

#include <array>
#include <cstdint>

namespace pyrrha
{
using NormalRgb16 = std::array<std::uint16_t, 3>;
using NormalVector = std::array<double, 3>;

// Linear tangent-space normals. The green convention applies only to stored images.
NormalVector decodeNormal(NormalRgb16 pixel, bool invertGreen);
NormalRgb16 encodeNormal(NormalVector direction, bool invertGreen);

// Two components of one shortest rotation vector in a texel-specific frame.
// Signed scale is 32767 / pi. Never filter these codes across different texels.
using RotationCode = std::array<std::int16_t, 2>;

struct EncodedRotation
{
    RotationCode code;
    double radians;
    bool antipodal;   // shortest rotation was non-unique
    bool back;        // sample Z <= 0
    bool sideChanged; // quantization changed the sign class of Z
    bool nearAntipode() const;
};

// Use only codes for the same neutral texel. Neutral has zero rotation and
// needs no explicit weight. Total absolute weight is limited to 16.
class NormalMix
{
  public:
    void add(RotationCode code, double weight);
    double radians() const;
    bool exceedsHalfTurn() const;

  private:
    friend class NormalFrame;
    double x = 0, y = 0;
    double absoluteWeight = 0;
};

class NormalFrame
{
  public:
    explicit NormalFrame(NormalRgb16 neutral, bool invertGreen);
    const NormalVector& base() const { return n; }
    EncodedRotation encode(NormalRgb16 sample) const;
    NormalVector direction(const NormalMix& mix) const;
    // The input must already include the neutral shape. Apply the pose once.
    NormalVector turn(const NormalMix& mix, NormalVector neutralWithDetail) const;

  private:
    NormalVector n, u, v;
    bool flip;
};
}

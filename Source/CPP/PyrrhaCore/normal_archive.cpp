#include <pyrrha/normal_archive.h>
#include "digest.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha
{
namespace
{
using Byte = std::uint8_t;
using Index = std::uint32_t;
using Buffer = std::vector<Byte>;
static_assert(sizeof(std::size_t) >= 8 && sizeof(NormalRgb16) == 6 && sizeof(RotationCode) == 4);
constexpr char magic[] = "PYRNORM1";
constexpr std::size_t prefix = 40;

void require(bool ok, const char* message)
{
    if (!ok) throw std::invalid_argument(message);
}

void checkpoint(const Checkpoint& check, std::size_t i = 0)
{
    if (check && i % 8192 == 0) check();
}

std::string checksum(const Buffer& bytes, const Checkpoint& check)
{
    Digest digest;
    constexpr std::size_t block = 1 << 20;
    for (std::size_t i = 0; i < bytes.size(); i += block)
    {
        checkpoint(check);
        digest.update(&bytes[i], std::min(block, bytes.size() - i));
    }
    return digest.finish();
}

struct Size
{
    Index width, height, regions, layers, flip, covered, padded;
    std::size_t count() const { return std::size_t(width) * height; }
    std::size_t areaBytes() const { return (count() + 3) / 4; }
    std::size_t flagsBytes() const { return (covered + 1) / 2; }
    std::size_t baseBytes() const { return 6 + 2 * (regions - 1); }
    std::size_t packed() const
    {
        return prefix + areaBytes() + 4ull * padded + covered * baseBytes() +
               layers * (4ull * covered + flagsBytes());
    }
    std::size_t planes() const { return count() * (1 + baseBytes() + 5 * layers) + 4ull * padded; }
    void validate() const
    {
        require(width && width <= 8192 && height && height <= 8192 && regions && regions <= 16 &&
                    layers <= 64 && flip <= 1,
                "Invalid normal archive dimensions");
        require(covered && covered <= count() && padded <= count() - covered,
                "Invalid normal archive coverage counts");
    }
};

struct Writer
{
    Buffer& bytes;
    std::size_t pos = 0;
    void one(Byte x) { bytes.at(pos++) = x; }
    void word(std::uint16_t x)
    {
        one(static_cast<Byte>(x));
        one(static_cast<Byte>(x >> 8));
    }
    void number(Index x)
    {
        word(static_cast<std::uint16_t>(x));
        word(static_cast<std::uint16_t>(x >> 16));
    }
    void header(const Size& s)
    {
        for (unsigned i = 0; i < 8; ++i)
            one(magic[i]);
        for (auto v : {s.width, s.height, s.regions, s.layers, s.flip, s.covered, s.padded, 0u})
            number(v);
    }
};

struct Reader
{
    const Buffer& bytes;
    std::size_t pos = 0;
    Byte one() { return bytes.at(pos++); }
    std::uint16_t word()
    {
        const auto lo = one();
        return static_cast<std::uint16_t>(lo | (unsigned(one()) << 8));
    }
    std::int16_t code()
    {
        const auto x = word();
        return static_cast<std::int16_t>(x > 32767 ? int(x) - 65536 : int(x));
    }
    Index number()
    {
        const auto lo = word();
        return lo | (Index(word()) << 16);
    }
    Size header()
    {
        require(bytes.size() >= prefix, "Truncated normal archive header");
        for (unsigned i = 0; i < 8; ++i)
            require(one() == magic[i], "Unsupported normal archive");
        Size s{number(), number(), number(), number(), number(), number(), number()};
        require(!number(), "Invalid normal archive reserved field");
        s.validate();
        require(s.packed() == bytes.size(), "Wrong normal archive length");
        return s;
    }
};

void validateRisk(const NormalLayout& base, std::size_t i, RotationCode code, Byte flags)
{
    constexpr double pi = 3.14159265358979323846;
    constexpr double threshold = pi * 170. / 180.;
    constexpr double tolerance = .00007;
    NormalMix single;
    single.add(code, 1);
    const double angle = single.radians();
    require((flags & rotationNearPole) ? angle >= threshold - tolerance : angle <= threshold + tolerance,
            "Inconsistent near-antipodal flag");
    if (flags & rotationPole)
        require(code == RotationCode{32767, 0} && (flags & rotationNearPole), "Invalid antipodal rotation");
    const auto z = NormalFrame(base.neutral[i], base.invertGreen).direction(single)[2];
    const bool side = (flags & rotationBack) != 0;
    const bool changed = (flags & rotationSideChange) != 0;
    require((std::abs(z) < 1.e-12 || ((z <= 0) != side) == changed) &&
                (!changed || std::abs(z) <= tolerance),
            "Inconsistent normal hemisphere flag");
}

void validateEnd(const Buffer& bytes, std::size_t end, std::size_t used)
{
    if (used) require(!(bytes.at(end - 1) >> used), "Nonzero unused archive bits");
}
}

NormalArchive NormalArchive::pack(const NormalAtlas& atlas, const Checkpoint& check)
{
    checkpoint(check);
    const auto& data = atlas.layout();
    require(atlas.layers().size() <= 64, "Too many normal layers");
    Size s{data.width,
           data.height,
           data.regions,
           static_cast<Index>(atlas.layers().size()),
           data.invertGreen ? 1u : 0u,
           0,
           0};
    require(data.area.size() == s.count(), "Invalid normal atlas state");
    for (Index i = 0; i < data.area.size(); ++i)
    {
        checkpoint(check, i);
        s.covered += data.area[i] == coveredAtlas;
        s.padded += data.area[i] == paddedAtlas;
    }
    s.validate();
    NormalArchive packet;
    packet.bytes.resize(s.packed());
    Writer w{packet.bytes};
    w.header(s);
    for (Index i = 0; i < s.count(); ++i)
    {
        checkpoint(check, i);
        w.bytes[w.pos + i / 4] |= data.area[i] << ((i % 4) * 2);
    }
    w.pos += s.areaBytes();
    for (Index j = 0; j < s.padded; ++j)
    {
        checkpoint(check, j);
        w.number(data.donors[j]);
    }
    const auto stride = s.regions - 1;
    for (Index i = 0; i < s.count(); ++i)
    {
        checkpoint(check, i);
        if (data.area[i] != coveredAtlas) continue;
        for (auto x : data.neutral[i])
            w.word(x);
        for (Index r = 0; r < stride; ++r)
            w.word(data.weights[i * stride + r]);
    }
    for (const auto& layer : atlas.layers())
    {
        const auto risks = w.pos + 4ull * s.covered;
        Index n = 0;
        for (Index i = 0; i < s.count(); ++i)
        {
            checkpoint(check, i);
            if (data.area[i] != coveredAtlas) continue;
            for (auto x : layer.codes[i])
                w.word(static_cast<std::uint16_t>(x));
            w.bytes[risks + n / 2] |= layer.risk[i] << ((n % 2) * 4);
            ++n;
        }
        w.pos += s.flagsBytes();
    }
    require(w.pos == packet.bytes.size(), "Wrong normal archive size");
    packet.hash = checksum(packet.bytes, check);
    checkpoint(check);
    return packet;
}

NormalAtlas NormalArchive::unpack(std::size_t maxPlaneBytes, const Checkpoint& check) const
{
    checkpoint(check);
    Reader r{bytes};
    const auto s = r.header();
    require(s.planes() <= maxPlaneBytes, "Normal atlas exceeds plane budget");
    require(hash.size() == 64 && checksum(bytes, check) == hash, "Wrong normal archive checksum");
    NormalAtlas result;
    auto& base = result.data;
    base.width = s.width;
    base.height = s.height;
    base.regions = s.regions;
    base.invertGreen = s.flip != 0;
    base.area.resize(s.count());
    Index covered = 0, padded = 0;
    for (Index i = 0; i < s.count(); ++i)
    {
        checkpoint(check, i);
        const auto mark = (bytes[r.pos + i / 4] >> ((i % 4) * 2)) & 3;
        require(mark <= paddedAtlas, "Invalid atlas area flag");
        base.area[i] = static_cast<Byte>(mark);
        covered += mark == coveredAtlas;
        padded += mark == paddedAtlas;
    }
    r.pos += s.areaBytes();
    validateEnd(bytes, r.pos, (s.count() % 4) * 2);
    require(covered == s.covered && padded == s.padded, "Inconsistent atlas area");
    base.donors.reserve(s.padded);
    for (Index j = 0; j < s.padded; ++j)
    {
        checkpoint(check, j);
        const auto src = r.number();
        require(src < s.count() && base.area[src] == coveredAtlas, "Invalid normal atlas padding donor");
        base.donors.push_back(src);
    }
    const auto stride = s.regions - 1;
    base.neutral.resize(s.count(), NormalRgb16{32768, 32768, 65535});
    base.weights.resize(s.count() * stride);
    for (Index i = 0; i < s.count(); ++i)
    {
        checkpoint(check, i);
        if (base.area[i] != coveredAtlas) continue;
        for (auto& x : base.neutral[i])
            x = r.word();
        decodeNormal(base.neutral[i], base.invertGreen);
        Index sum = 0;
        for (Index k = 0; k < stride; ++k)
        {
            const auto value = r.word();
            base.weights[stride * i + k] = value;
            sum += value;
        }
        require(sum <= 65535, "Invalid region mask sum");
    }
    Index donor = 0;
    for (Index i = 0; i < s.count(); ++i)
    {
        checkpoint(check, i);
        if (base.area[i] != paddedAtlas) continue;
        const auto src = base.donors[donor++];
        base.neutral[i] = base.neutral[src];
        if (stride) std::copy_n(&base.weights[stride * src], stride, &base.weights[stride * i]);
    }
    result.planes.resize(s.layers);
    for (auto& layer : result.planes)
    {
        checkpoint(check);
        layer.codes.resize(s.count());
        layer.risk.resize(s.count());
        const auto risks = r.pos + 4ull * s.covered;
        Index n = 0;
        for (Index i = 0; i < s.count(); ++i)
        {
            checkpoint(check, i);
            if (base.area[i] != coveredAtlas) continue;
            layer.codes[i] = {r.code(), r.code()};
            layer.risk[i] = static_cast<Byte>((bytes[risks + n / 2] >> ((n % 2) * 4)) & 15);
            validateRisk(base, i, layer.codes[i], layer.risk[i]);
            ++n;
        }
        r.pos += s.flagsBytes();
        validateEnd(bytes, r.pos, (s.covered % 2) * 4);
        donor = 0;
        for (Index i = 0; i < s.count(); ++i)
        {
            checkpoint(check, i);
            if (base.area[i] == paddedAtlas) layer.codes[i] = layer.codes[base.donors[donor++]];
        }
    }
    require(r.pos == bytes.size(), "Unexpected normal archive tail");
    checkpoint(check);
    return result;
}
}

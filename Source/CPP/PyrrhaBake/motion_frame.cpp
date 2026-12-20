#include "motion_bake.h"
#include "package.h"
#include "png.h"
#include "digest.h"

#include <algorithm>
#include <array>
#include <fstream>
#include <stdexcept>

namespace pyrrha::bake
{
namespace
{
void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

std::string suffix(unsigned number)
{
    require(number >= 1 && number <= 4096, "Invalid clip image number");
    auto digits = std::to_string(number);
    return "." + std::string(4 - digits.size(), '0') + digits;
}

// PNG uses the reflected IEEE CRC over the chunk type and payload.
// Some system decoders return the pixels even when these fields are corrupt.
std::uint32_t pngCrc(std::uint32_t state, const std::string& data)
{
    static const auto table = [] {
        std::array<std::uint32_t, 256> values{};
        for (std::uint32_t i = 0; i < values.size(); ++i)
        {
            auto v = i;
            for (unsigned j = 0; j < 8; ++j)
                v = (v >> 1) ^ ((v & 1) ? 0xedb88320u : 0u);
            values[i] = v;
        }
        return values;
    }();
    for (unsigned char byte : data)
        state = table[(state ^ byte) & 255u] ^ (state >> 8);
    return state;
}

// The normal and risk maps must contain numeric data only. Reject profiles,
// ancillary metadata, trailing bytes and unexpected critical chunks.
void numericPng(const fs::path& path, const PoseFormat& format, unsigned bits, const Checkpoint& cancel)
{
    std::ifstream in(path, std::ios::binary);
    in.exceptions(std::ios::failbit | std::ios::badbit);
    auto read = [&](std::size_t n) {
        std::string bytes(n, '\0');
        in.read(bytes.data(), n);
        return bytes;
    };
    auto word = [](const std::string& bytes) {
        std::uint32_t n = 0;
        for (unsigned char b : bytes)
            n = (n << 8) | b;
        return n;
    };
    const auto length = fs::file_size(path);
    require(length >= 57 && read(8) == "\x89PNG\r\n\x1a\n", "Invalid clip PNG header");
    bool header = false, pixels = false;
    for (;;)
    {
        cancel();
        auto n = word(read(4));
        const auto type = read(4);
        auto crc = pngCrc(0xffffffffu, type);
        const auto offset = std::uint64_t(in.tellg());
        require(n <= 0x7fffffffu && offset + n + 4 <= length, "Truncated clip PNG chunk");
        if (!header)
        {
            require(type == "IHDR" && n == 13, "Invalid clip PNG header");
            const auto spec = read(13);
            crc = pngCrc(crc, spec);
            require(word(spec.substr(0, 4)) == format.width && word(spec.substr(4, 4)) == format.height &&
                        spec[8] == bits && spec[9] == 2 && !spec[10] && !spec[11] && !spec[12],
                    "Expected non-interlaced clip RGB");
            header = true;
        }
        else if (type == "IDAT")
        {
            while (n)
            {
                const auto block = std::min<std::uint32_t>(n, 1u << 20);
                crc = pngCrc(crc, read(block));
                n -= block;
                cancel();
            }
            pixels = true;
        }
        else
        {
            require(type == "IEND", "Unexpected clip PNG chunk");
            require(n == 0 && pixels && offset + 4 == length, "Incomplete clip PNG or trailing bytes");
        }
        require(word(read(4)) == (crc ^ 0xffffffffu), "Clip PNG chunk checksum mismatch");
        if (type == "IEND") break;
    }
}

struct Image
{
    const fs::path& folder;
    std::string name;
    unsigned bits;
    std::unique_ptr<Png> output;
    Digest digest;

    Image(const fs::path& dir, const std::string& label, Package* package, const PoseFormat& f,
          unsigned depth)
        : folder(dir), name(label), bits(depth)
    {
        if (!package) return;
        package->track(name);
        package->track(name + ".codec");
        output = std::make_unique<Png>(folder / name, f.width, f.height, bits);
    }

    void append(const std::vector<unsigned char>& pixels)
    {
        digest.update(pixels.data(), pixels.size());
        if (output) output->append(pixels);
    }

    Json finish(const PoseFormat& format, const Checkpoint& cancel)
    {
        auto raw = digest.finish();
        Json result = {{"path", name}, {"decodedSha256", raw}, {"bitsPerChannel", bits}};
        if (folder.empty()) return result;
        const auto path = folder / name;
        if (output) require(output->finish(cancel) == raw, "Changed clip pixels on encode");
        auto asset = checkedAsset(folder, name, cancel);
        numericPng(path, format, bits, cancel);
        if (!output)
            require(decodedPngHash(path, format.width, format.height, bits, cancel) == raw,
                    "Clip PNG differs from recomputed pixel values");
        result.update(asset);
        return result;
    }
};
}

Json motionFrame(const fs::path& folder, Package* package, unsigned number, const PoseFormat& format,
                 const Producer& produce, const Checkpoint& cancel)
{
    const auto index = suffix(number);
    Image normal(folder, "normal" + index + ".png", package, format, format.bits);
    Image risk(folder, "risk" + index + ".png", package, format, 8);
    const auto file = "deviation" + index + ".f32";
    Digest distance;
    std::ofstream out;
    if (package)
    {
        package->track(file);
        out.exceptions(std::ios::failbit | std::ios::badbit);
        require(!fs::exists(folder / file), "Deviation output already exists");
        out.open(folder / file, std::ios::binary);
    }
    unsigned written = 0;
    std::uint64_t size = 0;
    auto stats = produce([&](std::uint32_t row, const std::vector<BakedTexel>& data) {
        cancel();
        require(row == written && data.size() % format.width == 0, "Inconsistent clip sample order");
        PosePixels block(data, format.bits);
        normal.append(block.color);
        risk.append(block.mask);
        const auto n = block.distance.size() * sizeof(float);
        distance.update(block.distance.data(), n);
        if (package) out.write(reinterpret_cast<const char*>(block.distance.data()), n);
        size += n;
        written += static_cast<unsigned>(data.size() / format.width);
    });
    require(written == format.height && size == 4ull * format.width * format.height,
            "Incomplete clip frame");
    if (package) out.close();
    Json deviation = {{"path", file},
                      {"sha256", distance.finish()},
                      {"bytes", size},
                      {"type", "float32-le"},
                      {"unit", "mm"}};
    if (!folder.empty())
    {
        auto actual = checkedAsset(folder, file, cancel);
        require(actual.at("bytes") == size && actual.at("sha256") == deviation.at("sha256"),
                "Clip deviations differ from recomputed values");
    }
    return {{"frame", format.frame},
            {"fileFrame", number},
            {"stats", fileStats(stats)},
            {"normal", normal.finish(format, cancel)},
            {"risk", risk.finish(format, cancel)},
            {"deviation", deviation}};
}

void checkMotionFiles(const fs::path& folder, const Json& rows, const Progress& progress,
                      const Checkpoint& cancel)
{
    checkPackagePath(folder);
    std::size_t i = 0;
    for (const auto& row : rows)
    {
        cancel();
        progress("checkingFiles", i++, rows.size(), row.at("frame").get<int>());
        for (auto kind : {"normal", "risk", "deviation"})
        {
            const auto& file = row.at(kind);
            const auto actual = checkedAsset(folder, file.at("path").get<std::string>(), cancel);
            require(actual.at("bytes") == file.at("bytes") && actual.at("sha256") == file.at("sha256"),
                    "Clip map changed during processing");
        }
    }
    std::size_t count = 0;
    for (const auto& item : fs::directory_iterator(folder))
    {
        cancel();
        require(item.is_regular_file() && ++count <= 3 * rows.size() + 2, "Unexpected file in clip maps");
    }
    require(count == 3 * rows.size() + 2, "Missing clip map file");
}
}

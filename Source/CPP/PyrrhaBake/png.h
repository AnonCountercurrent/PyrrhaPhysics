#pragma once

#include <pyrrha/job.h>

namespace pyrrha::bake
{
// System PNG codec, scoped to the standalone output process. Input is
// packed RGB, top row first, 8-bit bytes or little-endian 16-bit words.
std::string decodedPngHash(const fs::path& path,unsigned width,unsigned height,
                           unsigned bits,const Checkpoint& check);

class Png
{
public:
    Png(const fs::path& path, unsigned width, unsigned height, unsigned bits);
    ~Png();
    void append(const std::vector<unsigned char>& rgb);
    std::string finish(const Checkpoint& check); // SHA-256 of decoded RGB bytes
private:
    struct Codec;
    std::unique_ptr<Codec> impl;
};
}

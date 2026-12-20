#pragma once

#include <pyrrha/normal_atlas.h>

namespace pyrrha
{
// The hash must be pinned outside the packet. No source, layer names or
// driver semantics are embedded here. A separate receipt binds those.
struct NormalArchive
{
    std::vector<std::uint8_t> bytes;
    std::string hash;
    static NormalArchive pack(const NormalAtlas& atlas, const Checkpoint& check = {});
    // The limit covers the dense plane payload, excluding this packet.
    NormalAtlas unpack(std::size_t maxPlaneBytes = 1024ull * 1024 * 1024,
                       const Checkpoint& check = {}) const;
};
}

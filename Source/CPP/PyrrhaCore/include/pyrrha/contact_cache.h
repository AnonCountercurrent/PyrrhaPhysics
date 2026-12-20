#pragma once

#include <pyrrha/job.h>

namespace pyrrha
{
// Whole-frame snapshots of visible input and actual solver contact geometry.
// Open explicitly so unavailable contact data cannot disturb cloth playback.
class ContactCache
{
public:
    explicit ContactCache(const Result& result, const Checkpoint& check = {});
    const std::vector<Indices>& triangles() const { return faces; }
    std::vector<ContactFrame> read(int frame) const;

private:
    friend class ContactWriter;
    ContactCache(const Result& result, const fs::path& path, const Checkpoint& check);
    fs::path file;
    int first, last;
    std::uint64_t offset, stride, bytes;
    std::string hashes;
    std::vector<Indices> faces;
    std::vector<std::uint32_t> counts;
};
}

#pragma once

#include <pyrrha/wrap.h>

namespace pyrrha
{
// Lossless little-endian 32-bit word stream for Maya ASCII and binary
// scenes. Keep editable weights separate from this immutable binding.
struct PackedWrap
{
    std::vector<int> words;
    std::string hash;
};

PackedWrap packWrap(const WrapBinding& binding);
WrapBinding unpackWrap(const PackedWrap& data, const std::string& source, const std::string& target);
}

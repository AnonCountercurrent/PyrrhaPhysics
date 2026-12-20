#include <pyrrha/wrap_codec.h>
#include "digest.h"

#include <cstring>
#include <stdexcept>

namespace pyrrha
{
namespace
{
static_assert(sizeof(int)==4 && sizeof(double)==8, "Expected int32 and binary64");
constexpr int format = 1;
constexpr std::size_t stride = 18; // two indices, eight doubles

std::string signature(const WrapBinding& binding, const std::vector<int>& words)
{
    if(binding.sourceTopology.size() != 64 || binding.targetTopology.size() != 64)
        throw std::invalid_argument("Missing wrap topology signatures");
    Digest digest;
    digest.update(binding.sourceTopology.data(),64);
    digest.update(binding.targetTopology.data(),64);
    digest.update(words.data(),words.size()*sizeof(int));
    return digest.finish();
}
}

PackedWrap packWrap(const WrapBinding& binding)
{
    const auto count = binding.points.size();
    if(!count || count > 10000000) throw std::invalid_argument("Invalid wrap record count");
    PackedWrap data;
    data.words.resize(2+stride*count);
    auto cursor = data.words.data();
    *cursor++ = format;
    *cursor++ = static_cast<int>(count);
    auto write = [&](double value) {
        std::memcpy(cursor,&value,sizeof(double));
        cursor += 2;
    };
    for(auto& entry : binding.points)
    {
        *cursor++ = static_cast<int>(entry.support.face);
        *cursor++ = static_cast<int>(entry.edge);
        for(double x : entry.support.barycentric) write(x);
        for(double x : entry.offset) write(x);
        write(entry.distance);
        write(entry.gap);
    }
    data.hash = signature(binding,data.words);
    return data;
}

WrapBinding unpackWrap(const PackedWrap& data, const std::string& source, const std::string& target)
{
    WrapBinding binding{source,target};
    auto& words = data.words;
    if(words.size()<2 || words[0]!=format || words[1]<=0 || words[1]>10000000 ||
       words.size()!=2+stride*words[1] || data.hash!=signature(binding,words))
        throw std::invalid_argument("Damaged wrap binding or unsupported format");
    binding.points.resize(words[1]);
    auto cursor = words.data()+2;
    auto read = [&]() {
        double value;
        std::memcpy(&value,cursor,sizeof(double));
        cursor += 2;
        return value;
    };
    for(auto& entry : binding.points)
    {
        entry.support.face = static_cast<std::uint32_t>(*cursor++);
        entry.edge = static_cast<std::uint32_t>(*cursor++);
        for(auto& x : entry.support.barycentric) x = read();
        for(auto& x : entry.offset) x = read();
        entry.distance = read();
        entry.gap = read();
    }
    return binding;
}
}

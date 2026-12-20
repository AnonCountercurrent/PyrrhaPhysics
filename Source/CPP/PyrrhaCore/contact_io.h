#pragma once

#include <pyrrha/contact_cache.h>
#include <fstream>

namespace pyrrha
{
inline constexpr char contactFile[] = "output/contact.bin";
inline constexpr char contactTemp[] = "output/contact.tmp";
std::uint64_t contactSize(const Spec& spec);
void verifyContactStatus(const fs::path& folder, const Spec& spec, std::uint32_t step,
                         const std::string& error);

class ContactWriter
{
    std::ofstream file;
    std::vector<std::uint32_t> counts;
    std::string hashes;
public:
    explicit ContactWriter(const Job& job);
    void append(const std::vector<ContactFrame>& bodies);
    void finish(Result& result, const Checkpoint& check);
};
}

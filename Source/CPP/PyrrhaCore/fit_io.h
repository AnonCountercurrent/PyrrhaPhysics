#pragma once

#include <pyrrha/fit_package.h>

namespace pyrrha::fitFiles
{
bool hex(const std::string& value, std::size_t size);
std::string digest(const std::string& text);
std::string digest(const Positions& xyz);
void regular(const fs::path& path, bool directory);
std::string read(const fs::path& path, std::uintmax_t limit);
std::string publish(const fs::path& root, const std::string& id, const std::string& metadata,
                    const Positions& original, const Positions& fitted, const Checkpoint& check);
}

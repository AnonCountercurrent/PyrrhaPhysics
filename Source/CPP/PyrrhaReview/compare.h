#pragma once

#include <pyrrha/job.h>
#include <nlohmann/json.hpp>

namespace pyrrha::review
{
using Event = std::function<void(const nlohmann::json&)>;

void compare(const fs::path& input, const Checkpoint& cancel, const Event& send);
}

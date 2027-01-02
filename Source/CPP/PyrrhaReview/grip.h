#pragma once

#include <pyrrha/job.h>
#include <nlohmann/json.hpp>

namespace pyrrha::review
{
nlohmann::json grip(const fs::path& manifest, const Checkpoint& cancel);
}

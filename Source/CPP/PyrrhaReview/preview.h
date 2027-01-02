#pragma once

#include <pyrrha/job.h>
#include <pyrrha/refinement.h>
#include <nlohmann/json.hpp>

namespace pyrrha::review
{
using Json = nlohmann::json;

Json previewStitch(const fs::path& file, const Json& request, const Checkpoint& check);
Json meshCandidate(const RefinementMesh& m, const RefinementRequest& q, const Refinement& result,
                   int axis, bool fit, bool audit, const Checkpoint& check);
Json previewMesh(const Json& request, const Checkpoint& check);
Json previewInput(const Checkpoint& check);
std::uint32_t index(const Json& x);
Indices indices(const Json& values);
double number(const Json& x);
RefinementMesh meshInput(const Json& data);
}

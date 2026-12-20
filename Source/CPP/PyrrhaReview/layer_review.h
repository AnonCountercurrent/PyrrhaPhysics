#pragma once

#include "read_guard.h"
#include "layer_request.h"

#include <deque>

namespace pyrrha::review
{
// Keep both member captures and the unpublished simulation pinned through
// the last query. An individual simulation/job.json never supplies layer names.
class LayerReview
{
    fs::path group;
    std::deque<ReadGuard> guards;
    LayerPair pair;
    std::string requestHash;

    void capture(const fs::path& folder, const std::string& claimHash, const Checkpoint& check);
    void unpublished() const;

  public:
    LayerReview(const fs::path& file, const Checkpoint& check);
    layer_io::Json report(const ContactFailure& failure, const layer_io::Json& record,
                          const layer_io::Json& options, const Checkpoint& check) const;
};
}

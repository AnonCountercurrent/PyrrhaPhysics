#pragma once

#include <pyrrha/job.h>

namespace pyrrha
{
// Only open a receipt pinned by its caller. The local checksum by itself
// is not an approval. Full source validation and replay live in the worker.
struct FitPackage
{
    std::string metadata; // exact UTF-8 fit.json bytes
    std::string snapshotId, snapshotHash, jobId, clothId, cacheId, inputHash, outputHash;
    std::string receiverId, topologyHash;
    int frame = 0;
    Positions original, fitted; // float world metres, receiver order, both empty if rejected
    bool accepted() const { return !fitted.empty(); }
};

std::string fitPointsDigest(const Positions& values);
FitPackage loadFitPackage(const fs::path& project, const std::string& id, const std::string& expectedHash);
}

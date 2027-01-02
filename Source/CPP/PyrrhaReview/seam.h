#pragma once

#include "preview.h"

namespace pyrrha::review
{
// The two sides always use garment-local indices, including self-seams.
struct Pairing
{
    Stitch stitch;
    std::vector<StitchLink> links;
    std::vector<double> progress, initial;
    std::string clothA, clothB;
    unsigned substeps=0;
    int start=0;
    double slack=0;
    bool trial=false, enabled=false;
};

double threadLength(const StitchLink& x, const Positions& a, const Positions& b);
Json gaps(const fs::path& file, const Json& options, const Pairing& pairing,
          const RefinementMesh& a, const RefinementMesh& b, const Checkpoint& check);
Json lockedChoices(const Json& options, const Pairing& p, const RefinementMesh& a,
                   const RefinementMesh& b, const Checkpoint& check);
}

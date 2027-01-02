#pragma once

#include <pyrrha/resolution.h>
#include <array>

namespace pyrrha
{
using MeshEdge = std::array<std::uint32_t,2>;

// Positions and lengths use the solver's world metres. UV corners refer to
// the current UV set, independently of the geometric vertex numbering.
struct RefinementMesh
{
    Positions positions;
    Indices triangles, uvCorners;
    std::uint32_t uvCount=0;
    double thickness=0;
    bool selfContact=true;
};

struct RefinementRequest
{
    Indices faces, seeds, core;
    std::vector<MeshEdge> boundary, locked;
    double margin=0;
    std::uint32_t budget=0; // zero uses the accepted manual edge count
    bool all=false;
    // One or both chains may belong to this mesh. Never redistribute a
    // shortfall to the other side when comparing locked-seam allocations.
    Indices seamA, seamB;
    bool longerB=false;
};

struct RefinedCell
{
    std::uint32_t parent;
    // 0..2 are the original corners. 3..5 are midpoints of 01, 12 and 20.
    std::array<unsigned char,3> corners;
    std::array<double,3> centroid;
    double area;
};

struct Refinement
{
    std::string method;
    std::uint32_t budget=0, excluded=0, locked=0, withdrawn=0, transitions=0;
    std::uint32_t uncovered=0, uvCount=0, worst=0;
    double minimum=std::numeric_limits<double>::infinity();
    std::array<unsigned,4> counts{}; // parents split on 0, 1, 2, 3 edges
    Positions positions;
    Indices triangles, uvCorners, selected, changed, narrow;
    std::vector<MeshEdge> midpoints;
    std::vector<RefinedCell> cells;
    ResolutionReport resolution;
    bool coreKept=true;
    unsigned addedA=0,addedB=0;
};

// Deliver one complete candidate at a time, so even a four-way comparison
// needs only one expanded mesh. No candidate mutates the original surface.
using OnRefinement = std::function<void(const Refinement&)>;
void previewRefinement(const RefinementMesh& mesh, const RefinementRequest& request,
                       const OnRefinement& accept, const Checkpoint& check = {});
}

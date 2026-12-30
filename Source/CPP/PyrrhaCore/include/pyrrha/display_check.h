#pragma once

#include <pyrrha/clearance.h>
#include <functional>

namespace pyrrha
{
// Surface distances are unsigned metres. A touching triangle takes precedence
// over any additional near pairs for the unique triangle counts.
struct DisplayCounts
{
    Clearance closest;
    std::size_t touching = 0, nearFaces = 0;
    std::size_t touchingPairs = 0, nearPairs = 0;
};

struct DisplayCheck
{
    DisplayCounts all;
    std::size_t obstacle = 0;
    std::vector<DisplayCounts> objects;
    // Unordered pairs, excluding shared vertices. Independent of obstacles.
    std::size_t selfPairs = 0, selfFaces = 0;
    Clearance self;
};

// An empty mask means the full display mesh. Otherwise every marked triangle
// is tested against all obstacles and the entire mesh, including unmarked
// neighbours that do not share a vertex. Face IDs always refer to the input.
using DisplayFaces = std::vector<bool>;

// One scan owns this object. Refit all comparison surfaces at each sample,
// then query any number of display stages at that same time. No coordinate
// references or results are kept across queries.
class DisplayInspector
{
public:
    DisplayInspector();
    ~DisplayInspector();
    void beginSample(const std::vector<SurfaceView>& obstacles, const std::function<void()>& poll = {});
    DisplayCheck inspect(SurfaceView target, double gap, bool self,
                         const std::function<void()>& poll = {}, const DisplayFaces& selected = {});

private:
    struct State;
    std::unique_ptr<State> state;
};

DisplayCheck checkDisplay(SurfaceView target, const std::vector<SurfaceView>& obstacles,
                          double gap, bool self, const std::function<void()>& poll = {},
                          const DisplayFaces& selected = {});

// Compare the same material triangles in a common rigid frame. A change of
// normal by 90 degrees or more is a review flag, not a proof of inversion.
struct DisplayDeformation
{
    std::size_t turns = 0, firstTurn = 0, stretchFace = 0;
    double maxStretch = 0;
};

// Stretch is relative to the baseline. Compare normals with the previous
// sample when supplied, otherwise with the baseline.
DisplayDeformation displayDeformation(SurfaceView current, const Positions& baseline,
                                      const DisplayFaces& selected = {},
                                      const Positions* previous = nullptr);
}

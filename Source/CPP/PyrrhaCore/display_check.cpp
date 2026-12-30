#include <pyrrha/display_check.h>
#include "surface_tree.h"

#include <tuple>

namespace pyrrha
{
namespace
{
using namespace geometry;

struct Counts
{
    explicit Counts(std::size_t faces) : flags(faces) {}
    std::vector<unsigned char> flags;
    DisplayCounts value;
    void pair(std::size_t i, bool touch)
    {
        if(touch)
        {
            flags[i] = 2;
            ++value.touchingPairs;
        }
        else
        {
            if(!flags[i]) flags[i] = 1;
            ++value.nearPairs;
        }
    }
    DisplayCounts finish()
    {
        value.touching = std::count(flags.begin(),flags.end(),2);
        value.nearFaces = std::count(flags.begin(),flags.end(),1);
        return value;
    }
};

void checkSelection(const DisplayFaces& selected, std::size_t count)
{
    if(!selected.empty() && (selected.size()!=count ||
       std::none_of(selected.begin(),selected.end(),[](bool value) { return value; })))
        throw std::invalid_argument("Expected at least one triangle on this display mesh.");
}

bool adjacent(const Indices& indices, std::size_t i, std::size_t j)
{
    for(auto a = 3*i; a < 3*i+3; ++a)
        for(auto b = 3*j; b < 3*j+3; ++b)
            if(indices[a]==indices[b]) return true;
    return false;
}

// A refit replaces every face, even if the triangulation has changed.
// A different triangle count needs new partitions and leaf indices.
void updateIndex(std::unique_ptr<SurfaceTree>& tree, SurfaceView surface)
{
    if(tree && tree->faceCount()==checkedFaceCount(surface)) tree->refit(surface);
    else tree = std::make_unique<SurfaceTree>(surface);
}
}

struct DisplayInspector::State
{
    std::vector<std::unique_ptr<SurfaceTree>> bodies;
    std::unique_ptr<SurfaceTree> index;
    std::vector<Face> faces;
    bool ready = false;
};

DisplayInspector::DisplayInspector() : state(std::make_unique<State>()) {}
DisplayInspector::~DisplayInspector() = default;

void DisplayInspector::beginSample(const std::vector<SurfaceView>& obstacles,
                                   const std::function<void()>& poll)
{
    state->ready = false;
    state->bodies.resize(obstacles.size());
    for(std::size_t i=0; i<obstacles.size(); ++i)
    {
        if(poll) poll();
        updateIndex(state->bodies[i],obstacles[i]);
    }
    state->ready = true;
}

DisplayCheck checkDisplay(SurfaceView target, const std::vector<SurfaceView>& obstacles,
                          double gap, bool self, const std::function<void()>& poll,
                          const DisplayFaces& selected)
{
    DisplayInspector test;
    test.beginSample(obstacles,poll);
    return test.inspect(target,gap,self,poll,selected);
}

DisplayCheck DisplayInspector::inspect(SurfaceView target, double gap, bool self,
                                       const std::function<void()>& poll, const DisplayFaces& selected)
{
    if(!state->ready) throw std::logic_error("Missing display comparison sample.");
    if(!std::isfinite(gap) || gap < 0 || !std::isfinite(gap*gap))
        throw std::invalid_argument("Invalid display clearance.");
    const auto count = checkedFaceCount(target);
    checkSelection(selected,count);
    if(poll) poll();
    if(!self && state->bodies.empty())
    {
        for(std::size_t i=0; i<count; ++i) (void)Face(target,i);
        return {};
    }
    if(self)
        updateIndex(state->index,target);
    else
    {
        // Only the other side of a one-way query needs a spatial tree.
        // Validate every triangle, including those outside a local region.
        state->faces.clear();
        state->faces.reserve(count);
        for(std::size_t i=0; i<count; ++i) state->faces.emplace_back(target,i);
    }
    DisplayCheck result;
    Counts all(count);
    const auto gap2 = gap*gap;
    std::size_t work = 0;
    auto check = [&] {
        if((++work & 8191u)==0 && poll) poll();
    };
    for(const auto& tree : state->bodies)
    {
        if(poll) poll();
        const auto& body = *tree;
        Counts counts(count);
        // Keep the entire violation band when pruning the closest-pair search.
        double best = std::numeric_limits<double>::infinity();
        for(std::size_t i = 0; i < count; ++i)
        {
            check();
            if(!selected.empty() && !selected[i]) continue;
            const auto& face = self ? state->index->face(i) : state->faces[i];
            double limit = std::max(best,gap2);
            body.visitClosest(Box(face),limit,[&](std::size_t j, const Face& b, double& bound) {
                check();
                const auto d = distance2(face,b);
                auto& nearest = counts.value.closest;
                if(d < best || (d == best && std::tie(i,j) < std::tie(nearest.firstFace,nearest.secondFace)))
                {
                    best = d;
                    nearest = {std::sqrt(d),i,j};
                    bound = std::max(best,gap2);
                }
                if(d == 0 || d < gap2)
                {
                    counts.pair(i,d == 0);
                    all.pair(i,d == 0);
                }
            });
        }
        if(counts.value.closest.distance < all.value.closest.distance)
        {
            all.value.closest = counts.value.closest;
            result.obstacle = result.objects.size();
        }
        result.objects.push_back(counts.finish());
    }
    result.all = all.finish();
    if(self)
    {
        const auto& mesh = *state->index;
        std::vector<bool> touched(count);
        auto checkPair = [&](std::size_t i, std::size_t j) {
            check();
            if(adjacent(target.triangles,i,j) || distance2(mesh.face(i),mesh.face(j)) != 0) return;
            if(!result.selfPairs || std::tie(i,j) < std::tie(result.self.firstFace,result.self.secondFace))
                result.self = {0,i,j};
            ++result.selfPairs;
            touched[i] = touched[j] = true;
        };
        if(selected.empty())
            mesh.visitOverlaps(checkPair);
        else
        {
            for(std::size_t i = 0; i < count; ++i)
            {
                check();
                if(!selected[i]) continue;
                double limit = 0;
                mesh.visitClosest(Box(mesh.face(i)),limit,[&](std::size_t j, const Face&, double&) {
                    // Keep a boundary pair even when its other face has a lower ID.
                    if(j != i && (j > i || !selected[j])) checkPair(i,j);
                });
            }
        }
        result.selfFaces = std::count(touched.begin(),touched.end(),true);
    }
    return result;
}

DisplayDeformation displayDeformation(SurfaceView current, const Positions& baseline,
                                      const DisplayFaces& selected, const Positions* previous)
{
    checkSelection(selected,current.triangles.size()/3);
    if((previous && previous->size()!=baseline.size()) ||
       current.positions.size()!=baseline.size() || current.positions.size()%3 ||
       current.triangles.empty() || current.triangles.size()%3)
        throw std::invalid_argument("Incompatible display samples.");
    DisplayDeformation result;
    for(std::size_t i = 0; i < current.triangles.size()/3; ++i)
    {
        if(!selected.empty() && !selected[i]) continue;
        const Face a({baseline,current.triangles},i);
        const Face b(current,i);
        const auto normal = previous ? Face({*previous,current.triangles},i).normal : a.normal;
        if(dot(normal,b.normal) <= 0)
        {
            if(!result.turns) result.firstTurn = i;
            ++result.turns;
        }
        for(unsigned j = 0; j < 3; ++j)
        {
            const auto k = (j+1)%3;
            const auto ratio = squared(b.p[j]-b.p[k])/squared(a.p[j]-a.p[k]);
            if(ratio > result.maxStretch)
            {
                result.maxStretch = ratio;
                result.stretchFace = i;
            }
        }
    }
    result.maxStretch = std::sqrt(result.maxStretch);
    return result;
}
}

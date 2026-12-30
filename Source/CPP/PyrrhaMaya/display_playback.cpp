#include "display_playback.h"
#include "input.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"
#include "shape_hold.h"
#include "wrap_node.h"

#include <algorithm>
#include <cmath>
#include <stdexcept>

namespace pyrrha::maya
{
namespace
{
using W = WrapNode;
using H = ShapeHold;

void failed(const MObject& node, const MString& status)
{
    const std::string name = MFnDependencyNode(node).name().asUTF8();
    throw std::runtime_error(name + " failed to display its output (" + status.asUTF8() + ").");
}
}

DisplayPlayback::DisplayPlayback(MObject shape, int index) : surface(index)
{
    auto source = displayMeshSource(shape);
    while(!source.isNull() && source.attribute()==H::output)
    {
        auto hold = source.node();
        if(std::find(holds.begin(),holds.end(),hold)!=holds.end())
            throw std::runtime_error("Display preview cycle.");
        holds.push_back(hold);
        auto input = MPlug(hold,H::input).source();
        if(input.isNull() || !input.node().hasFn(MFn::kMesh)) return;
        source = displayMeshSource(input.node());
    }
    if(!source.isNull() && source.attribute()==W::output)
    {
        wrap = source.node();
        source = MPlug(wrap,W::driver).source();
    }
    if(!source.isNull() && source.attribute()==Cache::output) cache = source.node();
}

void DisplayPlayback::describe(nlohmann::json& row) const
{
    if(cache.isNull() && wrap.isNull() && holds.empty()) return;
    nlohmann::json sample{{"surface",surface}};
    const bool bypass = (!wrap.isNull() && !MPlug(wrap,W::enabled).asBool()) ||
                        (!cache.isNull() && !MPlug(cache,Cache::enabled).asBool());
    if(!cache.isNull() && !bypass)
    {
        const auto state = MPlug(cache,Cache::status).asString();
        const auto rate = MPlug(cache,Cache::sampleRate).asInt();
        const auto frame = MPlug(cache,Cache::sampleFrame).asDouble();
        if(state!="cache" || rate<=0 || !std::isfinite(frame)) failed(cache,state);
        sample["cache"] = identity(cache);
        sample["frame"] = frame;
        sample["rate"] = rate;
        const auto weight = MPlug(cache,Cache::sampleWeight).asDouble();
        if(weight > 0.)
        {
            sample["nextFrame"] = MPlug(cache,Cache::nextFrame).asDouble();
            sample["blend"] = weight;
        }
    }
    if(!wrap.isNull() && !bypass)
    {
        const auto state = MPlug(wrap,W::status).asString();
        if(state!="wrap" && state!="adjusted") failed(wrap,state);
    }
    for(const auto& h : holds)
    {
        if(!MPlug(h,H::enabled).asBool()) continue;
        const auto state = MPlug(h,H::status).asString();
        if(state!="hold" && !bypass) failed(h,state);
        if(state=="hold") sample["hold"] = true;
    }
    if(bypass) sample["input"] = true;
    row["playback"].push_back(std::move(sample));
}
}

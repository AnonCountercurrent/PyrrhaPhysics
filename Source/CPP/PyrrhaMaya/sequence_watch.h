#pragma once

#include "scene.h"

#include <maya/MAnimMessage.h>
#include <maya/MCallbackIdArray.h>
#include <maya/MFnKeyframeDelta.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MNodeMessage.h>
#include <maya/MObjectArray.h>
#include <maya/MObjectHandle.h>
#include <maya/MSceneMessage.h>

#include <algorithm>
#include <atomic>
#include <functional>
#include <vector>

namespace pyrrha::maya
{
// The host command yields between samples. Keep handles, not object names,
// and cancel if the selected output or an upstream animation is edited.
class SequenceWatch
{
    MCallbackIdArray callbacks;
    std::vector<MObjectHandle> watched;
    std::atomic<bool> changed{false};

    bool contains(const MObject& node) const
    {
        return std::any_of(watched.begin(),watched.end(),
                           [&](const MObjectHandle& h){ return h.object()==node; });
    }

    void add(MCallbackId id)
    {
        if(!id) throw std::runtime_error("Cannot watch scene during export.");
        callbacks.append(id);
    }

    static void attribute(MNodeMessage::AttributeMessage flags, MPlug&, MPlug&, void* ptr)
    {
        constexpr int mask = MNodeMessage::kConnectionMade|MNodeMessage::kConnectionBroken|
                             MNodeMessage::kAttributeSet|MNodeMessage::kAttributeRemoved;
        if(flags & mask) static_cast<SequenceWatch*>(ptr)->changed = true;
    }

    static void animation(MObjectArray& deltas, void* ptr)
    {
        auto& self = *static_cast<SequenceWatch*>(ptr);
        for(unsigned i = 0; i < deltas.length(); ++i)
            if(self.contains(MFnKeyframeDelta(deltas[i]).paramCurve())) self.changed = true;
    }

    std::function<void()> onLeave;

    static void leaving(void* ptr)
    {
        auto& self = *static_cast<SequenceWatch*>(ptr);
        self.left = true;
        self.onLeave();
    }

    void watch(MObject node)
    {
        if(node.isNull() || node.hasFn(MFn::kTime) || contains(node)) return;
        watched.emplace_back(node);
        add(MNodeMessage::addAttributeChangedCallback(node,attribute,this));
    }

public:
    std::atomic<bool> left{false};

    void start(std::function<void()> close)
    {
        onLeave = std::move(close);
        MAnimMessage::flushAnimKeyframeEditedCallbacks();
        for(auto id : {MSceneMessage::kBeforeNew,MSceneMessage::kBeforeOpen,MSceneMessage::kMayaExiting})
            add(MSceneMessage::addCallback(id,leaving,this));
        add(MAnimMessage::addAnimKeyframeEditedCallback(animation,this));
    }

    void upstream(MObject root)
    {
        if(root.isNull()) return;
        watch(root);
        for(MItDependencyGraph it(root,MFn::kInvalid,MItDependencyGraph::kUpstream,
                                  MItDependencyGraph::kDepthFirst,MItDependencyGraph::kNodeLevel);
            !it.isDone(); it.next())
        {
            auto node = it.currentItem();
            if(node.hasFn(MFn::kShadingEngine)) it.prune();
            else watch(node);
        }
    }

    void shape(const MObject& shape)
    {
        MDagPath path;
        check(MDagPath::getAPathTo(shape,path),"Get sequence DAG path");
        for(; path.length(); path.pop()) upstream(path.node());
    }

    void verify()
    {
        if(left) throw std::runtime_error("Scene changed during export.");
        MAnimMessage::flushAnimKeyframeEditedCallbacks();
        for(const auto& item : watched)
            if(!item.isValid()) changed = true;
        if(changed) throw std::runtime_error("Export input edited. Review the result and export again.");
    }

    ~SequenceWatch() { MMessage::removeCallbacks(callbacks); }
};
}

#include "brush.h"
#include "scene.h"

#include <maya/M3dView.h>
#include <maya/MArgList.h>
#include <maya/MAnimControl.h>
#include <maya/MCallbackIdArray.h>
#include <maya/MColorArray.h>
#include <maya/MCursor.h>
#include <maya/MDGMessage.h>
#include <maya/MEvent.h>
#include <maya/MEventMessage.h>
#include <maya/MFloatPointArray.h>
#include <maya/MFnMesh.h>
#include <maya/MHWGeometry.h>
#include <maya/MNodeMessage.h>
#include <maya/MPxContext.h>
#include <maya/MPxContextCommand.h>
#include <maya/MSceneMessage.h>
#include <maya/MUIDrawManager.h>
#include <maya/MUintArray.h>

#include <algorithm>
#include <cmath>
#include <memory>

namespace pyrrha::maya
{
namespace
{
using Draw = MHWRender::MUIDrawManager;
using Frame = MHWRender::MFrameContext;

class Paint final : public MPxContext
{
    Brush brush;
    MObjectHandle owner;
    bool selectedOnly = false, active = false, restore = false;
    bool changed = false, moved = false, hasHit = false;
    MSelectionList selection;
    MCallbackIdArray callbacks;
    std::unique_ptr<BrushTarget> target;
    std::unique_ptr<Stroke> stroke;
    std::unique_ptr<MArgList> journal;
    MFloatPointArray points;
    MUintArray triangles;
    MColorArray colors;
    MFloatPoint hit;
    MTime strokeTime;
    MVector direction;
    short lastX = 0, lastY = 0;
    unsigned samples = 0;

    // VP2 can reuse the old color buffer even after drawing fresh context
    // feedback. Coalesce pointer events and refresh once on the next idle.
    MCallbackId redraw = 0;
    static void refresh(void* data)
    {
        auto& self = *static_cast<Paint*>(data);
        MMessage::removeCallback(self.redraw);
        self.redraw = 0;
        if(self.active && self.target) M3dView::active3dView().refresh(false, true);
    }

    void invalidate()
    {
        if(!redraw) redraw = MEventMessage::addEventCallback("idle", refresh, this);
    }

    void clear()
    {
        if(redraw) MMessage::removeCallback(redraw);
        redraw = 0;
        MMessage::removeCallbacks(callbacks);
        callbacks.clear();
        stroke.reset();
        journal.reset();
        target.reset();
        points.clear();
        triangles.clear();
        colors.clear();
        changed = moved = hasHit = false;
    }

    static void leave(void* data)
    {
        auto& self = *static_cast<Paint*>(data);
        self.restore = false;
        self.owner = MObjectHandle();
        self.clear();
        self.selection.clear();
        MGlobal::executeCommandOnIdle(
            "if (`currentCtx` == \"pyrWeightContext\") setToolTo selectSuperContext;");
    }

    static void timeChanged(MTime&, void* data)
    {
        auto& self = *static_cast<Paint*>(data);
        self.moved = true;
        self.invalidate();
    }

    static void attributeChanged(MNodeMessage::AttributeMessage flags, MPlug&, MPlug&, void* data)
    {
        if(flags & (MNodeMessage::kAttributeSet | MNodeMessage::kConnectionMade |
                    MNodeMessage::kConnectionBroken))
        {
            auto& self = *static_cast<Paint*>(data);
            self.changed = true;
            self.invalidate();
        }
    }

    void positions()
    {
        const auto& mesh = target->mesh();
        const auto& ids = target->mesh().indices();
        triangles = MUintArray(ids.data(), static_cast<unsigned>(ids.size()));
        points.setLength(static_cast<unsigned>(mesh.size()));
        const auto& xyz = mesh.positions();
        for(unsigned i = 0; i < points.length(); ++i)
            points[i] = MFloatPoint(xyz[3*i]*100.f, xyz[3*i+1]*100.f, xyz[3*i+2]*100.f);
    }

    static MColor grey(double value)
    {
        float c = 0.035f + 0.95f * static_cast<float>(value);
        return MColor(c,c,c,1.0f);
    }

    void display(const std::vector<double>& values)
    {
        colors.setLength(static_cast<unsigned>(values.size()));
        for(unsigned i = 0; i < colors.length(); ++i) colors[i] = grey(values[i]);
    }

    void start()
    {
        clear();
        if(!owner.isValid()) throw std::runtime_error("Choose a valid paint channel.");
        target = std::make_unique<BrushTarget>(owner.object());
        auto values = target->read();
        Stroke validate(target->mesh(), brush, values, target->selection(selectedOnly));
        positions();
        display(values);
        callbacks.append(MSceneMessage::addCallback(MSceneMessage::kBeforeNew, leave, this));
        callbacks.append(MSceneMessage::addCallback(MSceneMessage::kBeforeOpen, leave, this));
        callbacks.append(MDGMessage::addTimeChangeCallback(timeChanged, this));
        callbacks.append(MNodeMessage::addAttributeChangedCallback(owner.object(), attributeChanged, this));
        invalidate();
    }

    void stopWithError(const std::exception& e)
    {
        clear();
        MGlobal::displayWarning(MString("Pyrrha: ") + utf8(e.what()));
        MGlobal::executeCommandOnIdle(
            "if (`currentCtx` == \"pyrWeightContext\") setToolTo selectSuperContext;");
    }

    void synchronize()
    {
        if(!target || !target->valid()) throw std::runtime_error("The paint target was removed.");
        target->requireVisible();
        if(stroke && (changed || moved || strokeTime != MAnimControl::currentTime()))
            throw std::runtime_error("Scene changed during a stroke. Uncommitted weights discarded.");
        if(moved || (changed && target->display()))
        {
            target->updateSurface();
            positions();
            moved = false;
            hasHit = false;
        }
        if(changed)
        {
            display(target->read());
            changed = false;
        }
    }

    void beginJournal()
    {
        journal = std::make_unique<MArgList>();
        journal->addArg(MString("pyrBrushStroke"));
        journal->addArg(MString("-nd"));
        journal->addArg(MFnDependencyNode(owner.object()).name());
        journal->addArg(MString("-m"));
        journal->addArg(MString(brush.mode == BrushMode::Replace ? "replace"
                           : brush.mode == BrushMode::Add ? "add" : "smooth"));
        journal->addArg(MString("-r"));
        journal->addArg(brush.radius * 100);
        journal->addArg(MString("-v"));
        journal->addArg(brush.value);
        journal->addArg(MString("-op"));
        journal->addArg(brush.opacity);
        journal->addArg(MString("-hd"));
        journal->addArg(brush.hardness);
        if(selectedOnly) journal->addArg(MString("-so"));
        samples = 0;
    }

    bool visibleIn(M3dView& view) const
    {
        if(!(view.objectDisplay() & M3dView::kDisplayMeshes)) return false;
        if(!view.viewIsFiltered()) return true;
        MSelectionList visible;
        if(!view.filteredObjectList(visible)) return false;
        auto path = target->path;
        while(path.length())
        {
            if(visible.hasItem(path)) return true;
            path.pop();
        }
        return false;
    }

    void sample(M3dView& view, short x, short y)
    {
        MPoint origin;
        check(view.viewToWorld(x, y, origin, direction), "Project paint ray");
        auto accel = MFnMesh::autoUniformGridParams();
        MStatus status;
        int polygon = -1, local = -1;
        MFnMesh mesh(target->path);
        hasHit = mesh.closestIntersection(MFloatPoint(origin), MFloatVector(direction), nullptr, nullptr,
                    false, MSpace::kWorld, 1e12f, false, &accel, hit, nullptr, &polygon, &local,
                    nullptr, nullptr, 1e-6f, &status);
        check(status, "Find the nearest brush hit");
        if(!hasHit || !stroke) return;
        const int face = target->triangle(polygon,local);
        if(face < 0 || 3ull * face + 2 >= triangles.length())
            throw std::runtime_error("Invalid paint face. Check the mesh topology.");
        const auto a = MPoint(points[triangles[3*face]]);
        const auto u = MPoint(points[triangles[3*face+1]]) - a;
        const auto v = MPoint(points[triangles[3*face+2]]) - a;
        const auto p = MPoint(hit) - a;
        const auto uu = u*u, vv = v*v, uv = u*v, pu = p*u, pv = p*v;
        const double denom = uu*vv - uv*uv;
        if(denom <= 1e-15*uu*vv) return;
        const double b = std::clamp((pu*vv - pv*uv)/denom, 0.0, 1.0);
        const double c = std::clamp((pv*uu - pu*uv)/denom, 0.0, 1.0-b);
        stroke->dab(face, target->mesh().point(face,b,c));
        journal->addArg(MString("-d"));
        journal->addArg(face);
        journal->addArg(b);
        journal->addArg(c);
        ++samples;
    }

    MStatus move(MEvent& event, bool interpolate)
    {
        try
        {
            synchronize();
            short x, y;
            check(event.getPosition(x,y), "Read brush position");
            auto view = M3dView::active3dView();
            if(!visibleIn(view))
            {
                hasHit = false;
                if(stroke) throw std::runtime_error("Show the paint target in the active view.");
                return MS::kSuccess;
            }
            const auto length = std::hypot(double(x-lastX), double(y-lastY));
            const int steps = interpolate ? std::max(1, int(std::ceil(length / 3))) : 1;
            for(int i = 1; i <= steps; ++i)
                sample(view, short(lastX + (x-lastX)*i/steps), short(lastY + (y-lastY)*i/steps));
            if(stroke)
                for(auto id : stroke->changes()) colors[id] = grey(stroke->values()[id]);
            lastX = x;
            lastY = y;
            // Maya defers idle events while the left button is down.
            if(stroke) view.refresh(false, true);
            else invalidate();
            return MS::kSuccess;
        }
        catch(const std::exception& e)
        {
            stopWithError(e);
            return MS::kFailure;
        }
    }

public:
    Paint()
    {
        setTitleString("Pyrrha Weights");
        setCursor(MCursor::crossHairCursor);
    }
    ~Paint() override { clear(); }

    void configure(const MArgParser& flags)
    {
        MString name;
        check(flags.getFlagArgument("-nd", 0, name), "Specify a weight owner");
        auto next = named(name);
        auto settings = parseBrush(flags);
        const bool restrict = flags.isFlagSet("-so");
        if(stroke) throw std::runtime_error("Finish or cancel the current stroke first.");
        if(!active || !target || !owner.isValid() || next != owner.object())
        {
            BrushTarget validate(next);
            validate.requireVisible();
            Stroke verify(validate.mesh(), settings, validate.read(), validate.selection(restrict));
            owner = MObjectHandle(next);
            brush = settings;
            selectedOnly = restrict;
            if(active) start();
        }
        else
        {
            Stroke verify(target->mesh(), settings, target->read(), target->selection(restrict));
            brush = settings;
            selectedOnly = restrict;
            invalidate();
        }
    }

    MString current() const
    {
        return owner.isValid() ? MFnDependencyNode(owner.object()).name() : MString();
    }

    void toolOnSetup(MEvent&) override
    {
        active = true;
        restore = MGlobal::getActiveSelectionList(selection);
        setHelpString("Paint on the visible result mesh. Esc cancels the current stroke. Q exits.");
        try { start(); }
        catch(const std::exception& e) { stopWithError(e); }
    }

    void toolOffCleanup() override
    {
        active = false;
        clear();
        if(restore) MGlobal::setActiveSelectionList(selection);
        selection.clear();
        restore = false;
        M3dView::scheduleRefreshAllViews();
    }

    void abortAction() override
    {
        if(!stroke) return;
        stroke.reset();
        journal.reset();
        changed = true;
        invalidate();
    }

    void completeAction() override
    {
        abortAction();
        MGlobal::executeCommandOnIdle("setToolTo selectSuperContext;");
    }

    MStatus doPress(MEvent& event, Draw&, const Frame&) override
    {
        if(event.mouseButton() != MEvent::kLeftMouse) return MS::kSuccess;
        try
        {
            synchronize();
            target->updateSurface();
            positions();
            auto values = target->read();
            display(values);
            strokeTime = MAnimControl::currentTime();
            stroke = std::make_unique<Stroke>(target->mesh(), brush, std::move(values),
                                              target->selection(selectedOnly));
            beginJournal();
            return move(event, false);
        }
        catch(const std::exception& e) { stopWithError(e); return MS::kFailure; }
    }

    MStatus doDrag(MEvent& event, Draw&, const Frame&) override
    {
        return stroke ? move(event, true) : MS::kSuccess;
    }

    MStatus doPtrMoved(MEvent& event, Draw&, const Frame&) override
    {
        return target ? move(event, false) : MS::kSuccess;
    }

    MStatus doRelease(MEvent& event, Draw&, const Frame&) override
    {
        if(!stroke) return MS::kSuccess;
        try
        {
            if(!move(event, true) || !stroke) return MS::kFailure;
            auto finished = std::move(stroke);
            if(samples && !finished->changes().empty())
                commitToolStroke(newToolCommand(), *target, *finished, *journal);
            journal.reset();
            changed = true;
            invalidate();
            return MS::kSuccess;
        }
        catch(const std::exception& e) { stopWithError(e); return MS::kFailure; }
    }

    MStatus drawFeedback(Draw& draw, const Frame&) override
    {
        if(!target) return MS::kSuccess;
        try { synchronize(); }
        catch(const std::exception& e) { stopWithError(e); return MS::kFailure; }
        auto view = M3dView::active3dView();
        if(!visibleIn(view)) return MS::kSuccess;
        draw.beginDrawable(Draw::kNonSelectable);
        draw.setDepthPriority(MHWRender::MRenderItem::sActiveWireDepthPriority);
        draw.mesh(Draw::kTriangles, points, nullptr, &colors, &triangles);
        if(hasHit)
        {
            draw.setLineWidth(3.f);
            draw.setColor(MColor(0.0f, 0.03f, 0.05f));
            draw.circle(MPoint(hit), direction, brush.radius * 100, 64, false);
            draw.setColor(MColor(0.1f, 0.85f, 1.f));
            draw.setLineWidth(1.5f);
            draw.circle(MPoint(hit), direction, brush.radius * 100, 64, false);
            if(brush.hardness > 0 && brush.hardness < 1)
            {
                draw.setLineWidth(1.f);
                draw.circle(MPoint(hit), direction, brush.radius * brush.hardness * 100, 48, false);
            }
        }
        draw.endDrawable();
        return MS::kSuccess;
    }
};

class ContextCommand final : public MPxContextCommand
{
    Paint* paint = nullptr;
public:
    MPxContext* makeObj() override { return paint = new Paint; }
    MStatus appendSyntax() override
    {
        auto spec = syntax();
        addBrushFlags(spec);
        spec.addFlag("-cs", "-cancelStroke");
        return MS::kSuccess;
    }

    MStatus doEditFlags() override
    {
        try
        {
            if(!paint) throw std::runtime_error("Initialize the weight context first.");
            if(parser().isFlagSet("-cs")) paint->abortAction();
            else if(parser().isFlagSet("-nd")) paint->configure(parser());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus doQueryFlags() override
    {
        return paint ? setResult(paint->current()) : MS::kFailure;
    }
};
}

void* paintContextCommand() { return new ContextCommand; }
}

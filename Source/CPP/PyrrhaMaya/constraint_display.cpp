#include "constraints.h"
#include "stitches.h"
#include <maya/MAnimControl.h>
#include "nodes.h"
#include "scene.h"

#include <maya/M3dView.h>
#include <maya/MColorArray.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMesh.h>
#include <maya/MFnPointArrayData.h>
#include <maya/MObjectHandle.h>
#include <maya/MPxCommand.h>
#include <maya/MUIDrawManager.h>
#include <maya/MViewport2Renderer.h>

#include <algorithm>
#include <cmath>
#include <memory>

namespace pyrrha::maya
{
namespace
{
using Draw = MHWRender::MUIDrawManager;
using Renderer = MHWRender::MRenderer;
constexpr auto displayName = "pyrrhaConstraintDisplay";

const MColor fixedColor(1.f, .13f, .15f);
const MColor pinColor(1.f, .78f, .05f);
const MColor anchorColor(1.f, .48f, .05f);
const MColor targetColor(.2f, 1.f, .29f);
const MColor stitchColor(.14f, .79f, 1.f);
const MColor outline(.045f, .055f, .07f);

MColor tint(const MColor& color, double influence)
{
    const float level = .42f + .58f * static_cast<float>(influence);
    return MColor(color.r * level, color.g * level, color.b * level);
}

struct Camera
{
    MMatrix clip;
    MVector normal, right, up;
    double unitsPerPixel = 0;

    void read(M3dView& view)
    {
        MMatrix worldToView, projection;
        check(view.modelViewMatrix(worldToView), "Read viewport camera");
        check(view.projectionMatrix(projection), "Read viewport projection");
        clip = worldToView * projection;
        const auto inverse = worldToView.inverse();
        normal = MVector::zAxis * inverse;
        right = MVector::xAxis * inverse;
        up = MVector::yAxis * inverse;
        const double height = view.portHeight() * std::abs(projection[1][1]);
        if(height > 0) unitsPerPixel = 2.0 / height;
    }

    double pixelAt(const MPoint& point) const { return unitsPerPixel * (point * clip).w; }
};

struct Marks
{
    MColor base;
    MPointArray active, released;
    MColorArray colors;

    explicit Marks(MColor color) : base(color)
    {
        active.setSizeIncrement(1024);
        released.setSizeIncrement(1024);
        colors.setSizeIncrement(1024);
    }

    void add(const MPoint& point, double influence)
    {
        if(influence == 0) released.append(point);
        else
        {
            active.append(point);
            colors.append(tint(base, influence));
        }
    }

    // Submit two batches for dense maps. Keep released vertices hollow at high zoom.
    void drawDense(Draw& draw, const Camera& camera, float scale) const
    {
        if(active.length())
        {
            draw.setPointSize(3.f * scale);
            draw.mesh(Draw::kPoints, active, nullptr, &colors);
        }
        if(!released.length()) return;
        MPointArray edges(8 * released.length());
        for(unsigned i = 0; i < released.length(); ++i)
        {
            const auto& p = released[i];
            const double radius = 2 * scale * camera.pixelAt(p);
            const auto x = radius * camera.right, y = radius * camera.up;
            edges[8*i]     = edges[8*i + 7] = p + x;
            edges[8*i + 1] = edges[8*i + 2] = p + y;
            edges[8*i + 3] = edges[8*i + 4] = p - x;
            edges[8*i + 5] = edges[8*i + 6] = p - y;
        }
        draw.setColor(tint(base, 0));
        draw.setLineWidth(1.f);
        draw.lineList(edges, false);
    }

    bool dense() const { return active.length() + released.length() > 512; }

    void draw(Draw& draw, const Camera& camera, float radius, float scale) const
    {
        if(dense())
            return drawDense(draw, camera, scale);

        const float stroke = 1.f + scale;
        draw.setLineWidth(stroke);
        auto circle = [&](const MPoint& point, const MColor& color, bool filled)
        {
            const auto pixel = camera.pixelAt(point);
            if(pixel <= 0) return;
            const double size = radius * scale;
            draw.setColor(outline);
            draw.circle(point, camera.normal, pixel * (size + stroke/2), 24, false);
            draw.setColor(color);
            draw.circle(point, camera.normal, pixel * (filled ? size : size - stroke/2), 24, filled);
        };
        for(unsigned i = 0; i < released.length(); ++i) circle(released[i], tint(base, 0), false);
        for(unsigned i = 0; i < active.length(); ++i) circle(active[i], colors[i], true);
    }
};

struct Links
{
    MColor base;
    MPointArray ends;
    MColorArray colors;

    explicit Links(MColor color) : base(color)
    {
        ends.setSizeIncrement(1024);
        colors.setSizeIncrement(1024);
    }

    void add(const MPoint& a, const MPoint& b, double influence)
    {
        if(a.isEquivalent(b, 1e-5)) return;
        ends.append(a);
        ends.append(b);
        const auto color = tint(base, influence);
        colors.append(color);
        colors.append(color);
    }

    void draw(Draw& draw, Draw::LineStyle style) const
    {
        if(!ends.length()) return;
        draw.setLineStyle(style);
        draw.setLineWidth(1.5f);
        draw.mesh(Draw::kLines, ends, nullptr, &colors);
    }
};

bool visible(M3dView& view, MDagPath path)
{
    if(!path.isVisible() || !(view.objectDisplay() & M3dView::kDisplayMeshes)) return false;
    if(!view.viewIsFiltered()) return true;
    MSelectionList objects;
    if(!view.filteredObjectList(objects)) return false;
    while(path.length())
    {
        if(objects.hasItem(path)) return true;
        path.pop();
    }
    return false;
}

struct DisplayFrame
{
    Camera camera;
    Marks fixed{fixedColor}, pins{pinColor}, driven{targetColor};
    Links offsets{targetColor}, controllers{targetColor}, stretches{pinColor};
    Marks punctures{stitchColor};
    Links threads{stitchColor};
    MString warning;
    struct Ring
    {
        MPoint center;
        MVector normal;
        double radius, influence;
    };
    std::vector<Ring> rings;

    void drawPinAnchors(Draw& draw, float scale) const
    {
        // Each stretch starts at the world-space bind point. Batch the crosses
        // and keep them a constant screen size as the camera moves.
        if(!stretches.ends.length()) return;
        const bool dense = pins.dense();
        MPointArray crosses;
        crosses.setSizeIncrement(1024);
        for(unsigned i = 0; i < stretches.ends.length(); i += 2)
        {
            const auto& anchor = stretches.ends[i];
            const double radius = (dense ? 2 : 6) * scale * camera.pixelAt(anchor);
            if(radius <= 0) continue;
            const auto x = radius * camera.right, y = radius * camera.up;
            crosses.append(anchor - x);
            crosses.append(anchor + x);
            crosses.append(anchor - y);
            crosses.append(anchor + y);
        }
        if(!crosses.length()) return;
        if(!dense)
        {
            draw.setColor(outline);
            draw.setLineWidth(4.f * scale);
            draw.lineList(crosses, false);
        }
        draw.setColor(anchorColor);
        draw.setLineWidth(dense ? 1.f : 2.f * scale);
        draw.lineList(crosses, false);
    }

    std::vector<bool> readFixed(const MObject& cloth, const WeightSurface& surface,
                                const MPointArray& points)
    {
        std::vector<bool> mask(surface.count);
        const auto hash = MPlug(cloth, Cloth::restTopology).asString();
        if(!hash.length() || MPlug(cloth, Cloth::noFixed).asBool()) return mask;
        if(hash.asUTF8() != surface.hash)
            throw std::runtime_error("Input topology changed. Check fixed vertices.");
        MStatus status;
        auto data = MPlug(cloth, Cloth::fixed).asMObject();
        MFnIntArrayData ids(data, &status);
        check(status, "Read fixed vertices");
        for(unsigned i = 0; i < ids.length(); ++i)
        {
            const unsigned id = ids[i];
            if(id >= surface.count) throw std::runtime_error("Invalid fixed vertex.");
            mask[id] = true;
            fixed.add(points[id], 1);
        }
        return mask;
    }

    void readConstraint(const MObject& node, const WeightSurface& surface,
                        const MPointArray& points, const std::vector<bool>& mask)
    {
        const auto weights = readWeights(weightChannel(node), surface.hash, surface.count);
        const bool pin = MPlug(node, Constraint::kind).asShort() == Constraint::Pin;
        Binding binding;
        binding.node = node;
        binding.strength = Constraint::strength;
        const double strength = driveStrength(binding);
        DriveChannel info;
        const auto inverse = constraintTarget(info, binding);
        if(binding.surface)
        {
            for(unsigned i = 0; i < surface.count; ++i)
                if(!mask[i] && weights[i]) binding.indices.push_back(i);
            resolveSurface(binding, surface.count);
            std::vector<Binding> selected;
            selected.push_back(std::move(binding));
            const auto sample = sampleDrives(selected, {}, surface.triangles, surface.count);
            const auto& ids = selected.front().indices;
            // Dense maps show representative rings, with links on every point.
            const auto stride = std::max<std::size_t>(1, (ids.size()+31)/32);
            for(std::size_t j = 0; j < ids.size(); ++j)
            {
                const auto i = ids[j];
                const auto* t = &sample.targets[3*j];
                const double influence = strength * weights[i];
                driven.add(points[i], influence);
                MPoint center(100*t[0], 100*t[1], 100*t[2]);
                offsets.add(points[i], center, influence);
                if(info.slideRadius > 0 && j % stride == 0)
                {
                    const auto* normal = &sample.normals[3*j];
                    rings.push_back({center, MVector(normal[0], normal[1], normal[2]),
                                     100*info.slideRadius, influence});
                }
            }
            return;
        }
        if(!binding.mesh.isNull())
        {
            const auto targets = goalPositions(binding, surface.triangles, surface.count);
            for(unsigned i = 0; i < surface.count; ++i)
            {
                if(mask[i] || !weights[i]) continue;
                const double influence = strength * weights[i];
                driven.add(points[i], influence);
                const auto t = &targets[3*i];
                offsets.add(points[i], MPoint(100*t[0],100*t[1],100*t[2]), influence);
            }
            return;
        }
        MStatus status;
        auto data = MPlug(node, Constraint::bindPositions).asMObject();
        MFnPointArrayData bound(data, &status);
        if(!status || bound.length() != surface.count)
            throw std::runtime_error("Check bound positions.");
        const auto target = pin ? MMatrix::identity : worldMatrix(MPlug(node, Constraint::target));
        const auto transform = inverse * target;
        const auto normal = binding.hold ? holdNormal(target) : MVector();
        MVector center;
        double total = 0;
        for(unsigned i = 0; i < surface.count; ++i)
        {
            if(mask[i] || !weights[i]) continue;
            const double influence = strength * weights[i];
            if(pin)
            {
                pins.add(points[i], influence);
                stretches.add(bound[i], points[i], influence);
                continue;
            }
            driven.add(points[i], influence);
            // Each vertex retains its own offset, even when the controller is far away.
            const MPoint destination = bound[i] * transform;
            const auto nearest = binding.hold ? holdProjection(points[i], destination, normal) : destination;
            offsets.add(points[i], nearest, influence);
            center += MVector(destination) * weights[i];
            total += weights[i];
        }
        if(total > 0) controllers.add(MPoint(center / total), MPoint::origin * target, strength);
    }

    struct OtherSide
    {
        MObject cloth;
        std::string topology;
        MPointArray points;
        bool shown = false;
    };

    void readStitch(const MObject& node, const Network& n, M3dView& view, const WeightSurface& surface,
                    const MPointArray& points, OtherSide& other)
    {
        if(!MPlug(node, StitchNode::enabled).asBool()) return;
        const auto binding = stitchBinding(node);
        const bool first = binding.first == n.cloth;
        const auto peer = first ? binding.second : binding.first;
        const auto& s = binding.stitch;
        if(peer != n.cloth)
        {
            // Reuse a peer mesh for all seams in the joint pair this frame.
            if(other.cloth != peer)
            {
                auto networkB = network(MFnDependencyNode(peer).name());
                MDagPath path;
                check(MDagPath::getAPathTo(networkB.result, path), "Find stitched cloth");
                other.shown = visible(view, path);
                if(other.shown)
                {
                    other.topology = weightSurface(weightChannel(peer), networkB).hash;
                    check(MFnMesh(path).getPoints(other.points, MSpace::kWorld), "Read stitched cloth");
                }
                other.cloth = peer;
            }
            if(!other.shown) return;
        }
        const auto& a = first ? points : other.points;
        const auto& b = binding.second == n.cloth ? points : other.points;
        if(MPlug(node, StitchNode::topologyA).asString().asUTF8() != (first ? surface.hash : other.topology)
           || MPlug(node, StitchNode::topologyB).asString().asUTF8() !=
               (binding.second == n.cloth ? surface.hash : other.topology)
           || s.a.empty() || s.b.empty())
            throw std::runtime_error("Stitch topology changed. Recreate the stitch.");
        const auto frame = MAnimControl::currentTime().as(MTime::uiUnit()) - MPlug(n.solver, Solver::start).asInt();
        const auto last = s.release();
        for(const auto& link : s.links())
        {
            const auto& points = link.fromB ? b : a;
            const auto& edge = link.fromB ? a : b;
            if(link.point >= points.length() || link.edge0 >= edge.length() || link.edge1 >= edge.length())
                throw std::runtime_error("Invalid stitch indices.");
            const auto active = frame > link.start && (!last || frame <= last) ? 1. : 0.;
            const auto& p = points[link.point];
            const auto q = edge[link.edge0] + (edge[link.edge1] - edge[link.edge0]) * link.mix;
            threads.add(p, q, active);
            punctures.add(p, active);
            punctures.add(q, active);
        }
    }

    void read(const MObject& cloth, M3dView& view)
    {
        const auto n = network(MFnDependencyNode(cloth).name());
        MDagPath path;
        check(MDagPath::getAPathTo(n.result, path), "Find displayed cloth");
        if(!visible(view, path)) return;
        camera.read(view);
        const auto surface = weightSurface(weightChannel(cloth), n);
        MPointArray points;
        check(MFnMesh(path).getPoints(points, MSpace::kWorld), "Read displayed points");
        if(points.length() != surface.count) throw std::runtime_error("Display topology changed.");
        const auto mask = readFixed(cloth, surface, points);
        MPlugArray connections;
        OtherSide other;
        plug(cloth, "message").destinations(connections);
        for(unsigned i = 0; i < connections.length(); ++i)
        {
            auto node = connections[i].node();
            const auto attr = connections[i].attribute();
            try
            {
                if(attr == Constraint::cloth) readConstraint(node, surface, points, mask);
                else if(attr == StitchNode::clothA ||
                        (attr == StitchNode::clothB && MPlug(node, StitchNode::clothA).source().node() != cloth))
                    readStitch(node, n, view, surface, points, other);
            }
            catch(const std::exception& e)
            {
                // A new Grab may still be waiting for a target. Keep other channels visible.
                if(!warning.length()) warning = MFnDependencyNode(node).name() + ": " + utf8(e.what());
            }
        }
    }

    void draw(Draw& draw, float scale) const
    {
        draw.beginDrawable(Draw::kNonSelectable);
        draw.beginDrawInXray();
        stretches.draw(draw, Draw::kDashed);
        controllers.draw(draw, Draw::kShortDashed);
        offsets.draw(draw, Draw::kSolid);
        threads.draw(draw, Draw::kSolid);
        draw.setLineStyle(Draw::kSolid);
        draw.setLineWidth(scale);
        for(const auto& ring : rings)
        {
            draw.setColor(tint(targetColor, ring.influence));
            draw.circle(ring.center, ring.normal, ring.radius, 32, false);
        }
        drawPinAnchors(draw, scale);
        pins.draw(draw, camera, 7.f, scale);
        driven.draw(draw, camera, 5.f, scale);
        punctures.draw(draw, camera, 4.f, scale);
        fixed.draw(draw, camera, 6.f, scale);
        draw.endDrawInXray();
        draw.endDrawable();
    }
};

class Markers final : public MHWRender::MUserRenderOperation
{
public:
    DisplayFrame frame;
    float scale = 1;
    Markers() : MUserRenderOperation("pyrrhaConstraintMarkers") {}
    MStatus execute(const MHWRender::MDrawContext&) override { return MS::kSuccess; }
    bool hasUIDrawables() const override { return true; }
    void addUIDrawables(Draw& draw, const MHWRender::MFrameContext&) override { frame.draw(draw, scale); }
};

class Display final : public MHWRender::MRenderOverride
{
    Markers* markers = nullptr; // Owned by mOperations.
public:
    MObjectHandle cloth;
    float scale = 1;
    MString warning;
    Display() : MRenderOverride(displayName) {}
    MString uiName() const override { return "Pyrrha Constraints"; }
    MHWRender::DrawAPI supportedDrawAPIs() const override { return MHWRender::kAllDevices; }

    MStatus setup(const MString& destination) override
    {
        if(!markers)
        {
            Renderer::theRenderer()->getStandardViewportOperations(mOperations);
            auto pass = std::make_unique<Markers>();
            if(!mOperations.insertBefore(MHWRender::MRenderOperation::kStandardHUDName, pass.get()))
                return MS::kFailure;
            markers = pass.release();
        }
        markers->frame = DisplayFrame{};
        markers->scale = scale;
        M3dView view;
        if(!cloth.isValid() || !M3dView::getM3dViewFromModelPanel(destination, view)) return MS::kSuccess;
        try
        {
            markers->frame.read(cloth.object(), view);
            warning = markers->frame.warning;
        }
        catch(const std::exception& e)
        {
            markers->frame = DisplayFrame{};
            warning = utf8(e.what());
        }
        return MS::kSuccess;
    }
};

std::unique_ptr<Display> display;

unsigned updateViews(bool enable, bool refresh)
{
    unsigned attached = 0;
    for(unsigned i = 0; i < M3dView::numberOf3dViews(); ++i)
    {
        M3dView view;
        if(!M3dView::get3dView(i, view)) continue;
        auto current = view.renderOverrideName();
        if(current == displayName)
        {
            if(!enable && view.setRenderOverrideName("")) view.scheduleRefresh();
            else
            {
                ++attached;
                if(refresh) view.scheduleRefresh();
            }
        }
        else if(enable && !current.length() && view.getRendererName(nullptr) == M3dView::kViewport2Renderer
                && view.setRenderOverrideName(displayName))
        {
            ++attached;
            view.scheduleRefresh();
        }
    }
    return attached;
}

class ShowConstraints final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read display options");
            if(flags.isFlagSet("-off")) return stopConstraintDisplay();
            if(MGlobal::mayaState() != MGlobal::kInteractive || !Renderer::theRenderer())
                throw std::runtime_error("Constraint display requires Viewport 2.0.");
            MString name;
            check(flags.getFlagArgument("-cl", 0, name), "Specify a cloth");
            auto cloth = named(name);
            if(MFnDependencyNode(cloth).typeId() != Cloth::id)
                throw std::runtime_error("Specify a pyrCloth node.");
            if(!display)
            {
                auto created = std::make_unique<Display>();
                check(Renderer::theRenderer()->registerOverride(created.get()), "Register constraint display");
                display = std::move(created);
            }
            double scale = 1;
            if(flags.isFlagSet("-s")) check(flags.getFlagArgument("-s", 0, scale), "Read marker scale");
            const auto size = static_cast<float>(std::clamp(scale, 1., 3.));
            const bool changed = display->cloth.object() != cloth || display->scale != size;
            display->scale = size;
            display->cloth = cloth;
            if(!updateViews(true, changed || flags.isFlagSet("-rf")))
            {
                stopConstraintDisplay();
                throw std::runtime_error("Use a standard Viewport 2.0 panel.");
            }
            setResult(display->warning);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

MStatus stopConstraintDisplay()
{
    if(!display) return MS::kSuccess;
    if(auto renderer = Renderer::theRenderer())
    {
        if(updateViews(false, false)) return MS::kFailure;
        auto status = renderer->deregisterOverride(display.get());
        if(!status) return status;
    }
    display.reset();
    return MS::kSuccess;
}

MSyntax constraintDisplaySyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-off", "-disable");
    syntax.addFlag("-rf", "-refresh");
    syntax.addFlag("-s", "-scale", MSyntax::kDouble);
    return syntax;
}

void* constraintDisplayCommand() { return new ShowConstraints; }
}

#include "input.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/clearance.h>
#include <pyrrha/contact_cache.h>

#include <maya/M3dView.h>
#include <maya/MAnimControl.h>
#include <maya/MCallbackIdArray.h>
#include <maya/MDGMessage.h>
#include <maya/MEventMessage.h>
#include <maya/MPointArray.h>
#include <maya/MFrameContext.h>
#include <maya/MHWGeometry.h>
#include <maya/MObjectHandle.h>
#include <maya/MPxContext.h>
#include <maya/MPxContextCommand.h>
#include <maya/MSceneMessage.h>
#include <maya/MUIDrawManager.h>
#include <maya/MUintArray.h>
#include <maya/MUuid.h>

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <sstream>

namespace pyrrha::maya
{
namespace
{
using Draw = MHWRender::MUIDrawManager;

struct Options
{
    int body = 0, mode = 0;
    double scale = 0;
    bool peakOnly = false;
    MString cloth, job, collider;

    explicit Options(const MArgParser& flags)
    {
        check(flags.getFlagArgument("-cl", 0, cloth), "Choose a cloth");
        check(flags.getFlagArgument("-jb", 0, job), "Choose the attached job");
        check(flags.getFlagArgument("-id", 0, collider), "Choose a recorded collider");
        check(flags.getFlagArgument("-bi", 0, body), "Choose a collider index");
        check(flags.getFlagArgument("-md", 0, mode), "Choose a display mode");
        check(flags.getFlagArgument("-sc", 0, scale), "Choose a vector scale");
        check(flags.getFlagArgument("-pk", 0, peakOnly), "Choose a vector filter");
        if(body < 0 || mode < 0 || mode > 2 || !std::isfinite(scale) || scale < 0 || scale > 1000)
            throw std::runtime_error("Invalid contact display settings.");
    }
};

// Emit shared edges only once.
MUintArray wire(const Indices& triangles)
{
    std::vector<std::pair<unsigned, unsigned>> edges;
    edges.reserve(triangles.size());
    for(std::size_t i = 0; i < triangles.size(); i += 3)
        for(unsigned k = 0; k < 3; ++k)
            edges.emplace_back(std::minmax(triangles[i+k], triangles[i+(k+1)%3]));
    std::sort(edges.begin(), edges.end());
    edges.erase(std::unique(edges.begin(), edges.end()), edges.end());
    MUintArray indices;
    indices.setLength(static_cast<unsigned>(2 * edges.size()));
    unsigned next = 0;
    for(auto edge : edges)
    {
        indices[next++] = edge.first;
        indices[next++] = edge.second;
    }
    return indices;
}

MPoint cm(const Positions& xyz, unsigned i)
{
    return MPoint(100.0*xyz[3*i], 100.0*xyz[3*i+1], 100.0*xyz[3*i+2]);
}

class Recording
{
    Options options;
    MObjectHandle cloth, cache, result;
    MString relative;
    fs::path file, manifest;
    fs::file_time_type opened, sampled;
    std::unique_ptr<ContactCache> reader;
    MUintArray lines;
    MPointArray target, observed, vectors;
    MPoint peakStart, peakEnd;
    int first = 0, last = 0;
    std::optional<int> displayed;
    MString message, peakLabel;
    std::string outputHash, owner;

    void sample(int frame, fs::file_time_type stamp)
    {
        auto data = reader->read(frame);
        const auto& body = data.at(options.body);
        const auto count = static_cast<unsigned>(body.target.size()/3);
        // At normal camera distances the meshes are often less than one
        // pixel apart. Split each edge between two true 3D segments so one
        // color cannot hide the entire second surface.
        target.setLength(options.mode == 2 ? 0 : lines.length());
        observed.setLength(options.mode == 1 ? 0 : lines.length());
        for(unsigned j = 0; j < lines.length(); j += 2)
        {
            auto a = lines[j], b = lines[j+1];
            if(target.length())
            {
                const auto x = cm(body.target, a), y = cm(body.target, b);
                target[j] = x;
                target[j+1] = options.mode == 0 ? x+(y-x)*0.5 : y;
            }
            if(observed.length())
            {
                const auto x = cm(body.observed, a), y = cm(body.observed, b);
                observed[j] = options.mode == 0 ? x+(y-x)*0.5 : x;
                observed[j+1] = y;
            }
        }
        const auto peak = trackingError(body.observed, body.target);
        vectors.setLength(options.scale > 0 && !options.peakOnly ? count*2 : 0);
        for(unsigned i = 0; i < vectors.length()/2; ++i)
        {
            auto start = cm(body.target, i);
            vectors[2*i] = start;
            vectors[2*i+1] = start + (cm(body.observed, i) - start) * options.scale;
        }
        const auto v = static_cast<unsigned>(peak.vertex);
        peakStart = cm(body.target, v);
        peakEnd = peakStart + (cm(body.observed, v) - peakStart) * options.scale;
        std::ostringstream value;
        value.imbue(std::locale::classic());
        value << "ok|" << frame << '|' << std::setprecision(12) << peak.distance*1000 << '|' << peak.vertex;
        message = utf8(value.str());
        std::ostringstream label;
        label.imbue(std::locale::classic());
        label << 'v' << peak.vertex << "   " << std::setprecision(4) << peak.distance*1000
              << " mm   x" << options.scale;
        peakLabel = utf8(label.str());
        sampled = stamp;
        displayed = frame;
    }

    MString hide(const char* reason)
    {
        displayed.reset();
        return reason;
    }

public:
    explicit Recording(const Options& settings) : options(settings)
    {
        auto nodes = network(options.cloth);
        cloth = MObjectHandle(nodes.cloth);
        cache = MObjectHandle(nodes.cache);
        result = MObjectHandle(nodes.result);
        owner = MFnDependencyNode(nodes.cloth).uuid().asString().asUTF8();
        relative = MPlug(nodes.cache, Cache::path).asString();
        manifest = contactResultPath(relative);
        file = manifest.parent_path() / "output/contact.bin";
        opened = fs::last_write_time(manifest);
        auto record = loadResult(manifest, false);
        const auto& spec = record.spec;
        if(!spec.hasMotion() || spec.clothId != owner || spec.jobId != options.job.asUTF8()
           || spec.jobId != record.directory.filename().u8string()
           || spec.physics->colliders.at(options.body).id != options.collider.asUTF8()
           || record.outputHash != MPlug(nodes.cache, Cache::checksum).asString().asUTF8())
            throw std::runtime_error("The mounted version changed. Refresh the cache list.");
        first = spec.start;
        last = spec.end;
        outputHash = record.outputHash;
        reader = std::make_unique<ContactCache>(record);
        lines = wire(reader->triangles().at(options.body));
    }

    MString synchronize()
    {
        try
        {
            if(!cloth.isValid() || !cache.isValid() || !result.isValid()) return hide("changed");
            auto node = cache.object();
            if(!MPlug(node, Cache::enabled).asBool() || MPlug(node, Cache::path).asString() != relative
               || MPlug(node, Cache::identity).asString().asUTF8() != owner
               || MPlug(node, Cache::checksum).asString().asUTF8() != outputHash
               || contactResultPath(relative) != manifest || fs::last_write_time(manifest) != opened)
                return hide("changed");
            const auto time = MAnimControl::currentTime().as(MTime::uiUnit());
            const auto rounded = std::round(time);
            if(!std::isfinite(time) || std::abs(time-rounded) > 1e-8) return hide("fraction");
            if(rounded < first || rounded > last) return hide("range");
            if(MPlug(node, Cache::status).asString() != "cache"
               || std::abs(MPlug(node, Cache::time).asMTime().as(MTime::uiUnit())-time) > 1e-8)
                return hide("input");
            const auto stamp = fs::last_write_time(file);
            if(displayed != int(rounded) || sampled != stamp) sample(int(rounded), stamp);
            return message;
        }
        catch(const std::exception&) { return hide("damaged"); }
    }

    void render(Draw& draw, const MHWRender::MFrameContext& view)
    {
        synchronize();
        if(!displayed) return;
        draw.beginDrawable(Draw::kNonSelectable);
        draw.beginDrawInXray();
        draw.setDepthPriority(MHWRender::MRenderItem::sActiveWireDepthPriority);
        if(options.mode != 2)
        {
            draw.setColor(MColor(1.0f, 0.04f, 0.65f));
            draw.setLineWidth(1.45f);
            draw.lineList(target, false);
        }
        if(options.mode != 1)
        {
            draw.setColor(MColor(0.f, 0.95f, 1.f));
            draw.setLineWidth(1.45f);
            draw.lineList(observed, false);
        }
        if(options.scale > 0 && peakStart != peakEnd)
        {
            draw.setColor(MColor(1.f, 0.82f, 0.01f));
            draw.setLineWidth(1.5f);
            if(vectors.length()) draw.lineList(vectors, false);
            draw.setLineWidth(3.f);
            draw.line(peakStart, peakEnd);
        }
        draw.endDrawInXray();
        if(options.scale > 0 && peakStart != peakEnd)
        {
            double x, y;
            view.worldToViewport(peakStart, x, y);
            int left, bottom, width, height;
            if(view.getViewportDimensions(left, bottom, width, height)
               && x > 0 && y > 0 && x < width && y < height)
            {
                const MPoint start(x, y, 0);
                const double size = std::clamp(height / 960.0, 1.0, 2.5);
                MColor background(0.045f, 0.055f, 0.07f, 0.95f);
                draw.setColor(background);
                draw.setLineWidth(float(5*size));
                draw.circle2d(start, 11*size, 32, false);
                draw.setColor(MColor(1.f, 0.83f, 0.05f));
                draw.setLineWidth(float(2.5*size));
                draw.circle2d(start, 11*size, 32, false);
                const int box[] = {int(232*size), int(26*size)};
                draw.setFontSize(static_cast<unsigned>(14*size));
                const double mid = std::clamp(x, 118*size, std::max(118*size, width-118*size));
                draw.text2d(MPoint(mid, y+48*size > height ? y-45*size : y+19*size, 0),
                            peakLabel, Draw::kCenter, box, &background, true);
            }
        }
        draw.endDrawable();
    }
};

class Review final : public MPxContext
{
    MCallbackIdArray callbacks;
    std::unique_ptr<Recording> recording;
    MCallbackId redraw = 0;

    void clear()
    {
        if(redraw) MMessage::removeCallback(redraw);
        redraw = 0;
        MMessage::removeCallbacks(callbacks);
        callbacks.clear();
        recording.reset();
    }

    static void refresh(void* data)
    {
        auto& self = *static_cast<Review*>(data);
        MMessage::removeCallback(self.redraw);
        self.redraw = 0;
        if(self.recording) M3dView::active3dView().refresh(false, true);
    }

    void invalidate()
    {
        if(!redraw) redraw = MEventMessage::addEventCallback("idle", refresh, this);
    }

    static void leave(void* data)
    {
        static_cast<Review*>(data)->clear();
        MGlobal::executeCommandOnIdle(
            "if (`currentCtx` == \"pyrContactReview\") setToolTo selectSuperContext;");
    }

    static void changed(MTime&, void* data) { static_cast<Review*>(data)->invalidate(); }

public:
    Review() { setTitleString("Pyrrha Contact Review"); }
    ~Review() override { clear(); }

    void configure(const MArgParser& flags)
    {
        recording = std::make_unique<Recording>(Options(flags));
        if(callbacks.length()) invalidate();
    }

    MString status()
    {
        if(!recording) return "changed";
        return recording->synchronize();
    }

    void toolOnSetup(MEvent&) override
    {
        if(!recording) return leave(this);
        setHelpString("Recorded contact surfaces: magenta target, cyan solver, yellow deviation. Q exits.");
        callbacks.append(MSceneMessage::addCallback(MSceneMessage::kBeforeNew, leave, this));
        callbacks.append(MSceneMessage::addCallback(MSceneMessage::kBeforeOpen, leave, this));
        callbacks.append(MDGMessage::addTimeChangeCallback(changed, this));
        invalidate();
    }

    void toolOffCleanup() override
    {
        clear();
        M3dView::scheduleRefreshAllViews();
    }

    MStatus drawFeedback(Draw& draw, const MHWRender::MFrameContext& view) override
    {
        if(recording) recording->render(draw, view);
        return MS::kSuccess;
    }
};

class ReviewCommand final : public MPxContextCommand
{
    Review* review = nullptr;
public:
    MPxContext* makeObj() override { return review = new Review; }

    MStatus appendSyntax() override
    {
        auto spec = syntax();
        spec.addFlag("-cl", "-cloth", MSyntax::kString);
        spec.addFlag("-jb", "-jobId", MSyntax::kString);
        spec.addFlag("-id", "-colliderId", MSyntax::kString);
        spec.addFlag("-bi", "-bodyIndex", MSyntax::kLong);
        spec.addFlag("-md", "-mode", MSyntax::kLong);
        spec.addFlag("-sc", "-errorScale", MSyntax::kDouble);
        spec.addFlag("-pk", "-peakOnly", MSyntax::kBoolean);
        return spec.addFlag("-st", "-status");
    }

    MStatus doEditFlags() override
    {
        try
        {
            if(!review) return MS::kFailure;
            if(parser().isFlagSet("-cl")) review->configure(parser());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus doQueryFlags() override
    {
        return review ? setResult(review->status()) : MS::kFailure;
    }
};
}

void* reviewCommand() { return new ReviewCommand; }
}

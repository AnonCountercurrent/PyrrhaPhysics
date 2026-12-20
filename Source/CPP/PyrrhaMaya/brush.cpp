#include "brush.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MArgList.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMesh.h>
#include <maya/MPxToolCommand.h>

namespace pyrrha::maya
{
namespace
{
Positions displayed(const MDagPath& path)
{
    MPointArray points;
    check(MFnMesh(path).getPoints(points, MSpace::kWorld), "Read displayed mesh");
    Positions xyz(3ull * points.length());
    for(unsigned i = 0; i < points.length(); ++i)
        for(unsigned axis = 0; axis < 3; ++axis)
            xyz[3*i+axis] = static_cast<float>(points[i][axis] * 0.01);
    return xyz;
}

class PaintStroke final : public MPxToolCommand
{
    MDGModifier edit;
    bool written = false;
public:
    PaintStroke() { setCommandString("pyrBrushStroke"); }
    bool isUndoable() const override { return written; }

    void apply(BrushTarget& target, const Stroke& stroke)
    {
        target.commit(edit, stroke);
        check(redoIt(), "Commit weight stroke");
        written = true;
    }

    MStatus record(MArgList& journal) { return doFinalize(journal); }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read stroke arguments");
            MString name;
            check(flags.getFlagArgument("-nd", 0, name), "Specify a weight owner");
            BrushTarget target(named(name));
            auto selected = target.selection(flags.isFlagSet("-so"));
            Stroke stroke(target.mesh(), parseBrush(flags), target.read(), selected);
            auto count = flags.numberOfFlagUses("-d");
            if(!count) throw std::runtime_error("Specify a triangle hit.");
            for(unsigned i = 0; i < count; ++i)
            {
                MArgList hit;
                check(flags.getFlagArgumentList("-d", i, hit), "Read brush hit");
                auto face = static_cast<std::uint32_t>(hit.asInt(0));
                stroke.dab(face, target.mesh().point(face, hit.asDouble(1), hit.asDouble(2)));
            }
            if(!stroke.changes().empty()) apply(target, stroke);
            setResult(static_cast<int>(stroke.changes().size()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto status = edit.doIt();
        if(!status) edit.undoIt();
        return status;
    }
};
}

BrushTarget::BrushTarget(const MObject& owner) : channel(editableChannel(owner)), node(owner)
{
    validate(true);
    updateSurface();
}

Network BrushTarget::validate(bool create)
{
    if(!node.isValid()) throw std::runtime_error("Weight owner was removed.");
    auto current = editableChannel(node.object());
    if(current.cloth != channel.cloth) throw std::runtime_error("Weight owner changed.");
    MFnDependencyNode fn(current.node);
    if(fn.isFromReferencedFile() || fn.isLocked() ||
       MPlug(current.node, current.weights).isLocked() || MPlug(current.node, current.topology).isLocked())
        throw std::runtime_error("Choose an editable, unlocked weight channel.");
    auto n = weightMeshes(current);
    if(!create && (!output.isValid() || n.result != output.object()))
        throw std::runtime_error("Paint output changed. Reopen the paint tool.");
    if(create)
    {
        output = MObjectHandle(n.result);
        check(MFnDagNode(n.result).getPath(path), "Get paint target");
    }
    return n;
}

void BrushTarget::updateSurface()
{
    auto geometry = weightSurface(channel,validate(false));
    if(surface && (surface->size()!=geometry.count || signature!=geometry.hash))
        throw std::runtime_error("Topology changed. Exit the paint tool and rebind.");
    signature = geometry.hash;
    starts = std::move(geometry.start);
    if(!surface || surface->indices()!=geometry.triangles)
        surface = std::make_unique<BrushSurface>(displayed(path), std::move(geometry.triangles));
    else
        surface->update(displayed(path));
    if(surface->size()!=geometry.count) throw std::runtime_error("Displayed point order changed.");
}

void BrushTarget::requireVisible() const
{
    if(!path.isVisible() || path.isTemplated())
        throw std::runtime_error(display()
            ? "Show the wrap output and disable templating before painting."
            : "Show the simulation output and disable templating before painting.");
}

int BrushTarget::triangle(int polygon, int local) const
{
    if(!display()) return polygon;
    if(polygon<0 || local<0 || 1ull+polygon>=starts.size() ||
       static_cast<unsigned>(local)>=starts[polygon+1]-starts[polygon])
        throw std::runtime_error("The displayed triangulation changed. Reopen the paint tool.");
    return static_cast<int>(starts[polygon]+local);
}

Indices BrushTarget::selection(bool restrictToSelection)
{
    if(!restrictToSelection) return {};
    auto ids = selectedVertices(validate(false));
    if(ids.empty() || ids.back() >= surface->size())
        throw std::runtime_error("Select vertices on the paint target to limit the brush.");
    return ids;
}

std::vector<double> BrushTarget::read() const
{
    if(!valid()) throw std::runtime_error("Weight owner or mesh was removed.");
    auto values = readWeights(channel, signature, static_cast<unsigned>(surface->size()));
    std::vector<double> result(values.length());
    check(values.get(result.data()), "Read brush values");
    return result;
}

void BrushTarget::commit(MDGModifier& edit, const Stroke& stroke)
{
    auto geometry = weightSurface(channel,validate(false));
    if(surface->size()!=geometry.count || signature!=geometry.hash ||
       surface->indices()!=geometry.triangles || read()!=stroke.before() ||
       displayed(path)!=surface->positions())
        throw std::runtime_error("Geometry or weights changed during painting. Stroke cancelled.");
    MDoubleArray values(stroke.values().data(),geometry.count);
    storeWeights(edit, channel, signature, values);
}

void addBrushFlags(MSyntax& syntax)
{
    syntax.addFlag("-nd", "-node", MSyntax::kString);
    syntax.addFlag("-m", "-mode", MSyntax::kString);
    syntax.addFlag("-r", "-radiusCm", MSyntax::kDouble);
    syntax.addFlag("-v", "-value", MSyntax::kDouble);
    syntax.addFlag("-op", "-opacity", MSyntax::kDouble);
    syntax.addFlag("-hd", "-hardness", MSyntax::kDouble);
    syntax.addFlag("-so", "-selectedOnly");
}

Brush parseBrush(const MArgParser& flags)
{
    Brush brush;
    if(flags.isFlagSet("-m"))
    {
        MString mode;
        check(flags.getFlagArgument("-m", 0, mode), "Read brush mode");
        if(mode == "replace") brush.mode = BrushMode::Replace;
        else if(mode == "add") brush.mode = BrushMode::Add;
        else if(mode == "smooth") brush.mode = BrushMode::Smooth;
        else throw std::runtime_error("Choose replace, add or smooth.");
    }
    auto number = [&](const char* flag, double& value) {
        if(flags.isFlagSet(flag)) check(flags.getFlagArgument(flag, 0, value), "Read brush parameter");
    };
    if(flags.isFlagSet("-r"))
    {
        number("-r", brush.radius);
        brush.radius *= 0.01;
    }
    number("-v", brush.value);
    number("-op", brush.opacity);
    number("-hd", brush.hardness);
    return brush;
}

MSyntax brushSyntax()
{
    MSyntax syntax;
    addBrushFlags(syntax);
    syntax.addFlag("-d", "-dabHit", MSyntax::kLong, MSyntax::kDouble, MSyntax::kDouble);
    syntax.makeFlagMultiUse("-d");
    return syntax;
}

void* brushCommand() { return new PaintStroke; }

void commitToolStroke(MPxToolCommand* command, BrushTarget& target,
                      const Stroke& stroke, MArgList& journal)
{
    if(!command) throw std::runtime_error("Cannot create a weight stroke.");
    auto* paint = static_cast<PaintStroke*>(command);
    paint->apply(target, stroke);
    auto status = paint->record(journal);
    if(!status) paint->undoIt();
    check(status, "Record weight stroke");
}
}

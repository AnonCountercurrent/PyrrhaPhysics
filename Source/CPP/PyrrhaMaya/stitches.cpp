#include "stitches.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/stitch_preview.h>
#include <nlohmann/json.hpp>
#include <maya/MAnimControl.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMesh.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MPointArray.h>
#include <cmath>
#include <maya/MPxCommand.h>
#include <maya/MUuid.h>

#include <algorithm>
#include <charconv>

namespace pyrrha::maya
{
namespace
{
using N = StitchNode;

MString identity(const MObject& node)
{
    return MFnDependencyNode(node).uuid().asString();
}

MObject owner(const MObject& node, const MObject& link, const MObject& stored)
{
    const auto source = MPlug(node, link).source();
    if(source.isNull() || MFnDependencyNode(source.node()).typeId() != Cloth::id ||
       source != plug(source.node(), "message") || identity(source.node()) != MPlug(node, stored).asString())
        throw std::runtime_error("Stitch owner changed. Recreate the stitch.");
    return source.node();
}

Indices readSide(const MObject& node, const MObject& attr)
{
    MStatus status;
    auto data = MPlug(node, attr).asMObject();
    if(data.isNull()) return {};
    MFnIntArrayData stored(data, &status);
    check(status, "Missing stitch vertices");
    auto indices = stored.array();
    Indices ids;
    ids.reserve(indices.length());
    for(unsigned i = 0; i < indices.length(); ++i) ids.push_back(indices[i]);
    return ids;
}

void storeArray(MDGModifier& edit, MObject node, MObject attr, const Indices& ids)
{
    MIntArray values(static_cast<unsigned>(ids.size()));
    for(unsigned i = 0; i < values.length(); ++i) values[i] = static_cast<int>(ids[i]);
    MStatus status;
    auto data = MFnIntArrayData().create(values, &status);
    check(status, "Store stitch indices");
    check(edit.newPlugValue(MPlug(node, attr), data), "Bind stitch vertices");
}

// The command accepts ordered IDs. The manager walks a selected edge chain
// before calling it. Scripts can also specify a sparse set of matching tacks.
struct Side
{
    Network nodes;
    MString hash;
    Indices ids;
    MObject mesh;
    unsigned count = 0;
    std::vector<MPoint> points;

    void resolve(const MString& name, const Side* other)
    {
        nodes = network(name);
        if(other && other->nodes.cloth == nodes.cloth)
        {
            mesh = other->mesh;
            count = other->count;
            hash = other->hash;
        }
        else
        {
            mesh = inputMesh(nodes);
            const auto triangles = meshIndices(mesh, count);
            hash = utf8(topologyHash(count, triangles));
        }
    }

    Side(MObject cloth, const Indices& vertices, const Side* other = nullptr) : ids(vertices)
    {
        resolve(MFnDependencyNode(cloth).name(),other);
        if(nodes.cloth!=cloth) throw std::runtime_error("Stitch owner changed");
    }

    Side(const MArgDatabase& flags, const char* cloth, const char* vertices, const Side* other = nullptr)
    {
        MString name, raw;
        check(flags.getFlagArgument(cloth, 0, name), "Specify both stitch garments");
        check(flags.getFlagArgument(vertices, 0, raw), "Specify both vertex lists");
        resolve(name,other);
        const std::string text = raw.asUTF8();
        const auto end = text.data() + text.size();
        auto cursor = text.data();
        for(;;)
        {
            unsigned v = 0;
            const auto field = std::from_chars(cursor, end, v);
            if(field.ec != std::errc{} || v >= count || ids.size() >= 250000 ||
               (field.ptr != end && *field.ptr != ','))
                throw std::runtime_error("Expected comma-separated stitch vertices in bounds.");
            ids.push_back(v);
            if(field.ptr == end) break;
            cursor = field.ptr + 1;
        }
    }

    void sample()
    {
        MFnMesh fn(mesh);
        const auto matrix = worldMatrix(MPlug(nodes.cloth, Cloth::matrix));
        MPointArray all;
        if(ids.size() > count/16) check(fn.getPoints(all, MSpace::kObject), "Read stitch mesh");
        points.reserve(ids.size());
        for(auto v : ids)
        {
            MPoint p;
            if(all.length()) p = all[v];
            else check(fn.getPoint(v, p, MSpace::kObject), "Read stitch vertex");
            points.push_back(p * matrix);
        }
    }

    std::vector<double> lengths() const
    {
        std::vector<double> lengths(points.size());
        for(std::size_t i = 1; i < points.size(); ++i)
            lengths[i] = lengths[i-1] + points[i].distanceTo(points[i-1]);
        return lengths;
    }

    Indices arc() const
    {
        auto lengths=this->lengths();
        if(lengths.empty() || !std::isfinite(lengths.back()) || lengths.back() <= 0)
            throw std::runtime_error("Stitch arc length needs a nondegenerate chain on each side.");
        Indices result;
        for(auto d : lengths)
            result.push_back(static_cast<unsigned>(std::round(d / lengths.back() * Stitch::arcScale)));
        return result;
    }

    void store(MDGModifier& edit, MObject node, MObject link, MObject id,
               MObject topology, MObject vertices) const
    {
        check(edit.connect(plug(nodes.cloth, "message"), MPlug(node, link)), "Link stitch");
        check(edit.newPlugValueString(MPlug(node, id), identity(nodes.cloth)), "Store stitch owner");
        check(edit.newPlugValueString(MPlug(node, topology), hash), "Store stitch topology");
        storeArray(edit, node, vertices, ids);
    }
};

std::array<double,2> directionCosts(const Side& a, const Side& b)
{
    const auto& x = a.points;
    const auto& y = b.points;
    auto cost = [&](bool reverse) {
        double sum = 0;
        auto measure = [&](std::size_t i, std::size_t j) {
            const MVector d = x[i] - y[reverse ? y.size() - 1 - j : j];
            sum += d * d;
        };
        if(x.size() == y.size())
            for(std::size_t i = 0; i < x.size(); ++i) measure(i, i);
        else
        {
            measure(0, 0);
            measure(x.size() - 1, y.size() - 1);
        }
        return sum;
    };
    return {cost(false),cost(true)};
}

Stitch proposal(Side& a, Side& b, const MArgDatabase& flags, bool& align)
{
    if(a.nodes.solver != b.nodes.solver)
        throw std::runtime_error("Choose two sides on the same solver.");
    Stitch s;
    s.id = "new";
    if(a.nodes.cloth != b.nodes.cloth) s.peer = identity(b.nodes.cloth).asUTF8();
    s.a = a.ids;
    s.b = b.ids;
    bool byLength = false;
    if(flags.isFlagSet("-ar")) check(flags.getFlagArgument("-ar", 0, align), "Read auto reverse");
    if(flags.isFlagSet("-bl")) check(flags.getFlagArgument("-bl", 0, byLength), "Read arc matching");
    if(byLength || (align && a.ids.size() > 1))
    {
        a.sample();
        b.sample();
    }
    if(byLength)
    {
        s.arcA = a.arc();
        s.arcB = b.arc();
        seam::checkIncreases(s.arcA,s.a,'A');
        seam::checkIncreases(s.arcB,s.b,'B');
    }
    s.validate(a.count);
    return s;
}

// Use the creation sampler for both directions. A saved node contributes
// its recorded knots, never new knots calculated at the current frame.
class PreviewStitch final : public MPxCommand
{
    void report(Side& a, Side& b, const Stitch& s, bool saved, bool enabled, bool reverse)
    {
        if(a.nodes.solver!=b.nodes.solver)
            throw std::runtime_error("Choose two sides on the same solver.");
        s.validate(a.count);
        if(*std::max_element(s.b.begin(),s.b.end())>=b.count)
            throw std::runtime_error("Stitch B vertices changed.");
        if(a.points.empty()) a.sample();
        if(b.points.empty()) b.sample();
        const auto costs=directionCosts(a,b);
        if(!std::isfinite(costs[0]) || !std::isfinite(costs[1]))
            throw std::runtime_error("Invalid stitch pose");
        auto side=[](const Side& x, const Indices& arc) {
            auto distances=x.lengths();
            if(!std::isfinite(distances.back())) throw std::runtime_error("Invalid chain length");
            for(auto& d:distances) d*=10; // Maya internal centimetres to mm
            return nlohmann::json{
                {"cloth",MFnDependencyNode(x.nodes.cloth).name().asUTF8()},
                {"clothId",identity(x.nodes.cloth).asUTF8()},{"topology",x.hash.asUTF8()},
                {"ids",x.ids},{"arc",arc},{"distanceMm",distances}};
        };
        nlohmann::json doc={
            {"id",s.id},{"saved",saved},{"enabled",enabled},
            {"reverse",saved ? reverse : reverse && costs[1]<costs[0]},
            {"forwardMm2",100*costs[0]},{"reverseMm2",100*costs[1]},
            {"a",side(a,s.arcA)},{"b",side(b,s.arcB)},
            {"stiffness",s.stiffness},{"gap",s.gap},{"delay",s.delayFrames},
            {"close",s.closeFrames},{"zip",s.zipFrames},{"hold",s.holdFrames},
            {"frame",MAnimControl::currentTime().as(MTime::uiUnit())},
            {"substeps",MPlug(a.nodes.solver,Solver::substeps).asInt()}};
        setResult(utf8(doc.dump()));
    }

public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read stitch preview options");
            if(flags.isFlagSet("-st"))
            {
                MString name;
                check(flags.getFlagArgument("-st",0,name),"Specify an existing stitch");
                const auto node=named(name);
                if(MFnDependencyNode(node).typeId()!=N::id || flags.numberOfFlagsUsed()!=1)
                    throw std::runtime_error("Choose only one stitch");
                auto binding=stitchBinding(node);
                auto& s=binding.stitch;
                const bool reverse=MPlug(node,N::reverseB).asBool();
                if(reverse) seam::reverseSecond(s); // return the recorded order
                Side a(binding.first,s.a), b(binding.second,s.b,&a);
                if(a.hash!=MPlug(node,N::topologyA).asString() || b.hash!=MPlug(node,N::topologyB).asString())
                    throw std::runtime_error("Stitch topology changed. Recreate the stitch.");
                report(a,b,s,true,MPlug(node,N::enabled).asBool(),reverse);
            }
            else
            {
                Side a(flags,"-ca","-va"), b(flags,"-cb","-vb",&a);
                bool align=false;
                auto s=proposal(a,b,flags,align);
                report(a,b,s,false,true,align);
            }
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};

class CreateStitch final : public MPxCommand
{
    MDGModifier edit;

public:
    bool isUndoable() const override { return true; }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto status = edit.doIt();
        if(!status) edit.undoIt();
        return status;
    }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read stitch options");
            Side a(flags, "-ca", "-va"), b(flags, "-cb", "-vb", &a);
            bool align = false;
            auto s = proposal(a,b,flags,align);
            const bool byLength = !s.arcA.empty();
            auto node = edit.createNode(N::id, &status);
            check(status, "Create stitch");
            a.store(edit, node, N::clothA, N::ownerA, N::topologyA, N::verticesA);
            b.store(edit, node, N::clothB, N::ownerB, N::topologyB, N::verticesB);
            if(byLength)
            {
                storeArray(edit, node, N::arcA, s.arcA);
                storeArray(edit, node, N::arcB, s.arcB);
            }
            if(align && a.ids.size() > 1)
            {
                const auto cost = directionCosts(a,b);
                if(cost[1]<cost[0])
                    check(edit.newPlugValueBool(MPlug(node, N::reverseB), true), "Reverse second side");
            }
            check(redoIt(), "Create stitch");
            setResult(MFnDependencyNode(node).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

StitchBinding stitchBinding(const MObject& node)
{
    StitchBinding binding;
    binding.first = owner(node, N::clothA, N::ownerA);
    binding.second = owner(node, N::clothB, N::ownerB);
    auto& s = binding.stitch;
    s.id = identity(node).asUTF8();
    if(binding.first != binding.second) s.peer = identity(binding.second).asUTF8();
    s.a = readSide(node, N::verticesA);
    s.b = readSide(node, N::verticesB);
    s.arcA = readSide(node, N::arcA);
    s.arcB = readSide(node, N::arcB);
    if(MPlug(node, N::reverseB).asBool())
    {
        seam::reverseSecond(s);
    }
    s.stiffness = MPlug(node, N::stiffness).asDouble();
    s.gap = MPlug(node, N::gap).asDouble() * .001;
    s.delayFrames = MPlug(node, N::delay).asInt();
    s.closeFrames = MPlug(node, N::closeTime).asInt();
    s.zipFrames = MPlug(node, N::zip).asInt();
    s.holdFrames = MPlug(node, N::hold).asInt();
    return binding;
}

void readStitches(Spec& spec, const Network& n)
{
    auto& stitches = spec.physics->stitches;
    const auto topology = MPlug(n.cloth, Cloth::restTopology).asString();
    for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        auto node = it.thisNode();
        if(MFnDependencyNode(node).typeId() != N::id || !MPlug(node, N::enabled).asBool()) continue;
        // Keep orphaned bindings visible to validation even if disconnected.
        if(MPlug(node, N::clothA).source().node() != n.cloth && MPlug(node, N::clothB).source().node() != n.cloth
           && MPlug(node, N::ownerA).asString().asUTF8() != spec.clothId
           && MPlug(node, N::ownerB).asString().asUTF8() != spec.clothId) continue;
        auto binding = stitchBinding(node);
        if((binding.first == n.cloth && topology != MPlug(node, N::topologyA).asString()) ||
           (binding.second == n.cloth && topology != MPlug(node, N::topologyB).asString()))
            throw std::runtime_error("Stitch topology changed. Recreate the stitch.");
        auto& s = binding.stitch;
        if(binding.first != n.cloth)
        {
            std::swap(s.a, s.b);
            std::swap(s.arcA, s.arcB);
            s.peer = identity(binding.first).asUTF8();
        }
        stitches.push_back(std::move(s));
    }
    std::sort(stitches.begin(), stitches.end(), [](const auto& a, const auto& b) { return a.id < b.id; });
}

MSyntax createStitchSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-ca", "-clothA", MSyntax::kString);
    syntax.addFlag("-cb", "-clothB", MSyntax::kString);
    syntax.addFlag("-va", "-verticesA", MSyntax::kString);
    syntax.addFlag("-vb", "-verticesB", MSyntax::kString);
    syntax.addFlag("-ar", "-autoReverse", MSyntax::kBoolean);
    syntax.addFlag("-bl", "-byLength", MSyntax::kBoolean);
    return syntax;
}

MSyntax previewStitchSyntax()
{
    auto syntax=createStitchSyntax();
    syntax.addFlag("-st","-stitch",MSyntax::kString);
    return syntax;
}

void* previewStitchCommand() { return new PreviewStitch; }
void* createStitchCommand() { return new CreateStitch; }
}

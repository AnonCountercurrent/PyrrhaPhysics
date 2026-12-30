#include "constraints.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"

#include <pyrrha/digest.h>
#include <nlohmann/json.hpp>

#include <maya/MAnimControl.h>
#include <maya/MDGContext.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnPointArrayData.h>
#include <maya/MPxCommand.h>
#include <maya/MTime.h>

#include <algorithm>
#include <cmath>
#include <limits>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;

struct Error
{
    double max = 0, square = 0, sum = 0;
    unsigned vertex = 0, count = 0;

    void add(unsigned i, double mm, double weight)
    {
        if (weight <= 0) return;
        if (!count || mm > max)
        {
            max = mm;
            vertex = i;
        }
        ++count;
        square += weight * mm * mm;
        sum += weight;
    }

    Json data() const
    {
        if (count == 0) return {{"count", 0}};
        return {{"count", count}, {"maxMm", max}, {"vertex", vertex}, {"rmsMm", std::sqrt(square / sum)}};
    }
};

struct Preview
{
    Json report;
    MObject points;
};

double distance(const MPoint& a, const MPoint& b)
{
    double mm = a.distanceTo(b) * 10.;
    if (!(std::abs(a.w-1) < 1e-10 && std::abs(b.w-1) < 1e-10) ||
        !std::isfinite(mm) || mm > std::numeric_limits<float>::max())
        throw std::runtime_error("Invalid binding positions. Check the mesh and target.");
    return mm;
}

void includeMatrix(Digest& hash, const MMatrix& matrix)
{
    for (unsigned i = 0; i < 4; ++i)
        for (unsigned j = 0; j < 4; ++j)
            hash.update(&matrix[i][j], sizeof(double));
}

Preview inspect(const MObject& node)
{
    const auto channel = weightChannel(node);
    if (!channel.followsInput() && MPlug(node, Constraint::kind).asShort() == Constraint::Surface)
        throw std::runtime_error("Pick the surface again to renew its binding.");
    if (channel.followsInput() || MPlug(node, Constraint::kind).asShort() == Constraint::Goal)
        throw std::runtime_error("Choose a pin, attach, grab or hold constraint.");
    const auto n = weightMeshes(channel);
    Binding binding;
    binding.node = node;
    DriveChannel drive;
    const auto inverse = constraintTarget(drive, binding);
    const double frame = drive.bindFrame;
    const auto time = MAnimControl::currentTime().as(MTime::uiUnit());
    if (!std::isfinite(frame) || !(std::abs(time - frame) < 1e-7))
        throw std::runtime_error("Go to the original binding frame before checking positions.");

    std::uint32_t count = 0;
    const auto triangles = meshIndices(inputMesh(n), count);
    const auto topology = topologyHash(count, triangles);
    const auto weights = readWeights(channel, topology, count);
    const MPlug stored(node, Constraint::bindPositions);
    if (stored.isDestination()) throw std::runtime_error("Disconnect driven binding positions first.");
    const MFnDependencyNode owner(node);
    const bool writable = !owner.isLocked() && !owner.isFromReferencedFile() && !stored.isLocked();
    const bool cache = MPlug(n.cache, Cache::enabled).asBool();
    MMatrix target = MMatrix::identity;
    if (!binding.target.isNull())
    {
        // A freshly keyed transform may still have its previous normal-context value.
        // Sample it at bind time just like PickTarget without advancing the scene.
        MDGContext context(MTime(frame, MTime::uiUnit()));
        MDGContextGuard guard(context);
        target = worldMatrix(MPlug(node, Constraint::target).source());
    }
    Digest hash;
    includeMatrix(hash, inverse);
    includeMatrix(hash, target);
    Json doc = {{"constraint", identity(node)},
                {"cloth", identity(n.cloth)},
                {"topology", topology},
                {"bindFrame", frame},
                {"kind", drive.kind},
                {"vertices", count},
                {"editable", writable},
                {"source", cache ? "cache" : "input"},
                {"cache", identity(n.cache)},
                {"input", identity(n.input)},
                {"result", identity(n.result)},
                {"target", binding.target.isNull() ? std::string() : identity(binding.target)}};
    auto points = displayedPositions(n, count, triangles);
    if (cache)
    {
        Mounted mounted;
        mounted.read(n, false);
        const auto sample = mounted.verifyFrame(n, frame);
        mounted.verify(n);
        doc["job"] = mounted.result.spec.jobId;
        doc["outputHash"] = mounted.result.outputHash;
        doc["sampleFrame"] = sample.first;
        if (sample.weight > 0.)
        {
            doc["nextFrame"] = sample.second;
            doc["blend"] = sample.weight;
        }
        if (!mounted.result.substepIndexHash.empty())
            doc["substepIndexHash"] = mounted.result.substepIndexHash;
        doc["cacheSubsteps"] = mounted.result.spec.physics ? mounted.result.spec.physics->substeps : 0;
        doc["sceneSubsteps"] = MPlug(n.solver, Solver::substeps).asInt();
    }

    auto old = stored.asMObject();
    MStatus status;
    MFnPointArrayData before(old, &status);
    check(status, "Read bound positions");
    MFnPointArrayData after(points, &status);
    check(status, "Read displayed positions");
    if (before.length() != count || after.length() != count)
        throw std::runtime_error("Invalid binding position count. Recreate the constraint.");

    const auto normal = binding.hold ? holdNormal(target) : MVector();
    Error active, full, all, current, proposed;
    for (unsigned i = 0; i < count; ++i)
    {
        const auto a = before[i], b = after[i];
        const double w = weights[i], mm = distance(a, b);
        all.add(i, mm, 1.);
        active.add(i, mm, w);
        if (w == 1.) full.add(i, mm, w);
        // Drive sampling applies the original inverse even if the transform was reanimated.
        // Compare actual targets separately from untransformed stored world points.
        auto error = [&](const MPoint& base) {
            const auto anchor = (base * inverse) * target;
            return distance(binding.hold ? holdProjection(b, anchor, normal) : anchor, b);
        };
        current.add(i, error(a), w);
        proposed.add(i, error(b), w);
        const double values[] = {a.x, a.y, a.z, b.x, b.y, b.z, w};
        hash.update(values, sizeof(values));
    }
    doc["weighted"] = active.data();
    doc["full"] = full.data();
    doc["all"] = all.data();
    doc["currentTargets"] = current.data();
    doc["proposedTargets"] = proposed.data();
    doc["changed"] = all.max > 0;
    const auto bytes = doc.dump();
    hash.update(bytes.data(), bytes.size());
    doc["token"] = hash.finish();
    return {std::move(doc), points};
}

class RebindConstraint final : public MPxCommand
{
    MDGModifier edit;
    bool applied = false;

  public:
    bool isUndoable() const override { return applied; }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read binding options");
            MString name;
            check(flags.getFlagArgument("-ct", 0, name), "Specify a constraint");
            const auto node = named(name);
            auto preview = inspect(node);
            const auto& doc = preview.report;
            const auto reply = utf8(doc.dump());
            if (flags.isFlagSet("-cf"))
            {
                MString token;
                check(flags.getFlagArgument("-cf", 0, token), "Supply the preview token");
                if (doc.at("token").get<std::string>() != token.asUTF8())
                    throw std::runtime_error("Binding preview changed. Check positions again.");
                if (!doc.at("editable").get<bool>())
                    throw std::runtime_error(
                        "Choose an editable constraint and unlock its binding positions.");
                if (doc.at("weighted").at("count") == 0)
                    throw std::runtime_error("Paint at least one positive constraint weight first.");
                if (doc.at("changed").get<bool>())
                {
                    check(edit.newPlugValue(MPlug(node, Constraint::bindPositions), preview.points),
                          "Prepare binding positions");
                    check(redoIt(), "Replace binding positions");
                    applied = true;
                }
            }
            setResult(reply);
            return MS::kSuccess;
        }
        catch (const std::exception& e)
        {
            return error(e);
        }
    }

    MStatus undoIt() override { return edit.undoIt(); }

    MStatus redoIt() override
    {
        auto result = edit.doIt();
        if (!result) edit.undoIt();
        return result;
    }
};
}

MSyntax rebindConstraintSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-ct", "-constraint", MSyntax::kString);
    syntax.addFlag("-cf", "-confirm", MSyntax::kString);
    return syntax;
}

void* rebindConstraintCommand()
{
    return new RebindConstraint;
}
}

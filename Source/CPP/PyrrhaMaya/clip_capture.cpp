#include "clip_capture.h"
#include "clip_node.h"
#include "fit_scene.h"
#include "mounted.h"
#include "pose.h"
#include "sequence_watch.h"
#include <maya/MFnMesh.h>
#include <maya/MPointArray.h>
#include <maya/MTime.h>

namespace pyrrha::maya
{
namespace
{
using N = ClipNode;
using fitScene::require;

// A mesh shape may contain local point tweaks even with an intact connection.
void checkPoints(const MObject& reader, const MObject& shape)
{
    MPointArray a, b;
    check(MFnMesh(MPlug(reader, N::output).asMObject()).getPoints(a, MSpace::kObject), "Read clip points");
    check(MFnMesh(plug(shape, "outMesh").asMObject()).getPoints(b, MSpace::kObject), "Read preview points");
    require(a.length() == b.length(), "Preview vertex count differs from its reader");
    for (unsigned i = 0; i < a.length(); ++i)
        require(a[i].isEquivalent(b[i], 1.e-9), "Remove local point tweaks from the fitted preview");
}
}

void PreviewCapture::checkLinks() const
{
    require(identity(preview.input) == spec.previewId && identity(reader) == spec.readerId &&
                standaloneMesh(preview.input).parent == preview.parent,
            "Preview or reader identity changed");
    require(MPlug(reader, N::input).source() == plug(original, "outMesh") &&
                MPlug(reader, N::time).source() == plug(named(":time1"), "outTime") &&
                MPlug(reader, N::inverse).source() ==
                    plug(preview.parent, "worldInverseMatrix").elementByLogicalIndex(0) &&
                plug(preview.input, "visibility").source() == MPlug(reader, N::valid),
            "Reconnect the fitted preview to its original receiver, clock and transform");
    requireOutputLink(MPlug(reader, N::output), preview.input);
    for (auto attr : {N::package, N::hash, N::bound})
        require(!MPlug(reader, attr).isDestination(), "Use fixed preview identifiers");
    require(MPlug(reader, N::package).asString().asUTF8() == spec.clipId &&
                MPlug(reader, N::hash).asString().asUTF8() == spec.clipHash &&
                MPlug(reader, N::bound).asString().asUTF8() == identity(original),
            "Preview belongs to a different fit");
}

void PreviewCapture::compare(const fs::path& root, const std::string& id, const std::string& hash)
{
    reference =
        std::make_unique<ClipReceiverInput>(root, id, hash, Checkpoint{}, BakeInput::Verification::sampled);
    referenceHash = hash;
}

const BakeInput& PreviewCapture::snapshot() const
{
    return reference ? reference->snapshot() : writer->snapshot();
}

void PreviewCapture::compareFrame(int frame, const PoseSample& live)
{
    auto original = reference->sample(frame);
    auto mm = fitScene::compare(live.receiverPoints, original.receiverPoints, "Map receiver");
    require(mm <= 1.e-6, "Preview points changed since baking");
    maxPointMm = std::max(maxPointMm, mm);

    // A Maya reopen can round a float tangent or binormal by a few ULPs.
    // Compare the whole vector, including its handedness, without flipping.
    auto axes = [&](const Positions& a, const Positions& b) {
        require(a.size() == b.size() && a.size() % 3 == 0, "Different preview corner count");
        for (std::size_t i = 0; i < a.size(); i += 3)
        {
            double squared = 0;
            for (std::size_t j = i; j < i + 3; ++j)
            {
                const double diff = double(a[j]) - b[j];
                squared += diff * diff;
            }
            if (!(squared <= 1.e-12))
                throw std::runtime_error("Preview basis changed at corner " + std::to_string(i / 3));
            maxAxis = std::max(maxAxis, std::sqrt(squared));
        }
    };
    axes(live.receiverNormals, original.receiverNormals);
    axes(live.tangents, original.tangents);
    axes(live.bitangents, original.bitangents);
}

void PreviewCapture::open(const fs::path& root, const ClipReceiverSpec& request, const MObject& shape,
                          const MObject& target, SequenceWatch& watch)
{
    original = target;
    preview = standaloneMesh(shape);
    const auto valid = plug(preview.input, "visibility").source();
    require(preview.input != original && !valid.isNull() && valid.attribute() == N::valid &&
                MFnDependencyNode(valid.node()).typeId() == N::id,
            "Choose the fitted preview mesh");
    reader = valid.node();
    spec = request;
    spec.previewId = identity(preview.input);
    spec.readerId = identity(reader);
    checkLinks();
    watch.shape(preview.input);
    watch.upstream(reader);
    if (reference)
    {
        const auto& source = reference->spec();
        require(spec.clipId == source.clipId && spec.clipHash == source.clipHash &&
                    spec.previewId == source.previewId && spec.readerId == source.readerId,
                "Preview does not match the map receiver");
        spec.id = source.id;
        worst = reference->clip().info().first;
    }
    else
    {
        writer = std::make_unique<ClipReceiverCapture>(root, spec);
        worst = writer->clip().info().first;
    }
}

void PreviewCapture::visit(int frame, const Positions& expected)
{
    checkLinks();
    require(std::abs(MPlug(reader, N::time).asMTime().as(MTime::uiUnit()) - frame) <= 1.e-7,
            "Preview time differs from requested frame");
    auto status = MPlug(reader, N::status).asString();
    if (status != "clip" || !MPlug(reader, N::valid).asBool() || !MPlug(reader, N::enabled).asBool())
        throw std::runtime_error(std::string("Fitted preview unavailable: ") + status.asUTF8());
    auto sampled = fitScene::receiver(preview, snapshot(), frame);
    checkPoints(reader, preview.input);
    PoseSample pose;
    pose.frame = frame;
    pose.receiverPoints = std::move(sampled.xyz);
    const auto mm = fitScene::compare(pose.receiverPoints, expected, "Fitted preview");
    if (mm > peak)
    {
        peak = mm;
        worst = frame;
    }
    readReceiverAxes(preview.input, snapshot(), pose);
    if (reference)
        compareFrame(frame, pose);
    else
        writer->append(frame, pose.receiver(snapshot().mesh()));
}

void PreviewCapture::describe(nlohmann::json& result) const
{
    const auto& s = snapshot();
    result["capture"] = {{"id", spec.id},
                         {"preview", fitScene::pathOf(preview.input).asUTF8()},
                         {"reader", MFnDependencyNode(reader).name().asUTF8()},
                         {"previewId", spec.previewId},
                         {"readerId", spec.readerId},
                         {"snapshotSha256", s.hash()},
                         {"uvSet", s.spec().uvSet},
                         {"vertices", s.mesh().receiverBind.size() / 3},
                         {"triangles", s.mesh().receiverFaces.size() / 3}};
}

void PreviewCapture::finish(nlohmann::json& result)
{
    checkLinks();
    auto& data = result.at("capture");
    data["maxErrorMm"] = peak;
    data["worstFrame"] = worst;
    if (reference)
    {
        data["sha256"] = referenceHash;
        data["maxPointDifferenceMm"] = maxPointMm;
        data["maxAxisDifference"] = maxAxis;
    }
    else
        data["sha256"] = writer->finish();
}
}

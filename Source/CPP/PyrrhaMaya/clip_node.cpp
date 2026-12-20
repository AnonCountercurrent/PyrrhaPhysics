#include "clip_node.h"
#include "input.h"
#include "mesh_utils.h"
#include "scene.h"
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MFnMeshData.h>
#include <maya/MFnMesh.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MPointArray.h>
#include <maya/MIntArray.h>
#include <maya/MTime.h>
#include <algorithm>
#include <cmath>
#include <mutex>

namespace pyrrha::maya
{
namespace
{
void require(bool ok, const char* reason)
{
    if (!ok) throw std::runtime_error(reason);
}

struct FileState
{
    fs::path file;
    std::uintmax_t bytes;
    fs::file_time_type stamp;
    explicit FileState(const fs::path& p)
        : file(p), bytes(fs::file_size(file)), stamp(fs::last_write_time(file))
    {
    }
    bool current() const
    {
        return fs::is_regular_file(file) && fs::file_size(file) == bytes &&
               fs::last_write_time(file) == stamp;
    }
};

double pointError(const MObject& mesh, const MMatrix& world, const std::vector<double>& expected)
{
    MPointArray points;
    check(MFnMesh(mesh).getPoints(points, MSpace::kObject), "Read preview positions");
    require(points.length() * 3ull == expected.size(), "Wrong preview vertex count");
    double peak = 0.;
    for (unsigned i = 0; i < points.length(); ++i)
    {
        const auto w = points[i] * world;
        double distance = 0.;
        for (unsigned j = 0; j < 3; ++j)
        {
            const auto error = w[j] * .01 - expected[3ull * i + j];
            distance += error * error;
        }
        require(distance <= 1.e-12, "Preview transform loses more than 0.001 mm of precision");
        peak = std::max(peak, distance);
    }
    return 1000 * std::sqrt(peak);
}
}

// The index is shared only within this node. Point data stays on disk.
// A time sample reads and verifies the one or two needed record digests.
struct ClipNode::Reader
{
    std::mutex mutex;
    fs::path root;
    std::string id, sha;
    std::unique_ptr<FitClip> clip;
    std::vector<FileState> files;

    const FitClip& read(const std::string& value, const std::string& stamp)
    {
        const auto current = playbackRoot();
        require(!current.empty(), "Set the project containing the fit clip");
        if (clip && current == root && id == value && sha == stamp &&
            std::all_of(files.begin(), files.end(), [](const FileState& f) { return f.current(); }))
            return *clip;
        clip.reset();
        files.clear();
        root = current;
        id = value;
        sha = stamp;
        auto next = std::make_unique<FitClip>(root, id, sha);
        require(next->info().motion(), "Expected an accepted motion clip");
        auto folder = root / "data/pyrrha/fitClips" / id;
        for (auto name : {"clip.json", "clip.sha256", "original.bin", "points.bin"})
            files.emplace_back(folder / name);
        if (next->info().substeps > 1) files.emplace_back(folder / "substeps.bin");
        clip = std::move(next);
        return *clip;
    }
};

ClipNode::ClipNode() : reader(std::make_unique<Reader>())
{
}
ClipNode::~ClipNode() = default;

MStatus ClipNode::initialize()
{
    auto typed = [](const char* name, const char* shortName, MFnData::Type type, bool stored,
                    bool out = false) {
        MFnTypedAttribute attr;
        auto obj = attr.create(name, shortName, type);
        attr.setStorable(stored);
        attr.setHidden(stored);
        attr.setConnectable(!stored);
        attr.setWritable(!out);
        return obj;
    };
    input = typed("inMesh", "in", MFnData::kMesh, false);
    MFnUnitAttribute unit;
    time = unit.create("inTime", "tm", MFnUnitAttribute::kTime, 0.);
    unit.setStorable(false);
    MFnMatrixAttribute transform;
    inverse = transform.create("worldToLocal", "wtl");
    transform.setStorable(false);
    package = typed("clipId", "cid", MFnData::kString, true);
    hash = typed("manifestHash", "mhs", MFnData::kString, true);
    bound = typed("boundReceiverId", "bri", MFnData::kString, true);
    MFnNumericAttribute numeric;
    enabled = numeric.create("enabled", "en", MFnNumericData::kBoolean, true);
    numeric.setChannelBox(true);
    output = typed("outMesh", "out", MFnData::kMesh, false, true);
    status = typed("outStatus", "ost", MFnData::kString, false, true);
    valid = numeric.create("outValid", "ok", MFnNumericData::kBoolean, false);
    numeric.setWritable(false);
    numeric.setStorable(false);
    errorMm = numeric.create("outErrorMm", "err", MFnNumericData::kDouble, 0.);
    numeric.setWritable(false);
    numeric.setStorable(false);
    for (auto attr : {input, time, inverse, package, hash, bound, enabled, output, status, valid, errorMm})
    {
        auto result = addAttribute(attr);
        if (!result) return result;
    }
    for (auto src : {input, time, inverse, package, hash, bound, enabled})
        for (auto dst : {output, status, valid, errorMm})
        {
            auto result = attributeAffects(src, dst);
            if (!result) return result;
        }
    return MS::kSuccess;
}

MStatus ClipNode::compute(const MPlug& requested, MDataBlock& data)
{
    if (requested != output && requested != status && requested != valid && requested != errorMm)
        return MS::kUnknownParameter;

    MStatus code;
    MObject geometry = MFnMeshData().create(&code);
    if (!code) return code;
    MString state("disabled");
    double error = 0;
    bool shown = false;
    if (data.inputValue(enabled).asBool())
    {
        try
        {
            const std::string id = data.inputValue(package).asString().asUTF8();
            const std::string sha = data.inputValue(hash).asString().asUTF8();
            const std::string receiver = data.inputValue(bound).asString().asUTF8();
            const auto ticks = data.inputValue(time).asTime();
            const auto mesh = data.inputValue(input).asMesh();
            const auto transform = checkedMatrix(data.inputValue(inverse).asMatrix());
            const auto unit = MTime::uiUnit();
            const auto fps = MTime(1., MTime::kSeconds).as(unit);
            const auto value = ticks.as(unit);
            std::lock_guard<std::mutex> lock(reader->mutex);
            const auto& clip = reader->read(id, sha);
            const auto& m = clip.info();
            require(m.receiverId == receiver, "Clip receiver changed");
            require(std::abs(fps - m.fps) < 1.e-7, "Scene and clip frame rates differ");
            require(std::isfinite(value), "Invalid playback time");
            if (value < m.first - 1.e-9 || value > m.last + 1.e-9)
                state = "outside";
            else
            {
                require(!mesh.isNull(), "Missing receiver template");
                std::uint32_t vertices = 0;
                const auto faces = meshIndices(mesh, vertices);
                require(vertices == m.vertices && topologyHash(vertices, faces) == m.topologyHash,
                        "Receiver topology changed");
                const auto points = clip.at(std::clamp(value, double(m.first), double(m.last)));
                auto outputMesh = preciseMesh(mesh, points, transform);
                error = pointError(outputMesh, transform.inverse(), points);
                geometry = outputMesh;
                shown = true;
                state = "clip";
            }
        }
        catch (const std::exception& e)
        {
            state = MString("invalid: ") + utf8(e.what());
        }
    }
    if (!shown)
    {
        // A bare mesh-data wrapper can leave the DAG shape's old vertices
        // intact. Supply a concrete zero-face, zero-vertex mesh instead.
        MFnMesh empty;
        empty.create(0, 0, MPointArray(), MIntArray(), MIntArray(), geometry, &code);
        if (!code) return code;
    }
    auto shape = data.outputValue(output);
    auto message = data.outputValue(status);
    auto visibility = data.outputValue(valid);
    auto rounding = data.outputValue(errorMm);
    code = shape.setMObject(geometry);
    if (!code) return code;
    message.setString(state);
    visibility.setBool(shown);
    rounding.setDouble(error);
    shape.setClean();
    message.setClean();
    visibility.setClean();
    rounding.setClean();
    return MS::kSuccess;
}

// Workspace events run on the host thread. Switching projects at a
// stationary time must invalidate the evaluated output as well.
void dirtyClipPreviews()
{
    for (MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
    {
        MFnDependencyNode fn(it.thisNode());
        if (fn.typeId() != ClipNode::id) continue;
        const std::string name = fn.name().asUTF8();
        if (name.find_first_of("\"\r\n\\`$") != std::string::npos) continue;
        MGlobal::executeCommand(utf8("dgdirty \"" + name + ".inTime\""), false, false);
    }
}
}

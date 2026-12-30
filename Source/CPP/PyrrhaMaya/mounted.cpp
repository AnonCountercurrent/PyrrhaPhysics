#include "mounted.h"
#include "sequence_watch.h"
#include "mesh_utils.h"
#include "nodes.h"
#include "wrap_node.h"

#include <maya/MFnMesh.h>
#include <maya/MPointArray.h>
#include <maya/MTime.h>
#include <maya/MUuid.h>

#include <cmath>
#include <limits>

namespace pyrrha::maya
{
std::string identity(const MObject& node)
{
    return MFnDependencyNode(node).uuid().asString().asUTF8();
}

static void require(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

CacheSample cacheSample(const Result& result, double time, bool interpolate)
{
    // Maya stores MTime as discrete ticks. A sample such as 1 + 1/11 may
    // round just below its mathematical boundary. Match the exact tick
    // of the nearest grid point without advancing a request one tick early.
    const double rate = result.substepIndexHash.empty() ? 1 : result.spec.physics->substeps;
    if(std::isfinite(time))
    {
        const double nearest = std::round(time * rate) / rate;
        if(MTime(nearest, MTime::uiUnit()).value() == time) time = nearest;
    }
    const double index = std::round(outputSampleTime(result, time) * rate);
    const double first = index / rate;
    if(!interpolate || rate == 1. || first >= result.spec.end || time == first)
        return {first, first, 0.};

    // Use Maya's own ticks on both sides, including at fractional frame rates.
    const double second = (index + 1.) / rate;
    const double a = MTime(first, MTime::uiUnit()).value();
    const double b = MTime(second, MTime::uiUnit()).value();
    require(time > a && time < b, "Ambiguous substep time. Check the frame rate.");
    return {first, second, (time - a) / (b - a)};
}

Positions CacheSample::read(const Result& result) const
{
    auto points = outputSample(result, first);
    if(weight > 0.)
    {
        const auto other = outputSample(result, second);
        require(points.size() == other.size(), "Substep vertex counts differ.");
        for(std::size_t i = 0; i < points.size(); ++i)
        {
            const double x = points[i];
            points[i] = static_cast<float>(x + weight * (other[i] - x));
        }
    }
    return points;
}

void Mounted::read(const Network& n, bool preview)
{
    manifest = mountedResultPath(MPlug(n.cache,Cache::path).asString());
    stamp = fs::last_write_time(manifest);
    samples = fs::last_write_time(manifest.parent_path()/"output/positions.bin");
    result = loadResult(manifest,!preview);
    require(result.spec.jobId==result.directory.filename().u8string(),"Cache directory mismatch.");
    verify(n);
}

void Mounted::verify(const Network& n) const
{
    const auto& src = result.spec;
    const auto scene = settings(n);
    require(MPlug(n.cache,Cache::enabled).asBool(),"Enable the mounted cache first.");
    require(std::abs(scene.fps-src.fps)<1e-7,"Match the scene frame rate to the mounted cache.");
    require(src.clothId==scene.clothId &&
            src.clothId==MPlug(n.cache,Cache::identity).asString().asUTF8() &&
            result.outputHash==MPlug(n.cache,Cache::checksum).asString().asUTF8() &&
            result.substepIndexHash==MPlug(n.cache,Cache::substepsHash).asString().asUTF8() &&
            (result.layer ? result.layer->groupId : std::string())==MPlug(n.cache,Cache::group).asString().asUTF8(),
            "Mounted cache identity mismatch.");
    const auto file = manifest.parent_path()/"output/positions.bin";
    require(mountedResultPath(MPlug(n.cache,Cache::path).asString())==manifest &&
            fs::last_write_time(manifest)==stamp && fs::last_write_time(file)==samples &&
            fs::file_size(file)==src.bytes(),"Mounted result changed. Check the cache and retry.");
}

CacheSample Mounted::verifyFrame(const Network& n, double frame) const
{
    const auto state = MPlug(n.cache,Cache::status).asString();
    if(state!="cache") throw std::runtime_error(std::string("Cache unavailable: ")+state.asUTF8());
    const auto unit = MTime::uiUnit();
    const auto time = MPlug(n.cache, Cache::time).asMTime().as(unit);
    require(MTime(frame, unit).value() == time, "Unexpected cache time. Check the time input.");
    // A previously evaluated DG value alone cannot attest to the bytes on disk.
    const auto sample = cacheSample(result, time, MPlug(n.cache, Cache::blendSubsteps).asBool());
    const auto expected = sample.read(result);
    const auto inverse = worldMatrix(MPlug(n.cache,Cache::inverse));
    const auto data = MPlug(n.cache,Cache::output).asMObject();
    std::uint32_t count = 0;
    auto triangles = meshIndices(data,count);
    require(count==result.spec.vertices && topologyHash(count,triangles)==result.topologyHash,
            "Cache polygon order changed.");
    MPointArray displayed;
    check(MFnMesh(data).getPoints(displayed,MSpace::kObject),"Read cached points");
    require(displayed.length()==count,"Cached point count changed.");
    for(unsigned i = 0; i < count; ++i)
    {
        MPoint point(expected[3*i]*100.0,expected[3*i+1]*100.0,expected[3*i+2]*100.0);
        auto local = point*inverse;
        for(unsigned k = 0; k<3; ++k)
        {
            const double epsilon = std::max(1e-7,2*std::numeric_limits<float>::epsilon()*std::abs(local[k]));
            require(std::abs(local[k]-displayed[i][k])<=epsilon,
                    "Cache output differs from the mounted frame.");
        }
    }
    return sample;
}

void watchOutput(SequenceWatch& watch, const Network& driver,
                 const Network& receiver, const MObject& wrap)
{
    // The solved cache can prune transform inputs from upstream traversal.
    watch.shape(driver.input);
    watch.shape(driver.result);
    if(!wrap.isNull())
    {
        auto surfaces = MPlug(wrap,WrapNode::bodyMesh);
        for(unsigned i = 0; i<surfaces.numElements(); ++i)
        {
            auto link = surfaces.elementByPhysicalIndex(i).source();
            if(!link.isNull()) watch.shape(link.node());
        }
    }
    if(!receiver.result.isNull()) watch.shape(receiver.result);
    watch.shape(receiver.input);
    watch.upstream(driver.cache);
    watch.upstream(driver.cloth);
    watch.upstream(wrap);
}
}

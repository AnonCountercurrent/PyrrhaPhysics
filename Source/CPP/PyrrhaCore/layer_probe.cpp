#include "layer_probe.h"
#include "layer_request.h"
#include <pyrrha/contact_cache.h>
#include "surface_tree.h"

#include <algorithm>
#include <map>

namespace pyrrha::layer_io
{
namespace
{
using namespace geometry;

void require(bool ok, const char* reason)
{
    if (!ok) throw std::invalid_argument(reason);
}

V vector3(const Json& value, double bound)
{
    require(value.is_array() && value.size() == 3, "Expected a layer probe vector");
    for (const auto& x : value)
        require(x.is_number() && std::abs(x.get<double>()) <= bound, "Invalid probe coordinate");
    return value.get<V>();
}

std::int64_t index(const Json& value)
{
    require(value.is_number_integer() && value >= -1 && value <= 128000000, "Invalid layer probe index");
    return value.get<std::int64_t>();
}

bool boundary(const Indices& mesh, std::uint32_t v)
{
    std::map<std::uint32_t, unsigned> edges;
    for (std::size_t i = 0; i < mesh.size(); i += 3)
        for (unsigned j = 0; j < 3; ++j)
            if (mesh[i+j] == v)
            {
                ++edges[mesh[i+(j+1)%3]];
                ++edges[mesh[i+(j+2)%3]];
            }
    return std::count_if(edges.begin(), edges.end(), [](const auto& e) { return e.second == 1; }) == 2;
}

Json section(const GapLine& line)
{
    Json hits = Json::array();
    for (const auto& hit : line.hits)
        hits.push_back({{"depthMm", hit.distanceMm - .5*line.spanMm}, {"face", hit.face},
                        {"sign", hit.sign}, {"vertices", hit.vertices}, {"barycentric", hit.barycentric}});
    const char* states[] = {"measured", "empty", "coincident", "endpoint", "grazing", "ambiguous", "crowded"};
    return {{"state", states[static_cast<int>(line.state)]}, {"hits", hits}};
}

const char* order(const GapLine& inner, const GapLine& body, const GapLine& outer)
{
    for (auto line : {&inner, &body, &outer})
        if (line->state != GapState::Empty && line->state != GapState::Measured) return "ambiguous";
    if (inner.hits.size() > 1 || outer.hits.size() > 1 || body.hits.size() > 2) return "fold";
    if (inner.hits.empty() || outer.hits.empty() || body.hits.size() < 2) return "missing";
    if (body.hits[0].sign == body.hits[1].sign) return "ambiguous";
    double a = inner.hits[0].distanceMm, b = outer.hits[0].distanceMm;
    double low = body.hits[0].distanceMm, high = body.hits[1].distanceMm;
    if (std::min({std::abs(a-low), std::abs(a-high), std::abs(b-low), std::abs(b-high),
                  std::abs(a-b)}) <= 1.e-6) return "ambiguous";
    if (a > b) return "reversed";
    if (high < a) return "inside";
    if (low > b) return "outside";
    return a < low && high < b ? "between" : "crossing";
}

Json nearest(const IndexedSurface& garment, SurfaceView cloth, const IndexedSurface& tool,
             SurfaceView body, double required)
{
    const auto gap = garment.distanceTo(tool);
    const auto witnesses = closestPoints(cloth, gap.firstFace, body, gap.secondFace);
    return {{"clothFace", gap.firstFace}, {"bodyFace", gap.secondFace},
            {"gapMm", 1000*gap.distance}, {"requiredMm", 1000*required},
            {"marginMm", 1000*(gap.distance-required)}, {"clothMm", 1000*witnesses.first},
            {"bodyMm", 1000*witnesses.second}};
}
}

LayerProbeOptions probeOptions(const Json& value)
{
    require(value.is_object() && value.size() == 9, "Invalid layer probe fields");
    LayerProbeOptions options;
    options.inner = value.at("inner").get<std::string>();
    options.collider = value.at("collider").get<std::string>();
    require(!options.inner.empty() && !options.collider.empty(), "Missing probe subjects");
    auto first = index(value.at("first")), last = index(value.at("last"));
    require(first >= 0 && last >= first && last-first < 4096, "Expected 1 to 4096 probe samples");
    options.first = first;
    options.last = last;
    options.edgeVertex = static_cast<int>(index(value.at("edgeVertex")));
    options.originMm = vector3(value.at("originMm"), 1.e9);
    options.normal = vector3(value.at("normal"), 1.);
    options.entry = vector3(value.at("entry"), 1.);
    require(std::abs(squared(options.normal)-1) < 1.e-7 &&
            std::abs(squared(options.entry)-1) < 1.e-7 && std::abs(dot(options.normal, options.entry)) < 1.e-7,
            "Probe directions must be perpendicular unit vectors");
    options.halfSpanMm = value.at("halfSpanMm").get<double>();
    require(value.at("halfSpanMm").is_number() && options.halfSpanMm >= .001 && options.halfSpanMm <= 1.e6,
            "Invalid section half span");
    return options;
}

Json describeProbe(const LayerProbeOptions& options)
{
    return {{"inner", options.inner}, {"collider", options.collider}, {"first", options.first},
            {"last", options.last}, {"edgeVertex", options.edgeVertex}, {"originMm", options.originMm},
            {"normal", options.normal}, {"entry", options.entry}, {"halfSpanMm", options.halfSpanMm}};
}

LayerProbe::LayerProbe(const LayerPair& input, const LayerProbeOptions& options)
    : pair(input), settings(probeOptions(describeProbe(options)))
{
    const auto& spec = pair.simulation.spec;
    require(settings.last < spec.stepSamples(), "Probe window is outside the captured steps");
    inner = pair.inputs[0].spec.clothId == settings.inner ? 0 : 1;
    require(pair.inputs[inner].spec.clothId == settings.inner, "Expected the inner garment identity");
    const auto& colliders = spec.physics->colliders;
    auto item = std::find_if(colliders.begin(), colliders.end(), [&](const Collider& c) {
        return c.id == settings.collider;
    });
    require(item != colliders.end(), "Expected an active shared collider for the probe");
    body = static_cast<std::size_t>(item-colliders.begin());
    if (settings.edgeVertex >= 0)
        require(boundary(pair.inputs[1-inner].triangles, settings.edgeVertex),
                "Select one boundary vertex of the outer garment");
    const auto displacement = settings.halfSpanMm * settings.normal;
    line = {.001 * (settings.originMm - displacement), .001 * (settings.originMm + displacement)};
}

Json LayerProbe::measure(std::uint64_t step, const std::array<Positions, 2>& parts,
                         const std::array<std::unique_ptr<IndexedSurface>, 2>& surfaces,
                         const ContactFrame& frame)
{
    const auto& spec = pair.simulation.spec;
    const auto& collider = spec.physics->colliders.at(body);
    const auto& faces = pair.simulation.colliderTriangles.at(body);
    require(frame.target.size() == 3ull*collider.vertices && frame.observed.size() == frame.target.size(),
            "Missing probe positions");
    const auto tracking = trackingError(frame.observed, frame.target);
    Json result = {{"step", step}, {"trackingMm", 1000*tracking.distance},
                   {"trackingVertex", tracking.vertex}};
    // Only the intersections are used. The clearance limits are evaluated
    // separately per material and body, without the running contact tolerance.
    const GapLimits limits{.001, .001, .001, false};
    std::array<GapLine, 2> cuts;
    Json garments = Json::array();
    for (unsigned i = 0; i < 2; ++i)
    {
        cuts[i] = measureGap({parts[i], pair.inputs[i].triangles}, line, limits);
        garments.push_back(section(cuts[i]));
    }
    result["cloth"] = garments;
    std::optional<V> edge;
    if (settings.edgeVertex >= 0)
    {
        edge = 1000 * point(parts[1-inner], settings.edgeVertex);
        result["edgeMm"] = *edge;
    }
    auto evaluate = [&](const Positions& positions) {
        const SurfaceView surface{positions, faces};
        if (!proxy) proxy = std::make_unique<IndexedSurface>(surface);
        else proxy->refit(positions);
        const auto cut = measureGap(surface, line, limits);
        auto record = section(cut);
        record["order"] = order(cuts[inner], cut, cuts[1-inner]);
        if (edge)
        {
            double reach = -std::numeric_limits<double>::infinity();
            for (unsigned j = 0; j < collider.vertices; ++j)
                reach = std::max(reach, dot(1000 * point(positions, j) - *edge, settings.entry));
            record["pastEdgeMm"] = reach;
        }
        auto gaps = Json::array();
        for (unsigned i = 0; i < 2; ++i)
        {
            const auto& job = pair.inputs[i];
            const double required = collider.radius + .5*job.spec.physics->thickness;
            gaps.push_back(nearest(*surfaces[i], {parts[i], job.triangles}, *proxy, surface, required));
        }
        record["gaps"] = std::move(gaps);
        return record;
    };
    result["target"] = evaluate(frame.target);
    result["proxy"] = evaluate(frame.observed);
    return result;
}

ProbeTrace::ProbeTrace(const LayerPair& pair, const LayerProbeOptions& options)
    : probe(pair, options), settings(options), path(pair.simulation.directory.parent_path() / "probe.jsonl")
{
    require(!fs::exists(path), "Probe trace already exists");
    stream.exceptions(std::ios::badbit | std::ios::failbit);
    stream.open(path, std::ios::binary);
}

void ProbeTrace::add(std::uint64_t step, const std::array<Positions, 2>& parts,
                     const std::array<std::unique_ptr<IndexedSurface>, 2>& surfaces,
                     const std::vector<ContactFrame>& bodies)
{
    if (step < settings.first || step > settings.last) return;
    require(step == settings.first + count, "Out-of-order layer probe sample");
    const auto bytes = probe.measure(step, parts, surfaces, bodies.at(probe.bodyIndex())).dump() + "\n";
    stream.write(bytes.data(), bytes.size());
    digest.update(bytes.data(), bytes.size());
    ++count;
}

Json ProbeTrace::close()
{
    require(count == settings.last-settings.first+1, "Incomplete layer probe");
    stream.close();
    hash = digest.finish();
    return {{"schemaVersion", 1}, {"settings", describeProbe(settings)}, {"samples", count}, {"sha256", hash}};
}

void ProbeTrace::verify(const Checkpoint& cancel) const
{
    std::ifstream input(path, std::ios::binary);
    Digest read;
    char bytes[65536];
    while (input)
    {
        if (cancel) cancel();
        input.read(bytes, sizeof(bytes));
        read.update(bytes, static_cast<std::size_t>(input.gcount()));
    }
    require(input.eof() && !input.bad() && read.finish() == hash, "Layer probe changed before publication");
}
}

namespace pyrrha
{
std::string measureLayerFrames(const fs::path& path, const std::string& parameters, const Checkpoint& cancel)
{
    using namespace layer_io;
    if (parameters.size() > 4096) throw std::invalid_argument("Invalid probe options");
    const auto settings = probeOptions(Json::parse(parameters));
    auto results = loadLayerResults(path, cancel);
    if (results[0].layer.value().index != 0) std::swap(results[0], results[1]);
    LayerPair pair;
    for (unsigned i = 0; i < 2; ++i)
    {
        const auto& source = results[i];
        auto& job = pair.inputs[i];
        job.spec = source.spec;
        const auto input = source.directory / "input";
        const auto topology = input / "triangles.bin";
        direct(input, true);
        direct(topology, false);
        const auto size = fs::file_size(topology);
        require(size > 0 && size % 12 == 0 && size <= 360000000, "Invalid layer mesh size");
        job.triangles.resize(size / sizeof(std::uint32_t));
        std::ifstream file(topology, std::ios::binary);
        file.read(reinterpret_cast<char*>(job.triangles.data()), size);
        require(file.good() && file.peek() == std::char_traits<char>::eof() && !file.bad() &&
                topologyHash(job.spec.vertices, job.triangles) == source.topologyHash,
                "Changed layer mesh");
    }
    // One contact stream is sufficient. Both members share the same bodies.
    direct(results[0].directory / "output" / "contact.bin", false);
    ContactCache cache(results[0], cancel);
    auto& spec = pair.simulation.spec;
    spec = results[0].spec;
    pair.simulation.colliderTriangles = cache.triangles();
    LayerProbe probe(pair, settings);
    const auto stride = spec.physics->substeps;
    require(settings.first % stride == 0 && settings.last % stride == 0, "Choose whole output frames");
    std::array<std::unique_ptr<IndexedSurface>, 2> surfaces;
    // Build the cloth partitions at rest, as during the solve. An equal
    // minimum on a shared edge may otherwise resolve to the opposite face.
    if (settings.first)
        for (unsigned i = 0; i < 2; ++i)
        {
            const auto rest = outputFrame(results[i], spec.start);
            surfaces[i] = std::make_unique<IndexedSurface>(SurfaceView{rest, pair.inputs[i].triangles});
        }
    Json rows = Json::array();
    for (auto step = settings.first; step <= settings.last; step += stride)
    {
        if (cancel) cancel();
        const int number = spec.start + static_cast<int>(step/stride);
        std::array<Positions, 2> points;
        for (unsigned i = 0; i < 2; ++i)
        {
            points[i] = outputFrame(results[i], number);
            if (!surfaces[i])
                surfaces[i] = std::make_unique<IndexedSurface>(SurfaceView{points[i], pair.inputs[i].triangles});
            else surfaces[i]->refit(points[i]);
        }
        rows.push_back(probe.measure(step, points, surfaces, cache.read(number).at(probe.bodyIndex())));
    }
    return Json{{"mappingHash", results[0].layer->mappingHash}, {"rows", rows}}.dump();
}
}

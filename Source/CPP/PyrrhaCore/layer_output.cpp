#include "layer_io.h"
#include "layer_probe.h"

#include <pyrrha/contact_cache.h>
#include <pyrrha/contact_failure.h>
#include <pyrrha/digest.h>

#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <sstream>

namespace pyrrha
{
namespace
{
using Json = layer_io::Json;

void require(bool ok, const char* error)
{
    if (!ok) throw std::runtime_error(error);
}

void poll(const Checkpoint& cancel)
{
    if (cancel) cancel();
}

void identifier(const std::string& id)
{
    require(id.size() == 32 && id.find_first_not_of("0123456789abcdef") == std::string::npos,
            "Invalid layer directory identity");
}

bool hash(const std::string& value)
{
    return value.size() == 64 && value.find_first_not_of("0123456789abcdef") == std::string::npos;
}

std::string digest(const std::string& bytes)
{
    Digest result;
    result.update(bytes.data(), bytes.size());
    return result.finish();
}

void local(const fs::path& root, const fs::path& file)
{
    // Member and group names are fixed identifiers. Forbid redirected
    // subdirectories or files even if their destination is another job.
    require(fs::weakly_canonical(file) == fs::canonical(root) / file.lexically_relative(root),
            "Unexpected redirected layer path");
}

Json memberInfo(const LayerPair& pair, unsigned i)
{
    const auto& job = pair.inputs[i];
    const auto& base = pair.offsets[i];
    Json info = {{"jobId", job.spec.jobId},     {"clothId", job.spec.clothId},
            {"inputHash", job.inputHash},  {"topologyHash", job.topologyHash},
            {"vertexBase", base.vertex},   {"vertexCount", job.spec.vertices},
            {"faceBase", base.face},       {"faceCount", job.triangles.size() / 3},
            {"channelBase", base.channel}, {"channelCount", job.spec.physics->drives.size()}};
    if(pair.simulation.spec.physics->secondMaterial)
    {
        const auto& p = *job.spec.physics;
        for(const auto& c : p.colliders) info["friction"][c.id] = c.friction;
        info["material"] = {{"arealDensity", p.arealDensity}, {"thickness", p.thickness},
                            {"stretch", p.stretch}, {"shear", p.shear}, {"bending", p.bending}};
    }
    return info;
}

}

Json layer_io::describe(const LayerPair& pair)
{
    const auto& spec = pair.simulation.spec;
    return {{"schemaVersion", spec.physics->secondMaterial ? 2 : 1},
            {"groupId", pair.simulation.directory.parent_path().filename().u8string()},
            {"combinedInputHash", pair.simulation.inputHash},
            {"combinedTopologyHash", pair.simulation.topologyHash},
            {"startFrame", spec.start},
            {"endFrame", spec.end},
            {"fps", spec.fps},
            {"thickness", spec.physics->layerGap()},
            {"initialGap", pair.initial.distance},
            {"members", Json::array({memberInfo(pair, 0), memberInfo(pair, 1)})}};
}

namespace
{
Json link(const LayerVersion& info, int schema)
{
    return {{"groupId", info.groupId},
            {"peerJob", info.peerJob},
            {"index", info.index},
            {"memberSchema", schema},
            {"combinedInputHash", info.combinedInputHash},
            {"mappingHash", info.mappingHash}};
}

void match(const Json& member, const Json& mapping, unsigned i)
{
    const auto& expected = mapping.at("members").at(i);
    for (auto field : {"jobId", "clothId", "topologyHash", "vertexCount", "inputHash"})
        require(member.at(field) == expected.at(field), "Wrong member identity in layer result");
    for (auto field : {"startFrame", "endFrame", "fps"})
        require(member.at(field) == mapping.at(field), "Wrong timeline in layer result");
    const auto& physics = member.at("physics");
    require(physics.at("selfContact") == true && !physics.contains("secondMaterial") &&
                !physics.contains("initialization"),
            "Incompatible layer contact settings");
    auto material = physics.at("material");
    if(mapping.at("schemaVersion") == 2)
    {
        material.erase("bendPlasticity");
        require(expected.at("material") == material, "Layer material differs from its capture");
        auto friction = Json::object();
        for(const auto& body : physics.value("colliders", Json::array()))
        {
            require(!body.contains("secondFriction"), "Unexpected nested collider settings");
            friction[body.at("id").get<std::string>()] = body.at("friction");
        }
        require(expected.value("friction", Json::object()) == friction, "Layer friction differs from its capture");
    }
    else
        require(!expected.contains("material") && material.at("thickness") == mapping.at("thickness"),
                "Incompatible uniform layer thickness");
    require(expected.at("channelCount") == (physics.contains("drives") ? physics.at("drives").size() : 0),
            "Wrong layer channel count");
    const int schema = member.at("layers").at("memberSchema").get<int>();
    require(member.at("schemaVersion") == 7 && (schema == 5 || schema == 6 || schema == 10), "Expected a paired result");
}

Json receipt(const std::string& groupId, const std::string& mapHash,
             const std::array<std::string, 2>& checksums)
{
    return {{"schemaVersion", 1}, {"groupId", groupId}, {"mappingHash", mapHash}, {"results", checksums}};
}

// A result which has been sealed can only become visible through the
// common receipt. Old readers reject its outer schema.
Json checkedJson(const fs::path& file, const std::string& expected)
{
    std::string rawHash;
    auto doc = layer_io::read(file, &rawHash);
    require(hash(expected) && rawHash == expected, "Modified layer manifest");
    return doc;
}
}

namespace layer_io
{
std::string checksum(const Json& doc)
{
    return digest(doc.dump(2, ' ', false, Json::error_handler_t::replace) + "\n");
}

void attach(Json& doc, const LayerVersion& layer)
{
    doc["layers"] = link(layer, doc.at("schemaVersion").get<int>());
    doc["schemaVersion"] = 7;
}

Peer verify(const fs::path& manifest, const Json& doc, const std::string& rawHash)
{
    const auto here = manifest.parent_path();
    const auto root = here.parent_path();
    const auto& tag = doc.at("layers");
    const auto groupId = tag.at("groupId").get<std::string>();
    const auto current = doc.at("jobId").get<std::string>();
    const auto peer = tag.at("peerJob").get<std::string>();
    const auto combined = tag.at("combinedInputHash").get<std::string>();
    const auto mapHash = tag.at("mappingHash").get<std::string>();
    identifier(groupId);
    identifier(current);
    identifier(peer);
    require(current == here.filename().u8string() && current != peer && groupId != current &&
                groupId != peer && hash(combined) && hash(mapHash),
            "Unexpected layer identity");
    const auto group = root / groupId;
    const auto other = root / peer / "result.json";
    const auto i = tag.at("index").get<unsigned>();
    require(i < 2 && tag.at("index").is_number_unsigned() && tag.at("index") == i, "Invalid layer index");
    for (const auto& path : {manifest, other, group / "complete.json", group / "mapping.json",
                             here / "output/positions.bin", root / peer / "output/positions.bin"})
        local(root, path);
    const auto proof = read(group / "complete.json");
    const auto list = proof.at("results").get<std::array<std::string, 2>>();
    require(proof == receipt(groupId, mapHash, list) && hash(rawHash) && rawHash == list[i],
            "Invalid layer completion record");
    const auto mapping = checkedJson(group / "mapping.json", mapHash);
    const bool mixed = mapping.at("schemaVersion") == 2;
    require((mixed || mapping.at("schemaVersion") == 1) && mapping.at("groupId") == groupId &&
                mapping.at("combinedInputHash") == combined && mapping.at("members").size() == 2 &&
                mapping.at("members").at(0).at("clothId") < mapping.at("members").at(1).at("clothId"),
            "Invalid layer mapping");
    const auto& a = mapping.at("members").at(0);
    const auto& b = mapping.at("members").at(1);
    for (const std::string kind : {"vertex", "face", "channel"})
    {
        auto base = kind + "Base", count = kind + "Count";
        require(a.at(base) == 0 && b.at(base) == a.at(count) && a.at(count).is_number_unsigned() &&
                    b.at(count).is_number_unsigned(),
                "Invalid layer offsets");
    }
    auto sibling = checkedJson(other, list[1 - i]);
    const auto& p = doc.at("physics");
    const auto& q = sibling.at("physics");
    const auto& left = p.at("material");
    const auto& right = q.at("material");
    auto bodies = p.value("colliders", Json::array());
    auto peers = q.value("colliders", Json::array());
    const bool different = left != right || bodies != peers;
    for(auto& body : bodies) body.erase("friction");
    for(auto& body : peers) body.erase("friction");
    require(bodies == peers && different == mixed && left.contains("bendPlasticity") == right.contains("bendPlasticity") &&
                (!left.contains("bendPlasticity") || left.at("bendPlasticity") == right.at("bendPlasticity")) &&
                mapping.at("thickness") == .5 * (left.at("thickness").get<double>() + right.at("thickness").get<double>()),
            "Inconsistent layer materials or contact distance");
    for (auto field : {"substeps", "gravityY", "solver"})
        require(p.contains(field) == q.contains(field) &&
                    (!p.contains(field) || p.at(field) == q.at(field)),
                "Mismatched layer physics");
    match(doc, mapping, i);
    match(sibling, mapping, 1 - i);
    const LayerVersion info{groupId, peer, combined, mapHash, i};
    const LayerVersion reverse{groupId, current, combined, mapHash, 1 - i};
    const int schema = tag.at("memberSchema").get<int>();
    require(tag == link(info, schema) && sibling.at("layers") == link(reverse, schema) &&
                sibling.at("jobId") == peer && doc.at("backendVersion") == sibling.at("backendVersion"),
            "Different layer partners");
    return {info, other, std::move(sibling)};
}
}

namespace
{
struct GapTrace
{
    fs::path path;
    std::ofstream stream;
    Digest hash;
    std::string checksum;
    Clearance closest;
    std::int64_t index = 0;

    GapTrace(const fs::path& file, const std::string& axis) : path(file)
    {
        stream.exceptions(std::ios::badbit | std::ios::failbit);
        stream.open(path, std::ios::binary);
        line(axis + ",gap_m,first_face,second_face\n");
    }

    void line(const std::string& text)
    {
        stream.write(text.data(), text.size());
        hash.update(text.data(), text.size());
    }

    void add(std::int64_t sample, const Clearance& gap)
    {
        if (gap.distance < closest.distance)
        {
            closest = gap;
            index = sample;
        }
        std::ostringstream row;
        row << std::setprecision(17) << sample << ',' << gap.distance << ',' << gap.firstFace << ','
            << gap.secondFace << '\n';
        line(row.str());
    }

    Json close(const std::string& axis)
    {
        stream.close();
        checksum = hash.finish();
        return {{axis, index},
                {"distance", closest.distance},
                {"firstFace", closest.firstFace},
                {"secondFace", closest.secondFace}};
    }

    void verify(const Checkpoint& cancel) const
    {
        std::ifstream csv(path, std::ios::binary);
        Digest readback;
        char chunk[16384];
        while (csv)
        {
            poll(cancel);
            csv.read(chunk, sizeof(chunk));
            readback.update(chunk, static_cast<std::size_t>(csv.gcount()));
        }
        require(csv.eof() && !csv.bad() && readback.finish() == checksum,
                "Incomplete layer separation record");
    }
};
}

struct LayerOutput::State
{
    const LayerPair& pair;
    fs::path group;
    std::array<std::unique_ptr<Output>, 2> outputs;
    const bool record;
    std::array<std::unique_ptr<IndexedSurface>, 2> surfaces;
    std::unique_ptr<GapTrace> gaps, steps;
    std::unique_ptr<layer_io::ProbeTrace> probe;
    LayerOutput::Timing timing;
    std::uint64_t frames = 0, samples = 0;
    bool failed = false;

    State(const LayerPair& input, LayerSampling sampling, const Checkpoint& claim)
        : pair(input), group(pair.simulation.directory.parent_path()), record(sampling == LayerSampling::recordEveryStep)
    {
        const auto root = group.parent_path();
        identifier(group.filename().u8string());
        require(pair.simulation.directory.filename() == "simulation",
                "Expected an internal layer simulation");
        local(root, pair.simulation.directory / "job.json");
        for (const auto& job : pair.inputs)
        {
            identifier(job.spec.jobId);
            require(job.directory == root / job.spec.jobId && job.directory != group,
                    "Expected sibling layer directories");
            local(root, job.directory / "job.json");
            for (auto name : {"result.json", "result.json.tmp", "output", "worker.log"})
                require(!fs::exists(job.directory / name), "Layer member was already attempted");
        }
        for (auto name : {"mapping.json", "complete.json", "layers.csv", "substeps.csv"})
            require(!fs::exists(group / name), "Layer group was already attempted");
        poll(claim);
        for (unsigned i = 0; i < 2; ++i)
            outputs[i] = std::make_unique<Output>(pair.inputs[i], record);
        gaps = std::make_unique<GapTrace>(group / "layers.csv", "frame");
        if (sampling == LayerSampling::everyStep || record)
            steps = std::make_unique<GapTrace>(group / "substeps.csv", "step");
    }

    void append(const Positions& points, const std::vector<ContactFrame>& bodies, std::uint64_t step,
                bool integerFrame)
    {
        const auto& spec = pair.simulation.spec;
        require(!failed && frames < spec.frames(), "Unexpected layer frame");
        failed = true;
        const auto substeps = spec.physics->substeps;
        const int frame = spec.start + static_cast<int>(frames);
        if (integerFrame)
            step = frames * substeps;
        else
            require(steps && step % substeps != 0, "Expected an intermediate layer sample");
        require(!steps || samples == step, "Missing or out-of-order layer sample");
        using Clock = std::chrono::steady_clock;
        using Seconds = std::chrono::duration<double>;
        const auto begin = Clock::now();
        std::array<Positions, 2> parts;
        for (unsigned i = 0; i < 2; ++i)
        {
            parts[i] = pair.extract(i, points);
            const auto& job = pair.inputs[i];
            if (!frames)
            {
                require(parts[i] == inputFrame(job, frame), "Layer rest pose changed");
                surfaces[i] = std::make_unique<IndexedSurface>(SurfaceView{parts[i], job.triangles});
            }
            else
                surfaces[i]->refit(parts[i]);
        }
        const auto prepared = Clock::now();
        auto gap = surfaces[0]->distanceTo(*surfaces[1]);
        const auto measured = Clock::now();
        if (steps) steps->add(step, gap);
        if (!std::isfinite(gap.distance) || gap.distance < spec.physics->layerGap() - contactTolerance)
        {
            std::ostringstream message;
            message << "Layer separation below thickness at frame " << std::setprecision(12)
                    << (spec.start + static_cast<double>(step) / substeps) << ", step " << step << ": "
                    << gap.distance * 1000 << " mm, required " << spec.physics->layerGap() * 1000 << " mm, "
                    << pair.inputs[0].spec.clothId << " face " << gap.firstFace << " / "
                    << pair.inputs[1].spec.clothId << " face " << gap.secondFace;
            throw std::runtime_error(message.str());
        }
        const auto probing = Clock::now();
        if (probe) probe->add(step, parts, surfaces, bodies);
        const auto writing = Clock::now();
        if (integerFrame)
        {
            gaps->add(frame, gap);
            for (unsigned i = 0; i < 2; ++i)
                outputs[i]->append(parts[i], bodies);
            ++frames;
        }
        else if (record)
        {
            for (unsigned i = 0; i < 2; ++i)
                outputs[i]->intermediate(step, parts[i]);
        }
        ++samples;
        timing.samples = samples;
        timing.prepare += Seconds(prepared-begin).count();
        timing.distance += Seconds(measured-prepared).count();
        if (probe) timing.probe += Seconds(writing-probing).count();
        timing.write += Seconds(probing-measured).count() + Seconds(Clock::now()-writing).count();
        failed = false;
    }
};

LayerOutput::LayerOutput(const LayerPair& pair, LayerSampling sampling, const Checkpoint& claim)
    : state(std::make_unique<State>(pair, sampling, claim))
{
}
LayerOutput::~LayerOutput() = default;

void LayerOutput::enableProbe(const LayerProbeOptions& options)
{
    require(!state->failed && state->steps && !state->probe && !state->samples,
            "Enable the probe before the first substep");
    state->probe = std::make_unique<layer_io::ProbeTrace>(state->pair, options);
}

LayerOutput::Timing LayerOutput::timing() const { return state->timing; }

void LayerOutput::append(const Positions& points, const std::vector<ContactFrame>& bodies)
{
    state->append(points, bodies, 0, true);
}

void LayerOutput::intermediate(std::uint64_t step, const Positions& points,
                               const std::vector<ContactFrame>& bodies)
{
    state->append(points, bodies, step, false);
}

void LayerOutput::finish(const std::string& backendVersion, const Checkpoint& cancel)
{
    auto& s = *state;
    const auto& pair = s.pair;
    require(!s.failed && s.frames == pair.simulation.spec.frames(), "Incomplete layer output");
    s.failed = true;
    require(!s.steps || s.samples == pair.simulation.spec.stepSamples(), "Incomplete layer samples");
    const auto& group = s.group;
    const auto groupId = group.filename().u8string();
    auto mapping = layer_io::describe(pair);
    {
        auto verified =
            verifyLayers({pair.inputs[0].directory / "job.json", pair.inputs[1].directory / "job.json"},
                         pair.simulation.directory, cancel);
        require(layer_io::describe(verified) == mapping, "Layer inputs changed before publication");
    }
    if (s.probe) mapping["probe"] = s.probe->close();
    mapping["minimum"] = s.gaps->close("frame");
    mapping["gapHash"] = s.gaps->checksum;
    if (s.steps)
    {
        mapping["stepMinimum"] = s.steps->close("step");
        mapping["stepHash"] = s.steps->checksum;
        mapping["stepSamples"] = s.samples;
        mapping["substeps"] = pair.simulation.spec.physics->substeps;
    }
    layer_io::publish(group / "mapping.json", mapping, cancel);
    const auto mapHash = layer_io::checksum(mapping);
    std::array<std::string, 2> results;
    for (unsigned i = 0; i < 2; ++i)
    {
        LayerVersion version{groupId, pair.inputs[1 - i].spec.jobId, pair.simulation.inputHash, mapHash, i};
        results[i] = s.outputs[i]->seal(backendVersion, cancel, &version);
    }
    // Both sealed manifests are still unreadable. Check the files as stored,
    // including the first output after the second one has finished writing.
    checkedJson(group / "mapping.json", mapHash);
    for (unsigned i = 0; i < 2; ++i)
    {
        const auto& job = pair.inputs[i];
        auto file = job.directory / "result.json";
        auto doc = checkedJson(file, results[i]);
        match(doc, mapping, i);
        auto decoded = layer_io::decode(file, doc, true, cancel);
        if (job.spec.hasMotion())
        {
            ContactCache contacts(decoded, cancel);
            require(contacts.triangles() == job.colliderTriangles, "Changed layer collider topology");
            for (std::uint64_t t = 0; t < job.spec.frames(); ++t)
            {
                poll(cancel);
                contacts.read(job.spec.start + static_cast<int>(t));
            }
        }
    }
    s.gaps->verify(cancel);
    if (s.steps) s.steps->verify(cancel);
    if (s.probe) s.probe->verify(cancel);
    layer_io::publish(group / "complete.json", receipt(groupId, mapHash, results), cancel);
}
}

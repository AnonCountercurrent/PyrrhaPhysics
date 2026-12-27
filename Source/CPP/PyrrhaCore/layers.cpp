#include <pyrrha/layers.h>
#include <pyrrha/drives.h>
#include <pyrrha/digest.h>

#include "motion.h"

#include <algorithm>
#include <cmath>
#include <iomanip>
#include <sstream>
#include <stdexcept>

namespace pyrrha
{
namespace
{
void check(bool ok, const std::string& message)
{
    if (!ok) throw std::runtime_error(message);
}

void poll(const Checkpoint& cancel)
{
    if (cancel) cancel();
}

LayerAddress address(std::uint32_t i, std::uint32_t split, std::size_t total)
{
    if (i >= total) throw std::out_of_range("Index outside combined cloth");
    return i < split ? LayerAddress{0, i} : LayerAddress{1, i - split};
}

// The two captures are independent snapshots. An unequal peer, order or
// schedule is a stale pair, not permission to silently take one side.
void checkStitches(const Spec& source, const Spec& peer)
{
    const auto& others = peer.physics->stitches;
    for(const auto& s : source.physics->stitches)
    {
        if(s.peer.empty()) continue;
        auto m = std::lower_bound(others.begin(), others.end(), s.id,
            [](const Stitch& t, const std::string& key) { return t.id < key; });
        check(s.peer == peer.clothId && m != others.end() && m->id == s.id && m->peer == source.clothId
              && m->a == s.b && m->b == s.a && m->arcA == s.arcB && m->arcB == s.arcA
              && m->stiffness == s.stiffness && m->gap == s.gap
              && m->delayFrames == s.delayFrames && m->closeFrames == s.closeFrames
              && m->zipFrames == s.zipFrames && m->holdFrames == s.holdFrames,
              "Stitch mismatch. Capture both stitched garments together.");
    }
}

void compatible(const Job& a, const Job& b)
{
    const auto& s = a.spec;
    const auto& t = b.spec;
    const auto prefix = "Layer pair " + s.clothId + " / " + t.clothId + ": ";
    check(s.clothId != t.clothId && s.jobId != t.jobId,
          prefix + "expected distinct cloth and job identities");
    check(s.physics && t.physics && !s.physics->legacy && !t.physics->legacy,
          prefix + "use two current physics captures");
    const auto& left = *s.physics;
    const auto& right = *t.physics;
    check(left.initialization == Initialization::rest && right.initialization == Initialization::rest,
          "Joint simulation requires standard initialization on both garments.");
    auto match = [&](bool same, const std::string& detail) {
        if (!same) throw std::runtime_error(prefix + "different " + detail);
    };
    match(s.start == t.start && s.end == t.end, "frame range");
    match(s.fps == t.fps, "fps");
    match(left.substeps == right.substeps, "substeps");
    match(left.gravityY == right.gravityY, "gravity");
    match(left.preconditioner == right.preconditioner, "preconditioner");
    match(left.velocityPrediction == right.velocityPrediction, "velocity prediction");
    check(left.selfContact && right.selfContact, prefix + "enable self contact on both garments");
    match(left.arealDensity == right.arealDensity, "areal density");
    match(left.thickness == right.thickness, "thickness");
    match(left.stretch == right.stretch, "stretch");
    match(left.shear == right.shear, "shear");
    match(left.bending == right.bending, "bending");
    const auto& p = left.plasticity;
    const auto& q = right.plasticity;
    match(p.rate == q.rate && (!p.enabled() ||
          (p.yieldCurvature == q.yieldCurvature && p.maxAngle == q.maxAngle &&
           p.duration == q.duration)), "bending plasticity");
    checkStitches(s, t);
    checkStitches(t, s);
    match(left.colliders.size() == right.colliders.size(), "collider count");
    for (std::size_t i = 0; i < left.colliders.size(); ++i)
    {
        const auto& c = left.colliders[i];
        const auto& d = right.colliders[i];
        match(c.id == d.id, "collider identity");
        match(c.vertices == d.vertices && c.faces == d.faces && c.topologyHash == d.topologyHash &&
                  a.colliderTriangles.at(i) == b.colliderTriangles.at(i),
              "topology for collider " + c.id);
        match(c.radius == d.radius, "radius for collider " + c.id);
        match(c.strength == d.strength, "strength for collider " + c.id);
        match(c.friction == d.friction, "friction for collider " + c.id);
        match(c.selfContact == d.selfContact, "self contact for collider " + c.id);
    }
    check(s.vertices + t.vertices <= 10000000 && a.triangles.size() + b.triangles.size() <= 90000000,
          prefix + "combined mesh exceeds job limits");
    check(left.drives.size() + right.drives.size() <= 256 && s.drivePoints() + t.drivePoints() <= 10000000,
          prefix + "combined drives exceed job limits");
}

std::string simulationId(const LayerPair& pair)
{
    Digest hash;
    for (const auto& source : pair.inputs)
    {
        const auto& id = source.spec.clothId;
        const auto size = static_cast<std::uint64_t>(id.size());
        hash.update(&size, sizeof(size));
        hash.update(id.data(), id.size());
    }
    return "pair-" + hash.finish();
}

template <class T> void append(std::vector<T>& a, const std::vector<T>& b)
{
    a.insert(a.end(), b.begin(), b.end());
}

void extend(Indices& dest, const Indices& source, std::uint32_t offset)
{
    for (auto v : source)
        dest.push_back(v + offset);
}

Job layout(LayerPair& pair, const fs::path& directory)
{
    Job result;
    auto& spec = result.spec;
    spec = pair.inputs[0].spec;
    spec.clothId = simulationId(pair);
    spec.jobId = directory.filename().u8string();
    check(!spec.jobId.empty() && spec.jobId != "." && spec.jobId != "..", "Invalid simulation directory");
    result.colliderTriangles = pair.inputs[0].colliderTriangles;
    spec.vertices = 0;
    auto& options = *spec.physics;
    options.fixed.clear();
    options.drives.clear();
    options.stitches.clear();
    for (unsigned i = 0; i < 2; ++i)
    {
        const auto& source = pair.inputs[i];
        const auto& physics = *source.spec.physics;
        const auto v = spec.vertices;
        pair.offsets[i] = {v, static_cast<std::uint32_t>(result.triangles.size() / 3),
                           static_cast<std::uint32_t>(options.drives.size())};
        extend(result.triangles, source.triangles, v);
        extend(options.fixed, physics.fixed, v);
        extend(result.driveMap.vertices, source.driveMap.vertices, v);
        append(result.driveMap.weights, source.driveMap.weights);
        spec.vertices += source.spec.vertices;
        for (const auto& sourceStitch : physics.stitches)
        {
            if(i && !sourceStitch.peer.empty()) continue; // already added from the first garment
            auto& s = options.stitches.emplace_back(sourceStitch);
            for(auto& id : s.a) id += v;
            for(auto& id : s.b) id += s.peer.empty() ? v : source.spec.vertices;
            s.peer.clear();
        }
        unsigned index = 0;
        for (auto d : physics.drives)
        {
            // The physical input stream already holds fully sampled world goals.
            // Keep both follow streams separate, with their own animated strengths.
            if (d.kind == "follow") d.kind = "attach";
            d.id = "layer" + std::to_string(i) + "_" + std::to_string(1000 + index++).substr(1);
            options.drives.push_back(std::move(d));
        }
    }
    std::sort(options.stitches.begin(), options.stitches.end(),
              [](const Stitch& a, const Stitch& b) { return a.id < b.id; });
    spec.validate();
    return result;
}

InitialContact layerContact(const Clearance& gap, double thickness)
{
    // A nominally exact 1 mm gap serializes slightly above 0.001 in float.
    return {gap, std::max(thickness, double(static_cast<float>(thickness)))};
}

void checkGap(LayerPair& pair, const std::array<Positions, 2>& points)
{
    const auto& a = pair.inputs[0];
    const auto& b = pair.inputs[1];
    pair.initial = surfaceDistance({points[0], a.triangles}, {points[1], b.triangles});
    const auto gap = pair.initial.distance;
    const double thickness = a.spec.physics->thickness;
    if (!layerContact(pair.initial, thickness).clear())
    {
        std::ostringstream detail;
        detail << std::setprecision(10) << "Initial layer gap: " << gap * 1000 << " mm, need more than "
               << thickness * 1000 << " mm between " << a.spec.clothId << " face " << pair.initial.firstFace
               << " and " << b.spec.clothId << " face " << pair.initial.secondFace;
        throw std::runtime_error(detail.str());
    }
}

void mergeFrames(LayerPair& pair, const Spec& spec, Capture& output, const Checkpoint& cancel)
{
    std::array<std::unique_ptr<Capture>, 2> copies;
    std::array<std::unique_ptr<DriveReader>, 2> drives;
    for (unsigned i = 0; i < 2; ++i)
    {
        const auto& job = pair.inputs[i];
        copies[i] = std::make_unique<Capture>(job.spec, job.triangles, job.colliderTriangles, job.driveMap);
        if (job.spec.hasDrives()) drives[i] = std::make_unique<DriveReader>(job);
    }
    const auto sub = spec.physics->substeps;
    std::array<Positions, 2> positions;
    std::array<DriveSample, 2> samples;
    DriveSample combined;
    for (std::uint64_t step = 0; step < spec.stepSamples(); ++step)
    {
        poll(cancel);
        if (step % sub == 0)
        {
            int frame = spec.start + static_cast<int>(step / sub);
            for (unsigned i = 0; i < 2; ++i)
            {
                positions[i] = inputFrame(pair.inputs[i], frame);
                copies[i]->append(positions[i]);
            }
            if (step == 0) checkGap(pair, positions);
            append(positions[0], positions[1]);
            output.append(positions[0]);
        }
        if (spec.hasMotion())
        {
            auto motion = motionSample(pair.inputs[0], step);
            check(motion == motionSample(pair.inputs[1], step),
                  "Different collider motion at sample " + std::to_string(step) + " for " +
                      pair.inputs[0].spec.clothId + " / " + pair.inputs[1].spec.clothId);
            for (auto& copy : copies)
                copy->appendMotion(motion);
            output.appendMotion(motion);
        }
        if (spec.hasDrives())
        {
            combined.strengths.clear();
            combined.targets.clear();
            combined.normals.clear();
            for (unsigned i = 0; i < 2; ++i)
            {
                if (!drives[i]) continue;
                auto& sample = samples[i];
                drives[i]->read(step, sample);
                copies[i]->appendDrives(sample);
                append(combined.strengths, sample.strengths);
                append(combined.targets, sample.targets);
                append(combined.normals, sample.normals);
            }
            output.appendDrives(combined);
        }
    }
    for (unsigned i = 0; i < 2; ++i)
        check(copies[i]->finish().inputHash == pair.inputs[i].inputHash,
              "Layer input changed during assembly: " + pair.inputs[i].spec.clothId);
}

LayerPair assemble(const std::array<fs::path, 2>& manifests, const fs::path& directory, bool writing,
                   const Checkpoint& cancel)
{
    poll(cancel);
    LayerPair pair;
    for (unsigned i = 0; i < 2; ++i)
    {
        auto& source = pair.inputs[i];
        source = loadJob(manifests[i], cancel);
        check(source.spec.jobId == source.directory.filename().u8string(), "Layer job directory mismatch");
    }
    if (pair.inputs[1].spec.clothId < pair.inputs[0].spec.clothId)
        std::swap(pair.inputs[0], pair.inputs[1]);
    compatible(pair.inputs[0], pair.inputs[1]);
    auto plan = layout(pair, directory);
    poll(cancel);
    auto output = writing ? std::make_unique<Capture>(directory, plan.spec, plan.triangles,
                                                      plan.colliderTriangles, std::move(plan.driveMap))
                          : std::make_unique<Capture>(plan.spec, plan.triangles, plan.colliderTriangles,
                                                      std::move(plan.driveMap));
    mergeFrames(pair, plan.spec, *output, cancel);
    poll(cancel);
    pair.simulation = output->finish();
    if (!writing)
    {
        auto stored = loadJob(directory / "job.json", cancel);
        const auto& expected = pair.simulation;
        check(stored.spec.jobId == expected.spec.jobId && stored.spec.clothId == expected.spec.clothId &&
                  stored.inputHash == expected.inputHash && stored.topologyHash == expected.topologyHash,
              "Combined capture does not match both layers");
        pair.simulation = std::move(stored);
    }
    return pair;
}
}

bool LayerStart::clear() const
{
    if (!layers.clear()) return false;
    for (const auto& contact : contacts)
        if (!contact[0].clear() || !contact[1].clear()) return false;
    return true;
}

LayerStart inspectLayerStart(const Job& a, const Positions& first, const Job& b, const Positions& second,
                             const std::vector<Positions>& targets)
{
    compatible(a, b);
    check(first.size() == 3ull * a.spec.vertices && second.size() == 3ull * b.spec.vertices,
          "Unexpected layer start vertex count");
    auto gap = surfaceDistance({first, a.triangles}, {second, b.triangles});
    const auto& physics = *a.spec.physics;
    check(targets.size() == physics.colliders.size(), "Missing starting collider samples");
    LayerStart report{layerContact(gap, physics.thickness), {}};
    if (targets.empty()) return report;

    IndexedSurface left({first, a.triangles}), right({second, b.triangles});
    const auto radius = .5 * physics.thickness;
    for (std::size_t i = 0; i < targets.size(); ++i)
    {
        const auto& c = physics.colliders[i];
        check(targets[i].size() == 3ull * c.vertices, "Wrong point count for collider " + c.id);
        IndexedSurface body({targets[i], a.colliderTriangles.at(i)});
        report.contacts.push_back({initialContact(left, body, radius, c.radius),
                                   initialContact(right, body, radius, c.radius)});
    }
    return report;
}

LayerAddress LayerPair::vertex(std::uint32_t global) const
{
    return address(global, offsets[1].vertex, simulation.spec.vertices);
}

LayerAddress LayerPair::face(std::uint32_t global) const
{
    return address(global, offsets[1].face, simulation.triangles.size() / 3);
}

LayerAddress LayerPair::channel(std::uint32_t global) const
{
    return address(global, offsets[1].channel, simulation.spec.physics.value().drives.size());
}

Positions LayerPair::extract(unsigned layer, const Positions& positions) const
{
    check(positions.size() == 3ull * simulation.spec.vertices, "Unexpected combined point count");
    auto begin = positions.begin() + 3ull * offsets.at(layer).vertex;
    return Positions(begin, begin + 3ull * inputs.at(layer).spec.vertices);
}

LayerPair prepareLayers(const std::array<fs::path, 2>& manifests, const fs::path& directory,
                        const Checkpoint& cancel)
{
    return assemble(manifests, directory, true, cancel);
}

LayerPair verifyLayers(const std::array<fs::path, 2>& manifests, const fs::path& directory,
                       const Checkpoint& cancel)
{
    return assemble(manifests, directory, false, cancel);
}
}

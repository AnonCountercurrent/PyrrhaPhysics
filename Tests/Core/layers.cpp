#include <pyrrha/drives.h>
#include <pyrrha/contact_failure.h>
#include <pyrrha/layers.h>

#include <algorithm>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>

namespace
{
using namespace pyrrha;

void expect(bool ok)
{
    if (!ok) throw std::runtime_error("Unexpected layer mapping");
}

template <class F> void reject(const std::string& message, F fn)
{
    try
    {
        fn();
    }
    catch (const std::exception& e)
    {
        if (std::string(e.what()).find(message) != std::string::npos) return;
        throw;
    }
    throw std::runtime_error("Did not reject " + message);
}

const Indices faces = {0, 2, 1, 3, 1, 2};
const Positions points = {0, 0, 0, .04f, 0, 0, 0, 0, .04f, .04f, 0, .04f};
const Positions floorPoints = {-.1f, -.10f, -.1f, .16f, -.1f, -.1f, -.1f, -.1f, .16f, .16f, -.1f, .16f};

fs::path write(const fs::path& root, const std::string& name, bool second, const std::string& change = "",
               bool driven = true, float gap = .005f)
{
    Spec s;
    s.jobId = name;
    s.clothId = second && change != "duplicate" ? "b" : "a";
    s.backend = "uipc.cuda";
    s.start = -2;
    s.end = change == "range" ? 2 : 1;
    s.fps = change == "fps" ? 24 : 30;
    s.vertices = 4;
    auto& p = s.physics.emplace();
    p.restFrame = s.start;
    p.substeps = change == "steps" ? 3 : 2;
    p.fixed = {0};
    if (change.find("stitch") == 0)
    {
        Stitch seam{"cross", second ? "a" : "b", {1,3}, {2,0}};
        if(change == "stitch-arc")
        {
            seam.a = {1,2,3};
            seam.arcA = {0, Stitch::arcScale/4, Stitch::arcScale};
            seam.arcB = {0, Stitch::arcScale};
        }
        if(second)
        {
            std::swap(seam.a, seam.b);
            std::swap(seam.arcA, seam.arcB);
        }
        seam.delayFrames = 1;
        seam.zipFrames = -4;
        seam.closeFrames = 3;
        seam.holdFrames = 2;
        if(change == "stitch-reversed") std::reverse(seam.a.begin(), seam.a.end());
        if(change == "stitch-stale") seam.holdFrames = 1;
        if(change == "stitch-orphan") seam.peer = "c";
        p.stitches = {seam, Stitch{second ? "right" : "left", "", {0}, {3}}};
    }
    if (change == "legacy") p.legacy = true;
    if (change == "gravity") p.gravityY = -9;
    if (change == "precond") p.preconditioner = Preconditioner::mas;
    if (change == "prediction") p.velocityPrediction = true;
    if (change == "strict") p.strictConvergence = true;
    if (change == "extended") p.extendNewtonLimit = true;
    if (change == "self") p.selfContact = false;
    if (change == "density") p.arealDensity = .25;
    if (change == "thickness") p.thickness = .0006;
    if (change == "plasticity") p.plasticity.rate = 2;
    if (change == "bend") p.bending = .00002;
    if (change == "stretch") p.stretch = 80000;
    if (change == "shear") p.shear = 150;
    std::vector<Indices> surfaces;
    if (change != "count")
    {
        auto t = faces;
        if (change == "topology") std::rotate(t.begin(), t.begin() + 1, t.begin() + 3);
        p.colliders.push_back({change == "id" ? "other" : "support", 4, 2, topologyHash(4, t)});
        if (change == "friction") p.colliders[0].friction = .28;
        if (change == "radius") p.colliders[0].radius = .001;
        if (change == "strength") p.colliders[0].strength = 500.;
        surfaces.push_back(t);
    }
    DriveMap map;
    if (driven)
    {
        p.drives = {{"X", "grab", .5, 2}, {"follow", "follow", -2, 1}};
        if (change == "slide") p.drives[0] = {"X", "surface", .5, 2, second ? .006 : .004};
        map.vertices = {1, 2, 2};
        map.weights = {.75f, .25f, second ? .6f : .9f};
    }
    Capture out(root / name, s, faces, surfaces, map);
    for (unsigned k = 0; k < s.stepSamples(); ++k)
    {
        auto sample = points;
        for (unsigned v = 0; v < 4; ++v)
            sample[3 * v + 1] = (second ? gap : 0) + .0001f * k;
        if (k % s.physics->substeps == 0) out.append(sample);
        auto motion = floorPoints;
        motion[1] -= .0004f * k;
        if (change == "motion" && k == 3) motion[5] += .001f;
        if (s.hasMotion()) out.appendMotion(motion);
        if (driven)
        {
            DriveSample drive{{k * .07f, second ? .2f : .9f},
                              {.04f, .0001f * k, 0, 0, .0001f * k, .04f, 0, sample[7], .04f}};
            if (change == "slide") drive.normals = {0, second ? -1.f : 1.f, 0, 0, 0, 1};
            out.appendDrives(drive);
        }
    }
    auto job = out.finish();
    return job.directory / "job.json";
}

void startCheck(const LayerPair& pair)
{
    auto checkResult = [](bool ok, const char* name) {
        if (!ok) throw std::runtime_error(std::string("Unexpected starting contact: ") + name);
    };
    auto x = pair.inputs[0], y = pair.inputs[1];
    auto raised = points;
    for (std::size_t i = 1; i < raised.size(); i += 3)
        raised[i] = .0125f;
    auto check = [&](const Positions& target) {
        return inspectLayerStart(x, points, y, raised, {target});
    };
    auto good = check(floorPoints);
    checkResult(good.clear() && good.layers.clear() && good.contacts.size() == 1, "good");
    const auto thickness = x.spec.physics->thickness;
    checkResult(good.layers.required == std::max(thickness, double(static_cast<float>(thickness))), "limit");
    auto shifted = [&](float low, float high) {
        auto left = points, right = points;
        for(std::size_t i = 0; i < left.size(); i += 3)
        {
            right[i] = left[i] += 100.f;
            left[i + 1] = low;
            right[i + 1] = high;
        }
        return inspectLayerStart(x, left, y, right, {floorPoints}).layers;
    };
    checkResult(!shifted(.025f, .026f).clear(), "rounded equality at a nonzero height");
    checkResult(shifted(.025f, .026001f).clear(), "lateral offset does not inflate thickness");
    auto hit = check(raised);
    checkResult(!hit.clear() && hit.layers.clear() && hit.contacts[0][0].clear(), "hit");
    checkResult(hit.contacts[0][1].closest.distance == 0 && !hit.contacts[0][1].clear(), "hit");
    auto swapped = inspectLayerStart(y, raised, x, points, {raised});
    checkResult(!swapped.clear() && !swapped.contacts[0][0].clear() && swapped.contacts[0][1].clear(), "swapped");
    auto crossing = inspectLayerStart(x, points, y, points, {floorPoints});
    checkResult(!crossing.layers.clear() && !crossing.clear() && crossing.contacts[0][0].clear(), "crossing");

    // Exactly representable in both float capture data and double precision.
    constexpr float edge = 1.f / 512;
    for (auto* job : {&x, &y})
        job->spec.physics->colliders[0].radius = edge - .5 * job->spec.physics->thickness;
    for (float offset : {std::nextafter(edge, 0.f), edge, std::nextafter(edge, 1.f)})
    {
        auto target = points;
        for (std::size_t i = 1; i < target.size(); i += 3)
            target[i] = -offset;
        auto row = check(target);
        const auto& first = row.contacts[0][0];
        // The projected distance can round by one double ULP on either
        // neighbor. Keep both the exact tie and all three decisions strict.
        double error = std::abs(first.closest.distance - offset);
        if (first.required != edge || error > 2 * std::numeric_limits<double>::epsilon() * offset ||
            (offset == edge && error != 0) || row.clear() != (offset > edge))
        {
            std::cerr << std::setprecision(18) << "offset " << offset << ", measured "
                      << first.closest.distance << ", required " << first.required << ", clear "
                      << row.clear() << std::endl;
            throw std::runtime_error("Unexpected contact threshold");
        }
    }
    reject("Missing starting", [&] { inspectLayerStart(x, points, y, raised, {}); });
    reject("point count", [&] { check(Positions(3)); });
    for (auto* job : {&x, &y})
    {
        job->spec.physics->colliders.clear();
        job->colliderTriangles.clear();
    }
    auto empty = inspectLayerStart(x, points, y, raised, {});
    checkResult(empty.clear() && empty.contacts.empty(), "empty");
}

void sliding(const fs::path& root)
{
    auto a = write(root, "slideA", false, "slide");
    auto b = write(root, "slideB", true, "slide");
    auto path = root / "slidePair";
    prepareLayers({b, a}, path);
    auto job = verifyLayers({a, b}, path).simulation;
    DriveReader input(job);
    DriveSample sample;
    for(unsigned i = 0; i < 7; ++i)
    {
        input.read(i, sample);
        DriveField field(8);
        accumulateGoals(job, sample, field);
        const auto& d = field.slides;
        expect(d.size() == 4 && d[0].vertex == 1 && d[3].vertex == 6);
        expect(d[0].normal[1] == 1 && d[2].normal[1] == -1);
        expect(d[1].radius == .004 && d[3].radius == .006);
        expect(std::abs(field[2].influence - .81) < 1e-6 && std::abs(field[6].influence - .12) < 1e-6);
    }
    auto file = path / "input" / "slideNormals.bin";
    fs::resize_file(file, 11);
    reject("size", [&] { verifyLayers({a, b}, path); });
}

void mapping(const fs::path& root)
{
    auto a = write(root, "first", false);
    auto b = write(root, "second", true);
    auto pair = prepareLayers({b, a}, root / "merged");
    startCheck(pair);
    auto job = verifyLayers({a, b}, root / "merged").simulation;
    auto again = prepareLayers({a, b}, root / "reversed");
    expect(again.simulation.inputHash == job.inputHash && pair.simulation.inputHash == job.inputHash);
    expect(std::abs(pair.initial.distance - .005) < 1e-8 && pair.inputs[0].spec.clothId == "a");
    expect(job.spec.physics->fixed == Indices({0, 4}) && job.spec.physics->colliders.size() == 1);
    expect(job.triangles == Indices({0, 2, 1, 3, 1, 2, 4, 6, 5, 7, 5, 6}));
    expect(job.driveMap.vertices == Indices({1, 2, 2, 5, 6, 6}));
    expect(job.driveMap.weights == Positions({.75f, .25f, .9f, .75f, .25f, .6f}));
    for (unsigned k = 0; k < 8; k++)
    {
        auto site = pair.vertex(k);
        expect(site.layer == k / 4 && site.local == k % 4);
        if (k < 4)
        {
            auto face = pair.face(k), drive = pair.channel(k);
            expect(face.layer == k / 2 && face.local == k % 2 && drive.layer == k / 2 &&
                   drive.local == k % 2);
        }
    }
    reject("outside", [&] { pair.face(4); });
    reject("outside", [&] { pair.vertex(8); });
    reject("outside", [&] { pair.channel(4); });
    reject("count", [&] { pair.extract(0, points); });
    reject("", [&] { pair.extract(2, Positions(24)); });
    DriveReader left(pair.inputs[0]), right(pair.inputs[1]), both(job);
    for (unsigned k = 0; k < 7; ++k)
    {
        DriveSample first, second, merged;
        left.read(k, first);
        right.read(k, second);
        both.read(k, merged);
        first.strengths.insert(first.strengths.end(), second.strengths.begin(), second.strengths.end());
        first.targets.insert(first.targets.end(), second.targets.begin(), second.targets.end());
        expect(merged.strengths == first.strengths && merged.targets == first.targets);
        DriveField field(8);
        accumulateGoals(job, merged, field);
        expect(std::abs(field[2].influence - (.25 * k * .07 + .9 * .9)) < 1e-6);
        expect(std::abs(field[6].influence - (.25 * k * .07 + .6 * .2)) < 1e-6);
        expect(motionSample(job, k) == motionSample(pair.inputs[0], k));
        if (k % 2 == 0)
        {
            int frame = -2 + static_cast<int>(k / 2);
            auto combined = inputFrame(job, frame);
            for (unsigned i = 0; i < 2; ++i)
                expect(pair.extract(i, combined) == inputFrame(pair.inputs[i], frame));
        }
    }
    auto first = write(root, "fixedA", false, "", false);
    auto second = write(root, "fixedB", true, "", false);
    auto mixed = prepareLayers({first, b}, root / "mixed");
    expect(mixed.channel(0).layer == 1 && mixed.simulation.spec.drivePoints() == 3);
    auto fixed = prepareLayers({second, first}, root / "fixed");
    expect(!fixed.simulation.spec.hasDrives());
    reject("match both", [&] { verifyLayers({first, b}, root / "merged"); });
    reject("already exists", [&] { prepareLayers({a, b}, root / "merged"); });
    expect(verifyLayers({a, b}, root / "merged").simulation.inputHash == job.inputHash);
}

void sewing(const fs::path& root)
{
    const auto a = write(root, "seam_a", false, "stitch");
    const auto b = write(root, "seam_b", true, "stitch");
    auto pair = prepareLayers({b, a}, root / "joined");
    const auto& s = pair.simulation.spec.physics->stitches;
    expect(s.size() == 3 && s[0].peer.empty() && s[0].a == Indices{1,3} && s[0].b == Indices{6,4});
    expect(s[0].links().front().start == 5 && s[0].links().back().start == 1 && s[0].release() == 10);
    expect(s[1].a == Indices{0} && s[1].b == Indices{3} && s[1].release() == 0);
    expect(s[2].a == Indices{4} && s[2].b == Indices{7});
    expect(verifyLayers({a, b}, root / "joined").simulation.inputHash == pair.simulation.inputHash);
    for(const std::string change : {"none", "stitch-reversed", "stitch-stale", "stitch-orphan"})
    {
        auto bad = write(root, "peer-" + change, true, change);
        reject("Stitch mismatch", [&] { prepareLayers({a, bad}, root / ("bad-" + change)); });
    }
    const auto c = write(root, "seam_c", false, "stitch-arc");
    const auto d = write(root, "seam_d", true, "stitch-arc");
    auto arc = prepareLayers({d, c}, root / "joined_arc");
    const auto& joined = arc.simulation.spec.physics->stitches.front();
    const auto links = joined.links();
    expect(links.size() == 3 && links[1].point == 2 && links[1].edge0 == 6 && links[1].edge1 == 4);
    expect(links[1].mix == .25 && links[1].start == 4);
    expect(verifyLayers({c,d}, root / "joined_arc").simulation.inputHash == arc.simulation.inputHash);
    auto irregular = joined;
    irregular.b.insert(irregular.b.begin()+1, 7);
    irregular.arcB.insert(irregular.arcB.begin()+1, Stitch::arcScale/2);
    irregular.validate(8);
    auto both = irregular.links();
    expect(both.size() == 4 && !both[1].fromB && both[2].fromB);
    expect(both[2].point == 7 && both[2].edge0 == 2 && both[2].edge1 == 3);
    expect(std::abs(both[2].mix - 1./3.) < 1e-12);
    irregular.arcB[1] = irregular.arcA[1] + 1;
    expect(irregular.links().size() == 3);
    irregular.arcB[1] = 0;
    reject("arc lengths", [&] { irregular.validate(8); });
    irregular.arcA.clear();
    reject("arc lengths", [&] { irregular.links(); });
    auto t = s[0];
    t.a.push_back(0);
    reject("matching", [&] { t.validate(8); });
    t.a.pop_back();
    t.a[0] = t.b[1];
    reject("distinct", [&] { t.validate(8); });
    t = s[0];
    reject("bounds", [&] { t.validate(6); });
    t.stiffness = std::numeric_limits<double>::quiet_NaN();
    reject("stiffness", [&] { t.validate(8); });
    t = s[0];
    t.holdFrames = -1;
    reject("timing", [&] { t.validate(8); });
    t = s[2];
    t.delayFrames = 5;
    t.zipFrames = -40;
    t.holdFrames = 5;
    expect(t.links().front().start == 5 && t.release() == 18);
}

void materials(const fs::path& root)
{
    const auto first = root / "first" / "job.json";
    const auto uniform = verifyLayers({first, root / "second" / "job.json"}, root / "merged").simulation;
    expect(!uniform.spec.physics->secondMaterial);
    for(const std::string key : {"density", "thickness", "stretch", "shear", "bend", "friction"})
    {
        auto input = write(root, "change_" + key, true, key);
        auto path = root / ("mixed_" + key);
        auto pair = prepareLayers({input, first}, path);
        const auto job = verifyLayers({first, input}, path).simulation;
        auto again = prepareLayers({first, input}, root / ("other_" + key));
        expect(job.inputHash != uniform.inputHash && job.inputHash == again.simulation.inputHash);
        const auto& p = *job.spec.physics;
        const auto& region = p.secondMaterial.value();
        const auto& right = *pair.inputs[1].spec.physics;
        expect(region.faceBase == 2 && region.vertexBase == 4 && region.thickness == right.thickness);
        expect(region.stretch == right.stretch && region.shear == right.shear &&
               region.bending == right.bending && region.arealDensity == right.arealDensity);
        expect(p.thickness == .001 && p.layerGap() == .5 * (p.thickness + right.thickness));
        expect(p.thicknessAt(3) == p.thickness && p.thicknessAt(4) == right.thickness);
        auto bad = job.triangles;
        bad[0] = 5;
        reject("material boundary", [&] { p.validateBlocks(bad); });
        auto invalid = p;
        invalid.secondMaterial->vertexBase = 0;
        reject("material layout", [&] { invalid.validate(job.spec.start, job.spec.vertices); });
        invalid = p;
        invalid.secondMaterial->arealDensity = 0;
        reject("second material", [&] { invalid.validate(job.spec.start, job.spec.vertices); });
        if(key == "friction")
        {
            expect(p.colliders[0].friction == defaultFriction && p.colliders[0].secondFriction == .28);
            invalid = p;
            invalid.colliders[0].secondFriction = -1;
            reject("second contact friction", [&] { invalid.validate(job.spec.start, job.spec.vertices); });
        }
        if(key != "thickness") continue;

        // The thin fabric is closer to the plane, but only the thick one
        // violates the required clearance. A single nearest query misses it.
        auto xyz = inputFrame(job, p.restFrame);
        auto place = [&](float left, float rightY) {
            for(std::size_t i = 1; i < xyz.size(); i += 3)
                xyz[i] = i < 12 ? left : rightY;
        };
        place(.00095f, -.00085f);
        IndexedSurface plane({points, faces});
        ContactSurface cloth({xyz, job.triangles}, p);
        auto target = cloth.minimumMargin(plane, .0005);
        expect(!target.clear() && target.closest.firstFace < 2 && target.required == .001);
        auto conflict = cloth.pinConflict(xyz, points, {points, faces}, .0005);
        expect(conflict && conflict->vertex == 0);
        place(.0012f, -.00085f);
        cloth.refit(xyz);
        auto proxy = cloth.minimumMargin(plane, .0005);
        expect(proxy.clear() && proxy.closest.firstFace >= 2 && proxy.required == p.layerGap());
        expect(!cloth.pinConflict(xyz, points, {points, faces}, .0005));
        ContactMeasurement result{{}, target.closest, proxy.closest, target.required, proxy.required};
        expect(result.failed() && contactError(job, 1, 0, result).find("cloth face " +
               std::to_string(target.closest.firstFace)) != std::string::npos);
        result.target.distance = .0011;
        expect(!result.failed());
        place(.0012f, -.0007f);
        cloth.refit(xyz);
        expect(!cloth.minimumMargin(plane, .0005).clear());
        expect(cloth.pinConflict(xyz, points, {points, faces}, .0005)->vertex == 4);
    }
    for(auto distance : {.0005f, .0008f})
    {
        auto input = write(root, "thin_" + std::to_string(distance), true, "thickness", true, distance);
        reject("mm between a face", [&] { prepareLayers({first, input}, root / ("unsafe_" + std::to_string(distance))); });
    }
}

void invalid(const fs::path& root)
{
    const auto a = root / "first" / "job.json", b = root / "second" / "job.json";
    const std::pair<std::string, std::string> cases[] = {{"duplicate", "distinct cloth"},
                                                         {"legacy", "current physics"},
                                                         {"range", "frame range"},
                                                         {"fps", "fps"},
                                                         {"steps", "substeps"},
                                                         {"gravity", "gravity"},
                                                         {"precond", "preconditioner"},
                                                         {"prediction", "velocity prediction"},
                                                         {"strict", "velocity tolerance"},
                                                         {"extended", "Newton iteration limit"},
                                                         {"self", "self contact"},
                                                         {"plasticity", "bending plasticity"},
                                                         {"count", "collider count"},
                                                         {"id", "collider identity"},
                                                         {"radius", "radius"},
                                                         {"strength", "strength"},
                                                         {"motion", "motion at sample 3"},
                                                         {"topology", "topology for collider"}};
    for (const auto& [name, problem] : cases)
    {
        auto input = write(root, "change_" + name, true, name);
        auto out = root / ("reject_" + name);
        reject(problem, [&] { prepareLayers({a, input}, out); });
        expect(!fs::exists(out / "job.json"));
    }
    unsigned i = 0;
    for (float value : {.0f, .0005f, .001f})
    {
        auto name = std::to_string(++i);
        auto input = write(root, "gap_" + name, true, "", true, value);
        auto out = root / ("overlap_" + name);
        reject("mm between a face", [&] { prepareLayers({input, a}, out); });
        expect(!fs::exists(out / "job.json"));
    }
    auto clear = write(root, "barely", true, "", true, .001001f);
    expect(prepareLayers({a, clear}, root / "enough").initial.distance > .001);
    auto out = root / "interrupted";
    reject("interrupted", [&] {
        prepareLayers({a, b}, out, [&] {
            if (fs::exists(out / "input")) throw std::runtime_error("interrupted");
        });
    });
    expect(!fs::exists(out / "job.json"));
    auto modified = write(root, "changed", true);
    auto source = modified.parent_path() / "input" / "samples.bin";
    out = root / "during";
    bool changed = false;
    reject("changed during assembly", [&] {
        prepareLayers({a, modified}, out, [&] {
            if (changed || !fs::exists(out / "input")) return;
            std::fstream stream(source, std::ios::in | std::ios::out | std::ios::binary);
            const float replacement = .75f;
            stream.seekp(-static_cast<std::streamoff>(sizeof(float)), std::ios::end);
            stream.write(reinterpret_cast<const char*>(&replacement), sizeof(float));
            changed = true;
        });
    });
    expect(changed && !fs::exists(out / "job.json"));
    reject("checksum", [&] { prepareLayers({a, modified}, root / "again"); });
    fs::resize_file(root / "merged" / "input" / "targets.bin", 17);
    reject("size", [&] { verifyLayers({a, b}, root / "merged"); });
}
}

int wmain(int argc, wchar_t** argv)
{
    try
    {
        if (argc != 2) return 1;
        const fs::path path(argv[1]);
        if (!fs::create_directories(path)) throw std::runtime_error("Expected a fresh test directory");
        mapping(path);
        sliding(path);
        sewing(path);
        materials(path);
        invalid(path);
        std::cout << "Layer mapping, both follow channels, controls and invalid pairs passed\n";
        return 0;
    }
    catch (const std::exception& e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}

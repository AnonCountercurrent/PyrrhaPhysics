#include <pyrrha/job.h>
#include <pyrrha/contact_cache.h>
#include <fstream>
#include <limits>

#include <cmath>
#include <iostream>
#include <stdexcept>

namespace
{
using namespace pyrrha;

void expect(bool ok)
{
    if(!ok) throw std::runtime_error("Core contract failed");
}

template<class F>
void reject(F fn)
{
    try { fn(); }
    catch(const std::exception&) { return; }
    throw std::runtime_error("Expected rejection");
}

void checkContacts(Job job, const fs::path& root)
{
    auto points = inputFrame(job,job.spec.start);
    auto sample = motionSample(job,0);
    Positions a(sample.begin(), sample.begin()+12);
    Positions b(sample.begin()+12, sample.end());
    std::vector<ContactFrame> bodies{{a,a},{b,b}};
    auto write = [&](const std::string& name, bool cancel) {
        job.directory = root / name;
        job.spec.jobId = name;
        expect(fs::create_directory(job.directory));
        Output output(job);
        reject([&] { output.append(points); });
        auto bad = bodies;
        bad[0].observed[0] = std::numeric_limits<float>::infinity();
        reject([&] { output.append(points,bad); });
        for(int i = 0; i < 3; ++i)
        {
            bodies[0].observed[1] = a[1] + i*0.01f;
            bodies[1].target[2] = b[2] + i*0.02f;
            output.append(points,bodies);
        }
        if(cancel)
        {
            reject([&] { output.finish("fixture",[](){throw std::runtime_error("cancel");}); });
            expect(!fs::exists(job.directory/"result.json"));
        }
        else output.finish("fixture");
    };
    write("interrupted",true);
    write("contact-frame-test",false);
    const auto manifest = job.directory/"result.json";
    auto result = loadResult(manifest);
    ContactCache reader(result);
    expect(reader.triangles() == job.colliderTriangles);
    for(int f : {0,-2,-1,0})
    {
        auto pair = reader.read(f);
        expect(pair[0].observed[1] == a[1]+(f+2)*0.01f);
        expect(pair[1].target[2] == b[2]+(f+2)*0.02f);
        expect(pair[0].target == a && pair[1].observed == b);
    }
    reject([&] { reader.read(-3); });
    reject([&] { reader.read(1); });
    auto wrong = result;
    wrong.spec.jobId = "another";
    reject([&] { ContactCache other(wrong); });
    wrong = result;
    wrong.contactIndexHash.clear();
    reject([&] { ContactCache none(wrong); });
    const auto file = job.directory/"output/contact.bin";
    auto flip = [&](std::uint64_t offset) {
        std::fstream bytes(file,std::ios::in|std::ios::out|std::ios::binary);
        bytes.exceptions(std::ios::badbit | std::ios::failbit);
        bytes.seekg(offset);
        char bit = static_cast<char>(bytes.get() ^ 1);
        bytes.seekp(offset);
        bytes.put(bit);
        bytes.close();
    };
    for(std::uint64_t position : std::vector<std::uint64_t>{0,8,fs::file_size(file)-1})
    {
        flip(position);
        reject([&] { ContactCache badRecording(result); });
        flip(position);
    }
    flip(8+12*3+24*7);
    reject([&] { reader.read(-1); });
    expect(reader.read(0).at(0).target == a);
    fs::resize_file(file,42);
    reject([&] { reader.read(-2); });
    reject([&] { ContactCache truncated(result); });
    expect(outputFrame(loadResult(manifest),-1)==points);
}

void prepare(const fs::path& root)
{
    Spec s{"sample", "cloth"};
    s.vertices = 4;
    s.end = 3;
    s.fps = 30;
    const Indices triangles{0, 1, 2, 2, 1, 3};
    expect(s.frameBytes() == 48 && s.bytes() == 144);
    reject([&] { topologyHash(4, {0, 1, 4}); });
    reject([&] { topologyHash(4, {1, 1, 0}); });
    reject([&] { topologyHash(4, {1, 2}); });
    Positions square = {0,0,0, 0,0,1, 1,0,0, 1,0,1};
    validateSurface(square, triangles);
    reject([&] { validateSurface(square, {0,1,2, 2,1,0}); }); // opposite duplicate
    reject([&] { validateSurface(square, {0,1,2, 1,2,3}); }); // winding
    reject([&] { validateSurface(square, {0,1,2}); }); // isolated
    reject([&] { validateSurface(Positions(12, 0), triangles); });
    square.insert(square.end(), {2,0,0});
    reject([&] { validateSurface(square, {0,1,2, 2,1,3, 2,1,4}); }); // shared edge
    reject([&] { validateSurface(square, {0,1,2, 2,3,4}); }); // disconnected fan
    Capture write(root / "sample", s, triangles);
    reject([&] { write.append({1, 2, 3}); });
    reject([&] { write.finish(); });
    for(int i = 1; i <= 3; ++i)
    {
        float y = i * 0.1f;
        write.append({0, i == 2 ? 0.23f : y, 0, 1, y, 0, 0, y, 1, 1, y, 1});
    }
    auto job = write.finish();
    reject([&] { Capture duplicate(job.directory, s, triangles); });
    auto read = loadJob(job.directory / "job.json");
    expect(read.inputHash == job.inputHash && read.triangles == triangles);
    expect(inputFrame(read, 2).front() == 0 && inputFrame(read, 2).at(1) == 0.23f);
    reject([&] { inputFrame(read, 4); });

    Spec physical = s;
    physical.jobId = "physics";
    physical.backend = "uipc.cuda";
    physical.physics.emplace().legacy = true; // compatibility checks for schemas 2 and 3
    reject([&] { physical.validate(); });
    physical.physics->fixed = {0, 1};
    auto physicalHash = [&](const Spec& spec) {
        Capture check(spec, triangles);
        for(int f = 1; f <= 3; ++f) check.append(inputFrame(read, f));
        return check.finish().inputHash;
    };
    Capture physicalJob(root / "physics", physical, triangles);
    for(int f = 1; f <= 3; ++f) physicalJob.append(inputFrame(read, f));
    const auto fingerprint = physicalJob.finish().inputHash;
    auto simulation = loadJob(root / "physics/job.json");
    expect(simulation.spec.physics->fixed == Indices({0, 1}));
    expect(fingerprint != job.inputHash && fingerprint == physicalHash(physical));
    auto moving = physical;
    moving.jobId = "moving";
    moving.start = moving.physics->restFrame = -2;
    moving.end = 0;
    auto& colliders = moving.physics->colliders;
    colliders.push_back({"body-A", 4, 2, topologyHash(4, triangles)});
    colliders.push_back({"body-B", 3, 1, topologyHash(3, {0,1,2})});
    expect(moving.motionVertices() == 7 && moving.motionSamples() == 9 && moving.motionFaces() == 3);
    std::vector<Indices> surfaces{triangles, {0,1,2}};
    reject([&] { Capture missing(moving, triangles); });
    auto captureMotion = [&](Capture& take, float subframe) {
        for(int i = 0; i < 9; ++i)
        {
            if(i % 4 == 0) take.append(inputFrame(read, 1+i/4));
            auto sample = inputFrame(read, 1);
            sample.insert(sample.end(), {0,0,0, 0,1,0, 1,1,0});
            if(i == 3) sample[1] = subframe;
            take.appendMotion(sample);
        }
        return take.finish().inputHash;
    };
    Capture writer(root / "moving", moving, triangles, surfaces);
    auto motionHash = captureMotion(writer, 0.3f);
    auto loaded = loadJob(root / "moving/job.json");
    checkContacts(loaded,root);
    expect(loaded.inputHash == motionHash && loaded.colliderTriangles == surfaces);
    expect(motionSample(loaded, 3)[1] == 0.3f && motionSample(loaded, 8).size() == 21);
    reject([&] { motionSample(loaded, 9); });
    Capture equal(moving, triangles, surfaces), changed(moving, triangles, surfaces);
    expect(captureMotion(equal, 0.3f) == motionHash);
    expect(captureMotion(changed, 0.31f) != motionHash);
    std::swap(colliders[0], colliders[1]);
    reject([&] { moving.validate(); });
    std::swap(colliders[0], colliders[1]);
    colliders[0].radius = -1;
    reject([&] { moving.validate(); });

    physical.physics->bending *= 2;
    expect(fingerprint != physicalHash(physical));
    physical.physics->restFrame = 2;
    reject([&] { physical.validate(); });
    physical.physics->restFrame = 1;
    physical.physics->fixed = {0, 0};
    reject([&] { physical.validate(); });
    physical.physics->fixed = {1, 4};
    reject([&] { physical.validate(); });
    physical.physics->fixed = {1};
    physical.physics->thickness = 0;
    reject([&] { physical.validate(); });

    s.start = s.end = -3;
    s.jobId = "single";
    Capture single(root / "single", s, triangles);
    single.append(Positions(12, 0.5f));
    expect(single.finish().spec.frames() == 1);
    s.start = 0;
    reject([&] { s.validate(); });
}

void verify(const fs::path& root)
{
    auto result = loadResult(root / "sample/result.json");
    expect(result.spec.fps == 30 && result.spec.vertices == 4);
    for(int frame : {3, 1, 2, 2})
    {
        auto p = outputFrame(result, frame);
        const double height = frame == 2 ? 24 : 11 * frame - 1;
        expect(std::abs(p.at(1) * 100.0 - height) < 0.0001);
        expect(std::abs(p.at(4) * 100.0 - (11 * frame - 1)) < 0.0001);
    }
    reject([&] { outputFrame(result, 0); });
    auto one = loadResult(root / "single/result.json");
    expect(outputFrame(one, -3) == Positions(12, 0.5f));
}
}

int wmain(int argc, wchar_t** argv)
{
    if(argc != 3) return 1;
    try
    {
        if(std::wstring(argv[1]) == L"prepare") prepare(argv[2]);
        else if(std::wstring(argv[1]) == L"verify") verify(argv[2]);
        else if(std::wstring(argv[1]) == L"read") loadJob(argv[2]);
        else return 1;
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

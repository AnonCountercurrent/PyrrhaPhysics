#include "../Physics/support.h"
#include <pyrrha/contact_cache.h>

#include <iostream>
#include <limits>
#include <numeric>

namespace
{
using namespace test_support;

struct Scene
{
    Spec spec;
    physics::Sheet cloth;
    physics::Sheet floor;
    std::vector<Indices> faces;
    DriveMap drives;
    bool moving;

    Scene(const std::string& name, bool layered, bool support, bool grab, bool slide = false)
      : cloth(panel(6,6,0.015,-0.038,-0.036,layered ? 0.038 : 0.014)),
        floor(panel(9,9,0.04,-0.161,-0.162,0)), moving(slide)
    {
        spec.jobId = name;
        spec.clothId = "cloth";
        spec.backend = "uipc.cuda";
        spec.start = 0;
        spec.end = 16;
        spec.fps = 36;
        auto& p = spec.physics.emplace();
        p.restFrame = 0;
        p.substeps = 5;
        if(layered)
        {
            auto shelf = panel(8,8,0.024,-0.084,-0.084,0.018);
            cloth.rest.insert(cloth.rest.end(),shelf.rest.begin(),shelf.rest.end());
            for(auto i : shelf.triangles) cloth.triangles.push_back(36+i);
            p.fixed.resize(64);
            std::iota(p.fixed.begin(),p.fixed.end(),36u);
        }
        if(grab)
        {
            // An explicitly released handle on the first vertex.
            p.drives.push_back({"hand","grab",0.0,1});
            drives.vertices = {0};
            drives.weights = {1};
        }
        if(support)
        {
            faces.push_back(floor.triangles);
            p.colliders.push_back({"floor",81,128,topologyHash(81,floor.triangles)});
        }
        spec.vertices = static_cast<unsigned>(cloth.rest.size()/3);
    }

    Job write(const fs::path& root)
    {
        Capture output(root/spec.jobId, spec, cloth.triangles, faces, drives);
        for(int i=0; i<=80; ++i)
        {
            if(i%5==0) output.append(cloth.rest);
            if(spec.hasMotion())
            {
                auto samples = floor.rest;
                if(moving)
                    for(std::size_t k=0; k<samples.size(); k+=3)
                        samples[k] += float(0.001*std::max(0,i-20));
                if(spec.physics->colliders.size()==2)
                {
                    // This remote, frictionless collider never touches the
                    // test patch. Its material must not affect the belt.
                    auto remote = floor.rest;
                    for(std::size_t k=0; k<remote.size(); k+=3) remote[k] += 1.f;
                    samples.insert(samples.end(),remote.begin(),remote.end());
                }
                output.appendMotion(samples);
            }
            if(spec.hasDrives())
                output.appendDrives({{i==0 ? 1.f : 0.f},
                                     {cloth.rest[0],cloth.rest[1],cloth.rest[2]}});
        }
        auto job = output.finish();
        auto checked = loadJob(job.directory/"job.json");
        for(std::size_t j = 0; j < spec.physics->colliders.size(); ++j)
            if(checked.spec.physics->colliders.at(j).selfContact != spec.physics->colliders[j].selfContact)
                throw std::runtime_error("Collider contact setting did not round trip.");
        if(checked.inputHash != job.inputHash || checked.spec.physics->legacy != spec.physics->legacy ||
           checked.spec.physics->initialization != spec.physics->initialization ||
           checked.spec.physics->velocityPrediction != spec.physics->velocityPrediction ||
           checked.spec.physics->preconditioner != spec.physics->preconditioner)
            throw std::runtime_error("Capture did not round trip.");
        return checked;
    }
};

void invalid(const Spec& spec)
{
    try { spec.validate(); }
    catch(const std::exception&) { return; }
    throw std::runtime_error("Invalid contact parameters accepted.");
}

void create(const fs::path& root)
{
    Scene free("contact",false,true,false);
    auto& init = *free.spec.physics;
    invalid(free.spec);
    for(std::size_t i = 1; i < free.cloth.rest.size(); i += 3) free.cloth.rest[i] = .001486f;
    init.initialization = Initialization::contactOnly;
    free.write(root);
    init.fixed = {1};
    invalid(free.spec);
    init.fixed.clear();
    init.initialization = Initialization::laggedSagFree;
    free.spec.jobId = "balanced_v1";
    free.write(root);
    init.initialization = Initialization::sagFree;
    free.spec.jobId = "balanced";
    free.write(root);
    init.legacy = true;
    invalid(free.spec);
    init.legacy = false;
    init.preconditioner = Preconditioner::mas;
    free.spec.jobId = "balanced_mas";
    free.write(root);
    free.spec.jobId = "predicted_balanced_mas";
    init.velocityPrediction = true;
    free.write(root);
    init.colliders.clear();
    invalid(free.spec);
    init.initialization = Initialization::contactOnly;
    invalid(free.spec);
    init.initialization = static_cast<Initialization>(9);
    invalid(free.spec);
    Scene shelf("shelf",true,true,false);
    shelf.write(root);
    shelf.spec.jobId = "predicted_shelf";
    shelf.spec.physics->velocityPrediction = true;
    shelf.write(root);
    shelf.spec.physics->velocityPrediction = false;
    shelf.spec.jobId = "shelf_mas";
    shelf.spec.physics->preconditioner = Preconditioner::mas;
    shelf.write(root);
    shelf.spec.physics->legacy = true;
    invalid(shelf.spec);
    shelf.spec.physics->preconditioner = Preconditioner::diagonal;
    shelf.spec.physics->velocityPrediction = true;
    invalid(shelf.spec);
    shelf.spec.physics->velocityPrediction = false;
    shelf.spec.physics->legacy = false;
    auto& plastic = shelf.spec.physics->plasticity;
    for(auto bad : {BendPlasticity{-1}, BendPlasticity{1001}, BendPlasticity{1,-1},
                    BendPlasticity{1,10,0}, BendPlasticity{1,10,181}, BendPlasticity{1,10,90,-1},
                    BendPlasticity{std::numeric_limits<double>::quiet_NaN()}})
    {
        plastic = bad;
        invalid(shelf.spec);
    }
    plastic = {6,30,45,0.5};
    shelf.spec.validate();
    shelf.spec.physics->legacy = true;
    invalid(shelf.spec);
    plastic = {};
    shelf.spec.jobId = "legacy";
    shelf.write(root);
    shelf.spec.physics->colliders[0].selfContact = false;
    invalid(shelf.spec);
    shelf.spec.physics->colliders[0].selfContact = true;
    shelf.spec.jobId = "through";
    shelf.spec.physics->selfContact = false;
    invalid(shelf.spec);
    shelf.spec.physics->legacy = false;
    shelf.write(root);
    shelf.spec.jobId = "separate";
    shelf.spec.physics->colliders[0].selfContact = false;
    shelf.write(root);
    Scene fall("earth",false,false,true);
    fall.write(root);
    fall.spec.jobId = "half";
    fall.spec.physics->gravityY = -4.905;
    fall.write(root);
    fall.spec.physics->gravityY = std::numeric_limits<double>::infinity();
    invalid(fall.spec);
    Scene zero("zero",true,false,false);
    zero.spec.physics->gravityY = 0;
    zero.write(root);
    zero.spec.physics->legacy = true;
    invalid(zero.spec);
    Scene belt("slick",false,true,true,true);
    auto ordinary = belt;
    ordinary.spec.jobId = "ordinary";
    ordinary.write(root);
    ordinary.spec.jobId = "mixed";
    auto remote = ordinary.spec.physics->colliders.front();
    remote.id = "remote";
    remote.selfContact = false;
    remote.friction = 0;
    ordinary.spec.physics->colliders.push_back(remote);
    ordinary.faces.push_back(ordinary.floor.triangles);
    ordinary.write(root);
    auto& p = *belt.spec.physics;
    p.colliders[0].friction = 0;
    belt.write(root);
    belt.spec.jobId = "rough";
    p.colliders[0].friction = 0.7;
    belt.write(root);
    auto moving = belt;
    moving.spec.jobId = "moving";
    moving.spec.physics->colliders[0].selfContact = false;
    // A 0.25 mm strip on the animated surface is thinner than its
    // 1 mm contact diameter. The cloth must still ride the rough belt.
    for(int row = 0; row < 9; ++row)
    {
        const auto first = 3*9*row;
        moving.floor.rest[first] = moving.floor.rest[first+3] - 0.00025f;
    }
    moving.write(root);
    belt.spec.jobId = "rough_mas";
    p.preconditioner = Preconditioner::mas;
    belt.write(root);
    belt.spec.jobId = "predicted_rough_mas";
    p.velocityPrediction = true;
    belt.write(root);
    p.velocityPrediction = false;
    p.preconditioner = static_cast<Preconditioner>(9);
    invalid(belt.spec);
    p.preconditioner = Preconditioner::diagonal;
    p.legacy = true;
    invalid(belt.spec);
    p.legacy = false;
    p.colliders[0].friction = -0.1;
    invalid(belt.spec);
    p.colliders[0].friction = std::numeric_limits<double>::quiet_NaN();
    invalid(belt.spec);
}

void verify(const fs::path& manifest)
{
    auto result = loadResult(manifest);
    if(result.spec.hasMotion())
    {
        ContactCache contacts(result);
        if(contacts.read(result.spec.end).size() != result.spec.physics->colliders.size())
            throw std::runtime_error("Unexpected number of contact caches");
    }
}
}

int wmain(int argc, wchar_t** argv)
{
    if(argc != 3) return 1;
    try
    {
        const std::wstring mode = argv[1];
        if(mode == L"create") create(argv[2]);
        else if(mode == L"read") pyrrha::loadJob(argv[2]);
        else if(mode == L"verify") verify(argv[2]);
        else return 1;
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << '\n'; return 1; }
}

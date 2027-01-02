#pragma once

#include "read_guard.h"
#include "substep_io.h"

#include <pyrrha/layers.h>
#include <nlohmann/json.hpp>
#include <fstream>
#include <list>

namespace pyrrha::review
{
// Keep the inputs, outputs and (for joint versions) both members locked
// until the last sampled frame. All inspection modes use the same checks.
struct VerifiedSnapshot
{
    std::list<ReadGuard> locks;
    Result result;
    Job job;
    std::optional<Result> peer;
    std::optional<Job> peerJob;

    void holdInputs(const fs::path& dir)
    {
        locks.emplace_back(dir/"job.json");
        locks.emplace_back(dir/"input",true);
        for(const char* name:{"triangles","samples","motion","colliderTriangles","driveVertices",
                              "driveWeights","targets","strengths","slideNormals"})
        {
            const auto path=dir/"input"/(std::string(name)+".bin");
            if(fs::exists(path)) locks.emplace_back(path);
        }
    }

    Job source(const Result& r, const Checkpoint& check)
    {
        const auto dir=r.directory;
        holdInputs(dir);
        auto input=loadJob(dir/"job.json",check);
        const auto& a=input.spec;
        const auto& b=r.spec;
        require(a.jobId==dir.filename().u8string() && a.jobId==b.jobId && a.clothId==b.clothId &&
                a.backend==b.backend && input.topologyHash==r.topologyHash && input.inputHash==r.inputHash &&
                a.start==b.start && a.end==b.end && a.fps==b.fps && a.vertices==b.vertices &&
                a.physics && b.physics,"Review input differs from the recorded result");
        // The input digest authenticates the original settings. Also compare
        // the copy in the result, used to decode the recorded sample grids.
        require(nlohmann::json::parse(std::ifstream(dir/"job.json")).at("physics")==
                nlohmann::json::parse(std::ifstream(dir/"result.json")).at("physics"),
                "Different physics in input and result");
        return input;
    }

    VerifiedSnapshot(const fs::path& file, const nlohmann::json& q, const Checkpoint& check)
    {
        const auto dir=file.parent_path();
        locks.emplace_back(dir,true);
        locks.emplace_back(file);
        require(q.at("manifestSha256")==locks.back().manifestHash(check),"Review manifest changed");
        locks.emplace_back(dir/"output",true);
        locks.emplace_back(dir/"output/positions.bin");
        if(fs::exists(dir/substepFile)) locks.emplace_back(dir/substepFile);
        // Preview validates the receipt and identifiers before using any
        // paths from a layer result. Re-read under the group locks.
        const auto preview=loadResult(file,false,check);
        require(q.at("clothId")==preview.spec.clothId && q.at("outputHash")==preview.outputHash &&
                q.at("topologyHash")==preview.topologyHash,"Wrong result version");
        if(preview.layer)
        {
            const auto group=dir.parent_path()/preview.layer->groupId;
            const auto other=dir.parent_path()/preview.layer->peerJob;
            locks.emplace_back(group,true);
            locks.emplace_back(group/"complete.json");
            locks.emplace_back(group/"mapping.json");
            locks.emplace_back(other,true);
            locks.emplace_back(other/"result.json");
            locks.emplace_back(other/"output",true);
            locks.emplace_back(other/"output/positions.bin");
            if(!preview.substepIndexHash.empty()) locks.emplace_back(other/substepFile);
            auto pair=loadLayerResults(file,check);
            peerJob=source(pair[1],check);
            peer=std::move(pair[1]);
            result=std::move(pair[0]);
        }
        else result=loadResult(file,true,check);
        job=source(result,check);
    }
};
}

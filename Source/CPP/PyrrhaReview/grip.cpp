#include "grip.h"
#include "verified_snapshot.h"
#include "substep_io.h"
#include "surface_tree.h"

#include <pyrrha/contact_cache.h>
#include <pyrrha/drives.h>
#include <pyrrha/grip_track.h>
#include <pyrrha/layers.h>
#include <pyrrha/reach.h>

#include <fstream>
#include <iostream>
#include <list>
#include <set>

namespace pyrrha::review
{
namespace
{
using namespace geometry;
using Json=nlohmann::json;
using Step=std::int64_t;

int integer(const Json& value)
{
    require(value.is_number_integer() && value>=INT_MIN && value<=INT_MAX,"Invalid grip index or frame");
    return value.get<int>();
}

Json request()
{
    std::array<char,8193> bytes;
    std::cin.read(bytes.data(),bytes.size());
    require(std::cin.eof() && std::cin.gcount()<bytes.size(),"Oversize grip request");
    std::set<std::string> fields={"schemaVersion","manifestSha256","clothId","outputHash","topologyHash",
        "channel","body","first","last","vertex","bandMm","detailOnly"};
    auto q=Json::parse(bytes.data(),bytes.data()+std::cin.gcount(),
        [&](int depth,Json::parse_event_t event,Json& v) {
            require(depth<=1,"Expected flat grip request");
            if(event==Json::parse_event_t::key)
                require(depth==1 && fields.erase(v.get<std::string>()),"Unknown or repeated grip field");
            return true;
        });
    require(q.is_object() && fields.empty() && integer(q.at("schemaVersion"))==1,"Invalid grip request");
    require(q.at("bandMm").is_number() && q.at("bandMm")>=0 && q.at("bandMm")<=1.e6,
            "Invalid grip band");
    require(q.at("channel").is_string() && q.at("body").is_string() && q.at("detailOnly").is_boolean(),
            "Invalid grip source");
    return q;
}

struct Peak
{
    double mm=-1;
    Step step{};
    void add(double distance, Step index)
    {
        if(distance>mm) { mm=distance; step=index; }
    }
    Json value() const
    {
        if(mm<0) return nullptr;
        return {{"mm",mm},{"step",step}};
    }
};

struct Summary
{
    std::size_t index;
    Peak active, full;
    unsigned nearCount=0, intervals=0, segments=0, ambiguous=0;
    std::map<std::string,unsigned> reasons;

    void observe(const GripReading& x, double band)
    {
        if(x.gap<=band) ++nearCount;
        if(x.ambiguous) ++ambiguous;
        if(x.motion) ++intervals;
        segments=std::max(x.segment,segments);
        ++reasons[x.status];
    }
};

struct Patch
{
    std::size_t channel=0, focus=0;
    Indices vertices;
    std::vector<Summary> rows;
    std::vector<double> areas;
    double area=0;
    std::size_t count=0;

    Patch(const Job& job, const Json& q)
    {
        const auto& physics=*job.spec.physics;
        const auto& map=job.driveMap;
        std::size_t first=0;
        for(const auto& drive:physics.drives)
        {
            if(q.at("channel")==drive.id) break;
            first+=drive.points;
            ++channel;
        }
        require(channel<physics.drives.size() && physics.drives[channel].kind=="grab",
                "No such Grab in the recorded input");
        const int selected=integer(q.at("vertex"));
        const bool detail=q.at("detailOnly").get<bool>();
        require(selected>=-1 && selected<static_cast<int>(job.spec.vertices),"Invalid grip vertex");
        areas=driveAreas({inputFrame(job,job.spec.start),job.triangles},physics.fixed);
        const auto end=first+physics.drives[channel].points;
        for(auto i=first;i<end;++i)
        {
            const auto id=map.vertices.at(i);
            const auto weight=map.weights.at(i);
            if(weight<=0 || std::binary_search(physics.fixed.begin(),physics.fixed.end(),id)) continue;
            area+=areas.at(id)*weight;
            ++count;
            if(id==selected) focus=vertices.size();
            else if(detail) continue;
            require(vertices.size()<32768,"Too many grip points. Choose a single point.");
            vertices.push_back(id);
            rows.push_back({i});
        }
        require(!vertices.empty(),"No non-fixed recorded Grab points");
    }
};

Json contact(const GripReading& x)
{
    Json row={{"face",x.face},{"targetFace",x.targetFace},{"barycentric",x.barycentric},
              {"side",x.side},{"ambiguous",x.ambiguous},{"targetAmbiguous",x.targetAmbiguous},
              {"gapMm",x.gap*1000},{"targetGapMm",x.targetGap*1000},
              {"status",x.status},{"segment",x.segment}};
    if(x.normal) row["normalMm"]=*x.normal*1000;
    if(x.tangent) row["tangentMm"]=*x.tangent*1000;
    if(x.motion)
    {
        const auto& m=*x.motion;
        row["incrementMm"]={m.increment[0]*1000,m.increment[1]*1000};
        row["netMm"]={m.net[0]*1000,m.net[1]*1000};
        row["pathMm"]=m.path*1000;
    }
    return row;
}

Json combined(const Job& job, const DriveSample& sample, unsigned vertex, V actual)
{
    Goal goal;
    unsigned channels=0, slides=0;
    const auto& map=job.driveMap;
    std::size_t first=0, channel=0;
    for(const auto& d:job.spec.physics->drives)
    {
        const auto start=map.vertices.begin()+first;
        const auto end=start+d.points;
        first+=d.points;
        const auto strength=sample.strengths.at(channel++);
        const auto it=std::lower_bound(start,end,vertex);
        if(it==end || *it!=vertex || strength<=0) continue;
        if(d.usesNormal()) { ++slides; continue; }
        const auto index=it-map.vertices.begin();
        goal.add(map.weights.at(index),strength,point(sample.targets,index),d.grabStiffness);
        ++channels;
    }
    Json report={{"channels",channels},{"slides",slides},{"influence",goal.influence}};
    if(channels)
    {
        report["targetMm"]=1000*goal.position;
        report["deltaMm"]=1000*(goal.position-actual);
    }
    return report;
}

struct Collision
{
    std::size_t index=0;
    double radii=0;
    std::unique_ptr<ContactCache> cache;
    std::unique_ptr<GripTrack> track;
    const char* state="unselected";

    Collision(VerifiedSnapshot& source, const Patch& patch, const Json& q, const Checkpoint& check)
    {
        const auto& output=source.result;
        const auto& p=*source.job.spec.physics;
        if(q.at("body")=="") return;
        while(index<p.colliders.size() && q.at("body")!=p.colliders[index].id) ++index;
        require(index<p.colliders.size(),"No such recorded collision body");
        const auto file=output.directory/"output/contact.bin";
        const bool declared=Json::parse(std::ifstream(output.directory/"result.json")).contains("contactSurfaces");
        require(!declared || !output.contactIndexHash.empty(),"Invalid contact recording declaration");
        if(!declared || !fs::exists(file))
        {
            state="missing";
            return;
        }
        source.locks.emplace_back(file);
        cache=std::make_unique<ContactCache>(output,check);
        require(cache->triangles().at(index)==source.job.colliderTriangles.at(index),
                "Contact faces differ from the recorded input");
        radii=p.colliders[index].radius+.5*p.thickness;
        track=std::make_unique<GripTrack>(patch.vertices,cache->triangles().at(index),
                                          radii,q.at("bandMm").get<double>()*.001);
        state="frames";
    }
};
}

Json grip(const fs::path& manifest, const Checkpoint& check)
{
    const auto q=request();
    VerifiedSnapshot source(manifest,q,check);
    const auto& job=source.job;
    const auto& s=job.spec;
    const auto& physics=*s.physics;
    const auto sub=physics.substeps;
    const int rate=source.result.substepIndexHash.empty() ? 1 : sub;
    const int first=integer(q.at("first")), last=integer(q.at("last"));
    require(s.start<=first && first<=last && last<=s.end && (Step(last)-first)*rate<4096,
            "Choose a recorded range of 1 to 4096 grip samples");
    const Step low=(Step(first)-s.start)*sub, high=(Step(last)-s.start)*sub;
    const int stride=sub/rate;
    const auto read=recordedReader(source.result,rate);
    Patch patch(job,q);
    const auto& drive=physics.drives[patch.channel];
    const auto band=q.at("bandMm").get<double>()*.001;
    Collision surface(source,patch,q,check);
    DriveReader reader(job);
    DriveSample sample;
    auto timeline=Json::array();
    unsigned active=0, full=0, observations=0;
    for(Step step=0;step<=high;++step)
    {
        if(!(step%64)) check();
        reader.read(step,sample);
        if(step<low || step%stride) continue;
        check();
        const int frame=static_cast<int>(s.start+step/sub);
        const auto positions=read(frame,static_cast<int>((step%sub)/stride));
        const double strength=sample.strengths.at(patch.channel);
        if(strength>0) ++active;
        if(strength==1) ++full;
        auto& detail=timeline.emplace_back(Json{{"step",step},{"strength",strength}});
        unsigned nearCount=0;
        std::vector<GripReading> readings;
        if(surface.cache && step%sub==0)
        {
            readings=surface.track->observe(positions,surface.cache->read(frame).at(surface.index),check);
            ++observations;
        }
        for(std::size_t i=0;i<patch.rows.size();++i)
        {
            if(!(i%2048)) check();
            auto& row=patch.rows[i];
            const auto vertex=patch.vertices[i];
            const auto actual=point(positions,vertex), target=point(sample.targets,row.index);
            const auto delta=1000*(target-actual);
            const double error=std::sqrt(squared(delta));
            if(strength>0) row.active.add(error,step);
            if(strength==1) row.full.add(error,step);
            if(!readings.empty())
            {
                row.observe(readings[i],band);
                if(readings[i].gap<=band) ++nearCount;
            }
            if(i==patch.focus)
            {
                detail["targetMm"]=1000*target;
                detail["actualMm"]=1000*actual;
                if(strength>0)
                {
                    detail["deltaMm"]=delta;
                    detail["errorMm"]=error;
                }
                detail["combined"]=combined(job,sample,vertex,actual);
                if(!readings.empty()) detail["contact"]=contact(readings[i]);
            }
        }
        if(!readings.empty() && !q.at("detailOnly").get<bool>()) detail["nearCount"]=nearCount;
    }
    Json points=Json::array();
    for(std::size_t i=0;i<patch.rows.size();++i)
    {
        const auto& r=patch.rows[i];
        const auto vertex=patch.vertices[i];
        const auto weight=job.driveMap.weights[r.index];
        points.push_back({{"vertex",vertex},{"weight",weight},{"areaMm2",1.e6*patch.areas[vertex]*weight},
            {"active",r.active.value()},{"full",r.full.value()},{"near",r.nearCount},{"segments",r.segments},
            {"intervals",r.intervals},{"ambiguous",r.ambiguous},{"reasons",r.reasons}});
    }
    return {{"phase","complete"},{"schemaVersion",1},{"request",q},{"jobId",s.jobId},
            {"inputHash",job.inputHash},{"start",s.start},{"end",s.end},{"substeps",sub},{"stride",stride},
            {"vertex",patch.vertices[patch.focus]},{"pointCount",patch.count},{"areaMm2",1.e6*patch.area},
            {"bindFrame",drive.bindFrame},{"grabStiffness",drive.grabStiffness},
            {"activeSamples",active},{"fullSamples",full},{"surfaceSamples",observations},
            {"surface",surface.state},{"radiiMm",1000*surface.radii},
            {"points",std::move(points)},{"timeline",std::move(timeline)}};
}
}

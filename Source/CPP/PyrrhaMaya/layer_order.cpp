#include "layer_start.h"
#include "scene.h"
#include "sequence_mesh.h"

#include <pyrrha/layer_order.h>
#include <maya/MArgList.h>
#include <maya/MPxCommand.h>

#include <atomic>
#include <future>
#include <map>

namespace pyrrha::maya
{
namespace
{
using Json=nlohmann::json;

void require(bool ok, const char* message)
{
    if(!ok) throw std::invalid_argument(message);
}

struct Surface
{
    std::string id;
    double thickness;
    Positions points;
    Indices triangles;

    explicit Surface(StartGarment& g)
        : id(g.job.spec.clothId), thickness(g.job.spec.physics->thickness),
          points(std::move(g.points)), triangles(std::move(g.job.triangles)) {}
    OrderSurface view() const { return {id,{points,triangles},thickness}; }
};

// Only the Maya main thread owns the queue. A worker never retains a node,
// plug, selection, callback or Maya string. Teardown drains all pending work.
struct Task
{
    std::shared_ptr<std::atomic<bool>> stop;
    std::future<std::string> value;
};
std::map<std::string,Task> tasks;

std::string launch(StartGarment& first, StartGarment& second, std::string region)
{
    static std::uint64_t next=0;
    const auto ticket=std::to_string(++next);
    auto stop=std::make_shared<std::atomic<bool>>(false);
    auto job=std::async(std::launch::async,
        [a=Surface(first),b=Surface(second),region=std::move(region),stop] {
            return inspectLayerOrder(a.view(),b.view(),region,[&]{
                if(stop->load(std::memory_order_relaxed)) throw std::runtime_error("Cancelled");
            });
        });
    tasks.emplace(ticket,Task{std::move(stop),std::move(job)});
    return ticket;
}

unsigned index(const Json& x)
{
    require(x.is_number_integer() && x>=0 && x<=90000000,"Invalid material face");
    return x.get<unsigned>();
}

Json faceAt(const StartGarment& g, unsigned t)
{
    Point3d center{};
    Indices vertices;
    for(int j=0;j<3;++j)
    {
        const auto v=g.job.triangles.at(3ull*t+j);
        vertices.push_back(v);
        for(int k=0;k<3;++k) center[k]+=g.points.at(3ull*v+k)*(1000./3.);
    }
    return {{"face",t},{"vertices",vertices},{"centerMm",center}};
}

// Verify the displayed polygon layout before returning a component. Maya
// may store several triangles under one polygon on a display mesh.
struct Correspondence
{
    const StartGarment& g;
    Indices counts;

    Correspondence(const StartGarment& garment, const Json& path) : g(garment)
    {
        const auto& n=g.nodes;
        require(path==g.info.at("source") || path==g.info.at("result"),"Select a verified input or result");
        auto data=path==g.info.at("source") ? inputMesh(n) : plug(n.result,"outMesh").asMObject();
        Indices offsets;
        const auto layout=previewLayout(data,offsets,false);
        const auto& triangles=g.job.triangles;
        require(layout.vertices==g.job.spec.vertices && offsets.size()==triangles.size(),
                "Displayed and starting faces differ");
        for(std::size_t i=0;i<offsets.size();++i)
            require(layout.corners.at(offsets[i])==triangles[i],"Displayed triangle order changed");
        std::size_t nTriangles=0;
        counts.reserve(layout.counts.size());
        for(auto size:layout.counts)
        {
            require(size>=3,"Invalid display polygon");
            counts.push_back(size-2);
            nTriangles+=size-2;
        }
        require(nTriangles*3==triangles.size(),"Missing display faces");
    }

    Json faces(unsigned polygon) const
    {
        require(polygon<counts.size(),"Unknown selected polygon");
        unsigned first=0;
        for(unsigned i=0;i<polygon;++i) first+=counts[i];
        Json matches=Json::array();
        for(unsigned j=0;j<counts[polygon];++j) matches.push_back(faceAt(g,first+j));
        return matches;
    }

    unsigned locate(const Json& hit) const
    {
        const auto triangle=index(hit.at("face"));
        require(hit.at("id")==g.job.spec.clothId &&
                hit.at("vertices")==faceAt(g,triangle).at("vertices"),"Material hit changed");
        unsigned first=0;
        for(unsigned i=0;i<counts.size();++i)
        {
            first+=counts[i];
            if(triangle<first) return i;
        }
        throw std::invalid_argument("Missing material face");
    }
};

class OrderCommand final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            require(args.length()==2,"Expected a layer order operation and request");
            const std::string op=args.asString(0).asUTF8(), data=args.asString(1).asUTF8();
            if(op=="poll" || op=="cancel")
            {
                auto it=tasks.find(data);
                if(op=="cancel")
                {
                    if(it!=tasks.end())
                    {
                        it->second.stop->store(true,std::memory_order_relaxed);
                        tasks.erase(it);
                    }
                    return MS::kSuccess;
                }
                require(it!=tasks.end(),"Unknown order query");
                if(it->second.value.wait_for(std::chrono::seconds(0))!=std::future_status::ready)
                {
                    setResult("running");
                    return MS::kSuccess;
                }
                auto result=std::move(it->second.value);
                tasks.erase(it);
                setResult(utf8(result.get()));
                return MS::kSuccess;
            }
            require(data.size()<=32768,"Oversize layer order request");
            const auto q=Json::parse(data,[](int depth,Json::parse_event_t,Json&){
                require(depth<=5,"Invalid layer order request");
                return true;
            });
            CheckedPair pair(utf8(q.at("first").get<std::string>()),utf8(q.at("second").get<std::string>()),false);
            require(q.at("stamp")==pair.stamp(),"The checked start geometry changed");
            if(op=="verify")
            {
                setResult(1);
                return MS::kSuccess;
            }
            const bool swap=q.at("inner")==pair.b.job.spec.clothId;
            require(swap || q.at("inner")==pair.a.job.spec.clothId,"Unknown inner garment");
            auto& a=swap ? pair.b : pair.a;
            auto& b=swap ? pair.a : pair.b;
            if(op=="start")
                setResult(utf8(launch(a,b,q.at("region").dump())));
            else if(op=="faces")
            {
                const auto row=Correspondence(a,q.at("path")).faces(index(q.at("polygon")));
                setResult(utf8(row.dump()));
            }
            else if(op=="locate")
            {
                const auto i=Correspondence(a,a.info.at("result")).locate(q.at("insideHit"));
                const auto j=Correspondence(b,b.info.at("result")).locate(q.at("outsideHit"));
                setResult(utf8(Json::array({i,j}).dump()));
            }
            else throw std::invalid_argument("Unknown layer order operation");
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};
}

void* layerOrderCommand() { return new OrderCommand; }

void closeLayerOrder()
{
    for(auto& item:tasks) item.second.stop->store(true,std::memory_order_relaxed);
    tasks.clear();
}
}

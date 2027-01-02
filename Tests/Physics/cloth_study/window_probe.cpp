// Test backend for the actual Worker. An explicit, bounded stdin request
// selects one window. Only the independent verifier can seal a recording.
#include "solve.h"
#include "contact_observer.h"
#include <pyrrha/drives.h>
#include <pyrrha/grip_track.h>

#include <uipc/core/contact_system_feature.h>
#include <nlohmann/json.hpp>
#include <windows.h>

#include <algorithm>
#include <fstream>
#include <iostream>

namespace pyrrha::backend
{
namespace
{
using Json = nlohmann::json;
using Point = Eigen::Vector3d;
using Points = std::vector<Point>;

void require(bool ok, const char* why)
{
    if(!ok) throw std::runtime_error(why);
}

fs::path modules()
{
    wchar_t path[32768];
    const auto dll = GetModuleHandleW(L"uipc_core.dll");
    require(dll != nullptr, "Missing uipc_core.dll");
    const auto n = GetModuleFileNameW(dll, path, 32768);
    require(n > 0 && n < 32768, "No SDK path");
    return fs::path(path).parent_path();
}

int step(const Json& n, int max)
{
    require(n.is_number_integer() && n >= 0 && n <= max, "Invalid window position");
    return n.get<int>();
}

struct Feature
{
    std::int32_t kind;
    std::array<std::int32_t,4> ids{-1,-1,-1,-1};
    std::array<double,12> coordinates{};
};

// Read ordering and block ids from the engine. Export only topology of
// friction candidates frozen at the beginning of this update. Neither the
// last assembly gradient nor the trial energy is evidence of normal support.
template<int N>
void exportSet(uipc::core::ContactSystemFeature& contact, const char* type, int kind,
               physics::ContactWindow::Block cloth, physics::ContactWindow::Block body,
               const Points& x, const Points& y, const Indices& patch,
               std::vector<Feature>& out, const Checkpoint& cancel)
{
    using namespace uipc;
    geometry::Geometry data;
    contact.contact_energy(type, data);
    if(!data.instances().size()) return;
    const auto topo = data.instances().find<Vector<IndexT,N>>("topo");
    require(topo && topo->view().size() == data.instances().size(), "Missing frozen stencil");
    std::size_t ordinal = 0;
    for(const auto& ids : topo->view())
    {
        if(!(ordinal++ % 4096)) cancel();
        Feature f{kind};
        bool selected = false, proxy = false, other = false;
        for(int j = 0; j < N; ++j)
        {
            const auto a = ids[j]-cloth.offset, b = ids[j]-body.offset;
            const Point* p = nullptr;
            if(a >= 0 && static_cast<std::size_t>(a) < x.size())
            {
                f.ids[j] = a;
                selected |= std::binary_search(patch.begin(),patch.end(),static_cast<unsigned>(a));
                p = &x[a];
            }
            else if(b >= 0 && static_cast<std::size_t>(b) < y.size())
            {
                f.ids[j] = static_cast<int>(x.size()) + b;
                proxy = true;
                p = &y[b];
            }
            else { other = true; break; }
            std::copy_n(p->data(), 3, f.coordinates.begin()+3*j);
        }
        if(selected && proxy && !other)
        {
            require(out.size() < 262144, "Too many frozen features");
            out.push_back(f);
        }
    }
}

template<class T> void write(std::ostream& out, const T& value)
{
    static_assert(std::is_trivially_copyable_v<T>);
    out.write(reinterpret_cast<const char*>(&value), sizeof(T));
}

class Recorder final : public physics::ContactWindow
{
    std::ofstream out;
    const Job& job;
    Checkpoint check;
    int stop, next;
    std::size_t body = 0, channel = 0;
    Indices selected, offsets;
    DriveReader reader;
    DriveSample sampleDrive;
    int cursor = 0;
    std::unique_ptr<GripTrack> tracker;
    Points x, y;

    void savePose(int k, Block cloth, Block proxy, const ContactFrame& state)
    {
        x.assign(cloth.positions.begin(),cloth.positions.end());
        y.assign(proxy.positions.begin(),proxy.positions.end());
        while(cursor <= k)
        {
            if(!(cursor%64)) check();
            reader.read(cursor++,sampleDrive);
        }
        // Match the float32 trajectory used by the published cache. Keep
        // double precision separately for all vertices of a frozen stencil.
        Positions p;
        p.reserve(x.size()*3);
        for(const auto& v : x)
            for(int a = 0; a < 3; ++a) p.push_back(static_cast<float>(v[a]));
        const ContactFrame initial = k == 0 ? ContactFrame{state.target,state.target} : ContactFrame{};
        const auto& frame = k == 0 ? initial : state;
        const auto& triangles = job.colliderTriangles.at(body);
        auto readings = tracker->observe(p,frame,check);
        write(out,k);
        write(out,sampleDrive.strengths.at(channel));
        for(std::size_t i = 0; i < selected.size(); ++i)
        {
            const auto& r = readings.at(i);
            for(int j = 0; j < 3; ++j) write(out,p.at(selected[i]*3+j));
            for(int j = 0; j < 3; ++j) write(out,sampleDrive.targets.at(offsets[i]*3+j));
            write(out,static_cast<std::uint32_t>(r.face));
            write(out,static_cast<std::uint32_t>(r.targetFace));
            for(int j = 0; j < 3; ++j)
            {
                const auto id = triangles.at(3*r.face+j);
                for(int a = 0; a < 3; ++a) write(out,frame.observed.at(3*id+a));
            }
            write(out,r.barycentric);
            write(out,r.gap);
            write(out,r.targetGap);
            const double missing = std::numeric_limits<double>::quiet_NaN();
            write(out,r.normal.value_or(missing));
            write(out,r.tangent.value_or(missing));
            write(out,static_cast<int>(r.ambiguous));
            write(out,static_cast<int>(r.targetAmbiguous));
            write(out,r.side);
            write(out,r.segment);
            write(out,r.motion ? r.motion->increment : std::array<double,2>{missing,missing});
            std::array<char,16> status{};
            std::string_view name(r.status);
            require(name.size() < status.size(), "Unknown grip status");
            std::copy(name.begin(),name.end(),status.begin());
            write(out,status);
        }
    }

public:
    Recorder(const Job& j, const Json& q, Checkpoint cancel) : job(j), check(std::move(cancel)), reader(job)
    {
        require(q.is_object() && q.size() == 7 && q.at("schema") == 1 &&
                q.at("input") == job.inputHash && q.at("topology") == job.topologyHash,
                "Window request does not match this input");
        const auto& p = *job.spec.physics;
        const int total = static_cast<int>((job.spec.frames()-1)*p.substeps);
        first = next = step(q.at("first"),total);
        stop = step(q.at("last"),total);
        require(first <= stop && stop-first < 4096, "Choose 1 to 4096 accepted positions");
        last = stop + (stop < total);
        while(body < p.colliders.size() && p.colliders[body].id != q.at("body").get_ref<const std::string&>()) ++body;
        require(body < p.colliders.size(), "No matching collider");
        unsigned base = 0;
        while(channel < p.drives.size() && p.drives[channel].id != q.at("grab").get_ref<const std::string&>())
            base += p.drives[channel++].points;
        require(channel < p.drives.size() && p.drives[channel].kind == "grab", "No matching Grab");
        for(auto i = base; i < base+p.drives[channel].points; ++i)
        {
            const auto vertex = job.driveMap.vertices.at(i);
            if(job.driveMap.weights.at(i) <= 0 || std::binary_search(p.fixed.begin(),p.fixed.end(),vertex)) continue;
            offsets.push_back(i);
            selected.push_back(vertex);
        }
        require(!selected.empty() && std::is_sorted(selected.begin(),selected.end())
                && selected.size()*(stop-first+1) <= 1000000, "Invalid or excessive window");
        const auto& b = p.colliders[body];
        auto thickness = p.thickness;
        if(p.secondMaterial)
        {
            const auto i = p.secondMaterial->vertexBase;
            require(selected.front() >= i || selected.back() < i, "Grab crosses material boundary");
            if(selected.front() >= i) thickness = p.secondMaterial->thickness;
        }
        tracker = std::make_unique<GripTrack>(selected,job.colliderTriangles.at(body),
                                              b.radius + .5*thickness, .0005);
        require(!fs::exists(job.directory/"window.pending"), "Use a fresh job");
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.open(job.directory/"window.pending",std::ios::binary);
        out << Json{{"version",1},{"request",q},{"vertices",selected},{"body",body},
                    {"channel",channel},{"substeps",p.substeps},{"fps",job.spec.fps},
                    {"firstFrame",job.spec.start},{"endFrame",job.spec.end}}.dump() << '\n';
    }

    void sample(int k, uipc::core::ContactSystemFeature& contact, std::span<const Block> blocks,
                const std::vector<ContactFrame>& bodies) override
    {
        require(k == next++ && k <= last && blocks.size() == bodies.size()+1, "Unexpected state");
        const auto cloth = blocks[0], proxy = blocks[body+1];
        require(cloth.positions.size() == job.spec.vertices &&
                proxy.positions.size()*3 == bodies.at(body).target.size(), "Contact block mismatch");
        if(k > first)
        {
            std::vector<Feature> features;
            exportSet<4>(contact,"PT+F",0,cloth,proxy,x,y,selected,features,check);
            exportSet<4>(contact,"EE+F",1,cloth,proxy,x,y,selected,features,check);
            exportSet<3>(contact,"PE+F",2,cloth,proxy,x,y,selected,features,check);
            exportSet<2>(contact,"PP+F",3,cloth,proxy,x,y,selected,features,check);
            write(out,k);
            write(out,static_cast<int>(features.size()));
            for(const auto& f : features)
            {
                write(out,f.kind);
                write(out,f.ids);
                write(out,f.coordinates);
            }
        }
        if(k <= stop) savePose(k,cloth,proxy,bodies.at(body));
        require(out.tellp() <= 256*1024*1024, "Window exceeds study size limit");
    }

    void finish()
    {
        require(next == last+1, "Incomplete recording");
        if(stop == last)
        {
            write(out,-1); // No successor. Unknown, not an empty set.
            write(out,-1);
        }
        out.close();
    }
};
}

const char* workerName() { return "PyrrhaWindowProbe"; }
const char* version() { return "libuipc " PYRRHA_UIPC_VERSION; }
std::string check() { modules(); return "CUDA contact window study"; }

SolveTiming compute(const Job& job, const Append& append, const Checkpoint& cancel, const Intermediate& between)
{
    auto env = settings(job);
    std::array<char,4097> bytes;
    std::cin.read(bytes.data(),bytes.size());
    require(std::cin.eof() && std::cin.gcount()<bytes.size(), "Expected one bounded window request");
    const auto q = Json::parse(bytes.data(),bytes.data()+std::cin.gcount());
    if(q.is_null()) // Same test binary and initialization without observation.
        return solve(job,modules(),job.directory,env,append,cancel,between);
    Recorder record(job,q,cancel);
    env.contactWindow = &record;
    auto timing = solve(job,modules(),job.directory,env,append,cancel,between);
    record.finish();
    return timing;
}
}

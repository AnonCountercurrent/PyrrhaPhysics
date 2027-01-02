// Synchronous host oracle for small swatches. Exactly one world per process.
// A missing request leaves every original friction branch active.
#include "study_anchor.cuh"
#include <Eigen/Geometry>
#include <fstream>
#include <iomanip>
#include <map>
#include <memory>
#include <stdexcept>
#include <vector>

namespace uipc::backend::cuda::study
{
namespace
{
using Positions = std::vector<Vector3>;
using Frame = Matrix<Float, 3, 2>;

void ensure(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

void checked(cudaError_t code)
{
    if(code != cudaSuccess) throw std::runtime_error(cudaGetErrorString(code));
}

template <typename T>
std::vector<T> download(const T* src, size_t count)
{
    std::vector<T> host(count);
    if(count) checked(cudaMemcpy(host.data(),src,sizeof(T)*count,cudaMemcpyDeviceToHost));
    return host;
}

struct Material
{
    int body = 0;
    int point = 0;
    bool operator<(const Material& other) const
    {
        return body < other.body || (body == other.body && point < other.point);
    }
};

struct Stored
{
    Vector4i ids;
    Vector3 n;
    Vector3 offset;
    Vector2 lastBeta;
    int side;
};

struct Trial
{
    Material key;
    Vector4i ids;
    Vector2 beta;
    Frame axes;
    Vector3 n;
    Vector2 frozen;
    Float limit;
    int side;
    int source;
};

Vector3 relative(const Positions& x, const Vector4i& p, const Vector2& w)
{
    return x[p[0]] - ((1.-w[0]-w[1])*x[p[1]]+w[0]*x[p[2]]+w[1]*x[p[3]]);
}

Vector3 normal(const Positions& x, const Vector4i& p)
{
    Vector3 a = x[p[2]]-x[p[1]], b = x[p[3]]-x[p[1]], v = a.cross(b);
    ensure(v.norm() > 1.e-9*a.norm()*b.norm(), "Degenerate study plate");
    return v.normalized();
}

struct Experiment
{
    int step = 0, last = 0;
    bool verbose = false, bridge = false, moving = false;
    // Compute and transfer history as usual but never return it to the
    // energy or assembly kernels. The watch files are hypothetical.
    bool watch = false;
    int checkpoint = 0;
    bool restore = false;
    std::vector<Float> reach;
    Float delta = 0;
    std::vector<int> member, local;
    std::vector<Float> friction;
    Positions previous;
    std::map<Material,Stored> accepted;
    std::vector<Trial> working;
    cuda_tool::DeviceBuffer<Frozen> device;
    std::ofstream log, events;
    int pt = 0, ee = 0, pe = 0, pp = 0, prepared = 0, ambiguous = 0;
    bool ready = false;

    // Identify each disjoint block by the complete input geometry. Never
    // assume a fixed order of global FEM and collision-surface vertices.
    void configure(std::ifstream& in, const Positions& x)
    {
        int count = 0;
        std::string magic;
        in >> magic >> delta >> verbose >> bridge >> moving >> last >> count;
        watch = magic == "ANCHOR_WATCH1";
        ensure(in && (magic == "ANCHOR2" || watch) && std::isfinite(delta) && delta > 0. && last > 0
               && count >= 2 && count < 1024, "Bad study header");
        member.assign(x.size(), -1);
        local.assign(x.size(), -1);
        for(int k=0; k<count; ++k)
        {
            int n = 0;
            Float mu = 0.;
            Float activation = 0.;
            in >> n >> mu >> activation;
            ensure(std::isfinite(activation) && activation > 0., "Invalid activation radius");
            reach.push_back(activation);
            ensure(in && n >= 3 && size_t(n) <= x.size() && std::isfinite(mu) && mu >= 0.,
                   "Invalid study block");
            friction.push_back(mu);
            Positions input(n);
            for(auto& p : input) in >> p.x() >> p.y() >> p.z();
            ensure(static_cast<bool>(in), "Incomplete study geometry");
            int start = -1;
            for(int i=0; size_t(i+n)<=x.size(); ++i)
            {
                bool equal = true;
                for(int j=0; j<n; ++j)
                    if(member[i+j] != -1 || (input[j]-x[i+j]).norm() > 1.e-8)
                    {
                        equal = false;
                        break;
                    }
                if(!equal) continue;
                ensure(start < 0, "Ambiguous body mapping");
                start = i;
            }
            ensure(start >= 0, "Unmatched study coordinates");
            for(int j=0; j<n; ++j)
            {
                member[start+j] = k;
                local[start+j] = j;
            }
        }
        for(int block : member) ensure(block >= 0, "Unclassified block");
        std::ifstream task("cut.in");
        if(task)
        {
            std::string mode;
            ensure(!watch, "Observation-only checkpoints are unsupported");
            task >> mode >> checkpoint;
            ensure(task && (mode == "save" || mode == "restore") && checkpoint > 0 && checkpoint < last,
                   "Invalid anchor checkpoint request");
            restore = mode == "restore";
        }
        log.exceptions(std::ios::badbit | std::ios::failbit);
        log.open(watch ? "watch-anchors.csv" : "accepted-anchors.csv");
        log << "step,pt,ee,pe,pp,snapshots,selected,maintained,moved,ambiguous,sliding,lost,committed,"
               "maxElasticM,maxTrialM,limitN,fx,fy,fz,dissipationJ,elasticJ\n" << std::setprecision(17);
        if(verbose)
        {
            events.exceptions(std::ios::badbit | std::ios::failbit);
            events.open(watch ? "watch-pairs.csv" : "anchor-pairs.csv");
            events << "step,body,point,a,b,c,beta1,beta2,side,source,limitN,u0,v0,du,dv,u1,v1,fx,fy,fz\n"
                   << std::setprecision(17);
        }
    }


    void store_history() const
    {
        std::ofstream out;
        out.exceptions(std::ios::badbit | std::ios::failbit);
        out.open("anchor.state");
        out << std::setprecision(17) << "PT_STATE3 " << step << ' ' << accepted.size() << '\n';
        for(const auto& [key, a] : accepted)
        {
            out << key.body << ' ' << key.point << ' ' << local[key.point] << ' ' << a.side;
            for(int j=1; j<4; ++j) out << ' ' << local[a.ids[j]];
            out << ' ' << a.lastBeta[0] << ' ' << a.lastBeta[1];
            for(int j=1; j<4; ++j) out << ' ' << a.ids[j];
            for(int j=0; j<3; ++j) out << ' ' << a.n[j];
            for(int j=0; j<3; ++j) out << ' ' << a.offset[j];
            out << '\n';
        }
        out.close();
    }

    void read_history()
    {
        std::ifstream in("anchor.state");
        std::string magic;
        size_t count = 0;
        in >> magic >> step >> count;
        ensure(in && magic == "PT_STATE3" && step == checkpoint && count <= member.size()*friction.size(),
               "Wrong anchor history");
        auto block = [&](int id) {
            ensure(id >= 0 && size_t(id) < member.size(),"Invalid saved vertex");
            return member[id];
        };
        for(size_t i=0; i<count; ++i)
        {
            Material key;
            Stored a;
            Vector4i mapping;
            in >> key.body >> key.point >> mapping[0] >> a.side;
            for(int j=1; j<4; ++j) in >> mapping[j];
            in >> a.lastBeta[0] >> a.lastBeta[1];
            a.ids[0] = key.point;
            for(int j=1; j<4; ++j) in >> a.ids[j];
            for(int j=0; j<3; ++j) in >> a.n[j];
            for(int j=0; j<3; ++j) in >> a.offset[j];
            ensure(in && key.body > 0 && block(key.point)==0 && (a.side == -1 || a.side == 1)
                   && a.lastBeta.allFinite() && a.lastBeta.minCoeff() > -1.e-7
                   && a.lastBeta.sum() < 1.+1.e-7 && a.offset.allFinite() && a.n.allFinite() && std::abs(a.n.norm()-1.) < 1.e-9
                   && a.offset.norm() <= delta*(1.+1.e-9)
                   && (!moving || std::abs(a.n.dot(a.offset)) < 1.e-10), "Invalid saved anchor");
            for(int j=1; j<4; ++j)
                ensure(block(a.ids[j]) == key.body,"Wrong saved body");
            for(int j=0; j<4; ++j)
                ensure(mapping[j] == local[a.ids[j]],"Saved block mapping changed");
            ensure(accepted.emplace(key,a).second,"Duplicate saved anchor");
        }
        std::string extra;
        ensure(!(in >> extra), "Trailing anchor data");
    }

    void prepare(const IPCSimplexFrictionalContactLaggedLaunchInfo& info)
    {
        // If adaptive contact parameters trigger a second precomputation,
        // discard only the pending view. Never advance committed memory here.
        ++prepared;
        working.clear();
        pt = static_cast<int>(info.PTs.size());
        ee = static_cast<int>(info.EEs.size());
        pe = static_cast<int>(info.PEs.size());
        pp = static_cast<int>(info.PPs.size());
        ambiguous = 0;
        checked(cudaStreamSynchronize(info.stream));
        auto pairs = download(info.PTs.data(), pt);
        auto lag = download(info.lagged.data(), pt);
        std::vector<Frozen> values(pt, Frozen{0.,0.,0.});
        std::map<Material,int> multiplicity;
        for(int i=0; i<pt; ++i)
        {
            const auto& p = pairs[i];
            if(!member[p[0]] && member[p[1]] && lag[i][0] > 0.)
                ++multiplicity[{member[p[1]], p[0]}];
        }
        for(int i=0; i<pt; ++i)
        {
            const auto& p = pairs[i];
            const int body = member[p[1]];
            if(member[p[0]] || !body || !(friction[body] > 0.) || !(lag[i][0] > 0.)) continue;
            ensure(body == member[p[2]] && body == member[p[3]], "Mixed study triangle");
            const Material key{body,p[0]};
            if(multiplicity.at(key) != 1)
            {
                ++ambiguous;
                continue;  // Original smooth friction, discard any stale anchor.
            }
            const auto& L = lag[i];
            Frame axes;
            for(int c=0; c<2; ++c)
                for(int r=0; r<3; ++r) axes(r,c) = L[3+3*c+r];
            const Vector2 w{L[1],L[2]};
            if(moving)
            {
                Chart chart(previous[p[1]], previous[p[2]], previous[p[3]]);
                if(!(chart.length > 1.e-9 && chart.height > 1.e-9 && chart.n.allFinite()
                     && chart.height > 1.e-7*chart.length && chart.length > 1.e-7*chart.height))
                    continue;  // Exclude uncertain charts from the frozen history.
                axes.col(0) = chart.u;
                axes.col(1) = chart.v;
            }
            Vector3 n = normal(previous, p);
            int side = n.dot(relative(previous,p,w)) > 0. ? 1 : -1;
            Vector2 elastic = Vector2::Zero();
            int source = 0;
            auto it = accepted.find(key);
            if(it != accepted.end() && it->second.side == side && it->second.n.dot(n) > .99999)
            {
                const auto& state = it->second;
                int shared = 0;
                for(int a=1; a<=3; ++a)
                    for(int b=1; b<=3; ++b) shared += p[a] == state.ids[b];
                if(shared == 3 || (bridge && shared == 2))
                {
                    source = shared == 3 ? 1 : 2;
                    elastic = axes.transpose()*state.offset;
                }
            }
            Float limit = friction[body]*L[0]/(info.dt*info.dt);
            ensure(std::isfinite(limit) && elastic.allFinite(), "Invalid frozen anchor");
            values[i] = {elastic[0],elastic[1],delta,int(moving)};
            working.push_back({key,p,w,axes,n,elastic,limit,side,source});
        }
        if(pt)
        {
            device.resize_discard(pt, info.stream);
            checked(cudaMemcpyAsync(device.data(),values.data(),sizeof(Frozen)*pt,
                                    cudaMemcpyHostToDevice,info.stream));
            checked(cudaStreamSynchronize(info.stream));
        }
        ready = true;
    }

    void accept(const Positions& x)
    {
        std::map<Material,Stored> next;
        int kept = 0, moved = 0, sliding = 0;
        Float largest = 0., trialMax = 0., limit = 0., loss = 0., stored = 0.;
        Vector3 total = Vector3::Zero();
        for(const auto& t : working)
        {
            const Vector3 old = relative(previous,t.ids,t.beta);
            const Vector3 current = relative(x,t.ids,t.beta);
            Vector2 du = t.axes.transpose()*(current-old);
            Chart chart(x[t.ids[1]],x[t.ids[2]],x[t.ids[3]]);
            ensure(chart.length > 1.e-10 && chart.height > 1.e-10 && chart.n.allFinite(),
                   "Invalid final triangle");
            if(moving)
                du = chart.tangent_coords(current)-t.axes.transpose()*old;
            Vector2 y = du+t.frozen;
            Float r = y.norm();
            if(r > delta)
            {
                y *= delta/r;
                ++sliding;
            }
            Vector3 world = t.axes*y;
            if(moving) world = chart.rotate(y);
            const Vector3 force = -(t.limit/delta)*world;
            ensure(force.allFinite() && force.norm() <= t.limit*(1.+1.e-10), "Cone violation");
            kept += t.source == 1;
            moved += t.source == 2;
            largest = std::max(largest,y.norm());
            trialMax = std::max(trialMax,r);
            limit += t.limit;
            total += force;
            loss += t.limit*std::max(0.,r-delta);
            stored += .5*t.limit*y.squaredNorm()/delta;
            // The transition impulse still uses the step-start load. A
            // separated, reversed or degenerate point cannot be inherited.
            Float height = chart.n.dot(current)*t.side;
            if(height > 0. && height < reach[t.key.body] && chart.n.dot(t.n) > .95
               && chart.height > 1.e-7*chart.length && chart.length > 1.e-7*chart.height)
            {
                auto inserted = next.emplace(t.key,Stored{t.ids,chart.n,world,t.beta,t.side});
                ensure(inserted.second,"Duplicate anchor commit");
            }
            if(verbose)
                events << step << ',' << t.key.body-1 << ',' << local[t.key.point] << ','
                       << local[t.ids[1]] << ',' << local[t.ids[2]] << ',' << local[t.ids[3]] << ','
                       << t.beta[0] << ',' << t.beta[1] << ',' << t.side << ',' << t.source << ','
                       << t.limit << ',' << t.frozen[0] << ',' << t.frozen[1] << ',' << du[0] << ','
                       << du[1] << ',' << y[0] << ',' << y[1] << ',' << force.x() << ','
                       << force.y() << ',' << force.z() << '\n';
        }
        log << step << ',' << pt << ',' << ee << ',' << pe << ',' << pp << ',' << prepared << ','
            << working.size() << ',' << kept << ',' << moved << ',' << ambiguous << ',' << sliding
            << ',' << accepted.size()-kept-moved << ',' << next.size() << ',' << largest << ','
            << trialMax << ',' << limit << ',' << total.x() << ',' << total.y() << ',' << total.z()
            << ',' << loss << ',' << stored << '\n';
        accepted.swap(next);
        if(step == checkpoint && !restore) store_history();
    }
};

std::unique_ptr<Experiment> study_run;
}

bool active() { return bool(study_run); }
int epoch() { return study_run->step; }

void start_step(int step, cuda_tool::CBufferView<Vector3> previous,
                cuda_tool::CBufferView<Vector3> rest)
{
    static bool first = true;
    if(step == 1 || first)
    {
        first = false;
        study_run.reset();
        std::ifstream in("anchor.in");
        if(!in) return;
        study_run = std::make_unique<Experiment>();
        checked(cudaDeviceSynchronize());
        study_run->configure(in,download(rest.data(),rest.size()));
        if(study_run->restore) study_run->read_history();
    }
    if(!study_run) return;
    auto& s = *study_run;
    ensure(step == s.step+1 && step <= s.last, "Unexpected anchor step");
    s.step = step;
    s.ready = false;
    s.pt = s.ee = s.pe = s.pp = s.ambiguous = s.prepared = 0;
    s.working.clear();
    checked(cudaDeviceSynchronize());
    s.previous = download(previous.data(),previous.size());
    if(s.restore && step == s.checkpoint+1)
        for(const auto& [key, a] : s.accepted)
        {
            const Vector3 n = normal(s.previous, a.ids);
            ensure((n-a.n).norm() < 1.e-9 && n.dot(relative(s.previous,a.ids,a.lastBeta))*a.side > 0.,
                   "Saved chart does not match recovered geometry");
        }
}

void freeze(const IPCSimplexFrictionalContactLaggedLaunchInfo& info)
{
    if(study_run) study_run->prepare(info);
}

const Frozen* snapshot()
{
    if(!study_run) return nullptr;
    ensure(study_run->ready, "No snapshot for this friction epoch");
    return !study_run->watch && study_run->pt ? study_run->device.data() : nullptr;
}

void accept_step(int step, cuda_tool::CBufferView<Vector3> converged)
{
    if(!study_run) return;
    auto& s = *study_run;
    ensure(s.step == step, "Unexpected anchor commit");
    checked(cudaDeviceSynchronize());
    s.accept(download(converged.data(), converged.size()));
    if(step == s.last)
    {
        s.log.close();
        if(s.verbose) s.events.close();
        study_run.reset();
    }
}
}  // namespace uipc::backend::cuda::study

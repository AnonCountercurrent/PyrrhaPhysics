#include <pyrrha/refinement.h>
#include "surface_tree.h"

#include <algorithm>
#include <map>
#include <queue>
#include <set>

namespace pyrrha
{
namespace
{
using namespace geometry;
using Index=std::uint32_t;
using Corners=std::array<unsigned char,3>;
using Flags=std::vector<bool>;
using Local=std::array<V,6>;
constexpr Index none=std::numeric_limits<Index>::max();

void require(bool ok, const char* message)
{
    if(!ok) throw std::invalid_argument(message);
}

MeshEdge key(Index a, Index b)
{
    return {std::min(a,b),std::max(a,b)};
}

V midpoint(V a, V b)
{
    V p=.5*(a+b);
    // Match the float coordinates seen by the resolution check.
    for(auto& x:p) x=static_cast<float>(x);
    return p;
}

V areaVector(V a, V b, V c)
{
    return cross(b-a,c-a);
}

double altitude(V a, V b, V c)
{
    const double d=std::max({squared(b-a),squared(c-b),squared(a-c)});
    return d ? std::sqrt(squared(areaVector(a,b,c))/d) : 0.;
}

struct Pattern
{
    unsigned count=1;
    std::array<Corners,4> cells{{{0,1,2}}};
    double minimum(const Local& p) const
    {
        double result=std::numeric_limits<double>::infinity();
        for(unsigned i=0;i<count;++i)
        {
            const auto& t=cells[i];
            result=std::min(result,altitude(p[t[0]],p[t[1]],p[t[2]]));
        }
        return result;
    }
};

Pattern split(const std::array<bool,3>& mask, const Local& points)
{
    const auto n=std::count(mask.begin(),mask.end(),true);
    if(!n) return {};
    if(n==3) return {4,{{{0,3,5},{3,1,4},{5,4,2},{3,4,5}}}};
    unsigned char a=0;
    if(n==1) while(!mask[a]) ++a;
    else while(mask[(a+2)%3]) ++a;
    const unsigned char b=(a+1)%3, c=(a+2)%3, d=a+3, e=b+3;
    if(n==1) return {2,{{{a,d,c},{d,b,c}}}};
    Pattern first{3,{{{d,b,e},{a,d,e},{a,e,c}}}};
    Pattern second{3,{{{d,b,e},{a,d,c},{d,e,c}}}};
    return first.minimum(points)>=second.minimum(points) ? first : second;
}

struct Edge
{
    MeshEdge pair;
    Index first,second=none;
    bool eligible=true,locked=false;
};

struct Marked
{
    Flags faces, edges;
    std::size_t size=0;
    unsigned withdrawn=0;
    Marked(std::size_t n, std::size_t m) : faces(n), edges(m) {}
};

class Plan
{
    const RefinementMesh& m;
    const RefinementRequest& q;
    const Checkpoint& check;
    double limit;
    Index vertexCount, faceCount;
    std::vector<std::array<Index,3>> around;
    std::vector<Edge> edges;
    std::map<MeshEdge,Index> index;
    std::vector<Indices> links;
    Indices rim;
    Refinement base;

    void poll(std::size_t i=0) const { if(check && !(i%1024)) check(); }

    Index vertex(Index face, int i) const { return m.triangles[3ull*face+i]; }
    V pointAt(Index i) const { return point(m.positions,i); }

    Local local(Index face) const
    {
        Local p{};
        for(int i=0;i<3;++i) p[i]=pointAt(vertex(face,i));
        for(int i=0;i<3;++i) p[i+3]=midpoint(p[i],p[(i+1)%3]);
        return p;
    }

    Index find(MeshEdge edge) const
    {
        const auto it=index.find(key(edge[0],edge[1]));
        require(it!=index.end(),"Unknown original edge");
        return it->second;
    }

    void build()
    {
        around.resize(faceCount);
        links.resize(vertexCount);
        for(Index f=0;f<faceCount;++f)
        {
            poll(f);
            const auto p=local(f);
            const double h=altitude(p[0],p[1],p[2]);
            if(h<base.minimum) { base.minimum=h; base.worst=f; }
            if(h<limit) base.narrow.push_back(f);
            for(int i=0;i<3;++i)
            {
                const auto a=vertex(f,i), b=vertex(f,(i+1)%3);
                const auto pair=key(a,b);
                const auto id=static_cast<Index>(edges.size());
                auto entry=index.emplace(pair,id);
                const auto k=entry.first->second;
                if(entry.second)
                {
                    edges.push_back({pair,f});
                    links[a].push_back(b);
                    links[b].push_back(a);
                }
                else
                {
                    require(edges[k].second==none,"Non-manifold patch edge");
                    edges[k].second=f;
                }
                around[f][i]=k;
                if(h<2*limit) edges[k].eligible=false;
            }
        }
        for(const auto& face:around)
            if(edges[face[0]].second==none && edges[face[1]].second==none && edges[face[2]].second==none)
                ++base.uncovered;
        for(auto pair:q.locked) edges[find(pair)].locked=true;
        for(auto pair:q.boundary)
        {
            require(edges[find(pair)].second==none,"Select only free boundary edges");
            rim.insert(rim.end(),pair.begin(),pair.end());
        }
    }

    bool allowed(Index i) const { return edges[i].eligible && !edges[i].locked; }

    void mark(Marked& selected, Index face) const
    {
        require(face<faceCount,"Invalid original face");
        selected.faces[face]=true;
        for(auto i:around[face])
            if(allowed(i) && !selected.edges[i])
            {
                selected.edges[i]=true;
                ++selected.size;
            }
    }

    Pattern pattern(Index f, const Marked& a, const Local& p) const
    {
        const auto& e=around[f];
        return split({a.edges[e[0]],a.edges[e[1]],a.edges[e[2]]},p);
    }

    void stabilize(Marked& a) const
    {
        // Withdraw a failing transition simultaneously on both sides, then
        // inspect just the incident parents whose patterns may have changed.
        Indices pending(faceCount), remove;
        std::iota(pending.begin(),pending.end(),0);
        while(!pending.empty())
        {
            poll();
            for(std::size_t i=0;i<pending.size();++i)
            {
                poll(i);
                const auto f=pending[i];
                const auto& e=around[f];
                if(!a.edges[e[0]] && !a.edges[e[1]] && !a.edges[e[2]]) continue;
                auto p=local(f);
                if(pattern(f,a,p).minimum(p)<limit)
                    for(auto id:e) if(a.edges[id]) remove.push_back(id);
            }
            pending.clear();
            for(auto id:remove)
                if(a.edges[id])
                {
                    a.edges[id]=false;
                    --a.size;
                    ++a.withdrawn;
                    pending.push_back(edges[id].first);
                    if(edges[id].second!=none) pending.push_back(edges[id].second);
                }
            remove.clear();
        }
    }

    // Multi-source Dijkstra on material edges. Disconnected folds at the
    // same world position cannot absorb another island's budget.
    std::vector<double> distances(const Indices& sources, int rings) const
    {
        using Pair=std::pair<double,Index>;
        std::priority_queue<Pair,std::vector<Pair>,std::greater<Pair>> queue;
        std::vector<double> cost(vertexCount,std::numeric_limits<double>::infinity());
        for(auto v:sources)
        {
            require(v<vertexCount,"Invalid patch seed");
            if(cost[v]!=0) { queue.emplace(0.,v); cost[v]=0.; }
        }
        std::size_t count=0;
        while(!queue.empty())
        {
            poll(count++);
            const auto [d,v]=queue.top();
            queue.pop();
            if(d>cost[v] || (rings>=0 && d>=rings)) continue;
            for(auto w:links[v])
            {
                const auto distance=d+(rings>=0 ? 1. : std::sqrt(squared(pointAt(v)-pointAt(w))));
                if(distance<cost[w])
                {
                    cost[w]=distance;
                    queue.emplace(distance,w);
                }
            }
        }
        return cost;
    }

    Indices order(const Indices& sources, int rings=-1) const
    {
        using Pair=std::pair<double,Index>;
        const auto cost=distances(sources,rings);
        std::vector<Pair> candidates;
        for(Index f=0;f<faceCount;++f)
        {
            double d=std::numeric_limits<double>::infinity();
            for(int i=0;i<3;++i) d=std::min(d,cost[vertex(f,i)]);
            if(std::isfinite(d)) candidates.emplace_back(d,f);
        }
        std::sort(candidates.begin(),candidates.end());
        Indices result;
        for(const auto& pair:candidates) result.push_back(pair.second);
        return result;
    }

    Marked extend(const Marked& core, const Indices& order, Index budget) const
    {
        auto a=core;
        for(std::size_t j=0;j<order.size() && a.size<budget;++j)
        {
            poll(j);
            const auto f=order[j];
            if(a.faces[f]) continue;
            Index extra=0;
            for(auto i:around[f]) if(allowed(i) && !a.edges[i]) ++extra;
            if(extra && a.size+extra<=budget) mark(a,f);
        }
        stabilize(a);
        // Do not trade an original core edge for a different transition.
        for(std::size_t i=0;i<edges.size();++i)
            if(core.edges[i] && !a.edges[i]) return core;
        return a;
    }

    Refinement assemble(const char* method, const Marked& a, Index budget, const Marked& core) const
    {
        Refinement out;
        out.method=method;
        out.budget=budget;
        out.withdrawn=a.withdrawn;
        out.positions=m.positions;
        out.uvCount=m.uvCount;
        out.positions.reserve(m.positions.size()+3*a.size);
        out.triangles.reserve(m.triangles.size()+6*a.size);
        out.cells.reserve(faceCount+2*a.size);
        Indices midpointIds(edges.size(),none);
        std::map<std::array<Index,3>,Index> uv;
        for(Index i=0;i<edges.size();++i)
        {
            const auto& e=edges[i];
            if(core.edges[i] && !a.edges[i]) out.coreKept=false;
            if(!a.faces[e.first] && (e.second==none || !a.faces[e.second])) continue;
            if(e.locked) ++out.locked;
            else if(!e.eligible) ++out.excluded;
        }
        for(Index f=0;f<faceCount;++f)
        {
            poll(f);
            const auto& e=around[f];
            const auto points=local(f);
            const auto cells=pattern(f,a,points);
            if(a.faces[f]) out.selected.push_back(f);
            if(cells.count>1) out.changed.push_back(f);
            if(cells.count==2 || cells.count==3) ++out.transitions;
            ++out.counts[cells.count-1];
            if(cells.count==1 && edges[e[0]].second==none && edges[e[1]].second==none &&
               edges[e[2]].second==none) ++out.uncovered;
            std::array<Index,6> v{}, u{};
            for(int i=0;i<3;++i)
            {
                v[i]=vertex(f,i);
                if(m.uvCount) u[i]=m.uvCorners[3ull*f+i];
            }
            for(int i=0;i<3;++i)
            {
                if(!a.edges[e[i]]) continue;
                auto& id=midpointIds[e[i]];
                if(id==none)
                {
                    id=vertexCount+static_cast<Index>(out.midpoints.size());
                    out.midpoints.push_back(edges[e[i]].pair);
                    for(auto x:points[i+3]) out.positions.push_back(static_cast<float>(x));
                }
                v[i+3]=id;
                if(m.uvCount)
                {
                    // Match UV endpoints in geometric order. Coincident UVs
                    // on opposite sides of a seam still have separate IDs.
                    const auto j=(i+1)%3;
                    std::array<Index,3> pair{e[i],u[i],u[j]};
                    if(v[i]>v[j]) std::swap(pair[1],pair[2]);
                    auto item=uv.emplace(pair,out.uvCount);
                    if(item.second) ++out.uvCount;
                    u[i+3]=item.first->second;
                }
            }
            const auto normal=areaVector(points[0],points[1],points[2]);
            for(unsigned k=0;k<cells.count;++k)
            {
                const auto& t=cells.cells[k];
                const auto x=points[t[0]], y=points[t[1]], z=points[t[2]];
                const auto n=areaVector(x,y,z);
                require(dot(n,normal)>0,"Midpoint precision reversed a child face");
                RefinedCell cell{f,t,{},.5*std::sqrt(squared(n))};
                for(auto j:t)
                {
                    out.triangles.push_back(v[j]);
                    if(m.uvCount) out.uvCorners.push_back(u[j]);
                    if(j<3) cell.centroid[j]+=1./3;
                    else
                    {
                        cell.centroid[j-3]+=1./6;
                        cell.centroid[(j-2)%3]+=1./6;
                    }
                }
                out.cells.push_back(cell);
                const auto h=altitude(x,y,z);
                if(h<out.minimum) { out.minimum=h; out.worst=f; }
            }
        }
        require(out.midpoints.size()==a.size && out.minimum>=limit,"Inconsistent patch refinement");
        poll();
        // Preserve the original adjacency test separately from the artist's
        // margin. It also validates manifold fans, winding and duplicates.
        out.resolution=inspectResolution(out.positions,out.triangles,m.thickness);
        poll();
        return out;
    }

    // Assign each eligible edge to its nearest chain along material edges,
    // independently of how two panels happen to overlap in world space.
    void allocations(const OnRefinement& accept) const
    {
        require(q.budget>0 && q.budget<=1000000 && q.faces.empty() && q.core.empty() &&
                q.seeds.empty() && !q.all,"Invalid locked seam budget or selection");
        const auto x=distances(q.seamA,-1), y=distances(q.seamB,-1);
        std::array<Indices,2> side;
        std::vector<double> cost(edges.size());
        for(Index i=0;i<edges.size();++i)
        {
            if(!allowed(i)) continue;
            const auto [u,v]=edges[i].pair;
            const auto a=x[u]+x[v], b=y[u]+y[v];
            cost[i]=std::min(a,b);
            if(std::isfinite(cost[i])) side[b<a].push_back(i);
        }
        auto key=[&](Index i) {
            const auto& e=edges[i].pair;
            return std::make_tuple(cost[i],(e[0]+e[1])*2654435761u,e);
        };
        for(auto& table:side)
            std::sort(table.begin(),table.end(),[&](Index a,Index b){return key(a)<key(b);});
        Marked core(faceCount,edges.size());
        for(std::string name:{"long","short","split","scatter"})
        {
            Marked choice=core;
            Index left=(q.budget+1)/2;
            if(name=="long") left=q.longerB ? 0 : q.budget;
            if(name=="short") left=q.longerB ? q.budget : 0;
            for(int i=0;i<2;++i)
            {
                const auto& table=side[i];
                const auto count=std::min<std::size_t>(table.size(),i ? q.budget-left : left);
                for(std::size_t k=0;k<count;++k)
                {
                    poll(k);
                    // Stratified coverage across the full material-distance
                    // ranking, including far regions. No world-space jumps.
                    const auto pos=name=="scatter" ? ((2*k+1)*table.size())/(2*count) : k;
                    const auto id=table[pos];
                    choice.edges[id]=true;
                    ++choice.size;
                }
            }
            stabilize(choice);
            unsigned addedA=0;
            for(auto id:side[0]) if(choice.edges[id]) ++addedA;
            for(Index i=0;i<edges.size();++i) if(choice.edges[i])
            {
                choice.faces[edges[i].first]=true;
                if(edges[i].second!=none) choice.faces[edges[i].second]=true;
            }
            auto result=assemble(name.c_str(),choice,q.budget,core);
            result.addedA=addedA;
            result.addedB=static_cast<unsigned>(choice.size)-addedA;
            accept(result);
        }
    }

public:
    Plan(const RefinementMesh& mesh, const RefinementRequest& request, const Checkpoint& cancel)
        : m(mesh),q(request),check(cancel),limit(mesh.thickness+request.margin),
          vertexCount(static_cast<Index>(mesh.positions.size()/3)),
          faceCount(static_cast<Index>(mesh.triangles.size()/3))
    {
        poll();
        require(std::isfinite(limit) && limit>0 && q.margin>=0 && m.thickness>0,
                "Invalid patch thickness or margin");
        require((!m.uvCount && m.uvCorners.empty()) ||
                (m.uvCount && m.uvCorners.size()==m.triangles.size() &&
                 std::all_of(m.uvCorners.begin(),m.uvCorners.end(),[&](auto i){return i<m.uvCount;})),
                "Invalid patch UV corners");
        require(q.all || !q.seamA.empty() || !q.seamB.empty() || !q.faces.empty() || !q.seeds.empty() || !q.core.empty(),"Choose faces or vertices");
        for(auto i:q.faces) require(i<faceCount,"Invalid original face");
        for(auto i:q.core) require(i<faceCount,"Invalid core face");
        for(auto i:q.seeds) require(i<vertexCount,"Invalid patch seed");
        base.method="original";
        base.resolution=inspectResolution(m.positions,m.triangles,m.thickness);
        build();
    }

    void run(const OnRefinement& accept) const
    {
        if(!base.narrow.empty()) { accept(base); return; }
        if(!q.seamA.empty() || !q.seamB.empty()) { allocations(accept); return; }
        Marked core(faceCount,edges.size());
        for(auto i:q.core)
        {
            for(auto id:around[i]) require(!edges[id].locked,"A common-core face includes a locked edge");
            mark(core,i);
        }
        if(q.core.empty() && !q.seeds.empty())
        {
            Flags seeds(vertexCount);
            for(auto v:q.seeds) seeds[v]=true;
            for(Index f=0;f<faceCount;++f)
                if(seeds[vertex(f,0)] || seeds[vertex(f,1)] || seeds[vertex(f,2)]) mark(core,f);
        }
        stabilize(core);
        require(!q.budget || core.size<=q.budget,"The common patch exceeds the point budget");

        Index budget=q.budget;
        const bool manual=q.all || !q.faces.empty();
        if(manual)
        {
            Marked selected=core;
            if(q.all) for(Index f=0;f<faceCount;++f) mark(selected,f);
            else for(auto f:q.faces) mark(selected,f);
            stabilize(selected);
            if(!budget) budget=static_cast<Index>(selected.size);
            require(selected.size<=budget,"The selected faces exceed the point budget");
            if(selected.size<core.size) throw std::invalid_argument("Selection removes core edges");
            auto result=assemble("manual",selected,budget,core);
            require(result.coreKept,"Selection removes core edges");
            accept(result);
        }
        if(manual && q.seeds.empty() && q.core.empty() && rim.empty()) return;
        if(!manual && !budget) budget=static_cast<Index>(core.size);
        Indices sources=q.seeds;
        if(sources.empty())
            for(auto f:q.core.empty() ? q.faces : q.core)
                for(int i=0;i<3;++i) sources.push_back(vertex(f,i));
        if(sources.empty()) sources=rim;
        auto candidates=order(sources);
        accept(assemble("near",extend(core,candidates,budget),budget,core));
        if(rim.empty()) return;
        for(int rings:{0,2})
        {
            // The boundary defines eligibility. Use the same material
            // distance ranking around the seed within either allowed band.
            Flags eligible(faceCount);
            for(auto f:order(rim,rings)) eligible[f]=true;
            Indices filtered;
            for(auto f:candidates) if(eligible[f]) filtered.push_back(f);
            accept(assemble(rings ? "band" : "boundary",extend(core,filtered,budget),budget,core));
        }
    }
};
}

void previewRefinement(const RefinementMesh& mesh, const RefinementRequest& request,
                       const OnRefinement& accept, const Checkpoint& check)
{
    Plan(mesh,request,check).run(accept);
}
}

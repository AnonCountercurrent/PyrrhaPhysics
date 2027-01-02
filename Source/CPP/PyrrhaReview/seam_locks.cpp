#include "seam.h"
#include "read_guard.h"

#include <algorithm>
#include <cmath>
#include <set>

namespace pyrrha::review
{
namespace
{
MeshEdge ordered(unsigned x, unsigned y) { return {std::min(x,y),std::max(x,y)}; }

// Test the produced mesh, not just the list of requested exclusions. A
// preserved local number must still be the identical material point and
// the unbroken edge must still exist on the same side.
bool unchanged(const RefinementRequest& q, const Refinement& item, const Pairing& p,
               const RefinementMesh& a, const RefinementMesh& b, const Checkpoint& check)
{
    std::set<MeshEdge> missing(q.locked.begin(),q.locked.end());
    for(std::size_t i=0;i<item.triangles.size() && !missing.empty();i+=3)
    {
        if(i%12288==0) check();
        for(int j=0;j<3;++j)
            missing.erase(ordered(item.triangles[i+j],item.triangles[i+(j+1)%3]));
    }
    if(!missing.empty()) return false;
    const auto& left=q.seamA.empty() ? a.positions : item.positions;
    const auto& right=q.seamB.empty() ? b.positions : item.positions;
    auto preserved=[](const Positions& before,const Positions& after,const Indices& side) {
        for(auto v:side)
            for(int j=0;j<3;++j)
                if(before.at(3ull*v+j)!=after.at(3ull*v+j)) return false;
        return true;
    };
    if(!preserved(a.positions,left,q.seamA) || !preserved(b.positions,right,q.seamB)) return false;
    // No resampling or parameter changes in this operation. Re-expand the
    // retained binding and verify its endpoints and physical start lengths.
    const auto& s=p.stitch;
    auto links=s.links();
    if(links.size()!=p.links.size()) return false;
    const auto slack=std::max(s.gap,a.selfContact && b.selfContact ? .5*(a.thickness+b.thickness) : 0.);
    if(slack!=p.slack) return false;
    for(std::size_t i=0;i<links.size();++i)
    {
        if(i%4096==0) check();
        const auto& x=links[i];
        const auto& y=p.links[i];
        if(x.point!=y.point || x.edge0!=y.edge0 || x.edge1!=y.edge1 || x.fromB!=y.fromB ||
           x.mix!=y.mix || x.start!=y.start || threadLength(x,left,right)!=p.initial[i]) return false;
    }
    return true;
}
}

Json lockedChoices(const Json& options, const Pairing& p, const RefinementMesh& a,
                   const RefinementMesh& b, const Checkpoint& check)
{
    auto length=[](const Positions& xyz,const Indices& ids) {
        double sum=0;
        for(std::size_t i=1;i<ids.size();++i)
        {
            auto v=3*ids[i], w=3*ids[i-1];
            sum+=std::hypot(double(xyz[v])-xyz[w],double(xyz[v+1])-xyz[w+1],double(xyz[v+2])-xyz[w+2]);
        }
        return sum;
    };
    const auto& s=p.stitch;
    const auto budget=index(options.at("budget")), axis=index(options.at("axis"));
    const double margin=number(options.at("marginMm"))*.001;
    const bool audit=options.value("audit",false);
    require(axis<=3 && (!audit || (a.triangles.size()<=60000 && b.triangles.size()<=60000)),
            "Invalid seam projection");
    auto rows=Json::array();
    for(const auto* method:{"long","short","split","scatter"})
        rows.push_back({{"method",method},{"same",true},{"addedA",0},{"addedB",0},{"budget",budget}});
    auto preview=[&](const RefinementMesh& mesh,bool hasA,bool hasB) {
        RefinementRequest q;
        q.budget=budget;
        q.margin=margin;
        q.longerB=length(b.positions,s.b)>length(a.positions,s.a);
        if(hasA) q.seamA=s.a;
        if(hasB) q.seamB=s.b;
        for(auto ids:{&q.seamA,&q.seamB})
            for(std::size_t i=1;i<ids->size();++i) q.locked.push_back(ordered((*ids)[i-1],(*ids)[i]));
        std::size_t cursor=0;
        previewRefinement(mesh,q,[&](const Refinement& item) {
            require(item.narrow.empty(),"Start faces below the thickness and margin. Inspect the original faces.");
            auto& row=rows.at(cursor++);
            require(row.at("method")==item.method,"Inconsistent seam distribution");
            row["same"]=row.at("same").get<bool>() && unchanged(q,item,p,a,b,check);
            if(hasA) row["addedA"]=item.addedA;
            if(hasB) row["addedB"]=item.addedB;
            auto result=meshCandidate(mesh,q,item,axis,true,audit,check);
            result["locked"]=q.locked.size();
            row[hasA ? "a" : "b"]=std::move(result);
        },check);
        require(cursor==rows.size(),"Incomplete seam comparison");
    };
    preview(a,true,s.peer.empty());
    if(!s.peer.empty()) preview(b,false,true);
    return rows;
}
}

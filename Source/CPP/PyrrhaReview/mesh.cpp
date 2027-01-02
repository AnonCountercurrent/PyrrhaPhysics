#include "preview.h"
#include "read_guard.h"
#include "surface_tree.h"

#include <set>

namespace pyrrha::review
{
namespace
{
using namespace geometry;
using Index=std::uint32_t;

std::vector<MeshEdge> pairs(const Json& values)
{
    require(values.is_array(),"Expected edge pairs");
    std::vector<MeshEdge> result;
    for(const auto& e:values)
    {
        require(e.is_array() && e.size()==2,"Expected one pair of endpoints per edge");
        result.push_back({index(e[0]),index(e[1])});
    }
    return result;
}

Json distance(double value)
{
    return std::isfinite(value) ? Json(1000*value) : Json(nullptr);
}

// Fixed-size, indexed wire image. Each original edge is either whole or
// represented by its two child edges. Clip before stepping, even when a
// small patch is viewed on a very large garment.
struct View
{
    static constexpr int width=1440, height=768;
    int u=0,v=1;
    double scale=1, x=0, y=0;
    std::string pixels=std::string(width*height,'0');

    View(const RefinementMesh& m, const Indices& selected, int axis, bool fit)
    {
        const auto p=point(m.positions,0);
        V lo=p,hi=p;
        bool empty=true;
        auto include=[&](Index i){
            auto q=point(m.positions,i);
            if(empty) { lo=hi=q; empty=false; }
            for(int j=0;j<3;++j) { lo[j]=std::min(lo[j],q[j]); hi[j]=std::max(hi[j],q[j]); }
        };
        if(fit && !selected.empty())
            for(auto f:selected) for(int j=0;j<3;++j) include(m.triangles[3ull*f+j]);
        else for(Index i=0;i<m.positions.size()/3;++i) include(i);
        auto size=hi-lo;
        if(!axis) axis=1+static_cast<int>(std::min_element(size.begin(),size.end())-size.begin());
        u=axis==1 ? 1 : 0;
        v=axis==3 ? 1 : 2;
        x=(lo[u]+hi[u])*.5;
        y=(lo[v]+hi[v])*.5;
        scale=.91*std::min(width/std::max(size[u],1.e-10),height/std::max(size[v],1.e-10));
    }

    void line(V a,V b,char shade)
    {
        const double ax=width*.5+scale*(a[u]-x), ay=height*.5-scale*(a[v]-y);
        const double dx=scale*(b[u]-a[u]), dy=scale*(a[v]-b[v]);
        double low=0,high=1;
        auto clip=[&](double origin,double step,double size){
            if(!step) return origin>=0 && origin<size;
            double p=-origin/step, q=(size-origin)/step;
            low=std::max(low,std::min(p,q));
            high=std::min(high,std::max(p,q));
            return low<=high;
        };
        if(!clip(ax,dx,width) || !clip(ay,dy,height)) return;
        const double span=(high-low)*std::max(std::abs(dx),std::abs(dy));
        const auto steps=std::clamp(static_cast<int>(std::ceil(std::min<double>(width,span))),1,width);
        for(int i=0;i<=steps;++i)
        {
            const auto t=low+(high-low)*i/steps;
            const double px=ax+t*dx, py=ay+t*dy;
            if(!(px>=0 && px<width && py>=0 && py<height)) continue;
            const auto pos=static_cast<int>(py)*width+static_cast<int>(px);
            pixels[pos]=std::max(pixels[pos],shade);
        }
    }

    Json report() const
    {
        return {{"axes",std::string{ "XYZ"[u], "XYZ"[v] }},{"width",width},{"height",height},
                {"image",pixels},{"mmPerPixel",1000/scale}};
    }
};

Json drawing(const RefinementMesh& m, const RefinementRequest& q, const Refinement& a,
             int axis, bool fit, const Checkpoint& check)
{
    const bool original=!a.narrow.empty();
    const auto& faces=original ? m.triangles : a.triangles;
    const auto& xyz=original ? m.positions : a.positions;
    View view(m,original ? a.narrow : a.changed,axis,fit);
    std::vector<char> colors(m.triangles.size()/3,'1');
    for(auto f:a.selected) colors[f]='2';
    if(!original)
    {
        std::size_t pos=0;
        while(pos<a.cells.size())
        {
            auto parent=a.cells[pos].parent;
            auto end=pos+1;
            while(end<a.cells.size() && a.cells[end].parent==parent) ++end;
            const auto count=end-pos;
            if(count>1) colors[parent]=count==4 ? '3' : '4';
            pos=end;
        }
        if(m.selfContact)
            for(auto i:a.resolution.conflicts) colors[a.cells.at(i).parent]='6';
    }
    for(auto f:a.narrow) colors[f]='6';
    for(std::size_t i=0;i<faces.size();i+=3)
    {
        if(!(i%6144)) check();
        const auto f=original ? i/3 : a.cells[i/3].parent;
        for(int j=0;j<3;++j)
            view.line(point(xyz,faces[i+j]),point(xyz,faces[i+(j+1)%3]),colors[f]);
    }
    for(auto edge:q.locked) view.line(point(xyz,edge[0]),point(xyz,edge[1]),'5');
    return view.report();
}

Json summary(const RefinementMesh& m, const Refinement& a)
{
    const auto& r=a.resolution;
    const bool original=!a.narrow.empty();
    std::set<Index> conflicts;
    if(m.selfContact)
        for(auto i:r.conflicts) conflicts.insert(original ? i : a.cells.at(i).parent);
    return {{"method",a.method},{"budget",a.budget},{"added",a.midpoints.size()},
        {"vertices",m.positions.size()/3+a.midpoints.size()},
        {"triangles",original ? m.triangles.size()/3 : a.triangles.size()/3},
        {"excluded",a.excluded},{"withdrawn",a.withdrawn},{"locked",a.locked},{"counts",a.counts},
        {"transitions",a.transitions},{"coreKept",a.coreKept},{"selected",a.selected},
        {"changed",a.changed},{"narrow",a.narrow},{"minimumMm",distance(a.minimum)},{"worst",a.worst},
        {"uvCount",original ? m.uvCount : a.uvCount},
        {"uncovered",a.uncovered},{"conflicts",conflicts},{"adjacentMm",distance(r.minimum)},
        {"conflictCount",m.selfContact ? r.conflicts.size() : 0},
        {"borderline",m.selfContact ? r.borderline : 0}};
}
}

Json meshCandidate(const RefinementMesh& m, const RefinementRequest& q, const Refinement& a,
                   int axis, bool fit, bool audit, const Checkpoint& check)
{
    auto item=summary(m,a);
    if(audit)
    {
        item["midpoints"]=a.midpoints;
        item["indices"]=a.triangles;
        item["uvCorners"]=a.uvCorners;
    }
    else item["view"]=drawing(m,q,a,axis,fit,check);
    return item;
}

Json previewMesh(const Json& doc, const Checkpoint& check)
{
    const auto& data=doc.at("mesh");
    const auto& options=doc.at("options");
    auto m=meshInput(data);
    RefinementRequest q;
    q.faces=indices(options.at("faces"));
    q.core=indices(options.at("core"));
    q.seeds=indices(options.at("seeds"));
    q.locked=pairs(options.at("locked"));
    q.boundary=pairs(options.at("boundary"));
    q.all=options.at("all").get<bool>();
    q.budget=index(options.at("budget"));
    q.margin=number(options.at("marginMm"))*.001;
    const auto axis=index(options.at("axis"));
    const auto fit=options.at("fit").get<bool>();
    const auto audit=options.value("audit",false);
    require(axis<=3 && (!audit || m.triangles.size()<=60000),"Invalid preview scope");
    auto rows=Json::array();
    previewRefinement(m,q,[&](const Refinement& a) {
        rows.push_back(meshCandidate(m,q,a,axis,fit,audit,check));
    },check);
    return {{"phase","complete"},{"schemaVersion",1},{"stamp",data.at("stamp")},
            {"vertices",m.positions.size()/3},{"triangles",m.triangles.size()/3},
            {"uvCount",m.uvCount},{"selfContact",m.selfContact},{"thicknessMm",1000*m.thickness},
            {"candidates",std::move(rows)}};
}
}

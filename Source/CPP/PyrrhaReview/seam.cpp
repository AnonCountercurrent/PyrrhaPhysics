#include "seam.h"
#include "read_guard.h"
#include <pyrrha/stitch_preview.h>

#include <algorithm>
#include <cmath>
#include <map>
#include <set>

namespace pyrrha::review
{
double threadLength(const StitchLink& x, const Positions& a, const Positions& b)
{
    const auto& point=x.fromB ? b : a;
    const auto& edge=x.fromB ? a : b;
    double d2=0;
    for(int k=0;k<3;++k)
    {
        const double e=(1-x.mix)*edge.at(3ull*x.edge0+k)+x.mix*edge.at(3ull*x.edge1+k);
        const double d=point.at(3ull*x.point+k)-e;
        d2+=d*d;
    }
    return std::sqrt(d2);
}

namespace
{
int integer(const Json& x)
{
    require(x.is_number_integer() && x>=INT_MIN && x<=INT_MAX,"Invalid stitch setting");
    return x.get<int>();
}

using Key=std::array<unsigned,2>;

Key edge(unsigned u, unsigned v) { return {std::min(u,v),std::max(u,v)}; }

Indices knots(const Json& values)
{
    require(values.is_array() && values.size()<=250000,"Invalid stitch arc");
    Indices result;
    for(const auto& x:values)
    {
        require(x.is_number_integer() && x>=0 && x<=Stitch::arcScale,"Invalid stitch knot");
        result.push_back(x.get<unsigned>());
    }
    return result;
}

struct Chain
{
    std::vector<double> measured, rest, material;
    Indices originalArc;
    std::map<unsigned,std::size_t> rank;
    std::string problem;

    Chain(const Json& side, const RefinementMesh& mesh, const Indices& ids, const Indices& arc,
          bool saved, bool reverse, char label, const Checkpoint& check)
    {
        originalArc=arc;
        const auto count=static_cast<unsigned>(mesh.positions.size()/3);
        require(count && mesh.positions.size()%3==0 && !mesh.triangles.empty() && mesh.triangles.size()%3==0 &&
                side.at("topology")==topologyHash(count,mesh.triangles) && mesh.thickness>0,
                "Different start topology or thickness");
        const auto& d=side.at("distanceMm");
        require(d.is_array() && d.size()==ids.size() && number(d.at(0))==0,"Invalid current chain");
        const double total=number(d.back());
        std::set<Key> missing;
        auto issue=[&](const char* reason, unsigned v) {
            if(problem.empty()) problem=std::string("Side ")+label+" "+reason+" "+std::to_string(v);
        };
        for(std::size_t i=0;i<ids.size();++i)
        {
            auto v=ids[i];
            require(v<count,"Invalid stitch endpoint");
            rank.emplace(v,i);
            auto x=reverse ? total-number(d.at(ids.size()-1-i)) : number(d.at(i));
            require(x>=0 && (!i || x>=measured.back()),"Invalid measured chain");
            measured.push_back(x);
            material.push_back(saved && !arc.empty() ? double(arc[i]) : x);
            if(!i) { rest.push_back(0); continue; }
            if(material[i]<=material[i-1]) issue("zero segment ending at",v);
            auto prev=ids[i-1];
            missing.insert(edge(prev,v));
            const auto& r=mesh.positions;
            double len=std::hypot(double(r[3*v])-r[3*prev],double(r[3*v+1])-r[3*prev+1],
                                  double(r[3*v+2])-r[3*prev+2]);
            if(!(len>0)) issue("collapsed start edge ending at",v);
            rest.push_back(rest.back()+1000*len);
        }
        for(std::size_t i=0;i<mesh.triangles.size() && !missing.empty();i+=3)
        {
            if(i%12288==0) check();
            for(int j=0;j<3;++j) missing.erase(edge(mesh.triangles[i+j],mesh.triangles[i+(j+1)%3]));
        }
        if(!missing.empty()) issue("missing chain edge at",missing.begin()->front());
    }

    // The graph uses physical lengths at start. An arc binding also
    // retains the original coordinate, even if trial knots replace it.
    double ratio(const StitchLink& link, bool onEdge, bool useArc=false) const
    {
        auto at=[&](unsigned vertex) {
            const auto i=rank.at(vertex);
            if(useArc && !originalArc.empty())
                return static_cast<double>(originalArc[i])/Stitch::arcScale;
            return rest.back()>0 ? rest[i]/rest.back() : 0.;
        };
        if(!onEdge) return at(link.point);
        return (1-link.mix)*at(link.edge0)+link.mix*at(link.edge1);
    }

    double span(unsigned a, unsigned b) const { return measured[rank.at(b)]-measured[rank.at(a)]; }
};

Stitch binding(const Json& item, bool reverse, const std::string& peer)
{
    const auto& a=item.at("a");
    const auto& b=item.at("b");
    Stitch s;
    s.id=item.at("id").get<std::string>();
    s.peer=peer;
    s.a=indices(a.at("ids"));
    s.b=indices(b.at("ids"));
    s.arcA=knots(a.at("arc"));
    s.arcB=knots(b.at("arc"));
    s.stiffness=number(item.at("stiffness"));
    s.gap=number(item.at("gap"));
    s.delayFrames=integer(item.at("delay"));
    s.closeFrames=integer(item.at("close"));
    s.zipFrames=integer(item.at("zip"));
    s.holdFrames=integer(item.at("hold"));
    if(reverse) seam::reverseSecond(s);
    s.validate(10000000);
    return s;
}

Json lines(Pairing& p, const Chain& a, const Chain& b,
           const RefinementMesh& x, const RefinementMesh& y, const Checkpoint& check)
{
    const auto& s=p.stitch;
    p.links=s.links(&p.progress);
    require(p.links.size()<=250000,"Too many stitch pairs");
    Json rows=Json::array();
    for(std::size_t i=0;i<p.links.size();++i)
    {
        if(i%4096==0) check();
        const auto& t=p.links[i];
        const double initial=threadLength(t,x.positions,y.positions);
        p.initial.push_back(initial);
        // Same strict start boundary and inclusive release as Thread::freeLength.
        // A zero-duration stitch first reaches its target on its first active step.
        const double start=t.start*p.substeps;
        const int first=1+static_cast<int>(std::floor(start));
        const int tight=std::max(first,static_cast<int>(std::ceil(start+s.closeFrames*p.substeps)));
        const double u=a.ratio(t,t.fromB), v=b.ratio(t,!t.fromB);
        // Compact rows keep long chains within the pipe budget.
        rows.push_back(Json::array({i,t.point,t.edge0,t.edge1,t.mix,t.fromB,p.progress[i],1000*initial,
                                    t.start,first,tight,u,v,a.ratio(t,t.fromB,true),b.ratio(t,!t.fromB,true)}));
    }
    return rows;
}
}

Json previewStitch(const fs::path& file, const Json& q, const Checkpoint& check)
{
    const auto& item=q.at("binding");
    const auto& data=q.at("mesh");
    const auto& options=q.at("options");
    const auto& other=q.contains("other") ? q.at("other") : data;
    auto x=meshInput(data);
    RefinementMesh second;
    if(q.contains("other")) second=meshInput(other);
    const auto& y=q.contains("other") ? second : x;
    Pairing p;
    p.clothA=item.at("a").at("clothId").get<std::string>();
    p.clothB=item.at("b").at("clothId").get<std::string>();
    const bool cross=p.clothA!=p.clothB;
    require(!p.clothA.empty() && !p.clothB.empty() && cross==q.contains("other"),"Wrong number of garments");
    p.start=integer(q.at("start"));
    p.substeps=index(item.at("substeps"));
    require(p.substeps>0 && p.substeps<=128,"Invalid substep count");
    const bool saved=item.at("saved").get<bool>();
    p.enabled=item.at("enabled").get<bool>();
    const bool flip=options.at("flip").get<bool>();
    const bool reverse=flip!=item.at("reverse").get<bool>();
    auto& s=p.stitch;
    s=binding(item,reverse,cross ? p.clothB : "");
    require(!flip || s.b.size()>1,"Single tack has no direction");
    p.slack=std::max(s.gap,x.selfContact && y.selfContact ? .5*(x.thickness+y.thickness) : 0.);
    const Chain a(item.at("a"),x,s.a,s.arcA,saved,false,'A',check);
    const Chain b(item.at("b"),y,s.b,s.arcB,saved,reverse,'B',check);
    const auto issue=a.problem.empty() ? b.problem : a.problem;
    const auto& selected=options.at("marks");
    require(selected.is_array() && selected.size()<=250000,"Invalid mark count");
    seam::Marks marks;
    for(const auto& pair:selected)
    {
        require(pair.is_array() && pair.size()==2,"Expected paired landmarks");
        marks.push_back({index(pair.at(0)),index(pair.at(1))});
    }
    p.trial=flip || !marks.empty();
    Json segments=Json::array();
    if(!marks.empty())
    {
        if(!issue.empty()) throw std::invalid_argument(issue);
        auto mapped=seam::tryMarks(s,a.material,b.material,marks);
        for(const auto& span:mapped.intervals)
            segments.push_back({{"from",span.begin},{"to",span.end},{"first",span.first},{"last",span.last},
                {"aMm",a.span(span.begin[0],span.end[0])},{"bMm",b.span(span.begin[1],span.end[1])}});
        s=std::move(mapped.temporary);
    }
    else if(s.a.size()>1)
        segments.push_back({{"from",{s.a.front(),s.b.front()}},{"to",{s.a.back(),s.b.back()}},
                            {"first",0},{"last",Stitch::arcScale},
                            {"aMm",a.measured.back()},{"bMm",b.measured.back()}});
    const double forward=number(item.at("forwardMm2")), backward=number(item.at("reverseMm2"));
    Json result={{"phase","complete"},{"schemaVersion",1},{"stampA",data.at("stamp")},
        {"stampB",other.at("stamp")},{"id",s.id},{"enabled",p.enabled},{"saved",saved},
        {"reverse",reverse},{"ambiguous",s.a.size()>1 && forward==backward},{"trial",p.trial},
        {"segments",std::move(segments)},{"arcA",s.arcA},{"arcB",s.arcB},
        {"lengthA",a.rest.back()},{"lengthB",b.rest.back()},{"slackMm",p.slack*1000},
        {"lastStep",s.release()*static_cast<int>(p.substeps)},{"chainIssue",issue},
        {"needsContact",cross && (!x.selfContact || !y.selfContact)}};
    result["lines"]=lines(p,a,b,x,y,check);
    if(q.contains("version"))
    {
        require(saved && file!="-","Select a saved and mounted stitch");
        result["gaps"]=gaps(file,q.at("version"),p,x,y,check);
    }
    else require(file=="-","Use an anonymous preview");
    if(options.contains("locked"))
    {
        if(!issue.empty()) throw std::invalid_argument(issue);
        require(s.a.size()>1 && !p.trial,"Lock an original chain");
        result["choices"]=lockedChoices(options.at("locked"),p,x,y,check);
    }
    return result;
}
}

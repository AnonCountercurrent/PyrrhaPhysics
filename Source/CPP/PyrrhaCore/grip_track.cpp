#include <pyrrha/grip_track.h>
#include "surface_tree.h"

namespace pyrrha
{
namespace
{
using namespace geometry;
using Ids = std::array<std::uint32_t, 3>;
using Basis = std::array<V, 3>;

V unit(V a) { return (1. / std::sqrt(squared(a))) * a; }
V local(const Basis& b, V a) { return {dot(b[0],a),dot(b[1],a),dot(b[2],a)}; }
V sample(const Triangle& p, V w) { return w[0]*p[0] + w[1]*p[1] + w[2]*p[2]; }

Triangle triangle(const Positions& p, Ids ids)
{
    return {point(p,ids[0]),point(p,ids[1]),point(p,ids[2])};
}

Ids indices(const Indices& faces, std::size_t id)
{
    return {faces.at(3*id),faces.at(3*id+1),faces.at(3*id+2)};
}

int common(Ids a, Ids b)
{
    int n=0;
    for(auto v:a) if(std::find(b.begin(),b.end(),v)!=b.end()) ++n;
    return n;
}

bool opposite(Ids a, Ids b)
{
    for(int i=0;i<3;++i)
        for(int j=0;j<3;++j)
            if(a[i]==b[(j+1)%3] && a[(i+1)%3]==b[j]) return true;
    return false;
}

bool thin(V u, V v, double n2)
{
    const double scale=std::max(squared(u),squared(v));
    return n2 <= 1.e-20*scale*scale;
}

bool basis(const Triangle& p, Basis& b)
{
    const auto u=p[1]-p[0], v=p[2]-p[0], n=cross(u,v);
    if(thin(u,v,squared(n))) return false;
    b[0]=unit(u);
    b[2]=unit(n);
    b[1]=cross(b[2],b[0]);
    return true;
}

struct Hit
{
    std::size_t face{};
    V w{}, x{}, n{};
    double d2=std::numeric_limits<double>::infinity();
    bool valid=false, ambiguous=false;
};

Hit project(const Face& f, std::size_t id, V v)
{
    Hit hit;
    hit.face=id;
    hit.x=f.closestPoint(v);
    hit.d2=squared(hit.x-v);
    hit.n=unit(f.normal);
    hit.valid=true;
    const auto u=f.p[1]-f.p[0], e=f.p[2]-f.p[0], a=hit.x-f.p[0];
    hit.w[1]=dot(cross(a,e),f.normal)/f.norm2;
    hit.w[2]=dot(cross(u,a),f.normal)/f.norm2;
    hit.w[0]=1-hit.w[1]-hit.w[2];
    return hit;
}

Hit onEdges(const Triangle& p, std::size_t id, V v)
{
    Hit hit;
    hit.face=id;
    for(int i=0;i<3;++i)
    {
        const auto j=(i+1)%3;
        const auto e=p[j]-p[i];
        const auto t=squared(e) ? std::clamp(dot(v-p[i],e)/squared(e),0.,1.) : 0.;
        const auto x=p[i]+t*e;
        if(squared(x-v)<hit.d2)
        {
            hit.x=x;
            hit.w={};
            hit.w[i]=1-t;
            hit.w[j]=t;
            hit.d2=squared(x-v);
        }
    }
    return hit;
}

class Surface
{
    SurfaceView mesh;
    std::optional<SurfaceTree> tree;
    std::vector<std::size_t> ids, singular;
    bool consistent(const Hit& a, const Hit& b) const
    {
        if(!a.valid || !b.valid || dot(a.n,b.n)<=.99999) return false;
        auto left=indices(mesh.triangles,a.face), right=indices(mesh.triangles,b.face);
        const int n=common(left,right);
        if(n!=1 && n!=2) return false;
        return squared(a.x-b.x)<1.e-16 ||
               (n==2 && opposite(left,right) && dot(a.n,b.n)>.9999999);
    }

public:
    explicit Surface(SurfaceView view) : mesh(view)
    {
        // Singular faces can still bound a scalar distance. Do not let one
        // such face invalidate the whole frame, or enter the normal kernel.
        const auto count=checkedFaceCount(mesh);
        for(std::size_t i=0;i<count;++i)
        {
            auto p=triangle(mesh.positions,indices(mesh.triangles,i));
            auto u=p[1]-p[0], v=p[2]-p[0];
            if(thin(u,v,squared(cross(u,v)))) singular.push_back(i);
        }
        if(singular.empty()) tree.emplace(mesh);
        else if(singular.size()!=count)
        {
            Indices faces;
            for(std::size_t i=0;i<count;++i)
                if(!std::binary_search(singular.begin(),singular.end(),i))
                {
                    auto f=indices(mesh.triangles,i);
                    faces.insert(faces.end(),f.begin(),f.end());
                    ids.push_back(i);
                }
            tree.emplace(SurfaceView{mesh.positions,faces});
        }
    }

    Hit closest(V p) const
    {
        Hit best;
        double limit=best.d2;
        std::vector<Hit> ties;
        auto consider=[&](const Hit& h) {
            if(h.d2>limit) return;
            if(h.d2<best.d2 || (h.d2==best.d2 && h.face<best.face))
            {
                const auto r=std::sqrt(h.d2)+1.e-9;
                limit=r*r;
                if(best.d2<=limit) ties.push_back(best);
                else ties.clear();
                best=h;
            }
            else ties.push_back(h);
        };
        if(tree) tree->visitClosest(Box(p),limit,[&](std::size_t id,const Face& f,double&) {
            consider(project(f,ids.empty() ? id : ids[id],p));
        });
        for(auto i:singular)
            consider(onEdges(triangle(mesh.positions,indices(mesh.triangles,i)),i,p));
        best.ambiguous=!best.valid;
        for(const auto& h:ties)
            if(h.d2<=limit && !consistent(best,h)) best.ambiguous=true;
        return best;
    }
};

struct Previous
{
    unsigned serial=0;
    int side=0;
    Ids ids{};
    V w{}, offset{}, axis{}, normal{};
    GripReading::Motion total;

    void advance(GripReading& row, const Positions& body, V p, Ids current, const Basis& frame,
                 V x, bool valid)
    {
        if(!valid)
        {
            side=0;
            return;
        }
        const V m=frame[2];
        if(!side) row.status=serial ? "restart" : "start";
        else
        {
            // Move the previous material point AND rotate its offset. Using
            // two independently closest points would count proxy motion.
            const auto moved=triangle(body,ids);
            Basis end;
            if(!basis(moved,end)) row.status="degenerate";
            else if(dot(normal,end[2])<=0 || side!=row.side) row.status="flip";
            else if(dot(m,end[2])<.95) row.status="fold";
            else if(common(ids,current)<2) row.status="nonadjacent";
            else
            {
                const V n=end[2], e=unit(sample(end,axis));
                const auto d=p-sample(moved,w)-sample(end,offset);
                total.increment={dot(e,d),dot(cross(n,e),d)};
                total.path+=std::hypot(total.increment[0],total.increment[1]);
                for(int i=0;i<2;++i) total.net[i]+=total.increment[i];
                row.motion=total;
                row.status="tracked";
                // Shortest normal rotation across an accepted shared edge.
                axis=local(frame,unit(e-(dot(e,m)/(1+dot(n,m)))*(n+m)));
            }
        }
        if(!row.motion)
        {
            ++serial;
            total={};
            const V seed=std::abs(m[0])>.95 ? V{0,1,0} : V{1,0,0};
            axis=local(frame,unit(seed-dot(seed,m)*m));
        }
        row.segment=serial;
        ids=current;
        normal=m;
        side=row.side;
        w=row.barycentric;
        offset=local(frame,p-x);
    }
};
}

struct GripTrack::State
{
    Indices vertices, triangles;
    double radii, band;
    std::vector<Previous> points;
    bool started=false;
};

GripTrack::GripTrack(Indices vertices, Indices triangles, double radii, double band)
    : state(std::make_unique<State>())
{
    if(vertices.empty() || !std::isfinite(radii) || radii<0 || !std::isfinite(band) || band<0)
        throw std::invalid_argument("Invalid grip band or patch");
    state->points.resize(vertices.size());
    state->vertices=std::move(vertices);
    state->triangles=std::move(triangles);
    state->radii=radii;
    state->band=band;
}

GripTrack::~GripTrack() = default;

std::vector<GripReading> GripTrack::observe(const Positions& cloth, const ContactFrame& body,
                                             const Checkpoint& check)
{
    using namespace geometry;
    auto& s=*state;
    if(body.observed.size()!=body.target.size() || cloth.size()%3)
        throw std::invalid_argument("Invalid grip surfaces");
    Surface proxy({body.observed,s.triangles});
    if(check) check();
    Surface target({body.target,s.triangles});
    std::vector<GripReading> result(s.vertices.size());
    for(std::size_t i=0;i<result.size();++i)
    {
        if(check && !(i%256)) check();
        auto& row=result[i];
        const auto p=point(cloth,s.vertices[i]);
        const auto h=proxy.closest(p), t=target.closest(p);
        row.face=h.face;
        row.targetFace=t.face;
        row.barycentric=h.w;
        row.ambiguous=h.ambiguous;
        row.targetAmbiguous=t.ambiguous;
        const double d=std::sqrt(h.d2);
        row.gap=d-s.radii;
        row.targetGap=std::sqrt(t.d2)-s.radii;
        const auto ids=indices(s.triangles,h.face);
        const double z=dot(p-h.x,h.n);
        row.side=(z>0)-(z<0);
        const bool grazing=d<1.e-12 || std::abs(z)<d*.01;
        if(!h.ambiguous)
        {
            const auto delta=h.x-sample(triangle(body.target,ids),h.w);
            const auto normal=dot(delta,h.n);
            if(!grazing) row.normal=normal*row.side;
            row.tangent=std::sqrt(squared(delta-normal*h.n));
        }
        Basis b{};
        const bool good=basis(triangle(body.observed,ids),b);
        const bool valid=good && row.gap<=s.band && !h.ambiguous && !grazing;
        if(!good) row.status="degenerate";
        else if(row.gap>s.band) row.status="away";
        else if(h.ambiguous) row.status="ambiguous";
        else if(grazing) row.status="grazing";
        s.points[i].advance(row,body.observed,p,ids,b,h.x,valid);
        if(valid && s.started && !row.motion && row.segment==1) row.status="restart";
    }
    s.started=true;
    return result;
}
}

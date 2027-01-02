#include <pyrrha/layer_order.h>
#include <nlohmann/json.hpp>

#include <algorithm>
#include <cmath>
#include <limits>
#include <set>

namespace pyrrha
{
namespace
{
using Json=nlohmann::json;
using V=Point3d;

void check(bool ok, const char* message)
{
    if(!ok) throw std::invalid_argument(message);
}

V add(V a, const V& b, double k)
{
    for(int i=0; i<3; ++i) a[i] += k*b[i];
    return a;
}

V cross(const V& a,const V& b)
{
    return {a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]};
}

double dot(const V& a,const V& b) { return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]; }

V unit(V a)
{
    const double len = std::sqrt(dot(a,a));
    check(std::isfinite(len) && len>1.e-14,"A nonzero direction or face normal is required");
    for(auto& x : a) x /= len;
    return a;
}

V vec(const Json& value, double scale = 1.)
{
    check(value.is_array() && value.size()==3,"Expected three coordinates");
    for(const auto& x:value) check(x.is_number(),"Expected numeric coordinates");
    auto v = value.get<V>();
    for(auto& x : v)
    {
        x *= scale;
        check(std::isfinite(x),"Nonfinite coordinate");
    }
    return v;
}

std::string reason(GapState kind)
{
    switch(kind)
    {
        case GapState::Measured: return "hit";
        case GapState::Empty: return "missing";
        case GapState::Coincident: return "short";
        case GapState::Endpoint: return "endpoint";
        case GapState::Grazing: return "coplanar";
        case GapState::Ambiguous: return "ambiguous";
        case GapState::Crowded: return "crowded";
    }
    throw std::logic_error("Unexpected line state");
}

Json inspect(const OrderSurface& surface, const ContactPair& ray, const V& direction, const Checkpoint& cancel)
{
    const double h = surface.thickness;
    const auto line = measureGap(surface.mesh,ray,{h,h,h,true},cancel);
    const auto& xyz=surface.mesh.positions;
    auto point=[&](unsigned v) -> V { return {xyz.at(3ull*v),xyz.at(3ull*v+1),xyz.at(3ull*v+2)}; };
    std::string state = reason(line.state);
    Json hits = Json::array();
    if(line.hits.size()>1) state = "multiple";
    for(const auto& hit : line.hits)
    {
        auto a = point(hit.vertices[0]);
        auto normal = unit(cross(add(point(hit.vertices[1]),a,-1.),
                                 add(point(hit.vertices[2]),a,-1.)));
        double incidence = std::abs(dot(normal,direction));
        if(line.hits.size()==1 && incidence < .001) state = "tangent";
        // Project a one-ULP envelope per float coordinate onto the
        // intersected plane, then convert the error to along-line depth.
        double projected = 0.;
        for(int axis=0; axis<3; ++axis)
        {
            float largest = 0;
            for(auto v : hit.vertices)
                largest = std::max(largest,std::abs(xyz.at(3ull*v+axis)));
            auto next = std::nextafter(largest,std::numeric_limits<float>::infinity());
            projected += std::abs(normal[axis])*(next-largest);
        }
        const double precision = .000001+1000.*projected/std::max(incidence,1.e-10);
        if(line.hits.size()==1 && state=="hit"
           && std::min(hit.distanceMm,line.spanMm-hit.distanceMm) <= precision)
            state = "endpoint";
        auto p = add(ray.first,direction,.001*hit.distanceMm);
        for(auto& v:p) v *= 1000.;
        hits.push_back({{"face",hit.face},{"vertices",hit.vertices},{"barycentric",hit.barycentric},
                        {"worldMm",p},{"depthMm",hit.distanceMm},{"incidence",incidence},
                        {"precisionMm",precision}});
    }
    return {{"id",surface.id},{"state",state},{"hits",hits}};
}

Json measure(const Json& spec, const OrderSurface& inside, const OrderSurface& outside,
             const Checkpoint& cancel)
{
    V center = vec(spec.at("centerMm"),.001);
    V n = unit(vec(spec.at("normal")));
    V axis{};
    if(spec.contains("axis")) axis=vec(spec.at("axis"));
    else
    {
        // Stable X,Y,Z tie breaking for the least parallel world axis.
        int best=0;
        for(int i=1;i<3;++i) if(std::abs(n[i])<std::abs(n[best])) best=i;
        axis[best]=1;
    }
    check(spec.at("offsetMm").is_number() && spec.at("halfLengthMm").is_number(),"Invalid segment span");
    V u = unit(add(axis,n,-dot(n,axis))), v = unit(cross(n,u));
    double d = spec.at("offsetMm").get<double>()*.001;
    double w = spec.at("halfLengthMm").get<double>()*.001;
    check(std::isfinite(d) && d>0 && std::isfinite(w) && w>0,"Invalid segment span");
    const V origins[] = {center,add(center,u,d),add(center,u,-d),add(center,v,d),add(center,v,-d)};
    Json lines = Json::array();
    int positive = 0, negative = 0;
    for(const auto& q : origins)
    {
        ContactPair pair{add(q,n,-w),add(q,n,w)};
        auto a = inspect(inside,pair,n,cancel), b = inspect(outside,pair,n,cancel);
        Json row{{"startM",pair.first},{"endM",pair.second},{"inner",a},{"outer",b},
                 {"deltaMm",nullptr},{"state","uncertain"}};
        if(a.at("state")=="hit" && b.at("state")=="hit")
        {
            auto& first = a.at("hits").at(0);
            auto& last = b.at("hits").at(0);
            const double gap = last.at("depthMm").get<double>()-first.at("depthMm").get<double>();
            double eps = last.at("precisionMm").get<double>()+first.at("precisionMm").get<double>();
            row["precisionMm"] = eps;
            if(std::abs(gap) > eps)
            {
                row["deltaMm"] = gap;
                row["state"] = gap > 0 ? "ordered" : "reversed";
                if(gap > 0) ++positive;
                else ++negative;
            }
            else row["state"] = "precision";
        }
        lines.push_back(row);
    }
    return {{"source",spec},{"normal",n},{"u",u},{"v",v},{"lines",lines},{"valid",positive+negative},
            {"mixed",positive>0 && negative>0},
            {"state",positive==5 ? "ordered" : negative==5 ? "reversed" : "uncertain"}};
}
}

std::string inspectLayerOrder(const OrderSurface& inner, const OrderSurface& outer,
                              const std::string& parameters, const Checkpoint& cancel)
{
    check(!inner.id.empty() && !outer.id.empty() && inner.id!=outer.id,"Choose two distinct garments");
    check(parameters.size()<=8192,"Oversize layer order request");
    std::set<std::string> fields={"centerMm","normal","axis","halfLengthMm","offsetMm"};
    auto request=Json::parse(parameters,[&](int depth,Json::parse_event_t event,Json& value){
        check(depth<=2,"Invalid layer order request");
        if(event==Json::parse_event_t::key)
            check(depth==1 && fields.erase(value.get<std::string>()),"Unknown or repeated region field");
        return true;
    });
    check(request.is_object(),"Expected one region");
    return measure(request,inner,outer,cancel).dump();
}
}

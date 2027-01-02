#include <pyrrha/stitch_preview.h>

#include <algorithm>
#include <cmath>
#include <map>
#include <stdexcept>

namespace pyrrha::seam
{
namespace
{
struct Side
{
    const std::vector<double>& distance;
    std::map<unsigned,std::size_t> rank;

    Side(const Indices& ids, const std::vector<double>& d, char label) : distance(d)
    {
        auto prefix=std::string("Side ")+label;
        if(ids.size()<2 || ids.size()>250000 || ids.size()!=d.size() || d.front()!=0)
            throw std::invalid_argument(prefix+" requires a complete open chain");
        for(std::size_t i=0;i<ids.size();++i)
        {
            if(!rank.emplace(ids[i],i).second)
                throw std::invalid_argument(prefix+" repeated vertex "+std::to_string(ids[i]));
            if(!std::isfinite(d[i]) || (i && d[i]<=d[i-1]))
                throw std::invalid_argument(prefix+" zero or invalid edge ending at "+std::to_string(ids[i]));
        }
    }
};

unsigned quantize(double t)
{
    return static_cast<unsigned>(std::round(t*Stitch::arcScale));
}

}

void reverseSecond(Stitch& seam)
{
    std::reverse(seam.b.begin(),seam.b.end());
    std::reverse(seam.arcB.begin(),seam.arcB.end());
    for(auto& knot:seam.arcB) knot=Stitch::arcScale-knot;
}

void checkIncreases(const Indices& arc, const Indices& ids, char label)
{
    for(std::size_t i = 1; i < arc.size(); ++i)
        if(arc[i-1] >= arc[i])
            throw std::invalid_argument(std::string("Quantization on ")+label+" edge "
                                        +std::to_string(ids[i-1])+" to "+std::to_string(ids[i]));
}

Trial tryMarks(const Stitch& seam, const std::vector<double>& da,
               const std::vector<double>& db, const Marks& marks)
{
    const Side a(seam.a,da,'A'), b(seam.b,db,'B');
    seam.validate(10000000);
    if(seam.arcA.empty()) throw std::invalid_argument("Marks require arc-length pairing");
    Trial result;
    result.temporary=seam;
    if(marks.empty())
    {
        result.intervals.push_back({{seam.a.front(),seam.b.front()},{seam.a.back(),seam.b.back()},
                                    a.distance.back(),b.distance.back(),0,Stitch::arcScale});
        return result;
    }

    auto& mapped = result.temporary;
    std::size_t i = 0, j = 0;
    double start = 0.;
    unsigned left = 0;
    for(std::size_t pass = 0; pass <= marks.size(); ++pass)
    {
        const bool last = pass == marks.size();
        const Mark mark = last ? Mark{seam.a.back(),seam.b.back()} : marks[pass];
        auto find = [&](const Side& edge, unsigned vertex, std::size_t prior, char side) {
            const auto it = edge.rank.find(vertex);
            auto info = "Mark "+std::to_string(pass+1)+" on "+side+" vertex "+std::to_string(vertex);
            if(it == edge.rank.end()) throw std::invalid_argument(info+" is off chain");
            if(it->second <= prior || (!last && it->second+1 == edge.rank.size()))
                throw std::invalid_argument(info+" repeats, crosses or includes an endpoint");
            return it->second;
        };
        const auto u = find(a,mark[0],i,'A');
        const auto v = find(b,mark[1],j,'B');
        const double end = .5*(a.distance[u]/a.distance.back()+b.distance[v]/b.distance.back());
        const unsigned right = quantize(end);
        if(right <= left) throw std::invalid_argument("Collapsed interval "+std::to_string(pass+1));
        auto fill = [&](Indices& arc, const Side& edge, std::size_t from, std::size_t to) {
            const double width = edge.distance[to]-edge.distance[from];
            if(!(width > 0.)) throw std::invalid_argument("Zero mark span "+std::to_string(pass+1));
            for(auto k = from+1; k < to; ++k)
            {
                const double fraction = (edge.distance[k]-edge.distance[from])/width;
                arc[k] = quantize(start+fraction*(end-start));
            }
            arc[to] = right;
            return width;
        };
        result.intervals.push_back({{seam.a[i],seam.b[j]},mark,fill(mapped.arcA,a,i,u),
                                    fill(mapped.arcB,b,j,v),left,right});
        i = u;
        j = v;
        start = end;
        left = right;
    }
    checkIncreases(mapped.arcA,seam.a,'A');
    checkIncreases(mapped.arcB,seam.b,'B');
    mapped.validate(10000000);
    // The ordinary merge tolerance cannot eat an explicit correspondence.
    std::map<Mark,unsigned> exact;
    for(const auto& x : mapped.links())
        if(!x.fromB && x.edge0 == x.edge1) ++exact[{x.point,x.edge0}];
    for(auto m : marks)
        if(exact[m] != 1)
            throw std::logic_error("Merge changed mark "+std::to_string(m[0])+" "+std::to_string(m[1]));
    return result;
}
}

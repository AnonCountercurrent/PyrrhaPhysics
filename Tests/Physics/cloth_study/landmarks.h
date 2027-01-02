#pragma once

#include <pyrrha/stitch_preview.h>
#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <stdexcept>

namespace pyrrha::study
{
using Point = std::array<double,3>;
using Geometry = std::vector<Point>;
using seam::Mark;
using seam::Marks;
using seam::Interval;
using seam::checkIncreases;

struct Side
{
    std::vector<double> distance;
    std::map<unsigned,std::size_t> rank;
};

struct Preview
{
    Stitch original; // This is the only representation valid for Capture.
    Stitch temporary; // Never serialize as a job or a Maya binding.
    std::vector<Interval> intervals;
    double forwardCost, reverseCost;
};

inline double distance(const Point& x, const Point& y)
{
    return std::hypot(x[0]-y[0],x[1]-y[1],x[2]-y[2]);
}

inline Side chain(const Geometry& rest, const Indices& ids, char label)
{
    const auto prefix = std::string("Side ")+label;
    if(ids.size() < 2 || ids.size() > 250000)
        throw std::invalid_argument(prefix+" requires an open chain");
    Side out;
    double sum = 0.;
    for(std::size_t i = 0; i < ids.size(); ++i)
    {
        unsigned v = ids[i];
        if(v >= rest.size() || !out.rank.emplace(v,i).second)
            throw std::invalid_argument(prefix+" repeated or invalid vertex "+std::to_string(v));
        if(i)
        {
            const double len = distance(rest[ids[i-1]],rest[v]);
            sum += len;
            if(!(len > 0) || !std::isfinite(sum))
                throw std::invalid_argument(prefix+" zero or invalid edge ending at "+std::to_string(v));
        }
        out.distance.push_back(sum);
    }
    return out;
}

inline unsigned quantize(double t)
{
    return static_cast<unsigned>(std::round(t*Stitch::arcScale));
}

inline Preview preview(Stitch seam, const Geometry& rest, const Marks& marks, bool reverseB)
{
    if(!seam.peer.empty() || !seam.arcA.empty() || !seam.arcB.empty())
        throw std::invalid_argument("Expected raw, globally numbered chains");
    const auto a = chain(rest,seam.a,'A');
    auto b = chain(rest,seam.b,'B');
    auto cost = [&](bool reversed) {
        double total = 0.;
        auto add = [&](std::size_t i, std::size_t j) {
            const auto d = distance(rest[seam.a[i]],rest[seam.b[reversed ? seam.b.size()-1-j : j]]);
            total += d*d;
        };
        if(seam.a.size() == seam.b.size())
            for(std::size_t i = 0; i < seam.a.size(); ++i) add(i,i);
        else
        {
            add(0,0);
            add(seam.a.size()-1,seam.b.size()-1);
        }
        return total;
    };
    Preview result;
    result.forwardCost = cost(false);
    result.reverseCost = cost(true);
    for(auto d : a.distance) seam.arcA.push_back(quantize(d/a.distance.back()));
    for(auto d : b.distance) seam.arcB.push_back(quantize(d/b.distance.back()));
    if(reverseB)
    {
        seam::reverseSecond(seam);
        b = chain(rest,seam.b,'B');
    }
    checkIncreases(seam.arcA,seam.a,'A');
    checkIncreases(seam.arcB,seam.b,'B');
    seam.validate(static_cast<unsigned>(rest.size()));
    result.original = seam;
    auto trial = seam::tryMarks(seam,a.distance,b.distance,marks);
    result.temporary = std::move(trial.temporary);
    result.intervals = std::move(trial.intervals);
    return result;
}
} // namespace pyrrha::study

#include <pyrrha/stability.h>
#include "substep_io.h"

#include <algorithm>
#include <cmath>
#include <functional>
#include <numeric>
#include <stdexcept>

namespace pyrrha
{
namespace
{
void validate(const Result& result, const HoldRange& range, Indices& ids)
{
    const auto& spec = result.spec;
    if(range.start < spec.start || range.end > spec.end || range.intervals < 1
       || std::int64_t(range.end)-range.start < range.intervals)
        throw std::invalid_argument("Choose a range inside the cache with at least one full window");
    for(double mm : {range.stepP95Mm,range.peakMm,range.driftP95Mm})
        if(!(mm > 0) || !std::isfinite(mm))
            throw std::invalid_argument("Motion limits must be positive finite millimetres");
    if(ids.empty()) return;
    std::sort(ids.begin(),ids.end());
    if(ids.back() >= spec.vertices || std::adjacent_find(ids.begin(),ids.end()) != ids.end())
        throw std::invalid_argument("Select unique vertices on the simulation output");
}

}

// The same linear interpolation as percentile(..., 95, method="linear").
// Only the two bounding order statistics are needed.
double percentile95(std::vector<double>& values)
{
    if(values.empty()) throw std::invalid_argument("Empty displacement sample");
    const auto scaled = 95ull*(values.size()-1);
    auto lo = values.begin()+scaled/100;
    std::nth_element(values.begin(),lo,values.end());
    if(scaled%100 == 0) return *lo;
    double hi = *std::min_element(lo+1,values.end());
    return *lo+(hi-*lo)*static_cast<double>(scaled%100)/100.;
}

namespace
{
PositionDifference measure(int frame, const Positions& a, const Positions& b,
                           std::vector<double>& scratch, const Indices* ids, double threshold,
                           const Checkpoint& cancel, InitialDisplacement* offset = nullptr)
{
    PositionDifference value;
    value.maximum.frame = frame;
    double sum = 0;
    for(std::size_t i = 0; i < scratch.size(); ++i)
    {
        if((i&65535)==0 && cancel) cancel();
        auto id = ids ? (*ids)[i] : static_cast<std::uint32_t>(i);
        const auto k = 3*id;
        const double x = double(a[k])-b[k], y = double(a[k+1])-b[k+1], z = double(a[k+2])-b[k+2];
        const double mm = 1000*std::sqrt(x*x+y*y+z*z);
        if(i == 0 || mm > value.maximum.mm) value.maximum = {frame,id,mm};
        if(offset && y != 0)
        {
            // a is the first frame, b is the observed position.
            auto& change = y > 0 ? offset->drop : offset->rise;
            const double height = std::abs(y)*1000;
            if(!change || height > change->mm) change = Movement{frame,id,height};
        }
        scratch[i] = mm;
        if(mm > threshold) ++value.over;
        sum += mm*mm;
    }
    value.rms = std::sqrt(sum / scratch.size());
    value.percentile = percentile95(scratch);
    return value;
}

struct Track
{
    HoldReport& report;
    const HoldRange& range;
    const Indices* ids;
    std::vector<double> scratch;
    std::deque<Movement> peaks;
    std::deque<std::pair<int,double>> percentiles;

    Track(HoldReport& out,const HoldRange& config,std::uint32_t n,const Indices* set = nullptr)
        : report(out), range(config), ids(set), scratch(set ? set->size() : n)
    {
        report.vertices = static_cast<std::uint32_t>(scratch.size());
    }

    PositionDifference delta(int frame, const Positions& a, const Positions& b, const Checkpoint& cancel)
    {
        return measure(frame, a, b, scratch, ids, range.peakMm, cancel);
    }

    void displacement(int frame,const Positions& initial,const Positions& current,
                      const Checkpoint& cancel)
    {
        auto& offset = report.fromFirst;
        const auto sample = measure(frame,initial,current,scratch,ids,range.peakMm,cancel,&offset);
        if(frame == range.start || sample.maximum.mm > offset.peak.mm)
            offset.peak = sample.maximum;
        if(frame == range.start || sample.percentile > offset.maxP95Mm)
        {
            offset.maxP95Mm = sample.percentile;
            offset.percentileFrame = frame;
        }
        offset.endP95Mm = sample.percentile;
    }

    void window(int frame,double drift)
    {
        const double step = percentiles.front().second;
        bool ok = step <= range.stepP95Mm && peaks.front().mm <= range.peakMm
               && drift <= range.driftP95Mm;
        report.tail = {frame,peaks.front(),step,drift,ok};
        ++report.windows;
        if(ok)
        {
            ++report.passed;
            if(!report.firstPass) report.firstPass = frame;
            auto& runs = report.passingEnds;
            if(!runs.empty() && runs.back().last == frame-1)
                runs.back().last = frame;
            else
            {
                if(runs.size()==64) runs.pop_front();
                runs.push_back({frame,frame});
                ++report.runs;
            }
            report.twoWindows = frame-runs.back().first >= range.intervals;
        }
        else
        {
            report.twoWindows = false;
            if(report.firstPass && !report.firstReturn) report.firstReturn = frame;
        }
    }

    void append(int frame,const Positions& prior,const Positions& current,
                const Positions* origin,const Checkpoint& cancel)
    {
        const auto sample = delta(frame,prior,current,cancel);
        if(frame==range.start+1 || sample.maximum.mm > report.worst.mm)
            report.worst = sample.maximum;
        if(sample.maximum.mm > range.peakMm) report.lastOverPeak = sample.maximum;
        const auto before = std::int64_t(frame)-range.intervals;
        while(!peaks.empty() && peaks.front().frame<=before) peaks.pop_front();
        while(!peaks.empty() && peaks.back().mm<sample.maximum.mm) peaks.pop_back();
        peaks.push_back(sample.maximum);
        while(!percentiles.empty() && percentiles.front().first<=before) percentiles.pop_front();
        while(!percentiles.empty() && percentiles.back().second<=sample.percentile) percentiles.pop_back();
        percentiles.emplace_back(frame,sample.percentile);
        if(origin)
            window(frame,range.intervals==1 ? sample.percentile : delta(frame,*origin,current,cancel).percentile);
    }
};
}


SampleComparison compareSamples(const Result& a, const Result& b, double thresholdMm, int rate,
                                const SampleVisitor& visit, const Checkpoint& cancel,
                                const Indices& selection)
{
    if(cancel) cancel();
    a.spec.validate();
    b.spec.validate();
    if(a.spec.jobId == b.spec.jobId)
        throw std::invalid_argument("Choose two different versions");
    if(a.spec.clothId != b.spec.clothId)
        throw std::invalid_argument("Choose two versions of the same cloth");
    if(a.spec.vertices != b.spec.vertices || a.topologyHash != b.topologyHash)
        throw std::invalid_argument("The caches have different topology");
    if(a.spec.fps != b.spec.fps)
        throw std::invalid_argument("The caches have different frame rates");
    if(!std::isfinite(thresholdMm) || thresholdMm < 0)
        throw std::invalid_argument("Expected a non-negative threshold in millimetres");
    SampleComparison out;
    out.start = std::max(a.spec.start, b.spec.start);
    out.end = std::min(a.spec.end, b.spec.end);
    if(out.start > out.end)
        throw std::invalid_argument("The caches have no overlapping frames");
    if(rate != 1 && (rate < 2 || out.start == out.end || !a.spec.physics || !b.spec.physics
       || a.substepIndexHash.empty() || b.substepIndexHash.empty()
       || std::gcd(a.spec.physics->substeps, b.spec.physics->substeps) != rate))
        throw std::invalid_argument("Choose the common rate of two overlapping substep recordings");
    const auto last = (std::int64_t(out.end) - out.start) * rate;
    if(last >= 1000000)
        throw std::invalid_argument("Compare at most one million samples");
    if(!selection.empty() && (selection.back() >= a.spec.vertices ||
       std::adjacent_find(selection.begin(), selection.end(), std::greater_equal<>{}) != selection.end()))
        throw std::invalid_argument("Expected increasing simulation vertex IDs within the cache");
    const auto readA = recordedReader(a, rate);
    const auto readB = recordedReader(b, rate);
    const auto* ids = selection.empty() ? nullptr : &selection;
    std::vector<double> scratch(ids ? ids->size() : a.spec.vertices);
    for(int i = 0; i <= last; ++i)
    {
        if(cancel) cancel();
        const int frame = out.start + i / rate;
        const auto first = readA(frame, i % rate);
        const auto second = readB(frame, i % rate);
        const auto value = measure(frame, first, second, scratch, ids, thresholdMm, cancel);
        if(i == 0 || value.maximum.mm > out.worst.mm)
        {
            out.worst = value.maximum;
            out.worstIndex = i;
        }
        if(value.over)
        {
            ++out.samplesOver;
            if(!out.firstOverIndex) out.firstOverIndex = i;
        }
        if(visit) visit(i, value);
    }
    if(cancel) cancel();
    return out;
}

DifferenceSummary comparePositions(const Result& a, const Result& b, double thresholdMm,
                                   const DifferenceVisitor& visit, const Checkpoint& cancel)
{
    auto all = compareSamples(a, b, thresholdMm, 1, [&](int, const PositionDifference& v) {
        if(visit) visit(v);
    }, cancel);
    if(all.firstOverIndex) *all.firstOverIndex += all.start;
    return {all.start, all.end, all.samplesOver, all.firstOverIndex, all.worst};
}

HoldAnalysis inspectHold(const Result& result, HoldRange range, Indices selection,
                         const Checkpoint& check, const HoldProgress& progress)
{
    if(check) check();
    result.spec.validate();
    validate(result,range,selection);
    HoldAnalysis out;
    Track all(out.whole,range,result.spec.vertices);
    std::optional<Track> local;
    if(!selection.empty()) local.emplace(out.selection.emplace(),range,result.spec.vertices,&selection);
    // Bound the history even for very long windows. Above this budget the
    // departing frame is read and verified again instead of retaining a clip.
    const auto capacity = (64ull<<20)/result.spec.frameBytes();
    const auto span = static_cast<std::size_t>(range.intervals);
    const bool retain = span <= capacity;
    std::deque<Positions> history;
    // A quiet hold can be far from the garment's first stored pose. Keep
    // the reference even if it precedes the chosen review interval.
    const auto initial = outputFrame(result,result.spec.start);
    history.push_back(range.start == result.spec.start ? initial : outputFrame(result,range.start));
    auto displacement = [&](int frame,const Positions& current) {
        all.displacement(frame,initial,current,check);
        if(local) local->displacement(frame,initial,current,check);
    };
    out.whole.fromFirst.reference = result.spec.start;
    if(local) out.selection->fromFirst.reference = result.spec.start;
    displacement(range.start,history.front());
    if(progress) progress(range.start);
    for(auto t = std::int64_t(range.start)+1; t <= range.end; ++t)
    {
        if(check) check();
        const auto frame = static_cast<int>(t);
        auto current = outputFrame(result,frame);
        displacement(frame,current);
        Positions extra;
        const Positions* origin = nullptr;
        if(t-range.start >= range.intervals)
        {
            if(retain || span==1) origin = &history.front();
            else
            {
                extra = outputFrame(result,frame-range.intervals);
                origin = &extra;
            }
        }
        all.append(frame,history.back(),current,origin,check);
        if(local) local->append(frame,history.back(),current,origin,check);
        if(!retain || history.size()>=span) history.pop_front();
        history.push_back(std::move(current));
        if(progress) progress(frame);
    }
    if(check) check();
    return out;
}
}

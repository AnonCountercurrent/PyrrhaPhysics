#pragma once
// One replay per process. Synchronous host-only logging, no extra objective
// evaluations, no changes to search directions or acceptance thresholds.
#include <cmath>
#include <fstream>
#include <iomanip>
#include <limits>
#include <stdexcept>
#include <string>

namespace uipc::backend::cuda::study
{
class Predictions
{
    static constexpr double missing = std::numeric_limits<double>::quiet_NaN();
    int frame, iteration = 0, previous = -1;
    int policy = 0;
    bool enabled, comparable = false, marked = false;
    double previousDelta = missing, previousGain = missing, previousRatio = missing, previousEnd = missing;
    double delta = missing, ratio = missing, weight = 0, feasible = missing, toi = missing, bounded = missing;
    std::ofstream log;

    void record(const char* type, int attempt, double start, double raw, double kept,
                double alpha, const char* reason)
    {
        if(!enabled) return;
        log << frame << ',' << iteration << ',' << type << ',' << attempt << ',' << ratio << ','
            << weight << ',' << feasible << ',' << toi << ',' << bounded << ',' << alpha << ','
            << start << ',' << raw << ',' << kept << ',' << delta << ',' << previousDelta << ','
            << previousGain << ',' << comparable << ',' << marked << ',' << reason << '\n';
    }

public:
    explicit Predictions(int step) : frame(step)
    {
        static const std::string mode = [] {
            std::ifstream f("prediction.in");
            std::string s = "off";
            if(f && !(f >> s)) s = "trace";
            if(s != "off" && s != "trace" && s != "skip" && s != "half"
               && s != "trace-skip" && s != "trace-half")
                throw std::runtime_error("Invalid study policy");
            return s;
        }();
        enabled = mode.find("trace") == 0;
        policy = (mode == "skip" || mode == "trace-skip") ? 1 : (mode == "half" || mode == "trace-half") ? 2 : 0;
        if(!enabled) return;
        log.exceptions(std::ios::failbit | std::ios::badbit);
        log.open("trials.csv",std::ios::app);
        static bool header = true;
        if(header)
            log << "step,iteration,kind,attempt,ratio,weight,feasible,toi,bounded,alpha,"
                   "start,raw,kept,newtonDrop,priorNewtonDrop,priorExtraDrop,comparable,marked,reason\n";
        header = false;
        log << std::setprecision(17);
    }

    void begin(int update, double r)
    {
        iteration = update;
        ratio = r;
        feasible = toi = bounded = delta = missing;
        comparable = marked = false;
        weight = 0.;
    }
    void cap(double a) { feasible = a; }
    void sweep(double a) { toi = a; }
    void bound(double a) { bounded = a; }
    void trial(int attempt, double a, double value, const char* type = "line")
    {
        record(type,attempt,missing,value,missing,a,"measured");
    }
    void regular(double start, double end, double a, bool converged, bool limit)
    {
        delta = start-end;
        comparable = iteration == previous+1 && ratio == previousRatio && start == previousEnd
                     && previousDelta > 0. && previousGain > 0. && delta > 0.
                     && std::isfinite(previousDelta) && std::isfinite(previousGain) && std::isfinite(delta);
        marked = comparable && delta <= .25*previousDelta && previousGain <= .10*previousDelta;
        record("newton",0,start,end,end,a,limit ? "limit" : (converged ? "stop" : "kept"));
    }
    bool skip(double requested)
    {
        if(!marked || policy != 1 || !(requested > 0.)) return false;
        proposal(requested);
        cancelled("skip");
        return true;
    }
    double factor() const { return marked && policy == 2 ? .5 : 1.; }
    void proposal(double mix)
    {
        weight = mix;
        feasible = toi = bounded = missing;
    }
    bool cancelled(const char* reason)
    {
        record(iteration ? "extra" : "initial",0,missing,missing,missing,0.,reason);
        previous = -1;
        return false;
    }
    void complete(double start, double raw, double kept, double a, bool accepted)
    {
        const char* outcome = !std::isfinite(raw) ? "nonfinite" : (accepted ? "accepted" : "energy");
        record(iteration ? "extra" : "initial",1,start,raw,kept,a,outcome);
        if(iteration && accepted)
        {
            previous = iteration;
            previousDelta = delta;
            previousGain = start-raw;
            previousRatio = ratio;
            previousEnd = kept;
        }
        else previous = -1;
    }
};
}  // namespace uipc::backend::cuda::study

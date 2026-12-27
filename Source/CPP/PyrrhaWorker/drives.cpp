#include "drives.h"

#include <iomanip>

namespace pyrrha::backend
{
DriveTracking::DriveTracking(const Job& source, const fs::path& diagnostics) : job(source)
{
    if(!job.spec.hasDrives()) return;
    reader.emplace(job);
    // The rest instant is already the initial state. The first solve uses sample one.
    reader->read(0, current);
    fixed.resize(job.spec.vertices);
    for(auto vertex : job.spec.physics->fixed) fixed[vertex] = true;
    report.exceptions(std::ios::badbit | std::ios::failbit);
    report.open(diagnostics / "drives.csv");
    report << "step,frame,id,kind,strength,active,influence,weighted_rms_m,max_error_m,vertex\n"
           << std::setprecision(12);
}

Drive DriveTracking::driver()
{
    if(!reader) return {};
    return [this](int step, DriveField& field) {
        // The initial inverse solve consumes the already buffered rest sample.
        if(step != 0) reader->read(step, current);
        accumulateGoals(job, current, field);
    };
}

void DriveTracking::measure(int step, const Positions& observed, const DriveSample& sample)
{
    if(!job.spec.hasDrives()) return;
    const auto& p = *job.spec.physics;
    const auto frame = job.spec.start + double(step) / p.substeps;
    std::size_t index = 0, normal = 0;
    for(std::size_t c = 0; c < p.drives.size(); ++c)
    {
        const auto& drive = p.drives[c];
        const double strength = sample.strengths[c];
        double max2 = -1, weight = 0, weighted = 0;
        std::uint32_t peak = 0, active = 0;
        for(std::size_t j = 0; j < drive.points; ++j, ++index)
        {
            const auto vertex = job.driveMap.vertices[index];
            const auto disk = drive.slideRadius > 0 ? normal++ : 0;
            if(!strength || fixed[vertex]) continue;
            ++active;
            const auto influence = strength * job.driveMap.weights[index];
            std::array<double, 3> x, center, error;
            for(unsigned axis = 0; axis < 3; ++axis)
            {
                x[axis] = observed[3*vertex+axis];
                center[axis] = sample.targets[3*index+axis];
                error[axis] = x[axis] - center[axis];
            }
            if(drive.slideRadius > 0)
                error = SlideGoal{vertex, influence, drive.slideRadius, center, slideNormal(sample, disk)}.correction(x);
            double error2 = 0;
            for(auto d : error) error2 += d*d;
            if(error2 > max2)
            {
                max2 = error2;
                peak = vertex;
            }
            weighted += influence * error2;
            weight += influence;
        }
        report << step << ',' << frame << ',' << drive.id << ',' << drive.kind << ','
               << strength << ',' << active << ',' << weight << ',';
        if(active)
            report << std::sqrt(weighted / weight) << ',' << std::sqrt(max2) << ',' << peak;
        else report << ",,";
        report << '\n';
    }
    if(step % p.substeps == 0) report.flush();
}

void DriveTracking::finish()
{
    if(report.is_open()) report.close();
}
}

#include "drives.h"
#include <pyrrha/reach.h>

#include <iomanip>

namespace pyrrha::backend
{
namespace
{
// Measure motion that a one-sided plane deliberately leaves unconstrained.
// The target moves with the support. This is offset, not distance travelled.
struct SupportMotion
{
    double tangentSum2 = 0, tangentPeak2 = 0, liftPeak = 0;
    std::uint32_t tangentVertex = 0, liftVertex = 0;

    void add(std::uint32_t vertex, double weight, const std::array<double, 3>& offset,
             const std::array<double, 3>& normal)
    {
        double lift = 0;
        for(unsigned k = 0; k < 3; ++k) lift += offset[k] * normal[k];
        double tangent2 = 0;
        for(unsigned k = 0; k < 3; ++k)
        {
            const double d = offset[k] - lift * normal[k];
            tangent2 += d*d;
        }
        tangentSum2 += tangent2 * weight;
        if(tangent2 > tangentPeak2)
        {
            tangentPeak2 = tangent2;
            tangentVertex = vertex;
        }
        if(lift > liftPeak)
        {
            liftPeak = lift;
            liftVertex = vertex;
        }
    }

    void write(std::ostream& out, double weight) const
    {
        out << ',' << std::sqrt(tangentSum2 / weight) << ',' << std::sqrt(tangentPeak2) << ',';
        if(tangentPeak2 > 0) out << tangentVertex;
        out << ',' << liftPeak << ',';
        if(liftPeak > 0) out << liftVertex;
    }
};
}

DriveTracking::DriveTracking(const Job& source, const Positions& rest, const fs::path& diagnostics) : job(source)
{
    if(!job.spec.hasDrives()) return;
    reader.emplace(job);
    // The rest instant is already the initial state. The first solve uses sample one.
    reader->read(0, current);
    fixed.resize(job.spec.vertices);
    for(auto vertex : job.spec.physics->fixed) fixed[vertex] = true;
    area = driveAreas({rest, job.triangles}, job.spec.physics->fixed);
    // Painted coverage is static, even during a fade or a mute.
    std::size_t index = 0;
    for(const auto& drive : job.spec.physics->drives)
    {
        if(drive.kind == "hold") reportSupport = true;
        double total = 0;
        for(std::size_t j = 0; j < drive.points; ++j, ++index)
            total += area.at(job.driveMap.vertices.at(index)) * job.driveMap.weights.at(index);
        coverage.push_back(total);
    }
    report.exceptions(std::ios::badbit | std::ios::failbit);
    report.open(diagnostics / "drives.csv");
    report << "step,frame,id,kind,strength,active,influence,weighted_rms_m,max_error_m,vertex,"
              "painted_area_m2,area_rms_m,peak_weight";
    if(reportSupport)
        report << ",hold_tangent_rms_m,hold_tangent_max_m,hold_tangent_vertex,hold_lift_max_m,hold_lift_vertex";
    report << '\n' << std::setprecision(12);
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
        const bool hold = drive.kind == "hold";
        SupportMotion motion;
        double max2 = -1, weight = 0, weighted = 0;
        double peakWeight = 0, integrated = 0;
        std::uint32_t peak = 0, active = 0;
        for(std::size_t j = 0; j < drive.points; ++j, ++index)
        {
            const auto vertex = job.driveMap.vertices[index];
            const auto disk = drive.usesNormal() ? normal++ : 0;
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
            if(drive.usesNormal())
            {
                const auto direction = slideNormal(sample, disk);
                if(hold) motion.add(vertex, influence, error, direction);
                error = SlideGoal{vertex, influence, drive.slideRadius, center, direction, hold}.correction(x);
            }
            double error2 = 0;
            for(auto d : error) error2 += d*d;
            if(error2 > max2)
            {
                max2 = error2;
                peak = vertex;
                peakWeight = job.driveMap.weights[index];
            }
            integrated += area[vertex] * job.driveMap.weights[index] * error2;
            weighted += influence * error2;
            weight += influence;
        }
        report << step << ',' << frame << ',' << drive.id << ',' << drive.kind << ','
               << strength << ',' << active << ',' << weight << ',';
        if(active)
            report << std::sqrt(weighted / weight) << ',' << std::sqrt(max2) << ',' << peak;
        else report << ",,";
        report << ',' << coverage[c] << ',';
        if(active && coverage[c] > 0) report << std::sqrt(integrated / coverage[c]);
        report << ',';
        if(active) report << peakWeight;
        if(reportSupport)
        {
            if(hold && active) motion.write(report, weight);
            else report << ",,,,,";
        }
        report << '\n';
    }
    if(step % p.substeps == 0) report.flush();
}

void DriveTracking::finish()
{
    if(report.is_open()) report.close();
}
}

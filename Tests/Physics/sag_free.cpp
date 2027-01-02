#include "prestress.h"
#include <pyrrha/clearance.h>
#include <pyrrha/resolution.h>
#include <pyrrha/stability.h>

#include <Eigen/Geometry>
#include <algorithm>
#include <array>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <numeric>
#include <stdexcept>

using namespace pyrrha;
namespace
{
template<class T>
std::vector<T> read(const fs::path& name)
{
    auto size = fs::file_size(name);
    if(size % sizeof(T)) throw std::runtime_error("Invalid array length");
    std::vector<T> values(size/sizeof(T));
    std::ifstream src(name, std::ios::binary);
    src.exceptions(std::ios::badbit | std::ios::failbit);
    src.read(reinterpret_cast<char*>(values.data()), size);
    return values;
}

physics::Sheet surface(const fs::path& source, const std::string& name)
{
    physics::Sheet sheet;
    sheet.rest = read<float>(source/(name+".xyz"));
    sheet.triangles = read<std::uint32_t>(source/(name+".tri"));
    validateSurface(sheet.rest,sheet.triangles);
    return sheet;
}

void check(const physics::Sheet& sheet, const physics::Prestress& state)
{
    using namespace Eigen;
    using P = physics::Prestress;
    P::Vector x, f, g;
    for(std::size_t i = 0; i < sheet.rest.size(); i += 3)
        x.push_back(Vector3f(sheet.rest.data()+i).cast<double>());
    f.resize(x.size());
    g.resize(x.size());
    for(auto& p : x) p += 1e-5*Vector3d::Random();
    state.forces(x,f);
    Vector3d sum = Vector3d::Zero(), moment = sum;
    double error = 0;
    for(std::size_t i = 0; i < x.size(); ++i)
    {
        sum += f[i];
        moment += x[i].cross(f[i]);
        for(int d = 0; d < 3; ++d)
        {
            constexpr double h = 1e-7;
            double save = x[i][d];
            x[i][d] = save + h;
            double up = state.energy(x);
            x[i][d] = save - h;
            double down = state.energy(x);
            x[i][d] = save;
            error = std::max(error,std::abs(f[i][d] + (up-down)/(2*h)));
        }
    }
    Matrix3d rotation = AngleAxisd(0.71,Vector3d(0.3,0.8,0.1).normalized()).toRotationMatrix();
    for(auto& p : x) p = rotation*p + Vector3d(0.4,0.1,-0.5);
    state.forces(x,g);
    // Reassemble the energy and forces after transferring the positive
    // terms to implicit harmonic elements. Exercise the deformed pose.
    P remainder = state;
    std::vector<int> owners(x.size());
    for(std::size_t i = 0; i < owners.size(); ++i) owners[i] = int(i%4);
    remainder.groupForces(owners);
    P::Vector split(x.size());
    remainder.forces(x,split);
    if(split != g) throw std::runtime_error("Grouped forces changed edge order");

    // A collapsed hinge must report the same error on both paths.
    auto collapsed = [&](const P& evaluator) {
        P::Vector flat(x.size(),Vector3d::Zero());
        try { evaluator.forces(flat,split); }
        catch(const std::runtime_error& e) { return std::string(e.what()); }
        return std::string{};
    };
    if(collapsed(state) != collapsed(remainder))
        throw std::runtime_error("Grouped forces lost a collapsed hinge");
    owners.front() = -1;
    try
    {
        remainder.groupForces(owners);
        throw std::runtime_error("Invalid force group accepted");
    }
    catch(const std::invalid_argument&) {}
    auto implicit = remainder.takeConvexTerms();
    if(!remainder.takeConvexTerms().empty())
        throw std::runtime_error("Membrane coefficients were extracted twice");
    remainder.forces(x,split);
    double energy = remainder.energy(x);
    double work = 0., change = 0., loss = 0.;
    for(const auto& term : implicit)
    {
        if(!(term.weight > 0)) throw std::runtime_error("Nonconvex implicit term");
        const Vector3d d = x[term.j]-x[term.i];
        energy += .5 * term.weight * d.squaredNorm();
        split[term.i] += term.weight*d;
        split[term.j] -= term.weight*d;
        const Vector3d previous = d + Vector3d(1.e-4,-2.e-4,3.e-4);
        // Endpoint forces for this term must dissipate the discrete
        // work surplus of a step-start evaluation.
        work -= term.weight*d.dot(d-previous);
        change += .5*term.weight*(d.squaredNorm()-previous.squaredNorm());
        loss += .5*term.weight*(d-previous).squaredNorm();
    }
    if(std::abs(work+change+loss) > 1e-12)
        throw std::runtime_error("Inconsistent membrane work");
    if(std::abs(energy - state.energy(x)) > 1e-11)
        throw std::runtime_error("Split membrane energy mismatch");
    for(std::size_t i = 0; i < x.size(); ++i)
        if((split[i]-g[i]).norm() > 1e-11)
            throw std::runtime_error("Split membrane force mismatch");
    double drift = 0;
    for(std::size_t i = 0; i < x.size(); ++i)
        drift = std::max(drift,(g[i]-rotation*f[i]).norm());
    std::cout << "force " << sum.norm() << " torque " << moment.norm()
              << " difference " << error << " rotation " << drift << "\n";
    if(sum.norm()>1e-10 || moment.norm()>1e-10 || drift>1e-10 || error>1e-7)
        throw std::runtime_error("Invalid intrinsic gradient");
}
}

int wmain(int argc, wchar_t** argv)
{
    if(argc < 7 || argc > 11) return 1;
    try
    {
        const auto dest = fs::absolute(argv[2]), source = fs::absolute(argv[3]);
        if(!fs::create_directories(dest)) throw std::runtime_error("Use a new probe directory");
        const std::wstring mode = argv[4];
        const int steps = std::stoi(argv[5]), substeps = std::stoi(argv[6]);
        const double dt = 1.0 / (30*substeps);
        auto sheet = surface(source,"cloth");
        if(fs::exists(source/"fixed.u32")) sheet.fixed = read<std::uint32_t>(source/"fixed.u32");
        auto resolution = inspectResolution(sheet.rest, sheet.triangles, 2*sheet.radius);
        resolution.requireClear();
        std::cout << "vertices " << sheet.rest.size()/3 << " triangles " << sheet.triangles.size()/3
                  << " minimum " << resolution.minimum << std::endl;
        physics::Environment settings;
        settings.sagFree = mode != L"ordinary" && mode != L"reference";
        settings.laggedMembrane = mode == L"lagged-pull";
        if(mode == L"reference") sheet.reference = read<float>(source/"reference.xyz");
        settings.animatedColliderStrainRate = 0;
        settings.maximumIterations = contactStartNewtonLimit;
        settings.recordStartSteps = substeps;
        settings.preconditioner = Preconditioner::mas;
        settings.linearTolerance = linearTolerance;
        if(argc > 8) settings.velocityTolerance = std::stod(argv[8]);
        auto positive = [](const std::wstring& text, const char* message) {
            std::size_t end = 0;
            double value = std::stod(text, &end);
            if(end != text.size() || value <= 0 || !std::isfinite(value))
                throw std::invalid_argument(message);
            return value;
        };
        if(argc > 9)
            settings.frictionVelocity = positive(argv[9], "Expected a finite positive friction velocity in m/s");
        if(argc > 10)
            settings.contactResistance = positive(argv[10], "Expected a finite positive contact resistance");
        std::cout << "friction_m_s " << settings.frictionVelocity
                  << " velocity_tol_m_s " << settings.velocityTolerance
                  << " requested_kappa " << settings.contactResistance << "\n";
        std::vector<physics::Body> bodies;
        for(int b = 0;; ++b)
        {
            std::string name = "body"+std::to_string(b);
            if(!fs::exists(source/(name+".xyz"))) break;
            auto& body = bodies.emplace_back();
            auto& mesh = body.mesh;
            mesh = surface(source,name);
            if(argc > 7) body.friction = std::stod(argv[7]);
            // Exactly the float32 spacing of the parallel-plane fixture. Avoid
            // turning a test of strict equality into a rounded positive gap.
            if(mode == L"equal") mesh.radius = double(0.001f) - sheet.radius;
            const auto start = initialContact(IndexedSurface({sheet.rest,sheet.triangles}),
                                              IndexedSurface({mesh.rest,mesh.triangles}),
                                              sheet.radius,mesh.radius);
            const auto& closest = start.closest;
            std::cout << name << " margin " << std::setprecision(10)
                      << closest.distance - start.required << " at "
                      << closest.firstFace << " and " << closest.secondFace << std::endl;
            if(mode == L"equal" && closest.distance != start.required)
                throw std::logic_error("The equality fixture is inexact");
            if(!start.clear())
                throw std::invalid_argument("Initial gap violation");
            if(mode == L"release" || mode == L"moving")
            {
                body.strength = 360000;
                body.target = [rest=mesh.rest,release=mode == L"release",dt](int i) {
                    auto target = rest;
                    if(release)
                        for(std::size_t k = 1; k < target.size(); k += 3)
                            target[k] -= static_cast<float>(1.8*dt*std::max(i-16,0));
                    return target;
                };
            }
            else
            {
                mesh.fixed.resize(mesh.rest.size()/3);
                std::iota(mesh.fixed.begin(), mesh.fixed.end(), 0u);
            }
        }
        if(mode == L"check" || mode == L"fit")
        {
            auto state = physics::Prestress::fit(sheet,bodies,settings.gravityY,dest,{});
            if(mode == L"check") check(sheet,state);
            return 0;
        }
        std::ofstream csv(dest/"steps.csv");
        csv.exceptions(std::ios::badbit | std::ios::failbit);
        csv << "step,newton,seconds,mean_y_m,p95_m,max_m,vertex,tracking_m\n" << std::setprecision(10);
        std::ofstream output(dest/"frames.bin",std::ios::binary);
        output.exceptions(std::ios::badbit | std::ios::failbit);
        Drive drive;
        if(mode == L"pull" || mode == L"lagged-pull")
            drive = [&](int step, DriveField& goals) {
                auto i = goals.size()-1;
                if(step <= 40)
                    goals[i].add(1,1,{sheet.rest[3*i],sheet.rest[3*i+1],
                                        sheet.rest[3*i+2]+0.025*std::min(step,30)/30.0});
            };
        auto timing = physics::simulate(fs::absolute(argv[1]),dest/"engine",sheet,dt,steps,
            [&](const physics::Step& step, const Positions& p) {
                double y = 0, max = 0, tracking = 0;
                std::size_t worst = 0;
                std::vector<double> distances(p.size()/3);
                for(std::size_t i = 0; i < p.size(); i += 3)
                {
                    auto delta = (Eigen::Vector3f(p.data()+i)-Eigen::Vector3f(sheet.rest.data()+i)).eval();
                    y += delta.y();
                    double d = distances[i/3] = delta.norm();
                    if(d > max) { max = d; worst = i/3; }
                }
                for(auto& body : step.bodies)
                    tracking = std::max(tracking,trackingError(body.observed,body.target).distance);
                const double p95 = percentile95(distances);
                csv << step.index << ',' << step.iterations << ',' << step.seconds << ','
                    << y/distances.size() << ',' << p95 << ',' << max << ',' << worst << ','
                    << tracking << std::endl;
                if(step.index % substeps == 0)
                    output.write(reinterpret_cast<const char*>(p.data()), p.size()*sizeof(float));
            },{},bodies,drive,settings);
        std::cout << "setup " << timing.setup << " advance " << timing.advance << "\n";
        return 0;
    }
    catch(const std::exception& e) { std::cerr << e.what() << "\n"; return 1; }
}

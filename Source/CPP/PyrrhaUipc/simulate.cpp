#include "simulate.h"

#include <uipc/core.h>
#include <uipc/geometry.h>
#include <uipc/constitution/strain_limiting_baraff_witkin.h>
#include <uipc/constitution/discrete_shell_bending.h>
#include <uipc/common/logger.h>
#include <uipc/constitution/soft_position_constraint.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <stdexcept>

namespace pyrrha::physics
{
namespace
{
using namespace uipc;

std::string pathText(const fs::path& path)
{
    const auto bytes = path.generic_u8string();
    return std::string(reinterpret_cast<const char*>(bytes.data()), bytes.size());
}

geometry::SimplicialComplex buildSheet(const Sheet& sheet)
{
    using namespace constitution;
    using namespace geometry;
    validateSurface(sheet.rest, sheet.triangles);
    const auto count = sheet.rest.size() / 3;
    vector<Vector3> vertices;
    vector<Vector3i> indices;
    vertices.reserve(count);
    indices.reserve(sheet.triangles.size()/3);
    for(std::size_t i = 0; i < sheet.rest.size(); i += 3)
    {
        Vector3 point(sheet.rest[i], sheet.rest[i+1], sheet.rest[i+2]);
        if(!point.allFinite()) throw std::invalid_argument("Non-finite rest point");
        vertices.push_back(point);
    }
    for(std::size_t i = 0; i < sheet.triangles.size(); i += 3)
    {
        const auto* t = &sheet.triangles[i];
        indices.emplace_back(t[0], t[1], t[2]);
    }
    auto mesh = trimesh(vertices, indices);
    label_surface(mesh);
    StrainLimitingBaraffWitkinShell membrane;
    membrane.apply_to(mesh, ElasticModuli2D::youngs_poisson(sheet.stretch, 0.3),
                      ElasticModuli2D::youngs_poisson(sheet.shear, 0.3),
                      sheet.density, sheet.radius, 100.0);
    DiscreteShellBending().apply_to(mesh, sheet.bending);
    auto fixed = mesh.vertices().find<IndexT>(builtin::is_fixed);
    if(!fixed) throw std::runtime_error("Missing fixed-vertex attribute");
    auto flags = view(*fixed);
    for(auto index : sheet.fixed)
    {
        if(index >= count) throw std::invalid_argument("Invalid fixed vertex");
        flags[index] = 1;
    }
    return mesh;
}

Json configuration(double dt, const Environment& environment)
{
    auto cfg = core::Scene::default_config();
    cfg["dt"] = dt;
    cfg["gravity"] = Vector3{0, environment.gravityY, 0};
    cfg["contact"]["enable"] = true;
    cfg["contact"]["d_hat"] = 0.0005;
    cfg["contact"]["eps_velocity"] = 0.005;
    cfg["contact"]["constitution"] = "ipc";
    cfg["newton"]["max_iter"] = 100;
    cfg["newton"]["semi_implicit"]["enable"] = 0;
    cfg["newton"]["velocity_tol"] = environment.velocityTolerance;
    cfg["newton"]["min_iter"] = environment.minimumIterations;
    cfg["linear_system"]["tol_rate"] = environment.linearTolerance;
    cfg["line_search"]["max_iter"] = 16;
    cfg["linear_system"]["fem_preconditioner"] =
        environment.preconditioner == Preconditioner::mas ? "mas" : "diag";
    cfg["extras"]["strict_mode"]["enable"] = 1;
    return cfg;
}

template<typename Slot>
void readPoints(const Slot& slot, Positions& xyz)
{
    auto p = slot->geometry().positions().view();
    if(p.size() * 3 != xyz.size()) throw std::runtime_error("Surface vertex count changed");
    for(std::size_t j = 0; j < p.size(); ++j)
    {
        if(!p[j].allFinite()) throw std::runtime_error("Invalid physical position");
        for(int k = 0; k < 3; ++k) xyz[3*j+k] = static_cast<float>(p[j][k]);
    }
}

void checkState(core::World& world, core::Engine& engine, int index)
{
    if(!world.is_valid() || engine.status().has_error() || world.frame() != index)
        throw std::runtime_error("Invalid CUDA world at step " + std::to_string(index) + " " +
                                 engine.status().to_json().dump() +
                                 (index == 0 ? " Check engine.log for initialization details." : ""));
}
}

Runtime simulate(const fs::path& modules, const fs::path& workspace,
              const Sheet& sheet, double dt, int steps, const OnStep& onStep,
              const Checkpoint& cancel, const std::vector<Body>& bodies, const Drive& drive,
              const Environment& environment)
{
    using Clock = std::chrono::steady_clock;
    const auto setup = Clock::now();
    Runtime timing;
    if(!std::isfinite(dt) || dt <= 0 || steps < 1)
        throw std::invalid_argument("Invalid timestep or step count");
    for(double parameter : {sheet.stretch, sheet.shear, sheet.bending, sheet.density, sheet.radius})
        if(!std::isfinite(parameter) || parameter <= 0)
            throw std::invalid_argument("Invalid sheet material parameter");
    if(!(environment.velocityTolerance > 0) || !std::isfinite(environment.velocityTolerance)
       || !(environment.linearTolerance > 0 && environment.linearTolerance < 1)
       || environment.minimumIterations < 0 || environment.minimumIterations > 100)
        throw std::invalid_argument("Invalid convergence settings");
    if(environment.preconditioner != Preconditioner::diagonal && environment.preconditioner != Preconditioner::mas)
        throw std::invalid_argument("Unsupported FEM preconditioner");
    if(!std::isfinite(environment.gravityY)) throw std::invalid_argument("Invalid gravity");
    for(const auto& body : bodies)
        if(!std::isfinite(body.friction) || body.friction < 0)
            throw std::invalid_argument("Invalid contact friction");
    fs::create_directories(workspace);
    auto options = uipc::default_config();
    options["module_dir"] = pathText(modules);
    uipc::init(options);
    Logger::current_logger().set_level(spdlog::level::info);
    auto config = core::Engine::default_config();
    config["extras"]["gui"]["enable"] = false;
    core::Engine engine("cuda", pathText(workspace), config);
    Logger::current_logger().set_level(spdlog::level::warn);
    core::World world(engine);
    core::Scene scene(configuration(dt, environment));
    constexpr double resistance = 1e8;
    auto& contacts = scene.contact_tabular();
    contacts.default_model(defaultFriction, resistance);
    // Keep the original all-default table for legacy settings. A disabled
    // diagonal must not disable cloth-to-collider or collider-to-collider pairs.
    auto fabric = environment.selfContact ? contacts.default_element() : contacts.create("fabric");
    if(!environment.selfContact)
        contacts.insert(fabric, fabric, defaultFriction, resistance, false);
    auto mesh = buildSheet(sheet);
    fabric.apply_to(mesh);
    DriveField goals;
    int drivenStep = -1;
    if(drive)
    {
        if(!std::isfinite(sheet.driveFrequency) || sheet.driveFrequency <= 0)
            throw std::invalid_argument("Invalid soft target frequency");
        goals.resize(sheet.rest.size() / 3);
        constitution::SoftPositionConstraint().apply_to(mesh, 1.0);
    }
    auto object = scene.objects().create("sheet");
    auto [slot, rest] = object->geometries().create(mesh);
    if(drive)
    {
        // uipc multiplies strength_ratio by mass without a dt factor.
        // Convert a continuous spring stiffness per unit mass to a step ratio.
        const double ratio = (sheet.driveFrequency * dt) * (sheet.driveFrequency * dt);
        scene.animator().insert(*object, [&, ratio](core::Animation::UpdateInfo& info) {
            auto sc = info.geo_slots()[0]->geometry().as<geometry::SimplicialComplex>();
            auto aim = view(*sc->vertices().find<Vector3>(builtin::aim_position));
            auto active = view(*sc->vertices().find<IndexT>(builtin::is_constrained));
            auto strength = view(*sc->vertices().find<Float>("strength_ratio"));
            for(std::size_t j = 0; j < goals.size(); ++j)
            {
                const auto& g = goals[j];
                active[j] = g.influence > 0 ? 1 : 0;
                strength[j] = ratio * g.influence;
                if(active[j]) aim[j] = Vector3{g.position[0], g.position[1], g.position[2]};
            }
            drivenStep = static_cast<int>(info.frame());
        });
    }
    std::vector<decltype(slot)> bodySlots;
    std::vector<BodyState> states(bodies.size());
    std::vector<int> applied(bodies.size(), -1);
    for(std::size_t index = 0; index < bodies.size(); ++index)
    {
        const auto& body = bodies[index];
        auto geometry = buildSheet(body.mesh);
        if(body.friction == defaultFriction)
            contacts.default_element().apply_to(geometry);
        else
        {
            auto element = contacts.create("contact_" + std::to_string(index));
            contacts.insert(fabric, element, body.friction, resistance);
            element.apply_to(geometry);
        }
        auto driver = scene.objects().create("contact_" + std::to_string(index));
        states[index].observed.resize(body.mesh.rest.size());
        states[index].target = body.mesh.rest;
        if(body.target)
        {
            if(!std::isfinite(body.strength) || body.strength <= 0 || !body.mesh.fixed.empty())
                throw std::invalid_argument("Invalid animated contact drive");
            constitution::SoftPositionConstraint().apply_to(geometry, body.strength);
            auto enabled = view(*geometry.vertices().find<IndexT>(builtin::is_constrained));
            std::fill(enabled.begin(), enabled.end(), 1);
        }
        bodySlots.push_back(driver->geometries().create(geometry).geometry);
        if(body.target)
            scene.animator().insert(*driver, [&, index](core::Animation::UpdateInfo& info) {
                auto mesh = info.geo_slots()[0]->geometry().as<geometry::SimplicialComplex>();
                auto aim = view(*mesh->vertices().find<Vector3>(builtin::aim_position));
                const auto& target = states[index].target;
                for(std::size_t j = 0; j < aim.size(); ++j)
                    aim[j] = Vector3{target[3*j], target[3*j+1], target[3*j+2]};
                applied[index] = static_cast<int>(info.frame());
            });
    }
    if(cancel) cancel();
    world.init(scene);
    world.sync();
    checkState(world, engine, 0);
    timing.setup = std::chrono::duration<double>(Clock::now()-setup).count();
    Positions xyz(sheet.rest.size());
    for(int i = 1; i <= steps; ++i)
    {
        if(cancel) cancel();
        for(std::size_t j = 0; j < bodies.size(); ++j)
        {
            if(!bodies[j].target) continue;
            auto& target = states[j].target;
            target = bodies[j].target(i);
            if(target.size() != states[j].observed.size() ||
               !std::all_of(target.begin(), target.end(), [](float v) { return std::isfinite(v); }))
                throw std::invalid_argument("Invalid animated contact target at step " + std::to_string(i));
        }
        if(drive)
        {
            std::fill(goals.begin(), goals.end(), Goal{});
            drive(i, goals);
            if(goals.size() != sheet.rest.size() / 3)
                throw std::invalid_argument("Drive changed the number of sheet points");
            for(auto id : sheet.fixed) goals[id] = Goal{};
        }
        auto start = Clock::now();
        world.advance();
        world.sync();
        world.retrieve();
        const double elapsed = std::chrono::duration<double>(Clock::now() - start).count();
        timing.advance += elapsed;
        checkState(world, engine, i);
        auto stats = engine.frame_stats();
        if(stats.at("backend") != "cuda" || stats.at("frame") != i
            || !stats.at("completed").get<bool>() || !stats.at("converged").get<bool>()
            || stats.at("hit_newton_limit").get<bool>() || stats.at("hit_line_search_limit").get<bool>())
            throw std::runtime_error("CUDA convergence failure: " + stats.dump());
        if(drive && drivenStep != i)
            throw std::runtime_error("Sheet targets were not applied on this step.");
        readPoints(slot, xyz);
        for(std::size_t j = 0; j < bodies.size(); ++j)
        {
            if(bodies[j].target && applied[j] != i)
                throw std::runtime_error("Animated contact target was not applied on this step.");
            readPoints(bodySlots[j], states[j].observed);
        }
        onStep(Step{i, stats.at("newton_iterations").get<int>(), elapsed, states, goals}, xyz);
    }
    return timing;
}
}

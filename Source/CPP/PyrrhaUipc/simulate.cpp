#include "simulate.h"
#include "prestress.h"
#include <pyrrha/sag_support.h>
#include "startup.h"
#include "contact_loads.h"
#ifdef PYRRHA_CLOTH_STUDY
#include "contact_observer.h"
#endif

#include <uipc/core.h>
#ifdef PYRRHA_CLOTH_STUDY
#include <uipc/core/contact_system_feature.h>
#endif
#include <uipc/geometry.h>
#include <uipc/geometry/utils/mesh_partition.h>
#include <uipc/geometry/utils/compute_vertex_volume.h>
#include <uipc/constitution/strain_limiting_baraff_witkin.h>
#include <uipc/constitution/discrete_shell_bending.h>
#include <uipc/common/logger.h>
#include <uipc/constitution/soft_position_constraint.h>
#include <uipc/constitution/soft_vertex_stitch.h>
#include <uipc/constitution/finite_element_external_force.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <future>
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

// The two panels share one contact surface. The SDK builds an edge list in
// topological order, so only the triangle and vertex blocks have known offsets.
void applySecondMaterial(geometry::SimplicialComplex& mesh, const Sheet& sheet)
{
    using namespace geometry;
    const auto& b = *sheet.secondMaterial;
    Physics p;
    p.secondMaterial = b;
    p.stitches = sheet.stitches;
    p.validateBlocks(sheet.triangles);
    if(!b.vertexBase || b.vertexBase >= mesh.vertices().size() || !b.faceBase)
        throw std::invalid_argument("Invalid material boundary");
    for(auto value : {b.thickness, b.arealDensity, b.stretch, b.shear, b.bending, b.arealDensity / b.thickness})
        if(!std::isfinite(value) || value <= 0)
            throw std::invalid_argument("Invalid second material parameter");

    auto radius = mesh.vertices().find<Float>(builtin::thickness);
    auto stretch = mesh.triangles().find<Float>("lambda");
    auto shear = mesh.triangles().find<Float>("mu");
    auto bend = mesh.edges().find<Float>("bending_stiffness");
    if(!radius || !stretch || !shear || !bend)
        throw std::runtime_error("SDK lacks regional shell attributes");

    auto offsets = view(*radius);
    std::fill(offsets.begin() + b.vertexBase, offsets.end(), .5 * b.thickness);
    compute_vertex_volume(mesh);
    auto density = view(*mesh.vertices().create<Float>(builtin::mass_density, sheet.density));
    std::fill(density.begin(), density.begin() + b.vertexBase, sheet.density);
    std::fill(density.begin() + b.vertexBase, density.end(), b.arealDensity / b.thickness);

    // Same full-thickness and effective shear convention as the uniform
    // StrainLimitingBaraffWitkinShell constructor above the bending model.
    const auto axial = constitution::ElasticModuli2D::youngs_poisson(b.stretch, .3);
    const auto transverse = constitution::ElasticModuli2D::youngs_poisson(b.shear, .3);
    auto normal = view(*stretch);
    auto tangent = view(*shear);
    std::fill(normal.begin() + b.faceBase, normal.end(), (axial.lambda() + 2 * axial.mu()) * b.thickness);
    std::fill(tangent.begin() + b.faceBase, tangent.end(), transverse.mu());
    const auto edges = mesh.edges().topo().view();
    auto stiffness = view(*bend);
    for(std::size_t i = 0; i < edges.size(); ++i)
        if(static_cast<std::size_t>(edges[i][0]) >= b.vertexBase)
            stiffness[i] = b.bending;
}

geometry::SimplicialComplex buildSheet(const Sheet& sheet, double strainRate = 100.0)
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
                      sheet.density, sheet.radius, strainRate);
    DiscreteShellBending().apply_to(mesh, sheet.bending);
    if(sheet.secondMaterial) applySecondMaterial(mesh, sheet);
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

// For E = k |x_j-x_i|^2 / 2, lagging the gradient adds k |delta edge|^2 / 2
// to the energy balance. Evaluate positive k at the Newton iterate instead.
// The zero-rest-length harmonic element has exactly this potential. Both
// endpoints belong to the cloth. No target, additional vertex or mass.
void implicitMembrane(core::Scene& scene, const S<geometry::SimplicialComplexSlot>& cloth,
                      Prestress& state)
{
    const auto terms = state.takeConvexTerms();
    if(terms.empty()) return;
    vector<Vector2i> pairs;
    pairs.reserve(terms.size());
    for(const auto& t : terms) pairs.emplace_back(t.i,t.j);
    auto energy = constitution::SoftVertexStitch().create_geometry({cloth,cloth},pairs,1.,0.);
    auto kappa = energy.instances().find<Float>("kappa");
    if(!kappa || kappa->view().size() != terms.size())
        throw std::runtime_error("Sag-free: missing harmonic coefficients");
    auto weights = geometry::view(*kappa);
    for(std::size_t i = 0; i < terms.size(); ++i) weights[i] = terms[i].weight;
    scene.objects().create("membrane_prestress")->geometries().create(energy);
}

// One geometry for all seams. Keep cloth contact intact and express the
// free thread length in metres. Only the initial separation is pose-dependent.
void addStitches(core::Scene& scene, const S<geometry::SimplicialComplexSlot>& cloth,
                 const Sheet& sheet, bool selfContact)
{
    vector<Vector2i> pairs;
    std::vector<std::vector<StitchLink>> links;
    for(const auto& s : sheet.stitches)
    {
        s.validate(static_cast<std::uint32_t>(sheet.rest.size() / 3));
        if(!s.peer.empty()) throw std::invalid_argument("Unresolved stitch peer");
        for(const auto& link : links.emplace_back(s.links())) pairs.emplace_back(link.point, link.edge0);
    }
    auto energy = constitution::SoftVertexStitch().create_geometry({cloth, cloth}, pairs, 1., 0.);
    auto weights = geometry::view(*energy.instances().find<Float>("kappa"));
    auto lengths = geometry::view(*energy.instances().find<Float>("rest_length"));
    auto times = geometry::view(*energy.instances().create<Vector4>("pyrrha/stitch", Vector4::Zero()));
    auto edges = geometry::view(*energy.instances().create<Vector2>("pyrrha/edge", Vector2::Zero()));
    const Float steps = sheet.stitchSubsteps;
    auto radius = [&](std::uint32_t v) {
        return sheet.secondMaterial && v >= sheet.secondMaterial->vertexBase
                   ? .5 * sheet.secondMaterial->thickness : sheet.radius;
    };
    auto point = [&](std::size_t v) {
        const auto p = &sheet.rest[3 * v];
        return Vector3{p[0], p[1], p[2]};
    };
    std::size_t index = 0;
    for(std::size_t j = 0; j < links.size(); ++j)
    {
        const auto& s = sheet.stitches[j];
        for(const auto& link : links[j])
        {
            const Float minimum = selfContact ? radius(link.point) + radius(link.edge0) : 0;
            const Float length = std::max<Float>(minimum, s.gap);
            const Vector3 edge = (1 - link.mix) * point(link.edge0) + link.mix * point(link.edge1);
            const Float initial = (point(link.point) - edge).norm();
            weights[index] = s.stiffness;
            lengths[index] = length;
            times[index] = Vector4{link.start * steps, s.closeFrames * steps, s.release() * steps,
                                   std::max(length, initial)};
            edges[index] = Vector2{static_cast<Float>(link.edge1), link.mix};
            ++index;
        }
    }
    scene.objects().create("cloth_stitches")->geometries().create(energy);
}

Json configuration(double dt, const Environment& environment)
{
    auto cfg = core::Scene::default_config();
    cfg["dt"] = dt;
    cfg["gravity"] = Vector3{0, environment.gravityY, 0};
    cfg["contact"]["enable"] = true;
    cfg["contact"]["d_hat"] = activationDistance;
#ifdef PYRRHA_CLOTH_STUDY
    cfg["contact"]["eps_velocity"] = environment.frictionVelocity;
#else
    cfg["contact"]["eps_velocity"] = 0.005;
#endif
    cfg["contact"]["constitution"] = "ipc";
    cfg["newton"]["max_iter"] = environment.maximumIterations;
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

void checkState(core::World& world, core::Engine& engine, int index, int limit)
{
    if(!world.is_valid() || engine.status().has_error() || world.frame() != index)
        throw std::runtime_error("Invalid CUDA world at step " + std::to_string(index) +
                                 " (Newton limit " + std::to_string(limit) + ") " +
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
#ifdef PYRRHA_CLOTH_STUDY
    if(!(environment.contactResistance > 0) || !std::isfinite(environment.contactResistance))
        throw std::invalid_argument("Expected finite positive contact resistance");
    if(!(environment.frictionVelocity > 0) || !std::isfinite(environment.frictionVelocity))
        throw std::invalid_argument("Expected a finite positive friction velocity in m/s");
#endif
    if(!(environment.velocityTolerance > 0) || !std::isfinite(environment.velocityTolerance)
       || !(environment.linearTolerance > 0 && environment.linearTolerance < 1)
       || environment.minimumIterations < 0 || environment.maximumIterations <= 0
       || environment.minimumIterations > environment.maximumIterations
       || environment.maximumIterations > extendedNewtonLimit)
        throw std::invalid_argument("Invalid convergence settings");
    if(environment.preconditioner != Preconditioner::diagonal && environment.preconditioner != Preconditioner::mas)
        throw std::invalid_argument("Unsupported FEM preconditioner");
    if(!std::isfinite(environment.gravityY)) throw std::invalid_argument("Invalid gravity");
    if(sheet.secondMaterial && (!sheet.reference.empty() || environment.sagFree || !environment.selfContact))
        throw std::invalid_argument("Joint materials require the ordinary rest state and self contact");
    if(!sheet.reference.empty() && (environment.sagFree || sheet.reference.size() != sheet.rest.size()))
        throw std::invalid_argument("Expected one compatible reference surface or a sag-free fit");
    for(const auto& body : bodies)
        if(!std::isfinite(body.friction) || body.friction < 0 ||
           (body.secondFriction && (!sheet.secondMaterial || !std::isfinite(*body.secondFriction)
                                    || *body.secondFriction < 0)))
            throw std::invalid_argument("Invalid contact friction");
    fs::create_directories(workspace);
    auto options = uipc::default_config();
    options["module_dir"] = pathText(modules);
    uipc::init(options);
    sheet.plasticity.validate();
    auto mesh = buildSheet(sheet);
    std::optional<Prestress> prestress;
    if(environment.sagFree)
    {
        DriveField initial;
        if(drive)
        {
            initial.reset(sheet.rest.size()/3);
            drive(0, initial);
            if(initial.size() != sheet.rest.size()/3)
                throw std::invalid_argument("Drive changed the number of sheet points");
            initial.ignoreFixed(sheet.fixed);
        }
        // The CUDA MAS backend uses this same 16-vertex partition when
        // mesh_part is absent. Only the partitioner touches mesh during fit.
        std::future<void> partition;
        constexpr int masBlockSize = 16;
        const auto vertexCount = sheet.rest.size()/3;
        if(environment.preconditioner == Preconditioner::mas && vertexCount >= 8192)
            partition = std::async(std::launch::async,[&mesh] { geometry::mesh_partition(mesh,masBlockSize); });
        prestress = Prestress::fit(sheet, bodies, environment.gravityY, workspace.parent_path(),
                                    cancel, initial, environment.inputHash, environment.fitProgress);
        if(partition.valid())
        {
            partition.get();
            if(cancel) cancel();
            if(vertexCount >= 32768)
            {
                // Group neighboring MAS blocks into tasks of up to 2,048
                // vertices without changing any solver or output indices.
                constexpr int blocksPerTask = 2048/masBlockSize;
                auto parts = mesh.vertices().find<IndexT>("mesh_part");
                if(!parts) throw std::runtime_error("Missing MAS partition");
                std::vector<int> owners;
                owners.reserve(vertexCount);
                for(auto id : parts->view()) owners.push_back(id/blocksPerTask);
                prestress->groupForces(std::move(owners));
            }
        }
    }
    Logger::current_logger().set_level(spdlog::level::info);
    auto config = core::Engine::default_config();
    config["extras"]["gui"]["enable"] = false;
    core::Engine engine("cuda", pathText(workspace), config);
    Logger::current_logger().set_level(spdlog::level::warn);
    core::World world(engine);
    core::Scene scene(configuration(dt, environment));
#ifdef PYRRHA_CLOTH_STUDY
    const double resistance = environment.contactResistance;
#else
    constexpr double resistance = 1e8;
#endif
    auto& contacts = scene.contact_tabular();
    contacts.default_model(defaultFriction, resistance);
    // Keep the all-default table for legacy settings. When a fabric pair
    // overrides friction, do not share its row with ordinary colliders.
    const bool customFriction = std::any_of(bodies.begin(), bodies.end(), [](const Body& b) {
        return b.friction != defaultFriction || b.secondFriction.has_value();
    });
    auto fabric = environment.selfContact && !customFriction ? contacts.default_element()
                                                              : contacts.create("fabric");
    if(!environment.selfContact)
        contacts.insert(fabric, fabric, defaultFriction, resistance, false);
    fabric.apply_to(mesh);
    // One geometry and one proxy per body. The CUDA FEM backend accepts
    // per-vertex contact IDs. All vertices of an edge/face share one ID.
    std::optional<core::ContactElement> second;
    if(std::any_of(bodies.begin(), bodies.end(), [](const Body& b) { return b.secondFriction.has_value(); }))
    {
        second.emplace(contacts.create("second_fabric"));
        auto ids = geometry::view(*mesh.vertices().create<IndexT>(builtin::contact_element_id, fabric.id()));
        const auto split = ids.begin() + sheet.secondMaterial->vertexBase;
        std::fill(ids.begin(), split, fabric.id());
        std::fill(split, ids.end(), second->id());
    }
    DriveField goals;
    int drivenStep = -1;
    if(drive)
    {
        if(!std::isfinite(sheet.driveFrequency) || sheet.driveFrequency <= 0)
            throw std::invalid_argument("Invalid soft target frequency");
        goals.reset(sheet.rest.size() / 3);
        constitution::SoftPositionConstraint().apply_to(mesh, 1.0);
        if(sheet.slideCount)
        {
            auto slides = mesh["pyrrha/slide"];
            slides->resize(sheet.slideCount);
            slides->create<IndexT>("vertex", 0);
            slides->create<Vector4>("center_strength", Vector4::Zero());
            slides->create<Vector4>("normal_radius", Vector4::Zero());
            slides->create<IndexT>("one_sided", 0);
            goals.slides.reserve(sheet.slideCount);
        }
    }
    if(prestress)
        constitution::FiniteElementExternalForce().apply_to(mesh, Vector3::Zero(), true);
    // Mark only the sheet. The CUDA predictor sweeps all FEM geometry together.
    if(environment.velocityPrediction)
        mesh.meta().create<IndexT>("pyrrha/velocity_prediction", 1);
    if(sheet.plasticity.enabled())
    {
        const auto& p = sheet.plasticity;
        const double until = p.duration > 0 ? std::max(1.0, std::round(p.duration / dt)) : 0;
        mesh.meta().create<Vector4>("pyrrha/bend_plasticity",
            Vector4{p.yieldCurvature, -std::expm1(-p.rate * dt),
                    p.maxAngle * (std::acos(-1.0) / 180.0), until});
    }
    auto object = scene.objects().create("sheet");
    auto createSheet = [&] {
        if(sheet.reference.empty()) return object->geometries().create(mesh);
        // Explicit (current, rest) geometry normally changes lumped mass.
        // Override it with the same F0 volume used by the baseline and fit.
        auto volume = mesh.vertices().find<Float>(builtin::volume);
        if(!volume) throw std::runtime_error("Missing initial vertex volume");
        auto mass = view(*mesh.vertices().create<Float>("mass", 0.0));
        for(std::size_t i = 0; i < mass.size(); ++i)
            mass[i] = sheet.density * volume->view()[i];
        auto natural = sheet;
        natural.rest.swap(natural.reference);
        return object->geometries().create(mesh, buildSheet(natural));
    };
    auto [slot, rest] = createSheet();
    if(!sheet.stitches.empty())
        addStitches(scene, slot, sheet, environment.selfContact);
    if(prestress && !environment.laggedMembrane)
        implicitMembrane(scene,slot,*prestress);
    if(drive || prestress)
    {
        // uipc multiplies strength_ratio by mass without a dt factor.
        // Convert a continuous spring stiffness per unit mass to a step ratio.
        const double ratio = (sheet.driveFrequency * dt) * (sheet.driveFrequency * dt);
        scene.animator().insert(*object, [&, ratio](core::Animation::UpdateInfo& info) {
            auto sc = info.geo_slots()[0]->geometry().as<geometry::SimplicialComplex>();
            // Transport the remaining signed moments and nonpositive
            // squared-edge terms in the current material frame.
            if(prestress)
            {
                auto x = sc->positions().view();
                auto f = view(*sc->vertices().find<Vector3>("external_force"));
                prestress->forces({x.data(),x.size()}, {f.data(),f.size()});
            }
            drivenStep = static_cast<int>(info.frame());
            if(!drive) return;
            if(sheet.slideCount)
            {
                auto slides = (*sc)["pyrrha/slide"];
                auto ids = view(*slides->find<IndexT>("vertex"));
                auto centers = view(*slides->find<Vector4>("center_strength"));
                auto normals = view(*slides->find<Vector4>("normal_radius"));
                auto holds = view(*slides->find<IndexT>("one_sided"));
                for(std::size_t i = 0; i < goals.slides.size(); ++i)
                {
                    const auto& disk = goals.slides[i];
                    ids[i] = static_cast<IndexT>(disk.vertex);
                    holds[i] = disk.oneSided ? 1 : 0;
                    centers[i] = Vector4{disk.center[0], disk.center[1], disk.center[2], ratio * disk.influence};
                    normals[i] = Vector4{disk.normal[0], disk.normal[1], disk.normal[2], disk.radius};
                }
            }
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
        });
    }
    std::vector<decltype(slot)> bodySlots;
    std::vector<BodyState> states(bodies.size());
    std::vector<int> applied(bodies.size(), -1);
    for(std::size_t index = 0; index < bodies.size(); ++index)
    {
        const auto& body = bodies[index];
        // A deforming collision proxy already has a prescribed target.
        // Keep its inertia, membrane, bending, thickness and contacts.
        // Apply the versioned extension penalty only to this proxy.
        auto geometry = buildSheet(body.mesh, body.target ? environment.animatedColliderStrainRate : 100.);
        if(body.friction == defaultFriction && !body.secondFriction && body.selfContact)
            contacts.default_element().apply_to(geometry);
        else
        {
            auto element = contacts.create("contact_" + std::to_string(index));
            contacts.insert(fabric, element, body.friction, resistance);
            if(second)
                contacts.insert(*second, element, body.secondFriction.value_or(body.friction), resistance);
            if(!body.selfContact)
                contacts.insert(element, element, defaultFriction, resistance, false);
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
    const auto initializing = Clock::now();
    world.init(scene);
    timing.initialize = std::chrono::duration<double>(Clock::now()-initializing).count();
    world.sync();
    checkState(world, engine, 0, environment.maximumIterations);
    if(environment.velocityPrediction && !engine.frame_stats().value("supports_velocity_prediction", false))
        throw std::runtime_error("Velocity prediction requires the Pyrrha CUDA backend. "
                                 "Rebuild the SDK or disable velocity prediction.");
    if(sheet.plasticity.enabled() && !engine.frame_stats().value("supports_bend_plasticity", false))
        throw std::runtime_error("Bending plasticity requires the Pyrrha CUDA backend. "
                                 "Rebuild the SDK or set the flow rate to zero.");
    if(sheet.holdCount && !engine.frame_stats().value("supports_one_sided_hold", false))
        throw std::runtime_error("One-sided Hold requires an updated Pyrrha CUDA backend. Rebuild the SDK.");
    if(sheet.slideCount && !engine.frame_stats().value("supports_surface_slide", false))
        throw std::runtime_error("Surface sliding requires the Pyrrha CUDA backend. "
                                 "Rebuild the SDK or set the slide radius to zero.");
    if(!sheet.stitches.empty() && !engine.frame_stats().value("supports_timed_stitches", false))
        throw std::runtime_error("Stitching requires the Pyrrha CUDA backend. "
                                 "Rebuild the SDK or disable stitching.");
    std::optional<Startup> startup;
    std::optional<ContactLoads> reactions;
    if(environment.recordStartSteps > 0)
    {
        startup.emplace(sheet,workspace.parent_path()/"startup.csv",dt,environment.gravityY);
        if(!bodySlots.empty())
        {
            auto range = [](const auto& s) {
                const auto& g = s->geometry();
                auto id = g.meta().template find<IndexT>(builtin::global_vertex_offset);
                if(!id) throw std::runtime_error("Missing global vertex offset for IPC");
                return VertexRange{id->view()[0], static_cast<int>(g.positions().view().size())};
            };
            std::vector<VertexRange> ranges{range(slot)};
            for(const auto& body : bodySlots) ranges.push_back(range(body));
            reactions.emplace(workspace.parent_path(),std::move(ranges),dt,environment.recordStartSteps);
        }
    }
    timing.setup = std::chrono::duration<double>(Clock::now()-setup).count();
#ifdef PYRRHA_CLOTH_STUDY
    // The window includes state zero and is separate from both startup
    // diagnostics and the asynchronous verification of an earlier state.
    auto observe = [&](int step) {
        auto& window = *environment.contactWindow;
        if(step < window.first || step > window.last) return;
        const auto feature = world.features().find<core::ContactSystemFeature>();
        if(!feature) throw std::runtime_error("Missing IPC contact diagnostics");
        std::vector<ContactWindow::Block> blocks;
        auto gather = [&](const auto& s) {
            const auto& g = s->geometry();
            const auto id = g.meta().template find<IndexT>(builtin::global_vertex_offset);
            if(!id) throw std::runtime_error("Missing global vertex offset for IPC");
            const auto x = g.positions().view();
            blocks.push_back({id->view()[0], {x.data(), x.size()}});
        };
        gather(slot);
        for(const auto& b : bodySlots) gather(b);
        window.sample(step, *feature, blocks, states);
    };
    if(environment.contactWindow) observe(0);
#endif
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
            goals.reset(sheet.rest.size()/3);
            drive(i, goals);
            if(goals.size() != sheet.rest.size() / 3)
                throw std::invalid_argument("Drive changed the number of sheet points");
            if(goals.slides.size() != sheet.slideCount)
                throw std::invalid_argument("Drive changed the number of sliding targets");
            std::size_t holds = 0;
            for(const auto& disk : goals.slides)
            {
                if(disk.oneSided) ++holds;
                const auto& n = disk.normal;
                const double length2 = n[0]*n[0] + n[1]*n[1] + n[2]*n[2];
                if(disk.vertex >= goals.size() || !(std::abs(length2-1) < 1e-6) ||
                   !(disk.oneSided ? disk.radius == 0 : (disk.radius > 0 && disk.radius <= 1000)) ||
                   !(disk.influence >= 0 && disk.influence <= 1) ||
                   !std::all_of(disk.center.begin(), disk.center.end(), [](double v) { return std::isfinite(v); }))
                    throw std::invalid_argument("Invalid sliding target");
            }
            if(holds != sheet.holdCount) throw std::invalid_argument("Hold target count changed");
            goals.ignoreFixed(sheet.fixed);
        }
        auto start = Clock::now();
        world.advance();
        const auto submitted = Clock::now();
        world.sync();
        const auto synced = Clock::now();
        world.retrieve();
        const auto retrieved = Clock::now();
        const double elapsed = std::chrono::duration<double>(retrieved - start).count();
        timing.advance += elapsed;
        checkState(world, engine, i, environment.maximumIterations);
        auto stats = engine.frame_stats();
        if(stats.at("backend") != "cuda" || stats.at("frame") != i
            || !stats.at("completed").get<bool>() || !stats.at("converged").get<bool>()
            || stats.at("hit_newton_limit").get<bool>() || stats.at("hit_line_search_limit").get<bool>())
        {
            std::string detail;
            if(stats.at("hit_newton_limit").get<bool>())
                detail = " Newton Iteration Exits with Max Iteration (Newton limit " +
                         std::to_string(environment.maximumIterations) + ")";
            else if(stats.at("hit_line_search_limit").get<bool>()) detail = " Line search limit";
            throw std::runtime_error("CUDA convergence failure at step " + std::to_string(i) +
                                     detail + " " + stats.dump());
        }
        IterationStats work;
        work.linearIterations = stats.at("linear_solver_iterations").get<std::uint64_t>();
        work.lineSearchTrials = stats.at("line_search_trials").get<std::uint64_t>();
        work.advance = std::chrono::duration<double>(submitted-start).count();
        work.sync = std::chrono::duration<double>(synced-submitted).count();
        work.retrieve = std::chrono::duration<double>(retrieved-synced).count();
        timing.linearIterations += work.linearIterations;
        timing.lineSearchTrials += work.lineSearchTrials;
        if((drive || prestress) && drivenStep != i)
            throw std::runtime_error("Sheet targets were not applied on this step.");
        const auto reading = Clock::now();
        readPoints(slot, xyz);
        if(startup && i <= environment.recordStartSteps)
        {
            const auto p = slot->geometry().positions().view();
            const auto center = startup->sample(i, {p.data(),p.size()});
#ifdef PYRRHA_CLOTH_STUDY
            if(auto* observer = environment.contactObserver)
            {
                observer->accepted(i,0,{p.data(),p.size()});
                for(std::size_t b=0; b<bodySlots.size(); ++b)
                {
                    const auto points = bodySlots[b]->geometry().positions().view();
                    observer->accepted(i,static_cast<int>(b)+1,{points.data(),points.size()});
                }
            }
            if(reactions) reactions->sample(world,i,{p.data(),p.size()},center,environment.contactObserver);
#else
            if(reactions) reactions->sample(world,i,{p.data(),p.size()},center);
#endif
            if(i == environment.recordStartSteps)
            {
                reactions.reset();
                startup.reset();
            }
        }
        for(std::size_t j = 0; j < bodies.size(); ++j)
        {
            if(bodies[j].target && applied[j] != i)
                throw std::runtime_error("Animated contact target was not applied on this step.");
            readPoints(bodySlots[j], states[j].observed);
        }
#ifdef PYRRHA_CLOTH_STUDY
        if(environment.contactWindow) observe(i);
#endif
        work.readback = std::chrono::duration<double>(Clock::now()-reading).count();
        onStep(Step{i, stats.at("newton_iterations").get<int>(), elapsed, states, goals, work}, xyz);
    }
    return timing;
}
}

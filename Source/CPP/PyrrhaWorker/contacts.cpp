#include "contacts.h"
#include <pyrrha/contact_failure.h>

#include <iomanip>
#include <numeric>
#include <stdexcept>

namespace pyrrha::backend
{
Contacts::Contacts(const Job& input, const physics::Sheet& sheet, const fs::path& diagnostics,
                   const Checkpoint& cancel)
    : job(input), cloth(sheet), captureFailure(diagnostics == input.directory)
{
    const auto& p = *input.spec.physics;
    if(p.initialization != Initialization::rest && p.selfContact)
    {
        garment.emplace(SurfaceView{cloth.rest, cloth.triangles}, *job.spec.physics);
        garment->requireSelfClear();
        if(cancel) cancel();
    }
    if(!job.spec.hasMotion()) return;
    csv.exceptions(std::ios::badbit | std::ios::failbit);
    csv.open(diagnostics / "contact.csv");
    csv << "step,collider,tracking_m,tracking_vertex,proxy_margin_m,target_margin_m,"
           "cloth_face,target_face,proxy_face\n" << std::setprecision(12);
    prepare(cancel);
}

std::string Contacts::location(std::size_t index, int step) const
{
    const auto& p = *job.spec.physics;
    return "Collider " + p.colliders.at(index).id + ", step " + std::to_string(step)
        + " (frame " + std::to_string(job.spec.start + double(step)/p.substeps) + "): ";
}

Positions Contacts::target(std::size_t index, int step)
{
    if(stepIndex != step)
    {
        current = motionSample(job, step);
        stepIndex = step;
    }
    return Positions(current.begin() + offsets.at(index), current.begin() + offsets.at(index+1));
}

void Contacts::prepare(const Checkpoint& cancel)
{
    const auto& specs = job.spec.physics->colliders;
    offsets.push_back(0);
    for(const auto& c : specs) offsets.push_back(offsets.back() + 3ull*c.vertices);
    entries.resize(specs.size());
    if(!garment) garment.emplace(SurfaceView{cloth.rest, cloth.triangles}, *job.spec.physics);
    colliders.reserve(specs.size());
    std::vector<bool> moves(specs.size());
    std::vector<Positions> previous(specs.size());
    for(int step = 0; step < static_cast<int>(job.spec.motionSamples()); ++step)
    {
        if(cancel) cancel();
        for(std::size_t j = 0; j < entries.size(); ++j)
        {
            auto& mesh = entries[j].mesh;
            auto aim = target(j, step);
            if(step == 0)
            {
                mesh.rest = aim;
                mesh.triangles = job.colliderTriangles[j];
                mesh.radius = specs[j].radius;
                entries[j].strength = specs[j].strength;
                entries[j].friction = specs[j].friction;
                entries[j].secondFriction = specs[j].secondFriction;
                entries[j].selfContact = specs[j].selfContact;
                colliders.emplace_back(SurfaceView{aim, mesh.triangles});
                colliderSelfCheck(colliders.back(), specs[j]).requireClear(location(j, 0));
                const auto start = garment->minimumMargin(colliders.back(), mesh.radius);
                if(!start.clear())
                    throw std::runtime_error(location(j, 0) + "initial overlap on cloth face " +
                        std::to_string(start.closest.firstFace) + ", collider face " +
                        std::to_string(start.closest.secondFace));
            }
            else if(aim != previous[j])
            {
                moves[j] = true;
                std::optional<PinClearance> hit;
                try
                {
                    hit = garment->pinConflict(cloth.rest, previous[j], {aim, mesh.triangles}, mesh.radius);
                }
                catch(const std::exception& e) { throw std::runtime_error(location(j, step) + e.what()); }
                if(hit)
                    throw std::runtime_error(location(j, step) + "fixed vertex " +
                        std::to_string(hit->vertex) + " conflicts with moving face " +
                        std::to_string(hit->face) + " in the preceding substep. Check spacing or refine sampling.");
            }
            previous[j] = std::move(aim);
        }
    }
    for(std::size_t j = 0; j < entries.size(); ++j)
    {
        auto& body = entries[j];
        if(moves[j]) body.target = [this, j](int step) { return target(j, step); };
        else
        {
            body.mesh.fixed.resize(specs[j].vertices);
            std::iota(body.mesh.fixed.begin(), body.mesh.fixed.end(), 0u);
        }
    }
}

void Contacts::verify(int step, const Positions& fabric, const std::vector<ContactFrame>& bodies)
{
    if(bodies.size() != entries.size()) throw std::runtime_error("Missing contact results");
    if(entries.empty()) return;
    garment->refit(fabric);
    for(std::size_t i = 0; i < entries.size(); ++i)
    {
        const auto& body = bodies[i];
        const double radius = entries[i].mesh.radius;
        const auto drift = trackingError(body.observed, body.target);
        auto& collider = colliders[i];
        collider.refit(body.observed);
        const auto proxy = garment->minimumMargin(collider, radius);
        auto visible = proxy;
        if(drift.distance != 0)
        {
            collider.refit(body.target);
            visible = garment->minimumMargin(collider, radius);
        }
        csv << step << ',' << i << ',' << drift.distance << ',' << drift.vertex << ','
            << proxy.closest.distance-proxy.required << ',' << visible.closest.distance-visible.required << ','
            << visible.closest.firstFace << ',' << visible.closest.secondFace << ',' << proxy.closest.secondFace
            << std::endl;
        const ContactMeasurement measurement{drift, visible.closest, proxy.closest, visible.required, proxy.required};
        if(measurement.failed())
        {
            auto message = contactError(job, step, i, measurement);
            if(captureFailure)
                saveContactFailure(job, step, i, fabric, bodies, message);
            throw std::runtime_error(message);
        }
    }
}
}

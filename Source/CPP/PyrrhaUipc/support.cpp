#include "support.h"
#include <pyrrha/sag_support.h>

namespace pyrrha::physics
{
Support supportFor(const Sheet& sheet, const std::vector<Body>& bodies, double gravityY,
                   const Checkpoint& cancel, const DriveField& initialGoals)
{
    std::vector<SupportBody> surfaces;
    for(const auto& body : bodies)
    {
        const auto& mesh = body.mesh;
        const bool driven = body.target || mesh.fixed.size() == mesh.rest.size()/3;
        surfaces.push_back({{mesh.rest,mesh.triangles},mesh.radius,driven});
    }
    const SupportSheet fabric{{sheet.rest,sheet.triangles},sheet.fixed,sheet.radius,
                              sheet.density,gravityY,sheet.driveFrequency};
    auto report = inspectSupport(fabric,surfaces,initialGoals,cancel);
    report.requireBalanced();

    // Do not impose the estimated pressures. Pass only candidate directions
    // to the full material projection, in deterministic component order.
    Support result;
    result.mass = std::move(report.mass);
    result.components = report.parts.size();
    result.candidates = report.normals.size();
    result.reactions.assign(bodies.size(),Prestress::Point::Zero());
    result.load.reserve(report.load.size());
    result.normals.reserve(report.normals.size());
    for(const auto& f : report.load) result.load.emplace_back(f.data());
    for(const auto& c : report.normals)
        result.normals.push_back({c.vertex,c.body,Prestress::Point(c.normal.data())});
    for(const auto& part : report.parts) result.residual = std::max(result.residual,part.residual);
    return result;
}
}

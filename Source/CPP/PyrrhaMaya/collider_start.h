#pragma once

#include "nodes.h"

#include <pyrrha/clearance.h>
#include <nlohmann/json.hpp>

#include <maya/MFnDagNode.h>
#include <maya/MFnDependencyNode.h>

namespace pyrrha::maya
{
inline nlohmann::json colliderStartRow(const MObject& node, const Collider& spec,
                                       const Indices& indices, const ColliderSelfCheck& test)
{
    using Json = nlohmann::json;
    const auto shape = MPlug(node, ColliderNode::input).source().node();
    const auto status = !spec.selfContact ? "off" : !test.checked() ? "zeroRadius" :
                        test.blocked() ? "blocked" : test.borderline() ? "borderline" : "clear";
    Json row = {{"colliderId", spec.id}, {"collider", MFnDependencyNode(node).name().asUTF8()},
                {"source", MFnDagNode(shape).fullPathName().asUTF8()}, {"state", status},
                {"topologyHash", spec.topologyHash}, {"radiusMm", 1000*spec.radius}};
    if(test.checked())
    {
        row["requiredMm"] = test.band.thickness * 1000;
        row["conflicts"] = test.band.conflicts;
        row["toleranceMm"] = test.uncertainty * 1000;
    }
    if(test.band.pairs)
    {
        const auto& hit = test.band.closest;
        auto corners = [&](std::size_t f) {
            return Json::array({indices.at(3*f), indices.at(3*f+1), indices.at(3*f+2)});
        };
        row["firstFace"] = hit.firstFace;
        row["secondFace"] = hit.secondFace;
        row["firstCorners"] = corners(hit.firstFace);
        row["secondCorners"] = corners(hit.secondFace);
        row["gapMm"] = 1000*hit.distance;
        row["marginMm"] = 1000*(hit.distance-test.band.thickness);
    }
    return row;
}
}

#pragma once

#include "scene.h"
#include "sequence_mesh.h"
#include <pyrrha/bake_job.h>
#include <maya/MFnDagNode.h>
#include <algorithm>
#include <cmath>

namespace pyrrha::maya::fitScene
{
inline void require(bool ok, const char* message)
{
    if (!ok) throw std::runtime_error(message);
}

template <typename Points>
double compare(const std::vector<double>& current, const Points& expected, const char* kind)
{
    require(current.size() == expected.size(), "Pose point count changed");
    double peak = 0;
    for (std::size_t i = 0; i < current.size(); i += 3)
    {
        double squared = 0;
        for (int j = 0; j < 3; ++j)
        {
            double x = current[i + j] - expected[i + j];
            squared += x * x;
        }
        if (!(squared <= 1.e-12))
            throw std::runtime_error(std::string(kind) + " differs at vertex " + std::to_string(i / 3));
        peak = std::max(peak, squared);
    }
    return std::sqrt(peak) * 1000.;
}

inline MString pathOf(const MObject& shape)
{
    return MFnDagNode(shape).fullPathName();
}

// Check the animated receiver at bind and now using the same triangulation
// and UV extraction as the original capture, including all per-face indices.
inline SequenceFrame receiver(const Network& low, const BakeInput& snapshot, int t)
{
    SequenceFrame frame;
    frame.reference = true;
    frame.frame = t;
    const auto& ref = snapshot.mesh();
    const auto& uv = snapshot.spec().uvSet;
    auto mesh = sampleSequenceMesh(low, MObject::kNullObj, utf8(uv), false, frame);
    require(mesh.corners == ref.receiverFaces && mesh.counts.size() * 3 == ref.receiverFaces.size() &&
                std::all_of(mesh.counts.begin(), mesh.counts.end(), [](auto n) { return n == 3; }),
            "Receiver polygon order or topology changed");
    require(mesh.uvSet == uv && mesh.uv == ref.uv && mesh.uvIds == ref.uvIds, "Receiver UV layout changed");
    return frame;
}
}

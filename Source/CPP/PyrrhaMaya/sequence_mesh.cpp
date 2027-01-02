#include "sequence_mesh.h"
#include "wrap_node.h"
#include "nodes.h"
#include "mesh_utils.h"
#include "scene.h"

#include <maya/MFloatArray.h>
#include <maya/MFnMesh.h>
#include <maya/MIntArray.h>
#include <maya/MPointArray.h>

#include <algorithm>

namespace pyrrha::maya
{
namespace
{
Indices indices(const MIntArray& data)
{
    Indices result(data.length());
    for(unsigned i = 0; i < data.length(); ++i) result[i] = data[i];
    return result;
}

void readUv(const MFnMesh& mesh, MString name, SequenceMesh& result)
{
    MStatus status;
    if(!name.length()) name = mesh.currentUVSetName(&status);
    result.uvSet = name.asUTF8();
    result.uvIds.resize(result.corners.size(),UINT32_MAX);
    if(!name.length()) return;
    MFloatArray u, v;
    check(mesh.getUVs(u,v,&name),"Read the chosen UV set");
    if(u.length()!=v.length()) throw std::runtime_error("Invalid UV data.");
    if(!u.length()) return;
    result.uv.reserve(2ull*u.length());
    for(unsigned i = 0; i < u.length(); ++i)
    {
        result.uv.push_back(u[i]);
        result.uv.push_back(v[i]);
    }
    MIntArray counts, ids;
    check(mesh.getAssignedUVs(counts,ids,&name),"Read face UV indices");
    if(counts.length()!=result.counts.size()) throw std::runtime_error("Invalid UV face count.");
    unsigned j = 0;
    std::size_t offset = 0;
    for(unsigned i = 0; i < counts.length(); ++i)
    {
        auto n = result.counts[i];
        if(counts[i])
        {
            if(static_cast<unsigned>(counts[i])!=n || j+n>ids.length())
                throw std::runtime_error("Invalid UV face assignments.");
            for(unsigned k = 0; k < n; ++k)
            {
                const auto id = ids[j++];
                if(id<0 || static_cast<unsigned>(id)>=u.length())
                    throw std::runtime_error("Invalid UV index.");
                result.uvIds[offset+k] = id;
            }
        }
        offset += n;
    }
    if(j!=ids.length()) throw std::runtime_error("Unexpected UV corner count.");
}

Indices tessellation(const MFnMesh& mesh, const SequenceMesh& result)
{
    MIntArray counts, offsets;
    check(mesh.getTriangleOffsets(counts,offsets),"Read Maya triangle corners");
    if(counts.length()!=result.counts.size()) throw std::runtime_error("Invalid triangulation.");
    for(unsigned i = 0; i < counts.length(); ++i)
        if(counts[i]<=0 || counts[i]+2u!=result.counts[i])
            throw std::runtime_error("Triangulate faces with holes or invalid triangulation first.");
    return indices(offsets);
}

void matchOutput(const MObject& data, const SequenceMesh& layout,
                 const MPointArray& points, const Indices& offsets)
{
    MStatus status;
    MFnMesh upstream(data,&status);
    check(status,"Read transport geometry");
    MIntArray counts, corners;
    check(upstream.getVertices(counts,corners),"Check transport polygons");
    if(indices(counts)!=layout.counts || indices(corners)!=layout.corners ||
       tessellation(upstream,layout)!=offsets)
        throw std::runtime_error("Result topology or triangulation differs from the verified output.");
    MPointArray other;
    check(upstream.getPoints(other,MSpace::kObject),"Read transport points");
    if(other.length()!=points.length()) throw std::runtime_error("Result point count changed.");
    for(unsigned i = 0; i < points.length(); ++i)
        if(points[i]!=other[i])
            throw std::runtime_error("Result vertex "+std::to_string(i)+
                " differs from the verified output. Check downstream edits.");
}
}

SequenceMesh previewLayout(const MObject& data, Indices& offsets, bool includeUv)
{
    MStatus status;
    MFnMesh mesh(data,&status);
    check(status,"Read preview input");
    SequenceMesh result;
    result.vertices=mesh.numVertices();
    MIntArray counts,corners;
    check(mesh.getVertices(counts,corners),"Read preview faces");
    result.counts=indices(counts);
    result.corners=indices(corners);
    if(includeUv) readUv(mesh,MString(),result);
    // Simulation triangles use the stored corner order, even if a display
    // renderer would cyclically shift the three vertices.
    if(std::all_of(result.counts.begin(),result.counts.end(),[](auto n){return n==3;}))
    {
        offsets.resize(result.corners.size());
        for(std::size_t i=0;i<offsets.size();++i) offsets[i]=static_cast<std::uint32_t>(i);
    }
    else offsets=tessellation(mesh,result);
    return result;
}

SequenceMesh sampleSequenceMesh(const Network& target, const MObject& wrap, const MString& uvSet,
                                bool objectSpace, SequenceFrame& sample, bool includeUv, const MPlug& approved)
{
    const auto shape = sample.reference ? target.input : target.result;
    auto data = plug(shape,"outMesh").asMObject();
    MStatus status;
    MFnMesh mesh(data,&status);
    check(status,"Read evaluated result geometry");
    SequenceMesh layout;
    MIntArray counts, vertices;
    check(mesh.getVertices(counts,vertices),"Read polygon order");
    layout.vertices = mesh.numVertices();
    layout.counts = indices(counts);
    layout.corners = indices(vertices);
    if(includeUv) readUv(mesh,uvSet,layout);
    sample.triangles = tessellation(mesh,layout);
    MPointArray points;
    check(mesh.getPoints(points,MSpace::kObject),"Read sequence points");
    if(!sample.reference)
    {
        auto upstream = wrap.isNull() ? MPlug(target.cache,Cache::output) : MPlug(wrap,WrapNode::output);
        if(!approved.isNull()) upstream = approved;
        matchOutput(upstream.asMObject(),layout,points,sample.triangles);
    }
    const auto matrix = worldMatrix(plug(target.parent,"worldMatrix").elementByLogicalIndex(0));
    for(unsigned i = 0; i < 4; ++i)
        for(unsigned j = 0; j < 4; ++j)
            sample.objectToWorld[i*4+j] = matrix[i][j]*(i==3 && j<3 ? 0.01 : 1.0);
    sample.xyz.resize(3ull*points.length());
    for(unsigned i = 0; i < points.length(); ++i)
    {
        const auto point = objectSpace ? points[i] : points[i]*matrix;
        for(unsigned k = 0; k<3; ++k) sample.xyz[3*i+k] = point[k]*0.01;
    }
    return layout;
}
}

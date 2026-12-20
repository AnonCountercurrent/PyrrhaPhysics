#pragma once

#include <maya/MDagPath.h>
#include <maya/MFnDependencyNode.h>
#include <maya/MGlobal.h>
#include <maya/MPlug.h>
#include <maya/MPlugArray.h>
#include <maya/MSelectionList.h>
#include <maya/MString.h>

#include <stdexcept>
#include <string>

namespace pyrrha::maya
{
MDagPath selectedMesh();

inline void check(MStatus status, const char* context)
{
    if(!status)
        throw std::runtime_error(std::string(context) + ": " + status.errorString().asUTF8());
}

inline MString utf8(const std::string& text)
{
    MString result;
    result.setUTF8(text.c_str());
    return result;
}

inline MStatus error(const std::exception& e)
{
    MGlobal::displayError(MString("Pyrrha: ") + utf8(e.what()));
    return MS::kFailure;
}

inline MObject named(const MString& name)
{
    MSelectionList found;
    MObject obj;
    check(found.add(name), "Cannot find scene object");
    if(found.length() != 1) throw std::runtime_error("Use a unique scene object.");
    check(found.getDependNode(0, obj), "Cannot resolve object");
    return obj;
}

inline MPlug plug(const MObject& node, const char* attr)
{
    MStatus result;
    MPlug p = MFnDependencyNode(node).findPlug(attr, false, &result);
    check(result, attr);
    return p;
}

inline MObject destination(const MPlug& src, MTypeId type, const MObject& attr)
{
    MPlugArray connections;
    src.destinations(connections);
    MObject found;
    for(unsigned i = 0; i < connections.length(); ++i)
    {
        auto dst = connections[i];
        if(dst.attribute() != attr || MFnDependencyNode(dst.node()).typeId() != type)
            continue;
        if(!found.isNull()) throw std::runtime_error("Multiple matching connections.");
        found = dst.node();
    }
    return found;
}
}

#include <pyrrha/version.h>

#include <maya/MFnPlugin.h>

static_assert(MAYA_API_VERSION / 10000 == 2022, "Expected the Maya 2022 SDK");

MStatus initializePlugin(MObject object)
{
    MStatus status;
    MFnPlugin plugin(object, "PyrrhaPhysics", pyrrha::version(), "Any", &status);
    return status;
}

MStatus uninitializePlugin(MObject)
{
    return MS::kSuccess;
}

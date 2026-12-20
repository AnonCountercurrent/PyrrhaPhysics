#pragma once

#include "input.h"
#include <pyrrha/bake_job.h>

namespace pyrrha::maya
{
Network standaloneMesh(MObject object);
void* fitCommand();
MSyntax fitSyntax();
void readReceiverAxes(const MObject& shape, const BakeInput& input, PoseSample& pose);
void* checkReceiverCommand();
MSyntax checkReceiverSyntax();
void* clipCaptureCommand();
MSyntax clipCaptureSyntax();
void* clipAuditCommand();
MSyntax clipAuditSyntax();
void closeClipAudit();
void* poseCommand();
MSyntax poseSyntax();
void closePose();
}

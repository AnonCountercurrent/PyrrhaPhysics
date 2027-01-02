#pragma once

#include "input.h"
#include <pyrrha/sequence.h>

namespace pyrrha::maya
{
// Extract the evaluated mesh in the current DG context. The visible shape
// must match the verified node output, including the host's tessellation.
SequenceMesh sampleSequenceMesh(const Network& target, const MObject& wrap, const MString& uvSet,
                                bool objectSpace, SequenceFrame& sample, bool includeUv = true,
                                const MPlug& approved = MPlug());
// Use the same polygon-corner and UV numbering for a start-pose preview.
SequenceMesh previewLayout(const MObject& data, Indices& offsets, bool includeUv);
void* sequenceCommand();
MSyntax sequenceSyntax();
void closeSequence();
}

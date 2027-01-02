#pragma once

#include "input.h"

namespace pyrrha::maya
{
MSyntax createStitchSyntax();
void* createStitchCommand();
MSyntax previewStitchSyntax();
void* previewStitchCommand();

// Binding order is stable for viewport and capture. Only a peer's own
// job swaps a and b, preserving the order in which the zipper closes.
struct StitchBinding
{
    MObject first, second;
    Stitch stitch;
};

StitchBinding stitchBinding(const MObject& node);
void readStitches(Spec& spec, const Network& n);
}

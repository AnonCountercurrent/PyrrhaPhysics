#pragma once

#include "constraints.h"
#include <pyrrha/brush.h>
#include <maya/MDagPath.h>
#include <maya/MObjectHandle.h>
#include <maya/MPxToolCommand.h>

namespace pyrrha::maya
{
class BrushTarget
{
    Channel channel;
    MObjectHandle node, output;
    std::string signature;
    Indices starts;
    std::unique_ptr<BrushSurface> surface;

    Network validate(bool create);
public:
    MDagPath path;
    explicit BrushTarget(const MObject& owner);
    const BrushSurface& mesh() const { return *surface; }
    const MObject& owner() const { return channel.node; }
    bool display() const { return channel.display; }
    void requireVisible() const;
    int triangle(int polygon, int local) const;
    bool valid() const { return node.isValid() && output.isValid(); }
    std::vector<double> read() const;
    Indices selection(bool restrictToSelection);
    void updateSurface();
    void commit(MDGModifier& edit, const Stroke& stroke);
};

void addBrushFlags(MSyntax& syntax);
Brush parseBrush(const MArgParser& flags);
MSyntax brushSyntax();
void* brushCommand();
void commitToolStroke(MPxToolCommand* command, BrushTarget& target,
                      const Stroke& stroke, MArgList& journal);
void* paintContextCommand();
}

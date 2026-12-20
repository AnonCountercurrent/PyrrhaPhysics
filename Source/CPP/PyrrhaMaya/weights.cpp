#include "constraints.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MFnDoubleArrayData.h>
#include <maya/MPxCommand.h>
#include <maya/MUuid.h>

#include <cmath>

namespace pyrrha::maya
{
Channel weightChannel(const MObject& node)
{
    auto type = MFnDependencyNode(node).typeId();
    if(type == Cloth::id)
        return {node, node, Cloth::followWeights, Cloth::followTopology};
    if(type != Constraint::id)
        throw std::runtime_error("Choose a pyrCloth or pyrConstraint weight channel.");
    auto src = MPlug(node, Constraint::cloth).source();
    auto cloth = src.node();
    if(src.isNull() || MFnDependencyNode(cloth).typeId() != Cloth::id ||
       src != plug(cloth, "message") ||
       MPlug(node, Constraint::ownerId).asString() != MFnDependencyNode(cloth).uuid().asString())
        throw std::runtime_error("Repair the constraint's original cloth connection.");
    return {node, cloth, Constraint::weights, Constraint::topology};
}

MDoubleArray readWeights(const Channel& channel, const std::string& topology, unsigned count)
{
    auto signature = MPlug(channel.node, channel.topology).asString();
    auto obj = MPlug(channel.node, channel.weights).asMObject();
    if(!signature.length() && obj.isNull() && channel.followsInput())
        return MDoubleArray(count, 0.0);
    if(signature.asUTF8() != topology)
        throw std::runtime_error(channel.display ? "Display topology changed. Recreate the wrap." :
                                 channel.followsInput()
            ? "Follow topology changed. Reset the follow map and repaint."
            : "Constraint topology changed. Recreate the constraint.");
    MStatus status;
    MFnDoubleArrayData data(obj, &status);
    check(status, "Missing weight data");
    MDoubleArray values = data.array(&status);
    check(status, "Read weights");
    if(values.length() != count) throw std::runtime_error("Wrong weight map size.");
    for(unsigned i = 0; i < count; ++i)
        if(!(values[i] >= 0 && values[i] <= 1))
            throw std::runtime_error("Vertex weights must be in [0, 1].");
    return values;
}

void storeWeights(MDGModifier& edit, const Channel& channel, const std::string& hash,
                  const MDoubleArray& values)
{
    MStatus status;
    auto data = MFnDoubleArrayData().create(values, &status);
    check(status, "Build weight array");
    check(edit.newPlugValue(MPlug(channel.node, channel.weights), data), "Set weights");
    if(!channel.display)
        check(edit.newPlugValueString(MPlug(channel.node, channel.topology), utf8(hash)), "Bind weight map");
}

namespace
{
class SetWeights final : public MPxCommand
{
    MDGModifier edit;
public:
    bool isUndoable() const override { return true; }
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read weight options");
            MString name;
            double value;
            check(flags.getFlagArgument("-nd", 0, name), "Specify the weight owner");
            check(flags.getFlagArgument("-v", 0, value), "Specify a weight in [0,1]");
            if(!(value >= 0 && value <= 1)) throw std::runtime_error("Choose a weight in [0,1].");
            if(flags.isFlagSet("-all") == flags.isFlagSet("-sel"))
                throw std::runtime_error("Specify allVertices or selectedVertices.");
            auto channel = editableChannel(named(name));
            MFnDependencyNode owner(channel.node);
            if(owner.isLocked() || owner.isFromReferencedFile()
               || MPlug(channel.node, channel.weights).isLocked()
               || MPlug(channel.node, channel.topology).isLocked())
                throw std::runtime_error("Choose an editable, unlocked weight channel.");
            auto n = weightMeshes(channel);
            auto geometry = weightSurface(channel,n);
            auto count = geometry.count;
            const auto& signature = geometry.hash;
            const bool reset = flags.isFlagSet("-rst");
            if(reset && (!channel.followsInput() || !flags.isFlagSet("-all")))
                throw std::runtime_error("Reset the entire input follow map only.");
            auto values = reset ? MDoubleArray(count, value) : readWeights(channel, signature, count);
            int affected = static_cast<int>(count);
            if(flags.isFlagSet("-sel"))
            {
                auto selection = selectedVertices(n);
                if(selection.empty() || selection.back() >= count)
                    throw std::runtime_error("Select vertices from the corresponding mesh.");
                affected = static_cast<int>(selection.size());
                for(auto id : selection) values[id] = value;
            }
            else if(!reset)
            {
                for(unsigned i = 0; i < count; ++i) values[i] = value;
            }
            storeWeights(edit, channel, signature, values);
            check(redoIt(), "Set weights");
            setResult(affected);
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto status = edit.doIt();
        if(!status) edit.undoIt();
        return status;
    }
};
}

MSyntax setWeightsSyntax()
{
    MSyntax syntax;
    syntax.addFlag("-nd", "-node", MSyntax::kString);
    syntax.addFlag("-v", "-value", MSyntax::kDouble);
    syntax.addFlag("-all", "-allVertices");
    syntax.addFlag("-sel", "-selectedVertices");
    syntax.addFlag("-rst", "-resetTopology");
    return syntax;
}

void* setWeightsCommand() { return new SetWeights; }
}

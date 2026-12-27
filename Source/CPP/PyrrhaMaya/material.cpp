#include "input.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MDGModifier.h>
#include <maya/MPxCommand.h>

#include <array>
#include <cmath>

namespace pyrrha::maya
{
MObject materialFor(const MObject& cloth)
{
    auto src = MPlug(cloth, Cloth::material).source();
    if(src.isNull())
    {
        if(!MPlug(cloth, Cloth::requiresMaterial).asBool()) return MObject::kNullObj;
        throw std::runtime_error("Missing cloth material. Assign a material in Materials.");
    }
    if(MFnDependencyNode(src.node()).typeId() != Material::id || src != plug(src.node(), "message"))
        throw std::runtime_error("Invalid cloth material. Connect a pyrMaterial node.");
    return src.node();
}

namespace
{
using Values = std::array<double, 4>;

Values valuesFor(const MObject& cloth)
{
    auto mat = materialFor(cloth);
    if(mat.isNull())
        return {MPlug(cloth, Cloth::density).asDouble(), MPlug(cloth, Cloth::stretch).asDouble(),
                MPlug(cloth, Cloth::shear).asDouble(), MPlug(cloth, Cloth::bending).asDouble()};
    return {MPlug(mat, Material::density).asDouble(), MPlug(mat, Material::stretch).asDouble(),
            MPlug(mat, Material::shear).asDouble(), MPlug(mat, Material::bending).asDouble()};
}

class SetMaterial final : public MPxCommand
{
    MDGModifier edit;
    bool changed = false;

    MObject create(const Values& values, const MObject& source = MObject::kNullObj)
    {
        for(double value : values)
            if(!std::isfinite(value) || value < 1e-12)
                throw std::runtime_error("Provide valid positive material values.");
        MStatus status;
        auto mat = edit.createNode(Material::id, &status);
        check(status, "Create material");
        int i = 0;
        for(auto attr : {Material::density, Material::stretch, Material::shear, Material::bending})
            check(edit.newPlugValueDouble(MPlug(mat, attr), values[i++]), "Set material value");
        if(!source.isNull())
            for(auto attr : {Material::bendPlasticity, Material::bendYieldCurvature,
                             Material::bendMaxAngle, Material::bendFlowSeconds})
                check(edit.newPlugValueDouble(MPlug(mat, attr), MPlug(source, attr).asDouble()),
                      "Copy bending plasticity");
        return mat;
    }

public:
    bool isUndoable() const override { return changed; }

    MStatus doIt(const MArgList& args) override
    {
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(), args, &status);
            check(status, "Read material options");
            if(flags.isFlagSet("-mt") + flags.isFlagSet("-dup") + flags.isFlagSet("-val") + flags.isFlagSet("-sav") != 1)
                throw std::runtime_error("Specify exactly one of useMaterial, duplicateMaterial, saveAs or values.");
            const auto cloth = network(clothArgument(flags)).cloth;
            MFnDependencyNode fn(cloth);
            MPlug dst(cloth, Cloth::material), required(cloth, Cloth::requiresMaterial);
            if(fn.isLocked() || fn.isFromReferencedFile() || dst.isLocked() || required.isLocked())
                throw std::runtime_error("Choose an editable cloth and unlock its material link.");
            MObject mat;
            if(flags.isFlagSet("-sav"))
            {
                MString name;
                check(flags.getFlagArgument("-sav", 0, name), "Read material name");
                if(!name.length()) throw std::runtime_error("Provide a material name.");
                mat = create(valuesFor(cloth), materialFor(cloth));
                check(edit.renameNode(mat, name), "Name material copy");
                check(redoIt(), "Save material copy");
                changed = true;
                setResult(MFnDependencyNode(mat).name());
                return MS::kSuccess;
            }
            if(flags.isFlagSet("-mt"))
            {
                MString name;
                check(flags.getFlagArgument("-mt", 0, name), "Read material");
                mat = named(name);
                if(MFnDependencyNode(mat).typeId() != Material::id)
                    throw std::runtime_error("Choose a pyrMaterial node.");
            }
            else if(flags.isFlagSet("-dup")) mat = create(valuesFor(cloth), materialFor(cloth));
            else
            {
                Values values;
                for(unsigned i = 0; i < values.size(); ++i)
                    check(flags.getFlagArgument("-val", i, values[i]), "Read preset values");
                mat = create(values);
            }

            auto src = plug(mat, "message");
            auto old = dst.source();
            if(src != old)
            {
                if(!old.isNull()) check(edit.disconnect(old, dst), "Disconnect material");
                check(edit.connect(src, dst), "Assign material");
            }
            if(src != old || !required.asBool())
            {
                check(edit.newPlugValueBool(required, true), "Require material");
                check(redoIt(), "Set material");
                changed = true;
            }
            setResult(MFnDependencyNode(mat).name());
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }

    MStatus undoIt() override { return edit.undoIt(); }
    MStatus redoIt() override
    {
        auto result = edit.doIt();
        if(!result) edit.undoIt();
        return result;
    }
};
}

void readMaterial(Physics& physics, const MObject& cloth)
{
    const auto values = valuesFor(cloth);
    physics.arealDensity = values[0] * 0.001;
    physics.stretch = values[1];
    physics.shear = values[2];
    physics.bending = values[3];
    const auto mat = materialFor(cloth);
    if(!mat.isNull())
        physics.plasticity = {MPlug(mat, Material::bendPlasticity).asDouble(),
                              MPlug(mat, Material::bendYieldCurvature).asDouble(),
                              MPlug(mat, Material::bendMaxAngle).asDouble(),
                              MPlug(mat, Material::bendFlowSeconds).asDouble()};
}

MSyntax materialSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-mt", "-useMaterial", MSyntax::kString);
    syntax.addFlag("-sav", "-saveAs", MSyntax::kString);
    syntax.addFlag("-dup", "-duplicateMaterial");
    syntax.addFlag("-val", "-values", MSyntax::kDouble, MSyntax::kDouble,
                   MSyntax::kDouble, MSyntax::kDouble);
    return syntax;
}

void* materialCommand() { return new SetMaterial; }
}

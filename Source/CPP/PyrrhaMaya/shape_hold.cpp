#include "shape_hold.h"
#include "display_mesh.h"
#include "mesh_utils.h"
#include "mounted.h"
#include "nodes.h"
#include "scene.h"
#include "wrap_node.h"

#include <pyrrha/digest.h>
#include <nlohmann/json.hpp>

#include <maya/MAnimControl.h>
#include <maya/MArgList.h>
#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MDGContextGuard.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMeshData.h>
#include <maya/MFnMessageAttribute.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MFnUnitAttribute.h>
#include <maya/MIntArray.h>
#include <maya/MPoint.h>
#include <maya/MPxCommand.h>

#include <algorithm>
#include <cstring>

namespace pyrrha::maya
{
namespace
{
using Json = nlohmann::json;
using H = ShapeHold;
using W = WrapNode;

void require(bool ok, const char* message)
{
    if(!ok) throw std::runtime_error(message);
}

std::string signature(const std::string& recipe, const std::vector<int>& samples)
{
    Digest d;
    d.update(recipe.data(),recipe.size());
    d.update(samples.data(),samples.size()*sizeof(int));
    return d.finish();
}

// An Int32Array preserves the bit patterns even in ASCII Maya scenes.
int pack(float value)
{
    static_assert(sizeof(int)==sizeof(float));
    require(std::isfinite(value),"Non-finite local shape sample.");
    int bits;
    std::memcpy(&bits,&value,sizeof(bits));
    return bits;
}

float unpack(int bits)
{
    float value;
    std::memcpy(&value,&bits,sizeof(bits));
    require(std::isfinite(value),"Corrupt local shape sample.");
    return value;
}

MObject parent(const MObject& shape)
{
    require(shape.hasFn(MFn::kMesh) && !MFnDagNode(shape).isInstanced(true),
            "Use a single, uninstanced mesh.");
    return MFnDagNode(shape).parent(0);
}

MPlug matrixPlug(const MObject& node)
{
    return plug(node,"worldMatrix").elementByLogicalIndex(0);
}

WrapMesh readLocal(const MObject& shape, const MMatrix& inverse)
{
    return readWrapMesh(plug(shape,"outMesh").asMObject(),worldMatrix(matrixPlug(parent(shape)))*inverse);
}

Json registration(MObject shape)
{
    auto src = plug(shape,"message");
    auto wrap = destination(src,W::id,W::resultShape);
    auto cache = destination(src,Cache::id,Cache::resultShape);
    Json reg = Json::object();
    if(!wrap.isNull())
    {
        require(cache.isNull(),"Ambiguous shape source.");
        requireOutputLink(MPlug(wrap,W::output),shape);
        cache = MPlug(wrap,W::driver).source().node();
        require(!cache.isNull() && MFnDependencyNode(cache).typeId()==Cache::id,"Missing wrap cache.");
        auto state = MPlug(wrap,W::status).asString();
        require(state=="wrap" || state=="adjusted","No active wrap at capture time.");
        reg["wrap"] = identity(wrap);
        reg["wrapKey"] = MPlug(wrap,W::revision).asString().asUTF8();
    }
    else if(!cache.isNull()) requireOutputLink(MPlug(cache,Cache::output),shape);
    if(!cache.isNull())
    {
        require(MPlug(cache,Cache::status).asString()=="cache","No active cache at capture time.");
        reg["cache"] = identity(cache);
        reg["hash"] = MPlug(cache,Cache::checksum).asString().asUTF8();
        reg["path"] = MPlug(cache,Cache::path).asString().asUTF8();
    }
    return reg;
}

class Plan final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        try
        {
            require(args.length()==4,"Expected source, independent pose, rigid reference and settings.");
            auto source = named(args.asString(0));
            auto target = named(args.asString(1));
            auto ref = named(args.asString(2));
            const auto options = Json::parse(args.asString(3).asUTF8());
            const int pick = options.at("pick"), keep = options.at("keep"), full = options.at("full");
            const std::string mode = options.at("mode");
            require(keep<full && (mode=="shape" || mode=="delta"),"Invalid pose interval or mode.");
            const auto time = MTime(pick,MTime::uiUnit());
            if(time!=MAnimControl::currentTime())
            {
                MDGContextGuard refresh{MDGContext(MTime(pick-1.,MTime::uiUnit()))};
                plug(source,"outMesh").asMObject();
                plug(target,"outMesh").asMObject();
                matrixPlug(ref).asMObject();
            }
            MDGContextGuard guard{time==MAnimControl::currentTime() ? MDGContext::fsNormal : MDGContext(time)};
            const auto frame = rigidMatrix(ref);
            const auto inverse = frame.inverse();
            const auto a = readLocal(source,inverse);
            const auto b = readLocal(target,inverse);
            const auto topology = wrapTopology(a.view());
            require(topology==wrapTopology(b.view()) && a.xyz.size()==b.xyz.size(),
                    "Source and target must have identical indexed polygon corners.");
            const auto weights = options.at("weights").get<std::vector<double>>();
            require(weights.size()==a.xyz.size()/3,"Expected one mask weight per point.");
            std::vector<int> samples;
            samples.reserve(weights.size()*4);
            std::size_t active = 0;
            for(std::size_t i=0; i<weights.size(); ++i)
            {
                require(weights[i]>=0 && weights[i]<=1,"Invalid mask weight.");
                if(weights[i]>0) ++active;
                for(unsigned k=0; k<3; ++k)
                {
                    const auto j = 3*i+k;
                    samples.push_back(pack(mode=="delta" ? b.xyz[j]-a.xyz[j] : b.xyz[j]));
                }
                samples.push_back(pack(static_cast<float>(weights[i])));
            }
            require(active>0,"No points selected for this shape.");
            std::vector<double> matrix;
            for(unsigned i=0; i<4; ++i)
                for(unsigned j=0; j<4; ++j) matrix.push_back(frame[i][j]);
            Json info{{"version",1},{"source",identity(source)},{"parent",identity(parent(source))},
                      {"guide",identity(target)},{"reference",identity(ref)},{"matrix",matrix},
                      {"keep",keep},{"full",full},{"pick",pick},{"mode",mode},{"active",active},
                      {"topology",topology},{"upstream",registration(source)},
                      {"fps",MTime(1,MTime::kSeconds).as(MTime::uiUnit())}};
            const auto recipe = info.dump(-1,' ',true);
            const auto stamp = signature(recipe,samples);
            setResult(utf8(Json{{"recipe",recipe},{"checksum",stamp},{"samples",std::move(samples)}}.dump()));
            return MS::kSuccess;
        }
        catch(const std::exception& e) { return error(e); }
    }
};

MObject verifiedSource(const MObject& node, const MObject& attr, const std::string& id)
{
    auto source = MPlug(node,attr).source();
    require(!source.isNull() && identity(source.node())==id,"Hold input missing or replaced.");
    return source.node();
}

void verifyLinks(const MObject& node, MDataBlock& data, const Json& recipe)
{
    auto shape = verifiedSource(node,H::input,recipe.at("source"));
    auto transform = verifiedSource(node,H::parentMatrix,recipe.at("parent"));
    auto ref = verifiedSource(node,H::reference,recipe.at("reference"));
    require(parent(shape)==transform && MPlug(node,H::input).source()==plug(shape,"outMesh") &&
            MPlug(node,H::parentMatrix).source()==matrixPlug(transform) &&
            MPlug(node,H::reference).source()==matrixPlug(ref) && !MFnDagNode(ref).isInstanced(true),
            "Restore the original mesh and reference connections.");
    const auto& reg = recipe.at("upstream");
    if(reg.empty()) return;
    auto cache = verifiedSource(node,H::cacheHash,reg.at("cache"));
    require(MPlug(node,H::cacheHash).source()==MPlug(cache,Cache::checksum) &&
            MPlug(node,H::manifest).source()==MPlug(cache,Cache::path) &&
            reg.at("hash")==data.inputValue(H::cacheHash).asString().asUTF8() &&
            reg.at("path")==data.inputValue(H::manifest).asString().asUTF8(),
            "Mounted cache changed. Capture a new pose.");
    auto state = data.inputValue(H::upstream).asString();
    if(reg.contains("wrap"))
    {
        auto wrap = verifiedSource(node,H::wrapKey,reg.at("wrap"));
        require(MPlug(node,H::wrapKey).source()==MPlug(wrap,W::revision) &&
                MPlug(wrap,W::driver).source()==MPlug(cache,Cache::output) &&
                MPlug(node,H::upstream).source()==MPlug(wrap,W::status) &&
                reg.at("wrapKey")==data.inputValue(H::wrapKey).asString().asUTF8() &&
                (state=="wrap" || state=="adjusted"),"Wrap changed or unavailable. Capture a new pose.");
        requireOutputLink(MPlug(wrap,W::output),shape);
    }
    else
    {
        require(MPlug(node,H::upstream).source()==MPlug(cache,Cache::status) && state=="cache",
                "The original cache is not active.");
        requireOutputLink(MPlug(cache,Cache::output),shape);
    }
}

MObject apply(const MObject& node, MDataBlock& data, const MObject& input, double& mix)
{
    const std::string text = data.inputValue(H::recipe).asString().asUTF8();
    const auto info = Json::parse(text);
    require(info.at("version")==1,"Unknown shape recipe.");
    MStatus status;
    auto saved = data.inputValue(H::samples).data();
    MFnIntArrayData array(saved,&status);
    check(status,"Missing shape samples");
    const auto values = array.array(&status);
    check(status,"Read local shape samples");
    std::vector<int> words(values.length());
    if(!words.empty()) check(values.get(words.data()),"Copy local shape samples");
    require(signature(text,words)==data.inputValue(H::checksum).asString().asUTF8(),"Shape samples changed.");
    verifyLinks(node,data,info);
    const auto ref = requireRigid(data.inputValue(H::reference).asMatrix());
    const auto transform = checkedMatrix(data.inputValue(H::parentMatrix).asMatrix());
    const auto mesh = readWrapMesh(input,transform*ref.inverse());
    require(words.size()==mesh.xyz.size()/3*4 && info.at("topology")==wrapTopology(mesh.view()),
            "Shape topology changed. Capture the pose again.");
    const double keep=info.at("keep"), full=info.at("full");
    const double frame = data.inputValue(H::time).asTime().as(MTime::uiUnit());
    const double fps = MTime(1,MTime::kSeconds).as(MTime::uiUnit());
    require(std::abs(fps-info.at("fps").get<double>())<1e-7 && std::isfinite(frame) && keep<full,
            "Restore the original pose time settings.");
    if(frame<=keep) return input;
    const auto t = std::min(1.,(frame-keep)/(full-keep));
    const auto fade = t*t*(3.-2.*t);
    const bool delta = info.at("mode")=="delta";
    std::vector<double> weights(words.size()/4);
    Positions result(mesh.xyz.size());
    for(std::size_t i=0; i<weights.size(); ++i)
    {
        const double mask = unpack(words[4*i+3]);
        require(mask>=0 && mask<=1,"Invalid shape mask.");
        weights[i] = fade*mask;
        for(unsigned k=0; k<3; ++k)
        {
            const double target = unpack(words[4*i+k]);
            const auto j = 3*i+k;
            const auto x = mesh.xyz[j];
            result[j] = static_cast<float>(x+weights[i]*(delta ? target : target-x));
        }
    }
    const auto output = positionedMesh(input,result,ref*transform.inverse(),weights);
    mix = fade;
    return output;
}
}

MStatus ShapeHold::initialize()
{
    auto typed = [](const char* key, const char* shortName, MFnData::Type type,
                    bool stored=false, bool out=false) {
        MFnTypedAttribute attr;
        auto obj = attr.create(key,shortName,type);
        attr.setStorable(stored);
        attr.setConnectable(!stored);
        attr.setHidden(stored);
        attr.setWritable(!out);
        return obj;
    };
    input = typed("inMesh","in",MFnData::kMesh);
    MFnMatrixAttribute matrix;
    parentMatrix = matrix.create("sourceMatrix","sm");
    matrix.setStorable(false);
    reference = matrix.create("referenceMatrix","rm");
    matrix.setStorable(false);
    MFnUnitAttribute unit;
    time = unit.create("inTime","itm",MFnUnitAttribute::kTime,0.);
    unit.setStorable(false);
    MFnMessageAttribute message;
    resultShape = message.create("resultShape","rsh");
    cacheHash = typed("cacheHash","chh",MFnData::kString);
    manifest = typed("manifest","mft",MFnData::kString);
    upstream = typed("sourceStatus","ss",MFnData::kString);
    wrapKey = typed("wrapKey","wky",MFnData::kString);
    recipe = typed("recipe","rcp",MFnData::kString,true);
    samples = typed("samples","smp",MFnData::kIntArray,true);
    checksum = typed("checksum","sum",MFnData::kString,true);
    approval = typed("approval","apr",MFnData::kString,true);
    MFnNumericAttribute number;
    enabled = number.create("enabled","en",MFnNumericData::kBoolean,true);
    number.setChannelBox(true);
    number.setConnectable(false);
    mix = number.create("outMix","omx",MFnNumericData::kDouble,0.);
    number.setWritable(false);
    number.setStorable(false);
    output = typed("outMesh","out",MFnData::kMesh,false,true);
    status = typed("outStatus","ost",MFnData::kString,false,true);
    for(auto attr : {resultShape,approval,output,status,mix})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    for(auto attr : {input,parentMatrix,reference,time,cacheHash,manifest,upstream,wrapKey,
                     recipe,samples,checksum,enabled})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
        for(auto dest : {output,status,mix})
        {
            result = attributeAffects(attr,dest);
            if(!result) return result;
        }
    }
    return MS::kSuccess;
}

MStatus ShapeHold::compute(const MPlug& plug, MDataBlock& data)
{
    if(plug!=output && plug!=status && plug!=mix) return MS::kUnknownParameter;
    MString state("off");
    double weight = 0;
    MStatus read;
    auto mesh = data.inputValue(input,&read).asMesh();
    if(!read || mesh.isNull())
    {
        mesh = MFnMeshData().create(&read);
        if(!read) return read;
        state = "input: Missing source mesh.";
    }
    else if(data.inputValue(enabled).asBool())
    {
        try
        {
            mesh = apply(thisMObject(),data,mesh,weight);
            state = "hold";
        }
        catch(const std::exception& e) { state = MString("input: ")+utf8(e.what()); }
    }
    auto shape = data.outputValue(output);
    auto message = data.outputValue(status);
    auto amount = data.outputValue(mix);
    read = shape.setMObject(mesh);
    if(!read) return read;
    message.setString(state);
    amount.setDouble(weight);
    shape.setClean();
    message.setClean();
    amount.setClean();
    return MS::kSuccess;
}

void* holdPlanCommand() { return new Plan; }
}

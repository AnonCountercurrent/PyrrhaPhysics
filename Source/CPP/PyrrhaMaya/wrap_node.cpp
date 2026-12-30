#include "wrap_node.h"
#include <pyrrha/digest.h>
#include "wrap_review.h"
#include <maya/MFnEnumAttribute.h>
#include "mesh_utils.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MDataBlock.h>
#include <maya/MDataHandle.h>
#include <maya/MFnDoubleArrayData.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnIntArrayData.h>
#include <maya/MFnMatrixAttribute.h>
#include <maya/MFnMesh.h>
#include <maya/MFnMeshData.h>
#include <maya/MDoubleArray.h>
#include <maya/MIntArray.h>
#include <maya/MFnMessageAttribute.h>
#include <maya/MFnNumericAttribute.h>
#include <maya/MFnTypedAttribute.h>
#include <maya/MUuid.h>

namespace pyrrha::maya
{
WrapBinding readWrapBinding(MObject recordData, const MString& checksum,
                            const MString& source, const MString& target)
{
    MStatus status;
    MFnIntArrayData packed(recordData,&status);
    check(status,"Read wrap records");
    const auto words = packed.array(&status);
    check(status,"Read wrap word stream");
    PackedWrap storage;
    storage.words.resize(words.length());
    if(words.length()) check(words.get(storage.words.data()),"Copy wrap records");
    storage.hash = checksum.asUTF8();
    return unpackWrap(storage,source.asUTF8(),target.asUTF8());
}

WrapMesh readWrapMesh(const MObject& data, const MMatrix& matrix)
{
    MStatus status;
    MFnMesh mesh(data,&status);
    check(status,"Read wrap target");
    MIntArray counts, corners;
    check(mesh.getVertices(counts,corners),"Read wrap polygons");
    WrapMesh result;
    result.xyz = worldPoints(data,checkedMatrix(matrix));
    for(unsigned i = 0; i < counts.length(); ++i) result.counts.push_back(counts[i]);
    for(unsigned i = 0; i < corners.length(); ++i) result.corners.push_back(corners[i]);
    return result;
}

void requireIndependentTarget(const MObject& shape)
{
    if(!destination(plug(shape,"outMesh"),WrapNode::id,WrapNode::input).isNull() ||
       !destination(plug(shape,"message"),WrapNode::id,WrapNode::resultShape).isNull())
        throw std::runtime_error("This mesh already belongs to a wrap.");
}

MStatus WrapNode::initialize()
{
    MFnMessageAttribute link;
    cloth = link.create("cloth","cl");
    resultShape = link.create("resultShape","rsh");
    auto typed = [](const char* name, const char* shortName, MFnData::Type type,
                    bool stored = false, bool out = false) {
        MFnTypedAttribute attr;
        auto obj = attr.create(name,shortName,type);
        attr.setStorable(stored);
        attr.setConnectable(!stored);
        attr.setHidden(stored);
        attr.setWritable(!out);
        return obj;
    };
    driver = typed("driverMesh","dm",MFnData::kMesh);
    driverStatus = typed("driverStatus","dst",MFnData::kString);
    driverId = typed("driverClothId","dci",MFnData::kString);
    input = typed("inMesh","in",MFnData::kMesh);
    MFnMatrixAttribute transform;
    driverMatrix = transform.create("driverMatrix","dmt");
    transform.setStorable(false);
    matrix = transform.create("targetMatrix","tmt");
    transform.setStorable(false);
    ownerId = typed("boundClothId","bci",MFnData::kString,true);
    targetId = typed("boundTargetId","bti",MFnData::kString,true);
    resultId = typed("boundResultId","bri",MFnData::kString,true);
    cacheId = typed("boundCacheId","bca",MFnData::kString,true);
    sourceParent = typed("driverParentId","dpi",MFnData::kString,true);
    targetParent = typed("targetParentId","tpi",MFnData::kString,true);
    sourceTopology = typed("sourceTopology","stp",MFnData::kString,true);
    targetTopology = typed("targetTopology","ttp",MFnData::kString,true);
    checksum = typed("bindingHash","bhs",MFnData::kString,true);
    records = typed("bindingData","bda",MFnData::kIntArray,true);
    weights = typed("weights","wts",MFnData::kDoubleArray,true);
    direction = typed("bindDirection","bdi",MFnData::kString,true);
    method = typed("bindMethod","bme",MFnData::kString,true);
    MFnNumericAttribute number;
    bindFrame = number.create("bindFrame","bf",MFnNumericData::kInt,1);
    number.setConnectable(false);
    distance = number.create("maxDistanceMm","mdm",MFnNumericData::kDouble,30);
    number.setConnectable(false);
    ambiguity = number.create("ambiguityMm","amm",MFnNumericData::kDouble,0.5);
    number.setConnectable(false);
    enabled = number.create("enabled","en",MFnNumericData::kBoolean,true);
    number.setChannelBox(true);
    envelope = number.create("envelope","env",MFnNumericData::kDouble,1.0);
    number.setMin(0.0);
    number.setMax(1.0);
    number.setKeyable(true);
    MFnEnumAttribute mode;
    contactMode = mode.create("contactMode","cmo",0);
    mode.addField("Off",0);
    mode.addField("Inspect",1);
    mode.addField("Correct",2);
    mode.setConnectable(false);
    mode.setHidden(true);
    bodyList = typed("inspectionSurfaces","insf",MFnData::kString,true);
    MFnTypedAttribute surfaces;
    bodyMesh = surfaces.create("obstacleMesh","obm",MFnData::kMesh);
    surfaces.setArray(true);
    surfaces.setStorable(false);
    bodyMatrix = transform.create("obstacleMatrix","obt");
    transform.setArray(true);
    transform.setStorable(false);
    clearance = number.create("contactGapMm","cgm",MFnNumericData::kDouble,1.0);
    number.setConnectable(false);
    number.setHidden(true);
    limit = number.create("correctionLimitMm","clm",MFnNumericData::kDouble,0.0);
    number.setConnectable(false);
    number.setHidden(true);
    contactState = typed("outContact","oct",MFnData::kString,false,true);
    contactReport = typed("outContactReport","ocr",MFnData::kString,false,true);
    output = typed("outMesh","out",MFnData::kMesh,false,true);
    revision = typed("outBindingKey","obk",MFnData::kString,false,true);
    rawOutput = typed("outRawMesh","orm",MFnData::kMesh,false,true);
    MFnTypedAttribute raw(rawOutput);
    raw.setHidden(true);
    raw.setConnectable(false);
    status = typed("outStatus","ost",MFnData::kString,false,true);
    const std::initializer_list<MObject> inputs = {
        driver,driverMatrix,driverStatus,driverId,input,matrix,ownerId,targetId,resultId,cacheId,
        sourceParent,targetParent,sourceTopology,targetTopology,records,checksum,weights,enabled,envelope,
        contactMode,bodyList,bodyMesh,bodyMatrix,clearance,limit};
    for(auto attr : {cloth,resultShape,bindFrame,distance,ambiguity,direction,method,output,rawOutput,revision,status,contactState,contactReport})
    {
        auto result = addAttribute(attr);
        if(!result) return result;
    }
    for(auto attr : inputs)
    {
        auto result = addAttribute(attr);
        if(!result) return result;
        for(auto dst : {output,rawOutput,revision,status,contactState,contactReport})
        {
            result = attributeAffects(attr,dst);
            if(!result) return result;
        }
    }
    return MS::kSuccess;
}

namespace
{
using W = WrapNode;

// Only inspect immediate links here. Geometry and matrix values always
// come from the data block, including non-current evaluation contexts.
void checkInputs(const MObject& node, MDataBlock& data)
{
    auto requireSource = [&](MObject attr, MObject identity) {
        auto src = MPlug(node,attr).source();
        if(src.isNull() || MFnDependencyNode(src.node()).uuid().asString() !=
                          data.inputValue(identity).asString())
            throw std::runtime_error("Missing or replaced wrap input.");
        return src;
    };
    auto cache = requireSource(W::driver,W::cacheId);
    auto source = requireSource(W::driverMatrix,W::sourceParent);
    auto matrix = requireSource(W::matrix,W::targetParent);
    auto target = requireSource(W::input,W::targetId);
    auto cloth = requireSource(W::cloth,W::ownerId);
    if(cache.attribute()!=Cache::output ||
       MPlug(node,W::driverId).source()!=MPlug(cache.node(),Cache::identity) ||
       MPlug(node,W::driverStatus).source()!=MPlug(cache.node(),Cache::status) ||
       cloth!=MPlug(cache.node(),Cache::cloth).source() ||
       data.inputValue(W::driverId).asString()!=data.inputValue(W::ownerId).asString() ||
       source!=plug(source.node(),"worldMatrix").elementByLogicalIndex(0) ||
       matrix!=plug(matrix.node(),"worldMatrix").elementByLogicalIndex(0) ||
       target!=plug(target.node(),"outMesh") ||
       MFnDagNode(target.node()).parent(0)!=matrix.node() ||
       MFnDagNode(target.node()).isInstanced(true) || MFnDagNode(source.node()).isInstanced(true))
        throw std::runtime_error("Repair the original wrap connections.");
}

MObject evaluate(const MObject& node, MDataBlock& data, const MObject& mesh, WrapReview& review, MObject& raw, MString& version)
{
    if(data.inputValue(W::driverStatus).asString()!="cache")
        throw std::runtime_error("No active driver cache on this frame.");
    checkInputs(node,data);
    auto driver = data.inputValue(W::driver).asMesh();
    auto transform = checkedMatrix(data.inputValue(W::matrix).asMatrix());
    auto target = readWrapMesh(mesh,transform);
    std::uint32_t count;
    auto triangles = meshIndices(driver,count);
    auto source = worldPoints(driver,checkedMatrix(data.inputValue(W::driverMatrix).asMatrix()));

    MStatus status;
    auto binding = readWrapBinding(data.inputValue(W::records).data(),data.inputValue(W::checksum).asString(),
                                   data.inputValue(W::sourceTopology).asString(),
                                   data.inputValue(W::targetTopology).asString());

    auto weightData = data.inputValue(W::weights).data();
    MFnDoubleArrayData influence(weightData,&status);
    check(status,"Read wrap weights");
    const auto values = influence.array(&status);
    check(status,"Read wrap weight array");
    if(values.length()!=binding.points.size()) throw std::runtime_error("Wrong wrap weight count.");
    std::vector<double> weights(values.length());
    check(values.get(weights.data()),"Copy wrap weights");
    // Static transport settings, separate from the animated input and envelope.
    Digest key;
    for(auto field : {W::checksum,W::bodyList})
    {
        const std::string text = data.inputValue(field).asString().asUTF8();
        key.update(text.data(),text.size());
    }
    const double settings[] = {double(data.inputValue(W::contactMode).asShort()),
                               data.inputValue(W::clearance).asDouble(),data.inputValue(W::limit).asDouble()};
    key.update(settings,sizeof(settings));
    key.update(weights.data(),weights.size()*sizeof(double));
    version = utf8(key.finish());
    const auto strength = data.inputValue(W::envelope).asDouble();
    auto result = evaluateWrap(binding,{source,triangles},target.view(),weights,strength);
    raw = strength==0 ? mesh : positionedMesh(mesh,result,transform.inverse(),weights);
    return reviewWrap(node,data,raw,transform,weights,strength,review);
}
}

MStatus WrapNode::compute(const MPlug& plug, MDataBlock& data)
{
    if(plug!=output && plug!=rawOutput && plug!=revision && plug!=status && plug!=contactState && plug!=contactReport)
        return MS::kUnknownParameter;
    WrapReview review;
    MStatus read;
    auto mesh = data.inputValue(input,&read).asMesh();
    MObject raw;
    MString version;
    MString state("input");
    if(!read || mesh.isNull())
    {
        mesh = MFnMeshData().create(&read);
        if(!read) return read;
        state = "input: Missing wrap target.";
    }
    else if(data.inputValue(enabled).asBool())
    {
        try
        {
            mesh = evaluate(thisMObject(),data,mesh,review,raw,version);
            state = review.state=="adjusted" ? "adjusted" : "wrap";
        }
        catch(const std::exception& e)
        {
            state = MString("input: ") + utf8(e.what());
        }
    }
    auto key = data.outputValue(revision);
    key.setString(version);
    key.setClean();
    auto original = data.outputValue(rawOutput);
    read = original.setMObject(raw.isNull() ? mesh : raw);
    if(!read) return read;
    original.setClean();
    auto geometry = data.outputValue(output);
    auto message = data.outputValue(status);
    read = geometry.setMObject(mesh);
    if(!read) return read;
    message.setString(state);
    geometry.setClean();
    message.setClean();
    auto contact = data.outputValue(contactState);
    auto report = data.outputValue(contactReport);
    contact.setString(review.state);
    report.setString(review.report);
    contact.setClean();
    report.setClean();
    return MS::kSuccess;
}
}

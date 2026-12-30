#include "held_output.h"
#include "shape_hold.h"
#include "display_mesh.h"
#include "mesh_utils.h"
#include "mounted.h"
#include "nodes.h"
#include "wrap_node.h"
#include "sequence_watch.h"

#include <pyrrha/digest.h>
#include <nlohmann/json.hpp>
#include <maya/MFnDagNode.h>
#include <maya/MTime.h>

namespace pyrrha::maya
{
namespace
{
using H = ShapeHold;
using W = WrapNode;
using Json = nlohmann::json;
void require(bool ok, const char* why)
{
    if(!ok) throw std::runtime_error(why);
}

MMatrix matrix(MObject transform)
{
    return worldMatrix(plug(transform,"worldMatrix").elementByLogicalIndex(0));
}
}

MObject HeldOutput::source(MObject chosen)
{
    if(MFnDependencyNode(chosen).typeId()!=H::id) return chosen;
    node = chosen;
    const auto shape = MPlug(node,H::input).source().node();
    require(!shape.isNull(),"Missing original display mesh.");
    auto link = plug(shape,"message");
    auto wrap = destination(link,W::id,W::resultShape);
    if(!wrap.isNull()) return wrap;
    auto cache = destination(link,Cache::id,Cache::resultShape);
    require(!cache.isNull(),"A pose preview needs a registered cache or wrap for export.");
    auto cloth = MPlug(cache,Cache::cloth).source().node();
    require(!cloth.isNull(),"Missing original cloth.");
    return cloth;
}

std::string HeldOutput::open(const Network& target, const MObject& wrap, int first, int last)
{
    if(node.isNull()) return {};
    result = MPlug(node,H::resultShape).source().node();
    require(!result.isNull() && result.hasFn(MFn::kMesh) && !MFnDagNode(result).isInstanced(true) &&
            MPlug(node,H::resultShape).source()==plug(result,"message") &&
            MPlug(node,H::input).source()==plug(target.result,"outMesh"),
            "Restore the registered preview and original surface.");
    requireOutputLink(driver(),result);
    const std::string text = MPlug(node,H::recipe).asString().asUTF8();
    const auto config = Json::parse(text);
    auto reg = config.at("upstream");
    require(config.at("source")==identity(target.result) && reg.at("cache")==identity(target.cache) &&
            reg.value("wrap","")==(wrap.isNull() ? "" : identity(wrap)),"Different pose source.");
    approved = MPlug(node,H::approval).asString().asUTF8();
    require(!approved.empty(),"Review and approve the display preview before exporting.");
    const auto a = Json::parse(approved);
    const auto& options = a.at("options");
    const int count = options.at("count"), start = options.at("first");
    require(a.at("version")==1 && a.at("node")==identity(node) &&
            a.at("checksum")==MPlug(node,H::checksum).asString().asUTF8() &&
            count>0 && count<=4096 && start<=first && static_cast<long long>(start)+count>last &&
            a.at("keys").size()==static_cast<std::size_t>(count) &&
            !options.contains("region") && options.at("subdivisions")==1 && options.at("self")==true &&
            options.at("gapMm").get<double>()>=0 &&
            options.at("obstacles").empty()==a.at("noObstacles").get<bool>(),
            "The reviewed frames or pose differ. Review the requested range again.");
    auto resolve = [&](const std::string& name) {
        auto obj = named(utf8(name));
        require(identity(obj)==a.at("ids").at(name),"Reviewed object was replaced.");
        return obj;
    };
    require(resolve(options.at("shape"))==result &&
            resolve(options.at("reference"))==MPlug(node,H::reference).source().node() &&
            (wrap.isNull() ? options.at("wrap")=="" : resolve(options.at("wrap"))==wrap),
            "Different preview, reference or wrap.");
    for(const auto& name : options.at("obstacles")) comparisons.push_back(resolve(name));
    auto parent = MFnDagNode(result).parent(0);
    Digest proof;
    proof.update(approved.data(),approved.size());
    return Json{{"nodeId",identity(node)},{"reviewHash",proof.finish()},{"shapeHash",a.at("checksum")},
                {"resultId",identity(result)},{"parentId",identity(parent)},
                {"sourceResultId",identity(target.result)},{"sourceParentId",identity(target.parent)},
                {"mode",config.at("mode")},{"pickFrame",config.at("pick")},
                {"keepFrame",config.at("keep")},{"fullFrame",config.at("full")},
                {"active",config.at("active")},{"referenceId",config.at("reference")},
                {"comparisons",comparisons.size()},{"gapMm",options.at("gapMm")}}.dump();
}

MPlug HeldOutput::driver() const
{
    return MPlug(node,H::output);
}

void HeldOutput::watch(SequenceWatch& watch) const
{
    if(node.isNull()) return;
    watch.shape(result);
    watch.upstream(node);
    for(auto body : comparisons) watch.shape(body);
}

void HeldOutput::verify(int frame) const
{
    require(!node.isNull() && MPlug(node,H::status).asString()=="hold" &&
            MPlug(node,H::approval).asString().asUTF8()==approved &&
            std::abs(MPlug(node,H::time).asMTime().as(MTime::uiUnit())-frame)<1.e-7,
            "Preview unavailable, retimed, or changed after review.");
    const auto source = MPlug(node,H::input).source().node();
    const auto parent = MFnDagNode(result).parent(0);
    require(matrix(parent).isEquivalent(matrix(MFnDagNode(source).parent(0)),1.e-9),
            "Preview transform differs from the original parent.");
    const auto a = Json::parse(approved);
    auto settings = a.at("options");
    const int first = settings.at("first");
    verifyDisplaySample(settings.dump(),frame,a.at("keys").at(frame-first));
}
}

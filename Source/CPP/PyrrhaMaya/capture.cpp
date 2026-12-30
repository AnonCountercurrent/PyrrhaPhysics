#include "input.h"
#include "sample_grid.h"
#include "constraints.h"
#include "nodes.h"
#include "scene.h"

#include <maya/MAnimControl.h>
#include <maya/MAnimMessage.h>
#include <maya/MArgDatabase.h>
#include <maya/MCallbackIdArray.h>
#include <maya/MDGMessage.h>
#include <maya/MItDependencyNodes.h>
#include <maya/MFnDagNode.h>
#include <maya/MFnMatrixData.h>
#include <maya/MFnKeyframeDelta.h>
#include <maya/MFnMesh.h>
#include <maya/MItDependencyGraph.h>
#include <maya/MMatrix.h>
#include <maya/MNodeMessage.h>
#include <maya/MObjectArray.h>
#include <maya/MObjectHandle.h>
#include <maya/MPointArray.h>
#include <maya/MPxCommand.h>
#include <maya/MSceneMessage.h>
#include <maya/MStringArray.h>
#include <maya/MTime.h>

#include <algorithm>
#include <atomic>
#include <cmath>

namespace pyrrha::maya
{
namespace
{
Positions sampleWorld(const MObject& data, const MPlug& matrixPlug)
{
    return worldPoints(data, worldMatrix(matrixPlug));
}

// The callbacks only invalidate the snapshot. Maya evaluation and restoration
// stay on the main thread, between calls to the command.
class Session
{
    Network nodes;
    Spec spec;
    fs::path root, directory;
    MTime original;
    MSelectionList selection;
    Indices topology;
    std::vector<ContactMesh> contacts;
    std::vector<Binding> drives;
    bool follow = false;
    std::uint64_t sampleIndex = 0;
    std::unique_ptr<Capture> writer;
    std::unique_ptr<Session> peer;
    bool restore = true;
    std::uint64_t completed = 0;
    std::atomic<bool> changed{false};
    std::vector<MObjectHandle> watched;
    MCallbackIdArray callbacks;
    std::atomic<bool> advancing{false};

    void add(MCallbackId id)
    {
        if(!id) throw std::runtime_error("Cannot watch scene changes.");
        callbacks.append(id);
    }

    bool watching(const MObject& node) const
    {
        return std::any_of(watched.begin(), watched.end(),
                           [&](const MObjectHandle& h) { return h.object() == node; });
    }

    void watch(MObject node)
    {
        if(node.isNull() || node.hasFn(MFn::kTime) || watching(node)) return;
        watched.emplace_back(node);
        add(MNodeMessage::addAttributeChangedCallback(node, attributeChanged, this));
    }

    static void attributeChanged(MNodeMessage::AttributeMessage message, MPlug& edited, MPlug&, void* ptr)
    {
        auto& self = *static_cast<Session*>(ptr);
        constexpr int mask = MNodeMessage::kConnectionMade | MNodeMessage::kConnectionBroken |
                             MNodeMessage::kAttributeSet | MNodeMessage::kAttributeRemoved;
        if(!(message & mask)) return;
        auto attr = edited.attribute();
        if(!self.advancing || attr == Solver::gravity || attr == Solver::substeps
           || attr == Solver::preconditioner || attr == Solver::velocityPrediction || attr == Solver::strictConvergence
           || attr == Solver::extendNewtonLimit
           || attr == Cloth::pairCollider || attr == Cloth::pairFriction || attr == Cloth::contactPairs
           || attr == Constraint::slideRadius || attr == Constraint::surfaceOffset
           || attr == Constraint::grabStiffness
           || attr == Constraint::surfaceRecords || attr == Constraint::surfaceChecksum
           || attr == Material::bendPlasticity || attr == Material::bendYieldCurvature
           || attr == Material::bendMaxAngle || attr == Material::bendFlowSeconds
           || attr == Cloth::initialization || MFnDependencyNode(edited.node()).typeId() == StitchNode::id
           || attr == Cloth::selfContact || attr == ColliderNode::selfContact
           || attr == ColliderNode::friction || attr == ColliderNode::enabled
           || attr == ColliderNode::radius || attr == ColliderNode::strength)
            self.changed = true;
    }

    static void inputAdded(MObject&, void* ptr)
    {
        static_cast<Session*>(ptr)->changed = true;
    }

    static void disabledEdited(MNodeMessage::AttributeMessage message, MPlug& edited, MPlug&, void* ptr)
    {
        if((message & MNodeMessage::kAttributeSet) && edited.attribute() == ColliderNode::enabled)
            static_cast<Session*>(ptr)->changed = true;
    }

    void watchMembership()
    {
        add(MDGMessage::addNodeAddedCallback(inputAdded, "pyrCollider", this));
        add(MDGMessage::addNodeAddedCallback(inputAdded, StitchNode::name, this));
        // Inactive colliders have no geometry in the snapshot. Only enabling
        // one invalidates it. Active colliders are watched with their inputs.
        for(MItDependencyNodes it(MFn::kPluginDependNode); !it.isDone(); it.next())
        {
            auto node = it.thisNode();
            if(MFnDependencyNode(node).typeId() == ColliderNode::id
               && !MPlug(node, ColliderNode::enabled).asBool())
                add(MNodeMessage::addAttributeChangedCallback(node, disabledEdited, this));
        }
    }

    static void animationChanged(MObjectArray& deltas, void* ptr)
    {
        auto& self = *static_cast<Session*>(ptr);
        for(unsigned i = 0; i < deltas.length(); ++i)
            if(self.watching(MFnKeyframeDelta(deltas[i]).paramCurve())) self.changed = true;
    }

    static void leaving(void* ptr) { static_cast<Session*>(ptr)->left = true; }

    void watchInput(MObject node, const MObject& transform)
    {
        watch(node);
        for(MItDependencyGraph it(node, MFn::kInvalid, MItDependencyGraph::kUpstream,
                                  MItDependencyGraph::kDepthFirst, MItDependencyGraph::kNodeLevel);
            !it.isDone(); it.next())
            watch(it.currentItem());
        MDagPath path;
        check(MFnDagNode(transform).getPath(path), "Get transform path");
        for(; path.length(); path.pop())
        {
            auto parent = path.node();
            watch(parent);
            for(MItDependencyGraph it(parent, MFn::kAnimCurve, MItDependencyGraph::kUpstream);
                !it.isDone(); it.next())
                watch(it.currentItem());
        }
    }

    void sampleMotion()
    {
        Positions targets;
        targets.reserve(3ull * spec.motionVertices());
        for(std::size_t i = 0; i < contacts.size(); ++i)
        {
            const auto& contact = contacts[i];
            auto points = sampleCollider(contact.node, spec.physics->colliders[i], contact.topology);
            targets.insert(targets.end(), points.begin(), points.end());
        }
        writer->appendMotion(targets);
    }

    void ensureCurrent()
    {
        if(left) throw std::runtime_error("Scene changed. Capture stopped.");
        MAnimMessage::flushAnimKeyframeEditedCallbacks();
        for(const auto& handle : watched)
            if(!handle.isValid()) changed = true;
        if(changed) throw std::runtime_error("Input edited during capture. Check and submit again.");
        const auto current = settings(nodes);
        if(spec.start != current.start || spec.end != current.end || spec.clothId != current.clothId ||
           spec.fps != current.fps || projectRoot() != root)
            throw std::runtime_error("Capture settings or project changed. Submit again.");
    }

    void prepare(const std::string& id, bool compare, const MString& requested)
    {
        if(id.empty() || id.size() > 80 ||
           id.find_first_not_of("0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ_-")
                != std::string::npos)
            throw std::runtime_error("Invalid job identifier.");
        nodes = network(requested);
        root = projectRoot();
        if(!compare) directory = root / "cache/pyrrha" / id;
        spec = settings(nodes);
        spec.jobId = id;
        topology = meshIndices(inputMesh(nodes), spec.vertices);
    }

    void start(bool compare, bool physics, const Spec* other)
    {
        std::vector<Indices> surfaces;
        DriveMap map;
        if(physics)
        {
            readPhysics(spec, nodes, topology, other ? other->vertices : 0);
            for(const auto& s : spec.physics->stitches)
                if(!s.peer.empty() && (!other || s.peer != other->clothId))
                    throw std::runtime_error("Capture both stitched garments together.");
            watch(materialFor(nodes.cloth));
            contacts = readColliders(spec, nodes);
            watchMembership();
            drives = readDrives(spec, nodes, topology, map);
            MPlugArray linked;
            plug(nodes.cloth, "message").destinations(linked);
            for(unsigned i = 0; i < linked.length(); ++i)
                if(linked[i].attribute() == Constraint::cloth || linked[i].attribute() == StitchNode::clothA
                   || linked[i].attribute() == StitchNode::clothB) watch(linked[i].node());
            for(auto& binding : drives)
            {
                if(binding.node == nodes.cloth) follow = true;
                else watchInput(binding.node, binding.target.isNull() ? nodes.parent : binding.target);
            }
            for(auto& contact : contacts) surfaces.push_back(contact.topology);
        }
        spec.validate();
        original = MAnimControl::currentTime();
        check(MGlobal::getActiveSelectionList(selection), "Remember selection");
        if(compare) writer = std::make_unique<Capture>(spec, topology, surfaces, std::move(map));
        else writer = std::make_unique<Capture>(directory, spec, topology, surfaces, std::move(map));
        MAnimMessage::flushAnimKeyframeEditedCallbacks();
        add(MSceneMessage::addCallback(MSceneMessage::kBeforeNew, leaving, this));
        add(MSceneMessage::addCallback(MSceneMessage::kBeforeOpen, leaving, this));
        add(MSceneMessage::addCallback(MSceneMessage::kMayaExiting, leaving, this));
        add(MAnimMessage::addAnimKeyframeEditedCallback(animationChanged, this));
        watch(nodes.solver);
        watch(nodes.cache);
        watch(nodes.result);
        watchInput(nodes.cloth, nodes.parent);
        for(auto& contact : contacts) watchInput(contact.node, contact.parent);
    }

public:
    std::atomic<bool> left{false};

    void begin(const std::string& id, bool compare, bool physics, const MString& requested,
               const MString& other, const MString& otherId)
    {
        prepare(id, compare, requested);
        if(!other.length())
            return start(compare, physics, nullptr);

        if(!physics || (!compare && id == otherId.asUTF8()))
            throw std::runtime_error("Expected two distinct physical captures.");
        // Both counts must be known before either writer starts its input hash.
        peer = std::make_unique<Session>();
        peer->restore = false;
        peer->prepare(otherId.asUTF8(), compare, other);
        start(compare, true, &peer->spec);
        peer->start(compare, true, &spec);
        const auto& second=peer->spec;
        if(nodes.solver!=peer->nodes.solver || spec.clothId==second.clothId ||
           root!=peer->root || spec.start!=second.start || spec.end!=second.end ||
           spec.fps!=second.fps || spec.physics->substeps!=second.physics->substeps)
            throw std::runtime_error("Expected two garments under one solver.");
    }

    ~Session()
    {
        MMessage::removeCallbacks(callbacks);
        peer.reset();
        if(restore && writer && !left)
        {
            MAnimControl::setCurrentTime(original);
            MGlobal::setActiveSelectionList(selection);
        }
    }

    int sample()
    {
        ensureCurrent();
        if(completed >= spec.frames()) throw std::runtime_error("All frames already sampled.");
        if(peer) peer->ensureCurrent();
        const int subdivisions = peer || spec.hasMotion() || spec.hasDrives() ? spec.physics->substeps : 1;
        const double frame = gridFrame(spec.start, sampleIndex, subdivisions);
        advancing = true;
        if(peer) peer->advancing=true;
        auto status = MAnimControl::setCurrentTime(MTime(frame, MTime::uiUnit()));
        advancing = false;
        if(peer) peer->advancing=false;
        check(status, "Set sample time");
        ensureCurrent();
        if(peer) peer->ensureCurrent();
        // Both sets of values come from a single evaluation of this Maya time.
        collect(frame,subdivisions);
        if(peer) peer->collect(frame,subdivisions);
        return static_cast<int>(completed);
    }

    void collect(double frame,int subdivisions)
    {
        try
        {
            auto data = inputMesh(nodes);
            std::uint32_t count = 0;
            auto indices = meshIndices(data, count);
            if(count != spec.vertices || indices != topology)
                throw std::runtime_error("Triangle indices changed. Use a fixed topology.");
            if(spec.hasMotion()) sampleMotion();
            const bool frameBoundary = sampleIndex % subdivisions == 0;
            Positions points;
            if(frameBoundary || follow) points = sampleWorld(data, MPlug(nodes.cloth, Cloth::matrix));
            if(spec.hasDrives()) writer->appendDrives(sampleDrives(drives, points, topology, spec.vertices));
            if(frameBoundary)
            {
                writer->append(points);
                ++completed;
            }
            ++sampleIndex;
        }
        catch(const std::exception& e)
        {
            throw std::runtime_error("Frame " + std::to_string(frame) + ": " + e.what());
        }
    }

    void reference(const MString& text, bool second)
    {
        const std::string id = text.asUTF8();
        Session* target = second ? peer.get() : this;
        if(!target || !target->directory.empty() || id.size() != 32 ||
           id.find_first_not_of("0123456789abcdef") != std::string::npos)
            throw std::invalid_argument("Expected a reference job ID for a read-only comparison.");
        target->writer->compareTo(root / "cache/pyrrha" / id / "job.json");
    }

    MStringArray finish()
    {
        ensureCurrent();
        if(peer) peer->ensureCurrent();
        MStringArray results;
        results.append(seal());
        if(peer) results.append(peer->seal());
        return results;
    }

    MString seal()
    {
        auto job = writer->finish();
        if(directory.empty()) return utf8(writer->comparison(job.inputHash));
        return utf8((directory / "job.json").generic_u8string());
    }
};

std::unique_ptr<Session> session;

class CaptureCommand final : public MPxCommand
{
public:
    MStatus doIt(const MArgList& args) override
    {
        MStatus parsed;
        MArgDatabase flags(syntax(), args, &parsed);
        if(!parsed) return parsed;
        if(flags.isFlagSet("-b") + flags.isFlagSet("-s") + flags.isFlagSet("-f")
           + flags.isFlagSet("-a") + flags.isFlagSet("-c") != 1)
            return error(std::runtime_error("Choose one capture operation."));
        if((flags.isFlagSet("-rf") || flags.isFlagSet("-prf")) && !flags.isFlagSet("-c"))
            return error(std::runtime_error("A reference requires a read-only comparison."));
        if(session && session->left) session.reset();
        if((flags.isFlagSet("-b") || flags.isFlagSet("-c")) && session)
            return error(std::runtime_error("A capture is already running."));
        try
        {
            if(flags.isFlagSet("-b") || flags.isFlagSet("-c"))
            {
                MString id("compare");
                if(flags.isFlagSet("-b")) check(flags.getFlagArgument("-b", 0, id), "Read job ID");
                MString other, otherId("compare");
                if(flags.isFlagSet("-pr"))
                {
                    if(!flags.isFlagSet("-p") || flags.isFlagSet("-b")!=flags.isFlagSet("-pj"))
                        throw std::invalid_argument("A peer requires physics and a peerJob for writing.");
                    check(flags.getFlagArgument("-pr",0,other),"Read second garment");
                    if(!other.length()) throw std::invalid_argument("Missing second garment.");
                    if(flags.isFlagSet("-pj")) check(flags.getFlagArgument("-pj",0,otherId),"Read peer ID");
                }
                else if(flags.isFlagSet("-pj")) throw std::invalid_argument("Missing second garment.");
                session = std::make_unique<Session>();
                session->begin(id.asUTF8(), flags.isFlagSet("-c"), flags.isFlagSet("-p"),
                               clothArgument(flags), other, otherId);
                for(const auto* flag : {"-rf","-prf"})
                    if(flags.isFlagSet(flag))
                    {
                        MString value;
                        check(flags.getFlagArgument(flag,0,value),"Read reference ID");
                        session->reference(value, flag[1] == 'p');
                    }
            }
            else if(flags.isFlagSet("-a")) session.reset();
            else if(!session) throw std::runtime_error("No active capture.");
            else if(flags.isFlagSet("-s")) setResult(session->sample());
            else
            {
                auto manifest = session->finish();
                session.reset();
                if(manifest.length()==1) setResult(manifest[0]);
                else setResult(manifest);
            }
            return MS::kSuccess;
        }
        catch(const std::exception& e)
        {
            session.reset();
            return error(e);
        }
    }
};
}

void* captureCommand() { return new CaptureCommand; }
void closeCapture() { session.reset(); }

MSyntax captureSyntax()
{
    auto syntax = clothSyntax();
    syntax.addFlag("-b", "-begin", MSyntax::kString);
    syntax.addFlag("-pr", "-peer", MSyntax::kString);
    syntax.addFlag("-pj", "-peerJob", MSyntax::kString);
    syntax.addFlag("-p", "-physics");
    syntax.addFlag("-c", "-compare");
    syntax.addFlag("-rf", "-referenceJob", MSyntax::kString);
    syntax.addFlag("-prf", "-peerReferenceJob", MSyntax::kString);
    syntax.addFlag("-s", "-sample");
    syntax.addFlag("-f", "-finish");
    syntax.addFlag("-a", "-abort");
    return syntax;
}
}

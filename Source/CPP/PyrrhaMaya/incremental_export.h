#pragma once

#include "input.h"
#include "scene.h"

#include <maya/MPxCommand.h>

namespace pyrrha::maya
{
// A single owner per command. Stale tokens cannot sample, finish or
// accidentally cancel another capture.
template<class Session, bool AllowReview = false>
class IncrementalExport final : public MPxCommand
{
    inline static std::unique_ptr<Session> active;

    static void require(bool ok, const char* message)
    {
        if(!ok) throw std::runtime_error(message);
    }

public:
    static void close() { active.reset(); }

    // A separate undoable command can consume a completed inspection.
    // Ownership transfers only on a matching token.
    static std::unique_ptr<Session> take(const std::string& id)
    {
        require(active && active->token==id && !active->left(),"No matching live inspection.");
        return std::move(active);
    }

    static MSyntax baseSyntax()
    {
        MSyntax syntax;
        syntax.addFlag("-ck","-checkOnly");
        syntax.addFlag("-b","-begin",MSyntax::kString);
        syntax.addFlag("-s","-sample",MSyntax::kString);
        syntax.addFlag("-f","-finish",MSyntax::kString);
        syntax.addFlag("-a","-abort",MSyntax::kString);
        if constexpr(AllowReview) syntax.addFlag("-rv","-review",MSyntax::kString);
        return syntax;
    }

    MStatus doIt(const MArgList& args) override
    {
        bool started = false;
        try
        {
            MStatus status;
            MArgDatabase flags(syntax(),args,&status);
            check(status,"Read export options");
            const char* op = nullptr;
            for(auto flag : {"-ck","-b","-s","-f","-a"})
                if(flags.isFlagSet(flag))
                {
                    require(!op,"Choose only one export operation.");
                    op = flag;
                }
            if constexpr(AllowReview)
                if(flags.isFlagSet("-rv"))
                {
                    require(!op && flags.numberOfFlagsUsed()==1,"Specify only an inspection ID.");
                    MString id;
                    check(flags.getFlagArgument("-rv",0,id),"Supply the inspection ID");
                    if(active && active->left()) active.reset();
                    require(active && active->token==id.asUTF8(),"No matching inspection.");
                    // Retain the watches through explicit confirmation. Recheck
                    // on consumption, including edits made after this review.
                    started = true;
                    setResult(active->finish());
                    return MS::kSuccess;
                }
            require(op,"Choose checkOnly, begin, sample, finish or abort.");
            if(active && active->left()) active.reset();
            const bool preview = flags.isFlagSet("-ck");
            MString id;
            if(!preview) check(flags.getFlagArgument(op,0,id),"Supply the export ID");
            if(preview || flags.isFlagSet("-b"))
            {
                require(preview || !active,"Another export is running.");
                auto next = std::make_unique<Session>();
                setResult(next->begin(flags,preview,id));
                if(!preview) active = std::move(next);
            }
            else
            {
                if(!active && flags.isFlagSet("-a")) return MS::kSuccess;
                require(active && active->token==id.asUTF8(),"No matching export.");
                require(flags.numberOfFlagsUsed()==1,"Specify export options only when starting.");
                started = true;
                if(flags.isFlagSet("-s")) setResult(active->step());
                else
                {
                    if(flags.isFlagSet("-f")) setResult(active->finish());
                    active.reset();
                }
            }
            return MS::kSuccess;
        }
        catch(const std::exception& e)
        {
            if(started) active.reset();
            return error(e);
        }
    }
};
}

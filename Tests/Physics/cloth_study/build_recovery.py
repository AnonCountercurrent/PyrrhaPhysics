"""Compile a research replay probe that checkpoints the underlying physical world.

This targets the matching VS2022 x64 Release build and the local CUDA study DLL.
The regular simulator, production cache reader and SDK remain unchanged.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
from isolated import modify


def instrument(s):
    s = modify(s, '#include "simulate.h"', '#include "simulate.h"\n#include <fstream>')
    s = modify(s, "    fs::create_directories(workspace);", r"""    fs::create_directories(workspace);
    int cut = 0;
    bool restore = false;
    std::fstream prefix;
    if(std::ifstream request("cut.in"); request)
    {
        std::string mode, extra;
        request >> mode >> cut;
        if(!request || (request >> extra) || cut < 1 || cut >= steps || (mode != "restore" && mode != "save"))
            throw std::invalid_argument("Bad research checkpoint");
        restore = mode == "restore";
        prefix.exceptions(std::ios::badbit | std::ios::failbit);
        prefix.open("prefix.bin",std::ios::binary | (restore ? std::ios::in : std::ios::out));
        if(restore)
            fs::copy(fs::absolute("prior-engine"),workspace,fs::copy_options::recursive);
    }""")
    s = modify(s, "        auto start = Clock::now();\n        world.advance();", r"""        // Feed the prefix only to the replay writer and consume the same
        // animation / goal input stream. State comes from world.recover().
        if(restore && i <= cut)
        {
            int its = 0;
            prefix.read(reinterpret_cast<char*>(&its),sizeof(int));
            if(its < 0 || its > environment.maximumIterations)
                throw std::runtime_error("Unexpected prior iteration count");
            auto read = [&](Positions& v) {
                prefix.read(reinterpret_cast<char*>(v.data()),sizeof(float)*v.size());
                for(float x : v)
                    if(!std::isfinite(x)) throw std::runtime_error("Invalid prior sample");
            };
            read(xyz);
            for(auto& state : states) read(state.observed);
            onStep(Step{i,its,0.,states,goals,{}},xyz);
            if(i == cut)
            {
                if(prefix.peek() != std::char_traits<char>::eof()) throw std::runtime_error("Overlong prefix");
                prefix.close();
                if(!world.recover(static_cast<SizeT>(i))) throw std::runtime_error("Cannot recover world");
                world.sync();
                checkState(world,engine,i,environment.maximumIterations);
                world.retrieve();
                checkState(world,engine,i,environment.maximumIterations);
                auto compare = [](auto& slot, const Positions& expected) {
                    Positions actual(expected.size());
                    readPoints(slot,actual);
                    if(actual != expected) throw std::runtime_error("Wrong geometry at checkpoint");
                };
                compare(slot,xyz);
                for(std::size_t b=0; b<states.size(); ++b) compare(bodySlots[b],states[b].observed);
            }
            continue;
        }
        auto start = Clock::now();
        world.advance();""")
    point = '        onStep(Step{i, stats.at("newton_iterations").get<int>(), elapsed, states, goals, work}, xyz);'
    return modify(s, point, point + r"""
        if(!restore && i <= cut)
        {
            auto write = [&](const Positions& v) {
                prefix.write(reinterpret_cast<const char*>(v.data()),sizeof(float)*v.size());
            };
            int its = stats.at("newton_iterations").get<int>();
            prefix.write(reinterpret_cast<const char*>(&its),sizeof(its));
            write(xyz);
            for(const auto& state : states) write(state.observed);
            if(i == cut)
            {
                prefix.close();
                if(!world.dump()) throw std::runtime_error("Cannot dump world");
                world.sync();
                checkState(world,engine,i,environment.maximumIterations);
            }
        }""")


def build(source, physical, sdk, dest):
    dest.mkdir(parents=True)
    here = Path(__file__).resolve().parent
    cpp = source/"Source/CPP"
    (dest/"simulated.cpp").write_text(instrument((cpp/"PyrrhaUipc/simulate.cpp").read_text("utf8")), encoding="utf8")
    shutil.copyfile(here/"Restore.cmake", dest/"CMakeLists.txt")
    shutil.copyfile(source/"Tests/Physics/cloth_study/replay.cpp", dest/"replay.cpp")
    subprocess.run(["cmake", "-G", "Visual Studio 17 2022", "-A", "x64", "-S", dest, "-B", dest/"build",
                    "-Dsrc="+cpp.as_posix(), "-Dphysical="+(physical/"Release").as_posix(),
                    "-Dsdk="+sdk.as_posix()], check=True)
    subprocess.run(["cmake", "--build", dest/"build", "--config", "Release", "--parallel", "3"], check=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("source", "physical", "sdk", "dest"):
        cli.add_argument(key, type=Path)
    opts = cli.parse_args()
    build(*[p.resolve() for p in vars(opts).values()])

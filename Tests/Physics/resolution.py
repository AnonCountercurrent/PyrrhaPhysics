"""Compare preflight predictions against the raw CUDA scene sanity check."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile


def run(exe, sdk, root):
    modules = sdk/"Release/bin"
    dependencies = sdk/"vcpkg_installed/x64-windows/bin"
    env = os.environ.copy()
    toolkit = Path(env.get("CUDA_PATH", "")) / "bin"
    env["PATH"] = os.pathsep.join(map(str, [modules, dependencies, toolkit/"x64", toolkit, env["PATH"]]))
    for name in ("across", "beside", "isolated", "disabled", "tie", "clear",
                 "proxy", "proxyFixed", "proxyOff", "proxyTie", "proxyClear"):
        log = root / (name+".log")
        with log.open("xb") as stream:
            code = subprocess.call([str(exe), str(modules), str(root/name), name], env=env,
                                   stdout=stream, stderr=subprocess.STDOUT, timeout=80)
        body = log.read_text(encoding="utf8", errors="replace")
        rejection = int(name in ("across", "beside", "proxy", "proxyFixed"))
        assert "effective={} borderline={}".format(rejection, int(name in ("tie", "proxyTie"))) in body, body[-1900:]
        if rejection or name in ("tie", "proxyTie"):
            assert code==1 and "Invalid CUDA world at step 0" in body and "is too close" in body, body[-1900:]
        else:
            assert code==0, body[-1900:]
        print(name, body.splitlines()[0], "init rejected" if code else "advanced")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("exe",type=Path)
    parser.add_argument("sdk",type=Path)
    parser.add_argument("--output",type=Path)
    parser.add_argument("--project")
    flags = parser.parse_args()
    if flags.output:
        flags.output.mkdir(parents=True)
        run(flags.exe.resolve(),flags.sdk.resolve(),flags.output)
    else:
        base = Path(flags.project)/"data" if flags.project else None
        if base:
            base.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="Pyrrha local check ", dir=base) as root:
            run(flags.exe.resolve(),flags.sdk.resolve(),Path(root))

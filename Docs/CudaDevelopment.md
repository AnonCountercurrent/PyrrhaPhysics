# Optional CUDA development build

The diagnostic executable and Maya adapter remain usable without a GPU.
The optional worker runs libuipc in a separate process. This recipe uses a
local SDK build, not a redistributable package. Only the worker process receives
the SDK directories in its environment.

## Prerequisites

- Windows x64, PowerShell 7, Python 3, Git, CMake 3.26 or newer and Visual
  Studio 2022 with the C++ tools, a Windows SDK and CUDA build integration.
- A suitable NVIDIA driver and CUDA development toolkit. The development
  configuration uses CUDA 13.1 and targets compute capability 8.9. Adjust
  `-Architecture` for your device and toolkit.
- The libuipc submodule at v1.0.1 and the matching vcpkg ports baseline.
  Start from a short local path. Keep the SDK source and build directories
  reachable after staging.

From the root of a fresh developer checkout:

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
git clone https://github.com/microsoft/vcpkg.git build/vcpkg
git -C build/vcpkg checkout --detach dd3097e305afa53f7b4312371f62058d2e665320
.\build\vcpkg\bootstrap-vcpkg.bat -disableMetrics
pwsh -NoProfile -File Tools/Build-Cuda.ps1 -Architecture 89 -Jobs 4 -Stage
```

This is a large C++20/CUDA build. The vcpkg manifest comes from the pinned
upstream script. A sibling copy uses the same baseline from the local checkout
and release-only x64 Windows ports. `-PrepareOnly` stops before installing
dependencies. Use a vcpkg executable compatible with this checkout. Do not mix
scripts, ports and binary caches across incompatible tool versions. Compiler,
registry and download errors should be resolved locally before staging.

`-UseBuiltSdk` rebuilds just the Pyrrha targets against an existing configured
SDK in `build/uipc`. `-Stage` installs after the tests pass. Build the Maya
module separately as described in the [README](../README.md).

```powershell
pwsh -NoProfile -File Tools/Build-Cuda.ps1 -UseBuiltSdk -Stage
cmake --preset maya2022 -DPYRRHA_TEST_CUDA=ON
cmake --build --preset maya2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 -R maya.physical --output-on-failure
```

Set `PYRRHA_TEST_CUDA=OFF` when returning to a diagnostic-only environment.
A default build tests capture of a physical job without launching CUDA.

## What is installed

The developer worker lives under `PyrrhaPhysics/worker/cuda/`. Its generated
`runtime.txt` contains local absolute paths to the libuipc modules, the
release vcpkg DLLs and the CUDA toolkit bin directory. It is machine-local.
Keep it out of source control, scene data and distribution archives.
The runner derives the worker path from the installed module. It does not
run programs specified by the scene or a job.

The tool does not copy the CUDA toolkit, solver, vcpkg DLLs or Maya SDK to
the module. Check the individual upstream licenses, notices and applicable
source requirements before creating a separate distribution.

## Smoke test and comparison

The C++ probe generates a 17 by 21 sheet, 2 cm spacing, held by two corners.
It starts at 30 cm above the origin, with no initial velocity. Each of 36
steps takes 1/120 s in simulation time. The test checks the CUDA engine's
frame and convergence reports, finite positions, fixed point error and
downward displacement. Use a new output directory:

```powershell
python -B Tests/Physics/swatch.py build/physics/Release/PyrrhaCudaProbe.exe build/uipc --output "<new probe directory>"
$env:PYRRHA_PROBE_POINTS = "<new probe directory>/fixed/points.bin"
ctest --preset maya2022 -R maya.physical --output-on-failure
```

The probe writes xyz float32 world metres after each step. The Maya test
samples the same cloth over frames 1 through 10 at 30 fps with four solver
steps per interval. The first output is the captured rest pose. The other
nine frames correspond to steps 4 through 36. The test compares all vertices
at each matching instant, including cached playback after reopening a scene.
Small floating-point differences are allowed. A job must still fail if a step
hits the Newton or line search limit, fails convergence, or drifts at a fixed
point by more than one micrometre per coordinate.

## Sag-free checks

Run both configured builds after installing the matching worker and Maya module.
The CUDA tests require an available device. Use a disposable Maya test
project for scene generation.

```powershell
ctest --test-dir build/physics -C Release -R "physics[.]sag_free|core[.]sag_support" --output-on-failure
ctest --test-dir build/maya2022 -C Release -R "maya[.]sag_(free|support)" --output-on-failure
```

The native probe checks a tip and hinge with a known unloaded state against
two independent cold starts. It also checks finite differences, rigid
rotation, force and torque conservation, unsupported islands, touching
and intersecting inputs, a two-panel fold, a shoulder, a tapered sleeve,
removal of support and release of a target. A single-triangle swing
isolates the time integration from collision and bending. It checks the
first free step against the radial force direction using identical fit
coefficients in the v1 and v2 paths. The native reference-mesh mode
is an experimental control. The Maya feature fits an internal stress field.

The CPU tests check the normal band, individual islands, torque, soft
targets, limits of unilateral support and pin reactions. They check the
start-frame query after editing keys, selecting components and reopening
a scene. The Maya CUDA test switches modes, compares the captured geometry, loads both
caches, checks undo and redo, reopens the scene, changes the support and
verifies that a failed fit leaves the previous version mounted. It checks
the diagnostic files independently of playback. See the
[startup guide](SagFree.md) for units and limitations. The optional
[Meridian test](../Tests/Assets/README.md) adds a high-resolution
character and a discrete triangle-distance audit. It is a separate long
run and is excluded from routine CTest runs.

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

## CUDA linear solver build

By default, the SDK build applies [UipcCuda.patch](../cmake/UipcCuda.patch)
to five CUDA source files and one header copied from [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/94ada6c6bf6d8c496276aa2b3561d457eda4c64a).
The patched files and device link stay under `build/uipc`. The source
checkout stays clean. The copies retain the original headers and mark the
changes. Keep the upstream [license](../Source/CPP/ThirdParty/libuipc/LICENSE)
and [notices](../Source/CPP/ThirdParty/libuipc/NOTICE) with any redistribution.

The finite element assembly places exactly zero off-diagonal blocks from
fully fixed vertices in the lower triangle discarded by `convert_upper`.
This depends on the pinned upper-triangle conversion. Diagonal blocks and
partial constraints keep their original treatment. The merged matrix grows
with its actual unique block count. The PCG graph key includes the matrix
buffer addresses, so growing a buffer invalidates the capture.

With at least 32,768 mapped slots including padding, MAS updates the
partitioned degrees of freedom in vertex order and then gathers the
residual on the same stream. Unpartitioned vertices still use the final
diagonal pass. Floating-point types and iteration limits stay unchanged.

For more than 65,536 FEM vertices without a drive stream, MAS scales
the additive corrections as defined in [UipcMas.cuh.in](../cmake/UipcMas.cuh.in).
The fine level keeps weight 1. The next levels use 0.75, 0.375 and 0.25,
with 0.25 on any deeper levels. Both the initial application and each
fused update use these fixed weights. Count actual FEM vertices, including
fixed collider vertices, before adding partition padding.

If a job includes a cloth drive stream, the worker tags its cloth geometry
with `pyrrha_unit_mas` for the entire solve. This preserves unit weights and
the requested stopping target from the first step, even when the grab begins
later in the shot. Animated colliders alone do not set this marker. The
marker is local to this simulation and does not change the capture format.

The PCG stopping test measures a preconditioned residual. For these large
MAS solves the forward solver multiplies the requested relative target by
0.8 (1e-7 becomes 8e-8). Explicit per-solve overrides take precedence.
The threshold, coefficients and margin are empirical. The same input can
produce different Newton histories, nearest contact faces and positions.
Compare full trajectories and contact margins when validating a new shot.
When upgrading the SDK, verify the FEM-only mapping of three scalar degrees
of freedom per vertex, both MAS passes, the graph key and the device link.

Use a full SDK build once to pick up the changes. `-UseBuiltSdk` keeps the
currently built backend. For an existing matching development build, the
following commands reconfigure and link just the backend and its dependencies.
Set `PYRRHA_WEIGHTED_MAS` to `OFF` to keep the assembly and memory changes
with the previous unit weights and forward tolerance. Use `-UnweightedMas`
for that configuration in a full SDK build. For an upstream control run,
set `PYRRHA_STOCK_CUDA` to `ON` or use `-StockCuda` in a full build.
Close any running solver processes first.

```powershell
cmake -S Source/CPP/ThirdParty/libuipc -B build/uipc "-DCMAKE_PROJECT_uipc_INCLUDE:FILEPATH=$PWD/cmake/UipcCuda.cmake" -DPYRRHA_STOCK_CUDA:BOOL=OFF -DPYRRHA_WEIGHTED_MAS:BOOL=ON
cmake --build build/uipc --config Release --target cuda --parallel 4
pwsh -NoProfile -File Tools/Build-Cuda.ps1 -UseBuiltSdk -Stage
```

The `physics.large_pcg` test compares every coordinate over eight steps on
a 257 by 257 sheet pinned along one edge. It runs both diagonal and MAS
preconditioning in fresh processes with a requested linear tolerance of 1e-7.
For performance comparisons use the same capture twice, isolate forward
time from setup and check for unusually long steps under GPU memory pressure.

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

## Timing a captured solve

Run the Release replay probe with an existing physical job and a new output
directory. Match the tolerances and preconditioner in the capture. For
example, for a MAS job with the current tolerances, run

```powershell
python -B Tests/Physics/replay.py build/physics/Release/PyrrhaReplayProbe.exe build/uipc "<job directory>" "<new directory>" 0.005,1e-7,0,mas
```

Use `seconds` in `summary.json` to compare process times, excluding Maya
capture and publication. In `timings.csv`, `linear_iterations` counts linear
solver iterations across all Newton solves in the capture. The `iterations`
column in `steps.csv` counts Newton iterations per substep. The `advance`
and `checks` times can overlap.

For large single garments with colliders, the worker can check
one intermediate sample while the GPU advances the next step. It joins that
check before accepting the next sample. Startup diagnostics, whole frames
and layer callbacks stay synchronous. The same contact and convergence
checks apply at every step.

Large sag-free fits process independent parts of the elimination tree in
parallel during both factorization and the repeated load solves. Each
destination row reads its contributions in the original order. Local
stress and hinge projections run independently. These workspaces can
increase peak host memory. Compare `factor_s`, `fit_s` and `stateHash`
in `sag-free.json` separately from forward simulation.

For sag-free MAS cloth with at least 8,192 vertices, the worker runs the
SDK's mesh partitioner during the fit. The 16-vertex block size and
`mesh_part` attribute match the pinned CUDA backend. Recheck both when
upgrading the SDK. Starting at 32,768 vertices, each CPU task accumulates
the explicit forces for a group of these blocks in edge order. The
original vertex indices and the SDK's implicit membrane terms are
unchanged. No fit or partition is carried over between jobs.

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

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
SDK in `build/uipc`. Once its tests pass, `-Stage` installs the workers into
both `build/stage/2022` and `build/stage/2025`. Each module runs its own
copy in a separate process. Build each required Maya plug-in as described
in the [README](../README.md). The examples below use Maya 2022. For Maya
2025, replace `maya2022` with `maya2025` in preset names and build paths.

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
to eight files copied from [libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/94ada6c6bf6d8c496276aa2b3561d457eda4c64a).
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
diagonal pass. The small-system path, floating-point types, tolerances and
iteration limits stay unchanged. Recheck all three assumptions and the
device link when updating libuipc.

### Bending plasticity

The discrete shell uses [per-edge angle memory](../Source/CPP/PyrrhaUipc/bend_memory.cuh)
only for garments with [positive flow](PhysicalJobs.md#bending-plasticity).
The Pyrrha worker retrieves the accepted pose once per substep. Retrieving
the same frame twice cannot accumulate flow. A stock backend lacks the
`supports_bend_plasticity` capability and the worker refuses those captures.
Leave flow at zero when testing an unpatched SDK.

Run `ctest --preset maya2022 -R maya.plasticity --output-on-failure` with
CUDA integration tests enabled to compare elastic, yielding, limited,
reversed, initially bent and timed folds on actual cached vertices.

### Surface sliding

The [disk energy and derivatives](../Source/CPP/PyrrhaUipc/slide.cuh)
extend soft position constraints. Each active disk contributes one gradient
and one diagonal block. The Hessian inside the disk is the normal projector.
Outside, the radial direction has full stiffness and the circumferential
stiffness scales by one minus the radius divided by the tangential distance.
[Sliding disks](PhysicalJobs.md#surface-attachment-and-sliding) require
`supports_surface_slide`. [One-sided supports](PhysicalJobs.md#one-sided-support)
also require `supports_one_sided_hold`. Each support contributes a normal
projector below its plane and zero stiffness at and above the boundary.
Both kinds keep independent slots, including on the same vertex. A missing
`one_sided` attribute on legacy disk data selects the disk path.

After changing the CUDA extension headers, rebuild the SDK target `cuda`
and the worker. The CMake patch step puts the digest of each local kernel
header into its generated source to invalidate stale Visual Studio objects.
With CUDA tests enabled, run `ctest --preset maya2022 -R "maya.(surface|one_sided)"`
and the physics suite's `physics.drive_worker` test. They cover binding,
force balance, overlap, departure from the plane and two-layer output.

### Timed stitches

The SDK's inter-primitive pass processes [timed threads](../Source/CPP/PyrrhaUipc/stitch.cuh)
in two batches. Point pairs contribute two gradients and three upper blocks.
A point on an edge distributes its reaction with the stored interpolation
weights and contributes three gradients and six upper blocks. The energy
and derivatives read the same substep schedule. The squared distance to the
slack ball is convex, so an inactive or slack thread can emit exact zeros.
The original harmonic terms for sag-free initialization keep the SDK path.
The worker checks `supports_timed_stitches` before advancing a stitched
sheet. See [stitching](PhysicalJobs.md#stitching) for authoring and tests.

### Velocity prediction

Maya enables [velocity prediction](PhysicalJobs.md#velocity-prediction)
by default for solves with at least 32,768 cloth vertices. Use **Always
off** for captures intended for a stock CUDA build. The worker checks
for backend support when a job requests prediction.

Prediction changes the initial guess and can extrapolate slow Newton
iterations. The first substep uses
the ordinary initial guess without extrapolation. In later
substeps, the CUDA backend extrapolates cloth and collider motion from
the last accepted BDF1 velocity. From the third substep it also uses
70% of the change in velocity, capped at 21% of the current speed.
The [kernel](../Source/CPP/PyrrhaUipc/velocity_prediction.cuh) stores
one previous velocity per vertex in the current world. Recovery resets
the history. Predictions below the Newton velocity tolerance are skipped.
For constrained meshes, the CUDA backend retrieves the Newton correction
and clears pinned displacements before the swept tests and the line
search. Unconstrained meshes retain the fused displacement path.

Before moving, the backend bounds the step using active gaps and tests
the swept trajectories for collisions. It applies the same CFL cap as
the Newton line search. It accepts only a finite decrease in energy.
After a rejected trial it restores positions, active contacts and energy.

Starting with update 3, a Newton solve that still needs another iteration
can extrapolate an extra displacement from its last two updates.
The weight follows a damped version of the recurrence in
[Wang's Chebyshev acceleration paper](https://wanghmin.github.io/publication/wang-2015-csi/Wang-2015-CSI.pdf).
The fixed coefficient `0.96` is a tuning choice for this IPC solver.
The extra displacement must pass the same swept collision and energy
checks. A rejection clears momentum and leaves two ordinary updates
before the next attempt. The extrapolation history is seeded anew
within each substep. Its position buffer is allocated on demand.

Every accepted extrapolation precedes a further Newton iteration.
The solver keeps the original inertial target, friction history,
substeps, stopping tolerances and iteration limits.
A different starting point can still change local folds, especially
around rapid changes in contact. Compare the actual shot before relying
on an existing look.

### Rebuild and verify

Use a full SDK build once to pick up the changes. `-UseBuiltSdk` keeps the
currently built backend. For an existing matching development build, the
following commands reconfigure and link just the backend and its dependencies.
Set `PYRRHA_STOCK_CUDA` to `ON` for an upstream control run, or use
`-StockCuda` with a full SDK build. Close any running solver processes first.

```powershell
cmake -S Source/CPP/ThirdParty/libuipc -B build/uipc "-DCMAKE_PROJECT_uipc_INCLUDE:FILEPATH=$PWD/cmake/UipcCuda.cmake" -DPYRRHA_STOCK_CUDA:BOOL=OFF
cmake --build build/uipc --config Release --target cuda --parallel 4
pwsh -NoProfile -File Tools/Build-Cuda.ps1 -UseBuiltSdk -Stage
```

The `physics.large_pcg` test compares every coordinate over eight steps on
a 183 by 181 sheet pinned along one edge. It runs both diagonal and MAS
preconditioning in fresh processes with a linear tolerance of 1e-7.
The patched build also exercises prediction on the same pinned mesh.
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

To compare both settings without editing a capture, pass
`0.005,1e-7,0,mas,cold 0.005,1e-7,0,mas,predict` as the two setting
groups in one invocation. Each case gets its own process and output.
Check `linear_iterations` in `timings.csv` for total PCG iterations,
`line_search_trials` for all trials including prediction,
`total_iterations` in `summary.json` for Newton iterations and
`change.json` for per-frame differences from a published reference.

Use `seconds` in `summary.json` to compare process times, excluding Maya
capture and publication. The `advance` and `checks` columns in `timings.csv`
can overlap. For large single garments with colliders, the worker can check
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

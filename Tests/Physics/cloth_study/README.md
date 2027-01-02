# Cloth experiments

These are local, opt-in experiments for the Windows x64 Release build. The
test programs are built under `BUILD_TESTING` with CUDA support. The
contact, window, seam and sag-free probes use a separate backend compiled
with `PYRRHA_CLOTH_STUDY`. This keeps observer callbacks and experimental
parameter overrides out of the installed Worker, including test builds.
The experiments do not install a backend or change the Maya job format. Treat
all traces, checkpoints and experimental Worker outputs as disposable
research data. Do not attach them to production scenes.

## Start with the offline checks

Use the SDK revision and VS 2022 configuration from this repository.
First build the regular CUDA SDK and its dependencies as described in the
project build instructions. The commands below assume `build/uipc` has its
Release binaries and generated VS projects. Run PowerShell from the repo
root with Python 3.9+ and NumPy. The independent Maya fixture scripts use
Maya's own Python. Keep Python assertions enabled.

Use a short, private Maya project path with `workspace.mel`, `data`,
`scenes` and `cache/pyrrha`. Set `PYRRHA_TEST_PROJECT` to that directory
and `PYRRHA_STUDY_ROOT` to a fresh scratch directory outside both the
repository and the SDK. Choose a fresh output name for each command.

```powershell
$study = "Tests/Physics/cloth_study"
$build = "build/cloth-study-validation"
$root = $env:PYRRHA_STUDY_ROOT
if (!$root -or !$env:PYRRHA_TEST_PROJECT) { throw "Set both test paths first" }
cmake -S . -B $build -G "Visual Studio 17 2022" -A x64 -DPYRRHA_COMPONENT=worker -DPYRRHA_WITH_UIPC=ON -DBUILD_TESTING=ON "-DPYRRHA_TEST_PROJECT=$env:PYRRHA_TEST_PROJECT"
cmake --build $build --config Release --parallel 4
ctest --test-dir $build -C Release -L study -V
```

`physics.cloth_study` runs the Python unit tests, layer-order cases, seam
previews and synthetic fold controls. A skip (77) means the selected Python
lacks a dependency. To run the full build's checks, including CUDA, use
`ctest --test-dir $build -C Release -j 1 --output-on-failure`.

## Replay one capture

A physical job directory contains `job.json` and `input/`. A joint solve
uses its combined `simulation` directory. Keep the original mapping and
both member manifests for translating joint indices. Set `$job` to a
capture directory. The following example assumes a uniform, initially
stationary free swatch on one or more supports. Replace 24 with a valid
cloth vertex and 0 with the desired collider index.

```powershell
python -B "$study/replay_trace.py" $build $job "$root/plain" --mode loads --eps .005 --tol .00001
python -B "$study/surface_motion.py" $job "$root/tracks" --trace "$root/plain/trace" --body 0 --vertices 24 --support
python -B "$study/force_audit.py" $job "$root/plain/trace" "$root/balance" --features
```

- `replay_trace.py` runs `PyrrhaContactStudy` once. Omit `--eps`, `--tol`,
  `--strict`, `--prediction` and `--kappa` to use the normal settings.
  A numeric `--tol` changes only the stopping velocity. The job's original
  iteration limit still applies. For a standard rest job, `--strict`
  selects both 0.00025 m/s and the strict limit of 320 iterations. These
  options are mutually exclusive. Velocities are
  in m/s, geometric coordinates in m and physical forces in N. A probe
  override is separate from the immutable job's input hash. Retain
  `trace-log/request.json`, `trace-log/replay.txt` and `summary.json`.
  The backend may clamp contact resistance using mass, scale and time
  step. Verify the effective value before comparing meshes or time grids.
- `frames` records cloth positions once per output frame. `steps` adds
  target and actual collider positions at every accepted substep. `loads`
  also stores double-precision positions, start-of-step summaries and the
  final assembly's contact features. The latter are pre-update samples.
  Keep the original stdout file so the force audit can read the effective
  resistance. A missing measurement cannot be replaced with zero.
- `study_trace.capture(job)` checks published contact-v1 index, face and
  frame hashes. `capture(job, trace)` reads a private steps/loads replay.
  `surface_motion.py` stops a segment if the projection is ambiguous or
  unsupported. For the free-body balance in `force_audit.py` use a uniform
  swatch with zero initial velocity, no fixed vertices and no seams. Its
  default calculation assumes the original friction law. For anchors use
  `anchor_audit.py` with the same transport and yield settings.
- `incline.py BUILD NEW_OUTPUT` runs the smoothing sweep. Add `--timing`
  for separate warm-up and measured runs. `static_plate.py` runs a
  single-triangle test matrix with the anchor overlay below. Use
  `--kappa 170000000` to request a shared value across substep counts.

Use `grip_window.py JOB TRACE NEW_DIRECTORY --body 0 --frames 29 46` on
the two-layer slot load trace to inspect the painted material points.
`acceptedStep` is a position. `forceStep` is the following solver update
using that position as its frozen geometry. PT, EE, PE and PP count
incidences at a vertex. They cannot be added across vertices as distinct
forces. Fields prefixed by `limit` count only features with positive
friction capacity. A near-parallel edge can contribute normal support
without a friction limit. A blank error means the brush is inactive.

For paired release controls use `slot_contact_study.py --release` in a
fresh Maya project. The script binds once and crosses three gains, two
release schedules and two substep counts. To vary the two release
schedules independently at 2x gain, run the same script with
`--release separate` in a different project. In a combined job locate the
tip by its UUID and the brush by its member mapping. Pass that tip's
zero-based collider index as BODY to
`grip_release.py JOB TRACE NEW_DIRECTORY --body BODY --center 203`.
Use a plain load trace from `replay_trace.py`. The reported pressure is
the sum of the individual normal force magnitudes in millinewtons.
Normal vectors use the accepted position at step k and the frozen set
for k+1. Tangential vectors are the force on update k from its own
step-start candidate set. The last position has no next normal sample.
Support intervals are inclusive and split at each missing contact.

### Verify a small contact window

The test target **PyrrhaWindowProbe** links the worker's normal solve and
publication code to an opt-in observer. It is built with the UIPC tests
and excluded from module installation. Use only isolated captures. Keep
the original job directory in place. The runner copies the member inputs
to a new project for each trial.

For a completed pair, set `$pair` to its original `pair.json` and choose
a Grab and collider ID from that pair's combined `simulation/job.json`.
In this example the shot starts at frame zero, uses four substeps per
frame and contains a Grab called `layer0_000`. Choose the intended body
by ID when several are present. For a single garment use its `job.json`
and local drive ID.

```powershell
$combined = Get-Content -Raw (Join-Path (Split-Path $pair) "simulation/job.json") | ConvertFrom-Json
$id = $combined.physics.colliders[0].id
$trial = Join-Path $root "window-on"
python -B "$study/window_experiment.py" $build $pair "$root/window-off" --control
python -B "$study/window_experiment.py" $build $pair $trial --steps 116 184 --grab layer0_000 --body $id
python -B "$study/window_record.py" $trial --seal
python -B "$study/window_record.py" $trial
```

- `--control` disables recording in the same binary. Alternate the order
  of controls and probes in fresh directories. Measure the complete worker
  and the independent check separately. Add `--substeps` to both commands
  to cross-check the optional cloth stream.
- The window includes both accepted poses. A pose at step k uses the
  frozen friction features of update k+1. The recorder retains the extra
  update when available. A final pose without a successor has unknown
  support. Count unique vertex and pose pairs, even if several features
  load one point. A geometric match by itself does not establish support.
- Seal only a completed trial. The independent check verifies identities,
  mapping, saved poses, streamed features and the effective contact
  stiffness before creating `window.json`. Without an explicit effective
  stiffness in the engine log it refuses numerical support. Leave such a
  trial unsealed. Never substitute the requested stiffness.
- Reopen without `--seal` to revalidate the receipt and its files. Neither
  partial windows nor completed research receipts are Maya cache inputs.
  No production solver option or public result format is added.

### Pinned strip and unloading controls

For this fixture each of the two fixed ends has ten pins. The inner
strip unrolls onto a filled rectangle. The chord from the target to
each pin cannot exceed the corresponding unrolled distance times a
chosen cap on directional stretch. For one opposing pair the nearest
point on the intersection of two balls is analytic. Verify that the
most restrictive pair projects inside every other ball before reporting
the exact distance to the intersection. This bound does not model
collisions or joint feasibility of the 31 targets. The actual trajectory
may stretch. Do not apply the unrolling test to arbitrary garments.

In an empty project capture three profiles with three waves on each
side, three matched lengths with four waves, and a longer four-wave
variant. Each has its own no-tip reference and 4-substep binding.

```powershell
mayapy -B Tests/Maya/slot_allowance.py A3 B3 C3 A4 B4 C4 D4
python -B "$study/replay_trace.py" $build $job "$root/hold" --kappa 40000000
python -B "$study/replay_trace.py" $build $base "$root/free" --kappa 40000000
python -B "$study/band_replay.py" $job "$root/hold/trace" "$root/readout" --tip $tip --baseline $base "$root/free/trace"
```

`$job` is the combined simulation directory, `$base` its no-tip
counterpart at the same sampling rate, and `$tip` the collider UUID
in the case index. For example use the A3-11-4 and A3-base-4 indices.
For the strict control add `--strict` to both replays, with new output
paths. To transfer the original targets use A3 with the same schedule
and sampling rate as `$reference`. The member order may differ.

```powershell
python -B "$study/slot_targets.py" $build $job $reference "$root/transfer"
python -B "$study/replay_trace.py" $build "$root/transfer/simulation" "$root/alternate" --kappa 40000000
python -B "$study/band_replay.py" $job "$root/alternate/trace" "$root/compare" --tip $tip --alternate "$root/transfer/simulation" --reference $reference
```

Use a second empty project and put both `Tests/Maya` and the study
directory on `PYTHONPATH` for the release study. The 4-substep pass
provides a single F42 held pose and a separate no-tip trajectory. The
candidate key weights estimate a linear reduction of the sum of the
individual Grab force magnitudes for an assumed straight return to the
free poses. The comparison power fade has the same trapezoidal strength
integral. Both reuse these keys for 8 substeps. No trial updates the
keys using measured post-release errors.

```powershell
mayapy -B Tests/Maya/slot_unload.py A3 C3 D4 A4 H3
mayapy -B Tests/Maya/slot_duration.py A3 C3 D4 A4 H3
python -B "$study/unload_metrics.py" $job $base "$root/published" --tip $tip
python -B "$study/unload_metrics.py" $job $base "$root/replayed" --tip $tip --trace "$root/hold/trace" --base-trace "$root/free/trace"
```

Run both Maya scripts in order in that second project. The second
script reopens the cubic F48 scene for each variant and fills in the
cubic F49, F50 and F51 jobs, keeping the same UUIDs and no-tip jobs.
Set the project to the parent of `scenes` when viewing a saved scene.
Only the four-substep jobs have saved Maya scenes. Both sampling rates
have job records and matching caches. Use the corresponding combined
directories for the two analysis commands.
The first verifies the published full frames and PYRSUB01 cloth
sidecars. Only private traces have intermediate proxy data and contact
features. Normal contact at pose k uses the frozen set for update k+1.
Speeds are step displacement times substeps in mm/frame. Discrete work
uses the force at the end of each step and the cloth displacement on
that step. It covers the Grab only.

For the outer sheet compare vertex 620, the 41 opening vertices and all
1,271 vertices against the same no-tip baseline from F52 through F76.
The three probes use Euclidean displacement in mm. Report both frame
and substep peaks. The signed vertical check in `slot_release.py` instead
uses the second highest of 20 far-edge points across the entire take.
Keep that check separate. The numeric thresholds in the regression were
written for the original shot. They do not define garment tolerances.

### Regenerating a fixture in Maya

Use a clean process with the staged Maya module, a private `MAYA_APP_DIR`
and one private project per fixture family. Set `MAYA_MODULE_PATH` to the
staged module directory, put `Tests/Maya` on `PYTHONPATH`, and set
`PYRRHA_TEST_PROJECT` as above. The project parent also receives small
index files. These commands use mayapy from Maya 2022.

```powershell
mayapy -B Tests/Maya/free_clamp.py free-484 free-487 driven-487 wide-487 diagonal-487
```

The gap suffix is in micrometres. Add `-s4` or `-s16` to the case name
for alternative substeps. `driven` emits muted, held and handoff captures.
Other entry points include `incline_motion.py`, `slot_contact_study.py`,
`study_plate.py`, `twin_plate.py`, `prediction_turn.py` and
`layer_order_study.py`. Check each script's project and arguments before
running it.

`liner_density.py` takes cases such as `C-85-a`. Use each of `coarse`,
`core`, `A`, `B`, `C` and `full`, release frames 85 and 90, and independent
rebuilds `a`, `b` and `stiff`. Keep all midpoint maps for
`material_metrics.py`. `rebind_study.py` transports a rigid Grab binding
from a private trace into a new input with `PyrrhaStudyInputs`. It checks
the other streams byte for byte. Run `mayapy -B Tests/Maya/liner_timing.py`
on a fresh project to time region selection, construction, rest capture,
settling and brush binding separately. It uses one warm-up per mesh and
six balanced rounds. Only the rest job is solved in this timing pass.

## Isolated CUDA tests

Use a VS 2022 developer shell. The overlay generator reuses the pinned SDK's
Release objects, writes modified translation units and build instructions
only under a new scratch tree, and fails on an unexpected source layout.
Keep each overlay in a distinct directory. Never replace DLLs in the SDK
or Maya installation.

```powershell
python -B "$study/anchor_overlay.py" build/uipc "$root/anchor"
MSBuild "$root/anchor/local.vcxproj" /p:Configuration=Release /p:Platform=x64 /m:1 /nr:false
$bin = "$root/anchor/bin"
python -B "$study/replay_trace.py" $build $job "$root/grip" --modules $bin --anchors moving --bridge --detail --tol .00001
python -B "$study/anchor_audit.py" $job "$root/grip/trace" "$root/grip/trace-log"
```

Retain the original link settings when comparing backends. On this SDK
the CUDA static libraries can request LIBCMT while host objects request
MSVCRT (LNK4098). Keep the link log. Use these builds only in the test
project. Do not deploy a relinked research DLL.

`--anchors watch` observes the original contact model, `fixed` uses a
static contact basis, and `moving` transports the tangent state on the
actual surface. `--bridge` enables checked adjacent-face transfers.
`--delta` defaults to 0.00005 m. `--detail` writes per-pair values and can
dominate I/O. History is committed once per accepted substep. Use
`clamp_topology.py` on corresponding wide and diagonal grips to check
geometric equivalence, load partition and release. To compare smoothed
friction omit the anchor options and use the standard backend.

For the prediction probe and optional restart test, generate a separate
combined overlay. `--history` saves the predictor's previous velocity.

```powershell
python -B "$study/prediction_overlay.py" build/uipc "$root/combined" --anchors --history
MSBuild "$root/combined/local.vcxproj" /p:Configuration=Release /p:Platform=x64 /m:1 /nr:false
$combined = "$root/combined/bin"
python -B "$study/replay_trace.py" $build $job "$root/predict" --modules $combined --prediction predict --policy trace --mode steps
python -B "$study/prediction_audit.py" "$root/predict/trace-log/trials.csv"
python -B "$study/build_recovery.py" . $build build/uipc "$root/restore"
$probe = "$root/restore/build/Release/RestoreProbe.exe"
python -B "$study/anchor_recovery.py" $probe $build $combined $job "$root/saved" --step 480 --pred predict
python -B "$study/anchor_recovery.py" $probe $build $combined $job "$root/resumed" --step 480 --pred predict --prior "$root/saved"
python -B "$study/compare_recovery.py" $job "$root/saved" "$root/resumed" 480
```

Use an interior cut (480 fits the 8-substep grip). Both commands must use
the same binaries, job and options. Compare against fresh runs before
attributing a late difference to recovery. Do not use private state files
for production playback. `--policy trace-skip` and `trace-half` test the
frozen restart rule and record trials. For predictor-only measurements
generate a prediction overlay without `--anchors` or `--history`.

## Other studies

```powershell
python -B "$study/check_layer_order.py" $build "$root/order"
python -B "$study/check_seams.py" $build "$root/seam-preview"
python -B "$study/seam_fixtures.py" $build "$root/marks" landmarks
python -B "$study/seam_report.py" "$root/marks" "$root/marks-report"
python -B "$study/seam_fixtures.py" $build "$root/coarse" density
python -B "$study/seam_report.py" "$root/coarse" "$root/coarse-report" --resolution 1
python -B "$study/friction_records.py" template "$root/samples"
python -B "$study/friction_records.py" check "$root/samples"
```

Use `fine` and `--resolution 2` for the second seam discretization.
`--geometry` stops at the correspondence preview. The two density suites
have 96 cases each. Their references and thread sets are local to a single
resolution. An isolated failure can be reproduced with `density --kappa 25000000 --case 210-1-16-1-B`. Compare a separate run with `--substeps 12`.
For a solver failure, append `--trace-modules $combined` to a new run
using the prediction overlay above. Inspect `trials.csv` at the first
step missing from `result/steps.csv`. The probe still exits with an error
if the solve fails. A recorded attempt is not an accepted physical step.
With a separate overlay prepared by `prediction_overlay.py` with
`--residuals`, pure trace mode also writes `residuals.csv` and
`residual-rest.csv`. Match the rest vertices before interpreting point
indices. Check the host maximum against the original device residual.
This variant reads back every direction. Exclude it from any timing.
For example, run `seam_convergence.py RUN 129 NEW_FILE.csv` with the
individual case directory as RUN. The reader checks the rest buffer,
attempt number, device maximum and velocity units. With 12 substeps the
corresponding instant is step 258.
`--keep-going` retains other cells and exits nonzero after any failed solve.
Exclude the entire incomplete group from rankings.

A layer-order result is a local ray observation. Uncertain samples must
remain uncertain. No result bypasses the regular starting clearance checks.
Friction records distinguish missing readings, zero, inheritance and
explicit per-pair overrides. A template or synthetic fixture provides no
measured fabric coefficients.

### External friction benchmark

This check is independent of the Maya captures and of any project fabric.
Use a local research copy of the [authors' 2013 measurement supplement](https://wanghmin.github.io/publication/chen-2013-mfa/Chen-2013-MFA_supp.pdf)
(Z. Chen, R. Feng and H. Wang, *Modeling Friction and Air Effects between
Cloth and Deformable Bodies*). No measurements or PDFs are included here.
The optional reader was tested with Python 3.12, NumPy 2.3, pdfplumber
0.11.9 and pypdf 6.21.4. It verifies the edition, row identities, printed
columns and signal calibration before use.

```powershell
python -B "$study/friction_transfer.py" $supplement "$root/transfer"
```

Each fold leaves out one complete fabric. Proxy conditions 1 and 2 are
measured on the held-out fabric. Conditions 3, 4 and 5 are the targets.
Use the printed directions separately. A condition includes its specific
cart and added load. For repeat prediction, only the first two columns
enter any fit. Score the third. For the 45 degree load-change check the
target is the measurement with an additional 50 g. `samePair` uses two
observations on the exact query pair at the original load and is reported
separately. The low-load test has no replicate interval. The force table
converts coefficient errors to millinewtons. The other errors are
dimensionless. See the repeats and choices tables for sensitivity to the
omitted trial and the measured surfaces.

This is a small ridge regression control. It does not train the published
embedding model or estimate the static friction of a local fabric. Keep
these statistics separate from simulation overrides and licensed project
readings.

## Timing

Run one Worker at a time after correctness checks. Reserve a fresh output
tree with room for private copies of the inputs, outputs and logs.
`worker_timing.py BUILD JOBS OUTPUT` and `anchor_timing.py BUILD MODULES JOBS OUTPUT` accept a JSON object mapping short case names to absolute
job directories. `prediction_timing.py` uses the same argument order as
`anchor_timing.py` with a pair of directories per case, cold and predicted.
Use `PyrrhaStudyInputs.exe predict MANIFEST NEW_DIR` to construct the
matching predicted capture. Do not mix an overlay's DLLs with an installed
Worker.

Use `anchor_compare.py TIMING_DIR JOBS PROFILES NEW_OUTPUT` to compare
the same material points by round and to audit the detailed PT pair files.
The profiles JSON maps names to optional inclusive, absolute frame windows
and point selections. For example, `{"grip":{"center":24,"windows":{"hold":[30,40]}}}`
selects a painted center and an interval. The default region is the one
active Grab. Use a `vertices` array to specify other joint indices.
Pass `{}` for all frames and no overrides. Missing values after release
are expected.

Exclude warm-up round zero. Compare within the same scene, round, input
and convergence settings. Record both simulated changes and the cost of
observing them. Watch mode alone does not apply anchor forces. Check
positions, fixed points, margins and contact coverage even if the process
exits normally. Per-PID GPU memory samples can miss short peaks. A blank
sample is unavailable.

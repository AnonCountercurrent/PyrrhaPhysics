# Fit one low mesh to a simulated pose

Use a [pose snapshot](PoseBaking.md) with a direct mesh receiver. The low
triangles must be the original material faces of the refined simulation.
The receiver can have different vertex indices, an existing skin and a
different UV layout. It needs a consistent bind mesh and valid pose samples.
Display wraps are excluded from this operation.

## Review and install from the Manager

1. Mount the physical cache in its original project. Open **Pyrrha → Bake
   Pose Maps…**. Choose **独立低模**, select the receiver and press
   **使用所选低模**. Pick the UV set and frames. Use **采集并检查** to review
   the snapshot. For a completed bake, capture a new review first.
2. Open **单帧拟合…**. Choose one captured frame. Set minimum separation,
   the largest permitted movement of a low vertex, and the allowed P95
   distance from the source. Units are millimetres. To freeze an area,
   select receiver vertices and click **锁定所选低模点**. Each click replaces
   the previous lock list. Clear locks with **清空**. For a slower second
   pass enable **精细拟合**. The default is off.
3. **拟合并复核** runs the fit and a separate full replay. **取消拟合** discards
   the pending outcome even if a package was already published. You can
   close the dialog or dock while the job runs. Reopen the same output
   page in this session to check the result. No operation so far changes
   the scene's mesh.
4. Compare all three P95 values, the largest material-space deviation
   and the peak movement. **选高模偏差峰值** and **选低模位移峰值** set the time
   and select the indicated vertex on their respective meshes. A hidden
   mesh remains hidden. Review the contact measurements as well. A failed
   tolerance check gives a report without an installable target.
5. **跳到姿势帧** moves to the selected frame. **核对当前网格** checks against
   Maya and the pinned receipt. Only **确认安装修正** installs the correction.
   Undo, or turn off the new deformer with its envelope. Capture and
   inspect again to bake against the corrected geometry. No existing
   texture, scene file or simulation cache is overwritten.

For a contiguous range, see [Fit consecutive captured frames](FitClip.md).

## Run the CPU worker

The normal worker build installs `PyrrhaFitWorker.exe` in the module worker
directory. It opens a frozen snapshot and its original simulation inputs,
fits **one frame** and writes a separate review package. It leaves the
scene, physical result, original binding and texture files alone.

```python
import json
from pathlib import Path
import subprocess
from uuid import uuid4


def fit(worker, snapshot, expected_sha256, frame):
    snapshot = Path(snapshot).resolve()
    task = uuid4().hex
    params = dict(schemaVersion=1, frame=frame, clearanceMm=1.,
                  budgetMm=80., maximumP95Mm=5., locked=[])
    source = ["--input", str(snapshot), "--expect", expected_sha256, "--id", task]

    def run(args, payload=b""):
        proc = subprocess.run([str(worker)] + args, input=payload, capture_output=True)
        last = json.loads(proc.stdout.splitlines()[-1])
        if proc.returncode or last["phase"] != "complete":
            raise RuntimeError(last.get("message", last["phase"]))
        return last

    receipt = run(["fit"] + source, json.dumps(params).encode("ascii"))
    stamp = receipt["manifestSha256"]
    proof = run(["verify"] + source + ["--manifest", stamp])
    assert proof == dict(receipt, verified=True)
    folder = snapshot.parents[2] / "fits" / task
    return folder, stamp, proof["accepted"]
```

Keep the snapshot SHA-256 from capture or trusted inspection. Send the
six fields through standard input and close the pipe. The frame must be
present in the snapshot. Use positive millimetres, at most 1000 for clearance
and 10000 for the displacement budget and P95 limit. Supply locked receiver
vertex indices in strictly increasing zero-based order. Choose these limits
for the shot. The numbers above are examples.

To request refinement, set `schemaVersion=2` and add the seventh field
`refinement="bind-area"`. Version 1 still uses the original projection
and the original receipt format. Both versions require a full replay.
Changing settings in the dialog clears installation approval.

The process emits one JSON record per line. The terminal phases are
`complete` (exit 0), `failed` (exit 1) and `cancelled` (exit 2). To request
cancellation, create `cancel-fit-<task>.request` beside `snapshot.json`.
Use a new 32-digit lowercase hexadecimal task ID on every fit. The verifier
reuses the original ID and checks a supplied 64-digit receipt. Cancellation
is cooperative through the last check before publication. Once published,
the package remains immutable.

## Read the result

Look under `data/pyrrha/fits/<task>` in the Maya project. Verify with the
receipt from the worker. The local `fit.sha256` is an integrity check only.
Verification reconstructs the result with the same build, snapshot and
physical input and compares the entire report and both point arrays.

- `fit.json` records both meshes, job and cache identities, settings, target
  body IDs in order, captured substep, topology and target checksums.
  `targets` is empty in a simulation without collision bodies.
- When `accepted` is true, `original.bin` and `points.bin` are little-endian
  float32 XYZ triples in receiver order, in world metres. The original
  surface is the animated receiver at the chosen frame.
- A completed but rejected fit carries diagnostic information only. If P95
  exceeds the specified maximum, the package contains no points.
- `before`, `unconstrained` and `after` summarize distances at the same
  material coordinates. RMS is weighted by the lumped high mesh bind area.
  P95 and maximum use the high vertices with uniform weight. `worst` indexes
  the simulation mesh. Check the maximum even when P95 passes.
- `initial` and `final` give the minimum nonincident face distance, the
  distance to each captured target, projected area ratio and bind edge ratios.
  A null self distance means there are no disjoint triangle pairs.
  `furthest` and `atBudget` refer to receiver vertices. The count includes
  vertices within 0.1 percent of the displacement cap.

## Optional refinement

Version 2 starts from the same constrained result as version 1. It tries
up to 40 additional steps to reduce squared material error weighted by
bind area. Each candidate is quantized to float32 and must stay within
the same geometric limits. Among candidates with both P95 and maximum
error no higher than the first pass, the one with the lowest RMS wins
if its RMS strictly improves. The winner is checked again against all
captured targets and nonincident face pairs. These tests apply to the
whole garment. Individual regions can still get worse.

`report.refinement` records the original errors and limits, the count
of feasible descent steps and the selection. A zero `selectedStep`
retains the first pass. `baseline-stationary` indicates no feasible
descent was found and `baseline-error` indicates none of the steps
satisfied the error criteria. The final P95 determines acceptance.
A guarded result can still have large local errors. Inspect key poses
and check the rebaked texture in the intended lighting.

## Project a predicted low pose in C++

`pyrrha::projectPose` in `<pyrrha/pose_fit.h>` is an offline geometry
operation for a single frame. Use it to check a low mesh prediction
against the current animated base and any fixed triangle surfaces.
All arrays use the same world frame in metres. The start, rest and
candidate share the receiver's vertex order and triangle indices.

```cpp
pyrrha::GuardSettings limits;
limits.clearance = .001;
limits.budget = .120;
auto pose = pyrrha::projectPose({skin, triangles}, rest, prediction,
                                obstacles, limits, checkpoint);
```

The input skin must already pass the limits. A valid prediction is
returned unchanged. Otherwise a bounded search starts from the skin.
Inspect `firstViolation`, the three measurements `initial`, `candidate`
and `final`, and the maximum change from the prediction in `correction`.
An all-locked or stalled search can return the starting surface with
zero accepted steps. The result is checked after rounding to float32.
A failure or exception from the checkpoint propagates to the caller.

Only the new projection operation reuses candidate face indices during
one search. Obstacles must remain fixed for the call. Neither this API
nor a successful static fit guarantees clearance for incident faces,
enclosed surfaces, or intermediate times. This does not evaluate a high
mesh or the material error tolerance, produce a fit receipt, or edit
a Maya scene.

## Inspect and apply in Maya

In a scene with the same mounted physical cache, go to the exact integer
frame. Use a direct, editable, non-instanced low mesh and a receipt that
has passed verification. Do not load an arbitrary file or use its local
checksum as approval. The Python entry points return dictionaries.

```python
from pyrrha_physics import pose_fit

args = (cloth_node, low_mesh, receipt["id"], receipt["manifestSha256"])
preflight = pose_fit.inspect(*args)
# Run the next line only after reviewing the geometry and error limits.
result = pose_fit.install(*args)
postflight = pose_fit.installed(*args)
```

These functions call `pyrPoseFit` with the cloth, target, fit ID and
manifest hash. Flags `checkOnly` and `installed` are read-only. The edit
makes a single undoable native blend shape immediately after the previous
deformation and before the original visible shape. It keeps the original
shape UUID and selection. The temporary mesh is removed. The blend shape
carries the fit ID, receipt hash and frame. Set its envelope to zero for
the uncorrected shape. Undo removes the entire installation. Redo samples
the base at the original frame and returns the playhead to its prior time.

The check reads the bind and chosen frames and compares the current
mounted result, receiver geometry and UVs, plus all active target body
samples. It validates the evaluated points and minimum clearances again
after installation. It does not retest the whole input animation. Check
the cache against the live simulation inputs separately if the animation,
material or constraints changed.

The stepped target has keys at frame minus one, the chosen frame and frame
plus one. Only the chosen integer frame uses the correction. Its weight
also holds until the following key at subframe times. Treat it as a static
review asset. A continuous motion or a motion-blur sample needs its own
checks. The blend shape is embedded in the scene. Keep the receipt, pose
snapshot and physical cache for subsequent inspection. Re-capture the
changed receiver and bake new textures after installing the correction.

## Interpretation

The solver fits a regularized linear displacement field using bind-area
weights, then limits motion from the animated receiver in small steps.
The linear residual describes that first solve. The subsequent finite
search can stop before a constrained optimum. All accepted points must
pass fresh geometric checks at the precision of the saved arrays.

Distances are unsigned. The tests cover all captured target triangles and
pairs of receiver faces without a shared vertex. They do not detect a mesh
fully enclosed inside a body, incident-face overlap or collisions between
frames. The captured body is the animated target at that frame. The solver's
soft contact proxy may have moved away from it. Static review gives no
guarantee about blending or motion. Recheck after installation and capture
new normals and tangents before baking maps on the corrected shape.

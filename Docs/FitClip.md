# Fit consecutive captured frames

`PyrrhaFitWorker` can compute one independent low-mesh correction per integer
sample in a **contiguous range**. It shares full input verification and static
data across frames. Use a direct mesh receiver and the same prerequisites as
[one pose](PoseFit.md). Keep the poses and the simulation cache in the
original Maya project. This operation leaves the scene untouched.

## Motion preview in the Manager

1. Mount the intended physical result in its original project. Open
   **Pyrrha → Bake Pose Maps…**. Choose **独立低模**, select the original
   triangulated receiver and click **使用所选低模**. Choose the UV set
   and enter a continuous range such as `24-143`. Check the subdivision
   denominator in the expanded settings. Run **采集并检查**.
2. In **连续拟合与预览… → 新建片段**, check the range, minimum gap,
   movement and P95 limits, substep correction limit and refinement mode.
   The initial range is the longest contiguous part of the capture.
   **锁定所选低模点** replaces the current lock set. Start **拟合并复核**.
   Closing the window leaves that job running. Reopen it to see progress.
3. To revisit an existing package, choose **工程片段**, then select its
   timestamp and ID. Hover for the full ID and pinned digest. The initial
   description is unverified. Choose **独立重算并复核** to replay it.
4. Inspect worst frames independently. Click their frame buttons to go
   there. Maximum error selects a high vertex, maximum movement a vertex
   on the original receiver. A clearance bound refers to an interval.
   Its button jumps to the end of that interval.
5. Stop playback. Choose **核对当前场景** to inspect knots and midpoints.
   Review target distances and curve deviations. **确认创建预览** adds
   one independent mesh and reader as a single undoable operation called
   `Pyrrha motion preview`. The preview is hidden outside the clip.
   Switch visibility manually to compare the original meshes.

The preview uses a fixed world-space trajectory. A pose bake of the
original receiver still uses its original animation. Keep the two
receivers distinct when evaluating the resulting tangent-space maps.
See [animated receiver capture](ClipReceiver.md) for the native data contract.

## Submit and replay

Use the exact path and trusted SHA-256 from capture. Store the returned
manifest digest with the task ID. Use a fresh ID on every submission.

```python
import json
from pathlib import Path
import subprocess
from uuid import uuid4


def fit_clip(worker, snapshot, snapshot_sha256, first, last):
    snapshot = Path(snapshot).resolve()
    task = uuid4().hex
    source = ["--input", str(snapshot), "--expect", snapshot_sha256, "--id", task]
    settings = dict(schemaVersion=1, firstFrame=first, lastFrame=last,
                    refinement="bind-area", clearanceMm=1.0, budgetMm=120.0,
                    maximumP95Mm=5.0, locked=[])

    def execute(args, payload=b""):
        result = subprocess.run([str(worker)] + args, input=payload, capture_output=True)
        events = [json.loads(line) for line in result.stdout.splitlines()]
        if result.returncode or not events or events[-1]["phase"] != "complete":
            raise RuntimeError(events[-1] if events else result.stderr)
        return events[-1]

    run = execute(["fit-clip"] + source, json.dumps(settings).encode("ascii"))
    digest = run["manifestSha256"]
    proof = execute(["verify-clip"] + source + ["--manifest", digest])
    if proof != dict(run, verified=True):
        raise RuntimeError("Unexpected replay result")
    return snapshot.parents[2] / "fitClips" / task, proof
```

Version 1 requires the eight input fields in the example. `firstFrame` and `lastFrame` are
inclusive signed integers and can be negative. Every frame must exist.
Use `"none"` for the original projection or `"bind-area"` for the optional
refinement. Limits and sorted zero-based receiver locks have the same
meaning and ranges as the [single-frame settings](PoseFit.md). Adjust them
to the shot. Single-frame requests keep their own schema versions.

The worker supports 1 through 4096 consecutive frames. It caps the combined
point streams at 8 GiB and the manifest at 32 MiB. It schedules up to four
independent frames under a 2 GiB estimate for concurrent computation.
Actual memory use depends on topology, contact candidates, shared inputs
and runtime allocations. Frames are delivered in time order. For long
operations, drain stdout on a background thread and read one JSON event
per line. Never wait on a worker process in a Maya UI callback.

- `checking` and `targets` describe source checks. `fitting` starts with
  `workers`, `completed=0` and `total`. Each completed sample then reports
  its frame, acceptance, completed count and total.
- `publishing` or `comparing` precedes `complete` (exit 0). Check
  `verified` and `accepted` separately. A successfully replayed diagnostic
  can still have `accepted=false`.
- Request cancellation with an empty `cancel-fit-<task>.request` next to
  `snapshot.json`. Cancellation is cooperative until final publication.
  `cancelled` exits with 2. `failed` exits with 1 and includes a message.
  A cancelled verification leaves the existing package in place.

## Inspect a package

Each published directory under `data/pyrrha/fitClips/<task>` contains
`clip.json` and `clip.sha256`. The receipt includes the exact input
identities, topology, settings, sample rate, source and receiver checksums,
target sample indices and checksums, measured distances, peak indices and
acceptance for each frame. Check `firstRejectedFrame` for the first budget
failure. A rejected run retains all diagnostics and **no point streams**.
Invalid input, an unsafe starting mesh, a computation error or cancellation
before publication leaves no usable package. Existing IDs are never replaced.

Every accepted clip includes `original.bin` and `points.bin`.
Both hold concatenated, little-endian float32 XYZ triples in world metres in
the receiver's vertex order. The offset in either file is
`(frame - firstFrame) * bytesPerFrame`. Each sample has its own digest.
Opening an index or checking a local hash alone does not authorize use.
Run an independent replay with the same build before consuming a clip.

```cpp
#include <pyrrha/fit_clip.h>

pyrrha::FitClip clip(project, taskId, manifestSha256);
if (clip.info().accepted) {
    auto sample = clip.sample(frame);  // exact integer, checks both digests
    // sample.original and sample.fitted refer to this frame only.
}
```

Inspect the largest errors as well as P95. The first version fits only
integer frames. A passing integer clip may still show local shape errors,
fast temporal changes and collisions between those frames. It has no
subframe sampling API.

## Optional checked motion

For a physical job and a range with at least two frames, add the following
line after constructing `settings` in the example. Use the correction
radius appropriate to your shot.

```python
settings.update(schemaVersion=2, maxCorrectionMm=1.5)
```

This ninth field limits how far **each interior vertex** may move from
the straight interpolation of the two fitted keys. Its supported range is
0.001 to 1.5 mm. The clearance and the displacement budget relative to
the original receiver must each be at least 0.001 mm. The number of
substeps comes from the job, 1 to 128 per frame, with a maximum of 16,384
intervals per request. The same byte limits apply to the full clip.
Neither projection nor playback solves the original physical job again.

Integer fits, including the endpoints, are unchanged. Between them the
worker interpolates the original and fitted positions and rounds these
candidates to float32 at the job's sample times. It requires a strictly
positive separation of the uncorrected piecewise linear path from the
captured targets and between receiver faces that share no vertex. It
projects interior points with fixed locks, a 0.027 mm cushion and at most
384 passes. It then checks the rounded positions, including shape and
displacement limits. It checks the actual stored piecewise linear path
over every interval against the requested **unsigned** clearance.
Unresolved bounds, a possible crossing, an invalid triangle or a failed
correction stop the run with a frame and substep when available. Reduce
the range to inspect the shot. Do not increase the cap to hide crossings.

The `checked-linear-substeps` manifest includes the method in `trajectory`.
Each `intervals` entry identifies the **starting frame**, the one-based
substep ending that interval, the absolute zero-based step in the job,
target digests in job order, original and fitted endpoint digests,
correction measurements and both sets of distance bounds. Bounds in
millimetres are capped at 1.25 times the requested gap. The adaptive
search uses 0.0001 mm tolerance and at most 20 levels of subdivision.
Very small margins need care because of numerical roundoff.

An accepted version 2 package with more than one substep per frame adds
`substeps.bin`. It uses the same encoding as the integer streams and
stores only interior fitted samples, ordered by frame then substep.
Knot zero is the first frame. For substep count `s`, knot `k` at a
multiple of `s` uses record `k / s` of `points.bin`. Other knots use
record `k - floor(k / s) - 1` of `substeps.bin`. The last knot is
`(lastFrame - firstFrame) * s`. A rejected diagnostic has null intervals
and no point files. Replay recomputes the integer frames, all applicable
intervals, records and samples from the pinned inputs.

```cpp
if (clip.info().motion()) {
    clip.verifySamples();           // local file checks only
    auto first = clip.knot(0);      // stored float32 XYZ
    auto x = clip.at(frame + 0.5);  // double XYZ, must be inside the range
}
```

Only the captured collider **targets**, moving linearly between their job
samples, are covered. The checks exclude adjacent receiver faces, side or
inside tests, arbitrary animation curves, additional deformers and renderer
motion blur. The original receiver, vertex constraints and shape limits are
checked at sample times. The high mesh provides fit truth at integer frames
only. Neither version guarantees smooth velocities or installs geometry
or textures in Maya.

## Background motion checks in Maya

Use the session controller on Maya's main thread. The following calls are
**separate user actions**. Connect to `jobs.changed` for progress and
`jobs.ended` for the next decision. Return to the event loop after each
request. Read `jobs.phase` and `jobs.message` before enabling another action.

```python
from pyrrha_physics import tasks, clip_meta

jobs = tasks.instance()
motion = jobs.clip

# Following a successful pose inspection of a direct receiver.
jobs.fit_clip(first=24, last=143, refine=True, clearance=1.,
              budget=120., maximum=5., correction=1.5, locked=[])
```

Choose any contiguous subset of at least two captured frames. New jobs use
version 2. An alternative entry point is `refs, skipped = clip_meta.catalog()`
followed by `jobs.verify_clip(selected_ref)`. Catalog discovery only looks at
project-local IDs and checksum sidecars. Check the ID and digest against
your own record when selecting a result. Legacy integer-only clips cannot
be used for this preview.

- Both entry points require a full independent replay. In `clipVerified`
  inspect `motion.ref` and `motion.result`. The latter includes integer
  frame maxima, the source vertex of maximum error, the receiver vertex of
  maximum movement and trajectory bounds. The worst P95 and largest single
  error can be on different frames. The motion witness identifies the
  interval from `frame + (substep - 1) / substeps` to
  `frame + substep / substeps`. Correction is measured at its end.
  A `clipRejected` diagnostic has no motion metrics and no usable points.
- When `motion.ready()` is true, keep its current `motion.token`. On request,
  call `jobs.audit_clip(saved_token)` to check the live meshes. Wait for
  `clipReviewed`. Present `motion.proof` with its current `motion.approval`.
- Only on separate confirmation, with `motion.reviewed()` still true, call
  `preview = jobs.preview_clip(saved_approval)`. This consumes one approval
  and rechecks the live inspection before editing the scene. Starting a new
  inspection replaces the previous approval, even for the same clip.
- Use `jobs.cancel()` while busy. An already published package can remain on
  disk. Use `jobs.release_clip()` to discard a pending scene approval while
  idle. Reverify after reopening a scene or changing the project.

The native read-only operation
`inspect-clip --project ROOT --id ID --manifest SHA` returns one bounded
`summary` record. Locked indices are summarized by count and SHA-256 of
their compact JSON array. Never use a summary as proof of replay. To cancel
a specific replay, pass `--request NONCE` to `verify-clip` and use
`cancel-fit-<NONCE>.request` in the snapshot directory. Choose a fresh
32-character lowercase hexadecimal nonce per invocation.

## Checking the live scene in Maya 2022

After successful independent replay, open the project containing the
original scene, snapshot, cache and package. Enable the same mounted cache
and stop playback. Run the read-only check before using the fitted positions.

```python
import json
from maya import cmds

inputs = dict(cloth=cloth_node, target=receiver_transform,
              clipId=proof["id"], manifestHash=proof["manifestSha256"],
              midpoints=True)
report = json.loads(cmds.pyrCheckFitClip(checkOnly=True, **inputs))
```

The full check blocks the calling thread. For interactive work start with
`begin=uuid4().hex` in place of `checkOnly=True`. Keep that token. Parse the
returned JSON for `total`. On the main thread, call
`cmds.pyrCheckFitClip(sample=token)` once per knot. Each call returns the
completed count. After the last knot, `finish=token` returns the full report.
For a preview decision, use `review=token` to read the report while keeping
the inspection open. The preview command rechecks this live session.
Use `abort=token` on cancellation. Finish and abort close the session.
Use a fresh token for each inspection. The command uses DG contexts and
does not scrub the timeline or add to the undo queue.

- Checks include clip identity and streams, the mounted physical result,
  time inputs, original receiver at bind, source and receiver at each integer
  frame, receiver UVs and the ordered active target geometry at every knot.
  The source and receiver point comparison tolerance is 0.001 mm. The
  target positions, rounded to the capture encoding, must match exactly.
- With `midpoints=True` each active body is also evaluated halfway through
  every interval. The report records the largest deviation from the linear
  target path and a witness vertex. It subtracts target rounding and the
  observed deviation from the interval lower bound. If necessary, it checks
  the actual midpoint geometry directly. Counts are per body. The lowest
  stated margin applies to the sampled times. A curve can still enter and
  leave contact between samples.
- Inspect `sceneChecked`, `integerFrames`, `completed`, `targetLowerMm` and
  `midpoints`. A scene inspection does not replay the fit worker or certify
  a re-simulation with current materials and constraints. Repeat the check
  after editing the scene or switching projects.

## Creating an independent preview

After replay, use the same `inputs` as above with `midpoints=True`.
For a scripted preview, consume the last successful inspection with
`pyrPreviewFitClip` **instead of** calling `finish`. Use a fresh inspection
if the user cancels or the scene changes. The example runs synchronously.

```python
from uuid import uuid4

token = uuid4().hex
details = json.loads(cmds.pyrCheckFitClip(begin=token, **inputs))
try:
    for k in range(details["total"]):
        cmds.pyrCheckFitClip(sample=token)
    # Only run this command after the user chooses to create the preview.
    preview = json.loads(cmds.pyrPreviewFitClip(audit=token))
except Exception:
    cmds.pyrCheckFitClip(abort=token)
    raise
print(preview["shape"], preview["reader"], preview["status"])
```

This creates one `pyrFitClip` and a separate result transform and mesh
with the receiver's face order, UVs and shading assignments. Hide the
original receiver and simulation manually when comparing silhouettes.
The preview keeps the original bind and animation chains intact. Undo
and redo act on the creation as a single edit. To remove it later, delete
only the returned preview transform and reader. Keep the plug-in, project,
template mesh and clip directory available when reopening a scene.

The reader uses the supplied clip ID and digest. It interpolates in world
metres at Maya's evaluation time, converts the points to the output's local
space and reports the maximum round-trip error as `outErrorMm`. Its
`enabled` attribute controls playback. `outStatus` reports `clip`,
`disabled`, `outside` or `invalid` with an explanation. Inactive and invalid
states hide the shape and output an empty mesh. On evaluation the node
checks topology and frame rate, reloads the pinned index if the file
stamps change and verifies the needed sample digests. It does not watch
unrelated files or continuously audit scene edits. A new evaluation is
required after an external edit. Toggle the reader off and on to refresh.
This is a fixed preview of a previously inspected shot. Recheck before
relying on it after editing any of the original inputs.

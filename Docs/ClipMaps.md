# Bake a verified motion sequence

Use a [fitted receiver capture](ClipReceiver.md) from the same project as
the original pose snapshot and accepted [motion clip](FitClip.md). The
worker reads the fixed high-mesh samples and the **actual preview** frame
at each integer time. It never asks Maya to evaluate a scene. It uses
the same bind triangles, subdivision, UV set, raster settings and corner
convention as [pose baking](PoseBaking.md).

## Maya window

In Maya 2022, set the project containing the original results. Open
**Pyrrha > Bake Pose Maps…** and choose **连续贴图…** in the Output tab.

1. Use **连续拟合与预览…** to replay an accepted fit and create an
   independent preview. If the scene already contains that preview, replay
   the matching clip and use the existing mesh. Do not bake a second copy
   of the original low mesh.
2. Under **从拟合预览烘焙**, select the preview. Optionally enable
   **UV 切缝补样** for [seam padding](#seam-padding). Choose **采集并检查**.
   This checks the current scene at the recorded knots, the specified
   target midpoints and the integer map frames. Review the number of
   covered pixels, UV set, output size and risk peaks. Click a frame
   number to move the timeline. The four digits next to it are the image
   number. Each row has its own maximum.
3. **确认烘焙并复核** creates a fresh package and independently replays
   the fit and the pixels. See **工程贴图** for existing packages. A
   saved summary can help locate a problem frame. Choose **独立重算并复核**
   before applying a saved result.
4. Stop at a valid frame. Click **核对预览材质**. This compares the live
   preview to the receiver used for baking. Review the maximum point
   difference and corner direction difference. Changes to the scene or
   selection of another package can invalidate approval.
5. Choose **确认安装预览材质**. After the final file check, only the
   independent preview gets a new shading group. Use textured mode
   (6) to inspect it. Press Undo once to restore previous face materials
   and remove the new nodes. Redo restores the assignment. The material
   check requires an editable local preview with Undo enabled.

This inspection uses a Lambert material, a Raw file node and a tangent
space bump node. It currently accepts **+Y** packages. The green-inverted
variant remains available for external use. Each key selects the image
for that integer frame and holds until the next. The geometry can still
move between keys. The reader controls visibility outside the clip.

Keep the entire Maya project together. A locked string on the placement
node supplies the project-relative first image. Maya may also record an
absolute resolved path in its own external-content metadata. Inspect a
copy before sharing. Maya can still display a cached texture after a file
changes. Recheck the package after edits or a move.

## Seam padding

The default copies the nearest covered color into the padding. For a
smooth cloth surface split into multiple UV charts, check **UV 切缝补样**
before capture to reduce visible filtering errors at the cuts. It needs
a positive padding radius and at least one eligible cut sample. If the
area is too narrow or all the samples are contested, widen the gap in
the UV layout or turn off the option and inspect again.

The first ring estimates the tangent normal at the boundary on the
donor's side. A bounded extension reduces the inward bias of a bilinear
sample. A second ring can reuse that color along a row or column with
the same donor. This step keeps the original normal colors under true
coverage and preserves all risk and distance samples. Ambiguous edges,
conflicting charts and large direction changes keep the nearest color.
The review counts eligible exterior pixels per frame. Quantization and
direction checks can leave some of them unchanged. Review minification,
hard edges and silhouettes on the actual asset.

Changing this setting discards the pending inspection. The project tab
shows the method recorded in the package. Verification reads the optional
`seamPadding` record with algorithm `cutLinear`, version 1 and candidate
count `pixels`. Older packages without that field use nearest colors.

## Maya 2022 background tasks

The controller serializes captures with other jobs. Call each action from
a separate UI event. Use the controller's `changed` and `ended` signals.
Do not block the event loop or wait for a worker on the main thread.

```python
from pyrrha_physics import tasks, map_meta

job = tasks.instance()
maps = job.maps

# Start with a successfully replayed fit and its independent preview.
# Pass a transform or mesh path from the same scene.
job.inspect_maps(preview_path)  # Use seam_padding=True to opt in.

# On completion, present the exact receipt before asking for approval.
if maps.reviewed():
    review = maps.inspection
    approval = maps.approval
    print(review["report"]["texture"], review["report"]["peaks"])

# On explicit acceptance of that review, render and verify a new package.
job.render_maps(approval)

# On successful completion, keep both the ID and the pinned digest.
if maps.ready():
    print(maps.ref.id, maps.ref.stamp, maps.result["bytes"])
```

Capture advances one checked sample per timer tick. It also checks
midpoints. After capture, the three operations run in separate processes.
The approval belongs to one inspection. Restart it after changing inputs,
switching scenes or starting another task. `job.cancel()` cancels the
current task. A late cancellation can leave a complete but unverified
package. No task here assigns a material or replaces a preview.

For a saved package, construct `map_meta.Ref(project, task_id, stamp)`
using the resolved project root and the recorded digest. Call
`job.verify_maps(ref)`. This action replays the package independently
of the open scene. Check `maps.ready()` and `maps.ref == ref` after it ends.
The catalog reads small sidecars for discovery only. The read-only worker
command `inspect-motion-index --project ROOT --id ID --batch SHA` binds the
summary to the chosen manifest and returns `verified=false`. It does
not read the texture files. Verification applies to the captured inputs
and files at the time of replay. A later edit requires a new check.

After package verification, call `job.check_material(maps.ref)`. When
`job.material.reviewed()` is true, present `job.material.proof["capture"]`
and the selected destination. Pass that inspection's
`job.material.approval` to `job.install_material(approval)` only on
explicit acceptance. The final check runs asynchronously. A successful
`materialApplied` result identifies the created nodes. A saved result is
a record of an operation. Query the live scene after undo or redo.

## Run outside Maya

Use the same `PyrrhaBakeWorker` build for inspection, generation and replay.
The three calls below are separate actions. For an interactive tool, wait
for approval of the inspection before starting a render. Run subprocess
I/O on a background thread. The synchronous example is intended for a
separate Python process.

```python
import json
import subprocess
from uuid import uuid4


def execute(worker, project, receipt, mode, *tail):
    nonce = uuid4().hex
    args = [str(worker), mode, "--project", str(project),
            "--receiver", receipt["id"], "--expect", receipt["sha256"],
            *tail, "--request", nonce]
    process = subprocess.run(args, capture_output=True)
    events = [json.loads(line) for line in process.stdout.splitlines()]
    if process.returncode or not events or events[-1]["phase"] != "complete":
        raise RuntimeError(events[-1] if events else process.stderr)
    return events[-1]


inspection = execute(worker, project, receipt, "inspect-motion")
print(inspection["report"]["mapping"], inspection["report"]["peaks"])

# After approval of this exact inspection, use a fresh ID.
task = uuid4().hex
render = execute(worker, project, receipt, "render-motion", "--id", task,
                 "--review", inspection["reviewSha256"])
if render["report"] != inspection["report"] or render["verified"]:
    raise RuntimeError("Unexpected delivery")

# Keep the rendered digest with the task. A second process can verify it.
proof = execute(worker, project, receipt, "verify-motion", "--id", task,
                "--batch", render["batchSha256"])
if proof != dict(render, verified=True):
    raise RuntimeError("Independent replay differs")
```

- For seam padding, append `--seam-padding` to both `inspect-motion`
  and `render-motion` before the optional `--request` pair. Leave that
  flag off `verify-motion` and `inspect-motion-index`. The review digest
  binds the choice. A mismatch stops publication.
- `receipt` is the `capture` object from the Maya command. Check the
  receiver digest against a trusted record. An adjacent checksum alone
  cannot establish the intended input.
- Inspection checks every frame and computes the mapping, risk peaks,
  sizes and a review digest covering the settings and all quantized
  samples. It writes no maps. `uncompressedBytes` counts raw RGB, risk
  and deviation bytes. The deviation stream alone requires
  `deviationBytes`. Allow additional space for PNG output, temporary
  codec files and metadata. The manifest limit is 32 MiB.
- Rendering repeats the measurement, encodes and decodes the PNGs and
  checks all file digests. It publishes the complete new directory with
  one rename. An existing task cannot be overwritten. The completion
  record has `verified=false`.
- Verification recalculates all map values, checks actual decoded RGB
  and deviation bytes and reconstructs the canonical manifest. It also
  replays the original fit, including the checked substeps and target
  records, before a final file pass. No output is replaced. Only this
  successful completion reports `verified=true`. Retain the proof
  separately. Replay checks the captured data. It cannot examine later
  edits to a live scene or predict a new physical solve.
- The process emits one JSON event per stdout line. Drain it continuously.
  `inspectingMotion`, `renderingMotion`, `checkingMotion` and
  `checkingFiles` report the frame about to be processed and the number
  already completed. `checkingFit` reports completed fit frames.
  A failure exits 1 with `failed` and a message. For cancellation write
  an empty `cancel-<nonce>.request` inside the receiver input directory.
  Without `--request` the file is `cancel.request`. Cancellation exits
  2 with `cancelled` if observed before the final operation. Cancelling
  a verification keeps its input package.

## Read the result

Use the project directory `data/pyrrha/clipMaps/<task>`. It contains
`motion.json`, `motion.sha256` and exactly three files per integer frame.
The manifest lists scene times in `frame` and positive image numbers in
`fileFrame`. Image numbers start at 1, regardless of scene time.
For a shot from -1 through 1, image 0002 corresponds to scene frame 0.

| File | Layout |
| --- | --- |
| `normal.0001.png` | Linear RGB8 or RGB16 in the reviewed tangent basis, green sign as recorded in `normalChannels` |
| `risk.0001.png` | RGB8 flags for true coverage, nonpositive tangent Z and distance above the selected threshold |
| `deviation.0001.f32` | One little-endian float32 per pixel in millimetres, top row first |

Read maps as raw data. Use the red risk channel to distinguish coverage
from padding and background. Preserve the third normal component.
A positive-Z reconstruction loses valid folds on some frames. A normal
map cannot correct silhouette error or clearance. Check the largest
individual deviations and seam regions on the actual asset.

For the normal image, convert each of the three integer channels to the range
[-1, 1], apply the recorded green convention and use the interpolated
preview tangent, bitangent and normal columns. Normalize the resulting
world direction. This contract covers the recorded integer frames.
Define subframe and mip behavior in the target renderer.

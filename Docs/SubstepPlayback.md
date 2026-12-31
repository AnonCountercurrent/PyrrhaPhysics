# Cloth playback at solved substeps

A hand moving between whole frames can meet a garment that still shows
the previous frame. First compare the time of the contact reading with
the pose in the viewport. To examine the intermediate cloth poses, use a
new CUDA solve with **Record substeps** enabled. It is off by
default. Existing versions keep their original sampling rate.

## Review a shot in Maya 2022

1. On **Simulation**, select CUDA and set at least two substeps per
   frame. Use the same substep count as the take you want to review.
   Enabling recording changes the saved output. Changing the number of
   substeps changes the physical problem.
2. Check **Record substeps** before running. **Check** shows the
   additional space for one garment. A joint dialog starts with the
   panel setting. After checking the pair, hover over its own checkbox
   for the combined estimate. Set the option in that dialog for the
   joint run. Both garments use the same rate.
3. On **Cache**, mount the new version marked **Substep playback ×N**.
   Old versions remain available. Review both the source and the final
   display surface, especially through a fast pickup or release.
4. Set the timeline to the exact sample. At six substeps per frame,
   `cmds.currentTime(18.5)` displays the third substep after frame 18.
   By default frame 18.58 still uses that pose. At frame 19 the ordinary position
   file supplies the result. Old caches hold frame 18 until frame 19.
   Set the playback increment to 1/N in Maya if needed. Real-time
   playback can skip samples. To inspect every pose use a frame scan
   or step through the times explicitly.

For a [display scan](ShotReview.md), use **Match cache rates** to cover
the recorded grid. The default **Interval offset** of 0% includes both
ends. For additional scans, choose 50% to inspect each midpoint or 99%
to inspect just before each next sample. Positive offsets skip endpoints.
Each pass allows up to 128 subdivisions per frame and
4096 times. At high rates inspect shorter ranges. A sample
between solver times normally uses the most recent recorded cloth pose while
animated transforms may already have moved. A clear set of samples
provides no guarantee about continuous motion.

Maya represents time in discrete ticks. For a sample with zero-based
index i, first frame F and rate N, use `(F * N + i) / N` in scripts with
floating-point division. This gives the same rounded Maya time for the
same sample even if the start of the scan changes. A recorded pose is
available at that tick. One tick earlier still uses the preceding pose.
Keep the original scene frame rate during review.

### Between recorded poses

Start with the default held pose. If the garment lags behind a moving
hand, mount the substep version and enable **Cache → Linear substep interpolation**. For a joint version, switch both garments to their caches
and use **Linear interpolation (pair)**. The change is undoable.
It is stored with the scene and resets when you mount a version again.
A version without recorded substeps always holds its whole frames.

The option linearly blends the two adjacent positions of each simulation
vertex in world space. It runs before Wrap. It affects the displayed mesh
and any bindings taken from it. Both source samples must pass their usual
checks. At an exact solver time only the single recorded sample is read.
The final recorded pose has no successor. The option needs no new solve
or extra position file. It can require two sample reads per evaluation.

Check the final surfaces at the grid, midpoints and near the end of each
interval with the mode you intend to use. A blend has no collision or
stretch solve. A garment moving around a corner can cross it when it
follows a straight chord. A pair of clear endpoints gives no guarantee
for the interior. Keep the default when you need only measured poses.

To switch from Python, pass a cloth node from the mounted version.

```python
import maya.cmds as cmds

cmds.pyrBlendSubsteps(True, cloth=cloth_node)
cmds.pyrBlendSubsteps(False, cloth=cloth_node)
```

The command returns the number of caches changed together (one or two).
For a joint result use either garment. Do not edit the hidden per-node
setting directly.

### What follows the new sampling rate

The cache node reports the first source frame on `outSampleFrame`.
`outNextSampleFrame` is the second source time and `outSampleWeight` is
its weight. With no blending both times match and the weight is zero.
`outSamplesPerFrame` is 1 for whole frames, N for a substep version and
0 when no cache pose was used. Only read the frame if the rate is positive.

The mounted cloth, its Wrap evaluation and the cached pose shown in a
binding check follow the selected mode. Blended samples report both
source frames and the weight of the second. An independent sculpt,
a keyed target or a moving camera can
still change the final view. Review the actual output mesh.

The [collider surface file](ContactRecording.md), integer-frame Goal
copies, ordinary position stream and whole-frame delivery workflows
keep their existing rates. A [joint clearance](Layers.md#maya-2022)
reading and a [drive error](PhysicalJobs.md#drive-coverage) can exist at
a substep even when the optional position file is absent. A recorded
section is a separate option. The position file has no internal solver
state for resuming a simulation.

## Compare shared substeps

1. Mount version A and display a time inside it. In **Cache**, select a
   second result B for the same cloth and click **Compare Caches…**.
   Both versions must have the same topology, vertex count and frame
   rate. They need at least one common frame.
2. Use the default to compare integer frames. For **Compare shared
   substeps**, both versions must contain intermediate positions and
   share at least one full frame interval. The dialog shows the number
   of common samples, including the last frame. The rate is the greatest
   common divisor of the two recording rates. At 6 and 8 the common rate
   is 2. At 6 and 5 only the whole frames coincide. A report can contain
   up to 1,000,000 samples. If the option is unavailable, compare whole
   frames.
3. Set a distance in millimetres and click **Compare**. The worker
   checks both publications, including paired garments, then compares
   the world positions of matching vertex IDs. At each sample it reports
   the largest distance, the lowest vertex ID tied for that distance,
   the linearly interpolated 95th percentile, root mean square and the
   number of vertices strictly above the threshold. A sample counts as
   over the limit if at least one vertex is above it.
4. Click a curve, use the preview control or choose **First** or **Peak**.
   A long sequence shows the maximum in each column. The preview reads
   one actual sample. **Go to frame and select worst point** moves to
   that sample on A and selects its simulation output vertex. The dialog
   rounds typed times to the nearest shared sample and navigates by
   sample index, even when the fraction needs more digits than the
   preview displays. If a file or mount changes, refresh and compare
   again.

The comparison reads measured positions independently of playback
blending. It never creates an intermediate pose or changes the mounted
version. Version differences measure vertex displacement. To inspect a sleeve against an arm, use the final mesh check.

## Compare a vertex selection

1. Start with the whole mesh. A free end may move before the supported
   part of the garment. Keep the same versions, sample rate and threshold
   for the next comparison.
2. On A's mounted **simulation output**, select the vertices to measure.
   Click **Use selected vertices**. The dialog shows the size of the set
   and the total vertex count. Hover over the count for the first IDs.
   Faces, the input mesh and a separate wrapped display mesh cannot be
   used here. If capture fails, the previous set stays in effect.
3. Compare again. At each shared time, the peak, P95, root mean square
   and number above threshold use only these vertices. **First** refers
   to the first sample where any selected point exceeds the threshold.
   The peak ID is the original vertex number on A's output. For a joint
   result, use the output of the garment being compared.
4. Jump to the first crossing and the peak. The dialog retains the
   captured set even when the current Maya selection changes. Click
   **Use selected vertices** again to replace it. **Use whole mesh**
   clears the set. Either change clears the previous measurement. The
   set lasts only for this dialog.

A local comparison still verifies both complete publications and their
paired results. Inspect the whole garment and the final display surface
separately before delivery.

## Worker and storage

Use the matching Maya module and CUDA worker. When invoking the worker
directly, append the option after the path of a new captured job.

```text
PyrrhaCudaWorker.exe run --job <path/to/job.json> --record-substeps
PyrrhaCudaWorker.exe layers --job <path/to/pair.json> --record-substeps
```

Recording requires a physical job with 2–128 substeps per frame.
Diagnostic jobs do not support the option. The input hash and physical
settings are independent of the recording choice. Repeated solves can
still differ numerically. The additional writes and checksums cost time.
The extra bytes for V garment vertices, I intervals (last frame minus
first) and N substeps per frame are

```text
8 + I * ((N - 1) * (12 * V + 64) + 64)
```

For 3,174 vertices over 120 intervals at six substeps per frame this
adds 22,898,888 bytes (21.84 MiB). Sum the two sizes for a pair.
Reserve further space for the ordinary result, inputs and diagnostics.

Each recorded garment has a `subframePositions` entry in `result.json`.
Its fields are `schemaVersion` (1), `path` (`output/substeps.bin`),
`bytes` and `indexHash`. Keep it with the complete job directory. For
a pair retain the group, its publication marker and both garment jobs.
A file from a cancelled attempt alone cannot be mounted.

The file begins with the eight ASCII bytes `PYRSUB01`. Each interval
contains N−1 intermediate poses in time order, each with V world-space
XYZ triples in meters, little-endian float32, in simulation vertex order.
They are followed by N−1 pose checksums. The file ends with one checksum
per interval over its pose checksum list. Checksums are 64 lowercase
ASCII hex characters. The index is bound to garment and job identities,
input and integer output hashes, topology, frame range, rate, vertex
count and substep count. The native reader checks the complete file
before attaching it and rechecks the requested sample during playback.

If recording is declared and its file is missing, truncated or damaged,
restore the complete original job or mount another verified version.
A failed cache evaluation shows the input and a reason on
`pyrCache.outStatus`. An integer-frame read alone cannot verify all
intermediate poses. Never combine streams from separate jobs.

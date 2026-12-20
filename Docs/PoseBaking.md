# Pose normal maps

PyrrhaBakeWorker is a standalone Windows x64 CPU program installed by
the worker build. It uses the operating system PNG codec. It only needs
a pose snapshot and its original physical cache. It opens neither Maya
nor the solver. The diagnostic offset backend cannot supply physical poses.

## What the textures describe

Use a triangle garment and a matching finer simulation surface. At the
binding pose, every high triangle must belong to exactly one low triangle
in a complete, oriented, linear subdivision. Supply the common integer
denominator of the subdivision, including any transition triangles.
The default position tolerance at bind is 0.0005 mm. Material points
are reconstructed with barycentric coordinates. Vertex order may differ.

Select one complete UV set in the unit square. Mirrored islands are
supported. Overlapping interiors, a missing corner, a singular basis
or an unresolvable material point stop the batch. Check the reported
numbers of unsampled islands and triangles at the chosen resolution.
Increasing the resolution can improve these counts. Review contested
padding where unrelated UV islands are close.

For every pose use the same receiver *and the same corner tangent basis*
as the renderer. The world normal is solved in the raw interpolated basis
of normalized corner axes. Renormalize the transformed vector after
decoding. Games that reconstruct positive Z from XY cannot reproduce
nonpositive directions. A different tangent generator, per-pixel
orthogonalization or dropping the handedness can change the shading.
A normal map cannot change the silhouette, hide intersections or close
the gap between an undeformed sleeve and a lifted one.

## Relative directions in C++

The optional CPU codec in `pyrrha/normal_rotation.h` operates on a single
covered texel. Both RGB16 values must come from the same material point
and tangent convention. Keep the original maps for independent checks.

```cpp
pyrrha::NormalFrame frame(neutralRgb, invertGreen);
const auto delta = frame.encode(sampleRgb);
pyrrha::NormalMix mix;
mix.add(delta.code, 0.75);
const auto direction = frame.direction(mix);
const auto rgb = pyrrha::encodeNormal(direction, invertGreen);
```

A zero mix gives the neutral normal. To add poses, accumulate their
codes for this same neutral texel before calling `direction`. Weights
multiply rotation vectors in radians. Do not supply a neutral weight.
The absolute weight sum must stay within 16. Inspect `antipodal` and
`nearAntipode()` for ambiguous or sensitive paths, `back` for
nonpositive target Z, `sideChanged` for a Z sign class changed by
quantization and `mix.exceedsHalfTurn()` for a long blended
rotation. A non-unique half turn uses the first axis of the local frame.
Use `frame.turn(mix, neutralWithDetail)` for a normal that already
contains the neutral shape, in signed tangent coordinates.

Normalize the signed neutral RGB in double precision after applying the
green convention. Pick the coordinate axis with the smallest absolute
`2 * channel - 65535`, breaking ties in XYZ order. The first local axis
is the normalized cross product of the neutral normal and that coordinate
axis. The second is the normalized cross product of the neutral normal
and the first local axis. Each signed 16-bit component gives a rotation
about a local axis in units of pi / 32767. The code -32768 is reserved.
**Decode before filtering.** Local frames may differ across neighboring
texels. Apply spatial filtering to decoded directions and renormalize
in the chosen shading frame. Do not feed the codes to a normal-map node.

For full images, [normal atlases](NormalAtlas.md) store the shared
material footprint, optional region weights and all encoded layers.

## Output tab in Maya

1. Select the cloth or an existing display wrap and open **Pyrrha → Bake
   Pose Maps…**. The same controls are under **Output → 姿势烘焙**.
   Confirm the mounted cache version and frame range. A diagnostic cache
   cannot be used here. If the input is marked as changed, review the
   version in Cache before choosing a pose.
2. Choose **回绑输出** for a reviewed display surface, **原始蒙皮** for
   the unwrapped animated input or **独立低模** followed by **使用所选低模**
   for a separate selected receiver. Pick its UV set. Enter frame numbers
   separated by spaces or commas. Inclusive ranges such as `24-143` and
   `-3--1` can be combined with individual frames. Use disjoint intervals
   of up to 4096 frames each. **加当前帧** adds an integer playhead
   position. Expand the size line to change the dimensions, bit depth,
   common denominator, padding, distance threshold or green inversion.
3. **采集并检查** creates an immutable snapshot. Check coverage, deviations,
   orientation warnings and **逐帧明细**. The contact column applies only
   to checked wrap outputs. The separate process produces no textures
   during inspection. For an independent receiver you can also review a
   [static shape correction](PoseFit.md) here. After installing it, repeat
   capture and inspection before baking. Use [continuous fits](FitClip.md#motion-preview-in-the-manager)
   to preview a separate low mesh over consecutive frames.
4. **确认烘焙** renders the exact reviewed sample set. A different cache,
   edited target or changed settings require review. Use **贴图目录** to
   open the complete delivery. **逐帧明细** can locate a particular frame
   or copy its normal map path.

Keep the dock closed or open while the process runs. The main task bar
reports progress and can cancel the job. Reopening the page restores
the session's latest reviewed choices. Files in previous version folders
remain available even after the session or scene changes. For portability
keep the corresponding physical cache and complete snapshot directory.

## Capture inside Maya 2022

Load the staged module, attach a physical result and enable its cache.
A display wrap must have been bound at the cache start frame. For its
output, inspect the selected contact surfaces and resolve intersections
first. To use the unwrapped skinned input instead, set
`receive_input=True`. For a separate game mesh use a `pyrCloth` node
and pass the target transform or mesh shape explicitly.

```python
from pyrrha_physics import poses

frames = [1, 5, 12]
settings = dict(uv_set="map1", width=1024, height=1024, padding=8,
                bits=16, invert_green=False, deviation_mm=5)
info = poses.preview("pyrWrap1", frames, **settings)
print(info["source"], info["receiver"], info["denominator"])
snapshot = poses.capture("pyrWrap1", frames, **settings)
print(snapshot, snapshot.parent.name)
# For an independent low mesh supply its name and the common denominator.
info = poses.preview("pyrCloth1", frames, target="GameShirt", denominator=4, **settings)
```

Use distinct increasing integer frames inside the mounted range. If the
denominator is omitted Maya suggests the ceiling of the square root
of the high to low triangle ratio. This is a starting value. Enter the
original denominator for graded or irregular subdivisions if different.
The standalone worker verifies all material cells before rendering.

Preview only describes the selected layout and settings. It cannot
certify a set of animated frames. `poses.capture` is synchronous for
scripts. In an event loop construct `poses.Capture` with the same
arguments, call `begin()` once, `step()` once per selected frame, then
`finish()` to get the snapshot path. Call `cancel()` on abandonment.
The command uses independent DG evaluation contexts and watches for
scene changes. Capture does not move the time slider. The source
rest points come from the original cache and the receiver bind points
come from its input at that same time. A wrap output carries the native
contact review of each selected pose.

## Command line

Run from the project root with the staged worker directory on PATH.
The snapshot ID is a freshly captured 32-character lowercase hex key.

```powershell
$inputFile = "data/pyrrha/bakes/$id/snapshot.json"
$lines = PyrrhaBakeWorker inspect --input $inputFile
if ($LASTEXITCODE) { throw $lines[-1] }
$check = $lines[-1] | ConvertFrom-Json
$check.report.capture
$check.report.mapping
$check.report.samples | ForEach-Object { $_.frame; $_.stats }
```

Review the receiver identity, frame list and measurements before continuing.

```powershell
$sha = $check.report.snapshotSha256
$review = $check.reviewSha256
$lines = PyrrhaBakeWorker render --input $inputFile --expect $sha --review $review
if ($LASTEXITCODE) { throw $lines[-1] }
$result = $lines[-1] | ConvertFrom-Json
PyrrhaBakeWorker verify --input $inputFile --expect $sha --batch $result.batchSha256
if ($LASTEXITCODE) { throw "Verification failed" }
```

Each command writes one JSON object per line of stdout. Consume this stream
while the process runs. The final phase is `complete`, `failed` or
`cancelled` with exit code 0, 1 or 2. For cooperative cancellation append
`--request <unique 32 lowercase hex characters>` to any command and create
`cancel-<request>.request` next to the snapshot. Without a request key
the marker is `cancel.request`. Always use a fresh key for a retry.

Inspection checks every pose, source checksum, basis, UV and material
sample without writing textures. Generation repeats this work and
compares the report digest before publication. Keep the two input hashes
and the batch hash in a trusted place. SHA-256 detects changes relative
to the saved values. It does not authenticate a publisher.

## Files in the project

- `cache/pyrrha/<jobId>/result.json` and its positions must remain available.
- `data/pyrrha/bakes/<id>/snapshot.json` records the mounted source, receiver
  identity, wrap binding if applicable, frame numbers, UV set and format.
  The receiver is an explicitly selected mesh, a wrap input, or a checked
  wrap output. Only the last option carries display contact measurements.
  The snapshot represents the recorded cache even after edits to the scene.
- `layout.bin` stores world-space bind positions (float32 metres) and
  triangle indices (uint32), source first, receiver second, then receiver
  UV IDs per corner (uint32) and UV pairs (float32).
- `poses.bin` consists of fixed-size blocks. Each block stores the signed
  int32 frame, source positions (float64 metres), source normals, receiver
  positions (float64 metres), receiver normals, tangents and bitangents.
  Axes are world-space float32 triplets in triangle corner order. All
  binary streams are little endian. The manifest indexes block hashes.
- A successful render publishes the complete `textures` directory once.
  The batch manifest and checksum cover the review and all indexed pose
  manifests. Each `frame-<signed integer>` folder contains `pose.json`,
  `pose.sha256` and the following files.

| File | Meaning |
| --- | --- |
| normal.png | Unsigned linear RGB8 or RGB16. Decode each channel with `2 * value - 1` after normalization to [0, 1]. Undo green inversion if indicated. Use raw texture sampling. |
| risk.png | Linear RGB8 binary flags. R is actual coverage, G marks nonpositive tangent Z, B marks distance over the specified threshold. |
| deviation.f32 | Unclamped float32 distance in millimetres between corresponding surface points. Read only covered pixels. |

All images start in the upper left. Padding copies color from the nearest
covered texel within the radius. It never extends coverage or risk flags.
The PNG writer checks decoded values before publication. Verification
checks stored bytes, dimensions, channel definitions, frame index, review,
snapshot identity, contact records and source cache integrity. It does
not rerun the simulation. Jobs interrupted before publication may leave a
private `.partial` folder. A retry leaves that folder untouched. After
publication capture a new snapshot for a new batch.

# Normal atlas

The CPU implementation in `pyrrha/normal_atlas.h` extends the
[single-texel rotation codec](PoseBaking.md#relative-directions-in-c)
to a fixed UV layout. Use the same raw linear RGB16 convention and
receiver topology for every image. Verify the association to the original
material and rig before packing. Do not resample across UV charts.

Build a `MaterialRaster` for the bind geometry and set its padding radius
before constructing the atlas. Each source face, receiver face and UV
island needs coverage. Padding must be uncontested. For multiple regions
pass a partition of unity for each receiver vertex, in vertex-major order.
The builder interpolates at each covered material point, quantizes cumulative
sums and takes differences so that the final region is always nonnegative.
Pass an empty weight array for a single region.

```cpp
pyrrha::NormalAtlas atlas(grid, receiverFaces, {2, weights}, neutral, false);
atlas.add(first);
atlas.add(second);
const auto packed = pyrrha::NormalArchive::pack(atlas);
const auto restored = packed.unpack();
const auto result = restored.mix({{0.75, 0.1}, {0.25, 0.6}});
```

Rows in the coefficient table are regions. Columns are non-neutral layers
in insertion order. The sum of absolute coefficients per row cannot exceed
16. Each pixel uses the convex combination of these rows. Zero rotation
preserves the original neutral pixel exactly. The output is a complete
RGB16 image with padding, a covered pixel count for nonpositive Z and a
count for rotations longer than half a turn. Keep the original endpoint
images for measuring changes due to quantization. Complete all `add` calls
before parallel read-only evaluations. Operations accept a cancellation
callback which may throw. A failed addition leaves the previous layers intact.

## Inspect a selection

Start with two or more previously verified [baked poses](PoseBaking.md).
They may come from a single batch or multiple batches in the same project.
Keep the mounted physical cache and the full snapshot folders available.
Give each selection a new 32-character lowercase hexadecimal ID. In
`data/pyrrha/atlases/<id>/` write UTF-8 `selection.json` and its matching
`selection.sha256` with a lowercase SHA-256 value and one LF.

```python
import hashlib, json, uuid
from pathlib import Path

def pose(name, frame, snapshot, snapshot_sha, batch_sha):
    return dict(name=name, frame=frame, snapshotId=snapshot,
                snapshotSha256=snapshot_sha, batchSha256=batch_sha)

def select(project, neutral, layers):
    key = uuid.uuid4().hex
    choice = dict(format="pyrrha.normalSelection", version=1, id=key,
                  allowDistinctNodes=False, neutral=neutral, layers=layers,
                  regions=["All"], weights=[])
    folder = Path(project) / "data" / "pyrrha" / "atlases" / key
    folder.mkdir(parents=True)
    data = json.dumps(choice, allow_nan=False).encode("utf-8")
    stamp = hashlib.sha256(data).hexdigest()
    path = folder / "selection.json"
    path.write_bytes(data)
    path.with_suffix(".sha256").write_bytes((stamp+"\n").encode("ascii"))
    return path, stamp
```

Supply the neutral record and a list of one to 64 layer records produced
by `pose`. Use unique names and distinct snapshot/frame pairs. Use the
two saved hashes from the reviewed render. To supply regional masks
specify 2 to 16 region names with a flat list of weights, one row per
bind vertex. Region and layer order are significant. Keep names within
128 UTF-8 bytes without slashes, control characters or outer spaces.

```powershell
$lines = PyrrhaBakeWorker inspect-atlas --input $path --expect $stamp
if ($LASTEXITCODE) { throw $lines[-1] }
$check = $lines[-1] | ConvertFrom-Json
$check.report.material
$check.report.poses
```

Inspection recomputes full map values from each selected snapshot after
checking the original cache, texture batch, actual PNG samples and
deviation bytes. It writes no output. Keep the returned `reviewSha256`.
Review the actual node identities, selected frames and rotation warnings.
For independently recreated nodes, set `allowDistinctNodes` to true only
after confirming they represent the intended material. A different bind
layout, UV set, receiver kind, sampling, texture settings or frame rate is
still rejected. A matching layout alone does not certify the suitability
of a pose as a driver or the stability of the simulation.

## Publish and verify

After review, use the same selection file and both digests. The new
`atlas` directory appears next to the selection only after all sources
are checked again and the staged package has been read back.

```powershell
$review = $check.reviewSha256
$lines = PyrrhaBakeWorker publish-atlas --input $path --expect $stamp --review $review
if ($LASTEXITCODE) { throw $lines[-1] }
$receipt = $lines[-1] | ConvertFrom-Json
$manifest = Join-Path (Split-Path $path) 'atlas/atlas.json'
$expected = $receipt.atlasSha256
PyrrhaBakeWorker verify-atlas --input $manifest --expect $expected
if ($LASTEXITCODE) { throw "Invalid atlas package" }
```

Save `atlasSha256` independently. Move the three files `atlas.json`,
`atlas.sha256` and `layers.bin` together. The first item in
`report.poses` describes the neutral image. Remaining entries match the
rotation layers. Preserve the receiver UVs and tangent generator.
Standalone verification checks the packet, neutral, risks and metadata
without reopening physical inputs. To recheck the original poses use
`inspect-atlas` in the original project and compare the returned review
digest with the approved one.

Each command reports progress and a final JSON line. Use a fresh
`--request` token as in [pose baking](PoseBaking.md#command-line) and
place the cancellation marker beside the specified input. A cancelled
or failed publish does not replace a previous version. After a crash,
leave any staging folder alone and create a new selection if needed.
A second publication of the same selection is rejected.

## Mix portable images

A mixed image is a shading input. Its coefficients are external to
the atlas. Validate the posed receiver geometry, contact and tangent
basis separately. The following example exports neutral and a 75%
response from the first layer. Give the function the manifest path
and the digest saved at publication. It works with a moved atlas.

```python
import hashlib, json, uuid
from pathlib import Path

def mix_request(project, manifest, expected):
    raw = Path(manifest).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Atlas changed")
    report = json.loads(raw)["report"]
    neutral, *layers = [v["name"] for v in report["poses"]]
    regions = report["regions"]
    key = uuid.uuid4().hex
    frames = []
    for frame, value in [(1, 0.0), (2, 0.75)]:
        table = [[value] + [0.0] * (len(layers)-1) for _ in regions]
        frames.append(dict(frame=frame, coefficients=table))
    job = dict(format="pyrrha.normalMix", version=2, naming="sequence", id=key,
               atlasSha256=expected, neutral=neutral, layers=layers,
               regions=regions, samples=frames)
    folder = Path(project) / "data" / "pyrrha" / "mixes" / key
    folder.mkdir(parents=True)
    data = json.dumps(job, allow_nan=False).encode("utf-8")
    stamp = hashlib.sha256(data).hexdigest()
    path = folder / "mix.json"
    path.write_bytes(data)
    path.with_suffix(".sha256").write_bytes(stamp.encode("ascii") + bytes([10]))
    return path, stamp
```

Use strictly increasing signed 32-bit frame numbers. The limit per
request is 4096 samples and 16 MiB of JSON. Keep regions in row order and
non-neutral layers in column order. The matrix may change each frame.
The absolute weights in each row must sum to at most 16. The worker
checks the array dimensions and labels. It cannot infer the correct
numbers for a joint or identify counterposed contacts.

```powershell
$lines = PyrrhaBakeWorker mix-atlas --input $mixFile --expect $mixStamp --atlas $manifest
if ($LASTEXITCODE) { throw $lines[-1] }
$receipt = $lines[-1] | ConvertFrom-Json
$mixed = Join-Path (Split-Path $mixFile) 'textures/mixed.json'
PyrrhaBakeWorker verify-mix --input $mixed --expect $receipt.mixSha256 --atlas $manifest
if ($LASTEXITCODE) { throw "Mixed maps differ from the requested data" }
```

The new `textures` folder contains `mixed.json`, its SHA-256 sidecar and
two linear PNGs per frame. Version 2 uses `naming="sequence"`. Each
output has the requested signed `frame` and a positive `fileFrame` from
1 to the sample count in request order, padded to four digits in filenames.
Use `fileFrame` on the texture node. For example, frames -8 and 12 give
file frames 1 and 2. The first image `normal.0001.png` contains RGB16
directions using the original green convention. `risk.0001.png` contains
RGB8 flags for coverage, decoded nonpositive Z and a summed rotation
longer than half a turn. A flag is 255 when set. Background and padding
are zero in all three mask channels. No new physical distance is measured.
The verifier uses the atlas and coefficients embedded in the mixed
manifest to recompute both images for each frame. It requires neither
the original high-resolution cache nor a Maya installation.

### Earlier output

Version 1 requests omit `naming`. The same verifier reads their original
signed scene-frame labels with at least six digits, for example
`normal.-000008.png`. In our Maya 2022 tests the file node missed the
first nine single-digit frames in a six-digit sequence. Minus signs
could also be interpreted as a fixed prefix. To use an old selection
as a Maya sequence, export a new v2 job with the original coefficients.
Keep the old files and receipt together.

## Maya window

Open **Pyrrha > Normal Atlas…** or **褶皱图层与混合…** on the pose
output page. Set the Maya project first. The window scans the project
in the background and leaves the selection, shading and time alone.
The window and the Manager share progress and cancellation. Closing
the window leaves the running job active.

1. In **组装图层** filter by batch ID, shape ID, UV set or frame. Use
   **本次烘焙** for the last batch in this session. Hover over a row
   for IDs, digests and warnings. Missing or incomplete jobs appear in
   **跳过记录**. A candidate still needs full inspection.
2. Select a row, name the pose and use **加入图层**. The first row is
   neutral. Add the other poses and reorder with **上移** and **下移**.
   Double-click a name to edit. If source or receiver nodes differ,
   check that they really describe the same material and rig before
   enabling the checkbox. This page creates a single full-surface
   region. For bind-vertex masks see [Maya scripting](#maya-scripting).
3. Use **检查图层** and inspect the result and **检查明细**. Check
   the actual position in the stack, the identities of the source
   nodes, nonpositive Z, near-antipodal directions and changes of
   side. A large rotation can be ambiguous even on a valid material
   layout. Changes to the stack invalidate the approval.
4. **确认发布** creates a new package. Save its ID and digest separately.
   In **混合输出** choose an existing package and press **核验图层**.
   A newly published package has already passed the same check.
   Compare the displayed package and tooltip with your saved receipt.
5. Set a frame and click **追加帧**. The first frame is neutral. Later
   frames copy the last table. Each column is a non-neutral layer.
   Each row is a frame and region. Double-click a coefficient to edit.
   **整帧归零** clears the entire selected frame. **只用选中层** sets
   all regions of that frame to the selected column's endpoint.
   A different package clears the coefficient table.
6. **输出混合贴图** writes the listed frames only. Use **核对输出** to
   recompute them, **输出明细** to inspect warnings and **任务目录**
   for files. No in-between frames, shader assignments or joint
   bindings are inferred. Check the projected mesh separately.

## Maya scripting

Use the session controller from the Maya main thread. Each command
returns immediately. Wait for the controller's `ended` signal and inspect
`phase` and `message` before running the next block. Calling `cancel()`
requests cooperative cancellation. The Manager can be closed while the
worker runs. Changing scenes invalidates the pending review. After a
lost connection or late cancellation, check for an existing package
and verify it before starting a new job.

```python
from pyrrha_physics import atlas, tasks
controller = tasks.instance()
job = controller.atlas
db = atlas.catalog()
for candidate in db.poses:
    print(candidate.id, candidate.frame, candidate.shape, candidate.uv,
          candidate.bits, candidate.covered, candidate.back)
print(db.skipped)
```

The catalog contains metadata candidates. Pass an absolute project
path to `atlas.catalog(project)` to scan in a background thread without
calling Maya from that thread. Use the following with two deliberately
chosen candidates from the current project. For regional weights use
`regions=("Arm", "Body")` and a flat `weights` iterable in receiver bind
vertex order. Only pass `allow_distinct_nodes=True` for known equivalent
nodes.

```python
def inspect(neutral, bent):
    choice = atlas.Selection([(neutral, "Rest"), (bent, "Bend")])
    controller.inspect_atlas(choice)
```

After `atlasReview`, read `job.report`, check the exact source poses and
rotation warnings and save the review value. Only after approval call
`controller.publish_atlas(saved_review)`. On `atlasPublished`, save
`job.verified.id` and `job.verified.stamp` independently. To reopen in a
later session choose the matching entry from `db.atlases` and call
`controller.verify_atlas(ref)`. Continue after `atlasVerified` or
`atlasPublished`.

```python
ref = job.verified
assert job.can_mix(ref) and ref.poses == ("Rest", "Bend") and ref.regions == ("All",)
controller.mix_atlas(atlas.Mix(ref, [(1, [[0]]), (12, [[0.75]])]))
```

When the phase is `mixed`, save `job.mixed.id` and `job.mixed.stamp`.
The textures and receipt are in `job.directory`. Use
`controller.verify_mix(atlas.MixRef(ref, saved_id, saved_stamp))` and
wait for `mixVerified` to check those exact files again. None of the atlas
commands install a shader, change the animation or modify the scene.

### Timing a Maya file node

After a successful version 2 export or verification, obtain the normal
path and timing using `relative, keys = job.mixed.sequence()`. Keep this
path relative to the matching project. Our Maya 2022 tests used a short
workspace alias for paths that the host could not resolve with its
current code page. Pass the relative path to the Maya file node, even
if the worker used a longer absolute path. For an empty, dedicated file
node the following example sets only the normal sequence and time keys.
It changes the scene. Use an unconnected node created for this purpose.

```python
from maya import cmds

def configure_normal_sequence(node, output):
    path, keys = output.sequence()
    cmds.setAttr(node + ".ignoreColorSpaceFileRules", True)
    cmds.setAttr(node + ".fileTextureName", path.as_posix(), type="string")
    cmds.setAttr(node + ".colorSpace", "Raw", type="string")
    cmds.setAttr(node + ".useFrameExtension", True)
    for time, index in keys:
        cmds.setKeyframe(node + ".frameExtension", time=time, value=index,
                         inTangentType="linear", outTangentType="step")
```

Keys hold the previous sample between listed frames. Check actual
resolved filenames, UVs, tangent conventions, filtering and receiver
geometry before using the material. Results for omitted frames have
no separate geometric validation.

## Binary layout

`pyrrha/normal_archive.h` supplies the byte vector and its separate SHA-256
digest. A reader needs an independently pinned digest and a trusted manifest
linking material layout, region order, layer identities, controls and basis.
The bytes carry no scene path or joint names. The header starts with the
eight ASCII bytes `PYRNORM1`, followed by eight little-endian uint32 fields.

| Order | Field | Range |
| --- | --- | --- |
| 1, 2 | Width, height | 1 through 8192 |
| 3 | Regions | 1 through 16 |
| 4 | Layers after neutral | 0 through 64 |
| 5 | Invert green | 0 or 1 |
| 6 | Covered count | 1 through pixel count |
| 7 | Padded count | 0 through remaining pixel count |
| 8 | Reserved | Zero |

All planes start at the upper left and use row-major order. All multibyte
values are little endian. The following sections have no alignment gaps.

1. Two bits for each pixel, low bits first within each byte. Values 0,
   1 and 2 mean background, covered and padded. Value 3 is invalid.
2. One uint32 linear donor index for each padded pixel in encounter order.
   Each donor must be covered. The material raster chooses the nearest
   covered center, breaking ties by the smallest row-major address.
3. For each covered pixel, three unsigned 16-bit neutral channels, followed
   by the first region weights as uint16 fractions of 65535. Omit the last
   weight and compute it by subtracting the others from 65535.
4. For each layer, write an array of signed 16-bit rotation pairs for all
   covered pixels. Follow that array by four bits for each covered pixel.
   In increasing bit order these flag original nonpositive Z, rotation over
   170 degrees, antipodal ambiguity, and a change of Z side after encoding.
   The first pixel occupies the low nibble.

Each bit plane ends on a byte boundary with unused bits set to zero.
Background RGB is (32768, 32768, 65535). Its masks and codes are zero.
Padding copies the donor's neutral, masks and codes. Only covered texels
carry risk flags. Unpack checks the exact byte count, hash, allocation
budget and structural constraints. It cannot establish authorship, recover
lost source directions, or prove that a donor is geometrically nearest
without the original layout.

The default unpack limit of 1 GiB covers the expanded array payload. A
caller should separately budget input bytes, working memory and output.
The archive is for interchange. Decode per material sample before spatial
filtering. These coordinates cannot be sampled as a pair of normal-map
channels.

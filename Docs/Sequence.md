# Portable deformation sequences

A sequence samples **one mounted result**. Choose the simulation cloth or
one of its display wraps. The exporter uses the current scene's evaluated
shape, with the result active, regardless of viewport visibility. It does
not change Maya's current frame or selection. It does not launch a solve.
Start by confirming the scene and cache in Physics Manager.

## In Physics Manager

1. Attach the version to deliver and switch the cache on. Use the Cache
   page to compare inputs if needed. The Output page displays the mounted
   version, its rate and range, and the comparison status. An old version
   can deliberately be exported. The comparison concerns simulation data.
2. Choose **Pyrrha > Export Deformation…**, or use **输出变形序列…** under
   Cache or **输出此回绑…** under Wrap. Confirm the target at the top of
   **输出** (Output). A selected wrap on the same cloth has its own point
   order and UVs. A diagnostic cache stays labelled **诊断数据**.
3. Set the first and last frames, position space and UV set. Leave
   **另存绑定输入** checked for a separate input pose. Leave
   **同时生成 Alembic** checked for conversion with Maya's own interpreter.
   Unchecked wraps require a separate opt-in. Any failed contact review
   blocks export.
4. Click **检查输出**, review the exact target, point count and sample
   range, then **确认输出**. The initial check examines the first pose.
   The complete check runs while sampling. Changed targets, versions
   and options require another check.
5. The footer tracks sampling, writing and independent readback. Closing
   the manager keeps the task running. Reopen it to cancel or locate
   results. **序列目录** opens the validated sequence. **Alembic 目录**
   appears after verified publication. The latest output links remain
   labelled with their original target when the scene changes.

While Maya is still sampling, editing the target, changing its inputs
or opening a new scene invalidates the capture. Once the sequence is
published, the external conversion is independent of the current scene.
Cancellation or failure during conversion keeps the complete sequence.
The last-mile Alembic steps and portability limits are described in the
[Alembic guide](Alembic.md).

## Maya Python 3

```python
from pyrrha_physics import sequence

source = "pyrWrap1"    # Or the name of a pyrCloth
settings = dict(start=20, end=90, include_bind_pose=True, space="object")
info = sequence.preview(source, **settings)
print(info["source"], info["target"], info["mesh"])
path = sequence.export(source, **settings)
print(path)
```

- Use an inclusive, integer subset of the mounted cache. The default
  covers the whole result. The frame rate must match the current scene.
- Use `space="world"` (default) or `space="object"`. All positions are
  in metres. No linear unit conversion is needed in the reader.
- The optional bind pose is the **current scene's animated input** at the
  wrap's binding frame or the simulation cache's start frame. It is a
  separate record, even if a motion sample has the same frame number.
  It is not a stored historical rest mesh or a promise of a skeleton bind.
- Omit `uv_set` to read the evaluated mesh's current set. Pass its name to
  request a specific set. Topology and UV data must remain constant. The
  Maya triangulation is sampled separately for every frame.
- An inspected wrap must report `clear` or `adjusted`. For a deliberately
  uninspected wrap only, use `allow_unchecked=True`. This flag cannot
  override failed inspections. The simulation shape and bind input have
  no separate display contact review. The status `notReviewed` says nothing
  about self-collision, motion between frames or solver contact tests.
- The input fingerprint identifies the job that produced the cache.
  Export verifies the mounted bytes and actual result shape. It does not
  recompute the current simulation input hash. Use **核对输入** in
  the cache workflow to check for stale inputs. Diagnostic results are
  labelled with the backend `diagnostic.offset`.

For a UI, create `job = sequence.Export(source, **settings)`. Call
`job.begin()` once, then `job.step()` once per sample on Maya's main
thread. When `job.completed == job.info["sampleCount"]`, call
`path = job.finish()`. Call `job.cancel()` on cancellation or failure.
A sequence has a private ID, so a stale request cannot finish another
export. Relevant edits and scene changes invalidate an open export.
A failed run may leave a hidden partial directory for diagnosis. Only
a successfully published directory is a sequence.

See [Alembic for a Maya pipeline](Alembic.md) to exchange a published
sequence with a tool that reads Ogawa mesh archives.

## Read without Maya

Put `Source/Python` or the installed module's `scripts` directory on
`PYTHONPATH`. The standalone reader only uses the Python standard library.

```python
from pyrrha_sequence import Sequence

seq = Sequence(path)   # sequence.json or its directory
print(seq.mesh.vertex_count, seq.mesh.uv_set)
bind = seq.bind_pose()  # None when the optional record was omitted
for t in seq.frames:
    frame = seq.frame(t)
    positions = frame.world()
    print(t, frame.info["status"], positions[:3])
```

The constructor verifies the manifest, layout and every frame. To check
only requested samples, use `Sequence(path, verify=False)`. Every random
access still checks that sample's digest. Checksums detect changes and
incomplete data. They do not authenticate who published the files.

## Version 1 layout

All four files are under `data/pyrrha/sequences/<id>` within the Maya
project. The output name is a fresh 32-digit hexadecimal ID. No absolute
project paths are embedded. Arrays are contiguous and little-endian,
without padding. All indexes are zero-based. Y is up.

| File | Contents |
| --- | --- |
| `sequence.json` | UTF-8 metadata with source job, topology and file hashes, target identities, frame range and ordered sample records |
| `sequence.sha256` | Lowercase SHA-256 of the exact manifest bytes plus a line feed after the 64 digits |
| `mesh.bin` | Face sizes, vertex indexes by corner, UV indexes by corner, then interleaved UV pairs |
| `samples.bin` | One fixed-size block per sample, in manifest order |

In `mesh.bin` the three index arrays use unsigned 32-bit integers. Their
lengths are `faceCount`, `cornerCount` and `cornerCount`. A whole face can
have no UVs, indicated by `0xffffffff` for each of its corners. The UV
table contains `uvCount` pairs of 32-bit floats.

Each sample block contains `vertexCount` triples of 64-bit floats followed
by `triangleCount` triples of unsigned 32-bit offsets **into the corner
array**. The triangulation follows the sampled shape. The vertex and UV
indexes of triangle corner `k` are `mesh.corners[frame.triangles[k]]`
and `mesh.uv_ids[frame.triangles[k]]` respectively. This preserves seams
and changes of diagonal without changing the point order. Faces with
holes and changing UVs or polygon connectivity are unsupported.

Sample records give the original Maya frame, role, transport status,
contact report, digest and object-to-world matrix. The optional
`bindInput` comes first. Motion then covers each integer frame in the
requested range. Time in seconds is the frame divided by `fps`. The 16
matrix entries are in row-major order, with translation in metres in
entries 12–14. Multiply an object-space point as a row vector by this
matrix once. World-space positions already include the transform.

## Reproduce

Run `ctest --preset maya2022 -R maya.sequence --output-on-failure` or
`ctest --preset maya2025 -R maya.sequence --output-on-failure`.
For a full checked hem take, run `mayapy -B Tests/Maya/sequence_take.py
<checked-directory-name>` with the test project and Maya module path
configured. The script writes a new report directory. Run
`python -B Tests/Core/sequence_take.py <report-directory>` in a separate
Python environment with NumPy. It compares both meshes with Maya's
world-space evaluation, the published simulation and the earlier
contact inspection. It also compares both polygon and UV arrays.

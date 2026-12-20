# Capture an animated normal-map receiver

A fitted clip changes the receiver's shape and its tangent frame. Prepare a
separate capture for the actual preview. Keep the [pose snapshot](PoseBaking.md)
and [motion clip](FitClip.md) available in the same project. Use a verified
version 2 clip of a direct mesh. Reinspect the live scene, the preview mesh
connection and the UV set before accepting these samples.

## Data and checks

`data/pyrrha/clipReceivers/<id>` contains `receiver.json`, `receiver.sha256`
and `receiver.bin`. Use a fresh 32-character lowercase hexadecimal ID.
The manifest digest is SHA-256 of the exact file bytes. Keep the trusted
digest with the task. The sidecar contains the same lowercase hexadecimal
value followed by one newline. IDs resolve within the project. The compact
version 1 index records the clip digest, source snapshot and settings,
template layout identity, preview shape ID, reader ID, frame range, sample
rate and one digest per integer frame. Do not reserialize it.

Each record in the little-endian binary stream contains the following arrays
in order with no padding.

| Field | Elements | Type |
| --- | --- | --- |
| Scene frame | 1 | signed int32 |
| World points in metres | 3 per vertex | float64 |
| World normals | 3 per face corner | float32 |
| World tangents for the selected UV set | 3 per face corner | float32 |
| World bitangents for the selected UV set | 3 per face corner | float32 |

The frame number can be negative. The offset is
`(frame - first) * bytesPerFrame`. A triangle contributes three consecutive
corners in the template's order. The file stores no subframe directions.
The record limit is 256 MiB, the stream limit is 16 GiB and the manifest
limit is 2 MiB. Existing clip duration and motion limits also apply.

The capture checks integer frames in order, validates the original high
and low point digests against the fit and compares preview positions with
the fitted stream within 0.001 mm per vertex. It checks topology, triangle
area, axis length and handedness at corners. It reads each new record back
before returning to the caller. The staging directory becomes visible under
its final ID only on a successful finish. To cancel, destroy the capture.

## Maya 2022 command

Create or reopen an independent fitted preview. Use the original scene
and project after verifying the clip. Stop playback. Pass the cloth,
original low receiver and actual preview separately. The command
performs a new motion inspection, including midpoint checks, while it
collects each integer frame in the same evaluation context.

```python
import json
from uuid import uuid4
from maya import cmds

token = uuid4().hex
capture = cmds.pyrCaptureFitClip
options = dict(cloth=cloth_node, target=original_receiver,
               preview=preview_shape, clipId=proof["id"],
               manifestHash=proof["manifestSha256"])
info = json.loads(capture(begin=token, **options))
try:
    for index in range(info["total"]):
        completed = capture(sample=token)
    review = json.loads(capture(finish=token))
except Exception:
    capture(abort=token)
    raise
receipt = review["capture"]
print(receipt["id"], receipt["sha256"], receipt["maxErrorMm"])
```

This script runs synchronously. In an interactive tool, call each
`sample` on a separate main-thread event. The returned count covers
knots, including substeps. Inspect `integerFrames` for the number of
receiver samples. Cancel with `abort` and a matching token. Do not
reuse IDs. Leave the original clock, inverse transform, mesh and
visibility connections intact. The reader checks the pose, face order,
named UV set, per-corner assignments, local point edits and preview
status. A change to a watched input or project can invalidate the
session. A new scene or cancelled session discards its staging files.

The live check covers the physical surfaces at the times described in
[fit clips](FitClip.md). It does not verify the artistic intent of
custom normals, shader graphs or render-time displacement. Check the
capture again after editing the source, timeline or preview.

After capture, see [bake and independently replay a full sequence](ClipMaps.md).

## Native consumption

```cpp
#include <pyrrha/clip_receiver.h>

pyrrha::ClipReceiverInput receiver(project, id, digest, check);
const auto& original = receiver.snapshot();
const auto& mesh = original.mesh();
auto frame = receiver.sample(sceneFrame);
auto high = frame.source(mesh);
auto preview = frame.receiver(mesh);
```

Keep the receiver and frame alive while the views are in use. Build the
material map and UV raster from the **original** bind layout and settings.
Use the preview for the animated points and axes. The reader checks the
physical result, clip files and index at open. Each requested sample
rechecks the capture digest, the corresponding original snapshot record
and both integer clip streams. Opening alone does not check every receiver
record. Singular interpolated directions can still fail at rasterization.

File hashes establish consistency relative to a trusted receipt. The
native reader has no access to the current Maya graph. It cannot certify
the measured axes, independent replay of a fit or subframe contact in
the live scene. Record those checks separately. New shading results do
not alter the shape or eliminate any remaining geometric error.

## Compare a saved receiver to the live preview

`pyrCheckMapPreview` uses the same incremental begin, sample, finish and
abort protocol. In addition to the cloth, low target, fitted preview and
clip reference, pass `receiverId` and `receiverHash` from the verified
motion map review. Each begin token is a new temporary session. The
command writes no package. After visiting every sample, `review=token`
returns a provisional comparison while keeping the edit watches active.
Finish with `finish=token` to recheck and release, or `abort=token` to
discard the session. The controller consumes the final comparison
immediately before the material operation.

The comparison checks the original fit, target observations, UV layout,
mesh connections and the captured receiver at each integer time. The
maximum allowed point difference from that receiver is 0.000001 mm.
The maximum Euclidean difference of each stored float normal, tangent
and binormal from the corresponding live direction is 0.000001. Small
rounding differences are possible when reading Maya face tangents again.
These thresholds are specific to the preview check. Independent package
replay still requires exact agreement with the sealed data.

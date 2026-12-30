# Inspect a failed contact check

For an unsuccessful physical job, keep the whole job directory. Some
failures now have a diagnostic at `contact-failure.bin` beside `job.json`.
It records the first rejected simulation substep for a tracking or clearance
failure in the contact check. It cannot be attached to a cloth node, replayed
as output, used to resume a solve or exported as a successful frame.

## In the Maya manager

After a contact failure use **复核首错子步…** in the task footer. For earlier
jobs, open **缓存** and choose **失败记录**. This list uses failed physical
jobs for the current garment UUID in the current project. Both members of
a failed group list the same **联合** entry. A saved scene
with the same garment can have different input animation. The original
job, including its own animation samples, supplies all measurements.

Selecting an entry starts CPU verification. Use **取消复核** to stop it,
**重新复核** to repeat, and **技术信息** for the task directory, hashes
and worker message. Missing recordings have only the original status.
An unreadable or mismatched recording does not enable scene actions.
Reopen the dialog after changing projects, scenes or garments.

On success the heading still indicates a failed solve. Expand each body
for separate animation target and simulation proxy distances and margins.
The first rejected body is marked **首错**. Choose a body or either of
its rows to see the vertex with the largest tracking error. The actions
**定位输入对象** and **仅跳到动画时间** explicitly select an input or
change the current time when the object and scene are still available.
Neither switches caches. The viewport may be showing a different,
previously mounted result. A subframe of that result cannot reconstruct
the rejected geometry.

### Inspect either garment

For a joint failure, the report names garments A and B in cloth ID order.
These labels do not imply physical depth. The group ID in the report can
differ from the ID of the currently mounted playback. The line above the
table gives the distance between the two garments and both local triangles
at that minimum. Each target or proxy row has its own nearest garment and
local face. The first row in a body defaults to the animation target.

**选择 … 面** in the report and **选择此面** in the gap window select the
matching local triangle on the current display mesh. They verify both
source topologies and check the actual polygon vertices before selection.
The time and playback version stay fixed. A missing mesh still allows
reading the original sample from the remaining garment. A deliberate
switch of active garment invalidates the previous report.

### Zoom into an original sample

Select a row and click **查看剖面**. The figure uses the failed sample
even while a different version is playing. The first two modes center on
the closest cloth and target or cloth and proxy points. The third centers
on the two positions of the worst-tracking vertex. The colored markers
show the actual points. A minimum in one mode can be elsewhere in another.
The two screen axes have the same millimetre scale. No mesh or camera is
added to Maya.

Change the body in the section window or the report table. Select an angle
around the measured line and a half-width in millimetres. This reads a
new cross-section. The figure shows the effective extent below the plot.
The ruler indicates the distance per grid square. Use the wheel or zoom
buttons to magnify the current data, drag to pan and double-click to
reset. Hover for triangle IDs. In a joint review the two cloth traces have
separate colors and local IDs. Adjacent triangles can share a segment.
A blank region means the displayed cut has no line there. Do not infer
the absence of collisions elsewhere.

### Measure fabric between two colliders

With two or more recorded bodies, choose **检查夹层** in the report.
The selected collider supplies the start. Choose the other body as the
end. **互换** swaps them. The two rulers share a scale in millimetres
and each starts at zero. They show one shortest segment between the two
animation targets and another between the actual proxies. The endpoints
can be at different locations. These segments can also be far from the
minimum fabric clearance in the main report.

Click a marker or select its table row to read the original cloth triangle,
the distance from the start, and the intervals on either side. The first
and last intervals end at the colliders. The table keeps separate rows
even when the drawn positions are too close to distinguish. The order
numbers start at one. The mesh indices start at zero.

Solid markers indicate a subset of crossings whose triangles share no
vertices with each other. Hollow markers remain in the table. A sharply
folded region can have three crossings yet only two independent faces.
With self contact disabled only one crossing contributes.

The lower bound assumes these faces continue to cover the same segment
and retain their thickness. It includes the two required outer clearances
plus half the sum of adjacent face thicknesses for each internal interval.
For a conservative test each term is reduced by 0.001 mm and clamped to
zero. A deficit suggests increasing the gap or letting a fold move aside
first. Extra width can coexist with insufficient clearance on one side.
An empty segment gives no information about nearby fabric. There may be
several shortest segments. This tool does not change solver acceptance.

For local development, the Maya 2022 launcher accepts `-GapJob` with
an existing failed job or group ID and optional `-GapWith` for the second collider
ID. Supply the project and the scene containing that garment. This opens
the pair report on top of the scene's existing playback.

## Read-only review

Run the staged `PyrrhaReviewWorker` on the original input. The review is a
CPU operation. The command takes no stdin request.

```text
PyrrhaReviewWorker contact-failure --input <path-to-job.json> [--cancel-file <path>]
```

Read UTF-8 JSON lines. A valid review ends with exit code 0 and phase
`complete`. This confirms the diagnostic. **The physical job failed.**
The final line includes `recordSha256` and a `failure` object. Review errors
return code 1 with phase `failed`. Cancellation returns 2 with `cancelled`.
The caller should use a new private marker outside the job and wait for
process exit before removing it. Review rechecks the original input streams.
For large jobs run it away from the UI thread.

Read `failedIndex` as a zero-based index into `colliders`. The list uses
the input order. For each collider, `trackingMm` is the maximum displacement
of an observed proxy vertex from the corresponding animation target.
`trackingVertex` identifies that vertex. `target` and `proxy` each describe
their own closest triangle pair to the simulated fabric. Their two
`clothFace` values can differ. All face indices are zero-based in the input
triangulation. A polygonal Maya source can have more than one triangle per
polygon.

For a uniform cloth the full thickness is `thicknessMm`. Add half that
thickness to `radiusMm` to obtain `requiredMm`. A mixed report (failure
schema 2) uses `secondThicknessMm` for combined cloth faces at and beyond
`secondFaceBase`. The target and proxy can have different limiting faces.
Use `requiredMm` for the target and `proxyRequiredMm` for the proxy.
Subtract the applicable requirement from
`distanceMm` to get the signed margin `marginMm`. The surface distance is
unsigned, so a negative margin alone cannot establish crossing. Each body
is checked for tracking first, then clearance. Tracking must stay at or
below 0.5 mm. The margin must be at least −0.001 mm on both surfaces.
The first body with a violation determines the main error. The diagnostic
remeasures all bodies at that instant, including any after the first
violation. The CSV of live checks may end at the first rejected body.

For `tracking`, inspect abrupt motion and available room, then try the
collider's drive strength and the substep count separately. For `clearance`,
compare target and proxy margins and check space on the opposite side of
the fabric. Increasing drive strength can reduce lag. It cannot make a
layer fit through a space below the sum of its two required distances.
Inspect another frame or pose to decide whether the layer can slide out.

## Inspect a cross-section

Use the same input path and optional cancellation marker with the
`contact-section` subcommand. Write a UTF-8 JSON object to stdin and
close stdin. The 4096-byte request has exactly these fields.

| Field | Value |
| --- | --- |
| schemaVersion | 1 |
| jobId, inputHash, recordSha256 | From the verified failure and its enclosing response |
| colliderId | One collider id from the same report |
| mode | target, proxy or tracking |
| angleDegrees | Integer from 0 to 179 |
| radiusMm | Half-width of the square cut, from 0.01 to 10000 mm |

The worker revalidates the original job and the recording. It emits
`verifying` and `sectioning` before the final response. Require normal
exit with code 0. The completion includes the usual failure report plus
`section`, whose `options` echo the request. The focus pair is one
closest pair of points on the recorded pair of triangles for target
or proxy, and the target and observed positions of the worst-tracking
vertex for tracking. A global minimum can have multiple witnesses.

`firstM` and `secondM` are world positions in metres. `centerM` is their
midpoint. The unit `vertical` vector points from first to second. For
coincident points within 1e-9 mm use the cloth face normal or, for
tracking, world Y. At zero degrees, `horizontal` is the world X direction
projected perpendicular to vertical. Use world Y as the reference when
the absolute X component of vertical reaches 0.85. Positive angles rotate
horizontal around vertical by the right-hand rule. The plane normal is
horizontal cross vertical. Coordinates are in millimetres. Reconstruct
a point in metres with `centerM + (x*horizontal + y*vertical)/1000`.
The effective `radiusMm` grows to at least 0.65 times the distance,
keeping both points visible. The section does not magnify displacement.

Read `surfaces` in order, cloth then target and proxy for each body,
including those outside the crop. Each entry has `type`, `id` and
`lines`. Each line holds `[triangle, kind, x1, y1, x2, y2]`. A cut
intersects a face, tangent marks one point, edge follows a shared
edge, and coplanar shows the edges of an in-plane triangle. Adjacent
triangles can produce coincident segments. Do not connect unrelated
segments or count lines as cloth layers. There are at most 32768
segments, including isolated points, in the entire response. Excess
geometry causes a failed review. Try a smaller crop or another angle.
A section describes only its plane. Use the separately verified 3D
measurements for clearance decisions.

## Inspect a collider pair

Run `contact-gap` with the same input and optional cancellation marker.
Send a UTF-8 JSON object of at most 4096 bytes to stdin, then close stdin.
Use exactly `schemaVersion` (1), `jobId`, `inputHash`, `recordSha256`,
`colliderId` and `otherColliderId`. The last two must be distinct IDs
from the verified failure. Require `verifying`, `measuring`, `complete`
and exit code 0. The reply includes the verified failure and a `gap`
object with the echoed `options`, the original `selfContact` setting
and two independent records named `target` and `proxy`.

Each segment has world-space endpoints `firstM`, `secondM` in metres,
the two zero-based face indices and `spanMm`. For state `measured`,
`hits` lists crossings in order from the first endpoint. Each has a
cloth triangle, vertex indices, barycentric coordinates, normal sign
relative to the line and `distanceMm`. The zero-based entries in
`selected` index these hits. Subtract `requiredMm` from `spanMm`
to obtain `slackMm`.

For any other state both bound and slack are null. `empty` means no
crossing. `coincident` means indistinguishable endpoints. `endpoint`
and `grazing` indicate an endpoint contact or a nearly coplanar line.
`ambiguous` includes open or inconsistent support at an edge or vertex.
`crowded` caps work at 1024 candidate triangle hits and 12 resolved
crossings. The tool merges a shared edge or a single closed fan only
when all incident crossings agree in direction.

## Check a rejected joint solve

Keep the [group](Layers.md) and both sibling captures intact, including the
three `worker.log` claim files in the member and simulation directories.
Use the group entry for all three contact commands.

```text
PyrrhaReviewWorker contact-failure --input <group>/pair.json
```

The reviewer verifies both captures, rebuilds the combined fingerprint in
memory, and checks the group and simulation statuses against the rejected
geometry. A published member, a different claim, a changed input stream,
a missing snapshot or a cancelled solve prevents review. This check never
creates a mapping or a playback result.

The returned `failure` still describes the combined job. The top-level
`layers` object adds the group identity, the request digest and the same
member ranges that a successful solve would have used. Its `target` and
`proxy` addresses identify the first rejected collider's limiting fabric
faces by minimum margin. Each address has a zero-based `member` index and local `face`.
`gap.mm` is the minimum distance between the two complete garments at
the rejected sample. `gap.firstFace` and `gap.secondFace` are local to
members zero and one respectively. The inherited `initialGap` and
`thickness` fields use metres.

For `contact-gap` and `contact-section`, keep the original options including
`failure.jobId`, `failure.inputHash` and `recordSha256`. Add `groupId` and
`requestSha256` from `layers`. Address each cloth face in the half-open
range from `faceBase` to `faceBase + faceCount`. Subtract `faceBase` for
its local index. Use `vertexBase` and `vertexCount` for cloth vertices.
Shared collider face and vertex IDs stay unchanged. The request order
and the physical inside or outside position do not determine member order.

## Evidence and limits

A recording is best effort. The writer does not replace an existing
record or staging file. An I/O or measurement failure during recording
keeps the primary solver error. An older job, initial overlap, pin conflict,
invalid numerical step, cancellation or another error without a rejected
contact sample can have no such file. Inspect the terminal status, worker
log and available CSV data in those cases. Never display a previous integer
frame as the failure substep.

The file is little-endian. Its 16-byte prefix contains ASCII `PYRFAIL1`,
a uint32 substep from the start of the clip, then a uint32 metadata length.
Canonical UTF-8 JSON follows. The remaining payload is world-space xyz
float32 triplets in metres, first for all cloth vertices, then all target
vertices and all observed vertices per collider in order. The final 64 bytes
are lowercase ASCII SHA-256 of the prefix, metadata and payload combined.
The original job supplies triangle arrays, timing and object identities.
The time in frames is the start frame plus substep divided by substeps per
frame. The diagnostic has no independent position index or time range.

Review requires the original failed status, input fingerprint, matching
target at that substep, exact sizes, digest, finite point data and matching
recomputed metadata including the first violating pair. A directory with a
published result is rejected. A digest checks integrity and does not attest
authorship. Use trusted local jobs only. One instantaneous sample does not
certify continuous contact, the absence of self-intersections or the
quality of a wrapped display mesh.

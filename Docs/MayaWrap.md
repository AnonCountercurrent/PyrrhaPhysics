# Wrap a separate Maya display mesh

The driver is one existing Pyrrha cloth. Its simulation topology must be
triangular. A display mesh can keep independent vertex order, polygon faces,
UV indexing, skinning and animated transforms. Bind in a pose where both
garments line up. The command reads both animated inputs at the solver
start frame without changing Maya's current time.

## Physics Manager

1. Pick the driver cloth in Physics Manager. Select the separate target
   in the viewport and open **Pyrrha > Wrap Display Mesh…**. The Wrap
   page shows the active cloth and the reference frame.
2. Check the proposed mapping. For a failed check, select the listed
   vertices and verify the reference pose, region and normal direction.
   Return to object selection before binding. Create the wrap when ready.
3. Pick a result in the list or select its shape. Use the original and
   result buttons to locate each side. The envelope, enabled flag and
   Attribute Editor refer to the chosen wrap. A fresh nearest-surface
   bind needs an explicit confirmation. Supply custom correspondence or
   region data again through the command for those bindings.
4. Choose enabled colliders, a selection of triangulated surfaces, or
   reuse the registered list. Inspect before adjusting. The contact
   section shows the current frame and distances for the chosen surface,
   with buttons to select the closest display and obstacle polygons.
   Always verify the orientation and the displacement budget before
   enabling local correction. Turning checks off restores raw transport.

## Maya Python 3

Load the staged module and attach a result to the driver. Select the editable
target transform or the exact target mesh, without components.

```python
from maya import cmds

options = dict(cloth="Jersey_Cloth", maxDistanceMm=30, ambiguityMm=0.5,
               side="either")
issues = cmds.pyrBindWrap(checkOnly=True, **options)
if not issues:
    node = cmds.pyrBindWrap(**options)
    print(node, cmds.getAttr(node+".outStatus"))
```

Each issue line lists a zero-based target vertex, reason, source face,
second face, distance and distance gap in millimetres. A dash means no
corresponding face and -1 means no measurement. No nodes are created on
inspection or a failed binding.

- `distance` means the closest eligible point is too far away.
- `ambiguous` means a second triangle with no shared vertex competes
  within the distance and gap tolerances. A nearby fold sharing a vertex
  may still need an explicit region.
- `region` means there was no match for a required label.
- `direction` means no eligible source normal matched the requested side.
  Use `aligned` or `opposed` only with reliable winding. The default
  `either` does not use the target normal.

For known correspondences, pass a list of `(triangle, b0, b1, b2)` tuples
as `materialPoint`, one per target vertex in its own order. The triangle id
indexes the driver's ordered triangle list. Barycentric values must be
nonnegative and sum to one. To restrict a search, supply `sourceRegion`
and `targetRegion` as nonnegative integer lists, one value per source
triangle and target vertex respectively. They may also accompany a known map.
The same distance, side and region checks apply to known maps.

## What is stored

A single undoable command creates a `pyrWrap` and a sibling result shape
under the target transform. Original inputs remain connected. The existing
target becomes intermediate, and its material assignments are copied to
the result. Choose which objects to show in the viewport. The driver is
not hidden automatically.

Each vertex stores its source face, barycentric coordinates, a fixed oriented
edge and three offset components. The local frame rotates with its face,
preserving the length of the residual in world metres. This does not smooth
across creases. Large tangential offsets and folds can produce discontinuities.
The static record has an integrity check over both topologies and the packed
data. Source and target links carry scene identity checks.

- Set `enabled` to false to see the animated target.
- Animate `envelope` from zero to one to blend into the driver. Per-point
  `weights` are independent of follow and constraint maps.
- Run `cmds.pyrBindWrap(rebind=node)` to measure a new correspondence
  from the current solver start. It keeps the current limits, direction
  and weights. Repeat any original explicit material and region arrays.
  A target topology change requires a new binding and weight map.
- A raw `wrap` status means transport succeeded. An `input` status
  means pass-through. Additional text identifies missing data, inactive
  caches, changed topology or other failures. Inspect both the cache
  and the wrap before using the result.

A raw wrap has **no contact certification**. Coarse triangles can cross a
body even when all their vertices follow a separated, denser solution.
Always inspect the final displayed triangulation against the intended
surfaces. These tests make no guarantee of inside/outside classification,
self-contact or safety between frames.

## Paint the display weights

Choose a result on the Wrap page or open **Paint Weights > Wrap**.
Zero (black) keeps that vertex on its animated target and locks it against
local contact correction. One (white) applies the full transport allowed
by the envelope. This map is separate from the simulation. After a stroke
check the current contact status and inspect the motion again.

Select target vertices to assign a constant or limit a brush. The brush
acts on the chosen display shape even if other objects overlap the view.
Hide unrelated meshes if needed. Mouse drag previews one stroke, release
commits it, Esc discards the current stroke and Q exits. A frame change
during a stroke cancels it. The radius is in world centimetres. Falloff
and smoothing follow the current Maya triangles, including polygon
diagonals. A change in triangulation can change the falloff.

```python
cmds.pyrSetWeights(node=node, selectedVertices=True, value=0.5)
cmds.pyrBrushStroke(node=node, mode="replace", radiusCm=1.5,
                    value=0.8, dabHit=[(0, 0.2, 0.1)])
```

The hit is a **flat triangle number** in the current result's
`MFnMesh.getTriangles()` order, followed by barycentric coefficients for
its second and third corners. The first coefficient is one minus their
sum. Do not use a polygon ID or a driver vertex ID here. New bindings
store the result UUID. Older development scenes without that field use
the connected output, its parent and its ordered polygon topology.

## Inspect the surface you see

Use the enabled collider shapes at setup time, or pass an explicit list
of independent triangulated meshes as `surface=["Body", "Palm"]`.
The list is fixed until you run the command again. Each Maya evaluation
uses those shapes' **current** positions and transforms. Switching the
driver cache does not change which surfaces are inspected.

```python
import json
from maya import cmds

cmds.pyrSetWrapContacts(node=node, mode="inspect", gapMm=1.0)
print(json.loads(cmds.getAttr(node+".outContactReport")))

# Optional. Requires consistently oriented obstacles with the garment
# on the outward side and a known, sensible initial correspondence.
cmds.pyrSetWrapContacts(node=node, mode="correct", gapMm=1.0, limitMm=5.0)
print(cmds.getAttr(node+".outContact"))
cmds.pyrSetWrapContacts(node=node, mode="off")
```

The check uses Maya's actual target triangulation after transport.
Each report includes the closest target polygon and triangle, obstacle
face, measured distance and a conservative lower estimate in millimetres.
The lower estimate accounts for rounding both world-space vertex arrays
to single precision. Surface gaps are unsigned.

`clear` means the raw geometry passed. `adjusted` means a copy was
corrected, converted back to Maya geometry and successfully rechecked.
In that case the transport status is also `adjusted`. Zero weights lock
individual vertices. Zero envelope locks all of them. No original vertex,
weight, binding or simulation cache is edited. `unchecked`, `intersection`,
`tooClose`, `limit`, `locked`, `deformation`, `stalled` and `invalid`
are not approvals. An unsuccessful trial displays the uncorrected wrap
when available. The `display` measurements then refer to that raw mesh.

The correction uses local separating planes, with an explicit displacement
budget per vertex. It assumes outward-facing obstacle triangles. It cannot
resolve arbitrary containment or inconsistent orientation. Each frame is
independent, so inspect the motion for changes in silhouette and temporal
variation. A pass applies only to the listed surfaces at the sampled time.
It does not verify unlisted bodies, self-intersection, continuous motion,
or changes made downstream of the node.

## Restore the original mesh

Turn off **Enable Wrap** to bypass the effect temporarily. To retire a
binding, use the removal action on the Wrap page. Check both shape paths
and any listed animation curves before confirming. The action restores
the original shape under its existing transform, including its skin,
upstream history and material assignments. It removes the result shape,
its private shading helpers, the binding, its weights and display settings.
Directly connected envelope or enabled animation curves stay in the scene
disconnected. Undo restores the result, links and original selection.
The operation never removes simulation files.

```python
info = cmds.pyrUnbindWrap(node=node, checkOnly=True)
original, result, identity_mode = info[:3]
print(original, result, identity_mode, info[3:])
# After verifying the paths and curves
cmds.pyrUnbindWrap(node=node, resultShape=result)
```

An older binding without a recorded result UUID returns `legacy` and
requires the explicit result shape. Other bindings also check the saved
identity. A topology change in the original mesh can invalidate the map
while still allowing safe removal. Resolve external result users, new
history, custom attributes, result point offsets, different materials or
unsupported animation connections before unbinding. The command refuses
these cases. Preserve such edits separately. The operation does not
transfer result-side settings or edits onto the original shape.

## Reproduce the tests

Use `ctest --preset maya2022 -R maya.wrap --output-on-failure` or
`ctest --preset maya2025 -R maya.wrap --output-on-failure` for the
three-frame test. It covers two material assignments, an animated polygon
target, different transforms, undo and redo, damaged data, changing caches,
region and material maps, and both Maya file formats. The `WrapPaint`
GUI suite sends clicks to the two triangles of one quad, edits the map,
and checks undo, cancellation, contact feedback and persistence.

To use a precomputed hem take made with at least two segments per edge,
run `mayapy -B Tests/Maya/wrap_take.py <demo-directory-name>` with
`PYRRHA_TEST_PROJECT` and `MAYA_MODULE_PATH` set as for the hem test.
It creates a separate scene and report, checks a reverse-indexed, separately
skinned garment against the recorded input and output, and recomputes
the driver input fingerprint without starting a solve.

The `maya.wrap_remove` test exercises repeated creation and removal,
animation, material assignments and blocked edits. Use `-Suite Unbind`
with a legacy checked hem demo to test the confirmation UI.

For the live inspection test run the Maya test named `maya.wrap_contacts`.
For the full shot use `mayapy -B Tests/Maya/wrap_check_take.py <wrap-directory-name>`.
Run `python -B Tests/Core/wrap_display.py <new-report-directory>` in a
separate Python environment with NumPy and SciPy to check the captured
world-space meshes in double precision.

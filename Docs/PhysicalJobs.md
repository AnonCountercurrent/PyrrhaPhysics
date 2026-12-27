# Physical job settings and compatibility

The standalone worker consumes an immutable `job.json` and its binary inputs.
A completed independent job publishes a matching `result.json` last. The Maya cache
reads the published positions without initializing a solver. Preserve the
whole job directory to retain the inputs, optional diagnostics and
[recorded contact surfaces](ContactRecording.md).

## Version selection

| Schema | Purpose | Physical settings |
| --- | --- | --- |
| 1 | Diagnostic offset | None |
| 2 | Physical, fixed vertices | Legacy |
| 3 | Physical with colliders | Legacy |
| 4 | Physical with drives and optional colliders | Legacy |
| 5 | Physical with any supported combination of streams | Explicit, diagonal FEM preconditioning |
| 6 | Same supported physical streams | Explicit, MAS FEM preconditioning |
| 7 | [Joint result](Layers.md) only | Two captures with matching schema 5 or 6 settings |
| 8 | [Single-cloth startup](SagFree.md) | Explicit initialization, diagonal or MAS |

Schemas 5 and 6 keep the previous binary layouts. A collider array requires
`motion` and `colliderTriangles`. A drive array requires `driveStreams`.
Only participating colliders are sampled. Missing and extra stream
descriptors are rejected. Every physical input needs a rest frame.
Schemas 2 through 4 require fixed vertices or soft targets. Standard
captures in schemas 5 and 6 also accept active [stitches](#stitching).

## Bending plasticity

The material can remember a fold made by animation, contacts or another
load. The membrane and initial mesh stay unchanged. The natural angle of
each interior edge evolves between accepted substeps, so a released sheet
can spring back to a crease. A fresh solve always starts from the original
geometry. Playback reads the cached positions.

| Maya material attribute | `physics.material.bendPlasticity` key | Range and meaning |
| --- | --- | --- |
| `bendPlasticity` | `ratePerSecond` | 0–1000 /s, 0 disables the feature |
| `bendYieldCurvature` | `yieldCurvaturePerMetre` | 0–1,000,000 /m, default 30 |
| `bendMaxAngle` | `maxAngleDegrees` | 0.01–180°, change in either direction, default 90° |
| `bendFlowSeconds` | `durationSeconds` | 0–1,000,000 s from start, 0 allows continuous flow |

A rate of zero omits the entire block and preserves old fingerprints.
Omit the duration key for continuous flow. Positive durations round to
the nearest substep with a minimum of one. After this interval the
natural angles stay fixed while motion and elastic bending continue.
All values are static. They affect all users of a material, so use **Make
Unique** to isolate a garment. Both members of a joint solve must agree.
Use schema 5, 6 or 8 and the [patched CUDA backend](CudaDevelopment.md#bending-plasticity).

For an edge of length L between triangles of initial areas A and B, the
perpendicular distance between unfolded centroids is 2(A+B)/(3L). Multiply
by the yield curvature to obtain the elastic allowance in radians. Subtract
this allowance from the absolute angle error and keep only the positive
excess. The natural angle moves toward the current signed angle by the
fraction `1 - exp(-rate * dt)` of this excess, clamped relative to its
initial value. This is a limit on the stored angle change per hinge. The
instantaneous pose can bend further. Like any mesh-based fold, the visible
result depends on the resolution and orientation of the edges.

## Surface attachment and sliding

Create a `surface` constraint on the displayed cloth. Pick an independent
triangle mesh with `pyrPickTarget`. It may also be a collider input. Picking
samples that mesh at the creation frame. Each cloth vertex saves its nearest
triangle, barycentric coordinates and offset in the oriented face frame.
The search breaks exact distance ties by triangle index. The frame uses
the same edge throughout animation. Repainting activates the original
binding even for newly weighted vertices. Picking again replaces the records
and is undoable. Triangle order must remain stable. Collapsed supports fail
capture. Avoid binding between equally close, unrelated layers.

At each substep the deformed triangle carries the anchor and its offset.
`pyrConstraint.surfaceOffsetMm` adds a signed shift along the current face
normal. Keep `slideRadiusMm` zero for a soft point goal. Above zero the
allowed region is a disk with that radius in the local tangent plane.
The spring uses distance to the disk, with free tangential travel inside
and a radial restoring force beyond the rim. Other forces can pull the
vertex past the rim. Disks coexist with point goals and with each other.
Fixed vertices take priority. Key strength down to zero or use **Mute
strength** to release a channel. Green links point to the anchor centres.
Constraint display shows up to 32 representative rings per channel.

The disk follows one triangle and can extend past its edges. It will not
traverse a curved mesh or switch to the other side of a sleeve. Use a small
radius relative to local curvature, and create a collider separately if
the cloth must stay outside the target. For a moving collider the anchor
tracks the artist's mesh, independently of any deflection of the contact
proxy. Check both the gap and the measured target error.

Schemas 5, 6 and 8 store centres in the usual drive stream. Only sliding
channels include positive `slideRadiusMetres`. With any sliding points,
`driveStreams.slideNormals` is required. It references float32 world unit
normals in `input/slideNormals.bin` with shape [samples, sliding points, 3],
in drive order, including muted samples. The stream participates in the
input fingerprint. A joint job concatenates both sets in garment order.
For sliding channels, `drives.csv` reports the distance to the disk so
permitted tangential motion incurs no error. Positive radii require the
[patched CUDA backend](CudaDevelopment.md#surface-sliding).

## Stitching

On **Constraints → Stitch · Sewing**, store one point or an open chain of
edges or vertices as A. Pick B and click **Stitch to B**. The two sides
can be disconnected panels of one cloth or [two garments](Layers.md).
Each selected chain starts at the endpoint with the smaller vertex ID.
The Manager checks the direction at creation. Use **Reverse B** to correct
crossed threads. **Debug** draws each thread in blue, including the location
on the opposite edge. Hollow ends indicate a pending or released pair.

By default, use the same number of vertices on both sides, or one point
per side for a tack. With **Match by arc length**, pick two open chains with
at least two points each. Maya records the cumulative lengths on each
chain from the input mesh in world space at creation. Each vertex attaches
at its fractional distance along the opposite chain. Matching knots share
one thread. Interior attachments distribute the reaction between both edge
vertices. The pairing stays fixed during animation. Keep the two sides
disjoint on a single mesh and recreate a seam after changing topology.

### Command and timing

The command accepts ordered comma-separated vertex IDs. It preserves the
given order unless `autoReverse=True`. Replace the cloth names and indices
with those on your scene. For a seam on one cloth, use the same name twice.

```python
from maya import cmds
s = cmds.pyrCreateStitch(clothA="Front", clothB="Back",
                         verticesA="0,1,2,3,4", verticesB="10,11,12",
                         autoReverse=True, byLength=True)
cmds.setAttr(s + ".gapMm", 1.8)
cmds.setAttr(s + ".delayFrames", 9)
cmds.setAttr(s + ".zipFrames", 36)
cmds.setAttr(s + ".closeFrames", 17)
cmds.setAttr(s + ".holdFrames", 20)
```

| `pyrStitch` setting | Default | Meaning |
| --- | --- | --- |
| `enabled` | on | Turn off to omit the entire seam from new captures. |
| `reverseB` | off unless auto-aligned | Flip the order of side B and its arc coordinates. |
| `stiffness` | 100 | Spring stiffness per thread in N/m. |
| `gapMm` | 0 | Slack length in mm. Self-contact sets a lower bound of one cloth thickness. |
| `delayFrames` | 0 | Wait this many frames after the solver start. |
| `closeFrames` | 8 | Tighten each thread over this many frames. Zero closes immediately. |
| `zipFrames` | 0 | Signed delay between the first and last thread. Negative starts at the other end. A single tack ignores this setting. |
| `holdFrames` | 0 | Keep the seam indefinitely at zero. A positive value releases all threads together after the last one has closed and held for that many frames. |

For a solver starting at frame 1, the example waits through frame 10.
Tightening starts at one end after frame 10 and at the other after frame 46.
All threads reach their final slack length by frame 63, hold through frame 83
and release on the next substep. The controls are static capture settings.
A time change alone never edits a cached result. Solve again after editing.

### Solver and capture

Each thread pulls only when the separation exceeds its current slack length.
Its potential in joules is `0.5 * stiffness * max(distance - slack, 0)^2`.
The slack length eases from the greater of the initial distance and the
requested length to the requested length, using cubic smoothstep. The
tension is zero while waiting or after release. Both endpoints remain
part of the simulation. The seam adds no mass and does not weld the mesh.
Material forces and contact can leave a visible gap. Fixed points stay
fixed. A seam alone allows a free garment to fall under gravity.

The optional `physics.stitches` array in schemas 5, 6 and 8 uses stable
`id` order. Each entry carries `peer`, `a`, `b`, `stiffnessNPerMetre`,
`gapMetres` and the four frame settings above. For length matching,
`arcA` and `arcB` store strictly increasing normalized distances in
billionths, from 0 through 1000000000. Empty `peer` means both sides are
local. Cross-garment captures use the other garment's ID and store the
local side first. The combined solve checks both copies and inserts each
seam once. No additional animation streams are needed. Use **Standard**
for two garments. On one garment, **Sag-free** fits initial supports before
any thread tightens. **Contact only** requires disabled or removed seams.

Enable the [patched CUDA backend](CudaDevelopment.md#timed-stitches) and
run `ctest --preset maya2022 -R maya.stitch` with CUDA integration tests
enabled. The tests cover unequal edges, tacks, release, support, undo,
scene round trips and joint cache comparison.

## Velocity prediction

In Maya the shared `pyrSolver.velocityPrediction` enum defaults to
**Auto · Large meshes** (`2`). It enables prediction at 32,768 or more
cloth vertices in this solve. A pair uses the sum of both garments for
both captures. Colliders and other garments are excluded. **Always off**
(`0`) and **Always on** (`1`) override the count. Scenes without a saved
value use Auto when opened with this plugin.

Schemas 5, 6 and 8 store only the resolved setting. With prediction on,
`physics.solver.velocityPrediction` must be the boolean `true`. With
prediction off the key must be absent. The worker never infers the
setting from job size. Existing jobs still replay with their recorded
settings and published caches remain playable.

The capture and comparison passes resolve the mode before computing
input hashes. Switching modes preserves a match if the effective value
stays the same. For a large garment, select **Always off** to match a
previous capture made without prediction. Both members of a pair must
use the same effective value.

Use the [patched CUDA build](CudaDevelopment.md#cuda-linear-solver-build)
for a job with prediction. Older workers reject the new field. The current
worker checks backend support and fails explicitly if it is missing. Playback of published positions does not need CUDA.

## Schema 8

Schema 8 uses the same streams, units, gravity, self-contact, friction and
solver tolerances as schemas 5 and 6. An absent `femPreconditioner` means
diagonal. The only explicit value is `"mas"`. Both startup modes require
`physics.solver.newtonLimit = 320` and `physics.solver.animatedColliderStrainRate = 0`.
This disables the cubic extension penalty on driven collision surfaces.
Their tracking and separation tests still run at each step. The cloth
keeps its own extension penalty. All settings enter the input hash.

* `physics.initialization = "contact-only"` requires at least one enabled
  collider, no fixed vertices, no soft targets and no stitches. The solver may start
  with a gap and the cloth can fall.
* `physics.initialization = "sag-free-v2"` performs a one-time equilibrium
  fit. With gravity, enable a supporting collider or bind fixed vertices.
  The worker checks force and torque balance per component. The positive
  squared-edge terms of the initial membrane stress participate in the
  implicit solve. The remaining terms use the substep's initial geometry.
* Earlier `"sag-free-v1"` recordings remain readable. The worker retains
  their step-start treatment of all initial stress forces. A fresh capture
  uses v2 and therefore has a different input hash.

These jobs are independent. Pair solves still require standard startup.
The optional review files do not participate in cache playback. Preserve
them together with the version to inspect the fit and first substeps.

## Schemas 5 and 6

- `physics.gravityY` is signed world acceleration along Y in m/s².
  The default is −9.81. A value of zero disables gravitational acceleration.
- `physics.selfContact` is a boolean. Disabling it permits the fabric to
  cross itself, including disconnected patches of the same cloth. External
  collision remains enabled.
- `physics.colliders[i].friction` is a finite, nonnegative dimensionless
  coefficient for contact between this collider and the active cloth.
  The default is 0.35. The same default applies to fabric self-contact
  and to contact between colliders.
- An individual collider may opt out of internal contact. In schemas 5,
  6 and 8 the only nondefault representation is
  `physics.colliders[i].selfContact: false`. Omit the field for true to
  preserve existing input hashes. This static setting is part of the
  fingerprint. Both garments in a joint solve must agree. Legacy jobs
  require the default. Older readers reject the new field.
  Each opted-out collider has its own contact element with only its own
  diagonal disabled. It still interacts with the fabric and other bodies.
  The target remains a soft drive. Inspect self-intersections of the
  authored motion and tracking errors of the simulated surface separately.
- The recorded solver block specifies `integrator` equal to `bdf1`,
  `linearRelativeTolerance` equal to `1e-7` and `velocityTolerance`
  equal to `0.005` m/s. These fields identify the supported configuration.
  Unknown settings fail validation.
- Schema 5 uses the diagonal method. Its original solver block is unchanged.
  Schema 6 requires `physics.solver.femPreconditioner` to be `"mas"`.
  The method is part of the physical input fingerprint. A job never switches
  preconditioners automatically. Explicit choice is important because even
  with matching tolerances, the trajectory can change.

Schemas 2 through 4 retain their original physical block, gravity,
enabled self-contact, friction of 0.35 and linear tolerance of 0.001.
They remain readable. A new capture includes the new settings in its
input fingerprint, so a comparison can mark an older result out of date
even if scene parameters appear unchanged. A new solve always creates a
new version. Preserve the published cache for exact playback. Re-running
a GPU simulation can produce a different trajectory.

## Rest-surface resolution

With self-contact enabled, validate the full sheet thickness against the
smallest altitude of every rest triangle with an edge neighbour. A shorter
altitude implies a disjoint point/triangle or edge/edge pair within the
thickness. An isolated triangle alone has no such pair. The comparison uses
the captured world-space float coordinates at the start frame, including
animated transforms. A relative band of one part per million around equality
is reported for backend validation. Exact equality can fail initialization.

`cmds.pyrValidate(physics=True, cloth=node)` rejects confirmed conflicts.
Adding `resolution=True` requests an advisory result instead. Its last field is
JSON containing `count`, `thicknessMm`, `selfContact` and `borderline`, with
`minimumMm` and `worst` when applicable. `conflictFaces=True` also verifies
the output topology at the start frame and returns `faces` as zero-based IDs.
The manager recomputes these IDs when the artist requests selection.
The ordinary validation, first captured sample and physical worker still
enforce the check. Diagnostic jobs do not use it.

This test leaves nonlocal self-contact, initial layer intersections and
collider distances to the other checks. Inspect `engine.log` in the job
directory for initialization details. The optional `physics.resolution`
test compares six tiny scenes directly against the CUDA backend.

## Test tools

In a native test build, `physics.environment` runs isolated free fall,
self-contact and sliding support experiments, including two independently
configured surfaces. `physics.environment_worker` sends captures through
the production worker and verifies the resulting positions and metadata.

For numerical investigations, `Tests/Physics/replay.py` accepts the path
to `PyrrhaReplayProbe.exe`, the libuipc build directory, a captured job
directory, a new experiment directory and one or more setting groups.
For example, `0.005,1e-7,0,mas` sets velocity tolerance, linear tolerance,
minimum Newton iterations and FEM preconditioner. The replay tool defaults
to diag if the fourth field is omitted. The optional fifth field `cold`
or `predict` overrides the captured prediction mode for this experiment.
With four fields the probe keeps the captured mode. Each run uses a new
process. The test writes raw poses
and measurements only. It cannot mount or replace a published version.
Use `Tests/Physics/reproducibility.py` to compare matching runs from two
such experiments. With a separate NumPy installation,
`Tests/Physics/hem_stability.py <project> <demoId> <new.json> <sweep> ...`
checks actual preconditioners in engine logs, compares all pairs of
successful lift trajectories and records failed parameter sets separately.

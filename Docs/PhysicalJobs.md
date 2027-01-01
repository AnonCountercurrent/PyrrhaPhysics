# Physical job settings and compatibility

The standalone worker consumes an immutable `job.json` and its binary inputs.
A completed independent job publishes a matching `result.json` last. The Maya cache
reads the published positions without initializing a solver. Preserve the
whole job directory to retain the inputs, optional diagnostics and
[recorded contact surfaces](ContactRecording.md). A CUDA solve can also
store [cloth positions at intermediate substeps](SubstepPlayback.md).

## Version selection

| Schema | Purpose | Physical settings |
| --- | --- | --- |
| 1 | Diagnostic offset | None |
| 2 | Physical, fixed vertices | Legacy |
| 3 | Physical with colliders | Legacy |
| 4 | Physical with drives and optional colliders | Legacy |
| 5 | Physical with any supported combination of streams | Explicit, diagonal FEM preconditioning |
| 6 | Same supported physical streams | Explicit, MAS FEM preconditioning |
| 7 | [Joint result](Layers.md) only | Two compatible standard captures in 5, 6 or 10 |
| 8 | [Single-cloth startup](SagFree.md) | Explicit initialization, diagonal or MAS |
| 9 | Internal two-block simulation | Separate materials or effective friction, standard tolerance |
| 10 | Tighter convergence | Explicit velocity tolerance of 0.00025 m/s, diagonal or MAS |

Schemas 5 and 6 keep the previous binary layouts. A collider array requires
`motion` and `colliderTriangles`. A drive array requires `driveStreams`.
Only participating colliders are sampled. Missing and extra stream
descriptors are rejected. Every physical input needs a rest frame.
Schemas 2 through 4 require fixed vertices or soft targets. Standard
captures in schemas 5, 6 and 10 also accept active [stitches](#stitching).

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
Use schema 5, 6, 8 or 10 and the [patched CUDA backend](CudaDevelopment.md#bending-plasticity).

For an edge of length L between triangles of initial areas A and B, the
perpendicular distance between unfolded centroids is 2(A+B)/(3L). Multiply
by the yield curvature to obtain the elastic allowance in radians. Subtract
this allowance from the absolute angle error and keep only the positive
excess. The natural angle moves toward the current signed angle by the
fraction `1 - exp(-rate * dt)` of this excess, clamped relative to its
initial value. This is a limit on the stored angle change per hinge. The
instantaneous pose can bend further. Like any mesh-based fold, the visible
result depends on the resolution and orientation of the edges.

## Grab stiffness and release

**Constraints → Grip stiffness multiplier** sets the static, undoable
`pyrConstraint.grabStiffness` on a Grab. Its range is 1 to 4. Default 1
preserves the original response and input. Change one channel at a time,
check stretch and solve a new version. The same motion at higher stiffness
can displace a contacting layer and increase recoil after the grip ends.

The channel contributes `weight * strength * grabStiffness` to the
mass-scaled point energy. A value of 2 produces the same energy as two
identical pulls on the same vertices. Opposing targets blend in proportion
to those contributions. Only the multiplier on the selected Grab changes.
Weights, coverage, offsets, animated strength and the base 960 rad/s drive
frequency stay unchanged. The influence column of `drives.csv` continues
to report the sum of painted weights times strength. For a scaled Grab,
the metrics window also lists its recorded multiplier. In the grip study
the combined target and combined influence include the multiplier.

Current physical jobs store a non-unit value in the `grabStiffness` field
of the applicable drive. The canonical settings and the input hash include
this field. It is absent for 1 and invalid for legacy jobs or other drive
types. A worker that reads only the previous canonical settings rejects
a job containing this field. Keep the plugin and Worker together.

In **Pull and Release…**, leave **Release mode** at **Linear fade** for
the original ramp. For **Quadratic fade** or **Cubic fade**, keys sample
`peak * (1 - t)^p` with p equal to 2 or 3, where t runs from 0 at the
end of the hold to 1 at release. These shapes unload earlier and add
three to seven interior keys.

**Symmetric fade (S-curve)** samples `peak * (1 - t)^2 * (1 + 2*t)`.
Strength changes slowly at both ends and fastest in the middle. The keys
mirror each other in time and paired strengths add up to the peak. This
preserves the area under a linear fade of the same length and peak, up to
Maya time and value precision. It does not preserve the force or guarantee
less recoil. A ten-frame fade adds nine interior keys. Longer fades use
at most fifteen interior keys.

All three curved modes use linear segments between keys. Intervals shorter
than four frames include subframe keys. Use the Graph Editor to tune them.
With a stepped release, strength stays at the peak until the release frame.
Holding through the last frame disables the release options.

For a second pull, keep the default edit range. The dialog shows the
first key after release. Even a key beyond the solve end can raise
strength before that end through interpolation. For a final release,
select **Stay at zero through F…**. This option adds a zero key at
the solve end and keeps the segment from release flat. It works with
all four release modes. It is unavailable when holding the peak or
releasing on the last frame.

Changing the range clears the replacement checkbox. If there are
existing keys anywhere from the start of the ramp through the new end,
review the range and enable replacement to rewrite it. This removes
intervening strength keys, including subframes. Keys outside the range
and controller animation are preserved. Undo restores the previous
curve in one operation. Reopen the dialog if the solve range changes.
Solve again to see the change in the cloth. A mounted result still
contains the previous motion.

To compare changes, keep the same binding, painted footprint and controller
path. Review full-strength errors separately from the weak last pull. Check
the largest movement per frame after release and the subsequent motion of
both layers. A small residual at the release frame can precede a larger
rebound several frames later.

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

Current schemas store centres in the usual drive stream. Only sliding
disks include positive `slideRadiusMetres`. Both disks and one-sided holds
require `driveStreams.slideNormals`. It references float32 world unit
normals in `input/slideNormals.bin` with shape [samples, normal-bearing points, 3],
in drive order, including muted samples. The stream participates in the
input fingerprint. A joint job concatenates both sets in garment order.
For sliding channels, `drives.csv` reports the distance to the disk so
permitted tangential motion incurs no error. Positive radii require the
[patched CUDA backend](CudaDevelopment.md#surface-sliding).

## One-sided support

For a `hold` channel each bound position is the origin of its own moving
plane. Bind and sample the rigid control in world space. Its local +Y is
the normal, so rotating the control changes both the direction and the
heights. Scaling, shearing or reflecting the control or its parents can
invalidate the frame. The radius field is absent. Legacy jobs reject Hold.

For signed height `h = dot(position - target, normal)`, the energy per
point is `0.5 * mass * stiffness * min(h, 0)^2`. As with other drives,
the painted weight and sampled strength scale the stiffness. The
`drives.csv` residual is `max(-h, 0)` in metres. The active count is
coverage at nonzero strength after fixed points have been removed, so
a point above the plane can be active with zero error.

A job containing Hold runs at least two Newton iterations per substep.
A small first step can cross to the free side with substantial upward
velocity still unresolved. This setting is derived from the channels of
the assembled job and applies to the whole pair in a joint solve. It
also applies to captured channels at zero strength. The worker records
`minimumIterations` in its timing summary. Compare trajectories after
adding or removing a Hold channel, even if it starts muted.

### Free motion of a Hold

Jobs with one or more Hold channels append five columns to `drives.csv`.
For each active point, subtract its moving target from the observed
position, giving `d`. Use the unit normal at that instant. The
tangential offset is `length(d - h * normal)`. Lift-off is `max(h, 0)`.
Both are allowed by the plane. They describe position at a sample.
They do not measure accumulated travel or distance from a collider.

| Field | Meaning at the current substep |
|---|---|
| `hold_tangent_rms_m` | RMS tangential offset in metres, weighted by each point's contribution to influence. |
| `hold_tangent_max_m` | Largest tangential offset in metres. |
| `hold_tangent_vertex` | Vertex of that maximum, blank at zero. |
| `hold_lift_max_m` | Largest distance to the free side in metres. |
| `hold_lift_vertex` | Vertex of that maximum, blank at zero. |

All five fields are blank on inactive rows and other channel types.
Earlier reports can omit all five. Fixed points are excluded. A vertex
with a nonzero paint weight can contribute to a peak even at very low
strength. When comparing shots, isolate the same interval. The shortfall,
offset and lift maxima each retain their own first occurrence and vertex.
Joint reports map the combined vertex IDs back to the selected garment.
These diagnostics do not change the energy or require substep playback.

## Drive coverage

The worker includes three coverage columns in each channel's row in
`drives.csv`. Reports accept older tables without all three fields.

| Field | Meaning |
|---|---|
| `painted_area_m2` | Sum of each vertex's share of rest area times its painted weight, in m². Split each triangle equally among the three corners and omit fixed vertices. |
| `area_rms_m` | Square root of the weighted mean squared residual, using those same shares and weights. Blank while inactive or when the area is zero. |
| `peak_weight` | Static paint weight of the vertex in the `vertex` column at this step. Blank while inactive. |

A channel's area stays constant during a fade or a mute. Overlapping
channels count their own areas independently. The value describes a
painted region and does not measure physical contact or pressure.
The existing `weighted_rms_m` uses influence alone. Both metrics use
the channel's residual, including disk distance or height shortfall
where applicable. The single-garment report pairs the peak vertex error
with its own step and weight, keeping the first tied maximum. The RMS
maximum can occur on another step.

To check density changes, run `Tests/Maya/grip_density.py` with the mayapy for your
Maya version and its staged module on `MAYA_MODULE_PATH`. The geometry
test checks five refinements of a procedural hem including UV seams,
skin and Follow. Add `--gpu` for a settling and a lift solve at each
density. It prints JSON with times, grip area, contact gaps and distances
to matched material points on the fully refined version. The temporary
project is removed after the run.

## Stitching

On **Constraints → Stitch**, store one point or an open chain of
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

The optional `physics.stitches` array in current physical captures uses stable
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
run `ctest --preset maya2022 -R maya.stitch` or the `maya2025` equivalent
with CUDA integration tests enabled. The tests cover unequal edges, tacks, release, support, undo,
scene round trips and joint cache comparison.

## Velocity prediction

In Maya the shared `pyrSolver.velocityPrediction` enum defaults to
**Auto · Large meshes** (`2`). It enables prediction at 32,768 or more
cloth vertices in this solve. A pair uses the sum of both garments for
both captures. Colliders and other garments are excluded. **Always off**
(`0`) and **Always on** (`1`) override the count. Scenes without a saved
value use Auto when opened with this plugin.

Current physical captures store only the resolved setting. With prediction on,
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

## Tighter convergence and two-block simulations

In Maya, **Tighter convergence** on the shared solver lowers the Newton
velocity tolerance from 0.005 to 0.00025 m/s. It selects schema 10.
Each strict substep allows up to 320 Newton iterations.

With **Standard** initialization, the default limit is 100. When a substep
reaches that limit, inspect the contact gap, target motion and competing
drives. To give the same convergence test more time, select **Max 320
iterations** in **Simulation** and run a new solve. This applies to
the whole solver, including a joint solve. It keeps the velocity tolerance
at 0.005 m/s and the substep count unchanged. Difficult steps may take
longer. Reaching the new limit still fails the task. Check the peak count
and substep in [Task timing](Timing.md) for a completed job.

The option defaults to off. On standard rest captures with standard
convergence, enabling it writes the integer `physics.solver.newtonLimit`
with value `320` in schemas 5 and 6, and in schema 9 for a combined pair.
An absent field keeps the original 100 limit and input fingerprint.
Older workers reject the additional setting. Keep the plugin and Worker
together. Tighter convergence and the other initialization modes already
allow 320. They disable this control, keep the user's preference for later
and retain their existing settings and fingerprints.

**Ribbon preset** turns on tighter convergence along with MAS and velocity prediction
in one undoable edit. It leaves the substeps, materials, contacts and
linear tolerance alone. The preset can reduce variation between repeated
solves on long free ends. It can also change the trajectory and increase
runtime. Preserve an earlier version and [compare the motion](Timing.md)
after release. No bitwise reproducibility is promised.

Schema 10 follows the current capture layout with
`physics.solver.velocityTolerance` set to 0.00025. Optional
`femPreconditioner` and `initialization` retain their existing meanings.
Joint captures require standard initialization. Published joint members
remain in schema 7 with `layers.memberSchema` identifying the capture.

For a [mixed pair](Layers.md), the internal combined specification uses
schema 9, or 10 when tighter convergence is enabled. The first material
applies up to `physics.secondMaterial.vertexBase` and `faceBase`, both
zero-based. The second block contains its own `arealDensity`, `thickness`,
`stretch`, `shear` and `bending`. Faces must reference vertices in their
own block. The blocks share gravity, startup mode, plasticity and solver
settings. A distinct `secondFriction` on a combined collider applies only
to the second block. Even a friction-only difference requires the block
boundary. Equal materials and coefficients retain the uniform route.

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
- An individual collider may opt out of internal contact. In current
  physical captures the only nondefault representation is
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
With four fields the probe keeps the captured mode. An optional sixth
field after the prediction mode sets the Newton limit for that trial
(1 to 320, at least the requested minimum). Without it the captured
job's standard limit remains in effect even if the trial overrides the
velocity tolerance. To isolate the limit, compare
`0.00025,1e-7,0,diag,cold,100` with `0.00025,1e-7,0,diag,cold,320`.
Each run uses a new process. The test writes raw poses
and measurements only. It cannot mount or replace a published version.
Use `Tests/Physics/reproducibility.py` to compare matching runs from two
such experiments. With a separate NumPy installation,
`Tests/Physics/hem_stability.py <project> <demoId> <new.json> <sweep> ...`
checks actual preconditioners in engine logs, compares all pairs of
successful lift trajectories and records failed parameter sets separately.

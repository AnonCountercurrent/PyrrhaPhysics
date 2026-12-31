# Keeping a dressed shape under gravity

Use a posed, triangulated garment as the first frame. The solver can fit
initial membrane stress and bending moments so a supported garment starts
close to equilibrium under its own weight. This is a starting condition.
The garment remains free to lift, slip, wrinkle and fall during the shot.

## Choose an initialization

Bind a rest frame on the input at the solver start. In **Physics Manager**
select the cloth and choose **Simulation → Cloth Simulation · CUDA →
Initialization**. The setting belongs to the cloth. The Maya enum is
`pyrCloth.initialization`.

| Value | Mode | Use |
| --- | --- | --- |
| 0 | Standard | Start with fixed vertices, soft targets or [stitches](PhysicalJobs.md#stitching). Required for a joint solve. |
| 1 | Contact only | An unloaded baseline with an enabled collider, no fixed vertices, no soft targets and no stitches. A garment above the support can fall. |
| 2 | Sag-free | Fit the dressed shape before the first step. Gravity needs a supporting collider or explicit fixed vertices. |

1. Set collision thickness first. For a 1 mm thick garment and a 0.5 mm
   collider radius, the surface distance must exceed 1 mm everywhere.
   At a load-bearing patch, aim between 1 and 1.5 mm, excluding both
   endpoints. In general the search extends 0.5 mm above the sum of radii.
   Leave room between nearby folds and around moving elbows.
2. Keep the authored pose and zero initial velocity. With a body, clear
   fixed vertices, remove soft targets and disable stitches to test pure contact. Choose
   **Contact only**, **Check** and **Simulate**. Mount that version in
   **Cache**. Inspect both the first few frames and the hold.
3. Return to input at the bind frame. Keep the same geometry, topology,
   material, gravity, contacts, sampling and solver options. Change only
   **Initialization** to **Sag-free**. Inspect **Check Initial Support…**
   and solve again. On dense meshes,
   sparse factorization and the equilibrium iterations can take several
   minutes. The factorization progress bar estimates the work of the
   dense blocks on large meshes. Cancellation is checked during ordering,
   between blocks and during the subsequent equilibrium iterations.
4. In **Cache**, select the desired row and open **Solver Metrics**.
   Review the fit residual, first-step energy and speed, peak displacement,
   support forces and clearance. Each collider lists its estimated normal
   reaction for the fit and the measured Y contact forces for the first
   and final substeps of the first frame interval. For pins, the fitted
   reaction appears under startup metrics. **Select Component** selects
   the output face, hinge edge or vertex of an indexed measurement.
   Hinges are matched by their two endpoint IDs. The position cache
   stores whole frames. A substep event can occur between them.
5. Mount the version to measure. Open **Settling…** and include the whole
   static take. The [motion report](Motion.md) measures cumulative movement
   from the first cached pose even when the final window is quiet. Select
   output vertices on a cuff and enable **Also check selected output
   vertices** for an independent regional result. To compare the two
   caches directly, select the other version and use **Compare Caches…**.

New physical settings, input or rest geometry, contact animation, drives
and fixed vertices require a new solve. Use **Check Inputs** to check the
mounted version. Playback reads the existing cache. A failed or cancelled
solve does not replace it. The Maya plugin, scripts, review worker and CUDA
worker must come from the same build.

## Check before capturing a take

**Check Initial Support…** samples the input at the start frame, including
animated colliders and soft goals. The snapshot uses the same CPU force and
moment test as the fit. For Sag-free, **Check** and **Simulate** also run
this preflight before capturing the animation. For Contact only, insufficient
support can be intentional and the inspection is optional.

- The table sorts enabled colliders by minimum margin. If any margin is
  zero or negative, start with **Select Closest Faces**. It selects the
  garment output face and the opposing collider face. Check for an overlap,
  adjust the input, then use **Recheck Support**.
- With self contact enabled, the dialog also reports unordered pairs of
  garment triangles that share no vertex and lie within the full thickness
  plus the activation distance. **Select Closest Cloth Faces** selects the
  nearest such pair if any. Separate layers with zero or negative margin.
  Pairs with positive margin can still produce initial pressure. Inspect
  the fold and triangle spacing before increasing the mesh density. The
  count is a geometric diagnostic and does not count IPC constraints.
- **Select Candidate Vertices** selects the free garment vertices close
  to the chosen collider. An empty band cannot carry a load. If a separate
  piece cannot balance, use **Select Unsupported Pieces**. These commands
  go to the start frame and recompute the selection against the live scene.
- The estimated vertical reaction distributes rigid loads over all available
  directions. It omits the shell stiffness, friction and actual IPC response.
  The later material fit can redistribute the load. The solver metrics then
  show both fitted reactions and the measured contact forces.

For scripting, `cmds.pyrInspectSupport(cloth=cloth)` returns a JSON string.
The optional `vertexIds=True` includes the candidate indices per collider
and the vertex IDs of unsupported pieces. Inspect `clear` first. When any
garment-to-body gap is invalid, the result lists face pairs and omits the
force test. If self contact is enabled, `self` includes `pairs`,
`conflicts`, the search radius `rangeMm` and, for a nonempty band, a
nearest face pair and `marginMm`. Contact only and Sag-free also reject
nonpositive initial self margins between disjoint faces in the worker.
With valid gaps, `unsupported` is the number of unbalanced
components. The command leaves the playhead, selection and caches alone.

## What the solver fits

The reference for mass and the underlying shell is the captured surface at
the bind frame. Each triangle contributes its area times the areal density,
split equally between its three vertices. A separate natural 3D mesh is
unnecessary. The fitted state consists of a symmetric in-plane stress on
each triangle and a signed moment on each interior edge.

- Each connected component must balance net force and torque. The support
  test includes gravity, the initial force of enabled targets, reactions at
  explicit pins and nonnegative contact pressures. Each free vertex supplies
  at most one direction per nearby body, from its nearest surface point.
  Moments are scaled by the component radius. A six-variable dual solve
  checks each component independently.
- The equilibrium solve projects generalized loads onto the free-vertex
  force equations with a sparse multifrontal Cholesky factorization. A
  spatial cut orders the free vertices, using the matrix graph to separate
  the two sides. Ordering changes no constraints or couplings. Each
  projection reuses the same factors. The projection metric
  uses membrane and hinge stiffnesses and mass-weighted contact terms.
  Douglas–Rachford iterations penalize compressive stress and project
  normal pressures onto the nonnegative half-line. The regularizer only
  enters this offline linear system. The worker discards negative trial
  reactions and checks the resulting mass-weighted RMS acceleration.
  A residual above `0.001 * max(1, abs(gravityY))` in m/s², or an implied
  hinge shift of at least π radians, fails the fit.
- The membrane term is linear in Green strain. It can be accumulated into
  signed coefficients on squared edge lengths. The added hinge term is
  linear in signed dihedral angle. Both are internal, rotating material
  forces. The code never applies the estimated contact pressures in the
  forward solve. The base shell, gravity and IPC contacts integrate
  implicitly.
- For a squared-edge term `E = k |e|² / 2`, the work done by a force
  frozen at the start of a substep exceeds the decrease in E by
  `k |Δe|² / 2`. A positive coefficient can feed energy into a rapidly
  folding sleeve. In `sag-free-v2`, each positive term uses libuipc's
  zero-rest-length harmonic energy on the two existing cloth vertices
  (`SoftVertexStitch`). Its gradient and Hessian follow each Newton iterate.
  This introduces no new targets, mass or vertices. These terms are
  removed from the step-start force. The nonpositive terms and signed
  moments still use the finite-element force interface at the start of
  the substep. The edge split is by coefficient, independent of the
  principal-stress penalty used by the fit.
- Old `sag-free-v1` caches keep their original full step-start treatment
  and appear as **Sag-free v1** in the list. They can be played without
  recomputing. To compare with v2, capture the same input again and save
  a new result. The version is part of the input fingerprint.
- Contact friction and self-contact follow the chosen forward settings.
  The fit only estimates normal support from bodies. It does not credit
  friction, garment self-contact or contacts visible only to an edge pair
  as external support. A sleeve on a downward taper may need an actual
  anatomical stop or a documented attachment. A free-floating component
  under gravity cannot be stabilized by internal forces alone.

A plausible reaction estimate can differ from IPC at the actual initial
gaps. An excellent force residual alone cannot guarantee a stable take.
Check the first substeps, displacement over the complete rest hold, and
the response when moving or removing support. High stress, small triangles,
deep compression, a moving collision proxy or rapid motion may require
more substeps. The fit cannot recover a unique unloaded sewing pattern.
Long holds may exhibit frictional slip.

## Files in a completed version

The two new modes use [schema 8](PhysicalJobs.md). The first cached frame
is a copy of the input, followed by the normal simulated samples. Preserve
the job directory for reproducible inspection.

| File | Meaning |
| --- | --- |
| `sag-free.json` | Sag-free only. Method, identity, estimated forces by body, pins, support count, residuals, peak indices, state checksum and timings. `factor_s` includes matrix preparation and is a subset of `solve_s` and `fit_s`. Older reports omit this breakdown. |
| `sag-free.bin` | Sag-free only. One 32-byte little-endian record per unique edge, sorted by its two vertex IDs. Four signed int32 indices (endpoints, opposite vertices, −1 for a missing fourth vertex) followed by two float64 coefficients (N/m and N·m). |
| `startup.csv` | One row per substep of the first frame interval. Free-vertex distances from the input, peak index, signed mass-center height change, maximum speed, total kinetic energy and non-gravity force along Y inferred from momentum. SI units. |
| `contact-loads.csv` | Contact resultant and torque around the garment mass center, by substep, collider and normal or friction contribution. Index −1 collects both sides of cloth self-contact. |
| `contact-vertices.csv` | Nonzero external contact contributions at garment vertices on the first and last substeps of that interval. |

Contact files require colliders. They use the latest Newton assembly
available from the backend. Forces are the negative incremental potential
gradients divided by the squared time step. The last Newton update can
change positions after that assembly. The momentum measurement includes
all non-gravity reactions, including pins and drives. The two readings
have different meanings. The job and topology hashes identify the fit and
the report verifies the binary checksum. These files are diagnostic
artifacts. They are never read as forces during cache playback.

## Reproducing a test

See [CUDA development](CudaDevelopment.md) for the native, GPU and Maya
tests and [the original character generator](../Tests/Assets/README.md)
for the independent garment, dress form and motion scenes.

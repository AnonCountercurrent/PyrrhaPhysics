# Two garments in one CUDA simulation

Use two fresh [physical captures](PhysicalJobs.md), one per garment. Keep
the same timeline, frame rate, substeps, gravity, bending plasticity, FEM
preconditioner, velocity prediction, convergence tolerance, Newton iteration
limit and active collider geometry and motion. Each garment can have its
own areal density, thickness,
stretch, shear, bending stiffness and friction against each active collider.
With [automatic velocity prediction](PhysicalJobs.md#velocity-prediction),
Maya uses the combined cloth vertex count. For example, two garments
with 16,384 vertices each enable prediction for both captures even
though each garment alone would run without it.
Enable self contact on both.
The solver treats the two triangle blocks as a single disconnected mesh.
Each block keeps its pins, soft channels and sampled targets. Shared moving
surfaces enter the solve once. The starting distance must exceed half the
sum of the two thicknesses. For example, 1.0 and 0.6 mm cloth require
more than 0.8 mm. A nominal tie after conversion to float32 is blocked,
including uncertainty along the measured separation. No inside/outside
label is inferred from member order.

An enabled [stitch](PhysicalJobs.md#stitching) joining two garments
requires a joint solve. **Simulate** opens the pair dialog and selects
the connected peer when it is unique. Check the starting gap even when
the seam closes immediately. Contact stays active between stitched edges.
Each capture records its local side and the opposite garment ID. The
worker rejects mismatched sides, arc coordinates or timing. It shifts
indices into the combined mesh and applies each shared thread once.
Local seams on either garment are allowed in the same solve.

## Maya 2022

1. Bind both garments on the same solver. Choose one in the manager. On
   **Simulation** (运行) select **布料解算 · CUDA** and **联合解算两件…**.
   Choose the partner, then click **检查两件**. The check samples the
   starting pose and restores Maya time and selection. Each active collider
   adds two rows. Each garment must start farther from it than **half the
   cloth thickness plus the collider radius**. Equality fails. Hover over
   a number for more digits. Blocked pairs appear first. With no active
   colliders only the garment pair is tested. Later motion can still fail.
   Select a row and use **定位起始两面** to visit the start frame and
   select both faces. Use input view to see the geometry that was tested.
   A collider with its own self-contact enabled also has an independent
   start check for nonadjacent faces. Turning that setting off leaves its
   contacts with both garments and other bodies active. Check the visible
   proxy motion before deciding to do this.
2. **联合解算** captures both members on one timeline, resamples both to
   detect edits and runs one worker. An edit during capture, cancellation,
   failure or success leaves the old attachment alone.
3. In **Cache** (缓存), select the joint version. **挂载所选两件** replaces
   both attachments in one undoable action. **本件输入** and **本件缓存**
   switch only the active member's display. **解除两件挂载** releases both
   bindings without deleting files. Detach before installing a single
   garment or changing partners.
4. **核对所选两件** compares both input hashes without writing a new job.
   With the original inputs present, a mismatch also identifies the first
   changed sample on either member. See [timing and inputs](Timing.md).
   Pending verification and a verified mismatch are separate states.
   A compatible older pair can be played even if animation has changed.
   Contact wireframes refer to the shared bodies. The settling check is
   specific to the active garment.
5. **查看联合间距…** verifies the two CSV files before drawing. Click the
   graph or use the slider to inspect a sample. Zoom near thickness with
   **放大近距**, or jump to the minimum with **最小间距**. Long plots retain
   the extremes and endpoints of each bucket. Only **定位两面** seeks and
   selects the local faces. Both members must be playing this version.
   A fractional reading comes from the solver substep. To see the actual
   cloth pose at that step, enable [Record substeps](SubstepPlayback.md)
   before the joint run and mount both members. Ordinary caches show the
   preceding whole frame.

The Maya commands are `pyrInspectLayers(first, second)`,
`pyrAttachLayers(relativeResultPath, cloth=first)` and
`pyrDetachLayers(cloth=first)`. The two-member capture and comparison
flows are in `pyrrha_physics.layer_capture`. Run `maya.layer_task` and
`maya.layer_cache` with CUDA enabled, then use the `Layers` suite of
`Tests/Maya/run_gui.ps1` to test the actual manager.

## Friction and openings

Under **Simulation**, select the garment and collider. The pair override
is a static connection to that collider's identity. Clear the override to
inherit the collider value. Zero removes tangential friction for that
pair and retains normal contact. Cloth self-contact, cloth against cloth
and contacts between different colliders use 0.35. The other garment's
setting is independent. The input hash records the effective coefficient.

In the pair start check, open the cross-section tool. Pick the inner
garment, a probe collider, a point on the section in world millimetres,
the normal from inner to outer, the entry direction and a span. Supply
an outer edge vertex to track passage beyond it. Check the animated Goal
against the collider target first. An active target conflict describes
the requested motion. The simulated cloth and the driven proxy can deviate
from those targets. Compare the two sides separately.

Record a section with the solve for actual substep evidence. The optional
`probe.jsonl` in the group contains target and proxy measurements. Its
settings and digest are tied to the mapping. Read the recorded samples
from the joint clearance view, or recompute a different section at whole
frames using the recorded geometry. Missing, ambiguous, reversed or
out-of-range crossings cannot establish a valid insertion. A damaged
section is unavailable for inspection and leaves the saved motion intact.

Compare the animation target and the solved proxy on the same section
line. The available width is the distance between the two cloth
midsurfaces along that line. The required width is the probe's span on
the line plus both garment-to-probe clearance requirements. Each side
reports its own signed margin after subtracting its requirement. The two
margins add up to the remaining width. Positive total space can still
leave one side short when the probe is off center.

**Tightest side** finds the first sample with the smallest single-side
margin among measurable overlapping proxy sections. Each cloth must have
one unambiguous hit and the probe must have two distinct, opposite
crossings. Missing measurements cannot establish clearance. Also check
the nearest triangles on the whole garments. They can be away from the
chosen line.

## Worker

Create a fresh group directory under the same `cache/pyrrha` as both
captures. All three directory names must be distinct, 32 lowercase hex
digits each. Write `pair.json` with these fields.

- Use integer `schemaVersion` 1 for a uniform pair without a probe, 2
  for a uniform pair with a probe, or 3 when materials or effective
  collider friction differ. Version 3 may include a probe.
- The optional `probe` object contains `inner`, `collider`, the inclusive
  zero-based step range `first` and `last`, `originMm`, unit vectors
  `normal` and `entry`, `halfSpanMm` and the outer `edgeVertex` or −1.
  Use `pyrrha_physics.layer_probe.for_capture` to validate the values.
- `groupId` is the group directory name.
- `members` is an array of two objects. Copy only `jobId`, `clothId`,
  `inputHash` and `topologyHash` from each member's `job.json`.

Run `PyrrhaCudaWorker layers --job <group>/pair.json` using the same runtime
environment as [independent CUDA jobs](CudaDevelopment.md). The diagnostic
worker does not support this command. Read `status.json` in the group.
Create `cancel.request` there to request cancellation. Progress counts
output frames, including the initial pose. A failed or cancelled attempt
requires a new group and fresh captures. Only `complete.json` confirms
publication. The internal `simulation` folder has the combined input,
solver logs and measurements. Do not mount it as a cloth.

## Reading results

- Each garment's schema 7 `result.json` contains a `layers` object with
  `groupId`, `index`, `peerJob`, `memberSchema`, `combinedInputHash` and
  `mappingHash`. Each position stream contains the garment's original
  vertex order. Contact recordings hold identical shared geometry.
- The group stores `mapping.json` with members in ascending cloth ID order.
  Its vertex, face and channel offsets refer to the combined simulation.
  Subtract the corresponding base to convert a global index into a local
  index. The member index has no relation to physical depth. Mapping schema 2
  records the separate material and effective collider coefficients on
  each member. Schema 1 is the uniform mapping. Both use half the sum
  of thicknesses as the layer threshold.
- `layers.csv` measures the minimum triangle distance in metres at every
  output frame. `substeps.csv` includes step 0 and all accepted substeps.
  Both use local face indices. The mapping records both SHA-256 digests and
  minima. Sample time is the start frame plus step divided by substeps.
  A distance below the layer threshold minus 0.001 mm rejects the sample. These
  discrete checks cannot certify the paths between samples.
- `complete.json` binds the exact bytes of the mapping and both result
  manifests. Opening either member for attachment verifies both position
  streams. Playback checks the local frame. The independent contact reader
  verifies its own auxiliary recording on demand.
- **Pair Clearance… → Drives by garment…** reads the optional
  `simulation/drives.csv` in substep and channel order. Channel
  `layer1_000` means the first channel of member 1 in the mapping.
  Follow is recorded as an attachment in the combined run. The report
  restores each channel's original identity and type, subtracts the
  owner's vertex base, and rejects indices outside that garment.
  Lookup works from either member. Shared collider extrema are omitted
  here. [Inspect the measured range](ShotReview.md) to separate a full
  pull from the release. A missing drive table leaves layer clearance
  and position playback available. Drive CSV files are diagnostics and
  are outside the completion receipt.
- A rejected body contact can leave a [contact failure record](ContactFailure.md)
  under `simulation`. Its cloth face numbers address the combined mesh.
  The group reports the garment and local face with the least remaining
  clearance for the target and actual proxy, and the measured layer gap. A
  tracking failure alone does not imply a garment intersection.
  Use [the group review command](ContactFailure.md#check-a-rejected-joint-solve)
  to recover local indices directly from the verified inputs. In Maya,
  open **缓存** and **失败记录** from either garment. Only a verified
  recording enables cross-sections and local face selection.

CTest cases `core.layers`, `core.layer_output`, `physics.layers`,
`physics.layer_pair` and `physics.layer_worker` cover mapping, partial
publication, a no-contact control, numerical equivalence, shared motion,
concurrent claims and rejection paths. Maya cases `maya.slot`,
`maya.slot_release`, `maya.layer_material` and `maya.friction_pairs` exercise
the authoring, recording, mixed material and sliding support paths.

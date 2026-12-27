# Two garments in one CUDA simulation

Use two fresh [physical captures](PhysicalJobs.md), one per garment. Keep
the same timeline, frame rate, substeps, gravity, material parameters, FEM
preconditioner, velocity prediction setting and active collider samples.
With [automatic velocity prediction](PhysicalJobs.md#velocity-prediction),
Maya uses the combined cloth vertex count. For example, two garments
with 16,384 vertices each enable prediction for both captures even
though each garment alone would run without it.
Enable self contact on both.
The solver treats the two triangle blocks as a single disconnected mesh.
Each block keeps its pins, soft channels and sampled targets. Shared moving
surfaces enter the solve once. The minimum initial surface distance must
exceed the material thickness. For this pair the solver uses the higher of
the original thickness and its float32 representation, so a rounded tie
stays blocked. The solver assigns no inside/outside label.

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
2. **联合解算** captures both members on one timeline, resamples both to
   detect edits and runs one worker. An edit during capture, cancellation,
   failure or success leaves the old attachment alone.
3. In **Cache** (缓存), select the joint version. **挂载所选两件** replaces
   both attachments in one undoable action. **本件输入** and **本件缓存**
   switch only the active member's display. **解除两件挂载** releases both
   bindings without deleting files. Detach before installing a single
   garment or changing partners.
4. **核对所选两件** compares both input hashes without writing a new job.
   Pending verification and a verified mismatch are separate states.
   A compatible older pair can be played even if animation has changed.
   Contact wireframes refer to the shared bodies. The settling check is
   specific to the active garment.
5. **查看联合间距…** verifies the two CSV files before drawing. Click the
   graph or use the slider to inspect a sample. Zoom near thickness with
   **放大近距**, or jump to the minimum with **最小间距**. Long plots retain
   the extremes and endpoints of each bucket. Only **定位两面** seeks and
   selects the local faces. Both members must be playing this version.
   A fractional reading is from the solver substep. The viewport still
   shows the preceding whole frame.

The Maya commands are `pyrInspectLayers(first, second)`,
`pyrAttachLayers(relativeResultPath, cloth=first)` and
`pyrDetachLayers(cloth=first)`. The two-member capture and comparison
flows are in `pyrrha_physics.layer_capture`. Run `maya.layer_task` and
`maya.layer_cache` with CUDA enabled, then use the `Layers` suite of
`Tests/Maya/run_gui.ps1` to test the actual manager.

## Worker

Create a fresh group directory under the same `cache/pyrrha` as both
captures. All three directory names must be distinct, 32 lowercase hex
digits each. Write `pair.json` with these fields.

- `schemaVersion` is the integer 1.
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
  index. The member index has no relation to physical depth.
- `layers.csv` measures the minimum triangle distance in metres at every
  output frame. `substeps.csv` includes step 0 and all accepted substeps.
  Both use local face indices. The mapping records both SHA-256 digests and
  minima. Sample time is the start frame plus step divided by substeps.
  A distance below thickness minus 0.001 mm rejects the sample. These
  discrete checks cannot certify the paths between samples.
- `complete.json` binds the exact bytes of the mapping and both result
  manifests. Opening either member for attachment verifies both position
  streams. Playback checks the local frame. The independent contact reader
  verifies its own auxiliary recording on demand.
- A rejected body contact can leave a [contact failure record](ContactFailure.md)
  under `simulation`. Its cloth face numbers address the combined mesh.
  The group reports the garment and local face nearest each of the target
  and actual proxy, and the gap measured from the rejected geometry. A
  tracking failure alone does not imply a garment intersection.
  Use [the group review command](ContactFailure.md#check-a-rejected-joint-solve)
  to recover local indices directly from the verified inputs. In Maya,
  open **缓存** and **失败记录** from either garment. Only a verified
  recording enables cross-sections and local face selection.

CTest cases `core.layers`, `core.layer_output`, `physics.layers`,
`physics.layer_pair` and `physics.layer_worker` cover mapping, partial
publication, a no-contact control, numerical equivalence, shared motion,
concurrent claims and rejection paths.

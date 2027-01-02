# PyrrhaPhysics

English | [Japanese](Docs/Readme/README.ja.md) | [Simplified Chinese](Docs/Readme/README.zh-CN.md) | [Traditional Chinese](Docs/Readme/README.zh-TW.md) | [All languages](Docs/Readme/README.md)

An open-source GPU-accelerated physics simulation framework for high-fidelity cloth animation and offline production workflows.

The diagnostic pipeline for Maya 2022 and 2025 samples animation, runs
a standalone worker, verifies results and plays back project-relative caches. The
diagnostic backend applies a known positional offset for validation.
Both default builds work without CUDA or a physics library.

## Install from a ZIP on Windows

The combined ZIP supports Maya 2022 and 2025 with one installation. Close Maya and move any previous PyrrhaPhysics installation outside Maya's module search paths. From one ZIP, put `PyrrhaPhysics.mod` and `PyrrhaPhysics` directly in `Documents\maya\modules`. Start Maya and load `PyrrhaMaya` in the Plug-in Manager. Use Python 3 in Maya 2022.

## Inspect and refine a shot

- In **Simulation**, check each collider's self-contact and the starting
  gaps. [Solve a pair](Docs/Layers.md) with separate materials and
  per-garment collider friction. Use **Entry Section and Goal Scan…** to
  check insertion, withdrawal and the space left on each side of the tip.
  Zero friction retains normal contact.
- In **Constraints**, use **Pull and Release…** for grip reach, weights,
  weighted rest area and strength keys, or **Strip release…** for rest-length intervals.
  Under **Pull and Release…**, [Grip clearance…](Docs/ShotReview.md#grip-clearance)
  compares painted vertices with the recorded collider. Preview a tighter
  patch by distance and side before editing the weights.
  On a new Goal, **Capture simulation pose…** copies an editable target
  from a mounted physical result for a new solve.
  **Ribbon preset** under **Simulation** enables tighter convergence,
  MAS and velocity prediction for the entire solver. Keep the old version
  and compare the shape of the free end after release.
- In **Wrap**, [inspect the final mesh](Docs/ShotReview.md) or a selection
  of vertices or faces. **Viewport speckles…** shows the active camera's
  clipping distances. Create a separate pose preview or compare UVs,
  materials and locked points. Check the whole mesh over the affected
  range before exporting a shaped pose. In **Output**,
  use **Verify last sequence…** to read the samples back.
- In **Cache**, [check the first changed input and view task timing](Docs/Timing.md).
  **Go to Peak Iterations** jumps to the substep with the most Newton
  iterations. A standard solve from rest allows 100 per substep. In
  **Simulation**, select **Max 320 iterations** to raise the
  limit at the same tolerance. **Tighter convergence** already allows 320.
  A simulation edit needs a full solve. A display-only edit needs a new
  display check and updated downstream output.
- Use [the inspection tools](Docs/Inspections.md) to check a shot before editing
  it. **Grip diagnostics…** shows each point's error in the mounted version.
  **Local refinement preview…** compares added vertices. Use **Preview pairs…**
  before sewing and **Inspect pairs…** for a saved seam. **Local layer order…**
  checks a patch against your outward direction. Previews leave the mesh and
  seams intact. The original start check still controls submission.

## Build on Windows x64

Use CMake 3.21 or later for Maya 2022 and 3.27.3 or later for Maya 2025.
Install the Visual Studio C++ desktop tools. Run the commands from the
repository root in PowerShell.

### 1. Standalone worker (Visual Studio 2022)

```powershell
cmake --preset worker
cmake --build --preset worker
ctest --preset worker --output-on-failure
cmake --install build/worker --config Release
.\build\stage\PyrrhaPhysics\worker\PyrrhaWorker.exe --version
```

### 2. Maya module

Use the SDK headers and import libraries for each target. For a custom
installation, set `MAYA_LOCATION_2022` or `MAYA_LOCATION_2025` in the current
shell before configuring the corresponding preset.

| Maya | Python | Qt | Visual Studio | `MAYA_MODULE_PATH` |
| --- | --- | --- | --- | --- |
| 2022 | 3.7 | Qt 5 / PySide2 | 2019 (v142) | `build/stage/2022` |
| 2025 | 3.11 | Qt 6 / PySide6 | 2022 (v143) | `build/stage/2025` |

Build the worker once. Run the block for each Maya version you use.
Keep each `.mll` in its own module directory.

**Maya 2022**

```powershell
cmake --preset maya2022
cmake --build --preset maya2022
cmake --install build/worker --config Release --prefix build/stage/2022
cmake --install build/maya2022 --config Release
ctest --preset maya2022 --output-on-failure
```

**Maya 2025**

```powershell
cmake --preset maya2025
cmake --build --preset maya2025
cmake --install build/worker --config Release --prefix build/stage/2025
cmake --install build/maya2025 --config Release
ctest --preset maya2025 --output-on-failure
```

After editing Python, run `./Tools/Install-MayaScripts.ps1` to update both
staged modules. Add `-MayaVersion 2025` to update only Maya 2025.

The Maya smoke test uses `mayapy` to load, unload and reload the staged
plug-in and check its version against the installed worker. To test with
an existing Maya project, pass `-DPYRRHA_TEST_PROJECT="<project root>"`
when configuring `maya2022` or `maya2025`. The directory must contain `workspace.mel`.

For an interactive session, add the matching directory (`build/stage/2022`
or `build/stage/2025`) to `MAYA_MODULE_PATH` before launching Maya. Run the
following in Maya's Python Script Editor.

```python
import pyrrha_physics

pyrrha_physics.load_plugin()
print(pyrrha_physics.worker_path())
```

Once `PyrrhaMaya` is loaded in interactive Maya, other tools can open or
focus the Physics Manager with `maya.cmds.pyrrha_physics_tools()` in Python
or `pyrrha_physics_tools;` in MEL. The command takes no arguments.

Alternatively, use `./Tools/Open-Maya2022.ps1 -Project "<project root>"`
or `./Tools/Open-Maya2025.ps1 -Project "<project root>"`.
Each launcher opens an isolated Maya session with the staged module and Manager.
Add `-Scene "scenes/example.mb"` for a trusted scene in that project.
Use `-Textured -Camera PortraitCam` to open a saved view if the scene has
that camera transform. Use a [panel language code](Docs/Localization.md),
for example `-Language zh-TW`, to set the language for this session.
Use `-Frame 60` to inspect an integer frame inside the scene's playback range.
If the scene includes lights, add `-SceneLights` to use them in the viewport.
For dark fabric, try `-ViewTransform "Un-tone-mapped (sRGB)" -Exposure 1.35`
in the standard Maya 2022 color configuration. These options affect only the viewport.
Use `-Check` to verify loading in a separate test process and then exit.

Loading the plug-in adds a **Pyrrha** button to Maya's **Custom** shelf.
Click the red emblem to open or focus the same panel as
**Pyrrha > Physics Manager**. The active shelf stays selected. If you
removed the Custom shelf, use the menu instead.

#### Panel language

Open **Pyrrha > Physics Manager**. The language selector at the top lists
[24 choices](Docs/Localization.md), including Simplified and Traditional Chinese.
The first time you open the panel, it follows Maya's UI language and falls back
to English for unsupported locales. Maya remembers your selection. Narrow docks
use shorter tabs or a page selector. Hover over a short tab for its full name.

The setting applies to the eight Manager pages. The fit, clip preview, clip
map and wrinkle layer windows update immediately. Switching languages
preserves your selection and any pending confirmations.
Maya menus, the Attribute
Editor, separate tools and raw worker messages may use a different language.
Scene names, commands, cache paths and unit symbols stay unchanged.

### 3. Optional native worker

See [CUDA development build](Docs/CudaDevelopment.md) for the isolated
C++20 solver, CUDA tests and developer-only staging procedure.

The CPU-only [motion review tool](Docs/Motion.md) measures settling and
late movement on published caches, including selected output vertices.

### 4. Pose textures

After mounting a physical result, select **Pyrrha > Bake Pose Maps…**.
The standalone worker build installs [PyrrhaBakeWorker](Docs/PoseBaking.md).
It inspects and bakes selected physical poses into tangent-space normal maps,
risk masks and surface deviation measurements for a matching low mesh.

To adjust a direct receiver at one chosen frame, use **Fit Pose…** after
inspection. The [static pose fitting workflow](Docs/PoseFit.md) checks
captured targets, self clearance and fit error. Review the largest errors
and confirm installation for an undoable Maya blend shape. The
[continuous fit worker](Docs/FitClip.md) can also publish and replay a
range of independently fitted frames. Its optional checked motion mode
preserves the integer fits and tests clearance between sampled poses
against the captured targets and nonadjacent cloth faces. Use
**Fit and Preview Clip…** to [fit a frame range, reopen a clip and review it in Maya](Docs/FitClip.md#motion-preview-in-the-manager)
without replacing the receiver's animation.
Choose **Clip Maps…** to [bake and preview a fitted sequence](Docs/ClipMaps.md#maya-window).
The material connects to the independent preview and can be undone in one step.

For two or more finished RGB16 maps use **Pyrrha > Normal Atlas…**.
[Choose the neutral pose](Docs/NormalAtlas.md#maya-window), review
the layers and export a checked sequence of mixed normal and risk maps.
The atlas workflow can run with an empty scene in the original project.
Maya exports number the textures from 0001. The manifest pairs each
scene frame with its file number. See [timing a file node](Docs/NormalAtlas.md#timing-a-maya-file-node).

## Run the diagnostic

Load the local module as shown above. Select a single editable, non-instanced
triangle mesh in a Y-up project and use **Pyrrha > Create Cloth**. The
original animation remains on the intermediate input shape. The result
shape uses the same transform. **Pyrrha > Physics Manager** exposes scene
relationships, the solver range and the cache list. The Attribute Editor
and Manager both edit the same solver node.

1. Open **Simulation**, set an inclusive integer frame range and check the scene.
2. Run the diagnostic. Maya samples frames in short steps and restores the
   original time and selection. The standalone worker adds 1 cm to world Y
   per frame since the start. It never modifies the source mesh.
3. In **Cache**, explicitly attach the desired version. Switch between the
   input and cache, or undo the attachment. Moving the time slider never runs
   the worker. Compare inputs to re-sample the hash without creating a job.

For two garments on one solver, [check their starting separation and run
a joint simulation](Docs/Layers.md#maya) from the CUDA mode of
**Simulation**. Attach the resulting pair in **Cache** to review both sides
of the closest contact.

To inspect cloth between frames, enable **Record substeps**
before a CUDA solve with at least two substeps per frame. Check the
space estimate, then mount the new **Substep playback ×N** result.
[Playback and storage](Docs/SubstepPlayback.md) covers both single
and joint jobs. The option is off by default.

In a [display scan](Docs/ShotReview.md#inspect-the-last-visible-mesh),
click **Match cache rates**. Keep **Interval offset** at 0% for the
recorded grid. Scan again at 50% and 99% to inspect the midpoint and
a time just before each next recording. By default the cloth holds its
previous pose while animated objects can move.

With multiple comparison meshes, set **Clearance for** to one mesh,
choose **Smallest gap** or **Other face** and click **Find worst**.
Use **Go to sample and select** to locate the corresponding face.
Switching meshes reuses the same scan.

On **Cache**, try **Linear substep interpolation** for a mounted substep version.
This linearly interpolates recorded positions without another solve. A
joint version switches both garments together. Inspect contacts again.
A straight path can cut across an obstacle. Mounting a version turns the
option off. [Playback details](Docs/SubstepPlayback.md#between-recorded-poses)

Use **Cache → Compare Caches…** to compare two results for the same
cloth. The default reads whole frames. Turn on [Compare shared
substeps](Docs/SubstepPlayback.md#compare-shared-substeps) to use
the actual samples stored by both versions. For example, recordings with
6 and 8 substeps share whole and half frames. The plot can locate the
first threshold crossing and the worst vertex without changing mounts.

Compare the whole garment first. Select the grip or support vertices
on the mounted simulation output, click **Use selected vertices** and
compare again to see [local peaks and threshold crossings](Docs/SubstepPlayback.md#compare-a-vertex-selection).
Jumping to a peak preserves the set. Click **Use selected vertices**
again to replace it or **Use whole mesh** to clear it.

The scene stores a project-relative path under `cache/pyrrha/<jobId>/`.
Keep the entire directory together when moving a project. Independent jobs
publish a final `result.json`. For [joint CUDA results](Docs/Layers.md),
keep the group and both garment directories together. The shared
`complete.json` publishes both results. Aborted attempts remain separate.
`pyrCache.outStatus` reports `cache`, `input`, or a fallback reason.
Changing identity or triangle order blocks attachment.
See [physical job settings and compatibility](Docs/PhysicalJobs.md) for
versioned simulation parameters and replay checks. Missing files and
invalid frames fall back to the animated input.

**Development build.** The node type IDs are temporary. Use only disposable
scenes. Obtain assigned Maya IDs before distributing a plug-in or persistent
assets. Use a project path that Maya itself can open. On some Windows
configurations Maya 2022 and the OS use different code pages.

## Simulate a cloth

Stage the [optional CUDA worker](Docs/CudaDevelopment.md). After **Create Cloth**
open the Manager and check that the CUDA probe displays a device. The eight
pages are Setup, Materials, Constraints, Simulation, Cache, Wrap, Output
and Debug.

1. Set the range and go to its start frame. Switch playback to the input.
   The shape at this frame defines the initial surface. Initial velocity is zero.
   Use clean, consistently wound non-degenerate triangles.
2. Click **Bind Rest Frame** in Setup. This ignores the selection and keeps
   existing fixed vertices when the topology is unchanged. In Constraints,
   select some vertices on the cloth and click **Fix Selected Vertices** to hold them
   at their world positions from the rest frame. If animated targets or
   other constraints support the cloth, you can skip fixing vertices.
3. Each cloth starts with a new physical material. In Materials you can
   assign an existing scene node and inspect the affected garments before
   editing it in the Attribute Editor. **Make Unique** copies the values and
   reconnects only this garment in one undoable operation. **Save As…** keeps
   an unused copy. Presets are starting values without measured calibration.
   Edit full thickness in mm on the cloth. Surface density in g/m²,
   stretch in Pa, the shear parameter and bending in N·m belong to the
   material. The solver uses half the full thickness for contact.

   To retain a fold, choose the material in the list and try **Flow rate**
   6/s, **Yield curvature** 30/m and **Max angle change** 85°. Fold with a
   Goal and key its strength down to zero. A rate of 0 keeps the cloth
   elastic. **Flow duration** 0 allows the natural angles to evolve
   throughout the shot. Enter a duration in s to retain those angles
   after an initial shaping pass. [Bending plasticity](Docs/PhysicalJobs.md#bending-plasticity)
   requires the patched CUDA build.
4. Optionally select a separate animated triangle mesh and use **Create
   Collider**. The starting gap must exceed the sum of the two contact radii.
   At each substep the worker drives a compliant surface toward the target and
   checks tracking and distances to the visible mesh. These checks cannot
   guarantee clearance between samples. In Setup, choose a
   collider to edit the radius in mm or its friction coefficient (default
   0.35, zero for frictionless contact). Clear **Enabled** to omit the model
   from capture without deleting it. **Select Mesh** selects its input.
   Leave **Self-contact** enabled by default. For a dense animated hand mesh,
   verify finger clearance throughout the shot before disabling self-contact
   on that collider alone. Contact with the cloth, cloth self-contact and
   contact with other colliders remain independent. Check finger motion again after solving.
5. Choose **Cloth Solve · CUDA** in Simulation, check, run and explicitly mount
   the desired output under Cache. Changing bending, thickness or
   editing shared parameters requires a new solve to see the new motion.
   Old versions remain available without recalculation. A frame change
   never updates the stored version.

In Simulation, **Gravity Y** sets the common vertical acceleration in m/s²
(default -9.81, zero for no gravity). Clear **Self-collision** only when
allowing the garment to pass through itself is acceptable. External
contacts remain enabled. These and the collider settings are static
for a solve. The **Preconditioner** selector defaults to diagonal.
Selecting MAS explicitly can reduce solve time on larger meshes at the
cost of more setup work and potentially different folds. The Cache list
shows the recorded method for each result. The Cache overlay reports the recorded radius and friction
even if the live settings change. Older versions still play. An input
check marks previous solver settings as stale because new captures also
use a tighter linear solve tolerance. See [physical jobs](Docs/PhysicalJobs.md).

**Simulation → Velocity prediction** defaults to **Auto · Large meshes**.
Prediction runs when the solve includes at least 32768 cloth vertices.
A pair counts both garments together. Colliders do not count.
Use **Always on** or **Always off** to override the default for the solver
group. **Always off** restores the original solver path.
Prediction requires the [patched CUDA build](Docs/CudaDevelopment.md#velocity-prediction)
and can reduce iterations with the same substeps and tolerances. Local
folds can move. Compare versions in **Cache** before choosing a take.

One solver owns the shared range, substep count and colliders. Select a
garment or use the Manager's selector to submit and inspect a specific cloth.
By default each cloth runs independently. Use **Solve Pair…** for two garments. The physical materials
have no effect on render shaders.

## Start under gravity

After **Bind Rest Frame**, choose **Simulation → Initialization** on the
active garment. **Standard** keeps the usual stress-free start with fixed
vertices, soft targets or stitches. For a garment resting on a body, try two independent
CUDA solves with the same initial shape, material, motion and gravity.

1. Enable the collider. For **Contact only**, clear fixed vertices and all
   soft targets, then disable stitches. This gives a stress-free baseline with contact.
2. Select **Sag-free**. Use **Check Initial Support…** to inspect the
   gaps and select candidate vertices. With self contact enabled, use
   **Select Closest Cloth Faces** to inspect nearby layers. Separate any
   pairs with nonpositive margin. Run again. The worker computes internal stress
   once before advancing. It keeps the first positions and mass unchanged.
   Free vertices can still slide, lift and fall when support moves away.
3. Mount each version in **Cache**. Inspect **Solver Metrics** and use
   **Select Component** on a peak row. After changing inputs, run
   **Check Inputs** and solve again to update the material state.

Each disconnected part needs support. At load-bearing contacts with the
body, the starting distance must exceed the sum of both radii by less
than 0.5 mm. The fit assumes compressive normal reactions,
without relying on friction. Explicit pins are also supported in Sag-free.
Use Standard for a joint solve. See [setup, diagnostics and limits](Docs/SagFree.md).

New Sag-free solves integrate the positive squared-edge terms of the
initial stress implicitly during motion. Older **Sag-free v1** caches
remain playable. Simulate again to use the new integration.

## Manage fixed vertices

The **Fixed Vertices** section at the top of Constraints shows the count for
the current cloth. Click **Select Fixed** to inspect the set in Maya.
Adjust the selection and click **Replace with Selection** to replace the entire set.
**Clear Fixed** releases all fixed vertices. Both edits support undo and leave
the rest frame, follow weights and constraint nodes intact. If the topology
changes, clear the old set, bind the new rest pose and select vertices again.
Run a new solve to see edits in the cache.

In Maya Python, use `cmds.pyrBindRest(cloth=cloth, restOnly=True)` to bind
just the rest frame, `cmds.pyrSetFixedVertices(cloth=cloth)` to replace the
set from the selection and `cmds.pyrSetFixedVertices(cloth=cloth, clear=True)`
to clear it. For compatibility, the original `pyrBindRest` call still binds
the rest pose and fixes the selection together. Its `noFixed=True` option
still clears any fixed vertices while binding.

## Animate constraints

Use the **Constraints** page or **Pyrrha > Create Constraint**. Select
vertices on the cloth, then choose a type.

- **Pin** starts at strength 1 and holds the points near their world
  positions at creation. Fixed vertices in Constraints take precedence.
- **Attach** starts at 1. **Grab** starts at 0. For either, select a
  non-instanced locator, transform or joint and click **Use Selection**.
  The binding uses the target transform at the creation frame, even if
  you pick it at a different time. Each vertex keeps its own offset.
  When a valid previous cache is visible, the displayed pose supplies
  the binding positions. For Grab, **Grip stiffness multiplier** scales
  just this pull from 1 to 4. Higher values can increase stretch and
  recoil. Choose a [release mode](Docs/PhysicalJobs.md#grab-stiffness-and-release)
  in **Pull and Release…**. Quadratic and cubic fades unload earlier.
  **Symmetric fade (S-curve)** changes strength slowly at both ends and
  fastest in the middle. Check recoil after the release.
  By default, later keys can pull again. For a final release, select
  **Stay at zero through F…**. This extends the edit to the end of the
  solve. Check the interval before enabling replacement again. Undo
  restores the previous keys. Solve again to see the new motion.
- **Goal** follows an independent animated triangle mesh at matching vertex
  IDs. Select cloth vertices, create Goal, select the mesh and click **Use
  Selection**. Keep vertex IDs and ordered triangles identical. Each substep
  uses the target's world positions directly, with no bind offset. Use one
  Goal per shape with its own painted weights and keyed strength. Overlapping
  soft targets add their influences. Green lines point to the target vertices.
- **Surface · Attach** follows an independent animated triangle mesh, even
  with different topology. Create it on selected cloth vertices, then pick
  the mesh with **Use Selection**. The original gap is retained. Adjust
  **Normal offset** in mm if needed. **Slide radius** 0 targets the bound
  point. A positive value allows local tangential travel in mm. The green
  rings show where the soft restoring force starts. Use small radii on
  curved surfaces and add a collider separately for contact.
  [Surface attachment and sliding](Docs/PhysicalJobs.md#surface-attachment-and-sliding)
- **Hold · One-sided support** starts at 0. Pick a rigid control with local
  +Y pointing towards the free side. Its translation and rotation carry
  each bound height. Sideways motion and lifting off are free. Use **Pull
  and Release…** to ramp up through a pose and hold to the last frame.
  Inspect the silhouette and use separate collision geometry for contact.
  [Holding a moving hem](Docs/ShotReview.md#hold-a-moving-hem)
- **Follow Input** drives the selected region from the animated input mesh.
  Fill the selection or the whole garment and set the strength.

Use **Mute strength** on a Pin, Attach, Grab, Goal, Surface or Hold to capture every step at
zero strength. The animation curve, weights, target motion and contacts stay
intact. The dimmed field shows the stored value. Clear the checkbox to
restore it. Recheck the input and run a new solve for each comparison.
The switch is saved as `pyrConstraint.muteStrength` and supports Undo.
It applies to the entire recording. To release at one frame, use the curve.

Use **K** to key the strength. On an animated strength, editing its value
in the Manager sets a key at the current frame. Use Maya's Graph Editor
to shape the curve. A zero strength releases the target and keeps the
simulated velocity. Static weights and sampled strengths are in [0, 1].
Their product scales the soft position energy. Multiple targets affecting
one point contribute additively, so check the individual tracking errors
in `drives.csv`. The solver samples at each substep. Changes in triangle
order require rebinding and new weights. Neither brushes nor curve edits
start a simulation.

### Sew panels and release a seam

Open **Constraints → Stitch** or **Pyrrha > Create Constraint > Stitch…**.
Select one open edge chain and click **Store Side A**. Select a second
chain and click **Stitch to B**. Use a single vertex on each side for a
tack. By default the point counts must match. Turn on **Match by arc length**
before creating the seam for unequal chains. Keep the sides disjoint.
Check the blue lines in **Debug** and use **Reverse B** if they cross.

Threads only pull. **Slack length** is in mm and respects cloth thickness
when self-contact is enabled. **Delay** counts from the solver start,
**Close** controls tightening and **Zip** spreads it along the seam.
Negative Zip reverses the order. Set **Hold** above zero to release that
many frames after closing. Zero keeps the seam in place. The mesh retains
its original topology. Re-simulate after editing. For a seam between
two garments, use **Solve Pair…** with matching bending plasticity,
self-contact on both garments and the Standard start. See [stitch settings and command](Docs/PhysicalJobs.md#stitching).

### Show constraints during playback

On **Debug**, enable **Show Constraints in Viewport** for the active garment.
Use a standard Viewport 2.0 panel. You can switch tabs, change the selection
or play the timeline without entering a paint tool.

- Red marks fixed vertices. These take precedence over soft constraints.
- Yellow marks the current Pin vertex. When it moves away from its world-space
  binding position, an orange cross marks that fixed point and a dashed
  yellow line connects it to the vertex.
- For Hold, green lines show any height deficit along local +Y.
- Green marks Grab and Attach. Solid green segments
  connect the displayed vertices to their current targets, including the
  binding offsets. A dashed line leads from the weighted center of these
  targets to the controller origin. Coincident endpoints have no line.
- A positive weight gives a marker. Its brightness tracks weight times
  the current strength. A dim hollow marker indicates zero strength.
  Dense groups use small points and hollow diamonds. Use **Paint Weights** to
  examine a single channel or the input follow map.

The overlay reads live settings on the displayed simulation mesh.
After editing constraints, solve and mount a new cache to update the motion.
The overlay skips panels with another render override. It closes with the
Manager and resets when you open or create a scene.

### Inspect or update a binding

Choose a Pin, Attach, Grab or Hold on **Constraints**. Use **Go to Bind Frame** to go
to its original frame. Select input animation or mount a suitable cache,
then click **Check Binding**. Check the source, sample frame and substeps.
At a recorded time you see that sample. Between samples the default is to
hold the preceding substep, or the preceding whole frame on an ordinary cache.
With interpolation on, check both sample times and the blend factor before
using the displayed pose. You can use an older cache if it contains the pose you need.

The table reports distances in mm from stored world positions
to the displayed cloth, including the vertex with the largest change.
RMS uses the painted weights except on the whole-cloth row. The last two
rows compare the displayed pose with current and proposed targets before
applying strength. Changes to a controller at bind time can leave an offset
even after updating the points. Pick the target again only if you want to
replace its inverse matrix too.

**Update Bind Positions** replaces all positions in this constraint, including
zero-weight points that may be painted later. The original binding time,
target, weights, strength keys and mounted cache are preserved. Maya undo
and redo restore the two sets of positions. This edit can change folds
and contact outcomes. Solve a separate version to compare the motion.

For scripts, read the JSON returned by `cmds.pyrRebindConstraint(constraint=node)`.
After reviewing the measurement, pass its `token` as the `confirm` argument to
the same command at the same frame. It rechecks the data before editing.
A stale preview must be inspected again.

## Inspect a result or a failure

The quality selector only changes substeps per frame. Custom values
are kept and the same attribute is editable in the Attribute Editor.
After a failed solve, the Manager identifies known failure types and
offers a jump to the reported time and object while their original
scene identities are valid. This leaves the previous cache mounted.

Select a physical version in Cache and click **Solver Metrics** to read
its optional contact and drive tables. The view lists maximum tracking
errors, minimum clearances after subtracting contact radii, coverage
and release times. Compare weighted rest area and area-weighted RMS
across mesh densities. Select the peak error or its
paint weight and use **Select Component** to find the vertex. Older tables
can omit the [area and weight columns](Docs/PhysicalJobs.md#drive-coverage).
For Hold, [tangential offset and lift-off](Docs/PhysicalJobs.md#free-motion-of-a-hold)
measure allowed motion relative to the moving target. Each positive peak
can be located separately. Older tables can omit these measurements.
Use **Measure range** to isolate the hold or release. A channel with both
partial and full strength lists a separate full-strength maximum. For a
joint version, open **Pair Clearance… → Drives by garment…** to find
the original vertex on either garment. These are discrete solver samples.
A jump to a
subframe does not create a new cached frame. Treat the CSV files as
diagnostic records independent of position-cache verification.
New physical jobs with colliders include a [contact recording](Docs/ContactRecording.md)
with integer-frame targets and observed positions.

Use **View Colliders** in Cache to inspect the **mounted** version in
Viewport 2.0. The version label on the button identifies the recording.
Pick a collider and an integer frame. Magenta shows the animation as
sampled during the job. Cyan shows the solved surface. Yellow lines
show the optionally magnified difference from target to solved position.
Both surfaces and the reported maximum in mm keep their true
scale. In dual mode each edge is split between the two surfaces.
Use **Peak Only** to isolate the largest vector. Press **Q** to leave.
Missing or corrupt contact data does not invalidate the cloth result.

## Paint a weight map

Use **Pyrrha > Paint Weights** to pick Follow Input or a specific
constraint on the active garment. Each entry includes its node name
and linked target, if any. You can also use **Paint Weights** on the
Constraints page. The tool draws temporary grayscale weights over the
simulation output in Viewport 2.0. It does not change a mesh color set,
material or construction history.

- The outer ring indicates radius in cm. The inner ring is the
  full-opacity region. The falloff follows the mesh edges from the hit
  triangle. Use **Selected Vertices Only** to restrict edits to vertices selected
  on this garment before entering the tool.
- Choose replace, add (with positive or negative values) or smooth.
  A stroke uses the largest coverage at each vertex. Moving slowly
  does not repeatedly apply the same dab.
- Drag to preview, then release to commit one undoable stroke. **Esc**
  discards the pending stroke. **Q** exits and restores the selection.
  Switch channels in the Manager. Check the existing cache again after
  changes. Starting a capture also leaves the tool.
- Picking is restricted to the simulation output. Isolate the object
  to avoid obstructions from other scene geometry.

## Wrap a display mesh

Select an independent polygon mesh and bind it to a cloth with
`cmds.pyrBindWrap(cloth="Jersey_Cloth")`. The result uses the target
vertex order, UVs, shading groups and animation. Its per-vertex mapping
is fixed at the solver start. Always check clearance on the final mesh.
See [Wrap a separate Maya display mesh](Docs/MayaWrap.md) for commands,
limits and validation.

## Export deformation sequences

Use **Pyrrha > Export Deformation…** or the **Output** page in Physics
Manager. Export a mounted cloth or display shape with stable polygon and
UV indexes, sampled triangulation, transforms and an optional bind input.
Use the [sequence guide](Docs/Sequence.md) for Maya commands, inspection
rules, the binary layout and the standalone Python reader.
The [Alembic guide](Docs/Alembic.md) covers conversion and independent
readback with the Python interpreter that ships with Maya 2022 or 2025.
Use `Tools/Preview-Alembic.ps1 -MayaVersion 2022` or
`Tools/Preview-Alembic.ps1 -MayaVersion 2025` to review one or two verified deliveries
side by side without loading the Pyrrha Maya module.

## Hem-lift acceptance shot

With the native worker installed, run `Tests/Maya/hem_demo.py` via
mayapy from Maya 2022 or 2025 with `MAYA_MODULE_PATH` set to the matching directory
and `PYRRHA_TEST_PROJECT` set to a disposable project. It builds a
procedural skinned jersey, torso and animated palm proxy. By default each run
creates four binary scenes under `scenes/HemLift_<id>` and a matching
directory in `data` with the job list and measurements. The standard
test uses 30 fps, six substeps per frame and a body drive strength
ratio of 4000. These are scene-specific settings.

Compare the lift and delayed-release scenes at frame 87. The third
variation changes brush coverage alone. The script checks the common
targets at all substeps, the motion after release, contact tracking,
frame checksums and playback in reopened scenes. Run
`Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2022 -Suite Hem -Demo HemLift_<id>` or
`Tests/Maya/run_gui.ps1 -Project "<project root>" -MayaVersion 2025 -Suite Hem -Demo HemLift_<id>`
for the corresponding viewport images. Use the same command with
`-Suite ContactView` on the four-scene demo for display, failure isolation
and cleanup tests.

For a denser simulation, add `--segments 4 --pair` to the mayapy invocation.
This divides each edge into four segments in the rest shape (12462
vertices with the default profile) and runs the free and lift variants.
Use `--method mas` to opt in to MAS for all variants of a new demo.
The original garment vertices retain their IDs. Triangle ancestry,
interpolated skin and collar weights and independently indexed UVs
keep the input comparable. The brush is evaluated on each new surface
after settling. Check the resulting coverage before comparing motion.
Timing reports include sampled **device-wide** memory when nvidia-smi
is available.

Run `python Tests/Maya/hem_resolution.py <project> <baseId> <denseId> <new.json>`
using a separate Python installation with [NumPy](https://numpy.org/).
The optional analysis compares the independent simulations and also
measures motion inside a coarse triangle using only the dense solve.
NumPy is not distributed or loaded into Maya by this project.

## Additional verification

- Worker contract tests use a separate Python 3.7+ interpreter with the
  standard library. A build with `-DBUILD_TESTING=OFF` does not require it.
- The optional `ClearanceProbe <job directory> <new.csv> [stride]` executable
  measures contact distances for saved integer frames with both surface
  streams present. It checks each returned pair of triangle IDs separately.
- Maya tests create disposable subprojects. The CTest suites cover the
  scene graph, sampling, failure handling, async execution and random access.
- For the opt-in GUI test use a fresh PowerShell process and run
  `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2022 -Scale 1` or
  `./Tests/Maya/run_gui.ps1 -Project "<test project>" -MayaVersion 2025 -Scale 1`.
  This launches and closes its own Maya session. Repeat with `-Scale 1.5`
  to inspect a scaled display. Use `-Suite Languages` to check all panel
  languages, narrow layouts and saved preferences.
  Use `-Physics -Suite Environment` to test gravity, contact controls and comparison against recorded settings.
  Add `-Physics` to the full suite to include CUDA and contact
  playback. Add `-Suite Paint` to run real Viewport 2.0 input, overlay
  and large-mesh checks. Logs and captures stay in the test project.
- Run `Tests/Maya/benchmark.py` with mayapy from Maya 2022 or 2025 and the staged module
  on `MAYA_MODULE_PATH`. An optional argument names a new JSON file for the
  report. It measures the 100000-point diagnostic path including host I/O.

## Source layout

- `Source/CPP/PyrrhaCore`: host-independent C++ shared by both builds.
- `Source/CPP/PyrrhaWorker`: standalone executable, built without Maya.
- `Source/CPP/PyrrhaBake` handles CPU inspection, linear PNG output and batch verification.
- `Source/CPP/PyrrhaUipc`: optional C++20 adapter for native CUDA simulation.
- `Source/CPP/PyrrhaMaya`: Maya SDK adapter, built without solver libraries.
- `Source/Python/pyrrha_physics` and `Source/MEL`: Maya scripts and templates.
- `Packaging`, `cmake` and `Tests`: module packaging, build rules and checks.

## Third-party source

[JSON for Modern C++ v3.12.0](https://github.com/nlohmann/json/tree/v3.12.0)
is included as a single header. Its [MIT license](Source/CPP/ThirdParty/nlohmann/LICENSE.MIT)
is installed in the module's licenses directory.

[libuipc v1.0.1](https://github.com/spiriMirror/libuipc/tree/v1.0.1) is pinned
as a Git submodule for the optional CUDA worker. To fetch the pinned source:

```powershell
git submodule update --init -- Source/CPP/ThirdParty/libuipc
```

The staged module does not bundle libuipc. Its upstream
[Apache-2.0 license](https://github.com/spiriMirror/libuipc/blob/v1.0.1/LICENSE),
[NOTICE](https://github.com/spiriMirror/libuipc/blob/v1.0.1/NOTICE) and
file-specific terms, including MPL-2.0 for the Eigen-derived eigensolver,
remain applicable to that source. The Maya SDK is an external dependency.

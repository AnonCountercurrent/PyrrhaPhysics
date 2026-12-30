# Grabbing, releasing and checking the displayed surface

Use the original animated mesh, the solver result and the final visible
mesh as separate inspection points. A successful cache alone cannot certify
the shape after later deformers. All steps below use the Maya 2022 manager.

## Check the opening

Run the initial check in **Simulation**. Inspect the garment and each
active collider with self-contact enabled. The same-proxy test measures
nonadjacent triangles against the proxy diameter. Select a reported face
pair and inspect both triangles at the start frame. A coarse rigid proxy
can work better than a dense one whose nonadjacent triangles start inside
that diameter. Recheck the visible shape after changing any proxy.

For two garments, run **Solve Pair…** and check the pair. Use
**Entry Section and Goal Scan…** to choose the inner member, outer Goal
and collider. Arrange the opening before insertion and keep it open until
the tip clears the edge. Check both entry and exit. A target conflict at
positive strength is a warning about the requested poses. See
[friction and openings](Layers.md#friction-and-openings) for recorded
solver sections, tracking error and the two individual margins.

## Pull a patch

1. Mount a version in the contact pose. Create a Grab on the intended
   garment and bind its control while the garment is in reach.
2. In **Constraints**, select that drive and open **Pull and Release…**.
   For a supported grip, enter the center vertex, frame interval and
   radius in mm. Preview the weights. Edge paths use the rest mesh and
   omit fixed vertices from the driven patch. The reach estimate excludes
   obstacles and stretch. Treat it as a geometric diagnostic.
3. Compare full center weight with unit total weight. These distributions
   can produce different effective strengths. Applying the preview replaces
   all weights of that channel in an undoable operation. Check the pulled
   side and the selected garment before applying it. Compare current and
   proposed weighted rest area in mm², especially when remeshing changes
   the number of driven vertices.
4. Set the start, full-strength, end-of-hold and release frames. A stepped
   release and a gradual fade can have different first rebounds. See
   [Grab stiffness and release](PhysicalJobs.md#grab-stiffness-and-release)
   for the linear, quadratic and cubic options. Replacing
   existing keys in the interval requires explicit selection. Key the
   opening Goal independently of the Grab.
5. Solve and mount the new version. Inspect the observed offset, target and
   combined influence. Protected points and opposing drives can explain
   a large individual error. [Compare caches](Timing.md) across the same
   interval to check both the grip and the distant edge.
6. For a single garment, open **Cache → Solver Metrics**. For a pair,
   use **Pair Clearance… → Drives by garment…**. Compare the
   peak area-weighted RMS against the peak vertex error. A lightly painted
   boundary can have a much larger offset than the center. Choose the
   **Paint weight at peak error** row and **Select Component** to find
   that vertex. **Go to Frame** navigates to its solver sample. To display
   the cloth at that exact time, [record substep positions](SubstepPlayback.md)
   and mount that result. See [drive coverage](PhysicalJobs.md#drive-coverage).
7. Read **Strength at peak error**. The last weak pull before release can
   dominate the all-sample peak. When both partial and full strength are
   present, a second peak covers active samples with strength at least
   0.999999. It can occur on a different vertex. To isolate a pose, set
   the first and last frames and click **Measure range**. Both endpoints
   are included. **Full range** restores the entire job. Reading does not
   change the scene or mounted cache. Initialization diagnostics retain
   the complete interval.

## Grip clearance

Choose a Grab or Attach with a painted center and mount a version with a
contact recording. In **Pull and Release… → Grip clearance…**, pick the
center, a whole frame and a recorded collider. If its transform also drives
the grip, check the suggested collider. A missing live collider can still
be identified by the beginning of its recorded ID.

- **Current paint and fixed points** evaluates the current channel on that
  recorded pose. This works even if the mounted version predates the grip.
  **Recorded paint and fixed points (read-only)** uses the matching drive
  from that version, when available. Both use the recorded cloth positions,
  thickness and collider radius.
- **Measure and preview** compares the distance from the center to the
  animated and solved surfaces, minus the cloth half-thickness and the
  collider radius. Negative values indicate overlap of those radii.
  Filtering uses the solved surface. The 2 mm starting value is adjustable
  and has no effect on the solver's contact parameters.
- Front points along the area-weighted garment vertex normal toward the
  closest surface point. Reversed winding exchanges front and back. A
  grazing direction, a vanishing normal or opposite sides tied for nearest
  can be unclear. The combined option includes these vertices. Proximity
  at a single pose cannot establish a sustained pinch.
- Use **Select matches** and **Select excluded** to inspect the footprint.
  By default, surviving weights stay unchanged. To restore the original
  sum, redistribute it proportionally, saturating each weight at 1. This
  can change the weighted rest area. The center must survive and the
  remaining vertices must be able to carry the requested weight.
- **Keep matching grip weights only** edits the live channel in one undo
  step. It adds no new point, leaves fixed vertices and strength keys
  untouched, and preserves the mounted result. Repeat the measurement
  after changing options, weights or version. Solve a new version and
  review the same original footprint including the excluded rim. Removing
  the worst vertex can lower the reported peak while the rim slips farther.

## Hold a moving hem

1. Mount the lift, stop at a pose you like and select vertices around the
   grip. In **Constraints**, create **Hold · One-sided support**. Leave
   the compressed center unselected if it needs to relax separately.
2. Pick an independent rigid control. Its local +Y points toward the
   free side. Each selected point keeps its own reference height. Rotate
   the control to orient the support. Use a separate collider for contact.
3. Initial strength is zero. In **Pull and Release…**, choose the first
   and full-strength frames and enable **Hold through the last frame**.
   The curve starts at zero and ramps to the peak. Uncheck this option to
   set a release. Key the original Grab independently.
4. Solve a new version. In **Solver Metrics**, use **Measure range** to
   isolate the hold. Check the height deficit, [tangential offset and
   lift-off](PhysicalJobs.md#free-motion-of-a-hold) separately. For each
   positive vertex peak, jump to its time and select its component.
   The latter two readings are available on new jobs. Check the dent
   and the rest of the garment in the view. A height deficit of zero
   can coexist with substantial sideways motion.
   Hold and sliding disks have their own error metrics and are excluded
   from the combined point target in the grip report.

For example, on a lifted hem, bind at frame 80 and reach full strength
at 84. To limit lateral drift, create an additional Attach at that same
pose with the same control and vertices. Before solving, give it a lower
peak (try 0.1) and the same ramp. Attach also resists upward motion. Keep
it separate so you can mute it and compare. For a strong position target
use Attach directly or copy a pose into an editable Goal. A
display-only pose edit has no effect on these physical constraints.

When comparing a crease against a freely hanging version, duplicate the
same motion with the final substep count and solver settings. Mute only
the pull and support channels. Keep the animated body, garment follow,
gravity and colliders. The original drape used for binding can follow a
different character motion. In `maya.hem_support` the test checks that
only the strength stream changes. It subtracts the two signed center
depths relative to their local rings at each frame and compares the
largest absolute residual over frames 90–120 with the one at frame 80.
Large changes in posture can also change this reading.

## Work along a continuous strip

For a regular triangulated strip, select a complete end row of simulated
vertices or use the fixed row. In **Constraints → Strip release…**, check
the direction, controller, normalized range, section count and release
timing. Length is accumulated along the rest centerline. Equal row counts
need not be equal lengths. Preview reports actual rows, millimetres,
coverage and overlap. Transitions can share weights across groups.

Check the approach side before a second grip. The ray check covers the
strip and enabled colliders at that frame. It cannot certify a clear
animated path. Select reported occlusions to inspect them. Creating
channels writes ordinary constraints with editable keys. Retiming a
generated release preserves the earlier pickup. Custom curves can be
edited in Maya's Graph Editor.

For neighboring turns, prefer a known material correspondence over
proximity alone. The optional `materialPoint` argument of `pyrBindWrap`
accepts explicit triangle and barycentric coordinates per display vertex.
Use `pyrWrapAnchors` to inspect the binding. A surface drive's sliding
disk remains attached to the original triangle's tangent plane.

### Leave space for the trim

A material binding locates a point on the simulation surface. A raised
strip of trim can extend beyond that surface and intersect a neighboring
turn. Identifying the correct turn alone cannot guarantee trim clearance.

For a production check, keep the display mesh unchanged. Compare the
simulated surface with raw Wrap and the finished mesh. Inspect the first
affected faces and the nearby turns. If the trim protrudes beyond the
proxy, test a wider simulation surface. If a band cuts into its own edge
at a bend, test extra transverse rows there. Rebuild the material map,
bindings and constraints for the changed proxy, then solve a new version.
Recheck timing and silhouette as well as contact.

The CUDA integration test `maya.ribbon_clearance` exercises this workflow
on a continuous 2.25-turn strip. It extends each simulation edge by
1.98 mm, adds a midpoint in each of 16 cells between original rows 74
and 90, then maps the unchanged 4,913 display vertices to the new cells.
This gives 160 longitudinal cells instead of 144. The fixture retains
three UV sets, the polygon order and three materials. It checks the two
release schedules at all 385 recorded times per take, including self
intersection and separation from the drum. The dimensions and interval
belong to this test. The tool leaves artist meshes and solver defaults
unchanged.

## Inspect the last visible mesh

In **Wrap → Inspect display over time…**, choose the actual final shape
and the surfaces to check against it. Supply the upstream Wrap when
available. Scan a small frame interval around the suspected change, then
expand as needed. Each scan supports up to 4,096 times and 1–128 subdivisions
per frame. Include self-intersection checks when relevant.

Use **Match cache rates** to read the mounted versions at the first frame.
The dialog chooses a common grid that includes their samples. If the
rates require more than 128 subdivisions, check the versions separately.
A six-step solve can still be playing a whole-frame cache. Changing
the solver settings leaves the attached samples unchanged.

Keep **Interval offset** at 0% to sample the grid including both ends.
To check between records, rerun at a whole percentage from 1 to 99.
This visits one time inside each interval, excluding both endpoints.
At six subdivisions, a frame spans six intervals. 50% visits their
midpoints and 99% visits the time 0.165 frame after each interval starts.
A moving hand can reach cloth late in an interval even when the midpoint
is clear. These remain discrete checks.

The detail view identifies the requested time and the actual cached
cloth frame for managed surfaces, including comparison meshes. A coarse
cache can hold an earlier sample between its recorded frames. For a
[linear blend](SubstepPlayback.md#between-recorded-poses), the detail
lists both source poses and the weight of the later pose. Rerun the
scan after switching modes. The check also distinguishes input playback
and a sculpt preview. If an active
cache fails at a sampled time, the scan stops with the frame and node.
Resolve the cache problem or explicitly switch to input before inspecting
input animation. The source check follows direct Pyrrha cache, Wrap and
shape preview connections. Other construction histories are inspected as
evaluated geometry.

- Compare the simulation, animated input, uncorrected Wrap, corrected
  Wrap and final shape. Only available stages appear. The scan uses
  Maya's evaluated triangulation and reports a changed diagonal.
- Look for the first stage with a new offset, normal turn or spike in
  displacement. Second differences are in mm per sampling interval
  squared. Use a consistent sampling rate and a moving rigid reference
  when separating local changes from overall motion.
- Contact counts identify distinct display triangles and triangle pairs.
  An unsigned distance alone cannot classify the interior of a closed
  mesh. Unselected objects and times between samples remain unchecked.
  A fractionally evaluated DAG can still contain a whole-frame cache.
  For versions marked **Substep playback ×N**, sample on the recorded
  grid to compare the cloth with a moving target at the same time.
- Use the frame and component controls for a deliberate jump. Scanning
  itself is read-only. A jump rechecks the sample and its immediate
  neighbors. Stretch also rechecks the first sample used to measure the
  original edge lengths, including any offset inside the interval.
  Rerun the scan after editing the motion to find the new peak.
  The existing [limited Wrap correction](MayaWrap.md#inspect-the-surface-you-see)
  remains a separate operation.

### Find contact with one comparison mesh

Scan the garment with all relevant surfaces in **Compare with**.
A hand can approach the cloth during pickup while the torso comes
closest during release. The nearest pair across the shot can hide one
of these events.

1. For two or more meshes, **Clearance for** starts on **All comparison
   meshes**. It shows the closest pair and the combined contact counts.
2. Select one surface to see its own distances, counts and faces at the
   same sample. Mesh numbers follow the report order. Matching shape
   names include their parent paths. Hover for the full path.
3. Choose **Smallest gap** for the inspected mesh or **Other face** for
   the selected comparison mesh. Use **Find worst** to move the review
   slider to their closest sample. **Go to sample and select** rechecks
   the sample before changing Maya time and component selection.
4. Change the surface to check another contact without rescanning.
   Motion, self-intersection, stretch and the scope of any approval
   remain unchanged. A new scan resets the filter.

Python callers can use the zero-based order in
`report["options"]["obstacles"]`. With two or more meshes, this selects
the second comparison mesh at its closest approach.

```python
from pyrrha_physics import display_scan

index = display_scan.worst(report, "final", "nearest", obstacle=1)
stage = report["rows"][index]["stages"]["final"]
pair = display_scan.clearance(stage, 1)
print(pair["mm"], pair["face"], pair["obstacleFace"])
display_scan.locate(report, index, "final", "obstacle", obstacle=1)
```

Omit the index on `clearance` or the `obstacle` argument on the other
calls to use the combined result.

### Check a specific area

Select vertices or polygon faces on the final shape, then choose
**Use selected vertices or faces**. Motion peaks apply to the selected
vertices or all vertices of the selected polygons. Contact queries use
triangles incident on those vertices for a vertex selection, or just
the selected polygons' triangles for a face selection. Each selected
triangle is checked against the full obstacle. The self test also checks
the other side outside the selection. Both sides of a crossing can appear
in the count. Shared-vertex pairs are excluded as in a whole-mesh scan.

The region uses the final shape's vertex and face IDs. With a Wrap, the
material anchors still come from the simulation. The simulation stage
itself is omitted in a regional report because it has different vertex
IDs. Pick the region again after a topology or shape change. Choose
**Whole mesh** to include the simulation stage and recheck the entire
surface before approving a pose.

The equivalent Python call for a short region scan uses zero-based IDs
and scene names supplied by the caller.

```python
from pyrrha_physics import display_scan

area = display_scan.region(final, "vertices", [42, 43])
report = display_scan.scan(final, 90, 120, [body, palm],
                           self_check=True, region=area)
```

### Check viewport speckles

If the geometry measurements are clear but speckles remain, go to the
frame in Maya and activate that view. **Viewport speckles…** reads the
active camera and its near and far clip in mm at the current Maya time.
The report's time slider can be on a different sample. Duplicate the
camera and increase its near clip slightly while keeping the foreground
in view. Compare both views with the same framing and viewport size.
A change with clipping alone points to depth precision. Check any actual
intersections separately. The tool leaves the camera untouched.

## Refine a held pose

Open **Wrap → Pose shaping…**. Choose a source mesh and a rigid reference.
Copy the current frame for sculpting or supply a matching target. Preserve
vertex and face order. Pick the affected vertices or explicitly choose the
whole mesh. Set the pose frame, the last frame to keep unchanged and the
frame at which the effect is complete.

The shape mode blends toward the sampled pose relative to the reference.
Delta mode adds the sampled sculpt difference to the continuing motion.
A smooth ramp and the point mask limit the edit. Use the separate preview
to compare with the original or disable the effect. This is a display
operation. Use a separately driven solve when contact response is needed.

Choose **Review and approve…**, select relevant obstacles and inspect
the entire output range. Approval rechecks the original samples. It blocks
on missing preview state, nonadjacent intersections, insufficient clearance,
normal turns or movement greater than 0.01 mm on locked Wrap points.
Omitting external checks requires explicit acknowledgment. An independent
mesh can be previewed. Sequence output requires a registered mounted cloth
or Wrap source. Select the reviewed preview in **Output**. Sampling checks
the approval, identities and frame data again.

### Solve from an edited simulation pose

To let contact and the surrounding cloth respond to an edit, mount a
physical version and go to a whole frame. In **Constraints**, create a
new Goal on the desired simulation vertices. With this unbound Goal
selected, choose **Capture simulation pose…**. The capture checks the
mounted file, frame, vertex order and the actual low-resolution cache
output. A display correction downstream of that cache stays separate.

For a moving garment, select an independent rigid transform such as a
pelvis control and click **Use selected reference**. Keep the transform
rigid throughout the animation. A world-space target remains behind as
the character moves. The optional fade sets a linear ramp from zero at
the capture frame to the requested strength at a later frame. Leave it
off to preserve existing keys. Capturing a pose never replaces a bound
target or an existing animation curve.

Click **Copy and connect Goal**. Use the target locator on the channel
to select the hidden duplicate, show it, and sculpt without changing
vertex or triangle order. The copy, connection and any new keys undo
together. Solve a new version and compare it with the original. Measure
both the selected region and the surrounding cloth through the end of
the action. A Goal is a soft position drive. Its response can extend
beyond the edited vertices.

## Verify the asset and samples

Use **Wrap → Display asset checks…** to record the source before comparing
a corresponding result. Check ordered face corners, the active UV set,
all UV sets and seam grouping, material assignments, hard edges and
normal splits and locks. Optional skin and world point comparisons make
sense only for sources expected to share those fields. UV IDs can differ
when the corner values and seam relationships match. Default tolerances
are 0.000001 in UV and 0.01 mm for world points.

After [sequence export](Sequence.md), choose **Output → Verify last
sequence…** or open the file from the asset checks. The reader checks
the recorded vertex order, selected UVs and positions in world space.
An optional bind-input sample is separate from the animation range.
Sequence v1 carries one UV set. Inspect the other sets and material
assignments on the original display asset. A successful readback only
validates the samples and fields actually checked.

## Automated checks

The Maya cases `maya.slot`, `maya.slot_release`, `maya.pinch`,
`maya.display_pinch`, `maya.hem_support`, `maya.ribbon_release`,
`maya.ribbon_clearance`, `maya.substep_playback` and `maya.substep_ticks` use
procedurally generated geometry. Run the `Studio` suite of
`Tests/Maya/run_gui.ps1` to exercise manager actions in English, Japanese
and Simplified Chinese. The `Environment`, `Layers` and `Output` suites
cover the corresponding task, cache and export controls.

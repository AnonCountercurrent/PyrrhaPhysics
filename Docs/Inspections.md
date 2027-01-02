# Inspect a grip, a mesh, a seam or a pair

Use **Physics Manager** with the Maya plug-in, scripts and review worker
from the same build. These inspections never start a solve. They work on
the simulation garment. A wrapped display mesh can use different vertex
and face numbers.

| Question | Where to start | Evidence |
| --- | --- | --- |
| Which point fell behind the target? | **Constraints → Pull and Release… → Grip diagnostics…** | A mounted physical version with the selected Grab |
| Where would the new vertices go? | **Setup → Local refinement preview…** | Start-frame input, thickness and original components |
| Which material points close together? | **Constraints → Stitch → Preview pairs…** or **Inspect pairs…** | Current creation pose or stored pairing, plus the start pose |
| Are the two layers in the intended order here? | **Simulation → Solve Pair… → Check Pair → Local layer order…** | A valid pair of start-frame inputs, an inner garment and an outward direction |

**Locate temporarily** highlights existing components at the current Maya
time. The plot can refer to another frame. Restoring the highlight leaves
a new user selection alone. **Select original faces** is a separate,
undoable selection command. It is the only operation here that hands an
edited selection back to Maya. Changes to inputs, a project switch or a
new cache can invalidate a view. Close the stale window and reopen it
from the intended garment. Cancel stops the pending review.

## Follow one Grab

1. In **Cache**, mount a completed physical version and show it within
   its playback range. Select its Grab, open **Pull and Release…** and
   set the point and frame range. Choose **Grip diagnostics…**.
2. The report uses the saved targets, weights and strength samples, even
   if the live rig has changed. It includes positive-weight, non-fixed
   points. If the requested point was outside that brush, check the point
   number shown in the window. For multiple colliders, choose the desired
   recorded object explicitly. You can measure target error without one.
3. Compare the worst point at full strength with the selected point.
   If there are no full-strength samples, the summary uses the active
   portion. Sort by the peak, filter by a break reason, then choose a row.
   The plot opens at that point's peak. Drag over it or change **Sample**.
   The selected channel's vector is target minus simulated position in mm.
   An overlapping point drive can have a different combined target.
4. Use the gap and the band count to look for loss of proximity. The
   default band is 0.5 mm. Each gap subtracts the cloth and proxy radii.
   Proxy displacement compares the same material location on the
   simulated and animated surfaces. Its normal faces the cloth point.
   A tie can leave a useful scalar distance with an ambiguous face.
5. Check continuity before interpreting travel. In a continuous segment,
   net displacement retains direction and path length sums the individual
   distances. Wide gaps, a change of side, folds and ambiguous matches
   can end a segment. Never add across a break. An inconclusive trace
   provides no travel measurement.

The range includes both ends and allows 4096 cloth samples. The brush
limit is 32768 active vertices. With [recorded substeps](SubstepPlayback.md),
the point can have more samples than the [collider surface](ContactRecording.md).
Surface comparisons use common whole frames only. Blank samples are
unavailable. Neither a near point nor a continuous pair of observations
establishes sustained support or the friction force between frames.
This view does not measure substep support. To edit weights, return to
the separate [grip clearance](ShotReview.md#grip-clearance) workflow.

## Compare local refinement

Start before updating a mesh or binding. Record original faces from the
active input or simulation result with **Record faces**. **Shared core**
keeps a common patch. **Seed vertices** or **Use grip points** supplies
locations for expansion. **Free boundary** accepts original open edges.
Check the component counts in the dialog after each pick. You can also
inspect the whole garment.

**Preview** simulates one round of edge splits. The automatic limit uses
the accepted manual point count. With seeds alone it starts at the
accepted core size. Set a larger explicit limit for further expansion. Set a nonnegative margin above the full thickness. The
preview can return narrow original faces immediately. Locate them before
attempting further refinement. It never reduces the physical thickness.

- Compare **Added points**, **Transition faces** and minimum altitude.
  Neighboring faces share a split edge. A split that creates a narrow
  triangle is withdrawn on both sides. This can leave a budget unused.
  At **Unequal budgets**, read the actual counts and adjust the selection
  or limit before comparing placement.
- Expansion follows start-pose mesh edges, so two nearby folds can have
  very different distances. Boundary choices depend on the selected
  free boundary and seeds. The preview compares distributions without
  picking a winner.
- Check conflicts, borderline cases and faces lacking an adjacent face
  separately. Self-contact checks require self-contact to be enabled.
  The original resolution check still applies when capturing a job.
- Use the projection and **Fit selection** to see virtual triangles.
  Select affected, selected or problem faces on the original topology.
  An affected polygon can include several triangles. Missing UVs leave
  the UV check unavailable. Check UV seams, skinning, wraps, constraints
  and caches before any later edit. Those bindings and the topology stay
  unchanged.

## Read a seam before applying it

For a pending stitch, use **Store Side A**, select side B, set point or
arc-length pairing, then click **Preview pairs…**. For an existing stitch,
select it and click **Inspect pairs…**. A pin uses one vertex on each side.
An arc-length seam needs two or more vertices on each open chain.

**Thread pairs** shows original vertex numbers or the two endpoints and
weight of an interpolated point. Read the coordinate from the first
endpoint toward the second. The diagram uses physical lengths at the start
pose. The selected line also lists the original arc ratios, measured at
creation for a new seam and read from the saved binding for an existing
one. The measurement frame identifies the pose used for the segment
lengths. **Initial length** uses the simulation start. Reopen after
changing time. A long seam shows up to 350 links in the diagram, including
both ends and the current row. Browse the complete table in pages of 256.
Sorting applies to the displayed page.

### Try a landmark

Turn on **Align landmarks** for an arc-length seam. Pick one original
interior vertex per chain, then **Preview**. The two ends are implicit.
The average of the two oriented landmark ratios gives the common
progress. Each segment interpolates on its own side. The trial must
retain strictly increasing knots and a direct link at the landmark after
merging. Failed trials leave the original pairing available.

Changing B's direction changes the pairing. The zipper sign changes
the firing order along the entire seam. The first active substep
strictly follows the unrounded start boundary. For example, at six
substeps per frame, an offset of ten frames starts at step 61.
An offset of 13.333333328 frames starts at step 80. The last held step
is inclusive and a zero hold keeps the seam. The window lists the
requested and effective slack lengths. An active link only pulls when
it exceeds its current free length.

**Original pairs** exits the trial. Creating a stitch is unavailable
during trial pairing. The normal creation command still reads the live
selection and the existing stitch settings. No trial landmarks or
reversed preview are written to the node.

### Keep the edges or check the solved gap

- **Compare locked seams** protects both chain edges against splitting.
  Compare long-side, short-side, split and spread allocations. Spread
  samples the range of distances along the mesh. Check both the actual
  added point counts and **Same constraints**. The latter concerns this
  seam's link positions, weights, lengths, stiffness, slack and timing.
  It cannot predict the new drape. Open **Local refinement preview…**
  here to carry the protected edges into a manual choice.
- **Simulated seam gap** requires an enabled saved seam and a matching
  displayed physical version. For a cross-garment seam, show both members
  of the same joint result. Choose up to 4096 whole frames, inclusive.
  Each row gives the largest distance between its endpoints and the
  frame where it occurred. The measurement uses the original links.
  Trial pairings have no simulated gap. Check the full seam even if a
  particular landmark pair is closer together.

## Test the order of two layers

Run [Check Pair](Layers.md#maya). Even a blocked pair can have two valid
start poses. If so, open **Local layer order…** to examine them.

1. Choose the expected inner garment. Click **Use selected face** on its
   original input or verified result. Choose a triangle for a polygon
   with several triangles. Alternatively enter a world-space center in mm.
2. Choose an outward direction, the total line length and a positive
   neighbor offset. The central line and four neighbors are finite.
   Automatic orientation projects the least aligned world axis into the
   perpendicular plane. A different reference axis rotates the neighbors.
3. Run the check. Positive depth difference means the outer hit lies
   farther along the specified direction. All five differences must be
   reliably positive for **As expected** or negative for **Reversed**.
   A missing layer, multiple hits, an endpoint, a grazing or ambiguous
   hit, insufficient precision or conflicting signs yields **Inconclusive**.
   Inspect the line and hit tables to see which condition occurred.
4. On a valid line use **Locate temporarily** to mark both material
   faces. This is useful even when another line prevents a verdict.
   Reverse the direction as a check on the interpretation.

Depth difference is measured along the line. At an angle it can exceed
the perpendicular spacing. Nominal clearance is the minimum mid-surface
distance over both garments minus their half-thicknesses. The global
check includes its own tolerances and collider requirements. It alone
controls submission. Local order does not move either garment, change
the active caches or give a verdict on untested regions.

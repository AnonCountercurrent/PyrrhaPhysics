# Timing a solve and locating changed inputs

In **Cache**, select a completed CUDA version and open **Task timing…**.
For two garments either member refers to the same combined task. Use the
slowest frame and slowest substep buttons to move the timeline. For recent
jobs **Go to Peak Iterations** takes you to the earliest substep with the
largest Newton count. The most iterations and the longest elapsed time
can occur at different steps. All three buttons leave the current attachment
in place. Maya holds the latest [recorded cloth sample](SubstepPlayback.md)
at or before a fractional time. Ordinary caches hold the preceding whole
frame. For actual layer measurements at that instant
open the [joint clearance view](Layers.md#maya-2022).

## Reading the times

- **Submit to completion** is measured by the Maya controller. Preparation
  includes validation and starting the capture. Joint tasks record the
  second input pass separately. The process interval includes loading the
  executable and shutting it down. The final check validates the returned
  documents. Mounting, Wrap evaluation and drawing are separate actions.
- **Worker** starts inside the process. Read, backend check, solve and
  publication are subdivisions of this interval. Solve includes the initial
  checks, world setup, time stepping, verification and output callbacks.
  World initialization is part of setup. The backend can perform transfers
  and GPU work inside these calls. They are host timings.
- **Frame advance** sums advance, synchronization and retrieval for all
  substeps ending at that frame. The starting pose has no incoming interval.
  P95 uses linear interpolation between sorted frame times. Copies to the
  output buffers and verification are separate. The slowest substep can
  occur outside the slowest frame.
- **Checks** include contact, drive error and fixed point drift. During
  stepping, the worker can check one intermediate sample while advancing
  the next. It joins the earlier check before consuming another sample.
  Complete frames and recorded startup steps remain synchronous. A failed
  check takes precedence over a later engine failure. Wait time measures
  only the part that blocked progress.
- **Joint output** includes splitting the sheets, preparing the geometry,
  measuring inter-layer distance, recording the optional section and writing
  the member frames. These are included in output callbacks. Nested and
  concurrent intervals must be interpreted separately.

The input count and settings describe the actual solve. Automatic velocity
prediction has already been resolved. The peak active drive count uses
channels with positive sampled strength. For per-point influence and the
effect of pins use the drive measurements.

## Files

Read the job directory for one garment and the group directory for a pair.
New successful CUDA workers append one `timing ` line containing a JSON
object to `worker.log`. It includes the backend and device, input digest,
resolved settings, counts, slowest step and frame, and a `seconds` map.
New records also include `maximumIterations`, `peakNewtonIterations` and
`peakNewtonStep`. The last value is a one-based step index. Divide by the
substep count and add the start frame to get the time. Older timing records
remain readable without the three fields. A failed solve has no successful
timing record. For a Newton limit failure, check the reported step, frame
and limit before changing the inputs. If the limit was 100, check the
motion and contacts, then try [Max 320 iterations](PhysicalJobs.md#tighter-convergence-and-two-block-simulations)
to keep the current velocity tolerance. It changes the input fingerprint
and requires a new solve from the first frame.

The step table is `steps.csv` or `simulation/steps.csv` for a pair.
It retains the original four leading columns and adds linear iterations,
line search trials, stage times and active drive count. Read by column name.

The manager adds `maya-timing.json` only for a successful physical task
launched by the controller. A direct worker run can only supply worker
times. The reader checks the input digest and dimensions and accepts a
host record only for the same directory and digest. Timings are optional
diagnostics. Their absence or damage does not change playback validity.

## What to recompute

Choose **Check selected inputs** or check both members of the selected
joint result. The manager samples the current inputs without creating a
new task directory. A full fingerprint determines whether they match.
With the previous capture available, it also compares settings, bindings,
weights, animated source geometry, collider motion, strengths, targets and
slide normals. The first changed sample is reported in frame units. A
tangent edit can change the whole interval preceding a key. A solver or
time-grid change affects the start of the shot.

- Color or texture edits alone only need a display refresh.
- A changed Wrap, pose edit or downstream mesh calls for a fresh display
  check and a new export. A matching simulation fingerprint does not
  validate those operations.
- For changed simulation inputs, solve from the start and compare the
  new cache to the earlier version. For a pair, solve both together.
  The first difference locates an edit. Saved positions alone do not describe the internal state of the solver.

Scripts that call `pyrCapture(compare=True, ...)` still receive the original
digest at finish. An optional `referenceJob` and, for the second member,
`peerReferenceJob` select 32-character lowercase hexadecimal job IDs
under the current project. For a supplied reference the returned string is
JSON with `schemaVersion`, `inputHash`, `referenceHash` and `change`.
The change can contain a zero-based step, node ID, local vertex index or
strength values. Missing, changed or unreadable inputs may leave the
location unavailable. Always compare the current hash against the result
and verify the reference hash before displaying a location.

## Why can identical inputs give different results?

A matching fingerprint establishes that the captured inputs agree. Small
differences in the order of floating-point operations can grow as a
garment releases, folds or makes contact. Keep the preferred result.
[Compare a local selection](SubstepPlayback.md#compare-a-vertex-selection)
on the released edge and inspect the first sample above your tolerance.
If both runs recorded substeps, include their
[common sample times](SubstepPlayback.md#compare-shared-substeps).
The first visible difference can occur much later than the change in
the inputs.

Fixed-order execution is experimental. The Maya module has no fixed-order
switch. Increasing the Newton limit and tightening convergence change
different [solver settings](PhysicalJobs.md#tighter-convergence-and-two-block-simulations).
Neither guarantees bitwise repeatability.

## Can a solve continue from the first changed frame?

Start a new solve from the beginning. For example, after editing the
release curve beyond frame 95, inspect the preceding interval for changes
to the curve tangents. Even if all inputs through frame 95 agree, the
playback positions omit internal state such as the prediction history.
Checkpoint recovery remains experimental. Maya cannot resume a solve from
a mounted result, a recorded substep or a failure snapshot.

## Reproducing the measurements

Use the `Turnaround` suite of `Tests/Maya/run_gui.ps1` with a test Maya
project and the staged CUDA module. Each generated scene runs four times.
Keep the first observation separate and use the median of the following
three for comparison. The suite also measures an explicit mount and a
timeline pass with forced viewport refresh. Viewport size and scene content
affect those figures. `maya.contact`, `maya.layer_task` and `maya.slot`
independently check the timing records and sample sequence.

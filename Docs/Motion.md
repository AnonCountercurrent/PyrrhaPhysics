# Motion review of a published cache

`PyrrhaReviewWorker` is a read-only CPU tool. It needs no simulator, Maya
libraries, CUDA runtime or additional Python packages. It checks the complete
published position stream, then measures a chosen inclusive hold interval.
It cannot determine whether a motionless result is physically correct.
Check the rig, body contact, collisions, fold directions and silhouette separately.

## Checking motion in Maya 2022

1. In **Pyrrha → Physics Manager → Cache**, mount a result. Enable cache
   playback, go to a frame inside that result and choose **Settling…**.
   The dialog follows the mounted result even if another row is highlighted.
   Compare inputs separately if your animation or solver settings changed.
2. Set the first frame to the start of the hold, the last frame to the
   observation endpoint, and choose the number of frame intervals in the
   window. A span of 12 at 30 fps observes 0.4 seconds.
3. Optionally select vertices on the **simulation output** in Maya, then check
   **Also check selected output vertices**. The region is captured at launch. The original
   skinned mesh and a display wrap may have different point identities.
4. Choose **Run check**. The CPU process checks the full stream first. Closing
   the window or pressing **Cancel check** requests cancellation. A successful
   report shows both a last-window result and the observed sequence of passes
   and returns. Blue frame entries are navigable.
5. Select an event in either column and choose **Go to vertex**. The left and
   right arrows switch columns. To move the playhead without replacing the
   selection, choose a passing range and **Go to frame**. This goes to the last
   end frame of that range. Switching cache, project, FPS, garment or scene
   invalidates the dialog. Open a new check after those changes.

Reading the report leaves the scene time and component selection alone.
A quiet suffix can be followed by fresh activity in a longer simulation.
This tool only describes the frames already available.

For a [sag-free start](SagFree.md), include the entire static take and
check **Max P95 from start** and **Peak from start**. A garment can slip
early and then settle far from its starting pose. The reference stays at
the first stored frame even if you start the review later. For a cuff or
an elbow, select the same material vertices on the output. Both columns
include every vertex in their scope, including any fixed points. Select
only free vertices if the region should exclude pins. Movement of the body
itself counts as displacement. Use the window test for a hold after motion.

## Running a review

Pass `motion --input <path to result.json>` and optionally
`--cancel-file <path>`. Send a single UTF-8 JSON object through standard
input and close the pipe. Here is a minimal client for a trusted publication.

```python
from hashlib import sha256
import json
from pathlib import Path
import subprocess

def inspect(worker, manifest, start, end, vertices=None):
    raw = Path(manifest).read_bytes()
    doc = json.loads(raw)
    request = dict(schemaVersion=1, manifestSha256=sha256(raw).hexdigest(),
                   outputHash=doc["outputHash"], clothId=doc["clothId"],
                   startFrame=start, endFrame=end)
    if vertices is not None:
        request["vertices"] = list(vertices)
    p = subprocess.run([str(worker), "motion", "--input", str(manifest)],
                       input=json.dumps(request).encode(), capture_output=True)
    result = json.loads(p.stdout.splitlines()[-1])
    if p.returncode or result["phase"] != "complete":
        raise RuntimeError(result.get("message", result["phase"]))
    return result
```

When the caller has an expected cloth and position hash, supply those stored
identities. The example pins the bytes at launch only. SHA-256 checks data
integrity, not authorship. The worker opens the manifest and positions for
shared reading, prevents concurrent writes on Windows and verifies the file
sizes, full position digest, frame digests, samples and format. Diagnostics
and optional contact recordings are outside this review. The worker writes
only to stdout. Use a new, private cancellation path outside the job. The
caller creates the marker to request cancellation and removes it after exit.
A partial input request still needs EOF to unblock the read.

| Optional request field | Default | Meaning |
| --- | --- | --- |
| intervals | 12 | Positive integer span. A span of 12 uses 13 frames |
| stepP95Mm | 0.2 | Maximum allowed per-interval 95th percentile displacement in mm |
| peakMm | 1 | Maximum single point displacement in any interval in mm |
| driftP95Mm | 1 | 95th percentile displacement from window start to end in mm |
| vertices | omitted | Additional region of unique zero-based output vertex indices |

Unknown keys, duplicates, empty selections and out-of-range samples fail.
Thresholds must be finite and strictly positive. Frame indices can be
negative. Include at least one whole window inside the cache. The thresholds
apply to frame intervals, so adjust them for the capture FPS if needed.

## Interpreting the JSON lines

Progress phases are `verifying` and `analyzing`. Only a final `complete` and
exit code 0 provide a report. Failure (1) and cancellation (2) never publish
a report. A successful measurement can have zero passing windows.

The report repeats the source identities, FPS, bounds and numerical limits.
`whole` covers every position. `selection` covers the optional subset or is
null. Each part uses the Euclidean distance in world space, in millimetres.
For each interval, sort the point distances conceptually and interpolate
linearly at index `0.95 * (count - 1)`. Compare the maximum such percentile,
maximum single displacement and window drift with their respective inclusive
limits. Drift uses the same percentile on endpoint displacements. Multiplying
the per-frame displacements by FPS gives mean speeds over each interval.

- `tail` describes the last window. `twoWindows` requires a consecutive
  passing suffix spanning at least two full windows with a shared endpoint.
- `windows`, `passed` and `runs` count evaluated windows, passing windows and
  contiguous runs of passing **end frames**. `passingEnds` stores inclusive
  ranges for the last 64 runs. No gaps are filled.
- `firstPass` and `firstReturn` give the first passing end and the first
  subsequent failing end. Either can be null. A later failure may be caused
  by drift alone. `lastOverPeak` names only a single-step threshold breach.
- `worst` gives the largest single displacement anywhere in the range.
  `tail.peak` is restricted to the last window. Events identify the arrival
  frame and vertex. Equal maxima prefer the earliest frame, then lowest index.
- `fromFirst.reference` is the first cached frame. For each reviewed frame,
  compare each world position to the corresponding reference position.
  `maxP95Mm`, `p95Frame` and `endP95Mm` give the largest frame P95, its
  frame and the P95 at the requested end. `peak` is the largest Euclidean
  offset. `drop` and `rise` are unsigned distances along negative and
  positive world Y respectively. Each event contains `frame`, `vertex`
  and `mm`. A direction that never occurs has a null event. These cumulative
  measurements are independent of the window thresholds and pass counts.

The 64 MiB history budget covers retained old positions only. The reference,
active frames, quantile scratch space, request, manifest, hashes and running maxima
also use memory. Longer spans reread and verify the departing frame.

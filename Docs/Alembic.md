# Alembic for a Maya pipeline

Start with a [published deformation sequence](Sequence.md). Use the
Python 3 interpreter from Maya 2022 or 2025 in a **separate process**.
This step uses that installation's Alembic bindings and stock AbcImport.
It does not need the original scene, a Pyrrha plug-in, CUDA or a solve.

```powershell
$year = 2025  # or 2022
$maya = [Environment]::GetEnvironmentVariable("MAYA_LOCATION_$year")
if (-not $maya) { $maya = "$env:ProgramFiles/Autodesk/Maya$year" }
$python = Join-Path $maya "bin/mayapy.exe"
$tool = "Source/Python/pyrrha_sequence/exchange.py"
$seq = "<project>/data/pyrrha/sequences/<sequence-id>"
& $python -B $tool $seq --space world
```

The command prints a fresh exchange ID. Success is exit code zero and a
published package at `data/pyrrha/alembic/<exchange-id>`. To repeat the
integrity checks and Maya readback on that package:

```powershell
& $python -B $tool $seq --verify <exchange-id>
```

Replace both placeholder IDs and the project root with actual values.
Use the same script under the installed module's `scripts` folder for a
staged build. Do not run the script inside an interactive Maya process.
The verifier creates a new, empty scene in its own process. On Windows,
use ASCII paths for direct command-line calls. Some Maya installations
misread non-ASCII arguments. The Manager handles path arguments when it
starts the converter. Maya operations that require a short ASCII alias
still fail if the volume does not provide one.

## Open the files

1. Read `exchange.json`. Set Maya to Y-up, centimetres and the listed
   frame rate. Set the playback range to `startFrame` through `endFrame`.
   Sample time in seconds is the original frame number divided by `fps`.
2. Import `motion.abc` using Alembic Import. The archive has one mesh,
   `Garment/GarmentShape`. Use a separate namespace for each delivery.
   One-sample clips are static. Negative starting frames are supported.
3. If present, `bind.abc` holds a separate sample from the animated input
   at `bindFrame`. It can share its time with a motion sample. Keep it
   in a separate scene or namespace. It carries no skeleton or weights.

The default space follows the source. World space bakes the complete
motion into point positions with an identity parent. Object space
requires an object-space sequence. It writes local points plus the
sampled object-to-world matrix on the parent. Use this transform once.
Reparenting the result under the original animated rig can double the
motion. The file does not preserve the original transform hierarchy.

The archive stores float32 point positions in centimetres, polygon
connectivity, and one named, indexed face-varying UV set if available.
An unmapped mesh stays unmapped. Map all faces before exporting meshes
with partial UV assignments. Maya can add an empty default map when
importing a named UV set. Set the active set explicitly downstream.
Normals, custom attributes, materials, cloth controls and collision
surfaces are outside this interchange format.

## Inspect the motion in a separate Maya window

From a source checkout, use the preview script with a Maya project that
can hold temporary preferences, reports and logs. It reads the delivery
itself. The original Maya scene, source sequence, worker, solvers and
Pyrrha Maya module are unnecessary. Choose `-MayaVersion 2022` or
`-MayaVersion 2025` to select the host.

```powershell
$project = "<Maya project for the preview session>"
$left = "<absolute path to the first delivery folder>"
$right = "<absolute path to the second delivery folder>"
.\Tools\Preview-Alembic.ps1 -MayaVersion 2025 -Project $project -Package $left
.\Tools\Preview-Alembic.ps1 -MayaVersion 2025 -Project $project -Package $left -Compare $right -Frame 60
```

Keep each delivery in its original 32-digit ID directory. If it is still
under the given project's `data/pyrrha/alembic`, its ID also works as an
argument. For side-by-side review, select two distinct deliveries with
the same mounted result, range and frame rate. Both use the same camera.
The first is on the left in teal and the second on the right in amber.
Extra parent groups ending in `_PreviewOffset` only separate them in
the view. Single-mesh preview leaves the original world placement alone.
The temporary materials and lights are for inspection only.

The viewer sets the frame rate, playback range, centimetres and Y-up,
then opens at `-Frame` or the middle frame. The bind archive, if present,
is checked for integrity but remains separate. Check the actual range
before specifying an initial frame. The initial camera estimates the
bounds from representative times. Reframe as needed for fast action.
To use the animation downstream, import the original archive itself.

Use `-Check` for an isolated test that exits its own process after
out-of-order frame jumps, vertex checks against the archive, viewport
captures and package revalidation. Look in the printed
`data/preview-<session>` directory for `preview.json` and the images.
Only open trusted files. Integrity checks cannot replace a trusted
source. For stronger geometric verification use `--verify` with the
original sequence.

## What is verified

The converter checks source digests before and after conversion. It
uses the native archive reader to check the sample count and times,
then Maya's stock importer in an independent scene for every sample.
It checks ordered polygons, UV values and indices, local and world
position errors by vertex index, and the parent matrix. The default
maximum position error is 0.001 mm. Use `--tolerance-mm` to supply a
positive tolerance. A recheck cannot relax the original tolerance.

Maya may retriangulate a polygon. `matchingTriangleOffsets` is reported
per sample. Use the original sequence for the exact sampled triangles.
Only a reviewed motion frame with matching triangle offsets can carry
a `gapLowerMm` bound. It subtracts the measured maximum world position
error from the original lower bound for the same contact surfaces.
Dropping below the required gap fails publication. No bound is given for
a changed tessellation, an unchecked source, other colliders, self contact
or motion between samples. A diagnostic source stays labelled as such.

`exchange.json` contains the source IDs and digests, frame records,
file sizes and SHA-256 hashes. `exchange.sha256` covers the manifest.
Checksums detect changes, they do not authenticate the producer.
Keep the whole final folder together. Status and temporary preferences
live in `data/pyrrha/exchange-jobs/<job-id>`. A verification run gets
a new job ID. To request cancellation, create an empty `cancel` file
in its job directory. Exit code 2 reports a cancellation. Failed or
cancelled attempts may retain a hidden partial directory for diagnosis.

Run `ctest --preset maya2022 -R maya.exchange --output-on-failure` or
`ctest --preset maya2025 -R maya.exchange --output-on-failure` for tests of both spaces, timing, UV seams, missing UVs,
source and archive damage, cancellation and output collisions.

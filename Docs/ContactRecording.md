# Contact surface recording v1

A physical result with colliders can include the optional
`contactSurfaces` object in `result.json`. Its fields are `schemaVersion`
(1), `path` (exactly `output/contact.bin`), `bytes` and `indexHash`.
The result manifest is the publication boundary. No attachment is
inferred from a filename, from the current scene or from an unfinished
task. Older results without this object still play back.

A recording stores two surfaces per collider at each integer frame.
The target is the sampled animation and the observed surface is what
the native solver actually used. Both start at the initial pose.
Lengths use world meters. The solver's substep extrema remain in
`contact.csv`. A whole-frame sample cannot establish the geometry at
the time of a subframe extremum.

## Inspect a recording in Maya

Mount a physical version and enable cache playback. Open **查看碰撞体**
in the Cache tab. The selected list row can differ from the mounted
version. Review uses the job on the button, identified by the full
manifest path. Each collider is resolved by its recorded UUID. Renaming
the scene node updates its label. A deleted node leaves a read-only
recording with a shortened ID.

- Choose the magenta animation target, the cyan solved proxy or both.
  The overlay draws through the cloth, showing mesh surfaces before
  adding contact radii. Dual mode shows the first half of each edge
  on the target and its second half on the solved proxy. Use a single
  surface to inspect complete edges.
- The optional yellow lines start at target vertices. Each ends at
  the target plus the selected multiple of the solver displacement.
  The ring highlights the target vertex with the largest deviation. The
  maximum displacement and local vertex index use original data.
- Scrub or orbit the camera. The overlay clears on subframes,
  fallback to input, out-of-range times or invalid contact frames.
  **Q** exits. Starting a job, switching versions or switching tools
  ends the inspection too. No display edits are stored in the scene.

## Binary layout

Numbers are little-endian. Collider order, local vertex counts and
triangle counts follow `physics.colliders` in the published result.

1. Eight bytes of ASCII magic, `PYRCNT01`.
2. For each collider, its triangle indices as local uint32 triplets.
3. In ascending frame order, one block per collider. Each block holds
   all target positions followed by all observed positions. A position
   is an XYZ triplet of float32 values.
4. One 64-byte lowercase hexadecimal SHA-256 digest per frame over that
   frame's complete position blocks, without delimiters.

For N frames, V combined collider vertices and F combined triangles the
attachment uses `8 + 12*F + N*(24*V + 64)` bytes. A 121-frame recording
of 100,000 contact vertices and 200,000 triangles uses approximately
279.24 MiB in addition to the simulation inputs and cloth result.

## Verification

Check the exact length, magic, index hash and each topology at open.
The topology hash is SHA-256 over the uint32 vertex count followed by
the collider's index data. Validate each requested position block
against its frame digest before drawing. The writer verifies the whole
recording before the result manifest becomes available.

The SHA-256 index hash begins with the eight magic bytes. Append the
job ID, cloth ID, input hash, cloth output hash and cloth topology hash
as strings. Follow with start and end as int32 and fps as float64.
For each collider append its ID and topology hash as strings, then
vertex and triangle counts as uint32. Finally append the complete
digest table as a single string. Each string in this index representation
is prefixed with its byte length as uint64 and stored in UTF-8.

Corrupt or incomplete contact recordings disable contact inspection
only. These hashes detect accidental damage and mismatched data. They
do not authenticate the author of a file.

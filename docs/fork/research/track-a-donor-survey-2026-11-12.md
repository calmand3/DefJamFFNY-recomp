# Track A start: first pack installed, retail donor numbers, converter design

2026-11-12, on the owner's Windows computer with their own dump. Follows
`model-compiler-read-2026-11-12.md`. Three things were asked: an inheriting fighter pack installed and played, real
numbers from a retail donor, and a design for the GLB converter.

## What was run, and what was not

| Step | Status |
|---|---|
| Pack `fork-first-fighter` (one fighter, `Vex`, inherits `retail/solo`, new stats) | Written; `fighter-contract.py validate` passes (native compilation true) |
| Install and enable through `setup/mods.py install-local` / `fighter-enable` (the launcher's own commands) | Done; selection key 100, verified cache built |
| Fighter appears in the selector and plays a match | **Played on Windows** after the owner reset the folder permissions (see below). `fighter-runtime-probe.py --binding-window --fresh-profiles --route fighter-roster-result`: native menu identities 100 (Vex) and 56 (Blaze) verified, 7 combat assertions passed with a decisive result, 0 crashes, save restored identical. Log `logs/run-20261112-200144.log.err` |
| Export of all 75 retail appearances and inspection | 74 parsed; `retail/shaniqua` fails `inspect-skin` with "Unsupported model vertex-stream layout" |
| Converter | Design only; no code written |

**Blocker for the match run.** `scripts/harness.py` checks the build before launching, and that check reads
`src/recomp/gen`. On this computer that folder denies access to a normal (non-elevated) process. The likely cause:
the lift ran from an elevated terminal, and `tempfile.mkdtemp` creates owner-only folders on Windows from
Python 3.12.4. From an elevated terminal, `icacls C:\DefJamFFNY-recomp\src\recomp\gen /reset /T` restores the
inherited permissions. The cause is inferred from the symptoms, not confirmed. The check was not bypassed. The
owner ran the reset and the harness then worked.

Selector stages that reach Vex with fresh profiles (the last cell of the grid, 14 rows down and 3 right), then
take the default CPU fighter and venue:
`getscreeninfo(battle/choosef2=down@10+0.8x14;right@23+1x3;a@28`, `controllersetup(0=a@5+3x6`,
`getscreeninfo(battle/chsvenue=a@8+4x4`. Pass `--secs` explicitly: the probe's default of 60 seconds ends before
the selector, and a single A press for the CPU fighter was missed in one run. The selector shows the name "Vex"
with Solo's inherited portrait; the HUD shows "VEX". This run used the probe's disposable profiles, not the
launcher's Play path with the installed pack.

The pack lives outside the repository (`<data>/packs/fork-first-fighter/`); the exports and the numbers are in
`<data>/analysis/donors/` and `<data>/analysis/donor-survey.json`. None of it is committed.

## Retail numbers (74 fighters)

| Measure | Range | Median |
|---|---|---|
| Bones | 94 in every fighter, one topology hash for all 74 | |
| Meshes per fighter | 30 to 74 | 43 |
| Vertices per fighter | 3,793 to 5,947 | 5,064 |
| Triangles per fighter | 4,279 to 6,071 | 5,980 |
| Largest single mesh | 1,339 vertices, 1,668 triangles | |
| Material groups | 2 to 34 | 10 |
| Palette rows per mesh | 40 in 2,545 of 3,284 skinned meshes; never more | |
| Bones referenced by one mesh | 1 to 23 | 8 |
| Body atlas | 512 x 512, 8-bit with a 256-colour palette, in every fighter | |
| Other textures | two 256 x 256 (`br01`, `br02`) in 67 fighters; none in 7 | |
| Height in model units | 20.9 to 22.6 | 21.8 |

Solo (`V2IP_011A`), the donor of the first pack: 39 meshes, 5,237 vertices, 6,022 triangles, 10 material groups
(cloth 7 meshes, skin 24, then eye, eyelid, jewellery, two sparkle groups and helpers), 670 distinct weight rows
in 1,267 palette slots, atlas `A011` 512 x 512.

What the numbers say:

1. **The mesh count is a skinning artefact, not a body-part list.** A retail body is about 6,000 triangles cut
   into pieces because each piece may use at most 40 weight rows. The cut follows weights, not anatomy.
2. **The template fixes the mesh count.** `layout()` in `fighter_model_compile.py` compares the meshes of each
   material group and each mesh's stride set and render-program hash. A donor therefore gives a fixed number of
   40-row buckets: Solo 31 body buckets (1,240 rows), House 37, Shadowy Figure 48 (1,920 rows) in one material.
3. **Stream 2 is constant.** All 5,202 body vertices of Solo (and all of House and Shadowy Figure) hold
   `FF FF FF FF`. The converter writes white. This closes one open point of the static read for these donors.
4. **Weights are free floats** (0.05 steps are common, finer values occur); at most three bones per row.
5. **The bind pose is a T-pose**, Y up, feet at 0, facing +Z. Solo: hips 10.56, chest 14.82, shoulders and neck
   17.53, head 18.74, wrists at x = +/-8.57, knees near 6.8, ankles 1.64, hip joints at x = +/-1.09.
6. **UVs are in 0 to 1 on one atlas.**
7. Five render programs carry textured skinned meshes (`78650ad5` 2,514 meshes, `e6cae927` 331, `996f9604` 274,
   `d483045d` 35, `93e431b5` 9). What distinguishes them is not established.

## Converter design

Input: one GLB (single mesh, one base-colour texture, T-pose). Output: an ordinary fighter pack folder with an
`eagl-appearance-png-1` appearance. Offline tool, Python, in `tools/` of this fork; nothing in the game changes.

1. **Read the donor.** Parse the donor model from the owner's dump with the existing `Model`, `Geometry`, `Skin`
   and `Skeleton` classes: bucket list per material group, strides and program per bucket, bind pose, the donor's
   own skinned surface.
2. **Fit.** Uniform scale to the donor's height, feet to y = 0, centre on x and z; then a per-limb alignment of
   shoulders, elbows, wrists, hips, knees and ankles to the donor's joints, so retail animations do not shear the
   limbs. The skeleton record block is kept from the donor (the first version does not change proportions).
3. **Reduce.** Decimate to a triangle budget (default 6,000, the retail level; a switch for higher budgets to find
   the engine's real limit). Weld to one UV per vertex where possible.
4. **Skin.** Copy weights from the nearest point on the donor's surface, keep the three largest, renormalise,
   order them so no zero precedes a non-zero weight (the validator rejects holes).
5. **Bucket.** Quantise weights (0.05 step first), then partition the triangles into the donor's buckets so that
   each bucket needs at most 40 rows. Greedy region growing over the triangle adjacency graph, seeded by dominant
   bone; if the rows do not fit, coarsen the quantisation and retry. Report rows used per bucket. Buckets left over
   get one degenerate triangle (a bucket cannot be empty).
6. **Encode.** One triangle strip per bucket with degenerate joins, 16-bit indices; positions and UVs as floats;
   stream 2 white; normals packed 11/11/10; selector shorts from `palette_slot`'s mapping.
7. **Special meshes.** Eyes, eyelids, jewellery, sparkle and the `Direction` helper keep the donor's data in the
   first version, or collapse to a degenerate triangle. A donor with fewer of them is simpler.
8. **Texture.** Re-bake the GLB texture into a new 512 x 512 atlas through the converter's own UVs, quantise to
   256 colours for the native layer, and write the 1024 and 2048 layers as RGB.
9. **Write.** Preferred route: a sibling of `compile_geometry` that takes typed arrays and writes them into the
   hash-verified template, reusing its checks. Then `fighter-contract.py validate`, package, install.

Donor choice. The simplest layout is Shadowy Figure: one body material, 48 buckets, one atlas, no eye, jewellery
or sparkle meshes. It is unverified as a playable combat donor, and a fighter that inherits Solo cannot use its
appearance (`validate`: "incompatible model/animation skeletons"). Next best are House, Pockets, Rollins and
Bubba Sparxxx (six groups, no jewellery). The converter reads the layout from the donor, so the choice can change.

## Round trip on a retail model (same day)

`tools/fighter_convert/` now holds the converter's back half: `native_model.py` (decode a native model to typed
arrays; write arrays back into the same template, mirroring `compile_geometry`), `partition.py` (cut triangles
into a fixed number of 40-row meshes; build one strip per mesh) and `roundtrip.py` (decode a donor, pool, re-cut,
re-strip, write, emit a pack). Unit tests: `tests/unit/test_fork_fighter_partition.py` (5 pass).

Solo through the round trip, pooled per material group and render program:

- skin: 3,374 triangles, 532 distinct rows, re-cut into the donor's 23 meshes (21 full at 40 rows, then 39, 14);
- cloth: 1,303 triangles, 147 rows, into 6 meshes (five full, then 4);
- whole body: 6,011 triangles, 5,143 vertices (retail 5,202), 13,352 strip indices (retail 11,826);
- re-decoding the written model gives the identical oriented triangle set.

The pack (`<data>/packs/solo-roundtrip`, fighter "Solo-RT") passes `fighter-contract.py validate` and **played a
full match on Windows** through the probe: menu identities 100 and 56 verified, 7 combat assertions passed,
no crash line in `logs/run-20261112-201209.log.err`, 120 presents per 2 s at the median. In the entrance close-up
and in the fight the rebuilt body shows no holes, stretched triangles or wrong shading (captures looked at by the
agent, not by the owner).

Learned on the way:

- Retail texture names repeat between fighters with different pixels (`br01`, `br02`), so an appearance that
  carries its own textures needs `eagl-appearance-2` with `shape_names`; version 1 is refused.
- The out-of-range selector values noted earlier were stream padding (the short stream is padded to four bytes).
- The greedy cut is not tight: a synthetic test needed twice the ideal mesh count. It fits Solo with room to
  spare; a generated mesh with unquantised weights will need the quantisation step and may need a better cut.
- Pooling across render programs (`--pool group`) was not tried; what the programs differ in is still unknown.

## Front half, first test: one retail body on another retail rig (same day)

`tools/fighter_convert/` gained `transfer.py` (nearest point on the donor surface with a facing test, weight
blend, rounding to a native three-bone row, normal packing), `convert.py` (load a foreign body, fit, transfer,
cut, collapse the donor's eye, eyelid and jewellery meshes, write, emit a pack), `pack.py` and `glb.py` (GLB
geometry reader). Unit tests: `tests/unit/test_fork_fighter_transfer.py` (9) and the partition tests (5) pass.

Stand-in for a generated mesh: Solo's opaque body (4,149 vertices, 5,901 triangles, its own atlas) put on
House's rig (`retail/house`, 37 body meshes), with every weight re-derived from House's surface:

- uniform scale 0.962 from the bounding boxes (Solo is taller, mostly hair);
- at a 0.05 weight step the greedy cut needed 39 meshes and House has 37; at 0.10 it fit (494 distinct rows);
- 6,094 vertices after the cut, 15,009 strip indices; conversion takes about 10 seconds;
- `fighter-contract.py validate` passes; **played a full match on Windows** as "Mix" through the probe: menu
  identities verified, 7 combat assertions passed, 0 crashes (`logs/run-20261112-202658.log.err`).

In the fight captures the body holds together through stances, strikes and a bend at the waist: no spikes or
detached parts at fight-camera distance. Not seen: a close-up, so fingers, face and shoulders under large
rotations are unjudged, and the owner has not looked yet. The face does not animate (its bones get whatever the
nearest donor surface gives).

Known gaps before a generated mesh can go in:

- **Texture.** A GLB brings its own UVs and image; the pack needs a 512 x 512 256-colour native atlas and RGB
  2x/4x layers (`eagl-appearance-png-1`). Image decoding needs Pillow, which this computer has only under
  Python 3.14. Not written.
- **GLB orientation and winding** against the native model (native triangles wind opposite to their stored
  normals in the canonical strip order: measured sign -1). `glb.py` reads geometry; `convert.py` does not take
  a GLB yet.
- **Decimation** is not written. Ask the generator for about 6,000 triangles instead.
- **Fit** is a bounding-box scale. A generated mesh needs joint alignment (shoulders, wrists, hips, knees).
- **The cut** is greedy and cost one quantisation step here.
- Sparkle point meshes and the `Direction` helper are left as the donor has them; pick a donor without sparkle
  groups (House has none).

## Not verified

- The installed pack through the launcher's own Play path (the match above ran through the probe).
- Any engine limit above retail: triangles per fighter, vertices per mesh above 1,339, model bytes.
- What the five render programs differ in, and whether a bucket's program limits what may go into it.
- Whether a body that keeps the donor's skeleton but has different proportions looks right in motion.
- Face and finger behaviour on a generated head and generated hands.
- Why `retail/shaniqua` has a different vertex-stream layout.

## Next step

A first generated GLB from the owner (T-pose, about 6,000 triangles, one base-colour texture). With it: settle
orientation and winding, write the texture bake and the joint fit, and play it on `retail/house`.

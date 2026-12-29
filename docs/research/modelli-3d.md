# Open 3D anatomy datasets: verified 2026-12-08

Two datasets are usable and were downloaded and inspected: BodyParts3D 4.0 and Z-Anatomy. Use Z-Anatomy as the primary mesh source and BodyParts3D for FMA ids and hierarchy.

## Local tooling
- **Python:** 3.11.9 (`py -3`, `python` at `C:/Python311`).
- **Blender:** not on PATH, but 4.3, 4.4 and 5.0 are installed under `C:/Program Files/Blender Foundation/`. `Blender 5.0/blender.exe` is 5.0.1 and opened the Z-Anatomy .blend headless without errors.
- **Archives:** `unzip`, `tar` and `git` are present; there is no `7z`, so `Z-Biomechanics.7z` cannot be unpacked as is.

## 1. BodyParts3D 4.0 (DBCLS)
- **Licence has changed:** https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html (last updated 2025/02/27) now states **CC BY 4.0**, not CC BY-SA 2.1 JP, so there is no share-alike.
- **Required attribution:** "BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International". The "©" is my reading of a character that was garbled in my output.
- **Index:** https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/ (zips re-stamped 2026-11-27; OBJ headers point to lic.html).

| File (HTTP 200) | Size | Content |
|---|---|---|
| `isa_BP3D_4.0_obj_99.zip` | 142,717,267 B (462 MB unzipped) | 2234 OBJ |
| `partof_BP3D_4.0_obj_99.zip` | 64,785,437 B (210 MB unzipped) | 1258 OBJ (by file count, a subset of the IS-A set) |
| `{isa,partof}_parts_list_e.txt` | 125 K / 58 K | TSV `concept id (FMA) / representation id (BP) / en`; 2905 / 1368 concepts |
| `{isa,partof}_element_parts.txt` | 1.1 M / 636 K | TSV `FMA id / name / FJ element file id` (compound to elements) |
| `{isa,partof}_inclusion_relation_list.txt` | 203 K / 89 K | TSV parent/child FMA |

- **Format:** one OBJ per element (`FJ####.obj`) with `v`, `vn` and triangle `f a//a` records; no UVs or materials.
- **Header:** each file carries File ID, Representation ID, `Concept ID : FMA#####`, English name, `Bounds(mm)` and `Volume(cm3)`.
- **Size:** 4,209,773 vertices and 6,681,030 faces across the 2234 files. "99" is the publisher's own reduction level; no higher-resolution set is in LATEST.
- **Coordinates** (from `coordinate_system.png`): millimetres, Z up along the body axis (measured 0 to 1651), left = +X, anterior = −Y. Measured bounding box is X ±334, Y −247 to +45.
- **Ids:** native FMA; 1410 of 2234 elements map 1:1 to an FMA concept. There are no Terminologia Anatomica ids.
- **Coverage (IS-A elements):**

| Group | Elements | Notes |
|---|---|---|
| Muscle organ | 323 | 128 left / 129 right named separately, e.g. "long head of left biceps brachii" |
| Bone organ | 203 | |
| Artery | 562 | |
| Vein | 342 | |
| Cartilage | 37 | |
| Nerve | 26 | orbital/cranial branches only; no sciatic, median or femoral |
| Skeletal ligament | 8 | no cruciate ligaments |

- **Limitation:** the release note itself warns the data "may still contain many ERRORS".

## 2. Z-Anatomy
- **Repo:** https://github.com/Z-Anatomy/Models-of-human-anatomy (branch `master`, pushed 2026-12-07, no releases).
- **Files:** `https://raw.githubusercontent.com/Z-Anatomy/Models-of-human-anatomy/master/Z-Anatomy.zip` is 86,734,957 B and contains `Startup.blend` (306,838,281 B, Blender 3.5 file, dated 2023-05-02) plus add-on scripts. Also `TA2.csv` (1.5 MB), `License.txt`, and `Z-Biomechanics.7z` (21.6 MB, not downloaded).
- **Licence:** CC BY-SA 4.0 (`License.txt`), so the derived mesh pack must be CC BY-SA 4.0 with attribution to Z-Anatomy and BodyParts3D.
- **Licence risk:** `License.txt` lists models "used as reference/included and adapted" that are non-commercial: "Anatomy of the Inner Ear – Univ. of Dundee – CC-BY-NC-SA 4.0" and "Kidney – Lissie Cowley – CC-BY-NC 4.0". "Brainder"/"White matter" (Univ. of Washington) has no licence stated. I could not tell which meshes these are; exclude inner ear, kidney and brain white matter if the app is commercial, or ask the author.
- **Definitions:** 3839 embedded text blocks derived from Wikipedia (CC BY-SA 3.0).
- **Contents (Blender inspection):** 7184 objects: 4569 MESH, 951 CURVE, 1660 FONT labels. Raw mesh size is 2.09 M vertices and 3.66 M polygons.
- **Real structures:** 3232 after dropping label and helper objects (2281 mesh + 951 curve), giving 1870 distinct base names.
- **Per system:**

| System | Mesh | Curve |
|---|---|---|
| Muscular | 683 | – |
| Joints/ligaments | 413 | – |
| Skeletal | 277 | – |
| Nervous + sense | 339 | 249 |
| Cardiovascular | 22 | 654 |
| Lymphoid | 163 | – |
| Visceral | 75 | 44 |
| Regions | 256 | – |

- **Curves and modifiers:** nerves and vessels are Bezier curves (e.g. `Sciatic nerve.l`, `Median nerve.l`) and must be converted to tubes. Modifiers are heavy (1241 SUBSURF, 1308 SOLIDIFY, 1076 HOOK); with all applied the scene evaluates to **10.6 M triangles** (e.g. `Central retinal artery` 207k each).
- **Naming:** `Name.l` / `Name.r` for sides (976 / 980 meshes, so muscles are separated left/right; mesh data is shared and mirrored). `.ol/.or` and `.el/.er` appear to be the muscle attachment patches (705 objects in "Muscular insertions"), which is useful for kinesiology. `.j/.i` are label lines and `.t/.s/.g` are text.
- **Ids:** none in the file. Mapping is by English name to `TA2.csv` (`TA2ID;English;Latin;Français;Español;Portugues;Italiano;Parsi`, 7192 rows): 1704 of 1870 base names match exactly. The TA2ID column is a sequential row number (1, 2, 3…), not an official TA2 code. No FMA ids.
- **Coordinates:** metres (body height 1.79), Z up. The scene bounding box is asymmetric in X (−1.00 to +0.42) because of off-body helper objects.

## 3. Others (not verified beyond HTTP 200)
- **Open Anatomy:** https://www.openanatomy.org/ responds. The GitHub org `open-anatomy` is an unrelated photogrammetry project. Atlas licences and downloads were not checked.
- **AnatomyTool:** https://anatomytool.org/ responds. I did not open it; from memory it is an image/learning-resource catalogue rather than a mesh dataset.
- **HuBMAP HRA 3D reference organs:** https://humanatlas.io/3d-reference-library and https://cdn.humanatlas.io/digital-objects/ref-organ/ respond. From memory these are CC BY 4.0 GLB files of organs only, with no musculoskeletal coverage; not checked.

## Local paths
Base: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/anat3d/`
- `dl/bp3d/`: both zips, all TSVs, `README_e.html`, `release_4.0_e.html`, `coordinate_system.png`; extracted to `dl/bp3d/x/{isa,partof}_BP3D_4.0_obj_99/`.
- `dl/zanatomy/`: `Z-Anatomy.zip`, `TA2.csv`, `License.txt`, `Readme.md`; extracted to `dl/zanatomy/x/Z-Anatomy/Startup.blend`.
- `scripts/`: `bp.py`, `insp.py`, `insp2.py` (inspection only).

## Recommendation
- **Primary: Z-Anatomy.** It is the only one with full muscles left/right, attachment patches, ligaments, peripheral nerves, TA-style Latin and multilingual names including Italian, and definitions. The cost is that the app's data pack is CC BY-SA 4.0 (code can stay separately licensed) and the NC-derived parts need excluding.
- **Secondary: BodyParts3D.** Use its TSVs for FMA ids and the is_a/part_of hierarchy, joined by normalised English name ("left X" to "X.l"); expect partial matches. If share-alike is unacceptable, a BodyParts3D-only pack (CC BY 4.0) covers bones, muscles and vessels but lacks nerves and ligaments.

## Conversion plan
1. **Export from Blender 5.0.1 headless:**
   `blender.exe -b --factory-startup --disable-autoexec Startup.blend --python export.py -- outdir`
   - Skip names matching `\.(j|i|g|s|t)$`, FONT objects, and the "Reference lines" and "Cross section planes" collections.
   - Clamp SUBSURF to level 1 or below and keep SOLIDIFY and MIRROR.
   - Convert curves to meshes with low bevel resolution (6 to 8 sided tubes).
   - Take `evaluated_get(depsgraph).to_mesh()` in world space, triangulate, and write positions, normals and indices per object plus a JSON manifest (name, side, system collection, parent, type, attachment-patch links).
2. **Decimate in Python or Rust** (`meshopt` crate: `simplify`, `optimize_vertex_cache`, `optimize_vertex_fetch`): from 10.6 M triangles to about 1.5 M for desktop (LOD0) and about 400 to 600k for mobile (LOD1). Store one side only for shared meshes and mirror at load, which roughly halves the pack.
3. **Pack format:** one file with a header, a structure table (id, TA2 row, FMA id if matched, name-table offset, bounding box, system, side, LOD offsets), then meshopt-encoded buffers (positions quantised to u16 per mesh bounding box, octahedral i8 normals, u16/u32 indices), zstd-compressed. Names and definitions go in separate per-language tables built from `TA2.csv`.
4. **Estimated pack size:** 15 to 25 MB for mobile. This is an estimate, not measured.

No export or decimation was run; steps 1 to 4 are a plan. Nothing in `D:/Apps/atlante` was touched.
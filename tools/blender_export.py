"""Atlante raw exporter: Z-Anatomy Startup.blend -> build-data/raw/{manifest.json,meshes.raw}.

Run headless (never with the file's own scripts enabled):

    blender.exe -b --factory-startup --disable-autoexec <Startup.blend> \
        --python tools/blender_export.py -- <outdir>

Output contract: docs/DESIGN.md section 5. Coordinates are Blender world space
(metres, Z up, anterior = -Y, +X = subject's left). The packer converts axes.

The .blend is never saved: every tweak below (unhiding, clamping subdivision,
lowering curve resolution) happens only in memory.

Extra manifest fields beyond the contract (safe to ignore):
  "material"  name of the first material slot (Z-Anatomy encodes tissue/action in it)
  "regions"   leaf names of the body-region collections the object is linked to
  "nerve_group" for non-nerve objects (mostly muscles) filed under a nerve collection:
              that collection's name (Z-Anatomy groups muscles by supplying nerve)
  "materials" names of the materials the faces really use, most used first
  "tissue"    offset in tissue.raw of one byte per vertex: 255 = all faces around the
              vertex are of the secondary tissue (tendon on a muscle, cartilage on a
              bone, root of a tooth, inside of the brain), 0 = none; null = one tissue only
An export_log.json with skipped/excluded objects and statistics is written too.
"""

import json
import math
import os
import re
import sys
import time

import bpy
import numpy as np

T0 = time.time()

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
if not argv:
    raise SystemExit("usage: ... --python blender_export.py -- <outdir>")
OUTDIR = os.path.abspath(argv[0])
os.makedirs(OUTDIR, exist_ok=True)

# ---------------------------------------------------------------- settings
SUBSURF_MAX = 1            # clamp subdivision level
DENSE_POLYS = 1500         # base meshes above this get no subdivision at all
CURVE_BEVEL_RES = 1        # round bevel: (res + 2) * 2 = 6-sided tubes
CURVE_RES_U = 3            # samples per Bezier segment
BODY_BOX = ((-0.6, 0.6), (-0.5, 0.5), (-0.1, 2.0))  # plausible body extent (Blender axes)

# Helper/label suffixes: .j/.i label lines, .g/.s/.t/.st text-related helpers.
LABEL_RE = re.compile(r"\.(j|i|g|s|t|st)$")
SIDE_RE = re.compile(r"\.(l|r)$")
ATTACH_RE = re.compile(r"\.([oe])(\d*)([lr])$")
HELPER_NAME_RE = re.compile(r"(-curve|-path|-profile)$|^BezierCircle", re.I)

# Collections whose content is never anatomy.
SKIP_COLLECTIONS = {
    "Reference lines, reference planes, movements",
    "Cross section planes",
    "Reference planes", "Reference lines", "Movements", "Orientations", "General terms",
}
INSERTIONS_TOP = "2: Muscular insertions"
REGION_ROOT = "Main divisions"
BONUS_ROOT = "Bonus collection"
# numbered top-level collection -> matching subtree root inside "Bonus collection"
SYSTEM_ROOT = {
    "1: Skeletal system": "Skeletal system",
    "2: Muscular insertions": "Muscular insertions",
    "3: Joints": "Arthrology",
    "4: Muscular system": "Muscular system",
    "5: Cardiovascular system": "Cardiovascular system",
    "6: Lymphoid organs": "Visceral systems",
    "7: Nervous system & Sense organs": "Nervous system",
    "8: Visceral systems": "Visceral systems",
    "9: Regions of human body": "Regions of human body",
}

# Licence exclusions (Z-Anatomy License.txt lists non-commercial / unlicensed sources):
#  - inner ear (Univ. of Dundee, CC BY-NC-SA): the bony labyrinth collection subtree and
#    labyrinth structure names;
#  - kidney (L. Cowley, CC BY-NC): kidney body, renal pelvis and the intrarenal vessel
#    trees modelled inside it;
#  - brain white matter (Univ. of Washington, no licence stated): "White matter*" meshes.
EXCLUDE_COLL_SUBTREES = {"Bony labyrinth", "Membranous labyrinth", "Internal ear", "Inner ear"}
EXCLUDE_NAME_RES = [
    re.compile(r"^(cochlea|vestibule|bony labyrinth|membranous labyrinth|internal ear|inner ear)(\.[lr])?$", re.I),
    re.compile(r"semicircular (canal|duct)|utricle|saccule|endolymph|perilymph|bony ampulla|membranous ampulla|scala (tympani|vestibuli)|cochlear duct|modiolus|helicotrema", re.I),
    re.compile(r"^kidney(\.[lr])?$", re.I),
    re.compile(r"^renal (pelvis|sinus|cortex|medulla|pyramids?|papillae?|columns?|calyx|calyces)\b", re.I),
    re.compile(r"(major|minor) renal calyx|^intrarenal (arteries|veins) of (left|right) kidney$", re.I),
    re.compile(r"^white matter\b", re.I),
]

# ---------------------------------------------------------------- helpers
def safe_name(idb):
    try:
        return idb.name
    except Exception:
        return None


scene = bpy.context.scene
view_layer = bpy.context.view_layer

# collection parent map (every collection has a single parent in this file; checked)
coll_parent = {}
for c in bpy.data.collections:
    for ch in c.children:
        coll_parent.setdefault(ch.name, c.name)


def coll_path(name):
    path = [name]
    seen = {name}
    while path[-1] in coll_parent:
        p = coll_parent[path[-1]]
        if p in seen:
            break
        seen.add(p)
        path.append(p)
    return list(reversed(path))


def unhide_layer(lc, root=True):
    if not root:
        lc.exclude = False
        lc.hide_viewport = False
    for ch in lc.children:
        unhide_layer(ch, False)


# ---------------------------------------------------------------- make everything evaluable
unhide_layer(view_layer.layer_collection)
for c in bpy.data.collections:
    c.hide_viewport = False

scene_objs = set(scene.objects)

# objects that other objects use as construction helpers
helper_objs = set()
for cu in bpy.data.curves:
    for attr in ("bevel_object", "taper_object"):
        o = getattr(cu, attr, None)
        if o is not None:
            helper_objs.add(o.name)
for o in bpy.data.objects:
    for m in o.modifiers:
        if m.type == "CURVE":  # path objects driving a curve deform
            for attr in ("object", "offset_object", "start_cap", "end_cap"):
                x = getattr(m, attr, None)
                if x is not None and getattr(x, "type", None) in ("MESH", "CURVE"):
                    helper_objs.add(x.name)

log = {
    "skipped_label": 0, "skipped_font_other": 0, "skipped_reference": [],
    "skipped_helper": [], "skipped_offbody": [], "skipped_empty": [],
    "skipped_badname": 0, "excluded_licence": [], "side_corrected": [],
    "multi_top_collection": [], "skipped_no_system": [],
}

candidates = []
for o in bpy.data.objects:
    if o not in scene_objs:
        continue
    if o.type not in ("MESH", "CURVE"):
        if o.type == "FONT":
            log["skipped_font_other"] += 1
        continue
    name = safe_name(o)
    if name is None:
        log["skipped_badname"] += 1
        continue
    if LABEL_RE.search(name):
        log["skipped_label"] += 1
        continue
    anc = set()
    for c in o.users_collection:
        anc.update(coll_path(c.name))
    if anc & SKIP_COLLECTIONS:
        log["skipped_reference"].append(name)
        continue
    if not any(re.match(r"^\d+:", c) for c in anc):
        log["skipped_no_system"].append(name)
        continue
    if name in helper_objs or HELPER_NAME_RE.search(name):
        log["skipped_helper"].append(name)
        continue
    if (anc & EXCLUDE_COLL_SUBTREES) or any(r.search(name) for r in EXCLUDE_NAME_RES):
        log["excluded_licence"].append(name)
        continue
    candidates.append(o)

# ---------------------------------------------------------------- lighten evaluation
for o in candidates:
    o.hide_viewport = False
    try:
        o.hide_set(False)
    except RuntimeError:
        pass
    base_polys = len(o.data.polygons) if o.type == "MESH" else 0
    is_patch = bool(ATTACH_RE.search(o.name)) and any(c.name == INSERTIONS_TOP for c in o.users_collection)
    for m in o.modifiers:
        if m.type == "SUBSURF":
            if o.type == "CURVE" or is_patch or base_polys > DENSE_POLYS:
                m.levels = 0
            else:
                m.levels = min(m.levels, SUBSURF_MAX)
for cu in {o.data for o in candidates if o.type == "CURVE"}:
    cu.bevel_resolution = min(cu.bevel_resolution, CURVE_BEVEL_RES)
    cu.resolution_u = min(cu.resolution_u, CURVE_RES_U)

view_layer.update()
depsgraph = bpy.context.evaluated_depsgraph_get()


# ---------------------------------------------------------------- metadata helpers
def material_color(o):
    """Linear RGB of the first material that exposes a plain colour, else None."""
    for slot in o.material_slots:
        m = slot.material
        if m is None:
            continue
        nt = m.node_tree
        if nt is not None:
            order = [
                ("BSDF_PRINCIPLED", "Base Color"),
                ("GAMMA", "Color"),
                ("GROUP", "Color"),
            ]
            for ntype, sock in order:
                for n in nt.nodes:
                    if n.type == ntype and sock in n.inputs:
                        s = n.inputs[sock]
                        if not s.is_linked:
                            return [round(float(v), 4) for v in s.default_value[:3]]
            for n in nt.nodes:
                if n.type == "RGB":
                    return [round(float(v), 4) for v in n.outputs[0].default_value[:3]]
        return None
    return None


def first_material(o):
    for slot in o.material_slots:
        if slot.material is not None:
            return slot.material.name
    return None


texts = {}
for t in bpy.data.texts:
    n = safe_name(t)
    if n is not None:
        texts[n] = t


def _norm(s):
    return re.sub(r"[\s()\[\]]+", " ", s).strip().lower()


texts_norm = {}
for n in texts:
    texts_norm.setdefault(_norm(re.sub(r"\.\d{3}$", "", n)), n)


def definition_for(base):
    t = texts.get(base)
    if t is None:
        alt = texts_norm.get(_norm(base))
        t = texts.get(alt) if alt else None
    if t is None:
        return None
    try:
        s = t.as_string().strip()
    except Exception:
        return None
    return s or None


def classify(o, name, top_colls):
    m = ATTACH_RE.search(name)
    if m and INSERTIONS_TOP in top_colls:
        kind = "attachment_origin" if m.group(1) == "o" else "attachment_insertion"
        return kind, m.group(3), name[: m.start()].strip()
    m = SIDE_RE.search(name)
    side = m.group(1) if m else None
    base = name[: m.start()] if m else name
    return ("mesh" if o.type == "MESH" else "curve"), side, base.strip()


# ---------------------------------------------------------------- export
SECONDARY = {"Tendon", "Cartilage", "Teeth-roots", "Brain-Inner"}


def face_materials(o, me, nt):
    """Per triangle: is its material a secondary tissue? And the names in use."""
    names = [s.material.name if s.material else "" for s in o.material_slots]
    if not names:
        return None, []
    poly = np.empty(nt, dtype=np.int32)
    me.loop_triangles.foreach_get("polygon_index", poly)
    mat = np.empty(len(me.polygons), dtype=np.int32)
    me.polygons.foreach_get("material_index", mat)
    mat = np.minimum(mat[poly], len(names) - 1)
    count = np.bincount(mat, minlength=len(names))
    used = [names[i] for i in np.argsort(-count, kind="stable") if count[i]]
    sec = np.array([n in SECONDARY for n in names])[mat]
    return sec, used


exported_names = {o.name for o in candidates}
objects = []
raw_path = os.path.join(OUTDIR, "meshes.raw")
offset = 0
tot_v = tot_t = 0
bad_normals = 0

tissue_raw = bytearray()
with open(raw_path, "wb") as raw:
    for o in candidates:
        name = o.name
        eo = o.evaluated_get(depsgraph)
        try:
            me = eo.to_mesh()
        except RuntimeError:
            me = None
        if me is None:
            log["skipped_empty"].append(name)
            continue
        me.calc_loop_triangles()
        nv = len(me.vertices)
        nt = len(me.loop_triangles)
        if nv == 0 or nt == 0:
            eo.to_mesh_clear()
            log["skipped_empty"].append(name)
            continue
        co = np.empty(nv * 3, dtype=np.float32)
        me.vertices.foreach_get("co", co)
        nrm = np.empty(nv * 3, dtype=np.float32)
        me.vertex_normals.foreach_get("vector", nrm)
        tri = np.empty(nt * 3, dtype=np.int64)
        me.loop_triangles.foreach_get("vertices", tri)
        sec, materials = face_materials(o, me, nt)
        eo.to_mesh_clear()

        co = co.reshape(-1, 3).astype(np.float64)
        nrm = nrm.reshape(-1, 3).astype(np.float64)
        tri = tri.reshape(-1, 3)

        # drop vertices not used by any triangle (curve/edge leftovers)
        used, inv = np.unique(tri.ravel(), return_inverse=True)
        co = co[used]
        nrm = nrm[used]
        tri = inv.reshape(-1, 3)

        mw = np.array(eo.matrix_world, dtype=np.float64)
        m3 = mw[:3, :3]
        co = co @ m3.T + mw[:3, 3]
        det = np.linalg.det(m3)
        nmat = np.linalg.inv(m3).T if abs(det) > 1e-20 else m3
        nrm = nrm @ nmat.T
        ln = np.linalg.norm(nrm, axis=1)
        badn = ~np.isfinite(ln) | (ln < 1e-12)
        bad_normals += int(badn.sum())
        ln[badn] = 1.0
        nrm = nrm / ln[:, None]
        nrm[badn] = (0.0, 0.0, 1.0)
        if det < 0:  # mirrored transform: keep counter-clockwise = outward
            tri = tri[:, [0, 2, 1]]

        if not np.isfinite(co).all():
            log["skipped_empty"].append(name + " (non-finite positions)")
            continue

        mn = co.min(axis=0)
        mx = co.max(axis=0)
        if any(mn[i] < BODY_BOX[i][0] or mx[i] > BODY_BOX[i][1] for i in range(3)):
            log["skipped_offbody"].append({"name": name, "min": mn.round(3).tolist(), "max": mx.round(3).tolist()})
            continue

        # metadata
        users = [c.name for c in o.users_collection]
        paths = [coll_path(c) for c in users]
        tops = sorted({p[0] for p in paths if p[0] not in (BONUS_ROOT,)})
        numbered = [t for t in tops if re.match(r"^\d+:", t)]
        if len(numbered) > 1:
            log["multi_top_collection"].append({"name": name, "tops": numbered})
        sys_paths = [p for p in paths if p[0] == BONUS_ROOT and REGION_ROOT not in p]
        region_paths = [p for p in paths if REGION_ROOT in p]
        top = numbered[0] if numbered else (tops[0] if tops else None)
        want = SYSTEM_ROOT.get(top)
        matching = [p for p in sys_paths if len(p) > 1 and p[1] == want]
        best = max(matching or sys_paths, key=len)[1:] if sys_paths else []
        collections = ([top] if top else []) + best
        regions = sorted({p[-1] for p in region_paths})
        # Z-Anatomy also files muscles under the nerve that supplies them
        nerve_paths = [p[1:] for p in sys_paths if len(p) > 2 and p[1] == "Nervous system"]
        nerve_group = max(nerve_paths, key=len)[-1] if (nerve_paths and want != "Nervous system") else None

        kind, side, base = classify(o, name, numbered)

        # sanity on side: +X is the subject's left in Blender space here. Correct the
        # suffix only when the whole object lies clearly on the other side.
        cx = float((mn[0] + mx[0]) * 0.5)
        if side in ("l", "r") and abs(cx) > 0.02 and (mn[0] > 0 or mx[0] < 0):
            geo = "l" if cx > 0 else "r"
            if geo != side:
                log["side_corrected"].append({"name": name, "suffix": side, "centre_x": round(cx, 4)})
                side = geo

        parent = o.parent
        while parent is not None and parent.name not in exported_names:
            parent = parent.parent

        pos = co.astype("<f4")
        nor = nrm.astype("<f4")
        idx = tri.astype("<u4")
        raw.write(pos.tobytes())
        raw.write(nor.tobytes())
        raw.write(idx.tobytes())
        vcount, tcount = pos.shape[0], idx.shape[0]

        tissue = None
        if sec is not None and sec.any() and not sec.all():
            hit = np.bincount(tri[sec].ravel(), minlength=vcount)
            tot = np.bincount(tri.ravel(), minlength=vcount)
            tissue = len(tissue_raw)
            tissue_raw += np.round(255.0 * hit / np.maximum(tot, 1)).astype(np.uint8).tobytes()

        objects.append({
            "name": name,
            "base": base,
            "side": side,
            "kind": kind,
            "collections": collections,
            "parent": parent.name if parent is not None else None,
            "attach_of": base if kind.startswith("attachment") else None,
            "color": material_color(o),
            "vcount": int(vcount),
            "tcount": int(tcount),
            "offset": int(offset),
            "definition": None if kind.startswith("attachment") else definition_for(base),
            "material": first_material(o),
            "materials": materials,
            "tissue": tissue,
            "regions": regions,
            "nerve_group": nerve_group,
        })
        offset += vcount * 24 + tcount * 12
        tot_v += vcount
        tot_t += tcount

with open(os.path.join(OUTDIR, "tissue.raw"), "wb") as f:
    f.write(tissue_raw)

# parent references must point to exported objects (some may have been dropped late)
final_names = {d["name"] for d in objects}
for d in objects:
    if d["parent"] is not None and d["parent"] not in final_names:
        d["parent"] = None

manifest = {"units": "m", "axes": "blender", "objects": objects}
with open(os.path.join(OUTDIR, "manifest.json"), "w", encoding="utf-8") as f:
    json.dump(manifest, f, ensure_ascii=False, indent=1)

heavy = sorted(objects, key=lambda d: -d["tcount"])[:25]
log["stats"] = {
    "objects": len(objects),
    "vertices": tot_v,
    "triangles": tot_t,
    "raw_bytes": offset,
    "bad_normals_fixed": bad_normals,
    "seconds": round(time.time() - T0, 1),
    "blender": bpy.app.version_string,
    "heaviest": [(d["name"], d["tcount"]) for d in heavy],
}
with open(os.path.join(OUTDIR, "export_log.json"), "w", encoding="utf-8") as f:
    json.dump(log, f, ensure_ascii=False, indent=1)

print("ATLANTE EXPORT: %d objects, %d verts, %d tris, %d bytes, %.1fs"
      % (len(objects), tot_v, tot_t, offset, time.time() - T0))

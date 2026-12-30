"""Female breast: from the delivered model to a raw export (DESIGN.md §5).

    blender -b --factory-startup --python tools/import_mammella.py

Reads build-data/consegna_mammella (mammella_femminile.glb and parti.json, made
by tools/parts_femminile_mammella.py) and writes build-data/raw_femminile_mammella:
the 21 parts, their mirror images, and the subcutaneous tissue of the thorax of
the female body, opened where the fat body of the breast takes its place.
The geometry of the 21 parts is not changed.
"""

import json
import os
import struct
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import HERE, Parts, join, mirror, pieces, vnormals, weld  # noqa: E402

P = Parts("femminile_mammella", "parts_femminile_mammella.py")
SRC = os.path.join(HERE, "build-data", "consegna_mammella")
SKIN = "Mammary region.l"
BREAST = dict(group="Breast", system="Organi")
# base: (object whose collections it takes, overrides)
PARTS = {
    "Mammary region": (SKIN, dict(parent="Pectoral region (female).l")),
    "Pectoral region": ("Pectoral region.l", dict(group="Skin")),
    "Presternal region": ("Presternal region.l", dict(group="Skin")),
    "Inframammary region": ("Inframammary region.l", dict(parent="Pectoral region (female).l")),
    "Lateral region of thorax": ("Lateral region of thorax.l", dict(group="Skin")),
    "Areola": (SKIN, dict(parent="Mammary region (female).l")),
    "Areolar tubercles": (SKIN, dict(parent="Mammary region (female).l")),
    "Nipple": (SKIN, dict(parent="Mammary region (female).l")),
    "Lobes of mammary gland": (SKIN, BREAST),
    "Lactiferous ducts": (SKIN, BREAST),
    "Lactiferous sinuses": (SKIN, BREAST),
    "Suspensory ligaments of breast": (SKIN, BREAST),
    "Fat body of breast": (SKIN, BREAST),
    "Medial mammary branches of internal thoracic artery": ("Internal thoracic artery.l", dict(system="Arterie")),
    "Lateral mammary branches of lateral thoracic artery": ("Lateral thoracic artery.l", dict(system="Arterie")),
    "Lateral mammary branches of posterior intercostal artery": ("Posterior intercostal arteries.l", dict(system="Arterie")),
    "Areolar venous plexus": ("Internal thoracic veins.l", dict(system="Vene")),
    "Lateral mammary branches of intercostal nerve": ("Intercostal nerves.l", dict(system="Nervi")),
    "Medial mammary branches of intercostal nerve": ("Intercostal nerves.l", dict(system="Nervi")),
    "Paramammary nodes": ("Anterior axillary nodes.l", dict(system="Linfatico")),
    "Lymphatic vessels of breast": ("Parasternal nodes.l", dict(system="Linfatico", parent="Anterior axillary nodes.l")),
}
COLOURED = ("Areola", "Areolar tubercles", "Nipple", "Lobes of mammary gland", "Lactiferous ducts", "Lactiferous sinuses",
            "Suspensory ligaments of breast", "Fat body of breast", "Paramammary nodes")
# Slips in the delivered texts.
TEXT = {
    "Medial mammary branches of internal thoracic artery": ("Rami dei secondo", "Rami del secondo"),
    "Lateral mammary branches of posterior intercostal artery": ("Piccoli rami dei secondo", "Piccoli rami del secondo"),
    "Lateral mammary branches of intercostal nerve": ("Rami cutanei anteriori dei nervi", "Rami dei rami cutanei laterali dei nervi"),
}
FAT_GAP = 1.0  # mm between the fat body and the opened subcutaneous tissue
THORAX = "Subcutaneous tissue of thorax"


def linear(hex_value):
    a = [int(hex_value.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in a]


def read_glb(path):
    """Name -> (vertices in mm, atlas axes; triangles)."""
    with open(path, "rb") as fh:
        b = fh.read()
    n = struct.unpack_from("<I", b, 12)[0]
    j, d = json.loads(b[20:20 + n]), b[28 + n:]

    def accessor(i):
        a = j["accessors"][i]
        v = j["bufferViews"][a["bufferView"]]
        assert "byteStride" not in v
        t = {5126: "<f4", 5125: "<u4", 5123: "<u2"}[a["componentType"]]
        c = {"SCALAR": 1, "VEC3": 3}[a["type"]]
        return np.frombuffer(d, t, a["count"] * c, v.get("byteOffset", 0) + a.get("byteOffset", 0)).reshape(-1, c)

    out = {}
    for node in j["nodes"]:
        assert not {"matrix", "translation", "rotation", "scale"} & set(node), node["name"]
        (prim,) = j["meshes"][node["mesh"]]["primitives"]
        q = accessor(prim["attributes"]["POSITION"]).astype(float) * 1000
        out[node["name"]] = np.c_[q[:, 0], -q[:, 2], q[:, 1]], accessor(prim["indices"]).reshape(-1, 3).astype(int)
    return out


def difference(a, b):
    obs = []
    for v, f in (a, b):
        me = bpy.data.meshes.new("m")
        me.from_pydata(v.tolist(), [], f.tolist())
        ob = bpy.data.objects.new("m", me)
        bpy.context.collection.objects.link(ob)
        obs.append(ob)
    m = obs[0].modifiers.new("d", "BOOLEAN")
    m.operation, m.solver, m.object = "DIFFERENCE", "EXACT", obs[1]
    me = obs[0].evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    me.calc_loop_triangles()
    return np.array([p.co[:] for p in me.vertices]), np.array([t.vertices[:] for t in me.loop_triangles])


def thorax(fat):
    """The subcutaneous tissue without the room of the two fat bodies."""
    folder = os.path.join(HERE, "build-data", "raw_torace")
    with open(os.path.join(folder, "manifest.json"), encoding="utf-8") as fh:
        o = next(x for x in json.load(fh)["objects"] if x["name"] == THORAX)
    with open(os.path.join(folder, "meshes.raw"), "rb") as fh:
        fh.seek(o["offset"])
        d = fh.read(o["vcount"] * 24 + o["tcount"] * 12)
    v = np.frombuffer(d, "<f4", o["vcount"] * 3).reshape(-1, 3).astype(float) * 1000
    f = np.frombuffer(d, "<u4", o["tcount"] * 3, o["vcount"] * 24).reshape(-1, 3).astype(int)
    v, f = weld(v, f)
    w, g = fat[0] + vnormals(*fat) * FAT_GAP, fat[1]
    a, b = difference((v, f), join((w, g), mirror(w, g)))
    a, b = weld(a, b)
    parts = pieces(a, b, 30)
    size = [np.linalg.norm(np.ptp(p[0], axis=0)) for p in parts]
    print("subcutaneous tissue: %d -> %d triangles, pieces (mm): %s" % (len(f), len(b), np.round(sorted(size)[::-1], 1)[:12]))
    P.R.by[THORAX] = o
    return join(*(p for p, s in zip(parts, size) if s > 40)), o


def main():
    mesh = read_glb(os.path.join(SRC, "mammella_femminile.glb"))
    with open(os.path.join(SRC, "parti.json"), encoding="utf-8") as fh:
        text = {p["name"]: p for p in json.load(fh)}
    names = {b + " (female).l" for b in PARTS}
    assert names == set(mesh) == set(text), names ^ set(mesh)
    for base, (like, kw) in PARTS.items():
        t, kw = text[base + " (female).l"], dict(kw)
        if like.endswith("s.l") or like.endswith("artery.l"):
            kw.setdefault("parent", like)
        if base in COLOURED:
            kw["color"] = linear(t["color"])
        desc = t["desc_it"]
        if base in TEXT:
            assert TEXT[base][0] in desc, base
            desc = desc.replace(*TEXT[base])
        if not base.endswith("region") and base != "Lateral region of thorax":  # those are named by TA2, for both bodies
            kw.update(name_it=t["name_it"], name_la=t["name_la"])
        s = t["source"]
        source = s if s.startswith("Modello 3D: Human") else "za" if s.startswith("Z-Anatomy") else "own"
        P.add(base, mesh[base + " (female).l"], like, desc, source=source, both_sides=True, body="female", region="Torace",
              tissue=t["tissue"], **kw)
    sub, o = thorax(mesh["Fat body of breast (female).l"])
    P.add(THORAX, sub, THORAX,
          "Strato di tessuto connettivo e adiposo fra il derma e la fascia del torace. Nella donna si continua con il corpo adiposo della "
          "mammella, che ne prende il posto davanti al grande pettorale; sullo sterno è molto sottile.",
          body="female", tissue="Fat", group=o.get("group"),
          **{k: o[k] for k in ("name_it", "name_la") if o.get(k)}, **{k: o["set"][k] for k in ("region", "system") if o["set"].get(k)})
    P.write()


main()

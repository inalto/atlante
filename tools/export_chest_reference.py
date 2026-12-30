"""Chest of the atlas as OBJ and GLB files -> build-data/riferimenti_mammella.

    python -X utf8 tools/export_chest_reference.py

Reference for whoever models the female breast (docs/prompt-mammella-femminile.md):
the meshes the atlas already has, left side and midline, unchanged. Needs numpy only.

OBJ: millimetres, +X subject's left, -Y front, +Z up (as the raw exports).
GLB: metres and Y up, as the format requires.
"""

import json
import os
import shutil
import struct
import zipfile

import numpy as np

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(HERE, "build-data")
OUT = os.path.join(DATA, "riferimenti_mammella")
ZA = "Modello 3D: Z-Anatomy, CC BY-SA 4.0, https://www.z-anatomy.com"

SKIN = ["Mammary region.l", "Pectoral region.l", "Presternal region.l", "Inframammary region.l", "Lateral region of thorax.l"]
GROUPS = {
    "1_pelle_da_sostituire": SKIN,
    "2_pelle_confinante": [
        "Presternal region.r", "Infraclavicular fossa.l", "Deltopectoral triangle.l", "Deltoid region.l", "Anterior region of arm.l",
        "Posterior region of arm.l", "Scapular region.l", "Infrascapular region.l", "Epigastric region.l", "Epigastric region.r",
        "Hypochondriac region.l", "Muscular triangle.l", "Muscular triangle.r", "Sternocleidomastoid region.l"],
    "3_capezzolo_maschile": ["Areola.l", "Nipple.l"],
    "4_sottocute_e_fasce": ["Subcutaneous tissue of thorax", "Pectoral fascia.l", "Clavipectoral fascia.l"],
    "5_muscoli": [
        "Clavicular head of pectoralis major muscle.l", "Sternocostal head of pectoralis major muscle.l",
        "(Abdominal part of pectoralis major muscle).l", "Pectoralis minor muscle.l", "Serratus anterior muscle.l",
        "External abdominal oblique muscle.l", "Rectus abdominis muscle.l", "Anterior layer of rectus sheath.l",
        "External intercostal muscles.l", "Internal intercostal muscles.l", "External intercostal membrane.l"],
    "6_ossa": [
        "Manubrium of sternum", "Body of sternum", "Xiphoid process", "Clavicle.l", "First rib.l", "Second rib.l", "Third rib.l",
        "Fourth rib.l", "Fifth rib.l", "Sixth rib.l", "Seventh rib.l", "Costal cartilage of first rib.l",
        "Costal cartilage of second rib.l", "Costal cartilage of third rib.l", "Costal cartilage of fourth rib.l",
        "Costal cartilage of fifth rib.l", "Costal cartilage of sixth rib.l", "Costal cartilage of seventh rib.l"],
    "7_vasi": [
        "Internal thoracic artery.l", "Internal thoracic veins.l", "Anterior intercostal branches of internal thoracic artery.l",
        "Anterior intercostal veins.l", "Lateral thoracic artery.l", "Lateral thoracic vein.l",
        "Pectoral branches of thoraco-acromial artery.l", "Thoraco-acromial artery.l", "Axillary artery.l", "Axillary vein.l",
        "Posterior intercostal arteries.l", "Posterior intercostal veins.l", "Second posterior intercostal artery.l"],
    "8_nervi": ["Intercostal nerves.l", "Lateral pectoral nerve.l", "Medial pectoral nerve.l", "Long thoracic nerve.l",
                "Medial supraclavicular nerves.l", "Intermediate supraclavicular nerves.l"],
    "9_linfatici": [
        "Anterior axillary nodes.l", "Central axillary nodes.l", "Lateral axillary nodes.l", "Posterior axillary nodes.l",
        "Apical axillary nodes.l", "Interpectoral nodes.l", "Parasternal nodes.l", "Parasternal lymphatic vessels.l",
        "Superficial lymphatic vessels of trunk.l"],
}


def load():
    """{name: (folder, object)} of the current atlas; replaced objects and the
    unfinished female parts are left out."""
    at = {}
    for d in ["raw"] + sorted(x for x in os.listdir(DATA) if x.startswith("raw_") and "femminile" not in x):
        p = os.path.join(DATA, d, "manifest.json")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                objs = json.load(fh)["objects"]
            for o in objs:
                for n in o.get("replaces") or []:
                    at.pop(n, None)
            at.update({o["name"]: (d, o) for o in objs if o["vcount"] and not o["kind"].startswith("attach")})
    return at


def mesh(d, o):
    """Positions (m), normals, triangles."""
    with open(os.path.join(DATA, d, "meshes.raw"), "rb") as fh:
        fh.seek(o["offset"])
        b = fh.read(24 * o["vcount"] + 12 * o["tcount"])
    n = o["vcount"]
    a = np.frombuffer(b, "<f4", 6 * n).reshape(2, n, 3)
    return a[0], a[1], np.frombuffer(b, "<u4", 3 * o["tcount"], 24 * n).reshape(-1, 3)


def slug(n):
    return "".join(c if c.isalnum() else "_" for c in n.replace(".l", "_L").replace(".r", "_R")).strip("_")


def write_obj(path, name, v, vn, f, source):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("# %s\n# mm; +X sinistra del soggetto, -Y davanti, +Z alto\n# %s\no %s\n" % (name, source, slug(name)))
        fh.write("v %.4f %.4f %.4f\n" * len(v) % tuple((v.astype(float) * 1000).ravel().tolist()))
        fh.write("vn %.4f %.4f %.4f\n" * len(vn) % tuple(vn.ravel().tolist()))
        fh.write("f %d//%d %d//%d %d//%d\n" * len(f) % tuple(np.repeat(f.astype(int) + 1, 2, 1).ravel().tolist()))


def write_glb(path, parts):
    yup = lambda a: np.stack([a[:, 0], a[:, 2], -a[:, 1]], 1).astype("<f4")  # noqa: E731
    g = {"asset": {"version": "2.0", "generator": "Atlante", "copyright": "CC BY-SA 4.0, vedi LEGGIMI.txt"}, "scene": 0,
         "scenes": [{"nodes": []}], "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [], "buffers": []}
    blob, off, group = [], 0, {}

    def put(a, target, kind, comp, **kw):
        nonlocal off
        b = a.tobytes()
        g["bufferViews"].append({"buffer": 0, "byteOffset": off, "byteLength": len(b), "target": target})
        g["accessors"].append(dict(bufferView=len(g["bufferViews"]) - 1, componentType=comp, count=a.size // (3 if kind == "VEC3" else 1),
                                   type=kind, **kw))
        blob.append(b)
        off += len(b)
        return len(g["accessors"]) - 1

    for p in parts:
        if p["group"] not in group:
            group[p["group"]] = len(g["nodes"])
            g["scenes"][0]["nodes"].append(len(g["nodes"]))
            g["nodes"].append({"name": p["group"], "children": []})
        v = yup(p["v"])
        c = (list(p["color"] or [.8, .8, .8]) + [1])[:3] + [1.0]
        g["materials"].append({"name": slug(p["name"]), "doubleSided": True,
                               "pbrMetallicRoughness": {"baseColorFactor": c, "metallicFactor": 0, "roughnessFactor": .7}})
        prim = {"attributes": {"POSITION": put(v, 34962, "VEC3", 5126, min=v.min(0).tolist(), max=v.max(0).tolist()),
                               "NORMAL": put(yup(p["vn"]), 34962, "VEC3", 5126)},
                "indices": put(p["f"].astype("<u4").ravel(), 34963, "SCALAR", 5125), "material": len(g["materials"]) - 1}
        g["meshes"].append({"name": p["name"], "primitives": [prim]})
        g["nodes"][group[p["group"]]]["children"].append(len(g["nodes"]))
        g["nodes"].append({"name": p["name"], "mesh": len(g["meshes"]) - 1, "extras": {"source": p["source"]}})
    g["buffers"].append({"byteLength": off})
    j = json.dumps(g, ensure_ascii=False).encode("utf-8")
    j += b" " * (-len(j) % 4)
    with open(path, "wb") as fh:
        fh.write(struct.pack("<4sII", b"glTF", 2, 28 + len(j) + off) + struct.pack("<I4s", len(j), b"JSON") + j)
        fh.write(struct.pack("<I4s", off, b"BIN\0") + b"".join(blob))


def sheets(p):
    """A skin shell is a sheet and its copy 3 mm away, vertex i with vertex
    i + n/2. Returns the welded positions of the vertices (mm), the outer
    sheet and the index of the twins."""
    v, f = p["v"].astype(float) * 1000, p["f"].astype(int)
    h = len(v) // 2
    d = np.linalg.norm(v[:h] - v[h:], axis=1)
    if len(v) % 2 or np.abs(d - 3).max() > .6:
        raise SystemExit("not a 3 mm shell: %s (%.2f-%.2f)" % (p["name"], d.min(), d.max()))
    a, b = f[(f < h).all(1)], f[(f >= h).all(1)] - h
    # The outer sheet is the one its own normals point away from the twin.
    n = np.cross(v[a[:, 1]] - v[a[:, 0]], v[a[:, 2]] - v[a[:, 0]])
    first = (n * (v[a[:, 0]] - v[a[:, 0] + h])).sum() > 0
    return (v[:h], v[h:], a) if first else (v[h:], v[:h], b)


def skin_border(parts):
    """Rim of the five regions taken as one sheet: ordered loops of (outer,
    inner) points, which must stay where they are."""
    out, inn, tri = [], [], []
    for p in parts:
        o, i, f = sheets(p)
        m = np.empty(len(o), int)
        for k, x in enumerate(o):
            d = np.linalg.norm(np.array(out) - x, axis=1) if out else np.array([1.0])
            if d.min() > .02:  # new; else the same point of a region already read
                m[k] = len(out)
                out.append(x)
                inn.append(i[k])
            else:
                m[k] = d.argmin()
        tri += m[f].tolist()
    count = {}
    for t in tri:
        for e in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
            count.setdefault(frozenset(e), []).append(e)
    nxt = {}
    for es in count.values():
        if len(es) == 1:
            nxt.setdefault(es[0][0], []).append(es[0][1])
    loops = []
    while nxt:
        a = min(nxt)
        loop = [a]
        while a in nxt:
            b = nxt[a].pop()
            if not nxt[a]:
                del nxt[a]
            a = b
            loop.append(a)
        if loop[0] != loop[-1]:
            raise SystemExit("the border of the skin does not close")
        loops.append(loop[:-1])
    return np.array(out), np.array(inn), loops


README = """RIFERIMENTI DEL TORACE PER LA MAMMELLA FEMMINILE - progetto Atlante

Sono le mesh che l'atlante contiene gia', non modificate: lato sinistro e linea
mediana. Servono con docs/prompt-mammella-femminile.md.

CONTENUTO
  riferimenti_torace.glb    tutto insieme, un nodo per struttura, diviso per gruppi
  obj/<gruppo>/*.obj        le stesse strutture, un file ciascuna
  bordo_pelle.json, .obj    contorno esterno della pelle, che NON deve muoversi
  indice.json               nomi, file, ingombri, triangoli e attribuzione

COORDINATE
  OBJ, bordo_pelle, indice: millimetri; +X sinistra del soggetto, -Y davanti, +Z alto.
  GLB: metri e Y in alto, come vuole il formato. Conversione dal GLB agli OBJ:
  x = 1000 X, y = -1000 Z, z = 1000 Y. Un importatore che porta Z in alto
  (Blender) da' gia' gli assi giusti, in metri.
  Non ricentrare, ruotare o scalare.

GRUPPI
  1_pelle_da_sostituire  le cinque regioni da rifare
  2_pelle_confinante     non si tocca: la nuova pelle deve combaciare con questa
  3_capezzolo_maschile   solo per la posizione; non compare nel corpo femminile
  4_sottocute_e_fasce    la fascia pettorale e' il piano d'appoggio della mammella.
                         Il sottocute del torace passa davanti alla fascia, nello
                         spazio della mammella: li' il corpo adiposo lo sostituisce
  5_muscoli, 6_ossa      non si toccano
  7_vasi, 8_nervi, 9_linfatici   tronchi a cui collegare i nuovi rami

PELLE
  Ogni regione e' un guscio chiuso: foglio esterno e foglio interno a circa 3 mm,
  uniti da una parete lungo il bordo. bordo_pelle.json contiene, per ogni
  punto del contorno, posizione esterna e interna. Il tratto con x = 0 e' il
  piano mediano, dove la regione presternale destra e' lo specchio.

LICENZA
  CC BY-SA 4.0. Attribuzione di ogni struttura in indice.json. Chi riusa o
  modifica questi file deve citare le fonti e mantenere la stessa licenza.
"""


def main():
    at = load()
    missing = [n for g in GROUPS.values() for n in g if n not in at]
    if missing:
        raise SystemExit("not in the atlas: " + ", ".join(missing))
    parts = []
    for group, names in GROUPS.items():
        for n in names:
            d, o = at[n]
            v, vn, f = mesh(d, o)
            src = o.get("note_source") or (ZA if d == "raw" else None)
            if not src:
                raise SystemExit("no source for " + n)
            parts.append(dict(name=n, group=group, v=v, vn=vn, f=f, color=o.get("color"), source=src))
    if os.path.isdir(OUT):
        shutil.rmtree(OUT)  # only ever written by this script
    index = []
    for p in parts:
        d = os.path.join(OUT, "obj", p["group"])
        os.makedirs(d, exist_ok=True)
        rel = "obj/%s/%s.obj" % (p["group"], slug(p["name"]))
        write_obj(os.path.join(OUT, rel), p["name"], p["v"], p["vn"], p["f"], p["source"])
        mm = p["v"].astype(float) * 1000
        index.append({"name": p["name"], "file": rel, "vertices": len(mm), "triangles": len(p["f"]), "min_mm": mm.min(0).round(1).tolist(),
                      "max_mm": mm.max(0).round(1).tolist(), "source": p["source"]})
    write_glb(os.path.join(OUT, "riferimenti_torace.glb"), parts)
    with open(os.path.join(OUT, "indice.json"), "w", encoding="utf-8") as fh:
        json.dump({"units": "mm", "axes": "+X sinistra del soggetto, -Y davanti, +Z alto", "objects": index}, fh, ensure_ascii=False, indent=1)
    out, inn, loops = skin_border([p for p in parts if p["name"] in SKIN])
    with open(os.path.join(OUT, "bordo_pelle.json"), "w", encoding="utf-8") as fh:
        json.dump({"units": "mm", "loops": [{"outer": out[k].round(4).tolist(), "inner": inn[k].round(4).tolist()} for k in loops]}, fh)
    with open(os.path.join(OUT, "bordo_pelle.obj"), "w", encoding="utf-8", newline="\n") as fh:
        k = 1
        for i, loop in enumerate(loops):
            for tag, a in (("esterno", out[loop]), ("interno", inn[loop])):
                fh.write("o bordo_%s_%d\n" % (tag, i + 1) + "v %.4f %.4f %.4f\n" * len(a) % tuple(a.ravel().tolist()))
                fh.write("l " + " ".join(str(k + j) for j in list(range(len(a))) + [0]) + "\n")
                k += len(a)
    with open(os.path.join(OUT, "LEGGIMI.txt"), "w", encoding="utf-8") as fh:
        fh.write(README)
    with zipfile.ZipFile(OUT + ".zip", "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for d, _, names in sorted(os.walk(OUT)):
            for n in sorted(names):
                q = os.path.join(d, n)
                z.write(q, os.path.relpath(q, DATA))
    print("skin border:", [len(x) for x in loops], "points")
    return parts


if __name__ == "__main__":
    ps = main()
    print(len(ps), "objects,", sum(len(p["f"]) for p in ps), "triangles")

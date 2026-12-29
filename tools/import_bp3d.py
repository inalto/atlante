"""BodyParts3D 4.0 -> extra raw export (DESIGN.md section 5 contract).

    python tools/import_bp3d.py [--bp3d build-data/sources/bp3d/obj]
                                [--raw build-data/raw] [--out build-data/raw_bp3d]

Needs numpy (Blender's bundled Python has it). Reads only the OBJ files named
in IMPORTS (BodyParts3D, (c) The Database Center for Life Science, CC BY 4.0,
https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html) and the Z-Anatomy
raw export made by tools/blender_export.py.

Registration. Z-Anatomy reuses several BodyParts3D organ meshes unchanged,
only translated: the spleen and both suprarenal glands match their BP3D files
vertex for vertex. The translation is measured on those reference organs at
every run (they must agree to 0.05 mm, or the import stops) and applied to
the imported parts, which therefore sit exactly where Z-Anatomy's own
BodyParts3D-derived viscera expect them. Units: BP3D mm -> m; axes are the same
(+X subject's left, -Y anterior, +Z up).

Validation (per part, written to <out>/validation.json): distance from the
Z-Anatomy structures that must touch the part ("attach") to its surface. A part
whose closest attaching structure is farther than MAX_ATTACH_MM is not written.
"""

import argparse
import json
import os
import sys

import numpy as np

MAX_ATTACH_MM = 2.5
REF_TOL_MM = 0.05

# Z-Anatomy object -> BP3D file that it reuses unchanged (translation only).
REFERENCES = [("Spleen", "FJ2561"), ("Suprarenal gland.l", "FJ3129"), ("Suprarenal gland.r", "FJ3130")]

CREDIT = "Modello 3D: BodyParts3D, © The Database Center for Life Science, CC BY 4.0"

IMPORTS = [
    {
        "fj": "FJ3145", "fma": "FMA7205", "name": "Kidney.l", "base": "Kidney", "side": "l",
        "like": "Ureter.l",  # collections / regions taken from this Z-Anatomy object
        "attach": ["Ureter.l", "Anterior branch of renal artery.l", "Posterior branch of renal artery.l"],
        "color": [0.42, 0.12, 0.09],
    },
    {
        "fj": "FJ3147", "fma": "FMA7204", "name": "Kidney.r", "base": "Kidney", "side": "r",
        "like": "Ureter.r",
        "attach": ["Ureter.r", "Anterior branch of renal artery.r", "Posterior branch of renal artery.r"],
        "color": [0.42, 0.12, 0.09],
    },
]

NOTE_IT = ("Modello 3D da BodyParts3D (DBCLS), posizionato con la stessa traslazione che "
           "Z-Anatomy applica agli organi addominali presi da BodyParts3D (milza, ghiandole surrenali).")


def read_obj(path):
    """Vertices (mm) and triangles of an OBJ (polygons fanned)."""
    v, f = [], []
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            if line.startswith("v "):
                v.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                idx = [int(t.split("/")[0]) for t in line.split()[1:]]
                idx = [i - 1 if i > 0 else len(v) + i for i in idx]
                for k in range(1, len(idx) - 1):
                    f.append([idx[0], idx[k], idx[k + 1]])
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.int64)


def find_obj(root, fj):
    for d in ("partof_BP3D_4.0_obj_99", "isa_BP3D_4.0_obj_99"):
        p = os.path.join(root, d, fj + ".obj")
        if os.path.isfile(p):
            return p
    raise SystemExit("missing %s.obj under %s" % (fj, root))


def vertex_normals(v, f):
    n = np.zeros_like(v)
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    ln = np.linalg.norm(n, axis=1)
    ln[ln < 1e-20] = 1.0
    return n / ln[:, None]


def nn_dist(a, b):
    out = np.empty(len(a))
    for i in range(0, len(a), 2000):
        x = a[i:i + 2000]
        out[i:i + 2000] = np.sqrt(((x[:, None, :] - b[None, :, :]) ** 2).sum(-1).min(1))
    return out


def main():
    ap = argparse.ArgumentParser()
    here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
    ap.add_argument("--bp3d", default=os.path.join(here, "build-data", "sources", "bp3d", "obj"))
    ap.add_argument("--raw", default=os.path.join(here, "build-data", "raw"))
    ap.add_argument("--out", default=os.path.join(here, "build-data", "raw_bp3d"))
    a = ap.parse_args()

    with open(os.path.join(a.raw, "manifest.json"), encoding="utf-8") as fh:
        man = json.load(fh)
    by_name = {o["name"]: o for o in man["objects"]}
    raw = np.memmap(os.path.join(a.raw, "meshes.raw"), dtype=np.uint8, mode="r")

    def za_pos(name):
        o = by_name[name]
        off, n = o["offset"], o["vcount"]
        return np.frombuffer(raw[off:off + n * 12], dtype="<f4").reshape(-1, 3).astype(np.float64) * 1000.0

    # ---------------------------------------------------------------- translation
    ts = []
    for zname, fj in REFERENCES:
        z = za_pos(zname)
        b, bf = read_obj(find_obj(a.bp3d, fj))
        b = b[np.unique(bf.ravel())]  # the raw export drops unused vertices too
        # Z-Anatomy merged coincident vertices: compare unique positions.
        bu = np.unique(np.round(b, 4), axis=0)
        zu = np.unique(np.round(z, 4), axis=0)
        t = zu.mean(0) - bu.mean(0)
        res = max(nn_dist(bu + t, zu).max(), nn_dist(zu, bu + t).max())
        print("reference %-22s %s  unique verts %d/%d  t=%s mm  max residual %.4f mm"
              % (zname, fj, len(zu), len(bu), np.round(t, 3), res))
        if len(zu) != len(bu) or res > REF_TOL_MM:
            raise SystemExit("reference %s does not match %s exactly" % (zname, fj))
        ts.append(t)
    ts = np.array(ts)
    if np.abs(ts - ts.mean(0)).max() > REF_TOL_MM:
        raise SystemExit("reference translations disagree: %s" % ts)
    T = ts.mean(0)
    print("translation BP3D -> Z-Anatomy: %s mm" % np.round(T, 3))

    # ---------------------------------------------------------------- parts
    os.makedirs(a.out, exist_ok=True)
    objects, report = [], {"translation_mm": T.round(4).tolist(), "references": REFERENCES, "parts": []}
    offset = 0
    with open(os.path.join(a.out, "meshes.raw"), "wb") as out:
        for imp in IMPORTS:
            path = find_obj(a.bp3d, imp["fj"])
            v, f = read_obj(path)
            v = v + T
            checks = {}
            for nm in imp["attach"]:
                checks[nm] = round(float(nn_dist(za_pos(nm), v).min()), 2)
            best = min(checks.values())
            ok = best <= MAX_ATTACH_MM
            report["parts"].append({"name": imp["name"], "file": imp["fj"], "fma": imp["fma"],
                                    "attach_min_mm": checks, "accepted": ok})
            print("%-10s %s attach distances (mm): %s -> %s" % (imp["name"], imp["fj"], checks,
                                                               "OK" if ok else "REJECTED"))
            if not ok:
                continue
            used, inv = np.unique(f.ravel(), return_inverse=True)
            v = v[used]
            f = inv.reshape(-1, 3)
            n = vertex_normals(v, f)
            pos = (v / 1000.0).astype("<f4")
            nor = n.astype("<f4")
            idx = f.astype("<u4")
            out.write(pos.tobytes())
            out.write(nor.tobytes())
            out.write(idx.tobytes())
            like = by_name[imp["like"]]
            objects.append({
                "name": imp["name"], "base": imp["base"], "side": imp["side"], "kind": "mesh",
                "collections": like["collections"], "parent": None, "attach_of": None,
                "color": imp["color"], "vcount": int(len(pos)), "tcount": int(len(idx)),
                "offset": int(offset), "definition": None, "material": None,
                "regions": like.get("regions", []),
                "note_it": NOTE_IT,
                "note_source": "%s (file %s, %s). https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html"
                               % (CREDIT, imp["fj"], imp["fma"]),
            })
            offset += len(pos) * 24 + len(idx) * 12

    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"units": "m", "axes": "blender", "objects": objects}, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "validation.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("wrote %d objects to %s" % (len(objects), a.out))
    return 0 if objects else 1


if __name__ == "__main__":
    sys.exit(main())

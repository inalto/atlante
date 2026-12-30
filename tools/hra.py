"""Reader of the Human Reference Atlas models of the female body and their
placement in the atlas (used by tools/parts_femminile_*.py).

Source: HuBMAP Human Reference Atlas, K. Browne and H. Schlehlein, CC BY 4.0,
https://humanatlas.io/3d-reference-library, in build-data/sources/hra/female.
Everything here is in mm, in the raw axes: +X subject's left, -Y front, +Z up.
"""

import json
import os
import struct

import numpy as np

from model_original import Surf
from parts_common import HERE, Fit, Raw, compact, join, register, weld  # noqa: F401

DIR = os.path.join(HERE, "build-data", "sources", "hra", "female")
DOI = {"3d-vh-f-uterus": "10.48539/HBM627.VTKD.892", "3d-vh-f-ovary-l": "10.48539/HBM695.KCXS.294",
       "3d-vh-f-ovary-r": "10.48539/HBM277.TVMB.676", "3d-vh-f-fallopian-tube-l": "10.48539/HBM529.KBQT.896",
       "3d-vh-f-fallopian-tube-r": "10.48539/HBM952.XJJV.857", "3d-vh-f-mammary-gland-l": "10.48539/HBM533.BNJL.834",
       "3d-vh-f-mammary-gland-r": "10.48539/HBM235.CHRK.259", "3d-vh-f-pelvis": "10.48539/HBM853.VCFM.778",
       "3d-vh-f-skin": "10.48539/HBM453.MVPL.398"}
_FMT = {5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}


def load(name):
    """{node name without VH_F_: (v, f)} of one GLB file (no extension)."""
    with open(os.path.join(DIR, name + ".glb"), "rb") as fh:
        b = fh.read()
    n = struct.unpack("<I", b[12:16])[0]
    g, off = json.loads(b[20:20 + n]), 20 + n + 8
    parent = {c: i for i, x in enumerate(g["nodes"]) for c in x.get("children", [])}

    def local(x):
        if "matrix" in x:
            return np.array(x["matrix"], float).reshape(4, 4).T
        m, (a, b_, c, w) = np.eye(4), x.get("rotation", [0, 0, 0, 1])
        r = np.array([[1 - 2 * (b_ * b_ + c * c), 2 * (a * b_ - c * w), 2 * (a * c + b_ * w)],
                      [2 * (a * b_ + c * w), 1 - 2 * (a * a + c * c), 2 * (b_ * c - a * w)],
                      [2 * (a * c - b_ * w), 2 * (b_ * c + a * w), 1 - 2 * (a * a + b_ * b_)]])
        m[:3, :3], m[:3, 3] = r * np.array(x.get("scale", [1, 1, 1])), x.get("translation", [0, 0, 0])
        return m

    def world(i):
        m = local(g["nodes"][i])
        return world(parent[i]) @ m if i in parent else m

    def data(i, width):
        a = g["accessors"][i]
        w = g["bufferViews"][a["bufferView"]]
        t, k = np.dtype(_FMT[a["componentType"]]), w.get("byteStride")
        at = off + w.get("byteOffset", 0) + a.get("byteOffset", 0)
        size = t.itemsize * width
        if k and k != size:
            return np.stack([np.frombuffer(b, t, width, at + k * j) for j in range(a["count"])])
        return np.frombuffer(b, t, a["count"] * width, at).reshape(-1, width)

    out = {}
    for i, x in enumerate(g["nodes"]):
        if "mesh" not in x:
            continue
        ms = []
        for p in g["meshes"][x["mesh"]]["primitives"]:
            v = data(p["attributes"]["POSITION"], 3).astype(float)
            m = world(i)
            v = (v @ m[:3, :3].T + m[:3, 3]) * 1000
            ms.append((np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1), data(p["indices"], 1).reshape(-1, 3).astype(int)))
        v, f = join(*ms)
        out[x["name"].replace("VH_F_", "")] = compact(*weld(v, f))
    return out


def source(name):
    """Attribution line of a file, for the `source` of Parts.add."""
    return ("Modello 3D: Human Reference Atlas (HuBMAP), K. Browne e H. Schlehlein, CC BY 4.0, "
            "https://doi.org/%s, adattato dal progetto Atlante al bacino e al torace dell'atlante" % DOI[name])


class Atlas:
    """Every mesh of the raw exports (build-data/raw and raw_*) by object
    name, the way the packer sees them: replaced objects are gone."""

    def __init__(self):
        root = os.path.join(HERE, "build-data")
        self.at = {}
        for d in ["raw"] + sorted(x for x in os.listdir(root) if x.startswith("raw_")):
            if os.path.exists(os.path.join(root, d, "manifest.json")):
                r = Raw(os.path.join(root, d))
                for o in r.by.values():
                    for n in o.get("replaces") or []:
                        self.at.pop(n, None)
                self.at.update({n: r for n in r.by})

    def names(self, *words):
        return [n for n in self.at if any(w.lower() in n.lower() for w in words)]

    def mesh(self, name):
        return self.at[name].mesh(name)

    def surf(self, *names):
        return Surf(*join(*(self.mesh(n) for n in names)))


def pelvis_fit(A, **kw):
    """HRA pelvis -> pelvis of the atlas (similarity) and its residuals."""
    p = load("3d-vh-f-pelvis")
    both = lambda n: join(p[n + "_L"], p[n + "_R"])  # noqa: E731
    hip = join(both("ilium_compact_bone"), both("ischium_compact_bone"), both("pubis_compact_bone"))
    pairs = [(hip[0], A.surf("Hip bone.l", "Hip bone.r")), (p["sacrum"][0], A.surf("Sacrum"))]
    return register(pairs, **kw)

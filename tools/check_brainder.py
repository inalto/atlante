"""Checks that the Z-Anatomy cerebral cortex comes from "Brain for Blender"
(Anderson M. Winkler, brainder.org, CC BY-SA 3.0).

Inputs (data only, nothing is executed):
  build-data/raw/manifest.json + meshes.raw      (Z-Anatomy export)
  build-data/sources/brainder/pial_full/pial_Full_obj/{lh,rh}.pial.obj
  build-data/sources/brainder/pial_destrieux/pial_Destrieux_obj/*.obj
downloaded from the archives linked on https://brainder.org/research/brain-for-blender/
(pial_Full_obj.tar.bz2, pial_Destrieux_obj.tar.bz2).

Method: 26 cortical regions with the same Destrieux label on both sides are
matched by centroid (similarity transform, Procrustes); then the residual and
the median distance of each Z-Anatomy region to the matching Brainder region
are measured. Control: the same against the mirrored opposite hemisphere of
the same Brainder subject (a real brain whose shape differs). A clearly
smaller error for one hemisphere than for the control identifies the source.

Usage: python tools/check_brainder.py [repo_root]   (needs numpy; Blender's Python is fine)
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent)
B4B = ROOT / "build-data/sources/brainder"
DESTRIEUX = B4B / "pial_destrieux/pial_Destrieux_obj"

# Z-Anatomy object base -> Destrieux label (FreeSurfer aparc.a2009s).
MAP = {
    "Angular gyrus": "G_pariet_inf-Angular",
    "Supramarginal gyrus": "G_pariet_inf-Supramar",
    "Cuneus": "G_cuneus",
    "Precuneus": "G_precuneus",
    "Lingual gyrus": "G_oc-temp_med-Lingual",
    "Calcarine sulcus": "S_calcarine",
    "Central sulcus": "S_central",
    "Precentral gyrus": "G_precentral",
    "Postcentral gyrus": "G_postcentral",
    "Superior frontal gyrus": "G_front_sup",
    "Middle frontal gyrus": "G_front_middle",
    "Triangular part of inferior frontal gyrus": "G_front_inf-Triangul",
    "Opercular part of inferior frontal gyrus": "G_front_inf-Opercular",
    "Middle temporal gyrus": "G_temporal_middle",
    "Inferior temporal gyrus": "G_temporal_inf",
    "Temporal pole": "Pole_temporal",
    "Occipital pole": "Pole_occipital",
    "Lat_Fis-post": "Lat_Fis-post",
    "Sulcus interm_prim-Jensen": "S_interm_prim-Jensen",
    "Intraparietal sulcus": "S_intrapariet_and_P_trans",
    "Parieto-occipital sulcus": "S_parieto_occipital",
    "Straight gyrus (Gyrus rectus)": "G_rectus",
    "Superior parietal lobule": "G_parietal_sup",
    "Transverse temporal gyri": "G_temp_sup-G_T_transv",
    "Temporal plane": "G_temp_sup-Plan_tempo",
    "Lunate sulcus": "S_oc_middle_and_Lunatus",
}

rng = np.random.default_rng(0)
manifest = json.loads((ROOT / "build-data/raw/manifest.json").read_text(encoding="utf-8-sig"))
raw = (ROOT / "build-data/raw/meshes.raw").read_bytes()


def z_region(base, side):
    for o in manifest["objects"]:
        if o["kind"] == "mesh" and o["base"] == base and o["name"].endswith("." + side):
            return np.frombuffer(raw, dtype="<f4", count=3 * o["vcount"], offset=o["offset"]).reshape(-1, 3)
    raise KeyError(base)


def brainder(path, mirror):
    v = np.array([l.split()[1:4] for l in open(path) if l.startswith("v ")], dtype=float) / 1000.0
    # FreeSurfer RAS (mm) -> Blender (m): +x = subject's left, +y = posterior, +z = up.
    b = np.stack([-v[:, 0], -v[:, 1], v[:, 2]], 1)
    if mirror:
        b[:, 0] *= -1
    return b


def nearest(a, b):
    d = np.empty(len(a))
    for i in range(0, len(a), 500):
        d[i:i + 500] = np.sqrt(((a[i:i + 500, None, :] - b[None, :, :]) ** 2).sum(-1).min(1))
    return d


def similarity(z, b):
    zm, bm = z.mean(0), b.mean(0)
    u, s, vt = np.linalg.svd((z - zm).T @ (b - bm))
    d = np.diag([1, 1, np.sign(np.linalg.det(u @ vt))])
    r = u @ d @ vt
    k = (s * np.diag(d)).sum() / ((b - bm) ** 2).sum()
    return k, r, zm - k * (r @ bm)


def compare(z_side, hemi, mirror):
    zs = [z_region(zb, z_side) for zb in MAP]
    bs = [brainder(DESTRIEUX / f"{hemi}.pial.Destrieux.{lab}.obj", mirror) for lab in MAP.values()]
    zc = np.array([z.mean(0) for z in zs])
    bc = np.array([b.mean(0) for b in bs])
    k, r, t = similarity(zc, bc)
    res = np.linalg.norm(zc - (k * bc @ r.T + t), axis=1) * 1000
    surf = [
        np.median(nearest(z, (k * b @ r.T + t)[rng.choice(len(b), min(len(b), 6000), replace=False)])) * 1000
        for z, b in zip(zs, bs)
    ]
    label = f"Z-Anatomy {z_side} vs Brainder {hemi}{' (mirrored)' if mirror else ''}"
    print(f"{label:42s} scale {k:.3f}  centroid residual median {np.median(res):.2f} mm (max {res.max():.1f})"
          f"  region surface distance median {np.median(surf):.2f} mm")
    return np.median(surf)


if __name__ == "__main__":
    same = compare("l", "lh", False)
    ctrl = compare("l", "rh", True)
    compare("r", "rh", False)
    compare("r", "lh", True)
    print("identified" if same < 0.65 * ctrl else "NOT identified")

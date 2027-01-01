"""Dedicated female hip bones (os coxae) and their red bone marrow -> build-data/raw_zz_fem_pelvis.

Anatomy motivation: female hip bones have wider, more laterally flared iliac
wings, a wider pelvic cavity / inlet transverse diameter and greater breadth
between the ischial tuberosities (wider subpubic arch) than the male hip bones
previously shared by the female body. Instead of transplanting raw donor
envelopes (which pushed iliac wings into thigh fascia / femoral-head cartilage
and filled concavities after voxel remeshing), we apply a smooth analytic
Gaussian morph field to Atlante's own closed Hip bone meshes: exact baseline
topology (open=0, nonmanifold=0), all natural concavities (iliac fossa,
obturator foramen, acetabular socket) preserved, with acetabular sockets,
sacro-iliac articulation and pubic symphysis anchored so shared femoral heads,
labra, interpubic disc and sacrum stay aligned.

Female hip red marrow is derived from the baseline hip red marrow mesh using
the exact same smooth morph field, then gently projected inside the female hip
envelope (zero envelope crossings, inside fraction ~1). Its topology is
baseline topology (open boundary edges = 0).

Sacrum and coccyx remain shared (body=None): scaling/deforming the sacrum moves
its pelvic/foraminal walls through the fixed cauda equina, sacral plexus and
sigmoid mesocolon meshes in this atlas, which measurably increased organ/nerve
crossings.

Run:
  blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
      --python tools/parts_female_pelvis.py
"""
import json
import os
import sys
import time

import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_common as pc  # noqa: E402
from parts_common import Parts, volume  # noqa: E402
import parts_zz_common as zz  # noqa: E402
import parts_relax as pr  # noqa: E402

HERE = pc.HERE
A = zz.Atlas()
P = Parts("zz_fem_pelvis", "parts_female_pelvis.py")

MESH = {}
BVH = {}
for n, raw in A.at.items():
    o = raw.by[n]
    if o.get("kind") != "mesh":
        continue
    try:
        v, f = raw.mesh(n)
        v = np.asarray(v, float)
        f = np.asarray(f, int)
        if len(f):
            MESH[n] = (v, f)
            BVH[n] = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
    except Exception:
        pass

# Map raw base -> packed system from last build's content dump if available
SYS_OF_KEY = {}
_cpath = os.path.join(HERE, "build-data", "content_after.json")
if os.path.exists(_cpath):
    for s in json.load(open(_cpath, encoding="utf-8"))["structures"]:
        SYS_OF_KEY[s["key"]] = s["system"]


def sys_of_raw(name):
    o = A.obj(name)
    b = (o.get("base") or name).lower()
    if b.endswith(" (female)"):
        b = b[:-9]
    b = b.replace(".l", "").replace(".r", "")
    return SYS_OF_KEY.get(b)


def mesh_bvh(mesh):
    return BVHTree.FromPolygons(np.asarray(mesh[0], float).tolist(), np.asarray(mesh[1], int).tolist(), all_triangles=True)


def gauss(p, c, s):
    return np.exp(-np.sum(((p - np.asarray(c)) / np.asarray(s)) ** 2, axis=1))


def hip_disp(p, wing_v, tub_v, ram_v):
    """Female pelvic morph field on left-side coordinates (mm)."""
    # Lateral iliac wing flare: outer ilium sheet sits at x~125-135, z~940-1005
    G_wing = gauss(p, [112.0, 22.0, 968.0], [32.0, 42.0, 36.0])
    # Posterior iliac flare around sciatic notch / greater sciatic foramen margin
    G_post = gauss(p, [98.0, 62.0, 935.0], [30.0, 26.0, 28.0])
    # Ischial tuberosities: intertuberous breadth (subpubic arch width)
    G_tub = gauss(p, [44.0, 48.0, 815.0], [22.0, 26.0, 20.0])
    # Inferior pubic ramus / pubic arch lateral flare (symphysis itself stays fixed)
    G_ram = gauss(p, [22.0, -30.0, 810.0], [14.0, 20.0, 15.0])
    # Anchors: acetabular socket, SI auricular surface, pubic symphysis
    G_acet = gauss(p, [84.7, 5.5, 863.5], [26.0, 26.0, 26.0])
    G_SI = gauss(p, [18.0, 58.0, 930.0], [22.0, 22.0, 24.0])
    G_sym = gauss(p, [7.0, -44.0, 832.0], [14.0, 18.0, 18.0])
    d = (np.outer(G_wing, wing_v) + np.outer(G_post, np.array(wing_v) * np.array([0.45, 0.4, 0.0]))
         + np.outer(G_tub, tub_v) + np.outer(G_ram, ram_v))
    damp = (1.0 - 0.95 * G_acet) * (1.0 - 0.80 * G_SI) * (1.0 - 0.95 * G_sym)
    return d * damp[:, None]


def hip_morph(side, params):
    wing_v, tub_v, ram_v = params
    v, f = MESH[f"Hip bone.{side}"]
    if side == "l":
        out = v + hip_disp(v, wing_v, tub_v, ram_v)
    else:
        pl = v * np.array([-1.0, 1.0, 1.0])
        out = (pl + hip_disp(pl, wing_v, tub_v, ram_v)) * np.array([-1.0, 1.0, 1.0])
    return out, f


SKIP_BONE = {"Hip bone.l", "Hip bone.r", "Sacrum", "Coccyx", "Red bone marrow of hip bone.l",
             "Red bone marrow of hip bone.r", "Red bone marrow of sacrum"}
NEIGH_BBOX = {n: (v.min(0), v.max(0)) for n, (v, f) in MESH.items()}


def cross_row(bnew, nv):
    row = {}
    for nb, (lo_n, hi_n) in NEIGH_BBOX.items():
        if nb in SKIP_BONE:
            continue
        if np.any(lo_n > nv.max(0) + 2) or np.any(hi_n < nv.min(0) - 2):
            continue
        c = len(bnew.overlap(BVH[nb]))
        if c:
            row[nb] = c
    return row


BASE_ROW = {s: cross_row(BVH[f"Hip bone.{s}"], MESH[f"Hip bone.{s}"][0]) for s in ("l", "r")}
SAC_BVH = BVH["Sacrum"]
BASE_SI = {s: len(BVH[f"Hip bone.{s}"].overlap(SAC_BVH)) for s in ("l", "r")}

# Candidate parameter sets ordered by stronger female widening first
CANDS = [
    ([18.0, -3.0, 1.0], [9.0, 0.0, 0.0], [6.5, -1.5, -0.5]),
    ([16.0, -3.0, 1.0], [8.0, 0.0, 0.0], [6.0, -1.5, -0.5]),
    ([14.0, -3.0, 0.5], [7.5, 0.0, 0.0], [5.5, -1.0, -0.5]),
    ([12.0, -3.0, 0.5], [6.5, 0.0, 0.0], [4.5, -1.0, 0.0]),
    ([10.0, -2.5, 0.5], [5.5, 0.0, 0.0], [4.0, -1.0, 0.0]),
]


def hard_gate(side, mesh):
    row = cross_row(mesh_bvh(mesh), mesh[0])
    brow = BASE_ROW[side]
    tot_old = sum(brow.values())
    tot_new = sum(row.values())
    if tot_new > tot_old:
        return False, f"total {tot_new} > baseline {tot_old}", row
    bad = []
    for nb in set(row) | set(brow):
        co, cn_v = brow.get(nb, 0), row.get(nb, 0)
        s = sys_of_raw(nb)
        if nb.startswith(("Femur", "Articular cartilage of head of femur", "Spermatic cord", "Cremaster")):
            lim = max(6, int(co * 1.15) + 2)
        elif s in ("Arterie", "Vene", "Nervi", "Ossa", "Organi"):
            lim = max(8, int(co * 1.15) + 5)
        else:
            continue
        if cn_v > lim:
            bad.append((nb, co, cn_v, lim))
    interpub = row.get("Interpubic disc", 0)
    if interpub > brow.get("Interpubic disc", 0) + 5:
        bad.append(("Interpubic disc", brow.get("Interpubic disc", 0), interpub, brow.get("Interpubic disc", 0) + 5))
    return (not bad), bad, row


def slice_outer_x(v, z):
    sel = v[np.abs(v[:, 2] - z) < 3.0]
    return float(sel[:, 0].max()) if len(sel) else None


def choose_hip(side):
    for idx, params in enumerate(CANDS):
        mesh = hip_morph(side, params)
        si_cross = len(mesh_bvh(mesh).overlap(SAC_BVH))
        ok, why, row = hard_gate(side, mesh)
        print(f"cand {idx} {side} params={params}: si_cross={si_cross} (baseline {BASE_SI[side]}) "
              f"ok={ok} tot={sum(row.values())} vs {sum(BASE_ROW[side].values())} "
              f"outer_x@980={slice_outer_x(mesh[0], 980):.1f} bad={str(why)[:180]}", flush=True)
        if ok and si_cross <= BASE_SI[side]:
            return params, mesh, row, si_cross
    raise RuntimeError(f"no hip morph passed hard gate without extra SI crossings for side {side}")


def marrow_from_baseline(side, params, bone_mesh):
    mv, mf = MESH[f"Red bone marrow of hip bone.{side}"]
    if side == "l":
        m0 = mv + hip_disp(mv, *params)
    else:
        pl = mv * np.array([-1.0, 1.0, 1.0])
        m0 = (pl + hip_disp(pl, *params)) * np.array([-1.0, 1.0, 1.0])
    hip_bvh = mesh_bvh(bone_mesh)
    base_env_cross = len(BVH[f"Red bone marrow of hip bone.{side}"].overlap(BVH[f"Hip bone.{side}"]))
    # Gentle projection inside hip envelope to clear cortical surface contacts
    hip_ob = pr.Ob(bone_mesh[0], bone_mesh[1], closed=True)
    vr, fr, _ = pr.relax(m0, mf, avoid=(), inside_env=[hip_ob], margin=0.8, rounds=35, disp_smooth=2, step_cap=0.5)
    # pick the cleaner of analytic morph vs relaxed interior
    best = None
    for label, cand in (("analytic", (m0, mf)), ("relaxed", (vr, fr))):
        v, f = cand
        b_mar = mesh_bvh((v, f))
        env_c = len(b_mar.overlap(hip_bvh))
        other_c = (len(b_mar.overlap(BVH["Sacrum"])) + len(b_mar.overlap(BVH["Femur.l"]))
                   + len(b_mar.overlap(BVH["Femur.r"])))
        sample = v[::max(1, len(v) // 800)]
        inf = float(inside_fraction(sample, bone_mesh))
        e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
        ue, cnt = np.unique(e, axis=0, return_counts=True)
        op = int((cnt == 1).sum())
        nonm = int((cnt > 2).sum())
        print(f"  marrow {side} {label}: open={op} nonm={nonm} env_cross={env_c} other_bone_cross={other_c} "
              f"inside={inf:.4f} vol={volume(v, f)/1000:.2f}cm3 (baseline env_cross={base_env_cross})", flush=True)
        score = (env_c + other_c, op)
        if op == 0 and env_c <= base_env_cross and other_c == 0 and inf >= 0.995:
            if best is None or score < best[0]:
                best = (score, (v, f), {"env_cross": env_c, "other_bone_cross": other_c, "inside_frac": round(inf, 5), "label": label, "nonmanifold_edges": nonm})
    if best is None:
        raise RuntimeError(f"no clean marrow derived for side {side}")
    return best[1], best[2]


def inside_fraction(pts, mesh):
    from mathutils import Vector
    b = mesh_bvh(mesh)
    ok = 0
    for p in pts:
        # inside test via ray casting on closed hip envelope
        loc, norm, idx, dist = b.ray_cast(Vector((float(p[0]), float(p[1]), float(p[2]))), Vector((1.0, 0.123, 0.071)), 500.0)
        cnt = 0
        o = np.array([float(p[0]), float(p[1]), float(p[2])])
        d = np.array([1.0, 0.123, 0.071])
        d = d / np.linalg.norm(d)
        origin = o.copy()
        for _ in range(64):
            loc, norm, idx, dist = b.ray_cast(Vector(origin), Vector(d), 1000.0)
            if loc is None:
                break
            cnt += 1
            origin = np.array(loc[:]) + d * 0.05
        if cnt % 2 == 1:
            ok += 1
    return ok / max(1, len(pts))


def main():
    t0 = time.time()
    hl = choose_hip("l")
    hr = choose_hip("r")
    chosen_l, (vl, fl), row_l, si_l = hl
    chosen_r, (vr, fr), row_r, si_r = hr
    cross_lr = len(mesh_bvh((vl, fl)).overlap(mesh_bvh((vr, fr))))
    assert cross_lr == 0, f"female hips cross each other: {cross_lr}"
    base_outer_980 = slice_outer_x(MESH["Hip bone.l"][0], 980)
    fem_outer_980 = slice_outer_x(vl, 980)
    print(f"chosen params L={chosen_l} R={chosen_r}; L-R crossings={cross_lr}; "
          f"hip max x L={vl[:, 0].max():.1f} (baseline 134.9), outer x@980 {fem_outer_980:.1f} (baseline {base_outer_980:.1f}), "
          f"SI crossings L/R={si_l}/{si_r} (baseline {BASE_SI['l']}/{BASE_SI['r']})", flush=True)

    desc_hip = ("Osso dell'anca del corpo femminile, formato da ileo, ischio e pube. Rispetto a quello maschile le ali "
                "iliache sono un po' più svasate verso l'esterno. Nella realtà il bacino femminile si distingue anche per "
                "l'apertura superiore più ampia e l'arcata pubica più larga, differenze che questo modello mostra solo in "
                "piccola parte. Modello schematico, adattato dall'osso maschile dell'atlante: non deriva da una scansione.")
    P.add("Hip bone", (vl, fl), "Hip bone.l", desc_hip, side="l", body="female", source="za",
          name_it="Osso dell'anca", name_la="Os coxae", system="Ossa", tissue="Bone")
    P.keep_order(vl, "Hip bone.l")
    P.add("Hip bone", (vr, fr), "Hip bone.r", desc_hip, side="r", body="female", source="za",
          name_it="Osso dell'anca", name_la="Os coxae", system="Ossa", tissue="Bone")
    P.keep_order(vr, "Hip bone.r")

    ml, minfo_l = marrow_from_baseline("l", chosen_l, (vl, fl))
    mr, minfo_r = marrow_from_baseline("r", chosen_r, (vr, fr))
    desc_m = ("Midollo osseo rosso contenuto nell'osso spugnoso di ileo, ischio e pube dell'anca femminile: sede "
              "dell'emopoiesi, cioè della produzione delle cellule del sangue.")
    for sd, mm in (("l", ml), ("r", mr)):
        P.add("Red bone marrow of hip bone", mm, f"Hip bone.{sd}", desc_m, side=sd, body="female",
              source="own", group="Red bone marrow",
              name_it="Midollo osseo rosso dell'osso dell'anca", name_la="Medulla ossium rubra ossis coxae",
              system="Ossa", tissue="Marrow")

    os.makedirs(P.out, exist_ok=True)
    summary = {
        "chosen_params_l": chosen_l, "chosen_params_r": chosen_r,
        "hip_l_vol_cm3": round(volume(vl, fl) / 1000.0, 2),
        "hip_r_vol_cm3": round(volume(vr, fr) / 1000.0, 2),
        "marrow_l_vol_cm3": round(volume(*ml) / 1000.0, 2),
        "marrow_r_vol_cm3": round(volume(*mr) / 1000.0, 2),
        "marrow_l_info": minfo_l, "marrow_r_info": minfo_r,
        "hip_l_max_x": float(vl[:, 0].max()), "hip_r_min_x": float(vr[:, 0].min()),
        "base_hip_l_max_x": float(MESH["Hip bone.l"][0][:, 0].max()),
        "outer_x_980_female": fem_outer_980, "outer_x_980_baseline": base_outer_980,
        "si_cross_l": si_l, "si_cross_r": si_r, "base_si_cross_l": BASE_SI["l"], "base_si_cross_r": BASE_SI["r"],
        "tot_cross_l_female": sum(row_l.values()), "tot_cross_r_female": sum(row_r.values()),
        "tot_cross_l_baseline": sum(BASE_ROW["l"].values()), "tot_cross_r_baseline": sum(BASE_ROW["r"].values()),
        "lr_crossings": cross_lr,
        "seconds": round(time.time() - t0, 1),
    }
    with open(os.path.join(HERE, "build-data", "fem_pelvis_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=2)
    print("fem pelvis summary:", summary, flush=True)
    P.write()


if __name__ == "__main__":
    main()

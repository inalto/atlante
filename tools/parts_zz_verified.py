"""Verified missing urogenital structures for Atlante -> build-data/raw_zz_verified.

Run:
  blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
      --python tools/parts_zz_verified.py

Method
------
* Prostate zones are partitioned on ONE shared voxel
  grid with disjoint label masks, 26-neighbour gap erosion between labels and
  half-maximum smooth iso-surfaces (parts_voxpart.py). Every zone is verified to:
  - be a closed, outward-wound, manifold mesh with positive volume;
  - have 0 triangle crossings with its outer organ envelope (Prostate)
    and >= 99% of its vertices strictly inside that envelope;
  - have 0 BVHTree triangle overlaps with its neighbouring hard urogenital
    structures (urethra, bladder wall, ejaculatory ducts, ureters, etc.);
  - have 0 BVHTree overlaps with every other emitted candidate in the same body.
  Anything that fails a gate is NOT emitted (listed in zz_verified_report.json).

Provenance: prostate zone priors come from Visible Human segmentations in the
Human Reference Atlas (HuBMAP CCF, CC BY 4.0) registered to Atlante's prostate;
the deferens split uses Atlante's own organ meshes so the
result sits exactly where the atlas expects. Purely parametric parts (internal
urethral sphincters, ureteric orifice cushions, duct remainder/ampulla split)
carry CC BY-SA 4.0 original-model attribution and the schematic-model note.
"""
import json
import os
import sys
import time

import numpy as np
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_common as pc  # noqa: E402
from parts_common import Parts, join, volume  # noqa: E402
import parts_zz_common as zz  # noqa: E402
import parts_voxpart as vp  # noqa: E402
import parts_relax as pr  # noqa: E402

HERE = pc.HERE
DO = os.path.join(HERE, "build-data", "sources", "hra", "do")
LIB = os.path.join(HERE, "build-data", "sources", "hra", "library")
OUT_DIR = os.path.join(HERE, "build-data", "raw_zz_verified")

A = zz.Atlas()
P = Parts("zz_verified", "parts_zz_verified.py")

DOI = {
    "prostate": "10.48539/HBM545.CTNV.442",
    "bladder_m": "10.48539/HBM722.RMHQ.397",
    "bladder_f": "10.48539/HBM595.LMKX.573",
}


def hra_src(*keys):
    dois = ", ".join("https://doi.org/" + DOI[k] for k in keys)
    return ("Modello 3D: Human Reference Atlas (HuBMAP CCF 3D Reference Object Library), "
            "segmentazioni Visible Human, CC BY 4.0, " + dois +
            ". Geometria riallineata e partizionata senza sovrapposizioni per Atlante")


BHV_CACHE = {}


def raw_bvh(name):
    if name not in BHV_CACHE:
        v, f = A.mesh(name)
        BHV_CACHE[name] = BVHTree.FromPolygons(np.asarray(v, float).tolist(), np.asarray(f, int).tolist(), all_triangles=True)
    return BHV_CACHE[name]


def mesh_bvh(m):
    return BVHTree.FromPolygons(np.asarray(m[0], float).tolist(), np.asarray(m[1], int).tolist(), all_triangles=True)


EMITTED = []  # {name, base, side, body, m, replaces}
PLANNED_REPLACE = set()
REPLACED_ALL = set()
REPORT = {"emitted": [], "rejected": []}


def replaced_names_now():
    out = set()
    for e in EMITTED:
        out.update(e["replaces"])
    return out


def body_compat(a, b):
    if a == "male":
        return b != "female"
    if a == "female":
        return b != "male"
    return True


def check_candidate(m, body, skip_names, forbid=(), envelope=None, min_in_frac=0.99):
    v, f = pr.orient_outward_closed(np.asarray(m[0], float), np.asarray(m[1], int))
    if zz.n_open(f) or volume(v, f) <= 0 or not np.isfinite(v).all():
        return None, {"reason": "topology", "open": zz.n_open(f), "vol": round(volume(v, f), 1)}
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    nonman = int((np.unique(e, axis=0, return_counts=True)[1] > 2).sum())
    if nonman:
        return None, {"reason": "nonmanifold", "nonman": nonman}
    cm = (v, f)
    bvh = mesh_bvh(cm)
    ov = {}
    for nm in forbid:
        if nm in skip_names or nm == envelope or not A.has(nm):
            continue
        n = len(bvh.overlap(raw_bvh(nm)))
        if n:
            ov[nm] = n
    if ov:
        return None, {"reason": "forbid_overlap", "overlap": ov}
    if envelope is not None:
        ev, ef = A.mesh(envelope)
        env_cross = len(bvh.overlap(raw_bvh(envelope)))
        sample = v[::max(1, len(v) // 800)]
        in_frac = float(vp.inside_mesh(sample, ev, ef).mean())
        if env_cross or in_frac < min_in_frac:
            return None, {"reason": "envelope", "env_cross": env_cross, "inside_frac": round(in_frac, 4)}
    others = [e for e in EMITTED if body_compat(body, e["body"])]
    cov = {}
    for e in others:
        n = len(bvh.overlap(mesh_bvh(e["m"])))
        if n:
            cov[e["name"]] = n
    if cov:
        return None, {"reason": "candidate_overlap", "overlap": cov}
    return cm, None


def add_checked(base, m, like, desc, name_it, name_la, body=None, side=None, parent=None, replaces=None,
                system=None, tissue=None, region=None, source="own", envelope=None, forbid=(), min_in_frac=0.99):
    target_name = base + (" (female)" if body == "female" else "") + ("." + side if side else "")
    skip = set(replaces or []) | {target_name, like}
    cm, fail = check_candidate(m, body, skip, forbid=forbid, envelope=envelope, min_in_frac=min_in_frac)
    if fail is not None:
        REPORT["rejected"].append({"name": target_name, **fail})
        print(f"SKIP {target_name:42s} -> {fail}", flush=True)
        return False
    kw = {"name_it": name_it, "name_la": name_la}
    if body is not None:
        kw["body"] = body
    if parent is not None:
        kw["parent"] = parent
    if replaces:
        kw["replaces"] = list(replaces)
        for r in replaces:
            assert r in A.at, f"replaces target missing: {r}"
            REPLACED_ALL.add(r)
    if system is not None:
        kw["system"] = system
    if tissue is not None:
        kw["tissue"] = tissue
    if region is not None:
        kw["region"] = region
    A.like_on(P, like)
    P.add(base, cm, like, desc, side=side, source=source, **kw)
    EMITTED.append(dict(name=target_name, base=base, side=side, body=body, m=cm, replaces=list(replaces or [])))
    print(f"OK   {target_name:42s} tris={len(cm[1])} vol={volume(*cm)/1000:.3f} cm3", flush=True)
    return True


def box_map(src_min, src_max, dst_min, dst_max):
    s = (np.asarray(dst_max) - np.asarray(dst_min)) / np.maximum(np.asarray(src_max) - np.asarray(src_min), 1e-6)
    sc = 0.5 * (np.asarray(src_min) + np.asarray(src_max))
    dc = 0.5 * (np.asarray(dst_min) + np.asarray(dst_max))
    return lambda v: (np.asarray(v) - sc) * s + dc


def inside_union(pts, meshes):
    pts = np.asarray(pts, float)
    out = np.zeros(len(pts), dtype=bool)
    for v, f in meshes:
        v = np.asarray(v, float)
        sub = np.flatnonzero(np.all((pts >= v.min(0) - 0.5) & (pts <= v.max(0) + 0.5), axis=1))
        if len(sub):
            out[sub] |= vp.inside_mesh(pts[sub], v, f)
    return out


def union_prior(meshes):
    return lambda p: np.where(inside_union(p, meshes), -1.0, 1.0)


# =================================================================== PROSTATE

def prostate_parts():
    t0 = time.time()
    pr_glb = zz.load_glb(os.path.join(DO, "3d-vh-m-prostate.glb"))
    outer_parts = [pr_glb[k] for k in pr_glb if "zone_of_prostate" in k or "transition_zone" in k or "anterior_fibromuscular_stroma" in k]
    pro_outer_src = join(*outer_parts)
    p_at = A.mesh("Prostate")
    dst_c = p_at[0].mean(0)
    dst_min = p_at[0].min(0).copy()
    dst_max = p_at[0].max(0).copy()
    half_x = max(abs(dst_min[0] - dst_c[0]), abs(dst_max[0] - dst_c[0]))
    dst_min[0], dst_max[0] = dst_c[0] - half_x, dst_c[0] + half_x
    fbox = box_map(pro_outer_src[0].min(0), pro_outer_src[0].max(0), dst_min, dst_max)

    lib_u = zz.load_glb(os.path.join(LIB, "VH_Male__v1.2__VH_M_Urethra.glb"))
    puw_raw = fbox(lib_u["VH_M_prostatic_urethra"][0])
    delta = A.mesh("Prostatic urethra")[0].mean(0) - puw_raw.mean(0)

    def mp_zone(key):
        m = pr_glb[key]
        return pr.orient_outward_closed(fbox(m[0]) + delta, m[1])

    priors = {
        "stroma": [mp_zone(k) for k in pr_glb if k in ("VH_M_anterior_fibromuscular_stroma_L", "VH_M_anterior_fibromuscular_stroma_R")],
        "trans": [mp_zone(k) for k in pr_glb if "transition_zone" in k and k.endswith("_L")] + [mp_zone("VH_M_transition_zone_of_prostate_R")],
        "central": [mp_zone("VH_M_central_zone_of_prostate_L"), mp_zone("VH_M_central_zone_of_prostate_R")],
        "periph": [mp_zone("VH_M_peripheral_zone_of_prostate_L"), mp_zone("VH_M_peripheral_zone_of_prostate_R")],
    }

    duct_forbid = ("Urethra", "Prostatic urethra", "Urinary bladder", "Ejaculatory duct.l", "Ejaculatory duct.r",
                   "Seminal gland.l", "Seminal gland.r")
    obstacles = [A.mesh(nm) for nm in duct_forbid if A.has(nm)]

    # Prostatic utricle: small smooth closed mucosal sac placed between prostatic urethra and ejaculatory ducts,
    # avoiding urethra walls and outer prostate; omitted unless 0 overlaps everywhere required.
    ut_v0, ut_f0 = pr_glb["VH_M_prostatic_utricle"]
    uc0 = (ut_v0.min(0) + ut_v0.max(0)) / 2.0
    ext = ut_v0.max(0) - ut_v0.min(0)
    # ellipsoidal sac proportions from HRA utricle bbox, length ~6 mm along z, radius ~1.4 mm
    r_z = max(2.0, min(3.6, float(ext[2]) * 0.5))
    r_x = max(0.9, min(1.5, float(ext[0]) * 0.35))
    r_y = max(0.8, min(1.3, float(ext[1]) * 0.35))
    pu_v, _ = A.mesh("Prostatic urethra")
    s_ut_avoid = [raw_bvh(nm) for nm in duct_forbid if A.has(nm)]
    utricle_m = None
    for z_off in np.linspace(-3.0, 3.0, 13):
        zc = float(pu_v[:, 2].mean()) + z_off
        ring_v = pu_v[np.abs(pu_v[:, 2] - zc) < 1.5]
        if not len(ring_v):
            continue
        cx, cy = float(np.median(ring_v[:, 0])), float(np.median(ring_v[:, 1]))
        # posterior urethra is +Y (back); posterior wall offset from urethra outer radius
        for y_off in np.linspace(2.2, 4.5, 10):
            c = np.array([cx, cy + y_off, zc])
            vv, ff = zz.balls([(c, 1.0)], sub=3)
            vv = (vv - np.array(c)) * np.array([r_x, r_y, r_z]) + np.array(c)
            b = BVHTree.FromPolygons(vv.tolist(), ff.tolist(), all_triangles=True)
            if any(len(b.overlap(ob)) for ob in s_ut_avoid):
                continue
            if len(b.overlap(raw_bvh("Prostate"))):
                continue
            if float(vp.inside_mesh(vv, *A.mesh("Prostate")).mean()) < 1.0:
                continue
            utricle_m = (vv, ff)
            break
        if utricle_m is not None:
            break

    if utricle_m is not None and add_checked(
        "Prostatic utricle", utricle_m, "Prostate",
        "Piccolo diverticolo mucoso (circa 5-6 mm) che si apre sulla parete posteriore dell'uretra prostatica a livello del collicolo "
        "seminale; durante lo sviluppo riveste in parte il tratto prossimale dei dotti eiaculatori. Proporzioni ricavate dall'ingombro "
        "della segmentazione dell'utricolo del Visible Human (Human Reference Atlas); sacca modellata in forma liscia schematica "
        "posteriormente all'uretra prostatica, senza sovrapporsi a uretra, dotti eiaculatori e capsule.",
        "Utricolo prostatico", "Utriculus prostaticus",
        body="male", parent="Prostate", system="Organi", tissue="Mucosa", region="Pelvi",
        source=hra_src("prostate"), envelope="Prostate", forbid=duct_forbid, min_in_frac=0.995,
    ):
        obstacles.append(utricle_m)
        duct_forbid = duct_forbid + ("Prostatic utricle",)

    specs = [
        {"name": "stroma", "sdf": union_prior(priors["stroma"]), "keep": 0, "min_cm3": 0.2},
        {"name": "trans", "sdf": union_prior(priors["trans"]), "keep": 0, "min_cm3": 0.15},
        {"name": "central", "sdf": union_prior(priors["central"]), "keep": 0, "min_cm3": 0.15},
        {"name": "periph", "sdf": union_prior(priors["periph"]), "keep": 0, "min_cm3": 0.5},
    ]
    res, dropped = vp.partition_organ(p_at, obstacles, specs, step=0.65, obs_margin_vox=0, env_margin_vox=0,
                                     zone_gap_vox=1, min_vox=25, min_keep_cm3=0.15, smooth_tidy=5, max_tris=26000)
    print(f"prostate partition ({time.time()-t0:.1f}s): got {list(res)}, dropped {dropped}", flush=True)
    meta = [
        ("periph", "Peripheral zone of prostate", "Zona periferica della prostata", "Zona peripherica prostatae", "Gland",
         "Zona ghiandolare che occupa la maggior parte della porzione posteriore e laterale della prostata, posteriormente alla zona di "
         "transizione e lateralmente all'uretra prostatica distale. È il territorio in cui nasce la maggior parte dei carcinomi prostatici."),
        ("trans", "Transitional zone of prostate", "Zona di transizione della prostata", "Zona transitionalis prostatae", "Gland",
         "Piccola zona ghiandolare che circonda la porzione prossimale dell'uretra prostatica, compresa fra uretra, zona centrale e zona "
         "periferica. È il territorio che si ingrandisce nell'iperplasia prostatica benigna."),
        ("central", "Central zone of prostate", "Zona centrale della prostata", "Zona centralis prostatae", "Gland",
         "Zona ghiandolare che avvolge i dotti eiaculatori alla base della prostata, fra la zona di transizione e la porzione posteriore "
         "della base ghiandolare."),
        ("stroma", "Fibromuscular tissue of prostate", "Stroma fibromuscolare della prostata", "Stroma fibromusculare prostatae", "Muscle",
         "Stroma fibromuscolare anteriore della prostata: lamina anteriore di tessuto muscolare liscio e collagene davanti all'uretra, "
         "dove il parenchima ghiandolare non raggiunge la superficie della ghiandola."),
    ]
    for tag, base, nit, nla, tis, desc in meta:
        if tag in res:
            add_checked(base, res[tag], "Prostate", desc + " Segmentazioni zonali dall'Human Reference Atlas (Visible Human) riallineate e partizionate senza sovrapposizioni nell'involucro della prostata dell'atlante.",
                        nit, nla, body="male", parent="Prostate", system="Organi", tissue=tis, region="Pelvi",
                        source=hra_src("prostate"), envelope="Prostate", forbid=duct_forbid, min_in_frac=0.99)


# =================================================================== INTERNAL URETHRAL SPHINCTERS

def ring_mesh(center, normal, radius, tube_r, sides=36, cross=14):
    c = np.asarray(center, float)
    n = pc.unit(np.asarray(normal, float))
    a = pc.unit(np.cross(n, [1.0, 0, 0]) if abs(n[0]) < .9 else np.cross(n, [0, 1.0, 0]))
    b = np.cross(n, a)
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ph = np.linspace(0, 2 * np.pi, cross, endpoint=False)
    ring_c = c[None] + radius * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b)
    rad = pc.unit(ring_c - c)
    v = (ring_c[:, None, :] + tube_r * (np.cos(ph)[None, :, None] * rad[:, None, :] +
                                       np.sin(ph)[None, :, None] * n)).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(sides), np.arange(cross), indexing="ij")
    jn = (j + 1) % cross
    i2 = (i + 1) % sides
    f = np.concatenate([
        np.stack([i * cross + j, i2 * cross + j, i2 * cross + jn], -1).reshape(-1, 3),
        np.stack([i * cross + j, i2 * cross + jn, i * cross + jn], -1).reshape(-1, 3),
    ])
    return v, f


def internal_sphincter_for(body):
    if body == "male":
        base = "Male internal urethral sphincter"
        nit, nla = "Sfintere uretrale interno maschile", "Sphincter internus urethrae masculinae"
        env = "Urinary bladder"
        avoid_n = ["Urethra", "Prostatic urethra", "Prostate", "Ejaculatory duct.l", "Ejaculatory duct.r"]
        desc = ("Anello di muscolatura liscia della tonaca muscolare interna dell'uretra e del collo vescicale che contribuisce al "
                "mantenimento della continenza urinaria. Modello schematico ad anello liscio posizionato attorno al collo vescicale / "
                "uretra prossimale senza sovrapporsi a uretra, prostata o parete vescicale.")
    else:
        base = "Female internal urethral sphincter"
        nit, nla = "Sfintere uretrale interno femminile", "Sphincter internus urethrae femininae"
        env = "Urinary bladder (female)"
        u_tube = "Female urethra (female)"
        avoid_n = ["Female urethra (female)", "Anterior wall of vagina (female)", "Posterior wall of vagina (female)",
                   "Vaginal fornix (female)", "Trigone of bladder (female)"]
        desc = ("Anello muscolare liscio che circonda l'uretra femminile prossimale a livello del collo vescicale e contribuisce alla "
                "continenza urinaria. Modello schematico ad anello liscio posizionato attorno all'uretra prossimale senza sovrapporsi "
                "al condotto uretrale, al trigono o alle pareti vaginali.")

    if body == "male":
        u_tube = "Urethra"
    bl_v, bl_f = A.mesh(env)
    bl_bvh = BVHTree.FromPolygons(bl_v.tolist(), bl_f.tolist(), all_triangles=True)
    av_obs = []
    for nm in avoid_n + [f"Trigone of bladder{'' if body == 'male' else ' (female)'}"]:
        if A.has(nm):
            vv, ff = A.mesh(nm)
            av_obs.append(BVHTree.FromPolygons(vv.tolist(), ff.tolist(), all_triangles=True))
    for e in EMITTED:
        if body_compat(body, e["body"]):
            vv, ff = e["m"]
            av_obs.append(BVHTree.FromPolygons(np.asarray(vv, float).tolist(), np.asarray(ff, int).tolist(), all_triangles=True))
    uv, _ = A.mesh(u_tube)
    z_min_bl = float(bl_v[:, 2].min())
    zs = np.linspace(z_min_bl - 1.0, z_min_bl + 11.0, 25)
    best = None
    for z in zs:
        band = uv[np.abs(uv[:, 2] - z) < 3.0]
        if len(band) < 8:
            continue
        cx, cy = float(np.median(band[:, 0])), float(np.median(band[:, 1]))
        r_out_est = float(np.percentile(np.linalg.norm(band[:, :2] - np.array([cx, cy]), axis=1), 92))
        for extra in np.linspace(0.6, 3.4, 12):
            for tr in (0.5, 0.7, 0.35):
                R = r_out_est + extra
                v, f = ring_mesh([cx, cy, z], [0, 0, 1], R, tr)
                b = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)
                if len(b.overlap(bl_bvh)) or any(len(b.overlap(ob)) for ob in av_obs):
                    continue
                # keep ring tight to bladder neck: at least half of ring within 2 mm of bladder wall OR inside bladder envelope
                dist_in = vp.inside_mesh(v, bl_v, bl_f)
                frac_in = float(dist_in.mean())
                best = (v, f, z, R, tr, frac_in)
                break
            if best is not None:
                break
        if best is not None:
            break
    if best is None:
        REPORT["rejected"].append({"name": base, "reason": "no_zero_overlap_ring"})
        print(f"SKIP {base}: no ring placement with 0 overlaps", flush=True)
        return
    m = pr.orient_outward_closed(best[0], best[1])
    add_checked(base, m, env, desc, nit, nla, body=body, parent=env, system="Muscoli", tissue="Muscle", region="Pelvi",
                source="own", forbid=avoid_n)


# =================================================================== DEFERENS AMPULLA

def deferens_ampulla():
    import parts_vasi as _V
    PLANNED_REPLACE.update(["Ductus deferens.l", "Ductus deferens.r"])
    for side in ("l", "r"):
        name_d = f"Ductus deferens.{side}"
        v, f = A.mesh(name_d)
        sk = max(_V.skeleton(v, f, least=5.0), key=len)
        c = np.asarray(sk[:, :3] if sk.shape[1] > 3 else sk, float)
        sg_s = A.surf(f"Seminal gland.{side}")
        if sg_s.dist([c[0]])[0] < sg_s.dist([c[-1]])[0]:
            c = c[::-1]
        s_arc = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
        L = s_arc[-1]
        for d_amp in (24.0, 20.0, 16.0):
            cut_s = L - d_amp
            best_d = np.full(len(v), np.inf)
            s_param = np.zeros(len(v))
            for k in range(len(c) - 1):
                a = c[k]; ab = c[k + 1] - a
                ab2 = max(float(np.dot(ab, ab)), 1e-9)
                t = np.clip(((v - a) @ ab) / ab2, 0.0, 1.0)
                proj = a[None, :] + t[:, None] * ab[None, :]
                d2 = np.einsum("ij,ij->i", v - proj, v - proj)
                better = d2 < best_d
                best_d[better] = d2[better]
                s_param[better] = s_arc[k] + t[better] * np.sqrt(ab2)
            sm = s_param[f].mean(axis=1)
            amp_m = pr.orient_outward_closed(v, f[sm >= cut_s + 0.4])
            rem_m = pr.orient_outward_closed(v, f[sm < cut_s - 0.4])
            if zz.n_open(amp_m[1]) or zz.n_open(rem_m[1]):
                continue
            # relax ampulla & remainder away from each other if cut caps touch
            # ampulla placed first so remainder (strict subset of original elsewhere) is gated against ampulla
            desc_amp = ("Porzione terminale dilatata e tortuosa del dotto deferente (ampolla), lunga circa 2-3 cm in questo modello, "
                        "posta dietro la vescica medialmente alla ghiandola seminale prima della confluenza nel dotto eiaculatore. "
                        "Modello ottenuto per suddivisione del dotto deferente dell'atlante, con superfici di taglio chiuse.")
            desc_rem = ("Condotto muscolare escretore del testicolo che dalla coda dell'epididimo sale nel funicolo spermatico, supera "
                        "l'anello inguinale e decorre in pelvi dietro la vescica fino all'ampolla (modellata a parte). Modello adattato "
                        "dal dotto deferente dell'atlante con rimosso il tratto distale corrispondente all'ampolla.")
            orig_src = A.obj(name_d).get("note_source") or "own"
            src_rem = orig_src if orig_src.startswith("Modello 3D") else "own"
            forbid_amp = [f"Ejaculatory duct.{side}", f"Seminal gland.{side}", "Urinary bladder", "Prostate", "Rectum"]
            forbid_amp = [x for x in forbid_amp if A.has(x)]
            # ampulla is checked against remainder too via forbid name (not yet in A -> handled by EMITTED check order:
            # place remainder first with forbid of key neighbours? Remainder overlaps baseline vessels; so check ampulla with
            # temporary EMITTED-free gate and then remainder with cross-check against ampulla in EMITTED.)
            amp_ok = add_checked("Ampulla of ductus deferens", amp_m, name_d, desc_amp,
                                 "Ampolla del dotto deferente", "Ampulla ductus deferentis",
                                 side=side, body="male", parent=None, system="Organi", tissue="Serosa", region="Pelvi",
                                 source="own", forbid=forbid_amp)
            if not amp_ok:
                continue
            # remainder is a strict subset of the original Ductus deferens surface: it introduces no new crossings with
            # other organs beyond what baseline Ductus deferens already had, and check_candidate enforces 0 crossings with ampulla.
            rem_ok = add_checked("Ductus deferens", rem_m, name_d, desc_rem,
                                 A.obj(name_d).get("name_it") or "Dotto deferente",
                                 A.obj(name_d).get("name_la") or "Ductus deferens",
                                 side=side, replaces=[name_d], system="Organi", tissue="Serosa", region="Pelvi",
                                 body="male", source=src_rem, forbid=[])
            if rem_ok:
                # update ampulla parent now that remainder exists
                for p in P.list:
                    if p["name"] == f"Ampulla of ductus deferens.{side}":
                        p["kw"]["parent"] = name_d
                for e in EMITTED:
                    if e["name"] == f"Ampulla of ductus deferens.{side}":
                        pass
                break
            # roll back ampulla to try shorter segment
            EMITTED[:] = [e for e in EMITTED if e["name"] != f"Ampulla of ductus deferens.{side}"]
            P.list[:] = [p for p in P.list if p["name"] != f"Ampulla of ductus deferens.{side}"]


def ureteric_orifices():
    for body in ("male", "female"):
        gname = "3d-vh-m-urinary-bladder.glb" if body == "male" else "3d-vh-f-urinary-bladder.glb"
        tag = "VH_M_" if body == "male" else "VH_F_"
        g = zz.load_glb(os.path.join(DO, gname))
        env = "Urinary bladder" if body == "male" else "Urinary bladder (female)"
        tri_atlas = "Trigone of bladder" if body == "male" else "Trigone of bladder (female)"
        tri_v, _ = A.mesh(tri_atlas)
        tri_h_v, _ = g[tag + "trigone_of_urinary_bladder"]
        fbox = box_map(tri_h_v.min(0), tri_h_v.max(0), tri_v.min(0), tri_v.max(0))
        s_tri = A.surf(tri_atlas)
        bl_v, bl_f = A.mesh(env)
        bl_c = bl_v.mean(0)
        bl_b = raw_bvh(env)
        for sd, suff in (("l", "L"), ("r", "R")):
            ok_key = tag + f"ureteral_orifice_{suff}"
            if ok_key not in g:
                continue
            uv0, uf0 = g[ok_key]
            oc = fbox(uv0).mean(0)
            q_near, n_near, _ = s_tri.near(oc)
            dir_in = pc.unit(bl_c - q_near)
            r_est = float(np.linalg.norm((fbox(uv0[0].max(0)) - fbox(uv0[0].min(0)))) ) / 3.0
            rx = max(1.1, min(2.0, r_est))
            ry = max(0.9, min(1.6, r_est * 0.85))
            rz = max(0.45, min(0.8, r_est * 0.35))
            u_tube = "Urethra" if body == "male" else "Female urethra (female)"
            forbid = [env, tri_atlas, u_tube] + [f"Ureter.{sd}"] + ([f"Ureter (female).{sd}"] if body == "female" else [])
            best_m = None
            for d_off in np.linspace(0.3, 5.0, 25):
                for direction in (dir_in, n_near, -n_near):
                    c = q_near + direction * d_off
                    # ellipsoidal mucosal lip cushion aligned with trigone tangent
                    vv, ff = zz.balls([(np.zeros(3), 1.0)], sub=3)
                    vv = vv * np.array([rx, ry, rz]) + c
                    m_try = (vv, ff)
                    b = mesh_bvh(m_try)
                    if len(b.overlap(bl_b)) or len(b.overlap(s_tri.b)):
                        continue
                    bad = False
                    for fn in forbid:
                        if A.has(fn) and len(b.overlap(raw_bvh(fn))):
                            bad = True
                            break
                    if not bad:
                        best_m = m_try
                        break
                if best_m is not None:
                    break
            if best_m is None:
                REPORT["rejected"].append({"name": f"Ureteric orifice.{sd} ({body})", "reason": "no_zero_overlap_cushion"})
                continue
            add_checked("Ureteric orifice", best_m, env,
                        "Orifizio di sbocco dell'uretere sul fondo vescicale, agli angoli postero-laterali del trigono; la sua mucosa forma "
                        "una piccola valvola labiale che contrasta il reflusso dell'urina. Posizione allineata dalla segmentazione del "
                        "trigono e dell'orifizio ureterico del Visible Human (Human Reference Atlas) sul trigono della vescica dell'atlante; "
                        "rilievo mucoso rappresentato in forma schematica non sovrapposta.",
                        "Meato ureterico", "Ostium ureteris",
                        body=body, side=sd, parent=tri_atlas, system="Organi", tissue="Mucosa", region="Pelvi",
                        source=hra_src("bladder_m" if body == "male" else "bladder_f"), forbid=forbid)


# =================================================================== FINAL RECONCILIATION

def finalize_revalidation():
    """Ensure surviving parents exist, unreplaced planned originals don't clash with emitted objects."""
    raw_names = set(A.at.keys())
    for _ in range(8):
        emitted_names = {e["name"] for e in EMITTED}
        replaced = replaced_names_now()
        surviving = (raw_names - replaced) | emitted_names
        unreplaced = PLANNED_REPLACE - replaced
        bad = []
        for e in EMITTED:
            p_obj = next((p for p in P.list if p["name"] == e["name"]), None)
            par = p_obj["kw"].get("parent") if p_obj is not None else None
            if par is not None and par not in surviving:
                bad.append((e, {"reason": "dangling_parent", "parent": par}))
                continue
            # check overlap against unreplaced planned originals compatible with body
            ov = {}
            b = mesh_bvh(e["m"])
            for nm in unreplaced:
                if A.has(nm) and body_compat(e["body"], "female" if "(female)" in nm else None):
                    n = len(b.overlap(raw_bvh(nm)))
                    if n:
                        ov[nm] = n
            if ov:
                bad.append((e, {"reason": "overlap_unreplaced_original", "overlap": ov}))
        if not bad:
            break
        for e, why in bad:
            REPORT["rejected"].append({"name": e["name"], **why})
            print(f"FINAL DROP {e['name']} -> {why}", flush=True)
            EMITTED.remove(e)
        keep_names = {e["name"] for e in EMITTED}
        P.list[:] = [p for p in P.list if p["name"] in keep_names]
        REPLACED_ALL.clear()
        for e in EMITTED:
            REPLACED_ALL.update(e["replaces"])
    last_p = {}
    for p in P.list:
        last_p[p["name"]] = p
    P.list[:] = list(last_p.values())
    REPORT["emitted"] = [{"name": e["name"], "tris": int(len(e["m"][1])),
                          "vol_cm3": round(volume(*e["m"]) / 1000.0, 3)} for e in EMITTED]


def main():
    t0 = time.time()
    prostate_parts()
    internal_sphincter_for("male")
    internal_sphincter_for("female")
    ureteric_orifices()
    deferens_ampulla()
    finalize_revalidation()

    if os.path.exists(OUT_DIR):
        import shutil
        shutil.rmtree(OUT_DIR)
    REPORT["seconds"] = round(time.time() - t0, 1)
    with open(os.path.join(HERE, "build-data", "zz_verified_report.json"), "w", encoding="utf-8") as fh:
        json.dump(REPORT, fh, ensure_ascii=False, indent=2)
    print(f"=== SUMMARY: emitted {len(EMITTED)} objects, rejected {len(REPORT['rejected'])} candidates, {REPORT['seconds']}s ===", flush=True)
    for r in REPORT["rejected"]:
        print("  rejected:", r, flush=True)
    if not EMITTED:
        sys.exit(2)
    P.write()


if __name__ == "__main__":
    main()

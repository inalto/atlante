"""Shared tools of the tools/parts_*.py scripts (one per body area).

Each script models the parts its area lacks and writes build-data/raw_<area>/
(contract: DESIGN.md section 5); the packer loads every build-data/raw_* folder.

    blender -b --factory-startup --python tools/parts_<area>.py -- [--only WORD]

Geometry sources: Z-Anatomy (build-data/raw, CC BY-SA 4.0), BodyParts3D
(build-data/sources/bp3d, CC BY 4.0) and shapes made here from published
anatomy. Nothing else is opened. Units mm; +X subject's left, -Y front, +Z up.
"""

import argparse
import json
import os
import sys
import time

import bmesh
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from model_original import (HERE, Raw, Surf, across, band, clip, compact, components, neighbours, smooth,  # noqa: E402,F401
                            spline, subdivide, union, unit, vnormals, volume, weld)

BP3D = os.path.join(HERE, "build-data", "sources", "bp3d", "obj", "isa_BP3D_4.0_obj_99")
SRC_OWN = "Modello 3D originale del progetto Atlante (tools/%s), costruito sulle strutture di Z-Anatomy. CC BY-SA 4.0"
SRC_BP3D = ("Modello 3D: BodyParts3D, © The Database Center for Life Science, CC BY 4.0 (file %s, %s). "
            "https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html")
SRC_ZA = "Modello 3D: Z-Anatomy, CC BY-SA 4.0, suddiviso e adattato dal progetto Atlante (tools/%s)"
NOTE_OWN = "Modello schematico ricostruito per Atlante: posizione e forma seguono l'anatomia tipica, non una scansione."


# ------------------------------------------------------------------ sources

def bp3d(*fjs):
    """Union of BodyParts3D files, mm, in BodyParts3D's own frame."""
    vs, fs, k = [], [], 0
    for fj in fjs:
        v, f = [], []
        with open(os.path.join(BP3D, fj + ".obj"), encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if line.startswith("v "):
                    v.append([float(x) for x in line.split()[1:4]])
                elif line.startswith("f "):
                    i = [int(t.split("/")[0]) - 1 for t in line.split()[1:]]
                    f += [[i[0], i[j], i[j + 1]] for j in range(1, len(i) - 1)]
        v, f = weld(np.array(v, float), np.array(f, int))
        v, f = compact(v, f)
        vs.append(v)
        fs.append(f + k)
        k += len(v)
    return np.concatenate(vs), np.concatenate(fs)


class Fit:
    """x -> s R x + t."""

    def __init__(self, s=1.0, R=None, t=(0, 0, 0)):
        self.s, self.R, self.t = float(s), np.eye(3) if R is None else np.array(R, float), np.array(t, float)

    def __call__(self, v):
        return self.s * np.asarray(v) @ self.R.T + self.t


def register(pairs, scale=True, rotate=True, rounds=60, start=None):
    """Places BodyParts3D in the Z-Anatomy frame. `pairs`: (BodyParts3D
    vertices, Z-Anatomy Surf) of structures both models have. Returns the
    Fit and the residuals in mm (median, 90th percentile), which the caller
    must judge: the shift differs from one body area to the next."""
    src = [np.asarray(v)[::max(1, len(v) // 1500)] for v, _ in pairs]
    fit = start or Fit(t=np.mean([s.v.mean(0) - np.asarray(v).mean(0) for v, s in pairs], 0))
    p = np.concatenate(src)
    for _ in range(rounds):
        q = np.concatenate([[s.near(x)[0] for x in fit(v)] for v, (_, s) in zip(src, pairs)])
        d = np.linalg.norm(fit(p) - q, axis=1)
        k = d <= np.percentile(d, 85)
        a, b = p[k], q[k]
        ca, cb = a.mean(0), b.mean(0)
        R, s = np.eye(3), 1.0
        if rotate:
            u, w, vt = np.linalg.svd((b - cb).T @ (a - ca))
            R = u @ np.diag([1, 1, np.sign(np.linalg.det(u @ vt))]) @ vt
        if scale:
            s = np.sum((b - cb) * ((a - ca) @ R.T)) / np.sum((a - ca) ** 2)
        new = Fit(s, R, cb - s * R @ ca)
        done = np.abs(new(p) - fit(p)).max() < 1e-3
        fit = new
        if done:
            break
    d = np.linalg.norm(fit(p) - q, axis=1)
    return fit, (round(float(np.median(d)), 2), round(float(np.percentile(d, 90)), 2))


# ------------------------------------------------------------------ shapes

def resample(points, n):
    p = np.asarray(points, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    u = np.linspace(0, s[-1], n)
    return np.stack([np.interp(u, s, p[:, k]) for k in range(p.shape[1])], 1)


def tube(points, radius, sides=12, step=None, flat=1.0, up=None, smooth_path=True):
    """Closed tube with rounded ends. `radius`: number or one value per input
    point. `flat` < 1 squeezes it across `up` (ribbon-like nerves, ducts)."""
    p = np.asarray(points, float)
    r = np.broadcast_to(np.asarray(radius, float), (len(p),))
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    step = step or max(float(r.mean()) * 1.2, 0.3)
    n = max(4, int(s[-1] / step) + 1)
    c = spline(p, n) if smooth_path else resample(p, n)
    r = np.interp(np.linspace(0, 1, n), s / s[-1], r)
    t = unit(np.gradient(c, axis=0))
    a = np.asarray(up, float) if up is not None else np.eye(3)[np.argmin(np.abs(t[0]))]
    a = unit(a - t[0] * (a @ t[0]))
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    rings = []
    for i in range(n):
        ref = np.asarray(up, float) if up is not None else a
        x = ref - t[i] * (ref @ t[i])
        a = unit(x) if np.linalg.norm(x) > 1e-3 else a
        b = np.cross(t[i], a)
        rings.append((c[i], a, b, r[i]))
    # Rounded caps: two extra shrinking rings and a pole at each end.
    k = [(.38, .92), (.71, .71), (.92, .38)]
    c0, a0, b0, r0 = rings[0]
    c1, a1, b1, r1 = rings[-1]
    first = [(c0 - t[0] * r0 * h, a0, b0, r0 * w) for h, w in reversed(k)]
    last = [(c1 + t[-1] * r1 * h, a1, b1, r1 * w) for h, w in k]
    rings = first + rings + last
    v = np.concatenate([[q + rr * (np.cos(g) * aa * flat + np.sin(g) * bb) for g in ang] for q, aa, bb, rr in rings])
    m = len(rings)
    i, j = np.meshgrid(np.arange(m - 1), np.arange(sides), indexing="ij")
    q0, q1 = i * sides + j, i * sides + (j + 1) % sides
    f = np.concatenate([np.stack([q0, q1, q1 + sides], -1).reshape(-1, 3), np.stack([q0, q1 + sides, q0 + sides], -1).reshape(-1, 3)])
    v = np.vstack([v, c0 - t[0] * r0, c1 + t[-1] * r1])
    j = np.arange(sides)
    e = (m - 1) * sides
    f = np.vstack([f, np.stack([np.full(sides, len(v) - 2), (j + 1) % sides, j], 1),
                   np.stack([np.full(sides, len(v) - 1), e + j, e + (j + 1) % sides], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def join(*meshes):
    """Several closed shells as one object (a tree of tubes, a row of beads)."""
    vs, fs, k = [], [], 0
    for v, f in meshes:
        vs.append(v)
        fs.append(np.asarray(f) + k)
        k += len(v)
    return np.concatenate(vs), np.concatenate(fs)


# Distance fields: functions of an (n, 3) array, negative inside.

def sd_ball(c, r):
    c = np.asarray(c, float)
    return lambda p: np.linalg.norm(p - c, axis=1) - r


def sd_ellipsoid(c, radii, axes=None):
    """`axes`: rows are the directions of the three radii."""
    c, r, A = np.asarray(c, float), np.asarray(radii, float), np.eye(3) if axes is None else unit(np.array(axes, float))

    def f(p):
        q = (p - c) @ A.T
        k0, k1 = np.linalg.norm(q / r, axis=1), np.linalg.norm(q / r ** 2, axis=1)
        return k0 * (k0 - 1) / np.maximum(k1, 1e-9)
    return f


def sd_tube(points, radius):
    """Polyline with a radius per point (rounded cones, approximate)."""
    p = np.asarray(points, float)
    r = np.broadcast_to(np.asarray(radius, float), (len(p),))

    def f(x):
        best = np.full(len(x), 1e9)
        for a, b, ra, rb in zip(p[:-1], p[1:], r[:-1], r[1:]):
            d = b - a
            t = np.clip((x - a) @ d / max(d @ d, 1e-12), 0, 1)
            best = np.minimum(best, np.linalg.norm(x - a - t[:, None] * d, axis=1) - (ra + (rb - ra) * t))
        return best
    return f


def sd_surf(s):
    """Signed distance to a closed Surf (sign from the nearest face)."""
    def f(p):
        out = np.empty(len(p))
        for i, x in enumerate(p):
            q, n, d = s.near(x)
            out[i] = d if np.dot(x - q, n) >= 0 else -d
        return out
    return f


def blend(k, *fs):
    """Smooth union; `k` = size of the fillet, mm."""
    def g(p):
        a = fs[0](p)
        for f in fs[1:]:
            b = f(p)
            h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
            a = b + (a - b) * h - k * h * (1 - h)
        return a
    return g


def minus(a, b):
    return lambda p: np.maximum(a(p), -b(p))


def both(a, b):
    return lambda p: np.maximum(a(p), b(p))


def isosurface(field, lo, hi, step, tidy=2):
    """Closed surface field = 0 (surface nets; the box must contain it)."""
    lo, hi = np.asarray(lo, float), np.asarray(hi, float)
    n = np.ceil((hi - lo) / step).astype(int) + 1
    if np.prod(n.astype(float)) > 12e6:
        raise ValueError("grid too fine: %s" % n)
    ax = [lo[k] + step * np.arange(n[k]) for k in range(3)]
    g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
    d = np.concatenate([field(c) for c in np.array_split(g, max(1, len(g) // 400000))]).reshape(n)
    for k in range(3):  # never open at the box
        s = [slice(None)] * 3
        for e in (0, -1):
            s[k] = e
            d[tuple(s)] = np.maximum(d[tuple(s)], 1e-3)
    ins = d < 0
    corners = np.array([[i, j, k] for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    cell = np.zeros(n - 1, int)
    for c in corners:
        cell += ins[tuple(slice(c[k], n[k] - 1 + c[k]) for k in range(3))]
    act = np.argwhere((cell > 0) & (cell < 8))
    if not len(act):
        raise ValueError("empty surface")
    idx = np.full(n - 1, -1)
    idx[tuple(act.T)] = np.arange(len(act))
    acc, cnt = np.zeros((len(act), 3)), np.zeros(len(act))
    for a in corners:
        for k in range(3):
            if a[k]:
                continue
            b = a.copy()
            b[k] = 1
            pa, pb = act + a, act + b
            da, db = d[tuple(pa.T)], d[tuple(pb.T)]
            x = (da < 0) != (db < 0)
            t = da[x] / (da[x] - db[x])
            acc[x] += pa[x] + t[:, None] * (b - a)
            cnt[x] += 1
    v = lo + step * acc / cnt[:, None]
    faces = []
    for k in range(3):
        u, w = (k + 1) % 3, (k + 2) % 3
        a = tuple(slice(0, n[i] - 1) if i == k else slice(None) for i in range(3))
        b = tuple(slice(1, n[i]) if i == k else slice(None) for i in range(3))
        e = np.argwhere(ins[a] != ins[b])
        e = e[(e[:, u] > 0) & (e[:, w] > 0) & (e[:, u] < n[u] - 1) & (e[:, w] < n[w] - 1)]
        eu, ew = np.eye(3, dtype=int)[u], np.eye(3, dtype=int)[w]
        q = [idx[tuple((e - o).T)] for o in (eu + ew, ew, 0 * eu, eu)]
        fl = ins[tuple(e.T)]
        q = np.stack(q, 1)
        q[~fl] = q[~fl][:, ::-1]
        faces += [q[:, [0, 1, 2]], q[:, [0, 2, 3]]]
    f = np.concatenate(faces)
    if tidy:
        v = smooth(smooth(v, f, tidy, .5), f, tidy, -.52)  # Taubin: no shrinking
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def sheet(v, f, thick):
    """Closed shell from an open surface; `thick`: number or per vertex. The
    given surface becomes the middle of the shell."""
    n = unit(smooth(vnormals(v, f), f, 2))
    h = np.broadcast_to(np.asarray(thick, float), (len(v),))[:, None] / 2
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    rim = e[cnt[inv.ravel()] == 1]
    k = len(v)
    side = np.concatenate([np.stack([rim[:, 1], rim[:, 0], rim[:, 0] + k], 1), np.stack([rim[:, 1], rim[:, 0] + k, rim[:, 1] + k], 1)])
    w, g = np.vstack([v + n * h, v - n * h]), np.vstack([f, f[:, ::-1] + k, side])
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])


def grid_faces(rows, cols, ring=False):
    """Triangles of a rows x cols vertex grid (`ring`: columns wrap around)."""
    i, j = np.meshgrid(np.arange(rows - 1), np.arange(cols if ring else cols - 1), indexing="ij")
    a, b = i * cols + j, i * cols + (j + 1) % cols
    return np.concatenate([np.stack([a, b, b + cols], -1).reshape(-1, 3), np.stack([a, b + cols, a + cols], -1).reshape(-1, 3)])


def patch(surf, field, lift=0.3, edge=2.0):
    """Open piece of `surf` where field(points, normals) > 0, lifted off it."""
    v, f = subdivide(surf.v, surf.f, edge)
    v, f, _ = clip(v, f, field(v, vnormals(v, f)))
    return v + unit(smooth(vnormals(v, f), f, 3)) * lift, f


# ------------------------------------------------------------------ mesh work

def _bm(v, f):
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass  # repeated face
    return bm


def _np(bm):
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.index_update()
    v = np.array([p.co[:] for p in bm.verts], float)
    f = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    return weld(v, f)


def cut(v, f, point, normal, cap=True):
    """Part on the side `normal` points to, closed on the cutting plane."""
    bm = _bm(v, f)
    r = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=Vector(point),
                               plane_no=Vector(normal), clear_inner=True, dist=1e-5)
    if cap:
        e = [x for x in r["geom_cut"] if isinstance(x, bmesh.types.BMEdge) and x.is_valid and x.is_boundary]
        if e:
            bmesh.ops.holes_fill(bm, edges=e, sides=0)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    w, g = _np(bm)
    return (w, g) if volume(w, g) > 0 or not cap else (w, g[:, ::-1])


def close(v, f):
    """Fills every hole and turns the faces outwards."""
    bm = _bm(v, f)
    bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    w, g = _np(bm)
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])


def pieces(v, f, min_verts=12):
    """Loose parts, largest first."""
    lab = components(len(v), f)[f[:, 0]]
    out = [compact(v, f[lab == k]) for k in np.unique(lab)]
    return sorted([p for p in out if len(p[0]) >= min_verts], key=lambda p: -len(p[0]))


def mirror(v, f):
    return v * [-1, 1, 1], f[:, ::-1]


# ------------------------------------------------------------------ export

class Parts:
    """Collects the parts of an area, checks and writes them."""

    def __init__(self, area, script):
        ap = argparse.ArgumentParser()
        ap.add_argument("--raw", default=os.path.join(HERE, "build-data", "raw"))
        ap.add_argument("--out", default=os.path.join(HERE, "build-data", "raw_" + area))
        ap.add_argument("--only", action="append", help="part-name fragment (repeatable), for quick trials")
        a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
        self.R, self.out, self.only, self.script = Raw(a.raw), a.out, a.only, script
        self.list = []

    def add(self, base, mesh, like, desc, side=None, source="own", both_sides=False, open_ok=False, **kw):
        """`base`: English name, singular, as in TA2.csv when it is there.
        `mesh`: (v, f) in mm or a function giving it. `like`: Z-Anatomy object
        whose collections (so: system) and regions it takes. `both_sides`:
        the mesh is the left one, the right one is its mirror image.
        `source`: "own", "za" or a BodyParts3D "FJnnnn, FMAnnnn" text.
        `kw`: name_it, name_la, group, parent, color, material, replaces
        (list; with `both_sides` use names ending in .l), and region, system,
        tissue, body (overrides); shares_of (see keep_order). body="female": the part is only in the female
        body, and its object is called "<base> (female)", so that it can share
        the base (hence card, names and description) with a male one."""
        if self.only and not any(w.lower() in base.lower() for w in self.only):
            return
        t = time.time()
        m = mesh() if callable(mesh) else mesh
        v, f = compact(*weld(np.asarray(m[0], float), np.asarray(m[1], int)))
        if both_sides:
            side = "l"
        self._put(base, v, f, like, desc, side, source, open_ok, dict(kw), time.time() - t)
        if both_sides:
            flip = lambda n: n[:-2] + ".r" if n.endswith(".l") else n  # noqa: E731
            kr = dict(kw)
            if "replaces" in kr:
                kr["replaces"] = [flip(n) for n in kr["replaces"]]
            if "parent" in kr:
                kr["parent"] = flip(kr["parent"])
            self._put(base, *mirror(v, f), flip(like), desc, "r", source, open_ok, kr, 0)

    def _put(self, base, v, f, like, desc, side, source, open_ok, kw, secs):
        e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
        cnt = np.unique(e, axis=0, return_counts=True)[1]
        area = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
        k = area > 1e-7
        info = {"triangles": int(k.sum()), "open_edges": int((cnt == 1).sum()), "nonmanifold_edges": int((cnt > 2).sum()),
                "volume_mm3": round(volume(v, f), 1), "min_mm": v.min(0).round(1).tolist(), "max_mm": v.max(0).round(1).tolist()}
        f = f[k]
        bad = not np.isfinite(v).all() or not len(f) or (not open_ok and (info["open_edges"] or info["volume_mm3"] <= 0))
        name = base + (" (female)" if kw.get("body") == "female" else "") + ("." + side if side else "")
        print("%s%-58s %5.1f s %s" % ("BAD  " if bad else "", name, secs, info), flush=True)
        self.list.append(dict(name=name, base=base, side=side, v=v, f=f, like=like, desc=desc, source=source, kw=kw, info=info, bad=bool(bad)))

    def keep_order(self, v, like):
        """Gives the last part added, a deformed copy of the object `like` of
        the main export, the vertices of that object in their own order: it
        then shows the same secondary tissue (cartilage on a bone). `v`: the
        moved vertices, in the order of `R.mesh(like)`, which sorts them."""
        o, v0 = self.R.by[like], np.asarray(self.R.mesh(like)[0], float)
        a, n = o["offset"], o["vcount"]
        raw = np.frombuffer(self.R.raw[a:a + n * 12], "<f4").reshape(-1, 3).astype(float) * 1000
        f = np.frombuffer(self.R.raw[a + n * 24:a + n * 24 + o["tcount"] * 12], "<u4").reshape(-1, 3).astype(int)
        at = np.array([int(np.argmin(((v0 - q) ** 2).sum(1))) for q in raw])
        assert np.abs(v0[at] - raw).max() < 0.01 and len(v) == len(v0), "%s: not the vertices of %s" % (self.list[-1]["name"], like)
        p = self.list[-1]
        p["v"], p["f"] = np.asarray(v, float)[at], f
        p["kw"]["shares_of"] = like

    def write(self):
        os.makedirs(self.out, exist_ok=True)
        objs, off = [], 0
        with open(os.path.join(self.out, "meshes.raw"), "wb") as fh:
            for p in self.list:
                like, kw = self.R.by[p["like"]], p["kw"]
                own = p["source"] == "own"
                src = {"own": SRC_OWN % self.script, "za": SRC_ZA % self.script}.get(p["source"])
                if src is None and p["source"].startswith("Modello 3D"):
                    src = p["source"]  # a whole attribution (hra.source)
                if src is None:
                    fj, fma = [x.strip() for x in p["source"].rsplit(",", 1)]
                    src = SRC_BP3D % (fj, fma)
                shares = kw.pop("shares_of", None)
                over = {k: kw.pop(k) for k in ("region", "system", "tissue", "body") if k in kw}
                over["desc_it"] = p["desc"] + (" " + NOTE_OWN if own else "")
                over["desc_source"] = src
                fh.write((p["v"] / 1000).astype("<f4").tobytes())
                fh.write(vnormals(p["v"], p["f"]).astype("<f4").tobytes())
                fh.write(p["f"].astype("<u4").tobytes())
                o = {"name": p["name"], "base": p["base"], "side": p["side"], "kind": "mesh", "collections": like["collections"],
                     "parent": None, "attach_of": None, "color": like.get("color"), "vcount": len(p["v"]), "tcount": len(p["f"]),
                     "offset": off, "definition": None, "material": like.get("material"), "regions": like.get("regions", []),
                     "note_it": over["desc_it"], "note_source": src, "set": over}
                o.update(kw)
                if shares:  # same vertices, in the same order, as this object of the main export
                    o.update(tissue=self.R.by[shares]["tissue"], materials=self.R.by[shares].get("materials"))
                objs.append(o)
                off += len(p["v"]) * 24 + len(p["f"]) * 12
        with open(os.path.join(self.out, "manifest.json"), "w", encoding="utf-8") as fh:
            json.dump({"units": "m", "axes": "blender", "objects": objs}, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(self.out, "validation.json"), "w", encoding="utf-8") as fh:
            json.dump([dict(name=p["name"], **p["info"]) for p in self.list], fh, ensure_ascii=False, indent=1)
        bad = [p["name"] for p in self.list if p["bad"]]
        print("wrote %d objects to %s" % (len(objs), self.out))
        if bad:
            print("FAILED CHECKS:", ", ".join(bad))
        sys.stdout.flush()
        os._exit(1 if bad else 0)

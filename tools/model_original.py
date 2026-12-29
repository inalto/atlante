"""Original Atlante models -> extra raw export (DESIGN.md section 5 contract).

    blender -b --factory-startup --python tools/model_original.py -- [--out build-data/raw_atlante] [--shots DIR]

Structures that Z-Anatomy and BodyParts3D do not have, modelled from scratch:
textbook anatomy (where a ligament attaches, which surfaces are covered by
cartilage, usual thickness) applied to the Z-Anatomy bones. The only geometry
read is build-data/raw (Z-Anatomy, CC BY-SA 4.0), so the result is an adapted
work under the same licence. No other 3D model is opened or used as reference.

Two methods:
* cartilage: a patch of the bone surface, subdivided, cut along a smooth
  border and thickened (thinner towards the border, never more than half of
  the joint space);
* ligament: a band lofted between two attachment lines snapped to the bones,
  kept outside every bone it runs along.

Units mm; +X subject's left, -Y anterior, +Z up. The left and right bones are
exact mirror images, so paired parts are modelled on the left and mirrored.
Every part is checked (closed, no degenerate faces, attachments on the bone,
share of vertices inside bone); a failed check stops the export.
"""

import argparse
import json
import math
import os
import sys
import time

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_hand  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
LIG = [0.7998, 1.0, 0.9749]
CART = [0.6235, 0.8, 0.8]
SOURCE = ("Modello 3D originale del progetto Atlante (tools/model_original.py), costruito sulle ossa "
          "di Z-Anatomy. CC BY-SA 4.0")
NOTE = "Modello schematico ricostruito per Atlante: posizione e forma seguono l'anatomia tipica, non una scansione."


class Raw:
    def __init__(self, root):
        with open(os.path.join(root, "manifest.json"), encoding="utf-8") as fh:
            self.by = {o["name"]: o for o in json.load(fh)["objects"]}
        self.raw = np.memmap(os.path.join(root, "meshes.raw"), dtype=np.uint8, mode="r")
        self.cache = {}

    def mesh(self, name):
        o = self.by[name]
        a, v, t = o["offset"], o["vcount"], o["tcount"]
        p = np.frombuffer(self.raw[a:a + v * 12], "<f4").reshape(-1, 3).astype(float) * 1000
        f = np.frombuffer(self.raw[a + v * 24:a + v * 24 + t * 12], "<u4").reshape(-1, 3).astype(int)
        return weld(p, f)

    def surf(self, name):
        if name not in self.cache:
            self.cache[name] = Surf(*self.mesh(name))
        return self.cache[name]


def weld(p, f):
    _, first, inv = np.unique(np.round(p, 4), axis=0, return_index=True, return_inverse=True)
    f = inv.ravel()[f]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    return p[first], f


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def vnormals(v, f):
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    return unit(n)


def volume(v, f):
    return float(np.einsum("ij,ij->i", v[f[:, 0]], np.cross(v[f[:, 1]], v[f[:, 2]])).sum() / 6)


RAYS = [Vector(d).normalized() for d in ((1, .13, .07), (-.11, 1, .17), (.09, -.19, 1))]


class Surf:
    """A bone: triangles, nearest-point queries and an inside test."""

    def __init__(self, v, f):
        if volume(v, f) < 0:
            f = f[:, ::-1]
        self.v, self.f = v, f
        self.b = BVHTree.FromPolygons(v.tolist(), f.tolist())

    def near(self, p):
        h = self.b.find_nearest(Vector(p))
        return np.array(h[0]), np.array(h[1]), h[3]

    def dist(self, pts):
        return np.array([self.b.find_nearest(Vector(p))[3] for p in pts])

    def inside(self, p):
        """Behind the nearest face and enclosed (majority of three rays):
        the skull bones are not closed, so ray parity alone is unreliable."""
        q, qn, _ = self.near(p)
        if np.dot(np.asarray(p) - q, qn) >= 0:
            return False
        votes = 0
        for d in RAYS:
            q, n = Vector(p), 0
            while n < 60:
                h = self.b.ray_cast(q, d)
                if h[0] is None:
                    break
                n += 1
                q = h[0] + d * 1e-4
            votes += n & 1
        return votes >= 2


def union(*surfs):
    v, f, k = [], [], 0
    for s in surfs:
        v.append(s.v)
        f.append(s.f + k)
        k += len(s.v)
    u = Surf.__new__(Surf)
    u.v, u.f = np.concatenate(v), np.concatenate(f)
    u.b = BVHTree.FromPolygons(u.v.tolist(), u.f.tolist())
    return u


# ------------------------------------------------------------------ cartilage

def subdivide(v, f, edge):
    """Splits every edge longer than `edge` at its midpoint (shared by both
    triangles, so no cracks) until none is left; short edges stay."""
    for _ in range(12):
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        u, inv = np.unique(np.sort(e, 1), axis=0, return_inverse=True)
        long = np.linalg.norm(v[u[:, 0]] - v[u[:, 1]], axis=1) > edge
        if not long.any():
            break
        mid = np.where(long, np.cumsum(long) - 1 + len(v), -1)
        v = np.concatenate([v, (v[u[long, 0]] + v[u[long, 1]]) / 2])
        m = mid[inv.ravel()].reshape(3, -1).T  # midpoints of edges 01, 12, 20
        cnt = (m >= 0).sum(1)
        out = [f[cnt == 0]]
        t, q = f[cnt == 3], m[cnt == 3]
        out += [np.stack(x, 1) for x in ((t[:, 0], q[:, 0], q[:, 2]), (q[:, 0], t[:, 1], q[:, 1]),
                                         (q[:, 2], q[:, 1], t[:, 2]), (q[:, 0], q[:, 1], q[:, 2]))]
        for r in range(3):
            o = [r, (r + 1) % 3, (r + 2) % 3]
            k = (cnt == 1) & (m[:, r] >= 0)
            t, q = f[k][:, o], m[k, r]
            out += [np.stack((t[:, 0], q, t[:, 2]), 1), np.stack((q, t[:, 1], t[:, 2]), 1)]
            k = (cnt == 2) & (m[:, (r + 2) % 3] < 0)  # edges r and r+1 are split
            t, x, y = f[k][:, o], m[k, r], m[k, (r + 1) % 3]
            out += [np.stack((x, t[:, 1], y), 1), np.stack((t[:, 0], x, y), 1), np.stack((t[:, 0], y, t[:, 2]), 1)]
        f = np.concatenate(out)
    return v, f


def neighbours(n, f):
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    a = np.concatenate([e[:, 0], e[:, 1]])
    b = np.concatenate([e[:, 1], e[:, 0]])
    return a, b, np.maximum(np.bincount(a, minlength=n), 1)


def smooth(x, f, rounds, lam=0.5, fixed=None):
    a, b, deg = neighbours(len(x), f)
    x = x.copy()
    for _ in range(rounds):
        if x.ndim == 1:
            m = np.bincount(a, x[b], len(x)) / deg
        else:
            m = np.stack([np.bincount(a, x[b, k], len(x)) for k in range(x.shape[1])], 1) / deg[:, None]
        y = x + lam * (m - x)
        if fixed is not None:
            y[fixed] = x[fixed]
        x = y
    return x


def components(n, f):
    lab = np.arange(n)
    while True:
        m = lab[f].min(1)
        new = lab.copy()
        for k in range(3):
            np.minimum.at(new, f[:, k], m)
        new = new[new]
        if (new == lab).all():
            return lab
        lab = new


def clip(v, f, s):
    """Keeps the part of the surface with s > 0, cutting triangles on s = 0."""
    s = np.where(np.abs(s) < 1e-3, 1e-3, s)
    verts, vals, cut, out = list(v), list(s), {}, []

    def mid(i, j):
        k = (min(i, j), max(i, j))
        if k not in cut:
            t = s[k[0]] / (s[k[0]] - s[k[1]])
            t = min(max(t, .02), .98)
            cut[k] = len(verts)
            verts.append(v[k[0]] + t * (v[k[1]] - v[k[0]]))
            vals.append(0.0)
        return cut[k]

    for t in f:
        pos = [s[i] > 0 for i in t]
        if all(pos):
            out.append(tuple(t))
        elif any(pos):
            r = pos.index(True) if sum(pos) == 1 else (pos.index(False) + 1) % 3
            a, b, c = t[r], t[(r + 1) % 3], t[(r + 2) % 3]
            if sum(pos) == 1:
                out.append((a, mid(a, b), mid(a, c)))
            else:
                x, y = mid(b, c), mid(a, c)
                out += [(a, b, x), (a, x, y)]
    return compact(np.array(verts), np.array(out), np.array(vals))


def compact(v, f, *arrs):
    used, inv = np.unique(f.ravel(), return_inverse=True)
    return (v[used], inv.reshape(-1, 3)) + tuple(a[used] for a in arrs)


def cartilage(bone, field, thick, opposite=None, box=None, min_area=40.0, edge=1.7, border=3.0):
    """Shell on the part of `bone` where field(points, normals) > 0 (mm inside the border)."""
    v, f = bone.v, bone.f
    if box is not None:
        c = v[f]
        keep = ((c.max(1) > box[0]) & (c.min(1) < box[1])).all(1)
        v, f = compact(v, f[keep])
    v, f = subdivide(v, f, edge)
    n = smooth(vnormals(v, f), f, 4)
    n = unit(n)
    s = smooth(field(v, n), f, 12)
    v, f, s = clip(v, f, s)
    # Drop stray islands.
    lab = components(len(v), f)
    area = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
    per = np.bincount(lab[f[:, 0]], area, len(v))
    f = f[per[lab[f[:, 0]]] >= min_area]
    v, f, s = compact(v, f, s)
    n = unit(smooth(vnormals(v, f), f, 3))
    x = np.clip(s / border, 0, 1)
    t = thick * np.sqrt(x * (2 - x))
    if opposite is not None:
        gap = opposite.dist(v)
        t = np.minimum(t, np.maximum(gap * 0.48, 0.25) * np.sqrt(x * (2 - x)))
    t = smooth(t, f, 3)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    rim_e = e[cnt[inv.ravel()] == 1]
    rim = np.unique(rim_e)
    t[rim] = 0.12
    outer = v + n * t[:, None]
    outer = smooth(outer, f, 5, fixed=rim)
    # Smoothing must not sink the surface into the bone's facets.
    lift = np.maximum(0.12, 0.6 * t)
    for i, p in enumerate(outer):
        q, qn, d = bone.near(p)
        sd = d if np.dot(p - q, qn) >= 0 else -d
        if sd < lift[i]:
            outer[i] = p + n[i] * (lift[i] - sd)
    inner = v - n * 0.25
    k = len(v)
    side = np.concatenate([np.stack([rim_e[:, 1], rim_e[:, 0], rim_e[:, 0] + k], 1),
                           np.stack([rim_e[:, 1], rim_e[:, 0] + k, rim_e[:, 1] + k], 1)])
    return np.concatenate([outer, inner]), np.concatenate([f, f[:, ::-1] + k, side]), {
        "area_mm2": round(float(per[per >= min_area].sum())), "max_thickness_mm": round(float(t.max()), 2)}


def sphere_fit(p):
    a = np.c_[2 * p, np.ones(len(p))]
    x = np.linalg.lstsq(a, (p ** 2).sum(1), rcond=None)[0]
    return x[:3], math.sqrt(x[3] + x[:3] @ x[:3])


def fit_head(surf, seed, reach):
    """Sphere through the articular head around `seed` (robust refit)."""
    p = surf.v[np.linalg.norm(surf.v - seed, axis=1) < reach]
    for _ in range(12):
        c, r = sphere_fit(p)
        d = np.abs(np.linalg.norm(p - c, axis=1) - r)
        q = p[d < max(1.0, np.percentile(d, 85))]
        if len(q) == len(p) or len(q) < 25:
            break
        p = q
    return c, r


def rotated(surf, centre, axis, deg):
    a = math.radians(deg)
    k = unit(np.array(axis, float))
    p = surf.v - centre
    p = p * math.cos(a) + np.cross(k, p) * math.sin(a) + np.outer(p @ k, k) * (1 - math.cos(a))
    return Surf(p + centre, surf.f)


# ------------------------------------------------------------------ ligaments

def spline(points, n):
    """Centripetal-free Catmull-Rom through `points`, resampled evenly."""
    p = np.array(points, float)
    if len(p) == 2:
        return p[0] + np.linspace(0, 1, n)[:, None] * (p[1] - p[0])
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    out = []
    for i in range(1, len(q) - 2):
        for t in np.linspace(0, 1, 24, endpoint=False):
            a, b, c, d = q[i - 1:i + 3]
            out.append(.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3))
    out = np.array(out + [p[-1]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(out, axis=0), axis=1))]
    u = np.linspace(0, s[-1], n)
    return np.stack([np.interp(u, s, out[:, k]) for k in range(3)], 1)


def band(rails, thick, bones, ends, outward, rows=36, cols=17, clearance=0.15, snap=(True, True)):
    """Band whose cross lines are the rows of `rails` (each a list of points
    across the width, first = one attachment, last = the other).

    ends: the two bones it attaches to; outward: rough direction of its free
    face; bones: everything it must stay out of."""
    lines = []
    for i, r in enumerate(rails):
        line = spline(r, cols)
        if (i == 0 and snap[0]) or (i == len(rails) - 1 and snap[1]):
            line = np.array([ends[0 if i == 0 else 1].near(p)[0] for p in line])
            line[1:-1] = (line[:-2] + 2 * line[1:-1] + line[2:]) / 4
            line = np.array([ends[0 if i == 0 else 1].near(p)[0] for p in line])
        lines.append(line)
    lines = np.array(lines)
    mid = np.stack([spline(lines[:, c], rows) for c in range(cols)], 1)  # rows x cols x 3
    s = np.linspace(-1, 1, cols)
    half = thick / 2 * np.maximum(1 - np.abs(s) ** 3, 0) ** .5
    half = np.maximum(half, 0.12)
    u = np.linspace(0, 1, rows)
    flare = 1 + 0.35 * (np.exp(-u / .06) + np.exp(-(1 - u) / .06))

    def frame(m):
        du = np.gradient(m, axis=0)
        dv = np.gradient(m, axis=1)
        # One sign for the whole band: on a ring the sides face away from `outward`.
        n = unit(np.cross(du, dv))
        return -n if (n * outward).sum() < 0 else n

    free = np.ones(rows, bool)
    free[:2] = free[-2:] = False
    for _ in range(14):
        n = frame(mid)
        for i in np.nonzero(free)[0]:
            for j in range(cols):
                p = mid[i, j]
                need = half[j] * flare[i] + clearance
                for b in bones:
                    q, qn, d = b.near(p)
                    if d > need + 4 and not (d < 12 and b.inside(p)):
                        continue
                    out = not b.inside(p)
                    if out and d >= need:
                        continue
                    g = unit(p - q) if out and d > 1e-6 else (unit(q - p) if d > 1e-6 else qn)
                    p = q + g * need
                mid[i, j] = p
        m = mid.copy()
        m[1:-1] += .35 * ((mid[:-2] + mid[2:]) / 2 - mid[1:-1])
        m[:, 1:-1] += .25 * ((m[:, :-2] + m[:, 2:]) / 2 - m[:, 1:-1])
        m[~free] = mid[~free]
        mid = m
    n = frame(mid)
    h = (half[None, :] * flare[:, None])[..., None]
    top, bot = mid + n * h, mid - n * h
    ring = np.concatenate([top, bot[:, ::-1]], 1)  # rows x 2cols
    k = 2 * cols
    v = ring.reshape(-1, 3)
    f = []
    for i in range(rows - 1):
        for j in range(k):
            a, b = i * k + j, i * k + (j + 1) % k
            f += [(a, b, b + k), (a, b + k, a + k)]
    for base, flip in ((0, False), ((rows - 1) * k, True)):
        for j in range(cols - 1):
            a, b, c, d = base + j, base + j + 1, base + k - 2 - j, base + k - 1 - j
            for t in ((a, d, c), (a, c, b)):
                f.append(t[::-1] if flip else t)
    f = np.array(f)
    if volume(v, f) < 0:
        f = f[:, ::-1]
    # Largest angle between neighbouring cells of the mid surface (a fold is > 90).
    raw_n = unit(np.cross(mid[1:, :-1] - mid[:-1, :-1], mid[:-1, 1:] - mid[:-1, :-1]))
    turn = min((raw_n[1:] * raw_n[:-1]).sum(-1).min(), (raw_n[:, 1:] * raw_n[:, :-1]).sum(-1).min())
    fold = math.degrees(math.acos(max(-1.0, min(1.0, float(turn)))))
    # Free ends (snap off) are not attachments.
    att = [float(np.max(ends[e].dist(mid[r]))) if snap[e] else 0.0 for e, r in ((0, 0), (1, -1))]
    length = float(np.linalg.norm(np.diff(mid[:, cols // 2], axis=0), axis=1).sum())
    return v, f, {"attach_max_mm": [round(a, 2) for a in att], "length_mm": round(length, 1), "fold_deg": round(fold)}


# ------------------------------------------------------------------ the parts

def across(c, w, d):
    c, d = np.array(c, float), unit(np.array(d, float))
    return [c - d * w / 2, c, c + d * w / 2]


def build(R, only=None):
    S = R.surf
    occ, atl, axi = S("Occipital bone"), S("Atlas (C1)"), S("Axis (C2)")
    cc = [occ, atl, axi]
    out = []

    def add(name, mesh, like, desc, side=None, color=LIG, keepout=(), **names):
        if only and not any(w in name.lower() for w in only):
            return
        t0 = time.time()
        mesh = mesh()
        print("%5.1f s  %s" % (time.time() - t0, name), flush=True)
        out.append(dict(name=name, mesh=mesh, like=like, desc=desc, side=side, color=color, keepout=keepout, names=names))

    X, Y, Z = np.eye(3)
    PLL = "Posterior longitudinal ligament"
    # Behind the dens, from one lateral mass of the atlas to the other.
    add("Transverse ligament of atlas",
        lambda: band([across((8.6, 9.5, 1541), 5.5, Z), across((6.6, 14.2, 1541.6), 6, Z), across((0, 16.0, 1542), 8, Z),
              across((-6.6, 14.2, 1541.6), 6, Z), across((-8.6, 9.5, 1541), 5.5, Z)],
             2.0, [axi, atl], (atl, atl), Y), PLL,
        "Robusta banda tesa fra le due masse laterali dell'atlante, dietro il dente dell'epistrofeo. Tiene il dente "
        "contro l'arco anteriore durante la rotazione e la flessione del capo e protegge il midollo spinale. "
        "È la parte orizzontale del legamento crociato.")
    add("Alar ligaments",
        lambda: band([across((3.9, 11.0, 1549.6), 4.6, (0, .4, 1)), across((6.55, 11.6, 1553.1), 4.6, (0, .3, 1)),
              across((9.2, 11.0, 1556), 5, (0, .3, 1))],
             2.6, cc, (axi, occ), Y, rows=22), PLL,
        "Va dal lato della punta del dente dell'epistrofeo alla faccia mediale del condilo occipitale. "
        "Il legamento di un lato frena la rotazione del capo verso il lato opposto; insieme limitano anche "
        "l'inclinazione laterale.", side="l")
    add("Apical ligament of dens",
        lambda: band([across((0, 10, 1553), 2.4, X), across((0, 9.9, 1558), 2, X), across((0, 8.6, 1563), 3, X)],
             1.3, cc, (axi, occ), Y, rows=18, cols=9), PLL,
        "Sottile cordoncino dalla punta del dente dell'epistrofeo al margine anteriore del grande forame "
        "occipitale. Contribuisce poco alla stabilità: è un residuo della notocorda.")
    add("Tectorial membrane of cervical vertebral column",
        lambda: band([across((0, 16.5, 1521), 13, X), across((0, 17.6, 1531), 14, X), across((0, 19.2, 1542), 15, X),
              across((0, 17.0, 1553), 17, X), across((0, 11.6, 1562.5), 19, X), across((0, 6.0, 1571), 20, X)],
             1.2, cc, (axi, occ), Y, rows=44, cols=21), PLL,
        "Continuazione verso l'alto del legamento longitudinale posteriore: dal corpo dell'epistrofeo sale dietro il "
        "legamento trasverso ed entra nel cranio, fissandosi al clivo. Limita la flessione del capo.")
    add("Anterior atlanto-occipital membrane",
        lambda: band([across((0, .8, 1546.5), 20, X), across((0, .8, 1553), 20, X), across((0, 3.2, 1562.5), 18, X)],
             1.1, cc, (atl, occ), -Y, rows=24, cols=21), "Anterior longitudinal ligament",
        "Lamina fibrosa fra il margine superiore dell'arco anteriore dell'atlante e il margine anteriore del grande "
        "forame occipitale. Limita l'estensione del capo.")
    arch = [(-15, 31, 1545), (-9, 36, 1545), (0, 40, 1545), (9, 36, 1545), (15, 31, 1545)]
    rim = [(-15, 34, 1558), (-9, 42, 1558), (0, 48.5, 1558), (9, 42, 1558), (15, 34, 1558)]
    add("Posterior atlanto-occipital membrane",
        lambda: band([arch, [(np.array(a) + b) / 2 for a, b in zip(np.array(arch, float), np.array(rim, float))], rim],
             0.9, cc, (atl, occ), Y, rows=20, cols=33), PLL,
        "Ampia lamina sottile fra l'arco posteriore dell'atlante e il margine posteriore del grande forame "
        "occipitale. Limita la flessione del capo; ai lati lascia passare l'arteria vertebrale e il primo nervo cervicale.")

    fem, tib, pat = S("Femur.l"), S("Tibia.l"), S("Patella.l")
    fib, tal, hip = S("Fibula.l"), S("Talus.l"), S("Hip bone.l")
    hum, sca = S("Humerus.l"), S("Scapula.l")
    FCL = "Fibular collateral ligament.l"
    add("Anterolateral ligament of knee",
        lambda: band([across((116, 38, 459), 5, (0, 1, -.3)), across((118, 29, 440), 7, (0, 1, -.2)),
              across((112, 20, 423), 10, (0, 1, 0))],
             1.4, [fem, tib], (fem, tib), X, rows=30), FCL,
        "Dall'epicondilo laterale del femore scende in avanti fino alla tibia, a metà fra il tubercolo di Gerdy e la "
        "testa della fibula. Aiuta il crociato anteriore a frenare la rotazione interna della tibia. "
        "È sottile e non sempre ben distinguibile dalla capsula.", side="l")
    add("Medial patellofemoral ligament",
        lambda: band([across((36, 36, 460), 8, (0, .3, 1)), across((36, 20, 460), 11, (0, .2, 1)),
              across((48, 4, 458), 14, (0, 0, 1)), across((65, -5, 454), 17, (0, 0, 1))],
             1.2, [fem, pat], (fem, pat), -X, rows=36), FCL,
        "Dal femore, fra l'epicondilo mediale e il tubercolo adduttorio, al margine mediale superiore della rotula. "
        "È il principale freno allo spostamento laterale della rotula nei primi gradi di flessione; si lesiona quasi "
        "sempre nella lussazione della rotula.", side="l")
    add("Anterior tibiotalar ligament",
        lambda: band([across((54, 25, 78), 6, (0, .64, -.77)), across((54, 19, 73), 6.5, (0, .64, -.77)), across((58, 13, 68), 7, (0, .64, -.77))],
             1.6, [tib, tal], (tib, tal), -X, rows=22), "Tibiocalcaneal ligament.l",
        "Parte anteriore del legamento deltoideo: dal margine anteriore del malleolo mediale al collo dell'astragalo. "
        "Limita la flessione plantare e l'eversione della caviglia.", side="l")

    # ---- cartilage
    def cart(name, mesh, like, desc):
        add(name, mesh, like, desc, side="l", color=CART)

    lab = R.mesh("Acetabular labrum.l")[0]
    c, r = fit_head(fem, lab.mean(0) + np.array([-4, 0, 0]), 27)
    lig = R.mesh("Ligament of head of femur.l")[0]
    fovea = lig[np.argmin(np.abs(np.linalg.norm(lig - c, axis=1) - r))]
    shaft = fem.v[(np.abs(fem.v[:, 2] - (c[2] - 45)) < 12)].mean(0)
    neck = unit(shaft + np.array([0, 0, 22]) - c)

    def head_field(p, n):
        d = p - c
        ang = np.arccos(np.clip(unit(d) @ -neck, -1, 1))
        s = (math.radians(113) - ang) * r
        s = np.minimum(s, np.linalg.norm(p - fovea, axis=1) - 6)
        return np.minimum(s, 4 - 2 * np.abs(np.linalg.norm(d, axis=1) - r))
    box = (c - r - 6, c + r + 6)
    cart("Articular cartilage of head of femur", lambda: cartilage(fem, head_field, 2.0, hip, box), "Acetabular labrum.l",
         "Riveste la testa del femore, tranne la fossetta dove si fissa il legamento rotondo. È più spessa in alto e "
         "in avanti, dove passa il carico.")

    def lunate(p, n):
        d = np.linalg.norm(p - c, axis=1)
        face = (unit(c - p) * n).sum(1)
        # Fossa and notch: a strip from the floor (medial, a little low) down
        # to the acetabular notch.
        dirs = [unit(np.array(x, float)) for x in ((-.92, .05, -.25), (-.80, .03, -.60), (-.58, 0, -.82), (-.25, -.03, -.97))]
        u = unit(p - c)
        ang = np.min([np.degrees(np.arccos(np.clip(u @ x, -1, 1))) for x in dirs], axis=0)
        s = np.minimum(7.5 - (d - r), (face - .45) * 14)
        return np.minimum(s, (ang - 29) * r / 57.3)
    cart("Articular cartilage of acetabulum", lambda: cartilage(hip, lunate, 1.8, fem, (c - r - 14, c + r + 14)),
         "Acetabular labrum.l",
         "Cartilagine a ferro di cavallo sulla faccia semilunare dell'acetabolo. La fossa al centro ne è priva: "
         "contiene grasso e il legamento della testa del femore.")

    gl = R.mesh("Glenoid labrum.l")[0]
    hc, hr = fit_head(hum, gl.mean(0) + np.array([18, -4, 2]), 28)
    hx = unit(gl.mean(0) - hc) + np.array([0, 0, .55])
    hx = unit(hx)

    def humeral(p, n):
        d = p - hc
        ang = np.arccos(np.clip(unit(d) @ hx, -1, 1))
        return np.minimum((math.radians(76) - ang) * hr, 5 - 2 * np.abs(np.linalg.norm(d, axis=1) - hr))
    cart("Articular cartilage of head of humerus", lambda: cartilage(hum, humeral, 1.7, sca, (hc - hr - 6, hc + hr + 6)),
         "Glenoid labrum.l",
         "Riveste la testa dell'omero fino al collo anatomico. È più spessa al centro che ai bordi, al contrario "
         "della cartilagine glenoidea.")
    gc = gl.mean(0)
    ga = unit(hc - gc)

    def glenoid(p, n):
        d = p - gc
        # Ellipse of the labrum in the glenoid plane.
        up = unit(Z - ga * (Z @ ga))
        fr = np.cross(ga, up)
        a = np.ptp(gl @ up) / 2 - 2.5
        b = np.ptp(gl @ fr) / 2 - 2.5
        x, y = d @ fr, d @ up
        rho = np.sqrt((x / b) ** 2 + (y / a) ** 2)
        return np.minimum((1 - rho) * min(a, b), np.minimum((n @ ga - .3) * 12, 7 - np.abs(d @ ga)))
    cart("Articular cartilage of glenoid cavity", lambda: cartilage(sca, glenoid, 1.9, hum, (gc - 24, gc + 24)),
         "Glenoid labrum.l",
         "Riveste la cavità glenoidea della scapola. È più sottile al centro e più spessa ai bordi, dove continua nel "
         "labbro: così la cavità, quasi piatta, diventa più concava.")

    # Knee: the tibia and menisci are swept through flexion, so the femoral
    # surface covered is the one they really touch.
    men = [S("Lateral meniscus.l"), S("Medial meniscus.l")]
    kc = np.array([76.0, 34.0, 452.0])
    sweep = []
    for a in (0, 25, 50, 75, 100, 125):
        sweep += [rotated(s, kc, X, sg) for s in [tib] + men for sg in (a,)]
    # The patella glides on the trochlea with the tibia.
    sweep += [rotated(pat, kc, X, a) for a in (0, 15, 30, 45, 60, 75)]
    sw = union(*sweep)
    notch_c = np.array([76.0, 42.0, 443.0])

    def femoral(p, n):
        d = sw.dist(p)
        s = np.minimum(8.5 - d, 472 - p[:, 2])
        # Intercondylar notch: walls face the midline.
        notch = np.where((p[:, 1] > 26) & (np.abs(p[:, 0] - notch_c[0]) < 13), 12 - 24 * np.abs(n[:, 0]), 99)
        s = np.minimum(s, notch)
        return np.minimum(s, (.80 - np.abs(n[:, 0])) * 14)
    kbox = (np.array([20, -30, 420.]), np.array([130, 75, 478.]))
    knee = union(tib, pat)
    cart("Articular cartilage of distal end of femur", lambda: cartilage(fem, femoral, 2.2, knee, kbox), "Lateral meniscus.l",
         "Riveste i due condili e la troclea, dove scorre la rotula. È fra le cartilagini più caricate del corpo e "
         "una delle prime a consumarsi nell'artrosi.")

    def tibial(p, n):
        d = fem.dist(p)
        return np.minimum(np.minimum(14.0 - d, (n[:, 2] - .62) * 18),
                          np.minimum(p[:, 2] - 419, np.abs(p[:, 0] - 74) - 6))  # intercondylar area is bare
    cart("Articular cartilage of proximal end of tibia", lambda: cartilage(tib, tibial, 2.2, fem, kbox), "Lateral meniscus.l",
         "Riveste i due piatti tibiali, separati dall'eminenza intercondiloidea. Al bordo è coperta dai menischi, che "
         "distribuiscono il carico.")

    def patellar(p, n):
        return np.minimum(np.minimum((n[:, 1] - .25) * 14, 11 - fem.dist(p)), p[:, 2] - (pat.v[:, 2].min() + 10))
    cart("Articular cartilage of patella", lambda: cartilage(pat, patellar, 2.8, fem), "Lateral meniscus.l",
         "Riveste i tre quarti superiori della faccia posteriore della rotula. È la cartilagine più spessa del corpo: "
         "nella flessione del ginocchio sopporta forti compressioni.")

    ank = np.array([75.0, 38.0, 68.0])
    mort = union(*[rotated(s, ank, X, a) for s in (tib, fib) for a in (-22, 0, 22)])

    def trochlea(p, n):
        return np.minimum(np.minimum(4.6 - mort.dist(p), (np.maximum(n[:, 2], np.abs(n[:, 0]) - .1) - .55) * 14),
                          np.minimum(p[:, 2] - 62, p[:, 1] - 19))
    cart("Articular cartilage of trochlea of talus", lambda: cartilage(tal, trochlea, 1.4, union(tib, fib), min_area=300),
         "Tibiocalcaneal ligament.l",
         "Riveste la troclea dell'astragalo, sopra e ai lati, dove si articola con la tibia e i due malleoli. "
         "È sottile ma molto congruente.")

    def plafond(p, n):
        return np.minimum(5.5 - tal.dist(p), (np.maximum(-n[:, 2], n[:, 0]) - .5) * 14)
    cart("Articular cartilage of distal end of tibia",
         lambda: cartilage(tib, plafond, 1.3, tal, (np.array([30, -10, 60.]), np.array([125, 75, 105.]))),
         "Tibiocalcaneal ligament.l",
         "Riveste la faccia inferiore della tibia e la faccia laterale del malleolo mediale, a contatto con la "
         "troclea dell'astragalo.")
    model_hand.build(R, add, sys.modules[__name__])
    return out


def check(p, bones):
    v, f, _ = p["mesh"]
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    cnt = np.unique(e, axis=0, return_counts=True)[1]
    area = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1) / 2
    vol = volume(v, f)
    smp = v[::max(1, len(v) // 1500)]

    def deepest(surfs):
        deep = 0.0
        for b in surfs:
            lo, hi = b.v.min(0), b.v.max(0)
            for q in smp[((smp > lo) & (smp < hi)).all(1)]:
                d = b.near(q)[2]
                if d > deep and b.inside(q):
                    deep = d
        return round(deep, 2)
    return {"triangles": len(f), "open_edges": int((cnt == 1).sum()), "nonmanifold_edges": int((cnt > 2).sum()),
            "degenerate": int((area < 1e-7).sum()), "volume_mm3": round(vol, 1), "deepest_in_bone_mm": deepest(bones),
            "deepest_in_tendon_mm": deepest(p["keepout"])}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default=os.path.join(HERE, "build-data", "raw"))
    ap.add_argument("--out", default=os.path.join(HERE, "build-data", "raw_atlante"))
    ap.add_argument("--only", action="append", help="part-name fragment (repeatable), for quick trials")
    a = ap.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])
    R = Raw(a.raw)
    bones = [R.surf(n) for n in ("Occipital bone", "Atlas (C1)", "Axis (C2)", "Femur.l", "Tibia.l", "Patella.l",
                                 "Fibula.l", "Talus.l", "Hip bone.l", "Humerus.l", "Scapula.l", "Radius.l", "Ulna.l")]
    bones += [R.surf(n) for n in R.by if n.endswith(".l") and "of hand" in n and "phalanx of" in n
              or n.endswith(" metacarpal bone.l")]
    for n in [k for k in R.cache if k.endswith(".l")]:
        lv, rv = R.surf(n).v, R.mesh(n[:-1] + "r")[0]
        rv = rv * [-1, 1, 1]
        if np.abs(np.sort(lv, 0) - np.sort(rv, 0)).max() > .01 if len(lv) == len(rv) else True:
            print("not a mirror image:", n)
    parts = build(R, a.only)
    os.makedirs(a.out, exist_ok=True)
    objects, report, offset, bad = [], [], 0, []
    with open(os.path.join(a.out, "meshes.raw"), "wb") as out:
        for p in parts:
            v, f, info = p["mesh"]
            c = check(p, bones)
            info = dict(info, **c)
            print("%-52s %s" % (p["name"], info))
            report.append(dict(name=p["name"], **info))
            if c["open_edges"] or c["nonmanifold_edges"] or c["volume_mm3"] <= 0 or c["deepest_in_bone_mm"] > 2.0 \
                    or c["deepest_in_tendon_mm"] > 1.0 \
                    or max(info.get("attach_max_mm", [0])) > 0.6 or info.get("fold_deg", 0) > 60:
                bad.append(p["name"])
            like = R.by[p["like"]]
            for side in ([None] if p["side"] is None else ["l", "r"]):
                w, g, regions, coll = v, f, like.get("regions", []), like["collections"]
                if side == "r":
                    w, g = v * [-1, 1, 1], f[:, ::-1]
                    tw = R.by[p["like"][:-2] + ".r"] if p["like"].endswith(".l") else like
                    regions, coll = tw.get("regions", []), tw["collections"]
                if "Joints of vertebral column" in coll:
                    regions = ["Neck"]  # the longitudinal ligaments span the whole spine, these do not
                n = vnormals(w, g)
                out.write((w / 1000).astype("<f4").tobytes())
                out.write(n.astype("<f4").tobytes())
                out.write(g.astype("<u4").tobytes())
                objects.append({
                    "name": p["name"] + ("." + side if side else ""), "base": p["name"], "side": side, "kind": "mesh",
                    "collections": coll, "parent": None, "attach_of": None, "color": p["color"],
                    "vcount": len(w), "tcount": len(g), "offset": offset, "definition": None,
                    "material": "Cartilage" if p["color"] is CART else "Ligament", "regions": regions,
                    "note_it": p["desc"] + " " + NOTE, "note_source": SOURCE, **p["names"]})
                offset += len(w) * 24 + len(g) * 12
    with open(os.path.join(a.out, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump({"units": "m", "axes": "blender", "objects": objects}, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(a.out, "validation.json"), "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print("wrote %d objects to %s" % (len(objects), a.out))
    if bad:
        print("FAILED CHECKS:", ", ".join(bad))
    return 1 if bad else 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)

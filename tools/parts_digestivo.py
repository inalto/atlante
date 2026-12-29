"""Digestive system and peritoneum -> build-data/raw_digestivo (see parts_common.py).

    blender -b --factory-startup --python tools/parts_digestivo.py -- [--only WORD]

* splits of Z-Anatomy meshes that carried two or more organs under one name
  (jejunum = jejunum + ileum, "sigmoid colon" = rectum + anal canal,
  "descending colon" = descending + sigmoid colon, ascending colon + caecum,
  oropharynx + mucosa of the mouth, bile duct + cystic duct);
* parts made here on those organs: mouth, tonsils, bile ducts, sphincters,
  mesenteries and the ligaments of liver and spleen.
"""

import functools
import os
import sys

import bmesh
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import *  # noqa: E402,F403
from parts_common import Fit, Parts, Surf  # noqa: E402
import parts_urogenitale as ug  # noqa: E402  kidneys, bladder and ducts in their final place

P = Parts("digestivo", "parts_digestivo.py")
R = P.R
S = R.surf
KIDNEYS = union(ug.kidney_surf("l"), ug.kidney_surf("r"))  # noqa: F405
UP = np.array([0, 0, 1.0])
_v = os.path.join(HERE, "build-data", "raw_vasi")  # noqa: F405
# tools/parts_vasi.py presses the liver down under the heart; its shift depends on the source model only.
LIVER = Raw(_v).surf("Liver") if os.path.exists(os.path.join(_v, "manifest.json")) else S("Liver")  # noqa: F405


def want(*names):
    """True when a trial run (--only) asks for one of these parts."""
    return not P.only or any(w.lower() in n.lower() for w in P.only for n in names)


# ------------------------------------------------------------------ helpers

def rings(name, k=6):
    """Centre line of a Z-Anatomy curve object swept with k sides, in order."""
    o = R.by[name]
    a, n = o["offset"], o["vcount"]
    p = np.frombuffer(R.raw[a:a + n * 12], "<f4").reshape(-1, k, 3).astype(float) * 1000
    return p.mean(1)


def nearest(surf, pts):
    """Nearest points, face normals and distances for many points."""
    q, n, d = np.empty((len(pts), 3)), np.empty((len(pts), 3)), np.empty(len(pts))
    for i, p in enumerate(pts):
        h = surf.b.find_nearest(Vector(p))
        q[i], n[i], d[i] = h[0], h[1], h[3]
    return q, n, d


def mesh_union(*names):
    return union(*[S(n) for n in names])  # noqa: F405


def gauss(x, sigma, closed=False):
    """Smooths a polyline (rows) with a Gaussian of `sigma` samples; the ends stay."""
    if sigma < .05:
        return x.copy()
    k = int(np.ceil(3 * sigma))
    w = np.exp(-.5 * (np.arange(-k, k + 1) / sigma) ** 2)
    w /= w.sum()
    if closed:
        pad = np.concatenate([x[-k:], x, x[:k]]) if k <= len(x) else np.concatenate([x] * 5)
        k0 = k if k <= len(x) else 2 * len(x)
        return np.stack([np.convolve(pad[:, c], w, "same")[k0:k0 + len(x)] for c in range(x.shape[1])], 1)
    k = min(k, len(x) - 1)
    pad = np.concatenate([2 * x[0] - x[k:0:-1], x, 2 * x[-1] - x[-2:-k - 2:-1]])
    return np.stack([np.convolve(pad[:, c], w, "same")[k:k + len(x)] for c in range(x.shape[1])], 1)


def frames(c):
    """Tangents and a twist-free normal frame along a polyline."""
    t = unit(np.gradient(c, axis=0))  # noqa: F405
    a = np.eye(3)[np.argmin(np.abs(t[0]))]
    a = a - t[0] * (a @ t[0])
    A = []
    for i in range(len(c)):
        a = a - t[i] * (a @ t[i])
        a = a / np.linalg.norm(a)
        A.append(a)
    A = np.array(A)
    return t, A, np.cross(t, A)


def lathe(c, radius, sides=14, caps=(True, True), shape=None):
    """Tube through every point of `c`; `radius` per point, or per point and
    side. Rounded or flat ends. `shape`: optional (rows, sides) offsets."""
    t, A, B = frames(c)
    r = np.asarray(radius, float)
    r = np.broadcast_to(r[:, None] if r.ndim == 1 else r, (len(c), sides))
    g = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    dirs = np.cos(g)[None, :, None] * A[:, None] + np.sin(g)[None, :, None] * B[:, None]
    v = c[:, None] + dirs * r[..., None]
    rows = list(v)
    for end, rounded in enumerate(caps):
        i, s = (0, -1) if end == 0 else (-1, 1)
        if rounded:
            ex = [c[i] + s * t[i] * r[i].mean() * h + dirs[i] * (r[i] * w)[:, None] for h, w in [(.38, .92), (.71, .71), (.92, .38)]]
            rows = ex[::-1] + rows if end == 0 else rows + ex
    m = len(rows)
    v = np.concatenate(rows)
    f = grid_faces(m, sides, ring=True)  # noqa: F405
    tips = [c[0] - t[0] * (r[0].mean() if caps[0] else 0), c[-1] + t[-1] * (r[-1].mean() if caps[1] else 0)]
    v = np.vstack([v, tips])
    j = np.arange(sides)
    e = (m - 1) * sides
    f = np.vstack([f, np.stack([np.full(sides, len(v) - 2), (j + 1) % sides, j], 1),
                   np.stack([np.full(sides, len(v) - 1), e + j, e + (j + 1) % sides], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])  # noqa: F405


# ------------------------------------------------------------------ stomach and spleen in place

@functools.lru_cache(None)
def spleen():
    """The visceral face is pressed back by kidney and suprarenal gland, which
    come from other meshes and lay inside it."""
    v, f = subdivide(*R.mesh("Spleen"), 4.5)  # noqa: F405
    v = smooth(smooth(v, f, 4, .5), f, 4, -.52)  # noqa: F405
    v = ug.clear(v, f, [ug.suprarenal_surf("l"), ug.kidney_surf("l")], .8, 45, 22, step=.6, dig=True)
    return Surf(smooth(smooth(v, f, 4, .5), f, 4, -.52), f)  # noqa: F405


def fair(v, f, free):
    """Thinnest-plate surface through the vertices that are not `free`."""
    n = len(v)
    a, b, deg = neighbours(n, f)  # noqa: F405
    idx = np.full(n, -1)
    idx[free] = np.arange(free.sum())
    near = free.copy()
    near[a[free[b]]] = True                     # rows whose Laplacian feels a free vertex
    rows = np.full(n, -1)
    rows[near] = np.arange(near.sum())
    A, B = np.zeros((near.sum(), free.sum())), np.zeros((near.sum(), 3))
    for i, j, w in [(np.arange(n), np.arange(n), np.ones(n)), (a, b, -1 / deg[a])]:
        k = near[i]
        i, j, w = i[k], j[k], w[k]
        m = free[j]
        np.add.at(A, (rows[i[m]], idx[j[m]]), w[m])
        np.add.at(B, rows[i[~m]], -w[~m][:, None] * v[j[~m]])
    v = v.copy()
    v[free] = np.linalg.lstsq(A, B, rcond=None)[0]
    return v


def rims(f):
    """Closed border loops, longest first."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    nxt = dict(e[cnt[inv.ravel()] == 1].tolist())
    out = []
    while nxt:
        a, b = nxt.popitem()
        loop = [a]
        while b != a and b in nxt:
            loop.append(b)
            b = nxt.pop(b)
        out.append(loop)
    return sorted(out, key=len)[::-1]


@functools.lru_cache(None)
def stomach():
    """Z-Anatomy stomach without its window: the hole of the front wall and
    the crumpled patch behind are spanned again, then the lesser curvature is
    pressed off the left lobe of the liver. Open at cardia and pylorus."""
    v, f = R.mesh("Stomach")
    if volume(v, f) < 0:  # noqa: F405
        f = f[:, ::-1]
    hole = rims(f)[0]
    c = v[hole].mean(0)
    k = len(v)
    f = np.vstack([f, [[b, a, k] for a, b in zip(hole, hole[1:] + hole[:1])]])
    v = np.vstack([v, c])
    new = np.zeros(len(v))
    new[k] = 1
    v0, f0 = v, f
    v, f = subdivide(v, f, 5.0)  # noqa: F405
    rad = np.linalg.norm(v0[hole] - c, axis=1).mean()
    front = (v[:, 1] < c[1] + 9) & (np.linalg.norm((v - c)[:, [0, 2]], axis=1) < rad + 4)
    back = (v[:, 1] > -45) & (np.linalg.norm((v - [52, 0, 1143])[:, [0, 2]] / [44, 31], axis=1) < 1)
    v = fair(v, f, front)
    v = fair(v, f, back)
    rim = np.zeros(len(v), bool)
    rim[np.concatenate(rims(f))] = True
    v = smooth(smooth(v, f, 8, .5, rim), f, 8, -.52, rim)  # noqa: F405
    v = ug.clear(v, f, [LIVER, S("Pancreas"), spleen(), S("Diaphragm")], .9, 40, 34, rim, step=.6)
    v = smooth(smooth(v, f, 4, .5, rim), f, 4, -.52, rim)  # noqa: F405
    return Surf(v, f)


def shell(s, a, b, n=None):
    """Wall between `a` and `b` mm under an open surface, joined at its rims."""
    if n is None:
        n = unit(smooth(vnormals(s.v, s.f), s.f, 5))  # noqa: F405
    k = len(s.v)
    side = np.concatenate([[[q, p, p + k], [q, p + k, q + k]] for r in rims(s.f) for p, q in zip(r, r[1:] + r[:1])])
    v, f = np.vstack([s.v - n * a, s.v - n * b]), np.vstack([s.f, s.f[:, ::-1] + k, side])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])  # noqa: F405


# ------------------------------------------------------------------ large intestine in place

def march(v, p, t, step, reach, n):
    """Centre line of a tubular mesh, from p along t."""
    out = [np.asarray(p, float)]
    t = unit(np.asarray(t, float))  # noqa: F405
    for _ in range(n):
        q = out[-1] + t * step
        d = v - q
        k = (np.abs(d @ t) < step) & (np.linalg.norm(d, axis=1) < reach)
        if k.sum() < 6:
            break
        a = v[k]
        c = (a.max(0) + a.min(0)) / 2 * .5 + a.mean(0) * .5
        c = c - t * ((c - q) @ t)
        out.append(c)
        t = unit(.55 * t + .45 * unit(out[-1] - out[-2]))  # noqa: F405
    return np.array(out)


CAECAL_TIP = np.array([-71.6, -16.4, 931.6])  # where the three taeniae meet, before the changes below
TIP_LIFT = np.array([1.5, 5.0, 14.0])


def tip_lift(p):
    """The apex of the caecum turns up and back: the lateral sacculation is the
    larger one in the adult and the appendix starts about 2 cm below the ileum."""
    return np.exp(-(((p - CAECAL_TIP) / 17) ** 2).sum(1))[:, None] * TIP_LIFT


@functools.lru_cache(None)
def pelvis_parts():
    return tuple(Surf(*ug.ductus(e)) for e in "lr") + tuple(Surf(ug.raise_floor(S("Seminal gland." + e).v), S("Seminal gland." + e).f) for e in "lr")


@functools.lru_cache(None)
def filled():
    """Distance field of everything that is full around the large bowel: walls
    of the abdomen, bones, organs."""
    solid = [S(n + e) for n in ("Psoas major", "Iliacus muscle", "Hip bone", "Quadratus lumborum muscle", "Common iliac artery", "Common iliac vein",
                                "External iliac artery", "External iliac vein", "Transversus abdominis muscle", "Internal abdominal oblique muscle",
                                "External abdominal oblique muscle", "Rectus abdominis muscle") for e in (".l", ".r")]
    solid += [S("Sacrum"), S("Coccyx"), S("Vertebra L4"), S("Vertebra L5"), S("Intervertebral disc L5-S1"), S("Intervertebral disc L4-L5"), S("Duodenum"),
              LIVER, ug.kidney_surf("l"), ug.kidney_surf("r"), ug.bladder()]
    full = ug.Grid(union(*solid, *pelvis_parts()), [-134, -96, 838], [134, 72, 1140], 2.6, 30)  # noqa: F405
    deep = np.where(full.d < 0, 99.0, 0.0)  # depth inside the whole lot, not to the nearest seam between two organs
    for _ in range(12):
        for a in range(3):
            for s_ in (1, -1):
                deep = np.minimum(deep, np.roll(deep, s_, a) + full.step)
    full.d = np.where(full.d < 0, -np.maximum(np.minimum(deep - full.step / 2, 40), .3), full.d)
    return full


def lift_off(p, gap, rounds=2):
    """Moves free points out of the filled space."""
    full = filled()
    for _ in range(rounds):
        g = unit(np.stack([full(p + e) - full(p - e) for e in np.eye(3) * 2.5], 1))  # noqa: F405
        p = p + g * np.maximum(0, gap - full(p))[:, None] * .8
    return p


def press(v, f, gap=.6, rounds=10, spread=5):
    """Presses a wall out of the filled space, along its gradient."""
    full = filled()
    v = v.copy()
    for _ in range(rounds):
        need = np.maximum(0, gap - full(v))
        if need.max() < .2:
            break
        g = np.stack([full(v + e) - full(v - e) for e in np.eye(3) * 2.5], 1)
        push = smooth(unit(g) * need[:, None], f, spread, .5)  # noqa: F405
        v += push * min(2.0, need.max() / max(np.linalg.norm(push, axis=1).max(), 1e-6))
    return v


@functools.lru_cache(None)
def colon_field():
    """Nodes on the centre line of the large bowel and their displacement. The
    source model lets it sink into psoas, iliacus, hip bone and right kidney:
    each cross-section moves as a whole until its wall is free."""
    fine = {n: subdivide(*R.mesh(n), 5)[0] for n in ("Ascending colon", "Transverse colon", "Descending colon", "Sigmoid colon")}  # noqa: F405
    lines = [march(fine["Ascending colon"], [-88, -15, 932], [0, 0, 1], 6, 34, 31), march(fine["Transverse colon"], [-78, -35, 1090], [1, -.4, 0], 6, 34, 60),
             march(fine["Descending colon"], [95, -8, 1125], [0, 0, -1], 6, 34, 90), march(fine["Sigmoid colon"], [0, 49, 899], [0, 0, -1], 6, 34, 11)]
    C = np.concatenate(lines)
    part = np.concatenate([np.full(len(c), i) for i, c in enumerate(lines)])
    hold = np.ones(len(C))
    hold[part == 1] = ug.step01(np.abs(C[part == 1][:, 0] - 6), 62, 84)
    hold[part == 3] = ug.step01(C[part == 3][:, 2], 833, 848)
    P0 = np.concatenate([v[::2] for v in fine.values()])
    P0 = P0 + tip_lift(P0)
    W = node_weights(P0, C)
    # The iliac fossae have no room for a 54 mm tube, and the sigmoid is narrower than the caecum in life.
    calibre = np.ones(len(C))
    calibre[part == 0] = np.interp(C[part == 0][:, 2], [950, 1030], [.86, 1])
    k = np.flatnonzero(part == 2)
    calibre[k] = np.interp(np.arange(len(k)), [8, 24, len(k) - 8, len(k) - 1], [1, .8, .8, 1])
    P0 = W @ C + (P0 - W @ C) * (W @ calibre)[:, None]
    full = filled()
    T = np.concatenate([unit(np.gradient(gauss(c, 2), axis=0)) for c in lines])  # noqa: F405
    ring = [np.flatnonzero(W[:, i] > .08) for i in range(len(C))]
    way = np.array([[i, j, k] for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)], float)
    way = way / np.maximum(np.linalg.norm(way, axis=1), 1)[:, None]
    d = np.zeros_like(C)
    low = ((part == 0) & (C[:, 2] < 990)) | ((part == 2) & (C[:, 2] < 985) & (C[:, 0] > 26))
    d[low, 1] = np.where(part[low] == 0, -20, -16)  # start in front of the muscles, where the bowel belongs
    d = np.concatenate([gauss(d[part == i], 3) for i in range(4)]) * hold[:, None]
    for size in [3.0] * 14 + [1.5] * 12 + [.7] * 12 + [.35] * 10:
        q = P0 + W @ d
        new = d.copy()
        for i in range(len(C)):
            if hold[i] < .02 or not len(ring[i]):
                continue
            k = ring[i][:: max(1, len(ring[i]) // 90)]
            x = q[k][None] + W[k, i][None, :, None] * 2.2 * way[:, None] * size   # its neighbours follow
            pen = np.maximum(0, 1.2 - full(x.reshape(-1, 3)).reshape(len(way), -1)) ** 2
            e = d[i] + way * size
            near = [j for j in (i - 1, i + 1) if 0 <= j < len(C) and part[j] == part[i]]
            m = np.mean([d[j] for j in near], 0)
            cost = pen.mean(1) * 10 + .008 * (e ** 2).sum(1) + .30 * ((e - m) ** 2).sum(1) + (.01 if part[i] == 0 and C[i, 2] < 962 else .10) * (e @ T[i]) ** 2 + .3 * (1 - hold[i]) / (hold[i] + .05) * (e ** 2).sum(1)
            new[i] = e[np.argmin(cost)]
        d = .5 * d + .5 * new
        for i in range(4):
            k = part == i
            d[k] = gauss(d[k], .6)
    q = P0 + W @ d
    top = -full(q).min()
    print("large bowel: deepest contact %.1f mm, moved at most %.1f mm" % (top, np.linalg.norm(d, axis=1).max()), flush=True)
    return C, d, calibre


def node_weights(p, C, sigma=11.0):
    d2 = ((p[:, None] - C[None]) ** 2).sum(-1)
    w = np.exp(-(d2 - d2.min(1, keepdims=True)) / (2 * sigma ** 2))
    return w / w.sum(1, keepdims=True)


def settle(p):
    """Points of the source large bowel (wall, taeniae, planes) -> final place."""
    C, d, calibre = colon_field()
    p = np.atleast_2d(np.asarray(p, float))
    q = p + tip_lift(p)
    w = node_weights(q, C)
    return w @ C + (q - w @ C) * (w @ calibre)[:, None] + w @ d


@functools.lru_cache(None)
def bowel_wall(name):
    """Settled mesh of a source part of the large bowel, its last contacts pressed in."""
    v, f = subdivide(*R.mesh(name), 5)  # noqa: F405
    v = settle(v)
    near = [S(n + e) for n in ("Psoas major", "Iliacus muscle", "Hip bone") for e in (".l", ".r")] + [
        ug.kidney_surf("l"), ug.kidney_surf("r"), ug.bladder(), S("Sacrum"), S("Duodenum"), stomach(), spleen(), S("Pancreas")] + list(pelvis_parts())
    w = ug.clear(press(v, f), f, near, .4, 10, 3)
    k = np.clip(np.linalg.norm(w - v, axis=1) - .5, 0, 1)[:, None]  # iron the pressed places only
    k = np.minimum(1, smooth(k, f, 3) * 1.5)  # noqa: F405
    w = w + k * (smooth(smooth(w, f, 5, .5), f, 5, -.52) - w)  # noqa: F405
    return Surf(ug.clear(w, f, near, .3, 5, 3), f)


@functools.lru_cache(None)
def outside(name):
    """Outer face of `bowel_wall` alone: as an obstacle its lumen counts as full."""
    s = bowel_wall(name)
    C, d, _ = colon_field()
    m = s.v[s.f].mean(1)
    a = C + d
    axis = node_weights(m, a) @ a
    n = np.cross(s.v[s.f[:, 1]] - s.v[s.f[:, 0]], s.v[s.f[:, 2]] - s.v[s.f[:, 0]])
    return Surf(s.v, s.f[((m - axis) * n).sum(1) > 0])


@functools.lru_cache(None)
def taenia(name):
    """A taenia keeps the height it had on the source wall."""
    v, f = R.mesh(name)
    parts = ("Ascending colon", "Transverse colon", "Descending colon")
    h, _, _ = ug.signed(union(*[S(n) for n in parts]), v)  # noqa: F405
    w = settle(v)
    new = union(*[bowel_wall(n) for n in parts])  # noqa: F405
    for _ in range(3):
        q, n, d = nearest(new, w)
        k = np.abs(h) < 4
        sg = np.where(((w - q) * n).sum(1) >= 0, d, -d)
        w[k] += (n * (np.maximum(h, .15) - sg)[:, None])[k] * .7
    return Surf(w, f)


# where the last ileal loop crosses the wall of the caecum
_c = rings("Jejunum")[:8]
ILEAL_AXIS = unit(_c[0] - _c[3])  # noqa: F405
_t = spline(_c[:4], 60)  # noqa: F405
ILEAL_0 = _t[int(np.argmin(nearest(S("Ascending colon"), _t)[2]))]  # in the source model


# ------------------------------------------------------------------ appendix

@functools.lru_cache(None)
def appendix_line():
    """From the meeting point of the taeniae down over the psoas to the brim of the pelvis."""
    a = settle(CAECAL_TIP)[0]
    q, n, _ = bowel_wall("Ascending colon").near(a)
    n = n if (a + n * 3 - S("Ascending colon").v.mean(0)) @ n > 0 else -n
    out = unit(n + [.5, 0, -.35])  # noqa: F405
    p = np.array([a - out * 2.2, a + out * 5, a + [16, 2, -9], a + [27, 1, -17], a + [38, 4, -20], a + [48, 11, -24], a + [55, 17, -32], a + [59, 21, -46], a + [60, 24, -66]])
    p = resample(spline(p, 60), 60)  # noqa: F405
    p = p[: np.searchsorted(np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))], 100)]
    wall = mesh_union("Psoas major.r", "Iliacus muscle.r", "Common iliac artery.r", "Common iliac vein.r", "External iliac artery.r", "External iliac vein.r",
                      "Internal iliac artery.r", "Internal iliac vein.r", "Right testicular artery.r", "Right testicular vein", "Sacrum")
    for _ in range(30):
        q, n, d = nearest(wall, p)
        sd = np.where(((p - q) * n).sum(1) >= 0, d, -d)
        k = sd < 4.6
        p[k] += (n[k] * [1, 1, .4] + [0, -.3, 0]) * (4.6 - sd[k])[:, None] * .5
        q, n, d = nearest(outside("Ascending colon"), p[10:])
        k = d < 4.4
        p[10:][k] += unit(p[10:][k] - q[k]) * (4.4 - d[k])[:, None] * .5  # noqa: F405
        p[3:] = np.vstack([p[:3], gauss(p[3:], 1.2)])[3:]
    return resample(gauss(p, 1.5), 70)  # noqa: F405


def appendix():
    c = appendix_line()
    u = np.linspace(0, 1, len(c))
    r = 3.6 + .25 * np.sin(u * 23) + .5 * np.exp(-(u / .05) ** 2)
    return lathe(c, r, 16)


# ------------------------------------------------------------------ small intestine

BACK_LINES = [a + b for a in ("Common iliac artery", "Common iliac vein", "External iliac artery", "External iliac vein", "Femoral artery", "Femoral vein",
                             "Internal iliac artery", "Internal iliac vein") for b in (".l", ".r")] + [
    "Left testicular artery", "Right testicular artery.r", "Left testicular vein", "Right testicular vein", "Left colic artery",
    "Ascending branch of left colic artery", "Descending branch of left colic artery", "Left colic vein", "Inferior mesenteric artery",
    "Inferior mesenteric vein", "Superior anorectal artery", "Superior anorectal vein", "Genitofemoral nerve.l", "Genitofemoral nerve.r",
    "Femoral branch of genitofemoral nerve.l", "Femoral branch of genitofemoral nerve.r", "Genital branch of genitofemoral nerve.l",
    "Genital branch of genitofemoral nerve.r", "Sigmoid arteries", "Sigmoid veins", "Right colic artery"]
# Trunks in the root of the mesentery as tools/parts_vasi.py lays them on the back wall (middle line, radius):
# the loops hang in front of them.
ROOT_VESSELS = (
    ([[-7.8, -51, 1067], [-7.4, -49.8, 1057], [-7.7, -45.7, 1047], [-9.2, -41.2, 1037], [-11.8, -36.9, 1027], [-17.8, -33.2, 1017.5], [-23.1, -30.4, 1012.4],
      [-36, -23, 1009], [-50, -17, 1006]], 2.4, 1.2),  # superior mesenteric artery
    ([[-12.3, -51, 1067], [-12.1, -50.4, 1058], [-11.7, -46.4, 1047.5], [-13.1, -39.5, 1037.4], [-15.6, -33.5, 1027.4], [-19.3, -29.4, 1017.7],
      [-24.7, -27.1, 1007.5], [-38, -24, 1003], [-52, -22, 1001], [-60, -21, 1001]], 2.5, 2.0),  # superior mesenteric vein
    ([[-9, -43, 1050], [-12.2, -38, 1042], [-17, -32, 1037], [-22.5, -29, 1031.6], [-28, -27, 1026]], 2.0, 1.7),  # ileocolic artery
    ([[-28, -27, 1026], [-37.5, -24, 1030], [-47.8, -22.6, 1034], [-58, -24, 1037], [-66, -20, 1045]], 1.5, 1.2),  # its colic branch
    ([[-28, -27, 1026], [-37, -22.5, 1021.5], [-42, -19, 1018], [-48, -15, 1014]], 1.5, 1.2),  # its ileal branch
    ([[-12, -46, 1049], [-17.4, -38, 1043], [-22.5, -31, 1040], [-28, -26, 1035], [-37, -23, 1031], [-48, -19, 1026], [-55, -19, 1015], [-60, -21, 1003]],
     2.0, 1.8))  # ileocolic vein
BOWEL_N, BOWEL_LENGTH = 460, 1680.0


def bowel():
    """Centre line of jejunum and ileum (from the caecum to the duodenum) and
    its radius. Z-Anatomy draws the right course but as a 16 mm tube with
    kinks: here the same line is relaxed as an elastic hose that swells to
    the calibre of the living bowel, pushing its own loops and staying clear
    of colon, duodenum, spine, bladder and abdominal wall."""
    c = resample(gauss(rings("Jejunum"), 1.2), BOWEL_N)  # noqa: F405
    n = len(c)
    arc = np.linspace(0, 1, n)
    move = settle(ILEAL_0)[0] - ILEAL_0  # the ileal opening went forwards with the caecum
    c = c + np.exp(-(arc * BOWEL_LENGTH / 75) ** 2)[:, None] * move
    goal = np.interp(arc, [0, .016, .5, .62, 1], [7.5, 11.0, 11.4, 12.0, 12.4])
    goal *= 1 + .06 * np.sin(arc * 97) * np.sin(arc * 41 + 1)  # slow waves of tone
    taen = union(*[taenia(t + " taenia") for t in ("Free", "Omental", "Mesocolic")])  # noqa: F405
    # field, reach, stretch of the hose
    solid = [(outside("Transverse colon"), slice(0, n)), (outside("Descending colon"), slice(12, n)), (outside("Sigmoid colon"), slice(0, n)),
             (ug.bladder(), slice(0, n)), (stomach(), slice(0, n)), (outside("Ascending colon"), slice(5, n)), (Surf(*appendix()), slice(6, n)),
             (mesh_union("Abdominal aorta", "Inferior vena cava (abdominal part)"), slice(0, n - 4))]
    # medial umbilical folds
    folds = [Surf(*tube([[e * x, y + 1, z] for x, y, z in ([25.8, -31.2, 885.2], [26.3, -45.8, 899.2], [22.5, -56.7, 913.2], [19.5, -65.9, 927.1],  # noqa: F405
                                                          [16.8, -73.9, 941])], 2.0, 8, 4)) for e in (1, -1)] + [Surf(*ug.median_umbilical())]
    full = filled()
    walls = [S("Greater omentum")]
    # Vessels, ureters and ducts on the back wall push the loops forwards, those of the front wall backwards.
    lines = [(union(mesh_union(*[n_ for n_ in BACK_LINES if n_ in R.by]), *[Surf(*m) for e in "lr" for m in (ug.ureter(e), ug.ductus(e), ug.cord(e))],  # noqa: F405
                    *[Surf(*tube(c_, np.linspace(a_, b_, len(c_)), 8, 3)) for c_, a_, b_ in ROOT_VESSELS]),  # noqa: F405
              np.array([0, -.8, .35])),
             (union(mesh_union(*[a + b for a in ("Inferior epigastric artery", "Inferior epigastric vein") for b in (".l", ".r")]), *folds), np.array([0, .8, .2])),  # noqa: F405
             (taen, np.zeros(3))]
    first = np.linalg.norm(np.diff(c, axis=0), axis=1).mean()
    fixed = np.zeros(n, bool)
    fixed[:3] = fixed[-3:] = True
    home = c.copy()
    I, J = np.triu_indices(n, 2)
    rounds = 520
    for it in range(rounds):
        r = 7.5 + (goal - 7.5) * min(1, it / (rounds * .6))
        d = np.zeros_like(c)
        # its own loops
        step0 = first + (BOWEL_LENGTH / (n - 1) - first) * min(1, it / (rounds * .7))
        gap = r[I] + r[J] + .3
        # close along the hose: no bend tighter than `rho`
        rho = 1.22 * (r[I] + r[J]) / 2
        turn = (J - I) * step0 / (2 * rho)
        gap = np.where(turn < np.pi / 2, np.minimum(gap, 2 * rho * np.sin(np.minimum(turn, np.pi / 2)) * .97), gap)
        x = c[J] - c[I]
        near = (np.abs(x) < gap[:, None]).all(1)
        i, j, x, g = I[near], J[near], x[near], gap[near]
        L = np.linalg.norm(x, axis=1)
        h = L < g
        i, j, x, L, g = i[h], j[h], x[h], L[h], g[h]
        push = (g - L)[:, None] * x / np.maximum(L, 1e-6)[:, None] * .22
        for k in range(3):
            d[:, k] += np.bincount(j, push[:, k], n) - np.bincount(i, push[:, k], n)
        # obstacles
        for s, part in solid:
            q, nn, dist = nearest(s, c[part])
            away = c[part] - q
            sg = np.where((away * nn).sum(1) >= 0, 1, -1)
            k = (sg * dist) < r[part] + .3
            u = np.where((sg > 0)[:, None], unit(away), nn)  # noqa: F405
            d[part] += np.where(k[:, None], u * (r[part] + .3 - sg * dist)[:, None] * .6, 0)
        sd = full(c)
        grad = unit(np.stack([full(c + e) - full(c - e) for e in np.eye(3) * 3.0], 1))  # noqa: F405
        k = (sd < r + .6) & (np.arange(n) < n - 9)
        d += np.where(k[:, None], grad * (r + .6 - sd)[:, None] * .7, 0)
        for s in walls:
            q, _, dist = nearest(s, c)
            k = dist < r + .3
            d += np.where(k[:, None], unit(c - q) * (r + .3 - dist)[:, None] * .5, 0)  # noqa: F405
        for s, lean in lines:
            q, _, dist = nearest(s, c)
            k = (dist < r + 1.2) & (np.arange(n) > 11)
            d += np.where(k[:, None], unit(unit(c - q) + lean) * (r + 1.2 - dist)[:, None] * .6, 0)  # noqa: F405
        low = np.maximum(0, 896 + r - c[:, 2]) * ug.step01(np.abs(c[:, 0]), 24, 32)  # nothing before the deep inguinal rings
        d[:, 2] += .6 * low
        d[:, 0] -= .3 * low * np.sign(c[:, 0])
        L = np.linalg.norm(d, axis=1)
        d *= np.minimum(1, 2.0 / np.maximum(L, 1e-9))[:, None]
        d[fixed] = 0
        c = c + d
        # elastic wall: length and bending
        for _ in range(3):
            m = np.zeros_like(c)
            e = np.diff(c, axis=0)
            L = np.linalg.norm(e, axis=1, keepdims=True)
            f = e * (1 - step0 / L) * .4
            m[:-1] += f
            m[1:] -= f
            m[fixed] = 0
            c = c + m
        b = np.zeros_like(c)
        b[2:-2] = -(c[:-4] - 4 * c[1:-3] + 6 * c[2:-2] - 4 * c[3:-1] + c[4:]) / 16
        b[fixed] = 0
        c = c + b * .9
        lap = np.zeros_like(c)
        lap[1:-1] = (c[:-2] + c[2:]) / 2 - c[1:-1]
        lap[fixed] = 0
        c = c + lap * .10
    return c, goal, home


if want("Ileum", "Jejunum", "Mesentery", "Omental appendices", "Meso-appendix", "Appendicular artery"):
    import time
    T0 = time.time()
    BC, BR, BH = bowel()
    I_, J_ = np.triu_indices(len(BC), 9)
    L_ = np.linalg.norm(BC[J_] - BC[I_], axis=1) - BR[I_] - BR[J_]
    print("bowel %.1f s, length %.0f mm, worst overlap of its own loops %.1f mm, moved %.1f mm" % (
        time.time() - T0, np.linalg.norm(np.diff(BC, axis=0), axis=1).sum(), -L_.min(), np.linalg.norm(BC - BH, axis=1).mean()), flush=True)

BOWEL_CUT = .55


def bowel_part(a, b, caps):
    n = len(BC)
    i, j = int(a * (n - 1)), int(b * (n - 1))
    if i == 0:  # not inside the caecum
        i = int(np.argmin(nearest(bowel_wall("Ascending colon"), BC[:12])[2]))
    c, r = BC[i:j + 1], BR[i:j + 1]
    m = int((len(c) - 1) * 1.15) + 1
    u, w = np.linspace(0, 1, len(c)), np.linspace(0, 1, m)
    cc = spline(c, m)  # noqa: F405
    v, f = lathe(cc, np.interp(w, u, r), 14, caps)
    return smooth(smooth(v, f, 3, .5), f, 3, -.52), f  # noqa: F405  softens the inner creases of the bends


if want("Ileum", "Jejunum"):
    P.add("Ileum", lambda: bowel_part(0, BOWEL_CUT, (False, False)), "Jejunum",
          "Ultimo tratto dell'intestino tenue, circa i tre quinti della parte sospesa al mesentere: occupa soprattutto la fossa iliaca "
          "destra e la pelvi e sbocca nel cieco attraverso la valvola ileocecale. Rispetto al digiuno ha parete più sottile, colore più "
          "pallido, pliche circolari più rare e placche di Peyer più numerose. Nel modello le anse sono ridotte a circa 1,7 m; nell'adulto "
          "il tenue misura in genere da 3 a oltre 6 m.",
          name_it="Ileo", name_la="Ileum", tissue="Serosa", source="za")
    P.add("Jejunum", lambda: bowel_part(BOWEL_CUT, 1, (False, False)), "Jejunum",
          "Secondo tratto dell'intestino tenue, circa i due quinti della parte sospesa al mesentere: comincia alla flessura "
          "duodenodigiunale e occupa soprattutto la parte alta e sinistra dell'addome. Ha parete spessa e molto vascolarizzata, con "
          "pliche circolari alte e fitte che ampliano la superficie di assorbimento. Nel modello le anse sono ridotte a circa 1,7 m; "
          "nell'adulto il tenue misura in genere da 3 a oltre 6 m.",
          name_it="Digiuno", name_la="Jejunum", tissue="Serosa", source="za", replaces=["Jejunum"])


# ------------------------------------------------------------------ large intestine

ILEAL_END = settle(ILEAL_0)[0]
CAECUM_CUT = ([-90, -15, 978], unit(np.array([.10, 0, 1.0])))  # noqa: F405  just above the ileal opening
SIGMOID_CUT = ([76, -12, 950], unit(np.array([.62, -.25, .8])))  # noqa: F405  pelvic brim
JUNCTION = np.array([-.8, 48.5, 829])  # anorectal junction
AXIS = np.array([JUNCTION, [-.4, 50.5, 820], [0, 54.2, 806], [0, 59.0, 792]])  # anal canal, down and back


def cut_wall(v, f, point, normal):
    """`cut` for a hollow organ with a wall: joins the outer and the inner
    rim of the section instead of closing each with a lid."""
    v, f = cut(v, f, point, normal, cap=False)  # noqa: F405
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        bm.faces.new([vs[i] for i in t])
    e = [x for x in bm.edges if x.is_boundary]
    bmesh.ops.bridge_loops(bm, edges=e)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])  # noqa: F405


def part_of(name, plane, keep=1):
    s = bowel_wall(name)
    return cut_wall(s.v, s.f, settle(plane[0])[0], keep * np.asarray(plane[1]))


def colon():
    P.add("Caecum", lambda: part_of("Ascending colon", CAECUM_CUT, -1), "Ascending colon",
          "Primo tratto dell'intestino crasso: un sacco a fondo cieco nella fossa iliaca destra, sotto lo sbocco dell'ileo. Dalla sua "
          "parete posteromediale nasce l'appendice vermiforme, nel punto in cui convergono le tre tenie.",
          name_it="Cieco", name_la="Caecum", tissue="Serosa", source="za")
    P.add("Transverse colon", lambda: (bowel_wall("Transverse colon").v, bowel_wall("Transverse colon").f), "Transverse colon",
          "Tratto mobile del colon teso tra la flessura destra, sotto il fegato, e la flessura sinistra, sotto la milza.",
          name_it="Colon trasverso", name_la="Colon transversum", tissue="Serosa", source="za", replaces=["Transverse colon"])
    P.add("Vermiform appendix", appendix, "Vermiform appendix",
          "Tubo a fondo cieco che nasce dalla parete posteromediale del cieco, dove convergono le tre tenie.",
          name_it="Appendice vermiforme", name_la="Appendix vermiformis", tissue="Serosa", replaces=["Vermiform appendix"])
    for n, it, la in (("Free taenia", "Tenia libera", "Taenia libera"), ("Mesocolic taenia", "Tenia mesocolica", "Taenia mesocolica"),
                      ("Omental taenia", "Tenia omentale", "Taenia omentalis")):
        P.add(n, lambda n=n: (taenia(n).v, taenia(n).f), n, "Nastro di muscolatura longitudinale del colon.", source="za", replaces=[n],
              name_it=it, name_la=la, tissue="Muscle", group="Taeniae coli")
    P.add("Ascending colon", lambda: part_of("Ascending colon", CAECUM_CUT), "Ascending colon",
          "Tratto del colon che sale nel fianco destro dal cieco alla flessura colica destra, sotto il fegato. È addossato alla parete "
          "addominale posteriore, davanti al rene destro, e il peritoneo lo copre solo davanti e ai lati.",
          name_it="Colon ascendente", name_la="Colon ascendens", tissue="Serosa", source="za", replaces=["Ascending colon"])
    P.add("Descending colon", lambda: part_of("Descending colon", SIGMOID_CUT), "Descending colon",
          "Tratto del colon che scende nel fianco sinistro dalla flessura colica sinistra, sotto la milza, fino all'ingresso della pelvi. "
          "Come il colon ascendente è addossato alla parete addominale posteriore e coperto dal peritoneo solo davanti e ai lati.",
          name_it="Colon discendente", name_la="Colon descendens", tissue="Serosa", source="za", replaces=["Descending colon"])
    P.add("Sigmoid colon", lambda: part_of("Descending colon", SIGMOID_CUT, -1), "Descending colon",
          "Ultimo tratto del colon, dal margine sinistro della pelvi al retto, davanti alla terza vertebra sacrale. Nel vivente è un'ansa "
          "mobile a forma di S, lunga in media 35-40 cm e molto variabile, sospesa alla parete dal mesocolon sigmoideo, detto anche "
          "mesosigma. Nel modello è molto più corto, circa 14 cm, e forma una sola curva che scende verso il retto.",
          name_it="Colon sigmoideo", name_la="Colon sigmoideum", region="Pelvi", tissue="Serosa", source="za",
          replaces=["Sigmoid colon"])


# ------------------------------------------------------------------ rectum, anal canal and its sphincters

def sleeve(c, outer, inner):
    """Hollow sleeve around the line `c`: radii per point and side."""
    t, A, B = frames(c)
    sides = outer.shape[1]
    g = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    d = np.cos(g)[None, :, None] * A[:, None] + np.sin(g)[None, :, None] * B[:, None]
    a, b = c[:, None] + d * outer[..., None], c[:, None] + d * inner[..., None]
    v = np.concatenate([a, b[::-1]])
    m = len(v)
    i, j = np.meshgrid(np.arange(m), np.arange(sides), indexing="ij")
    k = lambda x, y: (x % m) * sides + y % sides  # noqa: E731
    f = np.concatenate([np.stack([k(i, j), k(i, j + 1), k(i + 1, j + 1)], -1).reshape(-1, 3),
                        np.stack([k(i, j), k(i + 1, j + 1), k(i + 1, j)], -1).reshape(-1, 3)])
    v = v.reshape(-1, 3)
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])  # noqa: F405


def canal_line(a, b, n):
    """Points of the anal canal between a and b mm from the junction (the
    side angle 0 of the frames is the body's left, pi/2 front or back)."""
    fine = spline(AXIS, 200)  # noqa: F405
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(fine, axis=0), axis=1))]
    u = np.linspace(a, b, n)
    return np.stack([np.interp(u, s, fine[:, k]) for k in range(3)], 1), u, s[-1]


def ease(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def anal_canal():
    c, u, L = canal_line(0, 200, 2)
    c, u, L = canal_line(0, L, 60)
    sides = 48
    g = np.linspace(0, 2 * np.pi, sides, endpoint=False)[None]
    u = u[:, None]
    out = 15.4 + (7.0 - 15.4) * ease(u, 0, 10) + 3.0 * ease(u, L - 5, L)
    out = out * np.ones_like(g)
    # inside: columns above the dentate line, smooth pecten below it
    line = 20 + 1.6 * np.abs(np.sin(4 * g))  # scalloped pectinate line
    ridge = np.abs(np.cos(4 * g)) ** 1.5 * ease(u, 5, 9) * (1 - ease(u, line - 1.2, line + .4))
    pocket = (1 - np.abs(np.cos(4 * g)) ** 1.5) * ease(u, line - 6, line - 1.5) * (1 - ease(u, line - 1.0, line + .2))
    inn = 13.6 + (4.6 - 13.6) * ease(u, 0, 10) - 1.7 * ridge + .7 * pocket + 1.6 * ease(u, L - 6, L)
    inn += -.35 * np.cos(12 * g) * ease(u, L - 6, L)  # radial folds of the verge
    inn[-1] = (inn[-1] + out[-1]) / 2
    # a slit from front to back when closed
    return sleeve(c, np.maximum(out, inn + .8 * (u < L)), inn)


def anorectal():
    def rectum():
        s = bowel_wall("Sigmoid colon")
        v, f = s.v, s.f
        t = unit(AXIS[1] - AXIS[0])  # noqa: F405
        return cut_wall(v, f, JUNCTION, -t)
    P.add("Rectum", rectum, "Sigmoid colon",
          "Tratto dell'intestino crasso lungo circa 12 cm che segue la concavità del sacro dalla terza vertebra sacrale al pavimento "
          "pelvico, dietro vescica, ghiandole seminali e prostata. Non ha tenie né haustra e in basso si allarga nell'ampolla rettale "
          "prima di continuare nel canale anale.",
          name_it="Retto", name_la="Rectum", region="Pelvi", tissue="Serosa", source="za")
    P.add("Anal canal", anal_canal, "Sigmoid colon",
          "Ultimo tratto del tubo digerente, lungo da 2,5 a 4 cm, che dal pavimento pelvico scende in basso e indietro fino all'ano. "
          "Nella metà superiore la mucosa forma le colonne anali, unite in basso dalle valvole anali lungo la linea pettinata; più in "
          "basso il rivestimento diventa gradualmente cute.",
          name_it="Canale anale", name_la="Canalis analis", region="Pelvi", tissue="Mucosa")
    g = np.linspace(0, 2 * np.pi, 40, endpoint=False)[None]

    def internal():
        c, u, L = canal_line(4, 32, 30)
        u = u[:, None]
        ri = 15.4 + (7.0 - 15.4) * ease(u, 0, 10) + .15
        th = 1.0 + 3.0 * ease(u, 5, 15) - 2.2 * ease(u, 29, 32)
        return sleeve(c, (ri + th) * np.ones_like(g), ri * np.ones_like(g))
    P.add("Internal anal sphincter", internal, "External anal sphincter.l",
          "Anello di muscolatura liscia spesso alcuni millimetri, formato dall'ispessimento dello strato circolare del retto attorno ai "
          "due terzi superiori del canale anale. Involontario e contratto a riposo, garantisce gran parte della chiusura dell'ano.",
          name_it="Sfintere interno dell'ano", name_la="Sphincter internus ani", system="Muscoli", region="Pelvi", tissue="Muscle",
          material="Orbicularis/Constrictor")

    def external():
        c, u, L = canal_line(11, 38, 34)
        u = u[:, None]
        ri = 11.3 - 3.2 * ease(u, 30, 34)
        # deep, superficial and subcutaneous parts: two shallow waists
        th = 4.6 + .7 * np.cos((u - 11) / 27 * 6 * np.pi) - 2.6 * ease(u, 35.5, 38) - 2.0 * (1 - ease(u, 11, 13.5))
        # the superficial part is drawn out towards perineal body and coccyx
        ends = np.abs(np.sin(g)) ** 6 * np.exp(-((u - 24) / 6) ** 2) * 6.5
        return sleeve(c, ri + th + ends, ri * np.ones_like(g))
    P.add("External anal sphincter", external, "External anal sphincter.l",
          "Anello di muscolo striato che circonda i due terzi inferiori del canale anale, attorno allo sfintere interno. È teso fra il "
          "corpo perineale e il legamento anococcigeo e chiude volontariamente l'ano; lo innerva il nervo pudendo.",
          name_it="Sfintere esterno dell'ano", name_la="Sphincter externus ani", region="Pelvi", tissue="Muscle",
          replaces=["External anal sphincter.l", "External anal sphincter.r"])


if want("Caecum", "Ascending colon", "Descending colon", "Sigmoid colon", "Transverse colon", "taenia", "Vermiform appendix"):
    colon()
if want("Rectum", "Anal canal", "Internal anal sphincter", "External anal sphincter"):
    anorectal()


# ------------------------------------------------------------------ bile ducts and gut openings

DUCT_TOP = np.array([-23.6, -44.0, 1168.5])  # confluence of the hepatic ducts, porta hepatis
DUCT_JOIN = np.array([-22.6, -28.6, 1142.6])  # the cystic duct joins
PAPILLA = np.array([-43.3, -25.2, 1092.8])  # opening left by Z-Anatomy in the medial wall of the duodenum
PAPILLA_AXIS = unit(np.array([-.84, .53, -.08]))  # noqa: F405  into the lumen


def biliary():
    P.add("Common hepatic duct", lambda: tube([DUCT_TOP + [0, -.4, .8], [-23.0, -42.2, 1161], [-21.9, -37.6, 1154.5],  # noqa: F405
                                               [-21.4, -32.6, 1148.4], DUCT_JOIN], [2.6, 2.7, 2.8, 2.8, 2.9], 14, 1.6), "Bile duct",
          "Condotto di circa 3-4 cm che nasce all'ilo del fegato dall'unione dei dotti epatici destro e sinistro. Scende nel margine "
          "libero del piccolo omento, davanti alla vena porta, fino a ricevere il dotto cistico.",
          name_it="Dotto epatico comune", name_la="Ductus hepaticus communis", tissue="Vessel", group="Extrahepatic bile ducts")
    P.add("Bile duct", lambda: tube([DUCT_JOIN, [-24.4, -23.0, 1137], [-27.4, -17.2, 1128.5], [-29.3, -16.6, 1118], [-30.6, -19.0, 1108],  # noqa: F405
                                     [-34.6, -22.0, 1099.5], PAPILLA - PAPILLA_AXIS * 1.0], [3.2, 3.3, 3.3, 3.2, 3.0, 2.6, 1.9], 14, 2.0),
          "Bile duct",
          "Condotto di circa 7,5 cm, detto anche coledoco, che comincia dove il dotto cistico raggiunge il dotto epatico comune. Passa "
          "dietro la prima parte del duodeno e la testa del pancreas e sbocca, di solito insieme al dotto pancreatico, nella papilla "
          "duodenale maggiore.",
          name_it="Dotto coledoco", name_la="Ductus biliaris", tissue="Vessel", group="Extrahepatic bile ducts", replaces=["Bile duct"])

    def cystic():
        c = spline([[-31.6, -41.0, 1156.6], [-29.0, -37.6, 1160.6], [-26.2, -34.2, 1160.2], [-26.2, -31.4, 1154.6],  # noqa: F405
                    [-25.8, -29.6, 1148.6], DUCT_JOIN + [-.6, .3, -1.2]], 90)
        u = np.linspace(0, 1, 90)[:, None]
        g = np.linspace(0, 2 * np.pi, 14, endpoint=False)[None]
        # the spiral fold shows outside as a twisted constriction, deepest at the neck
        r = 1.75 + .35 * np.cos(g - u * 13 * np.pi) * (1 - .75 * ease(u, .35, .9))
        return lathe(c, r, 14)
    P.add("Cystic duct", cystic, "Bile duct",
          "Condotto tortuoso lungo 2-4 cm che unisce il collo della cistifellea al dotto epatico comune. All'interno una plica a "
          "spirale lo mantiene pervio e lascia passare la bile nei due sensi.",
          name_it="Dotto cistico", name_la="Ductus cysticus", tissue="Vessel", group="Extrahepatic bile ducts")
    P.add("Right hepatic duct", lambda: tube([DUCT_TOP, [-26.6, -45.8, 1171.2], [-30.5, -48.3, 1174.6], [-35.5, -50.0, 1177.5]],  # noqa: F405
                                             [2.2, 1.9, 1.8, 1.6], 12, 1.4), "Bile duct",
          "Breve condotto che raccoglie la bile della parte destra del fegato. All'ilo si unisce al dotto epatico sinistro e forma il "
          "dotto epatico comune.",
          name_it="Dotto epatico destro", name_la="Ductus hepaticus dexter", tissue="Vessel", group="Extrahepatic bile ducts")
    P.add("Left hepatic duct", lambda: tube([DUCT_TOP, [-23.0, -48.6, 1171.6], [-18.2, -54.0, 1176.2], [-11.8, -55.2, 1181.7],  # noqa: F405
                                             [-5.8, -56.1, 1187.2], [.7, -56.8, 1192.2], [5.8, -57.8, 1197.9]],
                                            [2.2, 2.0, 1.9, 1.9, 1.8, 1.7, 1.6], 12, 1.6), "Bile duct",
          "Condotto che raccoglie la bile della parte sinistra del fegato: corre lungo l'ilo, sotto il quarto segmento, ed è più lungo "
          "del destro, con cui forma il dotto epatico comune.",
          name_it="Dotto epatico sinistro", name_la="Ductus hepaticus sinister", tissue="Vessel", group="Extrahepatic bile ducts")


def papilla():
    a = PAPILLA_AXIS
    up = unit(UP - a * (UP @ a))  # noqa: F405
    side = np.cross(a, up)
    fr = [a, side, up]
    o = PAPILLA
    f = blend(1.8, sd_ellipsoid(o + a * .8, (5.6, 2.9, 3.6), fr), sd_ellipsoid(o - a * .3, (1.5, 4.2, 5.4), fr),  # noqa: F405
              sd_tube([o - up * 2.5 + a * .2, o - up * 10.5 - a * .3], [1.5, .6]),  # noqa: F405  longitudinal fold below
              sd_tube([o + up * 3.4 - side * 3.6, o + up * 3.9 + a * 1.6 - side * 1.6, o + up * 3.9 + a * 1.6 + side * 1.6,  # noqa: F405
                       o + up * 3.4 + side * 3.6], [.7, 1.0, 1.0, .7]))  # hood
    hole = sd_ellipsoid(o + a * 6.4, (2.2, .8, 1.1), fr)  # noqa: F405
    return isosurface(minus(f, hole), o - 14, o + 14, .5, tidy=5)  # noqa: F405


def pancreatic_duct():
    """The Z-Anatomy duct passes in front of the duodenum: its last bend is
    led to the papilla, beside the bile duct."""
    v, f = cut(*R.mesh("Pancreatic duct"), [-35.5, 0, 0], [1, 0, 0])  # noqa: F405
    end = v[v[:, 0] < -35.4].mean(0)
    t = PAPILLA - PAPILLA_AXIS * .6 - UP * .9
    return join((v, f), tube([end + [1.2, 0, 0], end, end * .6 + t * .4 + [-1.0, -1.2, -1.2], t], [.75, .85, 1.0, 1.0], 10, 1.0))  # noqa: F405


def pyloric():
    c = np.array([-20.7, -50.3, 1131.5])
    n = unit(np.array([-.65, .75, .09]))  # noqa: F405
    u = np.linspace(-7, 7, 22)[:, None]
    g = np.linspace(0, 2 * np.pi, 40, endpoint=False)[None]
    ro = 11.9 + .55 * np.exp(-(u / 4) ** 2) - 1.0 * ease(np.abs(u), 5, 7)
    ri = 3.6 + 6.9 * (np.abs(u) / 7) ** 1.7 + .5 * np.cos(7 * g) * np.exp(-(u / 4) ** 2)
    return sleeve(c + u * n, ro * np.ones_like(g), ri)


def ileal_papilla():
    """Two lips on the medial wall of the caecum around the end of the ileum."""
    a = ILEAL_AXIS
    o = ILEAL_END + UP * 1.0 + a * 1.0
    up = unit(UP - a * (UP @ a))  # noqa: F405
    side = np.cross(a, up)
    fr = [a, side, up]
    lips = blend(1.5, sd_ellipsoid(o + up * 3.4 + a * 1.0, (9.5, 12.5, 3.6), [unit(a - .28 * up), side, unit(up + .28 * a)]),  # noqa: F405
                 sd_ellipsoid(o - up * 3.4 + a * .6, (9.0, 12.0, 3.4), [unit(a + .28 * up), side, unit(up - .28 * a)]),  # noqa: F405
                 sd_tube([o + side * 10 + a * 2.5, o + side * 15 + a * 3.6 - up], [1.8, .6]),  # noqa: F405  frenula
                 sd_tube([o - side * 10 + a * 2.5, o - side * 15 + a * 3.6 - up], [1.8, .6]))  # noqa: F405
    slit = sd_ellipsoid(o + a * 6, (12, 8.5, 1.1), fr)  # noqa: F405
    return isosurface(minus(lips, slit), o - 24, o + 24, .95, tidy=4)  # noqa: F405


def openings():
    P.add("Major duodenal papilla", papilla, "Duodenum",
          "Piccolo rilievo nella parete posteromediale della parte discendente del duodeno, dove si aprono il coledoco e il dotto "
          "pancreatico. Lo sfintere che li circonda (sfintere di Oddi) regola l'uscita di bile e succo pancreatico.",
          name_it="Papilla duodenale maggiore", name_la="Papilla major duodeni", tissue="Mucosa", parent="Duodenum")
    P.add("Pancreatic duct", pancreatic_duct, "Pancreatic duct",
          "Condotto principale del pancreas: percorre la ghiandola dalla coda alla testa raccogliendo numerosi rami e si apre nella "
          "parte discendente del duodeno, sulla papilla maggiore, di solito insieme al coledoco.",
          name_it="Dotto pancreatico", name_la="Ductus pancreaticus", source="za", replaces=["Pancreatic duct"], parent="Pancreas", tissue="Vessel")
    P.add("Pyloric sphincter", pyloric, "Stomach",
          "Anello ispessito dello strato muscolare circolare al confine tra stomaco e duodeno. Aprendosi e chiudendosi regola il "
          "passaggio graduale del chimo.",
          name_it="Sfintere pilorico", name_la="Sphincter pylori", tissue="Muscle", parent="Stomach", material="Orbicularis/Constrictor")
    P.add("Ileal papilla", ileal_papilla, "Ascending colon",
          "Rilievo a due labbra con cui l'ileo si apre nell'intestino crasso, sul confine tra cieco e colon ascendente. Regola il "
          "passaggio del contenuto intestinale e ne limita il reflusso; nel vivente appare come una papilla arrotondata.",
          name_it="Valvola ileocecale", name_la="Papilla ilealis", tissue="Mucosa")


if want("Common hepatic duct", "Bile duct", "Cystic duct", "Right hepatic duct", "Left hepatic duct"):
    biliary()
if want("Major duodenal papilla", "Pancreatic duct", "Pyloric sphincter", "Ileal papilla"):
    openings()


# ------------------------------------------------------------------ mesenteries

def sheet_grid(G, thick):
    """Closed fold from a rows x columns grid of points."""
    n, m = G.shape[:2]
    v, f = G.reshape(-1, 3), grid_faces(n, m)  # noqa: F405
    return sheet(v, f, np.broadcast_to(thick, (n, m)).ravel())  # noqa: F405


def smooth_grid(G, rounds, free):
    """Laplacian on a grid; `free` rows x cols x 1 weights of the movement."""
    for _ in range(rounds):
        p = np.pad(G, ((1, 1), (1, 1), (0, 0)), mode="reflect", reflect_type="odd")
        G = G + free * .5 * ((p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:]) / 4 - G)
    return G


def front_of(surf, pts, lift):
    """Drops points (x, z) on `surf` seen from the front."""
    out = []
    for x, z in pts:
        h = surf.b.ray_cast(Vector((x, -160, z)), Vector((0, 1, 0)))
        out.append([x, h[0].y - lift if h[0] is not None else np.nan, z])
    out = np.array(out)
    bad = np.isnan(out[:, 1])
    out[bad, 1] = np.interp(np.nonzero(bad)[0], np.nonzero(~bad)[0], out[~bad, 1])
    return out


def lumps(shape, seed, cells=(6, 40), sigma=1.0):
    """Smooth noise in -1..1 (fat between the two layers)."""
    g = np.random.default_rng(seed).uniform(-1, 1, cells)
    a = np.stack([np.interp(np.linspace(0, cells[0] - 1, shape[0]), np.arange(cells[0]), g[:, k]) for k in range(cells[1])], 1)
    return np.stack([np.interp(np.linspace(0, cells[1] - 1, shape[1]), np.arange(cells[1]), a[k]) for k in range(shape[0])])


def mesentery():
    """The fold as a relaxed net between its root and the loops, with the bowel
    and the back wall as obstacles; then the same on a finer mesh, so that no
    long triangle cuts across a loop."""
    wall = mesh_union("Abdominal aorta", "Inferior vena cava (abdominal part)", "Duodenum", "Psoas major.l", "Psoas major.r", "Sacrum",
                      "Iliacus muscle.r", *[a + b for a in ("Common iliac artery", "Common iliac vein") for b in (".l", ".r")])
    cols, rows, n = 280, 26, len(BC)
    s = np.linspace(0, n - 1, cols)
    # root: from the ileocaecal junction to the duodenojejunal flexure
    k = np.linspace(0, 1, 30)[:, None]
    line = np.array([[-62.0, 970.0]]) * (1 - k) + np.array([[22.0, 1078.0]]) * k
    root = gauss(front_of(wall, line, 1.5), 1.2)
    root = np.stack([np.interp(np.linspace(0, 1, cols), np.linspace(0, 1, 30), root[:, c]) for c in range(3)], 1)
    G = np.empty((rows, cols, 3))
    U = np.linspace(0, 1, rows)
    for i, u in enumerate(U):
        c = gauss(BC, 40 * (1 - u) ** 1.7)
        c = np.stack([np.interp(s, np.arange(n), c[:, a]) for a in range(3)], 1)
        w = u ** .9
        G[i] = root * (1 - w) + c * w
    m = 3 * n
    fine, fr = spline(BC, m), np.interp(np.linspace(0, 1, m), np.linspace(0, 1, n), BR)  # noqa: F405
    tree = KDTree(m)
    for i, p in enumerate(fine.tolist()):
        tree.insert(p, i)
    tree.balance()

    def off_gut(p, gap, back=0.0, share=1.0):
        """Points nearer to the axis of the bowel than its radius + gap go out."""
        h = [tree.find(x) for x in p.tolist()]
        j, d = np.array([x[1] for x in h]), np.array([x[2] for x in h])
        need = (fr[j] + gap) * share
        out = unit(p - fine[j] + [0, back, 0])  # noqa: F405
        return p + np.where((d < need)[:, None], out * (need - d)[:, None], 0)

    def off_wall(p):
        q, nn, dist = nearest(wall, p)
        sg = np.where(((p - q) * nn).sum(1) >= 0, dist, -dist)
        return p + np.where((sg < 1.5)[:, None], nn * (1.5 - sg)[:, None], 0)
    rad = np.interp(s, np.arange(n), BR)
    axis = G[-1].copy()
    free = np.ones((rows, cols, 1))
    free[0] = free[-1] = 0
    rounds = 220
    for it in range(rounds):
        p = off_gut(G[1:-1].reshape(-1, 3), 1.0, 2.0, min(1, .25 + it / (.8 * rounds)))  # the hose swells
        if it % 4 == 0 or it > rounds - 6:
            p = off_wall(p)
        G[1:-1] = p.reshape(rows - 2, cols, 3)
        G[-1] = axis + unit(G[-3] - axis) * (rad - .6)[:, None]  # noqa: F405  border of attachment
        if it < rounds - 3:
            G = G + (smooth_grid(G, 1, free) - G) * (1 if it < rounds - 40 else .4)
    t = 2.6 + 1.1 * lumps((rows, cols), 3, (6, 70)) - .9 * U[:, None]
    t[-1] = 1.2
    thick = KDTree(rows * cols)
    for i, p in enumerate(G.reshape(-1, 3).tolist()):
        thick.insert(p, i)
    thick.balance()
    v, f = subdivide(G.reshape(-1, 3), grid_faces(rows, cols), 5.0)  # noqa: F405
    t = np.array([t.flat[thick.find(p)[1]] for p in v.tolist()])
    e, cnt = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0, return_counts=True)
    rim = np.zeros(len(v), bool)
    rim[e[cnt == 1]] = True
    rounds = 60
    for it in range(rounds):
        if it < rounds - 8:
            v = v + (smooth(v, f, 1, .5, rim) - v) * (1 - it / rounds)  # noqa: F405
        p = off_gut(v, .9)
        if it % 5 == 0 or it >= rounds - 8:
            p = off_wall(p)
        v = np.where(rim[:, None], v, p)
    return sheet(v, f, np.maximum(smooth(t, f, 2), .9))  # noqa: F405


def sigmoid_line():
    v, f = part_of("Descending colon", SIGMOID_CUT, -1)
    v, f = subdivide(v, f, 4)  # noqa: F405
    a = settle([80.0, -13, 947])[0]
    c = march(v, a, -np.array(SIGMOID_CUT[1]) + [0, .1, .1], 5, 34, 40)
    return gauss(c, 1.5), v


def mesosigmoid():
    c, v = sigmoid_line()
    c = resample(c, 90)  # noqa: F405
    wall = mesh_union("Psoas major.l", "Iliacus muscle.l", "Sacrum", "Common iliac artery.l", "Common iliac vein.l", "External iliac artery.l",
                      "External iliac vein.l", "Intervertebral disc L5-S1", "Vertebra L5" if "Vertebra L5" in R.by else "Sacrum")
    # root: an inverted V with its tip where the common iliac artery divides
    key = np.array([[64, 2, 966], [53, -10, 972], [40, -16, 980], [29, -6, 984], [19, 8, 972], [9, 22, 955], [3, 38, 938], [1, 50, 927.0]])
    root = spline(key, 90)  # noqa: F405
    face = union(S("Sacrum"), S("Intervertebral disc L5-S1"), S("Vertebra L5"), S("Psoas major.l"))  # noqa: F405
    y = front_of(face, root[:, [0, 2]], 1.6)[:, 1]
    root[:, 1] = np.where(root[:, 0] < 24, gauss(y[:, None], 2)[:, 0], root[:, 1])
    q, nn, d = nearest(wall, root)
    root = np.where((root[:, 0] < 24)[:, None], root, q + nn * 1.6)
    root = gauss(root, 3)
    sd, q, nn = ug.signed(wall, root)
    root = np.where((sd < 1.5)[:, None], q + nn * 1.6, root)  # noqa: F405
    root = lift_off(root, 1.6, 12)
    rows = 14
    colon_ = outside("Descending colon")
    rect = outside("Sigmoid colon")
    # border of attachment: the side of the colon that faces the root
    bord = []
    for a, b in zip(c, root):
        h = colon_.b.ray_cast(Vector(b), Vector(a - b))
        bord.append(h[0] if h[0] is not None else a)
    bord = gauss(np.array(bord, float), 3)
    U = np.linspace(0, 1, rows)[:, None, None]
    G = root[None] * (1 - U) + bord[None] * U
    free = np.ones((rows, len(c), 1))
    free[0] = free[-1] = 0
    for it in range(25):
        p = G[1:-1].reshape(-1, 3)
        for s in (wall, colon_, rect):
            q, nn, d = nearest(s, p)
            sg = np.where(((p - q) * nn).sum(1) >= 0, d, -d)
            p = p + np.where((sg < 1.4)[:, None], nn * (1.4 - sg)[:, None], 0)
        p = lift_off(p, 1.5)
        G[1:-1] = p.reshape(rows - 2, len(c), 3)
        G = smooth_grid(G, 2, free)
    e = np.linspace(0, 1, len(c))
    t = (2.8 + 1.0 * lumps((rows, len(c)), 5, (5, 22))) * (.45 + .55 * np.minimum(1, 8 * np.minimum(e, 1 - e)))[None]
    return sheet_grid(G, np.maximum(t, .9))


@functools.lru_cache(None)
def meso_appendix_grid():
    """Rows from the terminal ileum to the appendix; the last column is the free border."""
    c = appendix_line()
    rows, cols = 9, 26
    gut = Surf(*bowel_part(0, .12, (False, False)))
    wall = mesh_union("Psoas major.r", "Iliacus muscle.r", "Common iliac artery.r", "External iliac artery.r", "External iliac vein.r", "Common iliac vein.r")
    low = resample(c[3:62], cols)  # noqa: F405
    top = resample(BC[1:5], cols)  # noqa: F405
    top = top + unit(low - top) * 9.0  # noqa: F405
    U = np.linspace(0, 1, rows)[:, None, None]
    G = top[None] * (1 - U) + low[None] * U
    tube_ = Surf(*appendix())
    free = np.ones((rows, cols, 1))
    free[0] = free[-1] = 0
    for _ in range(30):
        p = G[1:-1].reshape(-1, 3)
        for s_, gap in ((gut, 1.3), (wall, 1.6), (outside("Ascending colon"), 1.2)):
            sd, q, n = ug.signed(s_, p)
            p = p + np.where((sd < gap)[:, None], n * (gap - sd)[:, None] * .8, 0)
        G[1:-1] = p.reshape(rows - 2, cols, 3)
        G = smooth_grid(G, 2, free)
    q, n, d = nearest(tube_, G[-2])
    G[-1] = q - n * .4
    q, n, d = nearest(gut, G[1])
    G[0] = q - n * .4
    return G


def meso_appendix():
    G = meso_appendix_grid()
    t = 1.7 + .5 * lumps(G.shape[:2], 8, (5, 14))
    t[-1] = t[0] = 1.0
    return sheet_grid(G, t)


def appendicular_artery():
    """Behind the last ileal loop into the free border of its little fold."""
    G = meso_appendix_grid()
    edge = G[:, -2] * .75 + G[:, -4] * .25
    tip = appendix_line()
    a = np.array([[-51, -19, 1013], [-53, -17, 996], [-52, -15, 981]])
    line = resample(gauss(resample(spline(np.vstack([a, edge[1:-1]]), 80), 60), 1.5), 70)  # noqa: F405
    gut = Surf(*bowel_part(0, 1, (False, False)))
    wall = mesh_union("Psoas major.r", "Iliacus muscle.r", "Right testicular vein", "External iliac artery.r", "Common iliac artery.r")
    for _ in range(40):
        for s_, gap in ((gut, 1.4), (wall, 1.3), (outside("Ascending colon"), 1.3)):
            sd, q, n = ug.signed(s_, line)
            k = sd < gap
            line[k] += n[k] * (gap - sd[k])[:, None] * .7
        line[1:-1] = gauss(line, .8)[1:-1]
    parts = [tube(line, np.linspace(1.15, .8, len(line)), 9, 1.5, smooth_path=False)]  # noqa: F405
    # branches run in the fold to the appendix, the last one to its tip
    for u in (.12, .32, .52, .72):
        j = int(u * (len(G[0]) - 1))
        k = int(np.argmin(np.linalg.norm(line[30:] - G[5, j], axis=1))) + 30
        b = np.array([line[k], line[k] * .5 + G[6, j] * .5, G[-2, j], G[-1, j]])
        parts.append(tube(b, [.65, .6, .5, .35], 7, 1.2))  # noqa: F405
    e = tip[54:66]
    q, n, d = nearest(Surf(*appendix()), e + [3, 1, 6])
    parts.append(tube(np.vstack([line[-1:], q[::3] + n[::3] * .5]), [.75, .7, .6, .5, .35], 7, 1.2))  # noqa: F405
    return join(*parts)  # noqa: F405


def mesenteries():
    P.add("Meso-appendix", meso_appendix, "Meso-appendix",
          "Piccola piega triangolare di peritoneo tra appendice e ultimo tratto dell'ileo.",
          name_it="Mesoappendice", name_la="Mesoappendix", tissue="Fat", replaces=["Meso-appendix"])
    P.add("Appendicular artery", appendicular_artery, "Appendicular artery",
          "Ramo dell'arteria ileocolica: passa dietro l'ultimo tratto dell'ileo e raggiunge l'appendice nel margine libero del mesoappendice. "
          "È quasi sempre l'unica arteria dell'appendice, perciò la sua chiusura durante un'infiammazione può portare a gangrena.",
          name_it="Arteria appendicolare", name_la="Arteria appendicularis", region="Addome", replaces=["Appendicular artery"])
    P.add("Mesentery", mesentery, "Mesocolon",
          "Ampia piega del peritoneo a ventaglio che sospende digiuno e ileo alla parete addominale posteriore, lungo una radice obliqua "
          "di circa 15 cm che va dalla flessura duodenodigiunale alla fossa iliaca destra. Tra i suoi due foglietti corrono i vasi "
          "mesenterici superiori, linfatici, nervi e grasso.",
          name_it="Mesentere", name_la="Mesenterium", tissue="Fat")
    P.add("Sigmoid mesocolon", mesosigmoid, "Mesocolon",
          "Piega del peritoneo che sospende il colon sigmoideo alla parete della pelvi, con una radice a V rovesciata il cui apice sta "
          "presso la divisione dell'arteria iliaca comune sinistra. Contiene i vasi sigmoidei e i vasi rettali superiori.",
          name_it="Mesocolon sigmoideo", name_la="Mesocolon sigmoideum", region="Pelvi", tissue="Fat")


# ------------------------------------------------------------------ stomach and spleen, and the parts of the organs

def side_of(point, normal):
    p, n = np.asarray(point, float), unit(np.asarray(normal, float))  # noqa: F405
    return lambda v: (v - p) @ n


def region_of(s, fields, a=.5, b=.9):
    """Part of the wall of a hollow organ, kept inside that wall so that it
    shows when the part is chosen and never flickers on the organ."""
    v, f = subdivide(s.v, s.f, 4.0)  # noqa: F405
    whole, normal = v, unit(smooth(vnormals(v, f), f, 5))  # noqa: F405
    for q in fields:
        v, f = clip(v, f, q(v))[:2]  # noqa: F405
    # The cut border dips deeper, so that it never pierces the organ.
    m = np.min([q(v) for q in fields], axis=0)
    # Normals of the whole organ: those of the slivers on the cut are wild.
    n = normal[[int(np.argmin(((whole - x) ** 2).sum(1))) for x in v]]
    v = v - n * (.6 * (1 - np.clip(m / 6, 0, 1)))[:, None]
    return shell(Surf(v, f), a, b, n)


def stomach_part(name):
    s = stomach()
    ball = lambda v: 17.0 - np.linalg.norm(v - [11, -17.2, 1199], axis=1)  # noqa: E731
    no_ball = lambda v: -ball(v)  # noqa: E731
    top, notch = side_of([17, 0, 1204], [0, 0, 1]), side_of([19, 0, 1148], [-46, 0, -15])
    low, up = side_of([17, 0, 1204], [0, 0, -1]), side_of([19, 0, 1148], [46, 0, 15])
    return region_of(s, {"Cardia": [ball], "Fundus of stomach": [top, no_ball], "Body of stomach": [low, up, no_ball],
                         "Pyloric part of stomach": [notch]}[name])


def duodenum_part(name):
    s = S("Duodenum")
    flex, low = ([-56, 0, 1121], [.25, 0, 1]), ([-56, 0, 1072], [-.8, 0, 1])
    left = ([9, 0, 1070], [1, 0, .2])
    neg = lambda q: (q[0], -np.array(q[1], float))  # noqa: E731
    west = side_of([-20, 0, 1070], [-1, 0, 0])
    return region_of(s, {"Superior part of duodenum": [side_of(*flex)], "Descending part of duodenum": [side_of(*neg(flex)), side_of(*low), west],
                         "Horizontal part of duodenum": [side_of(*neg(low)), side_of(*neg(left))],
                         "Ascending part of duodenum": [side_of(*left)]}[name], .45, .85)


def pancreas_part(name):
    v, f = R.mesh("Pancreas")
    v = v - unit(smooth(vnormals(v, f), f, 4)) * .8  # noqa: F405
    neck, body, tail = ([-14, 0, 1135], [29, 0, 18]), ([4, 0, 1120], [1, 0, 0]), ([52, 0, 1140], [1, 0, .2])
    for (c, n), sg in {"Head of pancreas": [(neck, -1)], "Neck of pancreas": [(neck, 1), (body, -1)],
                       "Body of pancreas": [(neck, 1), (body, 1), (tail, -1)], "Tail of pancreas": [(tail, 1)]}[name]:
        v, f = cut(v, f, c, sg * unit(np.array(n, float)))  # noqa: F405
    return v, f


def organs():
    P.add("Stomach", lambda: shell(stomach(), 0, 1.3), "Stomach",
          "Parte dilatata del tubo digerente tra esofago e duodeno, nella parte alta e sinistra dell'addome. Raccoglie il cibo, lo rimescola "
          "con il succo gastrico e lo passa poco alla volta al duodeno.",
          name_it="Stomaco", name_la="Gaster", tissue="Serosa", source="za", replaces=["Stomach"])
    P.add("Mucosa of stomach", lambda: shell(stomach(), 1.5, 2.6), "Mucosa of stomach",
          "Rivestimento interno dello stomaco, sollevato in pieghe che si distendono quando l'organo si riempie. Le sue ghiandole producono "
          "acido, enzimi, ormoni e il muco che protegge la parete.",
          name_it="Mucosa gastrica", name_la="Tunica mucosa gastris", tissue="Mucosa", source="za", replaces=["Mucosa of stomach"])
    P.add("Spleen", lambda: (spleen().v, spleen().f), "Spleen",
          "Organo linfatico posto sotto la cupola sinistra del diaframma, tra stomaco, rene e colon. Filtra il sangue, elimina i globuli "
          "rossi invecchiati e partecipa alle difese immunitarie.",
          name_it="Milza", name_la="Splen", source="za", replaces=["Spleen"])


def organ_parts():
    for make, organ, tissue, items in (
        (stomach_part, "Stomach", "Serosa", (
            ("Cardia", "Cardias", "Cardia",
             "Zona dello stomaco che circonda lo sbocco dell'esofago, alcuni centimetri sotto il diaframma."),
            ("Fundus of stomach", "Fondo dello stomaco", "Fundus gastricus",
             "Parte dello stomaco a cupola che sale oltre il livello del cardias, sotto il diaframma. In piedi raccoglie di solito l'aria inghiottita."),
            ("Body of stomach", "Corpo dello stomaco", "Corpus gastricum",
             "Parte più ampia dello stomaco, tra il fondo e l'incisura angolare. Le sue ghiandole producono gran parte dell'acido e del pepsinogeno."),
            ("Pyloric part of stomach", "Parte pilorica dello stomaco", "Pars pylorica",
             "Ultima parte dello stomaco, dall'incisura angolare al piloro: comprende l'antro e il canale pilorico. Tritura il cibo e lo spinge nel duodeno."))),
        (duodenum_part, "Duodenum", "Serosa", (
            ("Superior part of duodenum", "Parte superiore del duodeno", "Pars superior duodeni",
             "Primo tratto del duodeno, lungo circa 5 cm, dal piloro al collo della cistifellea. L'inizio, più largo, è detto bulbo ed è una sede comune di ulcera."),
            ("Descending part of duodenum", "Parte discendente del duodeno", "Pars descendens duodeni",
             "Secondo tratto del duodeno, lungo 7-10 cm, che scende a destra della testa del pancreas. Vi sboccano il coledoco e i dotti pancreatici."),
            ("Horizontal part of duodenum", "Parte orizzontale del duodeno", "Pars horizontalis duodeni",
             "Terzo tratto del duodeno: passa da destra a sinistra davanti alla vena cava inferiore e all'aorta e dietro i vasi mesenterici superiori."),
            ("Ascending part of duodenum", "Parte ascendente del duodeno", "Pars ascendens duodeni",
             "Ultimo tratto del duodeno, lungo pochi centimetri: sale a sinistra dell'aorta fino alla flessura duodenodigiunale, dove comincia il digiuno."))),
        (pancreas_part, "Pancreas", "Gland", (
            ("Head of pancreas", "Testa del pancreas", "Caput pancreatis",
             "Parte più larga del pancreas, accolta nella curva del duodeno. In basso si prolunga nel processo uncinato, dietro i vasi mesenterici superiori."),
            ("Neck of pancreas", "Collo del pancreas", "Collum pancreatis",
             "Breve tratto ristretto tra testa e corpo, davanti all'origine della vena porta."),
            ("Body of pancreas", "Corpo del pancreas", "Corpus pancreatis",
             "Parte del pancreas che incrocia l'aorta e la colonna vertebrale e sale verso sinistra, dietro lo stomaco."),
            ("Tail of pancreas", "Coda del pancreas", "Cauda pancreatis",
             "Estremità sinistra del pancreas, che si avvicina all'ilo della milza. Contiene molte isole di Langerhans, che producono insulina e altri ormoni.")))):
        for en, it, la, text in items:
            P.add(en, lambda en=en, make=make: make(en), organ, text, name_it=it, name_la=la, tissue=tissue, source="za", parent=organ)


if want("Stomach", "Mucosa of stomach", "Spleen"):
    organs()
if want("Cardia", "Fundus of stomach", "Superior part of duodenum", "Head of pancreas", "part of"):
    organ_parts()


# ------------------------------------------------------------------ omental appendices

def fat_drop(seed):
    """One appendix: stalk at the origin, body hanging along -z."""
    g = np.random.default_rng(seed)
    L = g.uniform(12, 22)
    n = int(g.integers(4, 7))
    z = np.linspace(.34, .9, n) * L
    bend = g.uniform(-.22, .22)
    c = np.stack([g.uniform(-.5, .5, n), bend * z + g.uniform(-2.4, 2.4, n), -z], 1)
    r = g.uniform(3.2, 4.8, n) * np.interp(np.linspace(0, 1, n), [0, .45, 1], [.85, 1.15, .9])
    f = blend(1.3, sd_tube([[0, 0, 1.5], [0, 0, -.35 * L]], [2.2, 2.6]), *[sd_ellipsoid(a, (b * .62, b, b * 1.05)) for a, b in zip(c, r)])  # noqa: F405
    return isosurface(f, [-10, -14, -L - 9], [10, 14, 6], 1.6, tidy=3)  # noqa: F405


def appendices():
    """Hang from the free and the omental taenia, where the colon looks into
    the abdomen; most of them on sigmoid and transverse colon."""
    drops = [fat_drop(k) for k in range(9)]
    g = np.random.default_rng(11)
    lines = Surf(*join((taenia("Free taenia").v, taenia("Free taenia").f), (taenia("Omental taenia").v, taenia("Omental taenia").f)))  # noqa: F405
    solid = [stomach(), spleen(), S("Pancreas"), S("Gallbladder"), LIVER, S("Duodenum"), KIDNEYS, ug.bladder(), Surf(*appendix()),
             mesh_union("Iliacus muscle.l", "Iliacus muscle.r", "Psoas major.l", "Psoas major.r"), Surf(*bowel_part(0, 1, (False, False)))]
    thin = mesh_union("Greater omentum", "Transversalis fascia")
    colon_ = union(*[outside(k) for k in ("Ascending colon", "Transverse colon", "Descending colon", "Sigmoid colon")])  # noqa: F405
    brim = settle(SIGMOID_CUT[0])[0]
    out, taken = [], []
    for name, test, want_n in (("Descending colon", lambda p: (p - brim) @ SIGMOID_CUT[1] < 4, 24), ("Transverse colon", lambda p: True, 24),
                               ("Descending colon", lambda p: (p - brim) @ SIGMOID_CUT[1] > 12, 9), ("Ascending colon", lambda p: True, 7)):
        w_ = bowel_wall(name)
        v, f = subdivide(w_.v, w_.f, 5.0)  # noqa: F405
        n = vnormals(v, f)  # noqa: F405
        got = 0
        for i in g.permutation(len(v)):
            if got == want_n:
                break
            p, m = v[i], n[i]
            if not test(p) or m[1] > (.35 if name[0] == "T" or p[2] < brim[2] else -.1) or not 3.5 < lines.near(p)[2] < 11:
                continue
            if taken and min(np.linalg.norm(p - q) for q in taken) < 11:
                continue
            h = colon_.b.ray_cast(Vector(p + m * .3), Vector(m), 60)
            if h[0] is not None:  # inner face of the wall, or a cleft
                continue
            for _ in range(5):
                # hangs, or lies on the bowel where that is below it
                down = -UP + m * m[2]
                if m[2] > .75:
                    down = np.array([0, -1.0, 0]) + m * m[1]
                elif m[2] < -.6:
                    down = -UP
                z = -unit(unit(down) + g.uniform(.2, .55) * m + g.normal(0, .3, 3))  # noqa: F405
                x = unit(m - z * (m @ z))  # noqa: F405
                y = np.cross(z, x)
                dv, df = drops[int(g.integers(len(drops)))]
                sc = g.uniform(.65, 1.15)
                w = p + sc * (dv[:, :1] * x + dv[:, 1:2] * y + dv[:, 2:] * z)
                far = w[dv[:, 2] < -5]
                smp = far[:: max(1, len(far) // 24)]
                if thin.dist(smp).min() < .6 or filled()(smp).min() < .3 or max(ug.signed(o, smp)[0].min() < .5 for o in solid) or \
                        ug.signed(KIDNEYS, smp)[0].min() < 9:
                    continue
                if (ug.signed(colon_, smp)[0] < -.5).mean() > .2:
                    continue
                taken.append(p)
                out.append((w, df))
                got += 1
                break
        print("  appendices on %s: %d of %d" % (name, got, want_n))
    return join(*out)  # noqa: F405


if want("Mesentery", "Sigmoid mesocolon", "Meso-appendix", "Appendicular artery"):
    mesenteries()
if want("Omental appendices"):
    P.add("Omental appendices", appendices, "Transverse colon",
          "Piccole borse di peritoneo piene di grasso, lunghe in media 1-3 cm, che pendono dalla superficie del colon accanto alle tenie; "
          "sono più numerose sul trasverso e sul sigmoideo e mancano sul retto. Con le tenie e le haustra distinguono il crasso dal tenue.",
          name_it="Appendici epiploiche", name_la="Appendices omentales", tissue="Fat")


# ------------------------------------------------------------------ parietal peritoneum

def box_blur(a, r):
    """Mean over a cube of 2r+1 cells, three times (close to a Gauss filter)."""
    for _ in range(3):
        for k in range(3):
            c = np.cumsum(np.pad(a, [(r + 1, r) if j == k else (0, 0) for j in range(3)], mode="edge"), axis=k)
            n = a.shape[k]
            a = (np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), k) - np.take(c, np.arange(n), k)) / (2 * r + 1)
    return a


def spread_out(d, step, rounds):
    """City-block-free distance growth: how far every cell lies from the ones at 0."""
    w = [(np.array(o), step * np.linalg.norm(o)) for o in np.ndindex(3, 3, 3) if o != (1, 1, 1)]
    for _ in range(rounds):
        e = np.pad(d, 1, constant_values=1e3)
        d = np.minimum(d, np.min([e[tuple(slice(o[k], o[k] + d.shape[k]) for k in range(3))] + step * np.linalg.norm(o - 1.0) for o, _ in w], axis=0))
    return d


def parietal_peritoneum():
    """The space where the bowel lies, grown from its middle until it meets the
    walls, the diaphragm and the organs behind the peritoneum."""
    step = 4.0
    lo, hi = np.array([-140.0, -110, 850]), np.array([140.0, 76, 1262])
    walls = [S(n + e) for n in ("Psoas major", "Iliacus muscle", "Hip bone", "Quadratus lumborum muscle", "Transversus abdominis muscle",
                                "Internal abdominal oblique muscle", "External abdominal oblique muscle", "Rectus abdominis muscle", "Common iliac artery",
                                "Common iliac vein", "External iliac artery", "External iliac vein") for e in (".l", ".r")]
    walls += [S(n) for n in ("Sacrum", "Vertebra L5", "Vertebra L4", "Vertebra L3", "Vertebra L2", "Vertebra L1", "Vertebra T12", "Abdominal aorta",
                             "Inferior vena cava (abdominal part)", "Duodenum", "Pancreas")]
    walls += [ug.kidney_surf("l"), ug.kidney_surf("r"), ug.suprarenal_surf("l"), ug.suprarenal_surf("r"), ug.bladder(), outside("Ascending colon"),
              outside("Descending colon"), outside("Sigmoid colon")]
    a = ug.Grid(union(*walls), lo, hi, step, 40)  # noqa: F405
    b = ug.Grid(mesh_union("Diaphragm", "Transversalis fascia"), lo, hi, step, 40, signed=False)  # noqa: F405
    d = np.minimum(a.d, b.d)
    x, y, z = np.meshgrid(*[lo[k] + step * np.arange(d.shape[k]) for k in range(3)], indexing="ij")
    # descending part of the sigmoid hangs inside; below the brim the bag ends on bladder and rectum
    d = np.where(z < 868, -1, d)
    d[y > np.interp(z, [940, 975, 1100, 1140], [48, 12, 8, 70])] = -1
    d[((z > 1236) & (np.abs(x) < 34)) | ((z < 930) & (np.abs(x) > np.interp(z, [860, 930], [28, 52])))] = -1
    # nothing behind the wall as seen from the middle of the belly
    shell_ = union(*walls[:20], S("Diaphragm"), S("Transversalis fascia"))  # noqa: F405
    for i in np.argwhere(d > 0):
        q = lo + step * i
        o = np.array([35.0 * np.sign(q[0] + .1), -38, np.clip(q[2], 905, 1165)])
        w = q - o
        L = np.linalg.norm(w)
        if L > 1 and shell_.b.ray_cast(Vector(o), Vector(w / L), L)[0] is not None:
            d[tuple(i)] = -1
    core = d > 10.5  # an opening: narrow gaps between the walls do not let it out
    seed = np.zeros_like(core)
    seed[tuple(((np.array([0, -55, 1010]) - lo) / step).astype(int))] = True
    seed = seed | (core & (np.linalg.norm(np.stack([x, y + 55, z - 1010]), axis=0) < 14))
    while True:
        n = seed.copy()
        for k in range(3):
            for s_ in (1, -1):
                n |= np.roll(seed, s_, k)
        n &= core
        if n.sum() == seed.sum():
            break
        seed = n
    out = spread_out(np.where(seed, 0.0, 1e3), step, 6)
    f = box_blur(np.clip(out - 9.4, -10, 14), 2)
    a.d = f
    v, f = isosurface(a, lo + 1, hi - 1, 4.0, tidy=8)  # noqa: F405
    print("  peritoneal bag %.1f l" % (volume(v, f) / 1e6))  # noqa: F405
    return sheet(v, f, .8)  # noqa: F405


if want("Parietal peritoneum"):
    P.add("Parietal peritoneum", parietal_peritoneum, "Greater omentum",
          "Membrana sierosa sottile che riveste dall'interno le pareti dell'addome e parte della pelvi. Passando sugli organi diventa peritoneo "
          "viscerale; tra i due foglietti resta uno spazio virtuale con poco liquido, la cavità peritoneale. Dietro di esso stanno reni, "
          "pancreas, gran parte del duodeno e i grandi vasi.",
          name_it="Peritoneo parietale", name_la="Peritoneum parietale", tissue="Serosa", region="Addome")


# ------------------------------------------------------------------ ligaments of liver and spleen

LIVER_LINE = np.array([[9, -31, 1239], [8, -46, 1243.5], [5.5, -66, 1243.5], [2.9, -82.6, 1237.5], [.9, -92, 1229.6], [-.5, -96.4, 1221.6],
                       [-1.8, -97.7, 1205], [-2.5, -96, 1189], [-3.2, -94, 1175], [-2.6, -89.5, 1160.0]])  # between segments IV and II-III
NAVEL = np.array([1.5, -83.0, 1019.0])  # inner face of the abdominal wall behind the umbilicus


def on(surf, pts, lift=0.0):
    q, n, d = nearest(surf, pts)
    return q + n * lift


def round_line(n):
    """Umbilicus -> notch of the liver -> left branch of the portal vein."""
    wall, om = S("Transversalis fascia"), S("Greater omentum")
    z = np.linspace(1019, 1146, 16)
    u = (z - 1019) / 127
    free = np.stack([1.5 - 13 * np.sin(np.pi * u ** .8) - 4 * u, np.zeros(16), z], 1)
    for k in range(16):  # just behind the wall
        h = wall.b.ray_cast(Vector((free[k, 0], -40, z[k])), Vector((0, -1, 0)))
        y = (h[0].y if h[0] is not None else -88) + 3.0
        o = om.b.ray_cast(Vector((free[k, 0], -140, z[k])), Vector((0, 1, 0)))
        free[k, 1] = min(y, o[0].y - 2.6) if o[0] is not None else y  # in front of the greater omentum
    free[:, 1] = gauss(free[:, 1:2], 1.5)[:, 0]
    free[0] = NAVEL
    fissure = [[-2.6, -87.0, 1156.0], [-1.2, -80.0, 1163.5], [1.0, -72.0, 1169.0], [3.0, -58, 1172.0], [4.2, -49, 1174.0], [4.8, -43, 1177]]
    return spline(np.vstack([free, fissure]), n)  # noqa: F405


def falciform():
    n = 110
    liver, dia = LIVER, mesh_union("Diaphragm", "Transversalis fascia")
    top = on(liver, spline(LIVER_LINE, 60))  # noqa: F405
    rd = round_line(200)
    rd = rd[: int(np.argmin(np.linalg.norm(rd - np.array([-2.6, -88, 1158]), axis=1)))][::-1]
    low = resample(rd, 60)  # noqa: F405
    edge = gauss(resample(np.vstack([top, low[2:]]), n), 1.0)  # noqa: F405
    # parietal border: diaphragm above the liver, wall of the abdomen below it
    out = np.empty_like(edge)
    for k, a in enumerate(edge):
        d = dia.near(a)[2]
        if a[2] > 1160:
            m = unit(a - liver.v.mean(0))  # noqa: F405
            out[k] = a + m * np.clip(d, 2.6, 6) + [3.0, 0, 0]
        else:
            t = (1160 - a[2]) / 141
            x = 9.0 * np.sin(np.pi * min(1, t * .9 + .1)) ** .8 * max(0, 1 - t) ** .3
            h = dia.b.ray_cast(Vector((x, -40, a[2])), Vector((0, -1, 0)))
            out[k] = [x, (h[0].y if h[0] is not None else a[1] - 3) + .5, a[2] + 5]
    out = gauss(out, 2.5)
    U = np.linspace(0, 1, 9)[:, None, None]
    G = edge[None] * (1 - U) + out[None] * U
    G[1:-1, :, 1] += .8 * np.sin(np.pi * U[1:-1, :, 0])
    t = np.full((9, n), .9)
    t[0, :] = 1.2
    return sheet_grid(G, t)


def ridge(pts, height, lean):
    """Peritoneal reflection: a low fold along a line of the liver surface,
    rising to the diaphragm."""
    liver, dia = LIVER, S("Diaphragm")
    n = max(12, int(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() / 2.2))
    c = gauss(on(liver, spline(pts, n)), 1.5)  # noqa: F405
    q, m, d = nearest(liver, c)
    c = q - m * .3
    m = unit(gauss(m, 2))  # noqa: F405
    gap = nearest(dia, c)[2]
    h = gauss(np.clip(gap, height[0], height[1])[:, None], 3)
    e = np.linspace(0, 1, n)[:, None]
    h = h * np.minimum(1, np.minimum(e, 1 - e) * 14 + .35)
    side = unit(np.cross(np.gradient(c, axis=0), m)) * lean  # noqa: F405
    U = np.linspace(0, 1, 5)[:, None, None]
    G = c[None] + U * (m * h)[None] + U ** 2 * (side * h)[None]
    return sheet_grid(G, 1.1 - .4 * np.broadcast_to(U[..., 0], (5, n)))


CORONARY_A = [[6, -31, 1240], [-10, -29, 1248], [-26, -20, 1252], [-45, 8, 1251], [-62, 24, 1245], [-82, 32, 1233], [-97, 29, 1212], [-104, 24, 1192]]
CORONARY_P = [[-104, 27, 1184], [-94, 40, 1180], [-76, 52, 1181], [-56, 54, 1184], [-39, 42, 1187], [-29, 14, 1184], [-24, -4, 1180]]
RIGHT_TRI = [[-97, 31, 1206], [-104, 27, 1194], [-107, 21, 1184], [-104, 28, 1180], [-96, 38, 1180.5]]
LEFT_TRI_A = [[8, -30, 1240], [24, -22, 1243], [44, -13, 1243], [64, -9, 1240], [80, -13, 1232]]
LEFT_TRI_P = [[80, -11, 1230], [62, -3, 1236], [44, -4, 1238], [28, -12, 1237], [12, -22, 1232]]


def teres():
    u = np.linspace(0, 1, 90)
    return lathe(round_line(90), 2.0 + .25 * np.sin(u * 60) + .5 * np.exp(-(u / .05) ** 2), 12)


def liver_ligaments():
    P.add("Falciform ligament", falciform, "Lesser omentum",
          "Sottile piega peritoneale a forma di falce che unisce la faccia anteriore e superiore del fegato al diaframma e alla parete "
          "addominale, fino all'ombelico. Separa in superficie il lobo sinistro dal destro e nel suo margine libero corre il legamento "
          "rotondo.",
          name_it="Legamento falciforme del fegato", name_la="Ligamentum falciforme", tissue="Serosa")
    P.add("Round ligament of liver", teres, "Lesser omentum",
          "Cordone fibroso che va dall'ombelico alla faccia viscerale del fegato, dove raggiunge il ramo sinistro della vena porta. È il "
          "residuo della vena ombelicale del feto e decorre nel margine libero del legamento falciforme.",
          name_it="Legamento rotondo del fegato", name_la="Ligamentum teres hepatis", tissue="Tendon", system="Organi")
    P.add("Coronary ligament", lambda: join(ridge(CORONARY_A, (3, 7), .5), ridge(CORONARY_P, (3, 8), -.5)), "Lesser omentum",  # noqa: F405
          "Riflessione del peritoneo tra il diaframma e la faccia posterosuperiore del fegato. I suoi foglietti anteriore e posteriore "
          "delimitano l'area nuda, dove il fegato aderisce al diaframma senza rivestimento sieroso.",
          name_it="Legamento coronario del fegato", name_la="Ligamentum coronarium", tissue="Serosa")
    P.add("Right triangular ligament", lambda: ridge(RIGHT_TRI, (6, 13), .1), "Lesser omentum",
          "Piccola piega in cui si riuniscono, all'estremità destra dell'area nuda, i foglietti anteriore e posteriore del legamento "
          "coronario. Fissa il lobo destro del fegato al diaframma.",
          name_it="Legamento triangolare destro del fegato", name_la="Ligamentum triangulare dextrum", tissue="Serosa")
    P.add("Left triangular ligament", lambda: join(ridge(LEFT_TRI_A, (4, 9), .3), ridge(LEFT_TRI_P, (4, 9), -.3)), "Lesser omentum",  # noqa: F405
          "Piega peritoneale che unisce la faccia superiore del lobo sinistro del fegato al diaframma. È più ampia della destra e in "
          "chirurgia si taglia per mobilizzare il lobo sinistro.",
          name_it="Legamento triangolare sinistro del fegato", name_la="Ligamentum triangulare sinistrum", tissue="Serosa")


def fold_between(a, b, sa, sb, avoid, n=46, rows=11, thick=1.6, bow=(0, 0, 0), seed=1, clear=.7):
    """Peritoneal fold from the line `a` on organ `sa` to `b` on `sb`."""
    A, B = on(sa, spline(a, n)), on(sb, spline(b, n))  # noqa: F405
    A, B = gauss(A, 1.5), gauss(B, 1.5)
    U = np.linspace(0, 1, rows)[:, None, None]
    G = A[None] * (1 - U) + B[None] * U + np.asarray(bow, float) * np.sin(np.pi * U)
    free = np.ones((rows, n, 1))
    free[0] = free[-1] = 0
    for _ in range(30):
        p = G[1:-1].reshape(-1, 3)
        for s_ in avoid:
            q, m, d = nearest(s_, p)
            sg = np.where(((p - q) * m).sum(1) >= 0, d, -d)
            p = p + np.where((sg < clear)[:, None], m * (clear - sg)[:, None], 0) * .7
        G[1:-1] = p.reshape(rows - 2, n, 3)
        G = smooth_grid(G, 1, free)
    e = np.linspace(0, 1, n)
    t = thick * (1 + .35 * lumps((rows, n), seed, (5, 14))) * np.minimum(1, .4 + 8 * np.minimum(e, 1 - e))[None]
    return sheet_grid(G, t)


def spleen_ligaments():
    sp, st, kd = spleen(), stomach(), ug.kidney_surf("l")
    P.add("Gastrosplenic ligament", lambda: fold_between(
        [[90, -40, 1136], [96, -34, 1147], [100, -29, 1160], [101, -25, 1172], [100, -20, 1184], [96, -14, 1196], [87, -6, 1206]],
        [[84, -8, 1143], [90, -6, 1152], [91, -3, 1161], [91, 1, 1170], [89, 5, 1179], [82, 11, 1188], [73, 17, 1195]], st, sp, [st, sp]), "Greater omentum",
          "Piega peritoneale tesa tra la grande curvatura dello stomaco e l'ilo della milza, continua in basso con il grande omento. "
          "Contiene i vasi gastrici brevi e i vasi gastroepiploici di sinistra.",
          name_it="Legamento gastrosplenico", name_la="Ligamentum gastrosplenicum", tissue="Fat")
    P.add("Splenorenal ligament", lambda: fold_between(
        [[84, 6, 1139], [84, 9, 1149], [86, 11, 1160], [84, 14, 1171], [78, 19, 1181]],
        [[70, 6, 1130], [66, 4, 1140], [63, 5, 1149], [62, 8, 1157], [60, 14, 1163.5]], sp, kd,
        [sp, kd, S("Pancreas")], bow=(0, -2, 0), seed=2), "Greater omentum",
          "Piega peritoneale che unisce l'ilo della milza alla faccia anteriore del rene sinistro. Tra i suoi foglietti passano i vasi "
          "splenici e termina la coda del pancreas.",
          name_it="Legamento splenorenale", name_la="Ligamentum splenorenale", tissue="Fat")


if want("Falciform ligament", "Round ligament of liver", "Coronary ligament", "triangular ligament"):
    liver_ligaments()
if want("Gastrosplenic ligament", "Splenorenal ligament"):
    spleen_ligaments()


# ------------------------------------------------------------------ mouth and throat

def pad(base, top):
    """Closed cushion between two grids of the same size."""
    n, m = base.shape[:2]
    f = grid_faces(n, m)  # noqa: F405
    i = np.arange(n * m).reshape(n, m)
    rim = np.concatenate([i[0, :-1], i[:-1, -1], i[-1, :0:-1], i[:0:-1, 0]])
    a, b = rim, np.roll(rim, -1)
    k = n * m
    f = np.vstack([f[:, ::-1], f + k, np.stack([a, b, b + k], 1), np.stack([a, b + k, a + k], 1)])
    v = np.vstack([base.reshape(-1, 3), top.reshape(-1, 3)])
    if volume(v, f) < 0:  # noqa: F405
        f = f[:, ::-1]
    return v, f


def cast(surf, o, d):
    """First hit from o along d (rays that miss give nan)."""
    h = surf.b.ray_cast(Vector(o), Vector(d).normalized())
    return np.array(h[0] if h[0] is not None else (np.nan,) * 3, float)


def loops(rings):
    """Closed surface through closed curves (rows x points x 3), flat ends."""
    g = np.asarray(rings, float)
    n, m = g.shape[:2]
    j = np.arange(m)
    k = (np.arange(n - 1)[:, None] * m)
    a, b = (k + j).ravel(), (k + (j + 1) % m).ravel()
    e = (n - 1) * m
    f = np.vstack([np.stack([a, b, b + m], 1), np.stack([a, b + m, a + m], 1), np.stack([np.full(m, n * m), (j + 1) % m, j], 1),
                   np.stack([np.full(m, n * m + 1), e + j, e + (j + 1) % m], 1)])
    v = np.vstack([g.reshape(-1, 3), g[0].mean(0), g[-1].mean(0)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])  # noqa: F405


def dome(n, m, power=.5):
    """1 in the middle of a grid, 0 on its border."""
    a, b = np.linspace(-1, 1, n)[:, None], np.linspace(-1, 1, m)[None]
    return (np.maximum(0, 1 - a ** 4) * np.maximum(0, 1 - b ** 4)) ** power


def round_corners(n, m, r=.75):
    """Coordinates -1..1 of a grid with a rounded outline."""
    a, b = np.meshgrid(np.linspace(-1, 1, n), np.linspace(-1, 1, m), indexing="ij")
    k = np.sqrt(1 - r * b ** 2 / 2), np.sqrt(1 - r * a ** 2 / 2)
    return a * k[0], b * k[1]


LIP_X = 30.0
SKIN_UP = ([0, 5, 10, 15, 20, 25, 30], [-100.2, -99.0, -97.0, -94.3, -90.4, -85.8, -83.5])
SKIN_LOW = ([0, 5, 10, 15, 20, 25, 30], [-96.2, -95.6, -93.4, -89.8, -85.6, -82.6, -81.0])


def lip(upper):
    """Vermilion part of a lip: a soft roll between the skin around the mouth
    and the front teeth."""
    m, k = 81, 26
    x = LIP_X * np.sin(np.linspace(-1, 1, m) * np.pi / 2)
    ax = np.abs(x)
    w = np.maximum(0, 1 - (ax / (LIP_X + .4)) ** 2)
    line = 1531.0 - .9 * np.exp(-(x / 4) ** 2) + .5 * np.exp(-((ax - 9) / 5) ** 2) - .9 * (ax / LIP_X) ** 3
    if upper:
        height = 8.6 * w ** .75 + .9 * np.exp(-((ax - 5) / 3) ** 2) - .5 * np.exp(-(x / 2.2) ** 2)
        front = gauss(np.interp(ax, *SKIN_UP)[:, None], 2)[:, 0] - 1.6 * w ** .5
    else:
        height = -8.9 * w ** .7
        front = gauss(np.interp(ax, *SKIN_LOW)[:, None], 2)[:, 0] - 2.0 * w ** .5
    depth = 3.2 + 4.4 * w ** .6
    if not upper:
        depth = depth - .8 * w
    g = np.linspace(0, 2 * np.pi, k, endpoint=False)
    c, s = np.cos(g), np.sin(g)
    e = 2 / 2.5
    yy, zz = np.sign(c) * np.abs(c) ** e, np.sign(s) * np.abs(s) ** e
    rows = []
    for i in range(m):
        h = abs(height[i]) / 2 + .35 + .45 * (ax[i] / LIP_X) ** 8
        mid = line[i] + np.sign(height[i]) * (h - .22)
        u = zz * np.sign(height[i])  # -1 at the contact line, +1 at the skin
        lean = .16 * depth[i] * u * (yy < 0)  # fullest near the opening
        crease = .13 * np.sin(x[i] * 2.7 + .8 * np.sin(x[i])) * (yy < -.2) * w[i]
        rows.append(np.stack([np.full(k, x[i]), front[i] + depth[i] * (1 + yy) / 2 + lean + crease, mid + h * zz], 1))
    v, f = loops(rows)
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])  # noqa: F405


def lips():
    info = [("Upper lip", True, "Labbro superiore", "Labium superius oris",
             "Parte rossa del labbro superiore, tra la cute e la rima della bocca. Al centro ha un piccolo rilievo, il tubercolo, sotto il "
             "solco del filtro; la mucosa sottile lascia trasparire i capillari e le dà il colore."),
            ("Lower lip", False, "Labbro inferiore", "Labium inferius oris",
             "Parte rossa del labbro inferiore, tra la rima della bocca e la cute sopra il solco mentolabiale. È più spessa di quella "
             "superiore e, come questa, contiene il muscolo orbicolare e piccole ghiandole salivari.")]
    for name, up, it, la, text in info:
        P.add(name, lambda up=up: lip(up), "Stomach", text, name_it=it, name_la=la, tissue="Tongue", region="Testa", group="Lips",
              material="Tongue")


def palate():
    """Mucosa of the hard palate with raphe, incisive papilla and rugae."""
    n, m = 110, 65
    up = mesh_union("Gingiva", "Maxilla.l", "Maxilla.r", "Palatine bone.l", "Palatine bone.r")
    y = np.linspace(-83.5, -47.5, n)
    half = np.interp(y, [-83.5, -82, -78, -73, -67, -61, -56, -51, -47.5], [3.0, 5.5, 9.6, 12.8, 15.2, 16.6, 16.8, 15.6, 14.0])
    X = np.linspace(-1, 1, m)[None] * half[:, None]
    Z = np.empty_like(X)
    for i in range(n):
        for j in range(m):
            Z[i, j] = cast(up, (X[i, j], y[i], np.interp(y[i], [-84, -76, -66], [1534.5, 1537.5, 1538.5]) - 1.5), (0, 0, 1))[2]
    ok = np.isfinite(Z)
    for i in range(n):
        if ok[i].sum() > 3:
            Z[i] = np.interp(np.arange(m), np.where(ok[i])[0], Z[i][ok[i]])
        else:
            Z[i] = Z[i - 1]
    Z = np.minimum(Z, np.median(Z[:, m // 2 - 6: m // 2 + 7], 1)[:, None] + .4)
    G = np.stack([X, np.broadcast_to(y[:, None], X.shape), Z], 2)
    G = smooth_grid(G, 60, np.ones((n, m, 1)) * [0, 0, 1])
    Y = G[..., 1]
    ax = np.abs(X)
    bump = .35 * np.exp(-(X / .7) ** 2) * (Y > -80)                                     # raphe
    bump = bump + 1.1 * np.exp(-(X / 1.7) ** 2 - ((Y + 79.2) / 2.6) ** 2)               # incisive papilla
    for k, (y0, reach) in enumerate([(-75.6, 9), (-72.2, 11), (-68.9, 12), (-65.8, 10.5)]):
        for s in (-1, 1):
            r = np.where(X * s > 0, 1, 0)
            c = y0 + (.6 if s > 0 else 0) + .17 * ax + .7 * np.sin(ax * .55 + k + s)
            bump = bump + .75 * r * np.exp(-((Y - c) / .8) ** 2) * ease(ax, 1.2, 2.6) * (1 - ease(ax, reach - 2.5, reach))
    Z = G[..., 2]
    G[..., 2] = np.where(Y > -64, Z - np.maximum(0, Z - 1547.6) * ease(Y, -64, -52), Z)  # hides the front edge of the soft palate
    t = np.maximum(1.3 * dome(n, m, .4), 1.0 * ease(Y, -64, -51)) + .25 + bump
    base, top = G + [0, 0, .5], G.copy()
    top[..., 2] -= t - .4
    return pad(base, top)


MOUTH_CUT = ((0, -32.5, 1530), (0, -1, 0))


def uvula():
    c = spline([[.1, -19.5, 1549.6], [.1, -16.9, 1549.2], [.1, -15.7, 1546.5], [.1, -15.4, 1543], [.1, -15.8, 1539.6], [.1, -16.3, 1537.4]], 26)  # noqa: F405
    r = np.interp(np.linspace(0, 1, 26), [0, .2, .45, .75, .92, 1], [2.6, 4.0, 3.4, 3.0, 2.5, 1.7])
    v, f = lathe(c, r, 20)
    return v, f


def palatine_tonsil():
    """Almond in the fossa between the two palatine arches; the free face
    looks at the middle and has the mouths of the crypts."""
    c = np.array([18.6, -24.0, 1530.0])
    ax = unit(np.array([[1, .30, .12], [.18, -.52, .85], [0, 1, .4]], float))  # noqa: F405
    ax[2] = np.cross(ax[0], ax[1])
    ax[1] = unit(np.cross(ax[2], ax[0]))  # noqa: F405
    ax[2] = unit(ax[2])  # noqa: F405
    body = sd_ellipsoid(c, [4.9, 10.6, 6.6], ax)  # noqa: F405
    rng = np.random.default_rng(7)
    pits, k = [], 0
    while len(pits) < 14 and k < 4000:
        k += 1
        a, b = rng.uniform(-.78, .78, 2)
        if a * a + b * b < .62 and all(np.hypot((a - p) * 10.6, (b - q) * 6.6) > 3.1 for p, q in pits):
            pits.append((a, b))
    cr = np.array([c - ax[0] * 4.9 * np.sqrt(1 - a * a - b * b) + ax[1] * 10.6 * a + ax[2] * 6.6 * b for a, b in pits])

    def field(p):
        q = (p - c) @ ax.T
        d = body(p) + .28 * np.sin(q[:, 1] * 1.25 + .5) * np.sin(q[:, 2] * 1.45) * (q[:, 0] < 1)
        dist = np.linalg.norm(p[:, None] - cr[None], axis=2)
        return d + 1.9 * np.exp(-(dist.min(1) / 1.0) ** 2)
    return isosurface(field, c - 13, c + 13, .62)  # noqa: F405


def follicles(shape, uv, size, seed, pit=.3):
    """Low round bumps (lymph follicles), some with a central pit."""
    rng = np.random.default_rng(seed)
    U, V = uv
    out = np.zeros(shape)
    pts = []
    for _ in range(6000):
        p = np.array([rng.uniform(U.min(), U.max()), rng.uniform(V.min(), V.max())])
        if all(np.linalg.norm(p - q) > size * 1.05 for q in pts):
            pts.append(p)
    for p in pts:
        d = np.hypot(U - p[0], V - p[1]) / (size * .62)
        out = np.maximum(out, np.sqrt(np.maximum(0, 1 - d ** 2)) - pit * np.exp(-(d / .3) ** 2))
    return out


# tongue ------------------------------------------------------------------

FORAMEN = np.array([0.6, -36.5])       # foramen caecum, tip of the V of the terminal sulcus (x, y)
V_ARM = np.array([[0, 0], [5, -3.6], [10, -7.4], [15.2, -10.6]])   # towards the edge and forwards


def tongue():
    v, f = R.mesh("Tongue")
    v, f = subdivide(v, f, 1.5)  # noqa: F405
    v = smooth(v, f, 10, .5)  # noqa: F405
    n = unit(smooth(vnormals(v, f), f, 4))  # noqa: F405
    x, y = v[:, 0] - FORAMEN[0], v[:, 1]
    up = ease(n[:, 2], .25, .6)
    root = ease(n[:, 2] - n[:, 1] * 0 + (y > -40) * .6, .3, .7)
    d = -.75 * np.exp(-(x / 1.1) ** 2) * up * ease(y, -77, -72) * (1 - ease(y, -44, -40))                      # median sulcus
    arm = FORAMEN[1] + np.interp(np.abs(x), V_ARM[:, 0], V_ARM[:, 1])
    d = d - .95 * np.exp(-((y - arm) / 1.0) ** 2) * root * (1 - ease(np.abs(x), 14, 16))                      # terminal sulcus
    d = d - 1.6 * np.exp(-(x ** 2 + (y - FORAMEN[1]) ** 2) / 1.5 ** 2) * (n[:, 2] > 0)                         # foramen caecum
    body = up * (1 - ease(y, arm - 5, arm - 3))
    q = v * 1.9
    d = d + .10 * np.sin(q[:, 0] * 1.7 + np.sin(q[:, 1])) * np.sin(q[:, 1] * 1.6) * body                       # rough back
    return v + n * d[:, None], f


@functools.lru_cache(None)
def tongue_surf():
    return Surf(*tongue())  # noqa: F405


def papillae():
    """Vallate papillae: a flat button in a round trench, in front of the
    terminal sulcus."""
    s = tongue_surf()
    out = []
    for i, ax in enumerate([0, 3.1, 6.3, 9.5, 12.6]):
        for side in ((1,) if ax == 0 else (1, -1)):
            x = FORAMEN[0] + side * ax
            y = FORAMEN[1] + np.interp(ax, V_ARM[:, 0], V_ARM[:, 1]) - 2.9
            p = cast(s, (x, y, 1560), (0, 0, -1))
            q, n, _ = nearest(s, p[None])
            n = nearest(s, p[None] + np.array([[a, b, 0] for a in (-1.5, 0, 1.5) for b in (-1.5, 0, 1.5)]))[1].mean(0)
            n = unit(n)  # noqa: F405
            r = [1.1, 1.0, .95, .85, .8][i]
            a = unit(np.cross(n, [0, 1, 0]))  # noqa: F405
            b = np.cross(n, a)
            g = np.linspace(0, 2 * np.pi, 20, endpoint=False)
            ring = np.cos(g)[:, None] * a + np.sin(g)[:, None] * b
            prof = [(r * .05, .62), (r * .6, .66), (r * .9, .55), (r, .3), (r * .92, -.5), (r * .1, -.6)]
            out.append(loops([p + ring * w + n * h for w, h in prof]))
            wall = [(r + .30, -.5), (r + .30, .18), (r + .45, .3), (r + .65, .2), (r + .85, -.12), (r + .85, -.55)]
            rows = [p + ring * w + n * h for w, h in wall]
            k = len(g)
            vv = np.vstack(rows)
            ff = []
            for u in range(len(rows)):
                for w in range(k):
                    a0, a1 = u * k + w, u * k + (w + 1) % k
                    b0, b1 = ((u + 1) % len(rows)) * k + w, ((u + 1) % len(rows)) * k + (w + 1) % k
                    ff += [[a0, a1, b1], [a0, b1, b0]]
            ff = np.array(ff)
            out.append((vv, ff if volume(vv, ff) > 0 else ff[:, ::-1]))  # noqa: F405
    out = [(v, f if volume(v, f) > 0 else f[:, ::-1]) for v, f in out]  # noqa: F405
    return join(*out)  # noqa: F405


def lingual_tonsil():
    """Bumpy cushion on the root of the tongue, behind the terminal sulcus."""
    s = tongue_surf()
    n, m = 48, 58
    a, b = round_corners(n, m)
    x = FORAMEN[0] + b * 12.2
    arm = np.interp(np.abs(x - FORAMEN[0]), V_ARM[:, 0], V_ARM[:, 1])
    G = np.empty((n, m, 3))
    for i in range(n):
        for j in range(m):
            # rays that fan out from a line inside the tongue: 0 = straight up, 1 = backwards and down
            t = (a[i, j] + 1) / 2
            o = np.array([x[i, j] * .75, -44.0, 1515.0])
            hi = np.array([x[i, j], FORAMEN[1] + arm[i, j] * .8 + 2.6, 1534.0]) - o
            lo = np.array([x[i, j] * .95, -22.0, 1516.5]) - o
            G[i, j] = cast(s, o, unit(hi) * (1 - t) + unit(lo) * t)  # noqa: F405
    ok = np.isfinite(G[..., 0])
    for j in range(m):
        k = np.where(ok[:, j])[0]
        for c in range(3):
            G[:, j, c] = np.interp(np.arange(n), k, G[k, j, c])
    G = smooth_grid(G, 6, np.ones((n, m, 1)))
    N = unit(np.cross(np.gradient(G, axis=0), np.gradient(G, axis=1)))  # noqa: F405
    N *= np.sign((N * (G - [0, -44, 1515])).sum(2, keepdims=True))
    e = dome(n, m, .5)
    h = .15 + e * (.7 + 1.5 * follicles((n, m), (a * 11, b * 12), 2.9, 3))
    return pad(G - N * .8, G + N * h[..., None])


def pharyngeal_tonsil():
    """Adenoid: folds that converge backwards, in the corner between the roof
    and the back wall of the nasopharynx."""
    s = S("Nasopharynx")
    n, m = 50, 61
    a, b = round_corners(n, m)
    G = np.empty((n, m, 3))
    for i in range(n):
        for j in range(m):
            t = (a[i, j] + 1) / 2
            half = 7.6 - 2.6 * t
            o = np.array([b[i, j] * half * .35, -22.5, 1568.0])
            u = np.radians(112 - 122 * t)  # from up and slightly forwards to straight back
            G[i, j] = cast(s, o, (b[i, j] * .42, np.cos(u), np.sin(u)))
    ok = np.isfinite(G[..., 0])
    for j in range(m):
        k = np.where(ok[:, j])[0]
        for c in range(3):
            G[:, j, c] = np.interp(np.arange(n), k, G[k, j, c])
    G = smooth_grid(G, 14, np.ones((n, m, 1)))
    N = unit(np.cross(np.gradient(G, axis=0), np.gradient(G, axis=1)))  # noqa: F405
    N *= np.sign((N * (np.array([0, -22.5, 1568]) - G)).sum(2, keepdims=True))
    N = unit(smooth_grid(N, 150, np.ones((n, m, 1))))  # noqa: F405
    fold = np.abs(np.cos(b * np.pi * 1.5 + .2 * np.sin(a * 4))) ** .8
    h = .1 + dome(n, m, .5) * (1.7 + 1.1 * fold + .25 * lumps((n, m), 5, (6, 9)))
    return pad(G - N * .3, G + N * h[..., None])


def mouth():
    lips()
    P.add("Mucosa of hard palate", palate, "Gingiva",
          "Rivestimento del palato duro, saldato al periostio. Mostra un rafe mediano, la papilla incisiva dietro gli incisivi centrali "
          "e alcune pieghe trasversali, le rughe palatine, che aiutano la lingua a trattenere il cibo.",
          name_it="Mucosa del palato duro", name_la="Tunica mucosa palati duri", tissue="Mucosa", region="Testa", system="Organi")
    P.add("Mucosa of mouth", lambda: cut(*R.mesh("Oropharynx"), *MOUTH_CUT), "Oropharynx",
          "Rivestimento interno delle guance e delle pareti laterali della bocca, fino all'istmo delle fauci. È un epitelio "
          "pavimentoso pluristratificato, mantenuto umido dalla saliva delle ghiandole maggiori e minori.",
          name_it="Mucosa della bocca", name_la="Tunica mucosa oris", tissue="Mucosa", region="Testa", source="za")
    P.add("Oropharynx", lambda: cut(*R.mesh("Oropharynx"), MOUTH_CUT[0], (0, 1, 0)), "Oropharynx",
          "Parte media della faringe, dietro la bocca, dal palato molle al margine superiore dell'epiglottide. Vi passano sia l'aria sia "
          "il cibo; nelle sue pareti laterali si trovano le tonsille palatine.",
          name_it="Orofaringe", name_la="Pars oralis pharyngis", tissue="Mucosa", source="za", replaces=["Oropharynx"])
    P.add("Uvula of palate", uvula, "Soft palate",
          "Appendice conica e mobile che pende al centro del margine posteriore del palato molle. Con il velo si solleva durante la "
          "deglutizione e contribuisce a chiudere il passaggio verso il naso.",
          name_it="Ugola", name_la="Uvula palatina", tissue="Mucosa", region="Testa", system="Organi", replaces=["Uvula of palate"])
    P.add("Tongue", tongue, "Tongue",
          "Organo muscolare mobile rivestito di mucosa, che occupa il pavimento della bocca. Il solco terminale, a forma di V, separa il "
          "corpo dalla radice; serve a masticare, deglutire, articolare le parole e percepire i sapori.",
          name_it="Lingua", name_la="Lingua", tissue="Tongue", region="Testa", source="za", replaces=["Tongue"])
    P.add("Vallate papillae", papillae, "Tongue",
          "Da otto a dodici grosse papille disposte a V davanti al solco terminale della lingua, ciascuna circondata da un vallo. Nelle "
          "pareti del vallo si aprono molti calici gustativi, serviti dal nervo glossofaringeo.",
          name_it="Papille circumvallate", name_la="Papillae vallatae", tissue="Tongue", region="Testa", parent="Tongue")
    P.add("Palatine tonsil", palatine_tonsil, "Palatine tonsil.l",
          "Organo linfoide a forma di mandorla, accolto tra l'arco palatoglosso e l'arco palatofaringeo. La faccia mediale è segnata "
          "dagli sbocchi delle cripte; con le altre tonsille forma l'anello linfatico della faringe.",
          both_sides=True, name_it="Tonsilla palatina", name_la="Tonsilla palatina", tissue="Gland", region="Testa",
          replaces=["Palatine tonsil.l"])
    P.add("Lingual tonsil", lingual_tonsil, "Palatine tonsil.l",
          "Insieme dei follicoli linfatici sporgenti nella mucosa della radice della lingua, dietro il solco terminale. Ogni rilievo ha "
          "al centro una piccola cripta; fa parte dell'anello linfatico della faringe.",
          name_it="Tonsilla linguale", name_la="Tonsilla lingualis", tissue="Gland", region="Testa")
    P.add("Pharyngeal tonsil", pharyngeal_tonsil, "Palatine tonsil.l",
          "Tessuto linfoide nella volta e nella parete posteriore della rinofaringe, percorso da pieghe della mucosa. È ben sviluppato "
          "nel bambino, dove se ingrossato prende il nome di adenoidi, e si riduce nell'adulto.",
          name_it="Tonsilla faringea", name_la="Tonsilla pharyngealis", tissue="Gland", region="Testa")


if want("Upper lip", "Lower lip", "Mucosa of hard palate", "Mucosa of mouth", "Oropharynx", "Uvula of palate", "Tongue", "Vallate papillae",
        "Palatine tonsil", "Lingual tonsil", "Pharyngeal tonsil"):
    mouth()

P.write()

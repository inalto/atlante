"""Muscles, bones, joints and fasciae of the trunk and limbs that the other
exports lack -> build-data/raw_muscoli (rules: tools/parts_common.py).

    blender -b --factory-startup --python tools/parts_muscoli.py -- [--only WORD]

Three kinds of parts:
* BodyParts3D muscles, moved vertebra by vertebra (its spine is a little
  straighter than the Z-Anatomy one, so one shift for all would not do);
* pieces of Z-Anatomy meshes that hold two structures (rectus femoris with
  quadriceps tendon and patellar ligament, diaphragm with central tendon);
* shapes built here on the Z-Anatomy bones and muscles: bands between two
  attachment lines, sheets draped over the muscles, tubes and pouches.
"""

import json
import os
import sys

import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import model_hand as hand  # noqa: E402
from model_original import HERE, cartilage  # noqa: E402
from parts_common import (  # noqa: E402
    Parts, Surf, across, band, bp3d, clip, close, compact, components, cut, grid_faces, isosurface, join,
    pieces, register, resample, sd_ellipsoid, sheet, smooth, spline, subdivide, tube, union, unit, vnormals,
    volume)

P = Parts("muscoli", "parts_muscoli.py")
R = P.R
S = R.surf
X, Y, Z = np.eye(3)
KIT = sys.modules["model_original"]


# ------------------------------------------------------------------ helpers

def near(surf, pts):
    """Nearest points, normals and signed distances (negative behind the face)."""
    q, n, d = zip(*[surf.near(p) for p in pts])
    q, n, d = np.array(q), np.array(n), np.array(d)
    return q, n, np.where(((np.asarray(pts) - q) * n).sum(1) < 0, -d, d)


def winding(v, f, p):
    """Generalised winding number of points (1 inside, 0 outside)."""
    out = []
    for c in np.array_split(p, len(p) * len(f) // 4000000 + 1):
        a, b, d = [(v[f[:, k]][None] - c[:, None]).astype(np.float32) for k in range(3)]
        la, lb, ld = [np.sqrt((x * x).sum(2)) for x in (a, b, d)]
        num = (a * np.cross(b, d)).sum(2)
        den = la * lb * ld + (a * b).sum(2) * ld + (b * d).sum(2) * la + (d * a).sum(2) * lb
        out.append(np.arctan2(num, den).sum(1) / (2 * np.pi))
    return np.concatenate(out)


def signed(surf, pad=6.0):
    """Signed distance to a surface for `isosurface`: exact near it, coarse
    farther away (4 mm cells); the sign is the winding number's."""
    def f(p):
        u, inv = np.unique(np.floor(p / 4).astype(int), axis=0, return_inverse=True)
        c = (u + .5) * 4
        d = surf.dist(c) * np.where(winding(surf.v, surf.f, c) > .5, -1, 1)
        d = d[inv.ravel()]
        k = np.abs(d) < pad
        d[k] = surf.dist(p[k]) * np.where(winding(surf.v, surf.f, p[k]) > .5, -1, 1)
        return d
    return f


def keep_off(p, surfs, gap, rounds=1):
    """Moves points out of closed surfaces, to at least `gap` from them."""
    p = np.array(p, float)
    gap = np.broadcast_to(np.asarray(gap, float), (len(p),))
    for _ in range(rounds):
        for s in surfs:
            for i, x in enumerate(p):
                q, n, d = s.near(x)
                ins = s.inside(x)
                if ins or d < gap[i]:
                    g = unit(q - x) if ins and d > 1e-6 else unit(x - q) if d > 1e-6 else n
                    p[i] = q + g * gap[i]
    return p


def ray(surf, o, d, reach=400.0):
    """First hit of a ray, or None."""
    h = surf.b.ray_cast(Vector(o), Vector(d).normalized(), reach)
    return None if h[0] is None else np.array(h[0])


def drop(surf, pts, d):
    """Rays from a row of points along `d`; a miss takes the depth between
    its neighbours."""
    d = unit(np.asarray(d, float))
    pts = np.asarray(pts, float)
    hit = [ray(surf, p, d) for p in pts]
    k = np.array([h is not None for h in hit])
    t = np.interp(np.arange(len(pts)), np.nonzero(k)[0], [(h - p) @ d for h, p in zip(hit, pts) if h is not None])
    return pts + t[:, None] * d


def drape(surf, start, direction, lift, rounds=3, fill=True):
    """Cloth: a grid of start points (rows, cols, 3) dropped along `direction`
    on a surface, holes filled from the neighbours, smoothed, kept outside."""
    d = unit(np.asarray(direction, float))
    g = np.array(start, float)
    r, c, _ = g.shape
    h = np.full((r, c), np.nan)
    for i in range(r):
        for j in range(c):
            q = ray(surf, g[i, j], d)
            if q is not None:
                h[i, j] = (q - g[i, j]) @ d
    hit = np.isfinite(h)
    if fill:
        for _ in range(r + c):
            bad = ~np.isfinite(h)
            if not bad.any():
                break
            pad = np.pad(h, 1, constant_values=np.nan)
            n = np.stack([pad[:-2, 1:-1], pad[2:, 1:-1], pad[1:-1, :-2], pad[1:-1, 2:]])
            k = np.isfinite(n)
            m = np.where(k.any(0), np.where(k, n, 0).sum(0) / np.maximum(k.sum(0), 1), np.nan)
            h = np.where(bad, m, h)
    want = h - lift
    h = want.copy()
    for _ in range(rounds):  # taut: smoothed, but never into the muscle
        pad = np.pad(h, 1, mode="edge")
        m = (pad[:-2, 1:-1] + pad[2:, 1:-1] + pad[1:-1, :-2] + pad[1:-1, 2:]) / 4
        h = np.where(hit, np.minimum(.4 * h + .6 * m, want), .4 * h + .6 * m)
    return g + h[..., None] * d, hit


def trim(v, f, field, rounds=3):
    """Part of an open sheet where `field(points)` > 0, with a smooth border."""
    v, f, _ = clip(v, f, smooth(np.asarray(field(v), float), f, rounds))
    lab = components(len(v), f)
    size = np.bincount(lab[f[:, 0]], minlength=len(v))
    return compact(v, f[size[lab[f[:, 0]]] >= .2 * size.max()])


def thin(v, f, thick, rim=.35, border=2.5):
    """`sheet` with a tapered border."""
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    u, cnt = np.unique(e, axis=0, return_counts=True)
    edge = v[np.unique(u[cnt == 1])]
    d = np.concatenate([np.sqrt(((c[:, None] - edge[None]) ** 2).sum(2).min(1)) for c in np.array_split(v, len(v) // 800 + 1)])
    w = np.clip(d / border, 0, 1)
    return sheet(v, f, thick * (rim + (1 - rim) * np.sqrt(w * (2 - w))))


def strap(rails, thick, bones, ends, outward, **kw):
    v, f, info = band(rails, thick, bones, ends, outward, **kw)
    if max(info["attach_max_mm"]) > .8 or info["fold_deg"] > 55:
        print("      check:", info)
    return v, f


def ribbon(c, n, w, h, sides=14, step=1.6, taper=(.45, .45)):
    """Flat muscle bundle along the points `c` with face normals `n`: section
    a flattened oval of width `w` and thickness `h` (numbers or per point),
    ends narrowed to the `taper` share and rounded."""
    c, n = np.asarray(c, float), np.asarray(n, float)
    m = max(8, int(np.linalg.norm(np.diff(c, axis=0), axis=1).sum() / step))
    t = np.linspace(0, 1, m)
    u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    u /= u[-1]
    p = spline(c, m)
    nn = np.stack([np.interp(t, u, n[:, k]) for k in range(3)], 1)
    w = np.interp(t, u, np.broadcast_to(w, len(c)))
    h = np.interp(t, u, np.broadcast_to(h, len(c)))
    e = np.minimum(1, taper[0] + (1 - taper[0]) * np.sin(np.clip(t / .22, 0, 1) * np.pi / 2)) \
        * np.minimum(1, taper[1] + (1 - taper[1]) * np.sin(np.clip((1 - t) / .22, 0, 1) * np.pi / 2))
    d = unit(np.gradient(p, axis=0))
    nn = unit(nn - d * (nn * d).sum(1)[:, None])
    s = np.cross(d, nn)
    a = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    # Superellipse: a flat bundle, not a lens.
    ca, sa = np.sign(np.cos(a)) * np.abs(np.cos(a)) ** .75, np.sign(np.sin(a)) * np.abs(np.sin(a)) ** .75
    rings = [p[i] + np.outer(ca, s[i]) * w[i] * e[i] / 2 + np.outer(sa, nn[i]) * h[i] * e[i] / 2 for i in range(m)]
    # Rounded ends.
    cap = lambda i, sg: [p[i] + (rings[i] - p[i]) * q + sg * d[i] * h[i] * .6 * o for o, q in ((.45, .85), (.8, .5))]  # noqa: E731
    rings = cap(0, -1)[::-1] + rings + cap(m - 1, 1)
    k = len(rings)
    v = np.vstack(rings + [p[:1] - d[:1] * h[0] * .55, p[-1:] + d[-1:] * h[-1] * .55])
    f = grid_faces(k, sides, ring=True)
    j = np.arange(sides)
    b = (k - 1) * sides
    f = np.vstack([f, np.stack([np.full(sides, len(v) - 2), (j + 1) % sides, j], 1),
                   np.stack([np.full(sides, len(v) - 1), b + j, b + (j + 1) % sides], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def disc_grid(n):
    """n x n grid of the unit disc with rounded-square cells (no pole)."""
    u = np.linspace(-1, 1, n)
    a, b = np.meshgrid(u, u, indexing="ij")
    return a * np.sqrt(1 - b ** 2 / 2), b * np.sqrt(1 - a ** 2 / 2)


def vert(k):
    return S({"C1": "Atlas (C1)", "C2": "Axis (C2)", "S": "Sacrum", "Co": "Coccyx", "O": "Occipital bone"}.get(k, "Vertebra " + k))


# ------------------------------------------------------------------ BodyParts3D

BP_BONES = {"O": "FJ3309", "C3": "FJ3161", "C4": "FJ3164", "C5": "FJ3167", "C6": "FJ3170", "C7": "FJ3172", "T1": "FJ3158",
            "L1": "FJ3157", "L2": "FJ3159", "L3": "FJ3162", "L4": "FJ3165", "L5": "FJ3168"}


def spine_fit(keys):
    """Shift of BodyParts3D as a function of its height: measured on every
    vertebra (median residual printed), interpolated between them."""
    z, t = [], []
    for k in keys:
        v = bp3d(BP_BONES[k])[0]
        fit, res = register([(v, vert(k))], scale=False, rotate=False)
        print("      BodyParts3D %s: shift %s, residual median %.2f p90 %.2f mm" % (k, fit.t.round(1), *res))
        if res[0] > 2:
            raise SystemExit("bad registration on " + k)
        z.append(v[:, 2].mean() if k != "O" else v[:, 2].min() + 12)
        t.append(fit.t)
    o = np.argsort(z)
    z, t = np.array(z)[o], np.array(t)[o]
    return lambda v: v + np.stack([np.interp(v[:, 2], z, t[:, k]) for k in range(3)], 1)


def neck_fit():
    if "neck" not in CACHE:
        CACHE["neck"] = spine_fit(["C7", "C6", "C5", "C4", "C3", "O"])
    return CACHE["neck"]


CACHE = {}


def semispinalis_capitis():
    """BodyParts3D belly (skull to C7) and six thoracic slips made here."""
    v, f = bp3d("FJ1538M")
    v, f = close(neck_fit()(v), f)
    deep = [S("Semispinalis colli muscle.l"), S("Semispinalis thoracis muscle.l")]
    out = [(v, f)]
    for i, k in enumerate(["T1", "T2", "T3", "T4", "T5", "T6"]):
        b = vert(k)
        tip = b.v[b.v[:, 0] > b.v[:, 0].max() - 7]
        tip = tip[np.argmax(tip[:, 1] + .6 * tip[:, 2])]
        # Along the row of transverse processes, into the lower end of the belly.
        z = 1468 + 5.0 * i
        c = v[np.abs(v[:, 2] - z) < 4]
        goal = c.mean(0) + [1.5 - i * .6, 0, 0]
        n = 14
        s = np.linspace(0, 1, n)
        p = tip + s[:, None] * (goal - tip)
        for j in range(1, n - 1):  # behind the tips it passes
            for q in ["T1", "T2", "T3", "T4", "T5"][:i]:
                w = vert(q).v
                w = w[w[:, 0] > w[:, 0].max() - 9]
                w = w[np.abs(w[:, 2] - p[j, 2]) < 9]
                if len(w):
                    p[j, 1] = max(p[j, 1], w[:, 1].max() + 1.8)
        for _ in range(4):
            p[1:-3] = keep_off(p[1:-3], deep, 1.2)
            p[1:-1] = .5 * p[1:-1] + .25 * (p[:-2] + p[2:])
        out.append(tube(p, np.interp(s, [0, .1, .5, .85, 1], [1.5, 1.4, 2.0, 3.0, 1.6]), sides=12, step=2.5, flat=.62, up=Y))
    return join(*out)


LONG_LUMB = "Dorsal parts of lateral intertransversarii lumborum muscles.l"
P.add("Semispinalis capitis muscle", semispinalis_capitis, "Semispinalis colli muscle.l",
      "Grosso cordone muscolare verticale ai lati della linea mediana della nuca, sotto trapezio e splenio. Sale dai processi "
      "trasversi delle prime sei vertebre toraciche e della settima cervicale, e dai processi articolari da C4 a C6, fino "
      "all'osso occipitale fra le due linee nucali. Estende la testa. La metà inferiore, con i fascetti toracici, è "
      "ricostruita per Atlante.",
      both_sides=True, source="FJ1538M, FMA22877", name_it="Semispinale della testa",
      name_la="Musculus semispinalis capitis", region="Dorso", tissue="Muscle")


def neck_slips(fj):
    v, f = bp3d(fj)
    v = neck_fit()(v)
    return join(*[close(*p) for p in pieces(v, f)])


for en, fj, fma, it, la, d in (
        ("Anterior intertransversarii colli muscles", "FJ1549M", "FMA71442", "Intertrasversari anteriori del collo",
         "Musculi intertransversarii anteriores colli",
         "Piccoli muscoli verticali tesi fra i tubercoli anteriori dei processi trasversi di vertebre cervicali vicine. "
         "Inclinano il collo dal proprio lato e lo stabilizzano; il ramo anteriore del nervo spinale esce fra questi e i "
         "posteriori."),
        ("Posterior intertransversarii colli muscles", "FJ1553M", "FMA71443", "Intertrasversari posteriori del collo",
         "Musculi intertransversarii posteriores colli",
         "Piccoli muscoli verticali tesi fra i tubercoli posteriori dei processi trasversi di vertebre cervicali vicine, "
         "dietro il ramo anteriore dei nervi spinali. Inclinano il collo dal proprio lato e lo stabilizzano.")):
    P.add(en, lambda fj=fj: neck_slips(fj), LONG_LUMB, d, both_sides=True, source=fj + ", " + fma, name_it=it, name_la=la,
          group="Intertransversarii muscles", region="Collo", tissue="Muscle")


def lumbar_slips():
    """Accessory process (back of the root of the transverse process) to the
    mammillary process of the next vertebra. BodyParts3D FJ1548 was tried and
    left out: it runs between the transverse processes, in the place of the
    ventral lateral muscles."""
    out = []
    for a, b in zip(["L1", "L2", "L3", "L4"], ["L2", "L3", "L4", "L5"]):
        u, w = vert(a).v, vert(b).v
        sup = w[(w[:, 0] > 12) & (w[:, 0] < 27) & (w[:, 2] > w[:, 2].max() - 14)]
        mam = sup[np.argmax(sup[:, 1] + .4 * sup[:, 0])]
        tz = u[u[:, 0] > u[:, 0].max() - 6][:, 2].mean()
        root = u[(np.abs(u[:, 0] - 23) < 4) & (np.abs(u[:, 2] - tz) < 9)]
        acc = root[np.argmax(root[:, 1] - .5 * root[:, 2])]
        print("      ", a, acc.round(1), "->", b, mam.round(1))
        p = np.linspace(acc, mam, 9)
        p[1:-1] = keep_off(p[1:-1], [vert(a), vert(b)], 1.8)
        p[1:-1] = .5 * p[1:-1] + .25 * (p[:-2] + p[2:])
        out.append(tube(p, [1.4, 2.0, 2.4, 2.6, 2.6, 2.6, 2.4, 2.0, 1.4], sides=12, step=1.6, flat=.7, up=Y))
    return join(*out)


P.add("Medial intertransversarii lumborum muscles", lumbar_slips, LONG_LUMB,
      "Piccoli muscoli profondi, dal processo accessorio di una vertebra lombare al processo mammillare di quella "
      "sottostante, fra il multifido e gli intertrasversari laterali. Stabilizzano la colonna lombare.",
      both_sides=True, name_it="Intertrasversari mediali lombari",
      name_la="Musculi intertransversarii mediales lumborum", group="Intertransversarii muscles", region="Dorso", tissue="Muscle")

# ------------------------------------------------------------------ splits

def share(name):
    """Welded mesh and its per-vertex share of tendon (tissue.raw)."""
    o = R.by[name]
    a, n = o["offset"], o["vcount"]
    with open(os.path.join(HERE, "build-data", "raw", "tissue.raw"), "rb") as fh:
        fh.seek(o["tissue"])
        t = np.frombuffer(fh.read(n), np.uint8) / 255.0
    q = np.round(np.frombuffer(R.raw[a:a + n * 12], "<f4").reshape(-1, 3).astype(float) * 1000, 4)
    _, inv = np.unique(q, axis=0, return_inverse=True)
    m = np.zeros(inv.max() + 1)
    np.maximum.at(m, inv.ravel(), t)
    v, f = R.mesh(name)
    return v, f, m


def border_loops(f):
    """Closed chains of the open edges, in the direction of the faces."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    nxt = {int(a): int(b) for a, b in e[cnt[inv.ravel()] == 1]}
    out = []
    while nxt:
        a, b = nxt.popitem()
        loop = [a]
        while b != a:
            loop.append(b)
            b = nxt.pop(b)
        out.append(loop)
    return sorted(out, key=len, reverse=True)


def bridge(v, f, a, b):
    """Joins two border loops with a strip of triangles."""
    b = b[::-1]
    k = int(np.argmin(np.linalg.norm(v[b] - v[a[0]], axis=1)))
    b = b[k:] + b[:k]
    i, j, t = 0, 0, []
    while i < len(a) or j < len(b):
        a0, b0 = a[i % len(a)], b[j % len(b)]
        a1, b1 = a[(i + 1) % len(a)], b[(j + 1) % len(b)]
        if j == len(b) or (i < len(a) and np.linalg.norm(v[a1] - v[b0]) < np.linalg.norm(v[b1] - v[a0])):
            t.append((a1, a0, b0))
            i += 1
        else:
            t.append((b0, b1, a0))
            j += 1
    return np.vstack([f, t])


def clip_even(v, f, s):
    """Like `clip`, but vertices close to the border move onto it: no slivers."""
    v, s = np.array(v, float), np.array(s, float)
    e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0)
    e = e[s[e[:, 0]] * s[e[:, 1]] < 0]
    t = s[e[:, 0]] / (s[e[:, 0]] - s[e[:, 1]])
    a, b, t = np.r_[e[:, 0], e[:, 1]], np.r_[e[:, 1], e[:, 0]], np.r_[t, 1 - t]
    to, w = v.copy(), s.copy()
    for k in np.argsort(-t):
        if t[k] < .4:
            to[a[k]], w[a[k]] = v[a[k]] + t[k] * (v[b[k]] - v[a[k]]), 0
    verts, cuts, out = list(to), {}, []
    for tri in f:
        if not (w[tri] > 0).any():
            continue
        poly = []
        for i, j in zip(tri, np.roll(tri, -1)):
            if w[i] >= 0:
                poly.append(int(i))
            if w[i] * w[j] < 0:
                k = (min(i, j), max(i, j))
                if k not in cuts:
                    cuts[k] = len(verts)
                    verts.append(to[k[0]] + w[k[0]] / (w[k[0]] - w[k[1]]) * (to[k[1]] - to[k[0]]))
                poly.append(cuts[k])
        out += [(poly[0], poly[m], poly[m + 1]) for m in range(1, len(poly) - 1)]
    return compact(np.array(verts), np.array(out))


def trefoil(p):
    """Three leaves seen from above (mm, negative inside): one in front under the heart, one on each side reaching backwards."""
    x, y = p[:, 0], p[:, 1]
    d = []
    for cx, cy, a, b, turn in ((9, -47, 35, 29, 0), (-49, -15, 33, 23, 62), (62, -11, 38, 20, -58), (6, -20, 45, 20, 0)):
        c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
        u, w = (x - cx) * c + (y - cy) * s, -(x - cx) * s + (y - cy) * c
        r = np.sqrt((u / a) ** 2 + (w / b) ** 2)
        d.append((r - 1) * min(a, b))
    d = np.array(d)
    k = 6.0
    return -k * np.log(np.exp(np.clip(-d / k, -60, 60)).sum(0))


def central_tendon():
    """Shell just outside the tendinous part of the diaphragm: both faces of
    the vault and the wall of the caval opening."""
    v, f = R.mesh("Diaphragm")
    v, f = subdivide(v, f, 2.4)
    # Clear of the oesophageal opening and of the crura.
    hole = np.hypot((v[:, 0] - 5) / 21, (v[:, 1] - 14) / 21) - 1
    t = np.minimum(np.minimum(-trefoil(v), hole * 15), (v[:, 2] - 1200) / 2)
    t = smooth(np.clip(t, -8, 8), f, 3)
    v, f = clip_even(v, f, t)
    lab = components(len(v), f)[f[:, 0]]
    u, c = np.unique(lab, return_counts=True)
    v, f = compact(v, f[lab == u[np.argmax(c)]])
    v = v + unit(smooth(vnormals(v, f), f, 2)) * .4
    lo = border_loops(f)
    for c in lo[:2]:  # an even border
        for _ in range(8):
            v[c] = .5 * v[c] + .25 * (v[np.roll(c, 1)] + v[np.roll(c, -1)])
    print("      border loops:", [len(x) for x in lo])
    f = bridge(v, f, lo[0], lo[1])
    return close(v, f)


def subdivide_with(v, f, x, edge):
    """`subdivide` that carries one value per vertex along."""
    w, g = subdivide(np.c_[v, x * 1e-3], f, edge)
    return w[:, :3], g, w[:, 3] * 1e3


P.add("Central tendon", central_tendon, "Diaphragm",
      "Aponeurosi a forma di trifoglio al centro della cupola del diaframma, con una foglia anteriore e due laterali rivolte indietro: vi convergono tutte le fibre muscolari, da "
      "sterno, coste e vertebre. Fra le foglie destra e anteriore si apre il passaggio della vena cava inferiore; in alto "
      "aderisce al pericardio.",
      source="za", name_it="Centro tendineo del diaframma", name_la="Centrum tendineum", parent="Diaphragm",
      region="Addome", tissue="Tendon")


RF = "Rectus femoris muscle.l"
KEEP_TISSUE = {}  # part name -> object whose tendon shares it keeps


TENDON_EDGE = 499.0  # where the export starts to paint the tendon


def patellar_ligament():
    """Flat band, about 32 mm wide at the patella and 26 at the tuberosity."""
    pat, tib = S("Patella.l"), S("Tibia.l")
    rails = [across((85.0, -14.0, 437), 26, X), across((85.0, -10.5, 425), 30, X), across((84.5, -7.2, 412), 30, X),
             across((83.5, -7.5, 401), 28, X), across((82.5, -8.0, 391), 26, X), across((82, -7, 380), 22, X)]
    return strap(rails, 4.6, [pat, tib], (pat, tib), -Y, rows=34, cols=21)


P.add("Rectus femoris muscle", lambda: cut(*R.mesh(RF), (0, 0, TENDON_EDGE), Z), RF,
      "Muscolo fusiforme al centro della faccia anteriore della coscia, il più superficiale dei quattro capi del quadricipite. "
      "Va dalla spina iliaca anteriore inferiore e dal margine superiore dell'acetabolo alla rotula, tramite il tendine del "
      "quadricipite. Scavalcando due articolazioni, estende il ginocchio e flette l'anca.",
      both_sides=True, source="za", replaces=[RF], name_it="Retto femorale", name_la="Musculus rectus femoris", tissue="Muscle")
KEEP_TISSUE["Rectus femoris muscle"] = "Rectus femoris muscle"
P.add("Tendon of quadriceps femoris muscle",
      lambda: cut(*cut(*R.mesh(RF), (0, 0, TENDON_EDGE), -Z), (0, 0, 453.0), Z), RF,
      "Tendine largo e robusto in cui confluiscono i quattro capi del quadricipite. Si fissa alla base della rotula e "
      "prosegue oltre di essa nel legamento rotuleo.",
      both_sides=True, source="za", name_it="Tendine del quadricipite femorale", name_la="Tendo musculi quadricipitis femoris",
      group="Quadriceps femoris muscle", tissue="Tendon")
P.add("Patellar ligament", patellar_ligament, RF,
      "Robusto nastro fibroso che unisce l'apice della rotula alla tuberosità della tibia. È il tratto terminale del "
      "tendine del quadricipite e trasmette alla gamba la forza dell'estensione del ginocchio.",
      both_sides=True, name_it="Legamento rotuleo", name_la="Ligamentum patellae", tissue="Tendon", system="Muscoli")

# ------------------------------------------------------------------ small muscles, common tendons

def fan(start, end, w0, w1, rows=22, cols=15, bend=(0, 0, 0)):
    """Quad grid from one line to another: centres, widths along a direction."""
    (c0, d0), (c1, d1) = start, end
    t = np.linspace(0, 1, rows)[:, None, None]
    s = np.linspace(-.5, .5, cols)[None, :, None]
    c = np.asarray(c0, float) * (1 - t) + np.asarray(c1, float) * t + np.sin(np.pi * t) * np.asarray(bend, float)
    return c + s * (w0 * (1 - t) * unit(np.asarray(d0, float)) + w1 * t * unit(np.asarray(d1, float)))


def fringe(g, rows, depth, teeth):
    """Moves the last rows of a grid back in waves (a tendon that ends as
    tongues between muscle bundles)."""
    r, c, _ = g.shape
    w = depth * (1 - np.abs(np.sin(np.linspace(0, np.pi * teeth, c))))
    out = g.copy()
    for i in range(r - rows, r):
        k = (i - (r - rows) + 1) / rows
        out[i] = g[i] + (g[r - 1 - rows] - g[r - 1]) / np.linalg.norm(g[r - 1 - rows] - g[r - 1], axis=1)[:, None] * (w * k)[:, None]
    return out


def common_tendon(bone, bellies, start, end, w0, w1, drop, thick, teeth):
    t = union(S(bone), *[S(n) for n in bellies])
    d = unit(np.asarray(drop, float))
    g = fringe(fan(start, end, w0, w1, 28, 33), 9, 5.0, teeth) - d * 40
    g, _ = drape(t, g, d, .55, rounds=8)
    v, f = g.reshape(-1, 3), grid_faces(28, 33)
    k = np.repeat(np.linspace(0, 1, 28), 33)
    b = np.tile(np.abs(np.linspace(-1, 1, 33)), 28)
    h = np.interp(k, [0, .1, .4, 1], [1.4, 2.6, 2.2, .7]) * np.sqrt(np.clip(1 - b ** 4, .06, 1))
    return sheet(v, f, h)


P.add("Common extensor tendon",
      lambda: common_tendon("Humerus.l", ["Extensor carpi radialis brevis.l", "Extensor digitorum.l", "Extensor digiti minimi.l",
                                          "Humeral head of extensor carpi ulnaris.l", "Anconeus muscle.l"],
                            ((245.5, 47.5, 1117), (-.45, .5, .4)), ((244.2, 57.4, 1080), (-.62, .78, -.12)), 9.5, 21, (-.86, -.5, 0), 2, 4),
      "Extensor digitorum.l",
      "Tendine unico che fissa all'epicondilo laterale dell'omero l'estensore radiale breve del carpo, l'estensore delle dita, "
      "l'estensore del mignolo e l'estensore ulnare del carpo. È la sede dell'epicondilite laterale, il «gomito del tennista».",
      both_sides=True, name_it="Tendine comune degli estensori (epicondilo laterale)", name_la="Tendo communis extensorum",
      tissue="Tendon")
P.add("Common flexor tendon",
      lambda: common_tendon("Humerus.l", ["Superficial head of pronator teres.l", "Flexor carpi radialis.l", "Palmaris longus muscle.l",
                                          "Humero-ulnar head of flexor digitorum superficialis.l", "Humeral head of flexor carpi ulnaris.l"],
                            ((190.5, 28, 1115), (.8, -.3, .5)), ((196.0, 14, 1080), (.85, -.5, .15)), 11, 27, (.55, .85, 0), 2, 4),
      "Flexor carpi radialis.l",
      "Tendine unico che fissa all'epicondilo mediale dell'omero il pronatore rotondo, i flessori radiale e ulnare del carpo, "
      "il palmare lungo e il flessore superficiale delle dita. La sua sofferenza dà l'epicondilite mediale, il «gomito del "
      "golfista».",
      both_sides=True, name_it="Tendine comune dei flessori (epicondilo mediale)", name_la="Tendo communis flexorum",
      tissue="Tendon")


def articularis_genus():
    fem, bur = S("Femur.l"), S("Suprapatellar bursa.l")
    out = []
    for x0, z0, x1, w0 in ((84, 604, 79.5, 6.5), (91, 616, 85.5, 7.5), (98.5, 601, 91.5, 6.5)):
        a = ray(fem, (x0, -120, z0), Y)
        b = bur.v[np.argmin(np.abs(bur.v[:, 0] - x1) + .6 * np.abs(bur.v[:, 2] - 557) + bur.v[:, 1])]
        t = np.linspace(0, 1, 9)[:, None]
        c = keep_off(a * (1 - t) + b * t, [fem], 1.0)
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
        n = near(fem, c)[0]
        out.append(ribbon(c, unit(c - n), np.interp(t[:, 0], [0, .4, 1], [w0, w0, w0 * .8]), 1.9))
    return join(*out)


P.add("Articularis genus muscle", articularis_genus, "Vastus intermedius muscle.l",
      "Pochi fasci muscolari piatti sotto il vasto intermedio, dalla faccia anteriore del terzo inferiore del femore alla borsa "
      "soprapatellare. Tirano in alto la membrana sinoviale, perché non resti pizzicata fra femore e rotula quando il "
      "ginocchio si estende.",
      both_sides=True, name_it="Articolare del ginocchio", name_la="Musculus articularis genus", tissue="Muscle")


def articularis_cubiti():
    hum, cap = S("Humerus.l"), S("Articular capsule of elbow joint.l")
    both = union(hum, cap)
    out = []
    for x0, x1, z0, w in ((206, 210.5, 1154, 6), (212.5, 216, 1160, 6.5), (219.5, 221.5, 1155, 6)):
        c = []
        for t in np.linspace(0, 1, 9):
            c.append(ray(both, (x0 + (x1 - x0) * t, 120, z0 + (1121 - z0) * t), -Y))
        c = np.array(c) + [0, .7, 0]
        for _ in range(4):  # straight fibres, not sagging into the fossa
            c[1:-1, 1] = np.maximum(c[1:-1, 1], (c[:-2, 1] + c[2:, 1]) / 2)
        out.append(ribbon(c, np.tile(Y, (9, 1)), w, 1.8))
    return join(*out)


P.add("Articularis cubiti muscle", articularis_cubiti, "Medial head of triceps brachii.l",
      "Piccolo gruppo di fibre profonde del capo mediale del tricipite, che dalla faccia posteriore dell'omero scendono alla "
      "capsula posteriore del gomito. La sollevano durante l'estensione; spesso sono considerate parte del tricipite.",
      both_sides=True, name_it="Articolare del gomito", name_la="Musculus articularis cubiti", tissue="Muscle")


def palmaris_brevis():
    """One thin sheet over the base of the hypothenar eminence, grooved along its fibres, with an uneven border at the skin."""
    under = union(*[S(n) for n in ("Abductor digiti minimi of hand.l", "Flexor digiti minimi of hand.l", "Flexor retinaculum of wrist.l",
                                   "Pisiform bone.l", "Palmar aponeurosis.l", "Opponens digiti minimi muscle of hand.l")])
    rows, cols = 64, 54
    s, u = np.linspace(0, 1, rows)[:, None], np.linspace(0, 1, cols)[None]
    a = np.array([261.0, -95, 844.5]) + s[..., None] * np.array([-4.5, 0, -19.5])  # ulnar border of the palmar aponeurosis
    b = np.array([230.0, -95, 839.5]) + s[..., None] * np.array([2.0, 0, -18.5])   # skin of the ulnar border
    g = a * (1 - u[..., None]) + b * u[..., None]
    q, hit = drape(under, g, Y, .75, 14)
    v, f = q.reshape(-1, 3), grid_faces(rows, cols)
    ss, uu = np.broadcast_to(s, (rows, cols)).ravel(), np.broadcast_to(u, (rows, cols)).ravel()
    bundles = 8
    w = np.sin(np.pi * bundles * ss) ** 2
    corner = 1 - np.abs(2 * ss - 1) ** 8
    far = .84 + .09 * corner - .045 * (1 - w) - .03 * np.sin(17 * ss + 1.0) - .02 * np.sin(41 * ss)
    nearer = .06 - .04 * corner + .012 * (1 - w)
    field = np.minimum(np.minimum(far - uu, uu - nearer), np.minimum(ss - .012 - .02 * uu ** 4, .988 - .02 * uu ** 4 - ss) * 1.5)
    v2, f2, _ = clip(v, f, field)
    lab = components(len(v2), f2)[f2[:, 0]]
    v2, f2 = compact(v2, f2[lab == np.bincount(lab).argmax()])
    d = np.array([np.argmin(((v - p) ** 2).sum(1)) for p in v2])
    edge = np.clip(field[d] / .09, 0, 1)
    fibre = .5 + .5 * np.sin(np.pi * (ss[d] * 32 + .35 * np.sin(uu[d] * 5)))
    thick = 1.15 * (.4 + .6 * np.sqrt(edge * (2 - edge))) * (.72 + .28 * np.sqrt(w[d])) * (.86 + .14 * fibre)
    return sheet(v2, f2, thick)


P.add("Palmaris brevis muscle", palmaris_brevis, "Abductor digiti minimi of hand.l",
      "Piccolo muscolo cutaneo sottile alla base dell'eminenza ipotenar: dal margine ulnare dell'aponeurosi palmare e dal "
      "retinacolo dei flessori alla pelle del bordo ulnare della mano. Increspa la pelle, rende la presa più salda e protegge "
      "l'arteria e il nervo ulnare.",
      both_sides=True, name_it="Palmare breve", name_la="Musculus palmaris brevis", tissue="Muscle")


def psoas_minor():
    pso, hip, ili = S("Psoas major.l"), S("Hip bone.l"), S("Iliacus muscle.l")
    spine = union(vert("T12"), vert("L1"), vert("L2"), S("Intervertebral disc T12-L1"), S("Intervertebral disc L1-L2"))
    q, n, _ = spine.near(np.array([22, -3, 1138.0]))
    c, nn, w = [q + n * .4], [n], [5.0]
    for z in np.arange(1118, 899, -11.0):
        sec = pso.v[np.abs(pso.v[:, 2] - z) < 7]
        x = sec[:, 0].min() + np.interp(z, [905, 960, 1050, 1118], [.42, .36, .42, .46]) * np.ptp(sec[:, 0])
        q, m, _ = pso.near(ray(pso, np.array([x, -90, z]), Y))
        wide = np.interp(z, [900, 1035, 1062, 1095, 1125], [5.4, 5.4, 10.4, 14.0, 9.0])
        c.append(q + m * (wide * .165 + .35))
        nn.append(m)
        w.append(wide)
    # Round the medial side of psoas to the pelvic brim.
    em, m, _ = hip.near(np.array([53.0, -19.5, 881]))
    print("      psoas minor from", c[0].round(1), "to the iliopubic eminence", em.round(1))
    c += [c[-1] * .5 + em * .5 + [-1.5, -1.5, 0], em + m * .5]
    nn += [unit(nn[-1] + m), m]
    w += [5.8, 7.0]
    c, nn, w = np.array(c), np.array(nn), np.array(w)
    for _ in range(3):
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
        nn[1:-1] = unit(.5 * nn[1:-1] + .25 * (nn[:-2] + nn[2:]))
    h = np.maximum(w * .33, 1.8)
    c[1:-1] = keep_off(c[1:-1], [spine, pso, ili, hip], h[1:-1] * .5 + .2, 2)
    return ribbon(c, nn, w, h, sides=18, step=3, taper=(.7, .8))


P.add("Psoas minor", psoas_minor, "Psoas major.l",
      "Muscolo sottile con ventre breve e tendine molto lungo, adagiato davanti al grande psoas: dai corpi di T12 e L1 alla "
      "linea pettinea e all'eminenza ileopubica. Manca in più della metà delle persone; flette debolmente il tronco.",
      both_sides=True, name_it="Piccolo psoas", name_la="Musculus psoas minor", region="Arto inferiore", tissue="Muscle")

RIBS = ["First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth", "Eleventh", "Twelfth"]


def subcostales():
    wall = union(*[S(r + " rib.l") for r in RIBS[5:]], S("Innermost intercostal muscles.l"), S("Internal intercostal membrane.l"))
    out = []
    for i, x0, x1, w in ((6, 88, 73, 13), (7, 86, 70, 14), (8, 84, 66, 14), (9, 80, 62, 12)):
        ends = []
        for rib, x in ((i, x0), (i + 2, x1)):
            v = S(RIBS[rib] + " rib.l").v
            k = v[(np.abs(v[:, 0] - x) < 5) & (v[:, 1] > 25)]
            ends.append(np.array([x - 20, 0, k[:, 2].mean() + (-3 if rib == i else 3)]))
        d = unit(np.array([.35, 1, 0]))
        c = drop(wall, np.linspace(ends[0], ends[1], 16) - d * 25, d)
        for _ in range(12):  # taut over the ribs, clear of the intercostal spaces
            c[1:-1, 1] = np.minimum(c[1:-1, 1], (c[:-2, 1] + c[2:, 1]) / 2 + .15)
        c -= d * .5
        out.append(ribbon(c, np.tile(-d, (16, 1)), np.interp(np.linspace(0, 1, 16), [0, .4, 1], [w * .85, w, w]), 1.8, step=2.5,
                          sides=16, taper=(.7, .7)))
        print("      slip rib %d-%d: %s to %s" % (i + 1, i + 3, c[0].round(0), c[-1].round(0)))
    return join(*out)


P.add("Subcostal muscles", subcostales, "Innermost intercostal muscles.l",
      "Sottili fasci muscolari sulla faccia interna della parete toracica posteriore, vicino agli angoli delle ultime coste. "
      "Scavalcano una o due coste, con la stessa direzione degli intercostali interni, e le abbassano nell'espirazione forzata.",
      both_sides=True, name_it="Sottocostali", name_la="Musculi subcostales", region="Torace", tissue="Muscle")

# ------------------------------------------------------------------ sheets over muscles

def cover(target, g, d, lift, thick, blockers=(), extra=None, rounds=10, border=2.5):
    """Sheet draped on `target`; left out where a blocker lies in front of
    it, where the rays miss it or where `extra(points)` < 0."""
    d = unit(np.asarray(d, float))
    q, hit = drape(target, g, d, lift, rounds)
    r, c, _ = q.shape
    m = np.where(hit, 1.0, -1.0)
    for b in blockers:
        for i in range(r):
            for j in range(c):
                h = ray(b, g[i, j], d)
                if h is not None and (h - g[i, j]) @ d < (q[i, j] - g[i, j]) @ d + 1.0:
                    m[i, j] = -1
    v, f = q.reshape(-1, 3), grid_faces(r, c)
    s = smooth(m.ravel(), f, 2)
    if extra is not None:
        s = np.minimum(s, extra(v))
    v, f = trim(v, f, lambda _: s)
    return thin(v, f, thick, border=border)


def rows_x(z, x0, x1, cols, y):
    """Grid of rows at heights `z` from x0(z) to x1(z), all at depth `y`."""
    u = np.linspace(0, 1, cols)
    return np.stack([np.stack([a + (b - a) * u, np.full(cols, y), np.full(cols, h)], 1) for a, b, h in zip(x0, x1, z)])


def rectus_edges(z):
    v = S("Rectus abdominis muscle.l").v
    a = np.array([[v[np.abs(v[:, 2] - h) < 9][:, 0].min(), v[np.abs(v[:, 2] - h) < 9][:, 0].max()] for h in z])
    k = np.ones(7) / 7
    return [np.convolve(np.pad(a[:, i], 3, mode="edge"), k, "valid") for i in (0, 1)]


def rectus_sheath(front):
    mus = union(S("Rectus abdominis muscle.l"), S("Pyramidalis muscle.l"))
    z = np.linspace(852, 1250, 84) if front else np.linspace(930, 1240, 68)
    a, b = rectus_edges(z)
    g = rows_x(z, a - 1.0, b - .6, 19, -160 if front else 0)
    if front:
        return cover(mus, g, Y, .55, 1.0, extra=lambda v: 1.0 + 0 * v[:, 0])
    ribs = union(*[S("Costal cartilage of %s rib.l" % n) for n in ("sixth", "seventh", "eighth", "ninth")])

    def arc(v):  # arcuate line: free edge, higher in the middle
        x0, x1 = np.interp(v[:, 2], z, a), np.interp(v[:, 2], z, b)
        u = np.clip((v[:, 0] - x0) / (x1 - x0) * 2 - 1, -1, 1)
        return (v[:, 2] - (936 + 20 * (1 - u ** 2))) / 5
    return cover(mus, g, -Y, .55, .9, blockers=[ribs], extra=arc)


P.add("Anterior layer of rectus sheath", lambda: rectus_sheath(True), "Rectus abdominis muscle.l",
      "Lamina anteriore della guaina che avvolge il retto dell'addome. Copre il muscolo per tutta la sua altezza, dalle "
      "cartilagini costali al pube, ed è formata dalle aponeurosi dell'obliquo esterno e, in parte, dell'obliquo interno; sotto "
      "la linea arcuata vi passano tutte e tre le aponeurosi. Aderisce alle intersezioni tendinee.",
      both_sides=True, name_it="Lamina anteriore della guaina del muscolo retto", name_la="Lamina anterior vaginae musculi recti abdominis",
      group="Rectus sheath", region="Addome", tissue="Tendon")
P.add("Posterior layer of rectus sheath", lambda: rectus_sheath(False), "Rectus abdominis muscle.l",
      "Lamina posteriore della guaina del retto dell'addome, formata dalle aponeurosi dell'obliquo interno e del trasverso. Dal "
      "margine costale scende dietro il muscolo e finisce con un bordo libero concavo, la linea arcuata, a metà strada fra "
      "ombelico e pube; più in basso resta soltanto la fascia trasversale.",
      both_sides=True, name_it="Lamina posteriore della guaina del muscolo retto", name_la="Lamina posterior vaginae musculi recti abdominis",
      group="Rectus sheath", region="Addome", tissue="Tendon")


def erector_aponeurosis():
    mus = union(S("Longissimus thoracis muscle.l"), S("Iliocostalis lumborum muscle.l"), S("Spinalis thoracis muscle.l"),
                S("Multifidus lumborum muscle.l"), S("Sacrum"), *[vert("L%d" % i) for i in range(1, 6)], vert("T12"))
    z = np.linspace(888, 1152, 62)
    x0 = np.interp(z, [888, 930, 985, 1152], [5.5, 3.0, 1.6, 1.6])
    x1 = np.interp(z, [888, 940, 985, 1040, 1100, 1152], [24, 40, 58, 55, 52, 55])
    g = rows_x(z, x0, x1, 27, 150)

    def top(v):  # tongues of tendon on longissimus and iliocostalis
        u = (v[:, 0] - 1.6) / 52
        low = 900 - 14 * np.sqrt(np.clip(1 - ((v[:, 0] - 13) / 13) ** 2, 0, 1))
        return np.minimum(1108 + 40 * np.abs(np.sin(np.pi * (u * 4.0 + .12))) ** 1.3 - v[:, 2], v[:, 2] - low) / 6
    return cover(mus, g, -Y, .8, 1.5, extra=top, rounds=16)


P.add("Erector spinae aponeurosis", erector_aponeurosis, "Longissimus thoracis muscle.l",
      "Larga lamina tendinea sulla faccia posteriore dei muscoli erettori nella regione lombosacrale, sotto la fascia "
      "toracolombare. Li ancora ai processi spinosi lombari, alla cresta sacrale mediana e alla cresta iliaca; in alto si divide in "
      "strisce tendinee sul lunghissimo e sull'ileocostale.",
      both_sides=True, name_it="Aponeurosi dell'erettore della colonna", name_la="Aponeurosis erectoris spinae",
      group="Erector spinae muscles", region="Dorso", tissue="Tendon")


def gluteal_aponeurosis():
    med, hip = S("Gluteus medius muscle.l"), S("Hip bone.l")
    stop = [S("Gluteus maximus muscle.l"), S("Tensor fasciae latae.l")]
    y, z = np.linspace(-26, 62, 34), np.linspace(842, 1022, 64)
    g = np.stack(np.meshgrid(z, y, indexing="ij"), -1)
    g = np.stack([np.full(g.shape[:2], 230.0), g[..., 1], g[..., 0]], -1)
    d = unit(np.array([-1, 0, -.12]))
    g = g - d * 40
    return cover(union(med, hip), g, d, .9, 1.1, blockers=stop, rounds=14,
                 extra=lambda v: np.minimum((v[:, 2] - 858) / 5, smooth(6 - med.dist(v), grid_faces(64, 34), 25)) / 3)


P.add("Gluteal aponeurosis", gluteal_aponeurosis, "Fascia lata.l",
      "Parte robusta della fascia lata tesa fra la cresta iliaca e il margine superiore del grande gluteo, davanti al quale copre "
      "il medio gluteo. Dà attacco a parte delle fibre del medio gluteo e in basso continua nel tratto ileotibiale.",
      both_sides=True, name_it="Aponeurosi glutea", name_la="Aponeurosis glutea", tissue="Tendon")


def palmar_carpal():
    fas, ret = S("Antebrachial fascia.l"), S("Flexor retinaculum of wrist.l")
    c = fas.v[(fas.v[:, 2] > 866) & (fas.v[:, 2] < 886)].mean(0)
    v, f = subdivide(fas.v, fas.f, 1.4)
    n = unit(smooth(vnormals(v, f), f, 6))
    out = unit((v - c) * [.7, 1, 0])
    mid = 877 + (v[:, 0] - 262) * .16
    s = np.minimum((7.5 - np.abs(v[:, 2] - mid)) / 2, np.minimum((n * out).sum(1) - .1, -(v[:, 1] - c[1]) / 6 - .15) * 4)
    v, f = trim(v, f, lambda _: s)
    v = v + unit(smooth(vnormals(v, f), f, 5)) * .55
    d = ret.dist(v)
    v = v + unit((v - c) * [.7, 1, 0]) * smooth(np.clip((1.6 - d) * 1.2, 0, 1.6), f, 6)[:, None]
    return thin(v, f, 1.0, border=1.5)


P.add("Palmar carpal ligament", palmar_carpal, "Flexor retinaculum of wrist.l",
      "Ispessimento trasversale della fascia dell'avambraccio sul lato palmare del polso, in continuità con il retinacolo degli "
      "estensori. È più prossimale e più superficiale del retinacolo dei flessori; ricopre l'arteria e il nervo ulnare.",
      both_sides=True, name_it="Legamento carpale palmare", name_la="Ligamentum carpi palmare", system="Legamenti", tissue="Tendon")

STERNUM = ["Body of sternum", "Manubrium of sternum"]


def radiate(side):
    ste = union(*[S(n) for n in STERNUM])
    out = []
    sg = 1 if side == "l" else -1
    for i, r in enumerate(("second", "third", "fourth", "fifth", "sixth", "seventh")):
        rib = S("Costal cartilage of %s rib.%s" % (r, side))
        v = rib.v
        end = v[v[:, 0] * sg < (v[:, 0] * sg).min() + 5]
        c = np.array([end[:, 0].mean() + sg * 3, end[:, 1].min() - 30, end[:, 2].mean()])
        reach = (17, 17, 17, 16, 13, 9)[i]
        a = np.radians(np.linspace(*((-62, 62) if i < 4 else (-25, 65) if i == 4 else (10, 75)), 29))
        w = np.abs(np.sin(np.linspace(0, np.pi * (5 if i < 4 else 4), 29)))
        u = np.stack([-sg * np.cos(a), 0 * a, np.sin(a)], 1)
        s = np.linspace(0, 1, 13)[:, None, None]
        g = c + [0, 0, 1] * (5 * np.sin(a))[None, :, None] + s * (reach * (.86 + .14 * w))[None, :, None] * u
        q, _ = drape(union(ste, rib), g, Y, .35, 8)
        f = grid_faces(13, 29)
        out.append(thin(q.reshape(-1, 3), f, .6, border=1.2))
    return join(*out)


for sd in "lr":
    P.add("Radiate sternochondral ligaments", lambda sd=sd: radiate(sd), "Costal cartilage of third rib." + sd,
          "Fibre a ventaglio che dall'estremità sternale delle cartilagini costali dalla seconda alla settima si spandono sulla "
          "faccia anteriore dello sterno. Rinforzano le articolazioni sternocostali; intrecciandosi con quelle del lato opposto "
          "formano la membrana sternale.",
          side=sd, name_it="Legamenti sternocostali raggiati", name_la="Ligamenta sternocostalia radiata", system="Legamenti",
          region="Torace", tissue="Tendon")


def sternal_membrane():
    ste = S("Body of sternum")
    z = np.linspace(1236, 1362, 50)
    lim = [ste.v[np.abs(ste.v[:, 2] - h) < 6][:, 0] for h in np.clip(z, 1241, 1358)]
    x0, x1 = [np.convolve(np.pad([q(a) for a in lim], 4, mode="edge"), np.ones(9) / 9, "valid") for q in (np.min, np.max)]
    g = rows_x(z, x0 + 1.5, x1 - 1.5, 19, -150)
    return cover(ste, g, Y, .3, .5, rounds=6, border=1.5)


P.add("Sternal membrane", sternal_membrane, "Body of sternum",
      "Strato fibroso robusto che aderisce alla faccia anteriore del corpo dello sterno. Nasce dall'intreccio dei legamenti "
      "sternocostali raggiati dei due lati con il periostio e con le fibre d'origine del grande pettorale.",
      name_it="Membrana sternale", name_la="Membrana sterni", system="Legamenti", region="Torace", tissue="Tendon")

# ------------------------------------------------------------------ ligaments of trunk and pelvis

def web(a, b, bones, gap, thick, rows=11, cols=13, bow=None, waist=0.0, border=1.2):
    """Thin band between two rails (rows of points, same direction): `bow` is
    an offset at mid length, `waist` draws the side borders in."""
    a, b = resample(np.asarray(a, float), cols), resample(np.asarray(b, float), cols)
    t = np.linspace(0, 1, rows)[:, None, None]
    g = a[None] * (1 - t) + b[None] * t
    m = np.sin(np.pi * t)
    g = g + (g.mean(1, keepdims=True) - g) * waist * m
    if bow is not None:
        g = g + np.asarray(bow, float) * m
    f = grid_faces(rows, cols)
    v = g.reshape(-1, 3)
    if bones:
        for _ in range(3):
            v = keep_off(v, bones, gap)
            w = smooth(v, f, 1)
            v[cols:-cols] = w[cols:-cols]
        v[cols:-cols] = keep_off(v[cols:-cols], bones, gap)
    return thin(v, f, thick, border=border)


def edge_line(v, xs, k, sign, width=2.0):
    """For every x the point of `v` with the highest (sign 1) or lowest (-1)
    z, as a smooth row."""
    p = np.array([(lambda q: q[(sign * q[:, 2]).argmax()])(v[np.abs(v[:, 0] - x) < width]) for x in xs])
    p[:, 0] = xs
    for j in (1, 2):
        p[:, j] = np.convolve(np.pad(p[:, j], k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid")
    return p


def rounded(rows, cols, power=7):
    """Field over a grid that cuts its corners off."""
    a, b = np.linspace(-1, 1, rows)[:, None], np.linspace(-1, 1, cols)[None]
    return (1.05 - np.abs(a) ** power - np.abs(b) ** power).ravel()


def cloud(k):
    """Dense points on a bone."""
    s = S(k) if isinstance(k, str) else k
    return subdivide(s.v, s.f, 2.0)[0]


RIB_NAMES = "First Second Third Fourth Fifth Sixth Seventh Eighth Ninth Tenth Eleventh Twelfth".split()


def costotransverse(kind):
    out = []
    for k in range(2, 13):
        if kind == "lateral" and k > 10:  # no costotransverse joint on the floating ribs
            continue
        rib, own, up = S("%s rib.l" % RIB_NAMES[k - 1]), vert("T%d" % k), vert("T%d" % (k - 1))
        r, o, u = cloud(rib), cloud(own), cloud(up)
        back = lambda v: v[:, 1] > np.percentile(v[:, 1], 30)  # noqa: E731
        tip = o[o[:, 0].argmax()]
        if kind == "superior":
            x1 = u[back(u)][:, 0].max() - (5 if k < 11 else 3)  # below the free part of the process
            x0 = max(x1 - 9, r[:, 0].min() + 2)
            xs = np.linspace(x0, max(x1, x0 + 7), 7)
            low = np.array([(lambda q: q[q[:, 2].argmax()])(r[np.abs(r[:, 0] - x) < 1.6]) for x in xs])
            tu = u[back(u) & (u[:, 0] > 13)]
            top = np.array([(lambda q: q[q[:, 2].argmin()])(tu[np.abs(tu[:, 0] - x) < 1.6]) for x in xs])
            for c in (low, top):
                for j in (1, 2):
                    c[:, j] = np.convolve(np.pad(c[:, j], 2, mode="edge"), np.ones(5) / 5, "valid")
            low, top = near(rib, low)[0], near(up, top)[0]
            gap = np.linalg.norm(top - low, axis=1).mean()
            if gap > 26:
                print("      check: rib", k, "gap", round(float(gap), 1))
            out.append(web(low - [0, 0, .4], top + [0, 0, .4], [rib, up], .5, 1.3, waist=.1))
        else:
            q = o[(o[:, 0] > tip[0] - 4)]
            a = q[(q[:, 1] + .3 * q[:, 2]).argmax()] - [1, 0, 0]
            w = r[(r[:, 0] > tip[0] + 2) & (r[:, 0] < tip[0] + 10)]
            b = w[np.linalg.norm(w - (a + [7, 1, 0]), axis=1).argmin()]
            n = unit(np.cross(b - a, [0, -.3, 1]) * np.sign(np.cross(b - a, [0, -.3, 1])[1]))
            p = np.linspace(a, b, 7) + n * .8
            p[1:-1] = keep_off(p[1:-1], [rib, own], 1.0, 2)
            out.append(ribbon(p, np.tile(n, (7, 1)), 6.0, 1.9, sides=12, step=1.3, taper=(.6, .6)))
    return join(*out)


P.add("Superior costotransverse ligament", lambda: costotransverse("superior"), "Costotransverse ligament.l",
      "Lamine fibrose che dalla cresta del collo delle coste, dalla seconda alla dodicesima, salgono al margine inferiore del "
      "processo trasverso della vertebra soprastante. Medialmente il loro bordo delimita il passaggio del ramo dorsale del nervo spinale.",
      both_sides=True, name_it="Legamento costotrasversario superiore", name_la="Ligamentum costotransversarium superius",
      system="Legamenti", region="Dorso", tissue="Tendon")
P.add("Lateral costotransverse ligament", lambda: costotransverse("lateral"), "Costotransverse ligament.l",
      "Corti legamenti robusti che uniscono l'apice del processo trasverso alla parte non articolare del tubercolo costale. "
      "Rinforzano da dietro le articolazioni costotrasversarie delle prime dieci coste.",
      both_sides=True, name_it="Legamento costotrasversario laterale", name_la="Ligamentum costotransversarium laterale",
      system="Legamenti", region="Dorso", tissue="Tendon")


def rail(surf, x0, x1, y, z, d, n=9):
    """Row of points across the midline dropped on a bone."""
    x = np.linspace(x0, x1, n)
    return drop(surf, np.stack([x, np.full(n, float(y)), np.full(n, float(z))], 1), d)


def atlantoaxial(front):
    c1, c2 = vert("C1"), vert("C2")
    v1, v2 = cloud("Atlas (C1)"), cloud("Axis (C2)")
    if front:
        x = np.linspace(-10, 10, 13)
        a = near(c1, edge_line(v1[v1[:, 1] < 6], x, 2, -1))[0] - Y * .6
        b = rail(c2, -7, 7, -30, 1521, Y, 13)
        b[:, 1] = np.minimum(b[:, 1], 5)
        return web(a, b - Y * .3, [c1, c2], .4, 1.4, rows=15, waist=.05)
    x = np.linspace(-15, 15, 17)
    a = near(c1, edge_line(v1[v1[:, 1] > 22], x, 2, -1))[0]
    b = near(c2, edge_line(v2[v2[:, 1] > 22], x, 2, 1))[0]
    print("      membrane from", a[[0, 8]].round(1).tolist(), "to", b[[0, 8]].round(1).tolist())
    return web(a + Y * .6, b + Y * .6, [c1, c2, S("Ligamenta flava")], .5, 1.0, cols=25, rows=13)


P.add("Anterior atlantoaxial membrane", lambda: atlantoaxial(True), "Anterior longitudinal ligament",
      "Robusta membrana tesa fra il margine inferiore dell'arco anteriore dell'atlante e la faccia anteriore del corpo dell'asse. "
      "Al centro è rinforzata dal tratto più alto del legamento longitudinale anteriore; limita l'estensione.",
      name_it="Membrana atlantoassiale anteriore", name_la="Membrana atlantoaxialis anterior", system="Legamenti", region="Collo",
      tissue="Tendon")
P.add("Posterior atlantoaxial membrane", lambda: atlantoaxial(False), "Ligamenta flava",
      "Membrana sottile e larga che collega il margine inferiore dell'arco posteriore dell'atlante alle lamine dell'asse. Occupa il "
      "posto che più in basso spetta ai legamenti gialli; ai lati la attraversa il secondo nervo cervicale.",
      name_it="Membrana atlantoassiale posteriore", name_la="Membrana atlantoaxialis posterior", system="Legamenti", region="Collo",
      tissue="Tendon")


def cruciform(up):
    c2, occ = vert("C2"), vert("O")
    if up:
        end = occ.near(np.array([0, 11.5, 1562.0]))[0]
        c = np.array([[0, 17.3, 1542], [0, 17.0, 1547], [0, 15.8, 1553], (np.array([0, 15.8, 1553]) + end) / 2 + [0, .5, 0], end])
        w, h = [6.5, 5.5, 4.6, 4.8, 6.0], [1.1, 1.0, 1.0, 1.0, .9]
    else:
        end = drop(c2, [[0, 27, 1520]], -Y)[0]
        c = np.array([[0, 17.3, 1542], [0, 17.2, 1537], [0, 17.0, 1530], [0, 16.6, 1525], end])
        w, h = [6.5, 5.2, 4.6, 5.0, 6.0], [1.1, 1.0, 1.0, 1.0, .9]
    c[1:-1] = keep_off(c[1:-1], [c2, occ], .8, 2)
    print("      band ends at", end.round(1))
    return ribbon(c, np.tile(Y, (len(c), 1)), w, h, sides=12, step=1.0, taper=(.8, .8))


for nm, it, la, up, where in (
        ("Superior", "superiore", "superior", True, "sale dal legamento trasverso dell'atlante al margine anteriore del grande forame dell'osso "
         "occipitale, fra il legamento dell'apice del dente e la membrana tettoria"),
        ("Inferior", "inferiore", "inferior", False, "scende dal legamento trasverso dell'atlante alla faccia posteriore del corpo dell'asse, davanti "
         "alla membrana tettoria")):
    P.add(nm + " longitudinal band of cruciform ligament", lambda up=up: cruciform(up), "Posterior longitudinal ligament",
          "Fascio verticale sottile che %s. Con il fascio opposto e con il legamento trasverso forma il legamento crociato "
          "dell'atlante." % where,
          name_it="Fascicolo longitudinale %s del legamento crociato" % it, name_la="Fasciculus longitudinalis %s ligamenti cruciformis" % la,
          group="Cruciform ligament", system="Legamenti", region="Collo", tissue="Tendon")


def sacrococcygeal(kind):
    sac, coc = vert("S"), vert("Co")
    all_ = union(sac, coc, S("Sacrococcygeal symphysis"))
    if kind == "anterior":
        z = np.linspace(880, 846, 14)
        g = np.stack([np.stack([np.linspace(-1, 1, 11) * w, np.full(11, 20.0), np.full(11, h)], 1)
                      for h, w in zip(z, np.interp(z, [846, 862, 880], [5.5, 7.5, 5.5]))])
        q, _ = drape(all_, g, Y, .3, 6)
        return thin(*trim(q.reshape(-1, 3), grid_faces(14, 11), lambda _: rounded(14, 11), 1), 1.1, border=1.5)
    if kind == "deep":
        z = np.linspace(886, 850, 15)
        p = drop(all_, np.stack([0 * z, np.full(15, 110.0), z], 1), -Y)
        p[:, 1] = np.minimum(p[:, 1], 85.5)
        for _ in range(4):
            p[1:-1, 1] = np.maximum(p[1:-1, 1], (p[:-2, 1] + p[2:, 1]) / 2)
        return ribbon(p + [0, .5, 0], np.tile(Y, (15, 1)), 6, 1.2, sides=12, taper=(.8, .8))
    if kind == "superficial":
        z = np.linspace(892, 847, 18)
        g = np.stack([np.stack([np.linspace(-1, 1, 13) * w, np.full(13, 130.0), np.full(13, h)], 1)
                      for h, w in zip(z, np.interp(z, [847, 862, 878, 892], [5, 6.5, 8.5, 9.5]))])
        q, _ = drape(all_, g, -Y, .5, 40)
        k = np.linspace(0, 1, 18)[:, None]
        q[..., 1] = np.maximum(q[..., 1], np.minimum(88.0, 90 - 6 * k))  # bridges the sacral hiatus
        q[..., 1] = np.stack([smooth(q[..., 1].ravel(), grid_faces(18, 13), 2)]).reshape(18, 13)
        return thin(*trim(q.reshape(-1, 3), grid_faces(18, 13), lambda _: rounded(18, 13), 1), 1.3, border=1.5)
    a = sac.near(np.array([21.0, 74, 873]))[0]
    b = coc.near(np.array([17.5, 77, 855]))[0]
    p = keep_off(np.linspace(a, b, 8) + np.sin(np.linspace(0, np.pi, 8))[:, None] * [1.2, 0, 0], [sac, coc], .7)
    p[[0, -1]] = a, b
    print("      lateral from", a.round(1), "to", b.round(1))
    return ribbon(p, np.tile(Y, (8, 1)), 5, 1.8, sides=12, taper=(.8, .8))


for en, it, la, kind, both_, d in (
        ("Anterior", "anteriore", "anterius", "anterior", False,
         "Fibre che scendono dalla faccia pelvica del sacro a quella del coccige e continuano verso il basso il legamento longitudinale anteriore."),
        ("Superficial posterior", "posteriore superficiale", "posterius superficiale", "superficial", False,
         "Lamina tesa dal margine dello iato sacrale alla faccia dorsale del coccige. Chiude quasi del tutto l'estremità inferiore del "
         "canale sacrale; l'ago la attraversa nell'anestesia caudale."),
        ("Deep posterior", "posteriore profondo", "posterius profundum", "deep", False,
         "Stretto nastro teso dalla faccia posteriore del corpo dell'ultima vertebra sacrale al dorso del coccige, sul pavimento del canale "
         "sacrale. Continua il legamento longitudinale posteriore."),
        ("Lateral", "laterale", "laterale", "lateral", True,
         "Unisce il processo trasverso della prima vertebra coccigea all'angolo inferolaterale del sacro e completa il foro da cui esce il "
         "ramo anteriore del quinto nervo sacrale.")):
    P.add(en + " sacrococcygeal ligament", lambda kind=kind: sacrococcygeal(kind), "Sacrococcygeal symphysis", d, both_sides=both_,
          name_it="Legamento sacrococcigeo " + it, name_la="Ligamentum sacrococcygeum " + la,
          system="Legamenti", region="Pelvi", tissue="Tendon")


def anococcygeal():
    coc, eas = vert("Co"), union(S("External anal sphincter.l"), S("External anal sphincter.r"))
    a, b = np.array([0, 67.2, 819.5]), coc.near(np.array([0, 68.5, 829.5]))[0]
    print("      from", a, "to coccyx", b.round(1))
    a0 = a + [0, -.6, -6]
    p = np.array([a0, a, (a + b) / 2 + [0, .6, -.4], b, b + [0, 2.0, 4.0]])
    p[3:] = [coc.near(q)[0] for q in p[3:]]
    n = np.array([[0, .95, -.3], [0, .85, -.5], [0, .8, -.6], [0, .85, -.5], [0, .9, -.4]])
    return ribbon(p, n, [5.5, 7, 7, 7, 5], [2.4, 3, 3, 2.2, 1.6], sides=14, step=1.2, taper=(.7, .7))


P.add("Anococcygeal ligament", anococcygeal, "External anal sphincter.l",
      "Tratto fibroso e muscolare sulla linea mediana fra lo sfintere esterno dell'ano e l'apice del coccige. Vi si inseriscono fibre dei "
      "due elevatori dell'ano; sostiene da dietro il canale anale.",
      name_it="Legamento anococcigeo", name_la="Ligamentum anococcygeum", system="Legamenti", region="Pelvi", tissue="Tendon")


def lacunar():
    ing, hip = S("Inguinal ligament.l"), S("Hip bone.l")
    apex = np.array([20.5, -51.0, 852.0])
    a = ing.near(np.array([32.5, -44, 858.5]))[0]
    b = np.array([33.0, -35.5, 858.0])  # pecten
    t, s = np.linspace(0, 1, 15), np.linspace(0, 1, 17)
    d = unit((1 - t)[:, None] * unit(a - apex) + t[:, None] * unit(b - apex))
    # Crescent-shaped lateral border.
    r = ((1 - t) * np.linalg.norm(a - apex) + t * np.linalg.norm(b - apex)) * (1 - .2 * np.sin(np.pi * t))
    g = apex + s[None, :, None] * r[:, None, None] * d[:, None]
    floor = np.stack([drop(hip, np.stack([q[:, 0], q[:, 1], np.full(17, 900.0)], 1), -Z)[:, 2] for q in g])
    f = grid_faces(15, 17)
    g[-1, :, 2] = floor[-1] + .3
    g[..., 2] = np.maximum(smooth(np.maximum(g[..., 2], floor + .7).ravel(), f, 2).reshape(15, 17), floor + .6)
    print("      lacunar lateral border", g[0, -1].round(1), g[-1, -1].round(1), "above bone", (g[..., 2] - floor).max().round(1))
    return thin(g.reshape(-1, 3), f, 1.2, border=1.0)


P.add("Lacunar ligament", lacunar, "Inguinal ligament.l",
      "Lamina triangolare che dall'estremità mediale del legamento inguinale si piega indietro fino al pettine del pube. Il suo bordo "
      "laterale, concavo e tagliente, forma il margine mediale dell'anello femorale.",
      both_sides=True, name_it="Legamento lacunare", name_la="Ligamentum lacunare", system="Legamenti", region="Pelvi", tissue="Tendon")



def pectineal():
    """Fibrous ridge along the pecten pubis, from the lacunar ligament to the iliopubic eminence."""
    hip = S("Hip bone.l")
    v = cloud("Hip bone.l")
    v = v[(v[:, 1] < -17) & (v[:, 2] > 845)]
    x = np.linspace(31.5, 53, 14)
    p = edge_line(v, x, 2, 1, 1.6)
    q, n, _ = near(hip, p)
    n = unit(smooth_rows(n + [0, -.25, .5]))
    print("      pectineal ligament from", q[0].round(1), "to", q[-1].round(1))
    return ribbon(q + n * .7, n, np.interp(x, [31.5, 40, 53], [6.5, 6.0, 3.6]), np.interp(x, [31.5, 40, 53], [1.9, 2.3, 1.4]), sides=16,
                  step=1.2, taper=(.8, .35))


def smooth_rows(n, k=2):
    return np.stack([np.convolve(np.pad(n[:, j], k, mode="edge"), np.ones(2 * k + 1) / (2 * k + 1), "valid") for j in range(3)], 1)


P.add("Pectineal ligament", pectineal, "Inguinal ligament.l",
      "Robusta striscia fibrosa che continua il legamento lacunare di lato, lungo il pettine del pube, e si fonde con il periostio. È un "
      "punto d'ancoraggio sicuro nella riparazione chirurgica delle ernie inguinali e femorali (legamento di Cooper).",
      both_sides=True, name_it="Legamento pettineo", name_la="Ligamentum pectineum", system="Legamenti", region="Pelvi", tissue="Tendon")


def inguinal_falx():
    """Common tendon of internal oblique and transversus: from their lower border, behind the spermatic cord, to the pubic crest and pecten."""
    hip, tra = S("Hip bone.l"), S("Transversus abdominis muscle.l")
    a = np.array([[26.0, -55.5, 870], [30.5, -56, 874], [36.5, -53.5, 879], [42.5, -51, 883]])
    a = np.array([tra.near(q)[0] for q in a])
    b = np.array([[21.5, -47.5, 860], [26, -43, 860], [30.5, -38.5, 862], [35, -35, 864]])
    b = np.array([hip.near(q)[0] for q in b])
    print("      inguinal falx", a.round(1).tolist(), b.round(1).tolist())
    cord = Surf(*tube([[56, -43, 889], [51, -45, 880], [45, -49.5, 870], [37, -51, 863], [31.5, -54.5, 855], [28, -56, 846]], 6.8))
    return web(a, b, [cord, S("Rectus abdominis muscle.l"), S("Pyramidalis muscle.l"), hip], .75, .9, rows=25, cols=21,
               waist=.12, border=1.5)


P.add("Inguinal falx", inguinal_falx, "Transversus abdominis muscle.l",
      "Fibre tendinee più basse dell'obliquo interno e del trasverso dell'addome, che scavalcano ad arco il funicolo spermatico (nella donna il legamento rotondo dell'utero) e scendono "
      "dietro di esso fino alla cresta e al pettine del pube. Rinforzano la parete posteriore del canale inguinale, dietro l'anello "
      "superficiale.",
      both_sides=True, name_it="Falce inguinale (tendine congiunto)", name_la="Falx inguinalis", region="Addome", tissue="Tendon")

# ------------------------------------------------------------------ pubic symphysis

HIPS = [S("Hip bone.l"), S("Hip bone.r")]


def interpubic():
    a, b = disc_grid(23)
    e = np.array([.66, -.75])  # long axis of the joint surface, (y, z)
    c = np.array([-37.5, 839.5])
    y = c[0] + a * 17.5 * e[0] + b * 7.0 * -e[1]
    z = c[1] + a * 17.5 * e[1] + b * 7.0 * e[0]
    half = []
    rim = np.sqrt(np.clip(1 - np.maximum(np.abs(np.linspace(-1, 1, 23))[:, None], np.abs(np.linspace(-1, 1, 23))[None]) ** 8, 0, 1))
    for k, sg in ((0, 1), (1, -1)):
        x = np.full(y.shape, np.nan)
        for i in range(23):
            for j in range(23):
                h = ray(HIPS[k], (0, y[i, j], z[i, j]), X * sg, 12)
                x[i, j] = abs(h[0]) if h is not None else np.nan
        far = np.minimum(np.where(np.isfinite(x), x, 5.0), 5.0)
        far = smooth(far.ravel(), grid_faces(23, 23), 1).reshape(23, 23)
        far = np.minimum(far, np.where(np.isfinite(x), x, 9)) + .15
        half.append(sg * (far * (.35 + .65 * rim)))
    print("      symphysis half width", np.percentile(np.abs(half[0]), [5, 50, 95]).round(1))
    va, vb = [np.stack([h, y, z], -1).reshape(-1, 3) for h in half]
    v, f = np.vstack([va, vb]), grid_faces(23, 23)
    i = np.arange(23 * 23).reshape(23, 23)
    loop = np.r_[i[0, :-1], i[:-1, -1], i[-1, :0:-1], i[:0:-1, 0]]
    nx, o = np.roll(loop, -1), 23 * 23
    side = np.vstack([np.stack([loop, nx, loop + o], 1), np.stack([nx, nx + o, loop + o], 1)])
    f = np.vstack([f, f[:, ::-1] + o, side])
    return close(v, f)


def pubic(sup):
    disc = Surf(*interpubic())
    both_ = union(*HIPS, disc)
    if sup:
        x = np.linspace(-20, 20, 27)
        p = drop(both_, np.stack([x, -47.5 - .4 * np.cos(x / 14), np.full(27, 900.0)], 1), -Z)
        for _ in range(3):
            p[1:-1, 2] = np.maximum(p[1:-1, 2], (p[:-2, 2] + p[2:, 2]) / 2)
        return ribbon(p + [0, 0, .5], np.tile(Z, (27, 1)), np.interp(np.abs(x), [0, 20], [9.5, 6.5]), 2.2, sides=16, taper=(.6, .6))
    # Arcuate ligament: an arch under the joint, on the inferior rami.
    legs = np.array([[0, -26.0, 824.8], [3.2, -25.5, 823.6], [6.2, -24.5, 820.5], [8.6, -23, 816.2], [10.4, -21, 811.8]])
    q = keep_off(legs[1:], [HIPS[0]], .6, 2)
    q[-1] = HIPS[0].near(legs[-1])[0]
    p = np.vstack([q[::-1] * [-1, 1, 1], legs[:1], q])
    n = unit(np.stack([p[:, 0] * .16, np.full(9, .35), np.full(9, 1.0)], 1) * [1, 1, 1])
    return ribbon(p, n, [7, 8.5, 9.5, 10, 10.5, 10, 9.5, 8.5, 7], [2.5, 3.2, 4, 4.4, 4.6, 4.4, 4, 3.2, 2.5], sides=16, step=1.2, taper=(.7, .7))


P.add("Interpubic disc", interpubic, "Interpubic disc",
      "Disco di fibrocartilagine che unisce le facce sinfisarie delle due ossa pubiche, rivestite da un sottile strato di cartilagine "
      "ialina. È più spesso davanti che dietro e nell'adulto contiene spesso una piccola fessura; attutisce gli urti e lascia movimenti "
      "di pochi millimetri.",
      replaces=["Interpubic disc", "Pubic symphysis"], group="Pubic symphysis", region="Pelvi", name_it="Disco interpubico",
      name_la="Discus interpubicus")
P.add("Superior pubic ligament", lambda: pubic(True), "Superior pubic ligament",
      "Nastro fibroso che passa da un tubercolo pubico all'altro sopra la sinfisi e aderisce al disco interpubico.",
      replaces=["Superior pubic ligament"], group="Pubic symphysis", region="Pelvi", name_it="Legamento pubico superiore",
      name_la="Ligamentum pubicum superius")
P.add("Inferior pubic ligament", lambda: pubic(False), "Inferior pubic ligament",
      "Robusto arco fibroso sotto la sinfisi, teso fra i rami inferiori delle due ossa pubiche; arrotonda l'angolo sottopubico. Fra il suo "
      "margine inferiore e il perineo passa la vena dorsale profonda del pene o del clitoride.",
      replaces=["Inferior pubic ligament"], group="Pubic symphysis", region="Pelvi", name_it="Legamento pubico inferiore",
      name_la="Ligamentum pubicum inferius")


# ------------------------------------------------------------------ knee

def meniscofemoral(front):
    men, fem, pcl = S("Lateral meniscus.l"), S("Femur.l"), S("Posterior cruciate ligament.l")
    a = men.near(np.array([85.0, 42.0, 431.5]))[0]
    if front:
        b, mid = np.array([58.0, 34.0, 443.0]), np.array([[79, 35.5, 434.5], [71.5, 33.6, 438.0], [65, 33.5, 441.0]])
    else:
        b, mid = np.array([58.0, 45.0, 451.0]), np.array([[82.5, 49.8, 434.5], [77.0, 53.0, 440.0], [69.0, 51.5, 446.5]])
    b = fem.near(b)[0]
    c = np.vstack([a + [1.5, 0, 0], mid, b])
    w = 3.6 if front else 4.8
    c = spline(c, 13)
    c[1:-1] = keep_off(c[1:-1], [pcl, S("Anterior cruciate ligament.l")], 1.5, 2)
    c[2:-2] = keep_off(c[2:-2], [fem, S("Tibia.l")], 1.2)
    c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
    print("      meniscofemoral length", np.linalg.norm(np.diff(c, axis=0), axis=1).sum().round(1), "to", b.round(1))
    return ribbon(c, np.tile(-Y if front else Y, (13, 1)), np.r_[w + 1, [w] * 11, w + 1.5], 1.8, sides=12, step=1.3, taper=(.8, .8))


for en, it, la, fr, d in (
        ("Anterior", "anteriore", "anterius", True, "davanti al legamento crociato posteriore (legamento di Humphrey)"),
        ("Posterior", "posteriore", "posterius", False, "dietro il legamento crociato posteriore (legamento di Wrisberg)")):
    P.add(en + " meniscofemoral ligament", lambda fr=fr: meniscofemoral(fr), "Posterior cruciate ligament.l",
          "Cordoncino incostante che dal corno posteriore del menisco laterale raggiunge la faccia intercondilare del condilo mediale del "
          "femore passando %s. Guida il menisco laterale durante la flessione." % d,
          both_sides=True, name_it="Legamento meniscofemorale " + it, name_la="Ligamentum meniscofemorale " + la, system="Legamenti",
          tissue="Tendon")



def coronary():
    """Short capsular fibres from the outer lower border of each meniscus to the margin of the tibia."""
    tib, out = S("Tibia.l"), []
    for name, c, a0, a1 in (("Medial meniscus.l", (64, 39), 262, 88), ("Lateral meniscus.l", (87, 28), -88, 72)):
        men = S(name)
        v = subdivide(men.v, men.f, 1.0)[0]
        ang, r = np.degrees(np.arctan2(v[:, 1] - c[1], v[:, 0] - c[0])), np.hypot(v[:, 0] - c[0], v[:, 1] - c[1])
        up = []
        for a in np.linspace(a0, a1, 41):
            k = np.abs((ang - a + 180) % 360 - 180) < 5
            if not k.any():
                continue
            w = v[k]
            e = w[r[k] > r[k].max() - 1.2]
            up.append(e[e[:, 2] < e[:, 2].min() + 1.0].mean(0))
        up = smooth_rows(np.array(up), 2)
        o = unit(np.c_[up[:, :2] - c, 0 * up[:, 0]])
        lo = smooth_rows(np.array([tib.near(q - [0, 0, 7.5] + d * 1.5)[0] for q, d in zip(up, o)]), 2)
        lo = smooth_rows(np.array([(lambda h: h[0] + h[1] * .45)(tib.near(q)) for q in lo]), 2)
        print("      coronary ligament of", name, len(up), "columns, height %.1f to %.1f mm" % tuple(np.linalg.norm(up - lo, axis=1)[[0, -1]]))
        m = len(up) * 2 + 1
        out.append(web(up + [0, 0, .5], lo, [tib], 1.15, .8, rows=9, cols=m, border=1.0))
    return join(*out)


P.add("Coronary ligaments of menisci", coronary, "Medial meniscus.l",
      "Fibre corte della capsula del ginocchio che fissano il margine esterno dei due menischi al bordo dei condili tibiali. Quelle del menisco "
      "laterale sono più lunghe e lasse: per questo il menisco laterale è più mobile. Sono dette anche legamenti meniscotibiali.",
      both_sides=True, name_it="Legamenti coronari dei menischi", name_la="Ligamenta coronaria meniscorum", system="Legamenti", tissue="Tendon")


def ankle_capsule():
    """Sleeve between the margins of tibia and malleoli and the edge of the trochlea of the talus; loose in front and behind."""
    top, tal = union(S("Tibia.l"), S("Fibula.l")), S("Talus.l")
    a = [[62, 21, 89.5], [75, 19.5, 88.5], [88, 21.5, 88], [96.5, 27.5, 79], [98, 33, 70], [98.5, 42, 63], [96.5, 49, 61], [94.5, 55, 66], [92.5, 57, 76],
         [86, 58.5, 87], [75, 59.5, 88], [64, 56, 88], [55, 48, 80.5], [52, 39, 77], [52, 30, 77], [55, 23.5, 83.5]]
    b = [[62, 16.5, 73], [74, 16.5, 77], [84, 18.5, 72], [89, 25, 66], [92.5, 33, 61], [95, 42, 57], [94, 49, 58.5], [89, 56, 64.5], [84, 59.5, 66],
         [77, 62, 66.5], [69, 61, 67], [61, 57.5, 67], [55.5, 48, 67.5], [55, 38, 68], [55.5, 29, 69], [57.5, 21, 71.5]]
    a, b = np.array([top.near(np.array(q, float))[0] for q in a]), np.array([tal.near(np.array(q, float))[0] for q in b])
    rows, cols = 15, 120

    def ring(c):
        return spline(np.vstack([c[-3:], c, c[:4]]), 8 * (len(c) + 6) + 1)[24:24 + 8 * len(c)][np.linspace(0, 8 * len(c), cols, endpoint=False).astype(int)]
    a, b = ring(a), ring(b)
    t = np.linspace(0, 1, rows)[:, None, None]
    g = a[None] * (1 - t) + b[None] * t
    o = unit(np.c_[(a + b)[:, :2] / 2 - [75, 40], np.zeros(cols)])
    g = g + (np.sin(np.pi * t) * (1.2 + 1.2 * np.abs(o[:, 1])[None, :, None])) * o[None]
    v, f = g.reshape(-1, 3), grid_faces(rows, cols, ring=True)
    own = KIT.Raw(os.path.join(HERE, "build-data", "raw_atlante"))  # the articular cartilages of the ankle
    bones = [S("Tibia.l"), S("Fibula.l"), tal, own.surf("Articular cartilage of trochlea of talus.l"),
             own.surf("Articular cartilage of distal end of tibia.l")]
    inner = slice(cols, -cols)
    for _ in range(4):
        v = keep_off(v, bones, .6)
        w = smooth(v, f, 1)
        v[inner] = w[inner]
    v[inner] = keep_off(v[inner], bones, .8)
    v[inner] = smooth(v, f, 2)[inner]
    return thin(v, f, .95, border=1.5)


P.add("Articular capsule of ankle joint", ankle_capsule, "Articular capsule of knee joint.l",
      "Manicotto fibroso che chiude l'articolazione fra tibia, fibula e astragalo. È sottile e ampio davanti e dietro, dove permette la flessione "
      "del piede, mentre ai lati è rinforzato dal legamento deltoideo e dai legamenti collaterali laterali.",
      both_sides=True, name_it="Capsula articolare dell'articolazione della caviglia (talocrurale)", name_la="Capsula articularis articulationis talocruralis",
      system="Legamenti", region="Arto inferiore")

# ------------------------------------------------------------------ hand and foot

ED = "Extensor digitorum.l"


def intertendinous():
    """Bands between the tendons of extensor digitorum just above the knuckles."""
    s = S(ED)
    t = s.v[s.f]

    def tendons(z):
        d = t[:, :, 2] - z
        q = []
        for i, j in ((0, 1), (1, 2), (2, 0)):
            k = d[:, i] * d[:, j] < 0
            w = d[k, i] / (d[k, i] - d[k, j])
            q.append(t[k, i] + w[:, None] * (t[k, j] - t[k, i]))
        q = np.vstack(q)
        q = q[np.argsort(q[:, 0])]
        return np.split(q, np.nonzero(np.diff(q[:, 0]) > 2.0)[0] + 1)

    out = []
    for k, (z0, z1) in enumerate(((777, 787), (786, 778), (789, 780))):
        # k-th gap from the little finger side; the band runs obliquely.
        a, b = tendons(z0), tendons(z1)
        if min(len(a), len(b)) < k + 2:
            print("      check: tendons found", len(a), len(b))
            continue
        p, q = a[k], b[k + 1]
        p, q = p[p[:, 0].argmax()] - [.6, 0, 0], q[q[:, 0].argmin()] + [.6, 0, 0]
        c = np.linspace(p, q, 9) + np.sin(np.linspace(0, np.pi, 9))[:, None] * [0, .5, 0]
        c[2:-2] = keep_off(c[2:-2], [S("%s metacarpal bone.l" % n) for n in ("Second", "Third", "Fourth", "Fifth")], .8)
        print("      band", k, "length", np.linalg.norm(q - p).round(1), "of", len(a), "tendons")
        out.append(ribbon(c, np.tile(unit(np.array([0, 1.0, .15])), (9, 1)), [4.6, 4, 3.4, 3.2, 3.2, 3.2, 3.4, 4, 4.6], 1.0, sides=12,
                          step=1.4, taper=(.9, .9)))
    return join(*out)


P.add("Intertendinous connections", intertendinous, ED,
      "Sottili ponti fibrosi obliqui fra i tendini dell'estensore delle dita sul dorso della mano, poco prima delle nocche. Il più "
      "robusto unisce anulare e mignolo; limitano l'estensione isolata delle dita, soprattutto dell'anulare.",
      both_sides=True, name_it="Connessioni intertendinee", name_la="Conexus intertendinei", tissue="Tendon", parent=ED)

THUMB = hand.Finger(R, KIT, 0, [S("Flexor pollicis longus.l")])


def thumb_pulley(stations, thick):
    m = hand.best(lambda mm: hand.pulley(KIT, THUMB, hand.shifted(stations, mm), thick), (0, -.5, .5, -1, 1, -1.5, -2, -2.5))
    if m[2]["fold_deg"] > 55:
        print("      check: fold", m[2]["fold_deg"])
    return m[0], m[1]


def oblique_pulley():
    """Band across the tendon from the ulnar side of the phalanx base to the
    radial side near its head."""
    rows = []
    for w in np.linspace(-2.3, 2.3, 6):
        # Each row runs slanted: its station changes along the arch.
        path = []
        for u in np.linspace(0, 1, 21):
            fr = THUMB.at(1, .30 + .36 * (1 - u), w)
            c, ax, p, r, b, t = fr
            b2 = np.stack([(b - c) @ r, (b - c) @ p], 1)
            t2 = np.stack([(t - c) @ r, (t - c) @ p], 1)
            e = [b2[np.argmax(b2 @ np.array([sg * .75, .66]))] for sg in (-1, 1)]
            arch = hand.chain(hand.grow(t2, .8), e[0], e[1], 21, 1)
            q = arch[int(round(u * 20))]
            path.append(c + q[0] * r + q[1] * p)
        path = np.array(path)
        path[1:-1] = .5 * path[1:-1] + .25 * (path[:-2] + path[2:])
        rows.append(path)
    v = np.array(rows).reshape(-1, 3)
    f = grid_faces(6, 21)
    v = smooth(v, f, 1)
    return thin(v, f, .9, border=1.0)


for en, it, make, d in (
        ("A1 pulley of thumb", "Puleggia A1 del pollice", lambda: thumb_pulley([(0, 1, -2.4), (1, 0, .2), (1, 0, 2.7)], .9),
         "Anello fibroso davanti all'articolazione metacarpofalangea del pollice, attaccato alla placca palmare e alla base della falange. "
         "Il suo ispessimento blocca il tendine del flessore lungo e provoca il pollice a scatto."),
        ("Oblique pulley of thumb", "Puleggia obliqua del pollice", oblique_pulley,
         "Banda che incrocia obliquamente il tendine del flessore lungo a metà della falange prossimale, in continuità con l'inserzione "
         "dell'adduttore del pollice. È la più importante per tenere il tendine vicino all'osso."),
        ("A2 pulley of thumb", "Puleggia A2 del pollice", lambda: thumb_pulley([(1, 1, -4.6), (1, 1, -1.6), (2, 0, 1.2)], .7),
         "Anello fibroso sottile davanti all'articolazione interfalangea del pollice, vicino all'inserzione del flessore lungo.")):
    P.add(en, make, "Flexor pollicis longus.l", d, both_sides=True, name_it=it, group="Annular part of fibrous sheath",
          system="Legamenti", tissue="Tendon")


def sesamoids():
    out = []
    for sg in (-1, 1):
        c, a, p, r, b, t = THUMB.at(0, 1, -5.8)
        t2 = (t - c) @ r
        x = (t2.max() + 2.0) if sg > 0 else (t2.min() - 2.0)
        q = THUMB.outer(c + r * x, p) + p * 1.7  # on the palmar plate, beside the tendon
        big = 1.0 if sg > 0 else .88
        v, f = isosurface(sd_ellipsoid(q, np.array([2.7, 2.1, 1.5]) * big, np.array([a, r, p])), q - 4, q + 4, .45)
        out.append((v, f))
        print("      sesamoid at", q.round(1))
    return join(*out)


P.add("Sesamoid bones of hand", sesamoids, "First metacarpal bone.l",
      "Due piccoli ossi ovali contenuti nella placca palmare dell'articolazione metacarpofalangea del pollice, ai lati del tendine del "
      "flessore lungo. Ricevono parte delle fibre dell'adduttore e del flessore breve; possono essercene altri davanti ad altre dita.",
      both_sides=True, name_it="Ossa sesamoidi della mano", name_la="Ossa sesamoidea manus", system="Ossa", tissue="Bone")


class Toe(hand.Finger):
    """The frame of model_hand.Finger on the bones of a toe."""

    def __init__(self, i, tendons):
        w = "first second third fourth fifth".split()[i]
        names = ["%s metatarsal bone.l" % w.capitalize()] + ["%s phalanx of %s finger of foot.l" % (p, w) for p in (
            ("Proximal", "Distal") if i == 0 else ("Proximal", "Middle", "Distal"))]
        self.bones = [S(n) for n in names]
        self.all = union(*self.bones)
        self.tendons, self.dorsal = tendons, None
        j = []
        for x, y in zip(self.bones, self.bones[1:]):
            d = np.linalg.norm(x.v[:, None] - y.v[None], axis=2)
            m = d.min() + 2.0
            j.append((x.v[d.min(1) < m].mean(0) + y.v[d.min(0) < m].mean(0)) / 2)
        first, last = self.bones[0].v, self.bones[-1].v
        j.insert(0, first[np.argmax(np.linalg.norm(first - j[0], axis=1))])
        j.append(last[np.argmax(np.linalg.norm(last - j[-1], axis=1))])
        self.j = j


def toe_sheath(i):
    ten = [S("Flexor hallucis longus.l")] if i == 0 else [S("Flexor digitorum longus.l"), S("Flexor digitorum brevis.l")]
    t = Toe(i, ten)
    st = [(0, 1, -5.0), (0, 1, -1.5), (1, 0, 2.0)] + [(1, u) for u in (.25, .4, .55, .7, .85)]
    st += [(2, 0, 1.5)] if i == 0 else [(2, 0, 1.0), (2, .5), (3, 0, 1.0)]
    fr = [t.at(*q) for q in st]
    c = np.array([q[0] for q in fr])
    u = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    rows = []
    for k, (c0, a, p, r, b, tn) in enumerate(fr):
        p = unit(np.array([0, 0, -1.0]) - a * -a[2])  # plantar
        r = np.cross(a, p)
        b2 = np.stack([(b - c0) @ r, (b - c0) @ p], 1)
        q = np.concatenate([hand.section(s, c0, a, 15) for s in ten])
        t2 = np.stack([(q - c0) @ r, (q - c0) @ p], 1)
        if len(t2):  # only the tendons of this toe
            t2 = t2[np.argsort(t2[:, 0])]
            t2 = min(np.split(t2, np.nonzero(np.diff(t2[:, 0]) > 1.5)[0] + 1), key=lambda w: abs(w[:, 0].mean()))
            t2 = t2[np.abs(t2[:, 0]) < 6.5]
        if not len(t2):
            t2 = b2[b2[:, 1] > np.percentile(b2[:, 1], 80)]
        e = [b2[np.argmax(b2 @ np.array([sg * .8, .6]))] for sg in (-1, 1)]
        arch = hand.chain(hand.grow(t2, .75), e[0], e[1], 15, 1)
        rows.append(c0 + arch[:, :1] * r + arch[:, 1:] * p)
    g = np.array(rows)
    m = int(u[-1] / 1.3)
    s = np.linspace(0, u[-1], m)
    g = np.stack([np.stack([np.interp(s, u, g[:, j, k]) for k in range(3)], 1) for j in range(15)], 1)
    f = grid_faces(m, 15)
    v = smooth(g.reshape(-1, 3), f, 4)
    v = keep_off(v, [t.all] + ten, .45)
    v = keep_off(smooth(v, f, 1), [t.all] + ten, .3)
    return thin(v, f, .7, border=1.0)


for i, (en, it) in enumerate((("big toe", "dell'alluce"), ("second toe", "del secondo dito del piede"), ("third toe", "del terzo dito del piede"),
                              ("fourth toe", "del quarto dito del piede"), ("little toe", "del quinto dito del piede"))):
    P.add("Fibrous sheath of " + en, lambda i=i: toe_sheath(i), "Flexor hallucis longus.l" if i == 0 else "Flexor digitorum longus.l",
          "Canale fibroso che tiene %s contro la faccia plantare delle falangi, dalla testa del metatarso alla base della falange distale. "
          "Dentro scorre la guaina sinoviale." % ("il tendine del flessore lungo dell'alluce" if i == 0 else "i tendini dei flessori lungo e breve"),
          both_sides=True, name_it="Guaina fibrosa " + it, group="Fibrous sheaths of toes", system="Legamenti", tissue="Tendon")

# ------------------------------------------------------------------ bursae

def bursa(target, centre, d, up, w, h, thick, lift, rounds=12):
    """Flat sac of w x h mm draped on `target`, seen along `d`."""
    d, up = unit(np.asarray(d, float)), unit(np.asarray(up, float))
    side = np.cross(up, d)
    a, b = disc_grid(23)
    g = np.asarray(centre, float) - d * 25 + a[..., None] * up * h / 2 + b[..., None] * side * w / 2
    q, hit = drape(target, g, d, lift + thick / 2, rounds)
    if hit.mean() < .9:
        print("      check: bursa rests on", hit.mean().round(2))
    r = np.sqrt(np.clip(1 - np.maximum(np.abs(np.linspace(-1, 1, 23))[:, None], np.abs(np.linspace(-1, 1, 23))[None]) ** 3, .015, 1))
    v, f = q.reshape(-1, 3), grid_faces(23, 23)
    print("      bursa at", q[11, 11].round(1))
    return sheet(v, f, thick * r.ravel())


P.add("Subcutaneous olecranon bursa", lambda: bursa(union(S("Ulna.l"), S("Humerus.l")), (215, 58, 1093), -Y, Z, 19, 25, 2.6, .3),
      "Articular capsule of elbow joint.l",
      "Borsa sierosa fra la pelle e la punta del gomito. Lascia scorrere la pelle sull'olecrano; appoggi prolungati o traumi la "
      "infiammano e la gonfiano (borsite olecranica).",
      both_sides=True, name_it="Borsa sottocutanea dell'olecrano", name_la="Bursa subcutanea olecrani", system="Legamenti", tissue="Mucosa")
P.add("Subtendinous bursa of subscapularis muscle",
      lambda: bursa(S("Scapula.l"), (133, 15, 1371), unit(np.array([.35, 1, 0])), Z,
                    19, 24, 2.2, .2, 12),
      "Subscapularis muscle.l",
      "Borsa sierosa fra il tendine del sottoscapolare e il collo della scapola. Di solito comunica con la cavità articolare della "
      "spalla e facilita lo scorrimento del tendine durante la rotazione.",
      both_sides=True, name_it="Borsa sottotendinea del muscolo sottoscapolare", name_la="Bursa subtendinea musculi subscapularis",
      system="Legamenti", region="Arto superiore", tissue="Mucosa")

# ------------------------------------------------------------------ elbow cartilages

HUM, ULN, RAD = S("Humerus.l"), S("Ulna.l"), S("Radius.l")


def around_axis(v):
    """Angle about the hinge axis of the elbow (0 front, 90 below, 180
    behind), radius and radial direction."""
    x = v[:, 0] - 208
    q = v[:, 1:] - np.stack([32.5 + .13 * x, 1100 + .2 * x], 1)
    r = np.linalg.norm(q, axis=1)
    return (np.degrees(np.arctan2(-q[:, 1], -q[:, 0])) + 90) % 360 - 90, r, np.c_[0 * r, q / np.maximum(r, 1e-6)[:, None]]


def humeral(v, n):
    a, r, d = around_axis(v)
    x = v[:, 0]
    back = np.interp(x, [224, 230], [205, 98])
    arc = np.minimum(a + 62, back - a) * r / 57
    return np.min([x - 202.8, 246.8 - x, arc, ((n * d).sum(1) - .12) * 9, 15.5 - r], axis=0)


def ulnar(v, n):
    a, r, d = around_axis(v)
    return np.min([18.0 - r, (-(n * d).sum(1) - .35) * 8, v[:, 0] - 203.8, 225.5 - v[:, 0], 1110.5 - v[:, 2]], axis=0)


def radial(v, n):
    return np.minimum(v[:, 2] - 1084.0, 24 - np.linalg.norm(v - [238, 30, 1090], axis=1))


for en, it, make, d in (
        ("Articular cartilage of distal end of humerus", "Cartilagine articolare dell'estremità distale dell'omero",
         lambda: cartilage(HUM, humeral, 1.3, union(ULN, RAD), (np.array([195, 5, 1080.]), np.array([255, 60, 1125.])), edge=1.4),
         "Rivestimento di cartilagine ialina della troclea e del capitello dell'omero. Sulla troclea avvolge quasi tutto il cilindro, dalla "
         "fossa coronoidea a quella olecranica; sul capitello copre soltanto la parte anteriore e inferiore."),
        ("Articular cartilage of trochlear notch of ulna", "Cartilagine articolare dell'incisura trocleare dell'ulna",
         lambda: cartilage(ULN, ulnar, 1.2, HUM, (np.array([198, 15, 1072.]), np.array([232, 62, 1115.])), edge=1.3),
         "Cartilagine ialina dell'incisura che abbraccia la troclea dell'omero. Nell'adulto è spesso interrotta da una sottile striscia "
         "trasversale nuda, al confine fra olecrano e processo coronoideo."),
        ("Articular cartilage of head of radius", "Cartilagine articolare della testa del radio",
         lambda: cartilage(RAD, radial, 1.1, union(HUM, ULN), (np.array([222, 12, 1075.]), np.array([256, 48, 1098.])), edge=1.3),
         "Cartilagine ialina che copre la fossetta della testa del radio, a contatto con il capitello dell'omero, e scende sulla "
         "circonferenza articolare, che ruota contro l'ulna e il legamento anulare.")):
    P.add(en, make, "Articular capsule of elbow joint.l", d, both_sides=True, name_it=it, color=[0.6235, 0.8, 0.8], system="Legamenti",
          tissue="Cartilage")



def border_patches(base, width):
    """Origin and insertion of a transverse muscle as patches of its own surface, at the medial (radial) and at the ulnar border: they
    also tell the packer which way the fibres run. Appended to meshes.raw; gives their manifest entries."""
    path, out = os.path.join(P.out, "meshes.raw"), []
    for p in P.list:
        if p["base"] != base:
            continue
        s = 1 if p["side"] == "l" else -1
        v, f, n = p["v"], p["f"], vnormals(p["v"], p["f"])
        x, row = v[:, 0] * s, np.round(v[:, 2] - .17 * v[:, 0] * s).astype(int)
        lim = {r: (x[row == r].min(), x[row == r].max()) for r in np.unique(row)}
        hi, lo = np.array([lim[r][1] for r in row]) - x, x - np.array([lim[r][0] for r in row])
        for kind, tag, k in (("attachment_origin", "o", hi < width), ("attachment_insertion", "e", lo < width)):
            g = f[k[f].all(1)]
            if not len(g):
                continue
            w, g, m = compact(v + n * .08, g, n)
            with open(path, "ab") as fh:
                off = fh.tell()
                fh.write((w / 1000).astype("<f4").tobytes() + m.astype("<f4").tobytes() + g.astype("<u4").tobytes())
            like = R.by["Anconeus muscle." + tag + p["side"]]
            out.append({"name": base + "." + tag + p["side"], "base": base, "side": p["side"], "kind": kind, "collections": like["collections"],
                        "parent": None, "attach_of": base, "color": like["color"], "vcount": len(w), "tcount": len(g), "offset": off,
                        "definition": None, "material": like["material"], "tissue": None, "regions": []})
    return out


def write():
    """`P.write()`, then the tendon shares of the cut muscles: the packer
    finds them by vertex position, so a cut mesh lists the vertices of its
    original first, in their order, and names the original's block."""
    keep = {}
    for p in P.list:
        name = KEEP_TISSUE.get(p["base"])
        if name is None:
            continue
        o = R.by[name + "." + p["side"]]
        a, n = o["offset"], o["vcount"]
        q = np.frombuffer(R.raw[a:a + n * 12], "<f4").reshape(-1, 3).astype(float) * 1000
        # Nearest vertex, not equal numbers: the right side is the mirrored
        # left one and differs from the original by rounding.
        near = KDTree(len(q))
        for i, x in enumerate(q):
            near.insert(x, i)
        near.balance()
        idx, new = np.empty(len(p["v"]), int), []
        for i, x in enumerate(p["v"]):
            _, k, d = near.find(x)
            if d > 0.01:
                k = n + len(new)
                new.append(p["v"][i])
            idx[i] = k
        # Unused original vertices would stretch the bounds: they move onto a used one.
        q[~np.isin(np.arange(n), idx)] = p["v"][0]
        p["v"], p["f"] = np.vstack([q] + ([new] if new else [])), idx[p["f"]]
        keep[p["name"]] = o["tissue"], n
    code, leave = [], os._exit
    os._exit = code.append  # P.write() ends the process; not yet
    P.write()
    path = os.path.join(P.out, "manifest.json")
    with open(path, encoding="utf-8") as fh:
        man = json.load(fh)
    for o in man["objects"]:
        if o["name"] in keep:
            o["tissue"], o["tissue_count"] = keep[o["name"]]
    man["objects"] += border_patches("Palmaris brevis muscle", 1.6)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    sys.stdout.flush()
    leave(code[0])


write()

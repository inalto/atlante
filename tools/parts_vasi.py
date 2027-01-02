"""Arteries, veins and lymphatics the atlas lacks -> build-data/raw_vasi/.

    blender -b --factory-startup --python tools/parts_vasi.py -- [--only WORD]

Z-Anatomy vessels are swept rings, so their centre lines can be read back
exactly (`lines`). New vessels start on those lines, follow control points or a
BodyParts3D centre line (`skeleton`), and are pushed out of the bones and
organs they run along (`route`). Splits of Z-Anatomy vessels are swept again
from the same centre lines. Units mm; +X left, -Y front, +Z up.
VASI_SECT=heart,liver runs only some sections (trials).
"""

import heapq
import os
import time
import re
import sys

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import (HERE, Fit, Parts, Raw, Surf, bp3d, components, cut, isosurface, join, mirror, register,  # noqa: E402
                          resample, sd_ellipsoid, sd_tube, blend, smooth, spline, tube, union, unit, vnormals, volume)

P = Parts("vasi", "parts_vasi.py")
R = P.R
A = np.array
RND = np.random.default_rng(7)


# ------------------------------------------------------------------ reading

_LINES = {}


def lines(name):
    """Centre lines of a Z-Anatomy vessel: one (n, 4) array x, y, z, radius
    per branch. The export keeps the vertices ring after ring."""
    if name in _LINES:
        return _LINES[name]
    o = R.by[name]
    a, nv, nt = o["offset"], o["vcount"], o["tcount"]
    p = np.frombuffer(R.raw[a:a + nv * 12], "<f4").reshape(-1, 3).astype(float) * 1000
    f = np.frombuffer(R.raw[a + nv * 24:a + nv * 24 + nt * 12], "<u4").reshape(-1, 3).astype(int)
    lab, out = components(len(p), f), []
    for k in np.unique(lab):
        i, g = np.flatnonzero(lab == k), f[lab[f[:, 0]] == k]
        for r in (6, 8, 4, 5, 10, 12, 16, 3):
            m = len(i) // r
            if len(i) % r == 0 and len(g) in (2 * r * (m - 1), 2 * r * (m - 1) + 2 * (r - 2), 2 * r * m):
                x = p[i].reshape(-1, r, 3)
                c = x.mean(1)
                out.append(np.c_[c, np.linalg.norm(x - c[:, None], axis=2).mean(1)])
                break
        else:
            raise ValueError("%s: not a swept vessel" % name)
    _LINES[name] = out
    return out


def line(name, i=0):
    return lines(name)[i]


def dense(c, step=1.0):
    n = max(3, int(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1).sum() / step) + 1)
    return np.c_[spline(c[:, :3], n), np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(resample(c[:, :3], len(c)))), resample(c, len(c))[:, 3])]


FINE = {}


def fine(c, step=1.0):
    """dense() that remembers its answers: `on` asks the same lines often."""
    k = (c.shape, c.tobytes(), step)
    if k not in FINE:
        FINE[k] = dense(c, step)
    return FINE[k]


def on(name, p):
    """Nearest point of a vessel's centre line (any branch)."""
    best = None
    for c in lines(name) if isinstance(name, str) else [name]:
        d = fine(np.c_[c, np.ones(len(c))] if c.shape[1] == 3 else c)
        k = np.linalg.norm(d[:, :3] - p, axis=1)
        if best is None or k.min() < best[0]:
            best = (k.min(), d[k.argmin(), :3])
    return best[1]


def sect(c, a, b):
    """Part of a line between the points nearest to a and b (None: end)."""
    d = dense(c)
    i = 0 if a is None else np.linalg.norm(d[:, :3] - a, axis=1).argmin()
    j = len(d) - 1 if b is None else np.linalg.norm(d[:, :3] - b, axis=1).argmin()
    d = d[i:j + 1] if i <= j else d[j:i + 1][::-1]
    n = max(4, len(d) // 4)
    return d[np.linspace(0, len(d) - 1, n).astype(int)]


def skeleton(v, f, step=3.0, least=8.0):
    """`limbs` of every separate piece of the mesh, the longest first."""
    lab, out = components(len(v), f), []
    for k in np.unique(lab[f[:, 0]]):
        i, g = np.flatnonzero(lab == k), f[lab[f[:, 0]] == k]
        back = np.zeros(len(v), int)
        back[i] = np.arange(len(i))
        out += [c for c in limbs(v[i], back[g], step, least) if len(c) > 2]
    return sorted(out, key=lambda c: -np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1).sum())


def limbs(v, f, step, least):
    """Centre lines of a closed vessel tree: level sets of the distance along
    the surface, their centres linked into a tree. Longest path first, then the
    side branches (each starts on the path it leaves), as (n, 4) arrays."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    w = np.linalg.norm(v[e[:, 0]] - v[e[:, 1]], axis=1)
    adj = [[] for _ in v]
    for (a, b), d in zip(e, w):
        adj[a].append((b, d))
        adj[b].append((a, d))

    def far(s):
        dist = np.full(len(v), np.inf)
        dist[s] = 0
        h = [(0.0, s)]
        while h:
            d, i = heapq.heappop(h)
            if d > dist[i]:
                continue
            for j, x in adj[i]:
                if d + x < dist[j]:
                    dist[j] = d + x
                    heapq.heappush(h, (d + x, j))
        return dist
    d = far(int(np.nanargmax(np.where(np.isfinite(q := far(0)), q, -1))))
    b = (d / step).astype(int)
    lab = np.arange(len(v))
    same = e[b[e[:, 0]] == b[e[:, 1]]]
    while True:
        m = np.minimum(lab[same[:, 0]], lab[same[:, 1]])
        new = lab.copy()
        np.minimum.at(new, same[:, 0], m)
        np.minimum.at(new, same[:, 1], m)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    ids, node = np.unique(lab, return_inverse=True)
    cen = np.stack([np.bincount(node, v[:, k]) for k in range(3)], 1) / np.bincount(node)[:, None]
    rad = np.bincount(node, np.linalg.norm(v - cen[node], axis=1)) / np.bincount(node)
    lev = b[ids]
    link = {i: set() for i in range(len(ids))}
    for x, y in e[b[e[:, 0]] != b[e[:, 1]]]:
        link[node[x]].add(node[y])
        link[node[y]].add(node[x])
    up = {i: min([j for j in link[i] if lev[j] < lev[i]], default=None, key=lambda j: np.linalg.norm(cen[j] - cen[i])) for i in link}
    kids = {i: 0 for i in link}
    for i in up:
        if up[i] is not None:
            kids[up[i]] += 1
    used, out = set(), []
    for t in sorted([i for i in link if not kids[i]], key=lambda i: -lev[i]):
        path = [t]
        while path[-1] not in used and up[path[-1]] is not None:
            path.append(up[path[-1]])
        used.update(path)
        c = np.c_[cen[path], rad[path]][::-1]
        if np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1).sum() >= least or not out:
            out.append(c)
    return out


def bp(fj, fit):
    """Main centre line of one BodyParts3D vessel in the Z-Anatomy frame."""
    return skeleton(*bpm(fj, fit))[0]


def bpm(fj, fit):
    v, f = bp3d(*fj.split())
    return fit(v), f


FITS = {}


def fit(area):
    """Shift of BodyParts3D measured on an organ both models have."""
    if area not in FITS:
        fj, za, lim = {
            "stomach": ("FJ2564", "Stomach", 2), "duodenum": ("FJ2573", "Duodenum", 2), "pancreas": ("FJ1895", "Pancreas", 2),
            "liver": ("FJ2816", "Posterior segment of liver (I)", 2), "suprarenal": ("FJ3129", "Suprarenal gland.l", 2),
            "trachea": ("FJ2541", "Trachea", 2), "heart": ("FJ2437", "Septal papillary muscle of right ventricle", 2),
            "scapula": ("FJ3279", "Scapula.l", 2), "radius": ("FJ3277", "Radius.l", 2), "ulna": ("FJ3286", "Ulna.l", 2),
            "thumb": ("FJ3318", "Proximal phalanx of first finger of hand.l", 2), "mc1": ("FJ3240", "First metacarpal bone.l", 2),
            "index": ("FJ3313", "Proximal phalanx of second finger of hand.l", 2), "mc2": ("FJ3243", "Second metacarpal bone.l", 2),
            "hip": ("FJ3288", "Hip bone.l", 3), "sacrum": ("FJ3393", "Sacrum", 3), "femur": ("FJ3259", "Femur.l", 2),
            "tibia": ("FJ3282", "Tibia.l", 2), "spleen": ("FJ2561", "Spleen", 2)}[area]
        big = area in ("femur", "tibia")
        F, res = register([(bp3d(fj)[0], R.surf(za))], scale=big, rotate=big, rounds=40)
        print("fit %-10s %s -> %s: shift %s scale %.3f, residual median %.2f p90 %.2f mm" % (
            area, fj, za, F.t.round(1).tolist(), F.s, *res), flush=True)
        assert res[0] < lim, area
        FITS[area] = F
    return FITS[area]


HEART = Fit(t=(2.7, 97.0, 63.3))  # measured on the coronary branches both models have (median 1.5 mm)


# ------------------------------------------------------------------ paths

def tie(c, a=None, b=None):
    """Bends a line so that its ends land on a and b."""
    c = A(c, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1))]
    s = (s / s[-1])[:, None]
    da = 0 if a is None else A(a) - c[0, :3]
    db = 0 if b is None else A(b) - c[-1, :3]
    c[:, :3] += (1 - s) ** 2 * da + s ** 2 * db
    return c


_SURF = {}
# Organs that parts_digestivo.py and parts_urogenitale.py model again.
FRESH = ("Stomach", "Spleen", "Jejunum", "Ileum", "Ascending colon", "Descending colon", "Sigmoid colon", "Rectum", "Urinary bladder", "Prostate", "Thyroid gland")


def surf(name):
    """Surf of an object, or of several joined, normals outwards: the side
    from which more rays escape (several source meshes are open)."""
    if isinstance(name, Surf):
        return name
    if name in FRESH and _NOW.get(name, 0) is not None:
        return now(name)
    key = name if isinstance(name, str) else tuple(name)
    if key not in _SURF:
        if isinstance(name, str):
            v, f = R.mesh(name)
            s = Surf.__new__(Surf)
            s.v, s.f, s.b = v, f, BVHTree.FromPolygons(v.tolist(), f.tolist())
            score = 0
            for t in f[::max(1, len(f) // 150)]:
                a, b, c = v[t]
                n = np.cross(b - a, c - a)
                if n @ n > 1e-12:
                    n = unit(n)
                    m = (a + b + c) / 3
                    score += (s.b.ray_cast(Vector(m + n * .01), Vector(n))[0] is None) - (s.b.ray_cast(Vector(m - n * .01), Vector(-n))[0] is None)
            if score < 0:
                s.f = f[:, ::-1]
                s.b = BVHTree.FromPolygons(v.tolist(), s.f.tolist())
            _SURF[key] = s
        else:
            _SURF[key] = union(*[surf(n) for n in name])
    return _SURF[key]


def route(pts, r, clear=(), hug=None, lift=0.0, gap=0.3, step=2.0, rounds=30, stiff=.35, ends=(True, True), deep=12.0):
    """Smooth path through `pts` that stays outside the surfaces `clear` by
    its radius + gap, or lies on `hug` at height `lift`. Returns (n, 4)."""
    p = A(pts, float)
    r = np.broadcast_to(np.asarray(r, float), (len(p),))
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))]
    n = max(6, int(s[-1] / step) + 1)
    x = spline(p[:, :3], n) if len(p) > 2 else resample(p[:, :3], n)
    rr = np.interp(np.linspace(0, 1, n), s / s[-1], r)
    x0 = x.copy()
    ss = [surf(c) for c in clear]
    h = surf(hug) if hug is not None else None
    lo, hi = (1 if ends[0] else 0), (n - 1 if ends[1] else n)
    for k in range(rounds):
        y = x.copy()
        y[1:-1] += stiff * ((x[:-2] + x[2:]) / 2 - x[1:-1])
        y += .04 * (x0 - y)
        for i in range(lo, hi):
            if h is not None:
                q, m, d = h.near(y[i])
                e = min(1.0, 2.5 * min(i, n - 1 - i) / (n - 1) + (0 if ends[0] and i < n / 2 or ends[1] and i >= n / 2 else 1))
                y[i] = y[i] + e * (q + m * lift - y[i])
            for c in ss:
                q, m, d = c.near(y[i])
                if np.dot(y[i] - q, m) < 0:
                    if d < deep:
                        y[i] = q + m * (rr[i] + gap)
                elif d < rr[i] + gap:
                    y[i] = q + m * (rr[i] + gap)
        x = y
    return np.c_[x, rr]


_NOW = {}


def now(name):
    """Surf of an object as the atlas shows it: the version of another
    tools/parts_*.py script when that script models or replaces it, otherwise
    the source. Run those scripts first."""
    if _NOW.get(name) is None:
        for area in ("digestivo", "urogenitale", "nervi", "muscoli", "torace"):
            d = os.path.join(HERE, "build-data", "raw_" + area)
            if area not in _NOW:
                _NOW[area] = Raw(d) if os.path.exists(os.path.join(d, "manifest.json")) else None
            if _NOW[area] and name in _NOW[area].by:
                v, f = _NOW[area].mesh(name)
                _NOW[name] = _SURF["%s (%s)" % (name, area)] = Surf(v, f)
                break
        else:
            _NOW[name] = None  # so that surf() reads the source
            _NOW[name] = surf(name)
        if name == "Urinary bladder":  # its outer wall only: no way through the lumen
            v, f = _NOW[name].v, _NOW[name].f
            c = v[f].mean(1) - v.mean(0)
            f = f[np.einsum("ij,ij->i", np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), c) > 0]
            _NOW[name] = _SURF["outer bladder"] = Surf(v, f)
    return _NOW[name]


def depth(s, p):
    """Signed distance to a surface, negative inside. Close to it the nearest
    face gives the sign, farther away rays do; they count the way each face is
    crossed, since tight bends of the gut run into themselves."""
    q, m, d = s.near(p)
    if d < 1.0:
        return d if np.dot(A(p) - q, m) >= 0 else -d
    if not hasattr(s, "box"):
        s.box = s.v.min(0), s.v.max(0)
    if (p < s.box[0]).any() or (p > s.box[1]).any():
        return d
    n = 0
    for u in ((.13, .07, 1), (1, .11, -.17), (-.19, 1, .09)):
        o, k, w = Vector(p), 0, 0
        u = Vector(u).normalized()
        while k < 40:
            h = s.b.ray_cast(o, u)
            if h[0] is None:
                break
            k += 1
            w += 1 if h[1].dot(u) > 0 else -1
            o = h[0] + u * 1e-3
        n += w != 0
    return d if n < 2 else -d


def thread(pts, r, clear, gap=.4, step=1.6, pad=9.0, inside=(), rounds=14, pull=.05, stay=()):
    """Path from the first to the last of `pts`, along them, that finds its way
    between the surfaces `clear`, and within the surfaces `inside` (Dijkstra
    on a grid around the guide line, then smoothing that must not lose
    clearance). `stay`: surfaces to lie close to. Returns (n, 4)."""
    g = A(pts, float)[:, :3]
    r = np.broadcast_to(np.asarray(r, float), (len(g),))
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(g, axis=0), axis=1))]
    gd = resample(g, max(4, int(s[-1] / 2) + 1))
    need = float(r.max()) + gap
    lo, hi = g.min(0) - pad, g.max(0) + pad
    n = np.ceil((hi - lo) / step).astype(int) + 1
    ss, ins, near_ = [now(c) if isinstance(c, str) else surf(c) for c in clear], [now(c) for c in inside], [now(c) for c in stay]
    # Only the surfaces that come near the guide.
    ss = [q for q in ss if (q.v.max(0) > lo).all() and (q.v.min(0) < hi).all()]

    def price(p):
        c = 0.0
        for q in ss:
            d = depth(q, p)
            if d < need:
                c += (need - d) ** 2 * 2 + (6 if d < 0 else 0)
        for q in ins:
            d = -depth(q, p)
            if d < need:
                c += (need - d) ** 2 * 2 + (6 if d < 0 else 0)
        for q in near_:
            c += .06 * max(0, q.near(p)[2] - need) ** 2
        return c
    memo = {}

    def cost(k):
        if k not in memo:
            p = lo + step * A(k)
            e = np.linalg.norm(gd - p, axis=1).min()
            memo[k] = np.inf if e > pad else 1 + pull * e + price(p)
        return memo[k]
    a, b = [tuple(np.clip(np.round((q - lo) / step), 0, n - 1).astype(int).tolist()) for q in (g[0], g[-1])]
    moves = [(i, j, k, float(np.sqrt(i * i + j * j + k * k))) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1) if i or j or k]
    dist, back, heap = {a: 0.0}, {}, [(0.0, a)]
    while heap:
        d, x = heapq.heappop(heap)
        if x == b:
            break
        if d > dist[x]:
            continue
        for i, j, k, w in moves:
            y = (x[0] + i, x[1] + j, x[2] + k)
            if min(y) < 0 or y[0] >= n[0] or y[1] >= n[1] or y[2] >= n[2]:
                continue
            e = d + w * min(cost(y), 1e6)
            if e < dist.get(y, np.inf):
                dist[y] = e
                back[y] = x
                heapq.heappush(heap, (e, y))
    path = [b]
    while path[-1] != a:
        path.append(back[path[-1]])
    x = np.vstack([g[0], lo + step * A(path[::-1][1:-1], float).reshape(-1, 3), g[-1]])
    x = resample(x, max(5, int(np.linalg.norm(np.diff(x, axis=0), axis=1).sum() / 2) + 1))
    pr = [price(q) for q in x]
    for _ in range(rounds):
        for i in range(1, len(x) - 1):
            y = x[i] + .6 * ((x[i - 1] + x[i + 1]) / 2 - x[i])
            c = price(y)
            if c <= pr[i] + .25:
                x[i], pr[i] = y, c
    for _ in range(3):
        x[1:-1] = (x[:-2] + 2 * x[1:-1] + x[2:]) / 4
    w = sorted([(price(q), q.round().tolist()) for q in x[4:-4]], reverse=True)[:1]
    print("   path %.0f mm, tightest point %s" % (np.linalg.norm(np.diff(x, axis=0), axis=1).sum(), w), flush=True)
    return np.c_[x, np.interp(np.linspace(0, 1, len(x)), s / s[-1], r)]


def free(p, clear, need, reach=16.0):
    """The point nearest to `p` that keeps `need` from the surfaces `clear`."""
    p = A(p, float)
    ss = [now(c) if isinstance(c, str) else surf(c) for c in clear]
    k = np.arange(-reach, reach + .1, 2.0)
    g = np.stack(np.meshgrid(k, k, k, indexing="ij"), -1).reshape(-1, 3)
    g = g[np.argsort(np.linalg.norm(g, axis=1), kind="stable")]
    best = (1e9, p)
    for o in g:
        n = np.linalg.norm(o)
        if n > reach or n * .05 >= best[0]:
            break
        lack = max(0, need - min(depth(q, p + o) for q in ss))
        if lack * 3 + n * .05 < best[0]:
            best = (lack * 3 + n * .05, p + o)
        if lack == 0:
            break
    return best[1]


_MINE = {}


def mine(name):
    """Surf of an object this script has just modelled (or modelled in its
    last run, when only some sections run), otherwise the source."""
    if name not in _MINE:
        q = [o for o in P.list if o["name"] == name]
        if q:
            _MINE[name] = Surf(q[0]["v"], q[0]["f"])
        else:
            d = Raw(os.path.join(HERE, "build-data", "raw_vasi"))
            _MINE[name] = Surf(*d.mesh(name)) if name in d.by else surf(name)
    return _MINE[name]


def enter(c, organ, deep=2.0):
    """A vessel that ends inside an organ, cut `deep` mm under its surface."""
    d = dense(c, 1.0)
    k = [depth(organ, q[:3]) for q in d]
    if k[0] < k[-1]:
        d, k = d[::-1], k[::-1]
    i = next((i for i, x in enumerate(k) if x < -deep), len(d))
    return d[:i:3] if i % 3 == 1 else np.vstack([d[:i:3], d[max(i - 1, 0):i]])


def hilum(cs, organ, back=6.0, deep=2.0):
    """Branches of a splenic vessel on a spleen larger than the source one:
    each stops just inside the hilum; those that lay wholly inside leave the
    trunk in front of it and fan out to their old targets."""
    trunk = enter(cs[0], organ, deep)
    k = A([depth(organ, q[:3]) for q in trunk])
    fork = trunk[np.flatnonzero(k > back)[-1]]
    out = [trunk]
    for c in cs[1:]:
        q = enter(c, organ, deep)
        if len(q) < 4 or depth(organ, q[0, :3]) < .5:
            e = max((c[0, :3], c[-1, :3]), key=lambda x: -depth(organ, x))
            u = unit(e - fork[:3])
            h = organ.b.ray_cast(Vector(fork[:3]), Vector(u))[0]
            h = A(h) if h is not None else organ.near(e)[0]
            m = (fork[:3] + h) / 2 + A([0, 0, .12 * np.linalg.norm(h - fork[:3]) * np.sign(e[2] - fork[2])])
            q = np.c_[spline(A([fork[:3], m, h, h + u * deep]), 8), np.linspace(c[:, 3].mean() * 1.2, c[:, 3].mean(), 8)]
        else:
            j = min(out, key=lambda x: np.linalg.norm(on(x, q[0, :3]) - q[0, :3]))
            q[0, :3] = on(j, q[0, :3])
        out.append(q)
    return out


def replant(name, places, desc, **kw):
    """The nodes of a source group, highest first, set at new places."""
    v, f = R.mesh(name)
    lab = components(len(v), f)
    ids = sorted(np.unique(lab), key=lambda k: -v[lab == k].mean(0)[2])
    v = v.copy()
    for k, p in zip(ids, places):
        v[lab == k] += A(p) - v[lab == k].mean(0)
    carry(name, lambda _: v, desc, **kw)


def smooth_line(p, n=2):
    p = A(p, float)
    for _ in range(n):
        p[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
    return p


def pipe_surf(*cs, sides=8):
    """The Surf of new vessels, to keep the next ones clear of them."""
    return Surf(*tree(*cs, sides=sides))


def pipe(c, sides=10, step=None, least=0.0):
    c = A(c, float)
    keep = np.r_[True, np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1) > 1e-3]
    c = c[keep]
    r = np.maximum(c[:, 3], least)
    return tube(c[:, :3], r, sides, step or max(1.2, min(4.0, float(r.mean()) * 1.6)))


def tree(*cs, sides=10, step=None, least=0.0):
    """One object made of several swept branches."""
    return join(*[pipe(c, sides if c[:, 3].mean() > .9 else 8, step, least) for c in cs])


def taper(c, a, b):
    c = A(c, float)[:, :3]
    return np.c_[c, np.linspace(a, b, len(c))]


def side(c, dist, up):
    """Parallel line at `dist` along the direction `up` made normal to it."""
    c = A(c, float)
    t = unit(np.gradient(c[:, :3], axis=0))
    u = np.broadcast_to(A(up, float), t.shape)
    u = unit(u - t * np.sum(u * t, 1)[:, None])
    c[:, :3] += u * dist
    return c


def rough(c, amp, wave=9.0, seed=0):
    """Gentle irregular winding, zero at the ends."""
    c = A(c, float)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1))]
    g = np.random.default_rng(seed)
    env = np.minimum(1, np.minimum(s, s[-1] - s) / wave)
    for k in range(3):
        a, b = g.uniform(0, 6.28, 2)
        c[:, k] += amp * env * (np.sin(6.28 * s / wave + a) + .6 * np.sin(6.28 * s / wave / .57 + b)) / 1.6
    return c


# ------------------------------------------------------------------ lymph

def bead(c, r=.7, sides=8, wave=14.0):
    """Lymphatic vessel: a thin tube with the slight swellings between valves."""
    c = A(c, float)[:, :3]
    s = np.linalg.norm(np.diff(c, axis=0), axis=1).sum()
    n = max(6, int(s / 3.5))
    p = resample(spline(c, n), n)
    u = np.linspace(0, s, n)
    return tube(p, r * (1 + .28 * np.sin(np.pi * u / wave) ** 2 - .1), sides, s / (n - 1), smooth_path=False)


def bean(c, size, axis, face, seed=0):
    """Lymph node: a bean `size` mm long, long side along `axis`, hilum
    towards `face`."""
    c = A(c, float)
    a = unit(A(axis, float))
    b = A(face, float)
    b = unit(b - a * (a @ b))
    k = np.cross(a, b)
    m, n = 15, 22
    th = np.linspace(0, np.pi, m)[1:-1]
    ph = np.linspace(0, 2 * np.pi, n, endpoint=False)
    g = np.stack(np.meshgrid(th, ph, indexing="ij"), -1).reshape(-1, 2)
    d = np.vstack([np.stack([np.cos(g[:, 0]), np.sin(g[:, 0]) * np.cos(g[:, 1]), np.sin(g[:, 0]) * np.sin(g[:, 1])], 1), [[1, 0, 0], [-1, 0, 0]]])
    j = np.random.default_rng(seed).uniform(.92, 1.08, 3)
    x = d * A([.5, .33, .27]) * size * j
    x[:, 1] += size * .22 * (.25 - d[:, 0] ** 2 * .5)
    dent = np.exp(-((d[:, 0] / .38) ** 2 + (d[:, 2] / .5) ** 2)) * (d[:, 1] > 0)
    x[:, 1] -= size * .13 * dent
    x[:, 1] *= -1
    x[:, 1] = -x[:, 1]
    v = c + x @ np.stack([a, b, k])
    f = []
    for i in range(m - 3):
        for q in range(n):
            w = (q + 1) % n
            f += [[i * n + q, (i + 1) * n + q, (i + 1) * n + w], [i * n + q, (i + 1) * n + w, i * n + w]]
    e = (m - 3) * n
    for q in range(n):
        w = (q + 1) % n
        f += [[len(v) - 2, q, w], [len(v) - 1, e + w, e + q]]
    f = A(f)
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def nodes(cs, size, axis=(0, 0, 1), face=(0, 1, 0), link=True, r=.45, seed=1, clear=()):
    """A chain of nodes joined by thin vessels. `size`: number or (min, max)."""
    g = np.random.default_rng(seed)
    cs = [A(c, float) for c in cs]
    out = []
    lo, hi = size if isinstance(size, tuple) else (size, size)
    ss = [surf(c) for c in clear]
    for i, c in enumerate(cs):
        z = g.uniform(lo, hi)
        for _ in range(4):
            for s in ss:
                q, m, d = s.near(c)
                if np.dot(c - q, m) < 0 and d < 20 or d < z * .36:
                    c = q + m * (z * .38)
        cs[i] = c
        out.append(bean(c, z, unit(A(axis, float)) + g.normal(0, .25, 3), A(face, float) + g.normal(0, .3, 3), int(g.integers(1e6))))
    if link:
        for a, b in zip(cs[:-1], cs[1:]):
            if 3 < np.linalg.norm(a - b) < 45:
                m = (a + b) / 2 + g.normal(0, .08, 3) * np.linalg.norm(a - b)
                out.append(bead(route([a, m, b], r, clear, rounds=12), r, 6, 6.0))
    return join(*out)


SECT = {}


def section(fn):
    SECT[fn.__name__] = fn
    return fn


def add(base, mesh, like, it, la, desc, **kw):
    P.add(base, mesh, like, desc, name_it=it, name_la=la, **kw)


# ------------------------------------------------------------------ heart, liver and diaphragm

class Lift:
    """In the source the underside of the heart and the top of the liver both
    pass through the diaphragm. The heart is raised (`heart`) and the liver
    pressed down (`liver`) just enough; the shift fades out with the height."""
    CHAMBERS = ["Right ventricle", "Left ventricle", "Right atrium"]

    def __init__(self, raw=None):
        raw = raw or R
        self.gx, self.gy = np.arange(-60, 106, 4.0), np.arange(-104, 57, 4.0)
        sh = (len(self.gx), len(self.gy))
        ch, li = [raw.surf(n) for n in self.CHAMBERS], raw.surf("Liver")
        dia = raw.surf("Diaphragm")
        up, dn = Vector((0, 0, 1)), Vector((0, 0, -1))
        need, low, press, top, bot = np.zeros(sh), np.full(sh, np.nan), np.zeros(sh), np.full(sh, np.nan), np.full(sh, np.nan)
        for i, x in enumerate(self.gx):
            for j, y in enumerate(self.gy):
                h = [q[2] for q in (c.b.ray_cast(Vector((x, y, 1150)), up)[0] for c in ch) if q is not None]
                lo = min(h) if h else None
                d = dia.b.ray_cast(Vector((x, y, (lo or 1262) + 22)), dn)[0]
                d = d[2] if d is not None and d[2] > 1205 else None
                if lo is not None:
                    low[i, j] = lo
                    if d is not None:
                        need[i, j] = np.clip(d + 3.4 - lo, 0, 9)
                t = li.b.ray_cast(Vector((x, y, 1300)), dn)[0]
                if t is not None:
                    top[i, j] = t[2]
                    b = li.b.ray_cast(t + dn * .01, dn)[0]
                    bot[i, j] = b[2] if b is not None else t[2] - 20
                    if d is not None:
                        press[i, j] = np.clip(t[2] - (d - 2.2), 0, 12)
        self.need, self.press = self.spread(need), self.spread(press)
        self.low, self.top, self.bot = self.fill(low), self.fill(top), self.fill(bot)
        self.most = (need.max(), press.max())

    @staticmethod
    def spread(g):
        """Largest value around each cell, then blurred: never less than asked."""
        m = g
        for _ in range(3):
            p = np.pad(m, 1, mode="edge")
            m = np.max([p[1 + a:p.shape[0] - 1 + a, 1 + b:p.shape[1] - 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1) if not (a and b)], 0)
        for _ in range(10):
            p = np.pad(m, 1, mode="edge")
            m = (p[:-2, 1:-1] + p[2:, 1:-1] + p[1:-1, :-2] + p[1:-1, 2:] + 4 * p[1:-1, 1:-1]) / 8
        return m

    @staticmethod
    def fill(g):
        g = g.copy()
        while not np.isfinite(g).all():
            p = np.pad(g, 1, mode="constant", constant_values=np.nan)
            q = np.stack([p[1 + a:p.shape[0] - 1 + a, 1 + b:p.shape[1] - 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1)])
            k = np.isfinite(q)
            m = np.where(k, q, 0).sum(0) / np.maximum(k.sum(0), 1)
            new = ~np.isfinite(g) & k.any(0)
            g[new] = m[new]
        return g

    def at(self, g, v):
        a = np.clip((v[:, 0] - self.gx[0]) / 4, 0, len(self.gx) - 1.001)
        b = np.clip((v[:, 1] - self.gy[0]) / 4, 0, len(self.gy) - 1.001)
        i, j = a.astype(int), b.astype(int)
        a, b = a - i, b - j
        return (g[i, j] * (1 - a) + g[i + 1, j] * a) * (1 - b) + (g[i, j + 1] * (1 - a) + g[i + 1, j + 1] * a) * b

    def heart(self, v):
        v = A(v, float).copy()
        t = np.clip((v[:, 2] - self.at(self.low, v) - 3) / 42, 0, 1)
        v[:, 2] += self.at(self.need, v) * (1 - t * t * (3 - 2 * t))
        return v

    def liver(self, v):
        v = A(v, float).copy()
        a, b = self.at(self.bot, v), self.at(self.top, v)
        t = np.clip((v[:, 2] - a) / np.maximum(b - a, 8), 0, 1)
        v[:, 2] -= self.at(self.press, v) * t
        return v


_LIFT = []


def lift():
    if not _LIFT:
        _LIFT.append(Lift())
        print("heart raised by up to %.1f mm, liver pressed by up to %.1f mm" % _LIFT[0].most, flush=True)
    return _LIFT[0]


def shove(name, clear, desc, gap=.4):
    """A source group of nodes, each moved whole out of the surfaces `clear`."""
    def move(v):
        lab = components(len(v), R.mesh(name)[1])
        v = v.copy()
        for k in np.unique(lab):
            c = v[lab == k].mean(0)
            v[lab == k] += free(c, clear, np.linalg.norm(v[lab == k] - c, axis=1).mean() * .8 + gap) - c
        return v
    carry(name, move, desc)


def carry(name, move, desc="Struttura di Z-Anatomy adattata alle parti vicine.", **kw):
    """A source object with its mesh moved by `move`; names, place in the tree
    and curated texts stay (the corrections name the object)."""
    o = R.by[name]
    v, f = R.mesh(name)
    base = name[:-2] if o.get("side") else name
    for k in ("parent", "definition", "attach_of"):
        if o.get(k):
            kw.setdefault(k, o[k])
    P.add(base, (move(v), f), name, desc, side=o.get("side"), source="za", open_ok=True, replaces=[name], **kw)


@section
def heart():
    global add
    plain = add

    def add(base, mesh, like, it, la, desc, **kw):
        v, f = mesh() if callable(mesh) else mesh
        plain(base, (lift().heart(v), f), like, it, la, desc, **kw)
    try:
        heart_vessels(add)
    finally:
        add = plain
    for n, d in (("Middle cardiac vein", "Sale dall'apice nel solco interventricolare inferiore, accanto all'arteria interventricolare inferiore, e sbocca nel seno coronario vicino alla sua fine."),
                 ("Great cardiac vein", "Nasce vicino all'apice, sale nel solco interventricolare anteriore, gira a sinistra nel solco coronario e continua nel seno coronario."),
                 ("Coronary sinus", "Larga vena nel solco coronario, sulla faccia inferiore del cuore fra atrio e ventricolo sinistri. Raccoglie quasi tutto il sangue delle vene cardiache e si apre nell'atrio destro."),
                 ("Inferior vein of left ventricle", ""), ("Inferior vein of left ventricle (//Posterior '')", ""),
                 ("Right inferolateral branch of right coronary artery", "Ramo terminale dell'arteria coronaria destra oltre il solco interventricolare inferiore: irrora la parte inferiore della parete del ventricolo sinistro.")):
        carry(n, lift().heart, d or "Vena del ventricolo sinistro che sbocca nel seno coronario.")


def heart_vessels(add):
    # The packer reduces every mesh by the same ratio: start fine enough.
    def tree(*cs, least=0.0):
        return globals()["tree"](*cs, sides=16, step=1.0, least=least)
    fit("heart")
    rca, lad, cx, q = lines("Right coronary artery"), lines("Anterior interventricular artery"), lines("Circumflex artery of heart"), lines("????????")
    wall = ["Right ventricle", "Left ventricle"]
    za = dict(source="za")
    C = "Right coronary artery"
    add("Right coronary artery", tree(rca[0]), C, "Arteria coronaria destra", "Arteria coronaria dextra",
        "Nasce dal seno aortico destro e scende nel solco coronario fra atrio e ventricolo destro, fino alla faccia inferiore del cuore. "
        "Irrora l'atrio e il ventricolo destro e, di solito, la parte inferiore del setto.", replaces=[C], **za)
    add("Conal branch of right coronary artery", tree(rca[12], rca[13], least=.4), C, "Ramo del cono dell'arteria coronaria destra",
        "Ramus coni arteriosi arteriae coronariae dextrae",
        "Primo ramo dell'arteria coronaria destra: passa davanti al cono arterioso, il tratto d'uscita del ventricolo destro.", parent=C, **za)
    add("Anterior ventricular branches of right coronary artery", tree(*rca[4:12], least=.4), C, "Rami ventricolari anteriori dell'arteria coronaria destra",
        "Rami ventriculares anteriores arteriae coronariae dextrae",
        "Rami che dal solco coronario si portano a sinistra sulla faccia anteriore del ventricolo destro e ne irrorano la parete.", parent=C, **za)
    add("Right marginal branch of right coronary artery", tree(rca[1], rca[2], rca[3], least=.4), C, "Ramo marginale destro dell'arteria coronaria destra",
        "Ramus marginalis dexter arteriae coronariae dextrae",
        "Lascia l'arteria coronaria destra al margine inferiore del cuore e lo segue verso l'apice, irrorando il ventricolo destro.", parent=C, **za)
    sa = thread([on(C, (3, -58, 1322)), (-4, -52, 1330), (-12, -42, 1336), (-15, -30, 1339), (-17, -18, 1339), (-24, -10, 1336), (-31, -14, 1331)],
                np.linspace(.75, .5, 7), ["Right atrium", "Ascending aorta", "Right pulmonary artery", "Superior vena cava", "Left atrium", "Superior lobe of right lung"],
                gap=.25, step=1.3, pad=11, stay=["Right atrium"])
    add("Sinu-atrial nodal branch of right coronary artery", tree(sa), C, "Ramo del nodo seno-atriale dell'arteria coronaria destra",
        "Ramus nodi sinuatrialis arteriae coronariae dextrae",
        "Sottile ramo che nasce vicino all'origine dell'arteria coronaria destra e raggiunge il nodo seno-atriale, alla base della vena cava superiore. "
        "In circa quattro persone su dieci proviene invece dall'arteria circonflessa.", parent=C)
    # Inferior interventricular artery: beside the middle cardiac vein.
    main = side(dense(line("Middle cardiac vein"), 6), 2.7, (-.54, -.84, 0))[2:]
    main = np.vstack([[[*on(C, main[0, :3] - A([5, -3, 0])), 1]], main])
    m = route(main[:, :3], np.linspace(1.25, .5, len(main)), hug=wall, lift=1.0, ends=(True, False))
    br = [m]
    for fj in "FJ2694 FJ2695 FJ2696 FJ2697 FJ2698 FJ2699 FJ2700".split():
        b = bp(fj, HEART)
        k = [np.linalg.norm(m[:, :3] - b[i, :3], axis=1).min() for i in (0, -1)]
        b = b if k[0] < k[1] else b[::-1]
        b = tie(b, on(m, b[0, :3]))
        br.append(route(b[:, :3], np.linspace(.6, .4, len(b)), hug=wall, lift=.6, ends=(True, False)))
    add("Inferior interventricular artery", tree(*br), C, "Arteria interventricolare inferiore", "Arteria interventricularis inferior",
        "Detta anche interventricolare posteriore o discendente posteriore: percorre il solco interventricolare inferiore verso l'apice, accanto alla vena cardiaca media. "
        "Nella maggior parte delle persone è l'ultimo ramo dell'arteria coronaria destra e irrora il terzo inferiore del setto.",
        source="FJ2692 e FJ2694-FJ2700, FMA3840", parent=C)
    L = "Anterior interventricular artery"
    add(L, tree(lad[0], lad[1], lad[4], lad[5], least=.4), L, "Arteria interventricolare anteriore", "Arteria interventricularis anterior",
        "Ramo dell'arteria coronaria sinistra che scende nel solco interventricolare anteriore fino all'apice. "
        "Irrora la faccia anteriore dei due ventricoli e gran parte del setto interventricolare.", replaces=[L], parent="Left coronary artery", **za)
    d = [lad[2], lad[3]]
    v = bp("FJ2642", HEART)
    v = v if v[0, 2] > v[-1, 2] else v[::-1]
    v = tie(v, on(L, v[0, :3]))
    d1 = route(np.c_[v[:, :3], np.linspace(1.1, .4, len(v))], np.linspace(1.1, .5, len(v)), hug=wall, lift=.9, ends=(True, False))
    d.append(d1)
    v = bp("FJ2633", HEART)
    v = v if v[0, 2] > v[-1, 2] else v[::-1]
    b = route(np.vstack([on(d1, v[0, :3]), v[:, :3]]), np.linspace(.8, .45, len(v) + 1), hug=wall, lift=.7, ends=(True, False))
    d.append(b)
    add("Diagonal branch of anterior interventricular artery", tree(*d, least=.4), L, "Rami diagonali dell'arteria interventricolare anteriore",
        "Rami diagonales arteriae interventricularis anterioris",
        "Rami dell'arteria interventricolare anteriore che scendono obliqui sulla parete anterolaterale del ventricolo sinistro.",
        source="FJ2633 e FJ2642, con i rami già presenti in Z-Anatomy, FMA3860", parent=L)
    X = "Circumflex artery of heart"
    cutp = on(cx[0], (62, 5, 1279))
    add(X, tree(sect(cx[0], None, cutp), cx[5], least=.4), X, "Arteria circonflessa del cuore", "Arteria circumflexa cordis",
        "Ramo dell'arteria coronaria sinistra che gira nel solco coronario attorno al margine sinistro del cuore, fino alla faccia inferiore. "
        "Irrora l'atrio sinistro e la parete laterale del ventricolo sinistro.", replaces=[X], parent="Left coronary artery", **za)
    add("Left marginal branch of circumflex artery of heart", tree(sect(cx[0], cutp, None), *cx[1:5], least=.4), X,
        "Ramo marginale sinistro dell'arteria circonflessa del cuore", "Ramus marginalis sinister arteriae circumflexae cordis",
        "Ramo dell'arteria circonflessa che segue il margine sinistro del cuore verso l'apice e irrora la parete laterale del ventricolo sinistro.", parent=X, **za)
    # Veins of the right heart: one nameless object in the source.
    s = on(q[0], (-1, -64, 1303))
    V = "Middle cardiac vein"
    add("Small cardiac vein", tree(sect(q[0], None, s), least=.4), V, "Vena cardiaca parva", "Vena parva cordis",
        "Corre nel solco coronario fra atrio e ventricolo destro e gira verso la faccia inferiore del cuore, dove sbocca all'estremità destra del seno coronario.",
        parent="Coronary sinus", replaces=["????????"], **za)
    ant = [np.vstack([[[-6, -62, 1300, .9]], sect(q[0], s, None)])]
    add("Anterior cardiac veins", tree(*ant, q[1], q[3], q[4], q[5], least=.4), V, "Vene cardiache anteriori", "Venae anteriores cordis",
        "Vene della faccia anteriore del ventricolo destro. Scavalcano il solco coronario e si aprono in gran parte direttamente nell'atrio destro, senza passare dal seno coronario.", **za)
    add("Right marginal vein of heart", tree(q[2], least=.4), V, "Vena marginale destra del cuore", "Vena marginalis dextra cordis",
        "Segue il margine inferiore del ventricolo destro e sbocca nella vena cardiaca parva o direttamente nell'atrio destro.", parent="Small cardiac vein", **za)
    # Ligamentum arteriosum: left pulmonary artery to the arch.
    a, b = R.surf("Left pulmonary artery"), R.surf("Aortic arch")
    p0, p1 = a.near((27, 0, 1354))[0], b.near((25, 10, 1366))[0]
    u = unit(p1 - p0)
    print("ligamentum arteriosum", p0.round(1), p1.round(1), np.linalg.norm(p1 - p0).round(1))
    add("Ligamentum arteriosum", lambda: tube([p0 - u * 1.5, p0 + u * .5, (p0 + p1) / 2, p1 - u * .5, p1 + u * 1.5], [2.2, 1.9, 1.6, 1.9, 2.2], 12, .8), "Aortic arch",
        "Legamento arterioso", "Ligamentum arteriosum",
        "Cordoncino fibroso teso fra l'origine dell'arteria polmonare sinistra e la concavità dell'arco aortico: è ciò che resta del dotto arterioso fetale. "
        "Dietro di esso il nervo laringeo ricorrente sinistro gira attorno all'arco.", tissue="Tendon", region="Torace")


# ------------------------------------------------------------------ liver

def shorten(c, a=0.0, b=0.0):
    """Takes `a` and `b` mm off the ends (the rounded caps give them back)."""
    d = dense(c)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(d[:, :3], axis=0), axis=1))]
    d = d[(s >= a) & (s <= s[-1] - b)]
    return d[np.linspace(0, len(d) - 1, max(4, len(d) // 5)).astype(int)]


def drag(v, a, b, reach):
    """Moves the part of a mesh around point a so that a lands on b."""
    w = np.exp(-(np.linalg.norm(v - a, axis=1) / reach) ** 2)
    return v + w[:, None] * (A(b, float) - a)


def follow(c, dist, up, r0, r1, a=None, n=None):
    """Artery running beside a vein: its line moved by `dist`, radius r0-r1."""
    c = side(c, dist, up)
    if n:
        c = c[:n]
    c = np.c_[c[:, :3], np.linspace(r0, r1, len(c))]
    if a is not None:
        c = np.vstack([[[*a, r0]], c[1:]])
    return c


def ordered(c, start):
    return c if np.linalg.norm(c[0, :3] - start) <= np.linalg.norm(c[-1, :3] - start) else c[::-1]


@section
def liver():
    F = fit("liver")
    for n in [n for n in R.by if n == "Liver" or re.search(r"segment of liver \([IV]+\)$", n)]:
        carry(n, lift().liver)
    LI = _SURF["Liver"] = Surf(lift().liver(R.mesh("Liver")[0]), R.mesh("Liver")[1])
    press = lambda m: (lift().liver(m[0]), m[1])  # noqa: E731
    PV, CH, PH = "Hepatic portal vein", "Common hepatic artery", "Proper hepatic artery"
    fork = A([-17, -42, 1177.0])
    pv = A([[-4, -31, 1148, 5.6], [-5, -31.5, 1156, 5.6], [-9, -34, 1165, 5.7], [-14, -39, 1172, 5.7], [-17.5, -42, 1177, 5.6]])
    add(PV, pipe(pv, 16, 3), PV, "Vena porta epatica", "Vena portae hepatis",
        "Tronco venoso largo circa 11-12 mm che nasce dietro il collo del pancreas dall'unione delle vene mesenterica superiore e splenica. "
        "Sale nel legamento epatoduodenale e porta al fegato il sangue dell'intestino, dello stomaco, del pancreas e della milza.",
        replaces=[PV])
    ri, le = [], []
    for k, (names, out) in enumerate((("FJ3122 FJ1914 FJ3073 FJ3074 FJ3111 FJ3112 FJ3113", ri), ("FJ3102 FJ3124 FJ3125 FJ3126 FJ3127 FJ3128", le))):
        for fj in names.split():
            out.append(bpm(fj, F))
    add("Right branch of hepatic portal vein", press(join(*ri)), PV, "Ramo destro della vena porta epatica", "Ramus dexter venae portae hepatis",
        "Entra nel lobo destro del fegato e si divide in un ramo anteriore e uno posteriore, diretti ai segmenti V-VIII. Porta anche un ramo al lobo caudato.",
        source="FJ3073, FJ3074, FJ3111-FJ3113, FJ3122 e FJ1914, FMA15414", parent=PV)
    add("Left branch of hepatic portal vein", press(join(*le)), PV, "Ramo sinistro della vena porta epatica", "Ramus sinister venae portae hepatis",
        "Percorre trasversalmente l'ilo del fegato, poi piega in avanti verso il legamento rotondo. Rifornisce i segmenti II, III e IV e parte del lobo caudato.",
        source="FJ3102 e FJ3124-FJ3128, FMA15415", parent=PV)
    # Arteries in front of the portal vein; inside the liver beside its branches.
    c0 = line(CH)[-1, :3]
    f = A([-17.5, -51.5, 1171.0])
    ph = route([c0, (-23, -59, 1153), (-21, -55, 1163), f], [2.1, 2.1, 2, 2], clear=[])
    add(PH, pipe(ph, 12, 2), PH, "Arteria epatica propria", "Arteria hepatica propria",
        "Continua l'arteria epatica comune dopo l'origine dell'arteria gastroduodenale. Sale nel legamento epatoduodenale davanti alla vena porta e, "
        "vicino all'ilo del fegato, si divide nelle arterie epatiche destra e sinistra.", replaces=[PH], parent=CH)
    ant, post, ps = ordered(bp("FJ3073", F), fork), ordered(bp("FJ3111", F), fork), ordered(bp("FJ3112", F), fork)
    lt, li, ls, md = (ordered(bp(x, F), fork) for x in ("FJ3102", "FJ3125", "FJ3126", "FJ3128"))
    print("portal radii: right %.1f, left %.1f" % (ant[2:6, 3].mean(), lt[2:6, 3].mean()))
    r1 = follow(ant, ant[:, 3].max() + 1.6, (0, -1, .3), 1.7, .5, a=f)
    j = A(r1[max(2, len(r1) // 5), :3])
    r2 = follow(post, post[:, 3].max() + 1.2, (0, -1, .2), 1.3, .5)
    r2 = np.vstack([[[*j, 1.3]], r2[np.linalg.norm(r2[:, :3] - fork, axis=1) > np.linalg.norm(j - fork) + 6]])
    k = len(r2) // 3
    r3 = follow(ps, ps[:, 3].max() + 1.2, (-1, 0, .2), 1.0, .5)
    r3 = np.vstack([[[*r2[k, :3], 1.0]], ordered(r3, r2[k, :3])[1:]])
    add("Right hepatic artery", press(tree(r1, r2, r3)), PH, "Arteria epatica destra", "Arteria hepatica dextra",
        "Ramo destro dell'arteria epatica propria. Entra nel lobo destro del fegato con il ramo destro della vena porta e, prima dell'ilo, dà l'arteria cistica.",
        source="percorso lungo FJ3073, FJ3111 e FJ3112, FMA14771", parent=PH)
    l0 = follow(lt, lt[:, 3].max() + 1.5, (0, -1, .2), 1.6, 1.2, a=f)
    e = l0[-1, :3]
    l1 = np.vstack([[[*e, 1.1]], follow(li, li[:, 3].max() + 1, (0, -.3, -1), 1.0, .45)[2:]])
    l2 = np.vstack([[[*e, 1.1]], follow(ls, ls[:, 3].max() + 1, (0, -1, .3), 1.0, .45)[2:]])
    l3 = np.vstack([[[*e, 1.0]], follow(md, md[:, 3].max() + 1, (1, 0, 0), .9, .45)[2:]])
    add("Left hepatic artery", press(tree(l0, l1, l2, l3)), PH, "Arteria epatica sinistra", "Arteria hepatica sinistra",
        "Ramo sinistro dell'arteria epatica propria. Raggiunge l'estremità sinistra dell'ilo e si distribuisce ai segmenti II, III e IV del fegato.",
        source="percorso lungo FJ3102, FJ3125, FJ3126 e FJ3128, FMA14772", parent=PH)
    gb = "Gallbladder"
    o = on(r1, (-27, -50, 1180))
    neck = surf(gb).near((-24, -38, 1163))[0]
    print("gallbladder neck", neck.round(1), "artery from", o.round(1))
    c1 = route([o, (o + neck) / 2 + A([2, -3, 0]), neck + A([1.2, -1, 1])], [.9, .85, .8], clear=[gb])
    b1 = route([c1[-1, :3], (-36, -47, 1154), (-44, -60, 1147), (-50, -70, 1133)], [.7, .6, .5, .4], hug=gb, lift=.5, ends=(True, False))
    b2 = route([c1[-1, :3], (-37, -40, 1150), (-48, -46, 1142), (-56, -56, 1130)], [.7, .6, .5, .4], hug=gb, lift=.5, ends=(True, False))
    add("Cystic artery", tree(c1, b1, b2), PH, "Arteria cistica", "Arteria cystica",
        "Nasce di solito dall'arteria epatica destra, raggiunge il collo della cistifellea e vi si divide in un ramo superficiale e uno profondo.", parent="Right hepatic artery")
    # Vena cava: one smooth tube, parted at the opening of the diaphragm.
    VA, VT, HV = "Inferior vena cava (abdominal part)", "Inferior vena cava (thoracic part)", "Hepatic veins"
    whole = np.vstack([line(VA), line(VT)[1:]])
    d = dense(whole)
    dia = surf("Diaphragm")
    near = A([dia.near(p[:3])[2] - p[3] for p in d])
    up = d[:, 2] > 1215
    print("diaphragm to vena cava (z, gap):", [(int(z), round(float(g), 1)) for z, g in zip(d[up][::4, 2], near[up][::4])])
    zc = 1246.0
    i = np.abs(d[:, 2] - zc).argmin()
    # The right atrium of the source is open below for the vena cava: end there.
    ra = R.mesh("Right atrium")[0]
    rim = lift().heart(ra[ra[:, 2] < 1248.5])
    m = (rim.min(0) + rim.max(0)) / 2
    print("opening of the right atrium at", m.round(1), "size", np.ptp(rim, 0).round(1))
    hi = A([[*d[i, :3], d[i, 3]], [*((d[i, :3] + m) / 2 + A([0, .5, 0])), 10.0], [*m, 10.8], [*(m + A([.3, .3, 3.0])), 10.8]])
    lo = shorten(d[:i + 1], 6, 0)
    add(VA, tube(lo[:, :3], lo[:, 3], 20, 4), VA, "Vena cava inferiore (parte addominale)", "Vena cava inferior (pars abdominalis)",
        "Nasce davanti alla quinta vertebra lombare dall'unione delle vene iliache comuni e sale a destra dell'aorta. Passa dietro il fegato, riceve le vene renali ed epatiche "
        "e attraversa il diaframma all'altezza dell'ottava vertebra toracica.", replaces=[VA], parent=VT)
    add(VT, tube(hi[:, :3], hi[:, 3], 20, 3), VT, "Vena cava inferiore (parte toracica)", "Vena cava inferior (pars thoracica)",
        "Breve tratto, di circa 2 cm, fra il foro della vena cava nel diaframma e l'atrio destro.", replaces=[VT], region="Torace")
    _NOW[VA], _NOW[VT] = Surf(*tube(lo[:, :3], lo[:, 3], 20, 4)), Surf(*tube(hi[:, :3], hi[:, 3], 20, 3))
    G = dict(group="Hepatic veins", region="Addome", tissue="Vessel")
    for fj, base, it, la, fma, desc, xx in (
            ("FJ2416", "Right hepatic vein", "Vena epatica destra", "Vena hepatica dextra", "FMA14338",
             "La più grande delle vene epatiche: corre fra i settori anteriore e posteriore del lobo destro e sbocca nella vena cava inferiore subito sotto il diaframma.", [HV]),
            ("FJ2414", "Intermediate hepatic vein", "Vena epatica intermedia", "Vena hepatica intermedia", "FMA14340",
             "Corre nel piano che separa le due metà funzionali del fegato e drena i segmenti IV, V e VIII. Spesso si unisce alla vena epatica sinistra prima della vena cava.", []),
            ("FJ2415", "Left hepatic vein", "Vena epatica sinistra", "Vena hepatica sinistra", "FMA14339",
             "Raccoglie il sangue dei segmenti II e III del fegato e sbocca nella vena cava inferiore, spesso con un tronco comune alla vena epatica intermedia.", [])):
        v, f_ = bpm(fj, F)
        o = on(d, (-12, -12, 1238))
        k = np.linalg.norm(v - o, axis=1).argmin()
        a = v[np.linalg.norm(v - v[k], axis=1) < 5].mean(0)
        t = on(d, a)
        b = t + unit(a - t) * 7.5
        print(base, "end", a.round(1), "->", b.round(1))
        m = drag(lift().liver(v), a, b, 22), f_
        if base.startswith("Left"):  # its branches leave the left lobe of this liver
            cs = skeleton(*m)
            cs = [ordered(c, b) for c in cs]
            main = cs[0]
            out = [np.vstack([[[*b, main[0, 3]]], within(main[1:], LI, 2.5)])]
            for c in cs[1:]:
                c = within(c, LI, 2.0)
                e = min(out, key=lambda q: min(np.linalg.norm(on(q, c[h, :3]) - c[h, :3]) for h in (0, -1)))
                c = c if np.linalg.norm(on(e, c[0, :3]) - c[0, :3]) <= np.linalg.norm(on(e, c[-1, :3]) - c[-1, :3]) else c[::-1]
                out.append(np.vstack([[[*on(e, c[0, :3]), c[0, 3]]], c]))
            m = tree(*[np.c_[c[:, :3], smooth_line(np.minimum(c[:, 3], 4.6), 3) * np.linspace(1, .8, len(c))] for c in out], sides=14, step=2.0, least=.8)
        add(base, m, HV, it, la, desc, source="%s, %s" % (fj, fma), **(dict(G, replaces=xx) if xx else G))


def within(c, organ, gap, off=None):
    """Moves a line to at least radius + `gap` under the surface of an organ
    (and away from the organ `off`)."""
    c = A(c, float).copy()
    o = surf(off) if off else None
    for _ in range(25):
        for i in range(len(c)):
            need = c[i, 3] + gap
            q, m, _ = organ.near(c[i, :3])
            if depth(organ, c[i, :3]) > -need:
                c[i, :3] += .6 * (q - m * need - c[i, :3])
            if o is not None and depth(o, c[i, :3]) < need:
                q, m, _ = o.near(c[i, :3])
                c[i, :3] += .5 * (q + m * need - c[i, :3])
        c[1:-1, :3] += .35 * ((c[:-2, :3] + c[2:, :3]) / 2 - c[1:-1, :3])
    return c


# ------------------------------------------------------------------ stomach, pancreas, bowel

def curvature(t, y=-38.0):
    """Point of the greater curvature seen from the middle of the stomach at
    `t` degrees (0 left, -90 down, -180 right)."""
    a = np.radians(t)
    return surf("Stomach").near((45 + 250 * np.cos(a), y, 1163 + 250 * np.sin(a)))[0]


@section
def stomach():
    ST, SA, SV = "Stomach", "Splenic artery", "Splenic vein"
    CH, GD, PH = "Common hepatic artery", "Gastroduodenal artery", "Proper hepatic artery"
    AI = "Anterior inferior pancreaticoduodenal artery"
    org = ["Stomach", "Duodenum", "Pancreas"]
    print("gastroduodenal region: ", [surf(n).near((-29, -56, 1133))[0].round(1).tolist() for n in org])
    o = line(CH)[-1, :3]
    split = A([-29.5, -55.5, 1132.0])
    gd = route([o, (-26, -58, 1141), split], [1.9, 1.9, 1.7], clear=["Pancreas", "Duodenum"], ends=(True, False))
    split = gd[-1, :3]
    add(GD, pipe(gd, 10, 2), GD, "Arteria gastroduodenale", "Arteria gastroduodenalis",
        "Ramo dell'arteria epatica comune che scende dietro la prima parte del duodeno, davanti alla testa del pancreas. "
        "Termina dividendosi in arteria gastroepiploica destra e arteria pancreaticoduodenale superiore anteriore.", replaces=[GD], parent=CH)
    old = lines(AI)
    # The branches of the splenic vessels end at the hilum of the new spleen.
    SPL = now("Spleen")
    sp, sv = hilum(lines(SA), SPL), hilum(lines(SV), SPL)
    P.add(SA, tree(*sp, sides=10), SA, "Ramo più grosso del tronco celiaco: corre tortuosa lungo il margine superiore del pancreas fino all'ilo della milza, dove si divide in più rami. "
          "Dà rami al pancreas, le arterie gastriche brevi e l'arteria gastroepiploica sinistra.", source="za", replaces=[SA], **({"parent": R.by[SA]["parent"]} if R.by[SA].get("parent") else {}))
    P.add(SV, tree(*sv, sides=10), SV, "Nasce all'ilo della milza da più rami, corre dietro il corpo del pancreas e, dietro il collo, si unisce alla vena mesenterica superiore per formare la vena porta.",
          source="za", replaces=[SV], **({"parent": R.by[SV]["parent"]} if R.by[SV].get("parent") else {}))
    # Along the greater curvature; the source runs these vessels inside the stomach.
    right = [curvature(t) for t in (-155, -140, -122, -105, -88)]
    left = [curvature(t) for t in (-88, -70, -52, -36, -22, -10)]
    hil = on(sp[0], (75, -3, 1158))
    hiv = on(sv[0], (82, -9, 1160))
    down, back = A([0, 0, -1.0]), A([0, 1.6, 0])
    ga = route([split, (-24, -66, 1128)] + right, np.linspace(1.3, .8, len(right) + 2), clear=[ST], gap=3.0, stiff=.5)
    k = np.linalg.norm(ga[:, :3] - right[1], axis=1).argmin()
    ga = np.vstack([thread([split, (-24, -66, 1128), right[0], ga[k, :3]], [1.3, 1.25, 1.2, ga[k, 3]], [ST, "Duodenum", "Pancreas", "Gallbladder", mine("Liver")], gap=.3, step=1.3), ga[k + 1:]])
    gl = route(left[::-1], np.linspace(1.1, .8, len(left)), clear=[ST], gap=3.0, stiff=.5)
    k = np.linalg.norm(gl[:, :3] - left[2], axis=1).argmin()
    gl = np.vstack([thread([hil, gl[k, :3]], [1.2, 1.0], [ST, SPL, "Pancreas"], gap=.4, step=1.4, pad=24, pull=.01), gl[k + 1:]])

    def twigs(c, n, seed, grow=(9, 15), first=3):
        g = np.random.default_rng(seed)
        out, s = [], surf(ST)
        for i in np.linspace(first, len(c) - 3, n).astype(int):
            p = c[i, :3]
            q, m, _ = s.near(p)
            for y in (-1, 1):  # to both faces of the stomach
                e = s.near(q + A([g.normal(0, 3), y * g.uniform(*grow), g.uniform(*grow)]) * 1.0)
                out.append(route([p, q + m * .6, e[0] + e[1] * .4], [.45, .4, .3], clear=[ST], gap=.05, step=2.5, rounds=12))
            if i % 2:
                e = p + m * g.uniform(12, 20) + A([g.normal(0, 3), 0, -4])
                out.append(np.c_[spline(A([p, (p + e) / 2 + g.normal(0, 1, 3), e]), 6), np.linspace(.45, .25, 6)])
        return out
    add("Right gastro-omental artery", tree(ga, *twigs(ga, 5, 3, first=len(ga) // 3)), AI, "Arteria gastroepiploica destra", "Arteria gastroomentalis dextra",
        "Ramo terminale dell'arteria gastroduodenale. Percorre da destra a sinistra la grande curvatura dello stomaco, fra i foglietti del grande omento, "
        "e si unisce all'arteria gastroepiploica sinistra.", parent=GD)
    add("Left gastro-omental artery", tree(gl, *twigs(gl, 8, 4)), SA, "Arteria gastroepiploica sinistra", "Arteria gastroomentalis sinistra",
        "Nasce dall'arteria splenica vicino alla milza e scende lungo la grande curvatura dello stomaco fino a incontrare l'arteria gastroepiploica destra. "
        "Manda rami allo stomaco e al grande omento.", parent=SA)
    RV, LV, SM = "Right gastro-omental vein", "Left gastro-omental vein", "Superior mesenteric vein"
    m = on(SM, (-8, -47, 1098))
    off = lambda c: [p + A([0, 2.6, -2.2]) for p in c]  # noqa: E731
    vr = route([m, (-18, -52, 1110), (-24, -62, 1122)] + off(right), np.linspace(1.5, 1.0, len(right) + 3), clear=[ST, "Pancreas"], gap=3.2, stiff=.5)
    k = np.linalg.norm(vr[:, :3] - off(right)[1], axis=1).argmin()
    vr = np.vstack([thread([m, (-18, -52, 1110), (-24, -62, 1122), right[0], vr[k, :3]], [1.5, 1.45, 1.4, 1.4, vr[k, 3]], [ST, "Duodenum", "Pancreas", "Gallbladder", mine("Liver"), pipe_surf(ga)], gap=.3, step=1.3), vr[k + 1:]])
    vl = route(off(left[::-1]), np.linspace(1.3, 1.0, len(left)), clear=[ST], gap=3.2, stiff=.5)
    k = np.linalg.norm(vl[:, :3] - off(left)[2], axis=1).argmin()
    vl = np.vstack([thread([hiv, vl[k, :3]], [1.4, 1.2], [ST, SPL, "Pancreas", pipe_surf(gl)], gap=.3, step=1.4, pad=24, pull=.01), vl[k + 1:]])
    add(RV, tree(vr, tie(lines(RV)[1], on(vr, lines(RV)[1][0, :3]))), RV, "Vena gastroepiploica destra", "Vena gastroomentalis dextra",
        "Decorre lungo la metà destra della grande curvatura dello stomaco con l'arteria omonima e sbocca nella vena mesenterica superiore, davanti alla testa del pancreas.",
        replaces=[RV], parent=SM)
    add(LV, tree(vl), LV, "Vena gastroepiploica sinistra", "Vena gastroomentalis sinistra",
        "Risale la metà sinistra della grande curvatura dello stomaco con l'arteria omonima e sbocca nella vena splenica vicino alla milza.", replaces=[LV], parent=SV)
    # Lesser curvature.
    lg = line("Left gastric artery")[-1, :3]
    rg = route([(-22, -57.5, 1156), (-17, -59, 1156), (-6, -60, 1154), (6, -60, 1156), (15, -59, 1164), lg], [1.1, 1.1, 1, .9, .8, .7], clear=[ST], gap=.8, stiff=.5)
    s = surf(ST)
    tw = []
    for i in range(6, len(rg) - 2, 3):
        for y in (-7, 7):
            q, n, _ = s.near(rg[i, :3])
            e = s.near(q + A([1, y, -6]))
            tw.append(route([rg[i, :3], q + n * .5, e[0] + e[1] * .4], [.45, .4, .3], clear=[ST], gap=.05, step=2.5, rounds=12))
    add("Right gastric artery", tree(rg, *tw), PH, "Arteria gastrica destra", "Arteria gastrica dextra",
        "Nasce di solito dall'arteria epatica propria, raggiunge il piloro e percorre la piccola curvatura dello stomaco da destra a sinistra, fino a unirsi all'arteria gastrica sinistra.",
        parent=PH)
    PV = A([[-4, -31, 1148.0], [-5, -31.5, 1156], [-9, -34, 1165], [-14, -39, 1172]])
    gv = route([on(PV, (-3, -31, 1155)), (3, -32, 1163), (8, -34, 1176), (9, -35, 1188), (14, -42, 1187), (19, -51, 1180), (23, -59, 1171), (17, -61, 1163)],
               [1.6, 1.6, 1.5, 1.4, 1.3, 1.2, 1.0, .8], clear=[ST, "Left gastric artery", "Coeliac trunk"], gap=.6, stiff=.5)
    gv = thread(gv[::4 if len(gv) % 4 == 1 else 3, :3] if len(gv) % 4 == 1 else np.vstack([gv[:-1:4, :3], gv[-1:, :3]]), np.linspace(1.5, .8, len(gv[::4]) if len(gv) % 4 == 1 else len(gv[:-1:4]) + 1),
                [ST, "Left gastric artery", "Coeliac trunk", "Oesophagus", mine("Liver"), "Pancreas"], gap=.3, step=1.3)
    add("Left gastric vein", tree(gv), LV, "Vena gastrica sinistra", "Vena gastrica sinistra",
        "Segue la piccola curvatura dello stomaco fino al cardias, dove riceve vene dell'esofago, poi torna a destra e sbocca nella vena porta. "
        "Unisce così il circolo portale a quello della vena azygos.", parent="Hepatic portal vein")
    gv = route([on(PV, (-8, -36, 1164)), (-12, -48, 1160), (-10, -58, 1156.5), (0, -62, 1155), (9, -62, 1157)], [1.1, 1, 1, .9, .7], clear=[ST, "Pancreas"], gap=.7, stiff=.5)
    add("Right gastric vein", tree(gv), LV, "Vena gastrica destra", "Vena gastrica dextra",
        "Accompagna l'arteria gastrica destra sulla piccola curvatura, vicino al piloro, e sbocca nella vena porta. Riceve la vena prepilorica.", parent="Hepatic portal vein")
    # Short gastric vessels: splenic hilum to the fundus.
    art, ven = [], []
    for i, (z, y, k) in enumerate(((1172, -20, 0), (1184, -10, 1), (1196, -4, 2), (1207, -6, 3), (1215, -14, 4))):
        q, n, _ = s.near((125, y, z))
        a = sp[(1, 2, 3, 5, 4)[i]]
        a = max(a[:, :3], key=lambda x: min(1, depth(SPL, x)) - .001 * np.linalg.norm(x - q))
        art.append(thread([a, (a + q) / 2 + A([2, 0, 2]), q + n * .5], [.6, .55, .4], [ST, SPL], gap=.2, step=1.3))
        q, n, _ = s.near((125, y - 5, z + 3))
        b = sv[(1, 2, 3, 4, 6)[i]]
        b = max(b[:, :3], key=lambda x: min(1, depth(SPL, x)) - .001 * np.linalg.norm(x - q))
        ven.append(thread([b, (b + q) / 2 + A([2, -2, 3]), q + n * .6], [.7, .65, .5], [ST, SPL, pipe_surf(*art)], gap=.2, step=1.3))
    add("Short gastric arteries", tree(*art), SA, "Arterie gastriche brevi", "Arteriae gastricae breves",
        "Cinque o più rametti che dalle ultime diramazioni dell'arteria splenica passano nel legamento gastrosplenico e raggiungono il fondo dello stomaco.", parent=SA)
    add("Short gastric veins", tree(*ven), LV, "Vene gastriche brevi", "Venae gastricae breves",
        "Scendono dal fondo dello stomaco nel legamento gastrosplenico e sboccano nella vena splenica o nei suoi rami, vicino all'ilo della milza.", parent=SV)
    # Around the head of the pancreas.
    F, VC = fit("pancreas"), "Inferior vena cava (abdominal part)"
    ip = line("Inferior pancreaticoduodenal artery")[-1, :3]
    c = ordered(sect(old[0], (-31, -55, 1133), (-5, -45, 1099)), split)
    c = tie(c, split, ip)
    big = ["Pancreas", "Duodenum", VC, SM]
    c = thread(c[::3, :3] if len(c) % 3 == 1 else np.vstack([c[::3, :3], c[-1:, :3]]), np.linspace(1.1, .9, 2 + (len(c) - 2) // 3 if len(c) % 3 != 1 else len(c[::3])), big, gap=.15, step=1.3, pad=10)
    k = int(len(c) * .55)
    add("Anterior superior pancreaticoduodenal artery", tree(c[:k + 1]), AI, "Arteria pancreaticoduodenale superiore anteriore", "Arteria pancreaticoduodenalis superior anterior",
        "Ramo terminale dell'arteria gastroduodenale che scende davanti alla testa del pancreas, accanto al duodeno, e si unisce al ramo anteriore dell'arteria pancreaticoduodenale inferiore.",
        parent=GD)
    add(AI, tree(c[k:][::-1]), AI, "Ramo anteriore dell'arteria pancreaticoduodenale inferiore", "Arteria pancreaticoduodenalis inferior anterior",
        "Sale davanti alla testa del pancreas e si unisce all'arteria pancreaticoduodenale superiore anteriore: collega così il circolo celiaco a quello mesenterico superiore.",
        replaces=[AI], parent="Inferior pancreaticoduodenal artery")
    a = ordered(bp("FJ3557", F), o)
    b = ordered(bp("FJ3546", F), ip)
    a = tie(a, on(gd, (-24, -58, 1143)))
    b = tie(b, ip, a[-1, :3])
    a = thread(a[:, :3], np.linspace(1.0, .8, len(a)), big + ["Bile duct"], gap=.15, step=1.3, pad=10)
    b[-1, :3] = a[-1, :3]
    b = thread(b[:, :3], np.linspace(.9, .8, len(b)), big, gap=.15, step=1.3, pad=10)
    add("Posterior superior pancreaticoduodenal artery", tree(a), AI, "Arteria pancreaticoduodenale superiore posteriore", "Arteria pancreaticoduodenalis superior posterior",
        "Primo ramo dell'arteria gastroduodenale: scende dietro la testa del pancreas, incrocia il coledoco e si unisce al ramo posteriore dell'arteria pancreaticoduodenale inferiore.",
        source="FJ3557, FMA14784", parent=GD)
    add("Posterior inferior pancreaticoduodenal artery", tree(b), AI, "Ramo posteriore dell'arteria pancreaticoduodenale inferiore", "Arteria pancreaticoduodenalis inferior posterior",
        "Sale dietro la testa del pancreas e si unisce all'arteria pancreaticoduodenale superiore posteriore.", source="FJ3546, FMA70480", parent="Inferior pancreaticoduodenal artery")
    vs = []
    for fj, tgt in (("FJ3545", None), ("FJ3646", None), ("FJ3655", PV)):
        w = bp(fj, F)
        d = [np.linalg.norm(on(SM if tgt is None else tgt, w[i, :3]) - w[i, :3]) for i in (0, -1)]
        w = w if d[0] <= d[1] else w[::-1]
        w = tie(w, on(SM if tgt is None else tgt, w[0, :3]))
        vs.append(thread(w[:, :3], np.linspace(1.1, .7, len(w)), big + [pipe_surf(a, b, c)], gap=.15, step=1.3, pad=10))
    add("Pancreaticoduodenal veins", tree(*vs), LV, "Vene pancreaticoduodenali", "Venae pancreaticoduodenales",
        "Accompagnano le arcate arteriose attorno alla testa del pancreas. Quasi tutte sboccano nella vena mesenterica superiore, la superiore posteriore nella vena porta.",
        source="FJ3545, FJ3646 e FJ3655, FMA15398", parent=SM)
    for fj, fma, base, it, la, desc in (
            ("FJ3430", "FMA14787", "Dorsal pancreatic artery", "Arteria pancreatica dorsale", "Arteria pancreatica dorsalis",
             "Nasce dal primo tratto dell'arteria splenica e scende dietro il collo del pancreas, dove si divide in un ramo destro e uno sinistro."),
            ("FJ3444", "FMA14790", "Inferior pancreatic artery", "Arteria pancreatica inferiore", "Arteria pancreatica inferior",
             "Continua il ramo sinistro dell'arteria pancreatica dorsale e segue il margine inferiore del corpo del pancreas fino alla coda."),
            ("FJ3433", "FMA14792", "Great pancreatic artery", "Arteria pancreatica magna", "Arteria pancreatica magna",
             "Il ramo pancreatico più grosso dell'arteria splenica: entra a metà del corpo del pancreas.")):
        w = skeleton(*bpm(fj, F))
        m = w[0]
        if base != "Inferior pancreatic artery":
            d = [np.linalg.norm(on(SA, m[i, :3]) - m[i, :3]) for i in (0, -1)]
            m = m if d[0] <= d[1] else m[::-1]
            print(base, "gap to splenic artery %.1f" % min(d))
            m = tie(m, on(SA, m[0, :3]))
        else:
            dp = ordered(bp("FJ3430", F), (6, -30, 1155))
            d = [np.linalg.norm(on(dp, m[i, :3]) - m[i, :3]) for i in (0, -1)]
            m = m if d[0] <= d[1] else m[::-1]
            m = tie(m, on(dp, m[0, :3]))
        cs = [np.c_[m[:, :3], np.linspace(1.0, .5, len(m))]]
        for b in w[1:]:
            b = ordered(b, on(m, b[0, :3]))
            b = tie(b, on(m, b[0, :3]))
            cs.append(np.c_[b[:, :3], np.linspace(.5, .3, len(b))])
        add(base, tree(*cs), SA, it, la, desc, source="%s, %s" % (fj, fma), parent=SA)


@section
def bowel():
    MA, MV = "Superior mesenteric artery", "Superior mesenteric vein"
    za = dict(source="za")
    a, v = lines(MA), line(MV)
    GUT = ["Jejunum", "Ileum", "Duodenum"]

    def clear_of_gut(c, extra=(), top=1e4, pad=13.0):
        """The part of a line below z = `top`, led between the bowel loops."""
        c = c if c[0, 2] > c[-1, 2] else c[::-1]
        k = int(np.argmax(c[:, 2] < top))
        w = c[k:]
        g = np.vstack([w[:-1:3], w[-1:]])
        t = thread(g[:, :3], g[:, 3], GUT + list(extra), gap=.3, pad=pad)
        return np.vstack([c[:k], t])
    BACK = ["Psoas major.r", "Abdominal aorta", "Inferior vena cava (abdominal part)", "Common iliac artery.r", "Common iliac vein.r", "Right ureter" if "Right ureter" in R.by else "Ureter.r"]
    a = list(a)
    k = int(np.argmax(a[0][:, 2] < 1050))
    tail = free((-50, -20, 1006), GUT + BACK, 1.8)  # where it meets the ileal branch
    w = [q for q in a[0][k::4] if q[0] > -34]
    a[0] = np.vstack([a[0][:k], thread([*[q[:3] for q in w], tail], [*[q[3] for q in w], 1.2], GUT + BACK, gap=.3, pad=13)])
    IA = "Ileocolic artery"
    fork = free((-30, -33, 1030), GUT + BACK, 2.2)  # behind the loops, where it divides
    print("fork of the ileocolic artery", fork.round(1))

    def led(pts, r, extra=()):
        return thread(pts, r, GUT + BACK + list(extra), gap=.3, pad=13)
    ia = led([on(a[0], (-7, -44, 1056)), (-16, -32, 1043), fork], [2.0, 1.9, 1.7], ["Superior mesenteric vein"])
    add(IA, tree(ia), IA, "Arteria ileocolica", "Arteria ileocolica",
        "Ultimo ramo destro dell'arteria mesenterica superiore. Scende verso la fossa iliaca destra e irrora la fine dell'ileo, il cieco, l'appendice e l'inizio del colon ascendente.",
        replaces=[IA], parent=MA, **za)
    CB, IB, MG = "Colic branch of ileocolic artery", "Ileal branch of ileocolic artery", "Marginal artery"
    cb = lines(CB)[0]
    cb = ordered(cb, fork)
    k = int(np.argmax(cb[:, 0] < -64))
    head = led([fork, (-44, -22, 1034), cb[k, :3]], [1.5, 1.4, cb[k, 3]], ["Ascending colon"])
    add(CB, tree(np.vstack([head, cb[k + 1:]])), CB, "Ramo colico dell'arteria ileocolica", "Ramus colicus arteriae ileocolicae",
        "Sale lungo la parte iniziale del colon ascendente e si unisce ai rami dell'arteria colica destra.", replaces=[CB], parent=IA, region="Addome", **za)
    mg = [ordered(c, A([-52, -25, 1012])) for c in lines(MG)]
    knee = now("Appendicular artery").v  # its first point: the artery leaves the ileal branch here
    knee = knee[knee[:, 2] > knee[:, 2].max() - 2].mean(0)
    add(IB, tree(led([fork, (-40, -21, 1021), knee], [1.5, 1.4, 1.2])), IB, "Ramo ileale dell'arteria ileocolica", "Ramus ilealis arteriae ileocolicae",
        "Raggiunge l'ultimo tratto dell'ileo e si unisce alla fine dell'arteria mesenterica superiore.", replaces=[IB], parent=IA, region="Addome", **za)
    k = int(np.argmax(mg[0][:, 0] < -62))
    mg[0] = np.vstack([led([knee, (-57, -22, 1009), mg[0][k, :3]], [1.2, 1.1, 1.0]), mg[0][k + 1:]])
    P.add(MG, tree(*mg), MG, "Arcata che corre lungo il margine interno del colon e unisce i rami delle arterie coliche e ileocolica. Dà i vasi retti per la parete intestinale.", side=R.by[MG].get("side"), source="za", replaces=[MG],
          **{k_: R.by[MG][k_] for k_ in ("parent",) if R.by[MG].get(k_)})
    ileal = [led([tail, c[-1, :3]], [1.0, .6]) for c in (a[1], a[2])]  # end twigs, joined to the trunk
    add(MA, tree(shorten(a[0], 2.0), a[3], *ileal, sides=12), MA, "Arteria mesenterica superiore", "Arteria mesenterica superior",
        "Nasce dalla parte anteriore dell'aorta addominale circa un centimetro sotto il tronco celiaco, passa dietro il collo del pancreas e scende nella radice del mesentere. "
        "Irrora l'intestino dalla seconda parte del duodeno ai due terzi del colon trasverso.", replaces=[MA], parent="Abdominal aorta", **za)
    turn = A([-59, -21, 1001.0])
    ic, sm = sect(v, None, turn), sect(v, turn, None)
    sm = clear_of_gut(sm, BACK + [pipe_surf(a[0])], 1045)[::-1]
    add(MV, tree(sm, sides=12), MV, "Vena mesenterica superiore", "Vena mesenterica superior",
        "Sale nella radice del mesentere a destra dell'arteria omonima e raccoglie il sangue dell'intestino tenue e della metà destra del colon. "
        "Dietro il collo del pancreas si unisce alla vena splenica e forma la vena porta.", replaces=[MV], **za)
    RC, MC = "Right colic vein", "Middle colic vein"
    r, m = lines(RC), lines(MC)
    ic = np.vstack([[[*on(sm, ic[0, :3]), ic[0, 3]]], clear_of_gut(ic, BACK[:4]) if ic[0, 2] > ic[-1, 2] else clear_of_gut(ic, BACK[:4])[::-1]])
    r = [r[0], *[c for c in r[1:]]]
    for k in range(len(r)):  # their ends off the bowel too
        for e in (0, -1):
            r[k][e, :3] = free(r[k][e, :3], GUT + BACK[:4], r[k][e, 3] + .2)
        r[k] = clear_of_gut(r[k], ["Ascending colon"] if k == 0 else ["Ascending colon", "Psoas major.r"])
        if k:
            e = min((0, -1), key=lambda e: min(np.linalg.norm(on(q, r[k][e, :3]) - r[k][e, :3]) for q in r[:k]))
            j = min(r[:k], key=lambda q: np.linalg.norm(on(q, r[k][e, :3]) - r[k][e, :3]))
            print("   ileocolic branch %d, gap %.1f" % (k, np.linalg.norm(on(j, r[k][e, :3]) - r[k][e, :3])))
            r[k][e, :3] = on(j, r[k][e, :3])
            r[k] = dense(r[k], 3.0)
            r[k][:, :3] = smooth_line(r[k][:, :3], 5)
        else:  # it ends where it meets the ileocolic trunk
            d = [np.linalg.norm(on(ic, q[:3]) - q[:3]) for q in r[0]]
            i = int(np.argmin(d))
            r[0] = r[0][:i + 1] if i > len(d) / 2 else r[0][i:][::-1]
            r[0][-1, :3] = on(ic, r[0][-1, :3])
            print("   ileocolic branch 0, gap %.1f" % d[i])
    add("Ileocolic vein", tree(ic, *r), RC, "Vena ileocolica", "Vena ileocolica",
        "Raccoglie il sangue dell'ultima parte dell'ileo, del cieco, dell'appendice e dell'inizio del colon ascendente, e sbocca nella vena mesenterica superiore. "
        "Accompagna l'arteria ileocolica.", replaces=[RC], parent=MV, **za)
    j = A([-60, -25, 1089.0])
    r0 = m[0]
    r0 = np.vstack([r0, [[*on(sm, r0[-1, :3]), 1.8]]])
    front = ["Duodenum", "Jejunum", "Ileum", "Pancreas", "Inferior vena cava (abdominal part)", "Superior mesenteric artery"]
    r0 = thread([q + A([0, -4 if 2 < i < len(r0) - 2 else 0, 0]) for i, q in enumerate(r0[:, :3])][::2] + ([r0[-1, :3]] if len(r0) % 2 == 0 else []), np.interp(np.linspace(0, 1, (len(r0) + 2) // 2), np.linspace(0, 1, len(r0)), r0[:, 3]), front, gap=.2, pad=12)
    r1 = sect(m[1], j, None)
    r1 = thread([q + A([0, -2, 0]) for q in r1[:, :3]], r1[:, 3], front, gap=.2, pad=12)
    r1[-1, :3] = on(r0, r1[-1, :3])
    add(RC, tree(r0, r1), MC, "Vena colica destra", "Vena colica dextra",
        "Porta il sangue del colon ascendente alla vena mesenterica superiore, accanto all'arteria colica destra.", parent=MV, **za)
    RA = "Right colic artery"
    ra = lines(RA)
    x = thread([ra[0][0, :3], *(ra[0][3:-6:3, :3] + A([0, -3, 0])), ra[0][-6, :3]], np.linspace(1.8, 1.2, 2 + len(ra[0][3:-6:3])), front[:5] + [pipe_surf(sm), pipe_surf(r0)], gap=.2, pad=12)
    x = np.vstack([x, ra[0][-5:]])
    y = ra[1].copy()
    y[0, :3] = on(x, y[0, :3])
    add(RA, tree(x, thread(y[::3] if len(y) % 3 == 1 else np.vstack([y[:-1:3], y[-1:]]), np.linspace(1.2, 1.0, len(y[::3]) if len(y) % 3 == 1 else len(y[:-1:3]) + 1), front[:5], gap=.2, pad=11)), RA, "Arteria colica destra", "Arteria colica dextra",
        "Ramo dell'arteria mesenterica superiore che corre dietro il peritoneo, davanti al duodeno e all'uretere destro, verso il colon ascendente. È molto variabile e può mancare.", replaces=[RA], parent=MA, region="Addome", **za)
    m1 = sect(m[1], None, j)
    m1 = np.vstack([[[*on(sm, (-9, -46, 1096)), 1.3], [-15, -48, 1100, 1.2]], m1])
    m1 = thread(np.vstack([m1[:-1:3], m1[-1:]])[:, :3], np.vstack([m1[:-1:3], m1[-1:]])[:, 3], ["Duodenum", "Pancreas"], gap=.2, pad=10)
    m[2][0, :3], m[2][-1, :3] = [on(np.vstack([m1, r1]), m[2][e, :3]) if np.linalg.norm(on(np.vstack([m1, r1]), m[2][e, :3]) - m[2][e, :3]) < 6 else m[2][e, :3] for e in (0, -1)]
    add(MC, tree(m1, m[2]), MC, "Vena colica media", "Vena colica media",
        "Raccoglie il sangue del colon trasverso, corre nel mesocolon trasverso e sbocca nella vena mesenterica superiore.", replaces=[MC], parent=MV, **za)
    # Arcades inside the mesentery of parts_digestivo.py, out to the border of
    # the bowel. X(s, w): s along the gut from the duodenojejunal flexure to
    # the caecum, w from the root of the fold (0) to the gut (1).
    ms, je, il = now("Mesentery"), now("Jejunum"), now("Ileum")
    cj = ordered(skeleton(je.v, je.f, 4.0, 40)[0], A([20, -30, 1080]))
    ci = ordered(skeleton(il.v, il.f, 4.0, 40)[0], cj[-1, :3])
    K, W = 260, 41
    gutline = resample(smooth_line(np.vstack([cj[1:-1, :3], ci[1:-1, :3]]), 2), K)
    share = np.linalg.norm(np.diff(cj[:, :3], axis=0), axis=1).sum()
    share /= share + np.linalg.norm(np.diff(ci[:, :3], axis=0), axis=1).sum()
    e = np.concatenate([ms.f[:, [0, 1]], ms.f[:, [1, 2]], ms.f[:, [2, 0]]])
    e = np.unique(np.sort(e, 1), axis=0)
    adj = [[] for _ in ms.v]
    for (p_, q_), d_ in zip(e.tolist(), np.linalg.norm(ms.v[e[:, 0]] - ms.v[e[:, 1]], axis=1).tolist()):
        adj[p_].append((q_, d_))
        adj[q_].append((p_, d_))
    dist, up, heap = np.full(len(ms.v), np.inf), np.full(len(ms.v), -1), []
    for t in np.linspace(0, 1, 40):  # the root, on the back wall
        d_ = np.linalg.norm(ms.v[:, [0, 2]] - (A([-60, 972]) * (1 - t) + A([20, 1076]) * t), axis=1)
        k = np.flatnonzero(d_ < 5)
        if len(k):
            k = int(k[ms.v[k, 1].argmax()])
            dist[k] = 0
            heapq.heappush(heap, (0.0, k))
    while heap:
        d_, k = heapq.heappop(heap)
        if d_ > dist[k]:
            continue
        for q_, l_ in adj[k]:
            if d_ + l_ < dist[q_]:
                dist[q_], up[q_] = d_ + l_, k
                heapq.heappush(heap, (dist[q_], q_))
    vn = vnormals(ms.v, ms.f)
    X_ = np.zeros((K, W, 3))
    for i, g in enumerate(gutline):
        k = int(np.linalg.norm(ms.v - g, axis=1).argmin())
        path = [k]
        while up[path[-1]] >= 0:
            path.append(int(up[path[-1]]))
        X_[i] = resample(smooth_line((ms.v - vn * .9)[path[::-1]], 3), W) if len(path) > 3 else resample(np.vstack([ms.v[path[-1]], ms.v[k] + 1e-3, g]), W)
    rim_ = X_[:, -1].copy()
    for n_ in range(10):  # neighbouring paths run side by side
        Y = X_.copy()
        Y[1:-1] = (X_[:-2] + 2 * X_[1:-1] + X_[2:]) / 4
        X_ = X_ + (Y - X_) * (1 - np.linspace(0, 1, W)[None, :, None] ** 3)
    for i in range(K):
        for k in range(1, W - 1):
            q_, m_, d_ = ms.near(X_[i, k])
            X_[i, k] = q_ - m_ * .9
        X_[i] = smooth_line(X_[i], 1)
    print("mesenteric paths: length %s mm, to the gut wall %.1f mm" % (np.percentile(np.linalg.norm(np.diff(X_, axis=1), axis=2).sum(1), [5, 50, 95]).round(), np.median([min(je.near(q_)[2], il.near(q_)[2]) for q_ in rim_])))
    off_gut = [now("Common iliac artery.r"), now("Common iliac vein.r"), now("Common iliac artery.l"), now("Common iliac vein.l"), je, il]

    def X(u, w, lift_=0.0):
        u, w = np.broadcast_arrays(np.clip(np.asarray(u, float), 0, 1) * (K - 1), np.clip(np.asarray(w, float), 0, 1) * (W - 1))
        i, j_ = np.minimum(u.astype(int), K - 2), np.minimum(w.astype(int), W - 2)
        a_, b_ = (u - i)[..., None], (w - j_)[..., None]
        return (X_[i, j_] * (1 - a_) + X_[i + 1, j_] * a_) * (1 - b_) + (X_[i, j_ + 1] * (1 - a_) + X_[i + 1, j_ + 1] * a_) * b_

    def lie(c, side_, r):
        """Puts a vessel into the fold, towards one of its two faces."""
        p = c.copy()
        for k in range(len(p)):
            q_, m_, d_ = ms.near(p[k])
            if d_ < 4:
                sg = 1 if m_ @ A([.3, -1, .3]) > 0 else -1
                p[k] = q_ - m_ * (1.1 - .7 * side_ * sg)
        for _ in range(4):
            for k in range(len(p)):
                for s_ in off_gut:
                    if depth(s_, p[k]) < .9:
                        q_, m_, d_ = s_.near(p[k])
                        p[k] = q_ + m_ * .9
        return smooth_line(p, 1)

    def around(c):
        """Leads the stretches of a vessel that cross a loop or an iliac
        vessel round it; the same end point always moves the same way."""
        c = c.copy()
        for e in (0, -1):
            for _ in range(3):
                for s_ in off_gut:
                    if depth(s_, c[e, :3]) < c[e, 3]:
                        q_, m_, d_ = s_.near(c[e, :3])
                        c[e, :3] = q_ + m_ * (c[e, 3] + .1)
        d = dense(c, 1.5)
        bad = A([min(depth(s_, q[:3]) for s_ in off_gut) < -.3 for q in d])
        i, out = 0, []
        while i < len(d):
            if not bad[i]:
                out.append(d[i])
                i += 1
                continue
            j = i
            while j < len(d) and bad[j:j + 4].any():
                j += 1
            a_, b_ = max(0, i - 2), min(len(d) - 1, j + 1)
            out = out[:len(out) - (i - a_)]
            if b_ - a_ > 2 and np.linalg.norm(d[a_, :3] - d[b_, :3]) > 1.5:
                out += list(thread(np.vstack([d[a_:b_:3, :3], d[b_:b_ + 1, :3]]), float(d[a_:b_, 3].max()), off_gut, gap=.1, step=1.3, pad=14, pull=.02))
            i = b_ + 1
        out = A(out) if len(out) > 3 else d
        out[0, :3], out[-1, :3] = c[0, :3], c[-1, :3]
        out[:, :3] = smooth_line(out[:, :3], 1)
        return out

    def snap(p, cs):
        """Nearest point of the vessels cs."""
        return min((on(c, p) for c in cs), key=lambda q: np.linalg.norm(q - p))

    def net(trunk, us, ts, tiers, radii, u0, u1, recta, seed, side_):
        """Stems from the points `ts` of the trunk to the places `us` along
        the gut, then `tiers` rows of arches, then straight vessels."""
        g = np.random.default_rng(seed)
        out, feet, prev, arches = [], list(us), 0.0, []
        for t, w in enumerate(tiers):
            for n_, u in enumerate(feet):
                k = np.linspace(0, 1, 9)
                if t == 0:
                    body = lie(X(u, .3 + (w - .3) * k), side_, radii[0])
                    head = thread([ts[n_], (ts[n_] + body[0]) / 2 + A([0, 2, 0]), body[0]], [radii[0] * 1.5, radii[0] * 1.3, radii[0] * 1.2], [je, il, "Duodenum", "Abdominal aorta", *off_gut[:4]], gap=.2, pad=14)
                    c = np.vstack([head[:, :3], body[1:]])
                    c = around(np.c_[smooth_line(c, 2), np.linspace(radii[0] * 1.35, radii[0] * 1.02, len(c))])
                    c[0, :3] = ts[n_]
                    out.append(c)
                else:
                    c = np.c_[lie(X(u + g.normal(0, .002) * np.sin(np.pi * k), prev[n_] + (w - prev[n_]) * k), side_, radii[t]), np.linspace(radii[t] * 1.2, radii[t], 9)]
                    c = around(c)
                    c[0, :3] = snap(c[0, :3], arches)
                    out.append(c)
            e_ = np.r_[u0, feet, u1]
            h = (tiers[t + 1] - w if t + 1 < len(tiers) else 1 - w) * .5
            nxt, prev2 = [], []
            row, arches = [], []
            for a_, b_ in zip(e_[:-1], e_[1:]):
                if b_ - a_ < .008:
                    continue
                end = a_ == u0 or b_ == u1  # the last arch of a row runs out towards the gut
                n_ = max(9, int((b_ - a_) * 190))
                k = np.linspace(0, 1, n_)
                hh = h * g.uniform(.8, 1.15)
                ww = w + hh * np.sin(np.pi * k) ** .7
                if end:
                    ww = w + hh * (1 - np.cos(np.pi * (k if b_ == u1 else 1 - k))) / 2
                uu = a_ + (b_ - a_) * k
                c = around(np.c_[lie(X(uu, ww), side_, radii[t] * .85), np.full(n_, radii[t] * .85)])
                out.append(c)
                arches.append(c)
                row.append((uu, ww))
                if t + 1 < len(tiers):
                    m_ = max(1, int(round((b_ - a_) / .045)))
                    for q in (np.arange(m_) + .5) / m_:
                        nxt.append(a_ + (b_ - a_) * q)
                        prev2.append(float(np.interp(nxt[-1], uu, ww)))
            if t + 1 < len(tiers):
                feet, prev = nxt, prev2
        if recta:
            uu, ww = np.concatenate([q[0] for q in row]), np.concatenate([q[1] for q in row])
            o_ = np.argsort(uu, kind="stable")
            for u in np.arange(u0 + recta / 2, u1, recta):
                w1 = float(np.interp(u, uu[o_], ww[o_]))
                p = lie(X(np.linspace(u, u + g.normal(0, .0015), 7), np.linspace(w1 - .01, 1, 7)), side_, .1)
                s_ = je if u < share else il
                q_, m_, d_ = s_.near(p[-1])
                p[-1] = q_ - m_ * .1
                p[0] = snap(p[0], arches)
                for k in range(1, 6):  # along the wall of a loop, not through it
                    for s_ in off_gut:
                        if depth(s_, p[k]) < .4:
                            q_, m_, d_ = s_.near(p[k])
                            p[k] = q_ + m_ * .4
                out.append(np.c_[p, np.linspace(.45, .3, 7)])
        return out

    def stems(trunk, n, z0, z1):
        t = dense(trunk, 1.0)
        t = t if t[0, 2] > t[-1, 2] else t[::-1]
        i, j_ = np.abs(t[:, 2] - z0).argmin(), np.abs(t[:, 2] - z1).argmin()
        return [t[k, :3] for k in np.linspace(i, j_, n).astype(int)]
    lo_ = share + .012
    add("Jejunal arteries", tree(*net(a[0], np.linspace(.035, share - .04, 6), stems(a[0], 6, 1080, 1030), (.56, .8), (1.1, .75), 0.004, share, .011, 5, 1), sides=8, step=3.0), MA, "Arterie digiunali", "Arteriae jejunales",
        "Nascono dal lato sinistro dell'arteria mesenterica superiore e corrono nel mesentere verso il digiuno. Formano una o due file di arcate, da cui partono lunghi vasi retti diretti alla parete intestinale.",
        source="own", parent=MA, region="Addome")
    add("Ileal arteries", tree(*net(a[0], np.linspace(lo_ + .03, .96, 8), stems(a[0], 8, 1022, 990), (.45, .65, .84), (1.05, .7, .5), lo_, .992, .011, 6, 1), sides=8, step=3.0), MA, "Arterie ileali", "Arteriae ileales",
        "Rami dell'arteria mesenterica superiore per l'ileo. Rispetto alle digiunali formano più file di arcate, con vasi retti più corti.", parent=MA, region="Addome")
    add("Jejunal veins", tree(*net(sm, np.linspace(.045, share - .03, 5), stems(sm, 5, 1076, 1034), (.52, .74), (1.35, .9), .01, share, 0, 7, -1), sides=8, step=3.0), MC, "Vene digiunali", "Venae jejunales",
        "Raccolgono il sangue del digiuno, formano arcate nel mesentere accanto alle arterie e sboccano nella vena mesenterica superiore.", parent=MV, region="Addome")
    add("Ileal veins", tree(*net(sm, np.linspace(lo_ + .02, .95, 7), stems(sm, 7, 1026, 996), (.41, .6), (1.3, .85), lo_, .985, 0, 8, -1), sides=8, step=3.0), MC, "Vene ileali", "Venae ileales",
        "Drenano l'ileo con più file di arcate nel mesentere e sboccano nella vena mesenterica superiore.", parent=MV, region="Addome")
    # Left colic and superior rectal veins beside their arteries.
    IV = "Inferior mesenteric vein"
    lc, de, asc = line("Left colic artery"), lines("Descending branch of left colic artery"), line("Ascending branch of left colic artery")
    U = (0, .5, 1)
    x0 = side(lc, 2.6, U)
    x1, x2 = side(asc, 2.4, (1, 0, .3)), side(de[0][::-1], 2.2, U)
    e = x0[-1, :3]
    st = A([[*on(IV, (25, -31, 1052)), 1.6], [*e, 1.5]])
    st = np.c_[resample(st[:, :3], 6), np.linspace(1.6, 1.5, 6)]
    x1 = np.vstack([[[*e, 1.4]], x1[1:]])
    x2 = np.vstack([[[*e, 1.3]], ordered(x2, e)[1:]])
    add("Left colic vein", tree(st, np.c_[x1[:, :3], np.linspace(1.4, .9, len(x1))], np.c_[x2[:, :3], np.linspace(1.3, .8, len(x2))]), IV, "Vena colica sinistra", "Vena colica sinistra",
        "Raccoglie il sangue del colon discendente con un ramo ascendente e uno discendente, e sbocca nella vena mesenterica inferiore.", parent=IV)
    sr = side(line("Superior anorectal artery"), 2.6, (1, .3, 0))
    sr = np.vstack([[[*line(IV)[0, :3], 1.2]], sr[2:]])
    add("Superior anorectal vein", tree(np.c_[sr[:, :3], np.linspace(1.3, .9, len(sr))]), IV, "Vena rettale superiore", "Vena anorectalis superior",
        "Sale dal plesso venoso del retto accanto all'arteria omonima e, incrociati i vasi iliaci di sinistra, continua nella vena mesenterica inferiore.", parent=IV)


def smooth_row(y, n=2):
    y = A(y, float)
    for _ in range(n):
        y[1:-1] = (y[:-2] + 2 * y[1:-1] + y[2:]) / 4
    return y


# ------------------------------------------------------------------ diaphragm, suprarenal glands, chest wall

def flip(c):
    c = A(c, float).copy()
    c[:, 0] *= -1
    return c


def up_side(name, p):
    """+1 if the normals of an open sheet point up at p, else -1."""
    return 1.0 if surf(name).near(p)[1][2] > 0 else -1.0


@section
def phrenic():
    AO, D = "Abdominal aorta", "Diaphragm"
    F = fit("suprarenal")
    s = 1

    def dome(q, sg):
        """Nearest point on the upper (1) or lower (-1) face of the diaphragm,
        the direction from the lower to the upper face, the distance."""
        p, n, d = now(D).near(q)
        up = 1 if n @ (p - A([.6 * p[0], -10, 1130])) > 0 else -1
        if up != sg:  # the other face of the muscle
            h = now(D).b.ray_cast(Vector(p - n * .05), Vector(-n), 12.0)
            if h[0] is not None:
                p, n, up = A(h[0]), A(h[1]), sg
        return p, n * up, float(np.linalg.norm(p - q))
    for sd, fj, a, tgt in (("l", "FJ3472", "FJ3480", "Left renal vein"), ("r", "FJ3586", "FJ3580", "Inferior vena cava (abdominal part)")):
        LI = "Inferior suprarenal artery." + sd
        w = skeleton(*bpm(fj, F))
        m = ordered(w[0], (8, -12, 1140))
        m = np.vstack([[[*on(AO, m[0, :3]), 1]], m[1:]])
        gl = now("Suprarenal gland." + sd)
        cs = [enter(taper(m, .7, .4), gl, 1.5)]
        for q in w[1:]:
            q = enter(taper(ordered(q, on(m, q[0, :3])), .4, .3), gl, 1.5)
            if len(q) > 3 and np.linalg.norm(on(cs[0], q[0, :3]) - q[0, :3]) < 3:
                cs.append(q)
        add("Middle suprarenal artery", tree(*cs), LI, "Arteria surrenale media", "Arteria suprarenalis media",
            "Nasce dal fianco dell'aorta addominale vicino all'origine dell'arteria mesenterica superiore e raggiunge la ghiandola surrenale passando davanti al pilastro del diaframma.",
            side=sd, source=fj + ", FMA14754", parent=AO)
        w = skeleton(*bpm(a, F))
        m = w[0]
        d = [np.linalg.norm(on(tgt, m[i, :3]) - m[i, :3]) for i in (0, -1)]
        m = m if d[0] <= d[1] else m[::-1]
        print("suprarenal vein", sd, "gap %.1f" % min(d))
        m = np.vstack([[[*on(tgt, m[0, :3]), 1.6]], m])
        cs = [taper(m, 1.8, .9)] + [taper(ordered(q, on(m, q[0, :3])), .8, .5) for q in w[1:]]
        add({"l": "Left suprarenal vein", "r": "Right suprarenal vein"}[sd], tree(*cs), "Left renal vein",
            {"l": "Vena surrenale sinistra", "r": "Vena surrenale destra"}[sd], {"l": "Vena suprarenalis sinistra", "r": "Vena suprarenalis dextra"}[sd],
            {"l": "Esce dalla faccia anteriore della ghiandola surrenale sinistra, scende davanti al suo pilastro mediale e sbocca nella vena renale sinistra, spesso dopo aver ricevuto la vena frenica inferiore.",
             "r": "Vena molto breve: dall'ilo della ghiandola surrenale destra sbocca direttamente nella parete posteriore della vena cava inferiore."}[sd],
            source={"l": "FJ3480", "r": "FJ3580"}[sd] + ", FMA14348", parent=tgt)
    for sd, x in (("l", 1), ("r", -1)):  # into the hilum of the new kidneys, along the new glands
        PB, IS, KD = "Posterior branch of renal artery." + sd, "Inferior suprarenal artery." + sd, now("Kidney." + sd)
        pel, cor = now("Renal pelvis." + sd), now("Renal cortex." + sd)
        c = line(PB)
        q = min((free(e, [cor, pel], 1.6, 14) for e in c[-6:, :3]), key=lambda e: abs(depth(KD, e) + 6))
        if depth(KD, q) > -4:  # none reaches the sinus: a point of it behind the pelvis
            g = np.stack(np.meshgrid(*[np.arange(a_, b_, 2.0) for a_, b_ in zip(KD.v.min(0), KD.v.max(0))], indexing="ij"), -1).reshape(-1, 3)
            g = g[(np.abs(g[:, 2] - c[-1, 2]) < 13) & (np.linalg.norm(g - c[0, :3], axis=1) < 45)]
            g = [e for e in g if -9 < depth(KD, e) < -4 and depth(cor, e) > 1.4 and 1.2 < depth(pel, e) < 6 and e[1] > pel.near(e)[0][1]]
            q = min(g, key=lambda e: np.linalg.norm(e - c[0, :3]) + .5 * abs(e[2] - c[-1, 2]))
        print("posterior renal branch ends at", q.round(1), "depth %.1f" % depth(KD, q))
        t = thread([c[0, :3], c[3, :3], q], [c[0, 3], c[3, 3], 1.1], [cor, pel, "Psoas major." + sd, "Renal medulla." + sd], gap=.2, step=1.3)
        P.add(PB[:-2], tree(t), PB, "Ramo dell'arteria renale che passa dietro la pelvi renale e irrora il segmento posteriore del rene.", side=sd, source="za", replaces=[PB], region="Addome",
              **({"parent": R.by[PB]["parent"]} if R.by[PB].get("parent") else {}))
        gl, spl = now("Suprarenal gland." + sd), now("Spleen")
        if sd == "l":
            out = []
            for i, c in enumerate(lines(IS)):
                if i == 0:
                    k = int(np.argmax([depth(gl, e[:3]) < 1.5 for e in c]))
                    c = np.vstack([c[:k], thread(np.vstack([c[k:-1:4], c[-1:]])[:, :3], np.vstack([c[k:-1:4], c[-1:]])[:, 3], [gl, spl, KD], gap=.1, step=1.2, stay=[gl])])
                    c = c[:-3] if depth(spl, c[-1, :3]) < 1 else c
                else:  # twigs: from the new course to the surface of the gland
                    e = gl.near(c[0, :3])
                    s0 = on(out[0], e[0])
                    c = np.c_[spline(A([s0, (s0 + e[0]) / 2 + e[1] * .5, e[0] - e[1] * .4]), 6), np.linspace(.4, .3, 6)]
                out.append(c)
            P.add(IS[:-2], tree(*out), IS, "Nasce dall'arteria renale, a volte anche dall'aorta, e sale alla parte inferiore della ghiandola surrenale.", side=sd, source="za", replaces=[IS], region="Addome",
                  **({"parent": R.by[IS]["parent"]} if R.by[IS].get("parent") else {}))
    IP = "Inferior phrenic artery"
    txt = "Nasce dall'aorta addominale appena sotto il diaframma, o dal tronco celiaco, e si ramifica sulla faccia inferiore del muscolo. Dà le arterie surrenali superiori."
    ri = []
    for i, c in enumerate(lines(IP)):
        c = dense(c, 3.0)
        for k in range(len(c)):
            p, n, d = dome(c[k, :3], -1)
            if c[k, 2] > 1200 and d < 16:
                c[k, :3] = p - n * (c[k, 3] * .8)
        c[:, :3] = smooth_line(c[:, :3], 1)
        if ri:
            e = 0 if min(np.linalg.norm(on(q, c[0, :3]) - c[0, :3]) for q in ri) <= min(np.linalg.norm(on(q, c[-1, :3]) - c[-1, :3]) for q in ri) else -1
            j = min(ri, key=lambda q: np.linalg.norm(on(q, c[e, :3]) - c[e, :3]))
            if np.linalg.norm(on(j, c[e, :3]) - c[e, :3]) < 9:
                c[e, :3] = on(j, c[e, :3])
        ri.append(c)
    add(IP, tree(*ri), IP, "Arteria frenica inferiore", "Arteria phrenica inferior", txt, side="r", replaces=[IP], source="za", parent=AO)

    def under(w, r0, r1, start, gap=.5):
        """Tree of BodyParts3D branches laid under the diaphragm."""
        out = []
        for i, q in enumerate(w):
            if i == 0:
                q = np.vstack([[[*start, r0]], q[1:]])
            else:
                j = min(out, key=lambda c: np.linalg.norm(on(c, q[0, :3]) - q[0, :3]))
                q = np.vstack([[[*on(j, q[0, :3]), r0]], q[1:]])
            x = q[:, :3]
            t = dense(np.c_[x, np.ones(len(x))], 3.0)[:, :3]
            for k in range(1, len(t)):
                p, n, d = dome(t[k], -1)
                if d < 14 and t[k][2] > 1180:
                    t[k] = p - n * s * (r0 + gap)
            t[1:-1] = (t[:-2] + 2 * t[1:-1] + t[2:]) / 4
            out.append(np.c_[t, np.linspace(r0 if i == 0 else r0 * .7, r1, len(t))])
        return out
    w = []
    for fj in ("FJ3514", "FJ3515", "FJ3516", "FJ3517", "FJ3518", "FJ3519", "FJ3520"):
        w += skeleton(*bpm(fj, F))
    w.sort(key=lambda q: -len(q))
    st = on(AO, (12, -6, 1170))
    print("left inferior phrenic pieces", [(len(q), q[0, :3].round().tolist(), q[-1, :3].round().tolist()) for q in w])
    # Order: from the aorta outwards.
    first = min(w, key=lambda q: min(np.linalg.norm(q[0, :3] - st), np.linalg.norm(q[-1, :3] - st)))
    rest = [q for q in w if q is not first]
    seq = [ordered(first, st)]
    while rest:
        d = [min((np.linalg.norm(on(c, q[e, :3]) - q[e, :3]), e) for c in seq for e in (0, -1)) for q in rest]
        k = min(range(len(rest)), key=lambda i: d[i][0])
        q = rest.pop(k)
        if d[k][0] < 12:
            seq.append(q if d[k][1] == 0 else q[::-1])
        else:
            print("   piece left out, gap %.1f" % d[k][0])
    add(IP, tree(*under(seq, 1.1, .4, st), step=3), IP, "Arteria frenica inferiore", "Arteria phrenica inferior", txt, side="l",
        source="FJ3514-FJ3520, FMA14747", parent=AO)
    SP, SV, TA = "Superior phrenic arteries", "Right superior phrenic vein", "Thoracic aorta"
    txt = "Piccoli rami dell'ultimo tratto dell'aorta toracica che si distribuiscono alla parte posteriore della faccia superiore del diaframma."
    def lay(cs):
        """Source branches that float above the dome, laid on it."""
        out = []
        for c in cs:
            c = dense(c, 4.0)
            for k in range(len(c)):
                p, n, d = dome(c[k, :3], 1)
                c[k, :3] = p + n * s * (c[k, 3] + .3)
            c[:, :3] = smooth_line(c[:, :3], 1)
            if out:
                j = min(out, key=lambda q: min(np.linalg.norm(on(q, c[h, :3]) - c[h, :3]) for h in (0, -1)))
                h = 0 if np.linalg.norm(on(j, c[0, :3]) - c[0, :3]) < np.linalg.norm(on(j, c[-1, :3]) - c[-1, :3]) else -1
                if np.linalg.norm(on(j, c[h, :3]) - c[h, :3]) < 9:
                    c[h, :3] = on(j, c[h, :3])
            out.append(c)
        return out
    sp = lay(lines(SP))
    far = sp[0][sp[0][:, 0] < -44]  # the source starts at the vena cava, in mid-air
    st = thread([on(TA, (11, 16, 1238)), (3, 14, 1231), (-6, 12, 1235), (-14, 9, 1240), (-23, 5, 1247), far[0, :3]], [1.0, 1.0, .95, .95, .9, far[0, 3]],
                [D, "Inferior vena cava (abdominal part)", "Inferior vena cava (thoracic part)", "Oesophagus", "Azygos vein", "Inferior lobe of right lung", "Vertebra T10", "Vertebra T9"],
                gap=.2, pad=12, stay=[D])
    sp[0] = np.vstack([st, far[1:]])
    sp[1][0, :3] = on(sp[0], sp[1][0, :3])  # second branch: its start follows the new stem
    add(SV, tree(*lay(lines(SV))), SV, "Vena frenica superiore destra", "Vena phrenica superior dextra",
        "Raccoglie il sangue della faccia superiore della cupola destra del diaframma e sbocca nella vena azygos o in una vena intercostale posteriore.",
        replaces=[SV], source="za", region="Torace", **({"parent": R.by[SV]["parent"]} if R.by[SV].get("parent") else {}))
    add(SP, tree(*sp), SP, "Arterie freniche superiori", "Arteriae phrenicae superiores", txt, side="r", replaces=[SP], source="za", region="Torace", parent=TA)

    def over(cs, start, y0):
        """Right-hand branches moved to the left dome of the diaphragm."""
        out = []
        for i, c in enumerate(cs):
            c = flip(dense(c, 4.0))
            for k in range(len(c)):
                p, n, d = dome(c[k, :3], 1)
                c[k, :3] = p + n * s * (c[k, 3] + .3)
            c[1:-1, :3] = (c[:-2, :3] + 2 * c[1:-1, :3] + c[2:, :3]) / 4
            if i:
                j = min(out, key=lambda q: min(np.linalg.norm(on(q, c[0, :3]) - c[0, :3]), np.linalg.norm(on(q, c[-1, :3]) - c[-1, :3])))
                e = 0 if np.linalg.norm(on(j, c[0, :3]) - c[0, :3]) < np.linalg.norm(on(j, c[-1, :3]) - c[-1, :3]) else -1
                c[e, :3] = on(j, c[e, :3])
            elif y0:
                c = np.vstack([[[*start, c[0, 3]]], c[2:]])
                c = dense(c, 3.0)
                c[:24, :3] = smooth_line(c[:24, :3], 30)
            else:
                c = np.vstack([c[:-2], [[*start, c[-1, 3]]]])
                c = dense(c, 3.0)
                c[-14:, :3] = smooth_line(c[-14:, :3], 8)
            out.append(c)
        return out
    add(SP, tree(*over(lines(SP), on(TA, (18, 10, 1236)), True)), SP, "Arterie freniche superiori", "Arteriae phrenicae superiores", txt, side="l", source="za", region="Torace", parent=TA)
    v = [np.c_[c[:, :3], c[:, 3]] for c in lines(SV)]
    k = np.flatnonzero(np.diff(v[0][:, 0]) > 0)[-1]
    v[0] = v[0][:k + 2]
    hz = on("Hemi-azygos vein", (18, 42, 1236))
    v = over(v, hz, False)
    lo_ = ["Inferior lobe of left lung", D, TA, "Oesophagus", "Vertebra T10", "Vertebra T11", "Vertebra T9"]
    k = [i for i, q in enumerate(v[0]) if np.linalg.norm(q[:3] - hz) > 38][-1]  # between lung and diaphragm to the vein
    print("left superior phrenic vein leaves the dome at", v[0][k, :3].round())
    v[0] = np.vstack([v[0][:k], thread([v[0][k, :3], v[0][(k + len(v[0])) // 2, :3], hz], [v[0][k, 3], v[0][k, 3], v[0][-1, 3]], lo_, gap=.1, step=1.3, pad=18, pull=.01, stay=[D])])
    add("Left superior phrenic vein", tree(*v), SV, "Vena frenica superiore sinistra", "Vena phrenica superior sinistra",
        "Raccoglie il sangue della faccia superiore della cupola sinistra del diaframma e sbocca nel sistema della vena emiazygos.", source="za", region="Torace", parent="Hemi-azygos vein")
    w = []
    for fj in ("FJ3447", "FJ3448", "FJ3449", "FJ3450", "FJ3451", "FJ3452"):
        w += [q for q in skeleton(*bpm(fj, F)) if q[:, 0].max() > 12]
    first = max(w, key=len)
    seq = [ordered(first, on("Inferior vena cava (abdominal part)", (-10, -20, 1230)))]
    print("inferior phrenic vein from", seq[0][0, :3].round(1), "to", seq[0][-1, :3].round(1))
    rest = [q for q in w if q is not first]
    while rest:
        d = [min((np.linalg.norm(on(c, q[e, :3]) - q[e, :3]), e) for c in seq for e in (0, -1)) for q in rest]
        k = min(range(len(rest)), key=lambda i: d[i][0])
        q = rest.pop(k)
        if d[k][0] < 12:
            seq.append(q if d[k][1] == 0 else q[::-1])
        else:
            print("   piece left out, gap %.1f" % d[k][0])
    st = A([-11, -14.5, 1239.0])
    add("Inferior phrenic vein", tree(*under(seq, 1.3, .5, st, .6), step=3), SV, "Vena frenica inferiore", "Vena phrenica inferior",
        "Accompagna l'arteria omonima sotto la cupola sinistra del diaframma. Si apre nella vena cava inferiore, nella vena surrenale sinistra o nella vena renale sinistra.",
        side="l", source="FJ3447-FJ3452, FMA68068", parent="Inferior vena cava (abdominal part)", region="Addome")


    # Right side: beside the artery under the right dome.
    ip = [dense(c, 3.0) for i, c in enumerate(lines(IP)) if i == 0 or c[:, 2].mean() > 1215]
    for c in ip:
        for k in range(len(c)):
            if c[k, 2] > 1200:
                p, n, d = dome(c[k, :3], -1)
                c[k, :3] = p - n * c[k, 3] if d < 16 else c[k, :3]
    vs = []
    for i, c in enumerate(ip):
        if i == 0:
            c = c[(c[:, 2] > 1244) | (np.arange(len(c)) > len(c) // 2)]
        c = side(c, 2.7, (.2, .9, 0) if i == 0 else (1, .5, 0))
        c[:, 3] = np.linspace(1.2 if i == 0 else .7, .45, len(c))
        for k in range(len(c)):
            p, n, d = dome(c[k, :3], -1)
            if d < 12 and c[k, 2] > 1180:
                c[k, :3] = p - n * s * (c[k, 3] + .7)
        c[:, :3] = smooth_line(c[:, :3], 2)
        if i == 0:
            o = A([-14, -12, 1239.0])
            c = np.vstack([thread([o, (-24, -4, 1243), c[0, :3]], [1.3, 1.3, 1.2], [D], gap=.2, pad=10), c[1:]])
        else:
            j = min(vs, key=lambda q: np.linalg.norm(on(q, c[0, :3]) - c[0, :3]))
            c = np.vstack([[[*on(j, c[0, :3]), c[0, 3]]], c])
        vs.append(c)
    add("Inferior phrenic vein", tree(*vs, step=3), SV, "Vena frenica inferiore", "Vena phrenica inferior",
        "Accompagna l'arteria omonima sotto la cupola destra del diaframma e sbocca nella vena cava inferiore, subito sotto il foro della vena cava.",
        side="r", source="own", parent="Inferior vena cava (abdominal part)", region="Addome")


def front_back(c, y=-40.0):
    """Splits a vessel of an intercostal space at the front axillary line."""
    d = dense(c, 2.0)
    if np.linalg.norm(d[0, :2] - A([0, 20])) > np.linalg.norm(d[-1, :2] - A([0, 20])):
        d = d[::-1]  # from the spine forwards
    k = np.abs(d[:, 0]).argmax()
    i = np.flatnonzero((d[:, 1] < y) & (np.arange(len(d)) > min(k, len(d) - 3)))
    if not len(i) or len(d) - i[0] < 12:
        return d[::3], None
    return np.vstack([d[:i[0] + 1:3], d[i[0]:i[0] + 1]]), np.vstack([d[i[0]::3], d[-1:]])[::-1]


_CHEST = {}


def chest(s):
    """Internal thoracic vessels of side `s`, brought from inside the sternum
    (where the source has them) to the back of the costal cartilages, about a
    centimetre beside its edge. {name: branches}"""
    if s in _CHEST:
        return _CHEST[s]
    x = 1 if s == "l" else -1
    W = surf([n % s for n in ["Costal cartilage of %s rib.%%s" % k for k in ("first", "second", "third", "fourth", "fifth", "sixth", "seventh")]] + ["Internal intercostal muscles." + s])

    def back(px, z):
        """y just behind the cartilages (their rearmost point nearby)."""
        h = [W.b.ray_cast(Vector((x * (px + a), -30, z + b)), Vector((0, -1, 0)))[0] for a in (-2, 0, 2) for b in (-6, -3, 0, 3, 6)]
        h = [q[1] for q in h if q is not None]
        return max(h) if h else np.nan
    zs = np.arange(1346, 1238, -4.0)

    def run(px, r, head):
        y = A([back(px, z) for z in zs])
        ok = np.isfinite(y)
        y = smooth_row(np.interp(-zs, -zs[ok], y[ok]), 6) + r + .7
        c = np.vstack([A(head, float), np.c_[np.full(len(zs), x * px), y, zs]])
        return c
    IT, IV = line("Internal thoracic artery." + s), lines("Internal thoracic veins." + s)[0]
    up = IT[IT[:, 2] > 1392]
    a = run(32.0, 1.15, np.vstack([up[:, :3], [(x * 28.5, -39, 1379), (x * 30, -55, 1363)]]))
    a = np.c_[smooth_line(a, 3), np.r_[up[:, 3], np.full(len(a) - len(up), 1.15)]]
    uv = IV[IV[:, 2] > 1396][::-1]
    v = run(28.0, 1.35, np.vstack([uv[:, :3], [(x * 25, -39, 1378), (x * 26.5, -55, 1363)]]))
    v = np.c_[smooth_line(v, 3), np.r_[uv[:, 3], np.linspace(1.6, 1.3, len(v) - len(uv))]]
    for c in (a, v):  # in front of the lung, not in it
        for n in ("Superior lobe of %s lung", "Middle lobe of %s lung", "Inferior lobe of %s lung"):
            n %= "left" if s == "l" else "right"
            if n in R.by:
                for _ in range(8):
                    for q in c:
                        if 1240 < q[2] < 1425:
                            p, m, d = now(n).near(q[:3])
                            if depth(now(n), q[:3]) < q[3]:
                                q[:3] = p + m * q[3]
                    c[1:-1, :3] = (c[:-2, :3] + 2 * c[1:-1, :3] + c[2:, :3]) / 4
    out = {"a": a, "v": v}
    for k, name, e, i in (("ma", "Musculophrenic artery", a, 0), ("ea", "Superior epigastric artery", a, 1), ("mv", "Musculophrenic veins", v, 0), ("ev", "Superior epigastric veins", v, 0)):
        c = lines("%s.%s" % (name, s))[i]
        c = c if c[0, 2] > c[-1, 2] else c[::-1]
        low = 1198 if k[0] == "m" else 1178
        c = c[c[:, 2] < low]
        q, z0 = e[-1, :3], c[0, :3]
        mid = [(q * (1 - t) + z0 * t) + A([0, -1.5 if k[0] == "m" else 0, 0]) for t in (.33, .67)]
        c = np.vstack([np.c_[A([q, *mid]), np.linspace(e[-1, 3], c[0, 3], 3)], c])
        c[:, :3] = smooth_line(c[:, :3], 2)
        out[k] = [c] + [b for j, b in enumerate(lines("%s.%s" % (name, s))) if j != i]
    _CHEST[s] = out
    return out


def tip(c, *trunks):
    """Lets a branch start on the nearest of the vessels `trunks`."""
    x = max(np.abs(q[:, 0]).max() if len(q) < 3 else abs(on(q, c[0, :3])[0]) for q in trunks[:1])
    d = c[np.abs(c[:, 0]) > x + 1.5] if abs(c[0, 0]) < x else c
    d = d if len(d) > 2 else c[-3:]
    e = min((on(t, d[0, :3]) for t in trunks), key=lambda q: np.linalg.norm(q - d[0, :3]))
    return np.vstack([[[*e, d[0, 3]]], d]) if np.linalg.norm(e - d[0, :3]) > .8 else d


@section
def intercostal():
    za = dict(source="za", region="Torace")
    for s in "lr":
        T = chest(s)
        par = lambda n: R.by[n].get("parent")  # noqa: E731
        n = "Internal thoracic artery." + s
        add(n[:-2], tree(T["a"]), n, "Arteria toracica interna", "Arteria thoracica interna",
            "Ramo dell'arteria succlavia che scende dietro le cartilagini costali, circa un centimetro a lato dello sterno. Dà i rami intercostali anteriori e al sesto spazio si divide "
            "in arteria muscolofrenica ed epigastrica superiore. È molto usata per i bypass coronarici.", side=s, replaces=[n], parent=par(n), **za)
        n = "Internal thoracic veins." + s
        add(n[:-2], tree(T["v"]), n, "Vene toraciche interne", "Venae thoracicae internae",
            "Accompagnano l'arteria toracica interna sul suo lato mediale, dietro le cartilagini costali, e sboccano nella vena brachiocefalica. Ricevono le vene intercostali anteriori.",
            side=s, replaces=[n], parent=par(n), **za)
        n = "Musculophrenic artery." + s
        add(n[:-2], tree(*T["ma"]), n, "Arteria muscolofrenica", "Arteria musculophrenica",
            "Ramo terminale laterale dell'arteria toracica interna. Segue l'arcata costale lungo l'inserzione del diaframma e dà rami agli ultimi spazi intercostali.",
            side=s, replaces=[n], parent="Internal thoracic artery." + s, **za)
        n = "Superior epigastric artery." + s
        add(n[:-2], tree(*T["ea"]), n, "Arteria epigastrica superiore", "Arteria epigastrica superior",
            "Ramo terminale mediale dell'arteria toracica interna. Entra nella guaina del muscolo retto dell'addome, scende dietro il muscolo e si unisce all'arteria epigastrica inferiore.",
            side=s, replaces=[n], parent="Internal thoracic artery." + s, source="za")
        n = "Musculophrenic veins." + s
        add(n[:-2], tree(*T["mv"]), n, "Vene muscolofreniche", "Venae musculophrenicae",
            "Accompagnano l'arteria muscolofrenica lungo l'arcata costale e sboccano nelle vene toraciche interne.", side=s, replaces=[n], parent="Internal thoracic veins." + s, **za)
        n = "Superior epigastric veins." + s
        add(n[:-2], tree(*T["ev"]), n, "Vene epigastriche superiori", "Venae epigastricae superiores",
            "Salgono dietro il muscolo retto dell'addome con l'arteria omonima e continuano nelle vene toraciche interne.", side=s, replaces=[n], parent="Internal thoracic veins." + s, source="za")
    for s, x in (("l", 1), ("r", -1)):
        PA, IT, IV = "Posterior intercostal arteries." + s, "Internal thoracic artery." + s, "Internal thoracic veins." + s
        parts = [front_back(c) for c in lines(PA)]
        add(PA[:-2], tree(*[b for b, _ in parts], sides=8, step=5), PA, "Arterie intercostali posteriori", "Arteriae intercostales posteriores",
            "Rami dell'aorta toracica per gli spazi intercostali dal terzo all'undicesimo. Corrono nel solco sotto la costa, fra la vena in alto e il nervo in basso, "
            "e si uniscono in avanti ai rami intercostali anteriori.", side=s, replaces=[PA], parent="Thoracic aorta", **za)
        add("Anterior intercostal branches of internal thoracic artery", tree(*[tip(f, chest(s)["a"], chest(s)["ma"][0]) for _, f in parts if f is not None], sides=8, step=5), PA,
            "Rami intercostali anteriori dell'arteria toracica interna", "Rami intercostales anteriores arteriae thoracicae internae",
            "Rami dell'arteria toracica interna, e più in basso della muscolofrenica, che percorrono la parte anteriore degli spazi intercostali e si uniscono alle arterie intercostali posteriori.",
            side=s, parent=IT, **za)
    # Veins: the source keeps all the spaces in the two "superior intercostal veins".
    LV, RV, AH, AZ = "Left superior intercostal vein", "Right superior intercostal vein", "Accessory hemi-azygos vein", "Azygos vein"
    L, Q = lines(LV), lines(RV)
    ah = line(AH)
    top = A([13, 48, 1363.0])
    end = ah[0] if ah[0, 2] > ah[-1, 2] else ah[-1]
    trunk = thread([top, (24, 40, 1376), (33, 24, 1384), (34.5, 6, 1391), (33.5, -8, 1397), (27, -17, 1402), on("Left brachiocephalic vein", (22, -21, 1406))],
                   np.linspace(1.5, 1.9, 7), ["Aortic arch", "Thoracic aorta", "Left subclavian artery", "Left common carotid artery", "Superior lobe of left lung", "Vertebra T4", "Vertebra T5", "Vertebra T3"],
                   gap=.3, step=1.4, pad=12)
    add(AH, tree(sect(ah, None, top)), AH, "Vena emiazygos accessoria", "Vena hemiazygos accessoria",
        "Scende a sinistra della colonna vertebrale e raccoglie le vene intercostali posteriori sinistre dal quarto o quinto spazio all'ottavo. Attraversa la colonna e sbocca nella vena azygos.",
        replaces=[AH], parent=AZ, **za)
    res = {}
    for s, src in (("l", L), ("r", Q)):
        back, front = [], []
        for i, c in enumerate(src):
            if i == 9 or i == 10:  # first and second space in one loop
                d = dense(c, 2.0)
                k = d[:, 2].argmax()
                for h in (d[:k + 1][::-1], d[k:]):
                    j = np.flatnonzero(h[:, 1] < -35)
                    b = h[:j[0] + 1:3] if len(j) else h[::3]
                    back.append((2, b))
                    if len(j):
                        front.append(np.vstack([h[j[0]::3], h[-1:]])[::-1])
                continue
            b, f = front_back(c)
            back.append((i + 3, b))
            if f is not None:
                front.append(f)
        res[s] = back, front
    add(LV, tree(trunk), LV, "Vena intercostale superiore sinistra", "Vena intercostalis superior sinistra",
        "Riceve le vene intercostali posteriori sinistre del secondo e terzo spazio, passa in avanti sul lato sinistro dell'arco dell'aorta e sbocca nella vena brachiocefalica sinistra. Comunica con la vena emiazygos accessoria.",
        replaces=[LV], parent="Left brachiocephalic vein", **za)
    ap = max((b for n, b in res["r"][0] if n == 2), key=lambda b: b[0, 2])[0, :3]
    rt = route([ap, (-27, 32, 1410), (-14, 33, 1390), (-10, 34, 1368), on(AZ, (-11, 34, 1342))], [1.0, 1.2, 1.5, 1.7, 1.7], stiff=.5)
    add(RV, tree(rt), RV, "Vena intercostale superiore destra", "Vena intercostalis superior dextra",
        "Tronco breve che riunisce le vene intercostali posteriori destre del secondo, terzo e quarto spazio e scende nell'arco della vena azygos.", replaces=[RV], source="own", region="Torace", parent=AZ)
    for s, x in (("l", 1), ("r", -1)):
        back, front = res[s]
        bs, link = [], None
        for n, b in back:
            if n == 2:
                e = on(rt, b[0, :3]) if s == "r" else on(trunk, (22, 38, 1376))
                if s == "l":
                    q = b[0, :3]
                    if link is None:
                        link = np.c_[spline(A([e, e + A([5, 1, 14]), (e + q) / 2 + A([1, 4, 8]), q]), 9), np.linspace(1.2, 1, 9)]
                        bs.append(link)
            else:
                tgt = (rt if n in (3, 4) else line(AZ)) if s == "r" else (trunk if n == 3 else np.vstack([sect(ah, None, top)]) if n < 9 else line("Hemi-azygos vein"))
                keep = np.abs(b[:, 0]) > 15
                keep &= np.sign(b[:, 0]) == x
                k = np.flatnonzero(keep)[0]
                b = b[k:]
                e = on(tgt, b[0, :3])
                b = np.vstack([[[*e, 1.0]], b]) if np.linalg.norm(e - b[0, :3]) > 1.5 else b
            bs.append(b)
        add("Posterior intercostal veins", tree(*bs, least=.45, sides=8, step=5), LV, "Vene intercostali posteriori", "Venae intercostales posteriores",
            "Corrono nel solco sotto ciascuna costa, sopra l'arteria e il nervo. A destra sboccano nella vena azygos; a sinistra nelle vene emiazygos accessoria ed emiazygos. "
            "Quelle dei primi spazi raggiungono la vena intercostale superiore e la vena brachiocefalica.", side=s, parent=AZ if s == "r" else "Hemi-azygos vein", **za)
        add("Anterior intercostal veins", tree(*[tip(f, chest(s)["v"], chest(s)["mv"][0]) for f in front], least=.45, sides=8, step=5), LV, "Vene intercostali anteriori", "Venae intercostales anteriores",
            "Accompagnano i rami intercostali anteriori e sboccano nelle vene toraciche interne e muscolofreniche.", side=s, parent="Internal thoracic veins." + s, **za)


@section
def mediastinum():
    F = fit("trachea")
    TA, BI = "Thoracic aorta", "Left brachiocephalic vein"
    br, eso = [], []
    for fj, out, r in (("FJ1933", br, .75), ("FJ3431", eso, .55)):
        v, f = bpm(fj, F)
        w = skeleton(v, f, step=2.5)
        for c in w:
            print(fj, len(c), c[0, :3].round().tolist(), c[-1, :3].round().tolist(), "to aorta %.1f %.1f" % tuple(np.linalg.norm(on(TA, c[i, :3]) - c[i, :3]) for i in (0, -1)))
        m = w[0]
        d = [np.linalg.norm(on(TA, m[i, :3]) - m[i, :3]) for i in (0, -1)]
        m = m if d[0] <= d[1] else m[::-1]
        out.append(np.vstack([[[*on(TA, m[0, :3]), r]], taper(m, r, r * .7)]))
        for q in w[1:]:
            e = [np.linalg.norm(on(m, q[i, :3]) - q[i, :3]) for i in (0, -1)]
            q = q if e[0] <= e[1] else q[::-1]
            out.append(np.vstack([[[*on(m, q[0, :3]), r * .8]], taper(q[1:], r * .8, r * .5)]))
    for z, p in ((1352, [(27, 20, 1350), (36, 15, 1341), (47, 13, 1332), (55, 12, 1326)]), (1328, [(29, 22, 1328), (38, 18, 1326), (48, 16, 1318)])):
        br.append(taper(route([on(TA, (20, 36, z))] + p, .7), .75, .4))
    add("Bronchial branches of thoracic aorta", tree(*br), TA, "Rami bronchiali dell'aorta toracica", "Rami bronchiales aortae thoracicae",
        "Due o tre arterie sottili che seguono la faccia posteriore dei bronchi principali ed entrano nell'ilo dei polmoni. Portano il sangue nutritivo a bronchi, pleura viscerale e linfonodi.",
        source="FJ1933, FMA68109", parent=TA, region="Torace")
    add("Oesophageal branches of thoracic aorta", tree(*eso), TA, "Rami esofagei dell'aorta toracica", "Rami oesophageales aortae thoracicae",
        "Quattro o cinque rametti della faccia anteriore dell'aorta toracica che formano una rete lungo l'esofago.", source="FJ3431, FMA71537", parent=TA, region="Torace")
    for s in "lr":  # with the phrenic nerve, between pleura and pericardium
        IT = "Internal thoracic artery." + s
        x = 1 if s == "l" else -1
        nv = now("Phrenic nerve." + s)
        g = []
        for z in np.arange(1398, 1254, -4.0):
            q = nv.v[(np.abs(nv.v[:, 2] - z) < 3) & (nv.v[:, 0] * x > 12)]
            if len(q) and np.ptp(q[:, 0]) < 12:
                g.append(q.mean(0))
        g = side(np.c_[smooth_line(A(g), 2), np.ones(len(g))], 1.9, (0, -1, 0))[:, :3]
        lungs = ["Superior lobe of left lung", "Inferior lobe of left lung"] if x > 0 else ["Superior lobe of right lung", "Middle lobe of right lung", "Inferior lobe of right lung"]
        a = on(chest(s)["a"], (x * 29, -20, 1398))
        c = thread([a] + list(g), np.linspace(.6, .45, len(g) + 1), lungs + ["Fibrous pericardium", "Right brachiocephalic vein", "Left brachiocephalic vein", "Superior vena cava", nv], gap=.1, step=1.3, pad=7, pull=.4)
        pc = now("Fibrous pericardium")  # on its outer face: the shell is hollow
        w_ = np.einsum("ij,ij->i", np.cross(pc.v[pc.f[:, 1]] - pc.v[pc.f[:, 0]], pc.v[pc.f[:, 2]] - pc.v[pc.f[:, 0]]), pc.v[pc.f].mean(1) - A([20, -20, 1300])) > 0
        v_, f_, pc = pc.v, pc.f[w_], Surf.__new__(Surf)  # an open sheet: Surf() would guess its side wrongly
        pc.v, pc.f, pc.b = v_, f_, BVHTree.FromPolygons(v_.tolist(), f_.tolist())
        for _ in range(12):
            c[2:-1, :3] = smooth_line(c[1:, :3], 1)[1:-1]
            for i in range(2, len(c)):
                for s_, gap_ in ((nv, .25), (pc, .1)):
                    q, m, d = s_.near(c[i, :3])
                    h = d if m @ (c[i, :3] - q) > 0 else -d
                    if h < c[i, 3] + gap_ and d < 6:
                        c[i, :3] = q + m * (c[i, 3] + gap_)
        add("Pericardiacophrenic artery", tree(c), IT, "Arteria pericardiofrenica", "Arteria pericardiacophrenica",
            "Sottile ramo dell'arteria toracica interna che scende con il nervo frenico fra pleura mediastinica e pericardio fino al diaframma. Irrora anche pleura e pericardio.",
            side=s, parent=IT, region="Torace")
    T = ["Thyroid gland", "Trachea", "Brachiocephalic trunk"]
    ll = route([(9, -20, 1457), (7, -24, 1446), (6, -26, 1428), (7, -27, 1412), on(BI, (6, -27, 1396))], [1.0, 1.2, 1.3, 1.4, 1.5], clear=T, gap=.5)
    rr = route([(-9, -20, 1457), (-8, -24, 1446), (-9, -27, 1428), (-13, -27, 1408), on("Right brachiocephalic vein", (-17, -21, 1387))], [1.0, 1.2, 1.3, 1.4, 1.5], clear=T, gap=.5)
    x = [route([ll[i, :3], (ll[i, :3] + rr[j, :3]) / 2 + A([0, -.8, 0]), rr[j, :3]], [.6, .55, .6], clear=T, gap=.4) for i, j in ((3, 5), (6, 7), (9, 11))]
    add("Inferior thyroid veins", tree(ll, rr, *x), BI, "Vene tiroidee inferiori", "Venae thyroideae inferiores",
        "Escono dal margine inferiore della tiroide, scendono davanti alla trachea collegate da un plesso e sboccano nelle vene brachiocefaliche. Vanno evitate nella tracheotomia.",
        region="Collo", parent=BI)
    for s, x in (("l", 1), ("r", -1)):
        J, C = "Internal jugular vein." + s, ("Left" if s == "l" else "Right") + " common carotid artery"
        c = route([(x * 18, -10, 1470), (x * 23, -17, 1469), (x * 27, -20, 1467), on(J, (x * 30, -14, 1464))], [.7, .9, 1, 1], clear=[C], gap=.4, ends=(True, True))
        add("Middle thyroid vein", tree(c), "Superior thyroid vein." + s, "Vena tiroidea media", "Vena thyroidea media",
            "Vena breve e incostante che dal margine laterale della tiroide passa davanti all'arteria carotide comune e sbocca nella vena giugulare interna.", side=s, parent=J)


# ------------------------------------------------------------------ head and neck

def grid(G, cols, rows):
    """Point of a net of points G (rows, cols, 3) at fractional indices."""
    n, m = G.shape[:2]
    r, c = np.clip(rows, 0, n - 1), np.clip(cols, 0, m - 1)
    i, j = np.minimum(r.astype(int), n - 2), np.minimum(c.astype(int), m - 2)
    a, b = (r - i)[:, None], (c - j)[:, None]
    return (G[i, j] * (1 - a) + G[i + 1, j] * a) * (1 - b) + (G[i, j + 1] * (1 - a) + G[i + 1, j + 1] * a) * b


def web(G, r, wave=3.0, seed=0, jitter=.6, each=6):
    """Venous plexus: strands that wander along the rows of G and meet their
    neighbours again and again, so that together they form a net."""
    g = np.random.default_rng(seed)
    n, m = G.shape[:2]
    out = []
    for k in range(m - 1):
        for flip_ in (0, 1):
            t = np.linspace(0, n - 1, (n - 1) * each // 2 + 1)
            s = .5 - .5 * np.cos(np.pi * t / wave)
            c = k + (1 - s if flip_ else s)
            p = grid(G, c, t)
            w = np.sin(np.linspace(0, g.uniform(6, 14), len(t)) + g.uniform(0, 6))[:, None]
            p[1:-1] += (w * unit(g.normal(0, 1, 3)) * jitter)[1:-1]
            q = r * g.uniform(.75, 1.15) * (1 + .18 * np.sin(np.linspace(0, g.uniform(8, 20), len(t)) + g.uniform(0, 6)))
            out.append(np.c_[p, q])
    return out


CORTEX = r"(.*gyr(us|i)\b.*|Superior parietal lobule|(Pre)?[Cc]uneus|Occipital pole|Insula.*)\.l"


def cortex():
    names = [n for n, o in R.by.items() if re.fullmatch(CORTEX, n) and o["kind"] == "mesh"]
    return surf(names)


@section
def headneck():
    E, FA, J = "External carotid artery.l", "Facial artery.l", "Internal jugular vein.l"
    both = dict(both_sides=True)
    a = route([on(E, (32, -2, 1500)), (30, -10, 1506), (25, -18, 1510), (19, -26, 1509), (12, -34, 1509), (7.5, -44, 1511), (6, -55, 1515), (5, -66, 1522), (4, -74, 1531)],
              [1.5, 1.4, 1.3, 1.3, 1.2, 1.1, .9, .8, .6], clear=["Hyoid bone"], gap=.5, stiff=.4)
    a = rough(a, .5, 11, 3)
    sub = route([a[len(a) // 2, :3], (10, -52, 1509.5), (11, -60, 1508), (8, -69, 1510)], [.8, .8, .7, .4], stiff=.4)
    d1 = route([on(a, (10, -39, 1510)), (9, -34, 1520), (8, -29, 1530)], [.55, .5, .35])
    d2 = route([on(a, (13, -33, 1509)), (12, -28, 1515), (10, -25, 1522)], [.5, .45, .3])
    sh = route([on(a, (20, -25, 1509)), (15, -34, 1507), (7, -41, 1507)], [.45, .4, .3], clear=["Hyoid bone"], gap=.4)
    add("Lingual artery", tree(a, sub, d1, d2, sh), FA, "Arteria linguale", "Arteria lingualis",
        "Nasce dalla parte anteriore della carotide esterna all'altezza del grande corno dell'osso ioide. Passa in profondità al muscolo ioglosso e, come arteria profonda della lingua, "
        "arriva alla punta; dà i rami dorsali della lingua e l'arteria sottolinguale.", parent=E, region="Collo", **both)
    T = "Thyroid gland"
    top = surf(T).near((21, -6, 1492))[0]
    print("upper pole of the thyroid", top.round(1))
    m = route([on(E, (31, -1, 1491)), (29, -9, 1495), (27, -14, 1492), (24, -13, 1486), top + A([1, 0, .8])], [1.2, 1.2, 1.15, 1.1, .9], clear=["Thyroid cartilage", T], gap=.4, stiff=.4)
    p = m[-1, :3]
    q = [surf(T).near(x)[0] for x in ((21, -14, 1481), (18, -22, 1473), (12, -32, 1464), (3, -40, 1462), (24, 6, 1482), (24, 8, 1472), (20, 8, 1462))]
    f = route([p] + q[:4], np.linspace(.75, .35, 5), hug=T, lift=.6, ends=(True, False))
    b = route([p] + q[4:], np.linspace(.65, .35, 4), hug=T, lift=.5, ends=(True, False))
    add("Superior thyroid artery", tree(m, f, b), FA, "Arteria tiroidea superiore", "Arteria thyroidea superior",
        "Primo ramo anteriore della carotide esterna. Forma un arco verso il basso, raggiunge il polo superiore della tiroide e si divide in un ramo anteriore e uno posteriore.",
        parent=E, region="Collo", **both)
    l = route([on(m, (28, -12, 1494)), (22, -17, 1495), (17, -19, 1494), (11, -20, 1491)], [.6, .6, .55, .4], clear=["Hyoid bone"], gap=.4)
    add("Superior laryngeal artery", tree(l), FA, "Arteria laringea superiore", "Arteria laryngea superior",
        "Ramo della tiroidea superiore: perfora la membrana tiroioidea insieme al ramo interno del nervo laringeo superiore e irrora la mucosa della parte alta della laringe.",
        parent="Superior thyroid artery.l", region="Collo", **both)
    V = "Posterior auricular vein.l"
    v = line(V)[::-1]
    v = side(sect(v, (60, 13, 1569), None), 1.5, (.6, .8, 0))
    a = route([on(E, (42, -4, 1547)), (47, 3, 1551), (52, 9, 1556), (57, 14, 1564), v[0, :3]], .8, clear=["Temporal bone.l"], gap=.4, stiff=.4)
    a = np.vstack([a[:-1], taper(v, .75, .3)])
    o = route([on(a, (66, 24, 1582)), (67, 34, 1590), (66, 46, 1599), (63, 56, 1607)], [.6, .55, .45, .3], clear=["Temporal bone.l", "Occipital bone", "Parietal bone.l"], gap=1.0)
    add("Posterior auricular artery", tree(a, o), "Occipital artery.l", "Arteria auricolare posteriore", "Arteria auricularis posterior",
        "Nasce dalla parte posteriore della carotide esterna sopra il muscolo digastrico e sale fra il padiglione auricolare e il processo mastoideo. "
        "Irrora il padiglione, la mastoide e il cuoio capelluto dietro l'orecchio.", parent=E, **both)
    # Pterygoid plexus on the outer face of the lateral pterygoid muscle.
    LP = surf(["Inferior head of lateral pterygoid muscle.l", "Superior head of lateral pterygoid muscle.l"])
    G = np.zeros((7, 5, 3))
    for i, y in enumerate(np.linspace(-30, -11, 7)):
        for j, z in enumerate(np.linspace(1559, 1580, 5)):
            h, n, _ = LP.near((52, y, z))
            G[i, j] = A([max(h[0], 30) + 1.6, y + .3 * (h[1] - y), z + .3 * (h[2] - z)])
    MV = "Maxillary veins.l"
    dr = [route([G[6, j], (G[6, j] + e) / 2 + A([1, 1, 0]), e], [.8, .8, .8]) for j, e in ((0, on(MV, (41, -8, 1552))), (2, on(MV, (43, -6, 1554))))]
    fr = [route([G[0, 1], on(MV, (30, -36, 1549))], .7)]
    em = [route([G[4, 4], (27, -13, 1582), (20, -11, 1585), (15, -12, 1591)], [.6, .5, .5, .5])]
    add("Pterygoid venous plexus", tree(*web(G, .72, 2.0, 4), *dr, *fr, *em, sides=8), MV, "Plesso venoso pterigoideo", "Plexus venosus pterygoideus",
        "Rete di vene attorno al muscolo pterigoideo laterale e all'arteria mascellare. Si scarica nelle vene mascellari e comunica con il seno cavernoso e con la vena facciale: "
        "per questa via un'infezione del viso può estendersi all'interno del cranio.", parent=MV, **both)
    OA, AA, CR = "Ophthalmic artery.l", "Angular artery.l", "Central retinal artery.l"
    a = route([line(OA)[-1, :3], (12, -64, 1601), (11, -74, 1600), (11, -80, 1595), on(AA, (10, -82, 1588))], [.45, .45, .42, .4, .35], clear=["Frontal bone", "Nasal bone.l"], gap=.3)
    add("Dorsal nasal artery", tree(a), AA, "Arteria dorsale del naso", "Arteria dorsalis nasi",
        "Ramo terminale dell'arteria oftalmica: esce dall'orbita sopra il legamento palpebrale mediale e si unisce all'arteria angolare. Collega così la carotide interna con l'esterna.",
        parent=OA, **both)
    # In the optic nerve beside the artery of parts_testa.py, then four branches
    # on the inner face of the retina, away from the fovea.
    EC, NV = A([30.55, -64.04, 1590.69]), unit(A([-3.2, 12.7, 3.4]))
    FO = unit(A([33.6, -54.1, 1590.9]) - EC)
    e1 = unit(FO - NV * (FO @ NV))  # from the disc towards the fovea
    e2 = np.cross(NV, e1)
    e2 = e2 if e2[2] > 0 else -e2

    def on_nerve(d, x, z):
        return EC + NV * d + A([.25 + x, .1, z])
    c = [on("Superior ophthalmic vein.l", (16, -25, 1598)), (17.5, -31, 1595.5), (21, -37.5, 1593.6), on_nerve(22, -.3, -2.3), on_nerve(19.6, -.45, -.7), on_nerve(17, -.45, 0), on_nerve(14, -.4, .1), on_nerve(11, -.3, .1), on_nerve(9.8, -.15, .05)]
    cs = [np.c_[spline(A(c), 36), np.linspace(.3, .17, 36)]]
    for a, w, far in ((62, -34, 78), (128, 0, 62), (-62, 34, 78), (-128, 0, 62)):  # upper and lower, temporal and nasal
        p = [cs[0][-1, :3]]
        for u in np.linspace(.08, 1, 16):
            th, ph = np.radians(far) * u, np.radians(a + w * u + 4 * np.sin(5 * u + a))
            d = NV * np.cos(th) + (e1 * np.cos(ph) + e2 * np.sin(ph)) * np.sin(th)
            g_ = np.arccos(np.clip(d @ FO, -1, 1))
            if g_ < np.radians(11):  # round the fovea
                d = unit(FO * np.cos(np.radians(11)) + unit(d - FO * (d @ FO)) * np.sin(np.radians(11)))
            p.append(EC + d * 9.86)
        cs.append(np.c_[p, np.linspace(.15, .07, len(p))])
        k = 8
        for sg in (-1, 1):  # two twigs
            b = [p[k]]
            for u in np.linspace(.15, 1, 8):
                th, ph = np.radians(far) * (.45 + .5 * u), np.radians(a + w * (.45 + .3 * u) + sg * 26 * u ** .8)
                d = NV * np.cos(th) + (e1 * np.cos(ph) + e2 * np.sin(ph)) * np.sin(th)
                if d @ FO > np.cos(np.radians(11)):
                    break
                b.append(EC + d * 9.88)
            if len(b) > 4:
                cs.append(np.c_[b, np.linspace(.09, .05, len(b))])
    print("central retinal vein: %d branches, angle from the fovea %.1f" % (len(cs) - 1, min(np.degrees(np.arccos(np.clip(unit(q[:, :3] - EC) @ FO, -1, 1))).min() for q in cs[1:])))
    add("Central retinal vein", tree(*cs, sides=8, step=.8), CR, "Vena centrale della retina", "Vena centralis retinae",
        "Raccoglie il sangue della retina, esce dal bulbo nel nervo ottico accanto all'arteria omonima e sbocca nella vena oftalmica superiore o nel seno cavernoso.",
        parent="Superior ophthalmic vein.l", system="Vene", **both)


@section
def brain():
    SS, ST, OS, TS = "Superior sagittal sinus", "Straight sinus", "Occipital sinus", "Transverse sinus.l"
    back = A([0, 45, 0, 0])
    # The source has the straight sinus 45 mm too far forward, inside the brain stem.
    st = line(ST) + back
    conf = A([0, 76.5, 1583.0])
    st = np.vstack([[[*conf, 2.0]], np.c_[st[1:, :3], np.linspace(2.0, 1.5, len(st) - 1)]])
    st = shorten(st, 0, 1)
    add(ST, tree(st), ST, "Seno retto", "Sinus rectus",
        "Corre lungo la linea in cui la falce cerebrale si unisce al tentorio del cervelletto. Riceve la grande vena cerebrale e il seno sagittale inferiore e termina nel confluente dei seni.",
        replaces=[ST], source="za")
    # On the internal occipital crest, down to the rim of the foramen magnum.
    ob, oc = surf("Occipital bone"), [[*conf, 1.0]]
    for z, r in zip((1579, 1576, 1573, 1570, 1567, 1564, 1561.5, 1560), np.linspace(1.0, .6, 8)):
        h = min((ob.b.ray_cast(Vector((x, 40, z)), Vector((0, 1, 0)))[0] for x in (-1.5, 0, 1.5)), key=lambda h: h[1])
        q, m, d = ob.near(A(h))
        m = m if m[1] < 0 else -m
        oc.append([0, h[1] + m[1] * (r + .6), h[2] + m[2] * (r + .6), r])
    oc = A(oc)
    oc[1:, :3] = smooth_line(oc[1:, :3], 1)
    add(OS, tree(oc), OS, "Seno occipitale", "Sinus occipitalis",
        "Piccolo seno nel margine posteriore della falce del cervelletto: dal contorno del foro magno sale fino al confluente dei seni.", replaces=[OS], source="za")
    lo, hi = conf - A([13, 9, 10]), conf + A([13, 8, 11])
    s1 = sect(line(SS), (0, 84, 1592), None)[:, :3]
    fld = blend(3.0, sd_ellipsoid(conf, (5.5, 3.2, 4.2)), sd_tube(np.vstack([s1, conf]), 2.0), sd_tube(A([conf, conf + A([8, .8, 0])]), 1.9),
                sd_tube(A([conf, conf + A([-8, .8, 0])]), 1.9), sd_tube(A([conf, conf + A([0, -6, 4])]), 2.0), sd_tube(A([conf, conf + A([0, -2, -6])]), 1.0))
    add("Confluence of sinuses", isosurface(fld, lo, hi, .7), TS, "Confluente dei seni", "Confluens sinuum",
        "Dilatazione davanti alla protuberanza occipitale interna, dove si incontrano i seni sagittale superiore, retto, occipitale e trasversi. È spesso asimmetrico.")
    CS = "Cavernous sinus.l"
    inn = surf(CS).near((16, -24, 1600))[0]
    c = route([(39, -30, 1615), (33, -30, 1611), (26, -28, 1608), (20, -25, 1605), inn], [.9, 1.2, 1.4, 1.5, 1.5], clear=["Sphenoid bone"], gap=.3, stiff=.4)
    add("Sphenoparietal sinus", tree(c), TS, "Seno sfenoparietale", "Sinus sphenoparietalis",
        "Corre sotto il margine posteriore della piccola ala dello sfenoide e sbocca nella parte anteriore del seno cavernoso. Riceve vene della dura madre e spesso la vena cerebrale media superficiale.",
        both_sides=True)
    C = cortex()

    def top(y, th, lift=.4, x0=5.0):
        a_ = np.radians(th)
        d = A([np.sin(a_), 0, np.cos(a_)])
        best = []
        for dy in (-1.5, 0, 1.5):
            o = A([x0, y + dy, 1628]) + d * 130
            h = C.b.ray_cast(Vector(o), Vector(-d))[0]
            if h is not None:
                best.append(np.linalg.norm(A(h) - A([x0, y + dy, 1628])))
        return A([x0, y, 1628]) + d * ((np.max(best) if best else 40) + lift)

    def out_of(p, lift=.5, x0=5.0):
        """Lifts a point that lies under the cortex back onto it."""
        o = A([x0, p[1], 1628])
        k = np.linalg.norm(p - o)
        d = (p - o) / k
        h = C.b.ray_cast(Vector(o + d * 130), Vector(-d))[0]
        return p if h is None or p[2] < 1632 else o + d * max(k, np.linalg.norm(A(h) - o) + lift)

    def even(p):
        p = dense(np.c_[p, np.ones(len(p))], 2.0)[:, :3]
        for _ in range(4):
            p[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
            p[2:-1] = [out_of(q) for q in p[2:-1]]
        p[1:-1] = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        return p
    g = np.random.default_rng(11)
    cs = []
    for y, th in ((-70, 45), (-58, 52), (-44, 58), (-30, 62), (-15, 60), (0, 58), (14, 55), (46, 50), (60, 52), (74, 50)):
        dy = 0 if y < -35 else 6 + max(0, y) * .22
        n = 13
        t = np.linspace(0, 1, n)
        yy = y - dy * (1 - t) ** 1.5 + 2.2 * np.sin(t * g.uniform(5, 8) + g.uniform(0, 6)) * t
        w = [on(SS, (0, y - dy - 2, 1628 + 70 * np.cos((y - 10) / 80)))]
        w += [top(b, a_) for b, a_ in zip(yy[1:], np.linspace(8, th, n - 1))]
        p = even(A(w))
        cs.append(np.c_[p, np.linspace(1.25, .5, len(p))])
        for k, s in ((6, 1), (8, -1)):
            m = 7
            a0 = np.linspace(8, th, n - 1)[k - 1]
            u = np.linspace(0, 1, m)
            q = [on(p, top(yy[k], a0))] + [top(max(-74, yy[k] + s * 13 * z ** .8), a0 + 16 * z) for z in u[1:]]
            q = even(A(q))
            cs.append(np.c_[q, np.linspace(.75, .35, len(q))])
    kw = dict(both_sides=True, region="Testa")
    TV = "Superior ophthalmic vein.l"
    add("Superior cerebral veins", tree(*cs, sides=8, step=3.0), TV, "Vene cerebrali superiori", "Venae superiores cerebri",
        "Da otto a dodici vene per lato: salgono sulla corteccia, attraversano lo spazio subaracnoideo e la dura madre e sboccano nel seno sagittale superiore. "
        "La loro rottura in un trauma causa l'ematoma sottodurale.", parent=SS, **kw)

    def lat(y, z, lift=.5):
        h = [C.b.ray_cast(Vector((110, y + a_, z + b)), Vector((-1, 0, 0)))[0] for a_ in (-1, 1) for b in (-1, 1)]
        h = [q[0] for q in h if q is not None]
        return A([np.median(h) + lift if h else 60, y, z])
    ml = [lat(*q) for q in ((38, 1650), (28, 1646), (18, 1642), (8, 1638), (-2, 1634), (-12, 1629), (-21, 1625), (-29, 1621))]
    ml = np.vstack([even(A(ml))[::3], [[41, -32, 1616], c[0, :3]]])
    m = np.c_[ml, np.linspace(.8, 1.4, len(ml))]
    add("Superficial middle cerebral vein", tree(m, step=2.5), TV, "Vena cerebrale media superficiale", "Vena media superficialis cerebri",
        "Segue in avanti il solco laterale e raccoglie il sangue delle zone vicine dei lobi frontale, parietale e temporale. Termina nel seno sfenoparietale o nel seno cavernoso.",
        parent="Sphenoparietal sinus.l", **kw)
    a = [on(m, (62, 18, 1642)), lat(23, 1651), lat(27, 1660), lat(30, 1668)] + [top(y, th) for y, th in ((32, 52), (34, 44), (35, 36), (36, 28), (36, 20), (35, 12))] + [on(SS, (0, 31, 1697))]
    add("Superior anastomotic vein", tree(taper(even(A(a)), 1.1, 1.5), step=2.5), TV, "Vena anastomotica superiore", "Vena anastomotica superior",
        "Vena di Trolard: collega la vena cerebrale media superficiale al seno sagittale superiore, risalendo il lobo parietale.", parent=SS, **kw)
    a = [on(m, (63, 26, 1645)), lat(32, 1637), lat(38, 1629), lat(43, 1621), lat(47, 1613), lat(50, 1606), on(TS, (54, 56, 1592))]
    add("Inferior anastomotic vein", tree(taper(even(A(a)), 1.1, 1.5), step=2.5), TV, "Vena anastomotica inferiore", "Vena anastomotica inferior",
        "Vena di Labbé: attraversa il lobo temporale e collega la vena cerebrale media superficiale al seno trasverso.", parent=TS, **kw)
    j = A([0, 30, 1621.0])
    e = on(st, (0, 38, 1613))
    gv = np.c_[spline(A([j, (0, 34, 1620), (0, 37.5, 1617), e]), 9), np.linspace(1.9, 2.3, 9)]
    add("Great cerebral vein", pipe(gv, 14, 1.5), ST, "Grande vena cerebrale", "Vena magna cerebri",
        "Vena di Galeno: tronco breve e largo sotto lo splenio del corpo calloso, dietro la ghiandola pineale. Nasce dall'unione delle vene cerebrali interne, riceve le vene basali e sbocca nel seno retto.",
        parent=ST)
    a = np.c_[spline(A([(4, -9, 1624), (2.6, -2, 1627), (2.2, 6, 1627.5), (2.2, 15, 1625.5), (1.8, 23, 1623.5), j]), 18), np.linspace(.7, 1.1, 18)]
    add("Internal cerebral vein", tree(a, step=2), TV, "Vena cerebrale interna", "Vena interna cerebri",
        "Decorre all'indietro nel tetto del terzo ventricolo, vicino alla linea mediana. Raccoglie il sangue dei nuclei profondi e si unisce alla controlaterale nella grande vena cerebrale.",
        parent="Great cerebral vein", **kw)
    a = route([(17, -20, 1607), (19, -12, 1604), (21, -3, 1605), (21.5, 6, 1609), (19, 14, 1614), (13, 21, 1618), (6, 27, 1620.5), (.6, 31, 1621)], [.6, .8, .9, 1, 1, 1.05, 1.1, 1.1],
              clear=["Midbrain.l", "Base of peduncle.l", "Medial geniculate body.l"], gap=.4, stiff=.4)
    add("Basal vein", tree(a, step=2), TV, "Vena basale", "Vena basalis",
        "Vena di Rosenthal: nasce presso la sostanza perforata anteriore, gira attorno al peduncolo cerebrale e raggiunge la grande vena cerebrale.", parent="Great cerebral vein", **kw)
    F = Fit(s=.971, t=(.6, 85.9, 117.1))
    IC = "Internal carotid artery.l"
    w = skeleton(*bpm("FJ1658M", F))
    q = ordered(w[0], (11, -22, 1602))
    print("anterior choroidal: carotid gap %.1f" % np.linalg.norm(on(IC, q[0, :3]) - q[0, :3]), q[0, :3].round(1), q[-1, :3].round(1), len(w))
    if q[:, 0].mean() < 0:
        q[:, 0] *= -1
    q = np.vstack([[[*on(IC, (11, -21, 1600)), .5]], taper(q[1:], .5, .3)])
    add("Anterior choroidal artery", tree(q, step=1.5), "Posterior communicating artery.l", "Arteria coroidea anteriore", "Arteria choroidea anterior",
        "Ramo della carotide interna che segue il tratto ottico, gira attorno al peduncolo cerebrale ed entra nel corno temporale del ventricolo laterale, dove irrora il plesso corioideo.",
        source="FJ1658M, FMA50087", parent=IC, both_sides=True)


# ------------------------------------------------------------------ spinal cord and vertebral column

_CORD = {}


def cord(z, back=False):
    """y of the front (or back) of the spinal cord on the midline."""
    if not _CORD:
        for k, n, fn in (("f", "Anterior spinothalamic tract", np.min), ("b", "Posterior horn of spinal cord", np.max)):
            v = R.mesh(n)[0]
            zs = np.arange(1060, 1545, 6.0)
            y = A([fn(v[np.abs(v[:, 2] - q) < 7][:, 1]) if (np.abs(v[:, 2] - q) < 7).any() else np.nan for q in zs])
            ok = np.isfinite(y)
            y = np.interp(zs, zs[ok], y[ok])
            for _ in range(3):
                y[1:-1] = (y[:-2] + 2 * y[1:-1] + y[2:]) / 4
            _CORD[k] = zs, y
    return np.interp(z, *_CORD["b" if back else "f"])


@section
def spinal():
    AS = "Anterior spinal artery.l"
    zs = np.r_[np.linspace(1534, 1145, 66), np.linspace(1138, 1075, 10)]
    c = np.c_[np.zeros(len(zs)), cord(zs) - .7, zs, np.r_[np.full(66, .5), np.linspace(.4, .2, 10)]]
    c = np.vstack([[[0, 23, 1538, .5]], c])
    PA = "Posterior intercostal arteries.l"
    y0 = cord(1236) - .7
    rad = route([on(PA, (29, 54, 1207)), (22, 54, 1210), (15, 57, 1215), (8, 60, 1224), (3, cord(1240) - .6, 1240), (1.2, cord(1246) - .8, 1246), (.4, cord(1244) - .8, 1244), (0, y0, 1236)],
                [.5, .5, .5, .5, .48, .45, .45, .45], step=1.5, stiff=.1, rounds=6)
    add("Anterior spinal artery", tree(c, sides=8, step=5), AS, "Arteria spinale anteriore", "Arteria spinalis anterior",
        "Unico tronco mediano nella fessura anteriore del midollo spinale, formato dai due rami delle arterie vertebrali e rinforzato lungo il decorso dalle arterie radicolari. "
        "Irrora i due terzi anteriori del midollo.", region="Dorso", parent="Vertebral artery.l")
    add("Great radicular artery", tree(rad, sides=8), AS, "Arteria radicolare magna", "Arteria radicularis magna",
        "Arteria di Adamkiewicz: la più grossa delle arterie radicolari, di solito a sinistra fra T9 e L1. Forma una stretta curva a forcina ed è essenziale per la parte lombare del midollo spinale.",
        region="Dorso", parent=PA)
    zs = np.linspace(1536, 1148, 60)
    PI = "Posterior inferior cerebellar artery.l"
    g = np.random.default_rng(3)
    p = np.c_[2.9 + .25 * np.sin(zs / 9), cord(zs, True) + .3, zs]
    p = np.vstack([on(PI, (7, 26, 1563)), (6, 32, 1556), (4, 34, 1546), p])
    out = [np.c_[p, np.full(len(p), .34)]]
    q = p.copy()
    q[:, 0] *= -1
    out.append(np.c_[q, np.full(len(q), .34)])
    for k in range(8, 60, 5):
        a, b = p[k], q[min(len(q) - 1, k + int(g.integers(-1, 2)))]
        out.append(np.c_[spline(A([a, (a + b) / 2 + A([0, .5, 0]), b]), 6), np.full(6, .24)])
    add("Posterior spinal arteries", tree(*out, sides=8, step=5), AS, "Arterie spinali posteriori", "Arteriae spinales posteriores",
        "Due sottili arterie accanto alle radici posteriori dei nervi spinali. Nascono dalle arterie cerebellari inferiori posteriori o dalle vertebrali e irrorano il terzo posteriore del midollo.",
        region="Dorso", parent="Vertebral artery.l")
    # Venous plexuses, vertebra by vertebra.
    VN = ["Atlas (C1)", "Axis (C2)"] + ["Vertebra C%d" % i for i in range(3, 8)] + ["Vertebra T%d" % i for i in range(1, 13)] + ["Vertebra L%d" % i for i in range(1, 6)]
    allv = surf(VN + ["Sacrum"])
    du = R.mesh("Spinal dura")[0]

    def dural(z):
        m = np.abs(du[:, 2] - z) < 6
        w = du[m & (np.abs(du[:, 0]) < 4)] if (m & (np.abs(du[:, 0]) < 4)).any() else du[m]
        return (w[:, 1].min(), w[:, 1].max()) if len(w) else (np.nan, np.nan)

    def ray(p, d):
        h = allv.b.ray_cast(Vector(p), Vector(d))[0]
        return None if h is None else A(h)
    zs = np.arange(1542, 958, -5.0)
    D = A([dural(z) for z in zs])
    for k in (0, 1):
        ok = np.isfinite(D[:, k])
        D[:, k] = np.interp(-zs, -zs[ok], D[ok, k])
    mid = D.mean(1)
    lowest = zs < 1070  # below the dural sac model: follow the canal of the vertebrae
    fr, bk = [], []
    for i, z in enumerate(zs):
        m = mid[i]
        if lowest[i]:
            a, b = ray((0, m, z), (0, -1, 0)), ray((0, m, z), (0, 1, 0))
            if a is not None and np.linalg.norm(a - A([0, m, z])) < 18:
                m = a[1] + 8
            mid[i] = m
        f_ = [ray((x, m, z), (0, -1, 0)) for x in (-7, 7)]
        y = [q[1] for q in f_ if q is not None and m - q[1] < 13]
        fr.append(np.max(y) + 1.0 if y else np.nan)
        b_ = [ray((x, m, z), (0, 1, 0)) for x in (-6, 6)]
        y = [q[1] for q in b_ if q is not None and q[1] - m < 14]
        bk.append(np.min(y) - .9 if y else np.nan)

    def fill(y, n=4):
        y = A(y, float)
        ok = np.isfinite(y)
        y = np.interp(-zs, -zs[ok], y[ok])
        for _ in range(n):
            y[1:-1] = (y[:-2] + 2 * y[1:-1] + y[2:]) / 4
        return y
    fr, bk = fill(fr), fill(bk)
    def skin(x, d):
        """Front (d = 1) or back (-1) of the bones along the column at x."""
        y = []
        for i, z in enumerate(zs):
            q = ray((x, -90 if d > 0 else 150, z), (0, d, 0))
            y.append(np.nan if q is None or (q[1] - mid[i]) * d > 0 else q[1])
        y = A(y)
        ok = np.isfinite(y)
        y = np.interp(-zs, -zs[ok], y[ok])
        e = np.r_[y[0], y, y[-1]] * -d
        e = np.maximum(np.maximum(e[:-2], e[1:-1]), e[2:])
        return -d * (e + 1.4)
    front0 = skin(0, 1)
    lev = []
    for n in VN[1:]:
        v = R.mesh(n)[0]
        b = v[(np.abs(v[:, 0]) < 9)]
        front = b[b[:, 1] < b[:, 1].min() + 9]
        lev.append((front[:, 2].mean(), v))
    g = np.random.default_rng(9)

    def snake(x, y, r, seed, amp=1.1):
        w = np.random.default_rng(seed)
        s = np.sin(zs / 6.1 + w.uniform(0, 6)) * amp + np.sin(zs / 3.7 + w.uniform(0, 6)) * amp * .4
        return np.c_[x + s, y, zs, r * (1 + .2 * np.sin(zs / 4.3 + w.uniform(0, 6)))]
    at = lambda y, z: float(np.interp(-z, -zs, y))  # noqa: E731
    LV = "Right ascending lumbar vein"
    kw = dict(region="Dorso", tissue="Vessel")
    ant = [snake(x, fr, .95, i) for i, x in enumerate((-8.2, -6.0, 6.0, 8.2))]
    post = [snake(x, bk, .75, i + 9, .9) for i, x in enumerate((-6.5, 6.5))]
    base, inter = [], []
    for i, (z, v) in enumerate(lev):
        y = at(fr, z)
        ant.append(np.c_[spline(A([(-6.5, y, z), (0, y - .6, z + .8), (6.5, y, z)]), 7), np.full(7, .7)])
        h = min(14.0, max(6.0, (y - at(front0, z)) * .55))
        base.append(np.c_[spline(A([(0, y - .3, z + .8), (0, y - h * .5, z + .4), (0, y - h, z)]), 6), np.linspace(1.0, .7, 6)])
        for s in (-1, 1):
            base.append(np.c_[spline(A([(0, y - h * .55, z + .4), (s * h * .35, y - h * .85, z + 1), (s * h * .6, y - h * 1.15, z + 1.5)]), 6), np.linspace(.65, .35, 6)])
        z2 = at(zs, z) - 9
        yb = at(bk, z2)
        post.append(np.c_[spline(A([(-6, yb, z2), (0, yb + .8, z2 + 1), (6, yb, z2)]), 7), np.full(7, .55)])
        w = 9.5
        for s in (-1, 1):  # ring around the dural sac
            post.append(np.c_[spline(A([(s * 7.5, at(fr, z2), z2), (s * (w + 1), (at(fr, z2) + yb) / 2, z2), (s * 6.3, yb, z2)]), 8), np.full(8, .5)])
        # through the foramen below this vertebra
        zf = (z + (lev[i + 1][0] if i + 1 < len(lev) else z - 34)) / 2
        for s in (-1, 1):
            yf = at(fr, zf)
            c = route([(s * 8, yf, zf + 1), (s * 13, yf + 2.5, zf), (s * 19, yf + 1, zf - 1), (s * 24, yf - 4, zf - 2)], [.8, .85, .85, .7], stiff=.2, rounds=6)
            inter.append(c)
    add("Anterior internal vertebral venous plexus", tree(*ant, sides=8, step=4), LV, "Plesso venoso vertebrale interno anteriore", "Plexus venosus vertebralis internus anterior",
        "Canali venosi longitudinali nello spazio epidurale, dietro i corpi vertebrali, uniti da rami trasversali a ogni vertebra. Senza valvole, collegano le vene del bacino a quelle del cranio.", **kw)
    add("Posterior internal vertebral venous plexus", tree(*post, sides=8, step=4), LV, "Plesso venoso vertebrale interno posteriore", "Plexus venosus vertebralis internus posterior",
        "Rete venosa epidurale davanti alle lamine vertebrali e ai legamenti gialli, unita al plesso interno anteriore da anelli attorno alla dura madre.", **kw)
    add("Basivertebral veins", tree(*base, sides=8, step=2), LV, "Vene basivertebrali", "Venae basivertebrales",
        "Vene larghe e a parete sottile scavate nell'osso spugnoso dei corpi vertebrali. Escono dalla faccia posteriore del corpo e sboccano nel plesso vertebrale interno anteriore.", **kw)
    add("Intervertebral veins", tree(*inter, sides=8, step=2.5), LV, "Vene intervertebrali", "Venae intervertebrales",
        "Escono dai fori intervertebrali con i nervi spinali e uniscono i plessi vertebrali interni alle vene vertebrali, intercostali posteriori, lombari e sacrali laterali.", **kw)
    G = np.stack([np.stack([np.full(len(zs), x), skin(x, 1), zs], -1) for x in (-14, -7, 0, 7, 14)], 1)
    add("Anterior external vertebral venous plexus", tree(*web(G, .55, 5.0, 5, .3, each=2), sides=6, step=5), LV, "Plesso venoso vertebrale esterno anteriore", "Plexus venosus vertebralis externus anterior",
        "Rete di vene sulla faccia anteriore dei corpi vertebrali, collegata alle vene basivertebrali e intervertebrali.", **kw)
    g = np.random.default_rng(21)
    XS = (6.5, 12.0, 17.0)
    Y = {s * x: smooth_row(skin(s * x, -1), 1) for x in XS for s in (-1, 1)}
    net = []

    def lane(x, z, seed):
        """Point of the wandering vein that runs along the laminae near x."""
        w = np.random.default_rng(seed).uniform(0, 6.28, 3)
        dx = 1.5 * np.sin(z / 7.3 + w[0]) + .9 * np.sin(z / 3.9 + w[1])
        return A([x + dx, at(Y[x], z) + .5 * np.sin(z / 5 + w[2]), z])
    for s in (-1, 1):
        for i, x in enumerate(XS):
            z = np.arange(1540, 968, -2.5)
            w = np.random.default_rng(40 + i + s).uniform(0, 6.28, 3)
            calibre = .52 + .2 * np.sin(z / 11 + w[0]) + .13 * np.sin(z / 4.7 + w[1]) + .16 * (z > 1435)
            c = np.c_[A([lane(s * x, q, 60 + i * 2 + s) for q in z]), np.maximum(calibre * (1.15 if i == 0 else .9), .26)]
            if i == 2:  # the outer vein is interrupted here and there
                cut = np.sort(g.choice(np.arange(12, len(z) - 12), 6, replace=False))
                net += [q for q in np.split(c, cut) if len(q) > 6]
            else:
                net.append(c)
        z = 1537.0
        while z > 972:  # oblique branches between the lanes, close together in the neck
            i = int(g.integers(0, 2))
            a_, b_ = lane(s * XS[i], z, 60 + i * 2 + s), lane(s * XS[i + 1], z - g.uniform(-5, 6), 62 + i * 2 + s)
            net.append(np.c_[spline(A([a_, (a_ + b_) / 2 + g.normal(0, .8, 3) + A([0, .6, 0]), b_]), 6), np.full(6, g.uniform(.28, .5))])
            z -= g.uniform(3, 6) if z > 1435 else g.uniform(5, 11)
    for i, (z, v) in enumerate(lev):  # across the midline, above and below every spinous process
        sp = v[(np.abs(v[:, 0]) < 3) & (v[:, 1] > at(bk, z - 9) + 4)]
        if len(sp) < 5:
            continue
        for zz, rr in (((sp[:, 2].max() + 2.0), .42), ((sp[:, 2].min() - 2.0), .5)):
            zz = float(np.clip(zz, 975, 1535))
            a_, b_ = lane(-6.5, zz + g.uniform(-2, 2), 59), lane(6.5, zz + g.uniform(-2, 2), 61)
            net.append(thread([a_, (a_ + b_) / 2 + A([0, 2.5, 0]), b_], rr, [allv], gap=.15, step=1.3, pad=8, rounds=6))
    print("posterior external plexus: %d veins" % len(net))
    add("Posterior external vertebral venous plexus", tree(*net, sides=6, step=2.5), LV,
        "Plesso venoso vertebrale esterno posteriore", "Plexus venosus vertebralis externus posterior",
        "Rete di vene sulle lamine e attorno ai processi spinosi, articolari e trasversi. Comunica con il plesso interno attraverso i legamenti gialli.", **kw)


# ------------------------------------------------------------------ pelvis

def nearest_first(q, target):
    """Orients a line so that it starts at the end nearer to the vessel."""
    d = [np.linalg.norm(on(target, q[i, :3]) - q[i, :3]) for i in (0, -1)]
    return (q if d[0] <= d[1] else q[::-1]), min(d)


@section
def pelvis():
    PD, AD, IP, EI = ("Posterior division of internal iliac artery", "Anterior division of internal iliac artery", "Internal pudendal artery", "External iliac artery")
    BL, PR, HB = "Urinary bladder", "Prostate", "Hip bone.l"
    both = dict(both_sides=True, region="Pelvi")
    v = line("Lateral sacral veins.l")[::-1]
    v = side(v, 2.4, (.4, 0, 1))
    a = np.vstack([[[*on(PD + ".l", (32, 14, 938)), 1.1]], [[30, 19, 937, 1.1]], np.c_[v[1:, :3], np.linspace(1.05, .5, len(v) - 1)]])
    a = route(a[:, :3], np.linspace(1.1, .5, len(a)), clear=["Sacrum"], gap=.2, stiff=.4)
    sup = route([on(a, (27, 22, 937)), (22, 22, 941), (17, 20, 945), (14, 24, 947)], [.9, .85, .8, .5], clear=[], stiff=.4)
    tw = [taper(spline(A([on(a, p), on(a, p) + A([3, 4, 1]), on(a, p) + A([5, 9, 1])]), 6), .5, .3) for p in ((13, 29, 933), (10, 42, 927), (9, 58, 918), (10, 67, 905))]
    add("Lateral sacral arteries", tree(a, sup, *tw), PD + ".l", "Arterie sacrali laterali", "Arteriae sacrales laterales",
        "Di solito due, nascono dalla divisione posteriore dell'arteria iliaca interna. Scendono davanti al muscolo piriforme e mandano rami nei fori sacrali anteriori per il canale sacrale.",
        parent=PD + ".l", **both)
    s = now(BL)
    wall = [(34, 6, 926), (36, -4, 910), (34, -14, 896)]
    e = s.near((30, -22, 884))[0] + A([2.5, 0, 2])
    u = route([on(AD + ".l", (32, 12, 937))] + wall + [e], [1.6, 1.6, 1.5, 1.4, 1.2], clear=[HB, s], gap=.6, stiff=.4)
    add("Umbilical artery", tree(u), AD + ".l", "Arteria ombelicale", "Arteria umbilicalis",
        "Primo ramo della divisione anteriore dell'arteria iliaca interna. Nel feto porta il sangue alla placenta; nell'adulto resta aperto solo il primo tratto, che dà le arterie vescicali superiori.",
        parent=AD + ".l", **both)
    vs = []
    for k, tg in ((.62, [(28, 2, 882), (18, 8, 885), (9, 6, 888)]), (.88, [(24, -18, 880), (15, -24, 880), (8, -30, 876)])):
        i = min(len(u) - 1, int(k * (len(u) - 1)))
        q = [s.near(p)[0] + s.near(p)[1] * .6 for p in tg]
        b = thread([u[i, :3]] + q, [.75, .68, .55, .35], [s, HB], gap=.05, step=1.3, stay=[s])
        m = len(b) // 2
        f = [(lambda t: t[0] + t[1] * .4)(s.near(b[m, :3] + A(o))) for o in ((-2, 6, -7), (-3, 10, -14))]
        vs += [b, thread([b[m, :3]] + f, [.5, .42, .3], [s], gap=.02, step=1.2, stay=[s])]
    add("Superior vesical arteries", tree(*vs), AD + ".l", "Arterie vescicali superiori", "Arteriae vesicales superiores",
        "In numero variabile (qui due), nascono dal tratto ancora aperto dell'arteria ombelicale e irrorano la parte superiore della vescica. Possono dare un ramo al dotto deferente e uno all'uretere.",
        parent="Umbilical artery.l", **both)
    c = [e, (27, -40, 893), (22, -58, 915), (16, -76, 945), (10, -88, 975), (6, -95, 998), (3.5, -99, 1012)]
    add("Occluded part of umbilical artery", tree(taper(spline(A(c), 26), 1.1, .8), sides=8), AD + ".l", "Parte occlusa dell'arteria ombelicale", "Pars occlusa arteriae umbilicalis",
        "Cordone fibroso che resta dell'arteria ombelicale dopo la nascita. Sale dietro la parete addominale fino all'ombelico e solleva la piega ombelicale mediale.",
        parent="Umbilical artery.l", **both)
    o = on(AD + ".l", (32, 16, 929))
    b0 = s.near((22, 8, 845))[0] + A([1.5, .5, 0])
    m = thread([o, (33, 16, 905), (34, 16, 880), (31, 13, 858), b0], [1.0, 1.0, .95, .9, .8], [HB, s, "Ureter.l", "Ductus deferens.l", "Seminal gland.l"], gap=.4)
    q = now(PR).near((19, 14, 824))
    p1 = route([m[-1, :3], (21, 11, 836), q[0] + q[1] * .5], [.6, .55, .4], clear=[now(PR), s], gap=.2, stiff=.4)
    p2 = route([m[-1, :3]] + [s.near(x)[0] + s.near(x)[1] * .5 for x in ((16, -4, 838), (12, -14, 836))], [.6, .5, .35], clear=[s], gap=.1, stiff=.4)
    sg = now("Seminal gland.l").near((18, 30, 842))[0]
    p3 = route([m[-3, :3], (24, 18, 848), sg], [.55, .5, .35], stiff=.4)
    add("Inferior vesical artery", tree(m, p1, p2, p3), AD + ".l", "Arteria vescicale inferiore", "Arteria vesicalis inferior",
        "Ramo della divisione anteriore dell'arteria iliaca interna per il fondo della vescica, la prostata e le ghiandole seminali.", parent=AD + ".l", **both)
    m = route([on(AD + ".l", (32, 17, 926)), (31, 26, 905), (28, 36, 882), (22, 44, 864), (15, 47, 853)], [.8, .8, .75, .7, .5], clear=["Sacrum", s], stiff=.4)
    q = now("Rectum").near((14, 40, 852))
    t = route([m[int(len(m) * .8), :3], (18, 42, 857), q[0] + q[1] * .3], [.45, .4, .3], clear=[s], gap=.2)
    add("Middle anorectal artery", tree(m, t), AD + ".l", "Arteria rettale media", "Arteria anorectalis media",
        "Arteria incostante che attraversa il tessuto accanto al retto e ne irrora la parte inferiore. Si unisce alle arterie rettali superiore e inferiore.", parent=AD + ".l", **both)
    pu = IP + ".l"
    m = route([on(pu, (47, 52, 832)), (40, 51, 818), (30, 49, 802), (22, 46, 790)], [.85, .85, .8, .7], stiff=.4)
    sph = now("External anal sphincter")
    t = []
    for p in ((14, 41, 806), (16, 53, 801), (14, 62, 794)):
        q = sph.near(p)
        t.append(route([m[-1, :3], (m[-1, :3] + q[0]) / 2 + A([1, 0, 1]), q[0] + q[1] * .4, q[0] + (sph.near(q[0] + A([-3, -2, 5]))[0] - q[0])], [.65, .55, .45, .3], stiff=.3))
    add("Inferior anorectal artery", tree(m, *t), pu, "Arteria rettale inferiore", "Arteria anorectalis inferior",
        "Nasce dall'arteria pudenda interna nel canale pudendo, attraversa il grasso della fossa ischio-anale e irrora il canale anale e i suoi sfinteri.", parent=pu, **both)
    m = route([on(pu, (42, 43, 821)), (35, 36, 804), (27, 20, 790), (20, 2, 780), (15, -14, 772), (12, -26, 764)], [.8, .8, .75, .7, .6, .5], clear=[HB], stiff=.4)
    t = [route([m[-1, :3], (9, -34, 757), (7, -42, 748)], [.45, .4, .25]), route([m[-1, :3], (14, -34, 758), (17, -42, 748)], [.45, .4, .25])]
    add("Perineal artery", tree(m, *t), pu, "Arteria perineale", "Arteria perinealis",
        "Ramo dell'arteria pudenda interna che corre in avanti nel perineo superficiale fino alla parte posteriore dello scroto, dove dà i rami scrotali posteriori.", parent=pu, **both)
    cs = now("Corpus spongiosum of penis")
    q = cs.near((9, 2, 806))
    print("bulb", q[0].round(1), "bladder side", e.round(1), "seminal", sg.round(1))
    q = cs.near((5, 19, 812))
    m = thread([on(pu, (37, 35, 815)), (28, 30, 817), (17, 25, 816), q[0], q[0] - q[1] * 2.0], [.8, .8, .75, .65, .5], ["Left corpus cavernosum of penis", HB], gap=.3, step=1.2)
    add("Artery of bulb of penis", tree(m), pu, "Arteria del bulbo del pene", "Arteria bulbi penis",
        "Ramo breve e robusto dell'arteria pudenda interna che entra nel bulbo del pene e irrora la parte posteriore del corpo spongioso e la ghiandola bulbo-uretrale.", parent=pu, **both)
    path = [(62, -31, 906), (74, -40, 919), (90, -49, 938), (106, -54, 955), (116, -48, 971), (121, -34, 984), (120, -14, 998), (113, 2, 1006)]
    a = route([on(EI + ".l", (54, -24, 899))] + path, np.linspace(1.1, .5, 9), clear=[HB], gap=.6, stiff=.4)
    k = np.linalg.norm(a[:, :3] - A([110, -53, 960]), axis=1).argmin()
    b = route([a[k, :3], (112, -60, 985), (110, -66, 1012), (108, -66, 1038)], [.75, .7, .6, .35], stiff=.4)
    add("Deep circumflex iliac artery", tree(a, b), EI + ".l", "Arteria circonflessa iliaca profonda", "Arteria circumflexa iliaca profunda",
        "Nasce dall'arteria iliaca esterna, segue il legamento inguinale e poi la cresta iliaca fra i muscoli trasverso e obliquo interno. Nella spina iliaca anteriore superiore dà un ramo ascendente.",
        parent=EI + ".l", **both)
    c = side(a, 2.4, (0, .3, 1))
    c = np.vstack([[[*on("External iliac vein.l", (44, -27, 903)), 1.3], [50, -30.5, 905, 1.3]], np.c_[c[2:, :3], np.linspace(1.3, .6, len(c) - 2)]])
    b2 = side(b, 2.0, (0, 1, 0))
    b2 = np.vstack([[[*on(c, b2[0, :3]), .8]], np.c_[b2[1:, :3], np.linspace(.8, .4, len(b2) - 1)]])
    add("Deep circumflex iliac vein", tree(c, b2), "External iliac vein.l", "Vena circonflessa iliaca profonda", "Vena circumflexa iliaca profunda",
        "Accompagna l'arteria omonima lungo la cresta iliaca, passa davanti all'arteria iliaca esterna e sbocca nella vena iliaca esterna.", parent="External iliac vein.l", **both)
    FA = "Femoral artery.l"
    p = [(62, -50, 884), (76, -58, 902), (90, -62, 920), (103, -63, 938)]
    a = route([on(FA, (53, -38, 878))] + p, np.linspace(.75, .35, 5), stiff=.4)
    add("Superficial circumflex iliac artery", tree(a), "Superficial epigastric artery.l", "Arteria circonflessa iliaca superficiale", "Arteria circumflexa iliaca superficialis",
        "Sottile ramo dell'arteria femorale che nel tessuto sottocutaneo segue il legamento inguinale verso la spina iliaca anteriore superiore.", parent=FA, both_sides=True)
    c = side(a, 2.0, (0, 0, -1))
    c = np.vstack([[[*line("Great saphenous vein.l")[-1, :3], .9]], [[48, -49, 864, .9]], np.c_[c[2:, :3], np.linspace(.9, .4, len(c) - 2)]])
    add("Superficial circumflex iliac vein", tree(c), "Superficial epigastric vein.l", "Vena circonflessa iliaca superficiale", "Vena circumflexa iliaca superficialis",
        "Decorre sotto la pelle con l'arteria omonima e sbocca nella vena grande safena vicino alla sua terminazione.", parent="Great saphenous vein.l", both_sides=True)
    IV = "Internal iliac vein.l"
    ob = side(line("Obturator artery.l"), 2.3, (0, 0, -1))
    w = np.vstack([[[*on(IV, (26, 12, 944)), 1]], [[30, 20, 928, 1]], ob[:, :]])
    w = route(w[:, :3], np.linspace(1.3, .7, len(w)), clear=[HB], gap=.2, stiff=.4)
    add("Obturator vein", tree(w), IV, "Vena otturatoria", "Vena obturatoria",
        "Entra nella pelvi dal canale otturatorio, segue la parete laterale sotto l'arteria e il nervo omonimi e sbocca nella vena iliaca interna.", parent=IV, **both)
    MS = "Median sacral artery"
    c = side(line(MS), 2.0, (-1, 0, 0))
    c = np.vstack([[[*on("Common iliac vein.l", (-1, -26, 1015)), 1.0]], np.c_[c[2:, :3], np.linspace(1.0, .4, len(c) - 2)]])
    add("Median sacral vein", tree(c), "Common iliac vein.l", "Vena sacrale mediana", "Vena sacralis mediana",
        "Sale sulla linea mediana davanti al sacro con l'arteria omonima e sbocca di solito nella vena iliaca comune sinistra.", region="Pelvi", parent="Common iliac vein.l")
    # Venous plexuses around the prostate and the lower bladder.
    sp = now(PR)
    ang = np.radians(np.linspace(-150, 150, 13))
    cen = sp.v
    cen = (cen.min(0) + cen.max(0)) / 2

    def ringnet(srf, zs, lift, c0, reach=60):
        G = []
        for z in zs:
            row = []
            for t in ang:
                d = A([np.sin(t), -np.cos(t), 0])
                h = srf.b.ray_cast(Vector(A([c0[0], c0[1], z]) + d * reach), Vector(-d))[0]
                row.append(A(h) + d * lift if h is not None else A([np.nan] * 3))
            G.append(row)
        G = A(G)
        for j in range(G.shape[1]):
            for k in range(3):
                y = G[:, j, k]
                ok = np.isfinite(y)
                G[:, j, k] = np.interp(np.arange(len(y)), np.flatnonzero(ok), y[ok]) if ok.any() else 0
        return G
    G = ringnet(sp, np.linspace(813, 829, 5), 1.6, cen)
    net = web(np.transpose(G, (1, 0, 2)), .95, 1.6, 21, .5)
    dv = now("Deep dorsal vein of penis").v  # its upper end, under the inferior pubic ligament
    dv = dv[dv[:, 1] > dv[:, 1].max() - .6].mean(0)
    dd = route([dv, (0, -28, 814.8), (0, -21, 815.2), (0, -13, 817), G[2, 6]], [1.2, 1.2, 1.2, 1.2, 1.1], clear=[now("Inferior pubic ligament"), now("Left corpus cavernosum of penis"), now("Right corpus cavernosum of penis")], gap=.3)
    out = []
    for x in (1, -1):
        s_ = ".l" if x > 0 else ".r"
        out.append(route([G[3, 9 if x > 0 else 3], (x * 26, 15, 845), (x * 31, 17, 875), (x * 32, 19, 910), on("Internal iliac vein" + s_, (x * 26, 12, 943))], [1.2, 1.3, 1.4, 1.4, 1.4], clear=[s], stiff=.4))
    add("Prostatic venous plexus", tree(*net, dd, *out, sides=8), IV, "Plesso venoso prostatico", "Plexus venosus prostaticus",
        "Rete di vene davanti e ai lati della prostata, nella sua fascia. Riceve la vena dorsale profonda del pene e si scarica nelle vene iliache interne; comunica con i plessi venosi vertebrali.",
        region="Pelvi", parent=IV)
    bc = s.v
    bc = (bc.min(0) + bc.max(0)) / 2
    G = ringnet(s, np.linspace(835, 850, 4), 1.3, bc, 90)
    net = web(np.transpose(G, (1, 0, 2)), .85, 1.6, 22, .5)
    out = []
    for x in (1, -1):
        s_ = ".l" if x > 0 else ".r"
        for j, y in ((9, 8), (11, 16)):
            p0 = G[3, j if x > 0 else 12 - j]
            out.append(route([p0, (x * 36, y + 4, 868), (x * 35, y + 6, 900), on("Internal iliac vein" + s_, (x * 26, 10, 948))], [1.1, 1.2, 1.2, 1.2], clear=[s], stiff=.4))
    add("Vesical venous plexus", tree(*net, *out, sides=8), IV, "Plesso venoso vescicale", "Plexus venosus vesicalis",
        "Circonda il fondo e la parte bassa della vescica, è unito al plesso prostatico e si scarica con le vene vescicali nelle vene iliache interne.", region="Pelvi", parent=IV)
    # Testicular vessels: down the front of the psoas, over the external iliac
    # vessels to the deep inguinal ring, then inside the spermatic cord.
    for x, nm, it, la in ((1, "Left", "sinistr", "sinist"), (-1, "Right", "destr", "dext")):
        TV, TA, sf = nm + " testicular vein", nm + " testicular artery", ".l" if x > 0 else ".r"
        cv = now("Spermatic cord" + sf).v
        zs = np.arange(cv[:, 2].max() - 4, 756, -6.0)
        cc = A([(cv[np.abs(cv[:, 2] - z) < 4].max(0) + cv[np.abs(cv[:, 2] - z) < 4].min(0)) / 2 for z in zs])
        for _ in range(2):
            cc[1:-1] = (cc[:-2] + 2 * cc[1:-1] + cc[2:]) / 4
        back = ["Psoas major" + sf, "Iliacus muscle" + sf, "Hip bone" + sf, "External iliac artery" + sf, "External iliac vein" + sf, "Common iliac artery" + sf, "Ureter" + sf,
                "Abdominal aorta", "Inferior vena cava (abdominal part)"]
        if x > 0:
            g = [on("Abdominal aorta", (12, -30, 1084)), (20, -31, 1068)]
            gv = [on("Left renal vein", (22, -18, 1108)), (24, -25, 1088), (30, -24, 1064)]
        else:
            g = [on("Abdominal aorta", (0, -30, 1088)), (-9, -39, 1078), (-20, -33, 1062)]
            gv = [on("Inferior vena cava (abdominal part)", (-14, -30, 1098)), (-22, -34, 1084), (-29, -26, 1064)]
        psoas = [(30, -18, 1040), (37, -20, 1010), (43, -21, 975), (49, -21, 940), (53, -26, 915), (54, -37, 898)]
        a = thread(g + [(x * p[0], *p[1:]) for p in psoas] + [cc[0]], np.linspace(1.0, .75, len(g) + 7), back, gap=1.2, stay=["Psoas major" + sf])
        tr = thread(gv + [(x * (p[0] + 4), p[1] - .5, p[2]) for p in psoas] + [cc[0] + A([x * 1.5, 0, 2.0])], np.linspace(1.5, 1.2, len(gv) + 7), [*back, pipe_surf(a)], gap=.9, stay=["Psoas major" + sf])
        tail = [(x * 19.5, -44, 746), (x * 20, -42.5, 737), (x * 20, -43, 728)]
        art = np.vstack([a[:, :3], cc[1:], tail])
        art = np.c_[smooth_line(art, 3), np.linspace(1.0, .55, len(art))]
        w_ = "sinistra" if x > 0 else "destra"
        src = "Left testicular artery" if x > 0 else "Right testicular artery.r"
        add(TA, tree(art, sides=8), src, "Arteria testicolare " + w_, "Arteria testicularis " + ("sinistra" if x > 0 else "dextra"),
            "Nasce dalla faccia anteriore dell'aorta addominale sotto l'arteria renale. Scende davanti al muscolo psoas" + ("" if x > 0 else ", dopo aver incrociato la vena cava inferiore,") +
            " fino all'anello inguinale profondo, entra nel funicolo spermatico e raggiunge il testicolo.", replaces=[src], source="own", region="Addome", parent="Abdominal aorta")
        tgt = "Left renal vein" if x > 0 else "Inferior vena cava (abdominal part)"
        add(TV, tree(tr), TV, "Vena testicolare " + w_, "Vena testicularis " + ("sinistra" if x > 0 else "dextra"),
            "Continua il plesso pampiniforme dall'anello inguinale profondo, sale davanti al muscolo psoas e sbocca " +
            ("ad angolo retto nella vena renale sinistra. Per questo il varicocele è più frequente a sinistra." if x > 0 else "ad angolo acuto nella vena cava inferiore."),
            replaces=[TV], source="own", parent=tgt)
        c = dense(art[len(a) - 1:], 3.0)
        c = c[c[:, 2] > 748]
        tes = now("Testis" + sf)
        n = len(c)
        t_ = unit(np.gradient(c[:, :3], axis=0))
        u_ = unit(np.cross(t_, A([0, 1, .2])))
        w = np.cross(t_, u_)
        s_ = np.linspace(0, 1, n)
        rad = np.interp(s_, [0, .12, .35, .5, .85, 1], [1.6, 2.2, 3.0, 4.0, 4.4, 4.4])
        K = 9
        G = np.stack([c[:, :3] + rad[:, None] * (u_ * np.cos(q) + w * np.sin(q)) for q in np.linspace(0, 2 * np.pi, K + 1)], 1)
        net = web(G, .62, 5.5, 31 + x, .35, 3)
        g = np.random.default_rng(5)
        out = []
        for i, q in enumerate(net):  # fewer and wider veins higher up
            keep = 0 if i % 9 in (0, 4) else int(len(q) * g.uniform(.38, .5))
            q[:, 3] *= np.interp(np.linspace(0, 1, len(q)), [0, .4, 1], [1.5, 1.2, .9])
            e = tes.near(q[-1, :3] + A([0, -3, -3 - 1.5 * (i % 9)]))[0]
            q = np.vstack([q, [[*((q[-1, :3] + e) / 2 + A([0, .8, 0])), .5], [*e, .45]]])
            out.append(q[keep:])
        out += [np.vstack([[[*tr[-1, :3], 1.0]], q[:2]]) for i, q in enumerate(net) if i % 9 in (0, 4)]
        add(nm + " pampiniform plexus", tree(*out, sides=6, step=4), TV, "Plesso pampiniforme " + ("sinistro" if x > 0 else "destro"), "Plexus pampiniformis " + ("sinister" if x > 0 else "dexter"),
            "Rete di vene che dal testicolo sale nel funicolo spermatico attorno all'arteria testicolare e ne raffredda il sangue. Nel canale inguinale si riduce a poche vene, che formano la vena testicolare.",
            region="Pelvi", parent=TV)


# ------------------------------------------------------------------ limbs

@section
def limb_vessels():
    both = dict(both_sides=True)
    CI, RA = "Common interosseous artery.l", "Radial artery.l"
    im = surf("Interosseous membrane of forearm.l")
    p = [line(CI)[-1, :3]]
    for z in (1012, 990, 965, 940, 915, 900):
        q = im.near((236 + (1030 - z) * .13, -25, z))[0]
        p.append(q + A([0, -1.9, 0]))
    print("anterior interosseous path", A(p).round(0).tolist())
    a = route(p, np.linspace(1.1, .6, 7), clear=["Radius.l", "Ulna.l"], gap=.3, stiff=.4)
    b = route([a[-1, :3], a[-1, :3] + A([2, -1, -14]), a[-1, :3] + A([5, -2, -30])], [.5, .45, .3], clear=["Radius.l", "Ulna.l"], gap=.3)
    add("Anterior interosseous artery", tree(a, b), CI, "Arteria interossea anteriore", "Arteria interossea anterior",
        "Ramo dell'arteria interossea comune che scende davanti alla membrana interossea con il nervo omonimo, fra i muscoli flessore profondo delle dita e flessore lungo del pollice. "
        "Vicino al polso perfora la membrana e raggiunge la rete dorsale del carpo.", parent=CI, **both)
    UV = "Ulnar veins.l"
    PI = "Posterior interosseous artery.l"
    # The source leaves this artery in front of the membrane, inside the deep
    # flexor: it must cross its upper border and run between the extensors.
    mus = [n for n in R.by if n.endswith(".l") and R.by[n]["kind"] == "mesh" and re.search(
        r"^(Abductor pollicis longus|Extensor pollicis (longus|brevis)|Extensor indicis|Extensor digitorum|Extensor digiti minimi|(Ulnar|Humeral) head of extensor carpi ulnaris|"
        r"(Ulnar|Humeral) head of supinator|Supinator|Flexor digitorum profundus|Interosseous membrane of forearm|Radius|Ulna)\.l$", n)]
    pi = thread([line(CI)[-1, :3], (235, 17, 1034), (238, 30, 1038), (241, 34, 1028), (243, 32, 1012), (245, 31, 995), (246, 27, 978), (247, 24, 960), (248, 17, 940), (248, 11, 920), (247, 7, 905)],
                np.linspace(1.05, .4, 11), mus + ["Posterior interosseous nerve of forearm.l"], gap=.15, step=1.2, pad=9, pull=.03)
    add(PI[:-2], tree(pi), PI, "Arteria interossea posteriore", "Arteria interossea posterior",
        "Ramo dell'arteria interossea comune che passa all'indietro sopra il margine superiore della membrana interossea e scende fra i muscoli estensori superficiali e profondi dell'avambraccio, "
        "che irrora insieme al nervo omonimo.", replaces=[PI], parent=CI, source="own", **both)
    for base, c, it, la, desc in (
            ("Anterior interosseous veins", a, "Vene interossee anteriori", "Venae interosseae anteriores", "Due vene che affiancano l'arteria interossea anteriore sulla membrana interossea e sboccano nelle vene ulnari."),
            ("Posterior interosseous veins", pi, "Vene interossee posteriori", "Venae interosseae posteriores", "Due vene che accompagnano l'arteria interossea posteriore fra i muscoli estensori e sboccano nelle vene ulnari.")):
        c = dense(c, 4.0)
        s1, s2 = side(c, 1.7, (1, .2, 0)), side(c, 1.7, (-1, -.2, 0))
        s1[:, 3] = s2[:, 3] = np.linspace(.8, .4, len(c))
        end = on(UV, c[0, :3])
        ln = [np.c_[spline(A([s1[i, :3], c[i, :3] + A([0, -1.4, 0]), s2[i + 1, :3]]), 6), np.full(6, .35)] for i in range(4, len(c) - 3, 6)]
        jn = [np.c_[spline(A([end, (end + q[0, :3]) / 2 + A([0, -1, -2]), q[0, :3]]), 7), np.full(7, .8)] for q in (s1, s2)]
        print(base, "to ulnar veins %.1f" % np.linalg.norm(end - c[0, :3]))
        add(base, tree(s1, s2, *ln, *jn, sides=8, step=4), UV, it, la, desc, parent=UV, **both)
    RC = "Radial collateral artery.l"
    a = route([on(RA, (231, 11, 1076)), (238, 4, 1078), (247, 4, 1090), (252, 13, 1104), on(RC, (247, 28, 1118))], [1.0, 1.0, .9, .8, .7], clear=["Radius.l", "Humerus.l"], gap=.6, stiff=.4)
    add("Radial recurrent artery", tree(a), RA, "Arteria ricorrente radiale", "Arteria recurrens radialis",
        "Nasce dall'arteria radiale subito sotto il gomito e risale fra i muscoli brachioradiale e brachiale. Si unisce all'arteria collaterale radiale nella rete del gomito.",
        parent=RA, **both)
    DA, PP = "Deep palmar arch.l", "Proper palmar digital arteries.l"
    za = dict(source="za")
    d = lines(PP)  # the source keeps the arteries of thumb and index in this object
    st = on(RA, (285, -25, 836))
    a = np.vstack([[[*st, 1.1]], d[1]])
    add("Princeps pollicis artery", tree(a, d[0]), PP, "Arteria principale del pollice", "Arteria princeps pollicis",
        "Nasce dall'arteria radiale dove questa entra nel palmo e segue il primo osso metacarpale. Dà le due arterie digitali palmari del pollice, che si uniscono nel polpastrello.",
        parent=RA, **za, **both)
    F = Fit(t=(fit("mc2").t + fit("index").t) / 2)
    w = max(skeleton(*bpm("FJ2314", F)) + skeleton(*bpm("FJ2332", F)), key=lambda q: q[:, 2].max())
    w = w if w[0, 2] > w[-1, 2] else w[::-1]
    print("radialis indicis", w[0, :3].round(1), w[-1, :3].round(1))
    m = route([on(DA, (282, -27, 835)), (281, -34, 824)] + list(w[2:-1:3, :3]) + [d[2][0, :3]], .9, clear=["Second metacarpal bone.l"], gap=.5, stiff=.4)
    add("Radialis indicis artery", tree(np.vstack([m[:-1], d[2]])), PP, "Arteria radiale dell'indice", "Arteria radialis indicis",
        "Ramo dell'arteria radiale o della principale del pollice che percorre il lato radiale dell'indice fino al polpastrello.", source="FJ2314 e FJ2332, FMA22819", parent=RA, **both)
    add(PP[:-2], tree(*d[3:]), PP, "Arterie digitali palmari proprie", "Arteriae digitales palmares propriae",
        "Continuano le arterie digitali palmari comuni sui lati delle dita vicini fra loro, accanto ai nervi omonimi, e si uniscono nel polpastrello.",
        replaces=[PP], parent=R.by[PP].get("parent") or "Superficial palmar arch.l", **za, **both)
    FE, PO, SM = "Femoral artery.l", "Popliteal artery.l", "Superior medial genicular artery.l"
    F = fit("femur")
    w = skeleton(*bpm("FJ2069", F))
    m, d = nearest_first(w[0], FE)
    print("descending genicular gap %.1f" % d, m[0, :3].round(1), m[-1, :3].round(1), len(w), "end to medial genicular %.1f" % np.linalg.norm(on(SM, m[-1, :3]) - m[-1, :3]))
    m = np.vstack([[[*on(FE, m[0, :3]), 1]], m[1:]])
    m = route(m[:, :3], np.linspace(1.0, .5, len(m)), clear=["Femur.l"], gap=.5, stiff=.4)
    cs = [m] + [np.vstack([[[*on(m, q[0, :3]), .6]], taper(q[1:], .6, .35)]) for q in (nearest_first(x, m)[0] for x in w[1:])]
    cs = [m] + [q for q in cs[1:] if np.linalg.norm(np.diff(q[:, :3], axis=0), axis=1).sum() > 28]
    k = m[len(m) // 4, :3]
    cs.append(route([k, k + A([-9, 9, -30]), (28, 24, 480), (27, 28, 440), (28, 30, 405)], [.7, .65, .55, .45, .3], stiff=.4))
    add("Descending genicular artery", tree(*cs), SM, "Arteria discendente del ginocchio", "Arteria descendens genus",
        "Lascia l'arteria femorale poco prima dello iato degli adduttori. Il ramo safeno accompagna il nervo safeno, i rami articolari attraversano il vasto mediale e raggiungono la rete del ginocchio.",
        source="FJ2069, FMA22508", parent=FE, **both)
    AT = "Anterior tibial artery.l"
    F = fit("tibia")
    m, d = nearest_first(bp("FJ2066", F), AT)
    print("anterior tibial recurrent gap %.1f" % d, m[0, :3].round(1), m[-1, :3].round(1))
    m = np.vstack([[[*on(AT, m[0, :3]), .8]], m[1:]])
    m = m[m[:, 2] < 425]
    m = route(m[:, :3], np.linspace(.8, .4, len(m)), clear=["Tibia.l", "Fibula.l"], gap=.3, stiff=.4)
    add("Anterior tibial recurrent artery", tree(m), AT, "Arteria ricorrente tibiale anteriore", "Arteria recurrens tibialis anterior",
        "Ramo dell'arteria tibiale anteriore appena questa ha superato la membrana interossea. Risale nel muscolo tibiale anteriore e contribuisce alla rete della rotula.",
        source="FJ2066, FMA43908", parent=AT, **both)
    PV = "Popliteal vein.l"
    ar, ve = [], []
    for nm, pts in (("Medial head of gastrocnemius.l", [(66, 62, 462), (56, 66, 440), (52, 68, 415), (52, 70, 385)]), ("Lateral head of gastrocnemius.l", [(82, 62, 462), (92, 66, 440), (96, 68, 415), (97, 70, 385)])):
        q = [surf(nm).near(p) for p in pts[1:]]
        print(nm, [(x[0].round(0).tolist(), round(float(x[2]), 1)) for x in q])
        p = [pts[0]] + [x[0] - x[1] * 2.0 for x in q]
        o = on(PO, (73, 52, 474))
        c = route([o] + p, [1.1, 1.05, .95, .8, .4], stiff=.5, ends=(True, True))
        ar.append(c)
        i = len(c) // 2
        s_ = -1 if "Medial" in nm else 1
        ar.append(route([c[i, :3], c[i, :3] + A([s_ * 6, 4, -14]), c[i, :3] + A([s_ * 9, 5, -36])], [.6, .5, .3]))
        for h in (1, -1):
            v = side(c, 1.9 * h, (1, .3, 0))
            v[:, 3] = np.linspace(1.0, .45, len(v))
            ve.append(np.vstack([[[*on(PV, (76, 60, 462)), 1.1]], v[2:]]))
    add("Sural arteries", tree(*ar), PO, "Arterie surali", "Arteriae surales",
        "Due arterie principali che nascono dietro l'articolazione del ginocchio ed entrano ciascuna in un capo del gastrocnemio. Sono arterie terminali per il muscolo.", parent=PO, **both)
    add("Sural veins", tree(*ve), PV, "Vene surali", "Venae surales",
        "Vene satelliti delle arterie surali: portano il sangue dei due capi del gastrocnemio alla vena poplitea.", parent=PV, **both)


# ------------------------------------------------------------------ lymphatic system

def centres(name):
    v, f = R.mesh(name)
    lab = components(len(v), f)
    c = A([v[lab == k].mean(0) for k in np.unique(lab)])
    return c[np.argsort(-c[:, 2])]


def along(name, p, off, z=None):
    """Point beside a vessel: its centre line near p moved by `off`."""
    return on(name, p) + A(off, float)


LY = dict(system="Linfatico", tissue="Vessel")
BONES = ["Vertebra C%d" % i for i in range(5, 8)] + ["Vertebra T%d" % i for i in range(1, 13)] + ["Vertebra L%d" % i for i in range(1, 6)]


@section
def ducts():
    N = "Lateral aortic nodes"
    kw = dict(region="Torace", **LY)
    A1, AA = "Thoracic aorta", "Abdominal aorta"
    p = [(-2.4, -10.5, 1124), (-2.6, -8, 1144), (-3, -6, 1164), (-4, 2, 1185), (-4, 10, 1210), (-4, 19, 1240), (-4, 27, 1272), (-3.5, 30, 1300), (-1, 30, 1322), (4, 27, 1342), (8, 22, 1362), (11, 19, 1385), (12.5, 14, 1408),
         (15, 9, 1428), (20, 3, 1437), (26, -5, 1435), (30, -12, 1425), (28, -17, 1414)]
    c = route(p, 1.5, clear=[surf(BONES), A1, AA, "Azygos vein", "Trachea", "Left subclavian artery", "Left common carotid artery"], gap=.35, stiff=.5, rounds=50)
    d = c[:, :3]
    print("thoracic duct %.0f mm" % np.linalg.norm(np.diff(d, axis=0), axis=1).sum())
    add("Thoracic duct", bead(d, 1.5, 18, 19.0), N, "Dotto toracico", "Ductus thoracicus",
        "Il più grande vaso linfatico, lungo 38-45 cm nell'adulto. Sale fra l'aorta e la vena azygos, passa a sinistra all'altezza di T5 e sbocca nell'angolo venoso sinistro. "
        "Porta al sangue la linfa di tutto il corpo, tranne quella della metà superiore destra.", **kw)
    kw["region"] = "Addome"
    RA_, VC = "Right renal artery", "Inferior vena cava (abdominal part)"
    c = route([d[0], (-2.2, -13, 1115), (-1.8, -16, 1105), (-1.6, -17.7, 1098), (-1.6, -19, 1089), (-1.6, -19.8, 1081)], [1.4, 1.4, 2.3, 2.9, 2.6, 1.5], clear=[surf(BONES), AA, VC], gap=.25, stiff=.3, rounds=16)
    add("Cisterna chyli", pipe(c, 24, .5), N, "Cisterna del chilo", "Cisterna chyli",
        "Dilatazione all'inizio del dotto toracico, davanti alle prime due vertebre lombari, dietro e a destra dell'aorta. Vi confluiscono i tronchi lombari e quello intestinale; non è presente in tutti.",
        parent="Thoracic duct", **kw)
    e = c[-1, :3]
    t = thread([e, (-8, -18, 1074), (-16, -14, 1067), (-21, -14, 1058)], 1.0, [surf(BONES), VC, AA, "Psoas major.r"], gap=.2)
    add("Right lumbar lymphatic trunk", bead(t[:, :3], 1.0, 14), N, "Tronco linfatico lombare destro", "Truncus lymphaticus lumbalis dexter",
        "Raccoglie la linfa dell'arto inferiore destro, della pelvi, del rene e del testicolo o dell'ovaio dai linfonodi lombari destri, e sale dietro la vena cava fino alla cisterna del chilo.", parent="Cisterna chyli", **kw)
    t = thread([e, (5, -18, 1075), (14, -17, 1067), (20, -20, 1058)], 1.0, [surf(BONES), VC, AA, "Psoas major.l"], gap=.2)
    add("Left lumbar lymphatic trunk", bead(t[:, :3], 1.0, 14), N, "Tronco linfatico lombare sinistro", "Truncus lymphaticus lumbalis sinister",
        "Porta alla cisterna del chilo la linfa dei linfonodi lombari sinistri, passando dietro l'aorta.", parent="Cisterna chyli", **kw)
    t = thread([c[len(c) // 2, :3], (-1.6, -25, 1099), (-1.2, -34, 1101), (0, -37, 1109)], .9, [surf(BONES), AA, VC, "Coeliac trunk", "Superior mesenteric artery", "Left renal vein", RA_], gap=.2)
    add("Intestinal lymphatic trunk", bead(t[:, :3], .9, 14), N, "Tronco linfatico intestinale", "Truncus lymphaticus intestinalis",
        "Riunisce la linfa di stomaco, intestino, pancreas, milza e fegato dai linfonodi celiaci e mesenterici superiori. Dopo i pasti contiene il chilo, lattescente per i grassi assorbiti.", parent="Cisterna chyli", **kw)
    kw["region"] = "Collo"
    ends = {"l": d[-1], "r": A([-27, -16, 1413.0])}
    x = route([(-28, -8, 1427), (-28.5, -12, 1420), ends["r"]], 1.1, stiff=.3)
    add("Right lymphatic duct", bead(x[:, :3], 1.15, 18, 9), N, "Dotto linfatico destro", "Ductus lymphaticus dexter",
        "Tronco lungo poco più di un centimetro che sbocca nell'angolo venoso destro. Raccoglie la linfa della metà destra della testa, del collo e del torace e dell'arto superiore destro.", **kw)
    for s, sg, w, la in (("l", 1, "sinistro", "sinister"), ("r", -1, "destro", "dexter")):
        E = "Left " if sg > 0 else "Right "
        par = "Thoracic duct" if sg > 0 else "Right lymphatic duct"
        st = d[-4] if sg > 0 else x[0, :3]
        J, SV = "Internal jugular vein." + s, E + "subclavian vein"
        t = thread([free(on(J, (sg * 29, -8, 1484)) + A([sg * 1, -6.5, 0]), [J, "Sternocleidomastoid muscle." + s], 1.2), on(J, (sg * 30, -14, 1465)) + A([sg * 3, -6.5, 0]), on(J, (sg * 28, -18, 1442)) + A([sg * 5, -3, 0]), st], [.7, .8, .9, .95], [J, "Sternocleidomastoid muscle." + s, E + "common carotid artery"], gap=.3)
        add(E + "jugular lymphatic trunk", bead(t[:, :3], .9, 14), N, "Tronco linfatico giugulare " + w, "Truncus lymphaticus jugularis " + la,
            "Scende accanto alla vena giugulare interna e porta la linfa della testa e del collo dai linfonodi cervicali laterali profondi.", parent=par, **kw)
        t = thread([(sg * 98, -4, 1406), (sg * 76, -4, 1412), (sg * 56, -7, 1417), (sg * 40, -11, 1419), st], .9, [SV, "Clavicle." + s, "Subclavius muscle." + s, E + "subclavian artery", "First rib." + s, "Scalenus anterior muscle." + s], gap=.3)
        add(E + "subclavian lymphatic trunk", bead(t[:, :3], .9, 14), N, "Tronco linfatico succlavio " + w, "Truncus lymphaticus subclavius " + la,
            "Raccoglie la linfa dell'arto superiore e della parete del torace dai linfonodi ascellari apicali e segue la vena succlavia.", parent=par, **kw)
        q = [(sg * 15.5, 5, 1376), (sg * 17, 3, 1392), (sg * 19, 0, 1408), (sg * 24, -5, 1422), st]
        if sg > 0:  # between the trachea and the arch, then along the common carotid artery
            t = thread([(12, 7, 1360), (12.5, 3, 1376), (13, 0, 1392), (15, -2, 1408), (21, -6, 1420), st], .85, ["Trachea", "Aortic arch", "Left common carotid artery", "Left subclavian artery",
                       "Brachiocephalic trunk", "Left brachiocephalic vein", "Superior lobe of left lung", "Left pulmonary artery", "Oesophagus"], gap=.15, step=1.3)
        else:
            t = route(q, .9, clear=["Trachea", E + "common carotid artery", "Brachiocephalic trunk"], gap=.4)
        add(E + "bronchomediastinal lymphatic trunk", bead(t[:, :3], .9, 14), N, "Tronco linfatico broncomediastinico " + w, "Truncus lymphaticus bronchomediastinalis " + la,
            "Sale accanto alla trachea e porta la linfa di polmoni, cuore e mediastino dai linfonodi tracheobronchiali.", parent=par, **dict(kw, region="Torace"))


_SKIN = []


def skin():
    """Outer face of the skin: the patches are slabs, and only the faces that
    look at the open air count. Without hairs and urogenital region: they
    hide the inner side of the thighs, and the second is of one body only."""
    if not _SKIN:
        names = [n for n, o in R.by.items() if "9: Regions of human body" in o["collections"] and o.get("vcount")
                 and not re.search("hairs|urogenital", n, re.I)]
        v, f = join(*(R.mesh(n) for n in names))
        every = BVHTree.FromPolygons(v.tolist(), f.tolist())
        t = v[f]
        n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
        big = np.linalg.norm(n, axis=1) > 1e-6
        f, t, n = f[big], t[big], unit(n[big])
        k = np.arange(48) + .5
        a, b = np.arccos(1 - k / 24), np.pi * (1 + 5 ** .5) * k
        rays = [Vector(x) for x in np.c_[np.cos(b) * np.sin(a), np.sin(b) * np.sin(a), np.cos(a)]]
        air = [sum(every.ray_cast(Vector(c), u)[0] is None for u in rays) >= 1 for c in t.mean(1) + n * .15]
        s = Surf.__new__(Surf)
        s.v, s.f = v, f[A(air)]
        s.b = BVHTree.FromPolygons(v.tolist(), s.f.tolist())
        _SKIN.append(s)
    return _SKIN[0]


def under_skin(c, r, fascia, gap=.6, best=2.6, least=1.6, rounds=30):
    """A subcutaneous path between the fascia and the skin: `best` mm deep
    where there is room; where the two nearly touch the skin wins (`least`).
    In the groin the female skin folds in beside the labium majus, farther
    from the middle than the male skin: there the path keeps to its side."""
    s, ss, x = skin(), [surf(n) for n in fascia], A(c, float)[:, :3]
    x = resample(x, max(6, int(np.linalg.norm(np.diff(x, axis=0), axis=1).sum() / 3.5)))
    side_of = lambda z: np.interp(z, [745, 785, 812, 835], [0, 34, 36, 30], left=0, right=0)  # noqa: E731

    def sink(p, deep):
        q, m, _ = s.near(p)
        return q - m * deep if (p - q) @ m > -deep else p
    for k in range(rounds):
        if k < rounds - 4:  # the last rounds only settle
            x[1:-1] += .4 * ((x[:-2] + x[2:]) / 2 - x[1:-1])
        for i in range(len(x)):
            p = x[i]
            if 0 < i < len(x) - 1:
                p = A([max(p[0], side_of(p[2])), p[1], p[2]])
            p = sink(p, best)
            for h in ss:
                q, m, d = h.near(p)
                if (p - q) @ m < r + gap and d < 12:
                    p = q + m * (r + gap)
            x[i] = sink(p, least)
    # Skin and fascia together leave sharp bends where they nearly touch:
    # straighten them, the fascia giving way a little and the skin never.
    around = [A(u) * r * 1.3 for u in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
    for k in range(44):
        y = x.copy()
        for _ in range(4 if k < 34 else 1 if k < 38 else 0):
            y[1:-1] += .5 * ((y[:-2] + y[2:]) / 2 - y[1:-1])
        for i in range(1, len(x) - 1):
            for h in ss:
                q, m, d = h.near(y[i])
                if (y[i] - q) @ m < r and d < 12:
                    y[i] += .25 * (q + m * r - y[i])
            y[i] = sink(y[i], least)
            if k >= 34:  # not only the middle line: its whole girth
                for u in around:
                    y[i] = sink(y[i] + u, .6) - u
        x = y
    return x


@section
def lymph_limbs():
    FL = ["Crural fascia.l", "Fascia lata.l"]
    FA = ["Brachial fascia.l", "Antebrachial fascia.l"]
    both = dict(both_sides=True, **LY)

    def bundle(v, dists, up, fascia, seed, end):
        """Collectors running beside a superficial vein, outside the fascia."""
        out = []
        for i, d in enumerate(dists):
            c = dense(v, 9.0)
            n = len(c)
            t = np.linspace(0, 1, n)
            w = np.interp(t, [0, .06, .85, 1], [.45, 1, 1, .3])
            u = A([np.interp(t, np.linspace(0, 1, len(up)), A(up, float)[:, k]) for k in range(3)]).T
            c[:, :3] += unit(u) * (d * w)[:, None]
            c = rough(c, 1.3, 46, seed + i)
            p = c[:, :3]
            p = np.vstack([p[:-2], end[i % len(end)]])
            c = route(p[::2] if len(p) % 2 else np.vstack([p[::2], p[-1:]]), .6, clear=fascia, gap=.6, step=5, rounds=14, stiff=.4)
            out.append(bead(under_skin(c, .62, fascia), .62, 6, 17))
        return out

    IN = centres("Inferior superficial inguinal nodes.l")
    G = line("Great saphenous vein.l")
    med = bundle(G, (-15, -9, -3.5, 3.5, 9), [(0, 1, 0), (0, 1, 0), (.3, 1, 0), (.8, .6, 0), (1, .2, 0)], FL, 1, end=IN)
    S_, PN = line("Small saphenous vein.l"), centres("Superficial popliteal nodes.l")
    lat = bundle(S_, (-6, 5), [(1, 0, 0), (1, 0, 0)], FL, 20, end=PN)
    add("Superficial lymphatic vessels of lower limb", join(*med, *lat), "Inferior superficial inguinal nodes.l", "Vasi linfatici superficiali dell'arto inferiore",
        "Vasa lymphatica superficialia membri inferioris",
        "Decorrono nel tessuto sottocutaneo sopra la fascia. Il gruppo mediale segue la vena grande safena fino ai linfonodi inguinali superficiali, quello laterale segue la piccola safena fino ai linfonodi poplitei.",
        region="Arto inferiore", **both)
    DP, DI = centres("Deep popliteal nodes.l"), centres("(Proximal deep inguinal node).l")[0]
    out = []
    for n, d, u in (("Posterior tibial artery.l", 3.0, (1, .4, 0)), ("Fibular artery.l", 2.6, (-1, .3, 0)), ("Anterior tibial artery.l", 2.8, (-1, 0, 0))):
        c = dense(line(n), 8.0)
        c = c if c[0, 2] > c[-1, 2] else c[::-1]
        p = np.vstack([DP[-1], side(c, d, u)[1:, :3]])
        out.append(bead(route(p, .6, step=5, rounds=6)[:, :3], .62, 6, 17))
    pv, fv = line("Popliteal vein.l"), line("Femoral vein.l")
    for s_, u1, u2 in ((1, (1, .3, 0), (1, .2, 0)), (-1, (-1, .3, 0), (-1, 0, 0))):
        a, b = side(pv, 5.8, u1)[:, :3], side(fv, 6.2, u2)[:, :3]
        p = np.vstack([DP[0], a[a[:, 2] > DP[0][2] + 12], b[(b[:, 2] > 585) & (b[:, 2] < 838)], DI])
        out.append(bead(route(p, .65, clear=["Femoral artery.l", "Popliteal artery.l"], gap=.4, step=6, rounds=14)[:, :3], .68, 6, 17))
    add("Deep lymphatic vessels of lower limb", join(*out), "Deep popliteal nodes.l", "Vasi linfatici profondi dell'arto inferiore", "Vasa lymphatica profunda membri inferioris",
        "Accompagnano sotto la fascia i vasi tibiali e fibulari fino ai linfonodi poplitei profondi, poi i vasi femorali fino ai linfonodi inguinali profondi.", region="Arto inferiore", **both)
    CU, IC = centres("Cubital nodes.l"), centres("Infraclavicular nodes.l")
    B_, C_ = line("Basilic vein.l"), line("Cephalic vein.l")
    lax = A([[148, -4, 1316], [150, -3, 1322]])
    m = bundle(B_, (-9, -4, 4, 9), [(1, .3, 0), (.6, 1, 0), (.5, 1, 0)], FA, 40, end=lax)
    l = bundle(C_, (-7, 5, 10), [(1, .2, 0), (.6, .8, 0), (1, .3, .3)], FA, 60, end=IC[-2:])
    add("Superficial lymphatic vessels of upper limb", join(*m, *l), "Cubital nodes.l", "Vasi linfatici superficiali dell'arto superiore", "Vasa lymphatica superficialia membri superioris",
        "Salgono dalla mano nel tessuto sottocutaneo. Il gruppo mediale segue la vena basilica verso i linfonodi ascellari laterali; quello laterale segue la vena cefalica fino ai linfonodi infraclavicolari e ascellari.",
        region="Arto superiore", **both)
    BN = centres("Brachial nodes.l")
    out = []
    br = dense(line("Brachial artery.l"), 8.0)
    for n, u in (("Radial artery.l", (-1, .2, 0)), ("Ulnar artery.l", (1, .2, 0))):
        c = dense(line(n), 8.0)
        p = np.vstack([[205, 8, 1132], side(c, 2.8, u)[1:, :3]])
        out.append(bead(route(p, .6, step=5, rounds=6)[:, :3], .6, 6, 17))
    p = np.vstack([side(br, 4.2, (-1, -.6, 0))[1:, :3][::-1], BN[0]])
    p[0] = (205, 8, 1132)
    p = np.vstack([p, [(134, -4, 1362), (122, -3, 1378), (108, -5, 1392)]])
    p = p[np.r_[True, np.linalg.norm(np.diff(p, axis=0), axis=1) > 3]]
    out.append(bead(route(p, .65, clear=["Brachial artery.l", "Axillary vein.l"], gap=.4, step=6, rounds=14)[:, :3], .68, 6, 17))
    add("Deep lymphatic vessels of upper limb", join(*out), "Brachial nodes.l", "Vasi linfatici profondi dell'arto superiore", "Vasa lymphatica profunda membri superioris",
        "Seguono sotto la fascia le arterie radiale, ulnare e brachiale, attraversano i linfonodi brachiali e raggiungono i linfonodi ascellari.", region="Arto superiore", **both)


@section
def lymph_trunk():
    both = dict(both_sides=True, **LY)
    wall = [n for n in ("External abdominal oblique muscle.l", "Sternocostal head of pectoralis major muscle.l", "Clavicular head of pectoralis major muscle.l", "(Abdominal part of pectoralis major muscle).l",
                        "Serratus anterior muscle.l", "Rectus sheath.l", "Rectus abdominis muscle.l", "Fascia lata.l", "Inguinal ligament.l", "Latissimus dorsi muscle.l", "Ascending part of trapezius muscle.l",
                        "Transverse part of trapezius muscle.l", "Teres major muscle.l", "Posterior layer of thoracolumbar fascia.l", "Gluteus maximus muscle.l", "Gluteus medius muscle.l",
                        "Tensor fasciae latae.l", "Infraspinatus muscle.l") if n in R.by]
    print("trunk wall:", len(wall))
    W = surf(wall)
    ax, pa = centres("Anterior axillary nodes.l"), centres("Posterior axillary nodes.l")
    ing = centres("Superolateral superficial inguinal nodes.l")

    def out_at(deg, z, lift=2.4):
        """Point over the muscles of the trunk: 0 front, 90 left, 180 back."""
        t = np.radians(deg)
        u = A([np.sin(t), -np.cos(t), 0])
        o = A([0, 10, z])
        d = []
        for a_ in (-3, 0, 3):
            h = W.b.ray_cast(Vector(o + u * 260 + A([0, 0, a_])), Vector(-u))[0]
            if h is not None:
                d.append((A(h) - o) @ u)
        return o + u * ((max(d) if d else 105) + lift)

    def collector(pts, ends, seed, up=True):
        """Over the fascia through (angle, z), then to the nodes `ends`; to
        the axilla it bends round the free lower border of the muscle."""
        q = A([out_at(*p) for p in pts])
        c = resample(q, max(6, int(np.linalg.norm(np.diff(q, axis=0), axis=1).sum() / 5)))
        c = rough(np.c_[c, np.ones(len(c))], 1.8, 34, seed)[:, :3]
        for _ in range(6):
            for k in range(len(c)):
                p, m, d = W.near(c[k])
                c[k] = p + m * 2.0 if d > 3.2 or depth(W, c[k]) < 1.6 else c[k]
            c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
        t = thread([c[-1], *ends], .6, [W, "Pectoralis minor muscle.l", "Axillary vein.l"], gap=.9, step=2.2, pad=16)[:, :3]
        return bead(np.vstack([c[:-1], t]), .62, 6, 17)
    out = []
    lo = sorted(ax, key=lambda q: q[2])
    for k, (pts, e) in enumerate((
            (((6, 1072), (18, 1112), (34, 1160), (50, 1205), (62, 1245), (68, 1272)), lo[0]),
            (((24, 1058), (40, 1105), (56, 1155), (68, 1205), (73, 1250), (74, 1276)), lo[1]),
            (((6, 1160), (20, 1190), (38, 1222), (54, 1250), (64, 1270)), lo[0]),
            (((6, 1235), (20, 1250), (38, 1262), (54, 1268), (65, 1274)), lo[1]),
            (((6, 1312), (20, 1312), (34, 1303), (46, 1290), (58, 1278), (66, 1276)), lo[2]))):
        out.append(collector(pts, [e], k))
    po = sorted(pa, key=lambda q: q[2])
    for k, (pts, e) in enumerate((
            (((62, 1062), (74, 1110), (82, 1165), (88, 1215), (90, 1255)), po[1]),
            (((172, 1070), (152, 1110), (132, 1160), (114, 1210), (102, 1250), (97, 1268)), po[0]),
            (((174, 1150), (156, 1180), (136, 1215), (116, 1245), (103, 1266)), po[1]),
            (((174, 1240), (158, 1250), (138, 1260), (118, 1268), (105, 1272)), po[2]))):
        out.append(collector(pts, [e], 20 + k))
    for k, (pts, e) in enumerate((
            (((5, 1005), (12, 965), (22, 930), (33, 900)), ing[0]), (((20, 1012), (30, 970), (36, 930), (42, 900)), ing[1]), (((40, 1016), (48, 975), (50, 935), (48, 902)), ing[2]),
            (((168, 1022), (140, 1012), (112, 995), (84, 965), (62, 930), (52, 905)), ing[0]), (((165, 960), (138, 952), (112, 940), (86, 925), (66, 905), (56, 890)), ing[1]))):
        out.append(collector(pts, [e], 9 + k))
    add("Superficial lymphatic vessels of trunk", join(*out), "Anterior axillary nodes.l", "Vasi linfatici superficiali del tronco", "Vasa lymphatica superficialia trunci",
        "Raccolgono la linfa della pelle del petto, dell'addome, del fianco e del dorso. All'incirca il livello dell'ombelico segna il confine: sopra si dirigono ai linfonodi ascellari, sotto ai linfonodi inguinali superficiali.", region="Torace", **both)
    EI, CI = "External iliac artery.l", "Common iliac artery.l"
    ei, ci = line(EI), line(CI)
    out = []
    dn = centres("(Medial lacunar node).l")[0]
    for d, u, e in ((8.2, (-1, -.2, .3), dn), (8.2, (-.3, -1, .2), centres("(Intermediate lacunar node).l")[0]), (8.2, (.45, -.9, .1), centres("(Lateral lacunar node).l")[0])):
        c = np.vstack([side(ci, d + 2.4, u)[1:, :3], side(ei, d, u)[2:-1, :3], e])
        top = A([19.5, -28, 1048]) if u[0] >= 0 else A([4, -42, 1036])
        c = np.vstack([top, c])
        out.append(bead(route(c, .7, clear=[EI, CI, "External iliac vein.l", "Common iliac vein.l", "Psoas major.l"], gap=.4, step=5, rounds=24, deep=20)[:, :3], .7, 6, 17))
    g = line("Internal iliac artery.l")
    c = np.vstack([side(g, 7.2, (-1, -.2, 0))[1:, :3], [(25, 22, 918), (24, 28, 900)]])
    out.append(bead(route(np.vstack([[21, -20, 984], c]), .65, clear=["Internal iliac artery.l", "Internal iliac vein.l", "Psoas major.l"], gap=.4, step=5, rounds=24, deep=20)[:, :3], .65, 6, 17))
    add("Iliac lymphatic vessels", join(*out), "Medial external iliac nodes.l", "Vasi linfatici iliaci", "Plexus lymphatici iliaci",
        "Catene di vasi attorno alle arterie iliache: collegano i linfonodi inguinali, iliaci esterni e interni ai linfonodi iliaci comuni e lombari.", region="Pelvi", **both)
    AA, VC = "Abdominal aorta", "Inferior vena cava (abdominal part)"
    zs = np.linspace(1048, 1150, 12)
    ao = A([on(AA, (8, -25, z)) for z in zs])
    vc = A([on(VC, (-10, -25, z)) for z in zs])
    cs = [ao + A([12.5, 0, 0]), ao + A([0, -11.6, 0]), vc + A([-11.8, 1, 0]), (ao + vc) / 2 + A([-.2, -5.5, 0])]
    out = [bead(route(rough(np.c_[c, np.ones(12)], .8, 40, i)[:, :3], .65, clear=[AA, VC], gap=.4, step=6, rounds=10)[:, :3], .65, 6, 17) for i, c in enumerate(cs)]
    ac = lambda a, b, k: [cs[a][k], (cs[a][k] + cs[b][k]) / 2 + A([0, -3, 1]), cs[b][k]]  # noqa: E731
    for k in (2, 5, 8):
        for a, b in ((0, 1), (1, 3), (3, 2)):
            out.append(bead(route(ac(a, b, k), .5, clear=[AA, VC], gap=.3, step=4, rounds=14)[:, :3], .5, 6, 11))
    add("Lumbar lymphatic plexus", join(*out), "Lateral aortic nodes", "Plesso linfatico lombare", "Plexus lymphaticus lumbalis",
        "Rete di vasi che unisce i linfonodi attorno all'aorta e alla vena cava inferiore. Riceve la linfa degli arti inferiori, della pelvi, dei reni e dei testicoli o delle ovaie e la porta ai tronchi lombari.", region="Addome", **LY)
    J = line("Internal jugular vein.l")
    out = []
    for d, u in ((5.0, (.8, -.8, 0)), (5.4, (-.2, -1, 0))):
        c = side(sect(J, (31, 1, 1524), (29, -14, 1452)), d, u)[:, :3]
        nk = ["Internal jugular vein.l", "External carotid artery.l", "Internal carotid artery.l", "Left common carotid artery", "Sternocleidomastoid muscle.l"]
        c[0], c[-1] = free(c[0], nk, 1.0), free(c[-1], nk, 1.0)
        out.append(bead(thread(np.vstack([c[:-1:2], c[-1:]]), .55, nk, gap=.25, step=1.5, pad=9)[:, :3], .58, 6, 13))
    add("Deep lymphatic vessels of neck", join(*out), "Jugulodigastric node.l", "Vasi linfatici profondi del collo", "Vasa lymphatica profunda colli",
        "Catena di vasi lungo la vena giugulare interna che attraversa i linfonodi cervicali laterali profondi e continua nel tronco giugulare.", region="Collo", **both)
    I = np.vstack([[(25, -38, 1382), (24, -50, 1371)], centres("Parasternal nodes.l") + A([0, .8, 0])])
    add("Parasternal lymphatic vessels", bead(route(I, .55, clear=["Body of sternum"], gap=.3, step=4, rounds=5, stiff=.2)[:, :3], .58, 6, 15), "Parasternal nodes.l", "Vasi linfatici parasternali", "Vasa lymphatica parasternalia",
        "Seguono i vasi toracici interni dietro le cartilagini costali, sul loro lato mediale, e collegano i linfonodi parasternali. Ricevono linfa anche dalla parte mediale della mammella.", region="Torace", **both)


@section
def lymph_nodes():
    AA, VC = "Abdominal aorta", "Inferior vena cava (abdominal part)"
    kw = dict(system="Linfatico")
    # Groups the source puts inside or on the wrong side of the great vessels.
    for n, x, y, it, la, d in (
            ("Lateral aortic nodes", 1, 0, "Linfonodi aortici laterali", "Nodi aortici laterales", "Lungo il fianco sinistro dell'aorta addominale. Ricevono la linfa del rene, della ghiandola surrenale e del testicolo o dell'ovaio sinistri e quella dei linfonodi iliaci comuni."),
            ("Pre-aortic nodes", 0, -1, "Linfonodi preaortici", "Nodi preaortici", "Davanti all'aorta addominale, attorno all'origine dei rami per i visceri. Ricevono la linfa dell'apparato digerente."),
            ("Lateral caval nodes", -1, 0, "Linfonodi cavali laterali", "Nodi cavales laterales", "Lungo il lato destro della vena cava inferiore. Ricevono la linfa del rene, della ghiandola surrenale e del testicolo o dell'ovaio destri.")):
        V = VC if "caval" in n else AA
        cs = []
        for i, q in enumerate(centres(n)):
            o = on(V, (-10 if V == VC else 8, -20, q[2]))
            r = 9.0 if V == VC else 9.6
            cs.append(o + A([x * (r + 3.2), y * (r + 3.0) + (2 if x else 0), 0]) + A([0 if x else (i % 2) * 3 - 1.5, 0, 0]))
        add(n, nodes(cs, (5.5, 8), seed=len(n), face=(-x, -y, 0), clear=[V, "Superior mesenteric artery", "Coeliac trunk", "Inferior mesenteric artery", "Left renal artery", "Right renal artery", "Left renal vein", "Right renal vein"]),
            n, it, la, d, replaces=[n], region="Addome", **kw)
    AV = "Axillary vein.l"
    both = dict(both_sides=True, **kw)
    for n, cs, it, la, d in (
            ("Apical axillary nodes", [(117, -4.5, 1390), (108, 5, 1398), (99, -7, 1402)], "Linfonodi ascellari apicali", "Nodi axillares apicales",
             "All'apice dell'ascella, accanto alla vena ascellare e medialmente al muscolo piccolo pettorale. Ricevono la linfa di tutti gli altri linfonodi ascellari e la inviano al tronco succlavio."),
            ("Central axillary nodes", [(136, 11, 1352), (130, 13, 1343), (139, 14, 1337), (131, 9, 1331)], "Linfonodi ascellari centrali", "Nodi axillares centrales",
             "Nel grasso al centro dell'ascella. Ricevono la linfa dei gruppi anteriore, posteriore e laterale e sono i più facili da palpare."),
            ("Lateral axillary nodes", [(147, -4, 1336), (150, -5, 1325), (156, -2, 1314)], "Linfonodi ascellari laterali", "Nodi axillares laterales",
             "Lungo la parte laterale della vena ascellare. Ricevono quasi tutta la linfa dell'arto superiore.")):
        add(n, nodes(cs, (5.5, 9), seed=len(n), clear=[AV, "Axillary artery.l", "Brachial artery.l"]), n + ".l", it, la, d, replaces=[n + ".l"], region="Arto superiore", **both)
    AS_ = ["Sternocleidomastoid muscle.l", "Internal jugular vein.l", "Omohyoid muscle.l", "Left common carotid artery", "Scalenus anterior muscle.l"]
    for s in "lr":
        e = {"l": "Left", "r": "Right"}[s]
        shove("Anterior inferior jugular nodes." + s, [n[:-2] + "." + s if n.endswith(".l") else n.replace("Left", e) for n in AS_],
              "Davanti alla vena giugulare interna, nella parte bassa del collo, sotto il muscolo sternocleidomastoideo. Fanno parte dei linfonodi cervicali laterali profondi inferiori.")
    VI = [VC, AA, "Duodenum", "Pancreas", "Superior mesenteric artery", "Superior mesenteric vein", "Left renal vein", "Jejunum", "Ileum"]
    shove("Right colic nodes", VI, "Lungo l'arteria colica destra. Ricevono la linfa del colon ascendente e la inviano ai linfonodi mesenterici superiori.")
    shove("Middle colic nodes", VI, "Lungo l'arteria colica media, nel mesocolon trasverso. Ricevono la linfa del colon trasverso e la inviano ai linfonodi mesenterici superiori.")
    add("Ileocolic nodes", nodes([free(p, VI + ["Psoas major.r"], 2.6) for p in ((-15, -30, 1045), (-24, -26, 1038), (-34, -20, 1031), (-44, -18, 1024))], (4.5, 6), seed=31, clear=[VC, "Duodenum", "Jejunum", "Ileum", "Superior mesenteric vein"]),
        "Ileocolic nodes", "Linfonodi ileocolici", "Nodi ileocolici", "Lungo l'arteria ileocolica. Ricevono la linfa della fine dell'ileo, del cieco e dell'appendice e la inviano ai linfonodi mesenterici superiori.",
        replaces=["Ileocolic nodes"], region="Addome", **kw)
    J, G = "Internal jugular vein.l", "Jugulodigastric node.l"
    vs = [J, "External carotid artery.l", "Internal carotid artery.l", "Sternocleidomastoid muscle.l"]
    P1 = [along(J, p, o) for p, o in (((31, 1, 1541), (6, 3, 0)), ((30, -1, 1522), (7, 3, 0)), ((29, -4, 1512), (6, 6, 0)), ((29, -6, 1502), (8, 1, 0)), ((29, -9, 1490), (7, 5, 0)), ((30, -13, 1476), (8, 2, 0)))]
    add("Superior deep lateral cervical nodes", nodes(P1, (6, 9), seed=2, clear=vs), G, "Linfonodi cervicali laterali profondi superiori", "Nodi cervicales laterales profundi superiores",
        "Lungo la parte superiore della vena giugulare interna, sotto il muscolo sternocleidomastoideo. Raccolgono la linfa di gran parte della testa.", region="Collo", **both)
    P1 = [along(J, p, o) for p, o in (((29, -8, 1500), (1, -9, 0)), ((29, -10, 1488), (2, -9, 0)))]
    add("Anterior superior jugular nodes", nodes(P1, (5, 7), seed=3, clear=vs), G, "Linfonodi giugulari superiori anteriori", "Nodi jugulares superiores anteriores",
        "Davanti alla vena giugulare interna, sotto il ventre posteriore del muscolo digastrico.", region="Collo", **both)
    add("Jugulo-omohyoid node", nodes([along(J, (30, -17, 1447), (5, -7, 0))], 8.5, seed=4, clear=vs), G, "Linfonodo giugulo-omoioideo", "Nodus juguloomohyoideus",
        "Sulla vena giugulare interna, appena sopra il tendine intermedio del muscolo omoioideo. Riceve linfa dalla lingua.", region="Collo", **both)
    SC = "Superficial anterior cervical nodes"
    lar = ["Hyoid bone", "Thyroid cartilage", "Cricoid cartilage"]
    add("Infrahyoid nodes", nodes([(-7, -36, 1488), (1, -38, 1489), (8, -36, 1487)], (3.5, 5), axis=(1, 0, 0), seed=5, clear=lar), SC, "Linfonodi infraioidei", "Nodi infrahyoidei",
        "Sulla membrana tiroioidea, sotto l'osso ioide. Ricevono la linfa della parte superiore della laringe.", region="Collo", **kw)
    add("Prelaryngeal nodes", nodes([(-2, -36, 1468), (3, -37, 1463)], (3.5, 5), seed=6, clear=lar), SC, "Linfonodi prelaringei", "Nodi prelaryngei",
        "Sul legamento cricotiroideo mediano, sopra l'istmo della tiroide. Ricevono la linfa della parte inferiore della laringe.", region="Collo", **kw)
    II, EI = "Internal iliac artery.l", "External iliac artery.l"
    pel = [II, EI, "Psoas major.l", "Internal iliac vein.l", "External iliac vein.l", "Common iliac artery.l", "Anterior division of internal iliac artery.l", "Posterior division of internal iliac artery.l", "Ureter.l"]
    pk = dict(both, region="Pelvi")
    add("Internal iliac nodes", nodes([(40, 0, 966), (27, -8, 962), (39, 8, 951), (22, 12, 948), (37, 14, 938), (26, 20, 928)], (6, 9), seed=7, clear=pel), "Medial external iliac nodes.l", "Linfonodi iliaci interni", "Nodi iliaci interni",
        "Attorno all'arteria iliaca interna e all'origine dei suoi rami. Ricevono la linfa dei visceri pelvici, del perineo e della regione glutea.", **pk)
    ps = surf("Psoas major.l")  # on its anteromedial face, beside the artery
    P1 = [(lambda q: q[0] + q[1] * 3.4)(ps.near(on(EI, p) + A([6, -11, 0]))) for p in ((42, -2, 958), (47, -2, 940), (51, -5, 922), (54, -16, 907))]
    add("Lateral external iliac nodes", nodes(P1, (6, 9), seed=8, clear=pel), "Medial external iliac nodes.l",
        "Linfonodi iliaci esterni laterali", "Nodi iliaci externi laterales", "Sul lato laterale dell'arteria iliaca esterna, sulla faccia anteromediale del muscolo psoas. Fanno parte della via di drenaggio dell'arto inferiore.", **pk)
    ab = dict(kw, region="Addome")
    ST = "Stomach"
    LV_ = mine("Liver")
    lg = [free(q, [ST, LV_, "Oesophagus", mine("Left gastric vein"), "Left gastric artery", "Coeliac trunk", "Pancreas"], 2.4) for q in ((5, -40, 1163), (11, -44, 1170), (16, -36, 1177), (12, -45, 1184), (19, -60, 1172))]
    add("Left gastric nodes", nodes(lg, (4.5, 6), seed=9, clear=[ST, "Left gastric artery", "Coeliac trunk"]), "Coeliac nodes",
        "Linfonodi gastrici sinistri", "Nodi gastrici sinistri", "Lungo l'arteria gastrica sinistra e la piccola curvatura fino al cardias. Ricevono la linfa di gran parte dello stomaco.", **ab)
    add("Left gastro-omental nodes", nodes([curvature(t) + A([0, 3.5, -7]) * k for t, k in ((-70, 1), (-55, 1), (-40, 1), (-25, .9))], (4.5, 6.5), axis=(1, 0, .5), seed=10, clear=[ST]), "Coeliac nodes",
        "Linfonodi gastroepiploici sinistri", "Nodi gastroomentales sinistri", "Sulla metà sinistra della grande curvatura dello stomaco, accanto ai vasi gastroepiploici sinistri. Drenano verso i linfonodi splenici.", **ab)
    hv = ["Common hepatic artery", "Pancreas", "Duodenum", "Gallbladder"]
    add("Hepatic nodes", nodes([(-2, -54, 1154), (-13, -62, 1152), (-27, -50, 1161), (-26, -48, 1171), (-13, -51, 1180)], (6, 8.5), seed=11, clear=hv), "Coeliac nodes", "Linfonodi epatici", "Nodi hepatici",
        "Nel legamento epatoduodenale, lungo l'arteria epatica e il coledoco. Ricevono la linfa di fegato, cistifellea e parte dello stomaco e del pancreas.", **ab)
    IM = "Inferior mesenteric artery"
    add("Inferior mesenteric nodes", nodes([free(along(IM, p, o), [IM, AA, "Inferior mesenteric vein", "Jejunum", "Ileum", "Duodenum", "Common iliac artery.l"], 2.6) for p, o in (((10, -32, 1056), (5, -4, 0)), ((17, -35, 1040), (5, 0, 0)), ((15, -33, 1022), (-5, -2, 0)), ((9, -28, 998), (5, -1, 0)))], (5, 7), seed=12, clear=[IM, AA, "Inferior mesenteric vein"]),
        "Pre-aortic nodes", "Linfonodi mesenterici inferiori", "Nodi mesenterici inferiores", "Attorno al tronco dell'arteria mesenterica inferiore. Ricevono la linfa del colon discendente, del sigma e della parte superiore del retto.", **ab)
    SR = "Superior anorectal artery"
    add("Superior anorectal nodes", nodes([along(SR, p, o) for p, o in (((-2, -6, 950), (4, 3, 0)), ((-15, 12, 925), (4, 3, 0)), ((-19, 28, 892), (5, 2, 0)), ((-18, 45, 880), (5, 1, 0)))], (4.5, 6.5), seed=13, clear=[SR, "Sacrum"]),
        "Pararectal nodes", "Linfonodi rettali superiori", "Nodi anorectales superiores", "Lungo l'arteria rettale superiore, dietro il retto. Ricevono la linfa del retto e la inviano ai linfonodi mesenterici inferiori.", **dict(kw, region="Pelvi"))
    # Source groups that lay inside the new stomach, spleen, liver and bowel.
    G_ = [ST, "Spleen", "Duodenum", "Pancreas", "Jejunum", "Ileum", "Transverse colon", "Gallbladder", LV_]
    ga = mine("Right gastro-omental artery")
    replant("Right gastro-omental nodes", [free(ga.near(curvature(t) + A([0, 0, -14]))[0] + A([0, 1, -5]), G_ + [ga, mine("Right gastro-omental vein")], 2.6) for t in (-156, -146, -136, -126, -117, -108, -99)],
            "Lungo la metà destra della grande curvatura dello stomaco, accanto ai vasi gastroepiploici destri. Ricevono la linfa dello stomaco e del grande omento e la inviano ai linfonodi pilorici.", region="Addome")
    shove("Right gastric nodes", G_[:4] + G_[7:], "Lungo la piccola curvatura dello stomaco, accanto ai vasi gastrici destri. Drenano verso i linfonodi epatici e celiaci.")
    shove("Splenic nodes", G_ + [mine("Splenic artery"), mine("Splenic vein")], "Presso l'ilo della milza, accanto ai vasi splenici. Ricevono la linfa della milza, del fondo dello stomaco e della coda del pancreas.")
    gut_ = ["Jejunum", "Ileum", "Ascending colon", "Transverse colon", "Descending colon", "Sigmoid colon", "Duodenum", "Psoas major.r", "Psoas major.l", "Stomach"]
    shove("Left colic nodes", gut_, "Lungo l'arteria colica sinistra. Ricevono la linfa del colon discendente e la inviano ai linfonodi mesenterici inferiori.")
    shove("Paracolic superior mesenteric nodes", gut_, "Lungo il margine interno del colon, vicino all'arcata marginale. Ricevono la linfa della parete del colon.")
    ap, me = now("Appendicular artery"), now("Meso-appendix")
    cs = []
    for q in ((-55, -18, 962), (-50, -16, 951), (-44, -13, 940)):
        cs.append(free(me.near(q)[0], ["Vermiform appendix", "Ileum", "Ascending colon", "Psoas major.r", "External iliac artery.r", "External iliac vein.r", "Omental appendices", ap], 1.9, 12))
    replant("Appendicular nodes", cs, "Pochi linfonodi nel mesoappendice, lungo l'arteria appendicolare. Ricevono la linfa dell'appendice e la inviano ai linfonodi ileocolici.", region="Addome")
    ms, cs = now("Mesentery"), []
    for q in centres("Juxta-intestinal mesenteric nodes"):  # in the fold, near the border of the bowel
        p_, m_, _ = ms.near(q)
        cs.append(free(p_ - m_ * .9, ["Jejunum", "Ileum", "Transverse colon", "Descending colon", "Sigmoid colon"], 2.3, 14))
    print("juxta-intestinal nodes to the fold: %.1f mm at most" % max(ms.near(q)[2] for q in cs))
    replant("Juxta-intestinal mesenteric nodes", cs, "Nel mesentere, vicino alla parete di digiuno e ileo, fra le arcate vascolari. Sono il primo filtro della linfa e dei grassi assorbiti dall'intestino tenue.", region="Addome")
    add("Inferior pancreaticoduodenal nodes", nodes([(-14, -48, 1103), (-23, -45, 1099), (-30, -38, 1101)], (4.5, 6), axis=(1, 0, 0), seed=14, clear=["Pancreas", "Duodenum", "Superior mesenteric vein"]), "Superior pancreaticoduodenal nodes",
        "Linfonodi pancreaticoduodenali inferiori", "Nodi pancreaticoduodenales inferiores", "Fra la parte inferiore della testa del pancreas e il duodeno. Drenano verso i linfonodi mesenterici superiori.", **ab)


# ------------------------------------------------------------------ run

if __name__ == "__main__":
    want = [s for s in os.environ.get("VASI_SECT", "").split(",") if s]
    for name, fn in SECT.items():
        if not want or name in want:
            t0 = time.time()
            fn()
            print("--- %s: %.1f s" % (name, time.time() - t0), flush=True)
    if "VASI_TRIAL" in os.environ:
        exec(open(os.environ["VASI_TRIAL"], encoding="utf-8").read())
    else:
        P.write()

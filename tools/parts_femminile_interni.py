"""Internal genital organs of the female body and their surroundings -> build-data/raw_femminile_interni.

    blender -b --factory-startup --python tools/parts_femminile_interni.py -- [--only WORD]

What it makes (see parts_common.py for the rules):
* uterus, anteverted and anteflexed, nulliparous adult (75 x 48 x 27 mm): the
  wall in fundus, body, isthmus and the two parts of the cervix; inside it the
  endometrium, the uterine cavity and the lining of the cervical canal;
* uterine tubes (isthmus, ampulla, infundibulum, fimbriae), ovaries;
* vagina: anterior and posterior wall with rugae, fornix around the cervix;
* ligaments: broad (mesometrium, mesosalpinx, mesovarium), round, ovarian,
  suspensory, uterosacral, cardinal;
* female variants of the neighbours: bladder, trigone, ureters, parietal
  peritoneum with its pouches, and the bowel that lay where the uterus goes.

Measurements: uterus 7.5 x 5 x 2.5 cm, cervix 2.5-3 cm, tube 10-11 cm, ovary
3 x 2 x 1 cm (standard anatomy); vagina 26-33 mm wide, narrowest at the
orifice (Barnhart et al. 2006, 10.1093/humrep/del022); round ligament 10-12 cm.
The Human Reference Atlas organs (hra.py), registered on the bony pelvis, were
used to check place and proportions; no mesh of theirs is in the export.

Hollow curved organs are drawn in straightened coordinates (across, front to
back, along the axis) and then bent along the axis.
Units mm; +X subject's left, -Y front, +Z up.
"""

import functools
import json
import os
import sys

import bmesh
import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mathutils import Vector  # noqa: E402
import hra  # noqa: E402
import parts_common as pc  # noqa: E402
import parts_vasi as V  # noqa: E402
from parts_common import (Parts, Surf, blend, compact, cut, grid_faces, join, mirror, pieces, resample,  # noqa: E402
                          sd_ball, sd_ellipsoid, sd_tube, sheet, smooth, spline, subdivide, tube, unit, vnormals, volume, weld)

P = Parts("femminile_interni", "parts_femminile_interni.py")
once = functools.lru_cache(maxsize=None)


# ------------------------------------------------------------------ helpers

@once
def atlas():
    """The existing atlas, without what this script itself wrote before."""
    A = hra.Atlas()
    A.at = {n: r for n, r in A.at.items() if " (female)" not in n}
    return A


def step01(x, a, b):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def wanted(*names):
    return not P.only or any(w.lower() in n.lower() for w in P.only for n in names)


class Grid:
    """Signed distance to a closed Surf, sampled once and interpolated."""

    def __init__(self, surf, lo, hi, step, far=30.0):
        self.lo, self.step = np.asarray(lo, float), step
        self.n = np.ceil((np.asarray(hi, float) - self.lo) / step).astype(int) + 1
        ax = [self.lo[k] + step * np.arange(self.n[k]) for k in range(3)]
        g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        d, find = np.full(len(g), far), surf.b.find_nearest
        for i, x in enumerate(g.tolist()):
            h = find(x, far)[3]
            if h is not None:
                d[i] = h
        d = d.reshape(self.n)
        cast, ex = surf.b.ray_cast, Vector((1, 0, 0))
        x0 = min(self.lo[0], surf.v[:, 0].min()) - 1
        for j, y in enumerate(ax[1]):  # inside = positive winding along x
            for k, z in enumerate(ax[2]):
                q, w = Vector((x0, y + .0131, z + .0077)), np.zeros(self.n[0], int)
                for _ in range(80):
                    p, n, _, _ = cast(q, ex)
                    if p is None:
                        break
                    w[ax[0] > p[0]] += 1 if n[0] < 0 else -1
                    q = p + ex * 1e-4
                d[w > 0, j, k] *= -1
        self.d = d

    def __call__(self, p):
        x = np.clip((np.asarray(p, float) - self.lo) / self.step, 0, self.n - 1.001)
        i = x.astype(int)
        t = x - i
        out = 0
        for c in np.ndindex(2, 2, 2):
            out = out + np.prod(np.where(np.array(c), t, 1 - t), axis=1) * self.d[tuple((i + c).T)]
        return out


def soft(k, *fs):
    """Intersection with edges rounded over `k` mm."""
    g = blend(k, *[lambda p, f=f: -f(p) for f in fs])
    return lambda p: -g(p)


def off(f, h):
    return lambda p: f(p) - h


def neg(f):
    return lambda p: -f(p)


def memo(f):
    """Same points, same answer: fields share the costly ones."""
    last = {}

    def g(p):
        k = (id(p), len(p))
        if last.get("k") != k or last["p"] is not p:
            last.update(k=k, p=p, v=f(p))
        return last["v"]
    return g


class Axis:
    """A curve in the median plane; world <-> (across, b, along). b > 0 is
    behind the curve (above it, for the uterus)."""

    def __init__(self, yz, start=0.0, lo=(-90, 780), hi=(60, 940)):
        self.p = np.asarray(yz, float)  # points 0.25 mm apart
        self.t = start + .25 * np.arange(len(self.p))
        d = unit(np.gradient(self.p, axis=0))
        self.d, self.n = d, np.stack([d[:, 1], -d[:, 0]], 1)
        self.lo, self.h = np.array(lo, float), .5
        self.m = ((np.array(hi) - self.lo) / self.h).astype(int) + 1
        g = np.stack(np.meshgrid(*[self.lo[k] + self.h * np.arange(self.m[k]) for k in (0, 1)], indexing="ij"), -1).reshape(-1, 2)
        i = np.concatenate([((c[:, None] - self.p[None]) ** 2).sum(-1).argmin(1) for c in np.array_split(g, 120)])
        q = g - self.p[i]
        self.gt = (self.t[i] + (q * self.d[i]).sum(1)).reshape(self.m)
        self.gb = ((q * self.n[i]).sum(1)).reshape(self.m)

    def flat(self, p):
        """World points -> (a, b, t)."""
        p = np.asarray(p, float)
        x = np.clip((p[:, 1:] - self.lo) / self.h, 0, self.m - 1.001)
        i = x.astype(int)
        f = x - i
        t = b = 0
        for c in np.ndindex(2, 2):
            w = np.prod(np.where(np.array(c), f, 1 - f), axis=1)
            k = tuple((i + c).T)
            t, b = t + w * self.gt[k], b + w * self.gb[k]
        return np.stack([p[:, 0], b, t], 1)

    def world(self, q):
        """(a, b, t) -> world."""
        q = np.atleast_2d(np.asarray(q, float))
        c = np.stack([np.interp(q[:, 2], self.t, self.p[:, k]) for k in (0, 1)], 1)
        n = unit(np.stack([np.interp(q[:, 2], self.t, self.n[:, k]) for k in (0, 1)], 1))
        c = c + n * q[:, 1:2]
        return np.stack([q[:, 0], c[:, 0], c[:, 1]], 1)


def ribbon(points, wide, thick, side):
    """Field of a flat band: half width `wide` along `side`, half thickness
    `thick`, each one value or one per point."""
    p = np.asarray(points, float)
    m = len(p)
    W, T = (np.broadcast_to(np.asarray(x, float), (m,)) for x in (wide, thick))
    t = unit(np.gradient(p, axis=0))
    s = np.broadcast_to(np.asarray(side, float), (m, 3))
    s = unit(s - t * (s * t).sum(1)[:, None])

    def f(x):
        best = np.full(len(x), 1e3)
        lo, hi = p.min(0) - W.max() - 4, p.max(0) + W.max() + 4
        k = np.flatnonzero(((x > lo) & (x < hi)).all(1))
        if not len(k):
            return best
        y, out = x[k], np.full(len(k), 1e3)
        for i in range(m - 1):
            d = p[i + 1] - p[i]
            u = np.clip((y - p[i]) @ d / max(d @ d, 1e-9), 0, 1)
            q = y - p[i] - u[:, None] * d
            a, b = W[i] + (W[i + 1] - W[i]) * u, T[i] + (T[i + 1] - T[i]) * u
            sd = unit(s[i] + (s[i + 1] - s[i]) * u[:, None])
            e = unit(d)
            r = np.stack([(q * sd).sum(1) / a, (q * np.cross(e, sd)).sum(1) / b, (q @ e) / np.maximum(b, .45 * a)], 1)
            rr = np.stack([r[:, 0] / a, r[:, 1] / b, r[:, 2] / np.maximum(b, .45 * a)], 1)
            k0, k1 = np.linalg.norm(r, axis=1), np.linalg.norm(rr, axis=1)
            out = np.minimum(out, np.where(k0 < 1e-3, -b, k0 * (k0 - 1) / np.maximum(k1, 1e-9)))
        best[k] = out
        return best
    return f


def manifold(m):
    """Separates the sheets of a surface that touch along an edge or in a
    point (grid artefacts), so that every edge has exactly two faces."""
    v, f = compact(*weld(np.asarray(m[0], float), np.asarray(m[1], int)))
    _, k, c = np.unique(np.sort(f, 1), axis=0, return_index=True, return_counts=True)
    f = f[np.sort(k[c == 1])]  # two faces back to back enclose nothing: both go
    for _ in range(4):
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        owner = np.tile(np.arange(len(f)), 3)
        key = np.sort(e, 1)
        u, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        inv = inv.ravel()
        bad = np.flatnonzero(cnt > 2)
        order = np.argsort(inv, kind="stable")
        at = np.r_[0, np.cumsum(cnt)]
        mate = {}
        for b in bad:
            j = order[at[b]:at[b + 1]]
            a0, a1 = v[u[b, 0]], v[u[b, 1]]
            d = unit(a1 - a0)
            x = unit(np.cross(d, [.31, .57, .76]))
            y = np.cross(d, x)
            w = v[f[owner[j]]].mean(1) - a0
            g = np.argsort(np.arctan2(w @ y, w @ x))
            j = j[g]
            fwd = e[j, 0] == u[b, 0]
            free = list(range(len(j)))
            for i in range(len(j)):
                if i in free and fwd[i]:
                    for st in range(1, len(j)):
                        q = (i + st) % len(j)
                        if q in free and not fwd[q]:
                            free.remove(i)
                            free.remove(q)
                            mate.setdefault(b, []).append((owner[j[i]], owner[j[q]]))
                            break
        # Fans of faces around each vertex.
        inc = [[] for _ in range(len(v))]
        for i, t in enumerate(f.tolist()):
            for c in t:
                inc[c].append(i)
        pair = {}
        for b in np.flatnonzero(cnt == 2):
            o = owner[order[at[b]:at[b + 1]]]
            pair.setdefault((u[b, 0], u[b, 1]), []).append((o[0], o[1]))
        for b, l in mate.items():
            pair[(u[b, 0], u[b, 1])] = l
        nv, nf, moved = [v], f.copy(), 0
        n = len(v)
        for c in range(n):
            fs = inc[c]
            if len(fs) < 4:
                continue
            boss = {i: i for i in fs}

            def top(i):
                while boss[i] != i:
                    i = boss[i]
                return i
            for i in fs:
                for o in f[i]:
                    if o != c:
                        for a, b in pair.get((min(o, c), max(o, c)), ()):
                            if a in boss and b in boss:
                                boss[top(a)] = top(b)
            groups = {}
            for i in fs:
                groups.setdefault(top(i), []).append(i)
            if len(groups) > 1:
                for g in list(groups.values()):
                    mid = v[f[g]].mean((0, 1))
                    nv.append((v[c] + (mid - v[c]) * max(.04, .004 / max(np.linalg.norm(mid - v[c]), 1e-6)))[None])
                    for i in g:
                        nf[i][f[i] == c] = n + moved
                    moved += 1
        if not moved:
            if mate:  # still one fan at both ends: each pair of faces gets its own middle point
                x, nf, gone = list(v), [], set()
                for b, l in mate.items():
                    for i, j in l:
                        if i in gone or j in gone:
                            continue
                        gone |= {i, j}
                        q = (v[u[b, 0]] + v[u[b, 1]]) / 2
                        x.append(q + (v[f[[i, j]]].mean((0, 1)) - q) * .1)
                        for t in (i, j):
                            r = [int(o) for o in f[t]]
                            k = next(k for k in range(3) if {r[k], r[(k + 1) % 3]} == {int(u[b, 0]), int(u[b, 1])})
                            p, q_, o = r[k], r[(k + 1) % 3], r[(k + 2) % 3]
                            nf += [[p, len(x) - 1, o], [len(x) - 1, q_, o]]
                f = np.vstack([f[[t for t in range(len(f)) if t not in gone]], nf])
                v = np.array(x)
                continue
            break
        v, f = compact(np.concatenate(nv), nf)
    return v, f


def isosurface(*a, **k):
    return manifold(pc.isosurface(*a, **k))


def fewer(m, target):
    """Fewer triangles where the surface is flat."""
    v, f = m
    if len(f) <= target:
        return m
    me = bpy.data.meshes.new("d")
    me.from_pydata(v.tolist(), [], f.tolist())
    o = bpy.data.objects.new("d", me)
    bpy.context.scene.collection.objects.link(o)
    mod = o.modifiers.new("d", "DECIMATE")
    mod.ratio, mod.use_collapse_triangulate = target / len(f), True
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    w = np.array([x.co[:] for x in e.vertices], float)
    e.calc_loop_triangles()
    g = np.array([t.vertices[:] for t in e.loop_triangles], int)
    bpy.data.objects.remove(o)
    return w, g


def decimate(m, target):
    """`fewer`, with a slightly different target if two sheets end up touching."""
    for k in range(8):
        w, g = manifold(fewer(m, int(target * (1 - .015 * k))))
        e = np.sort(np.concatenate([g[:, [0, 1]], g[:, [1, 2]], g[:, [2, 0]]]), 1)
        if (np.unique(e, axis=0, return_counts=True)[1] == 2).all():
            break
    return w, g


def slice_(m, point, normal, ring=.15):
    """`section`, tried again a hair further on if the plane meets vertices."""
    n = unit(np.asarray(normal, float))
    for h in (0, .011, -.017, .029, -.041):
        w, g = section(m, np.asarray(point, float) + n * h, n, ring)
        w1, g1 = weld(w, g)
        e = np.sort(np.concatenate([g1[:, [0, 1]], g1[:, [1, 2]], g1[:, [2, 0]]]), 1)
        if (np.unique(e, axis=0, return_counts=True)[1] == 2).all():
            break
    return w, g


def section(m, point, normal, ring):
    """Part on the side `normal` points to. The cut face keeps its holes (a
    hollow organ gives a ring), and a narrow row of extra vertices beside it
    stops its shading from spreading over the outer surface."""
    v, f = m
    n = unit(np.asarray(normal, float))
    c = np.asarray(point, float)
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass
    every = lambda: bm.verts[:] + bm.edges[:] + bm.faces[:]  # noqa: E731
    if ring:
        bmesh.ops.bisect_plane(bm, geom=every(), plane_co=Vector(c + n * ring), plane_no=Vector(n), dist=1e-4)
    r = bmesh.ops.bisect_plane(bm, geom=every(), plane_co=Vector(c), plane_no=Vector(n), clear_inner=True, dist=1e-4)
    e = [x for x in r["geom_cut"] if isinstance(x, bmesh.types.BMEdge) and x.is_valid and x.is_boundary]
    if e:
        bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=e, normal=Vector(-n))
        left = [x for x in bm.edges if x.is_boundary]
        if left:
            bmesh.ops.holes_fill(bm, edges=left, sides=0)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])


def largest(m):
    return pieces(*m)[0]


def noise(p, size, seed, octaves=2):
    """Smooth random field, about -1..1."""
    r = np.random.default_rng(seed)
    out = 0
    for o in range(octaves):
        k = unit(r.normal(size=(9, 3))) * r.uniform(.7, 1.3, (9, 1)) * 2 * np.pi / size * 2 ** o
        out = out + np.cos(p @ k.T + r.uniform(0, 6.3, 9)).sum(1) / 4.2 / 2 ** o
    return out


def signed(surf, pts):
    q, n, d = np.empty((len(pts), 3)), np.empty((len(pts), 3)), np.empty(len(pts))
    find = surf.b.find_nearest
    for i, p in enumerate(np.asarray(pts, float).tolist()):
        h = find(p)
        q[i], n[i], d[i] = h[0], h[1], h[3]
    return np.where(((pts - q) * n).sum(1) >= 0, d, -d), q, n


def shun(line, names, gap, rounds=30, free=(1, 1)):
    """Pushes a line off closed structures of the atlas, keeping it smooth."""
    p = np.array(line, float)
    gap = np.broadcast_to(np.asarray(gap, float), (len(p),))
    fix = np.zeros(len(p), bool)
    fix[:free[0]] = True
    fix[len(p) - free[1]:] = True
    ss = [atlas().surf(n) for n in names]
    for s, n in zip(ss, names):
        s.pipe = any(w in n for w in ("vein", "artery", "Ureter", "nerve"))
    for _ in range(rounds):
        for s in ss:
            sd, q, n = signed(s, p)
            if s.pipe:  # vessels are open tubes with a wall: only the distance counts
                sd = np.linalg.norm(p - q, axis=1)
                n = unit(p - q)
            w = np.where((sd < gap) & (sd > -12) & ~fix, gap - sd, 0)
            p += n * w[:, None] * .7
        q = p.copy()
        q[1:-1] = p[1:-1] * .7 + (p[:-2] + p[2:]) * .15
        p = np.where(fix[:, None], p, q)
    return p


WALL = ["External iliac vein.l", "External iliac artery.l", "Psoas major.l", "Hip bone.l", "Obturator internus.l", "Ureter.l",
        "Obturator nerve.l", "Obturator artery.l", "Internal iliac vein.l", "Internal iliac artery.l"]

# ------------------------------------------------------------------ uterus

OS = np.array([20.0, 866.0])  # external os, median plane (y, z)
T_VAG, T_CERV, T_ISTH, T_FUND = 10.5, 27.0, 35.0, 62.5  # borders of the parts along the axis


@once
def uax():
    """Axis of the uterus: 52 degrees up and forwards in the cervix, bent to
    22 degrees in the body."""
    t = np.arange(-25, 110, .25)
    ang = np.radians(52 - 30 * step01(t, 22, 46))
    d = np.stack([-np.cos(ang), np.sin(ang)], 1) * .25
    p = np.cumsum(d, 0)
    p += OS - p[np.argmin(np.abs(t))]
    return Axis(p, -25)


def f_cervix(q):
    a, b, t = q.T
    r = np.sqrt((a / 12.0) ** 2 + (b / 9.6) ** 2)
    r = r * (1 + .05 * np.exp(-((t - 9) / 4) ** 2))  # slight neck above the vaginal part
    return ((r ** 2.4 + np.abs((t - 14.5) / 14.5) ** 2.4) ** (1 / 2.4) - 1) * 10


def f_intramural(q):
    """Uterine part of the tube: from the corner of the cavity through the wall."""
    return sd_tube([[18.4, -.4, 63.1], [20.6, -.5, 63.3], [23.4, -.6, 63.3]], [1.15, 1.2, 1.3])(q)


def f_uterus(q):
    """Pear: thick at the fundus, tapering to the isthmus; the horns run out
    into the tubes."""
    a, b, t = q.T
    aa = np.abs(a)
    wide = 1 + .012 * (t - 54)
    body = sd_ellipsoid([0, 0, 55.0], [20.6, 14.4, 20.0])(np.stack([a / wide, b - .8 - .03 * (t - 50), t], 1))
    link = sd_tube([[0, 0, 18], [0, .2, 32], [0, .6, 46]], [8.2, 8.0, 10.6])(np.stack([a * .86, b, t], 1))
    horn = sd_tube([[7, .5, 60.0], [15, 0, 62.2], [21.6, -.5, 63.2]], [9.0, 6.6, 2.7])(np.stack([aa, b, t], 1))
    c = f_cervix(q)
    d = blend(8, lambda p: body, lambda p: horn, lambda p: link)(q)
    k = 7.0
    h = np.clip(.5 + .5 * (c - d) / k, 0, 1)
    return c + (d - c) * h - k * h * (1 - h) + .22 * noise(q, 26, 17, 1)


def f_cavity(q):
    """Flat triangle between the tubal openings and the internal os."""
    a, b, t = q.T
    aa = np.abs(a)
    w = 1.9 + 11.5 * step01(t, 31, 63) ** 1.25
    top = 63.2 - 1.6 * np.exp(-(aa / 7) ** 2)
    x = np.maximum(aa - w, 0)
    flat_ = np.maximum(np.maximum(aa - w, t - top), 26 - t)
    slab = np.sqrt(np.maximum(flat_ + 1.0, 0) ** 2 + b ** 2) - 1.0
    horn = sd_tube([[9, 0, 60.5], [14, -.2, 62.4], [19.5, -.4, 63.2]], [1.0, .8, .5])(np.stack([aa, b, t], 1))
    return np.where(x > 6, horn, blend(1.2, lambda p: slab, lambda p: horn)(q))


def f_canal(q, folds=False):
    """Spindle-shaped canal, open at both ends."""
    a, b, t = q.T
    k = np.sin(np.pi * np.clip((t + 2) / 31, 0, 1))
    w, d = 1.9 + 1.7 * k, 1.5 + .4 * k
    r = np.sqrt((a / w) ** 2 + (b / d) ** 2)
    out = (r - 1) * d
    if folds:  # palmate folds: oblique ridges from a front and a back stem
        ph = 2 * np.pi * (t - 1.1 * np.abs(a)) / 2.3
        out = out + (.32 * (.5 + .5 * np.cos(ph)) + .35 * np.exp(-(a / .7) ** 2)) * step01(t, 1.5, 5) * step01(-t, -27, -23)
    return out


def f_endo(q):
    return np.maximum(f_cavity(q) - 3.4 + 2.7 * step01(np.abs(q[:, 0]), 9, 17), 28.0 - q[:, 2])


def f_mucosa(q):
    """Outer face of the lining of the cervical canal."""
    return np.maximum(f_canal(q) - 2.0, q[:, 2] - 28.0)


ROUND = .4  # softens the cut edges only as much as the grid needs
BOX = (np.array([-30.0, -19, -3]), np.array([30.0, 19, 80]))


@once
def wall():
    f = lambda q: np.maximum(f_uterus(q), -np.minimum(np.minimum(f_endo(q), f_mucosa(q)), f_intramural(np.abs(q) * [1, 0, 0] + q * [0, 1, 1])) + .05)  # noqa: E731
    m = isosurface(f, BOX[0], BOX[1], .95, 3)
    return largest(m)


def wall_part(lo, hi):
    """Piece of the wall with softly rounded cut edges: evenly spaced triangles
    survive the thinning of the pack, a flat cut leaves a jagged seam."""
    if lo is None and hi is None:
        return uax().world(wall()[0]), wall()[1]
    f = lambda q: np.maximum(f_uterus(q), -np.minimum(np.minimum(f_endo(q), f_mucosa(q)), f_intramural(np.abs(q) * [1, 0, 0] + q * [0, 1, 1])) + .05)  # noqa: E731
    a = -1e3 if lo is None else lo
    b = 1e3 if hi is None else hi
    g = soft(ROUND, f, lambda q: np.maximum(a - q[:, 2], q[:, 2] - b))
    x, y = BOX[0].copy(), BOX[1].copy()
    x[2], y[2] = max(x[2], a - 2), min(y[2], b + 2)
    m = largest(isosurface(g, x, y, .55, 2))
    return decimate((uax().world(m[0]), m[1]), 22000)


def bent(field, lo, hi, step, tidy=2):
    m = isosurface(field, lo, hi, step, tidy)
    return uax().world(m[0]), m[1]


def endometrium():
    f = lambda q: np.maximum(f_endo(q), -f_cavity(q))  # noqa: E731
    return decimate(bent(f, [-26, -7, 26.5], [26, 7, 69], .55), 16000)


def intramural():
    """Thin lining of the canal through the wall of the uterus, left side."""
    f = lambda q: np.maximum(f_intramural(q), -f_intramural(q) - .65)  # noqa: E731
    return largest(bent(f, [16, -3, 60], [26, 3, 67], .22))


def cavity():
    f = lambda q: np.maximum(f_cavity(q) + .12, 28.1 - q[:, 2])  # noqa: E731
    return largest(bent(f, [-24, -3, 27], [24, 3, 66], .4))


def canal_lining():
    f = lambda q: np.maximum(np.maximum(f_mucosa(q), f_uterus(q) + .02), -f_canal(q, True))  # noqa: E731
    return decimate(largest(bent(f, [-8, -6, -2], [8, 6, 29], .32)), 16000)


@once
def uterus_field():
    """Outer surface of the uterus, in world coordinates."""
    A = uax()
    return lambda p: f_uterus(A.flat(p))


def border(t, back=0.0, inset=0.0):
    """Point of the left border of the uterus at height t of the axis."""
    lo, hi = 0.0, 40.0
    for _ in range(40):
        m = (lo + hi) / 2
        if f_uterus(np.array([[m, back, t]]))[0] < 0:
            lo = m
        else:
            hi = m
    return uax().world([[lo - inset, back, t]])[0]


# ------------------------------------------------------------------ vagina

@once
def vax():
    c = spline(np.array([[0, -3.0, 800.0], [0, 1.0, 812], [0, 5.3, 824], [0, 10.2, 836], [0, 14.9, 848], [0, 18.6, 860], [0, 21.5, 870]]), 60)[:, 1:]
    d0, d1 = unit(c[1] - c[0]), unit(c[-1] - c[-2])
    c = np.vstack([c[0] - d0 * np.arange(14, 0, -1)[:, None], c, c[-1] + d1 * np.arange(1, 30)[:, None]])
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]
    u = np.arange(0, s[-1], .25)
    return Axis(np.stack([np.interp(u, s, c[:, k]) for k in (0, 1)], 1), -14)


def vault_top(b):
    """How high the fornix climbs along the cervix: deepest behind."""
    return 9.0 + 3.4 * np.clip(b / 9, -1, 1)


def carina(a, s):
    """Forward bulge of the lower half: the urethra is bedded in the front wall."""
    return 5.0 * np.exp(-(a / 8.0) ** 2) * step01(s, 8, 27) * (1 - .75 * step01(s, 36, 52)) * (1 - step01(s, 52, 64))


def vag_fields(q):
    """Outer surface and lumen at points of the straightened vagina."""
    a, b, s = q.T
    aa = np.abs(a)
    u = uax().flat(vax().world(q))
    w = np.interp(s, [0, 5, 14, 28, 42, 54, 64, 74], [12.4, 12.7, 13.6, 14.6, 16.0, 17.2, 17.4, 16.4])
    w = w + .45 * noise(np.stack([0 * a + 3 * np.sign(a), 0 * a, s], 1), 22, 31, 1)
    d = np.interp(s, [0, 12, 30, 60], [4.7, 4.8, 5.0, 5.3])
    front = np.where(b < 0, carina(a, s), 0)
    bb = b / (1 + front / d)
    rr = np.sqrt((a / w) ** 2 + (bb / d) ** 2)
    k1 = np.sqrt((a / w ** 2) ** 2 + (bb / d ** 2) ** 2)
    body = np.where(rr < .05, -d, rr * (rr - 1) / np.maximum(k1, 1e-6))  # flattened ellipse
    body = body + .16 * noise(q, 17, 12, 1)
    body = -blend(3.0, lambda p: -body, lambda p: 71 - s)(q)
    port = f_cervix(u)
    vault = -blend(5.0, lambda p: 4.0 - port, lambda p: vault_top(u[:, 1]) + .8 - u[:, 2])(q)
    k = 9.0
    h = np.clip(.5 + .5 * (vault - body) / k, 0, 1)
    outer = vault + (body - vault) * h - k * h * (1 - h)
    # Lumen: a transverse slit with upright side limbs, an H.
    lb = b + .32 * carina(a, s)
    w = w - .9
    lat = np.clip(1 - (aa / (w - 3.5)) ** 4, 0, 1)
    amp = np.interp(s, [0, 5, 40, 58], [.35, 1.0, .85, .15]) * lat
    ph = 2 * np.pi * (s + 1.7 * np.cos(a * .33) + .8 * noise(np.stack([a, 0 * a + 4 * np.sign(lb), s], 1), 14, 5, 1)) / 3.3
    ridge = np.clip(.5 + .62 * np.cos(ph), 0, 1)
    col = .55 * np.exp(-(a / 2.6) ** 2) * np.interp(s, [0, 5, 35, 52], [.3, 1, .7, 0])
    gap = .42 + amp * (1 - ridge) * (1 - .5 * col)
    slit = np.maximum(np.abs(lb) - gap, aa - (w - 4.0))
    limb = np.maximum(np.abs(aa - (w - 4.6)) - .65, np.abs(lb) - 1.7)
    lum = np.maximum(np.minimum(slit, limb), s - 74)
    lum = np.maximum(lum, outer + 2.2)
    room = np.maximum(port - .9, u[:, 2] - vault_top(u[:, 1]) + 2.8)
    return outer, np.minimum(lum, room), f_uterus(u)


VBOX = (np.array([-22.0, -17, -.5]), np.array([22.0, 26, 92]))


@once
def vagina_wall():
    def f(q):
        o, l, u = vag_fields(q)
        return np.maximum(np.maximum(o, -q[:, 2]), -np.minimum(l, u - .08))
    m = largest(isosurface(f, VBOX[0], VBOX[1], .62, 1))
    return decimate(m, 52000)


def vagina_outer(p):
    """Outer surface in world coordinates."""
    q = vax().flat(p)
    return np.maximum(vag_fields(q)[0], -q[:, 2])


def fornix_plane():
    c = uax().world([[0, 0, -.8]])[0]
    n = uax().world([[0, 0, 4]])[0] - uax().world([[0, 0, 0]])[0]
    return c, unit(n)


def vagina_part(which):
    c, n = fornix_plane()
    side = 1 if which == "posterior" else -1

    def wall_(q):
        o, l, u = vag_fields(q)
        return np.maximum(o, -np.minimum(l, u - .08))

    def end(q):
        d = (vax().world(q) - c) @ n
        return -d if which == "fornix" else np.maximum(np.maximum(d, -side * q[:, 1]), .1 - q[:, 2])
    m = largest(isosurface(soft(ROUND, wall_, end), VBOX[0], VBOX[1], .55, 1))
    return decimate((vax().world(m[0]), m[1]), 26000 if which != "fornix" else 18000)


# ------------------------------------------------------------------ ovary and tube (left; the right ones are mirrored)

OV_C = np.array([44.0, 5.0, 898.0])
OV_AX = unit(np.array([.10, .16, 1.0]))  # long axis, towards the tubal end
OV_R = np.array([15.6, 9.0, 6.0])


@once
def ovary_frame():
    z = OV_AX
    y = np.array([.12, 1.0, 0])  # towards the free border
    y = unit(y - z * (y @ z))
    return np.stack([z, y, np.cross(y, z)])


@once
def ovary(side="l"):
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=6, radius=1)
    bm.verts.index_update()
    u = np.array([v.co[:] for v in bm.verts], float)
    f = np.array([[v.index for v in t.verts] for t in bm.faces], int)
    bm.free()
    r = np.random.default_rng(11 if side == "l" else 23)
    u = unit(u)
    p = u * OV_R
    p[:, 1] -= 1.3 * np.clip(1 - np.abs(p[:, 1] + 9) / 9, 0, 1) * -1  # the hilum border is flatter
    p[:, 1] += 1.6 * (p[:, 0] / 15.6) ** 2 * -.6  # and nearly straight, the free one convex
    h = .38 * noise(p, 13, 3 if side == "l" else 8, 2)
    for _ in range(9):  # follicles under the surface
        c = unit(r.normal(size=3) * [1, 1, 1.4])
        c[1] = abs(c[1]) * .8 + .1
        w = r.uniform(2.0, 3.6)
        h += r.uniform(.3, .8) * np.exp(-(np.linalg.norm(p - unit(c) * OV_R, axis=1) / w) ** 2)
    for _ in range(14):  # shallow scars of past ovulations
        c = unit(r.normal(size=3))
        c[1] = abs(c[1])
        d = unit(np.cross(c, r.normal(size=3)))
        q = p - unit(c) * OV_R
        a = q @ d
        e = np.linalg.norm(q - a[:, None] * d, axis=1)
        h -= r.uniform(.25, .5) * np.exp(-(a / r.uniform(1.5, 3)) ** 2 - (e / .75) ** 2)
    n = unit(u / OV_R)
    p = p + n * h[:, None]
    return OV_C + p @ ovary_frame(), f[:, ::-1]


def ov(z, y, x=0.0):
    """Point of the ovary's frame (tubal end, free border, lateral)."""
    return OV_C + np.array([z, y, x]) @ ovary_frame()


def tube_line():
    """Centre line of the left tube from the horn to the mouth: out behind the
    round ligament, under the external iliac vein, up around the tubal pole of
    the ovary and down behind it."""
    h = uax().world([[21.0, -.5, 63.2]])[0]
    p = np.array([h, [28.5, -28.0, 899.0], [35.8, -21.5, 898.6], [38.7, -13.5, 900.6], [40.4, -6.5, 905.2], [44.0, -.8, 912.2], [46.0, 5.5, 918.4],
                  [45.2, 11.6, 920.4], [42.6, 16.8, 917.6], [41.0, 19.8, 912.4], [40.6, 21.0, 906.8]])
    c = spline(p, 240)
    s = np.linspace(0, 1, 240)
    t = unit(np.gradient(c, axis=0))
    a = unit(np.cross(t, [0, 0, 1.0]))
    b = np.cross(t, a)
    m = step01(s, .24, .36) * (1 - step01(s, .74, .86))  # the ampulla winds, in bends wider than the tube
    c = c + (a * (3.6 * np.sin(s * 27 + .7 * np.sin(s * 9)))[:, None] + b * (2.4 * np.sin(s * 21 + 1))[:, None]) * m[:, None]
    c = shun(c, WALL[:4] + ["Obturator nerve.l"], tube_radius(s) + .6, 30, (40, 1))
    egg = Surf(*ovary())
    for _ in range(12):
        c[1:-1] = c[1:-1] * .5 + (c[:-2] + c[2:]) * .25
        d, _, n = signed(egg, c)  # it lies on the ovary, not in it
        c += n * np.where(d < tube_radius(s) + .5, tube_radius(s) + .5 - d, 0)[:, None] * .8
    return resample(c, 200)


S_ISTH, S_AMP = .27, .86


def tube_radius(s):
    r = np.interp(s, [0, .2, .30, .42, .6, .8, .86, 1], [2.2, 1.85, 2.1, 2.9, 3.5, 3.6, 3.4, 3.6])
    return r + (.2 * np.sin(s * 47) + .15 * np.sin(s * 71 + 2)) * step01(s, .3, .45) * (1 - step01(s, .8, .86))





def f_tube(s0, s1):
    """Field of a stretch of the tube, cut flat at both ends."""
    s = np.linspace(s0, s1, max(8, int((s1 - s0) * 200)))
    L, u = tube_line(), np.linspace(0, 1, 200)
    c = np.stack([np.interp(s, u, L[:, k]) for k in range(3)], 1)
    r = tube_radius(s)
    t = unit(np.gradient(c, axis=0))

    def f(p):
        out = np.full(len(p), 1e3)
        near = np.flatnonzero(((p > c.min(0) - 8) & (p < c.max(0) + 8)).all(1))
        for k in np.array_split(near, max(1, len(near) // 20000)):
            if not len(k):
                continue
            q = p[k]
            d2 = ((q[:, None] - c[None]) ** 2).sum(-1)
            i = d2.argmin(1)
            rel = q - c[i]
            h = (rel * t[i]).sum(1)
            side = np.linalg.norm(rel - h[:, None] * t[i], axis=1)
            d = side - r[i]
            d = np.where(i == 0, np.maximum(d, -h), np.where(i == len(c) - 1, np.maximum(d, h), np.sqrt(d2[np.arange(len(k)), i]) - r[i]))
            out[k] = d
        return out
    return f


@once
def tube_part(s0, s1, step=.55):
    """One closed skin even where the tube bends onto itself."""
    L = tube_line()[int(s0 * 199):int(s1 * 199) + 2]
    return largest(isosurface(f_tube(s0, s1), L.min(0) - 6, L.max(0) + 6, step, 3))


@once
def mouth():
    """Frame of the abdominal opening: centre, axis (outwards), two radii."""
    c = tube_line()
    a = unit(unit(c[-1] - c[-14]) + [-.12, -.1, 0])
    x = unit(OV_C - c[-1] - a * ((OV_C - c[-1]) @ a))  # towards the ovary
    return c[-1], a, x, np.cross(a, x)


def f_funnel(p):
    c, a, x, y = mouth()
    L = tube_line()
    i0 = int(S_AMP * 199)
    line = L[i0:]
    s = np.linspace(0, 1, len(line))
    R = 3.4 + 3.2 * s ** 1.6
    q = p - c
    h = q @ a
    g = np.arctan2(q @ y, q @ x)
    k = slice(None, None, 3)
    out = sd_tube(np.vstack([line[0] - 3 * unit(line[3] - line[0]), line[k], c + a * 3]), np.r_[3.4, R[k], 7.4])(p)
    # Folds of the mucosa run down the funnel.
    inn = sd_tube(np.vstack([line[6::3], c + a * 4]), np.r_[(R - 1.25)[6::3] * np.linspace(.35, 1, len(line[6::3])), 7.4])(p)
    inn = inn + .55 * (.5 + .5 * np.cos(11 * g + .5 * np.sin(h))) * step01(h, -12, -5)
    d = np.maximum(out, -inn)
    rim = h - (-.4 + 1.0 * np.sin(5 * g + 1) + .6 * np.sin(8 * g))
    start = (line[0] - p) @ unit(line[2] - line[0])
    return np.maximum(np.maximum(d, rim), start)


def infundibulum():
    L = tube_line()[int(S_AMP * 199):]
    return decimate(largest(isosurface(f_funnel, L.min(0) - 13, L.max(0) + 13, .5, 2)), 9000)


@once
def fronds():
    """Fields of the fimbriae: ribbons that leave the rim and lie over the back
    and the medial face of the ovary, short on the side away from it."""
    c, a, x, y = mouth()
    r = np.random.default_rng(4)
    out = []
    egg = Surf(*ovary())
    ur = ureter_line()
    n = 14
    for i in range(n):
        g = 2 * np.pi * (i + r.uniform(-.2, .2)) / n
        e = np.cos(g) * x + np.sin(g) * y
        w = np.cross(a, e)
        far = .5 - .5 * np.cos(g)  # 0 towards the ovary, 1 away from it
        ln = r.uniform(10.5, 14.5) * (1 - .42 * far)
        bend = r.uniform(.25, .8) * (1 - .35 * far)
        s = np.linspace(0, 1, 9)
        th = .22 + bend * s ** 1.2  # opens like a flower
        dr = np.cumsum(np.sin(th)) * ln / 9
        da = np.cumsum(np.cos(th)) * ln / 9
        sway = r.uniform(-1, 1) * 2.0 * s ** 1.5 + .5 * np.sin(s * 8 + r.uniform(0, 6))
        line = c + a * (da - 2.2)[:, None] + e * (5.4 + dr)[:, None] + w * sway[:, None]
        if far < .6:  # these reach for the ovary
            line = line + (OV_C - line) * (.42 * (1 - far / .6) * s ** 1.4)[:, None]
        for _ in range(12):  # they lie on the ovary, not in it
            sd, _, nn = signed(egg, line)
            line = line + nn * np.where(sd < 1.4, 1.4 - sd, 0)[:, None] * .8
            q = line - ur[((line[:, None] - ur[None]) ** 2).sum(-1).argmin(1)]
            d = np.linalg.norm(q, axis=1)
            line = line + unit(q) * np.where(d < 4.2, 4.2 - d, 0)[:, None] * .7
            line[2:-1] = line[2:-1] * .6 + (line[1:-2] + line[3:]) * .2
        wide = np.interp(s, [0, .3, .7, 1], [1.6, 1.4, 1.3, .6]) * r.uniform(.9, 1.15) * (1 + .14 * np.sin(s * 15 + i))
        out.append(ribbon(line, wide, np.interp(s, [0, 1], [.85, .55]), w + e * .25 * np.sin(i * 2.1)))
        for j in range(2):  # secondary fringe on both edges
            k = 3 + 2 * j + int(r.integers(0, 2))
            z = 1 if (i + j) % 2 else -1
            d = unit(line[min(k + 1, 8)] - line[k - 1])
            q = line[k] + w * z * 1.0
            tw = np.array([q, q + d * 1.4 + w * z * 1.2, q + d * 2.8 + w * z * 1.7 + a * .3])
            out.append(ribbon(tw, [.95, .85, .4], [.6, .55, .4], w - d * .3 * z))
    return out


def ovarian_line():
    c, a, x, y = mouth()
    end = ov(12.0, 3.6, -3.4)
    p = np.array([c + x * 5.4 - a * 1.5, c + x * 6.6 + a * .6, (c + x * 6.2 + end) / 2 + np.array([-1.0, 1.2, .8]), end])
    return spline(p, 12)


def f_fringe(p):
    return blend(.45, *fronds())(p)


def fimbriae():
    c = mouth()[0]
    return decimate(largest(isosurface(f_fringe, c - 23, c + 21, .4, 2)), 16000)


def ovarian_fimbria():
    p = ovarian_line()
    s = np.linspace(0, 1, len(p))
    side = np.cross(unit(np.gradient(p, axis=0)), OV_C - p)
    f = ribbon(p, (1.9 + .25 * np.sin(s * 26)) * np.interp(s, [0, .8, 1], [1.1, .95, .5]), .7, side)
    return largest(isosurface(f, p.min(0) - 5, p.max(0) + 5, .4, 2))


# ------------------------------------------------------------------ ligaments

@once
def lig_ovary_line():
    a = uax().world([[19.0, 3.0, 57.5]])[0]
    return spline(np.array([a, [27, -20, 890.5], [35, -9, 887.5], ov(-14.2, -3.0)]), 24)


def ligament_of_ovary():
    p = lig_ovary_line()
    return tube(p, np.interp(np.linspace(0, 1, len(p)), [0, .1, .5, .9, 1], [2.6, 2.1, 1.8, 2.1, 2.6]), 14, 1.4, .8, [0, 0, 1])


@once
def meso_root():
    """Line where mesosalpinx, mesovarium and mesometrium meet."""
    L = lig_ovary_line()
    p = np.vstack([border(59.0, 0, 1.5), L[7] + [0, -1.5, 1.2], L[14] + [0, -3.2, 1.6], ov(-8, -13), ov(0, -13.5, 1), ov(8, -12.5, 2), ov(15, -8, 3), ov(18.5, -1, 3)])
    return resample(spline(p, 80), 60)


def coons(top, bottom, left, right, n):
    """Surface between four curves (top and bottom from left to right, left
    and right from top to bottom)."""
    m = len(top)
    u, v = np.linspace(0, 1, m)[None, :, None], np.linspace(0, 1, n)[:, None, None]
    T, B = top[None], bottom[None]
    le, r = resample(left, n)[:, None], resample(right, n)[:, None]
    return ((1 - v) * T + v * B + (1 - u) * le + u * r
            - (1 - u) * (1 - v) * top[0] - u * (1 - v) * top[-1] - (1 - u) * v * bottom[0] - u * v * bottom[-1])


def web(g, thick, sides=("External iliac vein.l", "External iliac artery.l", "Psoas major.l", "Hip bone.l", "Obturator internus.l"), gap=.5, extra=()):
    """Thin closed sheet on a grid of points, kept off the pelvic wall."""
    n, m = g.shape[:2]
    v, f = g.reshape(-1, 3), grid_faces(n, m)
    ss = [(atlas().surf(x), "iliac" in x) for x in sides]
    for _ in range(12):
        push = np.zeros_like(v)
        for s, pipe in ss:
            sd, q, k = signed(s, v)
            if pipe:
                sd, k = np.linalg.norm(v - q, axis=1), unit(v - q)
            w = np.where((sd < gap) & (sd > -10), gap - sd, 0)
            push += k * w[:, None]
        for e, gp in extra:  # (field, gap)
            d = e(v)
            j = np.flatnonzero((d < gp) & (d > -8))
            if len(j):
                h = .05
                gr = np.stack([(e(v[j] + np.eye(3)[c] * h) - e(v[j] - np.eye(3)[c] * h)) / (2 * h) for c in range(3)], 1)
                push[j] += unit(gr) * (gp - d[j])[:, None]
        if np.abs(push).max() < .05:
            break
        v = v + smooth(push, f, 3, .5) * .9
    return sheet(v, f, thick)


@once
def tube_field():
    """The tube as a whole, for what is attached to it."""
    return sd_tube(tube_line()[::3], tube_radius(np.linspace(0, 1, 200))[::3])


@once
def ovary_field():
    s = Surf(*ovary())
    return lambda p: signed(s, p)[0]


def mesosalpinx():
    c = tube_line()
    s = np.linspace(.015, .90, 60)
    top = np.stack([np.interp(s, np.linspace(0, 1, 200), c[:, k]) for k in range(3)], 1)
    root = meso_root()
    d = unit(root - top)
    top = top + d * (tube_radius(s) * .75)[:, None]
    g = coons(top, root, np.stack([top[0], root[0]]), np.stack([top[-1], root[-1]]), 16)
    return web(g, .7, extra=((ovary_field(), .6), (tube_field(), -.3)))


def mesovarium():
    root = meso_root()
    u = np.linspace(.36, .93, 34)
    a = np.stack([np.interp(u, np.linspace(0, 1, 60), root[:, k]) for k in range(3)], 1)
    z = np.linspace(-12, 12.5, 34)
    b = np.array([ov(q, -8.2 * np.sqrt(max(0, 1 - (q / 15.6) ** 2)) + .6) for q in z])
    return web(coons(a, b, np.stack([a[0], b[0]]), np.stack([a[-1], b[-1]]), 8), .9, extra=((tube_field(), .5),))


def mesometrium():
    root = meso_root()
    t = np.linspace(59, 14, 24)
    left = np.array([border(x, 0, 1.2) for x in t])
    left[0] = root[0]
    bottom = spline(np.array([left[-1], [21, 8.5, 874.5], [32, 4, 875.5], [41, 0, 878.0], [48.5, -1, 881.5]]), 60)
    right = spline(np.array([root[-1], [54.5, 1, 903], [55, -1, 891], bottom[-1]]), 24)
    g = coons(root, bottom, left, right, 26)
    main = web(g, .8, extra=((ovary_field(), .7), (tube_field(), .5)))
    # The front layer is drawn forwards over the round ligament as far as the
    # side wall: a fold from the ligament back to the sheet.
    c = round_line()
    i = int(np.argmin(np.linalg.norm(c - [37.5, -46.0, 898.5], axis=1)))
    top = resample(c[2:i], 60)
    m = g[11]
    base = resample(m[4:int(np.argmin(np.abs(m[:, 0] - 37.5)))], 60)
    mid = (top + base) / 2 + np.array([0, 0, -2.2])
    a, b = np.stack([top[0], mid[0], base[0]]), np.stack([top[-1], mid[-1], base[-1]])
    fold = web(coons(top, base, a, b, 18), .8, extra=((uterus_field(), .5), (sd_tube([[41, -13, 914], [44.2, -28, 903], [43.6, -38.5, 884]], 5.6), .8)))
    return join(main, fold)


@once
def round_line():
    """From the horn over the iliac vessels to the deep inguinal ring, then
    along the canal and through the fat of the mons into the labium majus."""
    h = uax().world([[20.0, -4.6, 60.5]])[0]
    p = np.array([h, [28, -40.5, 899], [36, -45.5, 899], [44, -48.5, 893.5], [50.0, -48.0, 885.5], [48.8, -49.6, 875.5], [40.5, -53.6, 866.5],
                  [32.5, -56.2, 858.8], [25.5, -57.0, 850.5], [19.2, -55.2, 840.5], [14.6, -52.6, 830.5], [11.9, -50.8, 822]])
    c = resample(spline(p, 160), 120)
    i = int(np.argmin(np.linalg.norm(c - [50, -48, 885.5], axis=1)))
    head = shun(c[:i + 1], WALL[:4], 3.0, 25, (6, 1))
    tail = shun(c[i:], ["Hip bone.l"], 2.4, 25, (1, 1))
    c = np.vstack([head, tail[1:]])
    for _ in range(25):
        c[1:-1] = c[1:-1] * .5 + (c[:-2] + c[2:]) * .25
    return resample(c, 120)


def round_ligament():
    p = round_line()
    s = np.linspace(0, 1, len(p))
    r = np.interp(s, [0, .06, .3, .6, .85, 1], [3.4, 2.7, 2.4, 2.1, 1.8, 1.4])
    body = tube(p, r, 14, 1.8, smooth_path=False)
    # It frays out in the fat of the labium, well under the skin.
    rng = np.random.default_rng(2)
    ends = []
    for i in range(6):
        g = i * 2 * np.pi / 6 + .3
        e = np.array([6.9 + 1.1 * np.cos(g), -49.2 + 2.6 * np.sin(g), 806.5 + rng.uniform(0, 3.5)])
        m = p[-1] * .4 + e * .6 + [.4 * np.cos(g) - .6, .7 * np.sin(g), 2.0]
        ends.append(tube([p[-6], p[-1], m, e], [.9, .8, .6, .25], 8, 1.4))
    return join(body, *ends)


@once
def suspensory_line():
    p = np.array([ov(14.8, -1.0, -.5), [42.5, 7.2, 922.0], [37.6, 6.2, 928.5], [31.6, 3.4, 936.0], [27.4, -4.5, 944.0], [28.6, -14.0, 953.0], [34.0, -18.5, 964.0], [38.0, -21.0, 974], [40.5, -22.0, 983]])
    p = spline(p, 70)
    ur = ureter_line()
    for _ in range(3):
        p = shun(p, ["External iliac vein.l", "External iliac artery.l", "Psoas major.l", "Internal iliac artery.l", "Obturator nerve.l"], 3.2, 25, (6, 0))
        q = p - ur[((p[:, None] - ur[None]) ** 2).sum(-1).argmin(1)]
        d = np.linalg.norm(q, axis=1)
        p = p + unit(q) * np.where(d < 4.6, 4.6 - d, 0)[:, None]
        for _ in range(12):
            p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return p


def suspensory():
    """Fold around the ovarian vessels, from the tubal end and the hilum of the
    ovary up over the iliac vessels to the pelvic brim."""
    p = suspensory_line()
    s = np.linspace(0, 1, len(p))
    wide = np.interp(s, [0, .2, .45, .75, 1], [5.2, 5.0, 3.8, 3.2, 2.4])
    f = ribbon(p, wide, np.interp(s, [0, .3, .8, 1], [2.0, 1.8, 1.5, 1.1]), np.array([.15, -1.0, .35]))
    # Lower end: spreads to the hilum, where the vessels enter.
    low = ribbon(spline(np.array([p[9], (p[3] + ov(9, -8.5, 0)) / 2 + [0, -1.0, 1.0], ov(6, -10.0, .3)]), 14), [4.0] * 5 + [3.8] * 5 + [3.2] * 4, 1.6, OV_AX)
    egg, tu = ovary_field(), tube_field()
    g = lambda q: np.maximum(np.maximum(blend(2.5, f, low)(q), -egg(q) - .5), -tu(q) - .3)  # noqa: E731
    return largest(isosurface(g, p.min(0) - 14, p.max(0) + 9, .7, 7))


@once
def uterosacral_line():
    p = np.array([uax().world([[8.0, 4.5, 20]])[0], [17, 21, 882], [27, 34, 888], [32.0, 48, 896], [28.5, 60, 904], [24, 69.5, 909]])
    p = spline(p, 60)
    s = np.linspace(0, 1, 60)
    ur = ureter_line()
    for _ in range(3):
        p = shun(p, ["Sacrum"], np.interp(s, [0, .9, 1], [2.2, 2.2, .3]), 10, (6, 1))
        q = p - ur[((p[:, None] - ur[None]) ** 2).sum(-1).argmin(1)]
        d = np.linalg.norm(q, axis=1)
        p = p + unit(q) * np.where((d < 5.2) & (s > .1), 5.2 - d, 0)[:, None]
        for _ in range(12):
            p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return p


def uterosacral():
    p = uterosacral_line()
    s = np.linspace(0, 1, 60)
    wide = np.interp(s, [0, .2, .6, .92, 1], [5.0, 4.0, 4.6, 6.8, 5.5])
    f = ribbon(p, wide, np.interp(s, [0, .25, 1], [2.6, 1.9, 1.1]), [0, -.25, 1])
    g = lambda q: np.maximum(np.maximum(f(q), -uterus_field()(q) - .6), -vagina_outer(q) - .3)  # noqa: E731
    return largest(isosurface(g, p.min(0) - 16, p.max(0) + 16, .8, 10))


def cardinal():
    """Fan from the side of the cervix and fornix to the pelvic wall; the
    ureter runs through it."""
    fs = []
    for y, z, w in ((-4, 868, 2.4), (1, 869, 2.7), (6, 870, 2.9), (11, 871.5, 3.0), (16, 873.5, 2.8), (21, 876, 2.4)):
        root = np.array([11.0, 11.5 + (y - 9) * .18, 874 + (z - 871) * .5])
        p = spline(np.array([root, [24, (y + 11) / 2, (z + 873) / 2 - 1.5], [35, y * .9 + 1, z - .5], [44.5, y, z]]), 16)
        fs.append(ribbon(p, np.interp(np.linspace(0, 1, 16), [0, .5, 1], [3.8, 4.0, 5.2]), np.interp(np.linspace(0, 1, 16), [0, .4, 1], [w + .4, w - .6, 1.3]), [0, 1, .2]))
    fan = blend(2.5, *fs)
    lo, hi = np.array([7.0, -12, 858]), np.array([52.0, 33, 890])
    A = atlas()
    wallg = Grid(A.surf("Obturator internus.l", "Hip bone.l"), lo - 2, hi + 2, 1.5)
    u, a = ureter_line(), umbilical_line()
    ur = blend(.5, sd_tube(u[u[:, 2] < 900][::3], 2.9), sd_tube(a[::4], 1.9))
    f = soft(1.2, fan, off(neg(wallg), .3), off(neg(ur), .2), lambda p: -uterus_field()(p) - .6, lambda p: -vagina_outer(p) - .4)
    return decimate(largest(isosurface(f, lo, hi, .8, 3)), 12000)


# ------------------------------------------------------------------ bladder, ureter

NECK = np.array([0, -4.0, 842.0])
ORIFICE = np.array([12.0, 3.5, 851.0])


@once
def bladder_fields():
    A = atlas()
    lo, hi = np.array([-44.0, -56, 834]), np.array([44.0, 24, 890])
    bone = Grid(A.surf("Hip bone.l", "Hip bone.r", "Interpubic disc", "Obturator internus.l", "Obturator internus.r"), lo - 2, hi + 2, 1.6)
    dome = sd_ellipsoid([0, -16, 861.5], [33.5, 26.0, 14.0], [[1, 0, 0], [0, .985, .17], [0, -.17, .985]])
    # The base rests on the front wall of the vagina and on the cervix.
    fund = sd_ellipsoid([0, 3.0, 855.5], [21, 12.0, 9.5], [[1, 0, 0], [0, .94, .34], [0, -.34, .94]])
    apex = sd_tube([[0, -28, 862], [0, -38, 863.5], [0, -41.5, 864.5]], [10, 5.5, 3.0])
    neck = sd_tube([NECK + [0, .4, .8], NECK + [0, .2, 5], [0, -7, 853]], [4.6, 6.5, 12])
    base = blend(7, dome, neck, apex, fund)
    uf = uterus_field()
    out = memo(soft(5, base, lambda p: 2.0 - bone(p), lambda p: 1.9 - uf(p), lambda p: 1.4 - vagina_outer(p)))
    inner = soft(3, lambda p: out(p) + 4.6, sd_ellipsoid([0, -17, 859.5], [29, 23, 10.5], [[1, 0, 0], [0, .985, .17], [0, -.17, .985]]))
    inner = blend(4, inner, soft(3, lambda p: out(p) + 4.6, sd_ellipsoid([0, 1.0, 855.5], [17, 9.5, 5.5], [[1, 0, 0], [0, .94, .34], [0, -.34, .94]])))
    way = sd_tube([NECK - [0, .4, 4], NECK + [0, .2, 4], [0, -5, 853]], [1.5, 1.7, 3.6])
    lum = blend(3, inner, way)
    return out, lum, lo, hi


@once
def bladder():
    out, lum, lo, hi = bladder_fields()
    low = lambda p: 841.6 - p[:, 2]  # noqa: E731
    m = largest(isosurface(lambda p: np.maximum(np.maximum(out(p), low(p)), -lum(p)), lo, hi, 1.05, 9))
    return Surf(*decimate(m, 24000))


def inner_hit(x):
    """Point of the inner wall under the ureteric opening."""
    h = bladder().b.ray_cast(Vector((x * .6, -12, 861)), Vector(unit(np.array([x * .75, 15.5, -8.0]))))
    return np.array(h[0]), np.array(h[1])


def trigone():
    b = bladder()
    a, c = inner_hit(12.0)[0], inner_hit(-12.0)[0]
    d = np.array([0, NECK[1] - .3, NECK[2] + 5.5])
    m = (a + c + d) / 3
    n = unit(np.cross(c - a, d - a))
    n *= np.sign((np.array([0, -15, 880.0]) - m) @ n)
    lum = bladder_fields()[1]

    def field(p, nn):
        q = p - ((p - m) @ n)[:, None] * n
        e = []
        for u, v, w in ((a, c, d), (c, d, a), (d, a, c)):
            g = np.cross(v - u, n)
            g = unit(g) * np.sign((w - u) @ g)
            e.append((q - u) @ g)
        x = np.minimum(np.min(e, 0) + 1.4, 8 - np.abs((p - m) @ n))
        return np.where(np.abs(lum(p)) < 1.0, x, -3)
    v, f = pc.patch(b, field, .35, 1.3)
    v, f = largest((v, f))
    return sheet(smooth(v, f, 3), f, 1.3)


@once
def ureter_line():
    """Ureter (left) from the bladder to the brim of the pelvis: beside the
    cervix, up the side wall behind the ovary and medial to the branches of the
    internal iliac artery, in front of the iliac vessels. Above z 985 the old
    ureter goes on."""
    o = inner_hit(12.0)[0]
    p = np.array([o + [-.8, -1.2, .4], o + [4.5, 4.5, 1.2], [21.5, 14.5, 857.5], [27.5, 21.5, 864], [31.0, 26.4, 875], [30.8, 28.6, 889], [29.0, 27.2, 901],
                  [27.8, 22.6, 911], [27.0, 18.2, 920], [25.6, 12.0, 930], [23.4, 4.6, 938.5], [21.4, -3.0, 946], [21.4, -10.0, 953], [22.6, -15.4, 960.5],
                  [25.2, -18.9, 969], [28.4, -20.4, 978], [30.1, -20.4, 986]])
    return resample(spline(p, 200), 130)


def ureter(side):
    """The old ureter down to the brim of the pelvis, then the new course."""
    s, z0 = 1 if side == "l" else -1, 987.0
    v, f = atlas().mesh("Ureter." + side)
    top = cut(v, f, [0, 0, z0], [0, 0, 1])
    line = ureter_line() * [s, 1, 1]
    rim = top[0][np.abs(top[0][:, 2] - z0) < .01]
    ring = rim.mean(0)
    wide = float(np.linalg.norm(rim - ring, axis=1).mean())
    up = top[0][(top[0][:, 2] > z0 + 3) & (top[0][:, 2] < z0 + 5)].mean(0) - ring
    k = line[:, 2] < z0 - 4
    n = int(k.sum())
    w = step01(line[k][:, 2], 960, z0)[:, None]  # led over to where the old one really is
    end = line[k] + (ring - np.array([s * 30.2, -20.4, z0])) * w
    p = np.vstack([end, ring, ring + unit(up) * 2.5])
    r = np.full(len(p), 2.2)
    r[:4] = [1.5, 1.6, 1.8, 2.0]
    r[n - 8:n + 1] = np.linspace(2.2, wide, 9)  # meets the old wall flush, then slips inside it
    r[n + 1:] = wide - .7
    return join(top, tube(p, r, 12, 2.2))


# ------------------------------------------------------------------ vessels of the bladder

@once
def umbilical_line():
    """Umbilical artery (left): down the side wall behind the ovary, under the
    broad ligament and forwards beside the bladder."""
    p = np.array([[32.3, 14.6, 931.5], [34.0, 17.6, 925], [35.4, 24.0, 913], [36.0, 28.4, 900], [36.6, 25.6, 885], [37.6, 15.0, 873.5], [37.8, 2.0, 870], [36.4, -11, 869.5],
                  [33.0, -23, 870.0], [30.6, -33, 871.5]])
    return resample(spline(p, 120), 80)


@once
def cord_line(side):
    """The closed part: up the inner face of the front abdominal wall, behind
    the rectus muscle, to the navel."""
    s = 1 if side == "l" else -1
    c = max(V.skeleton(*atlas().mesh("Occluded part of umbilical artery." + side), least=5.0), key=len)[:, :3] * [s, 1, 1]
    c = c if c[0, 2] < c[-1, 2] else c[::-1]
    up = c[c[:, 2] > 899]
    p = np.vstack([umbilical_line()[-1:], [[29.2, -41.5, 878], [27.6, -47.5, 889]], up[2:-5:3], up[-1:]])
    c = resample(spline(p, 160), 110)
    wall_ = atlas().surf("Rectus abdominis muscle." + side)
    fix = np.zeros(110, bool)
    fix[:4] = fix[-1:] = True
    gap = 3.2 - 9 * step01(c[:, 2], 978, 1010)  # at the navel it joins the ring in the wall
    for _ in range(60):
        q = c * [s, 1, 1]
        d, _, _ = signed(wall_, q)
        near = (d < gap) & ~fix
        if not near.any():
            break
        c[near] += [0, .7, 0]
        for _ in range(3):
            c[1:-1] = np.where(fix[1:-1, None], c[1:-1], c[1:-1] * .5 + (c[:-2] + c[2:]) * .25)
    return c


def on_bladder(x, y):
    """Point of the upper face of the bladder and its normal."""
    h = bladder().b.ray_cast(Vector((x, y, 900)), Vector((0, 0, -1)))
    return np.array(h[0]), np.array(h[1])


def lie_on(pts, r, n=16):
    """Small artery that ends on the wall of the bladder: points as given,
    then stretched over the surface."""
    c = spline(np.array(pts, float), n)
    r = np.linspace(*r, n)
    for _ in range(4):
        d, q, m = signed(bladder(), c)
        k = d < r + .1
        c[k] = q[k] + m[k] * (r[k] + .1)[:, None]
        c[1:-1] = c[1:-1] * .7 + (c[:-2] + c[2:]) * .15
    return np.c_[c, r]


@once
def superior_vesical():
    u = umbilical_line()
    at = lambda y: u[int(np.argmin(np.abs(u[45:, 1] - y))) + 45]  # noqa: E731
    top = lambda x, y, h=.7: (lambda q: q[0] + q[1] * h)(on_bladder(x, y))  # noqa: E731
    a = lie_on([at(-3), top(27, -4, 1.6), top(20, -3), top(12, -5), top(5, -8)], (.95, .5), 26)
    b = lie_on([at(-20), top(24, -23, 1.2), top(17, -25), top(9, -28), top(4, -33)], (.95, .5), 26)
    return [a, b, lie_on([a[11, :3], top(15, 1), top(8, 4)], (.6, .35), 12), lie_on([a[14, :3], top(13, -11), top(7, -15)], (.6, .35), 12),
            lie_on([b[9, :3], top(18, -18), top(11, -17)], (.6, .35), 12)]


@once
def inferior_vesical(side):
    """The old trunk down to the level of the cervix, then new branches to the
    base of the bladder, the end of the ureter and the front of the vagina."""
    s = 1 if side == "l" else -1
    c = max(V.skeleton(*atlas().mesh("Inferior vesical artery." + side), least=5.0), key=len) * [s, 1, 1, 1]
    c = c if c[0, 2] > c[-1, 2] else c[::-1]
    t = np.array([c[0, :3], [32.6, 17.6, 921], [33.6, 25.5, 909], [34.0, 30.6, 897], [35.4, 28.6, 885], [36.0, 20.0, 873.5]])
    base = lambda y, z: (lambda h: np.array(h[0]) + np.array(h[1]) * .5)(bladder().b.ray_cast(Vector((60, y, z)), Vector((-1, 0, 0))))  # noqa: E731
    e = [base(3, 855), base(-4, 850)]
    p = np.vstack([t, [[34.0, 12.0, 863], [28.5, 7.2, 856.5]], e[:1]])
    main = np.c_[spline(p, 50), np.linspace(1.25, .8, 50)]
    a = lie_on([main[-3, :3], e[1], base(-10, 847.5), base(-17, 848)], (.75, .35), 16)
    b = lie_on([main[-2, :3], base(6, 859), base(5, 864), base(1, 867)], (.6, .3), 14)
    f = vax().world([[13.0, -4.6, 48], [8.0, -5.8, 43], [5.0, -6.6, 37]])
    g = np.c_[spline(np.vstack([main[44, :3], [21.5, 8.0, 850.5], f]), 18), np.linspace(.6, .25, 18)]
    for _ in range(5):
        d = vagina_outer(g[:, :3])
        h = .05
        n = unit(np.stack([(vagina_outer(g[:, :3] + np.eye(3)[k] * h) - vagina_outer(g[:, :3] - np.eye(3)[k] * h)) for k in range(3)], 1))
        g[:, :3] += n * np.where(d < g[:, 3] * .6, g[:, 3] * .6 - d, 0)[:, None]
    u = ureter_line()[6]
    w = np.c_[spline(np.array([main[41, :3], (main[41, :3] + u) / 2 + [0, 0, 1.5], u + [1.0, -.6, 2.0]]), 8), np.linspace(.5, .3, 8)]
    return [main, a, b, g, w]


def add_vessels():
    A = atlas()
    text = {
        "Umbilical artery": "Primo ramo della divisione anteriore dell'arteria iliaca interna. Nel feto porta il sangue alla placenta; nell'adulto resta aperto solo il primo tratto, "
        "che dà le arterie vescicali superiori. Nella donna scende dietro l'ovaio e passa sotto il legamento largo per raggiungere il fianco della vescica.",
        "Superior vesical arteries": "In numero variabile (qui due), nascono dal tratto ancora aperto dell'arteria ombelicale e irrorano la parte superiore della vescica. Possono dare un ramo all'uretere.",
        "Occluded part of umbilical artery": "Cordone fibroso che resta dell'arteria ombelicale dopo la nascita. Sale fra la fascia trasversale e il peritoneo, sulla faccia interna della parete addominale, "
        "fino all'ombelico e solleva la piega ombelicale mediale.",
        "Inferior vesical artery": "Ramo della divisione anteriore dell'arteria iliaca interna per il fondo della vescica, il tratto inferiore dell'uretere e la parete anteriore della vagina. "
        "Nella donna è spesso sostituita dall'arteria vaginale."}
    u = np.c_[umbilical_line(), np.interp(np.arange(80), [0, 8, 79], [1.5, 1.75, 1.35])]
    for s in "lr":
        for b, m in (("Umbilical artery", lambda: V.tree(u)), ("Superior vesical arteries", lambda: V.tree(*superior_vesical(), step=1.0)),
                     ("Occluded part of umbilical artery", lambda s=s: tube(cord_line(s), np.full(110, 1.25), 10, 2.0)), ("Inferior vesical artery", lambda s=s: V.tree(*inferior_vesical(s), step=1.0))):
            n = b + "." + s
            if not wanted(b, "neighbours"):
                continue
            o = A.at[n].by[n]
            m = m()
            kw = {k: o[k] for k in ("name_it", "name_la", "parent", "group", "color", "material") if o.get(k)}
            P.R.by.setdefault(n, o)
            only, P.only = P.only, None
            P.add(b, m if s == "l" else mirror(*m), n, text[b], side=s, body="female", region="Pelvi", **kw)
            P.only = only
            MALE.append((n, "Nel corpo femminile segue utero, vagina e vescica: ha la sua versione"))


# ------------------------------------------------------------------ neighbours that make room

GUT = ("Ileum", "Jejunum", "Caecum", "Vermiform appendix", "Rectum", "Sigmoid colon", "Descending colon", "Free taenia", "Mesocolic taenia", "Omental taenia",
       "Omental appendices", "Mesentery", "Meso-appendix", "Sigmoid mesocolon", "Greater omentum", "Appendicular artery", "Ileal arteries",
       "Ileal veins", "Jejunal arteries", "Jejunal veins", "Sigmoid arteries", "Sigmoid veins", "Superior anorectal artery", "Superior anorectal vein",
       "Superior anorectal nodes", "Middle anorectal artery.l", "Middle anorectal artery.r", "Postvesical nodes", "Appendicular nodes", "Juxta-intestinal mesenteric nodes", "Paracolic superior mesenteric nodes")
TRUNKS = ("Inferior mesenteric artery", "Inferior mesenteric vein", "Superior mesenteric artery", "Superior mesenteric vein", "Ileocolic artery", "Ileocolic vein")
BESIDE = ("Vesical venous plexus", "Prevesical nodes", "Lateral vesical nodes", "Median umbilical ligament")


@once
def organs():
    """Every new organ and fold of both sides as one set of closed shells."""
    one = [wall_part(None, None), (bladder().v, bladder().f), (vax().world(vagina_wall()[0]), vagina_wall()[1])]
    for m in (tube_part(0, S_AMP, .9), infundibulum(), fimbriae(), ovarian_fimbria(), ovary(), mesosalpinx(), mesovarium(), mesometrium(),
              round_ligament(), ligament_of_ovary(), suspensory(), uterosacral(), cardinal()):
        one += [m, mirror(*m)]
    return Surf(*join(*one))


@once
def organ_grid():
    """Distance to the outer surface of the organs (their cavities count as inside)."""
    g = Grid(organs(), [-66, -56, 796], [66, 44, 992], 1.7, 14.0)
    uf = uterus_field()
    ax = [g.lo[k] + g.step * np.arange(g.n[k]) for k in range(3)]
    p = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
    near = np.flatnonzero((np.abs(p[:, 0]) < 40) & (p[:, 2] > 798))
    d = np.full(len(p), 1e3)
    d[near] = np.minimum(np.minimum(uf(p[near]), vagina_outer(p[near])), bladder_fields()[0](p[near]))
    g.d = np.minimum(g.d, d.reshape(g.n))
    return g


def blur(a, sigma, h):
    m = int(3 * sigma / h)
    k = np.exp(-(np.arange(-m, m + 1) * h / sigma) ** 2 / 2)
    k /= k.sum()
    for ax in (0, 1):
        a = np.apply_along_axis(lambda x: np.convolve(np.pad(x, m, mode="edge"), k, "valid"), ax, a)
    return a


@once
def lift_map():
    """How far the bowel must rise at each (x, y): roof of the organs less floor
    of the bowel, spread out smoothly."""
    A, h = atlas(), 2.0
    lo, n = np.array([-110.0, -96.0]), (111, 78)

    def top(v, f, sign):
        v, f = subdivide(v, f, 2.5)
        out = np.full(n, -1e4)
        i = np.round((v[:, :2] - lo) / h).astype(int)
        k = ((i >= 0) & (i < n)).all(1)
        np.maximum.at(out, tuple(i[k].T), sign * v[k, 2])
        return out
    o = organs()
    roof = top(o.v[:], o.f, 1)
    # The suspensory ligaments climb the wall beside the bowel, not under it.
    roof = np.minimum(roof, 928)
    floor = np.full(n, -1e4)
    for name in ("Ileum", "Vermiform appendix", "Greater omentum"):
        floor = np.maximum(floor, top(*A.mesh(name), -1))
    floor = -floor
    need = np.where((roof > 0) & (floor < 5e3), np.maximum(roof + 2.5 - floor, 0), 0)
    need = np.minimum(need, 45)
    g = need
    for _ in range(2):  # widen by one cell
        q = np.pad(g, 1, mode="edge")
        g = np.max([q[1 + a:1 + a + n[0], 1 + b:1 + b + n[1]] for a in (-1, 0, 1) for b in (-1, 0, 1)], 0)
    out = blur(g, 9.0, h)
    for _ in range(6):
        out = np.maximum(out, blur(np.maximum(out, need), 7.0, h))
    return lo, h, blur(out, 4.0, h)


@once
def rectum():
    return atlas().surf("Rectum")


def rings(name, first, n):
    """Middle line of a bowel: centres of the rings at equal distance along the
    wall from the rows of vertices `first`, and their mean radius."""
    v, f = atlas().mesh(name)
    a, b, _ = pc.neighbours(len(v), f)
    w = np.linalg.norm(v[a] - v[b], axis=1)
    g = np.where(first(v), 0.0, 1e6)
    for _ in range(600):
        h = g.copy()
        np.minimum.at(h, a, g[b] + w)
        if np.abs(h - g).max() < 1e-6:
            break
        g = h
    e = np.linspace(0, np.percentile(g[g < 1e5], 99.5), n)
    out = []
    for x, y in zip(e[:-1], e[1:]):
        k = (g >= x) & (g <= y)
        c = v[k].mean(0)
        out.append([*c, np.linalg.norm(v[k] - c, axis=1).mean()])
    return np.array(out)


def risen(p):
    """The bowel and all that hangs from it rise and are pressed together a
    little; the back wall, the rectum and what lies above z 1060 stay."""
    lo, h, m = lift_map()
    x = np.clip((p[:, :2] - lo) / h, 0, np.array(m.shape) - 1.001)
    i = x.astype(int)
    t = x - i
    up = 0
    for c in np.ndindex(2, 2):
        up = up + np.prod(np.where(np.array(c), t, 1 - t), axis=1) * m[tuple((i + c).T)]
    back = np.interp(p[:, 2], [900, 930, 960, 1000, 1060], [50, 20, -5, -18, -22])
    up = up * step01(back - p[:, 1], 0, 24) * (1 - step01(p[:, 2], 925, 1062))
    k = np.flatnonzero(up > .02)
    d = rectum().dist(p[k]) if len(k) else np.zeros(0)
    up[k] *= step01(d, 0, 20)
    return np.stack([0 * up, 0 * up, up], 1)


N_BOWEL = 90
# New middle line and share of the old width, from the anal canal upwards. The
# rectum of the atlas is distended and lies far behind the vagina; here its
# front wall comes to the septum behind the vagina, and above it leaves room
# for the pouch between uterus and rectum. The sigmoid colon then runs between
# the uterus and the promontory and in front of the left psoas.
BOWEL_WAY = np.array([[-3.3, 42.7, 830.4, 1], [-2.8, 34.2, 838.0, 1.10], [-2.0, 32.4, 846.5, 1.09], [-1.1, 38.0, 857, .95], [-.3, 45.0, 867.5, .83], [.6, 50.2, 878, .74], [1.6, 51.6, 888, .67],
                      [2.8, 49.4, 897.5, .60], [4.4, 42.6, 905.0, .56], [6.4, 32.0, 911.2, .52], [8.2, 20.0, 918.0, .50], [8.8, 7.5, 926.0, .54], [9.2, -6.0, 934.0, .58],
                      [13, -20, 942.0, .62], [23, -32, 947.5, .70], [37, -39, 949.5, .80], [51, -42.5, 949, .90]])


@once
def bowel_line():
    """Old middle line of rectum and sigmoid colon as one: x, y, z, radius."""
    r = rings("Rectum", lambda v: v[:, 2] < 828.5, 14)[:9]
    s = rings("Sigmoid colon", lambda v: rectum().dist(v) < 1.2, 26)
    p = np.vstack([r, [[5.0, 41.0, 902.0, 24.5]], s[1:]])
    for _ in range(3):
        p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return resample_with(p, N_BOWEL)


def resample_with(p, n):
    """Even points along a line whose rows carry more than x, y, z."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1))]
    u = np.linspace(0, s[-1], n)
    return np.stack([np.interp(u, s, p[:, k]) for k in range(p.shape[1])], 1)


@once
def bowel_move():
    """Old and new middle line, the turn between them, the change of width and
    the old radius, point by point."""
    c0 = bowel_line()
    end = c0[-1, :3]
    way = np.vstack([BOWEL_WAY, [[*(end - unit(end - c0[-7, :3]) * 7), 1], [*end, 1]]])
    d = spline(way[:, :3], 400)
    at = np.array([np.linalg.norm(d - p, axis=1).argmin() for p in way[:, :3]])
    c1 = resample_with(np.c_[d, np.interp(np.arange(400), at, way[:, 3])], N_BOWEL)
    # The same level of the rectum in both: the lines are matched by height below, by length above.
    a, b = unit(np.gradient(c0[:, :3], axis=0)), unit(np.gradient(c1[:, :3], axis=0))
    ends = np.minimum(np.arange(N_BOWEL), np.arange(N_BOWEL)[::-1]) / 7
    rot = []
    for x, y, e in zip(a, b, np.clip(ends, 0, 1)):
        k = np.cross(x, y)
        n = np.linalg.norm(k)
        g = np.arctan2(n, x @ y) * e
        k = k / max(n, 1e-9)
        K = np.array([[0, -k[2], k[1]], [k[2], 0, -k[0]], [-k[1], k[0], 0]])
        rot.append(np.eye(3) + np.sin(g) * K + (1 - np.cos(g)) * K @ K)
    return c0[:, :3], c1[:, :3], np.array(rot), c1[:, 3], c0[:, 3]


def lifted(p):
    """Bowel moved for the uterus: rectum and sigmoid colon are led along a new
    way and narrowed, the rest rises."""
    c0, c1, rot, width, rad = bowel_move()
    out = risen(p)
    for k in np.array_split(np.arange(len(p)), max(1, len(p) // 3000)):
        q = p[k]
        rel = q[:, None] - c0[None]
        d = np.linalg.norm(rel, axis=2)
        near = d.min(1)
        w = np.exp(-(d ** 2 - near[:, None] ** 2) / (4 * 8.0 ** 2))
        w /= w.sum(1, keepdims=True)
        R = rad[None] * 1.15
        less = np.where(d < R, width[None], (d - R * (1 - width[None])) / np.maximum(d, 1e-6))  # beyond the wall things keep their distance to it
        to = np.einsum("nij,mnj->mni", rot, rel) * less[..., None] + c1[None]
        move = (w[..., None] * to).sum(1) - q
        m = (1 - step01(near, 28, 80))[:, None]
        out[k] = out[k] * (1 - m) + move * m
    low = step01(p[:, 2], 826, 836)  # joins the anal canal, which stays
    return p + out * low[:, None]


def appendix_shift(p):
    """The pelvic appendix lay along the external iliac vein: it is drawn up and
    lies in front of the vessels."""
    d = np.abs(atlas().surf("Vermiform appendix").dist(p))
    k = step01(-p[:, 2], -946, -926)
    up = np.maximum(938 - p[:, 2], 0) * .36
    mv = np.stack([.5 * k, -8.5 * k + .35 * up, 4.0 * k + up], 1)
    return mv * (1 - step01(d, 3, 22))[:, None]


@once
def wall_grid():
    """Distance to the bones, muscles, great vessels and nerves around the bowel.
    What lies on the back wall also closes the space behind it, the thin muscle
    sheets of the front wall the space in front."""
    A = atlas()
    lo, hi, h = np.array([-72.0, -80, 872]), np.array([76.0, 70, 1040]), 2.0
    back = ("Sacrum", "Vertebra L5", "Vertebra L4", "Intervertebral disc L5-S1", "Intervertebral disc L4-L5", "Psoas major.l", "Psoas major.r")
    front = ("Transversus abdominis muscle.l", "Transversus abdominis muscle.r", "Rectus abdominis muscle.l", "Rectus abdominis muscle.r")

    def of(names):
        g = None
        for x in names:
            if x in A.at:
                e = Grid(A.surf(x), lo, hi, h, 14.0)
                if g is None:
                    g = e
                g.d = np.minimum(g.d, e.d)
        return g
    g, fr = of(back), of(front)
    ax = [g.lo[k] + h * np.arange(g.n[k]) for k in range(3)]
    p = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
    cord = [lambda q, c=cord_line(x) * [1 if x == "l" else -1, 1, 1]: sd_tube(c[::3], 1.4)(q) for x in "lr"]
    for f in cord:
        fr.d = np.minimum(fr.d, f(p).reshape(g.n))
    low = np.minimum(vessels(p, "gut"), np.minimum(two_sided(ureter_line()[::3], 2.4)(p), two_sided(suspensory_line()[::3], 3.6)(p)))
    thin = [A.mesh(n) for b in FLAT for n in (b, b + ".l", b + ".r") if n in A.at]
    s = Surf(*join(*thin))
    low = np.minimum(low, np.array([s.b.find_nearest(x, 9.0)[3] or 9.0 if s.b.find_nearest(x, 9.0)[0] is not None else 9.0 for x in p.tolist()]) - 1.2)
    low = low.reshape(g.n)
    z, y = p[:, 2].reshape(g.n), p[:, 1].reshape(g.n)
    out = np.minimum(g.d, np.minimum(low, fr.d))
    keep = np.maximum(0, np.where(p[:, 0].reshape(g.n) < -13, 926, 944) - z) + np.maximum(0, (z - 1012) / 2) + np.maximum(0, -46 - y)  # the shadow is for the back wall above the pelvis
    for k in range(1, 9):
        q = np.full_like(low, 14.0)
        q[:, k:] = low[:, :-k] - .4 * k * h  # deeper the farther behind, so the way out is forwards
        out = np.minimum(out, q + keep)
        if k > 5:
            continue
        q = np.full_like(low, 14.0)
        q[:, :-k] = fr.d[:, k:]
        out = np.minimum(out, q)
    g.d = out
    return g


FLAT = ("Superior hypogastric plexus", "Abdominal aortic plexus", "Intermediate common iliac nodes", "Medial common iliac nodes", "Lateral common iliac nodes", "Internal iliac nodes",
        "Lateral external iliac nodes", "Intermediate external iliac nodes", "Genital branch of genitofemoral nerve")


VESSELS = {"iliac": ["External iliac vein", "External iliac artery", "Common iliac artery", "Common iliac vein", "Internal iliac vein", "Internal iliac artery"],
           "gut": ["Abdominal aorta", "Inferior vena cava (abdominal part)", "Superior hypogastric plexus", "Median sacral vein", "Median sacral artery", "Medial external iliac nodes", "Iliac lymphatic vessels",
                   "Inferior epigastric vein", "Inferior epigastric artery", "Deep circumflex iliac vein", "Deep circumflex iliac artery", "Femoral branch of genitofemoral nerve", "Psoas minor"]}


@once
def vessel_surfs(kind):
    A, out = atlas(), []
    for b in VESSELS["iliac"] + (VESSELS["gut"] if kind == "gut" else []):
        for n in (b, b + ".l", b + ".r"):
            if n in A.at:
                v, f = A.mesh(n)
                out += [Surf(*m) for m in pieces(v, f)]
    for w in ("vein", "artery"):  # where one opens into the next, both are open tubes
        for s in ".l", ".r":
            out.append(Surf(*join(*[A.mesh(b + s) for b in VESSELS["iliac"] if w in b])))
    return out


def vessels(p, kind, far=9.0):
    """Distance to the vessels, lumen included: the exported walls are open
    tubes, so inside and outside come from the middle line, not the faces."""
    d = np.full(len(p), far)
    for s in vessel_surfs(kind):
        lo, hi = s.v.min(0) - far, s.v.max(0) + far
        k = np.flatnonzero(((p > lo) & (p < hi)).all(1))
        if not len(k):
            continue
        e = np.full(len(k), far)
        q, n = np.zeros((len(k), 3)), np.zeros((len(k), 3))
        for j, x in enumerate(p[k].tolist()):
            h = s.b.find_nearest(x, far)
            if h[0] is not None:
                e[j], q[j], n[j] = h[3], h[0], h[1]
        close_ = np.flatnonzero(e < 7.5)
        for j in close_:  # inside if the wall is met on opposite sides
            c, hit = Vector(p[k[j]]), 0
            for u in DIRS:
                hit += s.b.ray_cast(c, u, 13.0)[0] is not None and s.b.ray_cast(c, -u, 13.0)[0] is not None
            if hit >= (2 if len(s.v) < 1200 else 4):
                e[j] = -e[j]
        d[k] = np.minimum(d[k], e)
    return d


DIRS = [Vector(unit(np.array(u, float))) for u in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 0), (1, -1, 0), (0, 1, 1), (0, 1, -1), (1, 0, 1), (1, 0, -1))]


def off_wall(v, w, f):
    """Where the move led a mesh into the walls or vessels around it, back out
    of them, forwards rather than backwards."""
    if (wall_grid()(w) > .2).all():
        return w
    return pressed(w, f, .5, 26, 3, grid=wall_grid(), bias=(0, -.7, .15))


def together(v, w, sigma=6.0, h=3.0):
    """A pleated sheet gives way as a whole: the shift of each point is that of
    its surroundings in space, the largest shifts counting most."""
    lo = v.min(0) - 4 * sigma
    n = np.ceil((v.max(0) + 4 * sigma - lo) / h).astype(int) + 1
    d = w - v
    m = np.linalg.norm(d, axis=1) + .04
    i = tuple(np.round((v - lo) / h).astype(int).T)
    out = np.zeros_like(v)
    den = np.zeros(n)
    np.add.at(den, i, m)
    den = blur(den, sigma, h)
    for k in range(3):
        g = Grid.__new__(Grid)
        g.lo, g.step, g.n = lo, h, n
        a = np.zeros(n)
        np.add.at(a, i, m * d[:, k])
        g.d = blur(a, sigma, h) / np.maximum(den, 1e-9)
        out[:, k] = g(v)
    return v + out


ONE = ("Ileum", "Mesentery", "Ileal arteries", "Ileal veins", "Jejunum", "Jejunal arteries", "Jejunal veins")


@once
def small_bowel():
    """Ileum, mesentery and their vessels leave the back wall together, so
    they keep their places towards each other."""
    A = atlas()
    m = [A.mesh(n) for n in ONE]
    ws = []
    for n, (v, f) in zip(ONE, m):
        d = lifted(v) + appendix_shift(v)
        ws.append(pressed(rooted(v, stiff(v, f, d)) if "arter" in n or "vein" in n else d, f))
    v, f = join(*[(w, x[1]) for w, x in zip(ws, m)])
    for _ in range(14):
        v = together(v, pressed(v, f, .5, 3, 3, grid=wall_grid(), bias=(0, -.7, .15)))
    cuts = np.cumsum([len(w) for w in ws])[:-1]
    return dict(zip(ONE, np.split(v, cuts)))


def pressed(v, f, gap=.6, rounds=14, spread=5, limit=14.0, grid=None, bias=None):
    """Moves a mesh off the new organs, softly."""
    g = grid or organ_grid()
    lo, hi = g.lo + 2, g.lo + g.step * (g.n - 1) - 2
    for i in range(rounds):
        k = np.flatnonzero(((v > lo) & (v < hi)).all(1))
        d = g(v[k]) if len(k) else np.zeros(0)
        j = (d < gap) & (d > -limit)
        if not j.any() or (gap - d[j]).max() < .08:
            break
        k, d, e = k[j], d[j], .8
        n = unit(np.stack([g(v[k] + np.eye(3)[c] * e) - g(v[k] - np.eye(3)[c] * e) for c in range(3)], 1))
        if bias is not None:
            n = np.where((d < -1)[:, None], unit(n + np.array(bias)), n)
        push = np.zeros_like(v)
        push[k] = n * (gap - d)[:, None]
        s = smooth(push, f, max(1, int(spread * (1 - i / rounds))), .5)
        s *= min(2.5, np.linalg.norm(push, axis=1).max() / max(np.linalg.norm(s, axis=1).max(), 1e-6))
        v = v + s * .8
    return v


def piecewise(v, f, w, gap=.5):
    """Small loose bodies (fat tags, nodes) travel whole: each one takes the mean
    shift of its points, then slides off the organs."""
    a, b = organ_grid(), wall_grid()
    g = lambda q: np.minimum(a(q), b(q))  # noqa: E731
    lab = pc.components(len(v), f)
    out = v.copy()
    for c in np.unique(lab[f[:, 0]]):
        k = np.flatnonzero(lab == c)
        q = v[k] + (w[k] - v[k]).mean(0)
        for _ in range(60):
            d = g(q)
            if d.min() > gap:
                break
            i = np.argsort(d)[:max(4, len(q) // 8)]
            n = np.stack([g(q[i] + np.eye(3)[a]) - g(q[i] - np.eye(3)[a]) for a in range(3)], 1).mean(0)
            n = unit(n + [0, 0, .35])
            q = q + n * min(1.2, gap - d.min() + .1)
        out[k] = q
    return out


def stiff(v, f, w):
    """The displacement of a small tube is averaged over its cross-section."""
    return v + smooth(w - v, f, 10, .5)


def neighbour(name, how):
    """Female variant of an existing object, with its card and place."""
    A = atlas()
    o = A.at[name].by[name]
    v, f = A.mesh(name)
    w = how(v, f)
    print("  %-40s moved up to %.1f mm" % (name, np.linalg.norm(w - v, axis=1).max()))
    if np.linalg.norm(w - v, axis=1).max() < .35:
        return
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    if (np.unique(e, axis=0, return_counts=True)[1] == 1).any():  # vessels of the first export are open at their ends
        w, f = pc.close(w, f)
    kw = {k: o[k] for k in ("name_it", "name_la", "group", "parent", "color", "material", "definition") if o.get(k)}
    src = (o.get("note_source") or pc.SRC_ZA % P.script).rstrip(".") + ". Posizione adattata nel corpo femminile per fare spazio a utero e annessi (tools/%s)" % P.script
    over = dict(o.get("set") or {}, body="female", desc_source=src)
    if o.get("note_it"):
        kw["note_it"] = over["desc_it"] = o["note_it"].rstrip()
    if o["base"] in HERS:
        kw["note_it"] = over["desc_it"] = HERS[o["base"]]
    P.R.by.setdefault(name, o)
    only, P.only = P.only, None  # already chosen by `wanted`
    P.add(o["base"], (w, f), name, "", side=o.get("side"), source=src, body="female", set=over, note_source=src, **kw)
    P.only = only
    MALE.append((name, "Il corpo femminile ha la sua versione, spostata per far posto a utero e annessi"))


MALE = []
HERS = {"Vesical venous plexus": "Circonda il fondo e la parte bassa della vescica e l'inizio dell'uretra, comunica con il plesso venoso vaginale, riceve la vena dorsale profonda del clitoride e "
        "si scarica con le vene vescicali nelle vene iliache interne."}


@once
def trunks():
    A = atlas()
    return Surf(*join(*[A.mesh(n) for n in TRUNKS if n in A.at]))


def rooted(v, w):
    """Branches stay joined to the mesenteric trunks, which do not move."""
    return v + (w - v) * step01(np.abs(trunks().dist(v)), 0, 14)[:, None]


def add_neighbours():
    A = atlas()
    move = lambda v: lifted(v) + appendix_shift(v)  # noqa: E731
    for n in GUT:
        if n not in A.at or not wanted(n, "neighbours"):
            continue
        thin = "arter" in n or "vein" in n
        if n == "Postvesical nodes":  # in women they lie between bladder and vagina
            neighbour(n, lambda v, f: piecewise(v, f, v + [0, -31, -3]))
        elif "nodes" in n or n == "Omental appendices":
            neighbour(n, lambda v, f: piecewise(v, f, move(v)))
        elif n.startswith("Middle anorectal"):  # its trunk stays on the wall, its end follows the rectum
            neighbour(n, lambda v, f: pressed(v + (stiff(v, f, lifted(v)) - v) * (1 - step01(np.abs(rectum().dist(v)), 2, 20))[:, None], f, .3, 20, 8))
        elif n in ONE:
            neighbour(n, lambda v, f, n=n: small_bowel()[n] if n == "Mesentery" else off_wall(v, small_bowel()[n], f))
        elif n == "Rectum":
            neighbour(n, lambda v, f: pressed(lifted(v), f, 2.0, 20, 8))
        else:
            neighbour(n, lambda v, f, t=thin: off_wall(v, pressed(rooted(v, stiff(v, f, move(v))) if t else move(v), f), f))
    for b in BESIDE:
        for n in (b, b + ".l", b + ".r"):
            if n in A.at and wanted(n, "neighbours"):
                neighbour(n, (lambda v, f: piecewise(v, f, v)) if "nodes" in n else (lambda v, f, g=.8 if "Median" in n else .3: pressed(v + ([0, 0, 0] if "Median" not in n else median_shift(v)), f, g, 20, 8)))


def median_shift(v):
    """The cord of the urachus on the inner face of the abdominal wall, clear
    of the bowel."""
    return np.stack([0 * v[:, 0], -3.5 * step01(v[:, 2], 885, 905) * (1 - step01(v[:, 2], 985, 1010)), 0 * v[:, 0]], 1)


# ------------------------------------------------------------------ peritoneum

def fill(g, seed):
    """Everything a flood from `seed` cannot reach counts as inside: closes
    the lumen of a bowel wall in a distance grid."""
    free = g.d > 1.7  # wider than the holes the grid leaves in a thin wall
    hit = np.zeros_like(free)
    hit[tuple(np.round((np.asarray(seed, float) - g.lo) / g.step).astype(int))] = True
    n = 0
    while hit.sum() != n:
        n = hit.sum()
        for _ in range(8):
            for k in range(3):
                q = [slice(None)] * 3
                r = [slice(None)] * 3
                q[k], r[k] = slice(1, None), slice(None, -1)
                w = hit.copy()
                w[tuple(q)] |= hit[tuple(r)]
                w[tuple(r)] |= hit[tuple(q)]
                hit = w & free
    g.d = np.where(hit, g.d, -np.abs(g.d))





def two_sided(line, r):
    """Field of a tube given on the left and present on both sides."""
    f = sd_tube(line, r)
    return lambda p: f(np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1))


class Near:
    """Unsigned distance to a surface, on a grid (for thin folds)."""

    def __init__(self, surf, lo, hi, step, far=12.0):
        self.lo, self.step = np.asarray(lo, float), step
        self.n = np.ceil((np.asarray(hi, float) - self.lo) / step).astype(int) + 1
        ax = [self.lo[k] + step * np.arange(self.n[k]) for k in range(3)]
        d, find = [], surf.b.find_nearest
        for x in np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3).tolist():
            h = find(x, far)[3]
            d.append(far if h is None else h)
        self.d = np.array(d).reshape(self.n)

    __call__ = Grid.__call__


def peritoneum():
    """The old sac with its pelvic part drawn anew: from the front wall over the
    bladder to the uterus, over fundus and broad ligaments and down behind them
    to the vault of the vagina, then up the front of rectum and sigmoid colon.
    The side walls run lateral to ovary and tube, medial to ureter and vessels."""
    A = atlas()
    old = max(pieces(*A.mesh("Parietal peritoneum")), key=lambda m: abs(volume(*m)))
    s = Surf(*old)
    lo, hi, step, cut_z = s.v.min(0) - 8, s.v.max(0) + 8, 2.2, 1000.0
    lo[2] = 866
    top = np.array([hi[0], hi[1], cut_z])
    bag = Grid(s, lo, top, 2.6, 24.0)
    gut = [pressed(lifted(A.mesh(n)[0]), A.mesh(n)[1]) for n in ("Rectum", "Sigmoid colon", "Descending colon")]
    far = Grid(Surf(*join(*[(v, A.mesh(n)[1]) for v, n in zip(gut, ("Rectum", "Sigmoid colon", "Descending colon"))])), lo, top, 2.2, 24.0)
    fill(far, [0, -50, 950])
    walls = Grid(A.surf("Hip bone.l", "Hip bone.r", "Obturator internus.l", "Obturator internus.r", "Sacrum", "Psoas major.l", "Psoas major.r", "Rectus abdominis muscle.l", "Rectus abdominis muscle.r"),
                 lo, top, 2.6, 24.0)
    plo, phi = np.array([-62.0, -62, 866]), np.array([62.0, 40, 932])
    folds = Near(Surf(*join(*[m for q in (mesometrium(), mesosalpinx()) for m in (q, mirror(*q))])), plo, phi, 1.5)
    u, r = umbilical_line(), round_line()
    iring = int(np.argmin(np.linalg.norm(r - [50, -48, 885.5], axis=1)))
    cords = [two_sided(tube_line()[:int(S_AMP * 199):4], tube_radius(np.linspace(0, S_AMP, 200))[:int(S_AMP * 199):4]), two_sided(r[:iring + 4:4], 2.4), two_sided(ureter_line()[2::4], 2.3),
             two_sided(u[::4], 1.6), two_sided(suspensory_line()[4::4], 3.2)]
    e = uterosacral_line()[:34:3]  # they raise the folds beside the pouch
    cords += [two_sided(e - [0, 0, x], 2.0) for x in (-2, 1.5, 5, 8.5)]
    cords.append(two_sided([[44.2, -28, 903], [43.6, -38.5, 884], [43.2, -48, 868]], 5.6))  # the vein beyond its cut end
    cords += [lambda p, c=cord_line(x) * [1 if x == "l" else -1, 1, 1]: sd_tube(c[::4], 1.25)(p) for x in "lr"]


    def limits(p):
        """Where the pelvic part ends behind and at the sides."""
        ax, y, z = np.abs(p[:, 0]), p[:, 1], p[:, 2]
        side = ax - np.interp(y, [-60, -45, -30, 0, 14, 20.5, 25, 29, 45, 60], [36, 50, 53, 53.5, 52, 48.5, 32, 25.5, 25, 24])
        back = y - np.interp(z, [866, 880, 888, 900, 915, 925, 935, 950, 965, 990], [30, 33, 40, 44, 42, 34, 20, 0, -12, -16])
        floor = np.interp(y, [-50, -15, 5, 14, 24, 40, 50], [872, 873, 877, 879, 879, 886, 896]) + 3.5 * step01(ax, 18, 40) - z
        return side, back, floor

    front = lambda p: np.interp(p[:, 2], [866, 873, 880, 890, 905, 920, 932], [-34, -37, -44, -49, -52, -56, -58]) - p[:, 1]  # noqa: E731

    def cover(p):
        """What lifts the peritoneum, each with the clearance it needs."""
        d = np.minimum(uterus_field()(p) - 1.7, np.minimum(bladder_fields()[0](p) - 1.7, vagina_outer(p) - 1.5))
        k = ((p > plo + 1) & (p < phi - 1)).all(1)
        d[k] = np.minimum(d[k], folds(p[k]) - 1.9)
        j = np.flatnonzero(p[:, 2] < 996)
        for f in cords:
            d[j] = np.minimum(d[j], f(p[j]) - 1.5)
        return np.minimum(d, vessels(p, "iliac", 9.0) - 1.4)

    whole = Grid.__new__(Grid)
    whole.lo, whole.step = lo + 1, step
    whole.n = np.ceil((np.array([hi[0], hi[1], cut_z]) - 1 - whole.lo) / step).astype(int) + 1
    p = np.stack(np.meshgrid(*[whole.lo[k] + step * np.arange(whole.n[k]) for k in range(3)], indexing="ij"), -1).reshape(-1, 3)

    def low(p):
        b = bag(p)
        side, back, floor = limits(p)
        k = 4.0
        new = blend(k, *[lambda q, x=x: -x for x in (side, back, floor, front(p))])(p)  # smooth intersection, sign turned
        new = np.maximum(-new, p[:, 2] - 962)
        fade = 60 * step01(p[:, 2], 922, 948)  # these limits belong to the pelvis
        old_ = np.maximum(b, np.maximum(np.maximum(side, back), floor) - fade)
        d = blend(6, lambda q: old_, lambda q: new)(p)
        c = cover(p)
        x = blend(2.0, lambda q: -d, lambda q: c, lambda q: far(q) - 1.5, lambda q: walls(q) - 1.2)(p)
        w = step01(p[:, 2], 972, 992)  # above the pelvis the old sac is kept as it is
        return -x * (1 - w) + b * w
    d = np.concatenate([low(q) for q in np.array_split(p, 16)]).reshape(whole.n)
    d = np.clip(d, -7, 7)
    for k in range(3):  # no slivers
        e = np.pad(d, [(1, 1) if j == k else (0, 0) for j in range(3)], mode="edge")
        i = np.arange(d.shape[k])
        d = np.take(e, i, k) * .15 + np.take(e, i + 1, k) * .7 + np.take(e, i + 2, k) * .15
    whole.d = d
    up = Grid(s, [lo[0], lo[1], cut_z - 20], hi, 4.0, 24.0)

    def field(q):
        z = q[:, 2]
        out = np.empty(len(q))
        k = z < cut_z - 6
        out[k] = whole(q[k])
        out[~k] = up(q[~k])
        return out
    m = largest(isosurface(field, lo + 2, hi - 2, step, 4))
    m = decimate(m, 40000)
    print("  peritoneal sac %.2f l (before %.2f)" % (volume(*m) / 1e6, abs(volume(*old)) / 1e6))
    return sheet(smooth(m[0], m[1], 2, .3), m[1], .8)


# ------------------------------------------------------------------ what is written

F = dict(body="female", region="Pelvi", system="Organi")
ORG, PER = "Urinary bladder", "Greater omentum"


def add_uterus():
    U = dict(F, group="Uterus")
    P.add("Fundus of uterus", lambda: wall_part(T_FUND, None), ORG,
          "Parte dell'utero a cupola che sporge sopra lo sbocco delle due tube. È rivolta in avanti e in alto, sopra la vescica, ed è "
          "coperta dal peritoneo; da qui partono di norma le contrazioni del travaglio.", name_it="Fondo dell'utero", name_la="Fundus uteri",
          tissue="Serosa", **U)
    P.add("Body of uterus", lambda: wall_part(T_ISTH, T_FUND), ORG,
          "Parte principale dell'utero, appiattita dall'avanti all'indietro, fra lo sbocco delle tube e l'istmo. La parete, spessa circa un "
          "centimetro e mezzo, è fatta quasi tutta di muscolatura liscia, il miometrio. Poggia sulla vescica con la faccia anteriore; quella posteriore guarda "
          "il retto e le anse intestinali.", name_it="Corpo dell'utero", name_la="Corpus uteri", tissue="Serosa", **U)
    P.add("Isthmus of uterus", lambda: wall_part(T_CERV, T_ISTH), ORG,
          "Tratto ristretto, lungo circa un centimetro, fra il corpo e il collo dell'utero, dove l'organo si flette in avanti. Nell'ultima parte "
          "della gravidanza si distende e forma il segmento uterino inferiore.", name_it="Istmo dell'utero", name_la="Isthmus uteri",
          tissue="Serosa", **U)
    P.add("Supravaginal part of cervix", lambda: wall_part(T_VAG, T_CERV), ORG,
          "Parte del collo dell'utero sopra l'inserzione della vagina. Davanti è unita alla vescica da tessuto connettivo, dietro è coperta dal "
          "peritoneo della fossa retto-uterina; ai lati riceve i legamenti cardinali e uterosacrali, e l'uretere le passa accanto a 1,5-2 cm.",
          name_it="Parte sopravaginale del collo dell'utero", name_la="Portio supravaginalis cervicis", tissue="Serosa", **U)
    P.add("Vaginal part of cervix", lambda: wall_part(None, T_VAG), ORG,
          "Parte del collo dell'utero che sporge nella vagina, circondata dal fornice. Al centro si apre l'orifizio esterno, tondo in chi non ha "
          "partorito e a fessura trasversale dopo un parto vaginale. È la parte che si vede con lo speculum e da cui si preleva il Pap test.",
          name_it="Parte vaginale del collo dell'utero", name_la="Portio vaginalis cervicis", tissue="Mucosa", **U)
    P.add("Endometrium", endometrium, ORG,
          "Mucosa che riveste la cavità del corpo e del fondo dell'utero, dentro il miometrio. Lo strato funzionale cresce e si sfalda a ogni "
          "ciclo mestruale, quello basale lo rigenera; qui si annida l'embrione.", name_it="Endometrio", name_la="Endometrium", tissue="Mucosa", **U)
    P.add("Uterine cavity", cavity, ORG,
          "Spazio triangolare e molto schiacciato dentro il corpo dell'utero. Agli angoli superiori si aprono le due tube, in basso continua "
          "nel canale cervicale attraverso l'orifizio interno.", name_it="Cavità uterina", name_la="Cavitas uteri", tissue="Mucosa", **U)
    P.add("Cervical canal", canal_lining, ORG,
          "Canale a forma di fuso che attraversa il collo dell'utero, dall'orifizio interno a quello esterno. La mucosa forma pieghe oblique, le "
          "pieghe palmate, e produce un muco la cui densità cambia durante il ciclo. Il modello ne mostra il rivestimento.",
          name_it="Canale cervicale", name_la="Canalis cervicis uteri", tissue="Mucosa", **U)


def add_tubes():
    T = dict(F, group="Uterine tube", both_sides=True)
    P.add("Isthmus of uterine tube", lambda: tube_part(0, S_ISTH, .42), ORG,
          "Terzo mediale della tuba uterina, stretto e con parete muscolare spessa. Parte dall'angolo dell'utero, sopra il legamento rotondo, e corre di lato "
          "nel margine superiore del legamento largo.", name_it="Istmo della tuba uterina", name_la="Isthmus tubae uterinae", tissue="Serosa", **T)
    P.add("Uterine part of uterine tube", intramural, ORG,
          "Primo tratto della tuba, lungo circa un centimetro e largo meno di un millimetro, che attraversa la parete dell'utero. Va dall'angolo della cavità uterina, dove si "
          "apre l'ostio uterino, all'istmo; il modello ne mostra il rivestimento.", name_it="Parte uterina della tuba uterina", name_la="Pars uterina tubae uterinae", tissue="Mucosa", **T)
    P.add("Ampulla of uterine tube", lambda: decimate(tube_part(S_ISTH, S_AMP), 15000), ORG,
          "Tratto più lungo e largo della tuba uterina, tortuoso, che si incurva sopra l'ovaio. Qui avviene di solito la fecondazione, ed è la sede più "
          "frequente della gravidanza extrauterina.", name_it="Ampolla della tuba uterina", name_la="Ampulla tubae uterinae", tissue="Serosa", **T)
    P.add("Infundibulum of uterine tube", infundibulum, ORG,
          "Estremità laterale della tuba uterina, a imbuto. Si apre nella cavità peritoneale con l'orifizio addominale, vicino all'ovaio, e porta "
          "le fimbrie sul margine.", name_it="Infundibolo della tuba uterina", name_la="Infundibulum tubae uterinae", tissue="Serosa", **T)
    P.add("Fimbriae of uterine tube", fimbriae, ORG,
          "Frange della mucosa sul margine dell'infundibolo. All'ovulazione si avvicinano alla superficie dell'ovaio e, con il movimento delle ciglia, "
          "guidano l'ovocita nella tuba.", name_it="Fimbrie della tuba uterina", name_la="Fimbriae tubae uterinae", tissue="Mucosa", **T)
    P.add("Ovarian fimbria", ovarian_fimbria, ORG,
          "La più lunga delle fimbrie della tuba uterina: raggiunge l'estremità tubarica dell'ovaio e vi si attacca.", name_it="Fimbria ovarica",
          name_la="Fimbria ovarica", tissue="Mucosa", **T)
    O = dict(name_it="Ovaio", name_la="Ovarium", tissue="Capsule", **F)
    text = ("Gonade femminile, a forma di mandorla, di circa 3 x 2 x 1 cm. Sta nella fossa ovarica della parete laterale della pelvi, sotto i vasi "
            "iliaci esterni e davanti all'uretere, legata al legamento largo dal mesovario. Matura gli ovociti e produce estrogeni e progesterone; "
            "la superficie diventa più irregolare con le ovulazioni.")
    P.add("Ovary", lambda: ovary("l"), ORG, text, side="l", **O)
    P.add("Ovary", lambda: mirror(*ovary("r")), ORG, text, side="r", **O)


def add_vagina():
    V = dict(F, group="Vagina", tissue="Mucosa")
    P.add("Anterior wall of vagina", lambda: vagina_part("anterior"), ORG,
          "Parete della vagina rivolta verso la vescica e l'uretra, lunga circa 7 cm. La mucosa porta pieghe trasversali, le rughe, più "
          "fitte nella parte bassa e raccolte in una colonna mediana.", name_it="Parete anteriore della vagina", name_la="Paries anterior vaginae", **V)
    P.add("Posterior wall of vagina", lambda: vagina_part("posterior"), ORG,
          "Parete della vagina rivolta verso il retto, 1-2 cm più lunga dell'anteriore. In basso la separa dal canale anale il corpo perineale, più in alto il setto "
          "rettovaginale; il tratto superiore confina con la fossa retto-uterina.", name_it="Parete posteriore della vagina",
          name_la="Paries posterior vaginae", **V)
    P.add("Vaginal fornix", lambda: vagina_part("fornix"), ORG,
          "Fondo cieco ad anello della vagina attorno al collo dell'utero. La parte posteriore è la più profonda e tocca il peritoneo della fossa "
          "retto-uterina; accanto a quelle laterali passano l'uretere e l'arteria uterina.", name_it="Fornice vaginale", name_la="Fornix vaginae", **V)


def add_ligaments():
    B = dict(F, group="Broad ligament of uterus", tissue="Mucosa", both_sides=True)
    P.add("Mesometrium", mesometrium, PER,
          "Parte più ampia del legamento largo: doppio foglietto di peritoneo che va dal margine dell'utero alla parete laterale della pelvi. "
          "Alla base contiene i vasi uterini e l'uretere, in avanti è sollevato dal legamento rotondo.", name_it="Mesometrio", name_la="Mesometrium", **B)
    P.add("Mesosalpinx", mesosalpinx, PER,
          "Parte superiore del legamento largo, tesa fra la tuba uterina e l'attacco del mesovario. Contiene i rami tubarici dei vasi uterini e ovarici.",
          name_it="Mesosalpinge", name_la="Mesosalpinx", **B)
    P.add("Mesovarium", mesovarium, PER,
          "Breve piega del foglietto posteriore del legamento largo che raggiunge il margine anteriore dell'ovaio. Porta all'ilo i vasi e i nervi.",
          name_it="Mesovario", name_la="Mesovarium", **B)
    L = dict(F, tissue="Tendon", both_sides=True)
    P.add("Round ligament of uterus", round_ligament, ORG,
          "Cordone di tessuto fibroso e muscolare liscio, lungo 10-14 cm. Dall'angolo dell'utero, sotto e davanti alla tuba, passa sopra i vasi iliaci "
          "esterni, entra nell'anello inguinale profondo, percorre il canale inguinale e si sfiocca nel grande labbro. Aiuta a tenere l'utero inclinato in avanti; deriva dal "
          "gubernaculum.", name_it="Legamento rotondo dell'utero", name_la="Ligamentum teres uteri", **L)
    P.add("Proper ovarian ligament", ligament_of_ovary, ORG,
          "Cordone fibromuscolare che unisce l'estremità uterina dell'ovaio all'angolo dell'utero, sotto e dietro la tuba. Corre nello spessore del "
          "legamento largo; come il legamento rotondo deriva dal gubernaculum.", name_it="Legamento proprio dell'ovaio", name_la="Ligamentum proprium ovarii", **L)
    P.add("Suspensory ligament of ovary", suspensory, ORG,
          "Piega di peritoneo che dall'estremità tubarica dell'ovaio sale alla parete della pelvi, incrociando i vasi iliaci esterni. Contiene l'arteria e la vena "
          "ovarica, i linfatici e i nervi dell'ovaio.", name_it="Legamento sospensore dell'ovaio", name_la="Ligamentum suspensorium ovarii", **L)
    P.add("Uterosacral ligament", uterosacral, ORG,
          "Fascio di tessuto connettivo e muscolo liscio che dal lato posteriore del collo dell'utero passa di fianco al retto e arriva al sacro. Tiene il collo "
          "in alto e indietro, così l'utero resta inclinato in avanti; solleva la piega retto-uterina.", name_it="Legamento uterosacrale",
          name_la="Ligamentum uterosacrale", **L)
    P.add("Cardinal ligament", cardinal, ORG,
          "Ispessimento del connettivo alla base del legamento largo, detto anche legamento trasverso del collo. Va dal collo dell'utero e dal fornice laterale alla parete della "
          "pelvi. Accompagna i vasi uterini, è attraversato dall'uretere ed è fra i principali sostegni dell'utero.", name_it="Legamento cardinale",
          name_la="Ligamentum cardinale", **L)


def add_urinary():
    P.add("Urinary bladder", lambda: (bladder().v, bladder().f), ORG,
          "Serbatoio muscolare dell'urina, dietro la sinfisi pubica. Nella donna il fondo poggia sulla parete anteriore della vagina e sul collo dell'utero, e il corpo dell'utero "
          "sta sopra la faccia superiore; il collo si continua nell'uretra.", name_it="Vescica urinaria", name_la="Vesica urinaria", tissue="Serosa", **F)
    P.add("Trigone of bladder", trigone, ORG,
          "Area triangolare liscia sul fondo della vescica, fra gli sbocchi dei due ureteri e l'orifizio interno dell'uretra. Nella donna corrisponde alla parte alta della "
          "parete anteriore della vagina.", name_it="Trigono vescicale", name_la="Trigonum vesicae", tissue="Mucosa", **F)
    for s in "lr":
        P.add("Ureter", lambda s=s: ureter(s), "Ureter." + s,
              "Condotto muscolare lungo 25-30 cm che porta l'urina dalla pelvi renale alla vescica. Nella pelvi femminile scende dietro l'ovaio, attraversa la base del legamento "
              "largo sotto l'arteria uterina e passa a 1,5-2 cm dal collo dell'utero, rapporto importante negli interventi sull'utero.", side=s, name_it="Uretere",
              name_la="Ureter", tissue="Serosa", region="Addome", body="female")


_put = P._put
P._put = lambda base, v, f, *a: _put(base, *manifold((v, f)), *a)
PARENTS = {"Superior vesical arteries": "Umbilical artery", "Occluded part of umbilical artery": "Umbilical artery",
           "Trigone of bladder": "Urinary bladder", "Meso-appendix": "Mesentery"}


def write_rules():
    """The male counterparts of what is replaced belong to the male body only."""
    if P.only or os.path.basename(os.path.normpath(P.out)) != "raw_femminile_interni":
        return
    a = "Il corpo femminile ha la sua versione"
    rules = [("Urinary bladder", a), ("Trigone of bladder", a), ("Ureter", a), ("Parietal peritoneum", a)] + MALE
    path = os.path.join(pc.HERE, "data", "curated", "corrections", "corpo_femminile_interni.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        out = [{"object": n, "why": w, "set": {"body": "male"}} for n, w in rules]
        for q in P.list:
            n = q["name"]
            for child, parent in PARENTS.items():
                if n.startswith(child + " (female)"):
                    out.append({"object": n, "why": "Parte del corpo femminile", "parent": parent + n[len(child):]})
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


def measures():
    c = tube_line()
    L = lambda x: round(float(np.linalg.norm(np.diff(x, axis=0), axis=1).sum()), 1)  # noqa: E731
    v = wall()[0]
    i = [int(S_ISTH * 199), int(S_AMP * 199)]
    print("uterus %s mm (width with the horns, thickness, length); tube %.1f = isthmus %.1f + ampulla %.1f + infundibulum %.1f, fimbriae beyond" % (
        np.ptp(v, axis=0).round(1).tolist(), L(c), L(c[:i[0] + 1]), L(c[i[0]:i[1] + 1]), L(c[i[1]:])))
    print("round ligament %.1f, ovarian ligament %.1f, ovary %s" % (L(round_line()), L(lig_ovary_line()), np.ptp((ovary()[0] - OV_C) @ ovary_frame().T, axis=0).round(1).tolist()))


measures()
add_uterus()
add_tubes()
add_vagina()
add_ligaments()
add_urinary()
add_vessels()
add_neighbours()
if wanted("Parietal peritoneum"):
    P.add("Parietal peritoneum", peritoneum, PER,
          "Foglietto sieroso che riveste le pareti dell'addome e della pelvi. Nella donna, tra la vescica e il retto, risale sull'utero e forma due fosse: la vescico-uterina "
          "davanti e la retto-uterina (cavo di Douglas) dietro, il punto più basso della cavità peritoneale. Il modello mostra il sacco della cavità.",
          name_it="Peritoneo parietale", name_la="Peritoneum parietale", tissue="Mucosa", **dict(F, region="Addome"))
write_rules()
P.write()

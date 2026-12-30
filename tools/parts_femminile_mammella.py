"""Female breast and skin of the front of the chest -> build-data/raw_femminile_mammella.

    blender -b --factory-startup --python tools/parts_femminile_mammella.py -- [--only WORD]

* skin: the Z-Anatomy regions of the front of the chest (3 mm shells) are
  joined into one sheet, refined, raised over the breast and divided again.
  The outer border of the sheet never moves, so it still meets the regions
  that both bodies share. The mammary region covers the whole breast;
* gland: lobes, ducts and sinuses of the Human Reference Atlas, bent from the
  supine breast of the Visible Human into the standing one made here (same
  place between nipple and rim, same relative depth between skin and fascia);
* own shapes: fat body, suspensory ligaments, areola, tubercles, nipple.

Measurements: sternal notch to nipple 19.8 cm (SD 2.5), nipple to nipple 20.3
(2.3), nipple to inframammary fold 7.7 (1.6), nulliparous adults, PMC6756646;
areola 36 mm (SD 9), Aesthet Surg J 2010;30(1):44; nipple about 11 mm wide
and 9 high; main ducts about 2 mm, Ramsay et al., J Anat 2005. Base between
ribs 2 and 6, from the sternal border to the axillary line.

Units mm; +X subject's left, -Y front, +Z up. The left side is modelled, the
right one is its mirror image (the skin of Z-Anatomy is symmetrical).
"""

import functools
import heapq
import json
import math
import os
import sys

import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hra  # noqa: E402
from mathutils import Vector  # noqa: E402
from mathutils.kdtree import KDTree  # noqa: E402
from model_original import components  # noqa: E402
from parts_common import (Parts, Raw, Surf, clip, close, compact, grid_faces, isosurface, join, pieces, sheet,  # noqa: E402
                          smooth, spline, subdivide, tube, unit, vnormals, volume, weld)

P = Parts("femminile_mammella", "parts_femminile_mammella.py")
R = P.R
once = functools.lru_cache(maxsize=None)

SKIN = 3.0  # thickness of the skin shells
# Frame of the breast base: centre, lateral, up, forward.
C = np.array([90.0, -121.0, 1284.0])
A = unit(np.array([.31, -.95, 0]))
E1 = np.array([-A[1], A[0], 0])
E2 = np.array([0, 0, 1.0])
HEIGHT, SAG = 42.0, .12
MEDIAL, LATERAL, LOWER, UPPER = 64.0, 68.0, 69.0, 80.0
TAIL = np.array([[128, -83, 1318], [140, -62, 1332], [149, -42, 1343]], float)


def step01(x, a, b):
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def colour(hex_value):
    """sRGB hexadecimal colour to the linear RGB used by Blender and glTF."""
    a = [int(hex_value.lstrip("#")[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in a]


def frame(p):
    q = np.asarray(p, float) - C
    return q @ E1, q[:, 2]


def radial(s, t):
    """0 at the centre of the base, 1 on its rim; and how `upper` a point is."""
    a = np.arctan2(t, s)
    rx = MEDIAL + (LATERAL - MEDIAL) * (1 + np.cos(a)) / 2
    rz = LOWER + (UPPER - LOWER) * (1 + np.sin(a)) / 2
    r = np.hypot(s / rx, t / rz)
    return r, step01(np.sin(a), -.75, .95) * np.minimum(1, r / .25) + .45 * (1 - np.minimum(1, r / .25))


def rise(p):
    """Displacement of the chest skin that makes the breast."""
    r, up = radial(*frame(p))
    k = np.clip(1 - r ** 2, 0, 1)
    h = HEIGHT * (up * k ** 1.55 + (1 - up) * k ** .66)
    d = np.min([np.linalg.norm(p - q, axis=1) for q in spline(TAIL, 12)], 0)
    return h[:, None] * (A - SAG * E2) + 5 * np.exp(-(d / 15) ** 2)[:, None] * unit(np.array([.75, -.65, 0]))


# ------------------------------------------------------------------ skin

REGIONS = ["Mammary region", "Pectoral region", "Presternal region", "Inframammary region", "Lateral region of thorax"]
SKIN_TRIANGLES = [18000, 5600, 2800, 2600, 5800]


def outer_sheet(name):
    """Outer sheet of a skin shell, with the vector to the inner sheet."""
    v, f = R.mesh(name)
    d = np.linalg.norm(v[:, None] - v[None], axis=2)
    np.fill_diagonal(d, 99)
    p = np.abs(d - SKIN).argmin(1)
    rim = ((p[f] == np.roll(f, 1, 1)) | (p[f] == np.roll(f, -1, 1))).any(1)
    g = f[~rim]
    lab = components(len(v), g)[g[:, 0]]
    out = []
    for k in np.unique(lab):
        h = g[lab == k]
        n = np.cross(v[h[:, 1]] - v[h[:, 0]], v[h[:, 2]] - v[h[:, 0]])
        c = v[h].mean(1) - [0, 20, 0]
        if (n[:, :2] * c[:, :2]).sum() > 0:
            out.append(h)
    h = np.concatenate(out)
    w = np.hstack([v, v[p] - v])
    return compact(w, h)


def rim_of(n, f):
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, i, c = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    k = np.zeros(n, bool)
    k[e[c[i.ravel()] == 1]] = True
    return k


def weld_near(p, tol=.05):
    """Index of the first vertex within `tol` mm, for every vertex."""
    tree = KDTree(len(p))
    for i, q in enumerate(p.tolist()):
        tree.insert(q, i)
    tree.balance()
    root = np.arange(len(p))
    for i, q in enumerate(p.tolist()):
        root[i] = root[min(j for _, j, _ in tree.find_range(q, tol))]
    _, first, inv = np.unique(root, return_index=True, return_inverse=True)
    return first, inv.ravel()


@once
def wall():
    """What the breast rests on: fascia and muscles of the chest."""
    n = ["Pectoral fascia.l", "Sternocostal head of pectoralis major muscle.l", "(Abdominal part of pectoralis major muscle).l",
         "Clavicular head of pectoralis major muscle.l"]
    n += [x for x in R.by if x.endswith(".l") and x.startswith(("Serratus anterior", "External abdominal oblique", "External oblique"))
          and R.by[x]["kind"] == "mesh"]
    return Surf(*join(*(R.mesh(x) for x in n)))


def signed(surf, p):
    out = np.empty(len(p))
    for i, x in enumerate(p.tolist()):
        q, n, _, d = surf.b.find_nearest(x)
        out[i] = d if (Vector(x) - q).dot(n) >= 0 else -d
    return out


@once
def sheet_all():
    """The whole sheet: columns 0-2 where the vertex was, 3-5 where it is,
    6-8 vector to the inner sheet, 9 the radial coordinate of the breast."""
    ms = [outer_sheet(n + ".l") for n in REGIONS]
    v, f = join(*ms)
    # Weld shared borders by distance, not by independently rounded coordinates.
    first, inv = weld_near(v[:, :3])
    v, f = v[first], inv[f]
    assert rim_of(len(v), f).sum() == 93, "Il bordo saldato deve contenere solo il contorno esterno"
    old = v[:, :3]
    v, f = subdivide(np.hstack([old, old * .001, v[:, 3:] * .001]), f, 3.6)
    off0, old = v[:, 6:9] * 1000, v[:, :3]
    fix = rim_of(len(v), f)
    x = smooth(old, f, 25, .5, fixed=fix)
    near = np.hypot(old[:, 0] - 115, old[:, 2] - 1281) > 20
    x = smooth(x, f, 200, .5, fixed=fix | near)  # the bump of the male nipple
    x = smooth(x, f, 10, .5, fixed=fix)
    r, _ = radial(*frame(x))
    for _ in range(3):  # never into the muscles
        n = unit(smooth(vnormals(x, f), f, 4))
        lift = np.zeros(len(x))
        k = np.flatnonzero((r < 1.15) & ~fix)
        lift[k] = np.clip(.4 - signed(wall(), x[k] - n[k] * SKIN), 0, 4)
        x = x + n * smooth(np.maximum(lift, smooth(lift, f, 3)), f, 2, fixed=fix)[:, None]
    r, _ = radial(*frame(x))
    y = x + rise(x) * (~fix)[:, None]
    y = smooth(y, f, 14, .5, fixed=fix)
    y = smooth(y, f, 40, .5, fixed=fix | (r > .55))
    n = unit(smooth(vnormals(y, f), f, 6))
    # Towards the fixed border the inner sheet goes back to the original one.
    b = fix.astype(float)
    for _ in range(12):
        b = np.maximum(b, smooth(b, f, 1, 1.0))
    b = smooth(b, f, 4, fixed=fix)[:, None]
    off = -SKIN * n * (1 - b) + off0 * b
    off = off / np.linalg.norm(off, axis=1)[:, None] * SKIN
    return np.hstack([old, y, off, r[:, None]]), f


@once
def skin_faces():
    """The sheet cut along the rim of the breast, and the region of each face."""
    w, f = sheet_all()
    s = .97 - w[:, 9]
    a, fa, _ = clip(w, f, s)
    b, fb, _ = clip(w, f, -s)
    v, g = join((a, fa), (b, fb))
    first, inv = weld_near(v[:, 3:6], tol=.002)
    v, g = v[first], inv[g]
    inside = np.r_[np.ones(len(fa), bool), np.zeros(len(fb), bool)]
    c = v[g][:, :, :3].mean(1)
    surfs = [Surf.__new__(Surf) for _ in REGIONS]
    d = []
    for n, q in zip(REGIONS, surfs):
        x, h = outer_sheet(n + ".l")
        q.b = hra.Surf.__init__.__globals__["BVHTree"].FromPolygons(x[:, :3].tolist(), h.tolist())
        d.append([q.b.find_nearest(p)[3] for p in c.tolist()])
    lab = np.array(d).argmin(0)
    lab[~inside & (lab == 0)] = 1
    lab[inside] = 0
    # Slivers left between the breast and a border join their neighbour.
    for _ in range(3):
        for k in range(len(REGIONS)):
            i = np.flatnonzero(lab == k)
            if not len(i):
                continue
            comp = components(len(v), g[i])[g[i][:, 0]]
            u, cnt = np.unique(comp, return_counts=True)
            for j in u[cnt < .12 * len(i)]:
                part = i[comp == j]
                touch = np.isin(g, g[part]).sum(1) >= 2
                other = lab[touch & (lab != k)]
                other = other[other != 0]
                if len(other):
                    lab[part] = np.bincount(other).argmax()
    return v, g, lab


def skin(k):
    v, g, lab = skin_faces()
    v, f = compact(v, g[lab == k])
    n = len(v)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, i, c = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    r = e[c[i.ravel()] == 1]
    side = np.concatenate([np.stack([r[:, 1], r[:, 0], r[:, 0] + n], 1), np.stack([r[:, 1], r[:, 0] + n, r[:, 1] + n], 1)])
    out = np.vstack([v[:, 3:6], v[:, 3:6] + v[:, 6:9]]), np.vstack([f, f[:, ::-1] + n, side])
    fixed = rim_of(n, f)
    return reduce(*out, SKIN_TRIANGLES[k], fixed=np.r_[fixed, fixed])


@once
def outside():
    w, f = sheet_all()
    return Surf_open(w[:, 3:6], f)


@once
def inside():
    w, f = sheet_all()
    return Surf_open(w[:, 3:6] + w[:, 6:9], f)


def Surf_open(v, f):
    s = Surf.__new__(Surf)
    s.v, s.f = v, f
    s.b = hra.Surf.__init__.__globals__["BVHTree"].FromPolygons(v.tolist(), f.tolist())
    return s


# ------------------------------------------------------------------ room between skin and chest wall

STEP = 2.5
S0, S1, T0, T1 = -75.0, 85.0, -85.0, 95.0


@once
def room():
    """Along the axis of the breast: where the inner skin and the chest wall are."""
    ss, tt = np.arange(S0, S1 + .1, STEP), np.arange(T0, T1 + .1, STEP)
    out = np.full((2, len(ss), len(tt)), np.nan)
    for i, s in enumerate(ss):
        for j, t in enumerate(tt):
            o = Vector(C + s * E1 + t * E2 + 150 * A)
            for k, q in enumerate((inside(), wall())):
                h = q.b.ray_cast(o, Vector(-A))
                if h[0] is not None:
                    out[k, i, j] = h[3] - 150
    return [fill(x) for x in out]


def fill(x):
    """Missing cells take the mean of their neighbours."""
    x = x.copy()
    while np.isnan(x).any():
        p = np.pad(x, 1, constant_values=np.nan)
        q = np.stack([p[1 + a:p.shape[0] - 1 + a, 1 + b:p.shape[1] - 1 + b] for a in (-1, 0, 1) for b in (-1, 0, 1)])
        cnt = (~np.isnan(q)).sum(0)
        m = np.where(cnt > 0, np.nansum(q, 0) / np.maximum(cnt, 1), np.nan)
        x = np.where(np.isnan(x), m, x)
    return x


def bilinear(x, u, w):
    u, w = np.clip(u, 0, x.shape[0] - 1.001), np.clip(w, 0, x.shape[1] - 1.001)
    i, j = u.astype(int), w.astype(int)
    a, b = u - i, w - j
    return x[i, j] * (1 - a) * (1 - b) + x[i + 1, j] * a * (1 - b) + x[i, j + 1] * (1 - a) * b + x[i + 1, j + 1] * a * b


def place(s, t, depth):
    """Point at `depth` under the inner skin (`depth` is a function of the
    local thickness, so that callers cannot leave the breast)."""
    f, b = room()
    u, w = (np.asarray(s) - S0) / STEP, (np.asarray(t) - T0) / STEP
    front, back = bilinear(f, u, w), bilinear(b, u, w)
    d = front + depth(np.maximum(back - front, 1))
    return C + np.multiply.outer(s, E1) + np.multiply.outer(t, E2) - np.multiply.outer(d, A)


@once
def nipple_place():
    w, f = sheet_all()
    h = outside().b.ray_cast(Vector(C + 200 * A - (SAG * HEIGHT) * E2), Vector(-A))
    c = np.array(h[0])
    n = vnormals(w[:, 3:6], f)
    k = np.linalg.norm(w[:, 3:6] - c, axis=1) < 14
    return c, unit(unit(n[k].mean(0)) + .4 * A)


# ------------------------------------------------------------------ gland from the Human Reference Atlas

@once
def ref():
    return {k[:-2]: m for k, m in hra.load("3d-vh-f-mammary-gland-l").items()}


NH = np.array([103.0, -88.5, 392.0])  # tip of the HRA nipple


@once
def room_ref():
    s = Surf(*ref()["fat"])
    xs, zs = np.arange(0, 146, STEP), np.arange(335, 536, STEP)
    out = np.full((2, len(xs), len(zs)), np.nan)
    for i, x in enumerate(xs):
        for j, z in enumerate(zs):
            for k, (y, d) in enumerate(((-200, 1), (150, -1))):
                h = s.b.ray_cast(Vector((x, y, z)), Vector((0, d, 0)))
                if h[0] is not None:
                    out[k, i, j] = h[0][1]
    return [fill(x) for x in out]


def two_scales(x, neg, pos, k=8.0):
    """x * neg below zero, x * pos above, without a kink."""
    return x * neg + (pos - neg) * k * np.logaddexp(0, x / k) - (pos - neg) * k * np.log(2)


def bend(v, rise_=1.25, skin_gap=3.0, wall_gap=3.0):
    """HRA breast -> breast of the atlas."""
    d = v - NH
    u, w = v[:, 0] / STEP, (v[:, 2] - 335) / STEP
    front, back = room_ref()
    f, b = bilinear(front, u, w), bilinear(back, u, w)
    q = np.maximum(v[:, 1] - f, 0) / np.maximum(b - f, 20)
    s, t = two_scales(d[:, 0], 1.12, 1.75), two_scales(d[:, 2], 1.12, .80)
    # Next to the nipple nothing is stretched.
    r = np.hypot(d[:, 0], d[:, 2])
    k = 1 - step01(r, 6, 24)
    s, t = s * (1 - k) + d[:, 0] * k, t * (1 - k) + d[:, 2] * k
    cn, _ = nipple_place()
    sn, tn = frame(cn[None])
    here = lambda D: np.minimum(q * rise_ * D, D - wall_gap) + skin_gap * np.minimum(1, np.maximum(q, 0) * 12)  # noqa: E731
    p = place(s + sn[0], t + tn[0], lambda D: np.clip(here(D), 0, np.maximum(D - wall_gap, D * .5)))
    # Inside the nipple: rigid, along its axis.
    c, n = nipple_place()
    e1 = unit(E1 - n * (E1 @ n))
    e2 = np.cross(n, e1)
    e2 *= np.sign(e2[2])
    rigid = c + n * 8.0 + np.multiply.outer(d[:, 0], e1) + np.multiply.outer(d[:, 2], e2) - np.multiply.outer(d[:, 1], n)
    g = (1 - step01(d[:, 1], 8, 24))[:, None]
    return p * (1 - g) + rigid * g


def reduce(v, f, count, fixed=None):
    """Decimates a closed mesh, protecting the marked boundary vertices."""
    if len(f) <= count:
        return v, f
    me = bpy.data.meshes.new("reduce")
    me.from_pydata(v.tolist(), [], f.tolist())
    ob = bpy.data.objects.new("reduce", me)
    bpy.context.scene.collection.objects.link(ob)
    mod = ob.modifiers.new("reduce", "DECIMATE")
    mod.ratio = count / len(f)
    mod.use_collapse_triangulate = True
    if fixed is not None:
        fixed = np.asarray(fixed, bool)
        if fixed.shape != (len(v),):
            raise ValueError("The fixed vertex mask must match the mesh")
        group = ob.vertex_groups.new(name="preserve_rim")
        free = np.flatnonzero(~fixed)
        if len(free):
            group.add(free.tolist(), 1.0, "REPLACE")
        # Weight zero is assigned by omission: the rim and its side wall stay fixed.
        mod.vertex_group = group.name
        mod.vertex_group_factor = 1.0
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
    q = ev.to_mesh()
    q.calc_loop_triangles()
    a = np.array([p.co[:] for p in q.vertices], float)
    b = np.array([t.vertices[:] for t in q.loop_triangles], int)
    ev.to_mesh_clear()
    bpy.data.objects.remove(ob)
    a, b = weld(a, b)
    return (a, b) if volume(a, b) > 0 else (a, b[:, ::-1])


def remesh(v, f, voxel, count, rounds=3, grow=0.0):
    """One closed skin around a pile of shells (openings are closed first)."""
    parts = []
    for a in pieces(v, f):
        a = close(*a)
        parts.append((a[0] + vnormals(*a) * grow, a[1]))
    v, f = join(*parts)
    me = bpy.data.meshes.new("m")
    me.from_pydata(v.tolist(), [], f.tolist())
    ob = bpy.data.objects.new("m", me)
    bpy.context.scene.collection.objects.link(ob)
    m = ob.modifiers.new("r", "REMESH")
    m.mode, m.voxel_size = "VOXEL", voxel

    def read():
        ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        q = ev.to_mesh()
        q.calc_loop_triangles()
        a = np.array([p.co[:] for p in q.vertices], float)
        b = np.array([t.vertices[:] for t in q.loop_triangles], int)
        ev.to_mesh_clear()
        return a, b

    a, b = read()
    a = smooth(smooth(a, b, rounds, .5), b, rounds, -.52)
    n = len(b)
    if n > count:
        me2 = bpy.data.meshes.new("d")
        me2.from_pydata(a.tolist(), [], b.tolist())
        ob.modifiers.clear()
        ob.data = me2
        m = ob.modifiers.new("d", "DECIMATE")
        m.ratio = count / n
        a, b = read()
    bpy.data.objects.remove(ob)
    v, f = weld(a, b)
    v, f = join(*pieces(v, f, 30))
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def lobes():
    v, f = ref()["mammary_lobes"]
    out = []
    for a, g in pieces(v, f, 30):  # half bent, half carried: the acini stay round
        c = a.mean(0)
        whole = bend(np.vstack([a, c]), skin_gap=5.0, wall_gap=5.0)
        out.append((.45 * whole[:-1] + .55 * (whole[-1] + (a - c) @ np.stack([E1, -A, E2]) * [1, 1, 1]), g))
    return confine(*remesh(*join(*out), .8, 20000, grow=.45), 3.2, 3.2)


def confine(v, f, skin_gap, wall_gap, nipple_allow=False):
    """Keep the finished, remeshed vertices between inner skin and first wall.

    The nipple is the one permitted superficial passage for the duct tips.
    Coordinates are projected along the breast axis, preserving the two axes
    of the base and avoiding changes to the fixed skin itself.
    """
    s, t = frame(v)
    front, back = room()
    u, w = (s - S0) / STEP, (t - T0) / STEP
    lo = bilinear(front, u, w) + skin_gap
    hi = bilinear(back, u, w) - wall_gap
    middle = (lo + hi) * .5
    lo, hi = np.minimum(lo, middle), np.maximum(hi, middle)
    depth = -((v - C) @ A)
    confined = np.clip(depth, lo, hi)
    if nipple_allow:
        c, n, e1, e2 = around()
        q = v - c
        radial = np.hypot(q @ e1, q @ e2)
        axial = q @ n
        allowed = (radial < 3.2) & (axial > -1.0) & (axial < 7.2)
        confined[allowed] = np.minimum(depth[allowed], hi[allowed])
    out = C + np.multiply.outer(s, E1) + np.multiply.outer(t, E2) - np.multiply.outer(confined, A)
    return out, f


def tubes(name, voxel, count, grow):
    v, f = ref()[name]
    return confine(*remesh(bend(v), f, voxel, count, grow=grow, rounds=2), .65, .5, nipple_allow=True)


# ------------------------------------------------------------------ own shapes

@once
def fat():
    """All that lies between skin and chest wall within the rim, with the
    axillary process."""
    lo, hi = np.array([22, -185, 1200.]), np.array([165, -20, 1376.])
    line = spline(TAIL + [-4, 6, 0], 10)

    def field(p):
        s, t = frame(p)
        r, _ = radial(s, t)
        d = np.min([np.linalg.norm((p - q)[:, [0, 2]], axis=1) for q in line], 0) - 15
        rim = np.minimum((r - .97) * 62, d)
        out = rim.copy()
        k = np.flatnonzero(rim < 6)
        # Skip what is far in front of the skin or deep in the chest.
        # The room map stores the FIRST wall hit along each ray.  A nearest
        # query on the overlapping fascia/muscle shells would wrongly reopen
        # the field behind the fascia and fill spaces between the muscles.
        front, back = room()
        u, w = (s[k] - S0) / STEP, (t[k] - T0) / STEP
        f = bilinear(front, u, w)
        b = bilinear(back, u, w)
        depth = -((p[k] - C) @ A)
        a = f + .4 - depth
        b = depth - b + .7
        x = np.stack([rim[k], a, b])
        out[k] = 2 * np.log(np.exp(np.clip(x / 2, -40, 40)).sum(0))
        return out

    v, f = isosurface(field, lo, hi, 2.4, tidy=4)
    return pieces(v, f)[0]


def fat_closed():
    """A single manifold adipose body, smoothed beyond any voxel trace."""
    v, f = remesh(*fat(), 2.0, 18000, rounds=5)
    s, t = frame(v)
    # Extra local clearance prevents the upper fat surface crossing the skin.
    gap = .45 + 1.5 * np.exp(-(((s - 24) / 18) ** 2 + ((t - 46) / 18) ** 2))
    return confine(v, f, gap, .7)


def ligaments():
    """Fibrous bands from the fascia to the skin: flared where they are
    attached, narrow and pierced by the fat between, in pairs like a Y."""
    rng = np.random.default_rng(7)
    out = []

    def band(p, w0, w1, w2, turn, thick):
        """Ribbon along p (n, 3); half widths front, middle, back."""
        n, m = 9, 4
        c = spline(p, n)
        x = np.linspace(0, 1, n)
        half = np.where(x < .5, w1 + (w0 - w1) * np.maximum(1 - 2 * x, 0) ** 2.2, w1 + (w2 - w1) * np.maximum(2 * x - 1, 0) ** 2.2)
        tg = unit(np.gradient(c, axis=0))
        q = unit(turn - tg * (tg @ turn)[:, None])
        nn = np.cross(tg, q)
        u = np.linspace(-1, 1, m)
        v = c[:, None] + (half[:, None] * u)[..., None] * q[:, None] + (.5 * half[:, None] * (u ** 2 - .4))[..., None] * nn[:, None]
        # The ends follow the surface: a slightly wavy hem.
        v = v.reshape(-1, 3)
        out.append(sheet(v, grid_faces(n, m), thick))

    n = 34
    for i in range(n):
        r = .22 + .66 * np.sqrt((i + .5) / n)
        a = i * 2.39996 + rng.uniform(-.12, .12)
        lim = np.array([LATERAL if np.cos(a) > 0 else MEDIAL, UPPER if np.sin(a) > 0 else LOWER]) * [np.cos(a), np.sin(a)]
        s, t = lim * r
        tang = unit(-np.sin(a) * E1 + np.cos(a) * E2)
        knot = place(s * .93, t * .93, lambda D: D * rng.uniform(.42, .55))
        foot = place(s * .84, t * .84 + 2, lambda D: D - .6)
        if np.linalg.norm(foot - knot) > 5:
            mid = (foot + knot) / 2 + tang * rng.uniform(-2, 2)
            band([knot, mid, foot], 1.6, 1.5, rng.uniform(3.5, 5.5), tang, .75)
        for k in (-1, 1):
            q = place(s * 1.04 + k * 7.5 * (tang @ E1) + rng.uniform(-2, 2), t * 1.04 + k * 7.5 * (tang @ E2) - 2, lambda D: 0 * D + .2)
            mid = (q + knot) / 2 + tang * k * 1.5 + A * 1.0
            band([q, mid, knot], rng.uniform(3.5, 5.5), 1.4, 1.6, tang, .65)
    return join(*out)


def around():
    c, n = nipple_place()
    u = unit(np.cross([0, 0, 1], n))
    return c, n, u, np.cross(n, u)


AREOLA = 19.0


@once
def areola():
    c, n, u, w = around()
    s = outside()
    v, f = compact(s.v, s.f[(np.linalg.norm(s.v[s.f] - c, axis=2).min(1) < AREOLA + 8)])
    v, f = subdivide(v, f, 1.5)
    v = smooth(v, f, 12, .5, fixed=rim_of(len(v), f))
    ang = np.arctan2((v - c) @ w, (v - c) @ u)
    edge = AREOLA * (1 + .025 * np.sin(3 * ang + 1) + .015 * np.sin(7 * ang))
    v, f, _ = clip(v, f, edge - np.linalg.norm(v - c, axis=1))
    r = np.linalg.norm(v - c, axis=1)
    vn = unit(smooth(vnormals(v, f), f, 6))
    lift = .2 + .6 * (1 - step01(r, AREOLA - 5, AREOLA)) + 1.6 * np.exp(-(r / 8.5) ** 2)
    lift = lift + .10 * np.sin(r * 2.1 + .7 * np.sin(5 * np.arctan2((v - c) @ w, (v - c) @ u))) * step01(r, 6, 9) * (1 - step01(r, 14, 18))
    k = len(v)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, i, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    m = e[cnt[i.ravel()] == 1]
    side = np.concatenate([np.stack([m[:, 1], m[:, 0], m[:, 0] + k], 1), np.stack([m[:, 1], m[:, 0] + k, m[:, 1] + k], 1)])
    return np.vstack([v + vn * lift[:, None], v - vn * .4]), np.vstack([f, f[:, ::-1] + k, side])


def on_areola(a, r):
    c, n, u, w = around()
    q = c + r * (np.cos(a) * u + np.sin(a) * w)
    h = Surf_open(*areola()).b.ray_cast(Vector(q + n * 20), Vector(-n))
    return np.array(h[0]), n


def nipple():
    c, n, u, w = around()
    c, _ = on_areola(0, 0)
    prof = [(6.4, -.9), (6.2, .1), (5.9, 1.2), (5.65, 2.6), (5.75, 4.4), (5.7, 5.9), (4.9, 7.2), (3.7, 8.1), (2.0, 8.4), (.6, 8.2)]
    p = spline(np.array([(a, b, 0) for a, b in prof]), 30)[:, :2]
    m = 60
    ang = np.linspace(0, 2 * np.pi, m, endpoint=False)
    pore_ang = np.linspace(0, 2 * np.pi, 9, endpoint=False) + .17
    pores = 2.4 * np.stack([np.cos(pore_ang), np.sin(pore_ang)], 1)
    rows = []
    for r, h in p:
        g = step01(h, 1, 4)
        k = r * (1 + (.035 * np.sin(5 * ang + h) + .025 * np.sin(9 * ang - 1.5 * h) + .015 * np.sin(14 * ang + 2 * h)) * g)
        xy = k[:, None] * np.stack([np.cos(ang), np.sin(ang)], 1)
        pore_d = np.linalg.norm(xy[:, None] - pores[None], axis=2).min(1)
        dh = .22 * np.sin(4 * ang + 1.3 * r) * np.sin(r * 1.9) * step01(h, 7, 8)
        dh -= .50 * np.exp(-(pore_d / .55) ** 2) * step01(h, 7.0, 7.8)
        rows.append(c + xy[:, 0, None] * u + xy[:, 1, None] * w + (h + dh)[:, None] * n)
    v = np.vstack(rows + [c - n * .9, c + n * 8.15])
    f = grid_faces(len(p), m, ring=True)
    j, e = np.arange(m), (len(p) - 1) * m
    f = np.vstack([f, np.stack([np.full(m, len(v) - 2), (j + 1) % m, j], 1), np.stack([np.full(m, len(v) - 1), e + j, e + (j + 1) % m], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def tubercles():
    rng = np.random.default_rng(3)
    out = []
    for i in range(13):
        q, n = on_areola(2 * np.pi * i / 13 + rng.uniform(-.16, .16), rng.uniform(10.5, 16))
        a = unit(np.cross(n, [0, 0, 1]))
        b = np.cross(n, a)
        r, h = rng.uniform(1.0, 1.5), rng.uniform(.7, 1.0)
        m, rows = 18, []
        ang = np.linspace(0, 2 * np.pi, m, endpoint=False)
        for x, z in ((1.25, -.5), (1.15, -.05), (.95, .35), (.7, .72), (.38, .95)):
            rows.append(q + x * r * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b) + z * h * n)
        v = np.vstack(rows + [q - n * .5 * h, q + n * h])
        f = grid_faces(5, m, ring=True)
        j, e = np.arange(m), 4 * m
        f = np.vstack([f, np.stack([np.full(m, len(v) - 2), (j + 1) % m, j], 1), np.stack([np.full(m, len(v) - 1), e + j, e + (j + 1) % m], 1)])
        out.append((v, f) if volume(v, f) > 0 else (v, f[:, ::-1]))
    return join(*out)


# ------------------------------------------------------- vessels, nerves, lymph

@once
def atlas():
    """The atlas after the other original exports, including refined vessels."""
    return hra.Atlas()


@once
def source_surf(name):
    return atlas().surf(name)


def attachment(name, guess, depth=.55):
    """A point just inside an existing trunk, and its outward normal."""
    q, n, _ = source_surf(name).near(np.asarray(guess, float))
    return q - n * depth, n


def internal(s, t, fraction=.5):
    return place(s, t, lambda D: D * fraction)


def tapered(points, r0, r1, sides=10, step=1.5):
    points = np.asarray(points, float)
    return tube(points, np.linspace(r0, r1, len(points)), sides=sides, step=step)


def ring_tube(centres, radius, sides=12):
    """Closed, irregular tubular ring; no coincident caps at the seam."""
    c = np.asarray(centres, float)
    t = unit(np.roll(c, -1, axis=0) - np.roll(c, 1, axis=0))
    ref = around()[1]
    a = unit(ref - t * (t @ ref)[:, None])
    b = np.cross(t, a)
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    rr = np.broadcast_to(np.asarray(radius, float), (len(c),))
    v = np.concatenate([c[i] + rr[i] * (np.cos(ang)[:, None] * a[i] + np.sin(ang)[:, None] * b[i])
                        for i in range(len(c))])
    i, j = np.meshgrid(np.arange(len(c)), np.arange(sides), indexing="ij")
    q0, q1 = i * sides + j, i * sides + (j + 1) % sides
    q2, q3 = ((i + 1) % len(c)) * sides + j, ((i + 1) % len(c)) * sides + (j + 1) % sides
    f = np.vstack([np.stack([q0, q1, q3], -1).reshape(-1, 3), np.stack([q0, q3, q2], -1).reshape(-1, 3)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def medial_arteries():
    out = []
    for z, s, t in [(1340, -43, 34), (1305, -49, 3), (1270, -43, -29)]:
        start, n = attachment("Internal thoracic artery.l", [36, -82, z])
        deep = internal(s - 7, t + 2, .82)
        end = internal(s, t, .43)
        mid = (deep + end) / 2 + E2 * 3
        out.append(tapered([start, start + n * 7 + [5, -7, 0], deep, mid, end], .75, .25, 14))
        out.append(tapered([deep, mid + E1 * 5, internal(s + 10, t + 9, .48)], .40, .18, 10, 1.7))
    return join(*out)


def lateral_arteries():
    out = []
    for z, s, t in [(1322, 49, 31), (1292, 57, 3), (1262, 49, -26)]:
        start, n = attachment("Lateral thoracic artery.l", [121, -48, z])
        deep = internal(s + 5, t + 2, .80)
        end = internal(s, t, .43)
        mid = (deep + end) / 2 + E2 * 2
        out.append(tapered([start, start + n * 6 + [-3, -8, 0], deep, mid, end], .75, .25, 14))
        out.append(tapered([deep, mid - E2 * 4, internal(s - 11, t - 8, .48)], .38, .18, 10, 1.7))
    return join(*out)


def intercostal_arteries():
    out = []
    for z, s, t in [(1340, 51, 35), (1305, 58, 4), (1270, 52, -28)]:
        start, n = attachment("Posterior intercostal arteries.l", [134, 25, z])
        deep = internal(s + 8, t + 3, .84)
        end = internal(s, t, .50)
        out.append(tapered([start, start + n * 6 + [-4, -7, 0], deep, (deep + end) / 2, end], .50, .20, 12, 1.35))
        out.append(tapered([deep, internal(s + 2, t + 9, .64), internal(s - 8, t + 13, .48)], .30, .16, 8, 1.7))
    return join(*out)


def areolar_veins():
    c, n, u, w = around()
    ang = np.linspace(0, 2 * np.pi, 64, endpoint=False)
    rr = 14.5 + 1.0 * np.sin(3 * ang + .4) + .5 * np.sin(7 * ang)
    centres = c - n * 4.2 + rr[:, None] * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w)
    centres += (.45 * np.sin(5 * ang))[:, None] * n
    out = [ring_tube(centres, .52 + .07 * np.sin(4 * ang), 12)]
    destinations = [
        ("Internal thoracic veins.l", [34, -82, 1340], -45, 32),
        ("Internal thoracic veins.l", [34, -82, 1285], -48, -12),
        ("Lateral thoracic vein.l", [122, -45, 1315], 48, 28),
        ("Lateral thoracic vein.l", [120, -48, 1265], 50, -22),
        ("Anterior intercostal veins.l", [65, -70, 1260], -12, -38),
    ]
    for i, (name, guess, s, t) in enumerate(destinations):
        a = 2 * np.pi * (i + .3) / len(destinations)
        start = c - n * 4.2 + 14.5 * (math.cos(a) * u + math.sin(a) * w)
        end, _ = attachment(name, guess, .5)
        mid = internal(s, t, .36)
        out.append(tapered([start, (start + mid) / 2 - n * 2, mid, end], .48, .60, 10, 1.8))
    return join(*out)


def lateral_nerves():
    out = []
    for i, (z, s, t) in enumerate([(1320, 50, 31), (1282, 54, 0), (1248, 45, -30)]):
        start, n = attachment("Intercostal nerves.l", [143, 12, z])
        deep = internal(s + 6, t, .78)
        end = internal(s, t, .35)
        out.append(tapered([start, start + n * 5 + [-5, -6, 0], deep, (deep + end) / 2, end], .40, .20, 10, 1.55))
        if i == 1:
            c, nn, _, _ = around()
            out.append(tapered([deep, internal(28, 3, .43), internal(10, 0, .30), c - nn * 3.2], .30, .18, 10, 1.45))
        out.append(tapered([deep, internal(s - 8, t + 10, .48), internal(s - 17, t + 14, .30)], .25, .15, 8, 1.8))
    return join(*out)


def medial_nerves():
    out = []
    for z, s, t in [(1340, -43, 33), (1305, -48, 3), (1270, -42, -28)]:
        start, n = attachment("Intercostal nerves.l", [31, -88, z])
        deep = internal(s - 5, t + 2, .80)
        end = internal(s, t, .33)
        out.append(tapered([start, start + n * 5 + [5, -6, 0], deep, (deep + end) / 2, end], .30, .15, 12, 1.5))
        out.append(tapered([deep, internal(s + 8, t - 7, .50), internal(s + 16, t - 11, .32)], .22, .14, 10, 1.8))
    return join(*out)


def bean(c, radii, bend=.55, nlon=40, nlat=24):
    """Closed bean-shaped node in the local E1/A/E2 frame."""
    c = np.asarray(c, float)
    rx, ry, rz = radii
    ang = np.linspace(0, 2 * np.pi, nlon, endpoint=False)
    rows = []
    for j in range(1, nlat):
        th = np.pi * j / nlat
        x = rx * np.sin(th) * np.cos(ang) + bend * np.cos(th) ** 2
        y = ry * np.sin(th) * np.sin(ang)
        z = np.full(nlon, rz * np.cos(th))
        k = 1 + .035 * np.sin(3 * ang + j * .4) * np.sin(th) ** 2
        q = np.stack([x * k, y * k, z], 1)
        rows.append(c + q @ np.stack([E1, A, E2]))
    top = c + np.array([bend, 0, rz]) @ np.stack([E1, A, E2])
    bottom = c + np.array([bend, 0, -rz]) @ np.stack([E1, A, E2])
    v = np.vstack(rows + [top, bottom])
    f = grid_faces(len(rows), nlon, ring=True)
    j, e = np.arange(nlon), (len(rows) - 1) * nlon
    f = np.vstack([f, np.stack([np.full(nlon, len(v) - 2), e + j, e + (j + 1) % nlon], 1),
                   np.stack([np.full(nlon, len(v) - 1), (j + 1) % nlon, j], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def paramammary_nodes():
    return join(bean(internal(60, 18, .55), (2.7, 2.0, 3.0)),
                bean(internal(64, 0, .57), (2.5, 1.9, 2.7), .48),
                bean(internal(59, -17, .54), (2.3, 1.8, 2.5), .42))


def breast_lymphatics():
    c, n, u, w = around()
    ang = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    rr = 11.5 + .8 * np.sin(3 * ang)
    centres = c - n * 4.8 + rr[:, None] * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w)
    out = [ring_tube(centres, .32, 8)]
    destinations = [(("Anterior axillary nodes.l"), [118, -28, 1310 + i * 8], 48 + i * 2, 22 - i * 10, i)
                    for i in range(5)]
    destinations += [("Parasternal nodes.l", [21, -82, 1300], -42, 10, 5),
                     ("Parasternal nodes.l", [21, -82, 1260], -43, -20, 6)]
    for name, guess, s, t, i in destinations:
        a = 2 * np.pi * (i + .2) / len(destinations)
        start = c - n * 4.8 + 11.5 * (math.cos(a) * u + math.sin(a) * w)
        end, _ = attachment(name, guess, .45)
        mid = internal(s, t, .42)
        out.append(tapered([start, (start + mid) / 2 - n * 1.5, mid, (mid + end) / 2, end], .28, .38, 8, 2.5))
    return join(*out)


# ------------------------------------------------------------------ parts

HRA = hra.source("3d-vh-f-mammary-gland-l")
G = dict(both_sides=True, body="female", region="Torace")
LIKE = "Mammary region.l"

TEXT = {
    "Mammary region": ("Regione della parete anteriore del torace occupata dalla mammella, davanti al muscolo grande pettorale, fra la seconda e "
                       "la sesta costa. Il solco sottomammario ne segna il limite inferiore; al centro si trovano l'areola e il capezzolo.",
                       "Regione mammaria", "Regio mammaria"),
    "Pectoral region": ("Pelle della parte alta e anteriore del torace, sopra il muscolo grande pettorale e attorno alla mammella. Confina in alto con "
                        "la clavicola, in dentro con la regione presternale e di lato con la regione deltoidea e la parete laterale del torace.",
                        "Regione pettorale", "Regio pectoralis"),
    "Presternal region": ("Striscia mediana di pelle davanti allo sterno. Fra le due mammelle forma il solco intermammario.",
                          "Regione presternale", "Regio presternalis"),
    "Inframammary region": ("Regione sotto il solco sottomammario, fra la mammella e il margine costale. Copre le cartilagini delle ultime coste vere "
                            "e l'origine del muscolo retto dell'addome.", "Regione sottomammaria", "Regio inframammaria"),
    "Lateral region of thorax": ("Pelle del fianco del torace, dal margine laterale della mammella al dorso e dall'ascella al margine costale. Copre "
                                 "il muscolo dentato anteriore; sotto il suo margine anteriore passa il processo ascellare della mammella.",
                                 "Regione toracica laterale", "Regio thoracica lateralis"),
}


def main():
    for k, n in enumerate(REGIONS):
        d, it, la = TEXT[n]
        P.add(n, lambda k=k: skin(k), n + ".l", d, source="za", name_it=it, name_la=la, tissue="Skin", **G)
    B = dict(G, group="Breast", system="Organi")
    P.add("Lobes of mammary gland", lobes, LIKE,
          "Da 15 a 20 lobi di tessuto ghiandolare disposti a raggiera attorno al capezzolo, ciascuno con il proprio dotto galattoforo. Sono "
          "formati da lobuli di acini, immersi nel grasso e più numerosi nel quadrante superiore esterno. Nella gravidanza gli acini "
          "crescono e con l'allattamento secernono il latte.", source=HRA, name_it="Lobi della ghiandola mammaria",
          name_la="Lobi glandulae mammariae", tissue="Gland", color=colour("#CC8F7E"), **B)
    P.add("Lactiferous ducts", lambda: tubes("main_lactiferous_ducts", .55, 14000, .25), LIKE,
          "Dotti che raccolgono il latte dai lobi, uno per lobo, e convergono verso l'areola. Hanno un diametro di circa 2 mm, attraversano "
          "il capezzolo e si aprono sulla sua punta con piccoli pori.", source=HRA, name_it="Dotti galattofori",
          name_la="Ductus lactiferi", tissue="Gland", color=colour("#E0C08A"), **B)
    P.add("Lactiferous sinuses", lambda: tubes("main_lactiferous_sinuses", .5, 5000, .1), LIKE,
          "Tratti leggermente più larghi dei dotti galattofori, sotto l'areola, poco prima del capezzolo. La loro presenza è discussa: "
          "l'ecografia durante l'allattamento mostra dotti che si allargano solo quando il latte scende.", source=HRA,
          name_it="Seni galattofori", name_la="Sinus lactiferi", tissue="Gland", color=colour("#E0C08A"), **B)
    P.add("Suspensory ligaments of breast", ligaments, LIKE,
          "Legamenti di Cooper: setti fibrosi che vanno dalla fascia del muscolo grande pettorale al derma, passando fra i lobi e il grasso. "
          "Sostengono la mammella e la dividono in logge. Quando un tumore li accorcia, la pelle sovrastante si retrae.",
          name_it="Legamenti sospensori della mammella", name_la="Ligamenta suspensoria mammaria", color=colour("#DBD6C2"),
          **dict(B, tissue="Tendon"))
    P.add("Fat body of breast", fat_closed, LIKE,
          "Grasso che circonda la ghiandola e dà alla mammella volume e forma. Poggia sulla fascia pettorale, da cui lo separa lo spazio "
          "retromammario, e si estende dalla seconda alla sesta costa e dallo sterno verso la linea ascellare. In alto e di lato si prolunga "
          "nel processo ascellare.", name_it="Corpo adiposo della mammella", name_la="Corpus adiposum mammae", tissue="Fat",
          color=colour("#EDC25F"), **B)
    P.add("Medial mammary branches of internal thoracic artery", medial_arteries, "Internal thoracic artery.l",
          "Rami dei secondo, terzo e quarto spazio intercostale che attraversano il grande pettorale e raggiungono la mammella dal lato mediale. "
          "Irrorano soprattutto i quadranti mediali e contribuiscono in modo importante al complesso areola-capezzolo.",
          name_it="Rami mammari mediali dell'arteria toracica interna",
          name_la="Rami mammarii mediales arteriae thoracicae internae", tissue="Vessel",
          parent="Internal thoracic artery.l", system="Arterie", **G)
    P.add("Lateral mammary branches of lateral thoracic artery", lateral_arteries, "Lateral thoracic artery.l",
          "Rami che aggirano il margine laterale del grande pettorale e si distribuiscono ai quadranti laterali della mammella. "
          "Il loro contributo varia fra gli individui e si anastomizza con i rami mediali e intercostali.",
          name_it="Rami mammari laterali dell'arteria toracica laterale",
          name_la="Rami mammarii laterales arteriae thoracicae lateralis", tissue="Vessel",
          parent="Lateral thoracic artery.l", system="Arterie", **G)
    P.add("Lateral mammary branches of posterior intercostal artery", intercostal_arteries, "Posterior intercostal arteries.l",
          "Piccoli rami dei secondo, terzo e quarto spazio intercostale che avanzano dalla linea ascellare verso la mammella. "
          "Completano l'irrorazione dei quadranti laterali e formano anastomosi con le altre arterie mammarie.",
          name_it="Rami mammari laterali delle arterie intercostali posteriori",
          name_la="Rami mammarii laterales arteriae intercostalis posterioris", tissue="Vessel",
          parent="Posterior intercostal arteries.l", system="Arterie", **G)
    P.add("Areolar venous plexus", areolar_veins, "Internal thoracic veins.l",
          "Rete venosa irregolare disposta sotto l'areola attorno al capezzolo. Raccoglie il sangue della cute e del tessuto periferico e lo convoglia "
          "verso le vene toraciche interna e laterale e verso tributarie intercostali.",
          name_it="Plesso venoso areolare", name_la="Plexus venosus areolaris", tissue="Vessel",
          parent="Internal thoracic veins.l", system="Vene", **G)
    P.add("Lateral mammary branches of intercostal nerve", lateral_nerves, "Intercostal nerves.l",
          "Rami cutanei anteriori dei nervi intercostali terzo, quarto e quinto che raggiungono la mammella dal lato laterale. "
          "Il ramo del quarto nervo arriva alla regione del capezzolo e ha un ruolo sensitivo particolarmente importante.",
          name_it="Rami mammari laterali dei nervi intercostali",
          name_la="Rami mammarii laterales nervi intercostalis", tissue="Nerve",
          parent="Intercostal nerves.l", system="Nervi", **G)
    P.add("Medial mammary branches of intercostal nerve", medial_nerves, "Intercostal nerves.l",
          "Rami dei nervi intercostali secondo, terzo e quarto che emergono accanto allo sterno e si distribuiscono alla cute mediale della mammella. "
          "Trasportano fibre sensitive per la regione mammaria mediale e per il margine mediale dell'areola.",
          name_it="Rami mammari mediali dei nervi intercostali",
          name_la="Rami mammarii mediales nervi intercostalis", tissue="Nerve",
          parent="Intercostal nerves.l", system="Nervi", **G)
    P.add("Paramammary nodes", paramammary_nodes, "Anterior axillary nodes.l",
          "Due o tre piccoli linfonodi a fagiolo sul margine laterale della mammella. Intercettano una parte del drenaggio linfatico locale prima "
          "che questo raggiunga principalmente i linfonodi ascellari anteriori.",
          name_it="Linfonodi paramammari", name_la="Nodi paramammarii", tissue="Gland",
          color=colour("#B0987A"), parent="Anterior axillary nodes.l", system="Linfatico", **G)
    P.add("Lymphatic vessels of breast", breast_lymphatics, "Parasternal nodes.l",
          "Vasi che nascono dalla rete linfatica sotto l'areola e attraversano la mammella. La maggior parte va ai linfonodi ascellari anteriori; "
          "alcuni vasi mediali raggiungono i linfonodi parasternali, spiegando le vie di diffusione linfatica dei tumori.",
          name_it="Vasi linfatici della mammella", name_la="Vasa lymphatica mammae", tissue="Vessel",
          parent="Anterior axillary nodes.l", system="Linfatico", **G)
    S = dict(G, parent="Mammary region (female).l", tissue="Skin")
    P.add("Areola", areola, LIKE,
          "Disco di pelle pigmentata attorno al capezzolo, largo nella donna adulta in media 35-45 mm, con ampie differenze individuali. "
          "Contiene fibre muscolari lisce e le ghiandole areolari; diventa più scura in gravidanza.", name_it="Areola mammaria",
          name_la="Areola mammae", color=colour("#A8745A"), **S)
    P.add("Areolar tubercles", tubercles, LIKE,
          "Piccoli rilievi dell'areola, detti tubercoli di Montgomery, in cui sboccano le ghiandole areolari. Il loro secreto protegge e "
          "lubrifica la pelle durante l'allattamento.", name_it="Tubercoli areolari", name_la="Tubercula areolae",
          color=colour("#A8745A"), **S)
    P.add("Nipple", nipple, LIKE,
          "Rilievo al centro dell'areola, di solito all'altezza del quarto spazio intercostale. Sulla punta si aprono i dotti galattofori. "
          "Le fibre muscolari lisce lo fanno sporgere al tatto, al freddo e durante la suzione; è innervato soprattutto dal quarto nervo "
          "intercostale.", name_it="Capezzolo", name_la="Papilla mammaria", color=colour("#94604A"), **S)
    if not P.only:
        import mammella_delivery
        mammella_delivery.export(P, sys.modules[__name__])
    P.write()


if __name__ == "__main__":
    main()

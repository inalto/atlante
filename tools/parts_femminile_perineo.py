"""Female perineum and external genital organs -> build-data/raw_femminile_perineo.

    blender -b --factory-startup --python tools/parts_femminile_perineo.py -- [--only WORD]

Everything from the perineal membrane down, plus the urethra. The skin is one
solid (`body`): the Z-Anatomy skin around the hole left by the male parts, a
new sheet spanned between the thighs, the lobes of the labia majora and the
cleft carved between them. The skin parts are cut from that solid, so they
meet without steps.

Sizes (adult, nulliparous): urethra 40 mm; clitoris glans 6.4 x 5.1, body
25 x 9, crura 52 x 8.7, bulbs 52 x 10 mm (pooled means of a systematic review,
Longhurst 2023); labia majora 70-93 mm, labia minora 40-60 x 13-22 mm, perineum
about 20-30 mm (Lloyd 2005, Kreklau 2018). Between the closed thighs of the
standing atlas body the labia lie pressed together.

Units mm; +X subject's left, -Y front, +Z up. Fields are symmetric: computed
with |x|, so left and right halves meet exactly on x = 0.
"""

import functools
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_common as pc  # noqa: E402
import parts_urogenitale as ug  # noqa: E402
from hra import Atlas  # noqa: E402
from parts_common import (Parts, Surf, blend, compact, grid_faces, isosurface, join, minus, pieces, resample,  # noqa: E402
                          sd_ball, sd_ellipsoid, sd_tube, sheet, smooth, spline, subdivide, tube, unit, vnormals)
from parts_urogenitale import (Grid, all_of, any_of, calm, clear, hip, inv, keep_out, largest, off, plane, signed,  # noqa: E402
                               soft, step01)

P = Parts("femminile_perineo", "parts_femminile_perineo.py")
R = P.R
once = functools.lru_cache(maxsize=None)
SIDES = {"l": 1, "r": -1}


@once
def atlas():
    """Every mesh but those of the female scripts, this one included (a file
    held open here could not be written again)."""
    ls = os.listdir
    os.listdir = lambda d=".": [x for x in ls(d) if not x.startswith("raw_femminile")]
    try:
        return Atlas()
    finally:
        os.listdir = ls


def ip(x, xs, ys):
    """Interpolation without kinks (monotone cubic)."""
    xs, ys = np.asarray(xs, float), np.asarray(ys, float)
    if xs[0] > xs[-1]:
        xs, ys = xs[::-1], ys[::-1]
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.r_[d[0], np.where(d[:-1] * d[1:] > 0, 2 * d[:-1] * d[1:] / np.where(d[:-1] + d[1:] == 0, 1, d[:-1] + d[1:]), 0), d[-1]]
    x = np.clip(x, xs[0], xs[-1])
    i = np.clip(np.searchsorted(xs, x) - 1, 0, len(h) - 1)
    t = (x - xs[i]) / h[i]
    return (ys[i] * (1 + 2 * t) * (1 - t) ** 2 + h[i] * m[i] * t * (1 - t) ** 2 + ys[i + 1] * t * t * (3 - 2 * t)
            + h[i] * m[i + 1] * t * t * (t - 1))


def ax(p):
    """The point moved to the left half."""
    return np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1)


def lean(m, most):
    """Fewer triangles, same shape."""
    v, f = m
    if len(f) <= most:
        return separate_edges(*compact(*pc.weld(v, f)))
    import bpy
    me = bpy.data.meshes.new("t")
    me.from_pydata(v.tolist(), [], f.tolist())
    ob = bpy.data.objects.new("t", me)
    bpy.context.scene.collection.objects.link(ob)
    d = ob.modifiers.new("d", "DECIMATE")
    d.ratio = most / len(f)
    d.use_collapse_triangulate = True
    e = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    e.calc_loop_triangles()
    w = np.array([x.co[:] for x in e.vertices], float)
    g = np.array([t.vertices[:] for t in e.loop_triangles], int)
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)
    return separate_edges(*compact(*pc.weld(w, g)))


def separate_edges(v, f):
    """Split collapse pinches into independent arcs, pairing opposite half-edges."""
    edges = np.sort(np.vstack([f[:, [i, (i+1)%3]] for i in range(3)]), 1)
    pairs, count = np.unique(edges, axis=0, return_counts=True)
    for a, b in pairs[count > 2]:
        hit = np.flatnonzero((f == a).any(1) & (f == b).any(1))
        sides = {a: [], b: []}
        for i in hit:
            t = f[i]
            k = next(k for k in range(3) if t[k] not in (a, b))
            sides[t[(k+1)%3]].append((i, t[k]))
        mid = (v[a] + v[b]) / 2
        for i, c in sides[a]:
            j, d = max(sides[b], key=lambda h: np.linalg.norm(v[c]-v[h[1]]))
            sides[b].remove((j,d))
            m = len(v)
            v = np.vstack([v, mid + .015 * unit(v[c] + v[d] - 2*mid)])
            f[i], f[j] = [a,m,c], [b,m,d]
            f = np.vstack([f, [m,b,c], [m,a,d]])
    return v, f


# ------------------------------------------------------------------ skin: the sheet between the thighs

# Outer edge of the skin around the hole (vertices of the neighbouring
# Z-Anatomy regions, left side, front to back), the midline point, the wall and
# the shoulder of the section that starts there.
RIM = np.array([
    # border                 midline y, z     wall x, y, z         shoulder x, y, z
    [0, -69.2, 837.8,        -69.2, 837.8,    0, -69.2, 837.8,     0, -69.2, 837.8],
    [5.1, -68.5, 838.2,      -69.6, 837.0,    3.5, -69.1, 837.7,   1.8, -69.5, 837.2],
    [10.9, -67.7, 837.4,     -70.0, 834.5,    7.6, -69.0, 836.2,   4.0, -69.9, 835.0],
    [15.7, -66.1, 835.6,     -70.2, 831.5,    11.0, -68.2, 834.0,  5.8, -69.8, 832.2],
    [20.6, -64.1, 833.4,     -70.0, 828.0,    14.4, -66.9, 831.2,  7.6, -69.3, 828.8],
    [25.7, -61.9, 831.3,     -69.4, 824.0,    18.0, -65.4, 828.2,  9.4, -68.4, 825.1],
    [29.5, -59.1, 828.7,     -68.2, 819.5,    20.6, -63.4, 824.6,  10.6, -67.0, 820.9],
    [33.3, -56.3, 824.1,     -66.0, 814.5,    23.0, -60.9, 819.6,  11.8, -64.7, 815.9],
    [28.4, -53.8, 819.7,     -61.5, 808.5,    20.5, -57.2, 814.4,  10.8, -60.4, 809.8],
    [16.6, -45.8, 815.5,     -52.0, 804.0,    12.6, -48.2, 809.5,  7.5, -50.8, 805.4],
    [10.3, -34.3, 807.1,     -43.0, 801.5,    9.2, -36.5, 804.6,   6.0, -40.5, 802.4],
    [14.1, -32.7, 792.9,     -36.0, 801.0,    12.6, -33.5, 798.5,  8.4, -35.2, 800.6],
    [17.5, -30.8, 776.0,     -30.0, 800.6,    14.6, -30.2, 790.0,  10.5, -30.0, 798.8],
    [12.6, -22.7, 758.5,     -20.0, 799.8,    13.4, -21.8, 777.0,  12.0, -20.4, 795.6],
    [8.8, -11.0, 747.2,      -9.0, 798.6,     11.4, -10.4, 769.0,  11.9, -9.5, 793.6],
    [6.2, -1.6, 741.3,       2.0, 796.8,      9.2, -.4, 765.0,     11.4, 1.3, 791.0],
    [3.6, 13.2, 739.1,       15.0, 793.0,     5.6, 14.0, 762.0,    9.6, 14.6, 787.0],
    [1.5, 34.8, 742.6,       35.0, 788.3,     2.6, 35.0, 763.0,    5.2, 35.0, 783.2],
    [6.1, 55.2, 750.4,       54.0, 788.6,     6.0, 55.0, 767.0,    7.2, 54.4, 783.8],
    [13.0, 69.4, 767.5,      62.5, 788.2,     9.8, 66.0, 777.0,    6.2, 63.6, 784.8],
    [11.8, 71.3, 773.4,      65.5, 786.0,     9.0, 68.6, 779.0,    5.0, 66.3, 783.8],
    [7.9, 72.3, 777.8,       67.2, 783.4,     5.4, 70.5, 779.6,    2.8, 68.0, 782.0],
    [0, 67.8, 781.5,         67.8, 781.5,     0, 67.8, 781.5,      0, 67.8, 781.5]], float)


@once
def loft():
    """The open sheet spanned over the hole."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(RIM[:, :3], axis=0), axis=1))]
    u = np.unique(np.concatenate([np.linspace(a, b, max(2, int((b - a) / 1.4) + 1)) for a, b in zip(s, s[1:])]))
    rim = np.stack([np.interp(u, s, RIM[:, k]) for k in range(3)], 1)  # the neighbours' edge is straight between vertices
    rest = np.stack([ip(u, s, RIM[:, k]) for k in range(3, 11)], 1)
    rows = []
    for r, q in zip(rim, rest):
        a, w, h = np.array([0, q[0], q[1]]), q[2:5], q[5:8]
        m = [-1, 1, 1]
        rows.append(resample(spline(np.array([r, w, h, a, h * m, w * m, r * m]) + np.arange(7)[:, None] * 1e-6, 121), 61)
                    if np.linalg.norm(r - a) > .5 else np.linspace(r, r * m, 61))
    g = np.array(rows)
    g[:, :, 0] = (g[:, :, 0] - g[:, ::-1, 0]) / 2
    g[:, :, 1:] = (g[:, :, 1:] + g[:, ::-1, 1:]) / 2
    f = grid_faces(*g.shape[:2])
    v = g.reshape(-1, 3)
    v, f = compact(*pc.weld(v, f))
    e = np.unique(np.concatenate(ug.rims(f)))
    hold = np.zeros(len(v), bool)
    hold[e] = True
    for _ in range(12):
        v = np.where(hold[:, None], v, smooth(v, f, 1, .5))
    n = vnormals(v, f)
    k = np.argmin(np.abs(v[:, 0]) + np.abs(v[:, 1]))
    return (v, f) if n[k, 2] < 0 else (v, f[:, ::-1])


@once
def around():
    """Outer face of the neighbouring skin: grown from the rim over the faces
    that do not turn round the edge of the shell."""
    A, out = atlas(), []
    rim = RIM[:, :3]
    for n in ("Anterior region of thigh", "Femoral triangle", "Hypogastric region", "Inguinal region", "Gluteal region",
              "Gluteal fold", "Posterior region of thigh"):
        v, f = A.mesh(n + ".l")
        v, f = pc.weld(v, f)
        f = f[((v[f] > [-1, -110, 690]) & (v[f] < [90, 110, 890])).all(2).any(1)]
        w = v[f]
        nn = unit(np.cross(w[:, 1] - w[:, 0], w[:, 2] - w[:, 0]))
        d = np.sqrt(((v[:, None] - rim[None]) ** 2).sum(-1))
        key = d.min(1) < .6
        edges = {}
        for i, t in enumerate(f.tolist()):
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                edges.setdefault((min(a, b), max(a, b)), []).append(i)
        todo, seen = [], set()
        for (a, b), fs in edges.items():
            if key[a] and key[b]:
                # the wider of the two faces is the skin, the other the cut edge
                def height(i):
                    c = v[[x for x in f[i] if x not in (a, b)][0]] - v[a]
                    e = unit(v[b] - v[a])
                    return np.linalg.norm(c - (c @ e) * e)
                fs = [i for i in fs if height(i) > 4.5]
                todo += fs
        while todo:
            i = todo.pop()
            if i in seen:
                continue
            seen.add(i)
            t = f[i]
            for a, b in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])):
                todo += [j for j in edges[min(a, b), max(a, b)] if j not in seen and nn[i] @ nn[j] > .35]
        if seen:
            v, f = compact(v, f[sorted(seen)])
            out += [(v, f), pc.mirror(v, f)]
    return join(*out)


LO, HI = np.array([-1.0, -79, 737]), np.array([37.0, 78, 843])


@once
def base_grid():
    """Signed distance to the skin without the genital relief."""
    v, f = loft()
    a, g = around()
    w, h = pc.weld(np.vstack([v, a]), np.vstack([f, g + len(v)]), )
    s = Surf(w, h)
    n = unit(vnormals(w, h))
    step = 1.0
    size = np.ceil((HI - LO) / step).astype(int) + 1
    ax_ = [LO[k] + step * np.arange(size[k]) for k in range(3)]
    q = np.stack(np.meshgrid(*ax_, indexing="ij"), -1).reshape(-1, 3)
    d, near, find = np.empty(len(q)), np.empty((len(q), 3)), s.b.find_nearest
    idx = np.empty(len(q), int)
    for i, x in enumerate(q.tolist()):
        b = find(x)
        near[i], idx[i], d[i] = b[0], b[2], b[3]
    # sign from the vertex normals, interpolated in the face
    t = w[h[idx]]
    e0, e1, e2 = t[:, 1] - t[:, 0], t[:, 2] - t[:, 0], near - t[:, 0]
    d00, d01, d11 = (e0 * e0).sum(1), (e0 * e1).sum(1), (e1 * e1).sum(1)
    d20, d21 = (e2 * e0).sum(1), (e2 * e1).sum(1)
    den = np.maximum(d00 * d11 - d01 ** 2, 1e-12)
    b1, b2 = (d11 * d20 - d01 * d21) / den, (d00 * d21 - d01 * d20) / den
    nn = (n[h[idx]] * np.stack([1 - b1 - b2, b1, b2], 1)[..., None]).sum(1)
    d *= np.where(((q - near) * nn).sum(1) >= 0, 1, -1)
    return lookup(d.reshape(size), LO, step)


def lookup(d, lo, step):
    """A sampled field as a function of |x|, y, z."""
    n = np.array(d.shape)

    def f(p):
        x = np.clip((ax(p) - lo) / step, 0, n - 1.001)
        i = x.astype(int)
        t = x - i
        out = 0
        for c in np.ndindex(2, 2, 2):
            out = out + np.prod(np.where(np.array(c), t, 1 - t), axis=1) * d[tuple((i + c).T)]
        return out
    return f


# ------------------------------------------------------------------ skin: labia majora and cleft

LABY = [-60, -54, -46, -37, -25, -10, 5, 15, 23]
LABX = [6.6, 7.4, 7.4, 6.8, 6.4, 6.1, 5.7, 5.2, 4.6]
LABZ = [806, 802, 797, 793, 790, 789, 790, 791, 791.5]
LARX = [5.4, 6.7, 7.1, 6.8, 6.2, 5.4, 4.6, 3.5, 2.4]
LARZ = [6.6, 9.3, 12.0, 13.5, 13.6, 12.6, 10.6, 8, 5]
ROOFY = [-64, -57, -48, -41, -36, -19, -3, 8, 14, 21, 25]
ROOFZ = [806.5, 806.0, 805.5, 805.5, 804.5, 803, 800.2, 798.6, 794, 787.5, 785]


def lobe(p):
    """Core of a labium majus (either side)."""
    q = ax(p)
    y = np.clip(q[:, 1], LABY[0], LABY[-1])
    r = np.stack([ip(y, LABY, LARX), np.full(len(y), 6.0), ip(y, LABY, LARZ)], 1)
    d = np.stack([q[:, 0] - ip(y, LABY, LABX), q[:, 1] - y, q[:, 2] - ip(y, LABY, LABZ)], 1)
    k0, k1 = np.linalg.norm(d / r, axis=1), np.linalg.norm(d / r ** 2, axis=1)
    return k0 * (k0 - 1) / np.maximum(k1, 1e-6)


def cleft(p):
    """Pudendal cleft: a slit between the labia that widens into the vestibule."""
    q = ax(p)
    y, z = q[:, 1], q[:, 2]
    low = ip(y, LABY, LABZ) - ip(y, LABY, LARZ)
    top = ip(y, ROOFY, ROOFZ)
    wide = ip(y, [-60, -48, -40, -30, -12, 2, 9, 17], [0, 4.2, 6.0, 6.2, 8.4, 8.4, 5.0, 0])
    a = np.clip((z - low) / np.maximum(top - low, 1), 0, 1.0)
    w = .45 + np.minimum(wide, 4.4) * step01(a, .16, .55) + np.maximum(wide - 4.4, 0) * step01(a, .55, .92)
    e = np.max([q[:, 0] - w, (z - top) * .95], 0)
    # rounded where the wall meets the roof
    u, v = np.maximum(q[:, 0] - w + 1.6, 0), np.maximum(z - top + 1.6, 0)
    e = np.where((u > 0) & (v > 0), np.maximum(np.hypot(u, v) - 1.6, -1.6), e)
    return np.max([e, -62.5 - y, y - 23.5], 0)


def anal_funnel(p):
    """The anal verge: a shallow funnel with radial folds."""
    c, a = np.array([0, 59.2, 789.6]), unit(np.array([0, -.28, 1.0]))
    q = p - c
    h = q @ a
    r = np.linalg.norm(q - h[:, None] * a, axis=1)
    th = np.arctan2(q[:, 0], q[:, 1])
    return r - (2.2 + 5.2 * step01(-h, -2.5, 6)) - .35 * np.cos(14 * th) * step01(r, 1, 4) + 100 * (h > 4.5)


def smax(a, b, k):
    h = np.clip(.5 - .5 * (b - a) / k, 0, 1)
    return b + (a - b) * h + k * h * (1 - h)


def raw_body(p):
    g = base_grid()(p)
    y = p[:, 1]
    k = 3.0 + 4.5 * (1 - step01(y, -62, -46))
    a, b = g, lobe(p)
    h = np.clip(.5 + .5 * (b - a) / k, 0, 1)
    s = b + (a - b) * h - k * h * (1 - h)
    s = smax(s, -cleft(p), 1.8)
    return smax(s, -anal_funnel(p), 1.5)


@once
def skin():
    """Outer skin as one surface, whole solid as a true signed distance."""
    lo, hi = np.array([-36.0, -78, 738]), np.array([36.0, 77, 842])
    v, f = isosurface(raw_body, lo, hi, .8, 3)
    step = .8
    n = np.ceil((HI - LO) / step).astype(int) + 1
    a = [LO[k] + step * np.arange(n[k]) for k in range(3)]
    q = np.stack(np.meshgrid(*a, indexing="ij"), -1).reshape(-1, 3)
    air = (np.concatenate([raw_body(c) for c in np.array_split(q, 8)]) > 0).reshape(n)
    seen = np.zeros(n, bool)                     # only the air that reaches the open space between the thighs
    seen[tuple(np.round((np.array([0, 0, 750.0]) - LO) / step).astype(int))] = True
    while True:
        k = seen.sum()
        for i in range(3):
            for m in (1, -1):
                grown = np.roll(seen, m, i)
                grown[tuple(slice(None) if j != i else (0 if m > 0 else -1) for j in range(3))] = False
                seen |= grown & air
        if seen.sum() == k:
            break
    sign = lookup(np.where(seen, 1.0, -1.0), LO, step)
    # faces between that air and the solid, not the walls of the box
    c = v[f].mean(1)
    nn = unit(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    k = (sign(c + nn * 1.0) > 0) & (c > lo + 1.0).all(1) & (c < hi - 1.0).all(1)
    v, f = compact(v, f[k])
    s = Surf(v, f)
    d = np.full(len(q), 12.0)
    find = s.b.find_nearest
    for i, x in enumerate(q.tolist()):
        h = find(x, 12.0)
        if h[3] is not None:
            d[i] = h[3]
    return (v, f), lookup(np.where(seen, 1, -1) * d.reshape(n), LO, step)


def body(p):
    return skin()[1](p)


def region_mons(p):
    """Front of the skin solid, from the hair line to the anterior commissure."""
    q = ax(p)
    low = 808.5 + .21 * q[:, 0] ** 1.3
    return np.max([low - p[:, 2], q[:, 0] - 26.5 + .9 * np.maximum(0, 824 - p[:, 2]), p[:, 1] + 50], 0)


def region_front(p):
    return sd_ellipsoid([0, -61.5, 808.0], [6.0, 7.0, 4.2])(p)


def region_back(p):
    return sd_ellipsoid([0, 19.5, 789.5], [7.6, 6.0, 6.0])(p)


def region_lobe(p):
    q = ax(p)
    # The anterior fold continues to the thigh seam. Restrict its lateral
    # extension to the superficial sheet so it cannot fill the inner thigh.
    apron = np.maximum.reduce([q[:,1]+23, 781-q[:,2], q[:,2]-799,
                               outside()(p), -body(p)-2.5])
    return np.minimum(lobe(p) - 1.7, apron)


def region_vestibule(p):
    q = ax(p)
    w = ip(q[:, 1], MINY, MINX) - .3
    top = ip(q[:, 1], ROOFY, ROOFZ)
    return np.max([q[:, 0] - w, top - 2.2 - q[:, 2], q[:, 2] - top - 4, np.hypot(q[:, 0], q[:, 1] - np.clip(q[:, 1], -31, 8)) - 5], 0)


def region_anal(p):
    """Behind the line of the two ischial tuberosities."""
    return -(p - [0, 27.5, 789]) @ unit(np.array([0, 1.0, -.27]))


def beyond(p, *higher):
    """Positive inside the regions that go first, but for a hidden lap."""
    d = body(p)
    return np.max([np.minimum(-value, np.maximum(-value - 1.2, d + .4))
                   for value in (h(p) for h in higher)], 0)


def outside():
    """Positive outside the hole of the neighbouring skin, read at the surface
    right above the point."""
    def f(p):
        e = .4
        g = np.stack([body(p + e * k) - body(p - e * k) for k in np.eye(3)], 1)
        n = np.linalg.norm(g, axis=1)
        q = p - body(p)[:, None] * g / np.maximum(n, .3)[:, None]
        e = ends()(q)
        # Recess the anterior seam beneath the mons and inguinal skin.
        lap = step01(-q[:,1], 29, 42) * 1.8
        return np.minimum(e, np.maximum(e - lap, body(p) + .35))
    return f


@once
def ends():
    v, f = loft()
    s, t = Surf(v, f), Surf(*around())
    step = 1.6
    n = np.ceil((HI - LO) / step).astype(int) + 1
    a = [LO[k] + step * np.arange(n[k]) for k in range(3)]
    q = np.stack(np.meshgrid(*a, indexing="ij"), -1).reshape(-1, 3)
    d = np.empty(len(q))
    for i, x in enumerate(q.tolist()):
        a1, b1 = s.b.find_nearest(x)[3], t.b.find_nearest(x)[3]
        d[i] = np.clip(a1 - b1, -6, 6)
    return lookup(d.reshape(n), LO, step)


BOX = np.array([-35.2, -77.0, 739.0]), np.array([35.2, 76.0, 841.0])


def skin_part(region, thick=2.2, higher=(), side=None, box=None, most=9000, step=.8, extra=None, rounds=2, split=False):
    """Closed piece of the skin solid: `thick` deep, inside `region`, outside the regions that go first."""
    s = SIDES.get(side, 0)

    def f(p):
        d = body(p)
        out = [d, -d - thick, region(p)]
        if higher:
            out.append(beyond(p, *higher))
        if s:
            out.append(-p[:, 0] * s + .02)
        if extra is not None:
            out.append(extra(p))
        return np.max(out, 0)
    lo, hi = [np.array(b, float) for b in (box or BOX)]
    if s > 0:
        lo[0] = -1.2
    if s < 0:
        hi[0] = 1.2
    lo = BOX[0] + np.round((lo - BOX[0]) / step) * step  # one lattice for all, so equal faces get equal points
    m = isosurface(f, lo, hi, step, rounds)
    parts = pieces(*m)
    if split:
        return [lean(part, most) for part in parts if len(part[0]) > 75]
    return lean(join(*(part for part in parts if len(part[0]) > 250)), most)


def under(p):
    """What lies inside the labia and the mons: erectile bodies, muscles, bone."""
    return np.min([bulb(p), crus(p), body_axis(p), bulbo_shell(p), ischio(p), bartholin_field(p) - .2], 0)


# Use one triangulation for both sides of the symmetric skin. This keeps
# the folds and seam normals identical after decimation.
@once
def labium_majus(side):
    if side == "l":
        return pc.mirror(*labium_majus("r"))
    def deep(p):
        return np.max([.5 - under(p), .35 - vagina_field(p), p[:, 2] - 806 + .12 * p[:, 1]], 0)
    core = skin_part(region_lobe, 30, (region_mons, region_front, region_back, region_vestibule), side,
                     ([-19, -68, 772], [19, 30, 816]), 16000, .7, deep, 3)
    # The anterior patches separated by the labial fold belong to this labium.
    return join(core, *urogenital_parts(side)[1:])


def mons():
    def deep(p):
        edge = step01(-region_mons(p), 0, 9) * step01(-outside()(p), 0, 6)
        b = body(p)
        return np.max([-b - 2.2 - 8 * edge, .6 - under(p)], 0)
    return skin_part(lambda p: np.maximum(region_mons(p), outside()(p)), 30, (region_front,), None,
                     ([-35, -76, 800], [35, -44, 841]), 14000, .8, deep)


def commissure(region):
    c = (0, -61.5, 808) if region is region_front else (0, 19.5, 789.5)
    lo, hi = np.array(c) - 11, np.array(c) + 11
    return skin_part(region, 4.0, (), None, (lo, hi), 4000, .5)


def inner_clearance(p):
    # Evaluate costly tube fields only in the bounds of the underlying organs.
    k = (np.abs(p[:,0]) < 22) & (p[:,2] > 796) & (p[:,1] > -29) & (p[:,1] < 22)
    d = np.full(len(p), -10.)
    d[k] = .35 - np.minimum(vagina_field(p[k]), bulb(p[k]))
    # Feather the inner face where the sheet ends at the lower thigh rim.
    return np.maximum(d, -body(p) - .55 - 2.1 * step01(p[:,2], 740, 746))


def fit_seam(mesh, neighbour):
    """Relax the return of a closed skin sheet toward the neighbouring shell.
    Only move along the neighbour normal. Diffuse corrections along the mesh
    to preserve the transition from the return to the outer surface.
    """
    v, f = mesh
    v = v.copy()
    nearest = atlas().surf(neighbour).b.find_nearest
    for _ in range(16):
        w = v[f]
        n = unit(np.cross(w[:, 1] - w[:, 0], w[:, 2] - w[:, 0]))
        delta = np.zeros_like(v)
        weight = np.zeros((len(v), 1))
        for i, p in enumerate(w.mean(1)):
            q, k, _, distance = nearest(p.tolist(), 4.5)
            if q is None or k.dot(pc.Vector(n[i])) < .68:
                continue
            offset = (pc.Vector(p) - q).dot(k)
            if abs(offset) < .16 or distance**2 - offset**2 > 4:
                continue
            delta[f[i]] -= np.array(k) * np.clip(offset, -.45, .45)
            weight[f[i]] += 1
        if not weight.any():
            break
        v += smooth(delta / np.maximum(weight, 1), f, 3, .45)
    return v, f


@once
def urogenital(side):
    if side == "l":
        return pc.mirror(*urogenital("r"))
    return fit_seam(urogenital_parts(side)[0], "Anterior region of thigh." + side)


@once
def urogenital_parts(side):
    def region(p):
        return np.maximum(outside()(p), -region_anal(p))
    return skin_part(region, 2.6,
                     (region_mons, region_front, region_back, region_lobe, region_vestibule), side, None, 16000, .6,
                     inner_clearance, split=True)


@once
def anal(side):
    if side == "l":
        return pc.mirror(*anal("r"))
    def fold(p):
        # Taper the return of the skin into the gluteal cleft.
        x, y, z = ax(p).T
        gap = step01(y, 63, 69) * (1 - step01(x, 0, 5))
        rim = np.interp(x, [0, 3, 8, 12, 14], [67.8, 70, 72.3, 71.3, 69])
        return np.maximum.reduce([outside()(p), region_anal(p), 8-y, -body(p)-2.2+1.6*gap,
                                  y-rim, z-782.2-1.6*x-1.9*np.maximum(0, 67.8-y)])
    patch = skin_part(fold, 2.2, (region_back,), side,
                      ([-20, 8, 739], [20, 76, 800]), 12000, .7)
    return fit_seam(patch, "Gluteal region." + side)


def add_skin():
    reg = "Urogenital region.l"
    kw = dict(source="za", tissue="Skin", region="Pelvi", system="Regioni", body="female")
    P.add("Mons pubis", mons, reg,
          "Rilievo di pelle e grasso davanti alla sinfisi pubica. In alto continua con la parete addominale, in basso si divide nelle due "
          "grandi labbra. Dalla pubertà è coperto di peli.", name_it="Monte di Venere", name_la="Mons pubis", group="Vulva", **kw)
    for s in "lr":
        P.add("Labium majus", lambda s=s: labium_majus(s), reg,
              "Grossa piega di pelle ripiena di grasso, dal monte di Venere al perineo. Con la controlaterale delimita la rima della "
              "vulva e copre le piccole labbra; vi termina il legamento rotondo dell'utero. Corrisponde a metà dello scroto maschile.",
              side=s, name_it="Grande labbro", name_la="Labium majus pudendi", group="Vulva", **kw)
        P.add("Urogenital region", lambda s=s: urogenital(s), reg[:-1] + s,
              "Parte anteriore del perineo, fra la sinfisi pubica e la linea che unisce le due tuberosità ischiatiche. Nella donna "
              "contiene la vulva, con lo sbocco dell'uretra e della vagina.", side=s, name_it="Regione urogenitale",
              name_la="Regio urogenitalis", **kw)
        P.add("Anal region", lambda s=s: anal(s), "Anal region." + s,
              "Parte posteriore del perineo, dietro la linea che unisce le due tuberosità ischiatiche. Contiene l'apertura anale e, in "
              "profondità, le fosse ischioanali piene di grasso.", side=s, name_it="Regione anale", name_la="Regio analis", **kw)
    P.add("Anterior commissure of labia majora", lambda: commissure(region_front), reg,
          "Punto in cui le grandi labbra si uniscono in avanti, sotto il monte di Venere. Dietro di essa si trovano il prepuzio e il "
          "corpo del clitoride.", name_it="Commessura anteriore delle grandi labbra", name_la="Commissura labiorum anterior",
          group="Vulva", **kw)
    P.add("Posterior commissure of labia majora", lambda: commissure(region_back), reg,
          "Ponte di pelle che unisce posteriormente le grandi labbra, davanti al corpo perineale. Lo spazio fra essa e l'ano è il perineo "
          "ginecologico, lungo in media circa 3 cm.", name_it="Commessura posteriore delle grandi labbra",
          name_la="Commissura labiorum posterior", group="Vulva", **kw)


# ------------------------------------------------------------------ labia minora, vestibule, hymen

MINY = [-43, -39, -33, -23, -12, -3, 4, 10]
MINX = [2.4, 3.6, 4.4, 5.4, 6.8, 7.2, 6.0, 3.0]
MINZ = [805.0, 805.2, 804.4, 803.2, 801.8, 800.4, 799.4, 797.6]   # root
EDGX = [2.0, 1.9, 1.7, 1.5, 1.6, 2.0, 2.4, 2.4]
EDGZ = [801.0, 795.5, 789.5, 786.2, 787.0, 790.5, 794.0, 796.6]   # free edge


def minus_field(side):
    s = SIDES[side]
    wob = .6 if side == "l" else -.4

    def f(p):
        x, y, z = p[:, 0] * s, p[:, 1], p[:, 2]
        yy = np.clip(y, MINY[0] + .5, MINY[-1] - .5)
        rx, rz = ip(yy, MINY, MINX), ip(yy, MINY, MINZ) + .4
        ex = ip(yy, MINY, EDGX) + .35 * np.sin(yy * .47 + wob)
        ez = ip(yy, MINY, EDGZ) + .5 * np.sin(yy * .62 + 2 * wob) + .3 * wob
        dx, dz = ex - rx, ez - rz
        t = np.clip(((x - rx) * dx + (z - rz) * dz) / (dx * dx + dz * dz), 0, 1)
        belly = .9 * np.sin(np.pi * t)                       # the leaf bows outwards
        d = np.sqrt((x - rx - t * dx - belly) ** 2 + (z - rz - t * dz) ** 2 + (y - yy) ** 2)
        return np.maximum(d - (1.55 - .6 * t), .15 - x)
    return f


def labium_minus(side):
    s = SIDES[side]
    lo, hi = np.array([-.5, -46, 782]), np.array([11, 13, 809])
    if s < 0:
        lo, hi = lo * [1, 1, 1], hi * [1, 1, 1]
        lo[0], hi[0] = -11, .5

    def f(p):
        lateral = p[:, 0] * s - ip(p[:, 1], MINY, MINX) - 1.7
        return np.max([minus_field(side)(p), .15 - prepuce_field(p), lateral, body(p) * -1 - 1.0, .35 - under(p), .35 - vagina_field(p)], 0)
    return lean(largest(isosurface(f, lo, hi, .5, 3)), 12000)


ORIFICE = np.array([0, -3.0, 800.2])
MEATUS = np.array([0, -19.0, 803.0])


def in_orifice(p, a, b):
    """Elliptic column through the vaginal orifice."""
    q = np.stack([p[:, 0] / a, (p[:, 1] - ORIFICE[1]) / b], 1)
    r = np.linalg.norm(q, axis=1)
    return (r - 1) * min(a, b)


def vestibule():
    def f(p):
        d = body(p)
        near = 1 - step01(np.abs(p[:, 1] - ORIFICE[1]), 6, 9)      # laid on the end of the vagina
        return np.max([d - .35 - .5 * near, -d - 1.3, .1 - np.maximum(vagina_field(p), 800.4 - p[:, 2]), region_vestibule(p), -in_orifice(p, 5.5, 6.0),
                       2.27 - np.linalg.norm((p - MEATUS)[:, :2] * [1, 2.5/3.1], axis=1), .65 - clit_outer(p),
                       .1 - minus_field("l")(p), .1 - minus_field("r")(p), .1 - bartholin_field(p)], 0)
    return lean(join(*[q for q in pieces(*isosurface(f, [-10, -46, 791], [10, 15, 812], .5, 3)) if len(q[0]) > 60]), 9000)


def hymen():
    """Thin annular fold with a slightly scalloped free edge."""
    def f(p):
        th = np.arctan2(p[:, 1] - ORIFICE[1], p[:, 0])
        hole = 1 + .10 * np.cos(5 * th + .6) + .06 * np.cos(9 * th + 1.7)
        q = np.stack([p[:, 0] / 3.3, (p[:, 1] - ORIFICE[1] + .4) / 3.6], 1)
        inner = (hole - np.linalg.norm(q, axis=1)) * 3.7
        outer = in_orifice(p, 5.8, 6.3)
        r = np.clip(np.linalg.norm(q, axis=1) - 1, 0, 1)
        mid = p[:, 2] - (ORIFICE[2] - .9 - .115 * (p[:, 1] - ORIFICE[1])) + .7 * (1 - r)
        return smax(np.maximum(inner, outer), np.abs(mid) - .45 - .35 * r, .5)
    return lean(largest(isosurface(f, ORIFICE - [10, 9, 6], ORIFICE + [10, 9, 5], .4, 3)), 5000)


def add_vestibule():
    reg, org = "Urogenital region.l", "Urinary bladder"
    for s in "lr":
        P.add("Labium minus", lambda s=s: labium_minus(s), reg,
              "Piega cutanea sottile, senza grasso e senza peli, all'interno del grande labbro. In avanti si sdoppia per formare il "
              "prepuzio e il frenulo del clitoride; delimita di lato il vestibolo della vagina. Forma e larghezza variano molto da "
              "persona a persona.", side=s, name_it="Piccolo labbro", name_la="Labium minus pudendi", tissue="Skin", region="Pelvi",
              system="Regioni", body="female", group="Vulva", color=[.46, .17, .13])
    P.add("Vestibule of vagina", vestibule, org,
          "Spazio fra le piccole labbra, rivestito da mucosa. Vi sboccano l'uretra in avanti, la vagina dietro e, ai lati, i dotti "
          "delle ghiandole vestibolari maggiori.", name_it="Vestibolo della vagina", name_la="Vestibulum vaginae", tissue="Mucosa",
          region="Pelvi", body="female", group="Vulva", color=[.55, .2, .18])
    P.add("Hymen", hymen, org,
          "Sottile piega di mucosa attorno all'orificio della vagina, qui nella forma anulare. Forma e spessore variano molto; dopo il "
          "parto ne restano piccoli rilievi, le caruncole imenali.", name_it="Imene", name_la="Hymen", tissue="Mucosa", region="Pelvi",
          body="female", color=[.6, .24, .21])


# ------------------------------------------------------------------ urethra and its glands

URE = np.array([[0, -4.0, 842], [0, -7.6, 833], [0, -11.0, 824], [0, -14.4, 815], [0, -17.2, 808], [0, -19.0, 803]])


@once
def ure_line():
    return resample(spline(URE, 400), 300)


def along(p, line):
    """Nearest point of a polyline: index, offset."""
    i = np.concatenate([np.argmin(((c[:, None] - line[None]) ** 2).sum(-1), 1) for c in np.array_split(p, max(1, len(p) // 8000))])
    return i, p - line[i]


def urethra_field(p):
    return sd_tube(ure_line()[::20], 3.8)(p)


def urethra():
    line = ure_line()
    a, b = line[0], line[-1]
    ta, tb = unit(a - line[9]), unit(b - line[-10])

    def f(p):
        i, d = along(p, line)
        t = i / (len(line) - 1)
        ang = np.arctan2(d[:, 0], -d[:, 1])
        rad = np.hypot(d[:, 0], d[:, 1])
        out = rad - (3.9 - .35 * np.exp(-((t - 1) / .06) ** 2) + .3 * np.exp(-(t / .08) ** 2))
        # lumen: a crescent, sagittal slit at the meatus
        w = step01(t, .8, .97)
        k = d[:, 1] + .16 * d[:, 0] ** 2
        cres = np.sqrt((d[:, 0] / 1.9) ** 2 + (k / .55) ** 2)
        slit = np.sqrt((d[:, 0] / .55) ** 2 + (d[:, 1] / 1.9) ** 2)
        hole = ((1 - w) * cres + w * slit - 1) * .6 - .06 * np.cos(6 * ang)
        return np.max([out, -hole], 0)
    g = soft(.5, f, plane(a, ta), plane(b, tb))
    return lean(largest(isosurface(g, [-6, -25, 800], [6, 2, 846], .4, 3)), 14000)


def meatus():
    c = MEATUS + [0, 0, -.35]

    def f(p):
        q = p - c
        r = np.sqrt((q[:, 0] / 2.5) ** 2 + (q[:, 1] / 3.1) ** 2)
        lip = np.sqrt(((r - .55) * 2.6) ** 2 + (q[:, 2] / .9) ** 2) - 1
        slit = np.sqrt((q[:, 0] / .55) ** 2 + (q[:, 1] / 1.9) ** 2) - 1
        return smax(lip * .85, -slit * .55, .3)
    return largest(isosurface(f, c - 5, c + 5, .3, 3))


def skene_core(p):
    return sd_ellipsoid([5.3, -16.6, 807.4], [2.0, 2.2, 4.2], [[1, 0, 0], [0, .93, .36], [0, -.36, .93]])(ax(p))


def skene(side):
    s = SIDES[side]
    rng = np.random.default_rng(11)
    c = np.array([5.3 * s, -16.6, 807.4])
    lumps = [sd_ball(c + np.array([.7 * s * a, .9 * b, 3.4 * h]), 1.05) for a, b, h in rng.uniform(-1, 1, (18, 3))]
    f = soft(.4, blend(.7, sd_ellipsoid(c, [1.2, 1.5, 4.0], [[1, 0, 0], [0, .93, .36], [0, -.36, .93]]), *lumps),
             lambda p: .3 - urethra_field(p), lambda p: .2 - bulb(p), lambda p: .2 - crus(p))
    m = largest(isosurface(f, c - 7, c + 7, .35, 2))
    duct = tube([c + [-.1 * s, -1.0, -3.0], [4.4 * s, -18.6, 804.4], [2.9 * s, -20.4, 803.0]], [.55, .5, .45], 8, .6)
    return lean(join(m, duct), 4000)


def add_urethra():
    org = "Urinary bladder"
    kw = dict(region="Pelvi", body="female")
    P.add("Female urethra", urethra, org,
          "Canale di circa 4 cm che porta l'urina dal collo della vescica al vestibolo della vagina. Scende in basso e in avanti dietro la "
          "sinfisi pubica, unito alla parete anteriore della vagina, e attraversa la membrana perineale.", name_it="Uretra femminile",
          name_la="Urethra feminina", tissue="Mucosa", **kw)
    P.add("External urethral orifice", meatus, org,
          "Sbocco dell'uretra nel vestibolo, circa 2 cm dietro il glande del clitoride e subito davanti all'orificio vaginale. È una "
          "fessura sagittale con i margini un po' rilevati.", name_it="Orifizio esterno dell'uretra", name_la="Ostium urethrae externum",
          tissue="Mucosa", parent="Female urethra (female)", color=[.6, .22, .2], **kw)
    for s in "lr":
        P.add("Paraurethral gland", lambda s=s: skene(s), org,
              "Gruppo di piccole ghiandole mucose ai lati dell'ultimo tratto dell'uretra, dette di Skene. Il dotto si apre accanto "
              "all'orifizio uretrale esterno. Queste ghiandole corrispondono alla prostata maschile.", side=s, name_it="Ghiandola parauretrale",
              name_la="Glandula paraurethralis", tissue="Gland", **kw)


# ------------------------------------------------------------------ clitoris and bulbs

CLIT = np.array([[0, -23.6, 815.6], [0, -29.5, 816.9], [0, -35.5, 816.8], [0, -39.0, 813.9], [0, -40.0, 810.0]])
GLANS = np.array([0, -39.7, 808.6])
GLANS_AX = unit(np.array([0, .12, -1.0]))


def vagina_field(p):
    """Room of the lower vagina (modelled by parts_femminile_interni.py)."""
    y = ip(p[:, 2], [798, 806, 812, 820, 830, 866], [-3.4, -1.0, 1.2, 4.0, 7.8, 20])
    a = ip(p[:, 2], [798, 806, 820, 834], [12.7, 13.7, 14.2, 14.9])
    b = ip(p[:, 2], [798, 806, 834], [5.3, 5.3, 5.6])
    r = np.sqrt((p[:, 0] / a) ** 2 + ((p[:, 1] - y) / b) ** 2)
    return np.maximum((r - 1) * b, 798.5 - p[:, 2])


@once
def gracilis():
    return atlas().surf("Gracilis muscle.l")


@once
def crus_line():
    """Along the medial and lower edge of the ischiopubic ramus, left side."""
    g = ug.membrane_grid()
    ys = np.array([-17, -12, -6, 0, 6, 11, 15.0])
    pts = []
    for y, r in zip(ys, [4.0, 3.8, 3.6, 3.6, 3.6, 3.3, 2.6]):
        xm = np.interp(y, g[:, 0, 1], np.abs(g[:, 0, 0]))
        c = np.array([xm + .4, y, membrane_z(y) - r - .9])
        for _ in range(6):
            q, n, d = hip().near(c)
            sd = d if (c - q) @ n >= 0 else -d
            c = q + (n if sd < 0 else unit(c - q)) * (r + .25)
            q, n, d = gracilis().near(c)
            sd = d if (c - q) @ n >= 0 else -d
            c = c + n * max(0, r + 1.2 - sd) * .7
            e = np.array([c + .3 * k for k in np.vstack([np.eye(3), -np.eye(3)])])
            e = vagina_field(e)
            c = c + unit(e[:3] - e[3:] + 1e-9) * max(0, r + .3 - float(vagina_field(c[None])[0]))
            c[1] = y
        c[2] = membrane_z(y) - r - .9
        pts.append(c)
    line = np.vstack([[2.3, -24.0, 815.3], [6.4, -21.6, 813.9], pts[0] * [.96, 1, 1] + [0, 0, -.6], pts[1:]])
    for _ in range(3):
        line[2:-1] = line[2:-1] * .5 + (line[1:-2] + line[3:]) * .25
    # Restore the anterior attachment softened by smoothing at the bend.
    line[3, 2] += .65
    return spline(line, 60)


CRUS_R = np.interp(np.linspace(0, 1, 60), [0, .12, .35, .7, .9, 1], [3.3, 3.6, 3.7, 3.7, 3.1, 1.9])


def crus(p):
    # The medial face flattens against the bulb below the membrane.
    lateral = ip(p[:,1], [-22,-17,-12,-6,0,6,12], [0,5,7.8,11.3,16.2,16,14])
    return np.maximum.reduce([sd_tube(crus_line()[::3], CRUS_R[::3])(ax(p)),
                              lateral - abs(p[:, 0]), p[:, 2] - membrane_z(p[:, 1]) + .85])


def ligament(p):
    return lig_grid()(p)


@once
def lig_grid():
    return Grid(atlas().surf("Inferior pubic ligament"), [-18, -36, 806], [18, -10, 834], 1.0, 8)


@once
def thigh_grid():
    """The adductor muscles beside the perineum, left side."""
    A = atlas()
    lo, hi = [4, -34, 786], [50, 50, 824]
    gs = [Grid(A.surf(n + ".l"), lo, hi, 1.2, 6) for n in ("Gracilis muscle", "Adductor magnus", "Adductor brevis", "Semimembranosus muscle")]
    d = np.min([g.d for g in gs], 0)
    for _ in range(3):          # without the facets of the coarse meshes
        d = np.pad(d, 1, mode="edge")
        d = (d[1:-1, 1:-1, 1:-1] * 2 + d[2:, 1:-1, 1:-1] + d[:-2, 1:-1, 1:-1] + d[1:-1, 2:, 1:-1] + d[1:-1, :-2, 1:-1]
             + d[1:-1, 1:-1, 2:] + d[1:-1, 1:-1, :-2]) / 8
    return lookup(d, np.array(lo, float), 1.2)


def thigh(p):
    return thigh_grid()(p) + 9 * (np.abs(p[:, 0]) < 4)


def body_axis(p):
    """The body with its median groove."""
    f = sd_tube(spline(CLIT, 24), np.interp(np.linspace(0, 1, 24), [0, .3, .75, 1], [4.2, 4.4, 4.0, 2.9]))
    q = ax(p)
    return f(p) + .55 * np.exp(-(q[:, 0] / .9) ** 2)


def glans_field(p):
    a = GLANS_AX
    side = np.array([1.0, 0, 0])
    q = p - GLANS
    z = q @ a
    width = 2.85 - .19 * z
    return (np.hypot(np.hypot(q @ side, q @ np.cross(a, side)) / width.clip(1), z / 3.4) - 1) * 2.85


def clit_outer(p):
    return np.minimum(prepuce_field(p), glans_field(p))


def hood_axis(p):
    pts = np.array([[0, -36.5, 817.2], [0, -39.6, 813.6], [0, -40.3, 809.5], [0, -40.1, 803.4]])
    return sd_tube(spline(pts, 12), np.interp(np.linspace(0, 1, 12), [0, .5, .8, 1], [5.6, 5.6, 4.7, 4.0]))(p)


def prepuce_field(p):
    """Hood over the glans: open below, its sides run on into the labia minora."""
    q = ax(p)
    hood = hood_axis(p)
    fold = sd_tube([[3.0, -40.5, 808.0], [3.5, -39.6, 804.6], [3.6, -37.6, 803.0]], [1.6, 1.4, 1.2])(q)
    room = np.minimum(glans_field(p) - .3, body_axis(p) - .3)
    chan = sd_tube([GLANS, GLANS + GLANS_AX * 9 + [0, .8, 0]], [2.9, 3.0])(p)   # opening
    low = -(p - np.array([0, -40.5, 804.2])) @ unit(np.array([0, .30, 1.0]))
    s = blend(1.4, lambda _: hood, lambda _: fold)(p)
    return np.max([s, -room, -chan, low, body(p) * -1 - 9.0], 0)


def prepuce():
    m = largest(isosurface(prepuce_field, [-8, -48, 799], [8, -30, 824], .4, 3))
    f = []
    for s in (1, -1):   # frenulum: two small folds from under the glans to the labia minora
        f.append(tube([[.36 * s, -38, 805.9], [1.8 * s, -37.1, 805.1], [3.3 * s, -36.6, 803.9], [3.8 * s, -35.2, 802.6]],
                      [.48, .85, .92, .6], 12, .35, flat=.4))
    return lean(join(m, *f), 11000)


def clitoral_body():
    f = soft(.4, body_axis, lambda p: .2 - glans_field(p), lambda p: .25 - ligament(p))
    return lean(largest(isosurface(f, [-6, -46, 804], [6, -17, 824], .45, 3)), 7000)


def corona(p):
    """Glans: a small bud, hollow behind where it caps the body."""
    return glans_field(p)


def glans():
    return lean(largest(isosurface(corona, GLANS - 5, GLANS + 5, .3, 3)), 4000)


def crus_part(side):
    f = soft(.5, lambda p: crus(p), lambda p: .15 - body_axis(p), lambda p: .25 - ligament(p), lambda p: .2 - ug.hip_field()(ax(p)),
             lambda p: .3 - p[:, 0] * SIDES[side], lambda p: .2 - thigh(p), lambda p: .25 - vagina_field(p))
    lo, hi = np.array([-.5, -30, 792]), np.array([42, 22, 830])
    if side == "r":
        lo[0], hi[0] = -42, .5
    return lean(largest(isosurface(f, lo, hi, .6, 3)), 8000)


def cavernosum(side):
    """Erectile core of body and crus, under the tunica."""
    s = SIDES[side]
    a = spline(CLIT[::-1] + [1.9, 0, 0], 20)
    b = crus_line()[8:]
    line = np.vstack([a[:-3], b])
    r = np.r_[np.linspace(1.35, 1.75, 17), np.maximum(CRUS_R[8:] - 1.3, .9)]
    return tube(line * [s, 1, 1], r, 14, 1.3)


BULB = np.array([[14, 8, 806.2], [15, 6, 805.8], [14.9, 0, 807.5], [10, -6, 810.6],
                 [6.6, -12, 814.4], [5.1, -17, 812.1], [6.8, -21, 810.5], [3.8, -24, 809.9]])
BULB_R = [2.6, 3.2, 3.65, 3.65, 3.4, 2.6, 2.0, 1.4]


@once
def bulb_line():
    c = spline(BULB, 28)
    length = np.r_[0, np.cumsum(np.linalg.norm(np.diff(BULB, axis=0), axis=1))]
    return c, np.interp(np.linspace(0, length[-1], len(c)), length, BULB_R)


def bulb_core(p):
    c, r = bulb_line()
    k = np.array([1, 1, 1 / 2.0])
    return np.maximum(sd_tube(c * k, r)(ax(p) * k), p[:, 2] - membrane_z(p[:, 1]) + .9)


def bulb(p):
    return np.max([bulb_core(p), .25 - vagina_field(p), .25 - crus(p), .3 - urethra_field(p)], 0)


def bulb_part(side):
    s = SIDES[side]
    f = soft(.5, bulb_core, lambda p: .25 - vagina_field(p), lambda p: .25 - crus(p), lambda p: .25 - body_axis(p),
             lambda p: .4 - body(p) * -1, lambda p: 3.4 - p[:, 0] * s, lambda p: .2 - thigh(p), lambda p: .25 - bartholin_field(p))
    lo, hi = np.array([2.0, -30, 790]), np.array([23, 14, 827])
    if s < 0:
        lo[0], hi[0] = -23, -2.0
    return lean(largest(isosurface(f, lo, hi, .55, 3)), 9000)


def bulb_commissure():
    """Thin venous bridge between the two bulbs, in front of the urethra."""
    c = np.array([[-3.9, -23.8, 809.9], [-1.8, -25.6, 810.0], [0, -26.1, 810.1], [1.8, -25.6, 810.0], [3.9, -23.8, 809.9]])
    return tube(c, [1.3, 1.0, .9, 1.0, 1.3], 14, .7)


BART = np.array([12.0, 12.8, 802.6])


def bartholin_field(p):
    q = ax(p)
    rng = np.random.default_rng(3)
    lumps = [sd_ball(BART + d * [2.0, 3.0, 2.0], 1.2) for d in unit(rng.normal(size=(16, 3)))]
    return blend(.9, sd_ellipsoid(BART, [2.6, 3.8, 2.7]), *lumps)(q)


def bartholin(side):
    s = SIDES[side]
    lo, hi = BART - 7, BART + 7
    m = largest(isosurface(lambda p: bartholin_field(p), lo, hi, .45, 2))
    duct = tube([BART + [-1.2, -2.6, -.6], [9.4, 6.6, 798.9], [8.6, 3.4, 798.8], [7.3, 1.2, 799.4]], [.8, .7, .65, .6], 8, .8)
    v, f = join(m, duct)
    return (v, f) if s > 0 else pc.mirror(v, f)


def suspensory():
    """Fibrous sheet from the symphysis and linea alba to the bend of the body."""
    rows = []
    for t in np.linspace(0, 1, 14):
        a = np.array([0, -47.5, 838.0]) * (1 - t) + np.array([0, -35.0, 822.2]) * t      # on the symphysis
        b = np.array([0, -53.5, 836.0]) * (1 - t) + np.array([0, -41.6, 817.8]) * t      # free edge
        rows.append(np.linspace(a, b, 8))
    g = np.array(rows)
    v, f = subdivide(g.reshape(-1, 3), grid_faces(14, 8), .9)
    u = (v[:, 2] - 818) / 20
    split = [v + (s * (.7 + 3.4 * step01(1 - u, .55, 1)))[:, None] * [1, 0, 0] for s in (1, -1)]
    return join(*[sheet(w, f, .8) for w in split])


def add_clitoris():
    org = "Urinary bladder"
    kw = dict(region="Pelvi", body="female")
    g = dict(kw, group="Clitoris")
    P.add("Glans of clitoris", glans, org,
          "Estremità libera del clitoride, larga circa 5 mm, coperta in parte dal prepuzio. È ricca di terminazioni nervose sensitive.",
          name_it="Glande del clitoride", name_la="Glans clitoridis", tissue="Mucosa", color=[.62, .22, .2], **g)
    P.add("Body of clitoris", clitoral_body, org,
          "Formato dai due corpi cavernosi affiancati, lungo circa 25 mm. Dalla sinfisi pubica, a cui è sospeso, va in avanti e poi si "
          "piega in basso verso il glande.", name_it="Corpo del clitoride", name_la="Corpus clitoridis", tissue="Organ", **g)
    for s in "lr":
        P.add("Crus of clitoris", lambda s=s: crus_part(s), org,
              "Radice del clitoride, fissata al ramo ischiopubico e coperta dal muscolo ischiocavernoso. In avanti si unisce alla "
              "controlaterale sotto la sinfisi per formare il corpo.", side=s, name_it="Radice del clitoride", name_la="Crus clitoridis",
              tissue="Organ", **g)
        P.add("Corpus cavernosum of clitoris", lambda s=s: cavernosum(s), org,
              "Cilindro di tessuto erettile avvolto da una tonaca fibrosa. I due corpi sono affiancati nel corpo del clitoride e "
              "divergono nelle radici; durante l'eccitazione si riempiono di sangue.", side=s, name_it="Corpo cavernoso del clitoride",
              name_la="Corpus cavernosum clitoridis", tissue="Vessel", color=[.4, .1, .12], **g)
        P.add("Bulb of vestibule", lambda s=s: bulb_part(s), org,
              "Massa allungata di tessuto erettile ai lati dell'orificio vaginale, sotto la membrana perineale, coperta dal muscolo "
              "bulbospongioso. Corrisponde a metà del bulbo del pene.", side=s, name_it="Bulbo del vestibolo", name_la="Bulbus vestibuli",
              tissue="Vessel", color=[.42, .1, .14], **kw)
        P.add("Greater vestibular gland", lambda s=s: bartholin(s), org,
              "Ghiandola di circa 8 mm dietro il bulbo del vestibolo, detta di Bartolini. Il dotto, lungo circa 2 cm, si apre fra l'imene "
              "e il piccolo labbro e lubrifica il vestibolo. Corrisponde alla ghiandola bulbouretrale.", side=s,
              name_it="Ghiandola vestibolare maggiore", name_la="Glandula vestibularis major", tissue="Gland", **kw)
    P.add("Prepuce of clitoris", prepuce, "Urogenital region.l",
          "Cappuccio di pelle sopra il glande e il corpo del clitoride, formato dalle pieghe anteriori delle piccole labbra. Le pieghe "
          "posteriori si uniscono sotto il glande nel frenulo, compreso nel modello.", name_it="Prepuzio del clitoride",
          name_la="Preputium clitoridis", tissue="Skin", system="Regioni", color=[.46, .17, .13], **g)
    P.add("Commissure of bulbs", bulb_commissure, org,
          "Sottile ponte venoso che unisce i due bulbi del vestibolo davanti all'uretra, sotto il corpo del clitoride.",
          name_it="Commessura dei bulbi del vestibolo", name_la="Commissura bulborum", tissue="Vessel", color=[.42, .1, .14], **kw)
    P.add("Suspensory ligament of clitoris", suspensory, "Inferior pubic ligament",
          "Lamina fibrosa che dalla sinfisi pubica scende ad abbracciare la piega del corpo del clitoride e la tiene sospesa.",
          name_it="Legamento sospensore del clitoride", name_la="Ligamentum suspensorium clitoridis", tissue="Tendon", **g)


# ------------------------------------------------------------------ muscles and membrane

def bulbo_shell(p):
    """Thin sleeve on the free side of the bulb, with its two ends."""
    q = ax(p)
    c, _ = bulb_line()
    cx, cz = ip(q[:, 1], c[::-1, 1], c[::-1, 0]), ip(q[:, 1], c[::-1, 1], c[::-1, 2])
    b = bulb_core(q)
    away = (q[:, 0] - cx) * .80 - (q[:, 2] - cz) * .60       # outwards and down
    shell = np.max([b - 2.1, .25 - b, -1.6 - away, q[:, 1] - 8.5, -19 - q[:, 1]], 0)
    k = np.array([1, 1, 1 / 1.7])
    back = sd_tube(np.array([[14.6, 2.0, 798.6], [14.4, 9.0, 797.6], [11.4, 16.5, 798.4], [7.6, 22.0, 800.4], [5.4, 25.0, 801.8]]) * k, [1.5, 1.7, 1.7, 1.6, 1.4])(q * k)
    front = sd_tube(np.array([[11.6, -17.5, 807.2], [9.0, -23, 810.6], [6.9, -29.5, 814.2], [5.4, -34.5, 817.6]]) * k, [1.1, 1.2, 1.0, .7])(q * k)
    return blend(1.5, lambda _: shell, lambda _: back, lambda _: front)(q)


def strap(line, out, r, half, thick, high, near, squeeze, rows=64, cols=21):
    """Muscle laid like a half sleeve on a rod: `line` centre of the rod, `out`
    direction of the middle of the muscle, `r` distance from the centre, `half`
    half opening in degrees, `high` stretch across. It keeps clear of the
    fields `near` and gets thinner, not less than .7 mm, where it is squeezed."""
    u = np.linspace(0, 1, len(line))
    w = np.linspace(0, 1, rows)
    c = spline(np.array(line, float), rows)
    s_ = np.r_[0, np.cumsum(np.linalg.norm(np.diff(np.array(line, float), axis=0), axis=1))]
    u = s_ / s_[-1]
    o = np.stack([ip(w, u, np.array(out, float)[:, k]) for k in range(3)], 1)
    r, half, thick, high = (ip(w, u, x) for x in (r, half, thick, high))
    tan = unit(np.gradient(c, axis=0))
    n = unit(o - (o * tan).sum(1)[:, None] * tan)
    e = np.cross(tan, n)
    a = np.linspace(-1, 1, cols)[None] * np.radians(half)[:, None]
    g = c[:, None] + n[:, None] * (r[:, None] * np.cos(a))[..., None] + e[:, None] * ((r * high)[:, None] * np.sin(a))[..., None]
    t0 = (thick[:, None] * (.35 + .65 * np.sqrt(np.clip(1 - np.linspace(-1, 1, cols) ** 2, 0, 1)))[None]).ravel()
    end = np.minimum(np.arange(rows), np.arange(rows)[::-1])
    t0 = t0 * np.repeat(.55 + .45 * step01(end, 0, 7), cols)
    v, f = g.reshape(-1, 3), grid_faces(rows, cols)
    field = lambda p: np.min([h(p) for h in near], 0)  # noqa: E731

    def grad(h, p):
        return unit(np.stack([h(p + .3 * k) - h(p - .3 * k) for k in np.eye(3)], 1) + 1e-9)
    for _ in range(14):
        v = smooth(v, f, 2, .5)
        for h, gap in ((squeeze, .45), (field, t0 / 2 + .2)):
            d = h(v)
            v = v + grad(h, v) * np.clip(gap - d, 0, 1.5)[:, None] * .9
    room = np.minimum(field(v), squeeze(v))
    t = smooth(np.clip(2 * (room - .12), .7, t0)[:, None], f, 2)[:, 0]
    m = sheet(v, f, np.minimum(t, np.maximum(t0, .5)))
    return subdivide(*m, 1.3)


def bulbospongiosus(side):
    line = [[4.6, 22, 804], [8, 17, 803], [12, 12, 803.8], *BULB[[0,1,2,3,4,6]].tolist(),
            [3, -26, 813.6], [1.1, -31, 816.6]]
    out = [[.5, 0, -.86], [.6, 0, -.8], [.7, 0, -.7], [.8, 0, -.6], [.82, 0, -.57], [.82, 0, -.57], [.8, 0, -.6], [.85, 0, -.52],
           [.9, 0, -.43], [.95, 0, -.3], [1, 0, -.1]]
    v, f = strap(line, out, [1.6, 2.6, 4.0, 4.5, 4.6, 4.6, 4.4, 4.0, 3.5, 3.4, 3.0], [50, 62, 72, 78, 80, 80, 78, 70, 55, 42, 34],
                 [1.9, 2.0, 1.9, 1.9, 1.9, 1.9, 1.8, 1.7, 1.5, 1.2, .9], [1.1, 1.2, 1.25, 1.65, 1.8, 1.85, 1.8, 1.7, 1.2, 1.1, 1.0],
                 [bulb_core, crus, vagina_field, body_axis, bartholin_field, skene_core, lambda p: -body(p) - .4,
                  lambda p: ug.hip_field()(ax(p))], thigh)
    return (v, f) if side == "l" else pc.mirror(v, f)


def ischio(p):
    """Sleeve over the crus, from the ischial tuberosity forwards."""
    q = ax(p)
    c = crus_line()
    cx, cz = ip(q[:, 1], c[10:, 1], c[10:, 0]), ip(q[:, 1], c[10:, 1], c[10:, 2])
    thick = 2.5 * step01(q[:, 1], -22, -9) + .2
    b = crus(q)
    away = -(q[:, 2] - cz) * .85 - (q[:, 0] - cx) * .5
    shell = np.max([b - thick, .25 - b, -1.0 - away, -20 - q[:, 1]], 0)
    k = np.array([1, 1, 1 / .8])
    e = c[-1]
    tail = sd_tube(np.array([c[44] + [-.6, 0, -4.0], e + [-.3, 0, -2.6], [33.6, 25, 799.0], [36.4, 34, 799.8], [38.6, 39.5, 800.4]]) * k,
                   [1.4, 2.4, 2.8, 2.4, 1.6])(q * k)
    return blend(1.8, lambda _: shell, lambda _: tail)(q)


def ischiocavernosus():
    c = crus_line()
    k = [58, 52, 45, 37, 29, 21, 14]
    line = np.vstack([[[39.0, 40.0, 800.6], [36.8, 33.5, 801.0], [33.8, 26.0, 801.2], [30.6, 19.0, 801.2]], c[k]])
    r = np.r_[1.2, 1.7, 2.1, 2.6, CRUS_R[k] + 1.3]
    out = [[-.35, 0, -.94]] * 7 + [[-.45, 0, -.9]] * 4
    return strap(line, out, r, [55, 60, 66, 72, 76, 74, 68, 60, 50, 38, 28], [1.7, 2.2, 2.6, 2.7, 2.6, 2.4, 2.3, 2.1, 1.8, 1.4, .9],
                 [1.0] * 11, [crus, bulb_core, vagina_field, urethra_field, lambda p: ug.hip_field()(ax(p)), lambda p: bulbo_shell(p) + .3], thigh)


def membrane_z(y):
    return np.interp(y, [-29, -20, -14, -8, 0, 10, 20, 33], [828, 825.5, 823, 819.5, 815.5, 811.5, 808.5, 804.5])


def membrane():
    """Flat between the rami (no crura of the penis below), two openings."""
    g = ug.membrane_grid().copy()
    g[:, :, 2] = membrane_z(g[:, :, 1])
    v, f = subdivide(g.reshape(-1, 3), grid_faces(*g.shape[:2]), 1.4)
    v[:, 2] = smooth(membrane_z(v[:, 1])[:, None], f, 4)[:, 0]
    v, f, _ = clip_(v, f, v[:, 1] + 24)
    v, f, _ = clip_(v, f, urethra_field(v) - .15)
    v, f, _ = clip_(v, f, vagina_field(v) - .15)
    return sheet(*largest((v, f)), .9)


def clip_(v, f, s):
    from parts_common import clip
    return clip(v, f, s)


def sphincter():
    """Ring of the middle urethra, thick in front, thin towards the vagina."""
    line = ure_line()
    k = (line[:, 2] < 836.5) & (line[:, 2] > 823.8)
    ln = line[k]

    def f(p):
        i, d = along(p, line)
        back = step01(d[:, 1], -3, 4)
        r = np.linalg.norm(d[:, :2], axis=1)
        return np.maximum(r - (6.2 - 1.35 * back), 4.05 - r)
    ta, tb = unit(ln[0] - ln[9]), unit(ln[-1] - ln[-10])
    c = ln.mean(0)
    return lean(largest(isosurface(soft(1.2, f, plane(ln[0], ta), plane(ln[-1], tb)), c - 12, c + 12, .6, 3)), 5000)


def belt(points, height, thick, tilt=0.0):
    """Flat band on edge along a line, symmetric about x = 0."""
    p = np.asarray(points, float)
    half = spline(p, 40)
    line = np.vstack([half, half[-2::-1] * [-1, 1, 1]])
    s = np.abs(np.linspace(-1, 1, len(line)))                 # 1 at the ends, 0 in the middle
    h, t = np.interp(s, *height), np.interp(s, *thick)
    tan = unit(np.gradient(line, axis=0))
    up = np.array([0, tilt, 1.0]) - tan * (tan @ np.array([0, tilt, 1.0]))[:, None]
    up = unit(up)
    cols = np.linspace(-1, 1, 9)
    g = line[:, None] + up[:, None] * (cols[None, :, None] * h[:, None, None] / 2)
    tt = t[:, None] * np.sqrt(np.clip(1 - .8 * cols[None] ** 2, .15, 1))
    return sheet(g.reshape(-1, 3), grid_faces(len(line), 9), tt.ravel())


def ramus_point(y, up):
    g = ug.membrane_grid()
    q, n, _ = hip().near([np.interp(y, g[:, 0, 1], np.abs(g[:, 0, 0])), y, membrane_z(y) + up])
    return q + n * .2


def compressor():
    return subdivide(*belt([ramus_point(-4, 3.0), [12.0, -8.0, 824.0], [8.4, -11.6, 827.6], [4.6, -15.2, 829.4], [0, -16.6, 830.0]],
                           ([0, .5, 1], [4.2, 3.6, 3.0]), ([0, .5, 1], [1.7, 1.8, 1.4])), .9)


def urethrovaginalis():
    pts = [[1.2, 18.6, 813.3], [5.0, 15.8, 813.9], [11.2, 12.2, 815.0], [15.0, 6.4, 816.4], [15.3, -.6, 818.8], [11.6, -7.8, 821.8],
           [6.4, -14.2, 824.6], [0, -16.9, 825.9]]
    return subdivide(*belt(pts, ([0, .5, 1], [3.4, 3.2, 2.6]), ([0, .5, 1], [1.5, 1.6, 1.3])), .9)


def deep_transverse(side):
    v, f = ug.deep_transverse(side)
    v = v.copy()
    v[:, 2] = membrane_z(v[:, 1]) + (v[:, 2] - ug.membrane_height()(v))
    v[:, 1] += 3.2 * (1 - step01(v[:, 1], 15, 32))       # keeps clear of the vagina
    v[:, 2] = np.maximum(v[:, 2], membrane_z(v[:, 1]) + .65)
    return v, f


def perineal_body():
    def wedge(p):
        x, y, z = p.T
        h = (z - 798) / 19
        # Rounded basal pad, narrowing between the walls toward the apex.
        width = 8.3 - 1.7 * np.exp(-((y - 18)/6)**2) - 4.4*h
        front, back = 1.55 + 5*h, 34 - 14*h
        depth = (back-front) / 2
        longitudinal = (y - (front+back)/2) / depth
        cross = np.hypot(x / width, longitudinal)
        return (np.hypot(cross**1.4, (z - 807.5) / 9.5) - 1) * width
    f = soft(1.3, wedge, lambda p: .25 - vagina_field(p), lambda p: 1 + body(p))
    return lean(largest(isosurface(f, [-10, 0, 795], [10, 36, 820], .65, 4)), 5000)


def superficial_transverse():
    return tube([[31, 31, 802], [27, 29, 802], [19, 24, 803], [11, 19, 804], [4, 16, 805]],
                [1.3, 2.1, 2.4, 2, 1.3], 16, .7, flat=.76)


def widened(name):
    """A levator part of the atlas with a wider hiatus, for the vagina."""
    v, f = atlas().mesh(name)
    v, f = subdivide(*pc.weld(v, f), 2.6)
    s = np.sign(v[:, 0].mean())
    v = v * [s, 1, 1]
    y = ip(v[:, 2], [806, 820, 834, 850], [-1.0, 3.8, 9.2, 15])
    a = ip(v[:, 2], [806, 818, 834, 850], [14.6, 17.2, 17.0, 16.4])
    r = np.sqrt(np.clip(1 - ((v[:, 1] - y) / 21.0) ** 2, 0, 1))
    need = np.maximum(0, a * r - v[:, 0]) * step01(v[:, 2], 808, 813)
    push = smooth(need[:, None], f, 5)[:, 0]
    push = np.maximum(push, need)
    # what lies beside gives way by the same amount, less and less towards the pelvic wall
    v[:, 0] += push
    v = np.where((push > .02)[:, None], smooth(v, f, 2, .4), v)
    wall = [atlas().surf("Obturator internus.l"), hip()]
    v = clear(v, f, wall, .1, 6, 3, step=.7)
    return v * [s, 1, 1], f


def add_perineum():
    mus = "Pubococcygeus muscle."
    kw = dict(tissue="Muscle", region="Pelvi", body="female")
    for s in "lr":
        P.add("Bulbospongiosus muscle", lambda s=s: bulbospongiosus(s), mus + s,
              "Lamina muscolare che dal corpo perineale passa a lato dell'orificio vaginale, copre il bulbo del vestibolo e la ghiandola "
              "vestibolare maggiore e raggiunge il corpo del clitoride. Restringe l'orificio della vagina e comprime il bulbo.",
              side=s, name_it="Bulbospongioso", name_la="Musculus bulbospongiosus", **kw)
    P.add("Ischiocavernosus muscle", ischiocavernosus, mus + "l",
          "Muscolo sottile che riveste la radice del clitoride, dalla tuberosità ischiatica al corpo. Comprimendola contribuisce "
          "all'erezione del clitoride. Nella donna è più piccolo che nell'uomo.", both_sides=True, name_it="Ischiocavernoso",
          name_la="Musculus ischiocavernosus", **kw)
    P.add("Female external urethral sphincter", sphincter, mus + "l",
          "Anello di muscolo volontario attorno al tratto medio dell'uretra, più spesso davanti e sottile verso la vagina. Tiene chiusa "
          "l'uretra a riposo e durante gli sforzi.", name_it="Sfintere esterno dell'uretra (femminile)",
          name_la="Sphincter externus urethrae femininae", **kw)
    P.add("Compressor urethrae", compressor, mus + "l",
          "Nastro muscolare che dal ramo ischiopubico di ciascun lato passa ad arco davanti all'uretra, sopra la membrana perineale. "
          "Contraendosi la schiaccia contro la vagina.", name_it="Compressore dell'uretra", name_la="Compressor urethrae", **kw)
    P.add("Sphincter urethrovaginalis", urethrovaginalis, mus + "l",
          "Nastro muscolare che parte dal corpo perineale, passa ai lati della vagina e si chiude davanti all'uretra, sotto il "
          "compressore. Stringe insieme l'uretra e la vagina.", name_it="Sfintere uretrovaginale",
          name_la="Sphincter urethrovaginalis", **kw)
    P.add("Superficial transverse perineal muscle", superficial_transverse, mus + "l",
          "Sottile fascetto teso fra la tuberosità ischiatica e il corpo perineale, dietro l'orificio della vagina. Stabilizza il centro "
          "del perineo.", both_sides=True, name_it="Trasverso superficiale del perineo",
          name_la="Musculus transversus superficialis perinei", **kw)
    for s in "lr":
        P.add("Deep transverse perineal muscle", lambda s=s: deep_transverse(s), mus + s,
              "Lamina appoggiata sulla membrana perineale, dietro la vagina, dal ramo dell'ischio alla linea mediana. Nella donna è "
              "formata soprattutto da muscolo liscio e tessuto fibroso e sostiene la vagina.", side=s,
              name_it="Trasverso profondo del perineo", name_la="Musculus transversus profundus perinei", **kw)
    kt = dict(tissue="Tendon", region="Pelvi", body="female")
    P.add("Perineal membrane", membrane, "Inferior pubic ligament",
          "Lamina fibrosa triangolare tesa fra i due rami ischiopubici, attraversata dall'uretra e dalla vagina. Alla sua faccia "
          "inferiore sono fissati i bulbi del vestibolo e le radici del clitoride.", name_it="Membrana perineale",
          name_la="Membrana perinei", **kt)
    P.add("Perineal body", perineal_body, "Inferior pubic ligament",
          "Nodo fibromuscolare sulla linea mediana, fra la vagina e il canale anale. Vi si incrociano i muscoli del perineo e gli "
          "sfinteri; sostiene la parete posteriore della vagina e può lacerarsi durante il parto.", name_it="Corpo perineale",
          name_la="Corpus perineale", **kt)
    for n, it, la, text in (
            ("Pubo-analis muscle", "Puborettale", "Musculus puborectalis",
             "Parte dell'elevatore dell'ano che dal pube gira ad ansa dietro la giunzione anorettale, dove incontra quella dell'altro "
             "lato; tira in avanti il retto e contribuisce alla continenza. Nella donna passa ai lati "
             "dell'uretra e della vagina e lo iato è più largo che nell'uomo."),
            ("Pubococcygeus muscle", "Muscolo pubococcigeo", "Musculus pubococcygeus",
             "Parte dell'elevatore dell'ano che va dal pube al coccige. Nella donna passa a lato della vagina, che sostiene insieme agli "
             "altri organi pelvici.")):
        for s in "lr":
            P.add(n, lambda n=n, s=s: widened(n + "." + s), n + "." + s, text, side=s, source="za", **kw)


def refine_margin(v, f, edge):
    # Local version of model_original.subdivide, preserving distant triangles.
    """Splits each local edge longer than `edge` at its midpoint (shared by both
    triangles, so no cracks) until none is left; short edges stay."""
    for _ in range(12):
        e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
        u, inv = np.unique(np.sort(e, 1), axis=0, return_inverse=True)
        long = np.linalg.norm(v[u[:, 0]] - v[u[:, 1]], axis=1) > edge
        x, y, z = v[u].mean(1).T
        long &= (abs(x)<40) & (y>-62) & (y<36) & (z>776) & (z<830)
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

def fascia(side):
    """Preserve the saphenous opening and refine only the pubic attachment."""
    v, f = refine_margin(*pc.weld(*atlas().mesh("Fascia lata." + side)), 1.15)
    x, y, z = v.T
    # Rounded medial opening. Narrow superiorly toward the body of the pubis.
    width = ip(z, [780, 788, 802, 809, 819, 826], [16, 15, 14.4, 14.5, 9.1, 6])
    margin = (abs(x)/width)**6 + ((z-801.7)/21.65)**14 + ((y+10)/32.5)**8 + (np.maximum(y+20,0)/26)**2 * (np.maximum(798-z,0)/9)**2 - 1
    v, f, _ = pc.clip(v, f, margin)
    v, f = largest((v, f))
    x, y, z = v.T
    # Recess the anterior sheet along the sloping inner surface of the fold.
    u = abs(x)
    crest = ip(u, [10, 15, 18, 22, 27, 33, 39], [807,810,813,815,817,820,820])
    depth = ip(u, [10, 15, 18, 22, 27, 33, 39], [5.6,7.8,7.5,6.8,5.6,2.7,0])
    rise = step01(z-crest, -8, -1)
    fall = 1-step01(z-crest, 1, 10)
    v[:,1] += depth * rise * fall * step01(z,803,808) * step01(826-z,0,6) * step01(-y,24,34)
    # Relax narrow triangles along the new edge before giving it thickness.
    blend_width = step01(19-abs(x), 0, 4) * step01(z,780,784) * step01(826-z,0,3) * step01(29-y,0,6)
    v += blend_width[:,None] * (smooth(v, f, 3, .32) - v)
    return v, f  # one open sheet, as the original: two walls .2 mm apart cross each other once simplified


def branch(name, side):
    if name == "Perineal nerve":
        v, f = subdivide(*atlas().mesh(name + "." + side), 1.6)
        d = np.where((np.abs(v[:, 0]) < 33) & (v[:, 2] < 838), body(v), -9.)
        v, f, _ = pc.clip(v, f, np.where(v[:, 2] <= 741, -10., -d - 1.2))
        return pc.close(*largest((v, f)))
    if name == "Perineal artery":
        m = tube([[42.9,43.9,820.3], [41.2,42.5,816.9]], [.76,.6], 16, .4)
    elif name.startswith("Genital"):
        path = [[41.2,-20.1,1015.4],[39,-22.4,1004],[36.6,-23,994],[37.6,-26.6,974],
                [41.3,-30.9,954],[44,-35.1,934],[43.8,-39,914],[44,-42,899],
                [44.5,-49,880],[37.4,-53,870],[27.5,-56,860],[20,-57,850],
                [14.5,-55.5,840],[10.3,-52.5,830],[6.6,-50.5,820],[3.4,-50,810]]
        m = tube(path, [.55]*12 + [.48,.42,.33,.18], 12, .85)
    elif name.startswith("Superficial"):
        path = [[51.8,-46.6,853.4],[47.3,-50.4,848.8],[42.4,-52.3,843.7],[39.2,-54,837.1],
                [34.9,-58.1,831.5],[27.8,-55.9,829.8],[20.8,-52.1,828.9],[13.8,-49.7,828]]
        m = join(tube(path, [1.2,1.1,1,.9,.8,.7,.6,.48], 16, .55),
                 tube([path[-1],[12,-48,822],[10,-46,816],[8,-45,811]], [.46,.4,.32,.16], 10, .6),
                 tube([path[-1],[12,-55,825],[9,-59,822],[7,-61,818]], [.42,.35,.28,.15], 10, .6))
    else:
        path = [[35.8,-55.5,839.1],[31.8,-56.9,836],[27.8,-56.2,833.2],[23.7,-54.5,831.1],
                [19.6,-52.5,830],[15.6,-50,829.7],[11.4,-47.9,829.7],[6.7,-46.8,830]]
        m = join(tube(path, [1.45,1.3,1.15,1,.85,.7,.56,.32], 16, .55),
                 tube([path[-2],[9,-48,824],[8,-49,818],[7,-50,812]], [.57,.49,.35,.19], 12, .55))
    return m if side == "l" else pc.mirror(*m)


def add_branches():
    A = atlas()
    for side in "lr":
        P.add("Fascia lata", lambda side=side: fascia(side), "Fascia lata." + side,
              "Fascia profonda della coscia, fissata medialmente al pube e al ramo ischiopubico.",
              side=side, source="za", body="female", open_ok=True)
    for n, like, system, tissue, text in (
            ("Perineal nerve", "Genitofemoral nerve", "Nervi", "Nerve",
             "Ramo del pudendo che si dirige in avanti nel perineo. Innerva i muscoli del perineo e, con i nervi labiali posteriori, la "
             "cute posteriore delle grandi labbra."),
            ("Genital branch of genitofemoral nerve", "Genitofemoral nerve", "Nervi", "Nerve",
             "Ramo che entra nel canale inguinale con il legamento rotondo dell'utero. Dà sensibilità al monte di Venere e alla parte "
             "anteriore delle grandi labbra."),
            ("Perineal artery", "Femoral artery", "Arterie", "Vessel",
             "Ramo dell'arteria pudenda interna che corre in avanti nel perineo superficiale fino alla parte posteriore delle grandi "
             "labbra, dove dà i rami labiali posteriori."),
            ("Superficial external pudendal artery", "Superficial external pudendal artery", "Arterie", "Vessel",
             "Ramo dell'arteria femorale che attraversa la fascia e va in senso mediale, sopra il legamento rotondo dell'utero, alla "
             "pelle del pube e del grande labbro."),
            ("External pudendal veins", "External pudendal veins", "Vene", "Vessel",
             "Vene che raccolgono il sangue del monte di Venere e delle grandi labbra e lo portano alla grande safena.")):
        for s in "lr":
            o = A.at[n + "." + s].by[n + "." + s]
            own = "Modello 3D originale" in (o.get("note_source") or "")
            P.add(n, lambda n=n, s=s: branch(n, s), like + "." + s, text, side=s, source="own" if own else "za",
                  **{k: o[k] for k in ("name_it", "name_la") if o.get(k)}, color=o.get("color"), material=o.get("material"), parent=o.get("parent"),
                  system=system, tissue=tissue, region="Pelvi", body="female")


# ------------------------------------------------------------------ hair

def pubic_hair():
    """Tufted coat over the mons and the front of the labia majora, with the
    flat upper border usual in women."""
    surfs = [Surf(*skin()[0]), Surf(*around())]
    rng = np.random.default_rng(42)
    tufts = []
    for z in np.arange(802, 866, 2.45):
        width = 6 + .5 * (z - 802)
        for x in np.arange(-width, width, 2.35):
            a, h = x + rng.uniform(-1,1), z + rng.uniform(-1,1)
            hits = [t.b.ray_cast(pc.Vector((a,-140,h)), pc.Vector((0,1,0)))[0] for t in surfs]
            y = min([q[1] for q in hits if q is not None] or [0])
            if y > -48 or rng.random() < .32 * step01(h,859,866):
                continue
            root = np.array([a,y,h])
            dx = rng.uniform(-1.6,1.6)
            path = root + [[0,0,.2],[dx,-1.2,-1],[dx+.6,-1.6,-2.5],[dx-.3,-1.1,-4]]
            tufts.append(tube(path, [.48,.72,.44,.07], 6, 1, flat=.65))
    return join(*tufts)


def add_hair():
    P.add("Pubic hairs", pubic_hair, "Pubic hairs",
          "Peli che dalla pubertà coprono il monte di Venere e la faccia esterna delle grandi labbra. Nella donna il margine superiore è "
          "di solito orizzontale.", source="za", body="female")


SECTIONS = [add_skin, add_vestibule, add_urethra, add_clitoris, add_perineum, add_branches, add_hair]


if __name__ == "__main__":
    for section in SECTIONS:
        section()
    for wait in range(150):     # another script may be reading the last export
        try:
            P.write()
        except OSError as e:
            print("waiting:", e, flush=True)
            time.sleep(2)
    sys.exit(1)

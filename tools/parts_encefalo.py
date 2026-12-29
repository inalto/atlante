"""Central nervous system and meninges missing from Z-Anatomy.

    blender -b --factory-startup --python tools/parts_encefalo.py -- [--only WORD]

The brain of Z-Anatomy has a hollow cortex (a ribbon with nothing behind it)
and lacks the insula, the front of the cingulate gyrus and the polar plane.
The missing cortex is modelled as a ribbon on the rim of the hole, then the
white matter is the space the ribbon encloses minus nuclei and ventricles, so
everything fits by construction. The deep nuclei of Z-Anatomy are those of
BodyParts3D (similarity of scale 0.971, residual 0.03 mm), so its other deep
pieces drop in without fitting.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bpy  # noqa: E402
import openvdb as vdb  # noqa: E402
from parts_common import *  # noqa: E402,F403
from parts_common import _bm, _np  # noqa: E402

P = Parts("encefalo", "parts_encefalo.py")
R = P.R
wanted = lambda *names: not P.only or any(w.lower() in n.lower() for w in P.only for n in names)  # noqa: E731


# ------------------------------------------------------------------ voxel tools

def cap(v, f):
    """Consistent normals and every boundary loop fanned to its centre."""
    bm = _bm(v, f)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    v, f = _np(bm)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, i, c = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    nxt = {}
    for p, q in e[c[i.ravel()] == 1]:
        nxt.setdefault(q, []).append(p)
    pts, add = [], []
    while nxt:
        s = next(iter(nxt))
        loop = [s]
        while loop[-1] in nxt:
            o = nxt[loop[-1]]
            n = o.pop()
            if not o:
                del nxt[loop[-1]]
            if n == s:
                break
            loop.append(n)
        if len(loop) >= 3:
            k = len(v) + len(pts)
            pts.append(v[loop].mean(0))
            add += [[loop[j], loop[(j + 1) % len(loop)], k] for j in range(len(loop))]
    if pts:
        v, f = np.vstack([v, pts]), np.vstack([f, add])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def closed(v, f):
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    c = np.unique(e, axis=0, return_counts=True)[1]
    return (v, f) if (c != 1).all() and volume(v, f) > 0 else cap(v, f)


class Grid:
    """Signed distances on a regular box, exact within `band` mm of the surface."""

    def __init__(self, lo, hi, h, band=4.0):
        self.lo, self.h, self.band = np.array(lo, float), h, band
        self.n = np.ceil((np.array(hi, float) - self.lo) / h).astype(int) + 1

    def sd(self, v, f):
        v, f = closed(v, f)
        g = vdb.FloatGrid.createLevelSetFromPolygons((v - self.lo).astype(np.float32), triangles=f.astype(np.uint32),
                                                     transform=vdb.createLinearTransform(self.h), halfWidth=self.band / self.h)
        a = np.empty(self.n, np.float32)
        g.copyToArray(a)
        return a

    def at(self, a):
        """The array as a field (trilinear)."""
        n, flat = self.n, a.ravel()

        def f(p):
            x = np.clip((p - self.lo) / self.h, 0, n - 1.001)
            i = x.astype(int)
            t = (x - i).astype(np.float32)
            k = (i[:, 0] * n[1] + i[:, 1]) * n[2] + i[:, 2]
            sx, sy = n[1] * n[2], n[2]
            tx, ty, tz = t.T
            c = [flat[k + a * sx + b * sy] * (1 - tz) + flat[k + a * sx + b * sy + 1] * tz for a in (0, 1) for b in (0, 1)]
            return (c[0] * (1 - ty) + c[1] * ty) * (1 - tx) + (c[2] * (1 - ty) + c[3] * ty) * tx
        return f


def soft_iso(field, lo, hi, step, rounds=1, tidy=3):
    """Isosurface after a light blur: rounds the edges left by cutting one
    field with another and drops slivers thinner than the step."""
    g = Grid(lo, hi, step)
    ax = [g.lo[k] + step * np.arange(g.n[k]) for k in range(3)]
    p = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
    a = np.concatenate([np.clip(field(c), -4, 4) for c in np.array_split(p, max(1, len(p) // 400000))]).astype(np.float32).reshape(g.n)
    return isosurface(g.at(blur(a, rounds)), g.lo, g.lo + step * (g.n - 1) - 1e-3, step, tidy)


def largest(v, f, keep=1):
    p = pieces(v, f)[:keep]
    return p[0] if len(p) == 1 else join(*p)


def decimate(v, f, faces):
    """Collapses edges down to about `faces` triangles."""
    if len(f) <= faces:
        return v, f
    me = bpy.data.meshes.new("d")
    me.from_pydata(v.tolist(), [], f.tolist())
    ob = bpy.data.objects.new("d", me)
    bpy.context.scene.collection.objects.link(ob)
    m = ob.modifiers.new("d", "DECIMATE")
    m.ratio = faces / len(f)
    m.use_collapse_triangulate = True
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    w = np.empty(len(ev.vertices) * 3)
    ev.vertices.foreach_get("co", w)
    ev.calc_loop_triangles()
    g = np.empty(len(ev.loop_triangles) * 3, int)
    ev.loop_triangles.foreach_get("vertices", g)
    bpy.data.objects.remove(ob)
    return weld(w.reshape(-1, 3), g.reshape(-1, 3))


def blur(a, rounds=1):
    for _ in range(rounds):
        for k in range(3):
            b = np.moveaxis(a, k, 0)
            c = b.copy()
            c[1:-1] = (b[:-2] + 2 * b[1:-1] + b[2:]) / 4
            a = np.moveaxis(c, 0, k)
    return a


def grow(m, ok, rounds=2000):
    """Voxels of `ok` joined to the seed `m` (6-neighbourhood)."""
    m = m & ok
    n = m.sum()
    for i in range(rounds):
        for k in range(3):
            b, o = np.moveaxis(m, k, 0), np.moveaxis(ok, k, 0)
            for s in range(1, len(b)):  # running sweeps: whole columns in one pass
                b[s] |= b[s - 1] & o[s]
            for s in range(len(b) - 2, -1, -1):
                b[s] |= b[s + 1] & o[s]
        q = m.sum()
        if q == n:
            break
        n = q
    return m


def slab(g, back, front=(0, 0, 0)):
    """Solid between a point grid (rows, cols, 3) moved by `front` and by `back`."""
    r, c = g.shape[:2]
    p = g.reshape(-1, 3)
    f = grid_faces(r, c)
    k = len(p)
    rim = np.concatenate([np.arange(c), np.arange(1, r) * c + c - 1, (r - 1) * c + np.arange(c - 2, -1, -1), np.arange(r - 2, 0, -1) * c])
    nx = np.roll(rim, -1)
    side = np.concatenate([np.stack([nx, rim, rim + k], 1), np.stack([nx, rim + k, nx + k], 1)])
    v, f = np.vstack([p + front, p + back]), np.vstack([f, f[:, ::-1] + k, side])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def poly2(points):
    """Signed distance to a polygon of the plane (negative inside)."""
    q = np.array(points, float)
    a, b = q, np.roll(q, -1, 0)

    def f(x, y):
        p = np.stack([np.ravel(x), np.ravel(y)], 1)
        best, ins = np.full(len(p), 1e9), np.zeros(len(p), bool)
        for s, e in zip(a, b):
            d = e - s
            t = np.clip((p - s) @ d / (d @ d), 0, 1)
            best = np.minimum(best, np.linalg.norm(p - s - t[:, None] * d, axis=1))
            x_ = (s[1] > p[:, 1]) != (e[1] > p[:, 1])
            with np.errstate(divide="ignore", invalid="ignore"):
                ins ^= x_ & (p[:, 0] < (e[0] - s[0]) * (p[:, 1] - s[1]) / (e[1] - s[1]) + s[0])
        return np.where(ins, -best, best).reshape(np.shape(x))
    return f


def loft(rows, nu, nv):
    """Smooth surface through control rows of points -> (nu, nv, 3)."""
    a = np.array([spline(r, nv) for r in rows])
    return np.stack([spline(a[:, j], nu) for j in range(nv)], 1)


# ------------------------------------------------------------------ brain

CORTEX_IN = (" lobe", "Insula", "Interlo", "lobe")
G = Grid((-1.5, -86, 1545), (74, 102, 1704), 0.7)  # left half; the right one is its mirror image


def is_brain(o):
    return o["kind"] == "mesh" and "Brain" in o["collections"] and not o["name"].endswith(".r")


def cortical(o):
    c = o["collections"]
    return is_brain(o) and "Cerebrum" in c and "Diencephalon" not in c and any(
        k in c for k in ("Frontal lobe", "Parietal lobe", "Temporal lobe", "Occipital lobe", "Insula", "Interlobular sulci", "Limbic lobe")) \
        and "Hippocampus" not in o["name"]


SD = {}


def sd(name):
    if name not in SD:
        SD[name] = G.sd(*R.mesh(name))
    return SD[name]


def union_sd(names):
    a = np.full(G.n, G.band, np.float32)
    for n in names:
        np.minimum(a, sd(n), out=a)
    return a


OTHER = ["Medulla oblongata.l", "Pons.l", "Midbrain.l", "Base of peduncle.l", "Fourth ventricle", "Aqueduct of midbrain"]
CTX = [n for n, o in R.by.items() if cortical(o)]
CEREBELLUM = [n for n, o in R.by.items() if is_brain(o) and "Cerebellum" in o["collections"]]
DEEP = [n for n, o in R.by.items() if is_brain(o) and n not in CTX and n not in CEREBELLUM]


def surface_ribbon(pial, back, region, tissue, thick=2.7, step=0.6, gap=0.12, box=None):
    """Cortex `thick` deep behind the pial surface (a point grid), inside
    `region` (another solid) and outside `tissue` (distance array)."""
    d = G.at(G.sd(*slab(extend(pial, 5), back)))
    r = G.at(G.sd(*region))
    u = G.at(tissue)
    p = pial.reshape(-1, 3)
    lo, hi = box or (p.min(0) - 4, p.max(0) + 4)
    return largest(*soft_iso(lambda x: np.maximum(np.maximum(np.maximum(d(x), -d(x) - thick), r(x)), gap - u(x)), lo, hi, step, 2))


def extend(g, mm):
    """Point grid continued straight past its four sides, `mm` in all."""
    for _ in range(2):
        t0, t1 = unit(g[0] - g[2]), unit(g[-1] - g[-3])
        g = np.concatenate([g[:1] + t0 * mm, g[:1] + t0 * mm / 2, g, g[-1:] + t1 * mm / 2, g[-1:] + t1 * mm])
        g = g.transpose(1, 0, 2)
    return g


NEW = {}  # own cortex, needed again by the white matter


def cingulate_field():
    """Medial surface of the hemisphere in front of and below the genu."""
    y, z = np.meshgrid(np.arange(-72, -16, .8), np.arange(1610, 1666, .8), indexing="ij")
    cc = R.surf("Corpus callosum")
    d = np.array([cc.near((1.5, a, b)) for a, b in zip(y.ravel(), z.ravel())], dtype=object)
    d = np.array([q[2] for q in d], float).reshape(y.shape)
    ang = np.arctan2(z - 1636, -(y + 34))
    ds = 12.6 + 1.0 * np.sin(ang * 4 + .6)
    x = 1.5 + 6.5 * np.exp(-(d / 1.9) ** 2) + 6.2 * np.exp(-((d - ds) / 1.5) ** 2) + 3.0 * np.exp(-((d - 19.5 - 1.5 * np.sin(ang * 3)) / 1.6) ** 2)
    x += .45 * np.sin(ang * 9 + d * .35) + .35 * np.sin(y * .9 + 1.3 * np.sin(z * .4)) * np.sin(z * .55)
    return np.stack([np.maximum(x, .9), y, z], -1)


def make_cortex():
    if NEW:
        return NEW
    U = union_sd(CTX + ["Corpus callosum", "Septum pellucidum", "Hypothalamus", "Septal nuclei", "Optic chiasm.l", "Anterior commissure"])
    ci = cingulate_field()
    yz = lambda poly: slab_yz(poly, -3, 14)  # noqa: E731
    NEW["cingulate"] = surface_ribbon(ci, (30, 0, 0), yz([(-29, 1662), (-70, 1662), (-71, 1626), (-52, 1621.5), (-37.5, 1624), (-37.5, 1630), (-29, 1640)]), U)
    # Under the rostrum, on the medial wall: clear of the ventricle and the striatum behind it.
    V = np.minimum(U, union_sd(["Caudate nucleus.l", "Lateral ventricle.l"]) - .25)
    NEW["subcallosal"] = surface_ribbon(ci, (30, 0, 0), slab_yz([(-37.3, 1630), (-37.3, 1623), (-37, 1620), (-21.5, 1618), (-21.5, 1627)], -3, 6.4), V)
    ys = [-38, -34, -30, -25, -20, -15, -10, 0, 10, 18, 26]
    px = [35.2, 35.3, 35.6, 36, 36.8, 39.6, 41, 40.9, 39, 36.2, 33.5]
    y, z = np.meshgrid(np.arange(-38, 26.1, .8), np.arange(1614, 1652, .8), indexing="ij")
    x = np.interp(y, *spline(np.c_[ys, px, 0 * np.array(px)], 80)[:, :2].T)
    x += 1.3 * (1 - ((z - 1631) / 12) ** 2)
    # Short gyri fan out from the limen, two long ones run up and back.
    ry, rz = y + 19, z - 1615
    r, th = np.hypot(ry, rz), np.degrees(np.arctan2(rz, ry))
    bump = np.full(y.shape, .5)
    for a, depth, w in ((112, 1.7, 1.25), (91, 1.8, 1.25), (69, 2.7, 1.5), (44, 1.7, 1.3)):
        off = r * np.radians(th - a - 3 * np.sin(r / 6 + a))
        bump -= depth * np.exp(-(off / w) ** 2) * np.clip((r - 4) / 8, 0, 1)
    x += bump
    ins = np.stack([x, y, z], -1)
    region = slab_yz([(-33, 1637.5), (-27, 1640), (-19, 1638), (-9, 1637), (-2, 1642), (12, 1641.5), (20, 1639), (21, 1634.5), (12, 1625.3), (0, 1620.8), (-10, 1618.8), (-16, 1618), (-21, 1619.5), (-25, 1622), (-30, 1626), (-33.5, 1630)], 20, 60)
    NEW["insula"] = surface_ribbon(ins, (-22, 0, 0), region, U)
    tab = [(-37, (31, 1601), (36, 1605), (38.5, 1607), (42, 1609)), (-34, (31, 1604), (36, 1608), (40, 1611), (44.5, 1614.5)),
           (-30, (30, 1606), (36, 1610.5), (42, 1615.5), (47, 1619.5)), (-25, (29, 1606.5), (36, 1613), (42.5, 1618.5), (50, 1623.5)),
           (-20, (28, 1608.5), (34, 1615), (42, 1620.5), (54, 1627)), (-15, (34, 1614.5), (40, 1619), (47, 1623), (56, 1628)),
           (-10, (37, 1617), (42, 1620.2), (48, 1625), (58, 1629)), (-5, (37.5, 1617.8), (42.5, 1621.5), (47, 1626), (56, 1631)),
           (0, (38, 1619), (43, 1623), (46.5, 1627), (54, 1632)), (6, (38, 1621), (42, 1624.5), (44, 1627), (50, 1632)),
           (12, (36.5, 1624), (40.5, 1627.5), (42.5, 1629.5), (47, 1633.5)), (18, (34, 1629), (38.5, 1631.5), (41, 1633), (46, 1637)),
           (24, (32, 1634), (36, 1636), (39, 1637), (44, 1641))]
    pl = loft([[(q[0], t[0], q[1]) for q in t[1:]] for t in tab], 70, 34)
    s = np.linspace(0, 1, 34)[None, :]
    pl[..., 2] += .9 * np.cos(pl[..., 1] * .62 + 5 * s) * np.sin(np.pi * s) - .2
    U2 = np.minimum(U, G.sd(*NEW["insula"]))
    NEW["planum"] = surface_ribbon(pl, (5, 0, -20), slab(pl[2:-3], (2.5, 0, -10), (-2, 0, 8)), U2)
    return NEW


def slab_yz(poly, x0, x1):
    """Prism along X over a polygon of the sagittal plane."""
    q = np.array(poly, float)
    n = len(q)
    c = q.mean(0)
    v = np.concatenate([np.c_[np.full(n, x), q] for x in (x0, x1)] + [[[x0, *c], [x1, *c]]])
    i = np.arange(n)
    j = (i + 1) % n
    f = np.concatenate([np.stack([i, j, j + n], 1), np.stack([i, j + n, i + n], 1), np.stack([j, i, np.full(n, 2 * n)], 1),
                        np.stack([i + n, j + n, np.full(n, 2 * n + 1)], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


WM = {}


def white_matter():
    """Space enclosed by the cortex, without nuclei, ventricles and commissures."""
    if WM:
        return WM["mesh"]
    new = make_cortex()
    tissue = union_sd(CTX + DEEP)
    for m in new.values():
        np.minimum(tissue, G.sd(*m), out=tissue)
    np.minimum(tissue, G.sd(*claustrum()), out=tissue)
    np.minimum(tissue, G.sd(*subthalamic()), out=tissue)
    # Two floods, from the core of the white matter and from outside, let into
    # ever narrower gaps: they meet at the bottlenecks (fissures, foramina).
    c = tissue[::2, ::2, ::2]
    out = np.zeros(c.shape, bool)
    out[:, 0], out[:, -1], out[:, :, 0], out[:, :, -1], out[-1], out[:3] = (True,) * 6
    ins = np.zeros(c.shape, bool)
    for seeds, m in ((INSIDE, ins), (OUTSIDE, out)):
        for q in seeds:
            i = np.round((np.array(q) - G.lo) / (2 * G.h)).astype(int)
            m[tuple(slice(k - 1, k + 2) for k in i)] = True
    for t in (3.7, 3.2, 2.7, 2.3, 1.9, 1.6, 1.3, 1.0, .7, .4, .15):
        ins = grow(ins, ((c > t) & ~out) | ins)
        out = grow(out, ((c > t) & ~ins) | out)
    o = np.repeat(np.repeat(np.repeat(blur(np.where(out, 1, np.where(ins, 0, .5)).astype(np.float32), 1), 2, 0), 2, 1), 2, 2)
    o = blur(o[:G.n[0], :G.n[1], :G.n[2]], 3)
    WM["tissue"], WM["out"] = tissue, o
    f = np.maximum(.2 - tissue, (o - .45) * 5)
    WM["field"] = blur(np.clip(f, -4, 4), 3)
    v, f = isosurface(G.at(WM["field"]), (.3, -80, 1575), (70, 98, 1700), .8, tidy=6)
    WM["mesh"] = decimate(*largest(v, f), 100000)
    return WM["mesh"]


INSIDE = [(27, -45, 1648), (28, -20, 1655), (30, 5, 1655), (28, 30, 1650), (27, 55, 1640), (27, 65, 1625), (45, -12, 1612), (43, 10, 1612), (38, 35, 1612)]
OUTSIDE = [(48, -8, 1630), (44, 0, 1631), (43, -20, 1630), (19, 14, 1604), (20, 24, 1604), (4, 0, 1649.5), (4, 20, 1648), (5, -20, 1608), (20, -30, 1604)]


# ------------------------------------------------------------------ deep nuclei

DEEPER = {}


def once(fn):
    """Remembers the mesh: several parts need each other's shape."""
    def g():
        if fn.__name__ not in DEEPER:
            DEEPER[fn.__name__] = fn()
        return DEEPER[fn.__name__]
    g.__name__ = fn.__name__
    return g


@once
def claustrum():
    """Thin plate 1-2 mm off the lateral face of the putamen, under the insula."""
    pu, ins = G.at(sd("Putamen.l")), G.at(G.sd(*make_cortex()["insula"]))
    reg = G.at(G.sd(*slab_yz([(-26, 1637), (-18, 1640), (0, 1641), (6, 1639), (8.5, 1632), (5, 1625), (-4, 1620), (-17, 1619.5), (-25, 1625)], 27, 44)))
    f = lambda p: np.maximum(np.maximum(np.abs(pu(p) - 1.75) - np.where(reg(p) < 0, .62 * np.sqrt(np.clip(-reg(p) / 1.6, 0, 1)), -reg(p)), .5 - ins(p)), 27 - p[:, 0])  # noqa: E731
    return largest(*isosurface(f, (26, -30, 1615), (42, 18, 1645), .42, tidy=5))


@once
def substantia_nigra():
    """Curved plate on the inner face of the base of peduncle."""
    oval = sd_ellipsoid((9, 2.2, 1610), (10, 8.4, 8.4))
    ped, mid, red = G.at(sd("Base of peduncle.l")), G.at(sd("Midbrain.l")), G.at(sd("Red nucleus.l"))

    def f(p):
        a = np.maximum(np.abs(ped(p) - 1.55) - 1.25, .35 - red(p))
        a = np.maximum(a, np.maximum(1603 - p[:, 2], p[:, 2] - 1616.6))
        return np.maximum(np.maximum(np.maximum(a, mid(p) + .35), np.maximum(4.9 - p[:, 0], p[:, 1] - 8.5)), oval(p))
    return largest(*soft_iso(f, (1, -13, 1599), (22, 13, 1620), .45, 2))


@once
def subthalamic():
    u = np.minimum(union_sd(["Thalamus.l", "Lentiform nucleus.l", "Base of peduncle.l", "Midbrain.l", "Hypothalamus"]), 4)
    u = G.at(u)
    long = unit(np.array([.45, .78, .3]))
    flat = unit(np.cross(long, np.cross((-.45, 0, 1.), long)))
    e = sd_ellipsoid((9.6, -5.2, 1620.4), (6.2, 4.2, 3.0), (long, np.cross(flat, long), flat))
    return largest(*soft_iso(lambda p: np.maximum(e(p), .2 - u(p)), (2, -14, 1612), (20, 6, 1627), .4, 1))


_ACC = sd_ellipsoid((11.5, -24, 1619.5), (7.5, 6.5, 5.6), ((.96, .1, -.25), (-.1, 1, 0), (.25, 0, .96)))


ACC = blend(1.5, _ACC, lambda p: np.maximum(p[:, 2] - 1623.4, np.abs(p[:, 1] + 21.5) - 9.5))


@once
def accumbens():
    st = halved("Caudate nucleus.l", "Lateral ventricle.l")
    return largest(*soft_iso(lambda p: np.maximum(ACC(p), st(p)), (1, -35, 1608), (26, -12, 1630), .5, 1))


def halved(a, b):
    """`a` without its half of the overlap with `b`: the Z-Anatomy caudate and
    ventricle share 2.3 ml, so the wall runs midway between the two surfaces."""
    u, w = G.at(sd(a)), G.at(sd(b))
    return lambda p: np.maximum(u(p), (u(p) - w(p)) / 2 + .06)


def without(name, field, step=.7, gap=.15, solid=None):
    """The Z-Anatomy object (or the field `solid` in its place) minus a field."""
    s = solid or G.at(sd(name))
    v, _ = R.mesh(name)
    return largest(*isosurface(lambda p: np.maximum(s(p), gap - field(p)), v.min(0) - 2, v.max(0) + 2, step, tidy=2))


# ------------------------------------------------------------------ cerebellum and its peduncles

C = Grid((-1.5, 2, 1552), (56, 88, 1622), 0.7, band=9)
LOBULES = [n for n in CEREBELLUM if "eduncle" not in n]


def mcp_pons(p):
    """Part of the pons behind the trigeminal root (negative inside)."""
    a, b = (p - (17.6, 13.2, 0)) @ np.array([.55, .835, 0]), p[:, 0] - 12.3
    h = np.clip(.5 + .5 * (b - a) / 3, 0, 1)
    return -(b * (1 - h) + a * h - 3 * h * (1 - h))


@once
def middle_peduncle():
    po = G.at(sd("Pons.l"))
    arm = sd_tube([(16.5, 17, 1586.5), (19.5, 22, 1585.5), (22.5, 27.5, 1584), (25.5, 33.5, 1583), (27, 38, 1583)], [6, 5.6, 5, 4.6, 3.4])
    flat = lambda p: arm(p * [1, 1, 1.15] - [0, 0, .15 * 1585])  # noqa: E731
    u = G.at(union_sd(LOBULES + ["Superior cerebellar peduncle.l", "Peduncle of flocculus.l", "Fourth ventricle"]))
    keep = lambda p: np.maximum(np.maximum(po(p), mcp_pons(p)), 12.3 - p[:, 0])  # noqa: E731
    whole = blend(3.5, keep, flat)
    f = lambda p: np.maximum(np.maximum(whole(p), np.minimum(mcp_pons(p), 1)), .2 - u(p))  # noqa: E731
    return largest(*soft_iso(f, (10, 8, 1568), (34, 46, 1602), .6, 2))


@once
def inferior_peduncle():
    u = G.at(np.minimum(union_sd(LOBULES + ["Superior cerebellar peduncle.l", "Peduncle of flocculus.l", "Fourth ventricle", "Olive.l"]), G.sd(*middle_peduncle())))
    t = sd_tube([(5.6, 25.6, 1557), (7, 25.4, 1562), (9.3, 24.2, 1567), (11.6, 23.2, 1571.6), (13.6, 23.4, 1576), (15.4, 26.4, 1580), (17, 31, 1582.5), (18, 35, 1583.5)],
                [.7, 1.6, 2.2, 2.5, 2.7, 2.6, 2.4, 1.6])
    return largest(*soft_iso(lambda p: np.maximum(t(p), .2 - u(p)), (2, 18, 1552), (24, 40, 1590), .5, 1))


@once
def dentate():
    """Folded bag, open in front towards the superior peduncle."""
    c = np.array([18.4, 42.2, 1581.9])
    A = unit(np.array([[.35, .92, .12], [.92, -.36, .12], [-.15, -.07, 1]]))
    r = np.array([8.8, 5.6, 4.1])
    e = sd_ellipsoid(c, r, A)
    u = G.at(np.minimum(union_sd(LOBULES), sd("Superior cerebellar peduncle.l")))

    def f(p):
        q = (p - c) @ A.T
        w = q / r
        ph = np.arctan2(w[:, 2], w[:, 1])
        fold = .75 * np.cos(8 * ph + .8 * np.sin(q[:, 0] * .5)) * np.clip(1.2 - np.abs(w[:, 0]), 0, 1) + .2 * np.cos(q[:, 0] * 1.6)
        wall = np.abs(e(p) + .8 + fold) - .6
        hilum = np.linalg.norm((p - (c - A[0] * 9.5)) * [1, 1, 1.2], axis=1) - 4.6
        return np.maximum(np.maximum(wall, -hilum), .2 - u(p))
    return largest(*soft_iso(f, c - 13, c + 13, .36, 1, 3))


@once
def cerebellar_white():
    """Core between the lobules and a leafy branch inside each of them."""
    los = [C.sd(*R.mesh(n)) for n in LOBULES]
    a = np.stack(los)
    a.partition(1, axis=0)
    m1, m2 = a[0], a[1]
    ped = [C.sd(*R.mesh(n)) for n in ("Superior cerebellar peduncle.l", "Peduncle of flocculus.l", "Pons.l", "Medulla oblongata.l", "Midbrain.l", "Fourth ventricle")]
    ped += [C.sd(*m) for m in (middle_peduncle(), inferior_peduncle())]
    ped = np.minimum.reduce(ped)
    t = np.minimum(m1, ped)
    out = np.zeros(t.shape, bool)
    out[:, 0], out[:, -1], out[:, :, 0], out[:, :, -1], out[-1] = (True,) * 5
    ins = np.zeros(t.shape, bool)
    for q in ((8, 31, 1570), (9, 29, 1564), (3, 27, 1580), (3, 31, 1567), (2, 25, 1574), (3, 32, 1588.5)):
        i = np.round((np.array(q) - C.lo) / C.h).astype(int)
        out[tuple(slice(k - 1, k + 2) for k in i)] = True
    for q in ((20, 40, 1585), (13, 46, 1583), (28, 42, 1583), (2, 40, 1586), (7, 43, 1584)):
        i = np.round((np.array(q) - C.lo) / C.h).astype(int)
        ins[tuple(slice(k - 1, k + 2) for k in i)] = True
    ins &= t > .2
    for h in (3, 2.3, 1.7, 1.2, .8, .5, .2):
        ins = grow(ins, ((t > h) & ~out) | ins)
        out = grow(out, ((t > h) & ~ins) | out)
    core = blur(np.where(ins, -1, 1).astype(np.float32), 2) * 1.2
    core = np.maximum(core, .2 - ped)
    gx, gy, gz = np.meshgrid(*[C.lo[k] + C.h * np.arange(C.n[k]) for k in range(3)], indexing="ij")
    # Clefts beside the fourth ventricle and in front of the culmen are cisterns.
    core[(m1 > 0) & (((gx < 13) & (gy < 39) & (gz < 1579)) | ((gy < 25) & (gz > 1588)) | (gy < 19))] = 1.5
    near = blur(ins.astype(np.float32), 0)
    # Reach of the core: distance by repeated growth of its mask (voxel steps).
    d, m = np.full(t.shape, 9.0, np.float32), ins.copy()
    for k in range(9):
        d[m & (d > 8.9)] = k * C.h
        b = m.copy()
        for x in range(3):
            q, w = np.moveaxis(b, x, 0), np.moveaxis(m, x, 0)
            q[1:] |= w[:-1]
            q[:-1] |= w[1:]
        m = b
    del near
    x, y, z = np.meshgrid(*[C.lo[k] + C.h * np.arange(C.n[k]) for k in range(3)], indexing="ij")
    r = np.hypot(y - 40, z - 1584) + .25 * np.abs(x)
    leaf = m1 + 3.5 + 1.2 * np.cos(2 * np.pi * r / 4.4)
    stem = np.maximum(d - 8, np.maximum(1.3 - m2, m1 + .2))
    solid = np.minimum(t, core)
    far = grow(out, solid > .4)
    edge = blur(far.astype(np.float32), 6)
    stem = np.maximum(stem, (edge - .02) * 20)
    f = np.minimum(core, blur(np.minimum(leaf, stem), 1))
    f = np.maximum(f, .25 - C.sd(*dentate()))
    s = C.at(blur(np.clip(f, -3, 3), 1))
    v, f = isosurface(lambda p: s(p * [1, 1, 1] * np.where(p[:, :1] < 0, [[-1, 1, 1]], 1)), (-52, 6, 1556), (52, 84, 1616), .6, tidy=6)
    return decimate(*largest(v, f), 100000)


def bp(fj):
    """BodyParts3D brain piece in the Z-Anatomy frame."""
    if "fit" not in DEEPER:
        fit, res = register([(bp3d("FJ1754")[0], R.surf("Caudate nucleus.l")), (bp3d("FJ1759")[0], R.surf("Hippocampus.l"))], rotate=False)
        print("BodyParts3D brain: scale %.4f, shift %s, residual %s mm" % (fit.s, fit.t.round(1), res))
        assert res[0] < .3
        DEEPER["fit"] = fit
    v, f = bp3d(fj)
    return DEEPER["fit"](v), f


# ------------------------------------------------------------------ olfactory bulb and tract

def olfactory():
    """The tube and the striae of 'Olfactory nerve (I)' rebuilt with a real
    bulb; the filaments stay as the nerve."""
    p = pieces(*R.mesh("Olfactory nerve (I).l"), 4)
    long = max(p, key=lambda m: np.ptp(m[0][:, 1]))
    stri = max(p, key=lambda m: np.ptp(m[0][:, 0]))
    fila = [m for m in p if m is not long and m is not stri]
    v = long[0]
    ys = np.linspace(v[:, 1].min() + 1, v[:, 1].max() - 1, 12)
    path = np.array([v[np.abs(v[:, 1] - y) < 3.2].mean(0) for y in ys])
    k = path[:, 1] < -55.5
    q = path[k] + [.3, 0, .25]
    bulb = sd_tube(np.vstack([q, path[~k][:1]]), np.r_[np.interp(np.linspace(0, 1, k.sum()), [0, .35, .8, 1], [1.7, 2.35, 2.1, 1.35]), .8])
    f = lambda x: bulb(np.c_[x[:, :2], (x[:, 2] - q[:, 2].mean()) * 1.35 + q[:, 2].mean()])  # noqa: E731
    b = isosurface(f, q.min(0) - 5, path[~k][0] + 5, .4, tidy=3)
    t = path[~k]
    w = stri[0][stri[0][:, 0] < stri[0][:, 0].min() + 2].mean(0), stri[0][stri[0][:, 0] > stri[0][:, 0].max() - 2].mean(0)
    trunk = np.vstack([q[-1], t])
    e = trunk[-1]
    way = unit(trunk[-1] - trunk[-2])
    pr = lambda r: dict(sides=12, flat=.75, up=(0, 0, 1), step=1.5)  # noqa: E731
    tr = tube(trunk, np.linspace(1.15, 1.4, len(trunk)), **pr(0))
    sides = [tube(np.array([e - way * 1.5, e + way * 1.2 + (x - e) * .12, e + way + (x - e) * .5, x]), [1.1, 1.0, .85, .55], **pr(0)) for x in w]
    return b, join(tr, *sides), join(*[closed(*m) for m in fila])


# ------------------------------------------------------------------ cranial dura

SKULL = ["Frontal bone", "Parietal bone.l", "Parietal bone.r", "Occipital bone", "Temporal bone.l", "Temporal bone.r", "Sphenoid bone", "Ethmoid bone"]


@once
def cranial_dura():
    """Lining of the cranial cavity, open at the foramen magnum."""
    d = Grid((-84, -96, 1536), (84, 112, 1716), 1.4, band=7)
    u = np.full(d.n, 7, np.float32)
    for n in SKULL:
        v, f = R.mesh(n)
        a = d.sd(v, f)
        np.minimum(u, a, out=u)
    out, ins = np.zeros(d.n, bool), np.zeros(d.n, bool)
    out[:, 0], out[:, -1], out[0], out[-1], out[:, :, 0], out[:, :, -1] = (True,) * 6
    for m, s in ((ins, [(0, 10, 1650), (25, 50, 1575), (-25, 50, 1575), (35, -15, 1595), (-35, -15, 1595), (0, -16, 1604), (0, -40, 1625)]),
                 (out, [(30, -55, 1590), (-30, -55, 1590), (0, -30, 1575), (45, 0, 1560), (-45, 0, 1560), (0, 28, 1550), (30, -10, 1565), (-30, -10, 1565)])):
        for q in s:
            i = np.round((np.array(q) - d.lo) / d.h).astype(int)
            m[tuple(slice(k - 1, k + 2) for k in i)] = True
    z = d.lo[2] + d.h * np.arange(d.n[2])
    out[:, :, z < 1553] = True
    ins &= ~out
    for t in (6, 5, 4.2, 3.5, 2.9, 2.4, 1.9, 1.5, 1.1, .8, .5):
        ins = grow(ins, ((u > t) & ~out) | ins)
        out = grow(out, ((u > t) & ~ins) | out)
    f = np.maximum(.75 - u, blur(np.where(ins, -1, 1).astype(np.float32), 4) * 3)
    v, f = isosurface(d.at(blur(f, 2)), d.lo + 1, d.lo + d.h * (d.n - 1) - 1, 1.8, tidy=4)
    v, f = decimate(*largest(v, f), 13000)
    v, f, _ = clip(v, f, v[:, 2] - 1556.5 + .22 * (v[:, 1] - 28) * -1)
    lab = pieces(v, f)[0]
    return sheet(*lab, .7)


def diaphragma():
    """Dural roof of the hypophysial fossa with the hole of the stalk."""
    n, m = 48, 9
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    rim = np.stack([8.2 * np.cos(a), -15.4 + 7.5 * np.sin(a)], 1)
    hole = np.stack([2.35 * np.cos(a), -14.9 + 1.95 * np.sin(a)], 1)
    t = np.linspace(0, 1, m)[:, None, None]
    xy = hole * (1 - t) + rim * t
    r2 = (xy[..., 0] / 8.2) ** 2 + ((xy[..., 1] + 15.4) / 7.5) ** 2
    v = np.concatenate([xy, (1602.1 + 2.7 * (1 - r2) + .5 * (xy[..., 0] / 8.2) ** 2)[..., None]], -1).reshape(-1, 3)
    return sheet(v, grid_faces(m, n, ring=True), .5)


def falx_cerebelli():
    """Midline septum on the internal occipital crest, sickle-shaped."""
    occ = R.surf("Occipital bone")
    pl = poly2([(70.5, 1588.2), (79, 1583), (79, 1578), (70, 1566), (58, 1558), (51.5, 1557.5), (52.5, 1560.5), (58.5, 1564.2), (63.5, 1569), (66.8, 1575), (68.3, 1581)])
    lo, hi = np.array([-2.4, 49, 1555]), np.array([2.4, 82, 1591])
    g = Grid((-14, 44, 1550), (14, 92, 1598), .7, band=3)
    b = g.at(g.sd(occ.v, occ.f))

    def f(p):
        d = pl(p[:, 1], p[:, 2])
        half = .45 + .5 * np.clip(1 - (b(p)) / 2.5, 0, 1)
        return np.maximum(np.maximum(d, np.abs(p[:, 0]) - half), .1 - b(p))
    v, f = isosurface(f, lo, hi, .42, tidy=4)
    return decimate(*largest(v, f), 3000)


# ------------------------------------------------------------------ spinal cord

DURA0 = max(pieces(*R.mesh("Spinal dura"), 4), key=lambda m: len(m[0]))
_v = DURA0[0]
_z = np.arange(1056, 1545, 4.0)
_lim = []
for _q in _z:
    _w = _v[np.abs(_v[:, 2] - _q) < 7]
    # Each ring is slanted: fit the slope away before measuring its depth.
    _y = _w[:, 1] - np.polyval(np.polyfit(_v[np.abs(_v[:, 2] - _q) < 16][:, 2] - _q, _v[np.abs(_v[:, 2] - _q) < 16][:, 1], 1), _w[:, 2] - _q)
    _lim.append((np.ptp(_w[:, 0]) / 2, np.ptp(_y) / 2, np.polyval(np.polyfit(_v[np.abs(_v[:, 2] - _q) < 16][:, 2] - _q, _v[np.abs(_v[:, 2] - _q) < 16][:, 1], 1), 0)))
_lim = np.array(_lim)
_ends = np.vstack([[.05, .05, _v[_v[:, 2].argmin(), 1]], _lim])
_zz = np.r_[1055, _z]
half0 = lambda z: (np.interp(z, _zz, _ends[:, 0]), np.interp(z, _zz, _ends[:, 1]))  # noqa: E731
axis_y = lambda z: np.interp(z, _zz, _ends[:, 2])  # noqa: E731

# Transverse and sagittal diameter by level (Frostell et al. 2016, pooled),
# with the segments at the height where their roots leave the cord.
CONUS = 1098.0
SIZE = np.array([(CONUS, .7, .7), (1102, 2.3, 2.2), (1108, 4.3, 4.0), (1117, 6.6, 5.7), (1128, 8.4, 6.9), (1145, 9.4, 7.5), (1165, 9.5, 7.5), (1188, 8.9, 6.9),
                 (1215, 8.4, 6.4), (1300, 8.4, 6.3), (1370, 8.9, 6.5), (1405, 9.6, 6.7), (1430, 10.8, 6.9), (1452, 12.4, 7.2), (1475, 13.3, 7.4),
                 (1500, 12.9, 7.6), (1515, 12.0, 7.9), (1530, 11.9, 8.6)])


def size(z):
    """Half width and half depth of the cord at height z."""
    a, b = np.interp(z, SIZE[:, 0], SIZE[:, 1]) / 2, np.interp(z, SIZE[:, 0], SIZE[:, 2]) / 2
    a0, b0 = half0(z)
    t = np.clip((z - 1528) / 15, 0, 1)  # the last stretch meets the medulla oblongata
    t = t * t * (3 - 2 * t)
    return a * (1 - t) + a0 * t, b * (1 - t) + b0 * t


def cord_map(v):
    """Moves a Z-Anatomy tract, drawn in a cord of constant section that ends
    at L2-L3, into a cord with real diameters that ends at L1-L2."""
    z = v[:, 2]
    k = np.clip((z - 1055) / 125, 0, 1)
    z1 = np.where(z < 1180, CONUS + 82 * k, z)
    a0, b0 = half0(z)
    a, b = size(z1)
    s = np.clip(np.stack([a / np.maximum(a0, .05), b / np.maximum(b0, .05)], 1), .3, 6)
    s[z < 1057] = np.minimum(s[z < 1057], 2)
    return np.stack([v[:, 0] * s[:, 0], axis_y(z1) + (v[:, 1] - axis_y(z)) * s[:, 1], z1], 1)


def tract(name):
    v, f = closed(*R.mesh(name))
    return cord_map(v), f


def spinal_cord():
    """Surface: rounded section, anterior median fissure, posterior sulci."""
    zs = np.r_[CONUS, CONUS + 1.2, np.arange(CONUS + 3.5, 1540, 5), 1541.5, 1544]
    s = np.linspace(-1, 1, 61)
    ang = np.pi * np.sign(s) * np.abs(s) ** 1.6 * .5  # dense at the fissure
    front = np.r_[ang, np.pi - ang[::-1][1:-1][::-1][::-1]]
    front = np.sort(np.mod(np.r_[ang, np.pi + ang[1:-1]], 2 * np.pi))
    rows = []
    for z in zs:
        a, b = size(z)
        c, d = np.sin(front), -np.cos(front)  # angle 0 = front
        x = a * np.sign(c) * np.abs(c) ** .9
        y = b * np.sign(d) * np.abs(d) ** .9
        k = min(a / 4, 1)
        y = y + np.where(d < 0, 2.0 * k * np.exp(-(x / (.22 * k + .02)) ** 2), 0)
        y = y - np.where(d > 0, .55 * k * np.exp(-(x / (.25 * k + .02)) ** 2) + .22 * k * np.exp(-((np.abs(x) - .52 * a) / .35) ** 2), 0)
        y = y + np.where(d < 0, .12 * k * np.exp(-((np.abs(x) - .5 * a) / .35) ** 2), 0)
        rows.append(np.stack([x, axis_y(z) + y, np.full(len(x), z)], 1))
    g = np.array(rows)
    n, m = g.shape[:2]
    v = np.vstack([g.reshape(-1, 3), [0, axis_y(CONUS), CONUS - .5], g[-1].mean(0)])
    j = np.arange(m)
    e = (n - 1) * m
    f = np.vstack([grid_faces(n, m, ring=True), np.stack([np.full(m, n * m), (j + 1) % m, j], 1), np.stack([np.full(m, n * m + 1), e + j, e + (j + 1) % m], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def cuneate():
    """The Z-Anatomy fasciculus plus its missing stretch down to T6."""
    v, f = closed(*R.mesh("Cuneate fasciculus"))
    half = pieces(v, f)[0]
    half = half if half[0][:, 0].mean() > 0 else pieces(v, f)[1]
    # Section near the lower end, chained from the cut triangles.
    z0, p, q = 1452.0, half[0], half[1]
    s = p[:, 2] - z0
    seg = []
    for t in q[(s[q].min(1) < 0) & (s[q].max(1) >= 0)]:
        e = [p[i] + s[i] / (s[i] - s[j]) * (p[j] - p[i]) for i, j in ((t[0], t[1]), (t[1], t[2]), (t[2], t[0])) if (s[i] < 0) != (s[j] < 0)]
        seg += e[:2]
    seg = np.unique(np.round(seg, 3), axis=0)[:, :2] - [0, axis_y(z0)]
    c = seg.mean(0)
    seg = seg[np.argsort(np.arctan2(*(seg - c).T[::-1]))]
    seg = resample(np.vstack([seg, seg[:1]]), 25)[:-1]
    inner = seg[:, 0].min()
    zs = np.linspace(1322, 1447, 30)
    a0, b0 = half0(z0)
    rows = []
    for z in zs:
        w = np.clip((z - 1316) / 110, 0, 1) ** .7
        a, b = half0(z)
        rel = seg - [0, c[1]]
        x = seg[:, 0] - (1 - w) * (seg[:, 0] - np.interp(seg[:, 1], [seg[:, 1].min(), seg[:, 1].max()], [inner, inner + .9])) * .85
        y = c[1] + rel[:, 1] * (.75 + .25 * w) + (1 - w) * .35
        rows.append(np.stack([x * a / a0, axis_y(z) + y * b / b0, np.full(len(x), z)], 1))
    g = np.array(rows)
    m = g.shape[1]
    ext = cap(g.reshape(-1, 3), grid_faces(len(zs), m, ring=True))
    one = join(half, ext)
    one = (cord_map(one[0]), one[1])
    return join(one, mirror(*one))


def accessory_nucleus():
    v, _ = R.mesh("Nucleus of accessory nerve.l")
    top = [v[np.abs(v[:, 2] - z) < 2.5].mean(0) for z in (1565, 1558, 1551, 1545)]
    zs = np.arange(1538, 1480, -8.0)
    low = cord_map(np.stack([np.full(len(zs), 3.35), axis_y(zs) - .9, zs], 1))
    return tube(np.vstack([top, low]), .42, sides=10, step=1.2)


# ------------------------------------------------------------------ spinal meninges

VERT = [n for n, o in R.by.items() if o["kind"] == "mesh" and (n.startswith(("Vertebra ", "Intervertebral disc", "Atlas (C1", "Axis (C2")) or n == "Sacrum")]
CAUDA = pieces(*R.mesh("Cauda equina"), 4)
_m = max(CAUDA, key=lambda m: np.ptp(m[0][:, 2]))[0]
_cz = np.arange(878, 1141, 6.0)
_cy = np.array([_m[np.abs(_m[:, 2] - z) < 7][:, 1].mean() for z in _cz])


def cauda_y(z):
    return np.interp(z, _cz, _cy)


@once
def sac_shape():
    """Centre and half axes of the dural sac by height, inside the canal."""
    bone = union(*[R.surf(n) for n in VERT])
    zs = np.arange(926, 1553, 4.0)
    y0 = np.where(zs > 1120, axis_y(zs), cauda_y(zs))
    front, back, side = [], [], []
    for z, y in zip(zs, y0):
        r = []
        for d in ((0, -1, 0), (0, 1, 0), (1, 0, 0)):
            h = bone.b.ray_cast(Vector((0, y, z)), Vector(d), 16)
            r.append(h[3] if h[0] is not None else 16.0)
        front.append(r[0])
        back.append(r[1])
        side.append(r[2])
    low = lambda a, w: np.array([min(a[max(0, i - w):i + w + 1]) for i in range(len(a))])  # noqa: E731
    front, back, side = low(front, 2), low(back, 2), low(side, 3)
    want = np.array([(926, .8, .8), (931, 2.2, 2.0), (940, 4.2, 3.4), (955, 5.8, 4.6), (975, 7.2, 5.6), (1000, 8.2, 6.4), (1060, 8.6, 7.0), (1130, 8.4, 6.8), (1180, 7.4, 6.2),
                     (1300, 7.0, 5.8), (1400, 7.6, 6.0), (1440, 9.0, 6.0), (1500, 9.2, 6.2), (1530, 9.4, 6.8), (1553, 12.5, 11.5)])
    a, b = np.interp(zs, want[:, 0], want[:, 1]), np.interp(zs, want[:, 0], want[:, 2])
    b = np.minimum(b, (front + back) / 2 - .6)
    a = np.minimum(a, side - .8)
    yc = np.clip(y0 + (back - front) / 2, y0 - front + b + .5, y0 + back - b - .5)
    # The filaments of the cauda equina run far forward behind L5: hold them.
    yc = np.where(zs < 1090, np.minimum(yc, cauda_y(zs) + np.maximum(b - 1.6, 0)), yc)
    ker = np.ones(5) / 5
    sm = lambda x: np.convolve(np.pad(x, 2, mode="edge"), ker, "valid")  # noqa: E731
    lo = zs > 1535
    a, b, yc = sm(a), sm(b), sm(yc)
    yc = np.where(lo, yc + (28 - yc) * np.clip((zs - 1535) / 18, 0, 1), yc)
    ca, cb = size(np.clip(zs, CONUS, 1544))
    a = np.where(zs > CONUS, np.maximum(a, ca + .9), a)
    return zs, a, b, yc


def sac(z):
    zs, a, b, y = sac_shape()
    return np.interp(z, zs, a), np.interp(z, zs, b), np.interp(z, zs, y)


def exits():
    """Where the roots of each spinal nerve leave the canal: inner and outer point."""
    out = []
    for p, _ in pieces(*R.mesh("Anterior root of spinal nerve.l"), 4):
        i, j = p[:, 0] < p[:, 0].min() + 1.2, np.abs(p[:, 0] - min(p[:, 0].max(), 13.5)) < 1.6
        a, b = p[i].mean(0), p[p[:, 0] > p[:, 0].max() - 1.2].mean(0)
        # A root drawn with few points has none at the foramen: take it from its axis.
        out.append((a, p[j].mean(0) if j.any() else a + (b - a) * (13.5 - a[0]) / (b[0] - a[0])))
    for p, _ in CAUDA:
        i, j = p[:, 0] < p[:, 0].min() + 1.2, np.abs(p[:, 0] - 11.5) < 2.5
        if p[:, 0].mean() > 2 and np.ptp(p[:, 2]) < 60 and p[:, 0].min() < 6:
            if j.any():
                out.append((p[i].mean(0), p[j].mean(0)))
    return sorted(out, key=lambda e: -e[1][2])


# Ganglia below L2 (as tools/parts_nervi.py puts them) and the height at which
# the roots of L2-Co1 leave the cord.
LOW_G = np.array([[14.3, 24.3, 1068.2], [14, 20, 1037], [17, 27, 1010], [20.5, 34, 980.5], [13, 54, 946], [8.5, 67, 932], [8, 77.5, 911], [8, 82, 893], [5, 85, 880], [2.6, 85.6, 868]])
LOW_Z = np.array([1150, 1143, 1136, 1129, 1123, 1117.5, 1112.5, 1108, 1104, 1101.0])


def on_cord(z, back):
    """Point on the side of the cord, on the line of the front or back roots."""
    ca, cb = size(np.array([float(z)]))
    return np.array([.74 * ca[0], axis_y(np.array([float(z)]))[0] + (.62 if back else -.62) * cb[0], z])


def cauda():
    """One front and one back strand per side for L2-S5 and Co1: from the side of
    the cord down in the sac round the filum, then out to the ganglion."""
    ex, out = exits()[20:], []
    for k, (g, z0) in enumerate(zip(LOW_G, LOW_Z)):
        w = .84 - .66 * k / 9                       # the upper roots lie to the side, the last ones near the middle
        for back in (0, 1):
            h = (.52 if k % 2 else .24) * (1 if back else -1)
            low = max(g[2] + (20 if k < 5 else 30 if k == 5 else 0), 934 if k > 5 else 0)
            zs = np.linspace(z0 - 20, low, max(3, int((z0 - 20 - low) / 14) + 2)) if z0 - 20 > low + 8 else np.array([(z0 + low) / 2])
            a, b, y = sac(zs)
            c = np.stack([(a - .9) * w, y + (b - .9) * h, zs], 1)
            t = [on_cord(z0, back)]
            if k > 5:
                m = np.arange(926, g[2] + 5, -6.0)          # down the middle of the sacral canal
                u = np.linspace(.15, .8, len(m))
                t2 = np.stack([1.1 + (g[0] - 1.1) * u, np.interp(m, [888, 894, 900, 906, 912, 918, 924], [84.6, 84.5, 84.2, 83.3, 81, 77.5, 73]) + .5 * (back * 2 - 1), m], 1)
            else:
                q = ex[k][1]
                t2 = np.array([q + [0, .45 * (back * 2 - 1), 0]])
            line = np.vstack([t, c, t2, [g]])
            v, f_ = tube(line, np.interp(np.linspace(0, 1, len(line)), [0, .15, 1], [.42, .6, .68]) * (1 if k < 7 else .8), sides=8, step=3.5)
            out += [(v, f_), mirror(v, f_)]
    return join(*out)


SLOPE = {15: 1250, 16: 1226, 17: 1203, 18: 1181, 19: 1163}      # T9-L1: where the root starts on the cord


def spinal_roots(back):
    """The roots of the source down to T8; those of T9-L1 run down beside the
    cord to their foramen, because the cord is shorter than the spine."""
    ex, out = exits(), []
    for v, f in pieces(*R.mesh(("Posterior" if back else "Anterior") + " root of spinal nerve.l"), 4):
        if v[:, 2].mean() > 1245:
            out.append((v, f))
    for k, z0 in SLOPE.items():
        q = ex[k][1]
        d = back * 2 - 1
        m = q[2] + 7
        zs = np.linspace(z0 - 7, m, max(1, int((z0 - 7 - m) / 9)) + 1)
        ca, _ = size(zs)
        a, b, y = sac(zs)
        side = np.minimum(ca + .95, a - .85)
        c = np.stack([side, axis_y(zs) + d * .28 * b, zs], 1)
        g = {15: (12.3, 63.8, 1231.7), 16: (15.2, 58.4, 1200.1), 17: (12.8, 49.9, 1168.8), 18: (14.1, 38.4, 1132.3), 19: (11.6, 28.8, 1100.5)}[k]
        out.append(tube(np.vstack([[on_cord(z0, back)], c, [q * .55 + c[-1] * .45 - [0, 0, 1.0], g]]), .62 if back else .55, sides=8, step=2.5))
    return join(*out)


def spinal_dura():
    tubes = []
    for p, q in exits():
        if q[2] < 925:
            continue
        a, _, _ = sac(q[2])
        s = np.linspace(0, 1, 7)[:, None]
        l = p + (q - p) * s
        l = l[l[:, 0] > a - 2.4]
        if len(l) >= 2:
            tubes.append((l, np.linspace(2.3, 1.75, len(l))))

    def f(x):
        a, b, y = sac(x[:, 2])
        d = (np.hypot(x[:, 0] / a, (x[:, 1] - y) / b) - 1) * np.minimum(a, b)
        d = np.maximum(d, 926 - x[:, 2])
        u = np.stack([np.abs(x[:, 0]), x[:, 1], x[:, 2]], 1)
        for l, r in tubes:
            k = (np.abs(u[:, 2] - l[:, 2].mean()) < 12) & (u[:, 0] > l[0, 0] - 5)
            if k.any():
                d[k] = blend(1.6, lambda p, d=d[k]: d, sd_tube(l, r))(u[k])
        return d
    v, g = isosurface(f, (-20, 10, 922), (20, 84, 1556), .85, tidy=3)
    v, g = decimate(*largest(v, g), 15000)
    v, g, _ = clip(v, g, 1551.5 - v[:, 2])
    return sheet(*pieces(v, g)[0], .45)


def denticulate():
    """Strip on the side of the cord with a tooth between one root and the next."""
    zr = np.array([e[1][2] for e in exits()])
    zr = zr[zr > 1095]
    teeth = np.r_[1541, (zr[1:] + zr[:-1]) / 2]
    zs = np.arange(1104, 1543, .9)
    tri = np.zeros(len(zs))
    for i, t in enumerate(teeth):
        h = min(6.5, .42 * np.min(np.abs(np.delete(teeth, i) - t)))
        tri = np.maximum(tri, np.clip(1 - np.abs(zs - t) / h, 0, 1) ** 1.3)
    ca, _ = size(zs)
    y = axis_y(zs)
    a, b, yc = sac(zs)
    lim = a * np.sqrt(np.clip(1 - ((y - yc) / b) ** 2, .05, 1)) - .1
    x0, x1 = ca - .2, np.minimum(ca + .75, lim - .3)
    x1 = x1 + (np.maximum(lim, x1) - x1) * tri
    t = np.linspace(0, 1, 5)
    g = np.stack([x0[:, None] + (x1 - x0)[:, None] * t, np.repeat(y[:, None], 5, 1), np.repeat(zs[:, None], 5, 1)], -1)
    return sheet(g.reshape(-1, 3), grid_faces(len(zs), 5), .3)


def filum_internum():
    zs = np.linspace(CONUS + 1, 931, 24)
    t = np.clip((CONUS - zs) / 40, 0, 1)
    y = axis_y(CONUS) * (1 - t) + t * sac(zs)[2]
    return tube(np.stack([0 * zs, y, zs], 1), np.interp(zs, [931, 1080, CONUS + 1], [.6, .7, .9]), sides=10, step=3)


def filum_externum():
    """From the tip of the sac down the sacral canal to the back of the coccyx."""
    co = R.surf("Coccyx")
    sa = R.surf("Sacrum")
    top = co.v[:, 2].max()
    w = co.v[(np.abs(co.v[:, 0]) < 3) & (co.v[:, 2] > top - 14)]
    e = w[w[:, 1].argmax()] * [0, 1, 1]
    p = [[0, sac(930)[2], 932]]
    for z in np.arange(922, 878, -6.0):
        y, hits = 130.0, []
        for _ in range(3):  # outer face, inner face, front wall of the canal
            h = sa.b.ray_cast(Vector((0, y, z)), Vector((0, -1, 0)), 100)
            if h[0] is None:
                break
            hits.append(h[0][1])
            y = h[0][1] - .05
        if len(hits) == 3 and 2 < hits[1] - hits[2] < 20:
            p.append([0, .6 * hits[2] + .4 * hits[1], z])
    p += [[0, e[1] + 1.6, e[2] + 9], e + [0, .35, 0]]
    p = np.array(p)
    return tube(p, np.r_[np.full(len(p) - 1, .75), 1.1], sides=10, step=2)


# ==== PARTS

HEAD = dict(region="Testa")
WHITE = dict(region="Testa", tissue="WhiteMatter")
GREY = dict(region="Testa", tissue="Brain")

# ---- cortex

if wanted("Cingulate", "Insula", "Subcallosal", "Polar plane"):
    C1 = make_cortex()
    P.add("Cingulate gyrus and sulcus (Anterior part)", decimate(*C1["cingulate"], 6500), "Cingulate gyrus and sulcus (Middle anterior part).l",
          "Tratto anteriore del giro del cingolo, che gira attorno al ginocchio del corpo calloso ed è delimitato in fuori dal solco del cingolo. Partecipa alla regolazione delle emozioni, dell'attenzione e delle risposte viscerali.",
          both_sides=True, name_it="Giro e solco del cingolo (parte anteriore)", name_la="Gyrus cinguli, pars anterior", **GREY)
    P.add("Insula", decimate(*C1["insula"], 4500), "Circular sulcus of insula.l",
          "Lobo di corteccia nascosto in fondo al solco laterale, coperto dagli opercoli frontale, parietale e temporale. Il solco centrale dell'insula separa i giri brevi, davanti, dal giro lungo, dietro. Elabora gusto, sensazioni viscerali e dolore.",
          both_sides=True, name_it="Insula", name_la="Insula", **GREY)
    P.add("Subcallosal area", decimate(*C1["subcallosal"], 2000), "Cingulate gyrus and sulcus (Middle anterior part).l",
          "Piccola area di corteccia sulla faccia mediale dell'emisfero, sotto il rostro del corpo calloso e davanti alla lamina terminale. Fa parte del sistema limbico.",
          both_sides=True, name_it="Area sottocallosa", name_la="Area subcallosa", **GREY)
    P.add("Polar plane of superior temporal gyrus", decimate(*C1["planum"], 4500), "Temporal plane.l",
          "Parte anteriore della faccia superiore del giro temporale superiore, fra il polo temporale e i giri temporali trasversi. È nascosta nel solco laterale, sotto l'insula.",
          both_sides=True, name_it="Piano polare", name_la="Planum polare", **GREY)

# ---- white matter and deep nuclei

if wanted("White matter of telencephalon"):
    P.add("White matter of telencephalon", white_matter, "Fornix.l",
          "Massa di fibre mieliniche che riempie l'emisfero fra la corteccia e i nuclei profondi; ogni giro ne contiene una lamina. Le fibre dirette in basso convergono a ventaglio nella corona radiata e proseguono nella capsula interna.",
          both_sides=True, name_it="Sostanza bianca del telencefalo (con corona radiata)", name_la="Substantia alba telencephali; corona radiata", **WHITE)
if wanted("Claustrum"):
    P.add("Claustrum", lambda: decimate(*claustrum(), 4500), "Putamen.l",
          "Sottile lamina di sostanza grigia fra il putamen e l'insula, compresa fra la capsula esterna e la capsula estrema. È collegata con gran parte della corteccia cerebrale.",
          both_sides=True, name_it="Claustro", name_la="Claustrum", **GREY)
if wanted("Nucleus accumbens", "Caudate nucleus"):
    P.add("Nucleus accumbens", accumbens, "Caudate nucleus.l",
          "Parte ventrale dello striato, sotto la testa del nucleo caudato e di lato ai nuclei del setto. Fa parte dei circuiti della ricompensa e della motivazione.",
          both_sides=True, name_it="Nucleo accumbens", name_la="Nucleus accumbens", **GREY)
    P.add("Caudate nucleus", lambda: decimate(*without("Caudate nucleus.l", ACC, .5, .1, halved("Caudate nucleus.l", "Lateral ventricle.l")), 9000), "Caudate nucleus.l",
          "Nucleo grigio a forma di C che segue il ventricolo laterale: la testa sporge nel corno anteriore, la coda termina presso l'amigdala. Con il putamen forma lo striato, che regola l'avvio e la selezione dei movimenti.",
          both_sides=True, source="za", replaces=["Caudate nucleus.l"], name_it="Nucleo caudato", name_la="Nucleus caudatus", **GREY)
if wanted("Lateral ventricle"):
    P.add("Lateral ventricle", lambda: decimate(*without("Lateral ventricle.l", lambda p: np.full(len(p), 9.0), .5, 0, halved("Lateral ventricle.l", "Caudate nucleus.l")), 12000), "Lateral ventricle.l",
          "Cavità a forma di C dentro ogni emisfero, piena di liquido cerebrospinale. Ha un corno anteriore, una parte centrale, un corno posteriore e uno inferiore; attraverso il foro interventricolare comunica con il terzo ventricolo.",
          both_sides=True, source="za", replaces=["Lateral ventricle.l"], name_it="Ventricolo laterale", name_la="Ventriculus lateralis", region="Testa")
if wanted("Substantia nigra"):
    P.add("Substantia nigra", lambda: decimate(*substantia_nigra(), 3000), "Red nucleus.l",
          "Lamina di sostanza grigia scura del mesencefalo, fra la base del peduncolo e il nucleo rosso; il colore viene dalla neuromelanina. Fornisce dopamina allo striato: la perdita dei suoi neuroni causa la malattia di Parkinson.",
          both_sides=True, name_it="Sostanza nera", name_la="Substantia nigra", **GREY)
if wanted("Subthalamic nucleus"):
    P.add("Subthalamic nucleus", subthalamic, "Thalamus.l",
          "Piccolo nucleo a forma di lente sotto il talamo, addossato alla faccia mediale della capsula interna e sopra la sostanza nera. Frena i movimenti indesiderati ed è un bersaglio della stimolazione cerebrale profonda.",
          both_sides=True, name_it="Nucleo subtalamico", name_la="Nucleus subthalamicus", **GREY)

# ---- BodyParts3D pieces of the same brain

if wanted("Brachium", "Lamina terminalis", "Tuber cinereum"):
    for side, fs, fi in (("l", ("FJ1736", "FMA73461"), ("FJ1761", "FMA73464")), ("r", ("FJ1735", "FMA73462"), ("FJ1809", "FMA73463"))):
        P.add("Brachium of superior colliculus", bp(fs[0]), "Superior colliculus." + side,
              "Cordoncino di fibre che unisce il collicolo superiore al corpo genicolato laterale e al tratto ottico. Porta al mesencefalo segnali visivi per i riflessi pupillari e i movimenti degli occhi.",
              side=side, source="%s, %s" % fs, name_it="Braccio del collicolo superiore", name_la="Brachium colliculi superioris", **WHITE)
        P.add("Brachium of inferior colliculus", bp(fi[0]), "Inferior colliculus." + side,
              "Cordoncino di fibre che sale dal collicolo inferiore al corpo genicolato mediale. È una tappa della via acustica verso il talamo.",
              side=side, source="%s, %s" % fi, name_it="Braccio del collicolo inferiore", name_la="Brachium colliculi inferioris", **WHITE)
    P.add("Lamina terminalis", join(bp("FJ1764"), bp("FJ1812")), "Hypothalamus",
          "Sottile lamina che chiude in avanti il terzo ventricolo, tesa dal chiasma ottico al rostro del corpo calloso. Segna il punto in cui si è chiusa l'estremità anteriore del tubo neurale.",
          source="FJ1764 + FJ1812, FMA61975", name_it="Lamina terminale", name_la="Lamina terminalis", **GREY)
    P.add("Tuber cinereum", join(bp("FJ1780"), bp("FJ1828")), "Hypothalamus",
          "Rilievo grigio alla base dell'ipotalamo, fra il chiasma ottico e i corpi mammillari. Dal suo centro scende l'infundibolo, che lo collega all'ipofisi.",
          source="FJ1780 + FJ1828, FMA62327", name_it="Tuber cinereum", name_la="Tuber cinereum", **GREY)

# ---- cerebellum and brainstem

if wanted("cerebellar peduncle", "Pons", "Dentate", "cerebellum"):
    P.add("Middle cerebellar peduncle", lambda: decimate(*middle_peduncle(), 4500), "Superior cerebellar peduncle.l",
          "Grosso braccio di fibre che dal lato del ponte entra nell'emisfero cerebellare; è il più voluminoso dei tre peduncoli. Porta al cervelletto le fibre dei nuclei pontini del lato opposto.",
          both_sides=True, name_it="Peduncolo cerebellare medio", name_la="Pedunculus cerebellaris medius", **WHITE)
    P.add("Inferior cerebellar peduncle", lambda: decimate(*inferior_peduncle(), 2600), "Superior cerebellar peduncle.l",
          "Cordone di fibre che sale dalla parte posterolaterale del midollo allungato, a lato del quarto ventricolo, e piega indietro nel cervelletto. Porta informazioni dal midollo spinale, dall'oliva e dai nuclei vestibolari.",
          both_sides=True, name_it="Peduncolo cerebellare inferiore", name_la="Pedunculus cerebellaris inferior", **WHITE)
    P.add("Pons", lambda: decimate(*without("Pons.l", lambda p: np.maximum(mcp_pons(p), 12.3 - p[:, 0]), .5, .08), 14000), "Pons.l",
          "Parte del tronco encefalico fra il mesencefalo e il midollo allungato, davanti al quarto ventricolo. Le fibre trasversali della faccia anteriore continuano di lato nel peduncolo cerebellare medio.",
          both_sides=True, source="za", replaces=["Pons.l"], name_it="Ponte", name_la="Pons", **WHITE)
    P.add("Dentate nucleus", lambda: decimate(*dentate(), 9000), "Superior cerebellar peduncle.l",
          "Il più grande e laterale dei nuclei profondi del cervelletto: un sacchetto di sostanza grigia pieghettata, aperto in avanti e medialmente. Le sue fibre escono dal peduncolo cerebellare superiore verso il nucleo rosso e il talamo.",
          both_sides=True, name_it="Nucleo dentato", name_la="Nucleus dentatus", **GREY)
    P.add("White matter of cerebellum", cerebellar_white, "Lingula of cerebellum",
          "Nucleo di fibre del cervelletto, che manda un ramo dentro ogni lobulo e riceve i tre peduncoli cerebellari. In sezione mediana disegna l'«albero della vita».",
          name_it="Sostanza bianca del cervelletto", name_la="Substantia alba cerebelli", **WHITE)

# ---- olfactory

if wanted("Olfactory"):
    OB, OT, ON = olfactory()
    P.add("Olfactory nerve (I)", ON, "Olfactory nerve (I).l",
          "Primo nervo cranico: una ventina di sottili filamenti che dalla mucosa olfattiva, sul tetto della cavità nasale, attraversano la lamina cribrosa dell'etmoide e terminano nel bulbo olfattivo.",
          both_sides=True, source="za", replaces=["Olfactory nerve (I).l"], name_it="Nervo olfattivo (I)", name_la="Nervus olfactorius (I)", region="Testa", tissue="Nerve")
    P.add("Olfactory bulb", OB, "Olfactory nerve (I).l",
          "Rigonfiamento ovale all'estremità anteriore del tratto olfattivo, appoggiato sulla lamina cribrosa dell'etmoide. Riceve i filamenti del nervo olfattivo ed è la prima stazione della via dell'olfatto.",
          both_sides=True, name_it="Bulbo olfattivo", name_la="Bulbus olfactorius", **GREY)
    P.add("Olfactory tract", OT, "Olfactory nerve (I).l",
          "Nastro di fibre che corre nel solco olfattivo, sotto il lobo frontale, dal bulbo olfattivo al trigono olfattivo. Qui si divide nelle strie olfattive mediale e laterale.",
          both_sides=True, name_it="Tratto olfattivo", name_la="Tractus olfactorius", **WHITE)

# ---- cranial meninges

DURA = dict(tissue="Tendon", system="Nervi")
if wanted("Cranial dura"):
    P.add("Cranial dura", cranial_dura, "Falx cerebri",
          "Membrana fibrosa resistente che riveste l'interno del cranio e avvolge l'encefalo; al grande foro occipitale continua nella dura spinale. Sdoppiandosi contiene i seni venosi, e le sue pieghe formano la falce cerebrale e il tentorio del cervelletto. Alla sua faccia interna aderisce l'aracnoide, membrana sottilissima non mostrata nel modello.",
          name_it="Dura madre cranica", name_la="Dura mater cranialis", region="Testa", **DURA)
if wanted("Falx cerebelli"):
    P.add("Falx cerebelli", falx_cerebelli, "Falx cerebri",
          "Piccola piega mediana della dura madre fra i due emisferi del cervelletto, fissata alla cresta occipitale interna. Dal tentorio scende verso il grande foro occipitale.",
          name_it="Falce del cervelletto", name_la="Falx cerebelli", region="Testa", **DURA)
if wanted("Diaphragma sellae"):
    P.add("Diaphragma sellae", diaphragma, "Falx cerebri",
          "Lamina di dura madre tesa fra i processi clinoidei, sopra la sella turcica. Copre l'ipofisi e ha un foro centrale per il peduncolo ipofisario.",
          name_it="Diaframma della sella", name_la="Diaphragma sellae", region="Testa", **DURA)

# ---- spinal cord

CORD = "Spinal cord"
if wanted("Spinal cord", "tract", "fasciculus", "horn", "nucleus", "Central canal", "substance"):
    P.add(CORD, spinal_cord, "Anterior horn of spinal cord",
          "Cordone nervoso nel canale vertebrale, che continua il midollo allungato e termina con il cono midollare fra la prima e la seconda vertebra lombare. È più largo nei rigonfiamenti cervicale e lombosacrale, da cui partono i nervi degli arti. In avanti lo percorre la fessura mediana anteriore, dietro il solco mediano posteriore.",
          name_it="Midollo spinale", name_la="Medulla spinalis", region="Torace", system="Nervi", tissue="WhiteMatter", replaces=["Spinal cord"] if "Spinal cord" in R.by and R.by["Spinal cord"]["kind"] == "mesh" else [])
    COLUMNS = [
        ("Anterior horn of spinal cord", "Brain", "Corno anteriore del midollo spinale", None, "Colonna anteriore della sostanza grigia del midollo spinale. Contiene i motoneuroni i cui assoni escono con le radici anteriori e raggiungono i muscoli scheletrici."),
        ("Posterior horn of spinal cord", "Brain", "Corno posteriore del midollo spinale", None, "Colonna posteriore della sostanza grigia del midollo spinale. Riceve le fibre sensitive delle radici posteriori e ne elabora i segnali, in particolare quelli dolorifici."),
        ("Lateral intermediate substance", "Brain", "Sostanza intermedia laterale", None, "Sostanza grigia fra il corno anteriore e il corno posteriore, di lato al canale centrale. Contiene interneuroni e, fra T1 e L2, i neuroni del sistema simpatico."),
        ("Intermediolateral nucleus", "Brain", "Nucleo intermediolaterale", None, "Colonna di neuroni pregangliari simpatici nel corno laterale, da T1 a L2. I loro assoni escono con le radici anteriori e raggiungono il tronco simpatico."),
        ("Intermediomedial nucleus", "Brain", "Nucleo intermediomediale", None, "Gruppo di neuroni della sostanza intermedia, vicino al canale centrale. Riceve afferenze viscerali e le collega ai neuroni vegetativi."),
        ("Nucleus proprius", "Brain", "Nucleo proprio", None, "Gruppo di neuroni nella parte centrale del corno posteriore, lungo tutto il midollo spinale. Riceve segnali di tatto, temperatura e dolore."),
        ("Spinal reticular process", "Brain", "Formazione reticolare spinale", "Formatio reticularis spinalis", "Rete di sostanza grigia e fasci di fibre di lato alla base del corno posteriore, più evidente nel tratto cervicale."),
        ("Central canal", "Mucosa", "Canale centrale del midollo spinale", None, "Sottilissimo canale al centro della sostanza grigia, rivestito di ependima, che continua in basso il quarto ventricolo. Nell'adulto è spesso in parte chiuso."),
        ("Gracile fasciculus", "WhiteMatter", "Fascicolo gracile", None, "Fascio mediale del cordone posteriore. Porta al midollo allungato il tatto fine, la vibrazione e il senso di posizione della metà inferiore del corpo."),
        ("Lateral corticospinal tract", "WhiteMatter", "Tratto corticospinale laterale", None, "Principale via dei movimenti volontari, nel cordone laterale. Le sue fibre, incrociate nella decussazione delle piramidi, raggiungono i motoneuroni dello stesso lato."),
        ("Anterior corticospinal tract", "WhiteMatter", "Tratto corticospinale anteriore", None, "Fibre motorie corticali che non si incrociano nelle piramidi e scendono accanto alla fessura mediana anteriore. Si incrociano poi a livello del midollo e servono i muscoli del collo e del tronco."),
        ("Rubrospinal tract", "WhiteMatter", "Tratto rubrospinale", None, "Fascio che scende dal nucleo rosso del lato opposto nel cordone laterale, davanti al tratto corticospinale laterale. Favorisce i muscoli flessori dell'arto superiore; nell'uomo è poco sviluppato."),
        ("Tectospinal tract", "WhiteMatter", "Tratto tettospinale", None, "Fascio che scende dal collicolo superiore ai segmenti cervicali del midollo spinale. Orienta il capo verso stimoli visivi e acustici."),
        ("Spinotectal tract", "WhiteMatter", "Tratto spinotettale", None, "Fibre sensitive che salgono dal corno posteriore al collicolo superiore. Contribuiscono a orientare occhi e capo verso la zona stimolata."),
        ("Lateral vestibulospinal tract", "WhiteMatter", "Tratto vestibolospinale laterale", None, "Fascio che scende dal nucleo vestibolare laterale nel cordone anteriore, senza incrociarsi. Rinforza i muscoli estensori e mantiene l'equilibrio."),
        ("Medial vestibulospinal tract", "WhiteMatter", "Tratto vestibolospinale mediale", None, "Fascio che scende dai nuclei vestibolari ai segmenti cervicali e toracici superiori. Stabilizza la posizione del capo durante i movimenti."),
        ("Medial reticulospinal tract", "WhiteMatter", "Tratto reticolospinale mediale", "Tractus reticulospinalis medialis", "Fascio che scende dalla formazione reticolare del ponte nel cordone anteriore. Regola il tono dei muscoli estensori e la postura."),
        ("Lateral reticulospinal tract", "WhiteMatter", "Tratto reticolospinale laterale", None, "Fascio che scende dalla formazione reticolare del midollo allungato nel cordone laterale. Modula i riflessi e il tono muscolare."),
        ("Lateral spinothalamic tract", "WhiteMatter", "Tratto spinotalamico laterale", None, "Via crociata del dolore e della temperatura, nella parte anteriore del cordone laterale. Sale fino al talamo."),
        ("Anterior spinothalamic tract", "WhiteMatter", "Tratto spinotalamico anteriore", None, "Via crociata del tatto grossolano e della pressione, nel cordone anteriore. Sale fino al talamo."),
        ("Posterior spinocerebellar tract", "WhiteMatter", "Tratto spinocerebellare posteriore", None, "Fascio superficiale del cordone laterale, che entra nel cervelletto con il peduncolo cerebellare inferiore. Porta informazioni sulla posizione dell'arto inferiore dello stesso lato."),
        ("Anterior spinocerebellar tract", "WhiteMatter", "Tratto spinocerebellare anteriore", None, "Fascio superficiale del cordone laterale, davanti al tratto spinocerebellare posteriore. Entra nel cervelletto con il peduncolo cerebellare superiore e lo informa sull'attività dei circuiti motori spinali."),
        ("Posterolateral tract", "WhiteMatter", "Tratto posterolaterale (di Lissauer)", None, "Sottile fascio all'apice del corno posteriore. Contiene fibre dolorifiche e termiche che salgono o scendono di uno o due segmenti prima di entrare nella sostanza grigia."),
        ("Anterior fasciculus proprius", "WhiteMatter", "Fascicolo proprio anteriore", None, "Fibre brevi del cordone anteriore, a contatto con la sostanza grigia, che collegano fra loro i segmenti del midollo spinale."),
        ("Lateral fasciculus proprius", "WhiteMatter", "Fascicolo proprio laterale", None, "Fibre brevi del cordone laterale, a contatto con la sostanza grigia, che collegano fra loro i segmenti del midollo spinale."),
        ("Posterior fasciculus proprius", "WhiteMatter", "Fascicolo proprio posteriore", None, "Fibre brevi del cordone posteriore, a contatto con la sostanza grigia, che collegano fra loro i segmenti del midollo spinale."),
    ]
    for base, tis, it, la, text in COLUMNS:
        P.add(base, lambda b=base: tract(b), base, text, source="za", replaces=[base], parent=CORD, name_it=it, tissue=tis, region="Torace", system="Nervi", **({"name_la": la} if la else {}))
    P.add("Cuneate fasciculus", cuneate, "Cuneate fasciculus",
          "Fascio laterale del cordone posteriore, presente dal sesto segmento toracico in su. Porta al midollo allungato il tatto fine, la vibrazione e il senso di posizione della parte alta del tronco e dell'arto superiore.",
          source="za", replaces=["Cuneate fasciculus"], parent=CORD, name_it="Fascicolo cuneato", region="Torace", system="Nervi", tissue="WhiteMatter")
if wanted("Nucleus of accessory nerve"):
    P.add("Nucleus of accessory nerve", accessory_nucleus, "Nucleus of accessory nerve.l",
          "Colonna di motoneuroni nella parte laterale del corno anteriore, dai primi segmenti cervicali fino a C5-C6. Dà origine al nervo accessorio, che muove lo sternocleidomastoideo e il trapezio.",
          both_sides=True, replaces=["Nucleus of accessory nerve.l"], name_it="Nucleo del nervo accessorio", name_la="Nucleus nervi accessorii", region="Collo", tissue="Brain")

# ---- spinal meninges

if wanted("Spinal dura"):
    P.add("Spinal dura", spinal_dura, "Spinal dura",
          "Guaina fibrosa che avvolge il midollo spinale e, sotto L2, la cauda equina, dal grande foro occipitale alla seconda vertebra sacrale (sacco durale). Accompagna le radici dei nervi spinali con piccoli manicotti. Fra L3 e L5 il sacco contiene solo radici e liquido: è la sede della puntura lombare.",
          replaces=["Spinal dura"], name_it="Dura madre spinale", name_la="Dura mater spinalis", region="Torace", **DURA)
if wanted("Cauda equina"):
    P.add("Cauda equina", cauda, "Cauda equina",
          "Fascio delle radici dei nervi spinali da L2 al coccigeo. Il midollo termina all'altezza di L1-L2, più in alto della colonna: queste radici scendono quindi nel sacco durale attorno al filo terminale, "
          "fino al proprio foro. Il modello mostra per ogni livello e lato una radice anteriore e una posteriore; quelle vere sono divise in più filamenti.",
          replaces=["Cauda equina"], name_it="Cauda equina", name_la="Cauda equina", region="Dorso")
if wanted("root of spinal nerve"):
    P.add("Anterior root of spinal nerve", lambda: spinal_roots(0), "Anterior root of spinal nerve.l",
          "Radice motoria: esce dal solco anterolaterale del midollo e si unisce alla radice posteriore subito oltre il ganglio, formando il nervo spinale. Le radici cervicali sono quasi orizzontali, quelle toraciche "
          "inferiori e lombari scendono sempre più ripide. Da L2 in giù fanno parte della cauda equina.",
          both_sides=True, open_ok=True, source="za", replaces=["Anterior root of spinal nerve.l"], name_it="Radice anteriore del nervo spinale", name_la="Radix anterior nervi spinalis", region="Torace")
    P.add("Posterior root of spinal nerve", lambda: spinal_roots(1), "Posterior root of spinal nerve.l",
          "Radice sensitiva: entra nel midollo lungo il solco posterolaterale. Porta, nel foro intervertebrale, il ganglio spinale con i corpi cellulari dei neuroni della sensibilità. Da L2 in giù fa parte della cauda equina.",
          both_sides=True, open_ok=True, source="za", replaces=["Posterior root of spinal nerve.l"], name_it="Radice posteriore del nervo spinale", name_la="Radix posterior nervi spinalis", region="Torace")
if wanted("Filum"):
    P.add("Filum terminale internum", filum_internum, "Spinal dura",
          "Sottile filamento di pia madre che dalla punta del cono midollare scende fra le radici della cauda equina fino al fondo del sacco durale.",
          name_it="Filo terminale interno", name_la="Filum terminale internum", region="Pelvi", **DURA)
    P.add("Filum terminale externum", filum_externum, "Spinal dura",
          "Continuazione del filo terminale sotto il sacco durale, rivestita di dura madre. Percorre il canale sacrale e si fissa alla faccia posteriore del coccige, ancorando in basso il midollo spinale.",
          name_it="Filo terminale esterno", name_la="Filum terminale externum", region="Pelvi", **DURA)
if wanted("Denticulate"):
    P.add("Denticulate ligament", denticulate, "Spinal dura",
          "Striscia di pia madre tesa di lato al midollo spinale, fra le radici anteriori e posteriori. Una ventina di denti triangolari la fissa alla faccia interna della dura e tiene il midollo al centro del sacco.",
          both_sides=True, name_it="Legamento denticolato", name_la="Ligamentum denticulatum", region="Torace", **DURA)

P.write()

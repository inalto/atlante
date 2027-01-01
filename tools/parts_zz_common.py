"""Shared helpers for the verified completeness pass (parts_zz_verified.py).
Units mm, Blender axes (+X subject's left, -Y front, +Z up).

Negative-inside signed distance convention for fields, as in parts_common.
"""

import json
import os
import struct
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_common as pc  # noqa: E402
from model_original import Raw, Surf  # noqa: E402
from parts_common import compact, join, smooth, unit, vnormals, volume, weld  # noqa: E402

HERE = pc.HERE


class Atlas:
    """Raw objects as merged by the packer, excluding raw_zz_* so re-runs of
    this completeness pass never reference their own earlier output."""

    def __init__(self):
        bdir = os.path.join(HERE, "build-data")
        self.at = {}
        dirs = ["raw"] + sorted(
            x for x in os.listdir(bdir)
            if x.startswith("raw_") and not x.startswith("raw_zz")
            and os.path.isdir(os.path.join(bdir, x))
        )
        for d in dirs:
            if not os.path.exists(os.path.join(bdir, d, "manifest.json")):
                continue
            r = Raw(os.path.join(bdir, d))
            for o in r.by.values():
                for n in o.get("replaces") or []:
                    self.at.pop(n, None)
            self.at.update({n: r for n in r.by})

    def has(self, name):
        return name in self.at

    def mesh(self, name):
        return self.at[name].mesh(name)

    def surf(self, *names):
        return Surf(*join(*(self.mesh(n) for n in names)))

    def obj(self, name):
        return self.at[name].by[name]

    def like_on(self, P, name):
        """Make a non-main-raw object usable as `like` of Parts.add."""
        if name not in P.R.by:
            P.R.by[name] = self.at[name].by[name]


def load_glb(path):
    """{full node name: (v, f)} from a .glb, in Blender mm (+X left, -Y front, +Z up)."""
    b = open(path, "rb").read()
    n = struct.unpack("<I", b[12:16])[0]
    g, off = json.loads(b[20:20 + n]), 20 + n + 8
    parent = {c: i for i, x in enumerate(g["nodes"]) for c in x.get("children", [])}

    def local(x):
        if "matrix" in x:
            return np.array(x["matrix"], float).reshape(4, 4).T
        m = np.eye(4)
        a, bb, c, w = x.get("rotation", [0, 0, 0, 1])
        r = np.array([
            [1 - 2 * (bb * bb + c * c), 2 * (a * bb - c * w), 2 * (a * c + bb * w)],
            [2 * (a * bb + c * w), 1 - 2 * (a * a + c * c), 2 * (bb * c - a * w)],
            [2 * (a * c - bb * w), 2 * (bb * c + a * w), 1 - 2 * (a * a + bb * bb)],
        ])
        m[:3, :3] = r * np.array(x.get("scale", [1, 1, 1]))
        m[:3, 3] = x.get("translation", [0, 0, 0])
        return m

    def world(i):
        m = local(g["nodes"][i])
        return world(parent[i]) @ m if i in parent else m

    def data(i, width):
        a = g["accessors"][i]
        w = g["bufferViews"][a["bufferView"]]
        t = np.dtype({5121: "u1", 5123: "<u2", 5125: "<u4", 5126: "<f4"}[a["componentType"]])
        k = w.get("byteStride")
        at = off + w.get("byteOffset", 0) + a.get("byteOffset", 0)
        size = t.itemsize * width
        if k and k != size:
            return np.stack([np.frombuffer(b, t, width, at + k * j) for j in range(a["count"])])
        return np.frombuffer(b, t, a["count"] * width, at).reshape(-1, width)

    out = {}
    for i, x in enumerate(g["nodes"]):
        if "mesh" not in x:
            continue
        vs, fs, k0 = [], [], 0
        for p in g["meshes"][x["mesh"]]["primitives"]:
            v = data(p["attributes"]["POSITION"], 3).astype(float)
            m = world(i)
            v = (v @ m[:3, :3].T + m[:3, 3]) * 1000.0
            v = np.stack([v[:, 0], -v[:, 2], v[:, 1]], 1)
            f = data(p["indices"], 1).reshape(-1, 3).astype(int)
            vs.append(v)
            fs.append(f + k0)
            k0 += len(v)
        out[x["name"]] = compact(*weld(np.vstack(vs), np.vstack(fs)))
    return out


def n_open(f):
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    return int((np.unique(e, axis=0, return_counts=True)[1] == 1).sum())


def manifold(m):
    """Separates sheets of an isosurface mesh that touch along an edge or
    vertex so every edge has exactly two faces (from parts_femminile_interni)."""
    v, f = compact(*weld(np.asarray(m[0], float), np.asarray(m[1], int)))
    _, k, c = np.unique(np.sort(f, 1), axis=0, return_index=True, return_counts=True)
    f = f[np.sort(k[c == 1])]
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
            if mate:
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
                            kk = next(k for k in range(3) if {r[k], r[(k + 1) % 3]} == {int(u[b, 0]), int(u[b, 1])})
                            p, q_, o = r[kk], r[(kk + 1) % 3], r[(kk + 2) % 3]
                            nf += [[p, len(x) - 1, o], [len(x) - 1, q_, o]]
                f = np.vstack([f[[t for t in range(len(f)) if t not in gone]], nf])
                v = np.array(x)
                continue
            break
        v, f = compact(np.concatenate(nv), nf)
    return v, f


def fewer(m, target):
    v, f = m
    if len(f) <= target:
        return m
    me = bpy.data.meshes.new("zz_dec")
    me.from_pydata(v.tolist(), [], f.tolist())
    o = bpy.data.objects.new("zz_dec", me)
    bpy.context.scene.collection.objects.link(o)
    mod = o.modifiers.new("zz_dec", "DECIMATE")
    mod.ratio, mod.use_collapse_triangulate = target / len(f), True
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    w = np.array([x.co[:] for x in e.vertices], float)
    e.calc_loop_triangles()
    g = np.array([t.vertices[:] for t in e.loop_triangles], int)
    bpy.data.objects.remove(o)
    return w, g


def decimate(m, target):
    if len(m[1]) <= target:
        return m
    for k in range(5):
        w, g = manifold(fewer(m, int(target * (1 - .015 * k))))
        e = np.sort(np.concatenate([g[:, [0, 1]], g[:, [1, 2]], g[:, [2, 0]]]), 1)
        if len(e) and (np.unique(e, axis=0, return_counts=True)[1] == 2).all():
            return w, g
    return m if len(m[1]) <= target * 1.4 else fewer(m, target)


def close_each(v, f, min_verts=12):
    """Close each loose shell of a mesh separately, drop tiny fragments and
    orient every closed piece outwards."""
    out = []
    for pv, pf in pc.pieces(v, f, min_verts=min_verts):
        if n_open(pf):
            pv, pf = pc.close(pv, pf)
        pv, pf = weld(pv, pf)
        if volume(pv, pf) < 0:
            pf = pf[:, ::-1]
        out.append((pv, pf))
    return join(*out)


def recalc_open(v, f):
    """Consistent per-shell normals on an open surface (no hole filling)."""
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    return weld(w, g)


def orient_closed(m, min_verts=12):
    """Closed manifold per-shell mesh with outward normals (fills open rims
    per piece and recalculates consistent outward face normals)."""
    v, f = close_each(m[0], m[1], min_verts=min_verts)
    if not len(f):
        return m
    bm = _bm_local(v, f)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    w, g = weld(w, g)
    if volume(w, g) < 0:
        g = g[:, ::-1]
    return w, g


def _bm_local(v, f):
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass
    return bm


class SDFGrid:
    """Signed distance to a closed Surf, precomputed on a regular grid with
    fast vectorized trilinear interpolation and finite-difference gradient."""

    def __init__(self, surf, lo, hi, step, far=30.0, max_cells=900000):
        surf = Surf(*orient_closed((surf.v, surf.f)))
        lo = np.asarray(lo, float)
        hi = np.maximum(np.asarray(hi, float), lo + 2.0)
        while np.prod(np.ceil((hi - lo) / step).astype(int) + 1) > max_cells:
            step *= 1.15
        self.step = step
        self.lo = lo
        self.n = np.ceil((hi - self.lo) / step).astype(int) + 1
        ax = [self.lo[k] + step * np.arange(self.n[k]) for k in range(3)]
        g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        d = np.full(len(g), far)
        find = surf.b.find_nearest
        for i, x in enumerate(g.tolist()):
            h = find(x, far)
            if h[0] is not None:
                q, nrm, _, dist = h
                sign = (x[0] - q[0]) * nrm[0] + (x[1] - q[1]) * nrm[1] + (x[2] - q[2]) * nrm[2]
                d[i] = dist if sign >= 0 else -dist
        self.d = d.reshape(self.n)

    def __call__(self, p):
        p = np.asarray(p, float)
        x = np.clip((p - self.lo) / self.step, 0, self.n - 1.001)
        i = x.astype(int)
        t = x - i
        out = 0.0
        for c in np.ndindex(2, 2, 2):
            w = np.prod(np.where(np.array(c, bool), t, 1.0 - t), axis=1)
            out = out + w * self.d[tuple((i + np.array(c)).T)]
        return out

    def grad(self, p, h=.6):
        p = np.asarray(p, float)
        return unit(np.stack([self(p + np.eye(3)[k] * h) - self(p - np.eye(3)[k] * h) for k in range(3)], 1))


class NearGrid:
    """Unsigned distance to a surface (for open muscle sheets, fasciae,
    vessels, nerves or calyces patches): clearance from the wall everywhere."""

    def __init__(self, surf, lo, hi, step, far=30.0, max_cells=900000):
        lo = np.asarray(lo, float)
        hi = np.maximum(np.asarray(hi, float), lo + 2.0)
        while np.prod(np.ceil((hi - lo) / step).astype(int) + 1) > max_cells:
            step *= 1.15
        self.step = step
        self.lo = lo
        self.n = np.ceil((hi - self.lo) / step).astype(int) + 1
        ax = [self.lo[k] + step * np.arange(self.n[k]) for k in range(3)]
        g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        d = np.full(len(g), far)
        find = surf.b.find_nearest
        for i, x in enumerate(g.tolist()):
            h = find(x, far)
            if h[0] is not None:
                d[i] = h[3]
        self.d = d.reshape(self.n)
        self._sd = SDFGrid.__call__

    def __call__(self, p):
        return SDFGrid.__call__(self, p)

    def grad(self, p, h=.6):
        return SDFGrid.grad(self, p, h)


def grid_for(A, name, lo, hi, step, signed_closed=True):
    s = A.surf(*name) if isinstance(name, (list, tuple)) else A.surf(name)
    return SDFGrid(s, lo, hi, step) if signed_closed else NearGrid(s, lo, hi, step)


def clean_iso(field, lo, hi, step, tidy=2, target_tris=16000):
    m = pc.isosurface(field, lo, hi, step, tidy)
    m = manifold(m)
    m = decimate(m, target_tris)
    if n_open(m[1]) or volume(*m) <= 0:
        m = close_each(*m, min_verts=4)
        m = manifold(m)
    if volume(*m) <= 0:
        m = (m[0], m[1][:, ::-1])
    return m


def push_out(v, closed_surfs, margin=0.35, rounds=4):
    """Exact BVH per-vertex clearance from closed neighbour surfaces: moves
    any vertex that is inside or closer than `margin` out along the outward
    face normal."""
    v = np.asarray(v, float).copy()
    ss = [s if isinstance(s, Surf) else Surf(*s) for s in closed_surfs]
    for _ in range(rounds):
        moved = 0.0
        for s in ss:
            for i in range(len(v)):
                h = s.b.find_nearest(Vector(v[i].tolist()), margin + 6.0)
                if h[0] is None:
                    continue
                loc, nor, _, dist = h
                side = (v[i][0] - loc[0]) * nor[0] + (v[i][1] - loc[1]) * nor[1] + (v[i][2] - loc[2]) * nor[2]
                sd = dist if side >= 0 else -dist
                if sd < margin:
                    shift = (margin - sd)
                    v[i] += np.array(nor[:]) * shift * .85
                    moved = max(moved, shift)
        if moved < 0.05:
            break
    return v


def band(points, widths, thick, side_dir, clearances=(), n_rows=None, n_cols=9, gap=0.8, push_rounds=6, step=None):
    """Closed smooth ribbon/band along a 3D curve: `widths` half-width per
    control point (or scalar), `side_dir` the across-band direction (vector or
    per-point array), `thick` sheet thickness. `clearances` is a list of
    (field, keep_distance) where field < 0 is inside an obstacle; band vertices
    are pushed out so field >= keep_distance."""
    p = np.asarray(points, float)
    from parts_common import resample, spline
    # resample control line smoothly, interpolating widths
    s_c = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    L = s_c[-1]
    if L < 1.0:
        raise ValueError("band path too short")
    if n_rows is None:
        n_rows = max(8, min(60, int(L / max(thick * .8, 1.2)) + 1))
    u = np.linspace(0, L, n_rows)
    c = spline(p, n_rows)
    w_arr = np.broadcast_to(np.asarray(widths, float), (len(p),))
    half_w = np.interp(u, s_c, w_arr)
    arr_sd = np.asarray(side_dir, float)
    if arr_sd.ndim == 1:
        arr_sd = np.broadcast_to(arr_sd, (len(p), 3))
    sd_idx = np.interp(u, s_c, np.linspace(0, len(arr_sd) - 1, len(arr_sd)))
    sd_r = np.stack([np.interp(sd_idx, np.arange(len(arr_sd)), arr_sd[:, k]) for k in range(3)], 1)
    t = unit(np.gradient(c, axis=0))
    wv = sd_r - t * (sd_r * t).sum(1)[:, None]
    wv = unit(wv)
    ss = np.linspace(-1, 1, n_cols)
    g = c[:, None, :] + (half_w[:, None] * ss[None, :])[:, :, None] * wv[:, None, :]
    v, f = g.reshape(-1, 3), pc.grid_faces(n_rows, n_cols)
    for _ in range(push_rounds):
        push = np.zeros_like(v)
        for fld, kp in clearances:
            d = fld(v)
            j = np.flatnonzero(d < kp)
            if len(j):
                push[j] += unit(np.stack([(fld(v[j] + np.eye(3)[k] * .4) - fld(v[j] - np.eye(3)[k] * .4)) / .8 for k in range(3)], 1)) * (kp - d[j])[:, None]
        if not len(push):
            break
        if np.linalg.norm(push, axis=1).max() < .04:
            break
        v = v + smooth(push, f, 2, .45) * .85
    return pc.sheet(v, f, thick)


def surf_dist(surf):
    """Exact unsigned BVHTree distance to a surface, vectorized over points."""
    find = surf.b.find_nearest
    far = 1e4

    def f(p):
        out = np.empty(len(p))
        for i, x in enumerate(np.asarray(p, float).tolist()):
            h = find(x, far)
            out[i] = h[3] if h[0] is not None else far
        return out
    return f


def push_from_surface(v, surfs, margin=0.3, rounds=4):
    """Push vertices away from any surface (open or closed, either side)
    until their unsigned distance to it is at least `margin`."""
    v = np.asarray(v, float).copy()
    ss = [s if isinstance(s, Surf) else Surf(*s) for s in surfs]
    for _ in range(rounds):
        worst = 0.0
        for s in ss:
            find = s.b.find_nearest
            for i in range(len(v)):
                h = find(v[i].tolist(), margin + 8.0)
                if h[0] is None:
                    continue
                loc, _, _, dist = h
                if dist < margin:
                    d = v[i] - np.array(loc[:])
                    n = np.linalg.norm(d)
                    if n < 1e-6:
                        nor = np.array(s.f[0])
                        nrm = np.cross(v[s.f[0, 1]] - v[s.f[0, 0]], v[s.f[0, 2]] - v[s.f[0, 0]])
                        d = nrm if np.linalg.norm(nrm) > 0 else np.array([1.0, 0, 0])
                    u = unit(d)
                    sh = (margin - dist) * 0.9
                    v[i] += u * sh
                    worst = max(worst, sh)
        if worst < 0.03:
            break
    return v


def balls(items, sub=2):
    """Closed icospheres joined: items = [(centre, radius), ...]."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=sub, radius=1.0)
    bm.verts.index_update()
    u = np.array([v.co[:] for v in bm.verts], float)
    f = np.array([[v.index for v in t.verts] for t in bm.faces], int)
    bm.free()
    ms = []
    for c, r in items:
        ms.append((np.asarray(c, float)[None] + u * r, f))
    return join(*ms)



def finish_mesh(m):
    """Weld, close boundary holes, make face winding consistent with outward
    orientation and preserve inner/outer nesting of hollow shells (only a
    whole-mesh volume sign flip is applied, never per-component flips)."""
    v, f = compact(*weld(np.asarray(m[0], float), np.asarray(m[1], int)))
    if not len(f):
        return v, f
    bm = _bm_local(v, f)
    b = [e for e in bm.edges if e.is_boundary]
    if b:
        bmesh.ops.holes_fill(bm, edges=b, sides=0)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    w, g = compact(*weld(w, g))
    if volume(w, g) < 0:
        g = g[:, ::-1]
    return w, g


def ring_mesh(center, normal, radius, tube_r, sides=28, cross=12):
    """Closed torus ring (mucosal lip or sphincter ring)."""
    c = np.asarray(center, float)
    n = unit(np.asarray(normal, float))
    a = unit(np.cross(n, [1.0, 0, 0]) if abs(n[0]) < .9 else np.cross(n, [0, 1.0, 0]))
    b = np.cross(n, a)
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    ph = np.linspace(0, 2 * np.pi, cross, endpoint=False)
    centre_ring = c[None] + radius * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b)
    # local radial direction outward from ring axis
    rad = unit(centre_ring - c)
    v = (centre_ring[:, None, :] + tube_r * (np.cos(ph)[None, :, None] * rad[:, None, :] + np.sin(ph)[None, :, None] * n)).reshape(-1, 3)
    f = pc.grid_faces(sides, cross, ring=False)
    # grid_faces doesn't wrap columns: build ring faces explicitly
    i, j = np.meshgrid(np.arange(sides), np.arange(cross), indexing="ij")
    jn = (j + 1) % cross
    i2 = (i + 1) % sides
    f = np.concatenate([
        np.stack([i * cross + j, i2 * cross + j, i2 * cross + jn], -1).reshape(-1, 3),
        np.stack([i * cross + j, i2 * cross + jn, i * cross + jn], -1).reshape(-1, 3),
    ])
    if volume(v, f) < 0:
        f = f[:, ::-1]
    return v, f


def solid_voxel_remesh(meshes, voxel_mm=1.0, tri_target=40000):
    """Union closed (possibly thin-walled or overlapping) meshes into ONE watertight
    solid outer envelope via Blender's OpenVDB voxel remesh. Returns (v, f) in mm,
    triangulated with outward winding. Drops internal wall shells and pinhole leaks."""
    import bpy
    vs = []
    fs = []
    off = 0
    for v, f in meshes:
        vs.append(np.asarray(v, float))
        fs.append(np.asarray(f, int) + off)
        off += len(v)
    v0 = np.vstack(vs)
    f0 = np.vstack(fs)
    me = bpy.data.meshes.new("_zz_remesh_in")
    me.from_pydata(v0.tolist(), [], f0.tolist())
    me.update()
    obj = bpy.data.objects.new("_zz_remesh_obj", me)
    bpy.context.scene.collection.objects.link(obj)
    mod = obj.modifiers.new("_zz_remesh_mod", "REMESH")
    mod.mode = "VOXEL"
    mod.voxel_size = voxel_mm
    mod.adaptivity = 0.0
    dg = bpy.context.evaluated_depsgraph_get()
    ev = obj.evaluated_get(dg)
    me_out = bpy.data.meshes.new_from_object(ev)
    bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.meshes.remove(me)
    bm = bmesh.new()
    bm.from_mesh(me_out)
    bpy.data.meshes.remove(me_out)
    bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
    bm.verts.index_update()
    w = np.array([p.co[:] for p in bm.verts], float)
    g = np.array([[p.index for p in t.verts] for t in bm.faces], int)
    bm.free()
    w, g = compact(*weld(w, g))
    if volume(w, g) < 0:
        g = g[:, ::-1]
    if len(g) > tri_target:
        w, g = fewer((w, g), tri_target)
    return w, g

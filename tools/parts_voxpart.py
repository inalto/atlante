"""Voxel-label partition of an organ into non-overlapping closed sub-part meshes.

Every voxel on one shared grid is assigned to at most one zone (by anatomical
priority), masks are eroded apart by one voxel, and smooth iso-surfaces are
extracted from each label's blurred indicator. Pure numpy + parts_common surface
nets; no cone-splitting, no normal-offset welding, no post-hoc vertex pushing.
"""
import bmesh
import numpy as np

import parts_common as pc
from parts_common import compact, weld, volume
from zz_boundary import close_boundary_cycles

D_VERT = np.array([0.0131, 0.0197, 1.0])


def inside_mesh(pts, v, f):
    """Vectorized ray-parity point-in-mesh test (independent of face winding).

    Uses (x, y) column binning: the near-vertical ray drifts only ~3.3 mm per
    100 mm of rise, so triangles are registered into the x/y bins covered by
    their bbox plus a generous drift margin and each point tests only its bin.
    """
    from collections import defaultdict
    pts = np.asarray(pts, float)
    v = np.asarray(v, float)
    f = np.asarray(f, int)
    if not len(pts) or not len(f):
        return np.zeros(len(pts), dtype=bool)
    T = v[f]
    v0, e1, e2 = T[:, 0], T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    d = D_VERT
    tlo = np.minimum(np.minimum(T[:, 0], T[:, 1]), T[:, 2])
    thi = np.maximum(np.maximum(T[:, 0], T[:, 1]), T[:, 2])
    span_z = max(float(thi[:, 2].max() - pts[:, 2].min()), 1.0)
    mx_drift = abs(d[0]) * span_z + 1e-3
    my_drift = abs(d[1]) * span_z + 1e-3
    dx_pad = mx_drift + 2.0
    dy_pad = my_drift + 2.0
    B = 6.0
    bins = defaultdict(list)
    bx0 = np.floor((tlo[:, 0] - dx_pad) / B).astype(int)
    bx1 = np.floor((thi[:, 0] + dx_pad) / B).astype(int)
    by0 = np.floor((tlo[:, 1] - dy_pad) / B).astype(int)
    by1 = np.floor((thi[:, 1] + dy_pad) / B).astype(int)
    for ti in range(len(f)):
        for bx in range(bx0[ti], bx1[ti] + 1):
            for by in range(by0[ti], by1[ti] + 1):
                bins[(bx, by)].append(ti)
    pbx = np.floor(pts[:, 0] / B).astype(int)
    pby = np.floor(pts[:, 1] / B).astype(int)
    bin_lists = {k: np.array(v_, int) for k, v_ in bins.items()}
    h_all = np.cross(np.broadcast_to(d, e2.shape), e2)
    a_all = np.einsum("ij,ij->i", e1, h_all)
    vt_all = np.abs(a_all) > 1e-11
    inv_a = np.where(vt_all, 1.0 / np.where(vt_all, a_all, 1.0), 0.0)
    out = np.zeros(len(pts), dtype=bool)
    # group point indices by bin
    groups = defaultdict(list)
    for pi in range(len(pts)):
        groups[(pbx[pi], pby[pi])].append(pi)
    for key, pidx_list in groups.items():
        tidx = bin_lists.get(key)
        if tidx is None or not len(tidx):
            continue
        t0, t1, t2 = T[tidx, 0], T[tidx, 1], T[tidx, 2]
        tl, th = tlo[tidx], thi[tidx]
        vt_s, ia_s, hh_s = vt_all[tidx], inv_a[tidx], h_all[tidx]
        e1_s, e2_s = e1[tidx], e2[tidx]
        P_all = pts[pidx_list]
        for st in range(0, len(P_all), 96):
            P = P_all[st:st + 96]
            m = ((P[:, None, 0] + mx_drift >= tl[None, :, 0]) & (P[:, None, 0] - mx_drift <= th[None, :, 0]) &
                 (P[:, None, 1] + my_drift >= tl[None, :, 1]) & (P[:, None, 1] - my_drift <= th[None, :, 1]) &
                 (P[:, None, 2] <= th[None, :, 2] + 1e-6))
            kk, mm = np.nonzero(m)
            if len(kk) == 0:
                continue
            s = P[kk] - t0[mm]
            u = ia_s[mm] * np.einsum("ij,ij->i", s, hh_s[mm])
            q = np.cross(s, e1_s[mm])
            vv = ia_s[mm] * np.einsum("ij,ij->i", np.broadcast_to(d, q.shape), q)
            t = ia_s[mm] * np.einsum("ij,ij->i", e2_s[mm], q)
            hit = vt_s[mm] & (t > 1e-9) & (u > 1e-9) & (vv > 1e-9) & (u + vv < 1.0 - 1e-9)
            cnt = np.bincount(kk[hit], minlength=len(P))
            loc = np.asarray(pidx_list[st:st + 96])
            out[loc] = (cnt % 2) == 1
    return out


def _shift_or(m, dx, dy, dz, fill=False):
    out = np.full_like(m, fill)
    n0, n1, n2 = m.shape
    sx0 = slice(max(0, -dx), min(n0, n0 - dx))
    dx0 = slice(max(0, dx), min(n0, n0 + dx))
    sy0 = slice(max(0, -dy), min(n1, n1 - dy))
    dy0 = slice(max(0, dy), min(n1, n1 + dy))
    sz0 = slice(max(0, -dz), min(n2, n2 - dz))
    dz0 = slice(max(0, dz), min(n2, n2 + dz))
    out[dx0, dy0, dz0] = m[sx0, sy0, sz0]
    return out


def erode(m, n=1):
    out = m.copy()
    for _ in range(n):
        r = out
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            r = r & _shift_or(out, dx, dy, dz, fill=False)
        out = r
    return out


def erode26(m, n=1):
    out = m.copy()
    for _ in range(n):
        r = out
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    if dx or dy or dz:
                        r = r & _shift_or(out, dx, dy, dz, fill=False)
        out = r
    return out


def dilate(m, n=1):
    out = m.copy()
    for _ in range(n):
        r = out
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)):
            r = r | _shift_or(out, dx, dy, dz, fill=False)
        out = r
    return out


def blur27(a, passes=1):
    out = a.astype(float)
    for _ in range(passes):
        acc = np.zeros_like(out)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    acc += _shift_or(out, dx, dy, dz, fill=0.0) if False else _shift_or_bool_float(out, dx, dy, dz)
        out = acc / 27.0
    return out


def _shift_or_bool_float(a, dx, dy, dz):
    n0, n1, n2 = a.shape
    out = np.zeros_like(a)
    sx0 = slice(max(0, -dx), min(n0, n0 - dx)); dx0 = slice(max(0, dx), min(n0, n0 + dx))
    sy0 = slice(max(0, -dy), min(n1, n1 - dy)); dy0 = slice(max(0, dy), min(n1, n1 + dy))
    sz0 = slice(max(0, -dz), min(n2, n2 - dz)); dz0 = slice(max(0, dz), min(n2, n2 + dz))
    out[dx0, dy0, dz0] = a[sx0, sy0, sz0]
    return out


def grid_spec(lo, hi, step):
    lo = np.asarray(lo, float)
    hi = np.asarray(hi, float)
    n = np.ceil((hi - lo) / step).astype(int) + 1
    hi_actual = lo + (n - 1) * step
    return lo, hi_actual, n


def grid_pts(lo, n, step):
    ax = [lo[k] + step * np.arange(n[k]) for k in range(3)]
    return np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)


def largest_components(mask, min_vox=30, keep=0):
    """Keep connected components (6-connected) of a 3D bool array above min_vox;
    if keep > 0 keep only largest `keep` of them. Flat-index BFS on padded grid."""
    from collections import deque
    m = np.pad(np.asarray(mask, bool), 1, mode="constant", constant_values=False)
    n = m.shape
    s1, s0 = n[1] * n[2], n[2]
    offsets = (1, -1, s1, -s1, s0, -s0)
    flat = m.ravel()
    seen = np.zeros(len(flat), dtype=bool)
    seeds = np.flatnonzero(flat).tolist()
    comps = []
    for seed in seeds:
        if seen[seed]:
            continue
        seen[seed] = True
        q = deque([seed])
        comp = []
        while q:
            p = q.popleft()
            comp.append(p)
            for off in offsets:
                nb = p + off
                if flat[nb] and not seen[nb]:
                    seen[nb] = True
                    q.append(nb)
        if len(comp) >= min_vox:
            comps.append(comp)
    comps.sort(key=len, reverse=True)
    if keep > 0:
        comps = comps[:keep]
    out = np.zeros(len(flat), dtype=bool)
    for comp in comps:
        out[comp] = True
    return out.reshape(n)[1:-1, 1:-1, 1:-1].copy(), [len(c) for c in comps]


def surface_from_mask(mask, lo, hi, step, tidy=5, max_tris=45000):
    """Closed smooth triangulated surface from a 3D bool mask via blurred indicator
    and surface nets. Guaranteed closed after fan cycle fill."""
    D = blur27(blur27(mask.astype(float), 1), 1)
    # ensure box boundary is outside (positive field)
    D[0, :] = D[-1, :] = 0.0; D[:, 0] = D[:, -1] = 0.0; D[:, :, 0] = D[:, :, -1] = 0.0
    dmax = float(D.max())
    if dmax <= 0:
        raise ValueError("empty mask after blur")
    thr = 0.5 * dmax if dmax < 0.85 else 0.48
    F = thr - D

    def field(p):
        p = np.asarray(p, float)
        x = np.clip((p - lo) / step, 0, np.array(D.shape) - 1.001)
        i = x.astype(int)
        t = x - i
        out = np.zeros(len(p))
        for cx in (0, 1):
            for cy in (0, 1):
                for cz in (0, 1):
                    w = np.prod(np.where(np.array([cx, cy, cz], bool), t, 1.0 - t), axis=1)
                    out += w * F[i[:, 0] + cx, i[:, 1] + cy, i[:, 2] + cz]
        return out

    v, f = pc.isosurface(field, lo, hi, step, tidy=tidy)
    v, f = compact(*weld(np.asarray(v, float), np.asarray(f, int)))
    _, idx = np.unique(np.sort(f, 1), axis=0, return_index=True)
    f = f[np.sort(idx)]
    if zz_n_open(f):
        v, f = close_boundary_cycles(v, f)
    # consistent outward winding (fan-closed already -> topology clean)
    v, f = _orient_closed_clean(v, f)
    if len(f) > max_tris:
        import parts_zz_common as zz
        w, g = zz.fewer((v, f), max_tris)
        if not zz_n_open(g) and len(g):
            v, f = _orient_closed_clean(w, g)
    return v, f


def zz_n_open(f):
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    return int((np.unique(e, axis=0, return_counts=True)[1] == 1).sum())


def _orient_closed_clean(v, f):
    bm = bmesh.new()
    vs = [bm.verts.new(tuple(p)) for p in np.asarray(v, float)]
    for t in np.asarray(f, int).tolist():
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass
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


def partition_organ(envelope_mesh, obstacle_meshes, zone_specs, lo=None, hi=None, step=0.75,
                    obs_margin_vox=1, env_margin_vox=1, zone_gap_vox=1, min_vox=25, min_keep_cm3=0.08,
                    smooth_tidy=5, max_tris=45000):
    """Partition an organ volume into non-overlapping zones.

    envelope_mesh: (v, f) closed outer envelope (zones live strictly inside).
    obstacle_meshes: list of (v, f) closed meshes excluded from all zones (urethra, ducts...).
    zone_specs: ordered list of dicts {name, sdf(p)->array (negative inside candidate region),
                                      keep (max components or 0), min_cm3 (optional)}.
    Labels are assigned by priority on the shared grid; free space and each zone mask
    are eroded apart so no two output meshes can intersect.
    """
    ev, ef = envelope_mesh
    if lo is None or hi is None:
        ev_a = np.asarray(ev, float)
        pad = step * 5.0
        lo = ev_a.min(0) - pad; hi = ev_a.max(0) + pad
    lo, hi, n = grid_spec(lo, hi, step)
    pts = grid_pts(lo, n, step)
    env_occ = inside_mesh(pts, ev, ef).reshape(n)
    free = erode(env_occ, env_margin_vox) if env_margin_vox > 0 else env_occ.copy()
    for ov, of in obstacle_meshes:
        ov_a = np.asarray(ov, float)
        m_pad = step * (obs_margin_vox + 2)
        sub = np.flatnonzero(np.all((pts >= ov_a.min(0) - m_pad) & (pts <= ov_a.max(0) + m_pad), axis=1))
        if not len(sub):
            continue
        occ = np.zeros(len(pts), dtype=bool)
        occ[sub] = inside_mesh(pts[sub], ov, of)
        free &= ~dilate(occ.reshape(n), obs_margin_vox) if obs_margin_vox > 0 else ~occ.reshape(n)
    label = np.zeros(n, dtype=int)
    for idx, spec in enumerate(zone_specs, start=1):
        if "mask" in spec:
            sdf_mask = np.asarray(spec["mask"], bool).reshape(n)
        else:
            sdf_mask = np.asarray(spec["sdf"](pts) < 0, bool).reshape(n)
        cand = (label == 0) & free & sdf_mask
        m = cand.reshape(n)
        m, _ = largest_components(m, min_vox=min_vox, keep=spec.get("keep", 0))
        label[m] = idx
    results = {}
    dropped = []
    for idx, spec in enumerate(zone_specs, start=1):
        zm = label == idx
        if zone_gap_vox > 0:
            zm = erode26(zm, zone_gap_vox)
        zm, _ = largest_components(zm, min_vox=max(min_vox, 20), keep=spec.get("keep", 0))
        cm3 = float(zm.sum()) * (step ** 3) / 1000.0
        min_req = spec.get("min_cm3", min_keep_cm3)
        if cm3 < min_req or not zm.any():
            dropped.append((spec["name"], round(cm3, 3)))
            continue
        v, f = surface_from_mask(zm, lo, hi, step, tidy=smooth_tidy, max_tris=max_tris)
        results[spec["name"]] = (v, f)
    return results, dropped


def fill_interior_voids(solid):
    """Fill enclosed interior cavities of a 3D bool array (solid outer envelope
    with through-tunnels like obturator foramen left open). Uses flat-index
    DFS from border background voxels on a 1-cell-padded bytearray."""
    m = np.pad(np.asarray(solid, bool), 1, mode="constant", constant_values=False)
    n = m.shape
    total = int(np.prod(n))
    visited = bytearray(total)
    s_arr = bytearray(m.ravel().tolist())
    s1, s0 = n[1] * n[2], n[2]
    offsets = (1, -1, s1, -s1, s0, -s0)
    seeds = []
    for a in range(n[0]):
        for b in range(n[1]):
            for c in (0, n[2] - 1):
                seeds.append(a * s1 + b * s0 + c)
    for a in range(n[0]):
        for c in range(n[2]):
            for b in (0, n[1] - 1):
                seeds.append(a * s1 + b * s0 + c)
    for b in range(n[1]):
        for c in range(n[2]):
            for a in (0, n[0] - 1):
                seeds.append(a * s1 + b * s0 + c)
    stack = []
    for s in seeds:
        if not s_arr[s] and not visited[s]:
            visited[s] = 1
            stack.append(s)
    while stack:
        p = stack.pop()
        for off in offsets:
            q = p + off
            if 0 <= q < total and not s_arr[q] and not visited[q]:
                visited[q] = 1
                stack.append(q)
    # visited marks only outside background; all solid + enclosed void voxels stay unvisited
    vis_arr = np.frombuffer(bytes(visited), dtype=np.uint8).astype(bool)
    out = ~vis_arr
    return out.reshape(n)[1:-1, 1:-1, 1:-1].copy()


def partition_multi_labels(prior_specs, obstacle_meshes, lo=None, hi=None, step=1.0,
                           obs_margin_vox=1, min_vox=60, max_tris=40000, tidy=4,
                           interface_gap_vox=1, keep_mode=None):
    """Partition a shared grid into multiple independent closed bones/regions.

    prior_specs: list of {name, meshes: [(v,f), ...], sdf_or_mask optional}.
    Labels are assigned by priority on disjoint free voxels (outside dilated
    obstacles and inside each zone's prior occupancy). Separation between
    different labels is enforced by removing interface voxels only (outer
    surfaces facing air are NOT eroded). Obstacle clearance comes from obstacle
    dilation in free space.
    Returns {name: (v, f)} plus dict of dropped names.
    """
    if lo is None or hi is None:
        all_v = np.vstack([np.asarray(v, float) for s in prior_specs for v, _ in s.get("meshes", [])])
        if lo is None:
            lo = all_v.min(0) - step * 5.0
        if hi is None:
            hi = all_v.max(0) + step * 5.0
    lo, hi, n = grid_spec(lo, hi, step)
    pts = grid_pts(lo, n, step)
    free = np.ones(len(pts), dtype=bool)
    for ov, of in obstacle_meshes:
        ova = np.asarray(ov, float)
        pad = step * (obs_margin_vox + 2)
        sub = np.flatnonzero(np.all((pts >= ova.min(0) - pad) & (pts <= ova.max(0) + pad), axis=1))
        if not len(sub):
            continue
        occ = np.zeros(len(pts), dtype=bool)
        occ[sub] = inside_mesh(pts[sub], ov, of)
        free &= ~dilate(occ.reshape(n), obs_margin_vox).ravel() if obs_margin_vox > 0 else ~occ

    label = np.zeros(n, dtype=int)
    for idx, spec in enumerate(prior_specs, start=1):
        if "mask" in spec:
            prior_m = np.asarray(spec["mask"], bool).reshape(n)
            cand_flat = (label == 0).ravel() & free & prior_m.ravel()
        else:
            cand_idx = np.flatnonzero((label == 0).ravel() & free)
            cpts = pts[cand_idx]
            inside = np.zeros(len(cand_idx), dtype=bool)
            for v, f in spec["meshes"]:
                va = np.asarray(v, float)
                sub = np.flatnonzero(np.all((cpts >= va.min(0) - 1) & (cpts <= va.max(0) + 1), axis=1))
                if len(sub):
                    inside[sub] |= inside_mesh(cpts[sub], v, f)
            prior_m = np.zeros(n, dtype=bool)
            prior_m.ravel()[cand_idx[inside]] = True
            cand_flat = prior_m.ravel()
        m = cand_flat.reshape(n)
        keep = spec.get("keep", 0)
        m, _ = largest_components(m, min_vox=min_vox, keep=keep)
        label[m] = idx

    results = {}
    dropped = []
    for idx, spec in enumerate(prior_specs, start=1):
        own = label == idx
        if interface_gap_vox > 0:
            other = (label > 0) & (label != idx)
            own = own & ~dilate(other, interface_gap_vox)
        keep = spec.get("keep", 0)
        own, _ = largest_components(own, min_vox=min_vox, keep=keep)
        vox_vol = step ** 3 / 1000.0
        cm3 = float(own.sum()) * vox_vol
        if cm3 < spec.get("min_cm3", 0.3) or not own.any():
            dropped.append((spec["name"], round(cm3, 3)))
            continue
        sub = np.argwhere(own)
        s0 = np.maximum(sub.min(0) - 4, 0)
        s1 = np.minimum(sub.max(0) + 5, np.array(own.shape))
        sub_m = own[tuple(slice(s0[k], s1[k]) for k in range(3))]
        lo_s = lo + s0 * step
        hi_s = lo + (s1 - 1) * step
        v, f = surface_from_mask(sub_m, lo_s, hi_s, step, tidy=tidy, max_tris=max_tris)
        results[spec["name"]] = (v, f)
    return results, dropped

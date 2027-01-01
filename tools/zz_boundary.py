"""Manifold-preserving closure of open triangle meshes in Blender bmesh.

Boundary loops are walked by rotating around vertex face fans (never by
arbitrary edge adjacency, which jumps between loops sharing a vertex and
creates non-manifold fan caps). Non-manifold edges (>2 incident faces) are
split into separate boundary loops first, then each loop is capped with its
own centroid fan. Returns numpy (v, f) without re-welding split sheets.
"""
import bmesh
import numpy as np


def _corner_at_vertex(corner, vert):
    f = corner.face
    for l in f.loops:
        if l.vert == vert:
            return l
    return None


def _next_boundary_halfedge(l):
    """For boundary half-edge loop l (l.vert -> l.link_loop_next.vert), return the
    next boundary half-edge corner at vertex l.link_loop_next.vert on the same sheet."""
    start_corner = l.link_loop_next
    v = start_corner.vert
    c = start_corner
    for _ in range(500):
        rad = c.link_loop_radial_next
        if rad is None:
            break
        cn = _corner_at_vertex(rad, v)
        if cn is None or cn == start_corner:
            break
        if len(cn.edge.link_faces) == 1:
            # cn.edge goes from cn.vert (== v) to cn.link_loop_next.vert
            return cn
        c = cn
    return None


def cap_boundary_loops_bmesh(bm):
    """Close every boundary loop of a bmesh with a centroid fan; returns #loops capped."""
    # iterate collecting boundary half-edges not yet visited
    visited = set()
    total = 0
    while True:
        start_l = None
        for e in bm.edges:
            if len(e.link_faces) != 1:
                continue
            for l in e.link_loops:
                if l not in visited:
                    start_l = l
                    break
            if start_l is not None:
                break
        if start_l is None:
            break
        loop_corners = []
        cur = start_l
        ok = True
        for _ in range(200000):
            if cur is None or cur in visited:
                if cur != start_l:
                    ok = False
                break
            visited.add(cur)
            loop_corners.append(cur)
            nxt = _next_boundary_halfedge(cur)
            cur = nxt
            if cur == start_l:
                break
        if not ok or len(loop_corners) < 3:
            continue
        pts = [c.vert.co.copy() for c in loop_corners]
        c = sum(pts, pts[0].copy() * 0.0) / len(pts)
        cv = bm.verts.new(c)
        n = len(loop_corners)
        for j in range(n):
            u = loop_corners[j].vert
            w = loop_corners[(j + 1) % n].vert
            try:
                bm.faces.new([cv, w, u])
            except ValueError:
                pass
        total += 1
    # Fallback for tiny residual loops at pinch points: bmesh holes_fill on
    # remaining boundary edges (cap fan loops above already handled big loops).
    for _ in range(3):
        b_edges = [e for e in bm.edges if len(e.link_faces) == 1]
        if not b_edges:
            break
        bmesh.ops.holes_fill(bm, edges=b_edges, sides=0)
    if total:
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
    return total


def close_and_make_manifold(v, f, max_rounds=6):
    from parts_common import volume
    v = np.asarray(v, float)
    f = np.asarray(f, int)
    if not len(f):
        return v, f
    last_w, last_g = v, f
    for _ in range(max_rounds):
        bm = bmesh.new()
        vs = [bm.verts.new(tuple(p)) for p in v]
        seen = set()
        for t in f.tolist():
            key = tuple(sorted(t))
            if key in seen or t[0] == t[1] or t[1] == t[2] or t[0] == t[2]:
                continue
            seen.add(key)
            try:
                bm.faces.new([vs[int(i)] for i in t])
            except ValueError:
                pass
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        # remove loose faces/edges with 0 link faces
        loose_e = [e for e in bm.edges if len(e.link_faces) == 0]
        if loose_e:
            bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
        # split non-manifold edges so each surface sheet has its own manifold boundary
        for _s in range(4):
            nm = [e for e in bm.edges if len(e.link_faces) > 2]
            if not nm:
                break
            bmesh.ops.split_edges(bm, edges=nm)
            loose_e = [e for e in bm.edges if len(e.link_faces) == 0]
            if loose_e:
                bmesh.ops.delete(bm, geom=loose_e, context="EDGES")
        cap_boundary_loops_bmesh(bm)
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
        bm.verts.index_update()
        w = np.array([p.co[:] for p in bm.verts], float)
        g = np.array([[p.index for p in t.verts] for t in bm.faces if len(t.verts) == 3], int)
        bm.free()
        last_w, last_g = w, g
        e_sorted = np.sort(np.concatenate([g[:, [0, 1]], g[:, [1, 2]], g[:, [2, 0]]]), 1)
        counts = np.unique(e_sorted, axis=0, return_counts=True)[1]
        n_open = int((counts == 1).sum())
        n_nonman = int((counts > 2).sum())
        if n_open == 0 and n_nonman == 0:
            if volume(w, g) < 0:
                g = g[:, ::-1]
            return w, g
        # next round: start from this mesh (already fewer defects); avoid welding across sheets
        v, f = w, g
    if volume(last_w, last_g) < 0:
        last_g = last_g[:, ::-1]
    return last_w, last_g


def close_boundary_cycles(v, f):
    """Backwards-compatible entry point used by parts_voxpart."""
    w, g = close_and_make_manifold(v, f)
    return w, g

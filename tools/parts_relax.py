"""Exact BVHTree-based non-overlap projection for closed parametric anatomical
shapes in Blender. Preserves mesh topology (moves vertices only, optionally
smoothing the displacement field) and verifies with C++ BVHTree.overlap.
"""
import bmesh
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils import Vector

import parts_common as pc
import parts_zz_common as zz
from parts_common import volume, compact, weld


def unit_rows(a):
    n = np.linalg.norm(a, axis=1, keepdims=True)
    return a / np.maximum(n, 1e-12)


def orient_outward_closed(v, f):
    """Consistent outward winding on a closed manifold mesh (splits non-manifold
    edges, caps boundary loops per face-fan half-edge walk, never re-welds sheets)."""
    from zz_boundary import close_and_make_manifold
    return close_and_make_manifold(v, f)


class Ob:
    """Cached BVH + closed/open flag for an obstacle or envelope surface."""

    def __init__(self, v, f, closed=None):
        if closed is None:
            closed = (zz.n_open(np.asarray(f, int)) == 0)
        v, f = np.asarray(v, float), np.asarray(f, int)
        if closed:
            v, f = orient_outward_closed(v, f)
        self.v, self.f = v, f
        self.closed = closed
        self.b = BVHTree.FromPolygons(v.tolist(), f.tolist(), all_triangles=True)


def bvh_overlap(v1, f1, b2):
    b1 = BVHTree.FromPolygons(np.asarray(v1, float).tolist(), np.asarray(f1, int).tolist(), all_triangles=True)
    return len(b1.overlap(b2.b))


def adjacency(nv, f):
    adj = [set() for _ in range(nv)]
    for a, b, c in np.asarray(f).tolist():
        adj[a].update((b, c)); adj[b].update((a, c)); adj[c].update((a, b))
    return [np.fromiter(s, dtype=int) for s in adj]


def relax(v, f, avoid=(), inside_env=(), margin=0.35, rounds=60, disp_smooth=0, step_cap=0.7, verbose=False):
    """Project vertices clear of `avoid` obstacles to signed distance >= margin
    and inside `inside_env` closed envelopes to inner depth >= margin.
    Topology is unchanged; displacement smoothing keeps faces from folding."""
    v = np.asarray(v, float).copy()
    f = np.asarray(f, int)
    avoid = [o if isinstance(o, Ob) else Ob(*o) for o in avoid]
    inside_env = [o if isinstance(o, Ob) else Ob(*o) for o in inside_env]
    adj = adjacency(len(v), f)
    best_v = v.copy()
    best_cost = None

    def cost_of(vv):
        # exact C++ triangle-triangle overlap count (touching surfaces counted as contact)
        c = 0
        for ob in avoid:
            c += bvh_overlap(vv, f, ob) * 10
        for env in inside_env:
            c += bvh_overlap(vv, f, env) * 10
        return c

    best_cost = cost_of(v)
    for rnd in range(rounds):
        disp = np.zeros_like(v)
        for ob in avoid:
            b = ob.b
            margin_now = margin * (1.0 if rnd < rounds - 8 else 1.15)
            for i in range(len(v)):
                p = v[i]
                h = b.find_nearest([float(p[0]), float(p[1]), float(p[2])])
                if h[0] is None:
                    continue
                q = np.array(h[0][:]); n = np.array(h[1][:])
                n = n / max(float(np.linalg.norm(n)), 1e-12)
                sd = float(np.dot(p - q, n))
                if ob.closed:
                    if sd < margin_now:
                        # project out to margin_now; limit single jump to avoid tearing
                        step = (margin_now - sd)
                        disp[i] += n * step
                else:
                    if abs(sd) < margin_now:
                        sgn = 1.0 if sd >= 0 else -1.0
                        disp[i] += n * (sgn * margin_now - sd)
        for env in inside_env:
            b = env.b
            for i in range(len(v)):
                p = v[i]
                h = b.find_nearest([float(p[0]), float(p[1]), float(p[2])])
                if h[0] is None:
                    continue
                q = np.array(h[0][:]); n = np.array(h[1][:])
                n = n / max(float(np.linalg.norm(n)), 1e-12)
                sd = float(np.dot(p - q, n))  # negative inside envelope
                if sd > -margin:
                    disp[i] -= n * (sd + margin)
        # smooth displacement field (prevents spiky triangle folds)
        ds = disp.copy()
        if disp_smooth > 0:
            for _ in range(disp_smooth):
                acc = ds.copy()
                cnt = np.ones(len(ds))
                for i, nb in enumerate(adj):
                    if len(nb):
                        acc[i] += ds[nb].mean(axis=0) * 1.0
                        cnt[i] += 1.0
                ds = acc / cnt[:, None]
        # cap per-vertex displacement per round so neighbouring faces do not tear
        norm_d = np.linalg.norm(ds, axis=1)
        over = norm_d > step_cap
        if np.any(over):
            ds[over] *= (step_cap / norm_d[over])[:, None]
        v = v + ds
        c = cost_of(v)
        if best_cost is None or c <= best_cost:
            best_cost = c
            best_v = v.copy()
        if verbose and (rnd % 5 == 0 or rnd == rounds - 1):
            print(f"   relax rnd {rnd}: cost={c} best={best_cost} max_move={norm_d.max():.2f}", flush=True)
        if c == 0 and rnd > 6:
            break
    return best_v, f, best_cost


def overlap_matrix(parts):
    """parts: dict name -> (v, f) -> pairwise overlap counts dict."""
    bs = {k: BVHTree.FromPolygons(np.asarray(v, float).tolist(), np.asarray(f, int).tolist(), all_triangles=True)
          for k, (v, f) in parts.items()}
    names = list(parts)
    out = {}
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            n = len(bs[names[i]].overlap(bs[names[j]]))
            if n:
                out[(names[i], names[j])] = n
    return out

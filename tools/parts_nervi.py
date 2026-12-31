"""Peripheral nerves, ganglia and autonomic plexuses missing from Z-Anatomy.

    blender -b --factory-startup --python tools/parts_nervi.py -- [--only WORD]

Method: a nerve is a line of control points read off the Z-Anatomy
neighbours (foramina, vessels, muscles), pushed out of the bones, vessels and
organs it runs along (`route`) or laid on a surface (`drape`), then swept as a
tapering tube; branches leave tangentially from inside their parent. Ganglia
and flat plexuses are iso-surfaces of blended distance fields. Orbit: the
BodyParts3D nerves, registered on the eye muscles both models have.

The obstacles are the shapes the atlas shows: where another area has remade
an organ (build-data/raw_<area>), its version is used instead of the
Z-Anatomy one. Run this script after the other areas.

NERVI_CHECK=1 lists, for every part, the structures its surface sinks into.
"""

import os
import sys
import time

import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import (Parts, Raw, Surf, blend, bp3d, clip, close, isosurface, join, register, resample,  # noqa: E402
                          sd_ellipsoid, sd_tube, spline, tube, union, unit)

P = Parts("nervi", "parts_nervi.py")
R = P.R
T0 = time.time()


# ------------------------------------------------------------------ tools

OTHER = {}


def others():
    """Meshes of the other areas by object name. Their folders may be in the
    middle of a rewrite, so an incomplete one is read again."""
    root = os.path.join(P.R.root, "..")
    for area in ("digestivo", "encefalo", "muscoli", "testa", "torace", "urogenitale", "vasi"):
        d = os.path.join(root, "raw_" + area)
        for k in range(12):
            try:
                raw = Raw(d)
                last = max(raw.by.values(), key=lambda o: o["offset"])
                if last["offset"] + last["vcount"] * 24 + last["tcount"] * 12 == len(raw.raw):
                    OTHER.update({n: raw for n in raw.by})
                    break
            except (OSError, ValueError):
                pass
            if not os.path.isdir(d):
                break
            time.sleep(10)
        else:
            raise SystemExit("incomplete export: " + d)


def S(name):
    """The surface the atlas shows under this name."""
    return OTHER[name].surf(name) if name in OTHER else R.surf(name)


def have(name):
    return name in OTHER or name in R.by


P.R.root = next((a for f, a in zip(sys.argv, sys.argv[1:]) if f == "--raw"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "build-data", "raw"))
others()
CAVERN = ("Left corpus cavernosum of penis", "Right corpus cavernosum of penis", "Corpus spongiosum of penis")


_groups = {}


def G(*names):
    """One surface out of several objects."""
    if names not in _groups:
        _groups[names] = S(names[0]) if len(names) == 1 else union(*[S(n) for n in names])
        _groups[names].each = [S(n) for n in names]
    return _groups[names]


CERV = ["Atlas (C1)", "Axis (C2)"] + ["Vertebra C%d" % i for i in range(3, 8)]
THOR = ["Vertebra T%d" % i for i in range(1, 13)]
LUMB = ["Vertebra L%d" % i for i in range(1, 6)]
LEV = ["C2", "C3", "C4", "C5", "C6", "C7"] + ["T%d" % i for i in range(1, 13)] + ["L%d" % i for i in range(1, 6)] + ["S1"]
DISC = ["Intervertebral disc %s-%s" % (a, b) for a, b in zip(LEV[:-1], LEV[1:])]
SPINE = tuple(CERV + THOR + LUMB + ["Sacrum", "Coccyx"] + DISC)


def lines(name, k=6, raw=None):
    """Centre lines (and radii) of the tubes of a Z-Anatomy curve object,
    whose vertices come ring after ring. `raw`: export to read (Z-Anatomy)."""
    raw = raw or R
    o = raw.by[name]
    a, n, t = o["offset"], o["vcount"], o["tcount"]
    v = np.frombuffer(raw.raw[a:a + n * 12], "<f4").reshape(-1, 3).astype(float) * 1000
    f = np.frombuffer(raw.raw[a + n * 24:a + n * 24 + t * 12], "<u4").reshape(-1, 3).astype(int)
    lab = np.arange(n)
    while True:
        m = lab[f].min(1)
        new = lab.copy()
        for j in range(3):
            np.minimum.at(new, f[:, j], m)
        new = new[new]
        if (new == lab).all():
            break
        lab = new
    out = []
    for c in np.unique(lab):
        w = v[lab == c]
        if len(w) % k or len(w) < 3 * k:
            continue  # caps
        r = w.reshape(-1, k, 3)
        m = r.mean(1)
        out.append((m, np.linalg.norm(r - m[:, None], axis=2).mean(1)))
    return out


def line(name, start, end=None):
    """The centre line of `name` that begins nearest to `start` (and ends
    nearest to `end`)."""
    def cost(c):
        a = np.linalg.norm(c[0] - start) + (0 if end is None else np.linalg.norm(c[-1] - end))
        b = np.linalg.norm(c[-1] - start) + (0 if end is None else np.linalg.norm(c[0] - end))
        return min(a, b), b < a
    best = min(lines(name), key=lambda x: cost(x[0])[0])
    flip = cost(best[0])[1]
    return best[0][::-1] if flip else best[0]


def length(c):
    return np.r_[0, np.cumsum(np.linalg.norm(np.diff(c, axis=0), axis=1))]


def dense(ctrl, step=2.0):
    ctrl = np.asarray(ctrl, float)
    n = max(4, int(length(ctrl)[-1] * 1.05 / step) + 1)
    return spline(ctrl, n)


def outward(s):
    """-1 for the few vessels whose faces are wound inside out."""
    if not hasattr(s, "turn"):
        a, b, c = [s.v[s.f[:, k]] - s.v.mean(0) for k in range(3)]
        s.turn = -1 if np.einsum("ij,ij->i", a, np.cross(b, c)).sum() < 0 else 1
        if s.turn < 0:
            print("  wound inside out: %.0f %.0f %.0f" % tuple(s.v.mean(0)))
    return s.turn


def push(c, obst, limit=2.5):
    """Displacement that takes the points of `c` to their clearance."""
    out = np.zeros_like(c)
    # Overlapping bodies are tested one by one: the inner walls of a union
    # would push the wrong way.
    for s, gap in [(q, g) for s, g in obst for q in getattr(s, "each", [s])]:
        lo, hi = s.v.min(0) - gap, s.v.max(0) + gap
        turn = outward(s)
        for i in np.flatnonzero(((c > lo) & (c < hi)).all(1)):
            p = c[i] + out[i]
            q, n, d = s.near(p)
            n = n * turn
            sd = d if (p - q) @ n >= 0 else -d
            if sd < gap:
                m = (q + n * gap) - p
                out[i] += m * min(1, limit / max(np.linalg.norm(m), 1e-9))
    return out


def route(ctrl, obst=(), step=2.0, rounds=16, ends=(True, True), soft=5):
    """Smooth line through the control points, moved clear of the obstacles
    [(Surf, gap mm)]; only the displacement is smoothed, so the course drawn
    by the control points is kept. `ends`: the end points stay put."""
    c0 = dense(ctrl, step)
    d = np.zeros_like(c0)
    w = np.ones(len(c0))
    ramp = np.minimum(1, np.arange(len(c0)) / 3)
    if ends[0]:
        w = np.minimum(w, ramp)
    if ends[1]:
        w = np.minimum(w, ramp[::-1])
    w = w[:, None]
    for k in range(rounds):
        d = d + push(c0 + d, obst) * w
        if k < rounds - 2:
            e = d.copy()
            for _ in range(4 if k < rounds // 2 else 2):
                e[1:-1] = .5 * e[1:-1] + .25 * (e[:-2] + e[2:])
            d = np.where(np.linalg.norm(e, axis=1, keepdims=True) > .05, e, 0) * w
    c = c0 + d
    for _ in range(soft):
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
    return c


def drape(ctrl, surf, lift, step=2.0, rounds=8, ends=(True, True), soft=0):
    """Line laid on a surface, `lift` mm above it."""
    c = dense(ctrl, step)
    a, b = c[0].copy(), c[-1].copy()
    for _ in range(rounds):
        for i in range(len(c)):
            q, n, d = surf.near(c[i])
            c[i] = q + n * lift
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
        if ends[0]:
            c[0] = a
        if ends[1]:
            c[-1] = b
    for _ in range(soft):
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])
    return c


def at(c, u):
    """Point of the line at the share `u` of its length."""
    s = length(c)
    return np.array([np.interp(u * s[-1], s, c[:, k]) for k in range(3)])


def near_z(c, z):
    return int(np.argmin(np.abs(c[:, 2] - z)))


def cut_line(c, u0, u1):
    s = length(c)
    return resample(np.vstack([at(c, u0), c[(s > u0 * s[-1]) & (s < u1 * s[-1])], at(c, u1)]), max(4, int((u1 - u0) * s[-1] / 1.5)))


def leave(c, u, back=2.5):
    """Two points to begin a branch of `c` with: it starts inside the parent
    and leaves along it."""
    s = length(c)[-1]
    return [at(c, max(0, u - back / s)), at(c, u)]


def nerve(c, r0, r1=None, sides=10, **kw):
    """Tapering tube along a dense line."""
    r1 = r0 if r1 is None else r1
    u = length(c) / length(c)[-1]
    kw.setdefault("step", max(1.0, min(2.2, 1.6 * min(r0, 1.4))))
    return tube(c, r0 + (r1 - r0) * u, sides=sides, **kw)


def bead(c, u, half, r, r_end, flat=1.0, up=None, sides=12):
    """Spindle-shaped ganglion on the line `c` around the share `u`."""
    s = length(c)[-1]
    p = cut_line(c, max(0, u - half / s), min(1, u + half / s))
    t = np.linspace(-1, 1, len(p))
    return tube(p, r_end + (r - r_end) * (1 - t ** 2) ** 1.3, sides=sides, step=min(1.0, half / 6), flat=flat, up=up)


def sd_ribbon(points, radius, normal, flat):
    """Flat cord: `radius` = half width per point, squeezed along `normal`."""
    p, r = np.asarray(points, float), np.broadcast_to(np.asarray(radius, float), (len(points),))
    n = unit(np.broadcast_to(np.asarray(normal, float), p.shape).copy())

    def f(x):
        best = np.full(len(x), 4.0)
        for a, b, ra, rb, na, nb in zip(p[:-1], p[1:], r[:-1], r[1:], n[:-1], n[1:]):
            d = b - a
            w = max(ra, rb) + 4
            near = np.flatnonzero(((x > np.minimum(a, b) - w) & (x < np.maximum(a, b) + w)).all(1))
            if not len(near):
                continue
            y = x[near]
            t = np.clip((y - a) @ d / max(d @ d, 1e-12), 0, 1)[:, None]
            e = y - a - t * d
            m = unit(na + t * (nb - na))
            h = np.einsum("ij,ij->i", e, m)[:, None]
            rr = ra + (rb - ra) * t[:, 0]
            k = np.linalg.norm(e - h * m + h * m / flat, axis=1)
            # first-order distance of the elliptical section
            g = np.linalg.norm(e - h * m + h * m / flat ** 2, axis=1) / np.maximum(k, 1e-6)
            best[near] = np.minimum(best[near], (k - rr) / np.maximum(g, 1))
        return best
    return f


def blob(field, points, margin, step):
    p = np.vstack(points)
    v, f = isosurface(field, p.min(0) - margin, p.max(0) + margin, step)
    # Two-way smoothing takes off the grid pattern and keeps the size.
    e = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1), axis=0)
    n = np.bincount(e.ravel(), minlength=len(v))[:, None]
    for k in range(16):
        s = np.zeros_like(v)
        np.add.at(s, e[:, 0], v[e[:, 1]])
        np.add.at(s, e[:, 1], v[e[:, 0]])
        v = v + (.5 if k % 2 == 0 else -.52) * (s / np.maximum(n, 1) - v)
    return v, f


def ganglion(points, radii, k=2.0, step=.5):
    """Lobed ganglion: `radii` = (rx, ry, rz, axes or None) per point."""
    fs = [sd_ellipsoid(c, r[:3], r[3] if len(r) > 3 else None) for c, r in zip(points, radii)]
    m = max(max(r[:3]) for r in radii) + 1.5
    return blob(blend(k, *fs) if len(fs) > 1 else fs[0], [np.asarray(points, float)], m, step)


def section(s, z):
    """Points where a surface crosses the height z."""
    t = s.v[s.f]
    d = t[:, :, 2] - z
    k = (d.min(1) < 0) & (d.max(1) >= 0)
    t, d, out = t[k], d[k], []
    for a, b in ((0, 1), (1, 2), (2, 0)):
        m = (d[:, a] < 0) != (d[:, b] < 0)
        out.append(t[m, a] + (d[m, a] / (d[m, a] - d[m, b]))[:, None] * (t[m, b] - t[m, a]))
    return np.concatenate(out)


def frame(normal, along):
    """Axes (along, across, normal) for a flat ellipsoid on a surface."""
    n = unit(np.asarray(normal, float))
    a = np.asarray(along, float)
    a = unit(a - n * (a @ n))
    return [a, np.cross(n, a), n]


def m3(s, pts):
    """Mirrors control points for the right side (s = -1)."""
    return np.asarray(pts, float) * [s, 1, 1]


def sd(name, s):
    return name + (".l" if s > 0 else ".r")


CHECK = os.environ.get("NERVI_CHECK")
_all = []


def check(name, v):
    """Structures that hold more than 3 % of the vertices deeper than 0.6 mm."""
    if not _all:
        for n, o in R.by.items():
            if o["kind"].startswith("attach") or not o.get("vcount"):
                continue
            c = " ".join(o["collections"])
            if "Fascia" in c or "nerv" in n.lower() or c.startswith("9") or "Nervous" in c and "Sense" not in n:
                continue
            _all.append(n)
        check.box = {n: (S(n).v.min(0), S(n).v.max(0)) for n in _all}
    q = v[::max(1, len(v) // 500)]
    hit = []
    for n in _all:
        lo, hi = check.box[n]
        k = ((q > lo) & (q < hi)).all(1)
        if k.sum() < .02 * len(q):
            continue
        s, c, deep = S(n), 0, 0
        for p in q[k]:
            a, m, d = s.near(p)
            if d > .6 and (p - a) @ m < 0 and s.inside(p):
                c += 1
                deep = max(deep, d)
        if c > .03 * len(q):
            hit.append("%s %d%% %.1f" % (n, 100 * c / len(q), deep))
    if hit:
        print("      in:", "; ".join(hit), flush=True)


def put(base, mesh, like, desc, it, la, region, **kw):
    kw.setdefault("tissue", "Nerve")
    P.add(base, mesh, like, desc, name_it=it, name_la=la, region=region, system="Nervi", **kw)
    if CHECK and P.list and P.list[-1]["base"] == base:
        for p in P.list[-(2 if kw.get("both_sides") else 1):]:
            check(p["name"], p["v"])


def wanted(*words):
    """False when --only asks for something else (saves building helpers)."""
    return not P.only or any(a.lower() in w.lower() for a in P.only for w in words)


# ------------------------------------------------------------------ vagus, larynx, phrenic nerve

def oesophagus():
    """Centre and half axes of the oesophagus by height."""
    s = S("Oesophagus")
    zs = np.arange(1202, 1470, 4.0)
    c = []
    for z in zs:
        q = section(s, z)
        lo, hi = q.min(0), q.max(0)
        c.append([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (hi[0] - lo[0]) / 2, 4.6])
    c = np.array(c)
    for _ in range(3):
        c[1:-1] = .5 * c[1:-1] + .25 * (c[:-2] + c[2:])

    def e(deg, z, lift=.7):
        x, y, a, b = [np.interp(z, zs, c[:, k]) for k in range(4)]
        t = np.radians(deg)
        return [x + (a + lift) * np.cos(t), y + (b + lift) * np.sin(t), z]
    return e


def vagus():
    if not wanted("Vagus", "vagal", "oesophageal plexus", "laryngeal", "Cardiac plexus"):
        return
    oes = oesophagus()
    vag = {}
    great = G("Aortic arch", "Thoracic aorta", "Ascending aorta")
    root_l = G("Left pulmonary artery", "Left main bronchus", "Left inferior lobar bronchus")
    root_r = G("Right pulmonary artery", "Right main bronchus", "Azygos vein")
    for s in (1, -1):
        old = line(sd("Vagus nerve (X)", s), [s * 4, 15, 1572], [5, 42, 1347] if s > 0 else [19, -43, 1128])
        head = old[:near_z(old, 1484) + 1][::2]
        med = S(sd("Medulla oblongata", s))  # it starts at the surface of the medulla
        i = max(j for j in range(len(old) // 4) if med.inside(old[j]))
        head = np.vstack([old[i + 1] + unit(old[i] - old[i + 1]) * min(med.near(old[i + 1])[2] + .3, 3), old[i + 1:near_z(old, 1484) + 1][::2]])
        # Between carotid and jugular, clear of the thyroid lobe.
        mid = m3(s, [[24.4, -4, 1474], [25.4, -5.2, 1463], [25.2, -4.6, 1452], [24.3, -5.6, 1442], [23.2, -6.5, 1433]])
        neck = [(S("Thyroid gland"), 3.4), (S("Left common carotid artery" if s > 0 else "Right common carotid artery"), 1.2),
                (S(sd("Internal jugular vein", s)), 1.2)]
        if s > 0:
            low = [[22.2, -6.3, 1425], [22, -3, 1408], [27, -1, 1396], [31.5, 0, 1385], [33.5, 8, 1373], [33, 18, 1362],
                   [28, 25, 1346], [17, 25.5, 1335], oes(-35, 1326), oes(-62, 1318)]
            ob = [(great, 1.5), (root_l, 1.4), (S("Left common carotid artery"), 1.3), (S("Left subclavian artery"), 1.3)]
            ob = [(S("Superior lobe of left lung"), .4)] + ob
        else:
            low = [[-22.8, -7.5, 1426], [-23, -9.3, 1416.5], [-20.5, -3.5, 1403], [-17, 1, 1388], [-13.5, 8, 1373], [-14, 23, 1359],
                   [-13, 28, 1346], oes(150, 1332), oes(128, 1320)]
            ob = [(root_r, 1.4), (S("Trachea"), 1.3), (S("Brachiocephalic trunk"), 1.3), (S("Right subclavian artery"), 1.3),
                  (S("Right common carotid artery"), 1.3), (S("Right brachiocephalic vein"), 1.3)]
        c = np.vstack([head[:-1], route(np.vstack([head[-3:], mid, low]), neck + ob)[3:]])
        c = np.vstack([c[:6], route(c[6:], [])])
        vag[s] = c
        n = len(c)
        r = np.interp(np.arange(n), [0, 10, 22, 30, 40, n], [.35, .9, 1.9, 1.3, 1.15, 1.0])  # inferior ganglion below the skull
        parts = [tube(c, r, sides=12, step=1.6)]
        for a, q in lines(sd("Vagus nerve (X)", s)):
            if len(a) == len(old) or (s < 0 and a[:, 2].max() < 1300):
                continue
            inner = [j for j in range(len(a)) if a[j, 2] > 1540 and med.inside(a[j])]
            if len(inner) > len(a) - 3:
                continue  # rootlets drawn inside the medulla
            if inner:
                keep = np.arange(inner[-1], len(a)) if inner[0] == 0 else np.arange(0, inner[0] + 1)
                a, q = a[keep], q[keep]
            if 1430 < a[:, 2].mean() < 1510:  # cardiac branches: beside the carotid, not in it
                a = a if np.linalg.norm(c - a[0], axis=1).min() < np.linalg.norm(c - a[-1], axis=1).min() else a[::-1]
                a = np.vstack([[c[int(np.argmin(np.linalg.norm(c - a[0], axis=1)))]], a[1:]])
                a = route(a[::2] if len(a) > 8 else a, neck, 1.5, ends=(True, False), soft=2)
            parts.append(nerve(a, q[0] + .05, q[-1] + .05, sides=8, step=1.2))
        name = "Vagus nerve (X)"
        put(name, join(*parts), sd(name, s),
            "Decimo nervo cranico. Esce dal foro giugulare, scende nel collo fra carotide e vena giugulare interna, passa dietro la radice del polmone "
            + ("dopo aver incrociato il lato sinistro dell'arco aortico" if s > 0 else "dopo aver incrociato davanti l'arteria succlavia destra")
            + " e raggiunge l'esofago. Porta fibre parasimpatiche a cuore, polmoni e apparato digerente e muove i muscoli di faringe e laringe.",
            "Nervo vago (X)", "Nervus vagus (X)", "Testa", side="l" if s > 0 else "r", replaces=[sd(name, s)])

    # Oesophageal plexus: both vagi break up into a net round the oesophagus.
    net = [[(-62, 1318), (-72, 1306), (-58, 1290), (-96, 1268), (-78, 1250), (-88, 1236)],
           [(-50, 1322), (-18, 1304), (2, 1288), (-28, 1268), (-62, 1250), (-84, 1238)],
           [(-10, 1300), (10, 1286), (50, 1273), (84, 1254), (95, 1237)],
           [(-70, 1309), (-118, 1293), (-142, 1272), (-112, 1253), (-88, 1238)],
           [(128, 1320), (118, 1308), (98, 1290), (116, 1268), (92, 1250), (95, 1236)],
           [(140, 1326), (178, 1306), (198, 1286), (228, 1268), (250, 1252), (268, 1239)],
           [(120, 1311), (72, 1297), (48, 1280), (20, 1262), (-25, 1246), (-75, 1238)],
           [(196, 1288), (166, 1272), (132, 1256), (100, 1240)],
           [(-96, 1268), (-70, 1262), (-28, 1268)]]
    rad = [.85, .65, .55, .65, .85, .7, .55, .5, .45]
    lift = 1.0
    put("Oesophageal plexus", join(*[nerve(dense([oes(a, z, lift) for a, z in w], 1.6), q, sides=8, step=1.5) for w, q in zip(net, rad)]),
        "Vagus nerve (X).l",
        "Rete nervosa attorno alla parte bassa dell'esofago toracico, formata dai due nervi vaghi con fibre del simpatico. "
        "Verso il diaframma si raccoglie nei tronchi vagali anteriore e posteriore e regola movimenti e secrezioni dell'esofago.",
        "Plesso esofageo", "Plexus oesophageus", "Torace")

    # Vagal trunks and gastric branches.
    st = S("Stomach")
    hiatus = [(G("Thoracic aorta", "Abdominal aorta"), 1.0)]
    liver = [(S("Liver"), .7)]
    front = np.vstack([dense([oes(-88, 1239, lift), oes(-86, 1226, lift), oes(-80, 1212, lift), oes(-66, 1203, lift)], 1.6),
                       route(drape([[13, -26.5, 1194], [14, -27, 1186], [18, -31, 1178], [24.5, -39, 1170], [26.5, -48, 1163], [24, -59, 1157], [17, -69, 1151],
                                    [5, -77, 1146]], st, .9, ends=(False, False)), liver)])
    front = route(front[::3], liver + [(st, 1.2)], 1.6, soft=2)
    gast = [route(drape(np.vstack([leave(front, u), w]), st, 1.1, ends=(True, False)), liver, 1.2, ends=(True, False), soft=1) for u, w in (
        (.72, [[27, -70, 1157], [32, -80, 1152.5], [38, -87, 1147], [44, -91, 1140]]),
        (.82, [[17, -78, 1151], [20, -86, 1145], [23, -91, 1136]]),
        (.92, [[7, -82, 1144], [8, -88, 1138], [8, -91, 1130]]))]

    def on_front(g):
        """The stomach is a wall with a lumen: seen from above in front, no point may lie behind its outer face."""
        d = Vector((-.12, .62, -.78)).normalized()
        g = dense(g, 1.2)
        for _ in range(8):
            g[1:-1] = .5 * g[1:-1] + .25 * (g[:-2] + g[2:])
            for i in range(6, len(g)):
                h = st.b.ray_cast(Vector(g[i]) - d * 60, d)
                if h[0] is not None and -.6 < 60 - h[3] < 20:
                    g[i] = np.array(h[0]) - np.array(d) * .7
        return g
    gast = [on_front(g) for g in gast]
    put("Anterior vagal trunk", join(nerve(front, 1.05, .5), *[nerve(g, .55, .3, sides=8) for g in gast]), "Vagus nerve (X).l",
        "Continuazione soprattutto del vago sinistro: nasce dal plesso esofageo, attraversa lo iato del diaframma davanti all'esofago "
        "e segue la piccola curvatura con rami per la parete anteriore dello stomaco.",
        "Tronco vagale anteriore", "Truncus vagalis anterior", "Addome")
    back = route([oes(95, 1238, lift), oes(90, 1226, lift), oes(84, 1212, lift), [12, -7.5, 1203], [20, -2, 1209], [33, -2, 1216]],
                 hiatus + [(st, .8)])
    old = [a for a, _ in lines("Vagus nerve (X).r") if a[:, 2].max() < 1300 or len(a) > 120]
    main = max(old, key=len)
    main = main[int(np.argmin(np.linalg.norm(main - [33, -2, 1216], axis=1))):]
    parts = [nerve(back, 1.05, .8)]
    for a in [main] + [a for a in old if len(a) < 100]:
        if a[:, 0].min() < 0:
            continue  # ran through the aorta: replaced by the coeliac branch below
        if a[-1, 2] < 1126 and a[:, 0].max() < 40:
            a = a[a[:, 2] > 1146]
        if len(a) < 4:
            continue
        a = drape(a[::2] if len(a) > 12 else a, st, .6, ends=(False, False))
        parts.append(nerve(a, .6, .3, sides=8))
    coel = route(np.vstack([leave(back, .62), [[13, -13, 1190], [15, -17, 1178], [16, -21, 1166], [17, -22, 1155]]]),
                 hiatus + [(S("Diaphragm"), .8)])
    put("Posterior vagal trunk", join(*parts, nerve(coel, .8, .5)), "Vagus nerve (X).r",
        "Continuazione soprattutto del vago destro: attraversa lo iato del diaframma dietro l'esofago, dà rami alla parete posteriore "
        "dello stomaco e un grosso ramo al plesso celiaco.",
        "Tronco vagale posteriore", "Truncus vagalis posterior", "Addome")

    # Recurrent laryngeal nerves: two different courses, one per side.
    tube_wall = [(S("Trachea"), .75), (S("Oesophagus"), .75)]
    for s in (1, -1):
        v = vag[s]
        up = [[10, 7, 1420], [10.5, 3, 1436], [11, -.5, 1450], [11.5, -1.5, 1460], [10.5, -1, 1467], [9, -1.5, 1472]]
        if s > 0:
            i = near_z(v, 1379)
            c = route(np.vstack([v[i - 1:i + 1], [[29.5, 10, 1370], [21, 13, 1366.3], [12.5, 14, 1368.5], [9.5, 15, 1379], [9.5, 13.5, 1393],
                                                 [10, 11, 1406]], up]), [(S("Aortic arch"), 1.0)] + tube_wall)
        else:
            i = int(np.argmin(np.linalg.norm(v - [-23, -9, 1416], axis=1)))
            c = route(np.vstack([v[i - 1:i + 1], [[-25, -7.5, 1411.3], [-25, -1, 1410.6], [-20.5, 4.5, 1413]], m3(-1, up)]),
                      [(S("Right subclavian artery"), 1.0)] + tube_wall)
        ob = [(S("Thyroid gland"), .5), (S("Cricoid cartilage"), .5)] + tube_wall
        c = np.vstack([c[:4], route(c[4:], ob, rounds=6)[1:]])
        k = near_z(c, 1430) if s < 0 else near_z(c[len(c) // 2:], 1430) + len(c) // 2
        tw = [nerve(route(np.vstack([leave(c, u), at(c, u) + np.array(w)]), [], 1.0), .4, .25, sides=8)
              for u, w in ((.62, [s * -3, -3, 7]), (.74, [s * -3, 4, 6]), (.86, [s * -3, 3, 5]))]
        del k
        put("Recurrent laryngeal nerve", join(nerve(c, .85, .6), *tw), sd("Vagus nerve (X)", s),
            ("Ramo del vago sinistro che gira sotto l'arco dell'aorta, a lato del legamento arterioso, " if s > 0 else
             "Ramo del vago destro che gira sotto l'arteria succlavia destra ")
            + "e risale fra trachea ed esofago, dietro la tiroide. Entra nella laringe dietro l'articolazione cricotiroidea e muove tutti i suoi "
              "muscoli intrinseci tranne il cricotiroideo.",
            "Nervo laringeo ricorrente", "Nervus laryngeus recurrens", "Collo", side="l" if s > 0 else "r", parent=sd("Vagus nerve (X)", s))

    v = vag[1]
    ob = [(S("Internal carotid artery.l"), .9), (S("External carotid artery.l"), .9), (S("Hyoid bone"), .8), (S("Thyroid cartilage"), .6),
          (S("Laryngopharynx"), .5), (S("Longus capitis muscle.l"), .8)]
    sup = route(np.vstack([v[near_z(v, 1556) - 1:near_z(v, 1556) + 1],
                           [[24.5, 0, 1548], [23, -3, 1535], [23, -6, 1520], [23.5, -8, 1511]]]), ob)
    put("Superior laryngeal nerve", nerve(sup, .85, .75), "Vagus nerve (X).l",
        "Ramo che lascia il vago sotto la base del cranio, scende accanto alla faringe dietro la carotide interna e, all'altezza dell'osso ioide, "
        "si divide in un ramo interno e uno esterno.",
        "Nervo laringeo superiore", "Nervus laryngeus superior", "Collo", both_sides=True, parent="Vagus nerve (X).l")
    inn = route(np.vstack([sup[-2:], [[23, -14, 1505], [20.5, -19, 1500], [16.5, -21, 1497], [12.5, -18, 1494]]]), ob)
    tw = [nerve(dense(np.vstack([leave(inn, u), e]), 1), .35, .22, sides=8) for u, e in (
        (.82, [[15.5, -16, 1500], [12.5, -11, 1503]]), (.93, [[11.5, -14, 1491], [10.5, -9, 1484]]))]
    put("Internal branch of superior laryngeal nerve", join(nerve(inn, .7, .45), *tw), "Vagus nerve (X).l",
        "Ramo sensitivo che perfora la membrana tiroioidea con l'arteria laringea superiore. Dà sensibilità alla mucosa della laringe sopra le corde vocali "
        "e fa scattare la tosse.",
        "Ramo interno del nervo laringeo superiore", "Ramus internus nervi laryngei superioris", "Collo", both_sides=True,
        parent="Superior laryngeal nerve.l")
    ext = route(np.vstack([sup[-2:], [[23.5, -9, 1502], [23.5, -8, 1490], [22, -9, 1479], [18, -12, 1469], [13, -14, 1464]]]),
                ob[2:] + [(S("Thyroid gland"), .5), (S("Cricoid cartilage"), .8)])
    put("External branch of superior laryngeal nerve", nerve(ext, .55, .35, sides=8), "Vagus nerve (X).l",
        "Ramo motore sottile che scende sul lato della laringe, coperto dal muscolo sternotiroideo, fino al muscolo cricotiroideo, che tende le corde vocali.",
        "Ramo esterno del nervo laringeo superiore", "Ramus externus nervi laryngei superioris", "Collo", both_sides=True,
        parent="Superior laryngeal nerve.l")
    return vag


def phrenic():
    if not wanted("Phrenic nerve"):
        return
    lung = {1: G("Superior lobe of left lung", "Inferior lobe of left lung"),
            -1: G("Superior lobe of right lung", "Middle lobe of right lung", "Inferior lobe of right lung")}
    heart = ["Left ventricle", "Right ventricle", "Left atrium", "Right atrium", "Pulmonary trunk"]
    dv, df = S("Diaphragm").v, S("Diaphragm").f
    tri = dv[df]
    lo, hi = tri.min(1), tri.max(1)

    def dome(p, lift=.5):
        """The point of the upper face of the diaphragm above or below p."""
        k = ((lo[:, :2] <= p[:2]) & (hi[:, :2] >= p[:2])).all(1)
        a, b, c = tri[k, 0], tri[k, 1], tri[k, 2]
        u, v, w = b - a, c - a, p - a
        d = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
        d = np.where(np.abs(d) < 1e-9, 1e-9, d)
        m = (w[:, 0] * v[:, 1] - w[:, 1] * v[:, 0]) / d
        n = (u[:, 0] * w[:, 1] - u[:, 1] * w[:, 0]) / d
        ok = (m >= -1e-3) & (n >= -1e-3) & (m + n <= 1.002)
        z = (a[:, 2] + m * u[:, 2] + n * v[:, 2])[ok]
        return np.array([p[0], p[1], z.max() + lift if len(z) else p[2]])

    for s in (1, -1):
        neck = m3(s, [[17, 13, 1502], [21, 10.5, 1500], [25, 7.5, 1497], [32, 5.5, 1488], [35, 1.5, 1477], [34.8, -5, 1463], [35.2, -8.5, 1448],
                      [35, -10.5, 1432], [33, -11.5, 1420]])
        ob = [(S(sd("Scalenus anterior muscle", s)), 1.0), (S(sd("Internal jugular vein", s)), 1.0),
              (S("Left common carotid artery" if s > 0 else "Right common carotid artery"), 1.1)]
        if s > 0:
            low = [[30.5, -14.5, 1413], [22.5, -16.5, 1403], [23.8, -16.5, 1387], [29, -16, 1370], [37.5, -16, 1357], [44, -22, 1346], [54, -27, 1332], [66, -28, 1317],
                   [76, -29, 1296], [84, -31, 1268], [82, -34, 1246], [74, -38, 1231]]
            ob += [(G("Aortic arch", "Left subclavian artery", "Left subclavian vein", "Left common carotid artery"), 1.1),
                   (G("Left pulmonary artery", "Left superior pulmonary vein"), 1.2)]
        else:
            low = [[-33, -9.8, 1414], [-25.5, -14, 1403], [-26.5, -16.5, 1387], [-27.5, -17.5, 1371], [-30, -17, 1351], [-39, -20, 1325], [-41, -26, 1295], [-41, -24, 1268],
                   [-39, -18, 1254], [-37, -15, 1242]]
            ob += [(G("Right subclavian artery", "Right subclavian vein", "Right brachiocephalic vein", "Superior vena cava"), 1.1),
                   (G("Right pulmonary artery", "Right superior pulmonary vein"), 1.2), (S("Inferior vena cava (thoracic part)"), 1.0)]
        low[-1] = list(dome(np.array(low[-1], float)))
        # Between fibrous pericardium and mediastinal pleura: laid on the outer face of the pericardium.
        peri = S("Fibrous pericardium")
        low = dense(low, 6.0)
        for i, q in enumerate(low[:-2]):
            o = q + [s * 45, 0, 0]
            h = peri.b.ray_cast(Vector(o), Vector((-s, 0, 0)), 70)
            if h[0] is not None and abs(h[0][0] - q[0]) < 14:
                low[i] = np.array(h[0]) + [s * .6, 0, 0]
        c = route(np.vstack([neck, low]), [(lung[s], -.7), (G(*heart), 1.2)] + ob + [(peri, .55)], rounds=22, soft=4)
        lead = c[-3]
        tw = []
        for e in ([[14, 8, 0], [30, 14, 0]], [[-12, 16, 0], [-22, 34, 0]], [[2, -14, 0], [10, -30, 0]]):
            w = c[-1] + np.array(e, float) * [s, 1, 1]
            w = np.array([dome(x) for x in dense(np.vstack([[c[-1]], w]), 2.0)])
            tw.append(nerve(dense(np.vstack([[lead], w[2::3]]), 2.0), .5, .25, sides=8))
        roots = [route(m3(s, a), [(G(*CERV), .8), (S(sd("Scalenus medius muscle", s)), .4), (S(sd("Longus capitis muscle", s)), .5)], 1.2) for a in (
            [[17, 18, 1517], [22, 13, 1512], [25, 9.5, 1505], [25.8, 7, 1496]],
            [[16, 15, 1489], [23, 12.5, 1485], [29.5, 7.5, 1484], [34, 3.4, 1480]])]
        put("Phrenic nerve", join(tube(c, np.interp(c[:, 2], [1240, 1360, 1400], [.6, .6, .95]), sides=10, step=1.6),
                                    *[nerve(a, .5, .6, sides=8) for a in roots], *tw), sd("Vagus nerve (X)", s),
            "Nervo motore del diaframma, nato dai rami anteriori di C3, C4 e C5. Scende sulla faccia anteriore dello scaleno anteriore, entra nel torace fra "
            "vena e arteria succlavia e passa davanti alla radice del polmone, " +
            ("lungo l'arco aortico e il pericardio del ventricolo sinistro" if s > 0 else "lungo la vena cava superiore e il pericardio dell'atrio destro")
            + ", fino al diaframma.",
            "Nervo frenico", "Nervus phrenicus", "Torace", side="l" if s > 0 else "r")


# ------------------------------------------------------------------ sympathetic trunk and splanchnic nerves

TRUNK = {}
# Start of the anterior rami (just outside the spinal ganglia), left side.
RAMI = {"C2": (17, 27, 1528), "C3": (18, 18, 1517), "C4": (17, 15, 1503), "C5": (17, 15.5, 1489), "C6": (21, 16, 1471), "C7": (19, 22, 1456),
        "C8": (19, 28, 1447), "T1": (18, 34, 1434), "L1": (17, 28, 1098), "L2": (18, 24, 1066), "L3": (18, 19, 1034), "L4": (21, 27, 1008),
        "L5": (25, 34, 978), "S1": (20.5, 45, 937), "S2": (17.5, 60, 923), "S3": (14, 74, 906), "S4": (13, 80, 890)}


def trunk():
    if not wanted("Sympathetic trunk", "ganglion", "ganglia", "splanchnic", "Communicating", "Cardiac plexus", "hypogastric", "coeliac", "Renal plexus", "Communicating"):
        return
    old = line("Sympathetic trunk.l", [14, 10, 1503], [24, 49, 1133])
    mid = old[near_z(old, 1392):near_z(old, 1146) + 1][::4]
    neck = [[27, 0, 1549], [24.5, 1, 1538], [21.5, 1, 1524], [20, 0, 1508], [19, -.5, 1494], [17.8, 0, 1483], [19.6, 3.4, 1472], [21.2, 4.3, 1463], [20, 5, 1454],
            [18.5, 8.5, 1444],
            [17, 14, 1434], [17, 21, 1423], [15, 27, 1408]]
    low = [[21, 30, 1136], [20.5, 17, 1124], [19.5, 5, 1110], [18.5, -3, 1092], [17.6, -7, 1070], [17.6, -9.7, 1045], [18.5, -8, 1020],
           [19, -3, 998], [19.5, 3, 978], [17, 9, 962], [15, 14, 948], [14, 28, 934], [12.5, 45, 924], [11, 62, 911], [9.5, 70, 897],
           [7.5, 73, 882], [5, 73, 868], [2, 71.5, 857], [0, 70.5, 852]]
    ob = [(G(*SPINE), 1.0), (S("Longus capitis muscle.l"), 2.1), (S("Longus colli muscle.l"), 1.2), (S("First rib.l"), .9), (S("Psoas major.l"), 2.0),
          (S("Internal carotid artery.l"), .9), (S("Left common carotid artery"), 1.2), (S("Vertebral artery.l"), .9), (S("Thyroid gland"), 4.2),
          (S("Psoas minor.l"), 1.0)]
    c = route(np.vstack([neck, mid, low]), ob, soft=6)
    TRUNK["l"], TRUNK["r"] = c, c * [-1, 1, 1]
    n = np.arange(len(c)) / (len(c) - 1)
    r = np.interp(n, [0, .06, .6, .85, 1], [.45, .8, .85, .75, .5])
    put("Sympathetic trunk", tube(c, r, sides=10, step=1.8), "Sympathetic trunk.l",
        "Catena di gangli e cordoni nervosi ai lati della colonna vertebrale, dalla base del cranio al coccige, dove i due tronchi si uniscono nel ganglio "
        "impari. Distribuisce le fibre simpatiche a vasi, ghiandole e visceri.",
        "Tronco simpatico", "Truncus sympathicus", "Torace", both_sides=True, replaces=["Sympathetic trunk.l"])

    def where(z):
        return length(c)[near_z(c, z)] / length(c)[-1]
    par = dict(both_sides=True, parent="Sympathetic trunk.l")
    put("Superior cervical ganglion", bead(c, where(1511), 15, 3.4, .8, flat=.62, up=[0, 1, 0], sides=16), "Sympathetic trunk.l",
        "Il più grande ganglio simpatico del collo, un fuso lungo circa 3 cm davanti alla seconda e terza vertebra cervicale, dietro la carotide interna. "
        "Innerva pupilla, ghiandole salivari e lacrimali e vasi della testa.",
        "Ganglio cervicale superiore", "Ganglion cervicale superius", "Collo", replaces=["Ganglia of sympathetic trunk.l"], **par)
    put("Middle cervical ganglion", bead(c, where(1461), 5, 1.9, .8, flat=.65, up=[0, 1, 0]), "Sympathetic trunk.l",
        "Piccolo ganglio simpatico all'altezza della sesta vertebra cervicale, sul muscolo lungo del collo, dietro la carotide comune e vicino all'arteria tiroidea inferiore. Dà fibre a tiroide, paratiroidi e cuore.",
        "Ganglio cervicale medio", "Ganglion cervicale medium", "Collo", **par)

    # Stellate ganglion: flat, irregular, in front of the C7 transverse process and the neck of the first rib.
    a, b, m = at(c, where(1441)), at(c, where(1422)), at(c, where(1431))
    ax = unit(b - a)
    nn = unit(np.cross([1, 0, 0], ax))
    nn = nn if nn[1] < 0 else -nn
    m = m + nn * 1.1
    w = np.cross(nn, ax)
    w = w if w[0] > 0 else -w
    pts = [m - ax * 5.5 - w * .3, m, m + ax * 5.5 + w * .5, m + w * 3.6 - ax * 2.5, m - w * 3.2 + ax * 1.5]
    fr = [ax, w, nn]
    fs = [sd_ellipsoid(q, z, fr) for q, z in zip(pts, [(5.5, 3, 1.7), (6, 3.8, 1.9), (5, 3.2, 1.7), (3, 3, 1.3), (3, 2.6, 1.2)])]
    for q, e in ((pts[3], m + w * 7.5 - ax * 5), (pts[4], m - w * 6 + ax * 5), (pts[2], m + ax * 9 + w * 5)):
        fs.append(sd_tube([q, e], [1.3, .55]))
    put("Cervicothoracic ganglion", lambda: blob(blend(1.8, *fs), [np.array(pts), np.array([a, b])], 10, .55), "Sympathetic trunk.l",
        "Fusione del ganglio cervicale inferiore con il primo toracico, davanti al collo della prima costa e dietro l'arteria vertebrale. "
        "Fornisce fibre simpatiche al braccio, al collo e al cuore.",
        "Ganglio cervicotoracico (stellato)", "Ganglion cervicothoracicum", "Collo", **par)
    tz = [1396, 1376, 1346, 1319, 1294, 1263, 1246, 1229, 1201, 1175, 1147]
    put("Thoracic ganglia", join(*[bead(c, where(z), 4.5, 1.95, .8, flat=.7, up=[1, 0, 0], sides=10) for z in tz]), "Sympathetic trunk.l",
        "Rigonfiamenti del tronco simpatico davanti alle teste delle coste, circa uno per ogni nervo toracico. Ricevono le fibre dal midollo spinale "
        "attraverso i rami comunicanti.",
        "Gangli toracici", "Ganglia thoracica", "Torace", **par)
    lz = [1103, 1070, 1037, 1002]
    put("Lumbar ganglia", join(*[bead(c, where(z), 6, 2.4, .8, flat=.65, up=[0, 1, 0]) for z in lz]), "Sympathetic trunk.l",
        "Di solito quattro gangli simpatici per lato, sulla faccia anterolaterale delle vertebre lombari, lungo il margine mediale del muscolo grande psoas.",
        "Gangli lombari", "Ganglia lumbalia", "Addome", **par)
    sz = [938, 919, 901, 886]
    put("Sacral ganglia", join(*[bead(c, where(z), 4, 1.9, .7, flat=.65, up=[0, 1, .3], sides=10) for z in sz]), "Sympathetic trunk.l",
        "Piccoli gangli del tronco simpatico sulla faccia anteriore del sacro, medialmente ai fori sacrali anteriori.",
        "Gangli sacrali", "Ganglia sacralia", "Pelvi", **par)
    e = c[-1]
    put("Ganglion impar", ganglion([e, e + [0, -.2, -2.2]], [(2.5, 1.4, 2.4), (1.4, 1.0, 2.2)], 1.5, .4), "Sympathetic trunk.l",
        "Piccolo ganglio impari davanti al coccige, dove terminano uniti i due tronchi simpatici.",
        "Ganglio impari", "Ganglion impar", "Pelvi")

    # Communicating branches: the thoracic ones are kept; cervical, lumbar and sacral ones follow the new trunk.
    parts = []
    for a, q in lines("Sympathetic nerves.l"):
        if a[0, 2] < 1400:
            g = a[:, 2].mean()
            if g > 1150:
                a = np.vstack([[c[np.argmin(np.linalg.norm(c - a[0], axis=1))]], a[1:]])
                parts.append(nerve(a, .45, .4, sides=8, step=1.4))
    sp = [(G(*SPINE), .7), (S("Longus colli muscle.l"), .4), (S("Longus capitis muscle.l"), .4)]
    for lv, z in (("C2", 1519), ("C3", 1512), ("C4", 1502), ("C5", 1472), ("C6", 1462), ("C7", 1439), ("C8", 1433), ("T1", 1426)):
        p0, p1 = at(c, where(z)), np.array(RAMI[lv], float) + [2, -1, -1]
        q = (p0 + p1) / 2 + [3, -1, 0]
        parts.append(nerve(route([p0, q, p1], sp, 1.2, soft=2), .45, .45, sides=8))
    for lv, z in (("L1", 1108), ("L2", 1078), ("L3", 1045), ("L4", 1014), ("L5", 990)):
        p0, p1 = at(c, where(z)), np.array(RAMI[lv], float)
        q = p0 + [2, 6, (p1[2] - z) * .3]
        parts.append(nerve(route([p0, q, p0 + (p1 - p0) * [.7, .62, .7] + [3.5, 0, 0], p1], [(G(*SPINE), .7)], 1.4, soft=2), .5, .45, sides=8))
    for lv, z in (("S1", 938), ("S2", 920), ("S3", 903), ("S4", 888)):
        p0, p1 = at(c, where(z)), np.array(RAMI[lv], float)
        parts.append(nerve(route([p0, (p0 + p1) / 2 + [0, -1.2, 0], p1], [(S("Sacrum"), .5)], 1.0, soft=1), .5, .45, sides=8))
    put("Communicating branches of spinal nerves", join(*parts), "Sympathetic nerves.l",
        "Brevi rami che collegano i nervi spinali ai gangli del tronco simpatico. I bianchi, da T1 a L2 circa, portano le fibre dal midollo; "
        "i grigi, a tutti i livelli, le restituiscono ai nervi spinali.",
        "Rami comunicanti dei nervi spinali", "Rami communicantes nervorum spinalium", "Torace", replaces=["Sympathetic nerves.l"], **par)


GANG, LEAST = {}, {}


def splanchnic():
    if not wanted("splanchnic", "coeliac", "hypogastric", "aortic", "Renal plexus"):
        return
    aorta = G("Thoracic aorta", "Abdominal aorta")
    dia = S("Diaphragm")
    lung = {1: S("Inferior lobe of left lung"), -1: S("Inferior lobe of right lung")}
    for s in (1, -1):
        c = TRUNK["l" if s > 0 else "r"]
        k = "l" if s > 0 else "r"

        def where(z):
            return length(c)[near_z(c, z)] / length(c)[-1]
        end = np.array([19, -19, 1152] if s > 0 else [-20, -9, 1150], float)
        ob = [(lung[s], .3), (G(*THOR, *DISC), 1.1), (aorta, 1.2)] + ([(G("Hemi-azygos vein", "Accessory hemi-azygos vein"), .9)] if s > 0 else [(S("Azygos vein"), .9)])
        trunk0 = np.vstack([leave(c, where(1343)), m3(s, [[15.5, 50, 1322], [16, 48, 1300], [15.5, 44, 1275], [15.5, 38, 1250], [15.5, 31, 1225],
                                                          [16, 23, 1202], [17.5, 13, 1182], [18.5, 2, 1168], [19, -9, 1158]]), [end]])
        g = route(trunk0, ob, soft=6)
        roots = []
        for z, u in ((1317, .24), (1292, .36), (1262, .5), (1244, .6)):
            e = at(g, u)
            p = leave(c, where(z))
            roots.append(route(np.vstack([p, [(p[1] * .55 + e * .45)], [e], [at(g, u + .02)]]), ob, 1.6, soft=3))
        put("Greater thoracic splanchnic nerve", join(nerve(g, 1.0, 1.35), *[nerve(q, .7, .7, sides=8) for q in roots]), sd("Sympathetic trunk", s),
            "Nervo formato da rami dei gangli toracici dal quinto al nono. Scende obliquo sul lato dei corpi vertebrali, attraversa il pilastro del diaframma e "
            "raggiunge il ganglio celiaco con le fibre simpatiche per stomaco, fegato, milza e intestino tenue.",
            "Nervo grande splancnico toracico", "Nervus splanchnicus thoracicus major", "Torace", side=k)
        end2 = np.array([19.5, -12, 1131] if s > 0 else [-20, -5, 1134], float)
        les = route(np.vstack([leave(c, where(1212)), m3(s, [[17.5, 46, 1200], [18.5, 38, 1186], [19.5, 27, 1170], [20.5, 13, 1152], [20.5, 0, 1140]]), [end2]]),
                    ob, soft=6)
        p = leave(c, where(1186))
        root2 = route(np.vstack([p, [at(les, .42) * .5 + p[1] * .5], [at(les, .42)], [at(les, .45)]]), ob, 1.6, soft=3)
        put("Lesser thoracic splanchnic nerve", join(nerve(les, .7, .8), nerve(root2, .55, .55, sides=8)), sd("Sympathetic trunk", s),
            "Nervo formato dai gangli toracici decimo e undicesimo. Attraversa il diaframma accanto al grande splancnico e termina nel ganglio aorticorenale.",
            "Nervo piccolo splancnico toracico", "Nervus splanchnicus thoracicus minor", "Torace", side=k)
        end3 = np.array([24, -8, 1119] if s > 0 else [-22, -5, 1118], float)
        lea = route(np.vstack([leave(c, where(1152)), m3(s, [[21.5, 28, 1141], [22.5, 14, 1131], [23, 2, 1123]]), [end3]]), ob, soft=4)
        LEAST[k] = lea[-1]
        put("Least thoracic splanchnic nerve", nerve(lea, .55, .45, sides=8), sd("Sympathetic trunk", s),
            "Sottile nervo che nasce dall'ultimo ganglio toracico, attraversa il diaframma con il tronco simpatico e raggiunge il plesso renale.",
            "Nervo splancnico toracico imo", "Nervus splanchnicus thoracicus imus", "Addome", side=k)

        # Coeliac ganglion: flat lobed mass on the crus.
        P0 = m3(s, [[18.5, -21, 1155], [20, -20, 1149], [20.5, -18, 1142], [18, -21, 1146]]) if s > 0 else \
            m3(s, [[18.5, -11, 1155], [20, -9.5, 1149], [20.5, -8, 1142], [17, -11, 1147]])
        P0 = np.vstack([P0, end2[None]])
        q = np.array([dia.near(x) for x in P0], object)
        base = np.array([a + b * 1.5 for a, b, _ in q])
        base[-1] = end2
        fr = [frame([.25 * s, -1, 0], [0, 0, 1])] * 5
        rr = [(5, 3.6, 1.5), (5.5, 4.2, 1.7), (4.5, 3.4, 1.5), (3.2, 3.4, 1.4), (3.2, 2.6, 1.4)]
        fs = [sd_ellipsoid(a, b, x) for a, b, x in zip(base, rr, fr)] + [sd_tube([base[2], base[4]], [1.3, 1.1])]
        GANG[k] = base
        put("Coeliac ganglion", lambda f=fs, b=base: blob(blend(2.0, *f), [b], 7.5, .55), sd("Sympathetic trunk", s),
            "Il più grande ganglio del sistema autonomo, una massa appiattita e irregolare a lato del tronco celiaco, davanti al pilastro del diaframma"
            + ("" if s > 0 else ", dietro la vena cava inferiore") + ". Riceve il grande splancnico; il lobo inferiore, o ganglio aorticorenale, riceve il piccolo splancnico.",
            "Ganglio celiaco", "Ganglion coeliacum", "Addome", side=k)

    L, Q = GANG["l"], GANG["r"]
    cava, panc, renal = S("Inferior vena cava (abdominal part)"), S("Pancreas"), G("Left renal vein", "Hepatic portal vein", "Superior mesenteric vein")
    ob = [(dia, .5), (panc, .5), (S("Duodenum"), .6), (renal, .6), (G("Coeliac trunk", "Superior mesenteric artery", "Left renal artery", "Right renal artery"), .7),
          (cava, .7), (aorta, .75)]
    # The vena cava lies on the right crus: the right strands pass between the two, then between vena cava and aorta.
    ctrl = [[L[0], [13, -24, 1160], [6, -21, 1163], [1, -20, 1158], [0, -20, 1148], [-.6, -19, 1138]],
            [L[3], [14, -26, 1147], [15, -24.5, 1141], [9, -25.3, 1135], [2, -24, 1137], [-.6, -19, 1138], [-4, -12.5, 1139], [-10, -10, 1141], Q[3]],
            [L[0], [15, -27, 1155], [14.5, -31, 1152], [10, -34, 1149]],
            [[-1, -19.2, 1160], [1.5, -23, 1156], [4, -28, 1152], [5.5, -31, 1150]],
            [L[2], [15.5, -23.5, 1136], [10, -24.7, 1132], [6.6, -25.4, 1127], [6.3, -28, 1120], [4.5, -32, 1112]],
            [Q[2], [-9, -9.5, 1138], [-3.5, -12.5, 1136], [-.6, -19, 1132], [.6, -24, 1125], [-1.2, -28.5, 1117], [-2, -30.8, 1112]],
            [L[4], [19.5, -16, 1124], [19.5, -23, 1117], [18.5, -28, 1109], [16, -29.6, 1100]],
            [Q[4], [-10, -8, 1128], [-4, -12, 1122], [-.9, -18, 1117], [-.2, -25, 1108], [-.9, -28.8, 1097]],
            [[12, -24.5, 1131], [8, -25.6, 1129], [3, -24.7, 1131], [0, -21, 1135]]]
    nets = [nerve(route(w, ob, 1.6, soft=3), q, .45 if i in (2, 3, 4, 5) else q, sides=8)
            for i, (w, q) in enumerate(zip(ctrl, (.6, .6, .55, .5, .55, .55, .55, .55, .5)))]
    put("Coeliac plexus", join(*nets), "Sympathetic trunk.l",
        "Fitta rete nervosa, detta anche plesso solare, attorno all'origine del tronco celiaco e dell'arteria mesenterica superiore. Unisce i due gangli celiaci "
        "e segue le arterie fino agli organi dell'addome superiore.",
        "Plesso celiaco", "Plexus coeliacus", "Addome")

    # Renal plexus: strands winding along the renal artery, joined by the least splanchnic nerve.
    for s in (1, -1):
        k = "l" if s > 0 else "r"
        a, q = max(lines("Left renal artery" if s > 0 else "Right renal artery"), key=lambda z: length(z[0])[-1])
        a, q = (a, q) if abs(a[0, 0] - 7) < abs(a[-1, 0] - 7) else (a[::-1], q[::-1])
        q = float(np.median(q[1:]))
        a = dense(a, 1.5)
        a = a[next(i for i in range(len(a)) if abs(a[i, 0]) > (13 if s > 0 else 17) and not aorta.inside(a[i]) and aorta.near(a[i])[2] > 1.5):]
        a = cut_line(a, 0, .9)
        u = np.linspace(0, 1, len(a))
        d = unit(np.gradient(a, axis=0))
        n1 = unit(np.cross(d, [0, 0, 1]))
        n2 = np.cross(d, n1)
        gan = GANG[k][4]
        ob = [(cava, .5), (renal, .5), (dia, .3), (S("Left renal artery" if s > 0 else "Right renal artery"), .5)]
        net = []
        for g0, turn, r in ((.3, .55, .5), (2.4, .5, .5), (4.4, .6, .45), (3.3, -.7, .4)):
            g = g0 + turn * 2 * np.pi * u
            w = a + (q + .75) * (np.cos(g)[:, None] * n1 + np.sin(g)[:, None] * n2)
            net.append(nerve(w, r, r * .7, sides=8))
        lead = a[2] + unit(gan - a[2]) * (q + .6)
        net.append(nerve(route([gan, (gan + lead) / 2 + [0, -1, 0], lead, a[5] + unit(gan - a[5]) * (q + .7)], ob, 1.4, soft=2), .6, .5, sides=8))
        e = LEAST[k]
        i = int(np.argmin(np.linalg.norm(a - e, axis=1)))
        tip = a[i] + unit(e - a[i]) * (q + .6)
        net.append(nerve(route([e, (e + tip) / 2, tip], ob[:2], 1.2, soft=1), .5, .45, sides=8))
        print("      renal plexus: artery radius %.1f, least splanchnic %.1f mm away" % (q, np.linalg.norm(tip - e)))
        put("Renal plexus", join(*net), sd("Sympathetic trunk", s),
            "Rete nervosa attorno all'arteria renale, formata da rami del plesso celiaco, del ganglio aorticorenale e del nervo splancnico imo. "
            "Le sue fibre, soprattutto simpatiche, regolano il flusso di sangue nel rene e la secrezione di renina.",
            "Plesso renale", "Plexus renalis", "Addome", side=k)

    # Aortic (intermesenteric) plexus and the hypogastric plexuses.
    ab = G("Abdominal aorta", "Inferior mesenteric artery", "Common iliac artery.l", "Common iliac artery.r")
    gut = [(S("Duodenum"), .55), (S("Jejunum"), .55), (S("Ileum"), .55)]
    ob = gut + [(cava, .6), (panc, .5), (ab, .8)]
    lft, rgt = [16, -29.6, 1100], [-.9, -28.8, 1097]
    A = [[lft, [15.2, -30.3, 1092], [14.2, -32.6, 1078], [14.4, -31.8, 1060], [12.8, -35.6, 1045], [9, -40, 1034], [4, -40, 1026], [0, -38.3, 1017]],
         [rgt, [-1, -30.8, 1080], [-1.2, -29, 1061], [-2.6, -33.2, 1046], [-3.2, -37, 1031], [-2.2, -38.3, 1019], [-2, -36.5, 1013]],
         [[14, -32, 1054], [9, -38.4, 1049], [2, -37.8, 1044], [-2.6, -34.2, 1040]],
         [[-2, -32, 1050], [2, -37.8, 1043], [8, -39.2, 1037], [10.5, -39, 1031]],
         [[-3, -37, 1030], [2, -40.2, 1026], [4, -39.8, 1022], [-1, -38.4, 1016]]]
    put("Abdominal aortic plexus", join(*[nerve(route(w, ob, 1.8, soft=4), q, sides=8) for w, q in zip(A, (.65, .6, .45, .45, .45))]), "Sympathetic trunk.l",
        "Cordoni nervosi intrecciati sulla faccia anteriore dell'aorta addominale. Scendono dal plesso celiaco al plesso ipogastrico superiore e danno "
        "fibre alle arterie mesenteriche e all'intestino crasso.",
        "Plesso aortico addominale", "Plexus aorticus abdominalis", "Addome")
    ob = gut + [(G(*SPINE), 1.2), (G("Median sacral artery", "Median sacral vein"), .5),
                (G("Common iliac vein.l", "Common iliac vein.r", "Common iliac artery.l", "Common iliac artery.r"), .8)]
    front = G(*SPINE, "Median sacral artery", "Median sacral vein", "Common iliac vein.l", "Common iliac vein.r")

    def on_promontory(w, lift=1.1):
        """Points below L4 go onto the front of L5, of the disc and of the promontory: the ileum lies just before them."""
        w = np.array(w, float)
        for p in w:
            h = front.b.ray_cast(Vector((p[0], -120, p[2])), Vector((0, 1, 0)), 200)
            if p[2] < 1000 and h[0] is not None:
                p[1] = h[0].y - lift
        return w
    H = [[[0, -38, 1016], [.5, -34.5, 1006], [2, -31, 999], [2.3, -28.5, 993], [2.5, -24, 985], [4, -17, 972], [8, -10.5, 960], [11.5, -5, 952]],
         [[-2, -36.5, 1013], [-2.5, -34, 1005], [-2, -30.5, 997], [-2.5, -25.5, 987], [-4.5, -17.5, 973], [-8, -10, 960], [-11, -5, 952]],
         [[-1, -36.5, 1012], [0, -33, 1002], [-.5, -28, 991], [-3, -22, 981], [-6.5, -12.5, 965]],
         [[-1.5, -35.5, 1009], [1, -31.5, 1000], [1.5, -27, 990], [2.5, -21.5, 981], [5.5, -14, 967]],
         [[2.4, -29.5, 994], [-.5, -26.5, 987], [-4, -20, 978]], [[-2.3, -29, 993], [.5, -23.5, 983], [3.5, -18, 974]]]
    put("Superior hypogastric plexus", join(*[nerve(route(on_promontory(w), ob, 1.6, soft=3), q, sides=8, flat=.7, up=[0, 1, .3]) for w, q in
                                              zip(H, (1.0, 1.0, .65, .65, .5, .5))]), "Sympathetic trunk.l",
        "Nastro di fibre nervose davanti alla quinta vertebra lombare e al promontorio del sacro, sotto la biforcazione dell'aorta. "
        "In basso si divide nei due nervi ipogastrici.",
        "Plesso ipogastrico superiore", "Plexus hypogastricus superior", "Pelvi")
    for s in (1, -1):
        k = "l" if s > 0 else "r"
        ves = G("Urinary bladder", "Seminal gland.l", "Seminal gland.r", "Prostate")
        ob = [(S("Sacrum"), 1.5), (S("Sigmoid colon"), 1.0), (S(sd("Internal iliac artery", s)), 1.0), (S(sd("Ureter", s)), .8), (ves, 1.0),
              (S("Ileum"), 1.3), (G(*SPINE), 1.0)]
        h = route(m3(s, [*(on_promontory([[8, 0, 960], [11.2, 0, 952]])), [17, 6, 942], [23, 13, 928], [27, 25, 911], [29.5, 34, 893], [31, 39, 876]]), ob, soft=6)
        put("Hypogastric nerve", nerve(h, 1.3, 1.2, flat=.6, up=[s, -.3, 0]), sd("Sympathetic trunk", s),
            "Cordone nervoso che scende dal plesso ipogastrico superiore, medialmente ai vasi iliaci interni, e porta le fibre simpatiche al plesso "
            "ipogastrico inferiore.",
            "Nervo ipogastrico", "Nervus hypogastricus", "Pelvi", side=k)
        e = h[-1] * [s, 1, 1]
        W = [[e, [31, 41, 866], [30, 38, 853], [26, 30, 842], [20, 22, 834]],
             [e, [31.5, 35, 868], [32.5, 28, 858], [29, 22, 846], [21, 17, 834]],
             [e, [30.5, 45, 867], [28, 49, 855], [24, 50, 843], [17, 49, 832]],
             [[31.5, 34, 866], [31, 37, 858], [28, 44, 851], [25.5, 49.5, 848]],
             [[30.5, 40, 861], [31, 32, 855], [29.5, 24, 848]],
             [[27, 32, 844], [27, 39, 843], [24, 47, 841]],
             [[29, 22.5, 847], [32, 14, 851], [33, 4, 856]],
             [[24, 26, 839], [17, 34, 836], [13, 38, 842]]]
        lev = [(ves, .7), (S("Sigmoid colon"), .7), (G(*[sd(n, s) for n in ("Iliococcygeus muscle", "Pubococcygeus muscle", "Obturator internus")]), .7)]
        net = [nerve(route(m3(s, w), lev, 1.5, soft=3), q, q * .7, sides=8) for w, q in zip(W, (.8, .8, .75, .5, .5, .5, .55, .5))]
        # pelvic splanchnic nerves, S2-S4 to the plexus
        for lv, t in (("S2", [30, 42, 872]), ("S3", [30.5, 45, 866]), ("S4", [28.5, 48, 857])):
            a = np.array(RAMI[lv], float)
            net.append(nerve(route(m3(s, [a, a * [1, .85, 1] + [6, 0, -7], t]), lev + [(S("Sacrum"), .8)], 1.8, soft=3), .55, .5, sides=8))
        put("Inferior hypogastric plexus", join(*net), sd("Sympathetic trunk", s),
            "Rete nervosa a lato del retto e della vescica, dove i nervi ipogastrici incontrano i nervi splancnici pelvici da S2 a S4. "
            "Controlla vescica, retto e organi genitali: nell'uomo la prostata e l'erezione, nella donna l'utero, la vagina e i tessuti erettili.",
            "Plesso ipogastrico inferiore", "Plexus hypogastricus inferior", "Pelvi", side=k)


def cardiac(vag):
    if not wanted("Cardiac plexus"):
        return
    great = G("Aortic arch", "Ascending aorta", "Brachiocephalic trunk", "Left subclavian artery", "Left common carotid artery")
    pul = G("Pulmonary trunk", "Left pulmonary artery", "Right pulmonary artery", "Bifurcation of pulmonary trunk")
    ob = [(great, .7), (S("Trachea"), .7), (pul, .7), (G("Left main bronchus", "Right main bronchus"), .7), (S("Superior vena cava"), .7), (G("Left atrium", "Right atrium"), .6)]
    l, r = TRUNK["l"], TRUNK["r"]
    deep = [[6, 3, 1366], [0, 3, 1364], [-5, 1, 1361], [2, 0, 1358], [9, 2, 1360]]
    sup = [[19, -6, 1366], [14, -10, 1362], [22, -11, 1359]]
    W = [  # deep part, in front of the tracheal bifurcation
        [deep[0], deep[1], deep[2]], [deep[2], deep[3], deep[4]], [deep[0], deep[4]], [deep[1], deep[3]],
        [sup[0], sup[1]], [sup[1], sup[2]], [sup[0], sup[2]], [sup[1], [11, -5, 1361], deep[4]],
        # cardiac nerves from the sympathetic ganglia and the vagi
        [at(r, .118), [-15, 3, 1440], [-14, 2, 1420], [-13, 0, 1400], [-10, -1.5, 1382], deep[1]],
        [at(l, .15), [14, 7, 1430], [13, 6, 1412], [12, 3.5, 1398], [9.5, 0, 1384], deep[0]],
        [vag[-1][near_z(vag[-1], 1392)], [-14.5, -1, 1380], [-9, -2, 1370], deep[2]],
        [vag[1][near_z(vag[1], 1432)], [21, -10.5, 1413], [20.3, -12.5, 1402], [22.7, -14, 1390], [26, -12, 1378], [24.5, -9, 1368], sup[0]],
        # outgoing strands along the coronary arteries and to the lung roots
        [sup[1], [12, -20, 1357], [18, -27, 1348], [23, -29, 1336], [30, -23, 1328], [38, -26, 1322]],
        [deep[3], [-4, -8, 1356], [-9, -20, 1348], [-9, -32, 1336], [-3, -44, 1326], [2, -48, 1318]],
        [sup[2], [27, -8, 1358.7], [32, -4, 1358.3], [36.5, .5, 1358]], [deep[2], [-10, -2.5, 1354.5], [-13.5, -4.5, 1353], [-16.5, -5, 1352]]]
    q = [.75, .75, .6, .6, .7, .6, .6, .6, .6, .6, .6, .6, .6, .6, .5, .5]
    net = [nerve(route(w, ob, 1.6, soft=3), a, a if i < 8 else a * .8, sides=8) for i, (w, a) in enumerate(zip(W, q))]
    g = [ganglion([x], [(1.7, 1.0, 1.5)], step=.4) for x in ([15, -9.5, 1362.5], [0, 2.4, 1363])]
    put("Cardiac plexus", join(*net, *g), "Sympathetic trunk.l",
        "Rete di fibre simpatiche e vagali sotto e dietro l'arco dell'aorta, davanti alla biforcazione della trachea. Regola la frequenza e la forza del "
        "battito e invia rami lungo le arterie coronarie e alla radice dei polmoni.",
        "Plesso cardiaco", "Plexus cardiacus", "Torace")


# ------------------------------------------------------------------ lumbosacral nerves

def ribbon_normals(c, surf, fallback):
    out = []
    for x in np.asarray(c, float):
        q, n, d = surf.near(x)
        out.append(n if d < 12 else fallback)
    out = np.array(out)
    for _ in range(12):
        out[1:-1] = out[1:-1] + .5 * (out[:-2] + out[2:])
        out = unit(out)
    return out


def sacral():
    if not wanted("Sacral plexus", "Lumbosacral trunk", "gluteal", "Sciatic", "obturator internus", "Pudendal", "anal nerve", "Perineal", "Dorsal nerve of penis"):
        return
    wall = G("Sacrum", "Piriformis muscle.l", "Coccygeus muscle.l")
    lst = route([[21, 27, 1007], [24.5, 24, 995], [28.5, 21, 980], [31, 20.5, 966], [34, 20, 950], [39, 20, 932]],
                [(G("Sacrum", "Vertebra L5", "Hip bone.l"), 2.2)], soft=5)
    l5 = route([[25, 34, 979], [27, 30, 972], [30, 26, 963], [33.5, 22.5, 951]], [(G("Sacrum", "Vertebra L5"), 1.6)], ends=(True, True))
    n = np.linspace(0, 1, len(lst))
    N = ribbon_normals(lst, S("Sacrum"), np.array([-.3, -.9, .3]))
    put("Lumbosacral trunk", join(tube(lst, np.interp(n, [0, .5, .75, 1], [1.5, 1.8, 2.5, 1.9]), sides=12, step=1.8, flat=.6, up=N[len(N) // 2]),
                                  tube(l5, np.linspace(2.0, 2.2, len(l5)), sides=12, step=1.8, flat=.7, up=[-.3, -.9, .3])), "Sciatic nerve.l",
        "Grosso cordone formato da parte del ramo anteriore di L4 e da quello di L5. Scende sull'ala del sacro, medialmente al muscolo grande psoas, e collega "
        "il plesso lombare al plesso sacrale.",
        "Tronco lombosacrale", "Truncus lumbosacralis", "Pelvi", both_sides=True)

    end = [[50, 33, 898], [52.5, 43, 888], [53.5, 50, 880]]
    W = [(np.vstack([lst[-3:], [[43.5, 22, 919], [47.5, 28, 907]], end]), (3.1, 3.7)),
         ([[20.5, 45, 937], [25, 38, 930], [32, 33.5, 922], [40, 31, 913], [47, 33, 902], *end[1:]], (2.6, 3.4)),
         ([[17.5, 60, 923], [23, 55, 917], [31, 50, 909], [39, 46, 902], [47, 44, 894], *end[1:]], (2.2, 2.7)),
         ([[14, 74, 906], [21, 68, 900], [29, 61, 894], [38, 54, 889], [46, 50, 886], end[2]], (1.5, 1.8))]
    fs, pts = [], []
    for w, (a, b) in W:
        c = route(w, [(wall, 2.1)], 1.3, ends=(True, False), soft=6)
        nn = ribbon_normals(c, wall, np.array([-.4, -.8, .3]))
        u = np.linspace(0, 1, len(c))
        fs.append(sd_ribbon(c, a + (b - a) * u, nn, .75 if a < 2 else .58))
        pts.append(c)
    put("Sacral plexus", lambda: blob(blend(2.0, *fs), pts, 5.5, .65), "Sciatic nerve.l",
        "Lamina nervosa triangolare sulla parete posteriore della pelvi, davanti al muscolo piriforme, formata dal tronco lombosacrale e dai rami anteriori "
        "di S1, S2 e S3. Converge verso il grande foro ischiatico, dove continua nel nervo ischiatico, e dà i nervi per glutei, coscia e perineo.",
        "Plesso sacrale", "Plexus sacralis", "Pelvi", both_sides=True)

    sci = S("Sciatic nerve.l")
    # Sciatic nerve: the Z-Anatomy tube from the lower border of piriformis; its own upper roots gave way to the plexus.
    a, q = max(lines("Sciatic nerve.l"), key=lambda z: length(z[0])[-1])
    a, q = (a, q) if a[0, 2] > a[-1, 2] else (a[::-1], q[::-1])
    i = next(i for i in range(len(a)) if a[i, 2] < 880)
    c = np.vstack([[[51.5, 39.5, 891.5], [52.8, 46, 884.5], [53.2, 52, 878]], a[i:]])
    r = np.r_[2.6, 3.7, 4.6, np.minimum(q[i:], np.r_[5.3, np.full(len(q) - i - 1, 9)])]
    put("Sciatic nerve", tube(c, r, sides=18, step=3.0), "Sciatic nerve.l",
        "Il nervo più grosso del corpo, nato dal plesso sacrale (L4-S3). Esce dalla pelvi sotto il muscolo piriforme, passa fra tuberosità ischiatica e grande "
        "trocantere e scende sotto i muscoli posteriori della coscia, che innerva. Sopra il ginocchio si divide in nervo tibiale e nervo fibulare comune.",
        "Nervo ischiatico (sciatico)", "Nervus ischiadicus", "Arto inferiore", source="za", both_sides=True, replaces=["Sciatic nerve.l"])

    ob = [(S("Hip bone.l"), .9), (S("Superior gemellus muscle.l"), .7), (S("Obturator internus.l"), .6), (G("Internal pudendal artery.l", "Internal pudendal vein.l"), .7), (sci, 1.0)]
    c = route([[46, 42.5, 894], [44.7, 47.5, 885], [44.8, 51, 875], [46, 54, 864], [49, 54.5, 854], [51, 50.5, 845], [50, 44.5, 838], [48.5, 38, 834]], ob, ends=(True, False), soft=3)
    tw = [nerve(route(np.vstack([leave(c, u), w]), ob, 1.6, ends=(True, False), soft=2), .5, .3, sides=8) for u, w in (
        (.86, [[48.5, 40, 845], [47.5, 33, 850]]), (.92, [[49, 38, 829], [48, 32, 824]]))]
    put("Nerve to obturator internus", join(nerve(c, .85, .5), *tw), "Superior gluteal nerve.l",
        "Ramo del plesso sacrale (L5-S2). Esce dalla pelvi sotto il piriforme, dà un rametto al gemello superiore, gira dietro la spina ischiatica e rientra per il "
        "piccolo foro ischiatico sulla faccia interna del muscolo otturatorio interno, che innerva.",
        "Nervo del muscolo otturatorio interno", "Nervus musculi obturatorii interni", "Pelvi", both_sides=True, parent="Sacral plexus.l")

    # Inferior gluteal nerve: leaves below the piriformis with the artery.
    ob = [(G("Superior gemellus muscle.l", "Hip bone.l"), .8), (S("Piriformis muscle.l"), .7), (G("Inferior gluteal artery.l", "Inferior gluteal veins.l"), .5), (sci, 1.6)]
    m = route([[50, 37, 895], [47.6, 45, 887], [45.8, 51, 881], [44.8, 56, 873], [45.2, 62, 864], [46, 69, 855], [48, 75, 846], [52, 78.5, 836]], ob, ends=(True, False), soft=4)
    tw = [nerve(route(np.vstack([leave(m, u), w]), ob[2:], 1.8, ends=(True, False), soft=2), .7, .35, sides=8) for u, w in (
        (.62, [[53, 77, 858], [63, 81, 857], [77, 80.5, 855], [90, 78.5, 852]]), (.78, [[57, 80, 842], [69, 81.5, 836], [83, 79, 828]]),
        (.66, [[42, 75, 859], [36, 79.5, 854], [29, 81, 848]]), (.95, [[54.5, 75.5, 826], [55, 71, 812], [55.5, 67, 799]]),
        (.52, [[47.5, 71, 871], [51, 79, 881], [56, 84, 892]]))]
    put("Inferior gluteal nerve", join(nerve(m, 1.2, .5), *tw), "Superior gluteal nerve.l",
        "Nervo motore del muscolo grande gluteo, nato da L5, S1 e S2. Esce dalla pelvi sotto il muscolo piriforme, medialmente e dietro al nervo ischiatico, "
        "e si apre a ventaglio sulla faccia profonda del muscolo.",
        "Nervo gluteo inferiore", "Nervus gluteus inferior", "Pelvi", both_sides=True)

    # Pudendal nerve: round the ischial spine, then in the lateral wall of the ischio-anal fossa.
    bone = [(S("Hip bone.l"), .9), (S("Internal pudendal artery.l"), .75), (G("Obturator internus.l", "Superior gemellus muscle.l"), .5)]
    pud = route([[33, 59, 880], [38, 58, 872], [42, 58.5, 863], [45.5, 56.5, 850], [47, 53.5, 838], [45, 49, 827], [41, 42, 820], [35.5, 33, 813.5]],
                bone, soft=4)
    roots = [route(w, [(wall, .9)], 1.8, ends=(True, True), soft=3) for w in (
        [[17.5, 60, 923], [22, 58, 911], [27, 57.5, 897], [31, 58.5, 885], pud[1]], [[14, 74, 906], [21, 68, 897], [28, 62, 887], pud[1]],
        [[13, 80, 890], [20, 73, 885], [27, 65, 880], pud[1]])]
    put("Pudendal nerve", join(nerve(pud, 1.35, 1.0), *[nerve(a, .8, .8, sides=8) for a in roots]), "Pudendal nerve.l",
        "Nervo principale del perineo, formato da S2, S3 e S4. Esce dalla pelvi sotto il piriforme, gira attorno alla spina ischiatica e rientra per il piccolo foro "
        "ischiatico nel canale del pudendo, sulla parete laterale della fossa ischioanale. Muove gli sfinteri volontari e dà sensibilità ai genitali.",
        "Nervo pudendo", "Nervus pudendus", "Pelvi", both_sides=True, replaces=["Pudendal nerve.l"])
    lev = [(G("Pubococcygeus muscle.l", "Iliococcygeus muscle.l"), .5)]
    i = int(np.argmin(np.linalg.norm(pud - [47, 53.5, 838], axis=1)))
    ana = route(np.vstack([pud[i - 1:i + 1], [[41, 55, 830], [32, 57, 823.5], [22, 58, 818], [12.5, 58, 813]]]), lev, soft=3)
    tw = [nerve(dense(np.vstack([leave(ana, u), w]), 1.4), .5, .3, sides=8) for u, w in (
        (.55, [[23, 52, 818], [14, 49, 813], [10, 47, 809]]), (.62, [[20, 63, 816], [12, 66, 812], [6, 68.5, 809]]), (.75, [[16, 58, 809], [12, 57, 803]]))]
    put("Inferior anal nerves", join(nerve(ana, .8, .45), *tw), "Pudendal nerve.l",
        "Rami del pudendo che attraversano il grasso della fossa ischioanale fino allo sfintere esterno dell'ano e alla cute attorno all'ano.",
        "Nervi anali inferiori (nervi rettali inferiori)", "Nervi anales inferiores (nervi rectales inferiores)", "Pelvi", both_sides=True,
        parent="Pudendal nerve.l")
    i = int(np.argmin(np.linalg.norm(pud - [41, 42, 820], axis=1)))
    per = route(np.vstack([pud[i - 1:i + 1], [[36, 32, 812], [29.5, 21, 806], [20, 9, 801], [13.5, -5, 797], [9.5, -18, 792]]]),
                [(S("Hip bone.l"), 1.0), (G(*CAVERN), .8)], soft=4)
    tw = [nerve(route(np.vstack([leave(per, u), w]), [(G(*CAVERN), .6)], 1.4, ends=(True, False)), .5, .3, sides=8) for u, w in (
        (.35, [[28, 24, 810], [19, 20, 812], [12, 17, 812]]), (.55, [[20, 14, 800], [11, 11, 800], [6, 7, 799]]),
        (.7, [[15.5, -8, 792], [13, -20, 782], [12, -32, 769]]))]
    put("Perineal nerve", join(nerve(per, .9, .4), *tw), "Pudendal nerve.l",
        "Ramo del pudendo che si dirige in avanti nel perineo. Innerva i muscoli del perineo e, con i nervi scrotali posteriori, la cute posteriore dello scroto.",
        "Nervo perineale", "Nervus perinealis", "Pelvi", both_sides=True, parent="Pudendal nerve.l")
    dor = max(lines("Dorsal artery of penis.l", raw=OTHER.get("Dorsal artery of penis.l")), key=lambda a: length(a[0])[-1])[0]
    if dor[0, 1] < dor[-1, 1]:
        dor = dor[::-1]
    dor = dor[::max(1, len(dor) // 14)]
    dp = route(np.vstack([pud[-3:-1], dor[dor[:, 1] < 24] + [2.6, 0, .3]]),
               [(S("Hip bone.l"), .9), (G(*CAVERN[:2]), .65), (S("Dorsal artery of penis.l"), .6)], ends=(True, False), soft=4)
    put("Dorsal nerve of penis", nerve(dp, .8, .45), "Pudendal nerve.l",
        "Ramo terminale del pudendo. Corre lungo il ramo dell'osso pubico, poi sul dorso del pene lateralmente all'arteria dorsale, "
        "e dà sensibilità alla cute e al glande.",
        "Nervo dorsale del pene", "Nervus dorsalis penis", "Pelvi", both_sides=True, parent="Pudendal nerve.l")


def lumbar():
    """Long nerves of the lumbar plexus. In the source they cross the kidneys: here they run inside the psoas or behind the kidney and join
    the old course further down. One line for both sides, clear of either kidney."""
    if not wanted("Iliohypogastric", "Ilio-inguinal", "Lateral femoral", "Femoral nerve", "Obturator nerve", "Femoral branch", "Genital branch"):
        return
    root = {"L1": [[12, 29, 1101], RAMI["L1"]], "L2": [[14, 24, 1068], RAMI["L2"]], "L3": [[14, 20, 1037], RAMI["L3"]], "L4": [[17, 27, 1010], RAMI["L4"]]}
    kr = S("Kidney.r")
    kid = [(S("Kidney.l"), 1.6), (Surf(kr.v * [-1, 1, 1], kr.f[:, ::-1]), 1.6)]
    psoas, ql, spine, hip = S("Psoas major.l"), S("Quadratus lumborum muscle.l"), (G(*SPINE), .9), S("Hip bone.l")

    def old(name):
        """Tubes of the source nerve from the top down, the longest first."""
        q = [(a, r) if a[0, 2] > a[-1, 2] else (a[::-1], r[::-1]) for a, r in lines(name)]
        return sorted(q, key=lambda x: -length(x[0])[-1])

    def rewrite(name, mesh, desc, it, la, region, **kw):
        put(name, mesh, name + ".l", desc, it, la, region, source="za", both_sides=True, replaces=[name + ".l"], **kw)

    wall = kid + [spine, (ql, .9), (S("Transversus abdominis muscle.l"), .7)]
    ih = old("Iliohypogastric nerve.l")[0][0]
    gen = old("Genitofemoral nerve.l")[0][0][0]  # upper end of the genitofemoral nerve: it hangs from the root of L1
    k = near_z(ih, 1052)
    c = route(np.vstack([root["L1"], [gen, [37, 33, 1091.5], [46, 41, 1089], [58, 42, 1080], [69, 41.5, 1067]], ih[k:k + 1]]), wall, 1.6, soft=4)
    print("      genitofemoral nerve starts %.1f mm from the root of L1" % np.linalg.norm(c - gen, axis=1).min())
    rewrite("Iliohypogastric nerve", nerve(np.vstack([c[:-1], ih[k:]]), 1.0, .5),
            "Nasce da L1, talvolta anche da T12, e corre fra i muscoli piatti dell'addome. Dà rami motori all'obliquo interno e al trasverso e "
            "sensibilità alla pelle sopra il pube e sul fianco.", "Nervo ileoipogastrico", "Nervus iliohypogastricus", "Addome")
    ii = old("Ilio-inguinal nerve.l")[0][0]
    k = near_z(ii, 1049)
    d = route(np.vstack([leave(c, .3), [[46, 40.5, 1081], [57, 41, 1071], [67, 41, 1059]], ii[k:k + 1]]), wall, 1.6, soft=4)
    k2 = near_z(ii, 899)
    end = route(ii[k2:], [(S("Pectineus muscle.l"), .8), (S("Femoral vein.l"), .8), (S("Femoral artery.l"), .8), (S("Great saphenous vein.l"), .6)], 1.8,
                ends=(True, False), soft=2)
    rewrite("Ilio-inguinal nerve", nerve(np.vstack([d[:-1], ii[k:k2], end]), .8, .5),
            "Nasce da L1 e percorre il canale inguinale accanto al funicolo spermatico nell'uomo, al legamento rotondo dell'utero nella donna. "
            "Dà sensibilità alla vicina pelle della coscia e, davanti, ai genitali esterni: radice del pene e scroto nell'uomo, monte di Venere e grande labbro nella donna.", "Nervo ileoinguinale", "Nervus ilioinguinalis", "Arto inferiore")

    # Lateral femoral cutaneous nerve: out of the lateral border of the psoas, over the iliacus to the anterior superior iliac spine.
    lf = old("Lateral femoral cutaneous nerve.l")
    main = lf[0][0]
    k = near_z(main, 923)
    c = route(np.vstack([root["L2"], [[27, 24, 1056], [40, 20, 1044], [52, 17, 1032], [63, 15, 1016], [74, 9, 1000], [87, -3, 982], [98, -22, 965], [105, -42, 946]], main[k:k + 1]]),
              kid + [spine, (S("Iliacus muscle.l"), .8), (hip, .8), (S("Transversus abdominis muscle.l"), .8), (S("Internal abdominal oblique muscle.l"), .6)],
              1.8, soft=30)
    r3 = route(np.vstack([root["L3"], [[26, 20, 1031], [40, 17, 1030]], [at(c, .32)], [at(c, .34)]]), [spine], 1.6, soft=3)
    rewrite("Lateral femoral cutaneous nerve", join(nerve(np.vstack([c[:-1], main[k:]]), .85, .5), nerve(r3, .6, .6, sides=8),
                                                    *[nerve(a, q[0], q[-1], sides=8) for a, q in lf[1:]]),
            "Nervo sensitivo (L2-L3) che passa sotto il legamento inguinale vicino alla spina iliaca anteriore superiore e raggiunge la pelle del lato esterno della "
            "coscia. Se è compresso dà bruciore e formicolio (meralgia parestesica).", "Nervo cutaneo femorale laterale", "Nervus cutaneus lateralis femoris", "Arto inferiore")

    # Femoral nerve: roots join inside the psoas, the trunk leaves it at the lower lateral border and runs in the groove with the iliacus.
    fe = old("Femoral nerve.l")[0][0]
    k, k2 = near_z(fe, 934), near_z(fe, 862)
    art = [(S("Femoral artery.l"), 2.0), (S("Femoral vein.l"), 2.0)]
    J = [56, 18, 992]
    c = route(np.vstack([root["L3"], [[28, 21, 1027], [42, 21, 1012], J, [66, 15, 974], [73, 3, 955], [76, -11, 942]], fe[k:k2 + 1:2]]),
              kid + [spine, (S("Iliacus muscle.l"), 1.2), (hip, 1.5)] + art, 1.8, soft=4)
    low = route(fe[k2:], art + [(S("Pectineus muscle.l"), .9)], 2.4, ends=(True, False), soft=30)
    c = np.vstack([c[:-1], low])
    i = near_z(c, 940)
    c = np.vstack([c[:i], route(c[i:], [], 2.4, soft=6)])
    j = [at(c, u) for u in (length(c)[int(np.argmin(np.linalg.norm(c - J, axis=1)))] / length(c)[-1] + np.array([0, .012]))]
    f2 = route(np.vstack([root["L2"], [[30, 24, 1050], [42, 22, 1028], [51, 20, 1008]], j]), kid + [spine], 1.8, soft=3)
    f4 = route(np.vstack([root["L4"], [[31, 27, 1003], [44, 23, 997]], j]), [spine], 1.8, soft=3)
    rewrite("Femoral nerve", join(tube(c, np.interp(c[:, 2], [628, 780, 850, 900, 985, 1010], [.5, 1.0, 1.4, 1.8, 1.8, 1.1]), sides=12, step=2.0),
                                  nerve(f2, 1.0, 1.1), nerve(f4, 1.0, 1.1)),
            "Il ramo più grosso del plesso lombare (L2-L4). Scende nel solco fra psoas e iliaco e passa sotto il legamento inguinale, di lato all'arteria. "
            "Muove il quadricipite, che estende il ginocchio, e dà sensibilità alla parte anteriore della coscia.", "Nervo femorale", "Nervus femoralis", "Arto inferiore")

    # Obturator nerve: leaves the psoas at its medial border, at the pelvic brim.
    ob = next(a for a, _ in old("Obturator nerve.l") if a[-1, 2] < 870)
    k = near_z(ob, 949)
    J = [38, 22, 992]
    ves = [(G(*[n for n in ("Common iliac vein.l", "Common iliac artery.l", "Internal iliac vein.l", "External iliac vein.l") if have(n)]), 1.3)]
    c = route(np.vstack([root["L3"], [[25, 22, 1022], [32, 23, 1008], J, [42, 23, 974], [46, 22.5, 960]], ob[k:k + 1]]), [spine, (hip, 1.2)] + ves, 1.8, soft=4)
    j = [at(c, u) for u in (length(c)[int(np.argmin(np.linalg.norm(c - J, axis=1)))] / length(c)[-1] + np.array([0, .04]))]
    o2 = route(np.vstack([root["L2"], [[26, 25, 1050], [33, 25, 1028], [36, 24, 1010]], j]), kid + [spine], 1.8, soft=3)
    o4 = route(np.vstack([root["L4"], [[28, 27, 1002]], j]), [spine], 1.6, soft=3)
    rewrite("Obturator nerve", join(nerve(np.vstack([c[:-1], ob[k:]]), 1.0, 1.0), nerve(o2, .7, .8, sides=8), nerve(o4, .7, .8, sides=8)),
            "Nasce dal plesso lombare (L2-L4), corre sulla parete del bacino ed entra nella coscia per il canale otturatorio. Muove i muscoli adduttori e dà "
            "sensibilità a una zona della faccia interna della coscia.", "Nervo otturatorio", "Nervus obturatorius", "Arto inferiore")

    # Femoral branch of the genitofemoral nerve: on the front of the psoas, behind the bowel, then beside the external iliac artery.
    gf = old("Femoral branch of genitofemoral nerve.l")
    a = gf[0][0]
    k = near_z(a, 877)
    il = S("Ileum")
    bed = G("Psoas major.l", "Psoas minor.l", "External iliac artery.l", "External iliac vein.l")
    way = []
    for x, z in ((41, 1006), (41, 995), (41, 984), (42, 970), (46, 956), (53, 942), (56, 928), (56, 912), (54, 897)):
        h = bed.b.ray_cast(Vector((x, -140, z)), Vector((0, 1, 0)), 200)
        way.append([x, h[0].y - .9, z])
    c = route(np.vstack([a[:1], way, a[k:k + 1]]), [(Surf(il.v * [-1, 1, 1], il.f[:, ::-1]), .9), (bed, .8), (S("Omental appendices"), .7), (S("Femoral artery.l"), .8), (S("Femoral vein.l"), .8)], 1.8, soft=3)
    c = np.vstack([c[:-1], route(a[k:], [(S("Femoral vein.l"), .7), (S("Femoral artery.l"), .7)], 1.8, ends=(True, False), soft=2)])
    rewrite("Femoral branch of genitofemoral nerve", join(nerve(c, .6, .3, sides=8), *[nerve(b, max(q[0], .3), .2, sides=8) for b, q in gf[1:]]),
            "Ramo sensitivo che passa sotto il legamento inguinale accanto all'arteria femorale e raggiunge la pelle della parte alta e anteriore della coscia.",
            "Ramo femorale del nervo genitofemorale", "Ramus femoralis nervi genitofemoralis", "Arto inferiore", parent="Genitofemoral nerve.l")
    a = old("Genital branch of genitofemoral nerve.l")[0][0]
    k = near_z(a, 899)
    cord = [(S("Pectineus muscle.l"), .8), (S("Femoral vein.l"), .8), (S("Femoral artery.l"), .8), (S("Ductus deferens.l"), .6)]
    c = np.vstack([a[:k], route(a[k:], cord, 1.8, ends=(True, False), soft=12)])
    rewrite("Genital branch of genitofemoral nerve", nerve(c, .5, .4, sides=8),
            "Ramo che entra nel canale inguinale con il funicolo spermatico. Muove il muscolo cremastere e dà sensibilità alla parte anteriore dello scroto; "
            "nella donna segue il legamento rotondo dell'utero.", "Ramo genitale del nervo genitofemorale", "Ramus genitalis nervi genitofemoralis", "Pelvi",
            parent="Genitofemoral nerve.l")


def spinal():
    """Ganglia L3-S5, posterior rami, subcostal nerve."""
    if wanted("Spinal ganglion"):
        old = R.surf("Spinal ganglion.l")
        gs = [([14, 20, 1037], (4.3, 2.8, 2.9), (3, -1, -1.5)), ([17, 27, 1010], (4.6, 3.0, 3.1), (3, 0, -2)), ([20.5, 34, 980.5], (5, 3.2, 3.3), (3, 0, -3)),
              ([13, 54, 946], (5, 3.1, 3.1), (1.6, -1, -3)), ([8.5, 67, 932], (4, 2.6, 2.6), (1.5, 0, -3)), ([8, 77.5, 911], (3, 2.1, 2.1), (1, 0, -3)),
              ([8, 82, 893], (2.2, 1.6, 1.6), (1, 0, -2)), ([5, 85, 880], (1.6, 1.1, 1.1), (.6, 0, -2))]
        new = [blob(sd_ellipsoid(np.array(c, float), r, frame([0, -1, 0], a)), [np.array([c], float)], max(r) + 1, .45) for c, r, a in gs]
        put("Spinal ganglion", join((old.v, old.f), *new), "Spinal ganglion.l",
            "Rigonfiamento della radice posteriore di ogni nervo spinale, di solito nel foro intervertebrale; quelli sacrali stanno dentro il canale sacrale. "
            "Contiene i corpi cellulari dei neuroni della sensibilità.",
            "Ganglio spinale", "Ganglion spinale", "Dorso", both_sides=True, replaces=["Spinal ganglion.l"], open_ok=True)
    if wanted("Posterior branches of spinal nerves"):
        C = {"C3": (14, 18, 1518), "C4": (13, 16, 1504), "C5": (13, 16, 1490), "C6": (17, 17, 1473), "C7": (15, 23, 1458), "C8": (14, 29, 1448),
             "T1": (14, 35, 1435), "T2": (14, 44, 1416), "T3": (14, 55, 1397), "T4": (12, 63, 1374), "T5": (14, 69, 1348), "T6": (14, 72, 1321),
             "T7": (14, 73, 1290), "T8": (13, 68, 1260), "T9": (12, 64, 1232), "T10": (15, 58, 1200), "T11": (13, 50, 1169), "T12": (14, 38, 1132),
             "L1": (12, 29, 1101), "L2": (14, 24, 1068), "L3": (14, 20, 1037), "L4": (17, 27, 1010), "L5": (20.5, 34, 980.5)}
        ob = [(G(*SPINE, *["%s rib.l" % n for n in ("First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth",
                                                    "Eleventh", "Twelfth")]), .7)]
        ql, ili, lon = [S(n) for n in ("Quadratus lumborum muscle.l", "Iliocostalis lumborum muscle.l", "Longissimus thoracis muscle.l")]

        def mid(s, x, z):
            """Middle of the muscle between its back and front face."""
            h = s.b.ray_cast(Vector((x, 130, z)), Vector((0, -1, 0)), 160)
            if h[0] is None:
                return None
            g = s.b.ray_cast(h[0] - Vector((0, .05, 0)), Vector((0, -1, 0)), 60)
            return np.array([x, (h[0].y + (g[0].y if g[0] is not None else h[0].y - 3)) / 2, z])

        def lumbar(k, c):
            """Lateral branch between transverse processes, round the medial border of quadratus lumborum into
            iliocostalis; intermediate one into longissimus; medial one to the laminae and multifidus."""
            z = c[2] - 8
            stem = route([c, c + [4.5, 2, -1.5], [23.5, c[1] + 10, z + 2], [24.5, c[1] + 16, z]], ob + [(ql, .9)], 1.6, ends=(True, False), soft=3)
            out = [nerve(stem, .75, .75, sides=8)]
            ways = [[stem[-1] + [-6, 6, -5], stem[-1] + [-12, 11, -13]]]
            q = section(lon, z - 14)
            q = q[q[:, 0] > 0]
            w = mid(lon, np.percentile(q[:, 0], 62), z - 14)
            ways.append([(stem[-1] + w) / 2 + [0, 0, 1], w])
            if k != "L5":  # Bogduk: L5 has no lateral branch
                q = section(ili, z - 20)
                x0, x1 = q[:, 0].min(), q[:, 0].max()
                e = [mid(ili, x0 + (x1 - x0) * u, z - v) for u, v in ((.12, 15), (.4, 23), (.62, 31))]
                m = section(ql, z - 8)
                m = m[np.abs(m[:, 1] - (stem[-1][1] + e[0][1]) / 2) < 4]
                xm = min(m[:, 0].min() - 1.6, 27) if len(m) else 26
                ways.append([[xm, (stem[-1][1] + e[0][1]) / 2, z - 8], *e])
            for i, way in enumerate(ways):
                a = route(np.vstack([leave(stem, 1.0), way]), ob + [(ql, .8)], 1.6, ends=(True, False), soft=2)
                out.append(nerve(a, .6, .33, sides=8))
                if i == 2:
                    v = a[len(a) // 4:]
                    n = sum(ql.inside(x) for x in v), sum(S("Hip bone.l").inside(x) for x in v), sum(ili.inside(x) for x in v)
                    print("      %s lateral branch: %d points, in quadratus %d, hip bone %d, iliocostalis %d" % (k, len(v), *n))
                    if n[0] + n[1] > .02 * len(v):
                        print("      check: lateral branch of", k)
            return out

        parts = []
        for k, c in C.items():
            c = np.array(c, float)
            if k[0] == "L" or k == "T12":
                parts += lumbar(k, c)
                continue
            z = {"C": -3, "T": -9}[k[0]]
            w = {"C": 23, "T": 21}[k[0]]
            y = {"C": 16, "T": 13}[k[0]]
            r = .7 if k[0] != "C" else .6
            stem = route([c, c + [4, 1.5, z * .15], [w - 1, c[1] + y * .55, c[2] + z * .4], [w, c[1] + y, c[2] + z * .7]], ob, 1.6, ends=(True, False), soft=3)
            lat, med = {"C": ([[7, 9, -4], [11, 20, -9]], [[-7, 10, -4], [-15, 26, -8]]),
                        "T": ([[8, 5, -8], [18, 12, -18]], [[-6, 8, -6], [-14, 17, -14]])}[k[0]]
            parts.append(nerve(stem, r, r, sides=8))
            for b in (lat, med):
                parts.append(nerve(route(np.vstack([leave(stem, 1.0), stem[-1] + np.array(b, float)]), ob, 1.6, ends=(True, False), soft=3), r * .85, .35, sides=8))
        put("Posterior branches of spinal nerves", join(*parts), "Intercostal nerves.l",
            "Rami che dai nervi spinali vanno all'indietro fra i processi trasversi e si dividono in un ramo mediale e uno laterale; ai lombi se ne aggiunge uno "
            "intermedio, e a L5 manca il laterale. Innervano i muscoli profondi del dorso, le articolazioni fra le vertebre e la cute vicina alla colonna.",
            "Rami posteriori dei nervi spinali", "Rami posteriores nervorum spinalium", "Dorso", both_sides=True)
    if wanted("Subcostal nerve"):
        ob = [(G("Twelfth rib.l", "Vertebra T12", "Vertebra L1"), .9), (S("Subcostal artery.l"), .9), (S("Quadratus lumborum muscle.l"), .7)]
        a = route([[14, 38, 1132], [19, 37, 1130], [25, 40, 1128], [32, 48, 1123], [42, 58, 1112], [54, 62, 1096], [66, 56, 1078], [75, 47, 1065]], ob, soft=4)
        tr = S("Transversus abdominis muscle.l")
        b = drape(np.vstack([a[-3:], [[90, 37, 1052], [104, 20, 1040], [110, 0, 1026], [109, -22, 1010], [101, -45, 994], [85, -67, 978], [62, -84, 964],
                                      [40, -92, 954]]]), tr, 1.0, ends=(True, False))
        c = np.vstack([a[:-3], b])
        c = route(c[::5], [], soft=14)
        la = dense(np.vstack([leave(c, .42), at(c, .42) + [[5, -1, -8], [12, -2, -20], [16, -3, -36]]]), 1.8)
        put("Subcostal nerve", join(nerve(c, 1.2, .5), nerve(la, .6, .35, sides=8)), "Intercostal nerves.l",
            "Ramo anteriore del dodicesimo nervo toracico. Corre sotto la dodicesima costa, davanti al quadrato dei lombi, poi fra i muscoli trasverso e obliquo interno "
            "fino al retto dell'addome. Un ramo cutaneo laterale raggiunge la cute sopra la cresta iliaca.",
            "Nervo sottocostale", "Nervus subcostalis", "Addome", both_sides=True)


# ------------------------------------------------------------------ brachial plexus, leg

def brachial():
    if not wanted("cord of brachial plexus", "Median nerve", "Musculocutaneous nerve"):
        return
    art = [(S("Axillary artery.l"), 1.6)]
    lat = route([[109, 14, 1400.5], [113, 13.5, 1397.5], [122, 11.5, 1389.5], [132, 11, 1377], [139, 10.5, 1367]], art, 1.6, soft=3)
    put("Lateral cord of brachial plexus", nerve(lat, 1.7, 1.6, sides=12), "Posterior cord of brachial plexus.l",
        "Cordone formato dalle divisioni anteriori dei tronchi superiore e medio, laterale all'arteria ascellare. Dà il nervo pettorale laterale e si divide nel "
        "nervo muscolocutaneo e nella radice laterale del nervo mediano.",
        "Fascicolo laterale del plesso brachiale", "Fasciculus lateralis plexus brachialis", "Arto superiore", both_sides=True)
    uln = max(lines("Ulnar nerve.l"), key=lambda a: length(a[0])[-1])[0]
    uln = uln if uln[0, 2] > uln[-1, 2] else uln[::-1]
    k = near_z(uln, 1366)
    put("Medial cord of brachial plexus", nerve(dense(np.vstack([uln[0] + [-1.5, .4, .6], uln[:k + 1]]), 1.6), 1.75, 1.6, sides=12), "Posterior cord of brachial plexus.l",
        "Cordone che continua la divisione anteriore del tronco inferiore, medialmente all'arteria ascellare. Dà la radice mediale del nervo mediano, il nervo ulnare "
        "e i nervi cutanei mediali di braccio e avambraccio.",
        "Fascicolo mediale del plesso brachiale", "Fasciculus medialis plexus brachialis", "Arto superiore", both_sides=True)
    # Median nerve: two roots meet in front of the axillary artery.
    med = [(a, q) for a, q in lines("Median nerve.l")]
    main = max(med, key=lambda a: length(a[0])[-1])
    a = main[0] if main[0][0, 2] > main[0][-1, 2] else main[0][::-1]
    q = main[1] if main[0][0, 2] > main[0][-1, 2] else main[1][::-1]
    j = near_z(a, 1290)
    start = route(np.vstack([[[146, 3.5, 1351], [152, 3.5, 1343], [160, 6, 1330], [168, 9, 1315]], a[j:j + 3]]), art, 1.8, soft=3)
    r1 = route(np.vstack([leave(lat, .97), [[144, 6.5, 1358], start[1]]]), art, 1.4, soft=2)
    ub = uln[k] if k else uln[0]
    r2 = route(np.vstack([[uln[k - 1], ub], [[140, 1.5, 1358], start[1]]]), art, 1.4, soft=2)
    c = np.vstack([start[:-2], a[j + 2:]])
    parts = [tube(c, np.r_[np.full(len(start) - 2, q[j] + .15), q[j + 2:]], sides=12, step=2.4), nerve(r1, 1.2, 1.3), nerve(r2, 1.1, 1.3)]
    parts += [nerve(b, w[0], w[-1], sides=8) for b, w in med if b is not main[0]]
    put("Median nerve", join(*parts), "Median nerve.l",
        "Nasce da due radici, dai fascicoli laterale e mediale del plesso brachiale, unite davanti all'arteria ascellare. Scende lungo l'arteria brachiale, attraversa "
        "l'avambraccio e il canale del carpo. Muove la maggior parte dei flessori dell'avambraccio e i muscoli del pollice; dà sensibilità al palmo e alle prime tre dita e mezza.",
        "Nervo mediano", "Nervus medianus", "Arto superiore", both_sides=True, replaces=["Median nerve.l"])
    ms, mq = max(lines("Musculocutaneous nerve.l"), key=lambda a: length(a[0])[-1])
    ms, mq = (ms, mq) if ms[0, 2] > ms[-1, 2] else (ms[::-1], mq[::-1])
    top = route(np.vstack([leave(lat, .93), [[148, 11.5, 1355], [160, 10, 1337]], ms[:3]]), art, 1.8, soft=3)
    c = np.vstack([top[:-2], ms[2:]])
    put("Musculocutaneous nerve", tube(c, np.r_[np.full(len(top) - 2, mq[0]), mq[2:]], sides=10, step=2.2), "Musculocutaneous nerve.l",
        "Ramo del fascicolo laterale del plesso brachiale. Perfora il muscolo coracobrachiale, scende fra bicipite e brachiale, che innerva, e continua "
        "nell'avambraccio come nervo cutaneo laterale.",
        "Nervo muscolocutaneo", "Nervus musculocutaneus", "Arto superiore", both_sides=True, replaces=["Musculocutaneous nerve.l"])


def sural():
    if not wanted("Lateral sural cutaneous nerve"):
        return
    gas = G("Lateral head of gastrocnemius.l", "Crural fascia.l")
    cf = max(lines("Common fibular nerve.l"), key=lambda a: length(a[0])[-1])[0]
    cf = cf if cf[0, 2] > cf[-1, 2] else cf[::-1]
    s = near_z(cf, 497)
    a = np.vstack([cf[s - 1:s + 1], [[96, 66, 481], [103, 82, 462]]])
    b = drape([[103, 82, 462], [110, 92, 435], [116, 95, 400], [122, 91, 360], [127, 83, 315], [128, 74, 270], [126, 67, 230]], gas, 1.0, 3.0, ends=(False, False))
    c = route(np.vstack([a[:-1], b[1::5], b[-1:]]), [(S("Lateral head of gastrocnemius.l"), .9)], soft=4)
    tw = [nerve(drape(np.vstack([leave(c, u), w]), gas, .9, 2.4, ends=(True, False)), .5, .3, sides=8) for u, w in (
        (.35, [[126, 80, 385], [133, 66, 360]]), (.6, [[134, 64, 295], [135, 50, 265]]))]
    put("Lateral sural cutaneous nerve", join(nerve(c, .9, .4), *tw), "Sural communicating branch of common fibular nerve.l",
        "Ramo del nervo fibulare comune che scende sul capo laterale del gastrocnemio e dà sensibilità alla cute posteriore e laterale della parte alta della gamba.",
        "Nervo cutaneo laterale della sura", "Nervus cutaneus lateralis surae", "Arto inferiore", both_sides=True, parent="Common fibular nerve.l")


# ------------------------------------------------------------------ head: trigeminal nerve and orbit

def head():
    if not wanted("Trigeminal", "Ophthalmic", "Frontal nerve", "Supra-orbital", "Supratrochlear nerve", "Nasociliary", "Lacrimal nerve", "Ciliary", "ciliary",
                  "ethmoidal nerve", "Infratrochlear", "Maxillary nerve", "Infra-orbital nerve", "ganglion", "Auriculotemporal", "alveolar", "palatine",
                  "Zygomatic", "petrosal", "pterygoid canal", "Mandibular", "Motor root"):
        return
    # BodyParts3D: the eye muscles are the same shapes in both models.
    eye = {"Sclera.l": "FJ1317", "Lateral rectus muscle.l": "FJ1304", "Medial rectus muscle.l": "FJ1308", "Inferior rectus muscle.l": "FJ1295",
           "Superior rectus muscle.l": "FJ1323", "Superior oblique muscle.l": "FJ1322"}
    fit, res = register([(bp3d(v)[0], R.surf(k)) for k, v in eye.items()], rounds=12)
    print("orbit: residuals %.2f / %.2f mm" % res)
    assert res[0] < 2

    scl, bulb = S("Sclera.l"), R.surf("Sclera.l").v.mean(0)

    def rim(d):
        """Distance of the outer face of the sclera from the centre of the eyeball."""
        h = scl.b.ray_cast(Vector(bulb + d * 40), Vector(-d))
        return np.linalg.norm(np.array(h[0]) - bulb) if h[0] is not None else 14.3  # opening of the optic nerve

    def bp(base, fj, fma, desc, it, la, parent, more=None, **kw):
        v, f = bp3d(*fj.split("+"))
        if "ciliary nerves" in base:  # they end where they pierce the sclera
            w = fit(v)
            d = unit(w - bulb)
            v, f, _ = clip(v, f, np.linalg.norm(w - bulb, axis=1) - np.array([rim(x) for x in d]) + .5)
            v, f = close(v, f)
        if more is not None:
            m = more(fit(v))
            v, f = join((fit(v), f), *m)
            v = (v - fit.t) @ fit.R / fit.s
        if parent:
            kw["parent"] = parent
        put(base, (fit(v), f), "Ophthalmic nerve.l", desc, it, la, "Testa", both_sides=True, source="%s, FMA%s" % (fj.replace("+", " "), fma), open_ok=True, **kw)

    # The Z-Anatomy tubes start inside the pons, above the petrous bone. Here the ganglion lies on the front of the petrous apex
    # and the three divisions run from it to the old tubes.
    tem = S("Temporal bone.l")

    def on_petrous(x, y, lift):
        h = tem.b.ray_cast(Vector((x, y, 1600)), Vector((0, 0, -1)))
        q, n, _ = tem.near(np.array(h[0]))
        return q + (n if n[2] > 0 else -n) * lift
    A = np.array([on_petrous(17.6, -3.6, 1.9), on_petrous(20.2, -3.2, 2.1), on_petrous(22.8, -3.4, 1.9)])
    base = [(G("Sphenoid bone", "Temporal bone.l"), 1.4), (S("Internal carotid artery.l"), 1.5)]
    oph = max(lines("Ophthalmic nerve.l"), key=lambda a: length(a[0])[-1])
    i = int(np.argmin(np.abs(oph[0][:, 1] + 33)))
    v1 = route(np.vstack([[A[0]], A[0] + [.1, -4, 1.6], [[18, -12, 1591.2], [18.3, -17, 1594.2]], oph[0][near_y(oph[0], -24):i:2], [[21, -33.5, 1601.2]]]),
               base[1:], 1.4, soft=2)
    put("Ophthalmic nerve", nerve(v1, 1.25, .95, step=1.4), "Ophthalmic nerve.l",
        "Prima branca del trigemino, solo sensitiva. Corre nella parete laterale del seno cavernoso e, prima della fessura orbitaria superiore, si divide nei nervi "
        "frontale, lacrimale e nasociliare. Dà sensibilità a fronte, occhio e dorso del naso.",
        "Nervo oftalmico (V1)", "Nervus ophthalmicus (V1)", "Testa", both_sides=True, replaces=["Ophthalmic nerve.l"], parent="Trigeminal nerve (V).l")
    O, NC, F = "Ophthalmic nerve.l", "Nasociliary nerve.l", "Frontal nerve.l"
    bp("Frontal nerve", "FJ1290", "52640", "Il ramo più grosso del nervo oftalmico. Decorre sotto il tetto dell'orbita, sopra l'elevatore della palpebra, e si divide nei nervi "
       "sovraorbitario e sovratrocleare.", "Nervo frontale", "Nervus frontalis", O)
    bp("Supra-orbital nerve", "FJ1325", "52657", "Ramo del nervo frontale che esce dall'orbita per l'incisura o il foro sovraorbitario e sale nel cuoio capelluto. Dà sensibilità "
       "alla palpebra superiore e alla fronte.", "Nervo sovraorbitario", "Nervus supraorbitalis", F)
    bp("Supratrochlear nerve", "FJ1326", "52644", "Ramo mediale del nervo frontale. Esce dall'orbita sopra la troclea del muscolo obliquo superiore e dà sensibilità alla parte "
       "mediale della fronte e della palpebra superiore.", "Nervo sovratrocleare", "Nervus supratrochlearis", F)
    bp("Lacrimal nerve", "FJ1300", "52630", "Ramo sottile del nervo oftalmico che segue il margine superiore del retto laterale fino alla ghiandola lacrimale e alla palpebra superiore.",
       "Nervo lacrimale", "Nervus lacrimalis", O)
    bp("Nasociliary nerve", "FJ1310", "52670", "Ramo del nervo oftalmico che incrocia il nervo ottico verso la parete mediale dell'orbita. Porta la sensibilità del bulbo oculare, "
       "compresa la cornea, e di parte della cavità nasale.", "Nervo nasociliare", "Nervus nasociliaris", O)
    bp("Anterior ethmoidal nerve", "FJ1283", "52677", "Ramo del nasociliare che passa per il foro etmoidale anteriore e raggiunge la parte anteriore della cavità nasale.",
       "Nervo etmoidale anteriore", "Nervus ethmoideus anterior", NC)
    bp("Posterior ethmoidal nerve", "FJ1315", "52716", "Sottile ramo del nasociliare per il foro etmoidale posteriore, diretto al seno sfenoidale e alle cellule etmoidali posteriori.",
       "Nervo etmoidale posteriore", "Nervus ethmoideus posterior", NC)
    bp("Infratrochlear nerve", "FJ1296", "52699", "Ramo terminale del nasociliare. Passa sotto la troclea e dà sensibilità all'angolo mediale dell'occhio, al sacco lacrimale e alla radice del naso.",
       "Nervo infratrocleare", "Nervus infratrochlearis", NC)
    def under_sclera(w):
        """The two long ciliary nerves between sclera and choroid, on the nasal and temporal side, up to the ciliary body."""
        cho = S("Choroid.l")
        r = np.linalg.norm(w - bulb, axis=1)
        e = unit(w[np.argmin(r)] - bulb)
        out = []
        for goal in ([-.86, -.5, .04], [.86, -.5, .04]):
            way = [e, unit(np.array([goal[0] * .62, .78, -.12 if goal[0] > 0 else .08])), unit(np.array([goal[0], .2, .02])), unit(np.array(goal))]
            pts = []
            for d in unit(dense(np.array(way) * 12, 1.2)):
                h = cho.b.ray_cast(Vector(bulb + d * 40), Vector(-d))
                x = np.linalg.norm(np.array(h[0]) - bulb) if h[0] is not None else 0
                pts.append(bulb + d * ((x if x > 10 else rim(d) - 1.0) + .19))
            pts = np.array(pts)
            pts[0] = bulb + e * np.linalg.norm(pts[1] - bulb)
            out.append(nerve(pts, .18, .14, sides=8, step=.8))
        return out
    bp("Long ciliary nerves", "FJ1318", "82735", "Rami del nasociliare che perforano la sclera accanto al nervo ottico e corrono in avanti, uno per lato, fra sclera e coroide "
       "fino al corpo ciliare. Portano la sensibilità della cornea e le fibre simpatiche che dilatano la pupilla.",
       "Nervi ciliari lunghi", "Nervi ciliares longi", NC, more=under_sclera)
    bp("Sensory root of ciliary ganglion", "FJ1311", "52674", "Rametto che unisce il nervo nasociliare al ganglio ciliare; le sue fibre sensitive attraversano il ganglio senza interrompersi.",
       "Radice sensitiva del ganglio ciliare", "Radix sensoria ganglii ciliaris", NC)
    bp("Ciliary ganglion", "FJ1288", "53550", "Piccolo ganglio parasimpatico di circa 2 mm fra il nervo ottico e il retto laterale. Riceve fibre dal nervo oculomotore per il muscolo "
       "sfintere della pupilla e il muscolo ciliare.", "Ganglio ciliare", "Ganglion ciliare", None)
    bp("Short ciliary nerves", "FJ1319", "7041", "Sottili rami che dal ganglio ciliare raggiungono la parte posteriore del bulbo oculare attorno al nervo ottico. Restringono la pupilla e "
       "regolano l'accomodazione.", "Nervi ciliari brevi", "Nervi ciliares breves", "Ciliary ganglion.l")

    # Parasympathetic root: from the inferior division of the oculomotor nerve to the lower back corner of the ganglion.
    inf3 = line("Oculomotor nerve (III).l", [18.6, -35.9, 1600.4], [29.3, -55.4, 1574.5])
    v, f = bp3d("FJ1288")
    gan = fit(v)
    k = int(np.argmin(np.linalg.norm(inf3 - [23.4, -41.4, 1592], axis=1)))
    tip = gan[np.argmin(gan[:, 2] - 1.0 * gan[:, 1] * -.6)]
    para = dense(np.vstack([inf3[k - 1:k + 1], (inf3[k] + tip) / 2 + [.5, -.5, .4], tip + unit(gan.mean(0) - tip) * .8]), .6)
    put("Parasympathetic root of ciliary ganglion", nerve(para, .5, .42, step=.6), "Oculomotor nerve (III).l",
        "Corto rametto, detto anche radice motoria o oculomotoria, che dal ramo inferiore del nervo oculomotore raggiunge il ganglio ciliare. Porta le fibre "
        "parasimpatiche che, dopo la sinapsi nel ganglio, restringono la pupilla e regolano l'accomodazione.",
        "Radice parasimpatica del ganglio ciliare", "Radix parasympathica ganglii ciliaris", "Testa", both_sides=True, parent="Oculomotor nerve (III).l")

    # Trigeminal ganglion: crescent in its impression on the petrous apex.
    tri = lines("Trigeminal nerve (V).l")
    stem = [a if a[0, 2] > a[-1, 2] else a[::-1] for a, _ in tri if a[:, 2].min() < 1588][0]
    mx = max(lines("Maxillary nerve.l"), key=lambda a: length(a[0])[-1])[0]
    v2 = route(np.vstack([[A[1] + [-.6, -.4, 0]], [[19.3, -8.5, 1587.4], [18.7, -14, 1589.2]], mx[near_y(mx, -19)][None]]), base, 1.4, soft=2)
    v3 = route(np.vstack([[A[2]], [[22.9, -8, 1584.8], [22.7, -11.5, 1583.2]], stem[near_z(stem, 1581):near_z(stem, 1578)]]), base[1:], 1.2, soft=2)
    pons, mcp = S("Pons.l"), S("Middle cerebellar peduncle.l")
    out = next(p for p in dense([[10, 9.5, 1590.4], [24, 7.5, 1588.8]], .4) if not pons.inside(p) and not mcp.inside(p))
    # Both roots begin at the surface, their rounded ends hardly sunk into the pons.
    q, n, _ = pons.near(out)
    n = n if (out - q) @ n >= 0 else -n
    into = q + n * 1.1
    root = np.vstack([[into], route([q + n * 2.0, out + n * 1.2 + [1.2, -2.2, -.5], (out + A[1]) / 2 + [.6, 1.2, .4], A[1] + [0, 2.4, .2], A[1]],
                                    [(pons, 1.9), (tem, 1.3)], 1.0, ends=(False, True), soft=2)])
    free = sum(np.linalg.norm(b - a) for a, b in zip(root[1:-1], root[2:]))
    print("      trigeminal root leaves the pons at", out.round(1), "free length %.1f mm; ganglion to temporal bone %.1f mm" % (free, tem.dist(A).min()))
    put("Trigeminal nerve (V)", tube(root, np.linspace(1.75, 1.6, len(root)), sides=14, step=1.2, flat=.8, up=[0, 0, 1]), "Trigeminal nerve (V).l",
        "Quinto nervo cranico, il principale nervo sensitivo della faccia. Emerge dal lato del ponte con una grossa radice sensitiva e una sottile radice motoria, "
        "scavalca l'apice della rocca petrosa e nel ganglio trigeminale si divide nei nervi oftalmico, mascellare e mandibolare.",
        "Nervo trigemino (V)", "Nervus trigeminus (V)", "Testa", both_sides=True, replaces=["Trigeminal nerve (V).l"])
    put("Mandibular nerve", nerve(np.vstack([v3, stem[near_z(stem, 1578) + 1:]]), 1.35, 1.5, step=1.3, sides=12), "Trigeminal nerve (V).l",
        "Terza branca del trigemino, la sola con fibre motorie. Esce dal cranio per il foro ovale e si divide in una parte anteriore, soprattutto motoria per i muscoli "
        "masticatori, e una posteriore, sensitiva per lingua, denti inferiori, mento e tempia.",
        "Nervo mandibolare (V3)", "Nervus mandibularis (V3)", "Testa", both_sides=True, parent="Trigeminal nerve (V).l")
    # The Z-Anatomy objects "Motor/Sensory root of trigeminal nerve" are the nuclei:
    # the corrections of the brain area rename them, so the true root gets "(V)".
    q, m, _ = pons.near(out + [-.6, -.6, -2.4])
    m = m if m @ n > 0 else -m
    mot = route(np.vstack([[q - m * .4], [q + m * .6], [out + [.3, -2.6, -2.8]], [A[1] + [-1.4, 2.6, -1.1]], [A[1] + [.8, -1.5, -1.9]], [A[2] + [-.4, -3.2, -1.2]],
                           v3[len(v3) // 2] + [-.6, 0, -.6]]), [(pons, .55), (tem, .5)], 1.2, soft=2)
    mot[0] = q - m * .4
    put("Motor root of trigeminal nerve (V)", nerve(mot, .55, .5, sides=8), "Trigeminal nerve (V).l",
        "Sottile radice che esce dal ponte medialmente a quella sensitiva, passa sotto il ganglio trigeminale e si unisce al nervo mandibolare. Muove i muscoli masticatori.",
        "Radice motoria del nervo trigemino", "Radix motoria nervi trigemini", "Testa", both_sides=True, parent="Trigeminal nerve (V).l")
    n = unit(np.mean([(lambda h: h[1] if h[1][2] > 0 else -h[1])(tem.near(a)) for a in A], 0))
    fr = [unit(A[2] - A[0]), None, None]
    fr[2] = unit(n - fr[0] * (n @ fr[0]))
    fr[1] = np.cross(fr[2], fr[0])
    fs = [sd_ellipsoid(a, r, fr) for a, r in zip(A, [(2.8, 2.7, 1.5), (3.8, 2.6, 1.7), (2.8, 2.7, 1.5)])]
    fs += [sd_tube([A[1], A[1] + [0, 2.4, .2], root[-4]], [1.9, 1.7, 1.5]), sd_tube([A[0], v1[3]], [1.8, 1.15]), sd_tube([A[1], v2[3]], [1.8, 1.25]),
           sd_tube([A[2], v3[3]], [1.9, 1.25])]
    put("Trigeminal ganglion", lambda: blob(blend(1.4, *fs), [A], 8, .5), "Trigeminal nerve (V).l",
        "Ganglio sensitivo del nervo trigemino, a forma di mezzaluna, in una fossetta all'apice della rocca petrosa. Dal suo margine convesso escono le tre branche: "
        "oftalmica, mascellare e mandibolare.",
        "Ganglio trigeminale", "Ganglion trigeminale", "Testa", both_sides=True, parent="Trigeminal nerve (V).l")

    # Maxillary nerve, split where it enters the orbital floor.
    L = lines("Maxillary nerve.l")
    a, q = max(L, key=lambda a: length(a[0])[-1])
    i = int(np.argmin(np.linalg.norm(a - [23, -42.5, 1578], axis=1)))
    k = near_y(a[:i], -19)
    put("Maxillary nerve", nerve(np.vstack([v2, a[k + 1:i + 1]]), 1.3, 1.1, step=1.4), "Maxillary nerve.l",
        "Seconda branca del trigemino, solo sensitiva. Esce dal cranio per il foro rotondo, attraversa la fossa pterigopalatina e continua nel nervo infraorbitario. "
        "Dà sensibilità a guancia, naso, labbro superiore, palato e denti superiori.",
        "Nervo mascellare (V2)", "Nervus maxillaris (V2)", "Testa", both_sides=True, replaces=["Maxillary nerve.l"], parent="Trigeminal nerve (V).l")
    tw = [nerve(b, max(w[0], .3), max(w[-1], .2), sides=8, step=1.0) for b, w in L if b is not a and len(b) > 3]
    put("Infra-orbital nerve", join(tube(a[i - 1:], np.interp(np.arange(len(a) - i + 1), [0, 12, len(a) - i], [1.05, .85, .35]), sides=10, step=1.3), *tw), "Maxillary nerve.l",
        "Continuazione del nervo mascellare nel canale infraorbitario, sul pavimento dell'orbita. Esce sulla faccia dal foro omonimo e si apre in rami per palpebra inferiore, "
        "lato del naso e labbro superiore.",
        "Nervo infraorbitario", "Nervus infraorbitalis", "Testa", both_sides=True, parent="Maxillary nerve.l")

    g = np.array([24.6, -39.8, 1573.6])
    m = a[i - 1]
    put("Pterygopalatine ganglion", lambda: blob(blend(.8, sd_ellipsoid(g, (1.3, 1.9, 2.4)), sd_tube([g + [.3, .4, 1], a[i - 2]], [.5, .45]),
                                                 sd_tube([g + [.3, -.6, 1], a[i + 1]], [.5, .45]), sd_tube([g, g + [.2, .4, -5]], [.8, .55]),
                                                 sd_tube([g, g + [-.8, 2.6, .4]], [.6, .45])), [g[None], m[None]], 6.5, .4), "Maxillary nerve.l",
        "Ganglio parasimpatico appeso al nervo mascellare nella fossa pterigopalatina. Le sue fibre stimolano la ghiandola lacrimale e le ghiandole di naso e palato.",
        "Ganglio pterigopalatino", "Ganglion pterygopalatinum", "Testa", both_sides=True)
    upper_jaw(a, i, g)
    e = stem[-1]
    g2 = np.array([e[0] - 2.2, e[1] + .4, e[2] - 1.8])
    put("Otic ganglion", lambda: blob(blend(.8, sd_ellipsoid(g2, (1.1, 2.0, 1.6)), sd_tube([g2, e + [-.5, 0, .3]], [.6, .5])), [g2[None], e[None]], 3.5, .35),
        "Trigeminal nerve (V).l",
        "Piccolo ganglio parasimpatico appena sotto il foro ovale, sul lato mediale del nervo mandibolare. Invia alla parotide, attraverso il nervo auricolotemporale, le fibre che stimolano la saliva.",
        "Ganglio otico", "Ganglion oticum", "Testa", both_sides=True)
    lin = max(lines("Lingual nerve.l"), key=lambda a: length(a[0])[-1])[0]
    k = int(np.argmin(np.linalg.norm(lin - [21, -33, 1523.5], axis=1)))
    p0, p1 = lin[max(k - 1, 0)], lin[min(k + 1, len(lin) - 1)]
    g3 = lin[k] + [.3, -.3, -3.6]
    put("Submandibular ganglion", lambda: blob(blend(.7, sd_ellipsoid(g3, (1.2, 1.8, 1.3)), sd_tube([g3, p0], [.5, .4]), sd_tube([g3, p1], [.5, .4]),
                                                    sd_tube([g3, g3 + [1.5, .5, -2.6]], [.5, .3])), [g3[None], p0[None], p1[None]], 4.5, .35), "Lingual nerve.l",
        "Piccolo ganglio parasimpatico appeso al nervo linguale sopra la ghiandola sottomandibolare. Riceve le fibre della corda del timpano e stimola le ghiandole sottomandibolare e sottolinguale.",
        "Ganglio sottomandibolare", "Ganglion submandibulare", "Testa", both_sides=True)

    # Auriculotemporal nerve: two roots round the middle meningeal artery, then behind the jaw joint.
    ob = [(S("Mandible"), 1.0), (S("Middle meningeal artery.l"), .7), (S("Temporal bone.l"), .8), (S("Superficial temporal artery.l"), .8)]
    j = np.array([33.5, -5.5, 1566])
    r1 = route([e + [0, .2, .5], [26, -9.5, 1571], [30, -6.5, 1567.5], j], ob[1:3], 1.2, soft=3)
    r2 = route([e + [.5, 0, 0], [27, -14, 1570], [31, -10.5, 1566.5], j], ob[1:3], 1.2, soft=3)
    c = route([j, [40, -2, 1564], [49, 0, 1564], [57.5, .5, 1569], [64, 1.5, 1578], [69, 1.5, 1590], [72, 1.5, 1604], [73.5, 4, 1617], [74.5, 7.5, 1630],
               [73.5, 9, 1642], [71, 10, 1655]], ob, soft=5)
    tw = [nerve(route(np.vstack([leave(c, u), w]), ob, 1.6, ends=(True, False)), .4, .22, sides=8) for u, w in (
        (.55, [[71, -5, 1600], [71, -12, 1610], [69, -18, 1620]]), (.72, [[75.5, 14, 1628], [75, 22, 1638], [73, 29, 1647]]), (.36, [[63, -5, 1567], [62, -11, 1561]]))]
    put("Auriculotemporal nerve", join(nerve(c, .85, .35), nerve(r1, .6, .65, sides=8), nerve(r2, .6, .65, sides=8), *tw), "Trigeminal nerve (V).l",
        "Ramo del nervo mandibolare che nasce con due radici attorno all'arteria meningea media. Passa dietro l'articolazione temporomandibolare e sale davanti all'orecchio; "
        "dà sensibilità al padiglione e alla tempia e porta alla parotide le fibre secretrici.",
        "Nervo auricolotemporale", "Nervus auriculotemporalis", "Testa", both_sides=True, parent="Posterior division of mandibular nerve.l")


def upper_jaw(a, i, g):
    """Branches of the maxillary nerve `a` (it enters the orbital floor at index `i`) and of the pterygopalatine ganglion `g`."""
    def m2(base, mesh, desc, it, la, parent="Maxillary nerve.l", like="Maxillary nerve.l"):
        put(base, mesh, like, desc, it, la, "Testa", both_sides=True, parent=parent)

    sinus, max_ = S("Maxillary sinus.l"), S("Maxilla.l")
    wall = [(sinus, .45)]

    def twig(c, tip):
        """From the nearest point of the dental plexus down to the apex of a root."""
        j = int(np.argmin(np.linalg.norm(c - tip, axis=1)))
        j = min(max(j, 1), len(c) - 2)
        return nerve(dense(np.vstack([c[j - 1:j + 1], (c[j] + tip) / 2 + [0, 0, .3], tip]), .8), .24, .16, sides=6, step=.8)

    def roots(name, n=1):
        """Apices of the roots of an upper tooth."""
        v = S(name).v
        out, v = [], v[v[:, 2] > v[:, 2].max() - 5]
        while n and len(v):
            p = v[np.argmax(v[:, 2])]
            out.append(p)
            v = v[np.linalg.norm(v[:, :2] - p[:2], axis=1) > 4]
            n -= 1
        return out

    s0 = a[i - 3]
    psa = np.vstack([route([s0, s0 + [2.6, .3, -3], [27, -41.6, 1573], [27.5, -43.2, 1566], [27, -44, 1560.5]], [(max_, .5)], 1.4, soft=2)[:-1],
                     route([[27, -44.2, 1560], [26, -46.5, 1556.6], [25.3, -53, 1556.4], [25, -59, 1556.2], [24, -64.5, 1556]], wall, 1.4, ends=(True, False), soft=2)])
    tw = [twig(psa, p) for n, k in (("Upper third molar tooth.l", 1), ("Upper second molar tooth.l", 3), ("Upper first molar tooth.l", 3)) for p in roots(n, k)]
    m2("Posterior superior alveolar nerve", join(nerve(psa, .5, .32, sides=8, step=1.2), *tw),
       "Ramo del nervo mascellare che nasce nella fossa pterigopalatina, scende sulla parete posteriore della mascella ed entra nell'osso. Dà sensibilità ai molari "
       "superiori, alla gengiva vicina e al seno mascellare.",
       "Nervo alveolare superiore posteriore", "Nervus alveolaris superior posterior")
    orb = a[i:]
    k = near_y(orb, -58)
    msa = route(np.vstack([orb[k - 1:k + 1], [[32.5, -64.5, 1569], [32, -68.3, 1563], [28, -69.8, 1558], [23, -68.5, 1556]]]), wall, 1.4, ends=(True, False), soft=2)
    msa = np.vstack([msa, dense([msa[-1], [21, -70.5, 1556.6], [18.6, -73.2, 1557]], 1.2)[1:]])
    link = dense([psa[-1], (psa[-1] + msa[-5]) / 2, msa[-5]], 1.0)
    tw = [twig(msa, p) for n, k in (("Upper second premolar.l", 1), ("Upper first premolar.l", 2)) for p in roots(n, k)]
    m2("Middle superior alveolar nerve", join(nerve(msa, .42, .3, sides=8, step=1.1), nerve(link, .3, .3, sides=6, step=1.0), *tw),
       "Ramo incostante del nervo infraorbitario che scende nella parete laterale del seno mascellare fino ai premolari superiori. Forma con gli altri due nervi alveolari "
       "superiori il plesso dentale superiore.",
       "Nervo alveolare superiore medio", "Nervus alveolaris superior medius", parent="Infra-orbital nerve.l")
    k = near_y(orb, -65.5)
    asa = route(np.vstack([orb[k - 1:k + 1], [[25.5, -72.4, 1566.5], [22, -74.8, 1562.5], [18.2, -76, 1559.6], [14.2, -78, 1557.9], [9, -80, 1554.6], [3.4, -81.2, 1552.6]]]),
                wall, 1.4, ends=(True, False), soft=2)
    link = dense([msa[-1], (msa[-1] + [18.2, -76, 1559.6]) / 2, asa[int(np.argmin(np.linalg.norm(asa - [18.2, -76, 1559.6], axis=1)))]], .8)
    tw = [twig(asa, p) for n in ("Upper canine.l", "Upper lateral incisor.l", "Upper medial incisor.l") for p in roots(n)]
    m2("Anterior superior alveolar nerve", join(nerve(asa, .48, .28, sides=8, step=1.1), nerve(link, .28, .28, sides=6, step=.8), *tw),
       "Ramo che lascia il nervo infraorbitario nel suo canale e scende nella parete anteriore del seno mascellare. Dà sensibilità a incisivi e canino superiori e a una "
       "piccola parte della cavità nasale.",
       "Nervo alveolare superiore anteriore", "Nervus alveolaris superior anterior", parent="Infra-orbital nerve.l")

    # Palatine nerves: with the descending and greater palatine arteries.
    pg = "Pterygopalatine ganglion.l"
    d = line("Descending palatine artery.l", [31.7, -32.9, 1573.8], [15.6, -45.4, 1554.4])
    h = line("Greater palatine artery.l", [16.4, -44.2, 1557.4], [2.1, -79, 1543.8])
    bone = [(G("Maxilla.l", "Palatine bone.l"), .35)]
    down = np.vstack([g + [-1.2, -.3, -1.5], [20.4, -40.6, 1571.4], d[near_z(d, 1568):near_z(d, 1558)][::3] + [1.2, .3, 0]])
    gp = np.vstack([dense(np.vstack([down, h[near_y(h, -46)] + [1.0, 0, 0]]), 1.3)[:-1], h[near_y(h, -46):near_y(h, -74)] + [1.1, 0, 0]])
    j = near_y(gp, -58)
    tw = [nerve(dense(np.vstack([gp[near_y(gp, y) - 1:near_y(gp, y) + 1], w]), 1.0), .32, .2, sides=6, step=1.0) for y, w in (
        (-54, [[13, -58, 1547.6], [9.5, -62, 1547.4]]), (-61, [[11, -65.5, 1546.8], [6.5, -68.5, 1546.2]]))]
    del j
    m2("Greater palatine nerve", join(nerve(gp, .62, .32, sides=8, step=1.2), *tw),
       "Ramo sensitivo che dal ganglio pterigopalatino scende nel canale palatino maggiore, esce dal foro omonimo e corre in avanti sotto il palato duro con l'arteria "
       "omonima. Dà sensibilità alla mucosa del palato e alla gengiva palatina.",
       "Nervo palatino maggiore", "Nervus palatinus major", parent=pg)
    sp = S("Soft palate")
    q = near_z(gp[:near_y(gp, -46) + 1], 1561)
    ls = [route(np.vstack([gp[q - 1:q + 1], w]), bone, 1.3, ends=(True, False), soft=2) for w in (
        [[17.4, -41.2, 1556], [17.2, -38.5, 1552], [15, -34.5, 1550.6], [11.5, -31, 1550.5], [7.5, -28.5, 1550]],
        [[18.2, -40.6, 1556], [18.4, -37.5, 1551.5], [17.4, -33, 1549.5], [15.5, -28.5, 1546.5]])]
    print("      lesser palatine nerves end %.1f and %.1f mm from the soft palate" % tuple(sp.dist([c[-1] for c in ls])))
    m2("Lesser palatine nerves", join(*[nerve(c, .4, .24, sides=8, step=1.1) for c in ls]),
       "Sottili rami che scendono dietro il nervo palatino maggiore ed escono dai fori palatini minori. Danno sensibilità al palato molle, all'ugola e alla tonsilla palatina.",
       "Nervi palatini minori", "Nervi palatini minores", parent=pg)
    x = line("Posterior septal branches of sphenopalatine artery.l", [8.9, -39.3, 1570.7], [2.1, -79, 1543.8])
    x = x[:near_z(x, 1554) + 1]
    np_ = dense(np.vstack([g + [-1.3, .6, .6], [17, -38.6, 1573.6], x[0] + [.6, .5, .6], x[3:-1:3] + [.5, 0, -1.3], [[2.0, -80.3, 1550.5], [2.0, -79.6, 1546]]]), 1.4)
    tw = [nerve(dense(np.vstack([np_[near_y(np_, y) - 1:near_y(np_, y) + 1], w]), 1.0), .26, .18, sides=6, step=1.0) for y, w in (
        (-50, [[2.6, -55, 1569.5], [2.6, -61, 1573]]), (-60, [[2.6, -65, 1558.5], [2.6, -70, 1556]]))]
    m2("Nasopalatine nerve", join(nerve(np_, .48, .3, sides=8, step=1.2), *tw),
       "Ramo che dal ganglio pterigopalatino entra nella cavità nasale, scende obliquo sul setto e attraversa il canale incisivo. Dà sensibilità al setto nasale e al palato "
       "dietro gli incisivi superiori.",
       "Nervo nasopalatino", "Nervus nasopalatinus", parent=pg)

    # Zygomatic nerve: through the inferior orbital fissure, along the lateral wall of the orbit.
    zyg = S("Zygomatic bone.l")
    ob = [(G("Maxilla.l", "Sphenoid bone"), .7), (S("Sclera.l"), 1.5), (S("Inferior rectus muscle.l"), .8), (S("Inferior oblique muscle.l"), .6)]
    s0 = a[i - 2]
    zn = route(np.vstack([a[i - 4:i - 2:1], s0 + [1.6, -1.2, 1.2], [[28, -45.5, 1581.4], [33.5, -50.5, 1582], [38, -55.5, 1583]]]), ob, 1.4, ends=(True, False), soft=2)
    m2("Zygomatic nerve", nerve(zn, .65, .55, step=1.2),
       "Ramo sensitivo del nervo mascellare. Entra nell'orbita per la fessura orbitaria inferiore, segue la parete laterale e si divide nei nervi zigomaticofacciale e "
       "zigomaticotemporale. Accompagna per un tratto le fibre secretrici dirette alla ghiandola lacrimale.",
       "Nervo zigomatico", "Nervus zygomaticus")
    q, n, _ = zyg.near(np.array([55, -72, 1577.0]))
    fa = dense(np.vstack([zn[-3:-1], [[42.5, -59.8, 1582.5], [47, -64.5, 1580.5]], q + n * .4, q + n * .6 + [-2, -3.5, -3]]), 1.3)
    m2("Zygomaticofacial nerve", nerve(fa, .45, .28, sides=8, step=1.1),
       "Ramo del nervo zigomatico che attraversa l'osso zigomatico ed esce dal foro zigomaticofacciale. Dà sensibilità alla cute sopra lo zigomo.",
       "Nervo zigomaticofacciale", "Nervus zygomaticofacialis", parent="Zygomatic nerve.l")
    te = dense(np.vstack([zn[-3:-1], [[41.5, -58, 1586], [43.4, -55.5, 1591], [46.5, -52.8, 1597], [51, -53, 1604], [56, -55, 1611], [59.5, -56, 1618]]]), 1.4)
    m2("Zygomaticotemporal nerve", nerve(te, .45, .26, sides=8, step=1.1),
       "Ramo del nervo zigomatico che passa per il foro zigomaticotemporale nella fossa temporale, perfora la fascia temporale e dà sensibilità alla cute della tempia.",
       "Nervo zigomaticotemporale", "Nervus zygomaticotemporalis", parent="Zygomatic nerve.l")

    # Greater petrosal nerve: on the front of the petrous bone, under the trigeminal ganglion, to the foramen lacerum.
    tem, ica = S("Temporal bone.l"), S("Internal carotid artery.l")

    def low(x, y):
        h = tem.b.ray_cast(Vector((x, y, 1600)), Vector((0, 0, -1)))
        return np.array(h[0]) + [0, 0, .45]
    gpn = route(np.vstack([[[42.9, -.9, 1585.1]], [low(*w) for w in ((40, -2.6), (35.5, -3.2), (31, -3.6), (27, -4), (23.5, -4.6))], [[20.5, -7.6, 1581.8], [19.6, -11, 1578.8]]]),
                [(ica, .6)], 1.3, soft=2)
    put("Greater petrosal nerve", nerve(gpn, .5, .42, sides=8, step=1.1), "Facial nerve (VII).l",
        "Ramo parasimpatico del nervo facciale, nato dal ganglio genicolato. Corre in un solco sulla faccia anteriore della rocca petrosa, passa sotto il ganglio trigeminale "
        "e nel canale pterigoideo raggiunge il ganglio pterigopalatino. Stimola le ghiandole lacrimali, nasali e palatine.",
        "Nervo grande petroso", "Nervus petrosus major", "Testa", both_sides=True, parent="Facial nerve (VII).l")
    pc = line("Artery of pterygoid canal.l", [28.2, -34.6, 1575.2], [11.9, -38, 1571.7])
    del pc
    vid = dense(np.vstack([gpn[-2:], [[18.7, -15.5, 1576.6], [18, -22, 1575.6], [18, -30, 1575], [19, -36, 1574.6]], g + [-1.6, 1.6, .3]]), 1.3)
    put("Nerve of pterygoid canal", nerve(vid, .52, .5, sides=8, step=1.2), "Maxillary nerve.l",
        "Unione del nervo grande petroso, parasimpatico, con il nervo petroso profondo, simpatico. Attraversa il canale pterigoideo dell'osso sfenoide fino al ganglio "
        "pterigopalatino.",
        "Nervo del canale pterigoideo", "Nervus canalis pterygoidei", "Testa", both_sides=True, parent=pg)


def near_y(c, y):
    return int(np.argmin(np.abs(c[:, 1] - y)))


# ------------------------------------------------------------------ neck: cervical plexus

def cervical():
    if not wanted("Cervical plexus", "Great auricular", "Lesser occipital", "Transverse cervical nerve", "Supraclavicular", "Ansa", "Greater occipital"):
        return
    neck = [(G(*CERV), .8), (S("Scalenus medius muscle.l"), .7), (S("Longus capitis muscle.l"), .7), (S("Internal jugular vein.l"), .8)]
    scm = S("Sternocleidomastoid muscle.l")
    C1, C2, C3, C4 = [np.array(x, float) for x in ([25, 10, 1541], [27, 18, 1525], [28.5, 13.5, 1511], [28.5, 9, 1498])]
    arcs = [([[17, 27, 1528], [22, 23, 1527], C2], 1.1), ([[18, 18, 1517], [23, 15.5, 1514], C3], 1.2), ([[17, 15, 1503], [23, 12, 1500.5], C4], 1.3),
            ([C2, [30.5, 17, 1518], C3], .9), ([C3, [31.5, 11.5, 1504], C4], .95), ([C2, [28, 14.5, 1532], C1, [23.5, 5, 1548]], .65)]
    put("Cervical plexus", join(*[nerve(route(w, neck[:3], 1.3, soft=2), q, sides=10) for w, q in arcs]), "Vagus nerve (X).l",
        "Anse nervose formate dai rami anteriori dei primi quattro nervi cervicali, sotto lo sternocleidomastoideo. Danno i nervi sensitivi di collo, orecchio e spalla, "
        "l'ansa cervicale per i muscoli sottoioidei e la maggior parte del nervo frenico.",
        "Plesso cervicale", "Plexus cervicalis", "Collo", both_sides=True)
    par = dict(both_sides=True, parent="Cervical plexus.l")
    P23, P34 = np.array([30.5, 17, 1518.0]), np.array([31.5, 11.5, 1504.0])
    ob = neck[:2] + [(scm, .9), (S("Parotid gland.l"), .7), (S("External jugular vein.l"), .8)]
    skull = G("Occipital bone", "Temporal bone.l", "Parietal bone.l")

    lo = route([P23, [37, 19, 1516], [44, 19.5, 1517], [50, 23.5, 1525], [55, 31.5, 1540], [59.5, 40, 1556], [63, 47, 1573]], ob, soft=4)
    up = drape([[63, 47, 1573], [65, 50, 1590], [65.5, 50, 1608], [66, 47, 1625]], skull, 3.0, ends=(False, False))
    c = route(np.vstack([lo[:-1:3], up[1::3]]), ob[2:3], soft=5)
    tw = [nerve(route(np.vstack([leave(c, u), w]), [(skull, 1.5)], 1.8, ends=(True, False)), .4, .25, sides=8) for u, w in (
        (.72, [[63, 56, 1590], [60, 64, 1602]]), (.6, [[66, 42, 1580], [70, 35, 1592]]))]
    put("Lesser occipital nerve", join(nerve(c, .8, .35), *tw), "Vagus nerve (X).l",
        "Ramo cutaneo del plesso cervicale, da C2 e C3. Sale lungo il margine posteriore dello sternocleidomastoideo e dà sensibilità al cuoio capelluto dietro l'orecchio.",
        "Nervo piccolo occipitale", "Nervus occipitalis minor", "Collo", **par)
    ga = route([P23, [37, 15.5, 1510], [43.5, 14.5, 1507], [49, 11, 1509], [52, 4.5, 1520], [56, 0, 1534], [61, .5, 1546], [64.5, 4.5, 1556]], ob, soft=4)
    tw = [nerve(route(np.vstack([leave(ga, u), w]), ob, 1.6, ends=(True, False)), .6, .3, sides=8) for u, w in (
        (.68, [[59, -8, 1540], [61, -16, 1546], [62, -23, 1552]]), (.8, [[65.5, 11, 1553], [66, 18, 1564], [68, 23, 1577]]), (.93, [[68, 3, 1559], [71, 2, 1565]]))]
    put("Great auricular nerve", join(nerve(ga, 1.1, .6), *tw), "Vagus nerve (X).l",
        "Il più grosso ramo cutaneo del plesso cervicale, da C2 e C3. Gira attorno al margine posteriore dello sternocleidomastoideo e sale verso l'orecchio; dà sensibilità "
        "alla parte inferiore del padiglione e alla cute sopra la parotide.",
        "Nervo grande auricolare", "Nervus auricularis magnus", "Collo", **par)
    tc = route([P23 + [.5, -2, -5], [37, 11, 1501], [42.5, 10, 1498], [47.5, 4, 1496], [48, -6, 1496], [45, -17, 1496], [39, -27, 1496], [31, -36, 1496]], ob, soft=4)
    tw = [nerve(route(np.vstack([leave(tc, u), w]), ob[2:4], 1.6, ends=(True, False)), .6, .3, sides=8) for u, w in (
        (.78, [[41, -30, 1504], [37, -38, 1508], [32, -47, 1508]]), (.82, [[36, -33, 1486], [29, -40, 1474], [22, -44, 1460]]), (.98, [[26, -41, 1494], [18, -46, 1491]]))]
    put("Transverse cervical nerve", join(nerve(tc, .95, .6), *tw), "Vagus nerve (X).l",
        "Ramo cutaneo del plesso cervicale, da C2 e C3. Attraversa in avanti la faccia superficiale dello sternocleidomastoideo, sotto il platisma, e dà sensibilità alla parte anteriore del collo.",
        "Nervo trasverso del collo", "Nervus transversus colli", "Collo", **par)
    ob2 = neck[:2] + [(scm, .9), (G("Clavicular part of deltoid muscle.l", "Acromial part of deltoid muscle.l"), .8), (S("Clavicle.l"), 1.2), (S("External jugular vein.l"), .8), (S("Omohyoid muscle.l"), .6), (S("Pectoralis major muscle.l") if
                      "Pectoralis major muscle.l" in R.by else S("Clavicle.l"), .8)]
    su = route([C4, P34 + [1, 0, -3], [38.5, 8, 1494], [44, 5.5, 1484], [46.5, 1, 1469], [48.5, -4, 1456]], ob2, soft=4)
    fan = [[[47, -20, 1438], [42, -36, 1423], [36, -52, 1405], [31, -62, 1387]], [[56, -14, 1441], [65, -28, 1427], [72, -42, 1410], [75, -55, 1390]],
           [[64, 1, 1446], [88, 5, 1434], [115, 8, 1426], [140, 12, 1417], [154, 14, 1404]]]
    fan = [route(np.vstack([leave(su, .97), w]), ob2, ends=(True, False), soft=4) for w in fan]
    for base, c, it, la, d in zip(
            ("Medial supraclavicular nerves", "Intermediate supraclavicular nerves", "Lateral supraclavicular nerves"), fan,
            ("Nervi sovraclavicolari mediali", "Nervi sovraclavicolari intermedi", "Nervi sovraclavicolari laterali"),
            ("Nervi supraclaviculares mediales", "Nervi supraclaviculares intermedii", "Nervi supraclaviculares laterales"),
            ("Rami che incrociano l'estremità sternale della clavicola e danno sensibilità alla cute sopra il manubrio dello sterno e all'articolazione sternoclavicolare.",
             "Rami che incrociano la parte media della clavicola e danno sensibilità alla cute della parte alta del petto.",
             "Rami che passano sopra il trapezio e l'acromion e danno sensibilità alla cute della spalla.")):
        lead = c if base[0] != "M" else c
        b = [nerve(lead, .75, .4, sides=8)]
        w = lead[-1] - lead[int(len(lead) * .72)]
        side = unit(np.cross(w, [0, -1, 0]))
        b.append(nerve(route(np.vstack([leave(lead, .62), at(lead, .8) + side * 5, lead[-1] + side * 11]), ob2, 1.8, ends=(True, False)), .5, .3, sides=8))
        if base[0] == "I":
            b.append(nerve(su, 1.35, 1.2))  # common trunk
        put(base, join(*b), "Vagus nerve (X).l", d + (" Il tronco comune, da C3 e C4, emerge dietro lo sternocleidomastoideo." if base[0] == "I" else ""), it, la, "Collo", **par)

    # Ansa cervicalis on the carotid sheath.
    hy = lines("Hypoglossal nerve (XII).l")
    hy = max(hy, key=lambda a: length(a[0])[-1])[0]
    k = int(np.argmin(np.linalg.norm(hy - [27, -10, 1543], axis=1)))
    # In this model sternocleidomastoid lies on the front of the jugular vein, so the loop runs along the medial side of the vein.
    thy = [(S("Thyroid gland"), .6), (S("Sternothyroid muscle.l"), .3), (S("Omohyoid muscle.l"), .3)]
    ob3 = [(scm, .7), (S("Internal carotid artery.l"), .7), (S("Left common carotid artery"), .7), (S("External carotid artery.l"), .7), (S("Internal jugular vein.l"), .7)]
    low = np.array([22, -10.5, 1459.0])
    s1 = route(np.vstack([hy[k - 1:k + 1], [[27, -13, 1530], [25, -14.5, 1514], [23.5, -15.5, 1498], [22.4, -16.5, 1484], [21.8, -14, 1470]], low[None]]), ob3 + thy, 1.8, soft=3)
    s2 = route([P34, [33.6, 7, 1498], [34.8, 3, 1489], [31, -3.6, 1480], [25.5, -4.8, 1472], [23, -7, 1465], low], ob3 + thy, 1.8, soft=3)
    tw = [nerve(route(np.vstack([leave(s1, u), w]), ob3[1:], 1.6, ends=(True, False)), .45, .3, sides=8) for u, w in (
        (.62, [[21.3, -20, 1488], [19.5, -24.5, 1484]]), (.9, [[21.3, -12.5, 1456], [20.2, -14, 1447], [18.6, -16.5, 1438]]),
        (.96, [[22.6, -12, 1452], [22.3, -16.5, 1441], [21.8, -20.5, 1433], [19.5, -22.3, 1425]]))]
    put("Ansa cervicalis", join(nerve(s1, .6), nerve(s2, .6), *tw), "Hypoglossal nerve (XII).l",
        "Ansa nervosa accanto alla vena giugulare interna, sotto lo sternocleidomastoideo, formata da una radice superiore (C1), che segue il nervo ipoglosso, e da una inferiore (C2 e C3). "
        "Innerva i muscoli sottoioidei omoioideo, sternoioideo e sternotiroideo.",
        "Ansa cervicale", "Ansa cervicalis", "Collo", **par)

    # Greater occipital nerve (posterior branch of C2).
    a = route([[13, 32, 1530], [20, 36, 1525], [23, 43, 1524], [21.5, 51, 1531], [18, 60, 1545], [18.5, 71, 1558], [20.5, 83, 1575]],
              [(G("Atlas (C1)", "Axis (C2)"), .8), (S("Obliquus inferior capitis muscle.l"), .6), (S("Occipital bone"), 1.4)], soft=4)
    b = drape([[20.5, 83, 1575], [22.5, 96, 1598], [27, 99, 1614], [31, 98, 1632], [32, 92, 1648], [30, 83, 1665]], skull, 3.2, ends=(False, False))
    c = route(np.vstack([a[:-2:3], b[1::3], b[-1:]]), [(S("Occipital artery.l"), .7)], soft=6)
    tw = [nerve(drape(np.vstack([leave(c, u), w]), skull, 3.2, ends=(True, False)), .5, .28, sides=8) for u, w in (
        (.55, [[36, 97, 1608], [43, 92, 1622], [47, 85, 1637]]), (.6, [[24, 101, 1615], [18, 101, 1630], [15, 96, 1645]]), (.76, [[39, 90, 1645], [43, 80, 1658]]))]
    put("Greater occipital nerve", join(nerve(c, 1.1, .4), *tw), "Vagus nerve (X).l",
        "Ramo mediale del ramo posteriore di C2. Gira sotto il muscolo obliquo inferiore della testa, perfora i muscoli della nuca e sale nel cuoio capelluto fino al vertice, "
        "accanto all'arteria occipitale.",
        "Nervo grande occipitale", "Nervus occipitalis major", "Collo", both_sides=True)


# ------------------------------------------------------------------ run

VAG = vagus()
phrenic()
trunk()
splanchnic()
cardiac(VAG)
sacral()
lumbar()
spinal()
brachial()
sural()
head()
cervical()
print("%.0f s" % (time.time() - T0))
P.write()

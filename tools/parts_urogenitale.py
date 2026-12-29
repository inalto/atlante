"""Urinary, male genital and endocrine parts -> build-data/raw_urogenitale.

    blender -b --factory-startup --python tools/parts_urogenitale.py -- [--only WORD]

What it makes (see parts_common.py for the rules):
* kidneys: pyramids, cortex with columns (back half, a coronal section), renal
  pelvis with calices, perirenal fat, renal fascia; both ureters run anew from
  the pelvis to the trigone;
* lower tract: the bladder floor, the seminal glands and the prostate are
  raised by 9 mm, which leaves the membranous urethra its 12 mm;
* genital organs at adult size (testis 45 x 30 x 25 mm), one smooth ductus
  deferens per side, spermatic cord, cremaster, tunica vaginalis, scrotum,
  skin of the penis and prepuce (from the Z-Anatomy skin patch, reshaped);
* perineum: superficial and deep muscles, membrane, body, sphincter;
* endocrine: thyroid and parathyroids at normal height, pituitary stalk,
  medulla of the suprarenal glands; nipple and areola.

Units mm; +X subject's left, -Y front, +Z up.
"""

import functools
import os
import sys

import bmesh
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_common as pc  # noqa: E402
from mathutils import Matrix  # noqa: E402
pc.Matrix = Matrix
from parts_common import (Parts, Raw, Surf, blend, both, clip, compact, grid_faces, isosurface, join, minus,  # noqa: E402
                          mirror, pieces, resample, sd_ball, sd_ellipsoid, sd_tube, sheet, smooth, spline, subdivide,
                          tube, union, unit, vnormals, volume)

P = Parts("urogenitale", "parts_urogenitale.py")
R = P.R
once = functools.lru_cache(maxsize=None)


# ------------------------------------------------------------------ helpers

@once
def bp():
    return Raw(os.path.join(pc.HERE, "build-data", "raw_bp3d"))


def step01(x, a, b):
    """0 below a, 1 above b, smooth between."""
    t = np.clip((np.asarray(x, float) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


class Grid:
    """Signed distance to a closed Surf, sampled once and interpolated."""

    def __init__(self, surf, lo, hi, step, far=None, signed=True):
        self.lo, self.step = np.asarray(lo, float), step
        self.n = np.ceil((np.asarray(hi, float) - self.lo) / step).astype(int) + 1
        ax = [self.lo[k] + step * np.arange(self.n[k]) for k in range(3)]
        g = np.stack(np.meshgrid(*ax, indexing="ij"), -1).reshape(-1, 3)
        d = np.full(len(g), 1e3 if far is None else far)
        find, flo = surf.b.find_nearest, far or 1e9
        for i, x in enumerate(g.tolist()):
            h = find(x, flo)[3]
            if h is not None:
                d[i] = h
        d = d.reshape(self.n)
        # Inside = positive winding along lines parallel to x: safe on facets.
        if not signed:
            self.d = d
            return
        cast, ex = surf.b.ray_cast, pc.Vector((1, 0, 0))
        x0 = min(self.lo[0], surf.v[:, 0].min()) - 1
        for j, y in enumerate(ax[1]):
            for k, z in enumerate(ax[2]):
                q, w = pc.Vector((x0, y + .0131, z + .0077)), np.zeros(self.n[0], int)
                for _ in range(60):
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
            w = np.prod(np.where(np.array(c), t, 1 - t), axis=1)
            out = out + w * self.d[tuple((i + c).T)]
        return out


def off(f, h):
    """The surface `h` mm outside f."""
    return lambda p: f(p) - h


def plane(point, normal):
    """Negative on the side opposite to `normal`."""
    c, n = np.asarray(point, float), unit(np.asarray(normal, float))
    return lambda p: (p - c) @ n


def all_of(*fs):
    return lambda p: np.max([f(p) for f in fs], axis=0)


def any_of(*fs):
    return lambda p: np.min([f(p) for f in fs], axis=0)


def soft(k, *fs):
    """Intersection with edges rounded over `k` mm (no saw teeth)."""
    g = blend(k, *[lambda p, f=f: -f(p) for f in fs])
    return lambda p: -g(p)


def inv(f):
    return lambda p: -f(p)


def squash(f, centre, axis, k):
    """Makes a shape k times thinner along `axis`."""
    c, a = np.asarray(centre, float), unit(np.asarray(axis, float))
    return lambda p: f(p + ((p - c) @ a)[:, None] * a * (k - 1))


def sd_cone(tip, axis, height, r0, r1):
    """Rounded cone: radius r0 at the tip, r1 at `height`."""
    a = unit(np.asarray(axis, float))
    return sd_tube([tip, np.asarray(tip) + a * height], [r0, r1])


def calm(m, rounds=6):
    """Irons out the grid ripple of a thin shell."""
    v, f = m
    v = smooth(smooth(v, f, rounds, .5), f, rounds, -.505)
    return smooth(v, f, 2, .4), f


def largest(m):
    return pieces(*m)[0]


def tracks(name):
    """Centre line of a Z-Anatomy curve object with six-sided rings."""
    o = R.by[name]
    a, n = o["offset"], o["vcount"]
    return np.frombuffer(R.raw[a:a + n * 12], "<f4").reshape(-1, 6, 3).astype(float).mean(1) * 1000


def keep_out(line, surfs, gap):
    """Moves the points of a line to at least `gap` from closed surfaces."""
    p = np.array(line, float)
    for _ in range(3):
        for s, g in surfs:
            for i, x in enumerate(p):
                q, n, d = s.near(x)
                sd = d if (x - q) @ n >= 0 else -d
                if sd < g:
                    p[i] = q + n * g
        p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return p


def signed(surf, pts):
    """Signed distance, nearest point and face normal for many points."""
    q, n, d = np.empty((len(pts), 3)), np.empty((len(pts), 3)), np.empty(len(pts))
    find = surf.b.find_nearest
    for i, p in enumerate(np.asarray(pts, float).tolist()):
        h = find(p)
        q[i], n[i], d[i] = h[0], h[1], h[3]
    return np.where(((pts - q) * n).sum(1) >= 0, d, -d), q, n


def clear(v, f, obstacles, gap=.5, rounds=12, spread=6, fixed=None, deepest=25, step=.8, dig=False):
    """Moves a surface off its neighbours: the push is spread over `spread`
    rings of the mesh, so organs are pressed in softly and not creased.
    `dig`: also withdraws before the points of the obstacles that lie inside."""
    v = np.array(v, float)
    boxes = [(o, o.v.min(0) - 3, o.v.max(0) + 3) for o in obstacles]
    for it in range(rounds):
        push, most = np.zeros_like(v), np.zeros(len(v))
        for o, lo, hi in boxes:
            k = np.flatnonzero(((v > lo) & (v < hi)).all(1))
            if not len(k):
                continue
            sd, q, n = signed(o, v[k])
            for i in np.flatnonzero((sd < 0) & (sd > -deepest)):  # thin edges lie about the side
                if not o.inside(v[k[i]]):
                    sd[i] = 99
            need = np.where((sd < gap) & (sd > -deepest), gap - sd, 0)
            w = need > most[k]
            push[k[w]], most[k[w]] = n[w] * need[w][:, None], need[w]
        if dig:
            me = Surf(v, f)
            lo, hi = v.min(0), v.max(0)
            for o, _, _ in boxes:
                w = o.v[((o.v > lo) & (o.v < hi)).all(1)]
                w = w[::max(1, len(w) // 1200)]
                if not len(w):
                    continue
                sd, q, n = signed(me, w)
                for i in np.flatnonzero(sd < 0):
                    if me.inside(w[i]):
                        j = np.argmin(((v - q[i]) ** 2).sum(1))
                        if gap - sd[i] > most[j]:
                            push[j], most[j] = -n[i] * (gap - sd[i]), gap - sd[i]
        if most.max() < .05:
            break
        if fixed is not None:
            push[fixed] = 0
        r = max(1, int(spread * (1 - it / rounds)))
        soft_ = smooth(push, f, r, .5)
        top = np.linalg.norm(soft_, axis=1).max()
        soft_ *= min(3.0, most.max() / max(top, 1e-6))
        if fixed is not None:
            soft_[fixed] = 0
        v = v + soft_ * step
    return v


# ------------------------------------------------------------------ kidney

SIDES = {"l": 1, "r": -1}
# The kidneys come from another body (BodyParts3D): small turns (degrees)
# about the hilum and shifts that bring them out of psoas, duodenum, colon.
KIDNEY_POSE = {"l": ([39.74, 17.05, 1110.94], [-4.0, 0, .5], [1.5, -2.6, -1.5]),
               "r": ([-35.03, 6.17, 1095.3], [6.0, 6.0, -8.5], [-4.6, 2.4, -2.4])}


@once
def kidney_surf(side):
    s = bp().surf("Kidney." + side)
    c, ang, t = (np.array(x, float) for x in KIDNEY_POSE[side])
    M = np.array(pc.Matrix.Rotation(np.radians(ang[2]), 3, "Z") @ pc.Matrix.Rotation(np.radians(ang[1]), 3, "Y")
                 @ pc.Matrix.Rotation(np.radians(ang[0]), 3, "X"))
    v, f = subdivide(s.v, s.f, 4.0)
    v = (v - c) @ M.T + c + t
    near = [R.surf(n + "." + side) for n in ("Psoas major", "Quadratus lumborum muscle")] + [
        R.surf(n) for n in ("Duodenum", "Liver", "Pancreas", "Vertebra L2", "Vertebra L3")]
    v = clear(v, f, near, .6, 14, 7)
    return Surf(smooth(smooth(v, f, 2, .5), f, 2, -.52), f)


@once
def suprarenal_surf(side):
    s = R.surf("Suprarenal gland." + side)
    v, near = s.v.copy(), [kidney_surf(side), R.surf("Liver"), R.surf("Diaphragm")]
    if side == "l":  # its lateral limb, 48 mm from the medial one, reached into the spleen
        far = np.maximum(0, v[:, 0] - 50)
        v[:, 0] -= far * .58 * step01(far, 0, 9)
    for _ in range(25):  # as one piece first, then pressed where it still touches
        t = np.zeros(3)
        for o in near:
            sd, _, n = signed(o, v)
            k = np.array([d < 0 and o.inside(p) for d, p in zip(sd, v)])
            if k.any():
                t += (n[k] * -sd[k][:, None]).mean(0) * .35
        if np.linalg.norm(t) < .05:
            break
        v += t
    return Surf(clear(v, s.f, near[:2], .3, 10, 5), s.f)


class Kidney:
    """Inner anatomy worked out from the kidney surface itself: pyramids stand
    on rays from the axis of the sinus, their bases 6 mm below the surface."""

    N = 5  # pyramids in each row

    def __init__(self, side):
        self.side, self.s = side, kidney_surf(side)
        v = self.s.v
        lo, hi = v.min(0) - 16, v.max(0) + 16
        self.d = Grid(self.s, lo, hi, 1.6)
        self.lo, self.hi = v.min(0) - 2, v.max(0) + 2
        c = v.mean(0)
        w = np.linalg.svd(v - c, full_matrices=False)[2]
        self.up = w[0] * np.sign(w[0][2])
        lat = w[1] * np.sign(w[1][0] * SIDES[side])
        self.lat, self.ap = lat, np.cross(self.up, lat)
        if self.ap[1] < 0:
            self.ap = -self.ap  # points backwards
        self.c = c + lat * 1.0
        self.pyr, self.tips = [], []
        up, ap = self.up, self.ap
        top, bot = (v - c) @ up, (v - c) @ up
        self.half = (top.max() - bot.min()) / 2
        rows = []
        for row, tilt in ((0, -1), (1, 1)):
            for k in range(self.N):
                a = np.radians(-90 + 180 * (k + .5 * row) / (self.N - .5))
                rows.append((a, tilt * np.radians(21 - 4 * abs(np.sin(a)))))
        for a, t in rows:
            o = self.c + up * np.sin(a) * self.half * .38 - lat * 3
            r = unit((lat * np.cos(a) + up * np.sin(a)) * np.cos(t) + ap * np.sin(t))
            s = np.arange(0, 70, .5)
            dep = self.d(o + s[:, None] * r)
            far = s[np.flatnonzero(dep < -6)[-1]]  # where the base meets the cortex
            h = np.clip(far - 7.5, 10, 17)
            tip = o + r * (far - h)
            self.tips.append((tip, r, a))
            self.pyr.append(sd_cone(tip + r * 2.2, r, h + 3, 2.4, 8.2))
        # Pelvis: from the opening of the sinus to the ureter.
        u = tracks("Ureter." + side)[-6:][::-1]
        self.neck = np.array(u)
        # Bottom of the sinus pocket: where the pelvis enters.
        self.gate = g = self.c - lat * 10 - up * 4
        n = self.neck
        path = spline(np.vstack([g, g * .35 + n[0] * .65 - lat * 1, n[2], n[4]]), 9)
        # It leaves in front of the psoas.
        psoas = R.surf("Psoas major." + side)
        for _ in range(12):
            sd, q, nn = signed(psoas, path)
            path = path + unit(nn + [0, -1.2, 0]) * np.clip(np.linspace(1.5, 3.4, 9) - sd, 0, 1.5)[:, None] * step01(np.arange(9), 1, 4)[:, None]
            path[1:-1] = path[1:-1] * .5 + (path[:-2] + path[2:]) * .25
        self.path, self.end = path, path[-1]

    def pyramids(self, p):
        return any_of(*self.pyr)(p)

    def medulla(self):
        # A thin furrow keeps neighbouring pyramids apart.
        g = [soft(2.0, c, off(self.d, -6)) for c in self.pyr]

        def one(i):
            others = [c for j, c in enumerate(self.pyr) if j != i]
            m = any_of(*others)
            return soft(1.2, g[i], lambda p: (self.pyr[i](p) - m(p)) / 2 + .7)
        return join(*[largest(isosurface(one(i), self.tips[i][0] - 24, self.tips[i][0] + 24, 1.0)) for i in range(len(g))])

    @functools.cached_property
    def calices(self):
        """Distance field of the whole collecting system."""
        up, lat, g = self.up, self.lat, self.gate
        maj = []
        groups = {0: [], 1: [], 2: []}
        for tip, r, a in self.tips:
            groups[0 if a > .6 else 2 if a < -.6 else 1].append((tip, r))
        fs = []
        for k, ends in groups.items():
            m = np.mean([t - r * 9 for t, r in ends], 0)
            m = m * .6 + (g + up * (1 - k) * 15 + lat * 2) * .4
            maj.append(m)
            mid = (m + g) / 2 + up * (1 - k) * 2.5
            fs.append(sd_tube([m, mid, g], [2.7, 3.2, 4.6]))
            for t, r in ends:
                b = t - r * 7.5
                q = b * .75 + m * .25
                fs.append(sd_tube([m, q, b, t - r * 2, t + r * 2.4], [2.3, 2.0, 2.4, 4.6, 5.3]))
        path = self.path
        rad = np.interp(np.linspace(0, 1, 9), [0, .25, .6, 1], [10.5, 10, 5.4, 2.9])
        thin = np.interp(np.linspace(0, 1, 9), [0, .25, .6, 1], [2.1, 2.0, 1.4, 1])
        fs += [squash(sd_tube(path[i:i + 2], rad[i:i + 2]), path[i], self.ap, thin[i]) for i in range(8)]
        f = blend(2.5, *fs)
        # The cups fit the papillae.
        return soft(1.4, f, inv(off(self.pyramids, .3)))

    def pelvis(self):
        lo = np.minimum(self.lo, self.end - 5)
        hi = np.maximum(self.hi, self.end + 5)
        return largest(isosurface(self.calices, lo, hi, .9))

    def cortex(self):
        sinus = off(self.calices, 2.2)
        front = plane(self.c + self.ap * 4.5, -self.ap)
        held = soft(2.0, self.pyramids, off(self.d, -6))
        f = soft(2.0, off(self.d, -.5), inv(off(held, .1)), inv(sinus), front)
        return largest(isosurface(f, self.lo, self.hi, 1.15))


@once
def kidney(side):
    return Kidney(side)


def add_kidneys():
    for s, fj in (("l", "FJ3145, FMA7205"), ("r", "FJ3147, FMA7204")):
        P.add("Kidney", lambda s=s: (kidney_surf(s).v, kidney_surf(s).f), "Suprarenal gland." + s,
              "Organo pari a forma di fagiolo dietro il peritoneo.", side=s, source=fj, replaces=["Kidney." + s],
              collections=["8: Visceral systems", "Visceral systems", "Urinary system"], color=[.42, .12, .09], material=None)
        P.add("Renal medulla", lambda s=s: kidney(s).medulla(), "Ureter." + s,
              "Parte interna del rene, formata da una decina di piramidi striate. La base guarda la corticale; la punta, "
              "o papilla renale, versa l'urina in un calice minore.", side=s, name_it="Midollare del rene (piramidi renali)",
              name_la="Medulla renis; pyramides renales", tissue="Marrow", region="Addome", system="Organi", parent="Kidney." + s)
        P.add("Renal cortex", lambda s=s: kidney(s).cortex(), "Ureter." + s,
              "Strato esterno del rene, dove i glomeruli filtrano il sangue. Fra una piramide e l'altra si prolunga nelle colonne "
              "renali, fino al seno renale. Qui è mostrata la metà posteriore, come in una sezione frontale del rene.", side=s,
              name_it="Corticale del rene e colonne renali", name_la="Cortex renis; columnae renales", tissue="Capsule",
              region="Addome", system="Organi", parent="Kidney." + s)
        P.add("Renal pelvis", lambda s=s: kidney(s).pelvis(), "Ureter." + s,
              "Imbuto che raccoglie l'urina nel seno renale: i calici minori abbracciano le papille, confluiscono nei calici "
              "maggiori e questi nella pelvi, che all'ilo si continua nell'uretere.", side=s,
              name_it="Pelvi renale con i calici", name_la="Pelvis renalis; calices renales", tissue="Mucosa",
              region="Addome", system="Organi", parent="Kidney." + s)


# ------------------------------------------------------------------ bladder, prostate, urethra

LIFT = 9.0


def raise_floor(v):
    """Bladder floor and neighbours up by LIFT, nothing above z 872 moves."""
    v = np.array(v, float)
    v[:, 2] += LIFT * (1 - step01(v[:, 2], 829, 872))
    return v


@once
def bladder():
    v, f = R.mesh("Urinary bladder")
    v, f = subdivide(v, f, 4.0)
    v = smooth(smooth(v, f, 2, .5), f, 2, -.52)
    return Surf(raise_floor(v), f)


def hit(surf, a, d):
    """First point of a ray on a surface (position, normal)."""
    h = surf.b.ray_cast(pc.Vector(a), pc.Vector(unit(np.asarray(d, float))))
    if h[0] is None:
        raise ValueError("ray misses: %s %s" % (a, d))
    return np.array(h[0]), np.array(h[1])


NECK = np.array([0, 16.2, 840.5])  # internal urethral orifice


@once
def orifice(s):
    """Ureteric orifice on the inner wall."""
    return hit(bladder(), [0, 14, 860], [13.5 * s, 19, -7.5])[0]


def trigone():
    b = bladder()
    a, c, d = orifice(1), orifice(-1), b.near([0, 17, NECK[2] + 6])[0]
    d[0] = 0
    m = (a + c + d) / 3
    n = unit(np.cross(c - a, d - a))
    n *= np.sign((np.array([0, 5, 875]) - m) @ n)

    def field(p, nn):
        q = p - ((p - m) @ n)[:, None] * n
        e = []
        for u, v, w in ((a, c, d), (c, d, a), (d, a, c)):
            g = np.cross(v - u, n)
            g = unit(g) * np.sign((w - u) @ g)
            e.append((q - u) @ g)
        x = np.min(e, 0) + 1.2
        x = np.minimum(x, 9 - np.abs((p - m) @ n))
        return np.where(nn @ n > .1, x, -3)
    v, f = pc.patch(b, field, .35, 1.6)
    v, f = largest((v, f))
    v = smooth(v, f, 3)
    return sheet(v, f, 1.5)


def prostate():
    c = np.array([0, 15.5, 831.0])

    def f(p):
        q = p - c
        z = np.clip(q[:, 2] / 11.5, -1, 1)
        k = .80 + .20 * step01(z, -1.0, .1)  # narrower towards the apex
        x, y = q[:, 0] / (19.5 * k), (q[:, 1] - 1.5 * z) / (14.0 * k)
        # A chestnut: flat behind with a shallow furrow, rounder in front.
        y = np.where(y > 0, y * (1.04 + .16 * np.exp(-(q[:, 0] / 4) ** 2)), y)
        r = (np.abs(x) ** 2.3 + np.abs(y) ** 2.3 + np.abs(q[:, 2] / 12.0) ** 2.5) ** (1 / 2.35)
        return (r - 1) * 12
    return isosurface(f, c - 24, c + 24, 1.3, 4)


def finer(name, edge):
    """A Z-Anatomy organ with its facets rounded off (same volume)."""
    v, f = subdivide(*R.mesh(name), edge)
    return smooth(smooth(v, f, 5, .5), f, 5, -.52), f


def drop_root(p):
    """The source model lays the two bodies of the penis through the inferior
    pubic ligament: their junction goes down under it, together with the
    urethra and the vessels of the dorsum. The crura on the rami and the free
    part of the penis stay."""
    p = np.array(p, float)
    dz = np.interp(p[:, 1], [-60, -56, -50, -44, -39, -34, -30, -26, -20, -15, -9, -3, 3, 8, 13],
                   [0, -.4, -1.9, -4.4, -7.2, -10.6, -12.9, -13.4, -12.1, -10.6, -8.3, -5.0, -1.7, -.3, 0])
    p[:, 2] += dz
    return p


@once
def spong():
    v, f = finer("Corpus spongiosum of penis", 3.0)
    return Surf(drop_root(v), f)


@once
def cavern():
    """Both corpora; the crura end in a rounded point instead of a torn edge."""
    v, f = finer("Corpus cavernosum of penis", 2.6)
    k = v[:, 1] > 24
    for _ in range(26):
        w = step01(v[:, 1], 24, 31)[:, None]
        v = v + w * (smooth(v, f, 1, .5) - v)
    v[k, 1] += 3.5 * step01(v[k, 1], 22, 32)
    return Surf(drop_root(v), f)


@once
def urethra_line():
    t = tracks("Urethra")
    front = t[(t[:, 1] < -2) & (t[:, 2] < 812)][::-1]  # from the bulb to the meatus
    front = resample(drop_root(front), 26)
    s = spong()
    for i, x in enumerate(front[:-2]):  # inside the corpus spongiosum
        for _ in range(4):
            q, n, d = s.near(x)
            sd = d if (x - q) @ n >= 0 else -d
            if sd > -3.4 and x[1] > -78:
                x = q - n * 3.4
        x[0] = 0
        front[i] = x
    front[1:-1] = (front[:-2] + front[1:-1] * 2 + front[2:]) / 4
    top = np.array([NECK + [0, 0, 1], [0, 16.8, 834], [0, 16.2, 826.5], [0, 14.2, 819.5], [0, 11.5, 813.5], [0, 7.5, 808.0]])
    return spline(np.vstack([top, front[1:-1], front[-1] + [0, 0, 2.6]]), 90)


def urethra():
    p = urethra_line()
    r = np.full(len(p), 2.6)
    r[p[:, 2] > 822] = 3.2                       # prostatic part
    k = (p[:, 1] > -12) & (p[:, 2] < 809)
    r[k] = 3.2                                   # wider in the bulb
    r[-9:-2] = 3.1                               # navicular fossa
    r = np.convolve(np.pad(r, 2, mode="edge"), np.ones(5) / 5, "valid")
    return tube(p, r, 12, 1.8, up=[1, 0, 0], smooth_path=False)


def urethra_part(name):
    """Stretch of the canal, kept just inside it."""
    p = urethra_line()
    i = int(np.flatnonzero(p[:, 2] < 819.5)[0])   # apex of the prostate
    j = int(np.flatnonzero(p[:, 2] < 811.0)[0])   # enters the bulb
    a, b = {"Prostatic": (0, i), "Membranous": (i, j), "Spongy": (j, len(p) - 1)}[name]
    q = resample(p[a:b + 1], max(6, 2 * (b - a) + 1))
    r = np.array([Surf(*urethra()).near(x)[2] for x in q]) - .45
    r = np.clip(r, 1.4, 2.7)
    r[1:-1] = (r[:-2] + r[1:-1] + r[2:]) / 3
    return tube(q, r, 14, 1.6, up=[1, 0, 0], smooth_path=False)


def median_umbilical():
    """Cord from the apex of the bladder to the navel, behind the abdominal wall."""
    b = bladder().v
    top = b[(np.abs(b[:, 0]) < 3) & (b[:, 1] < np.median(b[:, 1]))]
    apex = top[np.argmin(top[:, 1] - .4 * top[:, 2])]
    wall = R.surf("Transversalis fascia")
    pts = [apex * [0, 1, 1] + [0, 1.2, -1.0]]
    for z in np.linspace(apex[2] + 14, 1012, 14):
        h = wall.b.ray_cast(pc.Vector((.4, -20, z)), pc.Vector((0, -1, 0)))[0]
        if h is not None:
            pts.append([0, h[1] + 1.5, z])
    pts = np.array(pts)
    pts[2:-1] = (pts[1:-2] + 2 * pts[2:-1] + pts[3:]) / 4
    n = len(pts)
    return tube(pts, np.interp(np.arange(n), [0, 1.2, 4, n - 1], [3.2, 2.3, 1.3, 1.0]), 12, 3.0)


def relax(points, n, rounds=12):
    p = resample(points, n)
    for _ in range(rounds):
        p[1:-1] = p[1:-1] * .5 + (p[:-2] + p[2:]) * .25
    return p


@once
def ureter_line(side):
    s = SIDES[side]
    t = tracks("Ureter." + side)
    up = t[(t[:, 2] > 905)][:-4]
    end = orifice(s)
    low = np.array([[38.5 * s, 34, 890], [35 * s, 37.5, 879], [30 * s, 39.0, 869], [25 * s, 37.5, 861.5],
                    [19 * s, 35.5, 857.5]])
    top = kidney(side).end
    up = np.vstack([up[:-1], top + [0, 0, .5]])
    p = relax(np.vstack([end, low[::-1], up]), 90, 6)
    # On the psoas and over the iliac vessels, never through them.
    k = (p[:, 2] > 893) & (p[:, 2] < top[2] - 2)
    psoas = R.surf("Psoas major." + side)
    # The vessels are open tubes: only the distance from their wall counts.
    tubes = [R.surf(n + "." + side) for n in ("Common iliac artery", "Common iliac vein", "External iliac artery", "Internal iliac artery")]
    for _ in range(40):
        sd, q, n = signed(psoas, p)
        p = p + unit(n + [0, -.9, 0]) * np.where(k, np.clip(np.interp(p[:, 2], [1025, 1050], [2.7, 4.3]) - sd, 0, 1.5), 0)[:, None] * .7
        for o in tubes:
            for i in np.flatnonzero(k):
                q, _, d = o.near(p[i])
                if d < 2.7:
                    p[i] += unit(unit(p[i] - q) * .5 + [0, -1, 0]) * (2.7 - d) * .5
        m = np.where(k[1:-1], .4, 0)[:, None]
        p[1:-1] = p[1:-1] * (1 - m) + (p[:-2] + p[2:]) * m / 2
    return p


def ureter(side):
    p = ureter_line(side)
    r = np.full(len(p), 2.2)
    s = np.linspace(0, 1, len(p))
    r = r - .35 * np.exp(-((s - .97) / .03) ** 2) - .4 * np.exp(-((s - .42) / .05) ** 2) - .6 * np.exp(-(s / .06) ** 2)
    r[-4:] = np.maximum(r[-4:], [2.2, 2.4, 2.6, 2.8])
    return tube(p, r, 12, 2.4, smooth_path=False)


def add_lower_tract():
    for s in "lr":
        P.add("Ureter", lambda s=s: ureter(s), "Ureter." + s,
              "Condotto muscolare lungo 25-30 cm che porta l'urina dalla pelvi renale alla vescica. Scende sullo psoas, incrocia i "
              "vasi iliaci e attraversa obliquamente la parete della vescica fino al trigono.", side=s, name_it="Uretere",
              name_la="Ureter", tissue="Serosa", region="Addome", replaces=["Ureter." + s])
    P.add("Urinary bladder", lambda: (bladder().v, bladder().f), "Urinary bladder",
          "Serbatoio muscolare dell'urina, dietro la sinfisi pubica e davanti al retto. Riceve i due ureteri e si continua in basso "
          "nell'uretra; il suo muscolo, il detrusore, si contrae durante la minzione.", source="za", name_it="Vescica urinaria",
          name_la="Vesica urinaria", tissue="Serosa", replaces=["Urinary bladder"])
    P.add("Trigone of bladder", trigone, "Urinary bladder",
          "Area triangolare liscia sul fondo della vescica, fra gli sbocchi dei due ureteri e l'orifizio interno dell'uretra. "
          "La sua mucosa non forma pieghe quando la vescica si svuota.", name_it="Trigono vescicale", name_la="Trigonum vesicae",
          tissue="Mucosa", parent="Urinary bladder")
    P.add("Median umbilical ligament", median_umbilical, "Urinary bladder",
          "Cordone fibroso che sale dall'apice della vescica all'ombelico, dietro la parete addominale. È il residuo dell'uraco, il "
          "canale che nell'embrione collega la vescica al cordone ombelicale; solleva la plica ombelicale mediana del peritoneo.",
          name_it="Legamento ombelicale mediano", name_la="Ligamentum umbilicale medianum", tissue="Tendon", region="Addome")
    for n, it, la, text in (
            ("Prostatic", "Parte prostatica dell'uretra", "Pars prostatica urethrae",
             "Primo tratto dell'uretra maschile, lungo circa 3 cm, che attraversa la prostata. Vi sboccano i dotti eiaculatori e i dotti prostatici."),
            ("Membranous", "Parte membranosa dell'uretra", "Pars membranacea urethrae",
             "Tratto dell'uretra più breve e meno dilatabile, lungo 1-2 cm, circondato dallo sfintere esterno dell'uretra tra prostata e bulbo del pene."),
            ("Spongy", "Parte spongiosa dell'uretra", "Pars spongiosa urethrae",
             "Tratto più lungo dell'uretra maschile, circa 15 cm: corre nel corpo spongioso fino all'orifizio esterno sul glande.")):
        P.add(n + " urethra", lambda n=n: urethra_part(n), "Urethra", text, name_it=it, name_la=la, tissue="Mucosa", region="Pelvi", parent="Urethra")
    P.add("Prostate", prostate, "Prostate",
          "Ghiandola a forma di castagna sotto la vescica, attraversata dall'uretra e dai dotti eiaculatori. Il suo secreto "
          "entra nel liquido seminale.", name_it="Prostata", name_la="Prostata", tissue="Capsule", replaces=["Prostate"])
    P.add("Urethra", urethra, "Urethra",
          "Condotto di circa 20 cm che va dalla vescica alla punta del glande. Attraversa la prostata, la membrana perineale e il "
          "corpo spongioso del pene; porta all'esterno l'urina e lo sperma.", name_it="Uretra", name_la="Urethra masculina",
          tissue="Mucosa", replaces=["Urethra"])
    for s in "lr":
        P.add("Seminal gland", lambda s=s: (raise_floor(R.surf("Seminal gland." + s).v), R.surf("Seminal gland." + s).f),
              "Seminal gland." + s,
              "Ghiandola allungata dietro la vescica, sopra la prostata. Produce gran parte del liquido seminale e lo versa nel "
              "dotto eiaculatore.", side=s, source="za", name_it="Ghiandola seminale", name_la="Glandula seminalis",
              tissue="Gland", replaces=["Seminal gland." + s])


# ------------------------------------------------------------------ testis and its ducts

TESTIS = {"l": np.array([19.8, -57.5, 730.5]), "r": np.array([-19.8, -57.5, 735.5])}
RADII = np.array([12.5, 14.5, 22.5])


def testis_axes(s):
    z = unit(np.array([.10 * s, -.14, 1]))
    x = unit(np.cross([0, 1, 0], z))
    return np.array([x, np.cross(z, x), z])


@once
def testis_surf(side):
    s, c = SIDES[side], TESTIS[side]
    e = sd_ellipsoid(c, RADII, testis_axes(s))
    return Surf(*isosurface(e, c - 26, c + 26, 1.4, 3))


def lay(side, pts, r, sink=.75):
    """Points given from the testis centre (x towards the side) -> tube axis
    lying on the testis."""
    s, c, t = SIDES[side], TESTIS[side], testis_surf(side)
    out = []
    for p, h in zip(np.asarray(pts, float), r):
        q, n, _ = t.near(c + p * [s, 1, 1])
        out.append(q + n * h * sink)
    return np.array(out)


EPI = np.array([[-1, -7, 22], [0, -1, 24], [2, 6, 22], [5, 12, 15], [6.5, 15, 5], [6, 15, -6], [4.5, 12.5, -15], [2, 8, -21],
                [-1, 5, -23.5]])
EPI_R = np.array([3.6, 5.4, 5.2, 3.6, 2.7, 2.6, 2.9, 3.5, 3.0])


@once
def epi_line(side):
    return spline(lay(side, EPI, EPI_R), 80)


def epididymis(side):
    p = epi_line(side)
    s = np.linspace(0, len(EPI) - 1, len(p))
    r = np.interp(s, np.arange(len(EPI)), EPI_R)
    r = np.convolve(np.pad(r, 3, mode="edge"), np.ones(7) / 7, "valid")
    r = r * (1 + .025 * np.sin(np.arange(len(p)) * 1.1) + .02 * np.sin(np.arange(len(p)) * .47))  # lobules of the coiled duct
    return tube(p, r, 14, .9, smooth_path=False)


def clear_cord(p, side):
    """Moves the duct as far as the cord round it must go to pass in front of
    the adductors, the pubis and the femoral vein, beside the penis."""
    solid = union(*[R.surf(n + "." + side) for n in ("Adductor longus", "Pectineus muscle", "Gracilis muscle", "Hip bone", "Femoral vein")], cavern())
    k = np.flatnonzero((np.arange(len(p)) < 150) & (p[:, 2] > 775) & (p[:, 1] < -30))
    k = np.arange(k[0], k[-1] + 1)
    fade = np.minimum(1, np.minimum(np.arange(len(k)) / 10, np.arange(len(k))[::-1] / 10))[:, None]
    u = step01(-p[k, 2], -872, -835)
    need = 4.6 + 2.6 * u + .9  # radius of the cord and its muscle
    behind = np.array([0, 3.0, 0]) * step01(-p[k, 2], -868, -820)[:, None]
    q = p.copy()
    for _ in range(40):
        sd, _, n = signed(solid, q[k] + behind)
        n = unit(n * [1, 1, .3] + [0, -.3, 0])
        push = n * np.maximum(0, need - sd)[:, None] * .5
        for _ in range(6):
            push[1:-1] = (push[:-2] + 2 * push[1:-1] + push[2:]) / 4
        q[k] += push * fade
    for _ in range(12):
        q[k[1:-1]] = (q[k[:-2]] + 2 * q[k[1:-1]] + q[k[2:]]) / 4
    print("  cord %s moved by %.1f mm at most" % (side, np.linalg.norm(q - p, axis=1).max()))
    return q


@once
def ductus_line(side):
    """Tail of the epididymis -> spermatic cord -> inguinal canal -> bladder
    -> base of the prostate; returns the line and its radii."""
    s, c = SIDES[side], TESTIS[side]
    a = epi_line(side)
    first = np.array([[-3.5, 9, -23.5], [-5.5, 14.5, -17], [-6, 17.0, -8], [-6, 17.5, 4], [-5, 16.5, 15], [-3, 13.5, 27]])
    first = c + first * [s, 1, 1]
    old = tracks("Ductus deferens." + side)
    canal = old[15:29][::-1]          # z 784 up to the deep ring
    back = old[[14, 12, 10, 8, 6, 5]]
    pelvis = np.array([[42 * s, 23.5, 877.0], [36.5 * s, 31.5, 876.5], [27.5 * s, 38.5, 871.5], [17.5 * s, 43.2, 862],
                       [10.5 * s, 43.2, 854], [6.8 * s, 40.2, 847.5], [5.6 * s, 36.0, 842.2]])
    p = relax(np.vstack([a[-3:-1], first, canal, back, pelvis]), 210, 7)
    p = clear_cord(p, side)
    p[-60:] = keep_out(p[-60:], [(bladder(), 1.9)], 0)
    n = np.arange(len(p))
    wave = np.exp(-(n / 16.0) ** 2) * np.clip(n / 3, 0, 1)  # coiled near the epididymis
    p[:, 0] += .9 * wave * np.sin(n * 1.5)
    p[:, 2] += .7 * wave * np.cos(n * 1.5)
    r = np.full(len(p), 1.45)
    u = np.linspace(0, 1, len(p))
    r = r + 1.6 * step01(u, .90, .945) * (1 - step01(u, .965, 1.0))  # ampulla
    r[:3] = [2.2, 1.9, 1.6]
    return p, r


def ductus(side):
    p, r = ductus_line(side)
    return tube(p, r, 12, 1.6, smooth_path=False)


def ejaculatory(side):
    s = SIDES[side]
    a = ductus_line(side)[0][-1]
    p = np.array([a, a * .5 + np.array([3.8 * s, 29, 837.5]) * .5, [3.6 * s, 26.5, 834.5], [2.2 * s, 22, 830.5], [1.3 * s, 19.2, 828]])
    return tube(p, [1.5, 1.2, 1.0, .9, .8], 10, 1.0)


@once
def coats(side):
    """Distance field of testis + epididymis (what the sac covers)."""
    s, c = SIDES[side], TESTIS[side]
    e = sd_ellipsoid(c, RADII, testis_axes(s))
    p = epi_line(side)[::6]
    return blend(4.0, e, sd_tube(p, np.interp(np.linspace(0, 8, len(p)), np.arange(9), EPI_R)))


def vaginalis(side):
    s, c = SIDES[side], TESTIS[side]
    v, f = isosurface(off(coats(side), 1.5), c - 34, c + 34, 1.5, 4)
    gap = c[1] + 12.5 + 6 * step01(np.abs(v[:, 0] - c[0] + 2 * s), 3, 9)
    v, f, _ = clip(v, f, gap - v[:, 1])
    return sheet(*largest((v, f)), .5)


@once
def cord_axis(side):
    """Middle of the spermatic cord from the deep ring to the testis."""
    p, _ = ductus_line(side)
    s, c = SIDES[side], TESTIS[side]
    top = np.argmin(np.linalg.norm(p[:150] - np.array([53 * s, -43, 884]), axis=1))
    low = np.argmin(np.abs(p[:90, 2] - (c[2] + 32)))
    q = p[low:top + 1][::-1].copy()
    k = step01(-q[:, 2], -868, -820)
    q[:, 1] += 3.0 * k  # the vessels lie behind the duct
    q = np.vstack([q[:-2], c + [-1.5 * s, 10, 25.5]])
    return relax(q, 46, 5)


def frames(p):
    t = unit(np.gradient(p, axis=0))
    a = np.array([1.0, 0, 0]) - t * t[:, :1]
    a = unit(a)
    return a, np.cross(t, a)


@once
def cord_radius(side):
    u = np.linspace(0, 1, 46)
    return 4.6 + 2.6 * step01(u, .15, .5) - .6 * step01(u, .9, 1.0)


def cord(side):
    p = cord_axis(side)
    a, b = frames(p)
    r = cord_radius(side)
    ang = np.linspace(0, 2 * np.pi, 24, endpoint=False)
    v = p[:, None] + r[:, None, None] * (np.cos(ang)[None, :, None] * a[:, None] + np.sin(ang)[None, :, None] * b[:, None])
    v = v.reshape(-1, 3)
    return sheet(v, grid_faces(46, 24, ring=True), .8)


def cremaster(side):
    """Loops between the two spermatic fasciae: down the lateral side of the
    cord, round the testis and up again on the medial side."""
    s, c = SIDES[side], TESTIS[side]
    p, rad = cord_axis(side), cord_radius(side) + 1.0
    a, b = frames(p)
    if (b[-1] @ [0, 1, 0]) < 0:
        b = -b
    ax = testis_axes(s)
    env = off(coats(side), 2.4)
    out = []
    loops = [(1, 40, .25), (1, 8, .15), (1, -24, 0), (1, -52, .06), (-1, 34, .2), (-1, 0, .12), (-1, -36, .03)]
    for k, (front, low, start) in enumerate(loops):
        i0 = int(start * 45)
        far = 14 + 5 * (k % 4)                      # how high the medial limb climbs
        spread = np.radians(12 + 13 * (k % 4)) * front
        # On the cord: angle 0 = lateral, pi = medial.
        down = [(i, spread * step01(i / 45, .1, .8)) for i in range(i0, 44, 3)]
        upw = [(i, np.pi * front - spread) for i in range(43, far, -3)]

        def on(i, g):
            return p[i] + rad[i] * (np.cos(g) * a[i] * s - np.sin(g) * b[i])
        ring = []
        for lam in np.linspace(8, 172, 15):
            m = np.radians(lam)
            be = np.radians(62 - (62 - low) * np.sin(m) ** .6)
            d = np.cos(be) * (np.cos(m) * s * ax[0] - np.sin(m) * front * ax[1]) + np.sin(be) * ax[2]
            t = np.linspace(8, 40, 65)
            e = env(c + t[:, None] * d)
            ring.append(c + t[np.argmax(e > 0)] * d)
        line = relax(np.vstack([[on(*q) for q in down], ring, [on(*q) for q in upw]]), 90, 3)
        out.append(ribbon(line, lambda x: x - axis_near(x, p, c), 2.6, 1.0))
    return join(*out)


def axis_near(x, p, c):
    """Middle of the cord or of the testis nearest to each point."""
    q = np.vstack([p, c + np.linspace(1, -1, 9)[:, None] * [0, 0, 12]])
    return q[np.argmin(np.linalg.norm(x[:, None] - q[None], axis=2), 1)]


def ribbon(line, outward, width, thick, sides=10):
    """Flat strand lying on a surface; `outward`: function of the points."""
    p = np.asarray(line, float)
    t = unit(np.gradient(p, axis=0))
    n = outward(p)
    n = unit(n - (n * t).sum(1)[:, None] * t)
    n = unit(smooth_line(n, 4))
    b = np.cross(t, n)
    w = np.interp(np.linspace(0, 1, len(p)), [0, .03, .97, 1], [.35, 1, 1, .35])
    ang = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    v = p[:, None] + w[:, None, None] * (np.cos(ang)[None, :, None] * b[:, None] * width / 2 + np.sin(ang)[None, :, None] * n[:, None] * thick / 2)
    k = len(p) * sides
    v = np.vstack([v.reshape(-1, 3), p[0] - t[0] * thick / 2, p[-1] + t[-1] * thick / 2])
    j = np.arange(sides)
    e = k - sides
    f = np.vstack([grid_faces(len(p), sides, ring=True), np.stack([np.full(sides, k), (j + 1) % sides, j], 1),
                   np.stack([np.full(sides, k + 1), e + j, e + (j + 1) % sides], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def smooth_line(x, rounds):
    x = np.array(x, float)
    for _ in range(rounds):
        x[1:-1] = x[1:-1] * .5 + (x[:-2] + x[2:]) * .25
    return x


def add_testis():
    for s in "lr":
        P.add("Testis", lambda s=s: (testis_surf(s).v, testis_surf(s).f), "Testis." + s,
              "Ghiandola maschile sospesa nello scroto: produce gli spermatozoi e il testosterone. La superficie bianca e lucida è "
              "la tonaca albuginea, il robusto guscio fibroso dell'organo.", side=s, name_it="Testicolo", name_la="Testis",
              tissue="Capsule", replaces=["Testis." + s])
        P.add("Epididymis", lambda s=s: epididymis(s), "Epididymis." + s,
              "Cordone ricurvo sul margine posteriore del testicolo, con testa, corpo e coda. Contiene un unico condotto lungo circa "
              "6 metri, dove gli spermatozoi maturano prima di passare nel dotto deferente.", side=s, name_it="Epididimo",
              name_la="Epididymis", tissue="Gland", replaces=["Epididymis." + s])
        P.add("Ductus deferens", lambda s=s: ductus(s), "Ductus deferens." + s,
              "Condotto muscolare che continua la coda dell'epididimo: sale nel funicolo spermatico, percorre il canale inguinale, "
              "scavalca l'uretere e scende dietro la vescica, dove si allarga nell'ampolla. Porta gli spermatozoi al dotto "
              "eiaculatore.", side=s, name_it="Dotto deferente", name_la="Ductus deferens", tissue="Serosa",
              replaces=["Ductus deferens." + s])
        P.add("Ejaculatory duct", lambda s=s: ejaculatory(s), "Ejaculatory duct." + s,
              "Breve condotto formato dall'unione del dotto deferente con il dotto della ghiandola seminale. Attraversa la prostata "
              "e si apre nell'uretra prostatica.", side=s, name_it="Dotto eiaculatore", name_la="Ductus ejaculatorius",
              tissue="Serosa", replaces=["Ejaculatory duct." + s])
        P.add("Tunica vaginalis testis", lambda s=s: vaginalis(s), "Testis." + s,
              "Sacco sieroso derivato dal peritoneo che avvolge testicolo ed epididimo, aperto dietro dove entra il funicolo. "
              "Qui è mostrato il foglietto parietale; fra i due foglietti un velo di liquido lascia scorrere il testicolo.",
              side=s, name_it="Tonaca vaginale del testicolo", name_la="Tunica vaginalis testis", tissue="Serosa")
        P.add("Spermatic cord", lambda s=s: cord(s), "Testis." + s,
              "Cordone che va dall'anello inguinale profondo al testicolo e lo sospende nello scroto. La guaina delle fasce "
              "spermatiche racchiude il dotto deferente, i vasi testicolari, nervi e vasi linfatici.", side=s,
              name_it="Funicolo spermatico", name_la="Funiculus spermaticus", tissue="Tendon", region="Pelvi")
        P.add("Cremaster", lambda s=s: cremaster(s), "Pubococcygeus muscle." + s,
              "Anse muscolari sottili che continuano l'obliquo interno e avvolgono il funicolo spermatico e il testicolo, fra le fasce "
              "spermatiche. Contraendosi avvicinano il testicolo all'inguine.", side=s, name_it="Cremastere", name_la="Cremaster",
              tissue="Muscle", region="Pelvi")


# ------------------------------------------------------------------ penis

@once
def cv_field():
    return Grid(cavern(), [-40, -108, 738], [40, 42, 834], 1.5, 9)


@once
def sp_field():
    return Grid(spong(), [-20, -95, 740], [20, 34, 826], 1.4, 9)


def corpus(side):
    """One corpus cavernosum with its crus."""
    s = SIDES[side]
    c = cavern()
    return pc.cut(c.v, c.f, [.15 * s, 0, 0], [s, 0, 0])


def suspensory():
    """Midline blade from the symphysis that forks on the dorsum."""
    out = []
    cv = cavern()
    for s in (1, -1):
        top = np.array([[.7 * s, y, z] for y, z in ((-45, 834.5), (-49.5, 837.5), (-53.5, 842), (-55.5, 848))])
        low = []
        for y in (-47, -52, -58, -64):
            q, n = hit(cv, [7.5 * s, y, 850], [0, 0, -1])
            low.append(q - n * .4)
        low = np.array(low)
        rows = []
        for t in np.linspace(0, 1, 12):
            m = top * (1 - t) + low * t
            m[:, 0] = top[:, 0] + (low[:, 0] - top[:, 0]) * t ** 1.8
            rows.append(spline(m, 14))
        v = np.array(rows).reshape(-1, 3)
        out.append(sheet(v, grid_faces(12, 14), 1.3))
    return join(*out)


def fundiform():
    """Sling from the linea alba round both sides of the penis."""
    out = []
    la = R.surf("Linea alba")
    cv = cv_field()
    sp = sp_field()
    body = any_of(cv, sp)
    top = la.near([0, -80, 872])[0]
    mid = la.near([0, -70, 850])[0] + [0, -2.0, 0]
    for s in (1, -1):
        pts = [top + [1.2 * s, -1.0, 0], mid + [2.0 * s, 0, 0]]
        for ang in np.linspace(35, 178, 9):
            a = np.radians(ang)
            d = np.array([np.sin(a) * s, 0, np.cos(a)])
            o = np.array([0, -60.0 - 1.5 * np.sin(a), 817.0])
            t = np.linspace(2, 24, 90)
            e = body(o + t[:, None] * d)
            pts.append(o + (t[np.flatnonzero(e < .1)[-1]] + 1.2) * d)
        line = relax(np.array(pts), 60, 2)
        out.append(ribbon(line, lambda x: x - np.array([0, -60, 817]) * [1, 0, 1] - x * [0, 1, 0] + [0, 0, 0], 5.0, 1.3))
    return join(*out)


VESSELS = {
    "Deep dorsal vein": "Vena impari sulla linea mediana del dorso del pene, sotto la fascia profonda. Raccoglie il sangue del glande e dei corpi "
                        "cavernosi, passa sotto il legamento pubico inferiore ed entra nel plesso venoso prostatico.",
    "Dorsal artery": "Ramo terminale dell'arteria pudenda interna. Corre sul dorso del pene a lato della vena dorsale profonda e irrora "
                     "glande, prepuzio e cute.",
    "Deep artery": "Ramo terminale dell'arteria pudenda interna che percorre il centro del corpo cavernoso. Le sue arterie elicine riempiono di "
                   "sangue il tessuto erettile durante l'erezione."}


def add_penis():
    # Named, not sided: sided parts would split the penis into three groups.
    for s, en, it, la in (("l", "Left", "sinistro", "sinistrum"), ("r", "Right", "destro", "dextrum")):
        P.add(en + " corpus cavernosum of penis", lambda s=s: corpus(s), "Corpus cavernosum of penis",
              "Uno dei due cilindri di tessuto erettile del dorso del pene. Nasce con la sua radice (crus) dal ramo ischiopubico e "
              "termina sotto il glande; riempiendosi di sangue produce l'erezione.", source="za", group="Penis",
              name_it="Corpo cavernoso %s del pene" % it, name_la="Corpus cavernosum penis " + la, tissue="Capsule",
              **({"replaces": ["Corpus cavernosum of penis"]} if s == "l" else {}))
    P.add("Corpus spongiosum of penis", lambda: (spong().v, spong().f), "Corpus spongiosum of penis",
          "Corpo erettile impari posto sotto i due corpi cavernosi e attraversato dall'uretra. Dietro si allarga nel bulbo del pene, davanti forma il glande; durante l'erezione resta più morbido, così l'uretra non si chiude.",
          source="za", group="Penis", name_it="Corpo spongioso del pene", name_la="Corpus spongiosum penis", replaces=["Corpus spongiosum of penis"])
    # The vessels on and in the bodies go down with their root.
    for n in ("Deep dorsal vein of penis", "Dorsal artery of penis.l", "Dorsal artery of penis.r", "Deep artery of penis.l", "Deep artery of penis.r"):
        if n in R.by:
            o = R.by[n]
            e = o.get("side") or None
            keep = {k: o[k] for k in ("parent", "group", "name_it", "name_la") if o.get(k)}
            P.add(n[:-2] if e else n, lambda n=n: (drop_root(R.surf(n).v), R.surf(n).f), n, VESSELS[n.split(" of")[0]], side=e, source="za",
                  open_ok=True, replaces=[n], **keep)
    P.add("Suspensory ligament of penis", suspensory, "Inferior pubic ligament",
          "Robusta lamina fibrosa che va dalla faccia anteriore della sinfisi pubica al dorso del pene. Tiene la radice del pene "
          "accostata al pube.", name_it="Legamento sospensore del pene", name_la="Ligamentum suspensorium penis",
          tissue="Tendon", region="Pelvi")
    P.add("Fundiform ligament of penis", fundiform, "Inferior pubic ligament",
          "Fascio elastico superficiale che scende dalla linea alba, si divide ai lati del pene e si ricongiunge sotto di esso, "
          "come una fionda.", name_it="Legamento fundiforme del pene", name_la="Ligamentum fundiforme penis", tissue="Tendon",
          region="Pelvi")


# ------------------------------------------------------------------ perineum

@once
def hip():
    return R.surf("Hip bone.l")


@once
def membrane_grid():
    """Rows from the arch (front) to the line of the ischial tuberosities,
    columns from the right ramus to the left one: (rows, cols, 3)."""
    y = np.linspace(-29, 33, 32)
    zr = np.interp(y, [-29, -20, -14, -8, 0, 10, 20, 33], [828, 825.5, 823, 819.5, 815.5, 811.5, 808.5, 804.5])
    b = union(cavern(), spong())
    cols = 33
    g = np.zeros((len(y), cols, 3))
    for i, (yy, zz) in enumerate(zip(y, zr)):
        q, _ = hit(hip(), [0, yy, zz], [1, 0, 0])
        x = np.linspace(-1, 1, cols) * (q[0] + .7)
        g[i, :, 0], g[i, :, 1], g[i, :, 2] = x, yy, zz
    f = grid_faces(len(y), cols)
    v = g.reshape(-1, 3)
    fixed = np.abs(np.tile(np.arange(cols), len(y)) - (cols - 1) / 2) > (cols - 1) / 2 - .5
    for k in range(6):  # over the crura and the bulb, taut between the rami
        for i, p in enumerate(v):
            if fixed[i]:
                continue
            h = b.b.ray_cast(pc.Vector((abs(p[0]), p[1], 840)), pc.Vector((0, 0, -1)))
            if h[0] is not None and h[0][2] > 790:
                v[i, 2] = max(v[i, 2], h[0][2] + .8)
        v[:, 2] = smooth(v[:, 2], f, 3, .5)
        v[fixed, 2] = np.repeat(zr, 2)
    v = v.reshape(g.shape)
    v[:, :, 2] = (v[:, :, 2] + v[:, ::-1, 2]) / 2
    return v


@once
def membrane_height():
    g = membrane_grid()
    tri = Surf(np.vstack([g.reshape(-1, 3)]), grid_faces(*g.shape[:2]))

    def z(x, y):
        h = tri.b.ray_cast(pc.Vector((x, min(max(y, -28.5), 32.5), 900)), pc.Vector((0, 0, -1)))
        if h[0] is None:
            h = tri.b.find_nearest(pc.Vector((x, y, 812)))
        return h[0][2]
    ax = np.arange(-46, 46.1, 2), np.arange(-40, 40.1, 2)
    tab = np.array([[z(a, b) for b in ax[1]] for a in ax[0]])

    def height(p):
        u = np.clip((p[:, 0] + 46) / 2, 0, len(ax[0]) - 1.001)
        w = np.clip((p[:, 1] + 40) / 2, 0, len(ax[1]) - 1.001)
        i, j = u.astype(int), w.astype(int)
        a, b = u - i, w - j
        return ((1 - a) * (1 - b) * tab[i, j] + a * (1 - b) * tab[i + 1, j] + (1 - a) * b * tab[i, j + 1] + a * b * tab[i + 1, j + 1])
    return height


def pierce(z):
    """Where the urethra crosses a height."""
    p = urethra_line()[:40]
    return p[np.argmin(np.abs(p[:, 2] - z))]


def membrane():
    g = membrane_grid()
    v, f = subdivide(g.reshape(-1, 3), grid_faces(*g.shape[:2]), 1.8)
    u = pierce(812.5)
    hole = np.linalg.norm(v[:, :2] - u[:2], axis=1) - 3.6
    v, f, _ = clip(v, f, hole)
    return sheet(*largest((v, f)), .9)


def deep_transverse(side):
    """Flat muscle on the membrane, behind the urethra."""
    g = membrane_grid()
    k = [i for i in range(g.shape[0]) if 14.5 <= g[i, 0, 1] <= 32.6]
    c = (g.shape[1] - 1) // 2
    q = g[k][:, c:].copy()
    if side == "r":
        q = g[k][:, c::-1].copy()
    q[:, 0:1, 0] = .35 * SIDES[side]
    m, n = q.shape[:2]
    v = q.reshape(-1, 3)
    u, w = np.repeat(np.linspace(0, 1, m), n), np.tile(np.linspace(0, 1, n), m)
    t = 3.4 * np.sqrt(np.clip(np.sin(np.pi * np.clip(u, .02, .98)), .08, 1)) * (1 - .35 * step01(w, .6, 1))
    v[:, 2] += .7 + t / 2
    return sheet(v, grid_faces(m, n), t)


def sphincter():
    """Ring of the membranous urethra, thicker in front."""
    line = urethra_line()
    line = line[(line[:, 2] < 821) & (line[:, 2] > 810.5) & (line[:, 1] > 6)]
    ax = sd_tube(line, 1.0)

    def f(p):
        d = ax(p) + 1.0
        i = np.argmin(np.linalg.norm(p[:, None] - line[None, ::4], axis=2), 1)
        back = p[:, 1] - line[::4][i][:, 1]
        r = 7.2 - 1.3 * step01(back, -3, 6)
        return np.maximum(d - r, 3.0 - d)
    a, b = line[0], line[-1]
    ta, tb = unit(line[0] - line[2]), unit(line[-1] - line[-3])
    c = line.mean(0)
    return largest(isosurface(soft(1.4, f, plane(a, ta), plane(b, tb)), c - 15, c + 15, .8, 3))


def body_field(p):
    return sd_ellipsoid([0, 34.2, 806.5], [7.0, 10.8, 6.0])(p)


def perineal_body():
    c = np.array([0, 34.2, 806.5])
    f = soft(1.5, body_field, inv(off(sp_field(), .1)))
    return isosurface(f, c - 14, c + 14, 1.0, 3)


def bulbospongiosus(side):
    """Half of the muscle: a shell under the bulb, open towards the membrane,
    whose front bundles climb on the side of the corpus cavernosum."""
    s = SIDES[side]
    sp, cv, zm = sp_field(), cv_field(), membrane_height()

    def mirror_x(p):
        return p * [s, 1, 1]

    def shell(p):
        q = mirror_x(p)
        thick = 3.1 * (1 - .4 * step01(-q[:, 1], 5, 34)) + .3
        near = np.maximum(sp(p) - thick, .15 - sp(p))
        front = -(q[:, 1] + 24 + .9 * q[:, 0])        # V-shaped front border
        top = p[:, 2] - zm(p) + .5
        return np.max([near, .15 - cv(p), front, top, .3 - q[:, 0]], 0)

    def limb(p):
        q = mirror_x(p)
        up = step01(p[:, 2], 806, 821)
        w = q[:, 1] + 27.5 + .55 * (p[:, 2] - 806)    # climbs forwards
        near = np.max([cv(p) - 2.0 + .5 * up, .15 - sp(p)], 0)
        edge = np.sqrt((w / (5.2 - 2.4 * up)) ** 2 + np.maximum(0, (p[:, 2] - 814) / 9) ** 2) * 3 - 3
        k = np.maximum(edge, -1.5) + np.maximum(near, -1.5)
        return np.max([near, edge, k + 1.2, .3 - q[:, 0], 5.5 - q[:, 0] - (806 - p[:, 2])], 0)

    def back(p):
        q = mirror_x(p)
        e = sd_tube([[2.8 * s, 16, 791.5], [3.2 * s, 23, 795], [2.6 * s, 27.5, 801]], [1.9, 2.4, 2.2])(p)
        return np.max([e, .3 - q[:, 0], .15 - sp(p)], 0)
    f = blend(1.2, shell, limb, back)
    g = soft(.9, f, lambda p: .1 - sp(p), lambda p: .1 - cv(p), lambda p: .3 - p[:, 0] * s)
    lo, hi = np.array([-.8, -44, 785]), np.array([19, 32, 826])
    if s < 0:
        lo, hi = np.array([-hi[0], lo[1], lo[2]]), np.array([-lo[0], hi[1], hi[2]])
    return calm(largest(isosurface(g, lo, hi, .75, 4)))


@once
def hip_field():
    return Grid(hip(), [0, -44, 790], [56, 60, 836], 1.6, 10)


def ischiocavernosus():
    """Left muscle: a fleshy half sleeve laid on the free face of the crus,
    from a tendon on the ischium to a thin end under the body of the penis."""
    cv = cavern()
    left = cv.v[cv.v[:, 0] > .3]
    ys = np.linspace(37, -34, 48)
    c = np.array([left[np.abs(left[:, 1] - y) < 3.5].mean(0) if (np.abs(left[:, 1] - y) < 3.5).sum() > 5 else [np.nan] * 3 for y in ys])
    ok = ~np.isnan(c[:, 0])
    c = np.stack([np.interp(-ys, -ys[ok], c[ok, k]) for k in range(3)], 1)
    c[:, 1] = ys
    for _ in range(6):
        c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
    tan = unit(np.gradient(c, axis=0))
    bone = hip()
    away = np.array([unit(x - bone.near(x)[0]) for x in c])
    for _ in range(8):
        away[1:-1] = (away[:-2] + 2 * away[1:-1] + away[2:]) / 4
    # behind it covers the crus from below, in front it lies under and beside the shaft
    w = step01(-ys, -22, 26)[:, None]
    mid = unit(unit(away) * .35 + np.array([.1, 0, -1.0])) * (1 - w) + np.array([.4, 0, -.9]) * w
    mid = unit(mid - (mid * tan).sum(1)[:, None] * tan)
    side_ = np.cross(tan, mid)
    half = np.radians(np.interp(-ys, [-37, -24, -5, 12, 26, 34], [50, 82, 88, 72, 46, 20]))
    cols = 21
    u = np.linspace(-1, 1, cols)
    inner = np.interp(-ys, [-37, -24, -5, 12, 34], [1, .8, .55, .5, .7])
    ang = u[None] * half[:, None]
    to_bulb = np.array([(spong().near(x)[0] - x) @ y for x, y in zip(c, side_)])[:, None]
    ang = np.where(u[None] * to_bulb > 0, ang * inner[:, None], ang)  # the bulb lies on that side
    th = np.interp(-ys, [-37, -28, -5, 15, 34], [2.4, 3.6, 3.8, 3.0, 1.5])[:, None] * (.42 + .58 * np.sqrt(np.maximum(0, 1 - u ** 2)))[None]
    G = np.empty((len(ys), cols, 3))
    for i in range(len(ys)):
        for j in range(cols):
            a = ang[i, j]
            d = mid[i] * np.cos(a) + side_[i] * np.sin(a)
            h = cv.b.ray_cast(pc.Vector(c[i] + d * 26), pc.Vector(-d), 26)
            r = np.linalg.norm(np.array(h[0]) - c[i]) if h[0] is not None else 3.0
            G[i, j] = c[i] + d * r
    N = np.stack([mid[i] * np.cos(ang[i])[:, None] + side_[i] * np.sin(ang[i])[:, None] for i in range(len(ys))])
    G = G + N * (th / 2 + .25)[..., None]
    f = grid_faces(len(ys), cols)
    p = G.reshape(-1, 3)
    t = th.ravel()
    for _ in range(10):
        p = smooth(p, f, 2, .5)
        for o in (cv, spong(), bone, R.surf("Gracilis muscle.l")):
            sd, q, n = signed(o, p)
            need = np.maximum(0, t / 2 + .2 - sd)
            p = p + n * need[:, None] * .8
        p[:, 0] = np.maximum(p[:, 0], t / 2 + .4)
    # the ends run out into short tendons
    a = bone.near([39, 44, 801])[0]
    belly = sheet(p, f, t)
    e = p.reshape(len(ys), cols, 3)
    tendon = tube([a + [-1.0, -.6, -.4], a * .5 + e[1, cols // 2] * .5, e[3, cols // 2], e[8, cols // 2]], [2.0, 2.9, 2.6, 1.0], 14, 1.2)
    return join(belly, tendon)


def superficial_transverse():
    a = hip().near([40, 38, 803])[0]
    line = np.array([a + [.6, 0, 0], a * .7 + np.array([5, 35.5, 804.5]) * .3, a * .35 + np.array([5, 35.5, 804.5]) * .65,
                     [2.5, 35, 805.0]])
    return tube(line, [2.3, 3.0, 3.1, 3.4], 14, 1.6, flat=.55, up=[0, .25, 1])


def cowper(side):
    s = SIDES[side]
    zm = membrane_height()
    u = pierce(814)
    c = np.array([8.6 * s, u[1] + 5.5, 0])
    c[2] = zm(c[None])[0] + 4.6
    rng = np.random.default_rng(5)
    d = unit(rng.normal(size=(16, 3)))
    f = blend(1.0, sd_ball(c, 2.9), *[sd_ball(c + q * 2.3 * [s, 1, 1], 1.35) for q in d])
    m = isosurface(f, c - 6, c + 6, .5, 2)
    w = urethra_line()
    e = w[np.argmin(np.abs(w[:, 1] + 6) + 9 * (w[:, 2] > 811))]
    duct = tube([c + [-1.5 * s, -2, -1.5], [5.2 * s, u[1] - 1, zm(np.array([[5.2 * s, u[1] - 1, 0]]))[0]],
                 [3.6 * s, 2, 806.5], e + [2.4 * s, 0, .3]], .55, 8, 1.2)
    return join(m, duct)


def add_perineum():
    mus = "Pubococcygeus muscle."
    for s in "lr":
        P.add("Bulbospongiosus muscle", lambda s=s: bulbospongiosus(s), mus + s,
              "Lamina muscolare che, unita alla controlaterale nel rafe mediano, avvolge il bulbo del pene. Comprime l'uretra per "
              "espellere le ultime gocce di urina e lo sperma.", side=s, name_it="Bulbospongioso", name_la="Musculus bulbospongiosus",
              tissue="Muscle", region="Pelvi")
    P.add("Ischiocavernosus muscle", ischiocavernosus, mus + "l",
          "Muscolo che riveste la radice del corpo cavernoso, dalla tuberosità ischiatica alla faccia inferiore del pene. "
          "Comprimendola contribuisce a mantenere l'erezione.", both_sides=True, name_it="Ischiocavernoso",
          name_la="Musculus ischiocavernosus", tissue="Muscle", region="Pelvi")
    P.add("Superficial transverse perineal muscle", superficial_transverse, mus + "l",
          "Sottile fascetto teso fra la tuberosità ischiatica e il corpo perineale, dietro il bulbo del pene. Stabilizza il centro "
          "del perineo.", both_sides=True, name_it="Trasverso superficiale del perineo",
          name_la="Musculus transversus superficialis perinei", tissue="Muscle", region="Pelvi")
    for s in "lr":
        P.add("Deep transverse perineal muscle", lambda s=s: deep_transverse(s), mus + s,
              "Lamina muscolare appoggiata sulla membrana perineale, dietro l'uretra membranosa, dal ramo dell'ischio alla linea "
              "mediana. Sostiene la prostata; secondo alcuni autori è formata in gran parte da muscolo liscio e tessuto fibroso.",
              side=s, name_it="Trasverso profondo del perineo", name_la="Musculus transversus profundus perinei",
              tissue="Muscle", region="Pelvi")
        P.add("Bulbo-urethral gland", lambda s=s: cowper(s), "Prostate",
              "Ghiandola grande come un pisello, ai lati dell'uretra membranosa, sopra la membrana perineale. Il suo dotto si apre "
              "nell'uretra del bulbo e versa un liquido che la lubrifica prima dell'eiaculazione.", side=s,
              name_it="Ghiandola bulbouretrale", name_la="Glandula bulbourethralis", tissue="Gland", region="Pelvi")
    P.add("Male external urethral sphincter", sphincter, mus + "l",
          "Anello di muscolo volontario attorno all'uretra membranosa, fra l'apice della prostata e la membrana perineale. "
          "Permette di trattenere l'urina.", name_it="Sfintere esterno dell'uretra (maschile)",
          name_la="Sphincter externus urethrae masculinae", tissue="Muscle", region="Pelvi")
    P.add("Perineal membrane", membrane, "Inferior pubic ligament",
          "Lamina fibrosa triangolare tesa fra i due rami ischiopubici e attraversata dall'uretra. Alla sua faccia inferiore sono "
          "fissati il bulbo e le radici del pene.", name_it="Membrana perineale", name_la="Membrana perinei", tissue="Tendon",
          region="Pelvi")
    P.add("Perineal body", perineal_body, "Inferior pubic ligament",
          "Nodo fibromuscolare sulla linea mediana, fra il bulbo del pene e lo sfintere anale. Vi si incrociano i muscoli del "
          "perineo e dello sfintere, di cui è il punto di ancoraggio comune.", name_it="Corpo perineale", name_la="Corpus perineale",
          tissue="Tendon", region="Pelvi")


# ------------------------------------------------------------------ skin

@once
def skin():
    """The Z-Anatomy patch of both sides as one closed shell, its scrotal part
    enlarged to hold adult testes; per vertex the distance from the penis."""
    v, f = R.mesh("Urogenital region.l")
    n = unit(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]))
    rim = (np.abs(v[f][:, :, 0]).max(1) < 1.2) & (np.abs(n[:, 0]) > .75)
    v, f = compact(v, f[~rim])
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv_, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    edge = np.unique(e[cnt[inv_.ravel()] == 1])
    edge = edge[np.abs(v[edge, 0]) < 2]
    v[edge, 0] = 0
    v[:, 0] = np.maximum(v[:, 0], 0)
    v, f = pc.weld(np.vstack([v, v * [-1, 1, 1]]), np.vstack([f, f[:, ::-1] + len(v)]))
    v, f = subdivide(v, f, 2.6)
    v = smooth(smooth(v, f, 6, .5), f, 6, -.52)
    pen = union(cavern(), R.surf("Glans penis"), spong())
    # The outer layer: of the two faces of the wall the one farther from what
    # lies inside.
    inside = union(pen, *[R.surf(n + e) for n in ("Testis", "Epididymis", "Ductus deferens", "Hip bone") for e in (".l", ".r")])
    # The front of the scrotum hangs close behind the penis: there only the
    # testes tell inside from outside.
    behind = union(*[R.surf(n + e) for n in ("Testis", "Epididymis", "Ductus deferens") for e in (".l", ".r")])
    n = vnormals(v, f)
    me = Surf(v, f)
    lab = np.zeros(len(v))
    for i, x in enumerate(v):
        h = me.b.ray_cast(pc.Vector(x - n[i] * .05), pc.Vector(-n[i]))
        if h[0] is not None and h[3] < 9:
            sac = x[2] < 797 and x[1] > -82 and min(pen.near(x)[2], pen.near(h[0])[2]) > 4.5
            ref = behind if sac else inside
            lab[i] = np.sign(ref.near(x)[2] - ref.near(h[0])[2])
    lab = smooth(lab, f, 8)
    v, f, _ = clip(v, f, lab)
    v, f = largest((v, f))
    d = pen.dist(v)
    # Below z 800 what is far from the penis is scrotum.
    w = step01(d, 4.5, 7.5) * (1 - step01(v[:, 2], 752, 800))
    out = 0
    for side, share in (("l", step01(v[:, 0], -9, 9)), ("r", 1 - step01(v[:, 0], -9, 9))):
        s, c1 = SIDES[side], TESTIS[side]
        c0 = np.array([20.7 * s, -56.5, 741.5])
        q = v - c0
        g = q * [1.2, 1.22, 1.55] + c1
        lat = np.abs(v[:, 0])
        g[:, 0] = v[:, 0] + (g[:, 0] - v[:, 0]) * step01(lat, 2, 14) * step01(v[:, 0] * s, 0, 8)
        out = out + share[:, None] * (g - v)
    v = v + out * w[:, None]
    v = smooth(smooth(v, f, 4, .5), f, 4, -.52)
    # Room for the testes with their coats, the cremaster and the wall.
    ball = any_of(coats("l"), coats("r"))
    for _ in range(4):
        n = unit(smooth(vnormals(v, f), f, 3))
        need = np.maximum(0, 6.4 - ball(v)) * step01(d, 4.5, 7)
        v = v + n * smooth(need, f, 3)[:, None]
    # And for the cords with their muscle, up to the edge of the patch, which stays.
    edge = np.unique(np.concatenate([q for q in rims(f) if len(q) > 60]))
    hold = step01(np.min([np.linalg.norm(v - x, axis=1) for x in v[edge]], 0), .5, 5) * step01(v[:, 2], 775, 790)
    rope = any_of(*[sd_tube(cord_axis(e), cord_radius(e)) for e in "lr"])
    for _ in range(8):
        n = unit(smooth(vnormals(v, f), f, 3))
        need = np.clip(4.6 - rope(v), 0, 8) * hold
        v = v + n * (smooth(need, f, 2) * .7)[:, None]
    v = smooth(smooth(v, f, 6, .5), f, 6, -.52)
    # The layer has three slits under the root of the penis: spanned here.
    for r in sorted(rims(f), key=len)[:-1]:
        c, k = v[r].mean(0), len(v)
        f = np.vstack([f, [[b, a, k] for a, b in zip(r, r[1:] + r[:1])]])
        v = np.vstack([v, c])
        w = 1 - step01(np.linalg.norm(v - c, axis=1), 6, 16)
        for _ in range(12):
            v = v + w[:, None] * (smooth(v, f, 1, .5) - v)
    n = unit(smooth(vnormals(v, f), f, 3))
    return v - n * 1.25, f, pen


def rims(f):
    """Closed border loops of an oriented surface, along the direction of its triangles."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv_, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    nxt = {}
    for a, b in e[cnt[inv_.ravel()] == 1].tolist():
        nxt.setdefault(a, []).append(b)
    out = []
    while nxt:
        a = next(iter(nxt))
        loop, x = [], a
        while x in nxt:
            loop.append(x)
            y = nxt[x].pop()
            if not nxt[x]:
                del nxt[x]
            x = y
        out.append(loop)
    return out


def lid(v, f):
    """Closes the section of a cut wall: a rim that runs along both faces is
    zipped from its sharp turns, two parallel rims are first joined."""
    v = np.asarray(v, float)
    loops = [r for r in rims(f) if len(r) > 2]
    used, todo = [], []
    while loops:
        a = loops.pop(0)
        pa = v[a]
        # does the rim face itself across the wall, or another rim?
        best = None
        for k, b in enumerate(loops):
            d = np.linalg.norm(pa[:, None] - v[b][None], axis=2)
            if np.median(d.min(1)) < 4.5 and (best is None or d.min() < best[0]):
                best = (d.min(), k, np.unravel_index(d.argmin(), d.shape))
        if best is not None:
            b = loops.pop(best[1])
            i, j = best[2]
            a = a[i:] + a[:i + 1] + b[j:] + b[:j + 1]
        todo.append(a)
    for r in todo:
        r = list(r)

        def corner(k):
            a, b, c = v[r[k - 1]], v[r[k]], v[r[(k + 1) % len(r)]]
            x, y = a - b, c - b
            nx, ny = np.linalg.norm(x), np.linalg.norm(y)
            if nx < 1e-6 or ny < 1e-6 or np.linalg.norm(a - c) < 1e-6:
                return 9.0
            return np.arccos(np.clip(x @ y / nx / ny, -1, 1)) + .12 * np.linalg.norm(a - c)
        w = [corner(k) for k in range(len(r))]
        while len(r) > 2:
            k = int(np.argmin(w))
            used.append([r[(k + 1) % len(r)], r[k], r[k - 1]])
            del r[k], w[k]
            if len(r) > 2:
                for q in (k - 1, k % len(r)):
                    w[q] = corner(q)
    return v, np.vstack([f, used]) if used else f


@once
def penis_axis():
    """Middle line of the shaft and glans, root to tip."""
    a = tracks("Urethra")
    return drop_root(a[(a[:, 1] < -40)][::-1])


@once
def skin_fields():
    """The skin wall as a volume, and the borders of its parts: penis where
    the penis is nearer than the testes and the scrotal septum."""
    v, f, pen = skin()
    lo, hi = np.array([-42.0, -118, 696]), np.array([42.0, -12, 842])
    g = Surf(v, f)
    wall = off(Grid(g, lo, hi, 1.25, 6, signed=False), 1.25)
    dpen = Grid(pen, lo, hi, 1.8, 40)
    ax = penis_axis()
    k = int(np.argmin(np.abs(ax[:, 1] + 67)))
    root = plane(ax[k] + [0, 0, 7], ax[k - 1] - ax[k + 1])
    tip = ax[-1]
    axis = unit(tip - R.surf("Glans penis").v.mean(0))
    cor = plane(tip - axis * 23, unit(-axis + np.array([0, .18, .28])))
    ball = any_of(coats("l"), coats("r"))
    rope = any_of(*[sd_tube(cord_axis(e), cord_radius(e)) for e in "lr"])

    def sac(p):
        q = np.stack([np.abs(p[:, 0]) - 10, np.abs(p[:, 1] + 55) - 19, np.abs(p[:, 2] - 746) - 36], 1)
        box = np.linalg.norm(np.maximum(q, 0), axis=1) + np.minimum(q.max(1), 0)
        return np.minimum(ball(p), box)

    def penis(p):
        # Under the root the skin turns back to the scrotum: stay close there.
        most = 4.6 + 20 * step01(p[:, 2], 800, 815) + 20 * step01(-p[:, 1], 74, 82)
        d = dpen(p)
        side = d - np.maximum(rope(p), 0) - .5  # the skin over the cords belongs to the groin
        return np.max([d - np.minimum(np.maximum(sac(p), 3.8 - .1 * (p[:, 1] + 60)), most), root(p), side], 0)

    def scrotal(p):
        top = 796 + 12 * (1 - step01(np.abs(p[:, 0]), 8, 15))
        return np.maximum(p[:, 2] - top - .25 * (p[:, 1] + 50), -penis(p))
    return lo, hi, wall, penis, scrotal, cor, tip, axis


@once
def skin_parts():
    """One continuous wall cut into its regions. At each border one of the two
    neighbours runs on for LAP mm just under the other, so that no gap opens
    when the packer simplifies them one by one."""
    LAP = 2.6
    sheet = Surf(*skin()[:2])

    def tuck(v, f, over):
        """Sinks what lies beyond the border, `over` mm from it."""
        k = np.flatnonzero(over > 0)
        n = np.array([sheet.near(x)[1] for x in v[k]])
        v = v.copy()
        v[k] -= n * (.6 * step01(over[k], 0, 1.3))[:, None]
        return v, f
    lo, hi, wall, penis, _, cor, tip, axis = skin_fields()
    v, f = largest(isosurface(wall, lo, hi, 1.15, 5))
    # The front edge of the scrotum keeps to the root of the penis.
    a = smooth(penis(v)[:, None], f, 10)[:, 0]
    a = np.where(np.abs(a) < .02, .02, a)

    def main(v, f, a, sign):
        """Islands of the wrong side go to the neighbour."""
        g = f[(a[f] * sign > 0).all(1)]
        best = np.zeros(len(v), bool)
        big = largest_ids(g, len(v))
        best[big] = True  # outer and inner face
        return np.where((a * sign > 0) & ~best, -np.sign(a) * .05, a)
    a = main(v, f, main(v, f, a, -1), 1)
    pen, rest = clip(v, f, -a), clip(v, f, a)
    out = {}
    c = smooth(cor(pen[0])[:, None], pen[1], 4)[:, 0]
    # Fields sampled again on the cut pieces, whose points are new.
    lv, lf = clip(v, f, LAP - a)[:2]
    c2 = smooth(cor(lv)[:, None], lf, 4)[:, 0]
    lv, lf = faces(*clip(lv, lf, c2 + LAP)[:2])
    pa = a[[int(np.argmin(((v - x) ** 2).sum(1))) for x in lv]]
    out["shaft"] = tuck(lv, lf, np.maximum(pa, -cor(lv)))
    pv, pf = faces(*clip(pen[0], pen[1], -c)[:2])
    h = (pv - tip) @ axis
    rad = np.linalg.norm((pv - tip) - h[:, None] * axis, axis=1)
    out["prepuce"] = faces(*clip(pv, pf, np.maximum(rad - 4.0 - .12 * np.maximum(h, 0), -h - 6))[:2])
    v, f = rest[:2]
    t = v[:, 2] - 796 - 12 * (1 - step01(np.abs(v[:, 0]), 8, 15)) - .25 * (v[:, 1] + 50)
    t = smooth(t[:, None], f, 6)[:, 0]
    sv, sf = faces(*clip(v, f, LAP - t)[:2])
    st = t[[int(np.argmin(((v - x) ** 2).sum(1))) for x in sv]]
    out["scrotum"] = tuck(sv, sf, st)
    v, f = clip(v, f, t)[:2]
    for e in "lr":
        x = LAP if e == "l" else 0
        v2, f2 = join(*pieces(*clip(v, f, v[:, 0] * SIDES[e] + 1e-4 * SIDES[e] + x)[:2], min_verts=60))
        out[e] = tuck(v2, f2, -v2[:, 0]) if e == "l" else (v2, f2)
    return out


def faces(v, f):
    """Outer and inner face of a cut wall, without crumbs."""
    return join(*[p for p in pieces(v, f) if len(p[0]) > 300])


def largest_ids(f, n):
    """Vertices of the big connected parts."""
    lab = pc.components(n, f)
    ids = np.unique(f)
    val, cnt = np.unique(lab[ids], return_counts=True)
    return ids[np.isin(lab[ids], val[cnt > .15 * cnt.max()])]


def border_fade(v, f, a, b):
    """0 on the borders of an open piece, 1 beyond b mm from them."""
    e = np.unique(np.concatenate(rims(f)))
    d = np.full(len(v), 1e3)
    for i in range(0, len(e), 200):
        d = np.minimum(d, np.sqrt(((v[:, None] - v[e[i:i + 200]][None]) ** 2).sum(-1)).min(1))
    return step01(d, a, b)


def scrotum():
    v, f = skin_parts()["scrotum"]
    n = unit(smooth(vnormals(v, f), f, 3))
    mid = [TESTIS["l"], TESTIS["r"]]
    outer = np.max([(n * unit(v - np.where(v[:, :1] > 0, mid[0], mid[1]) * [.6, 1, 1])).sum(1)], 0) > .1
    x = np.abs(v[:, 0])
    keep = border_fade(v, f, .5, 7)
    fade = step01(x, 2.5, 9) * (1 - step01(v[:, 2], 770, 796)) * keep
    ph = 2 * np.pi * (v[:, 2] + 1.6 * np.sin(v[:, 0] / 5.1 + v[:, 1] / 7.3) + 1.1 * np.sin(v[:, 1] / 3.7 - v[:, 2] / 9)) / 5.2
    wrinkle = -.55 * (1 - np.abs(np.sin(ph / 2))) ** 2 * 1.3
    raphe = .8 * np.exp(-(v[:, 0] / 1.1) ** 2) * keep
    v = v + n * (np.where(outer, wrinkle * fade + raphe, 0))[:, None]
    shell = lid(v, f)
    # Septum: sagittal sheet from the raphe to the root of the penis.
    s = Surf(*shell)
    rows = []
    floor = s.b.ray_cast(pc.Vector((.02, -52, 740)), pc.Vector((0, 0, -1)))[0][2]
    for z in np.linspace(floor + .6, 786, 30):
        q = []
        for d in (-1, 1):
            h = s.b.ray_cast(pc.Vector((.02, -52, z)), pc.Vector((0, d, 0)))
            q.append(h[0][1] + .8 * d if h[0] is not None else None)
        if None not in q:
            rows.append(np.stack([np.zeros(14), np.linspace(q[0], q[1], 14), np.full(14, z)], 1))
    g = np.array(rows)
    return join(shell, sheet(g.reshape(-1, 3), grid_faces(len(g), 14), 1.3))


def shaft_skin():
    return lid(*skin_parts()["shaft"])


def prepuce():
    """In front of the corona, with a round opening at the tip."""
    return lid(*skin_parts()["prepuce"])


def region_rest(side):
    return lid(*skin_parts()[side])


# ------------------------------------------------------------------ nipple

def on_skin(side, c, rad, edge=.8):
    """Round piece of the mammary skin centred on c."""
    m = R.surf("Mammary region." + side)
    v, f = compact(m.v, m.f[(np.linalg.norm(m.v[m.f] - c, axis=2).min(1) < rad + 14)])
    n = vnormals(v, f)
    out = n @ unit(np.array([.35 * SIDES[side], -1, 0])) > 0
    v, f = compact(v, f[out[f].all(1)])
    v, f = subdivide(v, f, edge)
    v = smooth(v, f, 60, .5)
    v, f, _ = clip(v, f, rad - np.linalg.norm(v - c, axis=1))
    return largest((v, f))


NIPPLE = (115.0, 1280.8)  # the low bump of the original skin


@once
def nipple_place(side):
    m = R.surf("Mammary region." + side)
    q, _ = hit(m, [NIPPLE[0] * SIDES[side], -200, NIPPLE[1]], [0, 1, 0])
    v, f = on_skin(side, q, 9)
    n = unit(vnormals(v, f).mean(0))
    return q, n * np.sign(n @ np.array([0, -1, 0]))


@once
def areola(side):
    c, n = nipple_place(side)
    v, f = on_skin(side, c, 14)
    r = np.linalg.norm(v - c, axis=1)
    lift = .15 + .55 * (1 - step01(r, 11.5, 14))
    for k in range(11):  # Montgomery's tubercles
        a = 2 * np.pi * k / 11 + .4 * np.sin(k * 5)
        u = unit(np.cross(n, [0, 0, 1]))
        w = np.cross(u, n)
        t = c + (8.6 + 1.5 * np.sin(k * 3)) * (np.cos(a) * u + np.sin(a) * w)
        lift = lift + .55 * np.exp(-(np.linalg.norm(v - t, axis=1) / .95) ** 2)
    vn = unit(smooth(vnormals(v, f), f, 6))
    vn = vn * np.sign((vn @ n))[:, None]
    # Never under the original skin, whose own bump is coarse: a low dome.
    skin_ = R.surf("Mammary region." + side)
    need = np.zeros(len(v))
    for i in range(len(v)):
        h = skin_.b.ray_cast(pc.Vector(v[i] + vn[i] * 6), pc.Vector(-vn[i]), 7.5)
        if h[0] is not None:
            need[i] = 6 - h[3] + .15
    dome = np.exp(-(r / 6.5) ** 2)
    lift = lift + dome * max(0, ((need - lift) / dome)[r < 9].max())
    lift = smooth(np.maximum(lift, need), f, 4)
    top = v + vn * lift[:, None]
    e = np.vstack([top, v - vn * .3])
    k = len(v)
    ed = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, i, cnt = np.unique(np.sort(ed, 1), axis=0, return_inverse=True, return_counts=True)
    rim = ed[cnt[i.ravel()] == 1]
    sidef = np.concatenate([np.stack([rim[:, 1], rim[:, 0], rim[:, 0] + k], 1), np.stack([rim[:, 1], rim[:, 0] + k, rim[:, 1] + k], 1)])
    g = np.vstack([f, f[:, ::-1] + k, sidef])
    return (e, g) if volume(e, g) > 0 else (e, g[:, ::-1])


def nipple(side):
    c, n = nipple_place(side)
    a = areola(side)
    c = Surf(*a).b.ray_cast(pc.Vector(c + n * 12), pc.Vector(-n))[0]
    c = np.array(c)
    u = unit(np.cross(n, [0, 0, 1]))
    w = np.cross(u, n)
    prof = [(0, -.8), (3.7, -.8), (3.4, .7), (2.8, 1.3), (2.55, 2.2), (2.6, 3.0), (2.2, 3.7), (1.3, 4.05), (.5, 3.9), (0, 3.8)]
    p = spline(np.array([(a, b, 0) for a, b in prof[1:-1]]), 26)[:, :2]
    ang = np.linspace(0, 2 * np.pi, 28, endpoint=False)
    rows = []
    for r, h in p:
        k = r * (1 + (.05 * np.sin(5 * ang + h) + .03 * np.sin(9 * ang - 2 * h)) * step01(h, 1, 3))
        rows.append(c + k[:, None] * (np.cos(ang)[:, None] * u + np.sin(ang)[:, None] * w) + h * n)
    v = np.vstack(rows + [c - n * .8, c + n * 3.8])
    m, q = len(p), 28
    j = np.arange(q)
    e = (m - 1) * q
    f = np.vstack([grid_faces(m, q, ring=True), np.stack([np.full(q, m * q), (j + 1) % q, j], 1),
                   np.stack([np.full(q, m * q + 1), e + j, e + (j + 1) % q], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def add_skin():
    reg = "Urogenital region.l"
    P.add("Scrotum", scrotum, reg,
          "Sacca di pelle sottile e rugosa divisa da un setto in due logge, ciascuna con un testicolo e il suo epididimo. Il muscolo "
          "dartos sotto la pelle la raggrinza al freddo e la rilascia al caldo.", source="za", name_it="Scroto", name_la="Scrotum",
          tissue="Skin", region="Pelvi", system="Regioni")
    P.add("Skin of penis", shaft_skin, reg,
          "Pelle sottile, mobile e senza grasso che riveste il corpo del pene. In avanti si ripiega nel prepuzio, dietro continua "
          "con la pelle del pube e dello scroto.", source="za", name_it="Cute del pene", name_la="Cutis penis", group="Penis",
          tissue="Skin", region="Pelvi", system="Regioni")
    P.add("Prepuce of penis", prepuce, reg,
          "Doppia piega di pelle mobile che ricopre il glande e si apre in punta. Il frenulo la fissa alla faccia inferiore del "
          "glande.", source="za", name_it="Prepuzio del pene", name_la="Preputium penis", group="Penis", tissue="Skin",
          region="Pelvi", system="Regioni")
    for s in "lr":
        P.add("Urogenital region", lambda s=s: region_rest(s), "Urogenital region." + s,
              "Parte anteriore del perineo, fra la sinfisi pubica e la linea che unisce le due tuberosità ischiatiche. Contiene la "
              "radice del pene; davanti le sono appesi il pene e lo scroto.", side=s, source="za", name_it="Regione urogenitale",
              name_la="Regio urogenitalis", tissue="Skin", region="Pelvi", replaces=["Urogenital region." + s])
        P.add("Areola", lambda s=s: areola(s), "Mammary region." + s,
              "Disco di pelle pigmentata attorno al capezzolo, largo in media 28 mm nell'uomo. I piccoli rilievi sono i tubercoli "
              "delle ghiandole areolari, che lubrificano la pelle.", side=s, name_it="Areola mammaria", name_la="Areola mammae",
              tissue="Skin", region="Torace", parent="Mammary region." + s, color=[.42, .15, .1])
        P.add("Nipple", lambda s=s: nipple(s), "Mammary region." + s,
              "Piccolo rilievo al centro dell'areola, di solito sul quarto spazio intercostale. Vi sboccano i dotti galattofori, che "
              "nell'uomo restano rudimentali.", side=s, name_it="Capezzolo", name_la="Papilla mammaria", tissue="Skin",
              region="Torace", parent="Mammary region." + s, color=[.35, .11, .08])


# ------------------------------------------------------------------ endocrine glands

def lower_thyroid(v):
    """The lower half stretches down over the first tracheal rings (isthmus
    on rings 2-4) and follows the trachea, which runs backwards."""
    v = np.array(v, float)
    k = 1 - step01(v[:, 2], 1452, 1493)
    dz = -17.0 * k
    # Lateral lobes also gain 2 mm upwards.
    up = 3.0 * step01(np.abs(v[:, 0]), 8, 14) * step01(v[:, 2], 1474, 1489)
    v[:, 1] += dz * -.16 * step01(np.abs(v[:, 0]), 11, 19) - 4.2 * k * (1 - step01(np.abs(v[:, 0]), 11, 19))
    v[:, 0] += np.sign(v[:, 0]) * 2.4 * k * step01(np.abs(v[:, 0]), 5, 11)
    v[:, 2] += dz + up
    return v


@once
def thyroid_surf():
    v, f = subdivide(*R.mesh("Thyroid gland"), 2.2)
    v = lower_thyroid(v)
    v = smooth(smooth(v, f, 3, .5), f, 3, -.52)
    # The source draws a 35 mm spike in the midline: taken off here, the usual
    # short pyramidal lobe is added below.
    k = (np.abs(v[:, 0]) < 4.5) & (v[:, 2] > 1454.5) & (v[:, 1] < -27)
    v[k, 2] = 1454.5 + (v[k, 2] - 1454.5) * .02
    v[k, 1] = np.maximum(v[k, 1], -32.0)
    w = step01(v[:, 2], 1450, 1453) * (np.abs(v[:, 0]) < 8) * (v[:, 1] < -24)
    for _ in range(8):
        v = v + w[:, None] * (smooth(v, f, 1, .5) - v)
    tr = union(R.surf("Trachea"), R.surf("Cricoid cartilage"), R.surf("Thyroid cartilage"))
    for _ in range(3):  # never inside the airway wall
        push = np.zeros_like(v)
        for i, x in enumerate(v):
            q, n, d = tr.near(x)
            sd = d if (x - q) @ n >= 0 else -d
            if sd < .3 and d < 6:
                push[i] = q + n * .3 - x
        v = v + smooth(push, f, 2, .5)
    # The strap muscles and the great vessels leave their mark on the lobes.
    v = clear(v, f, [R.surf(n + e) for n in ("Sternothyroid muscle", "Sternohyoid muscle", "Longus capitis muscle") for e in (".l", ".r")] + [
        R.surf("Right common carotid artery")], .1, 8, 12)
    # The left carotid is broad and close: the edge of the lobe stops before it.
    w = step01(v[:, 0], 13, 16) * (1 - step01(v[:, 2], 1458, 1468))
    v[:, 0] = np.where(v[:, 0] > 14.5, v[:, 0] + w * (14.5 + (v[:, 0] - 14.5) * .35 - v[:, 0]), v[:, 0])
    v = smooth(v, f, 1, .4)
    front = union(R.surf("Cricoid cartilage"), R.surf("Thyroid cartilage"), R.surf("Median cricothyroid ligament"), R.surf("Trachea"))
    z = np.linspace(1449.5, 1468, 14)
    x = 3.4 * step01(z, 1450, 1466)
    y = np.interp(z, [1449.5, 1453, 1456, 1468], [-24.5, -26.8, -29.0, -31.0])
    r = np.interp(z, [1449.5, 1455, 1463, 1468], [3.6, 3.3, 2.4, 1.7])
    for i in range(len(z)):
        h = front.b.ray_cast(pc.Vector((x[i], -70, z[i])), pc.Vector((0, 1, 0)))[0]
        if h is not None:
            y[i] = min(y[i], h[1] - r[i] * .8 - .2)
    y = np.convolve(np.pad(y, 2, mode="edge"), np.ones(5) / 5, "valid")
    lobe = tube(np.stack([x, y, z], 1), r, 14, 1.2, flat=.8, up=[0, 1, 0])
    return Surf(*join((v, f), lobe))


def parathyroid(name):
    v, f = R.mesh(name)
    v, f = subdivide(v, f, 1.0)
    v = smooth(smooth(v, f, 3, .5), f, 3, -.52)
    c = v.mean(0)
    c1 = lower_thyroid(c[None])[0]
    t = thyroid_surf()
    if "Superior" in name:
        c1[2] -= 6
    s = np.sign(c[0])
    q, n = hit(t, [c1[0], 40, c1[2]], [0, -1, 0]) if abs(c1[0]) > 12 else t.near(c1 + [0, 3, 0])[:2]
    q, n = t.near(q + np.array([-1.5 * s, .5, 0]))[:2]
    return (v - c) * [1.25, 1.15, 1.6] + q + n * 1.0, f


def stalk():
    """From the floor of the hypothalamus to the neck of the gland."""
    hy, ad, ne = R.surf("Hypothalamus"), R.surf("Adenohypophysis"), R.surf("Neurohypophysis")
    low = hy.v[hy.v[:, 2] < hy.v[:, 2].min() + 1.0].mean(0)
    b = [s.v[s.v[:, 2] > s.v[:, 2].max() - 1.0].mean(0) for s in (ad, ne)]
    neck = np.mean([x for x in b], 0)
    top = hy.v[(hy.v[:, 2] < low[2] + 7) & (hy.v[:, 2] > low[2] + 5)]
    a = top[np.argsort(np.abs(top[:, 1] - np.median(top[:, 1])))][:40].mean(0)
    a[0] = low[0] = neck[0] = 0
    d = unit(neck - low) if np.linalg.norm(neck - low) > .5 else np.array([0, 0, -1])
    end = np.array([0, neck[1] + .1, neck[2] - 2.2])
    return tube([a, low, (low + neck) / 2, end], [1.75, 1.45, 1.15, 1.05], 14, .7)


def medulla_suprarenal(side):
    s = suprarenal_surf(side)
    lo, hi = s.v.min(0) - 2, s.v.max(0) + 2
    g = Grid(s, lo, hi, 1.1)
    # The medulla lies in the thick middle and fades out in the limbs.
    a, b = 1.5, 6.0
    for _ in range(12):  # about a seventh of the gland
        h = (a + b) / 2
        part = (g.d < -h).sum() / (g.d < 0).sum()
        a, b = (h, b) if part > .15 else (a, h)
    m = isosurface(off(g, -h), lo, hi, .8, 4)
    p = [q for q in pieces(*m) if volume(*q) > 15]
    return join(*[calm(q, 3) for q in p])


def add_endocrine():
    P.add("Thyroid gland", lambda: (thyroid_surf().v, thyroid_surf().f), "Thyroid gland",
          "Ghiandola a farfalla davanti alla trachea: due lobi alti circa 5 cm uniti dall'istmo sul secondo-quarto anello tracheale. "
          "Il piccolo lobo piramidale che sale dall'istmo, qui a sinistra della linea mediana, è una variante frequente. I suoi ormoni regolano il metabolismo, la calcitonina abbassa il calcio nel sangue.", source="za",
          name_it="Ghiandola tiroidea", name_la="Glandula thyreoidea", tissue="Capsule", replaces=["Thyroid gland"])
    for pos, it, la, where in (("Superior", "superiore", "superior", "a metà altezza circa"), ("Inferior", "inferiore", "inferior", "in basso")):
        for s in "lr":
            n = "%s parathyroid gland.%s" % (pos, s)
            P.add("%s parathyroid gland" % pos, lambda n=n: parathyroid(n), n,
                  "Piccola ghiandola ovale, grande come una lenticchia, addossata alla faccia posteriore del lobo tiroideo, %s. "
                  "Produce il paratormone, che alza il calcio nel sangue." % where, side=s, source="za",
                  name_it="Ghiandola paratiroidea " + it, name_la="Glandula parathyreoidea " + la, tissue="Gland", replaces=[n])
    P.add("Infundibular stalk", stalk, "Neurohypophysis",
          "Sottile peduncolo che collega l'ipotalamo all'ipofisi. Contiene le fibre nervose che portano ossitocina e vasopressina alla "
          "neuroipofisi, circondate dai vasi portali ipofisari.", name_it="Peduncolo ipofisario (infundibolo)",
          name_la="Infundibulum hypophysis", group="Hypophysis", tissue="WhiteMatter", region="Testa", system="Organi")
    for s in "lr":
        P.add("Suprarenal gland", lambda s=s: (suprarenal_surf(s).v, suprarenal_surf(s).f), "Suprarenal gland." + s,
              "Ghiandola endocrina appoggiata sul polo superiore del rene.", side=s, source="za", tissue="Gland",
              replaces=["Suprarenal gland." + s])
        P.add("Medulla of suprarenal gland", lambda s=s: medulla_suprarenal(s), "Suprarenal gland." + s,
              "Parte interna del surrene, bruno-rossastra, circondata dalla corticale gialla. Produce adrenalina e noradrenalina e "
              "deriva dalla cresta neurale, come i gangli simpatici.", side=s, name_it="Midollare del surrene",
              name_la="Medulla glandulae suprarenalis", tissue="Marrow", region="Addome", parent="Suprarenal gland." + s)


# ------------------------------------------------------------------ fat and fascia of the kidney

@once
def fat_fields(side):
    k = kidney(side)
    g = suprarenal_surf(side)
    lo = np.minimum(k.s.v.min(0), g.v.min(0)) - [18, 18, 40]
    hi = np.maximum(k.s.v.max(0), g.v.max(0)) + 18
    near = []
    # The wall and the organs around: the fat fills what is left.
    for n, o in R.by.items():
        if o["kind"] != "mesh" or o["collections"][0][:1] not in "148" or n.startswith("Suprarenal"):
            continue
        if n.endswith((".l", ".r")) and not n.endswith("." + side):
            continue
        a = np.frombuffer(R.raw[o["offset"]:o["offset"] + o["vcount"] * 12], "<f4").reshape(-1, 3) * 1000
        if (a.min(0) < hi).all() and (a.max(0) > lo).all() and "fascia" not in n.lower():
            near.append(n)
    s = 2.0
    body = Grid(union(k.s, g), lo, hi, s, 20)
    # Colon, stomach and spleen as parts_digestivo.py places them (run it first).
    d = os.path.join(pc.HERE, "build-data", "raw_digestivo")
    D = Raw(d) if os.path.exists(os.path.join(d, "manifest.json")) else R
    near += [n for n in ("Caecum", "Spleen") if n in D.by and n not in near]
    wall = Grid(union(*[(D if n in D.by else R).surf(n) for n in near]), lo, hi, s, 20)
    return lo, hi, body, wall


def capsule_field(side):
    lo, hi, body, wall = fat_fields(side)
    k = kidney(side)
    low = k.s.v[:, 2].min()
    ur = ureter_line(side)
    ur = ur[(ur[:, 2] > low - 36) & (ur[:, 2] < low + 40)][::4]
    tail = sd_tube(ur, np.interp(ur[:, 2], [low - 36, low - 5, low + 40], [3.5, 8, 11]))

    def f(p):
        t = 8.5 + 4.0 * step01(-p[:, 2], -low - 25, -low + 5) + 2.0 * step01(p[:, 1], 5, 30)
        # Where an organ touches the kidney a thin layer is left.
        full = soft(3.0, blend(8.0, lambda q: body(q) - t, tail), lambda q: 1.2 - wall(q))
        return blend(1.5, full, lambda q: np.maximum(body(q) - 3.6, np.minimum(body(q) - 1.2, 1.2 - wall(q))))(p)
    return lo, hi, body, f


def perirenal_fat(side):
    lo, hi, body, f = capsule_field(side)
    k = kidney(side)
    door = sd_tube([k.gate, k.gate - k.lat * 16, k.gate - k.lat * 40], [9, 9, 10])
    g = soft(1.5, f, lambda p: .7 - body(p), inv(door), inv(off(sd_tube(ureter_line(side)[::3], 2.4), .4)))
    return largest(isosurface(g, lo, hi, 1.55, 4))


def renal_fascia(side):
    lo, hi, _, f = capsule_field(side)
    v, g = largest(isosurface(off(f, .5), lo, hi, 2.1, 5))
    low = kidney(side).s.v[:, 2].min() - 24
    v, g, _ = clip(v, g, v[:, 2] - low)  # open downwards, round the ureter
    return sheet(*largest((v, g)), .7)


def add_capsules():
    for s in "lr":
        P.add("Perirenal fat capsule", lambda s=s: perirenal_fat(s), "Ureter." + s,
              "Cuscinetto di grasso che avvolge il rene e il surrene dentro la fascia renale. Protegge il rene dagli urti e lo "
              "mantiene in sede.", side=s, name_it="Capsula adiposa perirenale", name_la="Capsula adiposa perirenalis",
              tissue="Fat", region="Addome", system="Organi")
        P.add("Renal fascia", lambda s=s: renal_fascia(s), "Ureter." + s,
              "Guaina connettivale a due foglietti, anteriore e posteriore, che racchiude rene, surrene e grasso perirenale. In alto "
              "si chiude sopra il surrene, in basso resta aperta attorno all'uretere.", side=s, name_it="Fascia renale",
              name_la="Fascia renalis", tissue="Tendon", region="Addome", system="Organi")


SECTIONS = [add_kidneys, add_lower_tract, add_testis, add_penis, add_perineum, add_skin, add_endocrine, add_capsules]


if __name__ == "__main__":
    for section in SECTIONS:
        section()
    P.write()

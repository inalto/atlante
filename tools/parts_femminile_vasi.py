"""Vessels, nerves and lymph of the female pelvis and perineum -> build-data/raw_femminile_vasi.

    blender -b --factory-startup --python tools/parts_femminile_vasi.py -- [--only WORD]

What it makes: uterine artery with its helicine, tubal, ovarian and vaginal
branches; vaginal artery; ovarian arteries, veins and plexuses; uterine and
vaginal veins and plexuses; arteries, vein and nerve of the clitoris; artery of
the bulb of the vestibule; labial branches; uterovaginal and ovarian nerve
plexuses; para-uterine and paravaginal nodes, lymph vessels of the uterus.

Method: that of parts_vasi.py, whose tools are used here. Every vessel starts
on the centre line of the existing trunk, follows control points given by the
organs of parts_femminile_interni.py and parts_femminile_perineo.py (run them
first) and is pushed out of what it runs along. Both sides are built, each
against its own neighbours: the right one is drawn in mirrored coordinates.

Facts used: the uterine artery crosses above the ureter about 15-20 mm lateral
to the cervix, climbs the side of the uterus between the layers of the broad
ligament and joins the ovarian artery; the ovarian artery leaves the aorta
below the renal arteries and enters the pelvis in the suspensory ligament; the
left ovarian vein ends in the left renal vein, the right one in the vena cava;
the deep dorsal vein of the clitoris passes under the inferior pubic ligament.
Units mm; +X subject's left, -Y front, +Z up.
"""

import functools
import json
import os
import sys

import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_vasi as V  # noqa: E402
from parts_common import HERE, Parts, Raw, Surf, components, join, mirror, resample, spline, union, unit  # noqa: E402
from parts_vasi import dense, pipe_surf, route, taper, thread, tree  # noqa: E402

P = Parts("femminile_vasi", "parts_femminile_vasi.py")
A = np.array
once = functools.lru_cache(maxsize=None)
UTERUS = ("Fundus of uterus", "Body of uterus", "Isthmus of uterus", "Supravaginal part of cervix", "Vaginal part of cervix")
VAGINA = ("Anterior wall of vagina", "Posterior wall of vagina", "Vaginal fornix")
IVC = "Inferior vena cava (abdominal part)"


# ------------------------------------------------------------------ the two sides

@once
def atlas():
    """Objects of every export but this one, as the packer sees them."""
    root, at = os.path.join(HERE, "build-data"), {}
    for d in ["raw"] + sorted(x for x in os.listdir(root) if x.startswith("raw_") and x != "raw_femminile_vasi"):
        if os.path.exists(os.path.join(root, d, "manifest.json")):
            r = Raw(os.path.join(root, d))
            for o in r.by.values():
                for n in o.get("replaces") or []:
                    at.pop(n, None)
            at.update({n: r for n in r.by})
    return at


def closed_surf(v, f):
    """Surf with the faces outwards. Z-Anatomy vessels are open tubes, whose
    volume seen from the origin says nothing: here it is seen from the middle."""
    s = Surf(v, f)
    c = v[s.f] - v.mean(0)
    if np.einsum("ij,ij->i", c[:, 0], np.cross(c[:, 1], c[:, 2])).sum() < 0:
        s.f = s.f[:, ::-1]
        s.b = BVHTree.FromPolygons(v.tolist(), s.f.tolist())
    return s


class Side:
    """One half of the body seen as if it were the left one."""

    def __init__(self, s):
        self.s, self.x, self.memo = s, 1 if s == "l" else -1, {}

    def name(self, base):
        for n in (base + " (female)." + self.s, base + " (female)", base + "." + self.s, base):
            if n in atlas():
                return n
        raise KeyError(base)

    def mesh(self, base):
        n = self.name(base)
        m = atlas()[n].mesh(n)
        return m if self.x > 0 else mirror(*m)

    def __getitem__(self, base):
        """Surface of an object, or of several as one."""
        if base not in self.memo:
            self.memo[base] = union(*[self[b] for b in base]) if isinstance(base, tuple) else closed_surf(*self.mesh(base))
        return self.memo[base]

    def all(self, *bases):
        return [self[b] for b in bases]

    def line(self, base, i=0):
        """Centre line of a swept Z-Anatomy vessel."""
        c = V.lines(base + "." + self.s if base + "." + self.s in V.R.by else base)[i].copy()
        c[:, 0] *= self.x
        return c

    def on(self, base, p):
        return V.on(self.line(base), A(p, float))

    def limbs(self, base, least=8.0):
        return V.skeleton(*self.mesh(base), least=least)


L, RI = Side("l"), Side("r")


def put(base, S, mesh, like, it, la, desc, parent=None, **kw):
    if P.only and not any(w.lower() in base.lower() for w in P.only):
        return
    m = mesh() if callable(mesh) else mesh
    if S is not None and S.x < 0:
        m = mirror(*m)
    kw.setdefault("region", "Pelvi")
    if like + ".l" in V.R.by:
        like += "." + (S.s if S else "l")
    if parent:
        n = parent + "." + S.s if S else parent
        kw["parent"] = n
    P.add(base, m, like, desc, side=kw.pop("side", S.s if S else None), name_it=it, name_la=la, body="female", **kw)


def nerve(base, S, mesh, it, la, desc, **kw):
    put(base, S, mesh, "Pudendal nerve", it, la, desc, system="Nervi", tissue="Nerve", **kw)


# ------------------------------------------------------------------ helpers

def keep(c, clear, gap=.3, rounds=6):
    """Moves the points of a drawn line out of the surfaces, softly."""
    c = A(c, float)
    for _ in range(rounds):
        for s in clear:
            for i in range(len(c)):
                q, m, d = s.near(c[i, :3])
                out = np.dot(c[i, :3] - q, m) >= 0
                if out and d < c[i, 3] + gap or not out and d < 9:
                    c[i, :3] = q + m * (c[i, 3] + gap)
        c[1:-1, :3] = (c[:-2, :3] + 4 * c[1:-1, :3] + c[2:, :3]) / 6
    return c


def wavy(c, amp, wave, up, seed=0):
    """Tortuous course: swings in the plane of the line and `up`, a little out
    of it, with uneven bends."""
    c = dense(A(c, float), .8)
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1))]
    t = unit(np.gradient(c[:, :3], axis=0))
    u = np.broadcast_to(A(up, float), t.shape)
    u = unit(u - t * np.sum(u * t, 1)[:, None])
    g = np.random.default_rng(seed)
    ph = 2 * np.pi * s / wave + .9 * np.sin(2 * np.pi * s / (wave * 2.7) + g.uniform(0, 6))
    env = np.minimum(1, np.minimum(s, s[-1] - s) / wave)
    c[:, :3] += (amp * env * np.sin(ph))[:, None] * u + (.35 * amp * env * np.cos(ph * .5 + 1))[:, None] * np.cross(t, u)
    return c


def point(c, u):
    """Point of a line at the share u of its length."""
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1))]
    return A([np.interp(u * s[-1], s, c[:, k]) for k in range(c.shape[1])])


def leave(c, u, *pts, r=(.4, .25), back=1.5):
    """Branch of a line: starts inside it and leaves along it."""
    s = np.linalg.norm(np.diff(c[:, :3], axis=0), axis=1).sum()
    p = [point(c, max(0, u - back / s))[:3], point(c, u)[:3], *[A(q, float) for q in pts]]
    d = spline(A(p), max(6, int(np.linalg.norm(np.diff(A(p), axis=0), axis=1).sum() / 1.0)))
    return taper(d, *r)


# The lateral border of the uterus, from the cervix to the horn: points (y, z)
# of its axis; `around` looks at the wall from the side at a given angle.
AXIS = A([(13, 874), (8.5, 879.5), (4.5, 884.5), (0, 889.5), (-6, 893.5), (-12, 896), (-18, 898), (-24, 899.8)], float)


def around(S, t, deg, lift):
    """Point `lift` mm off the uterus at the share t of its axis, `deg` from
    the lateral border (90: the middle of the front, -90: of the back)."""
    c = resample(AXIS, 60)[int(round(np.clip(t, 0, 1) * 59))]
    i = int(round(np.clip(t, 0, 1) * 59))
    d = unit(resample(AXIS, 60)[min(i + 2, 59)] - resample(AXIS, 60)[max(i - 2, 0)])
    n = A([0, -d[1], d[0]])  # towards the lower (vesical) face
    n = n if n[2] < 0 else -n
    a = np.radians(deg)
    w = A([np.cos(a), 0, 0]) + n * np.sin(a)
    o = A([0, *c])
    h = S[UTERUS].b.ray_cast(Vector(o + w * 60), Vector(-w))[0]
    q, m, _ = S[UTERUS].near(A(h))
    return q + m * lift


def skin(S, p):
    """Point of the outer wall of the uterus over p, and its normal: seen from
    outside, since the seams between the parts have walls of their own."""
    ax = np.vstack([[(20, 866)], resample(AXIS, 60), [(-34, 904)]])
    o = A([0, *ax[np.linalg.norm(ax - A(p)[1:], axis=1).argmin()]])
    w = unit(A(p) - o)
    q, m, _, _ = S[UTERUS].b.ray_cast(Vector(o + w * 60), Vector(-w))
    return A(q), unit(A(m) + w * .6)


def wall(S, z, deg, lift):
    """Same for the vagina at the height z (90: front, -90: back)."""
    v = S[VAGINA]
    y = np.interp(z, [805, 815, 825, 835, 845, 855, 865, 875], [-1.2, 2.4, 6.2, 9.8, 13.3, 16.8, 19.4, 20])
    a = np.radians(deg)
    w = A([np.cos(a), -np.sin(a) * .9, np.sin(a) * .35])
    w = unit(w)
    h = v.b.ray_cast(Vector(A([0, y, z]) + w * 50), Vector(-w))[0]
    q, m, _ = v.near(A(h))
    return q + m * lift


# ------------------------------------------------------------------ uterus

@once
def uterine(S):
    """Uterine artery: from the wall of the pelvis over the ureter to the
    cervix, then winding along the border of the uterus to the horn."""
    o = S.on("Anterior division of internal iliac artery", (32.1, 14.9, 930.6))
    clear = S.all("Ureter", "Umbilical artery", "Inferior vesical artery", "Internal iliac vein", "Vesical venous plexus", "Vaginal fornix", "Infundibulum of uterine tube", "Fimbriae of uterine tube")
    up = thread([o, (33.4, 23.4, 913), (33.6, 28.2, 899), (33.4, 27.2, 886)], [1.5, 1.45, 1.4, 1.4], clear + S.all("Inferior gluteal artery", "Internal pudendal artery", "Obturator vein"), gap=.1, step=1.1, pad=7, pull=.1)
    a = route(np.vstack([up[:-1:3, :3], [(33.4, 27.2, 886), (32.4, 23.4, 875.4), (27.6, 21.8, 870.6), (21.8, 18, 872.2), (17.2, 12.5, 876)]]),
              np.linspace(1.5, 1.25, len(up[:-1:3]) + 5), clear=clear + [S[UTERUS]], gap=.3, step=1.5, stiff=.4)
    b = A([[*around(S, t, 0, 2.3), 1.25 - .35 * t] for t in np.linspace(.1, 1, 10)])
    b = wavy(np.vstack([a[-1:], b]), 1.5, 9.5, (0, -.5, .8), 4)
    b = keep(b, [S[UTERUS]] + S.all("Round ligament of uterus", "Proper ovarian ligament"), .15, 3)
    c = np.vstack([a[:-1], b])
    i = len(a) - 1
    for _ in range(12):  # an even bend where the two halves meet
        c[i - 5:i + 8, :3] = (c[i - 6:i + 7, :3] + 2 * c[i - 5:i + 8, :3] + c[i - 4:i + 9, :3]) / 4
    c = keep(c, [S[UTERUS], S["Vaginal fornix"]], .1, 1)
    u = S["Ureter"]
    m = max(S.limbs("Ureter"), key=lambda q: -q[:, 2].min())[:, :3]
    d = np.linalg.norm(a[:, None, :2] - dense(np.c_[m, np.ones(len(m))])[None, :, :2], axis=2).min(1) + 99 * (a[:, 2] > 885)
    k = int(d.argmin())  # where one passes over the other
    print("  %s: uterine artery over the ureter %.1f mm from the cervix (clearance %.1f mm)" % (
        S.s, S[UTERUS].near(a[k, :3])[2], u.near(a[k, :3])[2] - a[k, 3]), flush=True)
    return c, len(a) - 1


@once
def helicine(S):
    """Arcuate arteries around the front and the back of the uterus, with the
    small coiled branches that enter the muscle."""
    c, k = uterine(S)
    b, out = c[k:], []
    g = np.random.default_rng(11 if S.x > 0 else 12)
    for j, t in enumerate(np.linspace(.13, .95, 7)):
        for sg in (1, -1):
            deg = np.linspace(14, 90, 9) * sg  # they meet those of the other side
            p = [around(S, t + .035 * np.sin(i * .9 + j + sg) * min(1, (8 - i) / 3), d, .15) for i, d in enumerate(deg)]
            p = np.vstack([V.on(b, p[0])[None], p])
            q = taper(spline(p, 40), .62, .26)
            for i in range(5, len(q)):
                a, m = skin(S, q[i, :3])
                q[i, :3] = a + m * q[i, 3] * .45
            out.append(q)
            for i in (12, 20, 28):  # helicine twigs, sinking into the wall
                x0 = q[i, :3]
                a, m = skin(S, x0)
                d = unit(np.cross(m, q[i + 1, :3] - q[i - 1, :3])) * (1 if (i // 4 + j) % 2 else -1)
                e = np.cross(m, d)
                s = np.linspace(0, 1, 26)[:, None]
                x = x0 + d * 4.6 * s + e * .8 * np.sin(s * 11) * np.minimum(1, s * 4)
                x = A([(lambda z: z[0] + z[1] * (.28 - .75 * float(w) ** 3))(skin(S, y)) for y, w in zip(x, s[:, 0])])
                out.append(taper(np.vstack([x0, x[1:]]), .3, .2))
    return out


@once
def tube_line(S):
    """Middle line of isthmus and ampulla, from the uterus outwards."""
    a = max(S.limbs("Isthmus of uterine tube"), key=len)
    b = max(S.limbs("Ampulla of uterine tube"), key=len)
    a = a if a[0, 0] < a[-1, 0] else a[::-1]
    b = b if b[0, 1] < b[-1, 1] else b[::-1]
    return dense(np.vstack([a[1:-1], b[1:-1]]), 1.0)


@once
def arcade(S):
    """Line in the mesosalpinx, just under the tube."""
    v = S["Mesosalpinx"].v
    out = []
    for q in tube_line(S)[4:-3:4]:
        d = np.linalg.norm(v - q[:3], axis=1)
        k = (d > q[3] + 1.6) & (d < q[3] + 4.5)
        if k.any():
            out.append(v[k][d[k].argmin()])
    c = resample(spline(V.smooth_line(A(out), 2), 60), 60)
    return keep(np.c_[c, np.full(60, .5)], S.all("Isthmus of uterine tube", "Ampulla of uterine tube"), .3, 3)


@once
def hilum(S):
    """Line along the hilum of the ovary, from its uterine to its tubal end."""
    o = S["Ovary"]
    v = A([p for p in S["Mesovarium"].v if o.near(p)[2] < 1.2])
    v = v[v[:, 2].argsort()]
    c = A([v[i].mean(0) for i in np.array_split(np.arange(len(v)), 9)])
    c = A([(lambda h: h[0] + h[1] * 1.0)(o.near(p)) for p in V.smooth_line(c, 2)])
    return spline(c, 40)


MEET = 14  # index on hilum(): where the two arteries of the ovary meet
HALF = 30  # index on arcade(): the same for the tube


@once
def ovarian_branch(S):
    c, k = uterine(S)
    lig = max(S.limbs("Proper ovarian ligament"), key=len)
    lig = lig if lig[0, 0] < lig[-1, 0] else lig[::-1]
    h = hilum(S)
    mid = [q[:3] + unit(A([.2, -.75, -.45])) * (q[3] + 1.0) for q in lig[6:-3:3]]
    p = np.vstack([c[-1, :3], mid, h[0:MEET + 1:3]])
    a = route(p, np.linspace(.8, .5, len(p)), clear=[S["Proper ovarian ligament"], S["Ovary"]], gap=.1, step=1.2, stiff=.35)
    a = keep(wavy(a, .7, 6.0, (0, .4, 1), 3), [S["Proper ovarian ligament"], S["Ovary"]], .1, 2)
    a = np.vstack([a[:-1], ovarian(S)[0][-1:]])  # joins the ovarian artery
    tw = [into_ovary(S, h[i], j) for j, i in enumerate((4, 10))]
    return [a] + tw


def into_ovary(S, p, seed):
    """Coiled twig from the hilum into the ovary."""
    q, m, _ = S["Ovary"].near(p)
    g = np.random.default_rng(seed)
    d = unit(-m + g.normal(0, .25, 3))
    e = unit(np.cross(d, (0, 0, 1)))
    f = np.cross(d, e)
    s = np.linspace(0, 1, 24)[:, None]
    x = A(p) + d * 6.5 * s + .7 * np.minimum(1, 4 * s) * (e * np.sin(15 * s) + f * (np.cos(15 * s) - 1))
    return taper(x, .36, .2)


def to_tube(S, a, b, seed):
    """Twigs from the arcade to the lower side of the tube."""
    c, out = arcade(S), []
    t = union(*S.all("Isthmus of uterine tube", "Ampulla of uterine tube"))
    g = np.random.default_rng(seed)
    for i in range(a, b, 4):
        q, m, _ = t.near(c[i, :3])
        for w in (-1, 1):
            e = t.near(q + unit(c[i + 1, :3] - c[i - 1, :3]) * g.uniform(1.2, 2.4) * w + g.normal(0, .6, 3))
            out.append(taper(spline(A([c[i, :3], (c[i, :3] + e[0]) / 2 + e[1] * .4, e[0] + e[1] * .15, e[0] - e[1] * .6]), 8), .3, .17))
    return out


@once
def tubal_branch(S):
    c, k = uterine(S)
    a = arcade(S)
    p = np.vstack([c[-1:, :3], (c[-1, :3] + a[2, :3]) / 2 + A([1, 0, -1]), a[2:HALF + 1:4, :3]])
    q = route(p, np.linspace(.65, .42, len(p)), clear=S.all("Round ligament of uterus", "Isthmus of uterine tube", "Proper ovarian ligament"), gap=.1, step=1.2, stiff=.35)
    return [q] + to_tube(S, 6, HALF - 2, 5)


@once
def vaginal_branches(S):
    """From the uterine artery at the cervix down on the vault of the vagina;
    on the middle line they join into the azygos arteries."""
    c, k = uterine(S)
    out = []
    for sg, z1 in ((1, 822), (-1, 818)):
        o = V.on(c, A([18.5, 12.5, 875]))
        p = [o] + [wall(S, z, d * sg, .45) for z, d in ((868, 18), (862, 42), (855, 66))]
        m = [wall(S, z, 88 * sg, .4) for z in np.linspace(847, z1, 6)]
        a = np.vstack([p, m])
        q = keep(taper(spline(a, 60), .75, .3), [S[VAGINA]], .0, 3)
        for i in range(24, 60):  # the azygos artery lies on the middle line
            q[i, 0] = max(q[i, 0] * .4, .0) + .35
        out.append(keep(q, [S[VAGINA]], .0, 1))
        for i, z in ((14, 850), (20, 843)):
            e = [wall(S, z, 40 * sg, .3), wall(S, z - 7, 25 * sg, .28), wall(S, z - 13, 34 * sg, .25)]
            out.append(leave(q, i / 60, *e, r=(.4, .2)))
    return out


@once
def vaginal(S):
    o = S.on("Anterior division of internal iliac artery", (31.9, 16.9, 926.2))
    ua = pipe_surf(uterine(S)[0])
    clear = S.all("Ureter", "Inferior vesical artery", "Vesical venous plexus", "Vaginal fornix", "Inferior hypogastric plexus", "Middle anorectal artery") + [S["Rectum"], ua]
    side = [wall(S, z, -6, 1.3) for z in (856, 848, 840, 832, 824, 817)]
    up = thread([o, (31.0, 27.5, 908), (29.6, 32.2, 892)], [1.15, 1.1, 1.05], clear + S.all("Inferior gluteal artery", "Inferior gluteal veins", "Internal pudendal artery", "Obturator vein", "Infundibulum of uterine tube"), gap=.1, step=1.1, pad=7)
    up = up[:-2:4, :3]
    m = route(np.vstack([up, [(29.6, 32.2, 892), (27.2, 31, 877), (22.5, 26.5, 864)], side]), np.linspace(1.15, .5, len(up) + 9), clear=clear + [S[VAGINA]], gap=.25, step=1.5, stiff=.4)
    out = [m]
    n = len(m)
    for z in (854, 846, 838, 829, 821):
        i = int(np.abs(m[:, 2] - z).argmin())
        for sg in (1, -1):
            e = [wall(S, z - 1.5, 28 * sg, .35), wall(S, z - 3.5, 50 * sg, .3), wall(S, z - 4, 72 * sg, .28), wall(S, z - 5, 86 * sg, .2)]
            out.append(keep(leave(m, i / (n - 1), *e, r=(.5, .22)), [S[VAGINA]], -.05, 2))
    i = int(np.abs(m[:, 2] - 850).argmin())
    b = S["Urinary bladder"].near((19, 1, 851))
    out.append(route([m[i, :3], (20.5, 10, 851), b[0] + b[1] * .4, S["Urinary bladder"].near((14, -6, 848))[0]], [.5, .45, .35, .25],
                     clear=S.all("Ureter", "Urinary bladder", "Inferior vesical artery") + [S[VAGINA]], gap=.1, step=1.2))
    return out


# ------------------------------------------------------------------ ovary

BRIM = 965  # height where the ovarian vessels enter the suspensory ligament


@once
def suspensory(S):
    """Axis of the suspensory ligament from above, without its loose ends."""
    c = max(S.limbs("Suspensory ligament of ovary"), key=len)
    c = c if c[0, 2] > c[-1, 2] else c[::-1]
    return dense(c[2:-1], 1.5)


@once
def ovarian(S):
    """Ovarian artery: aorta, psoas, suspensory ligament, hilum."""
    lig = suspensory(S)
    if S.x > 0:
        g = [S.on("Abdominal aorta", (12, -30, 1084)), (20, -31, 1068)]
    else:  # in front of the vena cava; mirrored, so +x is the right side
        g = [S.on("Abdominal aorta", (0, -30, 1088)), (9, -39, 1078), (20, -33, 1062)]
    back = S.all("Psoas major", "Iliacus muscle", "External iliac artery", "External iliac vein", "Common iliac artery", "Ureter", "Abdominal aorta", IVC, "Psoas minor", "Ileal veins", "Vermiform appendix")
    # On the front and medial face of the ligament, so that it can be seen.
    low = [q[:3] + unit(A([.2, -.95, .2]) if q[2] > 945 else A([-.5, -.75, .1])) * (q[3] + .1) for q in lig[lig[:, 2] < BRIM][::5]]
    low[0] = V.free(low[0], S.all("Ureter", "External iliac vein", "External iliac artery", "Internal iliac artery"), 1.4, 6)
    top = [(29, -21, 1045), (35.5, -24, 1020), (39.5, -24, 997), (38.5, -22, 978)]
    a = thread(g + top + [low[0]], np.linspace(1.0, .85, len(g) + 5), back, gap=.8, stay=[S["Psoas major"]])
    h = hilum(S)
    # Then between the tube and the ovary to the hilum.
    near = S.all("Ureter", "External iliac vein", "Internal iliac vein", "Ovary", "Ampulla of uterine tube", "Infundibulum of uterine tube", "Fimbriae of uterine tube", "Ovarian fimbria", "Vermiform appendix", "Ileum")
    low = [q for q in low if q[2] > 926]
    d = thread([low[-1], (39.5, 0, 924), (38, -4.5, 916), (38.3, -5.5, 908), (40.8, -4.8, 902), h[19]], [.7, .68, .65, .6, .6, .55], near, gap=.1, step=1.1, pull=.35)
    b = np.vstack([a[-1, :3], low[1:-1], d[::3, :3], h[MEET]])
    b = route(b, np.linspace(.85, .5, len(b)), clear=near, gap=.15, step=1.3, stiff=.35)
    b = keep(keep(wavy(b, .7, 8.0, (1, 0, 0), 9), near, .1, 3), S.all("External iliac vein", "External iliac artery"), .35, 3)
    return np.vstack([a[:-1], b]), len(a) - 1


@once
def ovarian_tree(S):
    c, k = ovarian(S)
    h, a = hilum(S), arcade(S)
    out = [c]
    for j, i in enumerate((16, 19, 24, 29)):
        out.append(into_ovary(S, V.on(c, h[i]), 20 + j))
    s = V.on(c, a[-1, :3] + A([0, 0, 4]))
    p = np.vstack([s, a[-3:HALF - 1:-4, :3], a[HALF, :3]])
    q = keep(taper(spline(p, 40), .6, .42), S.all("Ampulla of uterine tube", "Ovary", "Infundibulum of uterine tube"), .1, 3)
    out += [q] + to_tube(S, HALF + 2, 57, 6)
    f = S["Infundibulum of uterine tube"]
    e = [f.near(s + A(d_)) for d_ in ((-3, 2, 0), (-6, 5, -2), (-9, 7, -5))]
    s = V.on(q, a[-2, :3])
    out.append(taper(spline(A([s] + [q_ + w_ * .25 for q_, w_, _ in e] + [e[-1][0] - e[-1][1] * .4]), 18), .42, .22))
    return out


@once
def ovarian_vein(S):
    """From the brim of the pelvis, lateral to the artery, to the left renal
    vein or to the vena cava."""
    c, k = ovarian(S)
    lig = suspensory(S)
    if S.x > 0:
        g = [S.on("Left renal vein", (22, -18, 1108)), (24, -25, 1088), (30, -24, 1064)]
    else:
        g = [S[IVC].near((18, -33, 1086))[0] - A([1.8, -1.8, 0]), (21, -32.5, 1078), (29, -26, 1062)]
    q = lig[np.abs(lig[:, 2] - (BRIM + 2)).argmin()]
    clear = S.all("Psoas major", "Iliacus muscle", "External iliac artery", "External iliac vein", "Common iliac artery", "Ureter", "Abdominal aorta", "Psoas minor", "Ileal veins", "Ileal arteries", "Pancreas", "Duodenum", "Ileal branch of ileocolic artery", IVC) + [pipe_surf(c[:k + 1])]
    return thread(g + [(35, -23, 1045), (40.5, -25, 1020), (44, -24.5, 997), (43, -22, 978), q[:3] + unit(A([.8, -.45, .2])) * (q[3] + .6)],
                  np.linspace(1.55, 1.25, len(g) + 5), clear, gap=.5, stay=[S["Psoas major"]])


@once
def pampiniform(S):
    """Net of veins around the suspensory ligament, then along the hilum."""
    v = ovarian_vein(S)
    c, k = ovarian(S)
    ax = resample(dense(c[k:], 1.0), 30)
    ax[:, :3] = V.smooth_line(ax[:, :3], 5)
    t = unit(np.gradient(ax[:, :3], axis=0))
    u = unit(np.cross(t, A([0, 1, .2])))
    w = np.cross(t, u)
    rad = np.interp(np.linspace(0, 1, 30), [0, .2, .6, 1], [1.7, 2.3, 2.3, 1.9])
    G = np.stack([ax[:, :3] + rad[:, None] * (u * np.cos(q) + w * np.sin(q)) for q in np.linspace(0, 2 * np.pi, 7)], 1)
    net = V.web(G, .58, 5.0, 41 if S.x > 0 else 42, .35, 4)
    clear = S.all("Ovary", "Ampulla of uterine tube", "Ureter", "Infundibulum of uterine tube", "External iliac vein", "Vermiform appendix", "Fimbriae of uterine tube", "Ileum", "Ileal veins", "External iliac artery", "Psoas major") + [pipe_surf(c[k:])]
    out = []
    g = np.random.default_rng(8)
    for i, q in enumerate(net):
        q = keep(keep(q, clear, .1, 3), S.all("External iliac vein"), .35, 3)
        n0 = 0 if i % 3 == 0 else int(len(q) * g.uniform(.12, .4))
        n1 = int(len(q) * g.uniform(.8, 1.0))
        out.append(q[n0:n1])
        if i % 3 == 0:  # the strands gather into the vein
            out.append(np.c_[spline(A([v[-3, :3], v[-1, :3], q[0, :3], q[3, :3]]), 9), np.linspace(1.0, .65, 9)])
    return out


# ------------------------------------------------------------------ veins of uterus and vagina

@once
def uterine_net(S):
    """Veins on both sides of the uterine artery, along the border."""
    out = []
    clear = [S[UTERUS], S["Vaginal fornix"]] + S.all("Round ligament of uterus", "Proper ovarian ligament", "Isthmus of uterine tube") + [pipe_surf(uterine(S)[0][uterine(S)[1]:])]
    for sg in (1, -1):
        G = A([[around(S, t, d * sg, 1.0 + .5 * (d < 30)) for d in (24, 40, 57)] for t in np.linspace(.05, .97, 11)])
        for q in V.web(G, .8, 2.4, 51 + sg, .5):
            q = keep(q, clear, .1, 3)
            e, m = skin(S, q[-1, :3] + unit(q[-1, :3] - q[-4, :3]) * 3)
            out.append(np.vstack([q, [[*((q[-1, :3] + e) / 2 + m * .6), .6], [*(e - m * .6), .4]]]))
    for t in (.2, .45, .7, .93):  # links across the border, outside the artery
        p = [around(S, t, d, h) for d, h in ((40, 1.2), (18, 4.0), (0, 5.3), (-18, 4.0), (-40, 1.2))]
        out.append(np.c_[spline(A(p), 16), np.full(16, .65)])
    return out


@once
def uterine_veins(S):
    """Two veins: one over the ureter with the artery, one under it."""
    a, k = uterine(S)
    iv = "Internal iliac vein"
    ua, va = pipe_surf(a), pipe_surf(vaginal(S)[0])
    clear = S.all("Ureter", "Umbilical artery", "Inferior vesical artery", "Vesical venous plexus", "Vaginal fornix", "Internal iliac artery", "Obturator nerve", "Obturator vein", "Inferior gluteal veins", "Infundibulum of uterine tube", "Fimbriae of uterine tube") + [ua, va, S[UTERUS]]
    b = thread([around(S, .1, 40, 1.2), (20.5, 11, 877), (27, 16, 876.5), (31, 16.5, 888), (30, 15, 905), (28.5, 14.5, 925), S.on(iv, (26.3, 13.3, 942.1))],
               [1.0, 1.1, 1.3, 1.4, 1.4, 1.4, 1.4], clear, gap=.25, step=1.5)
    c = thread([around(S, .14, -45, 1.2), (19, 25.5, 876), (24, 31.5, 874), (27.5, 35, 885), (27.5, 31, 902), (26, 24, 922), S.on(iv, (26.3, 13, 943))],
               [1.0, 1.0, 1.15, 1.3, 1.3, 1.3, 1.3], clear + S.all("Inferior hypogastric plexus", "Middle anorectal artery", "Rectum") + [pipe_surf(b)], gap=.25, step=1.5)
    return [b, c]


@once
def vaginal_net(S):
    """Veins on the side of the vagina, a different net on each side, with
    cross links that lie on the front and back wall."""
    out = []
    g = np.random.default_rng(61 if S.x > 0 else 67)
    clear = [S[VAGINA], pipe_surf(vaginal(S)[0])]
    for sg in (1, -1):
        # Rows of uneven height, columns that wander.
        z = 861 - 42 * np.r_[0, np.cumsum(g.uniform(.45, 1.6, 9))] / 1.0
        z = 861 - 42 * (861 - z) / (861 - z[-1])
        ph = g.uniform(0, 6, 3)
        G = A([[wall(S, h, (d + 7 * np.sin(i * .9 + ph[k])) * sg, 1.0) for k, d in enumerate((14, 31, 51))] for i, h in enumerate(z)])
        for q in V.web(G, .72, g.uniform(2.1, 3.3), int(g.integers(1000)), .8):
            q[:, 3] *= g.uniform(.6, 1.15)
            a, b = (0, len(q)) if g.random() < .5 else (int(len(q) * g.uniform(0, .25)), int(len(q) * g.uniform(.72, 1)))
            out.append(keep(q[a:b], clear, .05, 3))
    for front in (1, 1, 1, -1, -1, 0, 0):
        z0, r, tilt, ph = g.uniform(824, 860), g.uniform(.32, .66), g.uniform(-6, 6), g.uniform(0, 6)
        d = {1: np.arange(24, 100, 7.0), -1: -np.arange(24, 100, 7.0), 0: np.arange(-30, 34, 7.0)}[front]
        u = np.linspace(0, 1, len(d))
        p = [wall(S, z0 + tilt * t + 1.6 * np.sin(5 * t + ph), e, r + .25) for t, e in zip(u, d)]
        out.append(keep(np.c_[spline(A(p), 26), r * (1 - .25 * np.linspace(0, 1, 26))], clear, .05, 2))
    # Continuation upwards into the uterine plexus.
    for sg in (1, -1):
        out.append(keep(np.c_[spline(A([wall(S, 862, 32 * sg, 1.1), wall(S, 869, 26 * sg, 1.2), around(S, .02, 40 * sg, 1.3), around(S, .1, 42 * sg, 1.1)]), 16), np.full(16, .75)], [S[VAGINA], S[UTERUS]], .1, 3))
    return out


@once
def vaginal_veins(S):
    uv = uterine_veins(S)
    clear = S.all("Ureter", "Inferior vesical artery", "Vesical venous plexus", "Vaginal fornix", "Inferior hypogastric plexus", "Middle anorectal artery", "Rectum") + [
        pipe_surf(uterine(S)[0]), pipe_surf(vaginal(S)[0]), pipe_surf(*uv), S[VAGINA]]
    return [thread([wall(S, 852, -32, 1.2), (21, 26.5, 858), (25, 33, 867), (24.5, 34, 885), (24.5, 30, 905), (23.5, 23, 925), S.on("Internal iliac vein", (26, 12, 945))],
                   [.9, 1.0, 1.1, 1.2, 1.2, 1.2, 1.2], clear, gap=.2, step=1.5)]


# ------------------------------------------------------------------ perineum

BONES = ("Hip bone", "Inferior pubic ligament", "Interpubic disc")


@once
def dorsal(S):
    """Dorsal artery of the clitoris: end of the internal pudendal artery,
    along the ramus above the perineal membrane, through it in front of the
    crus, then on the back of the clitoris."""
    body = S["Body of clitoris"]
    lie = [(lambda h: h[0] + h[1] * .75)(body.near(p)) for p in ((3.2, -26, 824), (2.8, -31, 825), (2.4, -36.5, 823), (2.1, -41, 817))]
    g = S["Glans of clitoris"].near((1.8, -43, 811))
    clear = S.all(*BONES, "Crus of clitoris", "Bulb of vestibule", "Body of clitoris", "Ischiocavernosus muscle", "Suspensory ligament of clitoris")
    p = [S.line("Internal pudendal artery")[-1, :3], (27.5, 18.5, 811.5), (18.6, 1.5, 816.6), (12.5, -8, 820.9), (10, -13, 821.2), (7.5, -17.5, 821.4)] + lie + [g[0] + g[1] * .3, g[0] - g[1] * .6]
    return route(p, np.linspace(.8, .4, len(p)), clear=clear, gap=.12, step=1.3, stiff=.35, deep=3)


@once
def deep(S):
    """Deep artery of the clitoris, inside crus and corpus cavernosum."""
    c = max(S.limbs("Corpus cavernosum of clitoris"), key=len)
    c = c if c[0, 0] > c[-1, 0] else c[::-1]
    a = dorsal(S)
    s = V.on(a, A([30, 23, 812.5]))
    p = np.vstack([s, (s + c[3, :3]) / 2 + A([-1.6, .5, .5]), c[3:-1, :3]])
    return [taper(V.smooth_line(spline(p, 60), 2), .6, .3)]


@once
def bulbar(S):
    a = dorsal(S)
    s = V.on(a, A([25.5, 15, 811.5]))
    b = S["Bulb of vestibule"]
    q, m, _ = b.near((15, 6, 805.8))
    p = [s, (21.5, 12.5, 809.5), (17.5, 9, 806), q + m * .3, q - m * 2.2, q - m * 1.6 + A([.8, -6, 2])]
    return [route(p, [.7, .65, .6, .5, .45, .3], clear=S.all("Crus of clitoris", "Posterior wall of vagina"), gap=.1, step=1.2, stiff=.3)]


PV = "Internal pudendal vein"


def pudendal_vein(S):
    """The Z-Anatomy vein without its front end, which in the male reaches the
    dorsal vein of the penis in front of the symphysis."""
    c = S.line(PV)
    return c[np.linalg.norm(c[:, :3] - A([5.8, -19.7, 827.5]), axis=1).argmin():]


def deep_dorsal_vein():
    """In the middle line between the arteries, under the inferior pubic
    ligament, to the front of the vesical plexus."""
    body = L["Body of clitoris"]
    on_ = [(lambda h: h[0] + h[1] * .85)(body.near(p)) for p in ((0, -43, 814), (0, -39, 822), (0, -34, 825), (0, -28, 825))]
    pl = V.free((0, -17.5, 833), L.all("Urinary bladder", "Interpubic disc", "Female external urethral sphincter"), 1.3, 6)
    pl[0] = 0
    vp = L["Vesical venous plexus"].v
    f = vp[(np.abs(vp[:, 0]) < 5) & (vp[:, 1] < 0)]
    f = f[f[:, 1].argmin()] * A([0, 1, 1]) + A([0, .6, .3])
    c = thread(on_ + [(0, -22.5, 826.5), pl, f], [.6, .8, .9, .95, 1.0, 1.05, 1.0], L.all("Hip bone", "Inferior pubic ligament", "Interpubic disc", "Body of clitoris", "Urinary bladder", "Female external urethral sphincter", "Female urethra", "Compressor urethrae"), gap=.1, step=1.0, pad=6)
    c = keep(np.vstack([[[*(L["Glans of clitoris"].near((0, -43.5, 811))[0]), .45]], c]), [body], .05, 2)
    out = [c]
    for x in (1, -1):  # to the internal pudendal veins and to the plexus on both sides
        S = L if x > 0 else RI
        e = pudendal_vein(S)[0, :3]
        s = V.on(c, A([0, -21, 827]))
        out.append(np.c_[spline(A([s, (s + e * A([x, 1, 1])) / 2 + A([0, 0, .5]), e * A([x, 1, 1])]), 8), np.linspace(.75, .8, 8)])
    return out


@once
def perineal_nerve(S):
    c = max(S.limbs("Perineal nerve"), key=len)
    return dense(c if c[0, 1] > c[-1, 1] else c[::-1], 1.0)


@once
def labial_arteries(S):
    """Posterior labial branches: from the perineal artery along the perineal
    nerve, free of the thigh muscles, to the labium majus."""
    pa = max(S.limbs("Perineal artery"), key=len)
    n = perineal_nerve(S)
    go = [q[:3] + A([.9, .4, -3.2]) for q in (n[np.abs(n[:, 1] - y).argmin()] for y in (30, 25, 18, 12, 6))]
    clear = S.all("Gracilis muscle", "Adductor magnus", "Hip bone", "Ischiocavernosus muscle", "Bulbospongiosus muscle", "Superficial transverse perineal muscle", "Perineal nerve", "Adductor brevis", "Semimembranosus muscle", "Crus of clitoris", "Bulb of vestibule")
    s = V.on(pa, A([41.3, 42.5, 817]))
    m = thread([s, (36.5, 36, 810.5)] + go[1:] + [(14, -1, 793)], np.linspace(1.0, .65, 7), clear, gap=.1, step=1.2, pad=6)
    out = [m]
    for u, r, pts in ((.985, (.55, .25), [(11, -9, 788.5), (9.5, -18, 784.5), (8.5, -28, 785), (8, -37, 788)]), (.93, (.5, .22), [(11, 1, 787), (8.5, -6, 782), (8, -14, 780.5)]),
                      (.8, (.45, .22), [(13, 11.5, 791), (9.5, 14, 787), (7, 19, 786)])):
        out.append(leave(m, u, *pts, r=r))
    return out


@once
def labial_nerves(S):
    n = perineal_nerve(S)[:, :3]
    n = np.c_[n, np.full(len(n), .5)]
    s = [int(np.abs(n[:, 1] - y).argmin()) / (len(n) - 1) for y in (6, -9)]
    return [leave(n, s[0], (14.5, 2, 795), (10, -3.5, 787), (8.5, -12, 783.5), (9, -22, 783.5), r=(.5, .25)),
            leave(n, s[0] + .02, (14, 5, 794.5), (10, 8, 788), (7, 14, 785), r=(.42, .22)),
            leave(n, s[1], (12, -14, 791.5), (10, -23, 788.5), (9.5, -33, 789.5), (8.5, -44, 793.5), r=(.48, .25))]


@once
def dorsal_nerve(S):
    """Lateral to the artery, from the end of the pudendal nerve."""
    a = dorsal(S)
    p = max(S.limbs("Pudendal nerve"), key=len)
    p = p if p[0, 2] < p[-1, 2] else p[::-1]
    out = [p[1, :3]]
    t = unit(np.gradient(a[:, :3], axis=0))
    for i in range(6, len(a) - 3, 5):
        u = A([1, 0, .3]) if a[i, 1] < -18 else A([.75, -.35, .6])
        u = unit(u - t[i] * (u @ t[i]))
        out.append(a[i, :3] + u * 1.7)
    g = S["Glans of clitoris"].near((3, -42, 810))
    out += [g[0] + g[1] * .2, g[0] - g[1] * .8]
    clear = S.all(*BONES, "Crus of clitoris", "Bulb of vestibule", "Body of clitoris", "Ischiocavernosus muscle") + [pipe_surf(a)]
    m = route(out, np.linspace(.85, .5, len(out)), clear=clear, gap=.1, step=1.3, stiff=.3, deep=3)
    b = S["Body of clitoris"]
    e = [b.near(q) for q in ((4.5, -34, 820), (5, -36, 816.5))]
    return [m, leave(m, .8, *[q + w * .3 for q, w, _ in e], r=(.42, .22))]


@once
def anterior_labial(S):
    c = max(S.limbs("Ilio-inguinal nerve"), key=len)
    c = c if c[0, 2] > c[-1, 2] else c[::-1]
    p = [c[-2, :3], c[-1, :3], (28, -56.5, 841.5), (20.5, -58.5, 832), (14.5, -59, 821), (10.5, -58, 811), (9, -54, 802.5)]
    m = route(p, np.linspace(.75, .45, 7), clear=S.all("Round ligament of uterus", "Genital branch of genitofemoral nerve", "Superficial external pudendal artery", "External pudendal veins", "Hip bone"), gap=.15, step=1.5, stiff=.35)
    return [m, leave(m, .97, (8.5, -48, 798), (8.3, -40, 795), r=(.42, .22)), leave(m, .8, (11, -62, 812), (8, -63, 806.5), r=(.4, .22)),
            leave(m, .55, (13, -62.5, 826), (6.5, -64.5, 824), r=(.42, .22))]


# ------------------------------------------------------------------ autonomic plexuses

@once
def uterovaginal(S):
    """Nerves from the front of the inferior hypogastric plexus that spread
    unevenly on the cervix, the vault and the side of the vagina, with small
    ganglia at the crossings and thin ends on uterus, vagina and bladder."""
    H = S["Inferior hypogastric plexus"]
    g = np.random.default_rng(71 if S.x > 0 else 78)
    a = [(29, 38, 877), (31, 40.5, 869), (32, 40, 861), (30, 36, 851), (25, 28.5, 841), (21, 23, 835.5)]
    a = [H.near(p)[0] - H.near(p)[1] * .6 for p in a]
    rows = [(None, .13), (872, 0), (864, 0), (856, 0), (847, 0), (838, 0)]
    lie = lambda k, deg, up: around(S, rows[0][1], deg, up) if rows[k][0] is None else wall(S, rows[k][0], deg, up)  # noqa: E731
    # Columns: root, half way, then lying on the organs from behind forwards.
    G = A([[a[k], (a[k] + lie(k, -20, 1.6)) / 2 + A([.8, .6, 0]), lie(k, -20, 1.0), lie(k, -6, .8), lie(k, 9, .8), lie(k, 24, .8)] for k in range(6)])
    clear = S.all("Ureter", "Vaginal fornix", "Middle anorectal artery") + [S["Rectum"], S[VAGINA], S[UTERUS], pipe_surf(vaginal(S)[0]), pipe_surf(uterine(S)[0]), pipe_surf(*vaginal_net(S), sides=5), pipe_surf(*uterine_veins(S)), pipe_surf(*vaginal_veins(S))]
    n = 9
    base = np.sort((np.arange(n) + .5 + g.uniform(-.38, .38, n)) / n) * 5
    amp, ph, wv = g.uniform(.12, .42, n), g.uniform(0, 6, n), g.uniform(3.5, 7.5, n)
    end = g.uniform(3.2, 5.0, n)
    at = lambda i, u: np.clip(base[i] + amp[i] * np.sin(wv[i] * u / 5 + ph[i]) * min(1, 1.2 * u), 0, 5)  # noqa: E731
    P = lambda t, u: V.grid(G, A([u]), A([t]))[0]  # noqa: E731
    out = []
    for i in range(n):
        u = np.linspace(0, end[i], 46)
        q = np.c_[spline(A([P(at(i, x), x) for x in u[::3]]), 46), g.uniform(.3, .52) * np.interp(u / end[i], [0, .6, 1], [1, .8, .42])]
        for x in g.uniform(.25, .7, 2 if g.random() < .5 else 1):  # ganglia
            q[:, 3] += g.uniform(.3, .55) * np.exp(-((u / end[i] - x) * end[i] * 4 / 1.0) ** 2)
        out.append(keep(q, clear, .05, 4))
    for i in range(n - 1):  # links that leave and arrive along the strands
        for _ in range(int(g.integers(1, 4))):
            x0 = g.uniform(.3, 3.0)
            x1 = x0 + g.uniform(.5, 1.3)
            j = i if g.random() < .5 else i + 1
            k = 2 * i + 1 - j
            s = np.linspace(0, 1, 9)
            m = s * s * (3 - 2 * s)
            p = [P(at(j, x0 + (x1 - x0) * t) * (1 - w) + at(k, x0 + (x1 - x0) * t) * w, x0 + (x1 - x0) * t) for t, w in zip(s, m)]
            out.append(keep(np.c_[spline(A(p), 18), np.full(18, g.uniform(.17, .32))], clear, .05, 3))
    # Branches with the uterine artery to the body, and thin ends on the bladder.
    c, k = uterine(S)
    for sg, e in ((1, .92), (-1, .8), (1, .5)):
        s0 = g.uniform(10, 20)
        p = [P(.25, 3.6)] + [around(S, t, s0 * sg + 6 * np.sin(9 * t + s0), 1.0) for t in np.linspace(.2, e, 9)]
        out.append(keep(taper(spline(A(p), 46), .38, .2), [S[UTERUS], pipe_surf(c[k:])], .05, 3))
    B = S["Urinary bladder"]
    for t, p1, p2 in ((2.2, (23, 4, 861), (20, -3, 862)), (3.1, (21, 4, 855), (17, -6, 852))):
        q1, q2 = [(lambda h: h[0] + h[1] * .35)(B.near(p)) for p in (p1, p2)]
        s = P(t, 4.4)
        out.append(keep(taper(spline(A([P(t, 3.6), s, (s + q1) / 2 + A([.8, 0, .5]), q1, (q1 + q2) / 2, q2]), 26), .3, .14), [B, S[VAGINA], S["Ureter"], S["Inferior vesical artery"]], .05, 3))
    return out


@once
def ovarian_plexus(S):
    """Thin nerves that wind along the ovarian artery."""
    c, _ = ovarian(S)
    c = dense(c, 2.0)[:, :3]
    o = {1: (16, -29.6, 1099), -1: (1.0, -29.0, 1095.5)}[S.x]
    t = unit(np.gradient(c, axis=0))
    u = unit(np.cross(t, A([0, 1, 0])))
    w = np.cross(t, u)
    s = np.linspace(0, 1, len(c))
    out = []
    clear = S.all("Ureter", "Ovary", "Ampulla of uterine tube", "Psoas major", "External iliac artery", "External iliac vein", "Abdominal aorta", IVC, "Psoas minor", "Ileal veins", "Vermiform appendix", "Ileum") + [pipe_surf(ovarian_vein(S))]
    for k, turns in enumerate((5.5, -5.0, 4.5)):
        ph = k * 2.1 + 2 * np.pi * turns * s
        q = c + 1.45 * (u * np.cos(ph)[:, None] + w * np.sin(ph)[:, None])
        q = q[3:]
        q = np.vstack([o, (A(o) + q[0]) / 2 + A([.3 * k, -1.0, 0]), q])
        out.append(keep(taper(q, .42, .26), clear, .05, 2))
    return out


# ------------------------------------------------------------------ lymph

@once
def busy(S):
    """What the nodes must keep clear of."""
    return S.all("Ureter", "Inferior vesical artery", "Vesical venous plexus", "Umbilical artery", "Obturator nerve", "Rectum", "Urinary bladder", "Pubococcygeus muscle") + [
        S[UTERUS], S[VAGINA], pipe_surf(uterine(S)[0]), pipe_surf(vaginal(S)[0]), pipe_surf(*uterine_veins(S)), pipe_surf(*vaginal_veins(S)), pipe_surf(*uterine_net(S), sides=5), pipe_surf(*vaginal_net(S), sides=5)]


@once
def parauterine(S):
    return [V.free(p, busy(S), 2.0, 10) for p in ((23.5, 9, 881), (22, 2, 888), (27.5, 11, 884))]


@once
def paravaginal(S):
    return [V.free(p, busy(S), 1.9, 10) for p in ((22, 22, 851), (20.5, 17, 842), (20, 12, 832))]


def chain(cs, sizes, seed):
    g = np.random.default_rng(seed)
    out = [V.bean(c, z, unit(A([.2, .3, 1]) + g.normal(0, .3, 3)), A([-1, 0, 0]) + g.normal(0, .3, 3), int(g.integers(1e6))) for c, z in zip(cs, sizes)]
    return out


def lymph(p, clear, r=.45):
    return V.bead(keep(np.c_[spline(A(p, float), max(8, int(np.linalg.norm(np.diff(A(p, float), axis=0), axis=1).sum() / 2))), np.full(max(8, int(np.linalg.norm(np.diff(A(p, float), axis=0), axis=1).sum() / 2)), r)], clear, .1, 4), r, 6, 6.0)


@once
def uterine_lymph(S):
    """Collectors: cervix to the internal iliac nodes, body to the external
    iliac nodes, fundus along the ovarian vessels to the lumbar nodes."""
    n = parauterine(S)
    clear = busy(S)[:-2] + S.all("Anterior division of internal iliac artery", "Posterior division of internal iliac artery", "Ileum", "Ampulla of uterine tube", "Infundibulum of uterine tube", "Fimbriae of uterine tube")
    I, E = S["Internal iliac nodes"], S["Medial external iliac nodes"]
    out = [lymph([around(S, .08, 30, .8), n[0]], clear), lymph([around(S, .3, 25, .8), n[1], n[0]], clear), lymph([around(S, .3, -30, .8), (20, 8, 889), n[2]], clear),
           lymph([n[0], n[2], (30, 13, 897), (30, 11, 915), (31, 12, 930), I.near((33, 13, 938))[0]], clear),
           lymph([around(S, .6, 25, .5), (25, -10, 886), (32.5, -8, 899), (35, -9, 910), E.near((35.1, -13.3, 916.5))[0]], clear)]
    c, k = ovarian(S)
    a = dense(c, 3.0)[:, :3]
    h = hilum(S)
    clear2 = S.all("Ureter", "Ovary", "Ampulla of uterine tube", "Psoas major", "External iliac artery", "External iliac vein", "Common iliac artery", "Abdominal aorta", IVC, "Ileum", "Vermiform appendix", "Ileal veins", "Infundibulum of uterine tube") + [pipe_surf(c), pipe_surf(ovarian_vein(S))]
    nodes = "Lateral aortic nodes" if S.x > 0 else "Lateral caval nodes"
    for j, off in enumerate((A([-2.2, -.6, 0]), A([-1.2, -2.2, 0]))):
        z = (1067, 1056)[j]
        up = a[(a[:, 2] < z - 6)][::-1][4 + 2 * j::3] + off
        e = S[nodes].near((19.5 if S.x > 0 else 21.5, -25, z))[0]
        lig = [around(S, .97, -30 - 12 * j, .5), A([30, -18, 893]) + off * .7, A([38, -8, 890]) + off * .6 - A([0, 0, j]), h[2] + off * .4 * j + A([-1, -1.5, 0]), h[20] + A([-2.6, -1.5, 0])]
        out.append(lymph([*lig, *up, e], clear2 + [S[UTERUS], S["External iliac vein"]]))
    return out


# ------------------------------------------------------------------ parts

IIA, UA = "Internal iliac artery", "Uterine artery (female)"
ART, VEI, NOD = "Internal pudendal artery", "Internal iliac vein", "Lateral vesical nodes"


def side_parts(S):
    left = S.x > 0
    put("Uterine artery", S, lambda: tree(uterine(S)[0], sides=14, step=.55), ART, "Arteria uterina", "Arteria uterina",
        "Ramo della divisione anteriore dell'arteria iliaca interna. Scende sulla parete della pelvi, si volge medialmente nella base del legamento largo e passa sopra l'uretere a 1,5-2 cm "
        "dal collo dell'utero. Risale poi tortuosa lungo il margine dell'utero fino alla tuba, dove si unisce all'arteria ovarica. L'incrocio con l'uretere è il punto critico nell'isterectomia.",
        parent="Anterior division of internal iliac artery")
    put("Helicine branches of uterine artery", S, lambda: tree(*helicine(S), sides=8, step=1.0), ART, "Rami elicini dell'arteria uterina", "Rami helicini arteriae uterinae",
        "Le arterie arcuate lasciano l'arteria uterina e circondano l'utero nello strato vascolare del miometrio, qui disegnate in superficie, fino a incontrare quelle dell'altro lato. "
        "Ne partono i sottili rami avvolti a spirale che penetrano nella parete e raggiungono l'endometrio.", parent=UA)
    put("Tubal branch of uterine artery", S, lambda: tree(*tubal_branch(S), step=1.0), ART, "Ramo tubarico dell'arteria uterina", "Ramus tubarius arteriae uterinae",
        "Ramo terminale dell'arteria uterina. Dal corno dell'utero segue la tuba nella mesosalpinge, manda rametti alla sua parete e si unisce ai rami tubarici dell'arteria ovarica.", parent=UA)
    put("Ovarian branch of uterine artery", S, lambda: tree(*ovarian_branch(S), step=.6), ART, "Ramo ovarico dell'arteria uterina", "Ramus ovaricus arteriae uterinae",
        "Ramo terminale dell'arteria uterina. Accompagna il legamento proprio dell'ovaio fino all'ilo e nel mesovario si unisce all'arteria ovarica, così che l'ovaio riceve sangue da due fonti.", parent=UA)
    put("Vaginal branches of uterine artery", S, lambda: tree(*vaginal_branches(S), step=.7), ART, "Rami vaginali dell'arteria uterina", "Rami vaginales arteriae uterinae",
        "Scendono dall'arteria uterina, accanto al collo dell'utero, sulla volta e sulle pareti della vagina. Sulla linea mediana, davanti e dietro, si uniscono ai rami dell'arteria vaginale "
        "e formano le arterie azygos della vagina.", parent=UA)
    put("Vaginal artery", S, lambda: tree(*vaginal(S), step=.7), ART, "Arteria vaginale", "Arteria vaginalis",
        "Nasce dalla divisione anteriore dell'arteria iliaca interna, a volte dall'arteria uterina; nella donna spesso sostituisce l'arteria vescicale inferiore. Passa sotto l'uretere, scende lungo il margine "
        "laterale della vagina e dà rami alle sue due pareti e al fondo della vescica.", parent="Anterior division of internal iliac artery")
    put("Ovarian artery", S, lambda: tree(*ovarian_tree(S), sides=10, step=.8), "Left testicular artery", "Arteria ovarica", "Arteria ovarica",
        "Nasce dalla faccia anteriore dell'aorta addominale sotto l'arteria renale e scende davanti al muscolo psoas" + ("" if left else ", dopo aver incrociato la vena cava inferiore") +
        ". Incrocia l'uretere e i vasi iliaci esterni, entra nella pelvi con il legamento sospensore e raggiunge l'ilo dell'ovaio nel mesovario. Dà rami alla tuba e si unisce all'arteria uterina.",
        parent=None, region="Addome")
    w = ("Left", "sinistra", "sinistro", "sinister") if left else ("Right", "destra", "destro", "dexter")
    pre = w[0] + " "
    put(pre + "ovarian vein", S, lambda: tree(ovarian_vein(S), sides=12, step=1.2), VEI, "Vena ovarica " + w[1], "Vena ovarica " + ("sinistra" if left else "dextra"),
        "Raccoglie il plesso pampiniforme dell'ovaio al margine della pelvi, sale davanti al muscolo psoas accanto all'arteria ovarica e sbocca " +
        ("ad angolo retto nella vena renale sinistra." if left else "ad angolo acuto nella vena cava inferiore."), side=None, region="Addome")
    put(pre + "pampiniform plexus", S, lambda: tree(*pampiniform(S), sides=7, step=.9), VEI, "Plesso pampiniforme " + w[2], "Plexus pampiniformis " + w[3],
        "Nella donna è la rete di vene che dall'ilo dell'ovaio attraversa il mesovario e il legamento sospensore attorno all'arteria ovarica. Comunica con il plesso uterino e verso l'alto "
        "si riduce alla vena ovarica.", side=None)
    put("Uterine venous plexus", S, lambda: tree(*uterine_net(S), sides=8, step=.8), VEI, "Plesso venoso uterino", "Plexus venosus uterinus",
        "Rete di vene lungo il margine laterale dell'utero, fra i foglietti del legamento largo e attorno all'arteria uterina. Comunica con i plessi vaginale e ovarico e si scarica nelle vene uterine.", parent="Internal iliac vein")
    put("Uterine veins", S, lambda: tree(*uterine_veins(S), sides=12, step=.9), VEI, "Vene uterine", "Venae uterinae",
        "Raccolgono il plesso venoso uterino a lato del collo dell'utero e attraversano la base del legamento largo, una sopra e una sotto l'uretere. Sboccano nella vena iliaca interna.", parent="Internal iliac vein")
    put("Vaginal venous plexus", S, lambda: tree(*vaginal_net(S), sides=8, step=.8), VEI, "Plesso venoso vaginale", "Plexus venosus vaginalis",
        "Rete di vene ai lati della vagina, continua in alto con il plesso uterino e in avanti con quello vescicale. Si scarica nelle vene vaginali.", parent="Internal iliac vein")
    put("Vaginal veins", S, lambda: tree(*vaginal_veins(S), sides=12, step=.9), VEI, "Vene vaginali", "Venae vaginales",
        "Drenano il plesso venoso vaginale. Salgono accanto al retto, dietro l'uretere, fino alla vena iliaca interna.", parent="Internal iliac vein")
    pu = "Internal pudendal artery"
    put(PV, S, lambda: V.pipe(pudendal_vein(S), 10, 1.4), PV, "Vena pudenda interna", "Vena pudenda interna",
        "Accompagna l'arteria omonima dal perineo alla pelvi, attraverso il canale pudendo e il piccolo e il grande foro ischiatico. Riceve le vene del bulbo del vestibolo, le vene profonde "
        "del clitoride e le vene labiali posteriori, comunica con la vena dorsale profonda del clitoride e sbocca nella vena iliaca interna.", parent="Internal iliac vein", source="za")
    put("Artery of bulb of vestibule", S, lambda: tree(*bulbar(S), step=.9), ART, "Arteria del bulbo del vestibolo", "Arteria bulbi vestibuli",
        "Ramo dell'arteria pudenda interna che attraversa la membrana perineale ed entra nella parte posteriore del bulbo del vestibolo. Irrora il bulbo e la ghiandola vestibolare maggiore.", parent=pu)
    put("Deep artery of clitoris", S, lambda: tree(*deep(S), step=.9), ART, "Arteria profonda del clitoride", "Arteria profunda clitoridis",
        "Ramo terminale dell'arteria pudenda interna. Entra nella radice del clitoride e percorre il corpo cavernoso, di cui riempie il tessuto erettile.", parent=pu)
    put("Dorsal artery of clitoris", S, lambda: tree(dorsal(S), step=.7), ART, "Arteria dorsale del clitoride", "Arteria dorsalis clitoridis",
        "Ramo terminale dell'arteria pudenda interna. Segue il ramo ischiopubico sopra la radice del clitoride, poi il dorso del corpo fra la vena dorsale profonda e il nervo dorsale, fino a glande e prepuzio.", parent=pu)
    put("Posterior labial arteries", S, lambda: tree(*labial_arteries(S), step=1.0), ART, "Arterie labiali posteriori", "Arteriae labiales posteriores",
        "Rami terminali dell'arteria perineale. Corrono in avanti nel perineo superficiale accanto al nervo perineale e irrorano la parte posteriore delle grandi e delle piccole labbra.", parent="Perineal artery (female)")
    nerve("Dorsal nerve of clitoris", S, lambda: tree(*dorsal_nerve(S), step=1.0), "Nervo dorsale del clitoride", "Nervus dorsalis clitoridis",
          "Ramo terminale del nervo pudendo. Segue il ramo ischiopubico, poi il dorso del clitoride lateralmente all'arteria dorsale, e dà la sensibilità a glande, corpo e prepuzio.", parent="Pudendal nerve")
    nerve("Posterior labial nerves", S, lambda: tree(*labial_nerves(S), step=1.0), "Nervi labiali posteriori", "Nervi labiales posteriores",
          "Rami superficiali del nervo perineale. Danno la sensibilità alla parte posteriore del grande labbro e al piccolo labbro.", parent="Perineal nerve (female)")
    nerve("Anterior labial nerves", S, lambda: tree(*anterior_labial(S), step=1.1), "Nervi labiali anteriori", "Nervi labiales anteriores",
          "Rami terminali del nervo ileoinguinale. Dall'anello inguinale superficiale scendono al monte del pube e alla parte anteriore del grande labbro, di cui danno la sensibilità.", parent="Ilio-inguinal nerve")
    nerve("Uterovaginal plexus", S, lambda: tree(*uterovaginal(S), sides=8, step=1.0), "Plesso uterovaginale", "Plexus uterovaginalis",
          "Continuazione anteriore del plesso ipogastrico inferiore nella base del legamento largo, a lato del collo dell'utero e della volta vaginale. "
          "Porta fibre simpatiche, parasimpatiche e sensitive a utero, vagina e tessuto erettile.", parent="Inferior hypogastric plexus")
    nerve("Ovarian plexus", S, lambda: tree(*ovarian_plexus(S), sides=6, step=1.6), "Plesso ovarico", "Plexus ovaricus",
          "Sottile rete nervosa che nasce dai plessi aortico e renale e accompagna l'arteria ovarica fino all'ovaio e alla tuba. Il dolore ovarico può essere avvertito attorno all'ombelico, perché le fibre "
          "sensitive arrivano ai segmenti T10 e T11.", region="Addome")
    put("Para-uterine nodes", S, lambda: join(*chain(parauterine(S), (4.4, 3.8, 4.0), 3)), NOD, "Linfonodi parauterini", "Nodi parauterini",
        "Piccoli linfonodi nel tessuto a lato del collo dell'utero, vicino all'arteria uterina e all'uretere. Ricevono la linfa del collo e la inviano ai linfonodi iliaci interni ed esterni.")
    put("Paravaginal nodes", S, lambda: join(*chain(paravaginal(S), (4.0, 3.7, 3.5), 4), *[lymph([p, q], busy(S)[:-2]) for p, q in zip(paravaginal(S)[1:] + [parauterine(S)[0]], paravaginal(S))]), NOD,
        "Linfonodi paravaginali", "Nodi paravaginales",
        "Piccoli linfonodi incostanti a lato della vagina. Ricevono la linfa della sua parte superiore e media e la inviano ai linfonodi iliaci interni.")
    put("Lymphatic vessels of uterus", S, lambda: join(*uterine_lymph(S)), NOD, "Vasi linfatici dell'utero", "Vasa lymphatica uteri",
        "Seguono tre vie. Dal collo vanno ai linfonodi parauterini e iliaci interni, dal corpo agli iliaci esterni, dal fondo ai linfonodi lombari lungo i vasi ovarici. "
        "Alcuni vasi del fondo seguono il legamento rotondo fino ai linfonodi inguinali superficiali (non mostrati).")


def write_rules():
    """What only fits the male body and is not yet in corpo_maschile.json or in
    the files of the other scripts."""
    rules = [{"object": PV, "why": "L'estremità anteriore raggiunge la vena dorsale profonda del pene: il corpo femminile ha la sua versione", "set": {"body": "male"}}]
    with open(os.path.join(HERE, "data", "curated", "corrections", "corpo_femminile_vasi.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(rules, fh, ensure_ascii=False, indent=1)
        fh.write("\n")


if __name__ == "__main__":
    for S_ in (L, RI):
        side_parts(S_)
    put("Deep dorsal vein of clitoris", None, lambda: tree(*deep_dorsal_vein(), step=.6), "Deep dorsal vein of penis", "Vena dorsale profonda del clitoride", "Vena dorsalis profunda clitoridis",
        "Vena impari sul dorso del clitoride, fra le due arterie dorsali. Passa sotto il legamento pubico inferiore, davanti alla membrana perineale, e raggiunge il plesso venoso vescicale; "
        "comunica con le vene pudende interne.")
    if not P.only:
        write_rules()
    P.write()

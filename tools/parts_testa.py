"""Head: ear, eye, mouth, larynx, face -> build-data/raw_testa (see parts_common.py).

    blender -b --factory-startup --python tools/parts_testa.py -- [--only WORD]

Left parts are modelled and mirrored: skull, eyes, ears and larynx of the
Z-Anatomy model are exact mirror images. Coordinates were read from slices of
the neighbouring structures; sizes come from published measurements.
"""

import json
import os
import sys

import bmesh
import bpy
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import *  # noqa: E402,F403
from parts_common import (Fit, Parts, Surf, blend, both, bp3d, clip, close, compact, components, grid_faces, isosurface,  # noqa: E402
                          join, minus, patch, pieces, register, resample, sd_ball, sd_ellipsoid, sd_surf, sd_tube, sheet,
                          smooth, spline, subdivide, tube, union, unit, vnormals, volume, weld)

P = Parts("testa", "parts_testa.py")
R = P.R
S = R.surf
A = np.array


def want(*names):
    """False when --only leaves every one of `names` out (skips slow set-up)."""
    return not P.only or any(w.lower() in n.lower() for w in P.only for n in names)


# ------------------------------------------------------------------ helpers

def loops(rings, cap=True):
    """Closed surface through closed curves (n x m x 3), flat caps at the ends."""
    g = np.asarray(rings, float)
    n, m = g.shape[:2]
    v, f = g.reshape(-1, 3), grid_faces(n, m, True)
    if cap:
        v = np.vstack([v, g[0].mean(0), g[-1].mean(0)])
        j = np.arange(m)
        e = (n - 1) * m
        f = np.vstack([f, np.stack([np.full(m, n * m), (j + 1) % m, j], 1), np.stack([np.full(m, n * m + 1), e + j, e + (j + 1) % m], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def pipe(rings, wall):
    """Open pipe: `rings` are the outer curves, the inner ones lie `wall` inside."""
    g = np.asarray(rings, float)
    c = g.mean(1, keepdims=True)
    d = g - c
    r = np.linalg.norm(d, axis=2, keepdims=True)
    h = c + d * np.maximum(1 - wall / r, .2)
    q = np.concatenate([g, h[::-1]])
    n, m = q.shape[:2]
    v, f = q.reshape(-1, 3), grid_faces(n, m, True)
    j = np.arange(m)
    e = (n - 1) * m
    f = np.vstack([f, np.stack([e + j, e + (j + 1) % m, (j + 1) % m], 1), np.stack([e + j, (j + 1) % m, j], 1)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


def rings_along(path, radii, n=24, m=20, up=(0, 0, 1), ends=None, flat=1.0):
    """Circles (or ellipses, `flat` = size along `up`) round a smooth path;
    `ends`: normals of the first and last ring, blended into the path."""
    c = spline(path, n)
    k = np.linspace(0, 1, len(path))
    r = np.interp(np.linspace(0, 1, n), k, np.broadcast_to(radii, (len(path),)))
    fl = np.interp(np.linspace(0, 1, n), k, np.broadcast_to(flat, (len(path),)))
    t = unit(np.gradient(c, axis=0))
    if ends is not None:
        w = np.linspace(1, 0, n)[:, None] ** 3
        if ends[0] is not None:
            t = unit(t * (1 - w) + unit(A(ends[0], float)) * w)
        if ends[1] is not None:
            t = unit(t * (1 - w[::-1]) + unit(A(ends[1], float)) * w[::-1])
    a = np.linspace(0, 2 * np.pi, m, endpoint=False)
    x = unit(np.cross(t, A(up, float)))
    y = np.cross(x, t)
    return c[:, None] + r[:, None, None] * (np.cos(a)[None, :, None] * x[:, None] + (np.sin(a) * fl[:, None])[..., None] * y[:, None])


def push(g, surfs, gap, rounds=3, away=True):
    """Moves grid points to at least `gap` outside closed or open surfaces."""
    s = g.shape
    p = g.reshape(-1, 3).copy()
    for _ in range(rounds):
        for u in surfs:
            for i, x in enumerate(p):
                q, n, d = u.near(x)
                h = d if np.dot(x - q, n) >= 0 else -d
                if h < gap:
                    p[i] = q + n * gap if h <= 0 or d < 1e-6 else q + (x - q) / d * gap
        q = p.reshape(s)
        q[1:-1, 1:-1] = .5 * q[1:-1, 1:-1] + .125 * (q[2:, 1:-1] + q[:-2, 1:-1] + q[1:-1, 2:] + q[1:-1, :-2])
        p = q.reshape(-1, 3)
    return p.reshape(s)


def strap(lines, thick, n=28, m=9, off=None, gap=.4, rim=.18):
    """Flat muscle or band. `lines`: cross lines (2+ points each) from one
    attachment to the other; `thick`: one value per line, greatest thickness;
    `off`: surfaces the band must stay `gap` + half its thickness away from."""
    L = np.stack([spline(x, m) if len(x) > 2 else resample(x, m) for x in [A(q, float) for q in lines]])
    g = np.stack([spline(L[:, j], n) for j in range(m)], 1)
    t = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(lines)), np.broadcast_to(thick, (len(lines),)))
    if off:
        g = push(g, off, gap + float(np.max(thick)) / 2)
    u = np.linspace(-1, 1, m)
    h = np.maximum(np.outer(t, np.sqrt(1 - .97 * u ** 2)), rim)
    h[0] = np.maximum(h[0] * .55, rim)
    h[-1] = np.maximum(h[-1] * .55, rim)
    return sheet(g.reshape(-1, 3), grid_faces(n, m), h.ravel())


def near(name, p):
    return S(name).near(A(p, float))[0]


def shell(field, half):
    return lambda p: np.abs(field(p)) - half


def noise(p, size, seed=1):
    """Smooth lumps of about `size` mm, range about -1..1."""
    r = np.random.default_rng(seed)
    out = np.zeros(len(p))
    for _ in range(7):
        d = unit(r.normal(size=3)) * np.pi / size * r.uniform(.8, 1.2)
        out += np.sin(p @ d + r.uniform(0, 6.3))
    return out / 3


def blurred(d, lo, hi, step, rounds=2, cap=2.0):
    """Softens a field sampled on the whole grid of isosurface(lo, hi, step)."""
    n = np.ceil((A(hi, float) - A(lo, float)) / step).astype(int) + 1
    g = np.clip(d, -cap, cap).reshape(n)
    for _ in range(rounds):
        for k in range(3):
            q = np.pad(g, [(1, 1) if i == k else (0, 0) for i in range(3)], mode="edge")
            g = .5 * g + .25 * (np.take(q, np.arange(2, n[k] + 2), k) + np.take(q, np.arange(n[k]), k))
    return g.ravel()


def borders(f):
    """Ordered border loops of an open mesh."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    nxt = {int(a): int(b) for a, b in e[cnt[inv.ravel()] == 1]}
    out = []
    while nxt:
        a, b = nxt.popitem()
        lp = [a]
        while b != a and b in nxt:
            lp.append(b)
            b = nxt.pop(b)
        out.append(lp)
    return sorted(out, key=len, reverse=True)


def zipped(v, f, angle):
    """Closes the cut wall between the front and the back skin: two loops, or
    the two arcs of one loop, joined in the order of `angle`."""
    lp = borders(f)
    if len(lp) >= 2:
        a, b = lp[0], lp[1][::-1]
        a, b = A(a), A(b)
        if np.sum(np.angle(np.exp(1j * np.diff(angle[a])))) < 0:
            a, b, sw = a[::-1], b[::-1], True
        else:
            sw = False
        a, b = np.roll(a, -np.argmin(angle[a])), np.roll(b, -np.argmin(angle[b]))
        a, b = np.r_[a, a[0]], np.r_[b, b[0]]
        ta, tb = np.maximum.accumulate(np.r_[angle[a[:-1]], 9]), np.maximum.accumulate(np.r_[angle[b[:-1]], 9])
    else:
        q = A(lp[0])
        q = np.roll(q, -np.argmin(angle[q]))
        k = int(np.argmax(angle[q]))
        a, b = q[:k + 1], np.r_[q[k:], q[0]][::-1]
        sw = False
        ta, tb = np.maximum.accumulate(angle[a]), np.maximum.accumulate(angle[b])
    i = j = 0
    t = []
    while i < len(a) - 1 or j < len(b) - 1:
        if j == len(b) - 1 or (i < len(a) - 1 and ta[i + 1] <= tb[j + 1]):
            t.append((a[i + 1], a[i], b[j]))
            i += 1
        else:
            t.append((a[i], b[j], b[j + 1]))
            j += 1
    t = A(t)
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]
    return close(v, np.vstack([f, t[:, ::-1] if sw else t]))


BONE = dict(system="Ossa", region="Testa", tissue="Bone")
ORG = dict(system="Organi", region="Testa")
MUS = dict(system="Muscoli", region="Testa", tissue="Muscle")
LIG = dict(system="Legamenti", region="Testa", tissue="Tendon")


# ------------------------------------------------------------------ ear

AX = unit(A([.84, -.52, -.15]))         # cochlear axis, base -> apex
C0 = A([35.2, .8, 1580.6])              # centre of the base, where the nerve enters
E1 = A([39.5, 3.8, 1580.6]) - C0
E1 = unit(E1 - AX * (E1 @ AX))
E2 = np.cross(AX, E1)
E2 = E2 if E2[2] < 0 else -E2           # the basal turn runs down and forward first


def cochlea():
    t = np.linspace(0, 5 * np.pi, 150)
    r = 3.45 * np.exp(-t * .104) + .9 * np.exp(-t * 1.6)
    h = .3 + 3.7 * (t / t[-1]) ** 1.15
    c = C0 + r[:, None] * (np.cos(t)[:, None] * E1 + np.sin(t)[:, None] * E2) + h[:, None] * AX
    rad = np.interp(t, [0, 1, 8, t[-1]], [1.3, 1.22, .92, .68])
    c = np.vstack([A([39.3, 4.0, 1580.4]), c])
    core = sd_tube([C0 + AX * .1, C0 + AX * 4.0], [2.3, .95])
    v, f = isosurface(blend(.12, sd_tube(c, np.r_[1.25, rad]), core), C0 - 7, C0 + 8, .24)
    return v, f


VEST = blend(.8, sd_ellipsoid((39.45, 5.0, 1581.7), (1.55, 2.5, 2.7), ((1, 0, .1), (0, 1, .1), (-.1, -.1, 1))),
             sd_ball((39.3, 3.9, 1580.6), 1.35))


def arc(c, x, y, r, a0, a1, n=26):
    a = np.radians(np.linspace(a0, a1, n))
    return A(c, float) + r * (np.cos(a)[:, None] * unit(A(x, float)) + np.sin(a)[:, None] * unit(A(y, float)))


CRUS = A([[38.9, 6.4, 1582.8], [38.4, 7.1, 1584.2], [38.1, 7.5, 1585.6]])


def canals():
    d = A([.707, -.707, 0])
    top = CRUS[-1]
    c = top + d * 2.75 + [0, 0, .5]
    ant = np.vstack([CRUS, arc(c, d, (0, 0, 1), 2.8, 165, -38), [[40.4, 4.6, 1583.2]]])
    d2 = A([.707, .707, 0])
    c = top + d2 * 2.7 + [0, 0, -2.3]
    post = np.vstack([arc(c, d2, (0, 0, 1), 3.0, 150, -118), [[39.2, 7.3, 1580.1], [39.3, 6.2, 1580.6]]])
    tilt = unit(A([0, -.87, .5]))
    c = A([41.4, 7.7, 1583.0])
    lat = np.vstack([[[39.7, 5.0, 1583.3]], arc(c, tilt, (1, 0, 0), 2.5, -12, 205), [[39.4, 6.9, 1582.6]]])
    return ant, post, lat


def canal(k):
    p = canals()[k]
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    end = {0: s[-1] - 1.5, 1: s[-1] - 1.5, 2: 1.6}[k]
    r = .62 + .55 * np.exp(-((s - end) / .95) ** 2)
    return tube(p, r, 12, .35)


BL = dict(group="Bony labyrinth", **BONE)
P.add("Cochlea", cochlea, "Temporal bone.l",
      "Canale osseo avvolto a chiocciola per circa due giri e mezzo attorno al modiolo, nella rocca petrosa davanti al vestibolo. "
      "Contiene il dotto cocleare con l'organo del Corti, che trasforma le vibrazioni sonore in segnali per il nervo cocleare.",
      both_sides=True, name_it="Coclea", name_la="Cochlea", **BL)
P.add("Vestibule of bony labyrinth", lambda: isosurface(VEST, (36, 0, 1576), (43, 10, 1587), .2), "Temporal bone.l",
      "Camera ovoidale al centro del labirinto osseo, fra la coclea e i canali semicircolari. Accoglie utricolo e sacculo; "
      "la finestra ovale, chiusa dalla base della staffa, la separa dalla cavità timpanica.",
      both_sides=True, name_it="Vestibolo del labirinto osseo", name_la="Vestibulum", **BL)
for k, (en, it, la, tx) in enumerate((
        ("Anterior semicircular canal", "Canale semicircolare anteriore", "Canalis semicircularis anterior",
         "Canale osseo ad arco, verticale e perpendicolare all'asse della rocca petrosa. Contiene il dotto semicircolare che rileva "
         "soprattutto la flessione e l'estensione del capo; si unisce al canale posteriore nella branca comune."),
        ("Posterior semicircular canal", "Canale semicircolare posteriore", "Canalis semicircularis posterior",
         "Canale osseo ad arco, verticale e quasi parallelo alla faccia posteriore della rocca petrosa. Contiene il dotto semicircolare "
         "che rileva soprattutto l'inclinazione laterale del capo."),
        ("Lateral semicircular canal", "Canale semicircolare laterale", "Canalis semicircularis lateralis",
         "Il più corto dei tre canali semicircolari, inclinato di circa 30 gradi sul piano orizzontale. Sporge nella parete mediale "
         "della cavità timpanica e rileva la rotazione del capo attorno all'asse verticale."))):
    P.add(en, lambda k=k: canal(k), "Temporal bone.l", tx, both_sides=True, name_it=it, name_la=la, **BL)



def cochlear_duct():
    """Triangular in life, a slim tube here, along the outer wall of the canal."""
    t = np.linspace(.35, 4.93 * np.pi, 150)
    r = 3.45 * np.exp(-t * .104) + .9 * np.exp(-t * 1.6)
    h = .3 + 3.7 * (t / (5 * np.pi)) ** 1.15
    rad = np.interp(t, [0, 1, 8, 5 * np.pi], [1.3, 1.22, .92, .68])
    r, h = r + .42 * rad, h + .22 * rad
    c = C0 + r[:, None] * (np.cos(t)[:, None] * E1 + np.sin(t)[:, None] * E2) + h[:, None] * AX
    k = np.clip(np.minimum(np.linspace(0, 1, 150), np.linspace(1, 0, 150)) * 14, .45, 1)
    return tube(c, .38 * rad * k, 10, .25)


UTR, SAC = A([39.45, 5.55, 1582.55]), A([39.45, 3.7, 1580.75])


def utricle_saccule(k):
    if k:
        # The saccule with the thin canal to the cochlear duct (ductus reuniens).
        f = blend(.25, sd_ellipsoid(SAC, (.75, .95, 1.05)), sd_tube([SAC, (39.3, 3.6, 1579.6)], [.35, .2]))
    else:
        f = blend(.3, sd_ellipsoid(UTR, (.8, 1.5, 1.0), ((1, 0, .1), (0, .94, .34), (-.1, -.34, .94))),
                  sd_tube([UTR + [0, -1.2, -.4], SAC + [0, .5, .7]], [.18, .16]))
    c = SAC if k else UTR
    return isosurface(f, c - 3.2, c + 3.2, .13)


def semicircular_duct():
    """The three ducts, each a quarter as wide as its canal but for the ampulla."""
    out = []
    for k, p in enumerate(canals()):
        s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
        end = {0: s[-1] - 1.5, 1: s[-1] - 1.5, 2: 1.6}[k]
        r = .24 + .5 * np.exp(-((s - end) / .8) ** 2)
        a = UTR + [0, .9, .1]
        b = UTR + ([.2, -1.0, .15] if k == 0 else [0, .8, -.8])
        if k == 1:
            a = b                       # its upper end opens in the common crus
            out.append(tube(np.vstack([CRUS[1:], p, [b]]), np.r_[.24, .24, r, .24], 10, .25))
            continue
        if k == 2:
            a, b = UTR + [.2, -.6, .4], UTR + [0, 1.0, 0]
        out.append(tube(np.vstack([[a], p, [b]]), np.r_[.24, r, .24], 10, .25))
    return join(*out)


ML = dict(group="Membranous labyrinth", system="Organi", region="Testa", tissue="Serosa")
P.add("Cochlear duct", cochlear_duct, "Tympanic membrane.l",
      "Tubicino a fondo cieco pieno di endolinfa, avvolto dentro la coclea fra la rampa vestibolare e quella timpanica. Sul suo pavimento "
      "sta l'organo del Corti, con le cellule ciliate dell'udito.",
      both_sides=True, name_it="Dotto cocleare", name_la="Ductus cochlearis", **ML)
P.add("Utricle", lambda: utricle_saccule(0), "Tympanic membrane.l",
      "Sacchetto allungato nella parte posteriore e superiore del vestibolo, nel quale si aprono i tre dotti semicircolari. La sua macula "
      "rileva l'inclinazione del capo e le accelerazioni orizzontali.",
      both_sides=True, name_it="Utricolo", name_la="Utriculus", **ML)
P.add("Saccule", lambda: utricle_saccule(1), "Tympanic membrane.l",
      "Sacchetto rotondeggiante nella parte anteriore e inferiore del vestibolo, collegato all'utricolo e al dotto cocleare. La sua macula "
      "rileva soprattutto le accelerazioni verticali.",
      both_sides=True, name_it="Sacculo", name_la="Sacculus", **ML)
P.add("Semicircular ducts", semicircular_duct, "Tympanic membrane.l",
      "Tre sottili tubi pieni di endolinfa dentro i canali semicircolari ossei, molto più stretti di questi. Ognuno ha una dilatazione, "
      "l'ampolla, con la cresta che rileva le rotazioni del capo; tutti si aprono nell'utricolo.",
      both_sides=True, name_it="Dotti semicircolari", name_la="Ductus semicirculares", **ML)

TM = A([47.8, 4.0, 1577.9])
TN = unit(A([.88, -.1, -.47]))


def meatus():
    r = rings_along([TM + TN * .1, (51.5, 4.3, 1576.0), (56.5, 5.2, 1574.8), (62, 4.6, 1574.6), (68.4, 3.6, 1573.4)],
                    [5.0, 4.4, 3.9, 4.2, 5.2], 26, 24, ends=(TN, None), flat=[1.0, 1.1, 1.2, 1.15, 1.0])
    return pipe(r, .7)


P.add("External acoustic meatus", meatus, "Tympanic membrane.l",
      "Condotto lungo circa 25 mm, leggermente curvo a S, che porta il suono dalla conca del padiglione alla membrana del timpano. "
      "Il terzo laterale ha parete cartilaginea con peli e ghiandole del cerume; i due terzi mediali sono scavati nell'osso temporale.",
      both_sides=True, name_it="Meato acustico esterno", name_la="Meatus acusticus externus", **dict(ORG, tissue="Skin"))


def cavity():
    f = blend(1.5, sd_ellipsoid((45.0, 4.0, 1577.8), (3.9, 5.6, 5.8), ((.88, -.1, -.47), (.1, 1, 0), (.47, 0, .88))),
              sd_ellipsoid((46.6, 6.4, 1585.0), (3.7, 6.0, 4.4)))
    v, f = isosurface(f, (39, -6, 1569), (56, 15, 1592), .6)
    v, f = subdivide(v, f, .7)
    # Open towards the membrane, at the two windows, the tube and the antrum.
    s = np.minimum(.1 - (v - TM) @ TN, 48.6 - v[:, 0])
    for c, r in (((41.0, 5.0, 1581.0), 1.7), ((42.6, 8.4, 1577.6), .9), ((44.0, -1.9, 1580.2), 2.0), ((46.8, 12.4, 1586), 2.2)):
        s = np.minimum(s, np.linalg.norm(v - A(c), axis=1) - r)
    v, f, _ = clip(v, f, s)
    return sheet(*pieces(v, f)[0], .5)


P.add("Tympanic cavity", cavity, "Tympanic membrane.l",
      "Cavità piena d'aria fra la membrana del timpano e l'orecchio interno, attraversata dalla catena degli ossicini. Comunica in "
      "avanti con la tuba uditiva e indietro con l'antro mastoideo; qui è mostrato il suo rivestimento, aperto sul lato del timpano.",
      both_sides=True, name_it="Cavità timpanica", name_la="Cavitas tympani", **dict(ORG, tissue="Mucosa"))


def eustachian():
    """The original cartilage, its lateral end led in front of the carotid canal."""
    v, f = R.mesh("Auditory tube.l")
    v = v.copy()
    v[:, 1] += np.interp(v[:, 0], [17, 18.6, 21.3, 24.2, 27.2, 29.6], [0, -.4, -1.4, -3.2, -5.2, -6.7])
    v[:, 2] += np.interp(v[:, 0], [22, 30], [0, -.7])
    return v, f


P.add("Auditory tube", eustachian, "Auditory tube.l",
      "Condotto lungo circa 35 mm che unisce la parete laterale della rinofaringe alla cavità timpanica. Questa è la parte "
      "cartilaginea, circa due terzi del totale: si apre quando si deglutisce e porta nell'orecchio medio la stessa pressione dell'esterno.",
      both_sides=True, source="za", name_it="Tuba uditiva", name_la="Tuba auditiva", replaces=["Auditory tube.l"],
      **dict(ORG, tissue="Cartilage"))
P.add("Bony part of auditory tube",
      lambda: pipe(rings_along([(28.6, -5.8, 1580.7), (33, -6.0, 1580.4), (38.5, -5.2, 1580.1), (43.4, -1.9, 1580.2)],
                               [2.0, 1.75, 1.9, 2.3], 20, 16), .4), "Tympanic membrane.l",
      "Terzo laterale della tuba uditiva, lungo circa 12 mm, scavato nell'osso temporale. Si apre nella parete anteriore della cavità "
      "timpanica e continua medialmente nella parte cartilaginea.",
      both_sides=True, name_it="Parte ossea della tuba uditiva", name_la="Pars ossea tubae auditivae", **dict(ORG, tissue="Bone"))


def tensor_tympani():
    h = near("Malleus.l", (47.0, 3.2, 1580.8))
    p = A([(25.5, -6.6, 1583.0), (29, -6.9, 1583.4), (34, -6.6, 1583.3), (39, -5.0, 1583.2), (41.6, -2.6, 1582.8), (42.6, -.3, 1582.4),
           (43.4, 1.1, 1582.0), (45.2, 2.2, 1581.4), tuple(h)])
    return tube(p, [.35, .95, 1.15, 1.0, .6, .32, .28, .25, .3], 12, .5)


P.add("Tensor tympani", tensor_tympani, "Malleus.l",
      "Muscolo fusiforme nel semicanale osseo posto sopra la tuba uditiva. Il tendine piega ad angolo retto attorno al processo "
      "cocleariforme e si fissa al manico del martello; contraendosi tende la membrana del timpano.",
      both_sides=True, name_it="Tensore del timpano", name_la="Musculus tensor tympani", **MUS)


def stapedius():
    h = near("Stapes.l", (44.0, 6.2, 1580.3))
    return tube([(42.6, 12.2, 1579.8), (42.9, 11, 1580.0), (43.3, 9.6, 1580.2), (43.6, 8.4, 1580.3), (43.8, 7.4, 1580.3), tuple(h)],
                [.35, .85, .8, .45, .2, .22], 12, .3)


P.add("Stapedius muscle", stapedius, "Stapes.l",
      "Il più piccolo muscolo scheletrico del corpo, contenuto nell'eminenza piramidale della parete posteriore della cavità timpanica. "
      "Il suo tendine raggiunge il collo della staffa e ne limita le oscillazioni in presenza di suoni forti.",
      both_sides=True, name_it="Stapedio", name_la="Musculus stapedius", **MUS)


def mastoid():
    """Antrum and random air cells that keep 1.3 mm of bone around them."""
    rng = np.random.default_rng(7)
    bone = S("Temporal bone.l")
    cells = [(A([47.5, 13.0, 1586.0]), 2.4), (A([49.8, 15.0, 1583.6]), 2.4), (A([52.2, 16.2, 1580.2]), 2.2),
             (A([53.8, 17.6, 1576.6]), 2.1), (A([54.6, 18.6, 1573.0]), 1.9)]

    from mathutils import Vector

    def deep(c):
        """Least distance to the outer surface, met coming from outside: the
        process is hollow in this model, so its inner walls do not count."""
        out = 99.0
        for u, far in (((1, 0, 0), 40), ((0, 1, 0), 40), ((0, 0, -1), 40), ((.7, .7, 0), 40), ((.7, 0, -.7), 40), ((0, .7, -.7), 40),
                       ((.7, -.7, 0), 40), ((-1, 0, 0), 14), ((-.7, .7, 0), 12), ((-.7, 0, -.7), 12)):
            if u[0] < 0 and c[1] < 17 and c[2] > 1568:
                continue
            u = unit(A(u, float))
            h = bone.b.ray_cast(Vector(c + u * far), Vector(-u))
            if h[0] is None or h[3] > far:
                return -1
            out = min(out, far - h[3])
        return min(out, np.linalg.norm(c[[1, 2]] - [4.8, 1575]) - 5)   # clear of the ear canal

    tries = 0
    while len(cells) < 62 and tries < 20000:
        tries += 1
        q, s = cells[rng.integers(2, len(cells))]
        r = rng.uniform(.9, 2.5) if q[2] > 1562 else rng.uniform(.8, 1.7)
        c = q + unit(rng.normal(size=3) + [.05, .1, -.35]) * (r + s - .3)
        if c[2] > 1586 or c[0] - r < 43.5 or c[1] < 12 or min(np.linalg.norm(c - q) - r - s for q, s in cells) < -.35:
            continue
        if deep(c) > r + 1.1:  # bone all round
            cells.append((c, r))
    print("  mastoid cells:", len(cells), "tries", tries)
    c, r = A([q for q, _ in cells]), A([s for _, s in cells])

    def f(p):
        d = np.full(len(p), 9.0)
        for q, s in zip(c, r):
            e = np.linalg.norm(p - q, axis=1) - s
            h = np.clip(.5 + .5 * (e - d) / .5, 0, 1)
            d = e + (d - e) * h - .5 * h * (1 - h)
        return d
    return pieces(*isosurface(f, c.min(0) - 4, c.max(0) + 4, .5))[0]


P.add("Mastoid cells", mastoid, "Temporal bone.l",
      "Antro mastoideo e cellule mastoidee: piccole cavità piene d'aria, comunicanti fra loro, nel processo mastoideo dell'osso "
      "temporale. L'antro le collega alla cavità timpanica; numero e grandezza variano molto da persona a persona.",
      both_sides=True, name_it="Antro e cellule mastoidee", name_la="Antrum mastoideum et cellulae mastoideae", **BONE)

AUR = ["Helix", "Antihelix", "Tragus", "Antitragus", "Cavity of concha", "Cymba conchae", "Concha of auricle", "Crura of antihelix",
       "Scapha", "Triangular fossa", "Intertragic incisure", "Anterior notch of auricle", "Apex of auricle", "Auricular tubercle"]

# ------------------------------------------------------------------ eye

EC = A([30.55, -64.04, 1590.69])        # centre of the sclera (sphere fit)
EA = unit(A([.055, -.997, .055]))       # optical axis, forwards (centres of iris and lens)
EX = unit(np.cross(A([0, 0, 1.0]), EA))
EX = EX if EX[0] > 0 else -EX           # lateral
EZ = unit(np.cross(EX, EA))
EZ = EZ if EZ[2] > 0 else -EZ           # up
NERVE = unit(A([-3.2, 12.7, 3.4]))      # where the optic nerve leaves the eye


def eye(r, f, a):
    """Point at distance r from the optical axis, f in front of the centre."""
    r, f, a = np.broadcast_arrays(np.asarray(r, float), np.asarray(f, float), np.asarray(a, float))
    return EC + (r * np.cos(a))[..., None] * EX + (r * np.sin(a))[..., None] * EZ + f[..., None] * EA


def turned(prof, n):
    """Open surface of revolution round the optical axis; prof: (r, f) rows."""
    p = A(prof, float)
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    g = eye(p[:, 0][:, None], p[:, 1][:, None], a[None, :])
    v, f = weld(g.reshape(-1, 3), grid_faces(len(p), n, True))
    return compact(v, f)


def sphere_cup(r, a0, a1, n, k):
    a = np.radians(np.linspace(a0, a1, k))
    return turned(np.stack([r * np.sin(a), r * np.cos(a)], 1), n)


LIMB = np.degrees(np.arcsin(6.1 / 13.18))      # the cornea is 12.2 mm wide
BULB = dict(group="Eyeball", **ORG)


def pierced(v, f, r):
    """Round opening of radius r for the optic nerve."""
    d = v - EC
    s = np.linalg.norm(d - np.outer(d @ NERVE, NERVE), axis=1) - r
    return clip(v, f, np.where(d @ NERVE > 0, s, 5.0))[:2]


def sclera():
    v, f = pierced(*sphere_cup(12.78, LIMB, 180, 80, 56), 1.3)
    a = np.degrees(np.arccos(np.clip(unit(v - EC) @ EA, -1, 1)))
    return sheet(v, f, np.interp(a, [LIMB, 60, 100, 180], [.75, .6, .6, .85]))


def cornea():
    a = np.radians(np.linspace(47.4, 0, 14))
    k = 7.95
    top = np.sqrt(13.0 ** 2 - 6.1 ** 2) - k * np.cos(a[0])
    v, f = turned(np.stack([k * np.sin(a) * 6.05 / (k * np.sin(a[0])), top + k * np.cos(a)], 1), 72)
    r = np.linalg.norm(np.cross(v - EC, EA), axis=1)
    return sheet(v, f, .58 + .2 * (r / 6) ** 2)


P.add("Sclera", sclera, "Sclera.l",
      "Tonaca fibrosa bianca e resistente che riveste i cinque sesti posteriori del bulbo oculare e continua in avanti nella cornea. "
      "Mantiene la forma dell'occhio, dà inserzione ai muscoli estrinseci ed è attraversata dietro dal nervo ottico.",
      both_sides=True, name_it="Sclera", name_la="Sclera", replaces=["Sclera.l"], **BULB)
P.add("Cornea", cornea, "Cornea.l",
      "Parte anteriore trasparente della tonaca fibrosa dell'occhio, larga circa 12 mm e priva di vasi. È la superficie che devia "
      "di più i raggi luminosi verso la retina.",
      both_sides=True, name_it="Cornea", name_la="Cornea", replaces=["Cornea.l"], **BULB)


def front_chamber():
    v, f = R.mesh("Anterior chamber of eyeball.l")
    d = v - EC
    h = (d @ EA)[:, None] * EA
    return EC + h * .995 + EA * .45 + (d - h) * .87, f


P.add("Anterior chamber of eyeball", front_chamber, "Anterior chamber of eyeball.l",
      "Spazio fra cornea e iride, pieno di umore acqueo. Comunica con la camera posteriore attraverso la pupilla; il liquido viene "
      "riassorbito nell'angolo irido-corneale.",
      both_sides=True, source="za", name_it="Camera anteriore del bulbo oculare", name_la="Camera anterior bulbi oculi",
      replaces=["Anterior chamber of eyeball.l"], **BULB)


def back_chamber():
    """Ring between the back of the iris, the lens and the ciliary processes."""
    q = [(3.25, 9.27), (4.0, 9.1), (4.5, 9.0), (5.0, 8.78), (5.4, 8.36), (5.75, 8.12), (6.12, 7.98), (6.12, 7.72), (5.75, 7.55), (5.58, 7.72),
         (5.42, 8.02), (5.1, 8.42), (4.6, 8.74), (4.0, 9.05), (3.25, 9.23)]
    a = np.linspace(0, 2 * np.pi, 96, endpoint=False)
    g = np.stack([eye(x, y, a) for x, y in q + q[:1]])
    v, f = weld(g.reshape(-1, 3), grid_faces(len(g), 96, True))
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


P.add("Posterior chamber of eyeball", back_chamber, "Anterior chamber of eyeball.l",
      "Stretto spazio ad anello fra l'iride, davanti, e il cristallino con la zonula ciliare, dietro. Vi si versa l'umore acqueo prodotto "
      "dai processi ciliari, che passa poi nella camera anteriore attraverso la pupilla.",
      both_sides=True, name_it="Camera posteriore del bulbo oculare", name_la="Camera posterior bulbi oculi", **BULB)


def choroid():
    a = np.linspace(51, 180, 44)
    r = np.interp(a, [51, 180], [12.0, 12.0])
    q = np.radians(a)
    v, f = pierced(*turned(np.stack([r * np.sin(q), r * np.cos(q)], 1), 72), 1.0)
    return sheet(v, f, .3)


P.add("Choroid", choroid, "Posterior segment of eyeball.l",
      "Tonaca vascolare bruna posta fra sclera e retina, dall'uscita del nervo ottico fino all'ora serrata. I suoi vasi nutrono gli "
      "strati esterni della retina e il pigmento assorbe la luce in eccesso.",
      both_sides=True, name_it="Coroide", name_la="Choroidea", replaces=["Posterior segment of eyeball.l"], **dict(BULB, tissue="Mucosa"))


def ciliary():
    """Ring with a triangular section; its inner face carries 70 processes."""
    n = 70 * 6
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    w = .5 + .5 * np.cos(a * 70)
    big = .5 + .5 * np.cos(a * 35)
    # (r, f) and depth of the valleys between the processes.
    out = [(9.32, 7.55, 0), (8.6, 8.35, 0), (7.72, 9.18, 0), (6.95, 9.78, 0), (6.45, 9.75, 0)]
    inn = [(6.35, 9.3, .15), (6.28, 8.9, .55), (6.25, 8.45, .85), (6.55, 8.05, .8), (7.0, 7.85, .55), (7.6, 7.75, .22), (8.3, 7.5, .1),
           (9.0, 7.2, .04)]
    rows = []
    for r, f, k in out + inn:
        cut_ = k * (1 - w) + (.3 * k * (1 - big))
        rows.append(eye(r + cut_, f + cut_ * .35, a))
    g = np.stack(rows + rows[:1])
    v, f = weld(g.reshape(-1, 3), grid_faces(len(g), n, True))
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


P.add("Ciliary body", ciliary, "Anterior segment of eyeball.l",
      "Anello posto fra iride e coroide. I circa 70 processi ciliari producono l'umore acqueo; il muscolo ciliare, contraendosi, "
      "allenta le fibre zonulari e rende il cristallino più convesso per la visione da vicino.",
      both_sides=True, name_it="Corpo ciliare", name_la="Corpus ciliare", replaces=["Anterior segment of eyeball.l"],
      **dict(BULB, tissue="Mucosa"))


def zonule():
    """Fine fibres from the processes to the capsule, in front of and behind the lens equator."""
    c = R.mesh("Lens.l")[0]
    lens = S("Lens.l")
    out = []
    for i in range(70):
        for side in (-1, 1):
            a = 2 * np.pi * (i + .25 * side) / 70
            p = eye(6.5, 8.55 if side > 0 else 8.0, a)
            m = (c.min(0) + c.max(0)) / 2
            d = p - m
            d = d - EA * (d @ EA)
            q = lens.near(m + unit(d) * 4.75 + EA * (.75 * side))[0]
            out.append(tube([p, (p + q) / 2, q], .045, 4, .9))
    return join(*out)


P.add("Zonular fibres", zonule, "Zonular fibres.l",
      "Sottili fibre tese a raggiera dai processi ciliari all'equatore del cristallino, che nell'insieme formano la zonula ciliare. "
      "Tengono sospeso il cristallino e gli trasmettono la tensione regolata dal muscolo ciliare.",
      both_sides=True, name_it="Fibre zonulari", name_la="Fibrae zonulares", replaces=["Zonular fibres.l"], **dict(BULB, tissue="Tendon"))


def retinal(c, r, thick, pit=0):
    """Low disc on the inner face of the retina around the direction c."""
    ret = S("Retina.l")
    p0 = ret.near(EC + c * 9.9)[0]

    def field(v, n):
        d = v - p0
        return np.where((np.einsum("ij,ij->i", n, EC - v) > 0) & (np.linalg.norm(v - EC, axis=1) < 10.5), r - np.linalg.norm(d, axis=1), -5)
    v, f = patch(ret, field, .03, .45)
    v, f = pieces(v, f)[0]
    q = np.linalg.norm(v - p0, axis=1) / r
    h = thick * np.sqrt(np.clip(1.02 - q ** 2, .02, 1)) * (1 - pit * np.exp(-(q / .45) ** 2))
    return sheet(v, f, np.maximum(h, .03))


P.add("Optic disc", lambda: retinal(NERVE, .95, .22, .6), "Retina.l",
      "Disco chiaro di circa 1,8 mm dove le fibre della retina si raccolgono nel nervo ottico e passano i vasi centrali. Non contiene "
      "fotorecettori e corrisponde alla macchia cieca del campo visivo.",
      both_sides=True, name_it="Disco del nervo ottico", name_la="Discus nervi optici", **dict(BULB, tissue="Nerve"))
FOVEA = unit(A([33.6, -54.1, 1590.9]) - EC)
P.add("Macula of retina", lambda: retinal(FOVEA, 2.75, .1, .5), "Retina.l",
      "Area giallastra di circa 5,5 mm vicino al polo posteriore della retina, lateralmente al disco del nervo ottico. Al centro ha la "
      "fovea, ricca di coni, dove la visione è più nitida.",
      both_sides=True, name_it="Macula lutea", name_la="Macula lutea", **dict(BULB, tissue="Mucosa"))


def conjunctiva():
    """One sheet: from the corneal edge back to the fornix, then forward on the lids."""
    n, a = 84, np.linspace(0, 2 * np.pi, 84, endpoint=False)
    s, c = np.sin(a), np.cos(a)
    # Angle of the fornix from the optical axis: deep above and laterally, none medially.
    deep = np.where(s > 0, 66, 60) * np.abs(s) ** 1.0 + (1 - np.abs(s)) * np.where(c > 0, 72, 54)
    lids = [S("Superior tarsus.l"), S("Inferior tarsus.l"), S("Palpebral part of orbicularis oculi.l")]
    edge = np.where(s > 0, 31.5, 33.0) * np.abs(s) + (1 - np.abs(s)) * np.where(c > 0, 57, 50)
    rows = []
    for t in np.linspace(0, 1, 9):
        q = np.radians(LIMB + .8 + (deep - LIMB - .8) * t)
        rows.append((q, np.full(n, 13.29)))
    for t in (.35, .7):
        rows.append((np.radians(deep + 2.2 * np.sin(np.pi * t)), np.full(n, 13.29 + .55 * t)))
    for t in np.linspace(0, 1, 8):
        rows.append((np.radians(deep + (edge - deep) * t), np.full(n, 13.9 + 1.0 * np.sin(np.pi * min(t * 1.1, 1)) * np.abs(s))))
    g = np.stack([eye(r * np.sin(q), r * np.cos(q), a) for q, r in rows])
    back = np.full((len(g), n), np.nan)
    for i in range(11, len(g)):      # lie against the back of the tarsi and of the lid muscle
        for j in range(n):
            u = unit(g[i, j] - EC)
            hit = [x.b.ray_cast(tuple(EC + u * 13.2), tuple(u)) for x in lids]
            d = [np.linalg.norm(A(h[0]) - EC) for h in hit if h[0] is not None]
            back[i, j] = np.clip(min(d) - .1, 13.44, 15.4) if d else np.linalg.norm(g[i, j] - EC)
    q = back[11:]
    for _ in range(4):
        q = .5 * q + .25 * (np.roll(q, 1, 1) + np.roll(q, -1, 1))
        q[1:-1] = .5 * q[1:-1] + .25 * (q[2:] + q[:-2])
    k = np.clip(np.arange(len(q)) / 3, 0, 1)[:, None]
    q = (13.8 * (1 - k) + q * k)[..., None]
    g[11:] = EC + unit(g[11:] - EC) * q
    return sheet(g.reshape(-1, 3), grid_faces(len(g), n, True), .22)


ADN = dict(group="Accessory visual structures", **ORG)
P.add("Conjunctiva", conjunctiva, "Sclera.l",
      "Mucosa sottile e trasparente che copre la parte anteriore della sclera fino al margine della cornea, si ripiega nei fornici "
      "superiore e inferiore e riveste la faccia interna delle palpebre.",
      both_sides=True, name_it="Congiuntiva", name_la="Tunica conjunctiva", **dict(ADN, tissue="Mucosa"))


def lid_parts():
    """Orbital region cut into its rim and the two lids; the lids are rounded."""
    v, f = R.mesh("Orbital region.l")
    c0 = A([31.2, 1590.6])

    def zone(q):
        h = np.where(q[:, 2] > c0[1], 12.4, 12.6)
        return 1 - np.sqrt(((q[:, 0] - c0[0]) / 18.6) ** 2 + ((q[:, 2] - c0[1]) / h) ** 2)
    # Finer triangles only round the lids: the metric shrinks elsewhere.
    e = (1 - zone(v))[:, None]
    k = np.where(e < 1.15, 1, (1.15 + .02 * (e - 1.15)) / np.maximum(e, 1))
    w, f = subdivide(np.hstack([v * 1e-5, (v - EC) * k]), f, 1.3)
    v = w[:, :3] * 1e5
    keep = zone(v) < -.1
    v = smooth(smooth(v, f, 5, .5, keep), f, 4, -.4, keep)
    d = v - EC
    r = np.linalg.norm(d, axis=1, keepdims=True)
    v = np.where((r < 14.15) & ~keep[:, None], EC + d / r * 14.15, v)   # outside the eye

    def angle(q):
        return np.arctan2(q[:, 2] - c0[1], q[:, 0] - c0[0])
    a, b, _ = clip(v, f, -zone(v) * 14)
    out = [zipped(a, b, angle(a))]
    for k in (1, -1):
        ln = v[:, 2] - np.interp(v[:, 0], [12, 16.4, 44.6, 50], [1589.6, 1589.9, 1591.8, 1592.0])
        a, b = close(*clip(v, f, ln * k)[:2])
        a, b, _ = clip(a, b, zone(a) * 14)
        a, b = pieces(a, b)[0]
        an = angle(a)
        out.append(zipped(a, b, np.where(an < -1.5, an + 2 * np.pi, an) if k > 0 else np.where(an > 1, an - 2 * np.pi, an)))
    return out


if want("Orbital region", "Upper eyelid", "Lower eyelid"):
    RIM, UP, LOW = lid_parts()
    REG = dict(system="Regioni", region="Testa", tissue="Skin")
    P.add("Orbital region", RIM, "Orbital region.l",
          "Regione della faccia che corrisponde al contorno dell'orbita e circonda le palpebre, fra la fronte, il naso e la guancia.",
          both_sides=True, source="za", name_it="Regione orbitale", name_la="Regio orbitalis", replaces=["Orbital region.l"], **REG)
    P.add("Upper eyelid", UP, "Orbital region.l",
          "Piega mobile di cute, muscolo, tarso e congiuntiva che copre la parte alta dell'occhio. È più ampia e mobile di quella "
          "inferiore: la solleva l'elevatore della palpebra superiore e la chiude il muscolo orbicolare.",
          both_sides=True, source="za", name_it="Palpebra superiore", name_la="Palpebra superior", **REG)
    P.add("Lower eyelid", LOW, "Orbital region.l",
          "Piega di cute, muscolo, tarso e congiuntiva che protegge la parte bassa dell'occhio. Si muove poco e nel suo margine, "
          "vicino all'angolo mediale, si apre il puntino lacrimale inferiore.",
          both_sides=True, source="za", name_it="Palpebra inferiore", name_la="Palpebra inferior", **REG)


def caruncle():
    c = A([18.2, -74.6, 1589.6])
    ax = [unit(A([.75, -.55, .05])), (0, 0, 1), unit(A([.55, .75, 0]))]
    f = blend(.5, sd_ellipsoid(c, (1.7, 1.75, 1.3), ax), sd_ellipsoid(c + ax[0] * 1.2, (1.1, 1.0, .8), ax))
    # Mucosal bed of the lacrimal lake: fills the recess between the lids and the plica.
    bed = both(sd_ellipsoid(c + A([-.1, 1.6, .5]), (3.3, 4.1, .9), [(.87, .5, 0), (0, 0, 1), (-.5, .87, 0)]), lambda p: 13.45 - np.linalg.norm(p - EC, axis=1))
    g = blend(.7, f, bed)
    return isosurface(lambda p: g(p) - .1 * noise(p, 1.0, 3), c - 5.5, c + 6, .24)


P.add("Lacrimal caruncle", caruncle, "Lacrimal sac.l",
      "Piccolo rilievo roseo nell'angolo mediale dell'occhio, coperto da epitelio con ghiandole sebacee e sottili peli. Occupa il lago "
      "lacrimale, dove le lacrime si raccolgono prima di entrare nei canalicoli.",
      both_sides=True, name_it="Caruncola lacrimale", name_la="Caruncula lacrimalis", **dict(ADN, tissue="Mucosa"))


def semilunar():
    q = [(1595.2, 21.6), (1593.0, 20.2), (1590.4, 19.75), (1588.0, 20.2), (1586.0, 21.4)]
    pts = []
    for z, x in q:
        w = 12.95 ** 2 - (x - EC[0]) ** 2 - (z - EC[2]) ** 2
        pts.append((x, EC[1] - np.sqrt(w), z))
    pts = EC + unit(A(pts) - EC) * 13.55
    side = np.stack([p + unit(A([1, -.35, 0])) * .8 for p in pts])
    side = EC + unit(side - EC) * 13.6
    return strap([(a, b) for a, b in zip(pts, side)], [.2, .45, .6, .45, .2], 20, 6, rim=.12)


P.add("Plica semilunaris of conjunctiva", semilunar, "Lacrimal sac.l",
      "Piega verticale a mezzaluna della congiuntiva, subito a lato della caruncola lacrimale. Lascia al bulbo la libertà di ruotare "
      "verso l'esterno.",
      both_sides=True, name_it="Plica semilunare della congiuntiva", name_la="Plica semilunaris conjunctivae", **dict(ADN, tissue="Mucosa"))

FACE = ["Maxilla.l", "Frontal bone", "Zygomatic bone.l", "Lacrimal bone.l", "Nasal bone.l", "Ethmoid bone", "Sphenoid bone", "Palatine bone.l"]


def medial_lig():
    b = S("Maxilla.l")
    a = [b.near(A([9.6, -79, z]))[0] for z in (1591.6, 1590.0, 1588.2)]
    out = []
    # A common trunk that forks to the two tarsi, round the caruncle.
    for z, tip in ((1.0, [(19.0, -74.6, 1594.6), (19.4, -74.6, 1593.6), (19.6, -74.6, 1592.6)]),
                   (-1.0, [(20.2, -74.3, 1587.2), (20.0, -74.3, 1586.2), (20.0, -74.2, 1585.2)])):
        m = [A([12.4, -77.8, 1590.0 + h]) for h in (1.7, 0, -1.7)]
        k = [A([15.6, -77.0, 1590.1 + 1.5 * z + h]) for h in (.95, 0, -.95)]
        out.append(strap([a, m, k, [A(t) for t in tip]], [1.0, .95, .8, .5], 26, 9))
    return join(*out)


P.add("Medial palpebral ligament", medial_lig, "Lacrimal sac.l",
      "Robusta banda fibrosa che va dal processo frontale della mascella agli estremi mediali dei due tarsi, davanti al sacco lacrimale. "
      "Fissa le palpebre e dà origine a fibre del muscolo orbicolare dell'occhio.",
      both_sides=True, name_it="Legamento palpebrale mediale", name_la="Ligamentum palpebrale mediale", **LIG)


def lateral_lig():
    b = S("Zygomatic bone.l")
    e = [b.near(A([49.5, -62.5, z]))[0] for z in (1594.0, 1592.4, 1590.8)]
    a = [A([43.2, -69.6, 1593.6]), A([43.6, -69.3, 1591.3]), A([42.9, -69.4, 1586.8])]
    m = [A([46.0, -66.6, 1593.4]), A([46.2, -66.4, 1591.8]), A([45.9, -66.5, 1589.6])]
    return strap([a, m, e], [.5, .6, .8], 20, 8)


P.add("Lateral palpebral ligament", lateral_lig, "Lacrimal sac.l",
      "Sottile banda fibrosa che unisce gli estremi laterali dei tarsi all'osso zigomatico, appena dentro il margine dell'orbita. È più "
      "debole di quello mediale.",
      both_sides=True, name_it="Legamento palpebrale laterale", name_la="Ligamentum palpebrale laterale", **LIG)

if want("Orbital septum", "Orbital fat body"):
    SKULL = union(*[S(n) for n in FACE])


def septum():
    """From the orbital rim to the far borders of the tarsi."""
    n = 72
    tar = [S("Superior tarsus.l"), S("Inferior tarsus.l")]
    rows = []
    for t in np.linspace(0, 2 * np.pi, n, endpoint=False):
        c, s = np.cos(t), np.sin(t)
        rim = None
        for y in np.arange(-86, -54, .5):
            o = A([31.0, y, 1591.0])
            h = SKULL.b.ray_cast(tuple(o), (c, 0, s))
            if h[0] is not None and h[3] < (abs(c / (19.6 if c > 0 else 20.6)) ** 3.2 + abs(s / (23.5 if s > 0 else 20.0)) ** 3.2) ** (-1 / 3.2):
                rim = A(h[0])
                break
        u = tar[0] if s > .1 else tar[1]
        z0, z1 = u.v[:, 2].min(), u.v[:, 2].max()
        x = np.clip(31 + 13 * c, 19.0, 43.4)
        q = u.v[np.abs(u.v[:, 0] - x) < 2.5]
        e = q[np.argmax(q[:, 2] * np.sign(s if abs(s) > .1 else -1))]
        if abs(s) <= .1:
            e = A([44.0 if c > 0 else 18.6, -69.0 if c > 0 else -74.6, 1591.0 + s * 20])
        rows.append((rim if rim is not None else A([31 + 20 * c, -70, 1591 + 20 * s]), e, (z0, z1)))
    a = np.stack([r[0] for r in rows])
    b = np.stack([r[1] for r in rows])
    for _ in range(8):
        a = .5 * a + .25 * (np.roll(a, 1, 0) + np.roll(a, -1, 0))
        b = .5 * b + .25 * (np.roll(b, 1, 0) + np.roll(b, -1, 0))
    w = np.linspace(0, 1, 9)[:, None, None]
    g = a * (1 - w) + b * w
    g[..., 1] -= (1.4 * np.sin(np.pi * w))[..., 0]
    d = g - EC
    r = np.linalg.norm(d, axis=2, keepdims=True)
    g = np.where(r < 13.9, EC + d / r * 13.9, g)
    gland = S("Lacrimal gland.l")
    for q in g.reshape(-1, 3):       # the gland lies behind it
        h = gland.b.ray_cast((q[0], -110, q[2]), (0, 1, 0))
        if h[0] is not None:
            q[1] = min(q[1], h[0].y - .5)
    g = g.reshape(9, n, 3)
    k = g.copy()
    k[1:-1] = .5 * g[1:-1] + .25 * (np.roll(g, 1, 1) + np.roll(g, -1, 1))[1:-1]
    g = np.where(k[..., 1:2] < g[..., 1:2], k, g)
    return sheet(g.reshape(-1, 3), grid_faces(9, n, True), .35)


P.add("Orbital septum", septum, "Lacrimal sac.l",
      "Lamina fibrosa che va dal margine osseo dell'orbita ai tarsi delle palpebre, dietro il muscolo orbicolare. Chiude l'orbita in "
      "avanti, trattiene il grasso orbitario e ostacola il passaggio delle infezioni superficiali.",
      both_sides=True, name_it="Setto orbitario", name_la="Septum orbitale", **dict(LIG, tissue="Serosa"))


def orbital_fat():
    names = ["Superior rectus muscle.l", "Inferior rectus muscle.l", "Medial rectus muscle.l", "Lateral rectus muscle.l",
             "Superior oblique muscle.l", "Inferior oblique muscle.l", "Levator palpebrae superioris.l", "Lacrimal gland.l",
             "Optic nerve (II).l"]
    inside = union(*[S(n) for n in names])
    apex, front = A([16.5, -34.0, 1598.5]), A([31.0, -70, 1592.0])
    ax = unit(front - apex)
    long = np.linalg.norm(front - apex)
    box = (9, -76, 1570), (54, -32, 1618), .7

    def f(p):
        q = p - apex
        t = q @ ax
        r = np.linalg.norm(q - np.outer(t, ax), axis=1)
        # Wider in front, where the walls are closed; behind it must not leave by the fissures.
        wide = 5.5 * np.clip((-45 - p[:, 1]) / 6, 0, 1)
        cone = np.maximum(r - (3.5 + 18.5 * np.sin(np.clip(t / long, 0, 1) * np.pi / 2) + wide), -t)
        rim = (p[:, 0] - 12) * .42 - 74.5 - p[:, 1]
        corner = (31 - p[:, 0]) * .7 + (p[:, 2] - 1592) * .7 - 18.5
        d = np.maximum(np.maximum(np.maximum(cone, corner), rim), 13.32 - np.linalg.norm(p - EC, axis=1))
        d = np.maximum(d, 1577.5 - p[:, 2] - .9 * np.maximum(p[:, 0] - 21, 0))     # not down the nasolacrimal canal
        k = np.where(d < 2)[0]
        for i in k:
            x = p[i]
            # The thin walls let the field leak: stop at the first bone seen from the axis.
            o = apex + ax * np.clip(t[i], 4, None)
            g = np.linalg.norm(x - o)
            hit = SKULL.b.ray_cast(tuple(o), tuple((x - o) / max(g, 1e-6)), g + 2)
            if hit[0] is not None:
                d[i] = max(d[i], g - hit[3] + .35)
            a, n, h = SKULL.near(x)
            d[i] = max(d[i], .35 - (h if np.dot(x - a, n) >= 0 else -h))
            if d[i] < 2:
                a, n, h = inside.near(x)
                d[i] = max(d[i], .25 - (h if np.dot(x - a, n) >= 0 else -h))
        return blurred(d + .2 * np.clip(noise(p, 3.6, 5), -1, 1), *box)
    v, f_ = isosurface(f, *box, 5)
    return pieces(v, f_)[0]


P.add("Orbital fat body", orbital_fat, "Lacrimal gland.l",
      "Tessuto adiposo lobulato che riempie lo spazio fra le pareti dell'orbita, il bulbo, i muscoli estrinseci e il nervo ottico. "
      "Sostiene l'occhio e gli permette di ruotare con poco attrito.",
      both_sides=True, name_it="Corpo adiposo dell'orbita", name_la="Corpus adiposum orbitae", **dict(ADN, tissue="Fat"))

OS = A([1.29, 87.99, 72.23])     # shift found with register() on the straight muscles of the eye (median 0.08 mm)
for side, fj, fma, it, la, bone in (("Lateral", "FJ1284", "FMA49145", "laterale", "lateralis", "all'osso zigomatico"),
                                    ("Medial", "FJ1292", "FMA49148", "mediale", "medialis", "all'osso lacrimale")):
    P.add("Check ligament of %s rectus muscle" % side.lower(), lambda fj=fj: (bp3d(fj)[0] + OS, bp3d(fj)[1]), "Lacrimal sac.l",
          "Espansione fibrosa che dalla guaina del muscolo retto %s va %s. Limita l'escursione del muscolo e "
          "contribuisce a sostenere il bulbo oculare." % (it, bone),
          both_sides=True, source="%s, %s" % (fj, fma), name_it="Legamento di arresto del retto %s" % it,
          name_la="Lacertus musculi recti %s" % la, **LIG)

# ------------------------------------------------------------------ larynx

# Lumen of the larynx, top to bottom: front, side and back of each ring as
# (y, z), half width, share of the triangular (glottic) outline.
LUMEN = [((-20.9, 1509.0), (-14.5, 1496.5), (-5.2, 1483.4), 7.0, 0), ((-22.2, 1501.0), (-14.7, 1489.5), (-5.6, 1481.6), 6.5, 0),
         ((-23.7, 1491.5), (-15.0, 1483.8), (-6.0, 1480.0), 4.9, 0), ((-24.5, 1482.5), (-15.5, 1479.7), (-6.5, 1478.7), 2.8, .1),
         ((-24.2, 1478.7), (-16.0, 1477.5), (-6.9, 1477.0), 5.4, 0), ((-23.4, 1475.7), (-14.0, 1475.0), (-7.0, 1474.6), 3.2, 1),
         ((-22.3, 1473.0), (-13.5, 1472.4), (-5.8, 1472.0), 4.6, .5), ((-20.0, 1468.0), (-12.5, 1467.5), (-5.2, 1467.0), 6.4, .1),
         ((-17.9, 1463.0), (-11.6, 1463.0), (-5.0, 1463.0), 7.4, 0), ((-16.7, 1457.6), (-10.9, 1457.8), (-4.4, 1458.4), 7.9, 0)]


def lumen_ring(row, u):
    """Points of one ring on the left side; u = 1 in front, -1 behind."""
    (fy, fz), (my, mz), (by, bz), w, tri = row
    u = np.asarray(u, float)
    oval = np.sqrt(np.clip(1 - u ** 2, 0, 1))
    wedge = np.clip((1 - u) / 1.45, 0, 1) * np.sqrt(np.clip(1 - np.clip(-u, 0, 1) ** 6, 0, 1))
    x = w * ((1 - tri) * oval + tri * wedge)
    k = np.abs(u)
    y = np.where(u > 0, my + (fy - my) * k, my + (by - my) * k)
    z = np.where(u > 0, mz + (fz - mz) * k, mz + (bz - mz) * k)
    return np.stack([x, y, z], -1)


def laryngeal_mucosa():
    a = np.linspace(0, 2 * np.pi, 64, endpoint=False)
    u, sg = np.cos(a), np.sign(np.sin(a))
    g = np.stack([lumen_ring(r, u) * np.stack([np.where(sg == 0, 1, sg), np.ones(64), np.ones(64)], 1) for r in LUMEN])
    n = 58      # rows by level, so that they stay level all round
    t = np.linspace(0, len(LUMEN) - 1, n)
    out = np.stack([level_curve(g[:, j], t) for j in range(64)], 1)
    return sheet(out.reshape(-1, 3), grid_faces(n, 64, True), .8)


def level_curve(p, t):
    """Catmull-Rom through p at parameters t (0 .. len(p) - 1)."""
    q = np.vstack([2 * p[0] - p[1], p, 2 * p[-1] - p[-2]])
    i = np.minimum(t.astype(int), len(p) - 2)
    w = (t - i)[:, None]
    a, b, c, d = q[i], q[i + 1], q[i + 2], q[i + 3]
    return .5 * (2 * b + (c - a) * w + (2 * a - 5 * b + 4 * c - d) * w ** 2 + (3 * b - a - 3 * c + d) * w ** 3)


LAR = dict(system="Organi", region="Collo")


def epiglottis():
    """The source plate without its twenty tiny perforations, which look torn once packed."""
    s = S("Epiglottis")
    lo, hi = s.v[:, 2].min(), s.v[:, 2].max()
    zz = np.linspace(lo + .05, hi - .05, 64)
    u = np.sin(np.linspace(-1, 1, 41) * np.pi / 2)

    def half(z):
        e = s.f[:, [0, 1, 1, 2, 2, 0]].reshape(-1, 2)
        a, b = s.v[e[:, 0]], s.v[e[:, 1]]
        k = (a[:, 2] <= z) & (b[:, 2] > z)
        t = (z - a[k, 2]) / (b[k, 2] - a[k, 2])
        return np.abs(a[k, 0] + t * (b[k, 0] - a[k, 0])).max()
    w = np.array([half(z) for z in zz])
    for _ in range(2):
        w[1:-1] = .5 * w[1:-1] + .25 * (w[2:] + w[:-2])
    mid, th = np.full((64, 41), np.nan), np.full((64, 41), np.nan)
    for i, z in enumerate(zz):
        for j, x in enumerate(u * w[i] * .985):
            a, b = s.b.ray_cast((x, -60, z), (0, 1, 0)), s.b.ray_cast((x, 20, z), (0, -1, 0))
            if a[0] is not None and .3 < b[0][1] - a[0][1] < 1.6:
                mid[i, j], th[i, j] = (a[0][1] + b[0][1]) / 2, b[0][1] - a[0][1]
    print("      epiglottis: %.0f%% of the rays hit the plate" % (100 * np.isfinite(mid).mean()))
    # Holes: relaxed from their surroundings; the plate is symmetrical.
    mid, th = (np.nanmean([q, q[:, ::-1]], 0) for q in (mid, th))
    bad = ~np.isfinite(mid)
    mid[bad], th[bad] = np.nanmean(mid), np.nanmedian(th)
    for k in range(3000):
        q = np.pad(mid, 1, mode="edge")
        q = (q[2:, 1:-1] + q[:-2, 1:-1] + q[1:-1, 2:] + q[1:-1, :-2]) / 4
        mid = np.where(bad, q, mid) if k < 2996 else .5 * mid + .5 * q
    x = u * w[:, None]
    e = np.sqrt(np.clip(1.03 - np.abs(u) ** 6, 0, 1)) * np.sqrt(np.clip(np.minimum(zz - lo, hi - zz) / .6 + .1, 0, 1))[:, None]
    v = np.stack([x, mid, np.repeat(zz[:, None], 41, 1)], -1).reshape(-1, 3)
    return sheet(v, grid_faces(64, 41), (np.clip(np.nanmedian(th), .7, 1.0) * e).ravel())


P.add("Epiglottis", epiglottis, "Epiglottis",
      "Lamina di cartilagine elastica a forma di foglia, dietro la radice della lingua e sopra l'ingresso della laringe. Durante la "
      "deglutizione si piega all'indietro e devia il cibo verso i recessi piriformi e l'esofago.",
      source="za", replaces=["Epiglottis"], name_it="Epiglottide", name_la="Epiglottis", group="Larynx", system="Ossa", region="Collo", tissue="Cartilage")
LLIG = dict(system="Legamenti", region="Collo", tissue="Tendon")
P.add("Laryngeal mucosa", laryngeal_mucosa, "Epiglottis",
      "Rivestimento interno della laringe, dall'epiglottide alla trachea. Sopra le pieghe vestibolari delimita il vestibolo; fra queste e "
      "le corde vocali forma i ventricoli laringei; sotto la glottide la cavità diventa rotonda e continua nella trachea.",
      name_it="Mucosa della laringe", name_la="Tunica mucosa laryngis", **dict(LAR, tissue="Mucosa"))


def fold(level, us, sec, deep):
    """Mucosal fold along a lumen ring: `sec` = cross-section (lateral, up)."""
    e = lumen_ring(LUMEN[level], us)
    e[:, 0] = np.maximum(e[:, 0] - deep, .35)
    q = A(sec, float)
    q = np.vstack([q, q[:1]])
    q = np.stack([level_curve(np.vstack([q[-2], q, q[1]]), 1 + np.linspace(0, len(q) - 1, 18, endpoint=False))])[0]
    e = spline(e, 26)
    k = np.sin(np.linspace(.18, np.pi - .18, 26)) ** .35
    return loops(e[:, None] + np.stack([q[:, 0] * k[:, None], 0 * k[:, None] * q[:, 0], q[:, 1] * k[:, None]], -1))


P.add("Vocal fold", lambda: fold(5, np.linspace(.97, -.55, 9), [(0, 0), (.6, .55), (2.2, .9), (2.7, -.6), (2.0, -2.6), (.7, -1.2)], .65), "Epiglottis",
      "Piega bianco-perlacea tesa fra la cartilagine tiroidea e il processo vocale dell'aritenoide; contiene il legamento vocale e il "
      "muscolo vocale. Le due corde vocali delimitano la glottide e, vibrando al passaggio dell'aria, producono la voce.",
      both_sides=True, name_it="Corda vocale", name_la="Plica vocalis", parent="Laryngeal mucosa", **dict(LAR, tissue="Tendon"))
P.add("Vestibular fold", lambda: fold(3, np.linspace(.93, -.8, 9), [(0, 0), (.6, -.75), (2.2, -.7), (2.7, .8), (1.9, 2.4), (.6, 1.1)], .65), "Epiglottis",
      "Piega della mucosa laringea posta sopra la corda vocale, dalla quale la separa il ventricolo della laringe. Contiene il legamento "
      "vestibolare; protegge la glottide e di norma non partecipa alla fonazione.",
      both_sides=True, name_it="Piega vestibolare", name_la="Plica vestibularis", parent="Laryngeal mucosa", **dict(LAR, tissue="Mucosa"))


def vocal_ligament():
    a, b = near("Thyroid cartilage", (.9, -23.6, 1474.9)), near("Arytenoid cartilage.l", (2.9, -11.6, 1474.3))
    m = lumen_ring(LUMEN[5], [.35])[0] + [.55, 0, -.1]
    return tube([a, m, b], [.55, .5, .6], 12, .8, .75, (0, 0, 1))


P.add("Vocal ligament", vocal_ligament, "Cricopharyngeal ligament.l",
      "Banda elastica tesa dall'angolo interno della cartilagine tiroidea al processo vocale dell'aritenoide. È il margine superiore "
      "libero del cono elastico e lo scheletro della corda vocale.",
      both_sides=True, name_it="Legamento vocale", name_la="Ligamentum vocale", **LLIG)


def vestibular_ligament():
    a, b = near("Thyroid cartilage", (1.4, -25.2, 1480.2)), near("Arytenoid cartilage.l", (4.4, -9.6, 1478.8))
    a = a + unit(b - a) * .8
    m = lumen_ring(LUMEN[3], [.2])[0] + [1.1, 0, .5]
    return tube([a, m, b], [.45, .4, .45], 10, .8, .7, (0, 0, 1))


P.add("Vestibular ligament", vestibular_ligament, "Cricopharyngeal ligament.l",
      "Sottile banda fibrosa tesa fra la cartilagine tiroidea e la faccia anterolaterale dell'aritenoide. È il margine inferiore libero "
      "della membrana quadrangolare e sostiene la piega vestibolare.",
      both_sides=True, name_it="Legamento vestibolare", name_la="Ligamentum vestibulare", **LLIG)


def quadrangular():
    ep = [near("Epiglottis", q) for q in ((1.9, -26, 1482.5), (4.6, -24, 1488), (6.9, -22, 1495), (8, -20.5, 1502))]
    ar = [near("Arytenoid cartilage.l", q) for q in ((4.8, -9.4, 1478.8), (4.7, -8.0, 1479.8), (4.6, -6.8, 1480.6), (4.2, -5.4, 1481.4))]
    q1 = [(3.9, -20.5, 1481.0), (6.0, -20, 1486.4), (7.7, -18.8, 1492.6), (8.3, -17.6, 1499.0)]
    q2 = [(4.6, -14.5, 1479.8), (6.2, -13.6, 1483.6), (7.3, -12.8, 1487.8), (7.8, -12.2, 1491.6)]
    return strap([ep, q1, q2, ar], .4, 26, 14, rim=.3)


P.add("Quadrangular membrane", quadrangular, "Quadrangular membrane.l",
      "Lamina fibroelastica tesa fra il margine laterale dell'epiglottide e la cartilagine aritenoide, all'interno della cartilagine "
      "tiroidea. Il margine superiore sta nella piega ariepiglottica, quello inferiore forma il legamento vestibolare.",
      both_sides=True, name_it="Membrana quadrangolare", name_la="Membrana quadrangularis", **LLIG)
P.add("Thyrohyoid membrane", lambda: R.mesh("Quadrangular membrane.l"), "Quadrangular membrane.l",
      "Lamina fibroelastica che unisce il margine superiore della cartilagine tiroidea all'osso ioide. È attraversata dai vasi laringei "
      "superiori e dal ramo interno del nervo laringeo superiore; al centro è ispessita dal legamento tiro-ioideo mediano.",
      both_sides=True, source="za", name_it="Membrana tiro-ioidea", name_la="Membrana thyrohyoidea", replaces=["Quadrangular membrane.l"], **LLIG)


def lateral_thyrohyoid():
    v, f = R.mesh("Lateral thyrohyoid ligament.l")
    a, b = A([19.3, -2.1, 1498.2]), A([20.5, -3.4, 1507.8])   # tips of the superior horn and of the hyoid
    lo, hi = v[v[:, 2] < v[:, 2].min() + 1].mean(0), v[v[:, 2] > v[:, 2].max() - 1].mean(0)
    t = ((v - lo) @ (hi - lo) / ((hi - lo) @ (hi - lo)))[:, None]
    return v - (lo + t * (hi - lo)) + a + t * (b - a), f


P.add("Lateral thyrohyoid ligament", lateral_thyrohyoid, "Lateral thyrohyoid ligament.l",
      "Cordoncino elastico che unisce la punta del corno superiore della cartilagine tiroidea a quella del grande corno dell'osso ioide. "
      "È il margine posteriore ispessito della membrana tiro-ioidea.",
      both_sides=True, source="za", name_it="Legamento tiro-ioideo laterale", name_la="Ligamentum thyrohyoideum laterale",
      replaces=["Lateral thyrohyoid ligament.l"], **LLIG)
P.add("Vocalis muscle", lambda: strap([[(1.6, -23.6, 1475.0), (1.9, -23.4, 1472.9)], [(3.0, -19.5, 1475.3), (3.3, -19.3, 1472.7)],
                                       [(3.9, -15, 1475.3), (4.3, -15, 1472.9)], [(3.9, -9.8, 1475.4), (4.3, -9.6, 1473.6)]],
                                      [1.0, 1.7, 1.7, 1.0], 26, 9), "External part of thyro-arytenoid muscle.l",
      "Fascio mediale del muscolo tiro-aritenoideo, parallelo e aderente al legamento vocale. Dal lato interno della cartilagine "
      "tiroidea raggiunge il processo vocale dell'aritenoide e regola finemente la tensione della corda vocale.",
      both_sides=True, name_it="Vocale", name_la="Musculus vocalis", **dict(MUS, region="Collo"))
P.add("Thyro-epiglottic ligament", lambda: tube([(0, -26.0, 1483.0), (0, -26.4, 1480.5), (0, -26.2, 1478.4), tuple(near("Thyroid cartilage", (0, -25, 1476.6)))],
                                                [.9, 1.5, 1.4, 1.3], 12, .6, .7, (0, 1, 0)), "Median cricothyroid ligament",
      "Breve legamento elastico che fissa il peduncolo dell'epiglottide all'angolo interno della cartilagine tiroidea, sotto l'incisura "
      "tiroidea superiore.",
      name_it="Legamento tiro-epiglottico", name_la="Ligamentum thyroepiglotticum", **LLIG)
P.add("Hyo-epiglottic ligament", lambda: strap([[tuple(near("Epiglottis", (x, -26, 1499 - abs(x) * .1))) for x in (-4, 0, 4)],
                                                [(-5.5, -29, 1501.2), (0, -29.6, 1501.4), (5.5, -29, 1501.2)],
                                                [tuple(near("Hyoid bone", (x, -32.5, 1501.8))) for x in (-7.5, 0, 7.5)]],
                                               [.8, .9, .8], 16, 13), "Median cricothyroid ligament",
      "Lamina elastica che va dalla faccia anteriore dell'epiglottide al margine superiore del corpo dell'osso ioide. Collega i movimenti "
      "dell'epiglottide a quelli dell'osso durante la deglutizione.",
      name_it="Legamento io-epiglottico", name_la="Ligamentum hyoepiglotticum", **LLIG)


def cricotracheal():
    a = np.linspace(0, 2 * np.pi, 56, endpoint=False)
    rows = []
    for k in np.linspace(0, 1, 6):
        x, y = 10.35 * np.sin(a), -10.9 - 8.2 * np.cos(a)
        z = 1457.4 - 2.4 * k + (y + 19) * .19
        rows.append(np.stack([x, y, z], 1))
    return sheet(np.concatenate(rows), grid_faces(6, 56, True), .7)


P.add("Cricotracheal ligament", cricotracheal, "Median cricothyroid ligament",
      "Membrana fibrosa ad anello che unisce il margine inferiore della cartilagine cricoidea al primo anello della trachea.",
      name_it="Legamento crico-tracheale", name_la="Ligamentum cricotracheale", **LLIG)
P.add("Cuneiform cartilage", lambda: (lambda m: (m[0] + [2.0, 90.6, 69.4], m[1]))(bp3d("FJ2773")), "Corniculate cartilage.l",
      "Bastoncino di cartilagine elastica nella piega ariepiglottica, davanti e sopra la cartilagine corniculata. Rende più rigido "
      "il bordo dell'ingresso della laringe.",
      both_sides=True, source="FJ2773, FMA55118", name_it="Cartilagine cuneiforme", name_la="Cartilago cuneiformis",
      system="Ossa", region="Collo", tissue="Cartilage")

# ------------------------------------------------------------------ mouth, palate, tongue

P.add("Levator veli palatini",
      lambda: strap([[tuple(near("Temporal bone.l", (23.0, -7.0, 1572.5))), tuple(near("Temporal bone.l", (26.2, -3.2, 1571.0)))],
                     [(20.0, -12.4, 1568.6), (22.6, -8.6, 1567.4)], [(14.6, -20.0, 1561.6), (17.0, -16.2, 1559.2)],
                     [(11.0, -23.0, 1555.0), (12.6, -18.8, 1552.6)], [(6.4, -25.0, 1550.6), (6.6, -19.6, 1549.6)],
                     [(.6, -26.4, 1550.3), (.6, -18.6, 1549.4)]], [3.4, 4.6, 4.9, 4.2, 2.6, 1.2], 44, 12), "Palatopharyngeus muscle.l",
      "Muscolo cilindrico che scende dalla faccia inferiore della rocca petrosa e dalla cartilagine della tuba uditiva fino al palato "
      "molle, dove si unisce a quello opposto. Solleva il velo e chiude il passaggio verso il naso durante la deglutizione.",
      both_sides=True, name_it="Elevatore del velo palatino", name_la="Musculus levator veli palatini", **MUS)
P.add("Tensor veli palatini",
      lambda: strap([[(14.8, -29.3, 1565.0), (15.8, -25.0, 1573.6), (18.6, -14.5, 1576.6)], [(15.2, -28.9, 1560), (15.4, -25.5, 1565), (16.4, -19, 1567)],
                     [(15.7, -28.5, 1554.6), (15.8, -27.2, 1555), (15.9, -25.4, 1555.4)], [(15.5, -28.4, 1550.6), (15.5, -27.3, 1550.3), (15.4, -26.2, 1550.2)],
                     [(13.8, -28.5, 1549.2), (13.7, -27.2, 1549.1), (13.6, -26, 1549.2)], [(8, -31, 1549.3), (8, -27.5, 1549.2), (8, -24.5, 1549.2)],
                     [(.6, -35, 1549.3), (.6, -28, 1549.3), (.6, -21.5, 1549.3)]], [1.0, 1.9, 2.1, 1.6, 1.2, .7, .5], 56, 13), "Palatopharyngeus muscle.l",
      "Lamina muscolare triangolare che scende dalla fossa scafoidea dello sfenoide e dalla tuba uditiva. Il tendine piega attorno "
      "all'uncino pterigoideo e si allarga nell'aponeurosi palatina: tende il palato molle e apre la tuba quando si deglutisce.",
      both_sides=True, name_it="Tensore del velo palatino", name_la="Musculus tensor veli palatini", **MUS)
P.add("Salpingopharyngeus muscle",
      lambda: tube([tuple(near("Auditory tube.l", (10.8, -13.2, 1576.0))), (10.6, -14.6, 1569), (11.0, -16.0, 1560), (11.2, -16.0, 1550),
                    (10.8, -14.6, 1540), (11.4, -13.6, 1531)], [.8, 1.25, 1.35, 1.35, 1.1, .5], 12, .9, .7), "Palatopharyngeus muscle.l",
      "Sottile muscolo verticale che scende dalla cartilagine della tuba uditiva, presso il suo orifizio faringeo, e si fonde con il "
      "palatofaringeo. Solleva la faringe e aiuta ad aprire la tuba.",
      both_sides=True, name_it="Salpingofaringeo", name_la="Musculus salpingopharyngeus", **MUS)
P.add("Palatoglossus muscle",
      lambda: strap([[(.6, -30, 1549.0), (.6, -24, 1549.0)], [(8, -30, 1548.4), (8, -25, 1548.4)], [(14.5, -30.6, 1546.6), (14.5, -26.6, 1546.0)],
                     [(19.4, -32.0, 1541.4), (19.2, -28.6, 1540.2)], [(19.8, -33.8, 1533.4), (19.2, -30.4, 1532.0)],
                     [(16.8, -37.0, 1527.6), (16.4, -32.6, 1525.6)], [(14.9, -42.0, 1525.6), (15.3, -37.0, 1521.8)]],
                    [.7, 1.6, 2.4, 2.7, 2.6, 2.0, .9], 44, 9), "Hyoglossus muscle.l",
      "Fascio che dall'aponeurosi palatina scende davanti alla tonsilla palatina fino al margine della lingua, dentro l'arco "
      "palatoglosso. Solleva la radice della lingua e restringe il passaggio fra bocca e orofaringe.",
      both_sides=True, name_it="Palatoglosso", name_la="Musculus palatoglossus", **MUS)


def styloglossus():
    v = S("Temporal bone.l").v
    tip = v[np.argmin(v[:, 2])]
    a = near("Temporal bone.l", tip + [1.0, -1.5, 4.0])
    b = near("Temporal bone.l", tip + [-1.0, -1.0, 1.5])
    return strap([[a, b], [(34.5, -10.5, 1546.6), (33.5, -8.8, 1543.6)], [(28.5, -20.5, 1539.0), (27.6, -18.6, 1534.6)],
                  [(21.6, -29.0, 1531.4), (20.8, -26.6, 1525.8)], [(17.2, -38.5, 1527.6), (16.8, -36, 1520.6)],
                  [(16.2, -50, 1525.6), (15.0, -48, 1518.8)], [(12.6, -62, 1524.0), (10.6, -60, 1518.6)], [(8.2, -70, 1524.4), (6.6, -69, 1521.0)]],
                 [2.0, 3.0, 3.1, 2.9, 2.2, 1.7, 1.3, .7], 48, 9)


P.add("Styloglossus muscle", styloglossus, "Hyoglossus muscle.l",
      "Il più piccolo dei tre muscoli stiloidei: dall'apice del processo stiloideo scende in avanti fino al margine laterale della "
      "lingua, dove si intreccia con lo ioglosso. Tira la lingua indietro e ne solleva i margini.",
      both_sides=True, name_it="Stiloglosso", name_la="Musculus styloglossus", **MUS)
P.add("Musculus uvulae",
      lambda: tube([(1.0, -38.5, 1549.4), (1.1, -30, 1550.2), (1.15, -22, 1550.6), (1.15, -17.4, 1549.0), (1.05, -15.8, 1545.4), (.8, -15.6, 1542.4)],
                   [.45, .8, .95, 1.0, .9, .45], 12, .9), "Palatopharyngeus muscle.l",
      "Sottile fascio che dalla spina nasale posteriore e dall'aponeurosi palatina corre accanto alla linea mediana fino all'apice "
      "dell'ugola. Accorcia e irrigidisce l'ugola quando il palato si solleva.",
      both_sides=True, name_it="Muscolo dell'ugola", name_la="Musculus uvulae", **MUS)

TONGUE = "Tongue"


def tongue_section(y, centre, n=28, inset=2.6):
    """Outline of the tongue in the frontal plane y, seen from `centre` (x, z)."""
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    r = np.array([S(TONGUE).b.ray_cast((centre[0], y, centre[1]), (np.cos(t), 0, np.sin(t)))[3] or 0 for t in a])
    return a, np.maximum(r - inset, .3)


def plates(ys, make, half):
    """Row of thin rounded plates across the tongue; make(y) -> outline (x, z)."""
    out = []
    for y in ys:
        q = make(y)
        c = q.mean(0)
        rows = [(y + h * half, c + (q - c) * k) for h, k in ((-1, .9), (-.55, 1), (.55, 1), (1, .9))]
        out.append(loops([np.stack([w[:, 0], np.full(len(w), t), w[:, 1]], 1) for t, w in rows]))
    return join(*out)


def rounded(x, z, x0, x1, z0, z1):
    """Superellipse outline between two limits given per angle."""
    return np.stack([np.clip(x, x0, x1), np.clip(z, z0, z1)], 1)


def smooth_ring(q, rounds=3):
    for _ in range(rounds):
        q = .5 * q + .25 * (np.roll(q, 1, 0) + np.roll(q, -1, 0))
    return q


def tongue_mid(y):
    return np.interp(y, [-72, -60, -45, -30], [1528.5, 1526, 1523.5, 1520.5])


def transversus(y):
    zc = tongue_mid(y)
    a, r = tongue_section(y, (1.0, zc))
    return smooth_ring(rounded(1.0 + r * np.cos(a), zc + r * np.sin(a) * .8, .4, 14.5, zc - 5, zc + 5.5))


def verticalis(y):
    zc = tongue_mid(y)
    a, r = tongue_section(y, (6.5, zc), inset=2.9)
    return smooth_ring(rounded(6.5 + r * np.cos(a), zc + r * np.sin(a), .7, 12.5, zc - 8, zc + 40))


P.add("Transversus linguae muscle", lambda: plates(np.arange(-70, -28, 3.0), transversus, .55), "Hyoglossus muscle.l",
      "Muscolo intrinseco della lingua: le sue fibre vanno dal setto mediano ai margini laterali, alternate a quelle del muscolo "
      "verticale. Contraendosi restringe e allunga la lingua.",
      both_sides=True, name_it="Trasverso della lingua", name_la="Musculus transversus linguae", **MUS)
P.add("Verticalis linguae muscle", lambda: plates(np.arange(-68.5, -40, 3.0), verticalis, .55), "Hyoglossus muscle.l",
      "Muscolo intrinseco della lingua: le sue fibre scendono dal dorso alla faccia inferiore, soprattutto nella parte anteriore. "
      "Contraendosi appiattisce e allarga la lingua.",
      both_sides=True, name_it="Verticale della lingua", name_la="Musculus verticalis linguae", **MUS)


def superior_longitudinal():
    """Lofted under the back of the tongue, from the root to near the tip."""
    t = S(TONGUE)
    ys, u = np.linspace(-72.5, -27, 34), np.linspace(-1, 1, 25)
    g = np.empty((34, 25, 3))
    for i, y in enumerate(ys):
        zc = tongue_mid(y)
        w = 1.12 * np.interp(y, [-72.5, -68, -58, -27], [.55, .85, 1, .95])      # half angle of the fan of rays
        for j, a in enumerate(u * w):
            d = (np.sin(a), 0, np.cos(a))
            h = t.b.ray_cast((0, y, zc), d)
            g[i, j] = A([0, y, zc]) + A(d) * max((h[3] or 6) - 2.0, 2)
    for _ in range(4):
        g[1:-1] = .5 * g[1:-1] + .25 * (g[2:] + g[:-2])
        g[:, 1:-1] = .5 * g[:, 1:-1] + .25 * (g[:, 2:] + g[:, :-2])
    k = np.minimum(np.minimum(np.arange(34), np.arange(34)[::-1])[:, None], np.minimum(np.arange(25), np.arange(25)[::-1])[None])
    return sheet(g.reshape(-1, 3), grid_faces(34, 25), np.interp(k, [0, 1, 3], [.5, 1.2, 1.9]).ravel())


P.add("Superior longitudinal lingual muscle", superior_longitudinal, "Hyoglossus muscle.l",
      "Strato sottile di fibre longitudinali subito sotto la mucosa del dorso della lingua, dalla radice all'apice. Accorcia la lingua "
      "e ne piega in alto la punta e i margini.",
      name_it="Longitudinale superiore della lingua", name_la="Musculus longitudinalis superior linguae", **MUS)
P.add("Inferior longitudinal lingual muscle",
      lambda: strap([[(6.8, -30, 1507.5), (9.2, -29.5, 1510.5)], [(7.6, -42, 1509.4), (9.8, -41.5, 1513.0)], [(7.6, -54, 1513.6), (9.6, -53.5, 1517.0)],
                     [(6.2, -65, 1520.0), (8.6, -64.5, 1522.4)], [(3.4, -73.5, 1526.4), (5.4, -73, 1527.6)]], [1.5, 2.8, 3.0, 2.4, 1.0], 34, 9),
      "Hyoglossus muscle.l",
      "Stretto fascio longitudinale nella parte inferiore della lingua, fra genioglosso e ioglosso, dalla radice all'apice. Accorcia la "
      "lingua e ne piega in basso la punta.",
      both_sides=True, name_it="Longitudinale inferiore della lingua", name_la="Musculus longitudinalis inferior linguae", **MUS)

# ------------------------------------------------------------------ teeth


def third_molar(src, upper):
    """The second molar, smaller and with short roots close together. The
    vertices keep the number and the order of the original: `write()` needs
    them to give the tooth the roots of its model."""
    o = R.by[src]
    v = np.frombuffer(R.raw[o["offset"]:o["offset"] + o["vcount"] * 12], "<f4").reshape(-1, 3).astype(float) * 1000
    c = (v.min(0) + v.max(0)) / 2
    neck = c[2] + (-1.5 if upper else 1.5)
    q = v - A([c[0], c[1], neck])
    root = np.clip(q[:, 2] / 12, 0, 1) if upper else np.clip(-q[:, 2] / 11, 0, 1)
    q[:, 0] *= 1 - .4 * root
    q[:, 1] *= 1 - .5 * root
    q[:, 1] += (.6 if upper else 1.2) * root ** 1.6
    q *= [.86, .8, .76] if upper else [.88, .84, .8]
    a, b = np.radians((0, 0) if upper else (-22, -20))      # the lower one follows the arch and leans towards the tongue
    q = np.stack([q[:, 0] * np.cos(a) - q[:, 1] * np.sin(a), q[:, 0] * np.sin(a) + q[:, 1] * np.cos(a), q[:, 2]], 1)
    q = np.stack([q[:, 0] * np.cos(b) + q[:, 2] * np.sin(b), q[:, 1], q[:, 2] * np.cos(b) - q[:, 0] * np.sin(b)], 1)
    return q + (A([23.7, -42.0, 1545.0]) if upper else A([28.0, -36.0, 1531.8]))


MOLARS = {"Upper third molar tooth": "Upper second molar tooth.l", "Lower third molar tooth": "Lower second molar tooth.l"}


def tooth_faces(src):
    o = R.by[src]
    a = o["offset"] + o["vcount"] * 24
    return np.frombuffer(R.raw[a:a + o["tcount"] * 12], "<u4").reshape(-1, 3).astype(int)


P.add("Upper third molar tooth", lambda: (third_molar("Upper second molar tooth.l", True), tooth_faces("Upper second molar tooth.l")), "Upper second molar tooth.l",
      "Ultimo dente dell'arcata superiore, detto dente del giudizio. È il più piccolo dei molari superiori, ha spesso tre cuspidi e "
      "radici fuse; può mancare o restare incluso.",
      both_sides=True, source="za", name_it="Terzo molare superiore", name_la="Dens molaris tertius superior", system="Ossa", region="Testa",
      tissue="Tooth")
P.add("Lower third molar tooth", lambda: (third_molar("Lower second molar tooth.l", False), tooth_faces("Lower second molar tooth.l")), "Lower second molar tooth.l",
      "Ultimo dente dell'arcata inferiore, alla base del ramo della mandibola. Spunta di solito fra i 17 e i 25 anni; spesso lo spazio "
      "non basta e il dente resta incluso o erompe solo in parte. Qui il margine del ramo copre in parte la corona.",
      both_sides=True, source="za", name_it="Terzo molare inferiore", name_la="Dens molaris tertius inferior", system="Ossa", region="Testa",
      tissue="Tooth")

# ------------------------------------------------------------------ maxillary sinus


def outer_depth(bone, p, dirs):
    """Distance from p to the outer surface of a bone, met coming from outside."""
    from mathutils import Vector
    out = np.full(len(p), 99.0)
    for u, far in dirs:
        u = unit(A(u, float))
        w = Vector(-u)
        for i, x in enumerate(p):
            h = bone.b.ray_cast(Vector(x + u * far), w)
            out[i] = -3 if h[0] is None or h[3] > far else min(out[i], far - h[3])
    return out


def maxillary_sinus():
    bone = S("Maxilla.l")
    box = (8, -79, 1549), (47, -37, 1586), .8
    roots = union(*[S("Upper %s.l" % n) for n in ("first molar tooth", "second molar tooth", "first premolar", "second premolar")], S("Infra-orbital artery.l"))
    duct = S("Nasolacrimal duct.l").v
    dc = [duct[np.abs(duct[:, 2] - z) < 2].mean(0) for z in np.arange(1556, 1576, 3)]

    def f(p):
        # Floor with the alveolar recess, rounded corners towards the nose.
        d = np.maximum.reduce([13.4 - p[:, 0], 1553.2 + .010 * (p[:, 1] + 54) ** 2 - p[:, 2], p[:, 2] - 1583 + 1.1 * np.maximum(-66 - p[:, 1], 0),
                               .7 * (1572 - p[:, 2] + 14 - p[:, 0]) - 8.5])
        d = np.maximum(d, 3.4 - np.linalg.norm((p[:, None, :] - A(dc)[None]), axis=2).min(1))
        k = np.where(d < 1.5)[0]
        e = outer_depth(bone, p[k], (((0, -1, 0), 40), ((1, -1, 0), 40), ((1, 0, 0), 40), ((0, 0, 1), 30), ((0, 1, 0), 25), ((1, 0, -1), 40),
                                     ((1, 1, 0), 30)))
        d[k] = np.maximum(d[k], .95 - e)
        for i in np.where(d < 1.5)[0]:
            q, n, h = roots.near(p[i])
            d[i] = max(d[i], 1.3 - (h if np.dot(p[i] - q, n) >= 0 else -h))
        # Opening high on the medial wall, into the middle meatus.
        d = blurred(d, *box, 5)
        e = sd_tube([(17.5, -60, 1575.2), (14, -60, 1576.4), (10.6, -59.6, 1577.4)], [2.6, 1.7, 1.5])(p)
        h = np.clip(.5 + .5 * (e - d) / 1.2, 0, 1)
        return e + (d - e) * h - 1.2 * h * (1 - h)
    v, g = isosurface(f, *box)
    v, g = pieces(v, g)[0]
    return smooth(smooth(v, g, 6, .5), g, 4, -.45), g


P.add("Maxillary sinus", maxillary_sinus, "Sinus of frontal bone",
      "Il più grande dei seni paranasali: cavità a piramide nel corpo della mascella, sotto l'orbita. Si apre in alto nel meato nasale "
      "medio; il pavimento è vicino alle radici dei premolari e dei molari superiori.",
      both_sides=True, name_it="Seno mascellare", name_la="Sinus maxillaris", system="Ossa", region="Testa")

# ------------------------------------------------------------------ face


def buccal_fat():
    names = ["Bucinator.l", "Superficial part of masseter.l", "Deep part of masseter.l", "Temporalis muscle.l", "Medial pterygoid muscle.l",
             "Inferior head of lateral pterygoid muscle.l", "Superior head of lateral pterygoid muscle.l", "Zygomaticus major muscle.l",
             "Zygomaticus minor muscle.l", "Levator anguli oris.l", "Risorius muscle.l", "Platysma.l", "Parotid duct.l", "Mandible", "Maxilla.l",
             "Zygomatic bone.l", "Temporal bone.l", "Sphenoid bone", "Masseteric fascia.l", "Superficial layer of temporal fascia.l", "Parotid gland.l",
             "Upper second molar tooth.l", "Lower second molar tooth.l", "Maxillary artery.l"]
    u = union(*[S(n) for n in names])
    skin = union(*[S(n) for n in ("Buccal region.l", "Zygomatic region.l", "Infra-orbital region.l", "Parotideomasseteric region.l", "Temporal region.l")])
    over = union(*[S(n) for n in ("Zygomaticus major muscle.l", "Risorius muscle.l", "Platysma.l", "Masseteric fascia.l")])
    box = (24, -72, 1514), (63, -18, 1610), .85
    # Body in the cheek, then the temporal, deep temporal and pterygoid extensions.
    body = blend(4, sd_ellipsoid((39.0, -52.5, 1536.5), (8.5, 11.5, 15)), sd_ellipsoid((37.5, -43, 1549), (7.5, 9, 10.5)),
                 sd_tube([(38, -44, 1551), (41, -44, 1562), (46, -43, 1574), (51, -42, 1586), (54, -41, 1598)], [6.5, 6, 5.5, 5.2, 3.6]),
                 sd_tube([(37, -41, 1551), (37, -36, 1562), (38, -33, 1572)], [5.5, 5.0, 3.6]),
                 sd_tube([(35, -41, 1546), (33.4, -33, 1546), (32.6, -26, 1544)], [4.8, 3.8, 2.6]))

    def f(p):
        d = body(p)
        for i in np.where(d < 2)[0]:
            q, n, h = u.near(p[i])
            d[i] = max(d[i], .35 - (h if np.dot(p[i] - q, n) >= 0 else -h), 3.4 - skin.near(p[i])[2])
            hit = over.b.ray_cast(tuple(p[i]), (-1, 0, 0), 16)     # it lies under these, not on them
            if hit[0] is not None:
                d[i] = max(d[i], min(hit[3], 1.5))
        return blurred(d + .25 * np.clip(noise(p, 4.0, 11), -1, 1), *box)
    return pieces(*isosurface(f, *box, 4))[0]


P.add("Buccal fat pad", buccal_fat, "Bucinator.l",
      "Cuscinetto di grasso incapsulato, posto fra il muscolo buccinatore e il massetere. Con i suoi prolungamenti sale verso la fossa "
      "temporale; facilita lo scorrimento dei muscoli masticatori e contribuisce al profilo della guancia.",
      both_sides=True, name_it="Corpo adiposo della guancia", name_la="Corpus adiposum buccae", system="Organi",
      region="Testa", tissue="Fat")


def minor_alar():
    """Three small plates in the wing of the nose, behind the major cartilage."""
    out = []
    for c, r, t in (((12.95, -85.0, 1554.6), (.42, 1.6, 1.05), 20), ((12.65, -83.5, 1557.7), (.42, 1.5, 1.1), 35), ((12.55, -82.6, 1560.8), (.4, 1.2, .9), 50)):
        a = np.radians(t)
        out.append(isosurface(sd_ellipsoid(c, r, ((1, .12, -.05), (0, np.cos(a), np.sin(a)), (0, -np.sin(a), np.cos(a)))), A(c) - 2.4, A(c) + 2.4, .2))
    return join(*out)


P.add("Minor alar cartilages", minor_alar, "Major alar cartilage.l",
      "Due-quattro piccole placche di cartilagine nel tessuto fibroso dell'ala del naso, fra la cartilagine alare maggiore e la mascella. "
      "Numero e forma variano molto da persona a persona.",
      both_sides=True, name_it="Cartilagini alari minori", name_la="Cartilagines alares minores", system="Ossa", region="Testa", tissue="Cartilage")


def auricle_plate():
    v, f = [], []
    k = 0
    for n in AUR:
        a, b = R.mesh(n + ".l")
        v.append(a)
        f.append(b + k)
        k += len(a)
    v, f = weld(np.round(np.concatenate(v), 2), np.concatenate(f))
    v = smooth(v, f, 3, .5)
    n = unit(smooth(vnormals(v, f), f, 3))
    v = smooth(v - n * 1.25, f, 5, .5)
    v, f, _ = clip(v, f, v[:, 2] - 1563.5 - .12 * np.maximum(v[:, 1], 0))
    v, f = pieces(v, f)[0]
    m = A([66.3, 4.2, 1574.2])      # the ear canal begins here (outer end of the meatus above)
    v, f = pieces(*clip(v, f, np.linalg.norm((v - m) * [.5, 1, 1], axis=1) - 4.6)[:2])[0]
    return sheet(v, f, 1.0)


P.add("Auricular cartilage", auricle_plate, "Major alar cartilage.l",
      "Lamina unica di cartilagine elastica che dà forma al padiglione auricolare e continua nella cartilagine del meato acustico "
      "esterno. Manca nel lobulo, fatto di cute e tessuto adiposo.",
      both_sides=True, name_it="Cartilagine auricolare", name_la="Cartilago auriculae", system="Ossa", region="Testa", tissue="Cartilage")

def scalp(y, z, gap=.9):
    """Point just outside the deep fascia and the bone, straight out to the left."""
    x = 60.0
    for n in ("Temporoparietalis muscle.l", "Superficial layer of temporal fascia.l", "Temporalis muscle.l", "Temporal bone.l", "Parietal bone.l"):
        if n in R.by:
            h = S(n).b.ray_cast((130, y, z), (-1, 0, 0))
            if h[0] is not None:
                x = max(x, h[0].x)
    return A([x + gap, y, z])


def scalp_rows(rows, ends):
    """Cross lines on the scalp, evened out, then the insertion."""
    g = np.stack([[scalp(y, z) for y, z in r] for r in rows])
    x = g[..., 0]
    for _ in range(3):
        y = x.copy()
        y[1:-1] = .5 * x[1:-1] + .25 * (x[2:] + x[:-2])
        y[:, 1:-1] = .5 * y[:, 1:-1] + .25 * (y[:, 2:] + y[:, :-2])
        x = np.maximum(x, y)
    g[..., 0] = x
    return list(g) + [A(ends)]


P.add("Auricularis superior muscle",
      lambda: strap(scalp_rows([[(y, 1642 - .012 * (y - 6) ** 2) for y in np.linspace(-14, 27, 5)], [(y, 1631) for y in np.linspace(-9.5, 23, 5)],
                                [(y, 1620) for y in np.linspace(-5, 18.5, 5)], [(y, 1610) for y in np.linspace(-1, 14, 5)]],
                               [near("Eminentia fossae triangularis.l", (76, y, 1597)) for y in np.linspace(1.5, 11, 5)]),
                    [.6, 1.1, 1.3, 1.3, .8], 30, 15), "Temporoparietalis muscle.l",
      "Il più grande dei tre muscoli auricolari: sottile ventaglio che dall'aponeurosi epicranica converge sulla parte superiore del "
      "padiglione. Solleva appena il padiglione; nell'uomo la sua azione è spesso trascurabile.",
      both_sides=True, name_it="Auricolare superiore", name_la="Musculus auricularis superior", **MUS)
P.add("Auricularis anterior muscle",
      lambda: strap(scalp_rows([[(-33, z) for z in np.linspace(1603, 1618, 4)], [(-24, z) for z in np.linspace(1600.5, 1612, 4)],
                                [(-14, z) for z in np.linspace(1597.5, 1605, 4)]],
                               [near("Helix.l", (74, -4.4, z)) for z in np.linspace(1593.5, 1597.5, 4)]),
                    [.5, 1.0, 1.1, .7], 24, 11), "Temporoparietalis muscle.l",
      "Il più piccolo dei muscoli auricolari: sottile ventaglio che dal margine laterale dell'aponeurosi epicranica raggiunge la spina "
      "dell'elice. Porta il padiglione in avanti e in alto.",
      both_sides=True, name_it="Auricolare anteriore", name_la="Musculus auricularis anterior", **MUS)


def posterior_auricular():
    out = []
    for z0, z1 in ((1588.5, 1585.5), (1581.5, 1579.5)):
        a = [near("Temporal bone.l", (66, 34, z0 + h)) + [.5, 0, 0] for h in (-2.6, 0, 2.6)]
        m = [A([67.6, 25.5, (z0 + z1) / 2 + h * .9]) for h in (-2.4, 0, 2.4)]
        e = [near("Eminentia conchae.l", (71, 16, z1 + h * .8)) + [1.4, -2.3, 0] for h in (-2.4, 0, 2.4)]
        out.append(strap([a, m, e], [1.0, 1.8, .9], 20, 9, [S("Temporal bone.l")], .1))
    return join(*out)


P.add("Auricularis posterior muscle", posterior_auricular, "Temporoparietalis muscle.l",
      "Due o tre brevi fasci carnosi tesi dalla parte mastoidea dell'osso temporale alla faccia mediale del padiglione, all'altezza della "
      "conca. Porta il padiglione indietro.",
      both_sides=True, name_it="Auricolare posteriore", name_la="Musculus auricularis posterior", **MUS)
P.add("Depressor supercilii",
      lambda: strap([[(9.6, -80.0, 1597.0), (12.0, -78.6, 1597.0)], [(10.0, -85.0, 1603.0), (13.4, -83.6, 1603.0)],
                     [(11.4, -88.0, 1609.0), (16.0, -86.6, 1609.0)], [(13.0, -89.5, 1615.0), (18.6, -88.4, 1615.0)]],
                    [.7, 1.4, 1.4, .6], 22, 9, [S("Frontal bone"), S("Maxilla.l"), S("Corrugator supercilii.l"), S("Nasal bone.l")], .1),
      "Corrugator supercilii.l",
      "Piccolo fascio verticale che dal margine mediale dell'orbita sale alla cute dell'estremità mediale del sopracciglio. Abbassa il "
      "sopracciglio insieme al procero e all'orbicolare dell'occhio.",
      both_sides=True, name_it="Depressore del sopracciglio", name_la="Musculus depressor supercilii", **MUS)
P.add("Transversus menti muscle",
      lambda: strap([[(x, y - 2.0, z + .6), (x, y, z - .6), (x, y + 2.2, z - .4)] for x, y, z in
                     [(-14.5, -71.5, 1498.2), (-8, -76.0, 1496.0), (0, -77.8, 1495.2), (8, -76.0, 1496.0), (14.5, -71.5, 1498.2)]],
                    [.5, 1.1, 1.2, 1.1, .5], 32, 9, [S("Mandible")], .5), "Depressor anguli oris.l",
      "Fascio incostante di fibre superficiali che attraversa la linea mediana sotto il mento e unisce i due muscoli depressori "
      "dell'angolo della bocca.",
      name_it="Trasverso del mento", name_la="Musculus transversus menti", **MUS)


# ---------------------------------- source vessels and nerves put on their course

def swept(name):
    """Centre lines (x, y, z, radius) of a swept source object, one per branch.
    The export keeps its vertices ring after ring."""
    o = R.by[name]
    a, nv, nt = o["offset"], o["vcount"], o["tcount"]
    p = np.frombuffer(R.raw[a:a + nv * 12], "<f4").reshape(-1, 3).astype(float) * 1000
    f = np.frombuffer(R.raw[a + nv * 24:a + nv * 24 + nt * 12], "<u4").reshape(-1, 3).astype(int)
    lab, out = components(nv, f), []
    for k in np.unique(lab):
        i, g = np.flatnonzero(lab == k), (lab[f[:, 0]] == k).sum()
        r = next(r for r in (6, 8, 4, 5, 10, 12) if len(i) % r == 0 and g in (2 * r * (len(i) // r - 1), 2 * r * (len(i) // r - 1) + 2 * (r - 2), 2 * len(i)))
        x = p[i].reshape(-1, r, 3)
        c = x.mean(1)
        out.append(np.c_[c, np.linalg.norm(x - c[:, None], axis=2).mean(1)])
    return out


def course(pts, r, clear=(), gap=.3, step=1.5, rounds=30):
    """Smooth path through `pts` at least radius + gap away from `clear`."""
    p = A(pts, float)
    n = max(6, int(np.linalg.norm(np.diff(p[:, :3], axis=0), axis=1).sum() / step) + 1)
    x = spline(p[:, :3], n)
    rr = np.interp(np.linspace(0, 1, n), np.linspace(0, 1, len(p)), np.broadcast_to(r, (len(p),)))
    for _ in range(rounds):
        x[1:-1] += .25 * ((x[:-2] + x[2:]) / 2 - x[1:-1])
        for i in range(1, n - 1):
            for c in clear:
                q, m, d = c.near(x[i])
                h = d if np.dot(x[i] - q, m) >= 0 else -d
                if -9 < h < rr[i] + gap:
                    x[i] = q + m * (rr[i] + gap)
    return np.c_[x, rr]


def decimate(v, f, faces):
    bm = bmesh.new()
    vs = [bm.verts.new(p) for p in v]
    for t in f:
        try:
            bm.faces.new([vs[i] for i in t])
        except ValueError:
            pass
    me = bpy.data.meshes.new("d")
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new("d", me)
    bpy.context.collection.objects.link(ob)
    ob.modifiers.new("d", "DECIMATE").ratio = min(1.0, faces / max(1, len(f)))
    ev = ob.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    ev.calc_loop_triangles()
    w = A([p.co[:] for p in ev.vertices], float)
    g = A([t.vertices[:] for t in ev.loop_triangles], int)
    bpy.data.objects.remove(ob)
    return w, g


def swept_tree(cs, sides=8):
    return join(*[tube(c[:, :3], np.maximum(c[:, 3], .1), sides, max(.5, min(1.6, 2.2 * c[:, 3].mean()))) for c in cs])


def optic_nerve():
    """The source nerve ran on into the vitreous body: cut at the disc."""
    return cut(*R.mesh("Optic nerve (II).l"), EC + NERVE * 12.75, NERVE)


P.add("Optic nerve (II)", optic_nerve, "Optic nerve (II).l",
      "Porta al cervello i segnali della retina. Nasce dal disco ottico, attraversa la sclera e l'orbita, entra nel cranio per il canale ottico e "
      "raggiunge il chiasma, dove metà delle sue fibre passa al lato opposto. È lungo circa 5 cm ed è rivestito dalle meningi.",
      both_sides=True, source="za", replaces=["Optic nerve (II).l"], name_it="Nervo ottico (II)", name_la="Nervus opticus (II)", region="Testa")


def trochlear():
    stem = [S(n) for n in ("Midbrain.l", "Pons.l", "Base of peduncle.l", "Superior cerebellar peduncle.l", "Inferior colliculus.l")]
    v = weld(*R.mesh("Trochlear nerve (IV).l"))[0]
    old = [v[np.abs(v[:, 1] - y) < 2.2].mean(0) for y in np.arange(-24, -49, -4.0)]
    c = course(np.vstack([[(2.6, 20.6, 1602.6), (7.5, 17.6, 1603.5), (11.5, 12.2, 1603.6), (15.9, 7.6, 1603), (17.6, 2.5, 1602.3), (16.4, -3, 1601), (16.4, -8.5, 1599.6),
                           (17.6, -14.5, 1598.6), (17.2, -20, 1597.7)], old, [v[v[:, 1] < -50].mean(0)]]), .42, stem, .7)
    return tube(c[:, :3], c[:, 3], 10, 1.2)


if want("Trochlear nerve"):
    P.add("Trochlear nerve (IV)", trochlear, "Trochlear nerve (IV).l",
          "Il più sottile dei nervi cranici e l'unico che esce dalla faccia posteriore del tronco encefalico, sotto il collicolo inferiore. Gira attorno al mesencefalo, percorre "
          "la parete del seno cavernoso, entra nell'orbita per la fessura orbitaria superiore e muove il muscolo obliquo superiore.",
          both_sides=True, source="za", replaces=["Trochlear nerve (IV).l"], name_it="Nervo trocleare (IV)", name_la="Nervus trochlearis (IV)", region="Testa")


def retinal_artery():
    """The branches of the source lay in the sclera and started beside the nerve:
    here they lie on the inner face of the retina and start from the disc."""
    L = swept("Central retinal artery.l")
    hub = unit(A([26.6, -50.4, 1590.6]) - EC)
    axis = unit(np.cross(hub, NERVE))
    ang = np.arccos(hub @ NERVE)

    def lay(c):
        d = unit(c[:, :3] - EC)
        far = np.arccos(np.clip(d @ hub, -1, 1))
        t = (ang * np.clip(1 - far / 1.3, 0, 1) ** 1.2)[:, None]        # the shift fades away from the disc
        d = d * np.cos(t) + np.cross(axis, d) * np.sin(t) + axis * (d @ axis)[:, None] * (1 - np.cos(t))
        a = np.arccos(np.clip(d @ FOVEA, -1, 1))        # no vessels on the fovea
        side = unit(d - FOVEA * (d @ FOVEA)[:, None])
        b = a + .17 * np.exp(-(a / .2) ** 2)
        d = FOVEA * np.cos(b)[:, None] + side * np.sin(b)[:, None]
        r = np.clip(c[:, 3], .05, .16)
        return np.c_[EC + unit(d) * (9.98 - r)[:, None], r]
    out = []
    for c in L:
        k = np.linalg.norm(c[:, :3] - EC, axis=1) < 13.8
        if k.sum() > 2:
            out.append(lay(c[k]))
    t = L[0]
    t = t[np.linalg.norm(t[:, :3] - EC, axis=1) > 24.5][:, :3]
    on = lambda d, off: EC + NERVE * d + A([.25, .1, off])  # noqa: E731
    c = np.vstack([t[::3], [on(20.8, -1.3), on(18.6, -.35), on(16, -.2), on(13, -.15), on(10.6, -.05), on(9.8, 0)]])
    out.append(np.c_[spline(c, 40), np.linspace(.3, .16, 40)])
    return swept_tree(out, 6)


if want("Central retinal artery"):
    P.add("Central retinal artery", retinal_artery, "Central retinal artery.l",
          "Sottile ramo dell'arteria oftalmica che entra nel nervo ottico circa un centimetro dietro il bulbo e ne percorre il centro. Dal disco ottico si divide in rami che si "
          "allargano sulla faccia interna della retina, risparmiando la fovea. È un'arteria terminale: se si chiude, l'occhio perde la vista.",
          both_sides=True, source="za", replaces=["Central retinal artery.l"], parent="Ophthalmic artery.l", name_it="Arteria centrale della retina", name_la="Arteria centralis retinae", region="Testa")

MAX_BONE = ["Maxilla.l", "Sphenoid bone", "Palatine bone.l"]


def off_sinus(c, sinus):
    """Teeth branches: in the bony wall round the sinus, not in the air."""
    x = c[:, :3].copy()
    for _ in range(12):
        for i, p in enumerate(x):
            q, m, d = sinus.near(p)
            h = d if np.dot(p - q, m) >= 0 else -d
            if h < c[i, 3] + .15:
                x[i] = q + m * (c[i, 3] + .15)
        x[1:-1] = .6 * x[1:-1] + .2 * (x[2:] + x[:-2])
    for i, p in enumerate(x):
        q, m, d = sinus.near(p)
        if np.dot(p - q, m) < 0 or d < c[i, 3] + .1:
            x[i] = q + m * (c[i, 3] + .1)
    return np.c_[x, c[:, 3]]


def maxillary_artery(sinus):
    L = swept("Maxillary artery.l")
    io = swept("Infra-orbital artery.l")[0]
    io = io if io[0, 1] > io[-1, 1] else io[::-1]
    main = L[0][L[0][:, 1] > -31]
    bone = [S(n) for n in MAX_BONE]
    end = course(np.vstack([main[-4:, :3], [(32, -34.8, 1574.3), (28.6, -37.6, 1573.4), (25.6, -38.8, 1572.4), (24.2, -38.9, 1571.4)]]), [1.35, 1.3, 1.3, 1.25, 1.2, 1.1, 1.0, .9], bone, .25)
    link = course([end[int(len(end) * .7), :3], (27.8, -40.2, 1576.4), (28.2, -42.6, 1578.0), io[0, :3]], [.8, .8, .8, .8], bone, .1)
    # Anterior alveolar branch: from the infra-orbital canal down the front wall of the sinus.
    q = io[np.abs(io[:, 1] + 61).argmin(), :3]
    m = (sinus.v.min(0) + sinus.v.max(0)) / 2
    d = unit(A([.35, -.93, 0]))
    front = []
    for z in (1570.5, 1567, 1563.5, 1560, 1556.5):
        h = sinus.b.ray_cast(tuple(A([m[0], m[1], z]) + d * 40), tuple(-d), 40)[0]
        if h is not None:
            front.append(A(h) + d * .42)
    f = np.vstack([[q], front, [front[-1] * [1, 1, 0] + [0, 0, 1553.2]]])
    n = len(f)
    f = np.c_[f, np.linspace(.34, .2, n)]
    g = [front[-1] + [0, 0, -1.5], front[-1] + [.6, 3.6, -3.4], front[-1] + [.8, 7.0, -4.4]]
    g = off_sinus(np.c_[A(g), [.22, .18, .14]], sinus)
    return swept_tree([np.vstack([main[:-4], end]), link, np.vstack([f[:1], off_sinus(f[1:], sinus)]), g], 10)


def posterior_alveolar(sinus):
    """On the back of the maxilla, then through the bone to the molar roots."""
    L = swept("Maxillary artery.l")
    bone = [S("Maxilla.l")]
    a = course([(33.0, -34.2, 1574.4), (33.4, -36.6, 1571), (32.4, -39.6, 1566.5), (31.2, -42.4, 1562), (30.6, -44.2, 1558.6)], [.6, .55, .5, .5, .45], bone, .12)
    low = L[4][L[4][:, 2] < 1553]
    b = np.vstack([[[*a[-1, :3], .42], [29.6, -45, 1556, .42], [28.2, -46.2, 1553.8, .4]], low])
    return swept_tree([a, *[off_sinus(c, sinus) for c in (b, L[5], L[6])]], 8)


def new_sinus():
    p = [p for p in P.list if p["name"] == "Maxillary sinus.l"]
    return Surf(p[0]["v"], p[0]["f"]) if p else Surf(*maxillary_sinus())


if want("Maxillary artery", "Posterior superior alveolar artery"):
    MSIN = new_sinus()
    P.add("Maxillary artery", lambda: maxillary_artery(MSIN), "Maxillary artery.l",
          "Ramo terminale maggiore della carotide esterna. Passa dietro il collo della mandibola, attraversa la fossa infratemporale ed entra nella fossa pterigopalatina, dietro la "
          "parete posteriore del seno mascellare. Irrora denti, muscoli masticatori, palato, cavità nasali e dura madre.",
          both_sides=True, source="za", replaces=["Maxillary artery.l"], parent="External carotid artery.l", name_it="Arteria mascellare", name_la="Arteria maxillaris", region="Testa")
    P.add("Posterior superior alveolar artery", lambda: posterior_alveolar(MSIN), "Posterior superior alveolar artery.l",
          "Ramo dell'arteria mascellare che scende sulla faccia esterna del tuber della mascella ed entra nell'osso con sottili rami per i molari superiori, la gengiva e il seno mascellare.",
          both_sides=True, source="za", replaces=["Posterior superior alveolar artery.l"], parent="Maxillary artery.l", name_it="Arteria alveolare superiore posteriore",
          name_la="Arteria alveolaris superior posterior", region="Testa")


def laryngopharynx():
    """Back and side walls inside the constrictors, the piriform recesses beside
    the larynx and the mucosa behind arytenoids and cricoid cartilage. In front
    it is open: there lies the inlet of the larynx."""
    wall = union(*[S(n) for n in ("Inferior pharyngeal constrictor.l", "Middle pharyngeal constrictor.l", "Palatopharyngeus muscle.l", "Stylopharyngeus muscle.l", "Thyroid cartilage")])
    core = [S(n) for n in ("Cricoid cartilage", "Arytenoid cartilage.l", "Transverse arytenoid muscle", "Corniculate cartilage.l", "Lateral crico-arytenoid muscle.l",
                           "External part of thyro-arytenoid muscle.l", "Thyro-epiglottic part of thyro-arytenoid muscle.l", "Ary-epiglottic part of oblique arytenoid muscle.l", "Epiglottis")]
    core = union(*core)
    box = (-16.5, -23, 1473), (16.5, 2.5, 1511.5), .5
    zz = [1470, 1476, 1482, 1488, 1494, 1500, 1506, 1514]

    def f(p):
        q = p * [1, 1, 1]
        q[:, 0] = np.abs(q[:, 0])
        z = q[:, 2]
        a = np.interp(z, zz, [8.0, 9.0, 12.5, 13.5, 14.0, 14.4, 14.4, 14.0])
        yb = np.interp(z, zz, [.2, -.8, -3.6, -5.4, -6.6, -7.6, -8.5, -9.4])
        yf = np.interp(z, zz, [-4.5, -7.0, -14.0, -17.5, -19.5, -20.0, -17.5, -14.0])
        # A round-cornered slot: flat behind the cricoid, deeper higher up.
        cy, h = (yb + yf) / 2, (yb - yf) / 2
        k = np.minimum(h, 5.0)
        u = np.stack([q[:, 0] - (a - k), np.abs(q[:, 1] - cy) - (h - k)], 1)
        d = np.linalg.norm(np.maximum(u, 0), axis=1) + np.minimum(u.max(1), 0) - k
        for i in np.where(d < 2.5)[0]:
            y, n, t = wall.near(q[i])
            d[i] = max(d[i], .45 - (t if np.dot(q[i] - y, n) >= 0 else -t))
            y, n, t = core.near(q[i])
            t = t if np.dot(q[i] - y, n) >= 0 else -t
            d[i] = max(d[i], .45 - t)
        d = blurred(np.clip(d, -4, 4), *box, 2, 9)
        n = np.ceil((A(box[1]) - A(box[0])) / box[2]).astype(int) + 1
        d = d / np.clip(np.linalg.norm(np.gradient(d.reshape(n), box[2]), axis=0), .6, 4).ravel()      # true distance on sloping walls too
        g = np.abs(d + .15) - .45
        # Open in front, between the folds, above the arytenoids.
        door = np.minimum(np.interp(z, zz, [0, 0, 7.4, 9.0, 9.6, 10.4, 11.0, 12.0]) - q[:, 0], np.interp(z, zz, [-9, -9, -7.2, -8.6, -9.8, -11.0, -12.0, -12.0]) - q[:, 1])
        return np.maximum(np.maximum(g, np.maximum(1474.6 - z, z - 1509.6)), np.where(z > 1481.5, door, -5))
    return decimate(*pieces(*isosurface(f, *box, 3))[0], 18000)


if want("Laryngopharynx"):
    P.add("Laryngopharynx", laryngopharynx, "Laryngopharynx",
          "Parte inferiore della faringe, dietro la laringe: dal margine superiore dell'epiglottide al margine inferiore della cartilagine cricoide, dove continua nell'esofago. Davanti si apre "
          "l'ingresso della laringe; ai suoi lati la mucosa forma i recessi piriformi.",
          replaces=["Laryngopharynx"], name_it="Laringofaringe", name_la="Pars laryngea pharyngis", region="Collo", system="Organi", tissue="Mucosa")


def write():
    """`P.write()`, then the root share of the third molars: the packer reads
    it from the block of the second molars in raw/tissue.raw, one byte per
    vertex, so these two teeth are written with the vertices of the original."""
    for p in P.list:
        src = MOLARS.get(p["base"])
        if src:
            v, f = third_molar(src, p["base"].startswith("Upper")), tooth_faces(src)
            p["v"], p["f"] = (v, f) if p["side"] == "l" else (v * [-1, 1, 1], f[:, ::-1])
    code, leave = [], os._exit
    os._exit = code.append      # P.write() ends the process; not yet
    P.write()
    path = os.path.join(P.out, "manifest.json")
    with open(path, encoding="utf-8") as fh:
        man = json.load(fh)
    for o in man["objects"]:
        if o["base"] in MOLARS:
            o["tissue"] = R.by[MOLARS[o["base"]]]["tissue"]
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    sys.stdout.flush()
    leave(code[0])


write()

"""Hand and elbow parts for tools/model_original.py (same rules: textbook
anatomy on Z-Anatomy geometry, no other model used).

Per finger, a local frame is taken at any station along the bones: axis `a`
(distal), `p` (palmar: from the bone to the flexor tendons) and `r` (across).
* annular pulleys: the shortest path around the real tendon section, from one
  side of the bone to the other (A2, A4 on the shafts, A1, A3, A5 at the joints);
* palmar plates of the metacarpophalangeal joints: between bone and tendon;
* extensor expansion: hood over the proximal phalanx, two lateral bands and
  the terminal tendon (the central band is the Z-Anatomy extensor tendon);
* bicipital aponeurosis: from the biceps tendon to the forearm fascia.
"""

import numpy as np
from mathutils import Vector

FINGERS = [
    # ordinal, English, "of the ..." in Italian, Latin genitive
    ("first", "thumb", "del pollice", "pollicis"),
    ("second", "index finger", "dell'indice", "indicis"),
    ("third", "middle finger", "del medio", "digiti medii"),
    ("fourth", "ring finger", "dell'anulare", "digiti anularis"),
    ("fifth", "little finger", "del mignolo", "digiti minimi"),
]
FDP = "Flexor digitorum profundus.l"
FDS = "Humero-ulnar head of flexor digitorum superficialis.l"
ED = "Extensor digitorum.l"
LIKE = "Collateral metacarpophalangeal ligaments.l"

PULLEY_TEXT = {
    1: "Primo anello della guaina dei flessori, davanti all'articolazione metacarpofalangea e fissato alla sua placca "
       "palmare. È la puleggia che, ispessita, blocca il tendine nel dito a scatto.",
    2: "Anello largo e robusto sulla falange prossimale, fissato direttamente all'osso. Con la A4 è la puleggia più "
       "importante: tiene i tendini flessori aderenti alla falange. È quella che si lesiona più spesso nell'arrampicata.",
    3: "Anello stretto davanti all'articolazione interfalangea prossimale, fissato alla placca palmare.",
    4: "Anello sulla parte centrale della falange media, fissato all'osso. Con la A2 impedisce al tendine flessore "
       "profondo di allontanarsi dal dito (effetto corda d'arco).",
    5: "Anello sottile davanti all'articolazione interfalangea distale, fissato alla placca palmare. Vi passa solo il "
       "tendine del flessore profondo.",
}


def unit(v):
    v = np.asarray(v, float)
    return v / max(np.linalg.norm(v), 1e-12)


def hull(pts):
    """Convex hull (counter-clockwise) of 2D points."""
    pts = sorted(set(map(tuple, np.round(pts, 5))))

    def half(it):
        out = []
        for q in it:
            while len(out) > 1 and ((out[-1][0] - out[-2][0]) * (q[1] - out[-2][1])
                                    - (out[-1][1] - out[-2][1]) * (q[0] - out[-2][0])) <= 0:
                out.pop()
            out.append(q)
        return out[:-1]
    return np.array(half(pts) + half(reversed(pts)))


def section(surf, c, a, radius):
    """Points where the plane (c, a) cuts the surface, within `radius` of c."""
    t = surf.v[surf.f]
    t = t[np.linalg.norm(t.mean(1) - c, axis=1) < radius + 12]
    out = []
    if len(t):
        d = (t - c) @ a
        for i, j in ((0, 1), (1, 2), (2, 0)):
            k = d[:, i] * d[:, j] < 0
            w = d[k, i] / (d[k, i] - d[k, j])
            out.append(t[k, i] + w[:, None] * (t[k, j] - t[k, i]))
    q = np.concatenate(out) if out else np.zeros((0, 3))
    return q[np.linalg.norm(q - c, axis=1) < radius]


class Finger:
    def __init__(self, R, kit, i, tendons, dorsal=None):
        w = FINGERS[i][0]
        names = ["%s metacarpal bone.l" % w.capitalize()] + [
            "%s phalanx of %s finger of hand.l" % (p, w) for p in ("Proximal", "Middle", "Distal")
            if not (p == "Middle" and i == 0)]
        self.bones = [R.surf(n) for n in names]
        self.all = kit.union(*self.bones)
        self.tendons, self.dorsal = tendons, dorsal
        j = []
        for x, y in zip(self.bones, self.bones[1:]):
            d = np.linalg.norm(x.v[:, None] - y.v[None], axis=2)
            j.append((x.v[d.min(1) < 4].mean(0) + y.v[d.min(0) < 4].mean(0)) / 2)
        first, last = self.bones[0].v, self.bones[-1].v
        j.insert(0, first[np.argmax(np.linalg.norm(first - j[0], axis=1))])
        j.append(last[np.argmax(np.linalg.norm(last - j[-1], axis=1))])
        self.j = j  # base of metacarpal, MCP, (PIP), DIP, tip

    def at(self, bone, u=0.0, mm=0.0):
        """Frame at fraction u (plus mm) of bone 0 = metacarpal, 1 = proximal phalanx, ..."""
        a0 = unit(self.j[bone + 1] - self.j[bone])
        c = self.j[bone] + (self.j[bone + 1] - self.j[bone]) * u + a0 * mm
        # Near a joint the axis turns gradually from one bone to the next.
        a = a0
        for k in range(1, len(self.j) - 1):
            d = np.dot(c - self.j[k], a0)
            if abs(d) < 6:
                x, y = unit(self.j[k] - self.j[k - 1]), unit(self.j[k + 1] - self.j[k])
                w = (d + 6) / 12
                a = unit(x * (1 - w) + y * w)
        b = section(self.all, c, a, 13)
        if len(b):
            c = (b.min(0) + b.max(0)) / 2
            c = c - a * np.dot(c - b.mean(0), a)
        t = np.concatenate([section(s, c, a, 15) for s in self.tendons])
        p = (t.mean(0) if len(t) else c + np.array([0, -1, 0])) - c
        p = unit(p - a * np.dot(p, a))
        return c, a, p, np.cross(a, p), b, t

    def outer(self, c, d, target=None, reach=16.0):
        """Bone surface point seen from outside along -d."""
        h = (target or self.all).b.ray_cast(Vector(c + d * reach), Vector(-d))
        return np.array(h[0]) if h[0] is not None else c + d * 4


def chain(pts2, left, right, n, up):
    """Hull path from `left` to `right` through the side where up is largest."""
    h = hull(np.vstack([pts2, left, right]))
    i = int(np.argmin(np.linalg.norm(h - left, axis=1)))
    j = int(np.argmin(np.linalg.norm(h - right, axis=1)))
    k = len(h)
    one = h[[(i + q) % k for q in range((j - i) % k + 1)]]
    two = h[[(i - q) % k for q in range((i - j) % k + 1)]]
    path = one if one[:, 1].max() * up > two[:, 1].max() * up else two
    s = np.r_[0, np.cumsum(np.linalg.norm(np.diff(path, axis=0), axis=1))]
    u = np.linspace(0, s[-1], n)
    return np.stack([np.interp(u, s, path[:, q]) for q in (0, 1)], 1)


def grow(pts2, by):
    """Points moved outwards by `by` (disc offset, enough for a hull)."""
    ang = np.linspace(0, 2 * np.pi, 12, endpoint=False)
    return (pts2[:, None] + by * np.stack([np.cos(ang), np.sin(ang)], 1)[None]).reshape(-1, 2)


def best(make, options, good=45):
    """First variant without a crease, else the smoothest one. Low-poly bones
    have sharp edges; moving a part by a millimetre is enough to miss them."""
    found = None
    for o in options:
        m = make(o)
        if found is None or m[2]["fold_deg"] < found[2]["fold_deg"]:
            found = m
        if found[2]["fold_deg"] <= good:
            break
    return found


def shifted(stations, mm):
    return [(s[0], s[1], (s[2] if len(s) > 2 else 0) + mm) for s in stations]


def pulley(kit, f, stations, thick):
    fr = [f.at(*st) for st in stations]
    flat = [np.stack([(b - c) @ r, (b - c) @ p], 1) for c, a, p, r, b, t in fr]
    ends = np.array([[b2[np.argmax(b2 @ np.array([sg * .75, .66]))] for sg in (-1, 1)] for b2 in flat])
    # Straight attachment lines: bumps of the bone must not crease the ring.
    ends = .25 * ends + .75 * ends.mean(0)
    rows = []
    for (c, a, p, r, b, t), e in zip(fr, ends):
        t2 = np.stack([(t - c) @ r, (t - c) @ p], 1)
        path = chain(grow(t2, thick / 2 + .35), e[0], e[1], 11, 1)
        rows.append(c + path[:, :1] * r + path[:, 1:] * p)
    rails = [list(x) for x in np.array(rows).transpose(1, 0, 2)]
    return kit.band(rails, thick, [f.all] + f.tendons, (f.all, f.all), fr[len(fr) // 2][2], rows=34, cols=11)


def plate(kit, f, width, thick, tip=3.6):
    """Palmar plate of the MCP joint: phalanx base (distal) to metacarpal head."""
    rails = []
    for st in ((1, 0, tip), (1, 0, 1.0), (0, 1, -3.0), (0, 1, -7.0), (0, 1, -10.5)):
        c, a, p, r, b, t = f.at(*st)
        rails.append([f.outer(c + r * x, p) + p * (thick / 2 + .15) for x in (-width / 2, 0, width / 2)])
    return kit.band(rails, thick, [f.all], (f.all, f.all), p, rows=24, cols=13, snap=(True, False))


def join(meshes):
    v, f, k, info = [], [], 0, {}
    for m in meshes:
        v.append(m[0])
        f.append(m[1] + k)
        k += len(m[0])
        info["fold_deg"] = max(info.get("fold_deg", 0), m[2].get("fold_deg", 0))
    return np.concatenate(v), np.concatenate(f), info


def expansion(kit, f):
    keep = [f.all, f.dorsal]
    # Hood: around the back of the finger, narrowing distally.
    def hood(mm):
        rows = []
        for st, reach in (((0, 1, -4), .30), ((1, 0, 2), .22), ((1, .22), .05), ((1, .40), -.28), ((1, .55), -.62)):
            c, a, p, r, b, t = f.at(*shifted([st], mm)[0])
            e = section(f.dorsal, c, a, 14)
            b2 = np.stack([(b - c) @ r, (b - c) @ p], 1)
            pts = grow(np.vstack([b2, np.stack([(e - c) @ r, (e - c) @ p], 1)]) if len(e) else b2, .75)
            rim = grow(b2, .75)
            ends = [rim[np.argmax(rim @ np.array([sg * np.sqrt(1 - reach ** 2), reach]))] for sg in (-1, 1)]
            path = chain(pts, ends[0], ends[1], 15, -1)
            rows.append(c + path[:, :1] * r + path[:, 1:] * p)
        rails = [list(x) for x in np.array(rows).transpose(1, 0, 2)]
        return kit.band(rails, .7, keep, (f.all, f.all), -p, rows=40, cols=19, snap=(False, False))
    parts = [best(hood, (0, -1, 1, -2, 2, 3))]

    def dorsal_point(st, deg, lift):
        c, a, p, r, b, t = f.at(*st)
        d = np.cos(np.radians(deg)) * -p + np.sin(np.radians(deg)) * r
        side = np.cos(np.radians(deg)) * r + np.sin(np.radians(deg)) * p
        q = f.outer(c, d)
        return q + d * lift, side, d

    for sg in (-1, 1):
        def lateral(o, sg=sg):
            lift, k = o
            rails = []
            for st, deg, w in (((1, .42), 72, 2.4), ((1, .70), 66, 2.4), ((2, 0, 0), 56, 2.4), ((2, .28), 40, 2.3),
                               ((2, .55), 17, 2.2), ((2, .72), 9, 2.2)):
                q, side, d = dorsal_point(st, sg * deg * k, lift)
                rails.append([q - side * w / 2, q, q + side * w / 2])
            return kit.band(rails, .8, [f.all], (f.all, f.all), d, rows=40, cols=9, snap=(False, False))
        parts.append(best(lateral, [(h, k) for k in (1, .9, 1.1, .8) for h in (.8, 1.1, 1.4)]))

    def terminal(o):
        mm, start, lift = o
        rails = []
        for st, w in (((2, start), 4.2), ((2, start + .18), 4.4), ((3, 0, 0), 4.6), ((3, 0, mm), 4.6)):
            q, side, d = dorsal_point(st, 0, lift)
            rails.append([q - side * w / 2, q, q + side * w / 2])
        return kit.band(rails, .8, [f.all], (f.all, f.all), d, rows=22, cols=11, snap=(False, True))
    parts.append(best(terminal, [(m, u, h) for h in (.7, 1.0, 1.3) for u in (.66, .60, .70) for m in (3.5, 2.5, 4.5)]))
    if max(m[2]["fold_deg"] for m in parts) > 50:
        print("  creases (hood, lateral bands, terminal):", [m[2]["fold_deg"] for m in parts])
    return join(parts)


def build(R, add, kit):
    fdp, fds, ed = R.surf(FDP), R.surf(FDS), R.surf(ED)
    thumb = Finger(R, kit, 0, [R.surf("Flexor pollicis longus.l")])
    fingers = [thumb] + [Finger(R, kit, i, [fdp, fds], ed) for i in range(1, 5)]

    for i in range(1, 5):
        f = fingers[i]
        _, en, it, _ = FINGERS[i]
        small = .85 if i == 4 else 1.0
        spec = {
            1: ([(0, 1, -4.5 * small), (0, 1, -1.5), (1, 0, 2.0 * small)], .9),
            2: ([(1, .20), (1, .31), (1, .42), (1, .54)], 1.0),
            3: ([(1, 1, -1.7), (1, 1, 0), (2, 0, 1.5)], .7),
            4: ([(2, .42), (2, .56), (2, .70)], .9),
            5: ([(2, 1, -1.8), (2, 1, -.5), (2, 1, .8)], .6),
        }
        for n, (stations, thick) in spec.items():
            add("A%d pulley of %s" % (n, en), lambda f=f, s=stations, t=thick: best(
                lambda mm: pulley(kit, f, shifted(s, mm), t), (0, -.5, .5, -1, 1, -1.5, -2, -2.5, -3)), LIKE,
                PULLEY_TEXT[n], side="l", name_it="Puleggia A%d %s" % (n, it), group="Annular part of fibrous sheath",
                keepout=[fdp, fds])
    for i, f in enumerate(fingers):
        _, en, it, la = FINGERS[i]
        width = (9.5, 9.0, 9.5, 8.5, 7.5)[i]
        add("Palmar plate of metacarpophalangeal joint of %s" % en,
            lambda f=f, w=width: best(
                lambda o: plate(kit, f, w * o[0], 1.6, o[1]),
                [(k, t) for k in (1, .92, .84) for t in (3.6, 3.0, 4.2, 2.4, 4.8)]), LIKE,
            "Piastra di fibrocartilagine davanti all'articolazione metacarpofalangea: robusta dove si fissa alla falange "
            "prossimale, sottile verso il metacarpo. Impedisce l'iperestensione e fa da fondo al canale dei tendini "
            "flessori.", side="l", name_it="Placca palmare dell'articolazione metacarpofalangea %s" % it,
            name_la="Ligamentum metacarpophalangeum palmare %s" % la, group="Palmar metacarpophalangeal ligaments",
            keepout=f.tendons)
    for i in range(1, 5):
        _, en, it, la = FINGERS[i]
        add("Extensor expansion of %s" % en, lambda f=fingers[i]: expansion(kit, f), LIKE,
            "Cappuccio fibroso sul dorso del dito, formato dal tendine estensore e dalle fibre di interossei e lombricali. "
            "Le due bande laterali si uniscono sulla falange media e raggiungono la falange distale: così gli stessi "
            "muscoli flettono la metacarpofalangea ed estendono le interfalangee.", side="l",
            name_it="Espansione degli estensori %s" % it, name_la="Aponeurosis extensoria %s" % la,
            group="Extensor expansion of hand")

    # ------------------------------------------------------------------ elbow
    bic, fas = R.surf("Long head of biceps brachii.l"), R.surf("Antebrachial fascia.l")
    under = [R.surf(n) for n in ("Superficial head of pronator teres.l", "Flexor carpi radialis.l", "Brachialis muscle.l")]
    front = kit.union(bic, *under)

    def skin(x, z, target):
        h = target.b.ray_cast(Vector((x, -80, z)), Vector((0, 1, 0)))
        return np.array(h[0]) if h[0] is not None else None

    def aponeurosis():
        def line(x, z, w, d, target, lift):
            d = unit(d)
            out = []
            for s in np.linspace(-.5, .5, 5):
                q = np.array([x, 0, z]) + d * w * s
                h = skin(q[0], q[2], target)
                out.append(h - np.array([0, lift, 0]) if h is not None else None)
            good = [q for q in out if q is not None]
            y = np.mean([q[1] for q in good])
            return [q if q is not None else np.array([x + d[0] * w * s, y, z + d[2] * w * s])
                    for q, s in zip(out, np.linspace(-.5, .5, 5))]
        rails = [line(219, 1108, 13, (-.1, 0, 1), bic, 0), line(215.5, 1100, 18, (-.25, 0, 1), front, 1.0),
                 line(210.5, 1089, 25, (-.42, 0, 1), front, 1.3), line(206, 1078, 32, (-.6, 0, 1), fas, 0)]
        return kit.band(rails, .9, [bic] + under, (bic, fas), (0, -1, 0), rows=34, cols=25)
    add("Bicipital aponeurosis", aponeurosis, LIKE,
        "Lamina fibrosa che si stacca dal tendine del bicipite e scende verso l'interno fino alla fascia "
        "dell'avambraccio, sopra i muscoli che nascono dall'epicondilo mediale. Distribuisce la trazione del bicipite "
        "e copre l'arteria brachiale e il nervo mediano al gomito.", side="l", name_it="Aponeurosi bicipitale",
        name_la="Aponeurosis bicipitalis", keepout=[bic] + under)

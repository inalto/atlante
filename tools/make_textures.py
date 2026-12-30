"""Draws the tissue textures of the realistic 3D look (original work, no photo
or third-party texture used). Any Python with numpy, e.g. Blender's:

    <blender>/5.3/python/bin/python.exe tools/make_textures.py [--out assets/textures] [--only muscle]

Every tissue gives two seamless 512x512 PNG:
  <name>_color.png    RGB colour factor (0.5 = unchanged), A = cavity (1 = open)
  <name>_surface.png  grey = height, alpha = roughness; the program works out
                      the bump from the height (strength: LAYERS in material.rs)
Sizes in the comments are millimetres at the tile of the main user of the layer
(table MATERIALS in material.rs). v (down the image) runs along the fibres, or
is vertical where a texture is projected. In "muscle", roughness above 0.5
marks the pale connective tissue between the fascicles.
reflection.png holds the studio light seen by the glossy surfaces: a sphere map
in view space, five blur levels from sharp (256 px) to very rough (16 px)
stacked top to bottom, sqrt-encoded, x4.
"""

import argparse
import os
import struct
import zlib
from concurrent.futures import ProcessPoolExecutor

import numpy as np

N = 512
Y, X = np.meshgrid(np.arange(N) / N, np.arange(N) / N, indexing="ij")
RNG = np.random.default_rng(20261229)


def write_png(path, a):
    """8-bit PNG, every row with the filter that leaves the smallest numbers."""
    a = np.clip(np.round(a * 255), 0, 255).astype(np.uint8)
    h, w, c = a.shape
    x = a.reshape(h, -1).astype(np.int16)
    left = np.pad(x, ((0, 0), (c, 0)))[:, :-c]
    up = np.pad(x, ((1, 0), (0, 0)))[:-1]
    corner = np.pad(left, ((1, 0), (0, 0)))[:-1]
    p = left + up - corner
    pa, pb, pc = np.abs(p - left), np.abs(p - up), np.abs(p - corner)
    paeth = np.where((pa <= pb) & (pa <= pc), left, np.where(pb <= pc, up, corner))
    tries = np.stack([x, x - left, x - up, x - (left + up) // 2, x - paeth]).astype(np.uint8)
    best = np.abs(tries.view(np.int8).astype(int)).sum(2).argmin(0)
    raw = np.empty((h, w * c + 1), np.uint8)
    raw[:, 0] = best
    raw[:, 1:] = tries[best, np.arange(h)]

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {2: 4, 3: 2, 4: 6}[c], 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw.tobytes(), 9)) + chunk(b"IEND", b""))


def noise(fx, fy, slope=1.5, angle=0.0):
    """Periodic noise, about fx cycles across and fy along; std 1. The angle
    (degrees) turns the direction of the streaks."""
    kx = np.fft.rfftfreq(N, 1 / N)[None, :]
    ky = np.fft.fftfreq(N, 1 / N)[:, None]
    c, s = np.cos(np.radians(angle)), np.sin(np.radians(angle))
    k = np.sqrt(((kx * c + ky * s) / fx) ** 2 + ((ky * c - kx * s) / fy) ** 2)
    amp = np.where(k > 0, np.minimum(k, 1) ** 1.0 * np.maximum(k, 1) ** -(slope + 1), 0)
    s = np.fft.rfft2(RNG.standard_normal((N, N))) * amp
    a = np.fft.irfft2(s, (N, N))
    return (a - a.mean()) / a.std()


def spread(n, tries=12):
    """n points, evenly but irregularly spread on the periodic tile."""
    pts = RNG.random((1, 2))
    while len(pts) < n:
        q = RNG.random((tries, 2))
        d = np.abs(q[:, None] - pts[None])
        d = np.minimum(d, 1 - d)
        pts = np.vstack([pts, q[(d ** 2).sum(2).min(1).argmax()]])
    return pts


def window(p, r):
    """Pixels within r of the point p on the periodic tile: index arrays and
    signed distances in x and y."""
    m = int(np.ceil(r * N)) + 1
    ix = int(round(p[0] * N)) + np.arange(-m, m + 1)
    iy = int(round(p[1] * N)) + np.arange(-m, m + 1)
    return np.ix_(iy % N, ix % N), (ix / N - p[0])[None, :], (iy / N - p[1])[:, None]


def cells(n, aspect=1.0, warp=0.0, even=2):
    """Periodic Voronoi: distance to the nearest edge (0..1), cell id and
    distance to the nearest corner. `warp` bends the sides."""
    pts = spread(n, even) if n < 1200 else RNG.random((n, 2))
    d = np.full((3, N, N), 9.0)
    ident = np.zeros((N, N), int)
    r = min(3.2 * np.sqrt(max(aspect, 1 / aspect) / n), .49)
    for i, p in enumerate(pts):
        at, dx, dy = window(p, r)
        e = np.hypot(dx, dy / aspect) * np.sqrt(n / aspect)
        a, b, c = d[0][at], d[1][at], d[2][at]
        new = e < a
        ident[at] = np.where(new, i, ident[at])
        d[2][at] = np.where(e < b, b, np.minimum(c, e))
        d[1][at] = np.where(new, a, np.minimum(b, e))
        d[0][at] = np.minimum(a, e)
    out = np.clip(d[1] - d[0], 0, 1), RNG.random(n)[ident], np.clip(d[2] - d[0], 0, 1)
    if warp:
        dx, dy = warp * noise(5, 5, 2.5), warp * noise(5, 5, 2.5)
        iy, ix = (np.round((Y + dy) * N) % N).astype(int), (np.round((X + dx) * N) % N).astype(int)
        out = tuple(o[iy, ix] for o in out)
    return out


def bundles(n, x):
    """Parallel bundles of varied width: rounded profile, groove, id."""
    w = RNG.uniform(.55, 1.6, n)
    edge = np.r_[0, np.cumsum(w) / w.sum()]
    x = np.mod(x, 1)
    i = np.clip(np.searchsorted(edge, x, "right") - 1, 0, n - 1)
    t = (x - edge[i]) / (edge[i + 1] - edge[i])
    round_ = np.sqrt(np.clip(4 * t * (1 - t), 0, 1))
    return round_, RNG.random(n)[i]


def grow(roots, twigs, step, wander=.35, trunk=5):
    """A vascular tree on the periodic tile, by space colonisation: every free
    point of the tissue calls the nearest branch ahead of it until a twig
    gets there. Returns points, parents and flow (number of twigs fed)."""
    pts, head, parent = [], [], []
    for p in spread(roots, 8):  # a short trunk, so that a tree opens like a fan
        a = RNG.uniform(0, 2 * np.pi)
        for k in range(trunk):
            v = np.array([np.cos(a), np.sin(a)])
            parent.append(len(pts) - 1 if k else -1)
            pts.append(p + v * step * k)
            head.append(v)
            a += .4 * wander * RNG.standard_normal()
    free = spread(twigs, 3)
    wrap = lambda d: d - np.round(d)
    near = np.full(len(free), 9.0)
    who = np.full(len(free), -1)
    fresh = 0
    for _ in range(600):
        if fresh == len(pts) or len(free) == 0:
            break
        d = wrap(free[:, None] - np.array(pts[fresh:])[None])
        ln = np.sqrt((d ** 2).sum(2))
        ahead = (d * np.array(head[fresh:])[None]).sum(2) > -.05 * ln
        old = np.array([parent[i] < 0 or i < roots * trunk and i % trunk < trunk - 2 for i in range(fresh, len(pts))])
        ln = np.where(ahead & ~old[None], ln, 9.0)
        j = ln.argmin(1)
        best = ln[np.arange(len(free)), j]
        who = np.where(best < near, j + fresh, who)
        near = np.minimum(near, best)
        fresh = len(pts)
        keep = near > step * 1.3
        free, near, who = free[keep], near[keep], who[keep]
        for i in np.unique(who[who >= 0]):
            pull = wrap(free[who == i] - pts[i])
            v = (pull / np.linalg.norm(pull, axis=1, keepdims=True)).sum(0)
            v = v / max(np.linalg.norm(v), 1e-9) + .8 * head[i] + wander * RNG.standard_normal(2)
            v /= max(np.linalg.norm(v), 1e-9)
            parent.append(int(i))
            pts.append(pts[i] + v * step)
            head.append(v)
    pts, parent = np.array(pts), np.array(parent)
    # Thorns of one or two steps are no vessels: drop them.
    alive = np.ones(len(pts), bool)
    for _ in range(2):
        kids = np.bincount(parent[alive & (parent >= 0)], minlength=len(pts))
        for i in np.flatnonzero(alive & (kids == 0)):
            chain, q = [i], parent[i]
            while q >= 0 and kids[q] == 1 and len(chain) < 4:
                chain.append(q)
                q = parent[q]
            if q >= 0 and kids[q] > 1 and len(chain) < 4:
                alive[chain] = False
                kids[q] -= 1
    number = np.cumsum(alive) - 1
    parent = np.where(parent[alive] >= 0, number[parent[alive]], -1)
    pts = pts[alive]
    flow = np.zeros(len(pts))
    flow[np.bincount(parent[parent >= 0], minlength=len(pts)) == 0] = 1
    for i in range(len(pts) - 1, -1, -1):
        if parent[i] >= 0:
            flow[parent[i]] += flow[i]
    return pts, parent, flow


def strokes(tree, thin, thick, shift=0.0, power=.45, rise=6, least=0):
    """Draws a tree: 0..1 mask. Widths in tiles, from twig to trunk; `shift`
    draws it beside itself (the companion vein). The trunk fades in: it comes
    up from the depth. Branches that feed fewer than `least` twigs fade out."""
    pts, parent, flow = tree
    # Round the corners.
    p = pts.copy()
    kids = np.zeros_like(p)
    n = np.zeros(len(p))
    has = parent >= 0
    np.add.at(kids, parent[has], pts[has])
    np.add.at(n, parent[has], 1)
    mid = has & (n > 0)
    p[mid] = .4 * pts[mid] + .3 * pts[parent[mid]] + .3 * kids[mid] / n[mid, None]
    age = np.zeros(len(p))
    for i in np.flatnonzero(has):
        age[i] = age[parent[i]] + 1
    top = flow.max()
    w = np.minimum(thin * flow ** power, thick) if top > 1 else np.full(len(p), thin)
    out = np.zeros((N, N))
    for i in np.flatnonzero(has):
        a, b = p[parent[i]], p[i]
        u = b - a
        ln = np.linalg.norm(u)
        if ln < 1e-9:
            continue
        side = np.array([-u[1], u[0]]) / ln * shift
        a, wa, wb = a + side, w[parent[i]], w[i]
        if parent[parent[i]] < 0:
            wa = wb
        at, dx, dy = window(a + u / 2, ln / 2 + max(wa, wb) + 1.5 / N)
        t = np.clip(((dx + u[0] / 2) * u[0] + (dy + u[1] / 2) * u[1]) / ln ** 2, 0, 1)
        d = np.hypot(dx + u[0] / 2 - t * u[0], dy + u[1] / 2 - t * u[1])
        r = (wa + (wb - wa) * t) / 2
        # Thinner than a pixel: paler, not wider.
        ink = np.clip((r - d) * N + .5, 0, 1) * np.minimum(r * 2 * N, 1) * np.clip((age[i] - 1 + t) / rise, 0, 1)
        if least:
            ink = ink * np.clip(flow[i] / least, 0, 1) ** 2
        out[at] = np.maximum(out[at], ink)
    return out


def dots(n, r0, r1, soft=.5, stretch=1.0):
    """Round spots of random radius (in tiles): 0..1."""
    out = np.zeros((N, N))
    for p in RNG.random((n, 2)):
        r, s = RNG.uniform(r0, r1), RNG.uniform(1, stretch)
        at, dx, dy = window(p, r * s * 1.4 + 1 / N)
        out[at] = np.maximum(out[at], smooth(1.35, soft, np.hypot(dx, dy / s) / r))
    return out


def norm01(h):
    lo, hi = np.percentile(h, [.5, 99.5])
    return np.clip((h - lo) / (hi - lo), 0, 1)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def blur(h, sigma):
    """Periodic Gaussian blur, sigma in tiles."""
    kx, ky = np.fft.rfftfreq(N, 1 / N)[None, :], np.fft.fftfreq(N, 1 / N)[:, None]
    return np.fft.irfft2(np.fft.rfft2(h) * np.exp(-2 * (np.pi * sigma) ** 2 * (kx ** 2 + ky ** 2)), (N, N))


def save(out, name, height, color, rough, cavity=1.0):
    # Dark only where lower than the surroundings, not in broad hollows.
    cav = np.clip(1 - cavity * smooth(.02, .5, blur(height, .02) - height), 0, 1)
    write_png(os.path.join(out, name + "_color.png"), np.dstack([color, cav]))
    write_png(os.path.join(out, name + "_surface.png"), np.dstack([height, np.clip(rough, 0, 1)]))


def tint(*layers):
    """Colour factor image: neutral plus (field, RGB) layers. Fields are
    centred first, so that a tissue keeps the colour of the table."""
    c = np.full((N, N, 3), .5)
    for f, rgb in layers:
        c = c + (f - f.mean())[..., None] * np.asarray(rgb)
    return np.clip(c, 0, 1)


def srgb(h):
    c = np.array([h >> 16 & 255, h >> 8 & 255, h & 255]) / 255
    return np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)


def paint(c, mask, ink, base):
    """Lays the colour `ink` (sRGB hex) on a tissue of colour `base`."""
    f = np.clip(srgb(ink) / srgb(base) / 2, 0, 1)
    return c + (f - c) * mask[..., None]


# ------------------------------------------------------------------ tissues
def muscle(out):  # 40 mm: fascicles 3 mm, secondary bundles 0.8 mm
    x = X + .0045 * noise(2, 1.2, 3) + .0012 * noise(8, 2, 2.5)
    big, bid = bundles(13, x)
    mid, mid_id = bundles(49, x + .001 * noise(10, 4, 2))
    fine = noise(120, 3, 1.2)
    slow = noise(3, 2, 2)
    h = norm01(.75 * big ** .8 + .36 * mid ** .8 + .06 * fine + .08 * slow)
    groove = smooth(.58, .10, big) * (.35 + .65 * smooth(-1.3, .1, noise(12, 2, 2)))
    # Pale septa: only here and there, as dashes that taper.
    septum = smooth(.60, .15, big) * smooth(.75, 1.7, noise(14, 1.6, 2.2))
    c = tint((bid - .5, [.050, .030, .026]), (mid_id - .5, [.034, .020, .018]), (fine, [.010, .008, .008]),
             (slow, [.014, .008, .006]), (groove, [-.095, -.105, -.10]), (smooth(.55, .1, mid), [-.042, -.045, -.045]))
    save(out, "muscle", h, c, .40 - .04 * h + .03 * groove + .58 * septum, .5)


def tendon(out):  # 28 mm: fibres 0.3 mm in soft bundles of 2 mm
    x = X + .005 * noise(2, 1.2, 3) + .0012 * noise(8, 3, 2)
    big, bid = bundles(15, x)
    mid, mid_id = bundles(92, x)
    fine = noise(150, 2, 1.1)
    sheen = np.sin(2 * np.pi * (17 * Y + .8 * noise(5, 2, 2))) * smooth(-.6, 1.2, noise(4, 3, 2))
    h = norm01(.35 * big ** .7 + .5 * mid ** .8 + .14 * fine)
    c = tint((bid - .5, [.028, .029, .030]), (mid_id - .5, [.036, .037, .040]), (fine, [.009] * 3),
             (h, [.035, .045, .058]))
    save(out, "tendon", h, c, .29 + .07 * (1 - h) - .025 * sheen, .3)


def bone(out):  # 45 mm: hairline grooves along the shaft, pin-holes
    grain = noise(30, 9, 1.4)
    fine = noise(110, 40, 1)
    slow = noise(3, 3, 2)
    lines = smooth(1.7, 2.8, noise(75, 3.2, 1.6))
    pores = dots(95, .0012, .0034, .5, 2.2)
    h = norm01(.20 * grain + .10 * fine + .30 * slow) * (1 - .22 * lines) * (1 - .55 * pores)
    c = tint((grain, [.007, .008, .010]), (slow, [.010, .013, .019]), (fine, [.004] * 3),
             (lines, [-.030, -.036, -.044]), (pores, [-.12, -.145, -.16]))
    save(out, "bone", h, c, .58 + .04 * grain + .15 * pores, .35)


def cartilage(out):  # 45 mm: porcelain, a breath of tone
    slow, mid = noise(3, 3, 2.5), noise(12, 12, 2.5)
    h = norm01(.6 * slow + .3 * mid)
    save(out, "cartilage", h, tint((slow, [.005, .0045, .004]), (mid, [.002] * 3)), .15 + .012 * mid, .1)


def vessel(out):  # 30 mm: lengthwise fibres of the adventitia, vasa vasorum
    fibre = noise(60, 5, 1.4) + .6 * noise(50, 5, 1.4, 14) + .6 * noise(50, 5, 1.4, -14)
    band = noise(6, 2, 2.5)
    red = strokes(grow(5, 130, .012), .0028, .0075)
    h = norm01(.30 * fibre + .35 * band)
    c = tint((fibre, [.006, .007, .007]), (band, [.012, .013, .013]))
    c = paint(c, .5 * red, 0x8E2B25, 0xC5433A)
    save(out, "vessel", h, c, .31 + .012 * fibre, .2)


def nerve(out):  # 16 mm: fascicles 1.5 mm under the epineurium, Fontana's bands
    x = X + .004 * noise(2, 1.5, 3)
    big, bid = bundles(10, x)
    mid, mid_id = bundles(41, x)
    fine = noise(120, 3, 1.2)
    zig = np.abs(np.mod(X * 6 + .15 * noise(3, 2, 2), 1) - .5) * 2
    fontana = np.sin(2 * np.pi * (21 * Y + 1.1 * zig + .5 * noise(3, 3, 2))) * smooth(-.8, 1.0, noise(3, 2, 2))
    vasa = smooth(.0040, .0015, np.abs(np.mod(X - .31 - .010 * noise(1, 3, 3), 1) - .5)) * smooth(-1.4, -.2, noise(2, 3, 2))
    h = norm01(.55 * big ** .6 + .22 * mid + .05 * fine)
    c = tint((bid - .5, [.020, .021, .024]), (mid_id - .5, [.018, .018, .021]), (big, [.020, .027, .036]),
             (fine, [.005] * 3), (fontana, [.006, .006, .0065]))
    c = paint(c, .38 * vasa, 0xB4473C, 0xEFE3BE)
    save(out, "nerve", h, c, .33 + .04 * (1 - big) - .03 * fontana, .3)


def organ(out):  # 30 mm: low nodules 2-4 mm, furrows darker than the nodules
    d, ident, _ = cells(88, 1, .012)
    d2, id2, _ = cells(700, 1, .004)
    slow, fine = noise(3, 3, 2), noise(60, 60, 1.4)
    furrow = smooth(.34, .02, d) * smooth(-1.4, .6, noise(6, 6, 2))
    red = strokes(grow(5, 170, .012), .0024, .0065)
    h = norm01(blur(.60 * np.sqrt(d), .004) + .14 * np.sqrt(d2) + .10 * slow + .02 * fine)
    c = tint((ident - .5, [.030, .028, .026]), (id2 - .5, [.016, .015, .014]), (slow, [.004, .004, .004]),
             (furrow, [-.055, -.075, -.085]), (fine, [.004] * 3))
    c = paint(c, .28 * red, 0x9A3A30, 0xC98F7E)
    save(out, "organ", h, c, .26 + .05 * furrow, .4)


def skin(out):  # 30 mm: straight furrows that cross, 0.8 mm apart; pores
    bend = .30 * noise(3, 3, 2.5), .06 * noise(14, 14, 2)
    furrow = np.zeros((N, N))
    for (a, b), depth in (((35, 13), 1.0), ((-14, 33), .8), ((24, -26), .55)):
        t = np.abs(np.mod(a * X + b * Y + sum(bend) + .10 * noise(9, 9, 2), 1) - .5) * 2
        gap = .5 + .5 * smooth(-1.6, .6, noise(12, 12, 2))
        furrow = np.maximum(furrow, depth * gap * smooth(.24, .0, t))
    tiny = np.maximum(smooth(.30, .02, np.abs(np.mod(61 * X - 38 * Y + 2 * noise(6, 6, 2), 1) - .5) * 2),
                      smooth(.30, .02, np.abs(np.mod(30 * X + 66 * Y + 2 * noise(6, 6, 2), 1) - .5) * 2))
    pores = dots(150, .0016, .0030, .4)
    slow, mid = noise(3, 3, 2), noise(14, 14, 1.8)
    red = noise(4, 4, 2)
    h = norm01(1 - .62 * furrow - .18 * tiny + .06 * mid) * (1 - .6 * pores)
    c = tint((mid, [.006, .006, .005]), (slow, [.006, .006, .005]), (red, [.004, -.007, -.007]),
             (furrow, [-.016, -.023, -.027]), (tiny, [-.008, -.010, -.012]), (pores, [-.07, -.09, -.10]))
    save(out, "skin", h, c, .53 + .06 * furrow + .012 * mid, .3)


def brain(out):  # 60 mm: arteries 0.1-0.9 mm in trees, few larger veins, pia
    slow, mid = noise(3, 3, 2), noise(14, 14, 2)
    art = grow(14, 900, .0085, .55)
    red = strokes(art, .0019, .0125, power=.36)
    vein = strokes(grow(3, 45, .012, .4, 8), .0060, .024, power=.36, rise=10)
    veil = smooth(-.2, 1.8, noise(5, 5, 2))
    h = norm01(.35 * slow + .20 * mid + 1.0 * blur(vein, .002) + .75 * red)
    c = tint((mid, [.006, .006, .006]), (slow, [.004, .004, .004]), (veil, [.006, .009, .010]))
    c = paint(c, .62 * vein, 0x5A5470, 0xD9AE9B)
    c = paint(c, .80 * red, 0xA8332C, 0xD9AE9B)
    save(out, "brain", h, c, .17 + .02 * mid, .1)


def fat(out):  # 90 mm: bulging lobules 3-9 mm made of beads, orange clefts
    d, ident, _ = cells(230, 1, .012, 1)
    d2, id2, _ = cells(1500, 1, .004)
    fine = noise(90, 90, 1.4)
    cleft = blur(smooth(.40, .0, d), .0055) * (.35 + .65 * smooth(-1, 1, noise(8, 8, 2)))
    vessels = grow(4, 60, .008, .4, 9)
    red, blue = strokes(vessels, .0024, .0055), strokes(vessels, .003, .0075, .0062, least=2)
    dome = np.sqrt(np.clip(1 - (1 - np.clip(d * 1.3, 0, 1)) ** 2, 0, 1))
    beads = np.sqrt(np.clip(1 - (1 - np.clip(d2 * 1.2, 0, 1)) ** 2, 0, 1))
    h = norm01(blur(dome, .0062) + .34 * blur(beads, .0022) + .02 * fine)
    c = tint((ident - .5, [.020, .024, .038]), (id2 - .5, [.014, .017, .026]),
             (cleft, [-.050, -.105, -.125]), (blur(smooth(.40, 0, d2), .0020), [-.024, -.042, -.060]))
    c = paint(c, .32 * blue, 0x6A5468, 0xEDC25F)
    c = paint(c, .50 * red, 0xAE3B2C, 0xEDC25F)
    save(out, "fat", h, c, .24 + .08 * cleft, .6)


def gland(out):  # 40 mm: lobules 5-7 mm of sub-lobules 2 mm, dark fatty clefts
    d, ident, _ = cells(46, 1, .022, 2)
    d2, id2, _ = cells(330, 1, .010, 2)
    slow, fine = noise(3, 3, 2), noise(80, 80, 1.3)
    wide = .6 + .4 * smooth(-1, 1, noise(5, 5, 2))
    cleft = blur(smooth(.26, .0, d), .0045) * wide
    small = blur(smooth(.34, .0, d2), .0018)
    dome = np.sqrt(np.clip(1 - (1 - np.clip(d2 * 1.15, 0, 1)) ** 2, 0, 1))
    h = norm01(blur(.75 * np.clip(d * 2.2, 0, 1) ** .6 + .62 * dome, .0040) + .06 * slow + .015 * fine)
    c = tint((ident - .5, [.022, .021, .020]), (id2 - .5, [.036, .034, .032]), (slow, [.003, .003, .003]),
             (cleft, [-.085, -.115, -.150]), (small, [-.050, -.066, -.082]), (fine, [.004] * 3))
    save(out, "gland", h, c, .29 + .08 * cleft + .04 * small, .7)


def serosa(out):  # 70 mm: an artery beside its vein every 15 mm, in arcades
    muscle_ = noise(26, 5, 1.8, 82) + .7 * noise(26, 5, 1.8, 8)
    slow, mid = noise(3, 3, 2), noise(9, 9, 2)
    tree = grow(20, 520, .0095, .42)
    blue = strokes(tree, .0024, .0110, .0062, power=.40, least=3)
    red = strokes(tree, .0018, .0058, power=.33)
    h = norm01(.25 * slow + .16 * muscle_ + .75 * blur(blue, .0015) + .4 * red)
    c = tint((muscle_, [.0065, .007, .007]), (slow, [.003, .003, .003]), (mid, [.006, .004, .003]))
    c = paint(c, .72 * blue, 0x5F5478, 0xDBA195)
    c = paint(c, .62 * red, 0xB23A32, 0xDBA195)
    save(out, "serosa", h, c, .17 + .012 * muscle_, .1)


def capsule(out):  # 40 mm: smooth, a stipple of lobules 1.2 mm
    d, ident, _ = cells(1050, 1, .003, 2)
    slow, mid, fine = noise(3, 3, 2), noise(10, 10, 2), noise(90, 90, 1.4)
    rim = smooth(.38, .0, d)
    h = norm01(.5 * slow + .25 * mid + .06 * rim)
    c = tint((ident - .5, [.013, .012, .012]), (rim, [.012, .013, .013]), (slow, [.004, .004, .004]),
             (mid, [.008, .008, .007]), (fine, [.003] * 3))
    save(out, "capsule", h, c, .17 + .010 * mid, .1)


def lung(out):  # 100 mm: lobules 10-25 mm outlined by carbon, acini, alveoli
    d, ident, corner = cells(30, 1, .010, 1)
    d2, id2, _ = cells(420, 1, .004, 2)
    slow, fine = noise(3, 3, 2), noise(130, 130, 1.2)
    # d is in units of the cell size (18 mm): lines about 0.7 mm wide.
    where = noise(7, 7, 1.8)
    speck = smooth(-.3, 1.2, noise(70, 70, 1.6))
    black = smooth(.052, .012, d + .012 * noise(40, 40, 1.6)) * smooth(-.5, .8, where) * (.35 + .65 * speck)
    pale = smooth(.040, .010, d) * smooth(-.3, -1.1, where)
    knots = smooth(.11, .03, corner) * smooth(-.2, .9, noise(9, 9, 2)) * (.5 + .5 * speck)
    dust = dots(420, .0014, .0045, .2) * smooth(-.1, 1.3, noise(5, 5, 2))
    inner = smooth(.22, .0, d2)
    h = norm01(.4 * slow + .3 * np.sqrt(np.clip(d * 3, 0, 1)) + .05 * np.sqrt(d2))
    c = tint((ident - .5, [.036, .038, .038]), (id2 - .5, [.014, .015, .015]), (inner, [-.012, -.013, -.012]),
             (slow, [.004, .004, .004]), (fine, [.008, .009, .009]), (pale, [.030, .048, .050]))
    c = paint(c, np.clip(.42 * black + .55 * knots + .42 * dust, 0, .62), 0x3E3A40, 0xCF9C94)
    save(out, "lung", h, c, .20 + .008 * fine, .1)


def white(out):  # 30 mm: silky streaks 0.3 mm, a few pin-point vessels
    streak, slow = noise(80, 6, 1.4), noise(3, 3, 2)
    points = dots(20, .0025, .0045, .3)
    h = norm01(.3 * streak + .4 * slow)
    c = tint((streak, [.0045, .005, .0055]), (slow, [.007, .008, .010]))
    c = paint(c, .45 * points, 0xB4503F, 0xEFE6D6)
    save(out, "white", h, c, .32 + .01 * streak, .1)


def heart(out):  # 60 mm: fine oblique fibres under the epicardium, twigs
    turn = smooth(-1.2, 1.2, noise(2, 2, 3))
    fibre = noise(75, 6, 1.5, 28) * turn + noise(75, 6, 1.5, 58) * (1 - turn)
    slow = noise(3, 3, 2)
    tree = grow(6, 170, .0105, .35, 7)
    red, blue = strokes(tree, .0030, .0085, power=.36), strokes(tree, .0034, .0105, .0078, power=.40, least=3)
    h = norm01(.22 * fibre + .35 * slow + .35 * blur(blue, .002) + .3 * red)
    c = tint((fibre, [.013, .013, .012]), (slow, [.005, .004, .004]))
    c = paint(c, .55 * blue, 0x4A3A52, 0x8E3A2F)
    c = paint(c, .55 * red, 0xB8352B, 0x8E3A2F)
    save(out, "heart", h, c, .18 + .012 * fibre, .15)


def tongue(out):  # 22 mm: whitish filiform papillae 0.7 mm apart, red domes
    n = 30
    tips = np.zeros((N, N))
    for j in range(n):
        for i in range(n):
            p = np.array([(i + .5 * (j % 2)) / n, j / n]) + RNG.normal(0, .16 / n, 2)
            r = RNG.uniform(.42, .60) / n
            at, dx, dy = window(p, r * 1.6)
            tips[at] = np.maximum(tips[at], RNG.uniform(.7, 1) * smooth(1.25, .05, np.hypot(dx, dy / 1.2) / r))
    domes, rims = np.zeros((N, N)), np.zeros((N, N))
    for p in RNG.random((44, 2)):
        r = RNG.uniform(.013, .022)
        at, dx, dy = window(p, r * 1.7)
        q = np.hypot(dx, dy) / r
        domes[at] = np.maximum(domes[at], np.sqrt(np.clip(1 - q * q, 0, 1)))
        rims[at] = np.maximum(rims[at], smooth(1.6, 1.05, q))
    film, slow = noise(4, 4, 2), noise(3, 3, 2)
    tips = tips * (1 - rims)
    h = norm01(.75 * tips + .95 * domes)
    c = tint((tips, [.075, .105, .105]), (film * tips, [.02, .035, .035]), (slow, [.012, .010, .010]))
    c = paint(c, .55 * smooth(0, .5, domes), 0xBE4F4C, 0xCF8B8A)
    save(out, "tongue", h, c, .36 - .14 * domes, .6)


def marrow(out):  # 22 mm: open mesh of trabeculae, red marrow in the pores
    d, _, _ = cells(620, 1.3, .006, 2)
    d2, _, _ = cells(1500, 1.2, .004)
    slow = noise(3, 3, 2)
    strut = np.maximum(smooth(.34, .10, d), .6 * smooth(.26, .06, d2))
    h = norm01(blur(strut, .0015))
    c = tint((slow, [.012, .012, .012]), (strut, [.16, .22, .20]))
    save(out, "marrow", h, c, .34 + .16 * strut, .9)


def weave(out):  # 50 mm: strands 1-3 mm that cross and interlace, few vessels
    parts = [noise(24, 3.2, 2.0, a) for a in (0, 24, -27, 66)]
    over = [smooth(-.6, .9, noise(5, 5, 2)) for _ in parts]
    strand = sum(w * p * o for w, p, o in zip((1, .9, .9, .5), parts, over))
    strand = strand / strand.std()
    slow = noise(3, 3, 2)
    red = strokes(grow(5, 95, .012, .35), .0028, .009, power=.38)
    h = norm01(.40 * strand + .30 * slow + .3 * red)
    c = tint((strand, [.013, .015, .016]), (slow, [.003, .003, .003]))
    c = paint(c, .45 * red, 0xA5453C, 0xD3A595)
    save(out, "weave", h, c, .24 - .015 * strand, .2)


def rugae(out):  # 24 mm: low folds 1-2 mm apart that cross u, fork and end
    fold = noise(3.2, 15, 3.2) + .55 * noise(4.5, 17, 3.2, 12) + .55 * noise(4.5, 17, 3.2, -12)
    fold = fold / fold.std()
    wart = noise(34, 34, 2)  # each fold is beaded by fine papillae
    slow, mid = noise(3, 3, 2), noise(10, 10, 2)
    ridge = smooth(-2.3, 2.0, fold)
    valley = smooth(-.2, -1.5, fold)
    red = strokes(grow(5, 150, .012, .5), .0026, .0065)
    h = norm01(ridge + .055 * wart * ridge + .05 * slow)
    c = tint((ridge, [.030, .036, .034]), (valley, [-.030, -.055, -.050]), (mid, [.008, .008, .008]),
             (wart, [.004, .005, .005]))
    c = paint(c, .20 * red * (1 - .6 * ridge), 0x9E2F35, 0xCB736F)
    save(out, "rugae", h, c, .20 + .05 * valley + .012 * wart, .55)


def velvet(out):  # 16 mm: soft nap dotted with the mouths of glands 0.15 mm
    nap = noise(75, 75, 1.3)
    soft, slow = noise(16, 16, 2.2), noise(4, 4, 2)
    d, _, _ = cells(620, 1, .004, 2)
    mouths = np.zeros((N, N))
    for p in spread(620, 2):
        r = RNG.uniform(.0040, .0062)
        at, dx, dy = window(p, r * 1.8)
        mouths[at] = np.maximum(mouths[at], RNG.uniform(.55, 1) * smooth(1.5, .4, np.hypot(dx, dy) / r))
    flush = smooth(.2, 1.7, noise(7, 7, 2.2))
    red = strokes(grow(7, 150, .011, .7), .0028, .0065)
    h = norm01(.30 * soft + .10 * nap + .22 * np.sqrt(d)) * (1 - .55 * mouths)
    c = tint((nap, [.010, .011, .011]), (soft, [.014, .012, .012]), (slow, [.008, .006, .006]),
             (mouths, [-.085, -.120, -.110]), (flush, [-.012, -.060, -.050]))
    c = paint(c, .28 * blur(red, .0012), 0x7E1F2A, 0xB5504E)
    save(out, "velvet", h, c, .33 + .05 * mouths + .018 * nap, .5)


def ovary(out):  # 30 mm: pearly coat, puckered scars, a few follicles
    slow, mid, fine = noise(3, 3, 2), noise(11, 11, 2.2), noise(70, 70, 1.4)
    scar, rim, bend = np.zeros((N, N)), np.zeros((N, N)), (noise(14, 14, 2.5), noise(14, 14, 2.5))
    for p in spread(30, 3):  # a sunken pit with short wrinkles around it
        r = RNG.uniform(.018, .052)
        at, dx, dy = window(p, r * 2.9)
        dx, dy = dx + .35 * r * bend[0][at], dy + .35 * r * bend[1][at]
        q = np.hypot(dx, dy * RNG.uniform(1, 1.8)) / r
        pit = smooth(.75, .05, q)
        for a in RNG.uniform(0, 2 * np.pi, RNG.integers(1, 4)):
            u = np.array([np.cos(a), np.sin(a)]) * r * RNG.uniform(1.0, 2.3)
            t = np.clip((dx * u[0] + dy * u[1]) / (u @ u), 0, 1)
            pit = np.maximum(pit, .8 * (1 - t) * smooth(.26 * r, .02 * r, np.hypot(dx - t * u[0], dy - t * u[1])))
        scar[at] = np.maximum(scar[at], pit * RNG.uniform(.5, 1))
        rim[at] = np.maximum(rim[at], np.exp(-((q - 1.1) / .5) ** 2) * (1 - pit))
    scar = blur(scar, .0022)
    follicle = np.zeros((N, N))
    for p in spread(6, 2):
        r = RNG.uniform(.045, .075)
        at, dx, dy = window(p, r)
        follicle[at] = np.maximum(follicle[at], np.clip(1 - np.hypot(dx, dy) ** 2 / r ** 2, 0, 1))
    wrinkle = smooth(.16, .0, np.abs(noise(9, 9, 2.6))) * smooth(.1, 1.2, noise(5, 5, 2))
    red = strokes(grow(5, 80, .012, .5), .0022, .0050)
    h = norm01(.26 * slow + .16 * mid + .02 * fine + .40 * follicle - 1.5 * scar + .22 * rim - .28 * wrinkle)
    c = tint((slow, [.007, .008, .009]), (mid, [.008, .010, .012]), (scar, [-.050, -.105, -.110]),
             (rim, [.016, .018, .020]), (follicle, [-.012, -.006, .002]), (wrinkle, [-.014, -.024, -.028]))
    c = paint(c, .30 * red, 0xB0524A, 0xE2D3C7)
    save(out, "ovary", h, c, .22 + .07 * scar + .010 * fine, .45)


# --------------------------------------------------------------- reflection
def studio(d):
    """Light arriving from direction d (view space, +z towards the viewer)."""
    d = d / np.linalg.norm(d, axis=-1, keepdims=True)
    x, y, z = d[..., 0], d[..., 1], d[..., 2]

    def box(c, up, w, h, soft):
        c = np.array(c, float) / np.linalg.norm(c)
        r = np.cross(up, c)
        r /= np.linalg.norm(r)
        u = np.cross(c, r)
        k = np.maximum(d @ c, 1e-4)
        a, b = np.abs(d @ r / k), np.abs(d @ u / k)
        return (d @ c > 0) * smooth(w + soft, w - soft, a) * smooth(h + soft, h - soft, b)
    sky = smooth(-.5, 1, y)[..., None]
    c = np.array([.055, .052, .055]) * (1 - sky) + np.array([.20, .23, .28]) * sky
    c = c + box([-.55, .75, .60], [0, 1, 0], .42, .30, .07)[..., None] * np.array([3.4, 3.1, 2.75])
    c = c + box([.95, .12, .35], [0, 1, 0], .13, .75, .06)[..., None] * np.array([.95, 1.15, 1.45])
    c = c + box([.30, .55, -.80], [0, 1, 0], .55, .22, .10)[..., None] * np.array([1.3, 1.55, 1.95])
    return c


def reflection(out):
    size = 256
    n = 3000
    i = np.arange(n) + .5
    ph = np.arccos(1 - 2 * i / n)
    th = np.pi * (1 + 5 ** .5) * i
    dirs = np.stack([np.cos(th) * np.sin(ph), np.sin(th) * np.sin(ph), np.cos(ph)], -1)
    light = studio(dirs)
    rows = []
    for level, power in enumerate((0, 260, 60, 16, 4)):
        s = size >> level
        v, u = np.meshgrid((np.arange(s) + .5) / s, (np.arange(s) + .5) / s, indexing="ij")
        a, b = (u * 2 - 1), (1 - v * 2)
        r2 = np.minimum(a * a + b * b, .9999)
        k = 2 * np.sqrt(1 - r2)
        d = np.stack([a * k, b * k, 1 - 2 * r2], -1)
        if power == 0:
            c = studio(d)
        else:
            flat = d.reshape(-1, 3)
            c = np.empty_like(flat)
            for q in range(0, len(flat), 2048):
                w = np.maximum(flat[q:q + 2048] @ dirs.T, 0) ** power
                c[q:q + 2048] = w @ light / w.sum(1, keepdims=True)
            c = c.reshape(s, s, 3)
        rows.append(np.pad(np.sqrt(np.clip(c / 4, 0, 1)), ((0, 0), (0, size - s), (0, 0))))
    write_png(os.path.join(out, "reflection.png"), np.concatenate(rows))


ALL = [muscle, tendon, bone, cartilage, vessel, nerve, organ, skin, brain, reflection,
       fat, gland, serosa, capsule, lung, white, heart, tongue, marrow, weave,
       rugae, velvet, ovary]


def draw(i, out):
    global RNG
    RNG = np.random.default_rng(20261229 + i)  # each tissue on its own
    ALL[i](out)
    return ALL[i].__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "textures"))
    ap.add_argument("--only")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    todo = [i for i, f in enumerate(ALL) if a.only in (None, f.__name__)]
    with ProcessPoolExecutor(max_workers=min(4, len(todo), max(1, (os.cpu_count() or 2) // 2))) as pool:
        for name in pool.map(draw, todo, [a.out] * len(todo)):
            print("wrote", name)


if __name__ == "__main__":
    main()

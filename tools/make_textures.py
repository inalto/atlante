"""Draws the tissue textures of the realistic 3D look (original work, no photo
or third-party texture used). Any Python with numpy, e.g. Blender's:

    <blender>/5.3/python/bin/python.exe tools/make_textures.py [--out assets/textures] [--only muscle]

Every tissue gives two seamless 512x512 PNG:
  <name>_color.png    RGB colour factor (0.5 = unchanged), A = cavity (1 = open)
  <name>_surface.png  RG tangent normal (bump), B = roughness, A = height
v (down the image) runs along the fibres. reflection.png holds the studio light
seen by the glossy surfaces: a sphere map in view space, five blur levels from
sharp (256 px) to very rough (16 px) stacked top to bottom, sqrt-encoded, x4.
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
    a = np.clip(np.round(a * 255), 0, 255).astype(np.uint8)
    h, w, c = a.shape
    raw = np.empty((h, w * c + 1), np.uint8)
    rows = a.reshape(h, -1).astype(np.int16)
    raw[:, 0] = 1  # "Sub" filter
    raw[:, 1:] = (rows - np.pad(rows, ((0, 0), (c, 0)))[:, :-c]).astype(np.uint8)

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, {3: 2, 4: 6}[c], 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw.tobytes(), 9)) + chunk(b"IEND", b""))


def noise(fx, fy, slope=1.5):
    """Periodic noise, about fx cycles across and fy along; std 1."""
    kx = np.fft.rfftfreq(N, 1 / N)[None, :]
    ky = np.fft.fftfreq(N, 1 / N)[:, None]
    k = np.sqrt((kx / fx) ** 2 + (ky / fy) ** 2)
    amp = np.where(k > 0, np.minimum(k, 1) ** 1.0 * np.maximum(k, 1) ** -(slope + 1), 0)
    s = np.fft.rfft2(RNG.standard_normal((N, N))) * amp
    a = np.fft.irfft2(s, (N, N))
    return (a - a.mean()) / a.std()


def cells(n, aspect=1.0):
    """Periodic Voronoi: distance to the nearest edge (0..1) and cell id."""
    pts = RNG.random((n, 2))
    d1 = np.full((N, N), 9.0)
    d2 = d1.copy()
    ident = np.zeros((N, N), int)
    for i, (px, py) in enumerate(pts):
        dx = np.abs(X - px)
        dy = np.abs(Y - py)
        d = np.hypot(np.minimum(dx, 1 - dx), np.minimum(dy, 1 - dy) / aspect) * np.sqrt(n / aspect)
        new = d < d1
        d2 = np.where(new, d1, np.minimum(d2, d))
        ident = np.where(new, i, ident)
        d1 = np.where(new, d, d1)
    return np.clip(d2 - d1, 0, 1), RNG.random(n)[ident]


def bundles(n, x):
    """Parallel bundles of varied width: rounded profile, groove, id."""
    w = RNG.uniform(.55, 1.6, n)
    edge = np.r_[0, np.cumsum(w) / w.sum()]
    x = np.mod(x, 1)
    i = np.clip(np.searchsorted(edge, x, "right") - 1, 0, n - 1)
    t = (x - edge[i]) / (edge[i + 1] - edge[i])
    round_ = np.sqrt(np.clip(4 * t * (1 - t), 0, 1))
    return round_, RNG.random(n)[i]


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


def save(out, name, height, color, rough, depth, cavity=1.0):
    """depth: bump strength, as slope of the full height range over 1/64 tile."""
    dx = (np.roll(height, -1, 1) - np.roll(height, 1, 1)) * N / 128 * depth
    dy = (np.roll(height, -1, 0) - np.roll(height, 1, 0)) * N / 128 * depth
    ln = np.sqrt(dx * dx + dy * dy + 1)
    # Dark only where lower than the surroundings, not in broad hollows.
    cav = np.clip(1 - cavity * smooth(.02, .5, blur(height, .02) - height), 0, 1)
    write_png(os.path.join(out, name + "_color.png"), np.dstack([color, cav]))
    write_png(os.path.join(out, name + "_surface.png"),
              np.dstack([.5 - .5 * dx / ln, .5 - .5 * dy / ln, np.clip(rough, 0, 1), height]))


def tint(base, *layers):
    """Colour factor image: base RGB plus (field, RGB) layers."""
    c = np.ones((N, N, 3)) * np.asarray(base)
    for f, rgb in layers:
        c = c + f[..., None] * np.asarray(rgb)
    return np.clip(c, 0, 1)


# ------------------------------------------------------------------ tissues
def muscle(out):
    x = X + .012 * noise(2, 1.5, 3) + .0035 * noise(7, 3, 2)
    big, bid = bundles(13, x)
    mid, mid_id = bundles(47, x + .002 * noise(10, 4, 2))
    fine = noise(110, 3, 1.2)
    slow = noise(3, 2, 2)
    h = norm01(.9 * big ** .7 + .55 * mid ** .8 + .10 * fine + .10 * slow)
    # Pale connective tissue lies in the grooves between the fascicles.
    gap = smooth(.55, .12, big) * smooth(-1.2, .8, noise(9, 2, 1.5)) + .35 * smooth(.45, .1, mid)
    gap = np.clip(gap, 0, 1)
    c = tint([.50, .49, .485], (bid - .5, [.10, .055, .05]), (mid_id - .5, [.11, .06, .055]),
             (fine, [.018, .014, .013]), (slow, [.018, .008, .006]), (gap, [.10, .17, .155]))
    save(out, "muscle", h, c, .46 + .10 * gap - .06 * h + .02 * fine, .34, .55)


def tendon(out):
    x = X + .006 * noise(2, 1.5, 3) + .002 * noise(8, 3, 2)
    big, bid = bundles(19, x)
    mid, mid_id = bundles(83, x)
    fine = noise(150, 2.5, 1.1)
    # Crimp: the faint silky cross bands of collagen.
    crimp = np.sin(2 * np.pi * (26 * Y + .55 * noise(5, 2, 2))) * smooth(-.6, 1.2, noise(4, 3, 2))
    h = norm01(.5 * big ** .7 + .5 * mid ** .8 + .14 * fine + .05 * crimp)
    c = tint([.50, .50, .50], (bid - .5, [.045, .045, .04]), (mid_id - .5, [.05, .05, .045]),
             (fine, [.012] * 3), (crimp, [.014, .014, .013]), (1 - h, [-.045, -.055, -.07]))
    save(out, "tendon", h, c, .36 + .10 * (1 - h) - .04 * crimp, .22, .35)


def bone(out):
    grain = noise(34, 13, 1.3)
    fine = noise(120, 60, 1)
    slow = noise(3, 3, 2)
    d, _ = cells(420, 1.8)
    pts, _ = cells(150, 2.2)
    pores = np.zeros((N, N))
    for _ in range(150):  # nutrient pores, slightly elongated
        px, py, r = RNG.random(), RNG.random(), RNG.uniform(.0012, .0032)
        dx, dy = np.abs(X - px), np.abs(Y - py)
        q = np.hypot(np.minimum(dx, 1 - dx), np.minimum(dy, 1 - dy) / RNG.uniform(1, 2.4)) / r
        pores = np.maximum(pores, smooth(1.35, .5, q))
    h = norm01(.22 * grain + .16 * fine + .35 * slow + .10 * d) * (1 - .5 * pores)
    c = tint([.50, .495, .485], (grain, [.012, .013, .015]), (slow, [.012, .016, .024]),
             (fine, [.006] * 3), (pores, [-.10, -.12, -.135]), (smooth(.10, 0, pts), [-.012, -.016, -.022]))
    save(out, "bone", h, c, .60 + .05 * grain + .2 * pores, .11, .35)


def cartilage(out):
    slow, mid, fine = noise(3, 3, 2), noise(18, 18, 2), noise(90, 90, 1)
    h = norm01(.5 * slow + .3 * mid + .07 * fine)
    c = tint([.50, .503, .508], (slow, [.010, .008, .005]), (mid, [.007] * 3))
    save(out, "cartilage", h, c, .26 + .03 * mid, .07, .1)


def vessel(out):
    mid, fine, slow = noise(16, 9, 1.8), noise(70, 40, 1.4), noise(4, 4, 2)
    h = norm01(.35 * mid + .12 * fine + .4 * slow)
    c = tint([.5, .5, .5], (mid, [.012, .010, .010]), (slow, [.018, .014, .014]), (fine, [.005] * 3))
    save(out, "vessel", h, c, .33 + .03 * mid, .09, .2)


def nerve(out):
    x = X + .003 * np.sin(2 * np.pi * (3 * Y)) + .005 * noise(3, 2, 3)
    big, bid = bundles(9, x)
    mid, mid_id = bundles(37, x)
    fine = noise(120, 4, 1.2)
    h = norm01(.8 * big ** .7 + .35 * mid + .08 * fine)
    c = tint([.50, .50, .49], (bid - .5, [.05, .05, .05]), (mid_id - .5, [.04, .04, .045]),
             (1 - big, [-.05, -.065, -.085]), (fine, [.010] * 3))
    save(out, "nerve", h, c, .42 + .08 * (1 - big), .22, .4)


def organ(out):
    # Lobules under a wet capsule, with a net of tiny vessels.
    d, ident = cells(260)
    d2, id2 = cells(1500)
    slow, fine = noise(3, 3, 2), noise(80, 80, 1)
    vein = np.zeros((N, N))
    for f, w in ((5, .055), (11, .05)):
        v = noise(f, f, 2.2)
        vein = np.maximum(vein, smooth(w, .012, np.abs(v)) * smooth(-.4, .9, noise(4, 4, 2)))
    h = norm01(.55 * np.sqrt(d) + .22 * np.sqrt(d2) + .10 * slow + .04 * fine)
    c = tint([.50, .495, .495], (ident - .5, [.050, .040, .036]), (id2 - .5, [.030, .024, .022]),
             (slow, [.018, .012, .010]), (smooth(.22, 0, d), [-.035, -.045, -.045]), (vein, [-.03, -.11, -.10]))
    save(out, "organ", h, c, .30 + .06 * (1 - h) + .02 * fine, .08, .25)


def skin(out):
    d, _ = cells(900)
    d2, _ = cells(2600)
    slow, mid = noise(3, 3, 2), noise(14, 14, 1.6)
    h = norm01(.6 * smooth(0, .35, d) + .4 * smooth(0, .4, d2) + .1 * mid)
    red = smooth(.2, 1.8, noise(5, 5, 1.8))
    c = tint([.50, .495, .49], (mid, [.010, .010, .009]), (slow, [.010, .009, .007]),
             (red, [.012, -.018, -.018]), (1 - h, [-.02, -.028, -.03]))
    save(out, "skin", h, c, .50 + .10 * (1 - h) + .02 * mid, .07, .22)


def brain(out):
    slow, mid, fine = noise(3, 3, 2), noise(16, 16, 1.8), noise(80, 80, 1)
    vein = np.zeros((N, N))
    for f, w in ((4, .035), (8, .04), (16, .05)):
        v = noise(f, f, 2.4)
        vein = np.maximum(vein, smooth(w, .008, np.abs(v)) * smooth(-.2, 1.0, noise(4, 4, 2)))
    h = norm01(.4 * slow + .25 * mid + .05 * fine + .7 * vein)
    c = tint([.50, .495, .49], (mid, [.012, .010, .010]), (slow, [.014, .010, .010]), (vein, [.02, -.14, -.13]))
    save(out, "brain", h, c, .32 + .03 * mid, .10, .1)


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


ALL = [muscle, tendon, bone, cartilage, vessel, nerve, organ, skin, brain, reflection]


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
    with ProcessPoolExecutor(max_workers=min(4, len(todo))) as pool:
        for name in pool.map(draw, todo, [a.out] * len(todo)):
            print("wrote", name)


if __name__ == "__main__":
    main()

"""Closes the slit under the buttock and tucks two thigh muscles under the skin.

The Z-Anatomy "Gluteal fold" is a strip of 28 points between the gluteal
region and the thigh. Its straight edges miss the curved edges of both
neighbours by 1-2 mm, and the muscle shows through. The strip keeps its
points and gains a border that slides under the neighbours.

The gracilis and the adductor longus come out of the thin skin at the top of
the thigh, by up to 3 mm, right on the border with the perineum. The skin
cannot move there without opening a step, so the muscles go in: only the
vertices near the surface and, less and less, those around them.

    blender -b --factory-startup --python tools/parts_pelle.py
"""

import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parts_femminile_perineo as perineum  # noqa: E402
from parts_common import Parts  # noqa: E402
from model_original import unit, vnormals, volume  # noqa: E402

REACH = 4.0  # mm under the neighbours
SINK = 0.5  # mm below their surface
THICK = 2.0
MUSCLES = ("Gracilis muscle", "Adductor longus")
COVER = 0.6  # mm of skin over them
MOST = 3.0  # mm a vertex may move
FADE = .3  # mm less of it for each mm away
INTO = unit(np.array([.83, .53, .17]))  # into the left thigh; the local gradient turns round in the groin

P = Parts("pelle", "parts_pelle.py")


def fold():
    v, f = P.R.mesh("Gluteal fold.l")
    h = len(v) // 2  # the patch was thickened inwards: triangles of the outer face, of the inner one, sides
    ids, f = np.unique(f[:h - 2], return_inverse=True)
    v, f = v[ids], f.reshape(-1, 3)
    assert len(v) == h and np.ptp(v[:, 0]) > 85, "not the whole outer face"
    n = unit(vnormals(v, f))
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    rim = e[cnt[inv.ravel()] == 1]  # directed, the face on the left
    out = np.zeros_like(v)
    for a, b in rim:
        d = unit(np.cross(v[b] - v[a], n[a] + n[b]))
        out[a] += d
        out[b] += d
    ids = np.unique(rim)
    new = {int(i): h + k for k, i in enumerate(ids)}
    w = np.vstack([v, v[ids] + unit(out[ids]) * REACH - n[ids] * SINK])
    g = list(f.tolist())
    for a, b in rim:
        g += [[b, a, new[int(a)]], [b, new[int(a)], new[int(b)]]]
    # Close it as a slab.
    m, nn = len(w), np.vstack([n, n[ids]])
    g = np.array(g)
    walls = []
    for a, b in rim:
        a, b = new[int(a)], new[int(b)]
        walls += [[b, a, a + m], [b, a + m, b + m]]
    w = np.vstack([w, w - nn * THICK])
    g = np.vstack([g, g[:, ::-1] + m, np.array(walls)])
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])


P.add("Gluteal fold", fold, "Gluteal fold.l",
      "Solco orizzontale della pelle che separa la natica dalla faccia posteriore della coscia. "
      "È più marcato in piedi e si attenua quando si flette l'anca.",
      both_sides=True, source="za", replaces=["Gluteal fold.l"], name_it="Piega glutea", name_la="Sulcus gluteus")


def skin_field():
    """Distance to the skin, positive outside. Read without the export of this
    script, which a file held open would keep from being written."""
    ls = os.listdir
    os.listdir = lambda d=".": [x for x in ls(d) if x != "raw_pelle"]
    try:
        perineum.atlas()
    finally:
        os.listdir = ls
    return perineum.base_grid()


def tucked(name):
    """The exported vertices of a muscle, one by one, moved under the skin."""
    o = P.R.by[name]
    a, n = o["offset"], o["vcount"]
    q = np.frombuffer(P.R.raw[a:a + n * 12], "<f4").reshape(-1, 3).astype(float) * 1000
    f = np.frombuffer(P.R.raw[a + n * 24:a + n * 24 + o["tcount"] * 12], "<u4").reshape(-1, 3).astype(int)
    _, first, inv = np.unique(np.round(q, 4), axis=0, return_index=True, return_inverse=True)
    f, v, field = first[inv.ravel()][f], q.copy(), skin_field()
    lo, hi = perineum.LO + 1.5, np.append(perineum.HI[:2] - 1.5, 817)  # higher up the field is that of the pelvis

    def out(p):
        m = np.abs(p[:, 0:1])
        x = np.hstack([m, p[:, 1:]])
        d = field(p)
        return np.where((x > lo).all(1) & (x < hi).all(1) & (d < 3), np.maximum(d + COVER, 0) * np.clip((m[:, 0] - 12) / 2, 0, 1), 0)  # nearer the middle the labium covers it

    k = 6
    share = np.array([(i, j, k - i - j) for i in range(k + 1) for j in range(k + 1 - i)]) / k
    for _ in range(40):
        t = v[f]
        e = np.stack([out(b @ t) for b in share], 1)  # triangle x sample
        push = np.zeros(n)
        for c in range(3):
            np.maximum.at(push, f[:, c], (e * share[:, c]).max(1))
        if push.max() < .02:
            break
        v += INTO * [1 if name.endswith("l") else -1, 1, 1] * np.minimum(push, .4)[:, None]
        s = v - q
        v = q + s * np.minimum(1, MOST / np.maximum(np.linalg.norm(s, axis=1), 1e-9))[:, None]
    # Fade out around them, slowly enough that no triangle can turn over.
    s = np.linalg.norm(v - q, axis=1)
    near = np.linalg.norm(q[:, None] - q[s > 0][None], axis=2)
    s = np.maximum(s[s > 0] - FADE * near, 0).max(1)
    v = (q + INTO * [1 if name.endswith("l") else -1, 1, 1] * s[:, None])[first[inv.ravel()]]
    print("%s: %d vertices moved, at most %.2f mm; still out %.2f mm" % (
        name, (np.linalg.norm(v - q, axis=1) > .01).sum(), np.linalg.norm(v - q, axis=1).max(), max(e.max() - COVER, 0)))
    return v, f


def normals(p):
    """The normals of the original; around what moved they are made again in
    the same way, weighted by the angle of each triangle."""
    o, v, f = P.R.by[p["name"]], p["v"], p["f"]
    a, k = o["offset"], o["vcount"] * 12
    q = np.frombuffer(P.R.raw[a:a + k], "<f4").reshape(-1, 3).astype(float) * 1000
    old = np.frombuffer(P.R.raw[a + k:a + 2 * k], "<f4").reshape(-1, 3)
    _, first, inv = np.unique(np.round(q, 4), axis=0, return_index=True, return_inverse=True)
    t = v[f]
    fn, n = unit(np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])), np.zeros_like(v)
    for c in range(3):
        x, y = unit(t[:, (c + 1) % 3] - t[:, c]), unit(t[:, (c + 2) % 3] - t[:, c])
        np.add.at(n, f[:, c], fn * np.arccos(np.clip((x * y).sum(1), -1, 1))[:, None])
    moved = np.linalg.norm(v - q, axis=1) > .001
    near = np.zeros(len(v), bool)
    near[f[moved[f].any(1)]] = True
    n = np.where(near[:, None], unit(n), 0)[first[inv.ravel()]]
    return np.where((np.linalg.norm(n, axis=1) > .5)[:, None], n, old).astype("<f4")


def write():
    """`P.write()`; the muscles keep the texts, tendons and nerve of their original."""
    for name in MUSCLES:
        P.add(name, lambda: P.R.mesh(name + ".l"), name + ".l", "", both_sides=True, source="za", replaces=[name + ".l"])
    for p in P.list:
        if p["base"] in MUSCLES:
            p["v"], p["f"] = tucked(p["name"])
    code, leave = [], os._exit
    os._exit = code.append  # P.write() ends the process; not yet
    P.write()
    path = os.path.join(P.out, "manifest.json")
    with open(path, encoding="utf-8") as fh:
        man = json.load(fh)
    at = {p["name"]: p for p in P.list}
    for i, o in enumerate(man["objects"]):
        if o["base"] in MUSCLES:
            with open(os.path.join(P.out, "meshes.raw"), "r+b") as fh:
                fh.seek(o["offset"] + o["vcount"] * 12)
                fh.write(normals(at[o["name"]]).tobytes())
            old = P.R.by[o["name"]]
            man["objects"][i] = dict(old, tcount=o["tcount"], offset=o["offset"], replaces=o["replaces"], tissue_count=old["vcount"])
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(man, fh, ensure_ascii=False, indent=1)
    sys.stdout.flush()
    leave(code[0])


write()

"""Closes the slit under the buttock.

The Z-Anatomy "Gluteal fold" is a strip of 28 points between the gluteal
region and the thigh. Its straight edges miss the curved edges of both
neighbours by 1-2 mm, and the muscle shows through. The strip keeps its
points and gains a border that slides under the neighbours.

    blender -b --factory-startup --python tools/parts_pelle.py
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import Parts  # noqa: E402
from model_original import unit, vnormals, volume  # noqa: E402

REACH = 4.0  # mm under the neighbours
SINK = 0.5  # mm below their surface
THICK = 2.0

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
P.write()

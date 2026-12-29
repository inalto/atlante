"""Sanity check for build-data/raw (exporter -> packer contract, DESIGN.md section 5).

    python tools/check_raw.py [build-data/raw]

Exits non-zero if any hard check fails. Needs numpy.
"""

import collections
import json
import os
import sys

import numpy as np

REQUIRED = ["name", "base", "side", "kind", "collections", "parent", "attach_of",
            "color", "vcount", "tcount", "offset", "definition"]
KINDS = {"mesh", "curve", "attachment_origin", "attachment_insertion"}


def main():
    root = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", "build-data", "raw")
    with open(os.path.join(root, "manifest.json"), encoding="utf-8") as f:
        man = json.load(f)
    raw_path = os.path.join(root, "meshes.raw")
    size = os.path.getsize(raw_path)
    raw = np.memmap(raw_path, dtype=np.uint8, mode="r")
    errors = []

    def err(msg):
        if len(errors) < 50:
            print("ERROR:", msg)
        errors.append(msg)

    if man.get("units") != "m" or man.get("axes") != "blender":
        err("bad header units/axes: %r %r" % (man.get("units"), man.get("axes")))
    objs = man["objects"]
    names = set()
    gmin = np.full(3, np.inf)
    gmax = np.full(3, -np.inf)
    per_kind = collections.Counter()
    per_kind_t = collections.Counter()
    per_top = collections.Counter()
    per_top_t = collections.Counter()
    tot_v = tot_t = 0
    ranges = []
    deg = 0
    for o in objs:
        for k in REQUIRED:
            if k not in o:
                err("%s: missing field %s" % (o.get("name"), k))
        n = o["name"]
        if n in names:
            err("duplicate name %r" % n)
        names.add(n)
        if o["kind"] not in KINDS:
            err("%s: bad kind %r" % (n, o["kind"]))
        if o["side"] not in ("l", "r", None):
            err("%s: bad side %r" % (n, o["side"]))
        if o["kind"].startswith("attachment") and not o["attach_of"]:
            err("%s: attachment without attach_of" % n)
        if not o["kind"].startswith("attachment") and o["attach_of"] is not None:
            err("%s: attach_of on non-attachment" % n)
        if not o["collections"]:
            err("%s: empty collections" % n)
        c = o["color"]
        if c is not None and (len(c) != 3 or not all(np.isfinite(c))):
            err("%s: bad color %r" % (n, c))
        vc, tc, off = o["vcount"], o["tcount"], o["offset"]
        if vc <= 0 or tc <= 0:
            err("%s: empty mesh" % n)
            continue
        nbytes = vc * 24 + tc * 12
        if off < 0 or off % 4 or off + nbytes > size:
            err("%s: byte range %d+%d outside meshes.raw (%d)" % (n, off, nbytes, size))
            continue
        ranges.append((off, off + nbytes, n))
        pos = np.frombuffer(raw, dtype="<f4", count=vc * 3, offset=off).reshape(-1, 3)
        nor = np.frombuffer(raw, dtype="<f4", count=vc * 3, offset=off + vc * 12).reshape(-1, 3)
        idx = np.frombuffer(raw, dtype="<u4", count=tc * 3, offset=off + vc * 24).reshape(-1, 3)
        if not np.isfinite(pos).all():
            err("%s: non-finite positions" % n)
        if not np.isfinite(nor).all():
            err("%s: non-finite normals" % n)
        ln = np.linalg.norm(nor, axis=1)
        if np.abs(ln - 1).max() > 1e-3:
            err("%s: normals not unit length (max dev %.4f)" % (n, np.abs(ln - 1).max()))
        if idx.max() >= vc:
            err("%s: index %d >= vcount %d" % (n, idx.max(), vc))
        deg += int(((idx[:, 0] == idx[:, 1]) | (idx[:, 1] == idx[:, 2]) | (idx[:, 0] == idx[:, 2])).sum())
        gmin = np.minimum(gmin, pos.min(axis=0))
        gmax = np.maximum(gmax, pos.max(axis=0))
        per_kind[o["kind"]] += 1
        per_kind_t[o["kind"]] += tc
        top = o["collections"][0]
        per_top[top] += 1
        per_top_t[top] += tc
        tot_v += vc
        tot_t += tc

    ranges.sort()
    for a, b in zip(ranges, ranges[1:]):
        if b[0] < a[1]:
            err("overlapping ranges %s / %s" % (a[2], b[2]))
    if ranges and ranges[-1][1] != size:
        print("NOTE: meshes.raw has %d trailing bytes not referenced" % (size - ranges[-1][1]))

    for o in objs:
        if o["parent"] is not None and o["parent"] not in names:
            err("%s: parent %r not in manifest" % (o["name"], o["parent"]))

    # plausibility: ~1.8 m tall body, centred near x = 0 (Blender axes: Z up)
    height = gmax[2] - gmin[2]
    cx = (gmin[0] + gmax[0]) / 2
    if not (1.6 < height < 2.0):
        err("implausible height %.3f m" % height)
    if abs(cx) > 0.05:
        err("bounding box not centred on x=0 (centre %.3f)" % cx)
    if (gmax[0] - gmin[0]) > 1.2 or (gmax[1] - gmin[1]) > 0.8:
        err("bounding box too wide: %s .. %s" % (gmin.round(3), gmax.round(3)))

    print("objects            :", len(objs))
    print("meshes.raw bytes   :", size, "(%.1f MiB)" % (size / 2**20))
    print("total vertices     :", tot_v)
    print("total triangles    :", tot_t)
    print("degenerate tris    :", deg)
    print("bbox min / max (m) :", gmin.round(4).tolist(), gmax.round(4).tolist())
    print("height %.3f m, x-centre %.4f m" % (height, cx))
    print("per kind (objects / triangles):")
    for k in sorted(per_kind):
        print("  %-22s %5d %9d" % (k, per_kind[k], per_kind_t[k]))
    print("per top-level collection (objects / triangles):")
    for k in sorted(per_top):
        print("  %-36s %5d %9d" % (k, per_top[k], per_top_t[k]))
    sides = collections.Counter(o["side"] for o in objs)
    print("sides:", dict(sides))
    print("with definition:", sum(1 for o in objs if o["definition"]),
          " with color:", sum(1 for o in objs if o["color"] is not None),
          " with parent:", sum(1 for o in objs if o["parent"]))
    print("RESULT:", "FAIL (%d errors)" % len(errors) if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())

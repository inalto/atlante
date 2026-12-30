"""Final GLB/BLEND delivery and geometric audit for the female breast.

Called by parts_femminile_mammella.py before Parts.write(), which exits the
process.  Modelling coordinates are mm, +X left, -Y front, +Z up.  Blender
stores metres with the same axes; the glTF exporter converts to Y-up.
"""

import heapq
import json
import os
import struct

import bpy
import numpy as np
from mathutils import Vector
from mathutils.kdtree import KDTree

from model_original import components
from parts_common import compact, volume, weld


OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dist", "mammella_femminile")


def linear_hex(rgb):
    a = []
    for x in rgb[:3]:
        x = 12.92 * x if x <= .0031308 else 1.055 * x ** (1 / 2.4) - .055
        a.append(round(255 * min(1, max(0, x))))
    return "#" + "".join(f"{x:02X}" for x in a)


def fallback_colour(p):
    if p["kw"].get("tissue") == "Nerve":
        return "#D7BC55"
    if p["kw"].get("system") == "Vene":
        return "#53788F"
    if p["kw"].get("system") == "Linfatico":
        return "#77955B"
    if p["kw"].get("system") == "Arterie":
        return "#A64742"
    return "#C79A82"


def source_text(p, script):
    src = p["source"]
    if src == "own":
        return f"Modello 3D originale del progetto Atlante, CC BY-SA 4.0 (tools/{script})."
    if src == "za":
        return (f"Z-Anatomy, Gauthier Kervyn, CC BY-SA 4.0; pelle suddivisa e adattata dal progetto Atlante "
                f"(tools/{script}). https://github.com/Z-Anatomy/Models-of-human-anatomy")
    return src


def mesh_stats(p):
    v, f = p["v"], p["f"]
    edges = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1)
    _, count = np.unique(edges, axis=0, return_counts=True)
    area2 = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    sorted_faces = np.sort(f, axis=1)
    return {
        "name": p["name"],
        "triangles": int(len(f)),
        "open_edges": int((count == 1).sum()),
        "nonmanifold_edges": int((count > 2).sum()),
        "degenerate_triangles": int((area2 <= 1e-7).sum()),
        "duplicate_triangles": int(len(f) - len(np.unique(sorted_faces, axis=0))),
        "duplicate_vertices": int(len(v) - len(np.unique(np.round(v, 6), axis=0))),
        "disconnected_shells": int(len(np.unique(components(len(v), f)))),
        "volume_mm3": round(float(volume(v, f)), 3),
        "min_mm": np.round(v.min(0), 4).tolist(),
        "max_mm": np.round(v.max(0), 4).tolist(),
    }


def hull(points):
    """Monotone-chain convex hull, without a SciPy dependency."""
    pts = sorted(set(map(tuple, np.round(points, 8).tolist())))
    if len(pts) <= 1:
        return np.asarray(pts)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo, hi = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return np.asarray(lo[:-1] + hi[:-1])


def projected_diameter(v, origin, u, w):
    h = hull(np.stack([(v - origin) @ u, (v - origin) @ w], axis=1))
    if len(h) < 2:
        return 0.0
    d = h[:, None] - h[None]
    return float(np.sqrt((d * d).sum(2)).max())


def kd(points):
    tree = KDTree(len(points))
    for i, p in enumerate(points):
        tree.insert(p, i)
    tree.balance()
    return tree


def nearest_distance(points, vertices):
    if not len(points):
        return 0.0
    tree = kd(vertices)
    return float(max(tree.find(p)[2] for p in points))


def surface_graph(left, model):
    """The five outer skin sheets, welded along their exact shared borders."""
    surf = model.outside()
    vv, ff = [], []
    for p in left:
        if p["base"] not in model.REGIONS:
            continue
        v, f = p["v"], p["f"]
        outer = np.array([surf.b.find_nearest(x)[3] < .02 for x in v.tolist()])
        vv.append(v)
        ff.append(f[outer[f].all(1)])
    offset = 0
    faces = []
    for v, f in zip(vv, ff):
        faces.append(f + offset)
        offset += len(v)
    return weld(np.vstack(vv), np.vstack(faces))


def geodesic(v, f, start_point, end_point):
    adj = [[] for _ in range(len(v))]
    edges = np.unique(np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), axis=1), axis=0)
    for a, b in edges:
        d = float(np.linalg.norm(v[a] - v[b]))
        adj[a].append((b, d))
        adj[b].append((a, d))
    tree = kd(v)
    start = tree.find(start_point)[1]
    end = tree.find(end_point)[1]
    dist = np.full(len(v), np.inf)
    dist[start] = 0
    queue = [(0.0, start)]
    while queue:
        d, a = heapq.heappop(queue)
        if a == end:
            break
        if d != dist[a]:
            continue
        for b, w in adj[a]:
            nd = d + w
            if nd < dist[b]:
                dist[b] = nd
                heapq.heappush(queue, (nd, b))
    return {
        "distance_mm": round(float(dist[end]), 3),
        "start_projection_to_mesh_vertex_mm": round(float(np.linalg.norm(start_point - v[start])), 3),
        "end_projection_to_mesh_vertex_mm": round(float(np.linalg.norm(end_point - v[end])), 3),
        "start_vertex_mm": np.round(v[start], 4).tolist(),
        "end_vertex_mm": np.round(v[end], 4).tolist(),
        "method": "Dijkstra sul grafo degli spigoli della superficie cutanea esterna",
    }


def skin_audit(left, model):
    by_base = {p["base"]: p for p in left}
    w, g, lab = model.skin_faces()
    all_final = np.vstack([by_base[n]["v"] for n in model.REGIONS])
    external = model.rim_of(len(w), g)
    original_external = np.vstack([w[external, 3:6], w[external, 3:6] + w[external, 6:9]])
    per_region = {}
    internal_max = 0.0
    for k, name in enumerate(model.REGIONS):
        a, f = compact(w, g[lab == k])
        n = len(a)
        rim = model.rim_of(n, f)
        original = np.vstack([a[rim, 3:6], a[rim, 3:6] + a[rim, 6:9]])
        error = nearest_distance(original, by_base[name]["v"])
        per_region[name] = round(error, 6)
        internal_max = max(internal_max, error)
    return {
        "external_border_max_error_mm": round(nearest_distance(original_external, all_final), 6),
        "region_border_max_error_mm": round(internal_max, 6),
        "per_region_original_border_to_final_vertices_mm": per_region,
        "tolerance_mm": .05,
        "method": "Distanza massima dai vertici originali del bordo ai vertici finali; include i bordi condivisi e le pareti di 3 mm",
    }


def measurements(left, model):
    by_base = {p["base"]: p for p in left}
    c, n, u, w = model.around()
    nip = by_base["Nipple"]["v"]
    are = by_base["Areola"]["v"]
    # Weld/compact reorders vertices: recover the basal ring geometrically.
    axial = (nip - c) @ n
    basal_ring = nip[axial <= np.partition(axial, 60)[60]]
    base = basal_ring.mean(0)
    heights = (nip - base) @ n
    tip = nip[np.argmax((nip - base) @ n)]
    s, t = model.frame(tip[None])
    back = float(model.bilinear(model.room()[1], (s[0] - model.S0) / model.STEP, (t[0] - model.T0) / model.STEP))
    projection = float(back - (-((tip - model.C) @ model.A)))

    v, f = surface_graph(left, model)
    skin_bvh = model.outside().b
    jugular = np.array([1.0, -46.0, 1400.0])
    jugular_hit = skin_bvh.find_nearest(Vector(jugular))[0]
    jugular_projection = np.array(jugular_hit) if jugular_hit is not None else jugular

    # The mammary/inframammary shared cut line is the modelled fold.  Select
    # its point closest to the vertical through the nipple, at about z=1215.
    outer_sets = {}
    surf = model.outside()
    for name in ("Mammary region", "Inframammary region"):
        q = by_base[name]["v"]
        mask = np.array([surf.b.find_nearest(x)[3] < .02 for x in q.tolist()])
        outer_sets[name] = {tuple(x) for x in np.round(q[mask], 4)}
    shared = np.asarray(sorted(outer_sets["Mammary region"] & outer_sets["Inframammary region"]))
    if len(shared):
        target = np.array([base[0], base[1], 1215.0])
        fold = shared[np.argmin(np.linalg.norm(shared - target, axis=1))]
    else:
        fold = np.array([base[0], base[1], 1215.0])

    fat_volume = float(volume(by_base["Fat body of breast"]["v"], by_base["Fat body of breast"]["f"]))
    thickness = np.linalg.norm(model.skin_faces()[0][:, 6:9], axis=1)
    return {
        "jugular_notch_to_nipple_on_skin": dict(geodesic(v, f, jugular_projection, base),
            target_mm=198.0, acceptable_mm=[185.0, 210.0],
            anatomical_landmark_to_skin_projection_mm=round(float(np.linalg.norm(jugular - jugular_projection)), 3),
            note="Il punto giugulare fornito è proiettato sulla prima superficie cutanea disponibile prima del cammino geodetico."),
        "nipple_to_nipple": {"distance_mm": round(float(2 * base[0]), 3), "target_mm": 203.0,
            "acceptable_mm": [190.0, 215.0], "method": "Distanza fra i centri della base del capezzolo e del suo specchio"},
        "nipple_to_inframammary_fold_on_skin": dict(geodesic(v, f, base, fold), target_mm=77.0,
            acceptable_mm=[65.0, 90.0], fold_vertex_mm=np.round(fold, 4).tolist(),
            note="Il solco è rappresentato dal bordo condiviso fra regione mammaria e sottomammaria."),
        "areola_diameter_mm": {"value": round(projected_diameter(are, c, u, w), 3), "target": 40.0,
            "acceptable": [34.0, 45.0], "method": "Diametro del convex hull proiettato sul piano locale"},
        "nipple_diameter_mm": {"value": round(projected_diameter(nip, base, u, w), 3), "target": 12.0,
            "acceptable": [10.0, 13.0], "method": "Diametro massimo del convex hull proiettato sul piano locale"},
        "nipple_height_mm": {"value": round(float(heights.max() - heights.min()), 3), "target": 9.0,
            "acceptable": [7.0, 10.0], "method": "Escursione dei vertici lungo l'asse locale del capezzolo"},
        "nipple_base_center_mm": np.round(base, 4).tolist(),
        "nipple_base_target_mm": [102.0, -160.0, 1278.0],
        "nipple_base_target_error_mm": round(float(np.linalg.norm(base - np.array([102.0, -160.0, 1278.0]))), 3),
        "main_ducts": {"number": "9-10 (valore di progetto; non un conteggio topologico della mesh remeshata)",
            "diameter_mm": "2.0 nominale (valore di progetto; non una misura di ogni sezione)",
            "acceptable_number": [4, 18], "acceptable_diameter_mm": [1.5, 2.5]},
        "breast_projection_from_wall_mm": {"value": round(projection, 3), "target": 50.0,
            "acceptable": [45.0, 55.0], "method": "Punta del capezzolo meno primo impatto sulla parete, lungo l'asse della base"},
        "fat_body_volume_ml": {"value": round(fat_volume / 1000, 3), "target": 400.0, "acceptable": [300.0, 450.0],
            "note": "Volume del corpo adiposo, non volume dell'intero involucro cutaneo"},
        "skin_thickness_mm": {"design": 3.0, "source_sheet_min": round(float(thickness.min()), 4),
            "source_sheet_max": round(float(thickness.max()), 4), "note": "Offset prima della riduzione, conservata solo sui bordi fissi"},
    }


def restore_glb_names(path, exported_to_full):
    """Blender ID names may be shorter than anatomical names; restore glTF names."""
    with open(path, "rb") as fh:
        blob = fh.read()
    json_len = struct.unpack_from("<I", blob, 12)[0]
    doc = json.loads(blob[20:20 + json_len])
    for section in ("nodes", "meshes"):
        for item in doc.get(section, []):
            item["name"] = exported_to_full.get(item.get("name"), item.get("name"))
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    raw += b" " * ((-len(raw)) % 4)
    tail = blob[20 + json_len:]
    out = struct.pack("<III", 0x46546C67, 2, 20 + len(raw) + len(tail))
    out += struct.pack("<II", len(raw), 0x4E4F534A) + raw + tail
    with open(path, "wb") as fh:
        fh.write(out)


def export(P, model):
    if P.only:
        return
    left = [p for p in P.list if p["side"] == "l"]
    if len(left) != 21:
        raise RuntimeError(f"Expected 21 left objects, got {len(left)}")
    os.makedirs(OUT, exist_ok=True)
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete(use_global=False)
    parts_json, exported_names = [], {}
    for i, p in enumerate(left):
        v, f = p["v"] / 1000, p["f"]
        mesh = bpy.data.meshes.new(p["name"])
        mesh.from_pydata(v.tolist(), [], f.tolist())
        mesh.update()
        ob = bpy.data.objects.new(p["name"], mesh)
        bpy.context.scene.collection.objects.link(ob)
        ob["atlante_name"] = p["name"]
        ob.location = (0, 0, 0)
        ob.rotation_euler = (0, 0, 0)
        ob.scale = (1, 1, 1)
        rgb = p["kw"].get("color") or model.R.by[p["like"]].get("color")
        colour = linear_hex(rgb) if rgb is not None else fallback_colour(p)
        mat = bpy.data.materials.new(p["base"])
        mat.use_nodes = True
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        lin = []
        for k in (1, 3, 5):
            x = int(colour[k:k + 2], 16) / 255
            lin.append(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4)
        bsdf.inputs["Base Color"].default_value = (*lin, 1)
        bsdf.inputs["Roughness"].default_value = .68
        mesh.materials.append(mat)
        for poly in mesh.polygons:
            poly.use_smooth = True
        exported_names[ob.name] = p["name"]
        parts_json.append({"name": p["name"], "name_it": p["kw"].get("name_it", p["base"]),
            "name_la": p["kw"].get("name_la", ""), "tissue": p["kw"].get("tissue", "Skin"),
            "color": colour, "triangles": int(len(f)), "source": source_text(p, P.script),
            "desc_it": p["desc"]})
        ob.select_set(True)
    # Shared outer-surface normals prevent dark seams between the five closed
    # skin shells in the standalone GLB.  Atlante repeats this correction in
    # its own raw-mesh pipeline.
    outer_v, outer_f = surface_graph(left, model)
    outer_n = model.vnormals(outer_v, outer_f)
    normal_tree = kd(outer_v)
    for ob in bpy.context.scene.objects:
        if ob.type != "MESH" or ob.get("atlante_name", ob.name).replace(" (female).l", "") not in model.REGIONS:
            continue
        normals = []
        for vertex in ob.data.vertices:
            _, i, d = normal_tree.find(np.asarray(vertex.co[:]) * 1000)
            normals.append((outer_n[i] if d < .01 else np.asarray(vertex.normal[:])).tolist())
        ob.data.normals_split_custom_set_from_vertices(normals)
        ob.data.update()
    bpy.context.view_layer.objects.active = bpy.data.objects[next(iter(exported_names))]
    bpy.context.scene.unit_settings.system = "METRIC"
    bpy.context.scene.unit_settings.scale_length = 1.0
    blend = os.path.join(OUT, "mammella_femminile.blend")
    glb = os.path.join(OUT, "mammella_femminile.glb")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB", use_selection=True,
        export_yup=True, export_apply=True, export_materials="EXPORT", export_cameras=False, export_lights=False)
    restore_glb_names(glb, exported_names)
    stats = [mesh_stats(p) for p in left]
    controls = {
        "schema": "mammella-femminile-controlli-v1",
        "coordinate_modellazione": {"unita": "mm", "assi": "+X sinistra, -Y davanti, +Z alto"},
        "coordinate_glb": {"unita": "m", "assi": "+X sinistra, +Y alto, +Z davanti",
            "conversione": "(x,y,z) mm -> (0.001*x,0.001*z,-0.001*y) m"},
        "oggetti_lato_sinistro": len(left), "triangoli_lato_sinistro": int(sum(len(p["f"]) for p in left)),
        "intervallo_triangoli_richiesto": [120000, 230000], "triangoli_preferito_massimo": 180000,
        "oggetti": stats, "misure": measurements(left, model), "bordi_cute": skin_audit(left, model),
        "auto_intersezioni": {"stato": "verifica visiva limitata; non eseguito un test globale esaustivo di auto-intersezione"},
        "anteprime_consegna": {"stato": "due dettagli della sola irregolarità cutanea superiore; nessuna vista d'insieme, areola o capezzolo"},
        "revisione_visiva": {"stato": "non si osservano più gli affioramenti gialli corretti; nelle viste frontali resta una piccola irregolarità lineare nella cute superiore, da revisionare"},
        "rapporti_con_muscoli_fascia_coste": {"stato": "non certificato dal solo controllo topologico; verifica geometrica e visiva separata"},
        "collegamenti_ai_tronchi": {"stato": "origini costruite 0.45-0.55 mm dentro le superfici dei tronchi; contatto visivo da revisionare"},
        "nota": "Modello didattico schematico. Le misure dichiarate come valori di progetto non sono misurazioni della mesh. Revisione anatomica richiesta.",
    }
    for name, data in (("parti.json", parts_json), ("controlli.json", controls)):
        with open(os.path.join(OUT, name), "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
    readme = """MAMMELLA FEMMINILE — MODELLO DIDATTICO PER ATLANTE

CONTENUTO
21 oggetti del lato sinistro, con il suffisso .l, in mammella_femminile.glb.
Il file mammella_femminile.blend conserva la stessa scena in coordinate Blender.
Il raw Atlante contiene anche i 21 oggetti destri ottenuti per specchiatura.

COORDINATE
Modellazione e controlli: millimetri; +X sinistra, -Y davanti, +Z alto.
Blender: metri, stessa orientazione; trasformazioni degli oggetti identità.
GLB: metri, Y-up; conversione (x,y,z) mm -> (0.001*x,0.001*z,-0.001*y) m.
Nessun ricentramento, rotazione o scala aggiuntiva.

PROGRAMMI
Blender 5.3.1 (mesh, riduzione, materiali, BLEND e GLB) e NumPy.
Script riproducibili: tools/parts_femminile_mammella.py,
tools/mammella_delivery.py e strumenti di tools/parts_common.py.

ORIGINE E LICENZE
Cute: Z-Anatomy / Gauthier Kervyn, CC BY-SA 4.0, suddivisa e adattata.
https://github.com/Z-Anatomy/Models-of-human-anatomy
Lobi, dotti e seni: Human Reference Atlas (HuBMAP), K. Browne e H. Schlehlein,
CC BY 4.0, https://doi.org/10.48539/HBM533.BNJL.834; adattamento non rigido
dalla posizione supina a quella eretta. Riferimento destro:
https://doi.org/10.48539/HBM235.CHRK.259
Grasso, legamenti, areola, tubercoli, capezzolo, rami vascolari e nervosi,
linfonodi paramammari e linfatici: geometria originale Atlante, CC BY-SA 4.0.
Il modello complessivo è distribuito con CC BY-SA 4.0. Le singole descrizioni
in parti.json riportano la provenienza di ciascun oggetto.

APPROSSIMAZIONI E LIMITI
Modello di una forma adulta tipica, non di una paziente e non un ideale estetico.
Ghiandola e dotti derivano da un singolo riferimento e sono adattati al torace.
Numero dei dotti principali e diametro nominale restano valori di progetto.
La presenza dei seni galattofori è discussa e sono mantenuti discreti.
Vasi, nervi e linfatici sono percorsi didattici semplificati, non una dissezione.
Nessuna texture o dettaglio microscopico; il rilievo sotto 0.3 mm è materiale.
I linfonodi e i tubercoli sono più gusci chiusi nello stesso oggetto.
Il volume riportato è quello del corpo adiposo, non dell'involucro cutaneo.
Il controllo topologico non equivale a un test globale di auto-intersezione.
La revisione di un anatomista è necessaria prima della pubblicazione didattica.
Non usare per diagnosi, pianificazione chirurgica o decisioni cliniche.

VERIFICHE
controlli.json riporta bordi aperti, spigoli non-manifold, degeneri, duplicati,
volume, ingombri, gusci, triangoli, misure e conservazione dei bordi cutanei.
Sono distinte le misure ottenute dalla mesh e le stime di progetto.
Non si osservano più gli affioramenti gialli corretti. Nelle viste frontali
resta una piccola irregolarità lineare nella cute superiore, da revisionare.
La consegna include solo due dettagli di questa zona: nessuna vista d'insieme,
nessuna immagine di areola o capezzolo. Script: tools/dettagli_mammella.py.
Le copie di mammella_delivery.py e dettagli_mammella.py sono incluse in tools/
come riferimento; richiedono struttura, dati e dipendenze del progetto Atlante.
"""
    with open(os.path.join(OUT, "LEGGIMI.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(readme)
    print(f"DELIVERY {len(left)} objects, {controls['triangoli_lato_sinistro']} triangles/side -> {OUT}", flush=True)

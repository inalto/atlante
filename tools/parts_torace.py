"""Heart, serous membranes, bone marrow, subcutaneous fat (area "torace").

    blender -b --factory-startup --python tools/parts_torace.py -- [--only WORD]
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_common import *  # noqa: E402,F401,F403
from parts_vasi import Lift  # noqa: E402

P = Parts("torace", "parts_torace.py")
R, S = P.R, P.R.surf
X, Y, Z = np.eye(3)


# In the source the heart sinks through the diaphragm: it is raised a little,
# with everything on and in it (parts_vasi.py does the same for the vessels).
LIFT = Lift(R)
LIFTED = True


def wanted(*names):
    return not P.only or any(w.lower() in n.lower() for w in P.only for n in names)


FMA = {"FJ2420": 7242, "FJ2432": 7243, "FJ2421": 7238, "FJ2433": 7239, "FJ2436": 7240}
BONES = {"sternum": "dello sterno", "vertebral bodies": "dei corpi vertebrali", "sacrum": "dell'osso sacro", "hip bone": "dell'osso dell'anca", "femur": "del femore",
         "humerus": "dell'omero", "tibia": "della tibia", "fibula": "del perone", "radius": "del radio", "ulna": "dell'ulna"}
BONES_LA = {"sternum": "sterni", "vertebral bodies": "corporum vertebrarum", "sacrum": "ossis sacri", "hip bone": "ossis coxae", "femur": "femoris",
            "humerus": "humeri", "tibia": "tibiae", "fibula": "fibulae", "radius": "radii", "ulna": "ulnae"}
NAMES = {  # Italian and Latin names that TA2 lacks or words poorly
    "Anterior leaflet of left atrioventricular valve": ("Lembo anteriore della valvola mitrale", "Cuspis anterior valvae atrioventricularis sinistrae"),
    "Posterior leaflet of left atrioventricular valve": ("Lembo posteriore della valvola mitrale", "Cuspis posterior valvae atrioventricularis sinistrae"),
    "Superior leaflet of right atrioventricular valve": ("Lembo superiore (anteriore) della valvola tricuspide", "Cuspis superior valvae atrioventricularis dextrae"),
    "Inferior leaflet of right atrioventricular valve": ("Lembo inferiore (posteriore) della valvola tricuspide", "Cuspis inferior valvae atrioventricularis dextrae"),
    "Septal leaflet of right atrioventricular valve": ("Lembo settale della valvola tricuspide", "Cuspis septalis valvae atrioventricularis dextrae"),
    "Chordae tendineae of left atrioventricular valve": ("Corde tendinee della valvola mitrale", "Chordae tendineae valvae atrioventricularis sinistrae"),
    "Chordae tendineae of right atrioventricular valve": ("Corde tendinee della valvola tricuspide", "Chordae tendineae valvae atrioventricularis dextrae"),
    "Superior papillary muscle of left ventricle": ("Muscolo papillare superiore del ventricolo sinistro", "Musculus papillaris superior ventriculi sinistri"),
    "Aortic fibrous ring": ("Anello fibroso aortico", "Anulus aorticus"),
    "Left fibrous trigone": ("Trigono fibroso sinistro", "Trigonum fibrosum sinistrum"),
    "Pulmonary fibrous ring": ("Anello fibroso polmonare", "Anulus pulmonalis"),
}
RED_IT = "Midollo osseo rosso contenuto nell'osso spugnoso "
YEL_IT = "Midollo osseo giallo, fatto soprattutto di cellule adipose, nella cavità midollare della diafisi "
FAT_TXT = "Strato di tessuto connettivo e adiposo fra il derma e la fascia che riveste i muscoli "
TEXT = {
    "Anterior leaflet of left atrioventricular valve": "Il più ampio e mobile dei due lembi della mitrale, in continuità fibrosa con la valvola aortica. In diastole pende nel ventricolo sinistro; in sistole si chiude contro il lembo posteriore e impedisce il reflusso nell'atrio.",
    "Posterior leaflet of left atrioventricular valve": "Lembo basso e largo della mitrale, inserito su circa due terzi dell'anello fibroso sinistro e di solito diviso in tre festoni. Combacia con il lembo anteriore quando il ventricolo si contrae.",
    "Superior leaflet of right atrioventricular valve": "Il più grande dei tre lembi della tricuspide, detto anche anteriore, teso fra l'orifizio atrioventricolare e l'infundibolo. Riceve corde tendinee soprattutto dal muscolo papillare anteriore e dal settale.",
    "Inferior leaflet of right atrioventricular valve": "Lembo della tricuspide rivolto verso la faccia diaframmatica del ventricolo destro, detto anche posteriore. Riceve corde tendinee dai muscoli papillari anteriore e inferiore.",
    "Septal leaflet of right atrioventricular valve": "Lembo della tricuspide attaccato al setto interventricolare, con corde in gran parte nate direttamente dal setto. La sua inserzione delimita il triangolo di Koch, dove si trova il nodo atrioventricolare.",
    "Chordae tendineae of left atrioventricular valve": "Cordoni fibrosi tesi fra i due muscoli papillari del ventricolo sinistro e il margine e la faccia ventricolare dei lembi della mitrale. Durante la sistole impediscono ai lembi di rovesciarsi nell'atrio.",
    "Chordae tendineae of right atrioventricular valve": "Cordoni fibrosi che uniscono i muscoli papillari del ventricolo destro e il setto ai tre lembi della tricuspide. Durante la sistole impediscono ai lembi di rovesciarsi nell'atrio.",
    "Superior papillary muscle of left ventricle": "Rilievo muscolare della parete del ventricolo sinistro, detto anche anterolaterale. Le sue corde tendinee vanno a entrambi i lembi della mitrale; di solito è irrorato sia dal ramo interventricolare anteriore sia dal circonflesso.",
    "Left fibrous ring": "Anello di connettivo denso attorno all'orifizio atrioventricolare sinistro, su cui si inseriscono i lembi della mitrale. Separa la muscolatura dell'atrio da quella del ventricolo e così isola elettricamente le due cavità.",
    "Right fibrous ring": "Anello di connettivo denso, più sottile e incompleto del sinistro, attorno all'orifizio atrioventricolare destro. Dà inserzione ai lembi della tricuspide e separa il miocardio atriale da quello ventricolare.",
    "Aortic fibrous ring": "Sostegno fibroso alla base della valvola aortica, unito ai due trigoni e all'anello mitralico. Nel vivente l'inserzione delle cuspidi non è un cerchio piano ma una corona a tre punte.",
    "Pulmonary fibrous ring": "Sostegno fibroso alla radice del tronco polmonare, sopra l'infundibolo del ventricolo destro. È sottile e poco distinto, più debole di quello aortico.",
    "Right fibrous trigone": "Massa di connettivo denso al centro del cuore, fra l'anello aortico e i due anelli atrioventricolari. Con la parte membranosa del setto forma il corpo fibroso centrale, attraversato dal fascio atrioventricolare.",
    "Left fibrous trigone": "Ispessimento fibroso fra l'anello aortico, sotto la cuspide coronarica sinistra, e l'anello mitralico. Insieme al trigono destro ancora la mitrale alla radice aortica.",
    "Septomarginal trabecula": "Trabecola muscolare che attraversa il ventricolo destro dal setto alla base del muscolo papillare anteriore, detta anche banda moderatrice. Porta con sé la branca destra del fascio atrioventricolare.",
    "Sinu-atrial node": "Piccolo fuso di cellule specializzate nella parete dell'atrio destro, vicino allo sbocco della vena cava superiore, lungo la cresta terminale. Genera l'impulso che dà il ritmo al cuore.",
    "Atrioventricular node": "Gruppo di cellule specializzate sotto l'endocardio dell'atrio destro, nel triangolo di Koch, vicino all'apertura del seno coronario. Rallenta l'impulso prima di passarlo ai ventricoli.",
    "Atrioventricular bundle": "Cordone di fibre specializzate, o fascio di His, che dal nodo atrioventricolare attraversa il trigono fibroso destro e raggiunge il setto. È l'unica via normale di conduzione fra atri e ventricoli.",
    "Right bundle branch": "Ramo del fascio atrioventricolare che scende sul lato destro del setto ed entra nella trabecola settomarginale. Porta l'impulso al muscolo papillare anteriore e alla parete del ventricolo destro.",
    "Left bundle branch": "Ramo del fascio atrioventricolare che si apre a ventaglio sotto l'endocardio del lato sinistro del setto. Si divide in un fascicolo anteriore, uno posteriore e spesso uno settale.",
    "Subendocardial branches": "Rete terminale del sistema di conduzione, o fibre di Purkinje, sotto l'endocardio dei due ventricoli. Distribuisce l'impulso al miocardio quasi nello stesso istante, a partire dall'apice.",
    "Parietal pleura": "Foglietto sieroso che riveste la parete della cavità pleurica: coste, diaframma, mediastino e cupola sopra la prima costa. È innervato dai nervi intercostali e frenico ed è sensibile al dolore.",
    "Visceral pleura": "Foglietto sieroso che aderisce alla superficie del polmone e, nell'organo reale, penetra nelle scissure fra i lobi. All'ilo continua nella pleura parietale; fra i due foglietti c'è un velo di liquido.",
    "Fibrous pericardium": "Sacco di connettivo denso che racchiude il cuore e la radice dei grandi vasi. In basso è fuso con il centro tendineo del diaframma, in alto continua nella parete dei vasi; limita la dilatazione improvvisa del cuore.",
    "(Anteromedial basal segmental bronchus of left lung)": "Breve tronco che nasce dal bronco lobare inferiore sinistro e si divide nei bronchi segmentari basale mediale (BVII) e basale anteriore (BVIII). È la disposizione più comune nel polmone sinistro.",
    "Red bone marrow of sternum": RED_IT + "del manubrio e del corpo dello sterno. Produce cellule del sangue per tutta la vita; qui, vicino alla pelle, si può eseguire l'aspirato midollare.",
    "Red bone marrow of vertebral bodies": RED_IT + "dei corpi vertebrali, dal dente dell'epistrofeo a L5. Nell'adulto le vertebre contengono una parte importante del midollo che produce sangue.",
    "Red bone marrow of sacrum": RED_IT + "del sacro, fra le due lamine di osso compatto e attorno ai fori sacrali. Nell'adulto resta attivo nella produzione del sangue.",
    "Red bone marrow of hip bone": RED_IT + "di ileo, ischio e pube, quasi assente dove i due tavolati si toccano. La cresta iliaca posteriore è la sede abituale della biopsia e del prelievo di midollo.",
    "Red bone marrow of femur": RED_IT + "dell'estremità prossimale del femore. Nell'adulto è qui che, fra le ossa dell'arto inferiore, resta midollo attivo, mescolato a midollo giallo nella testa e nel grande trocantere.",
    "Red bone marrow of humerus": RED_IT + "dell'estremità prossimale dell'omero. Nell'adulto ne resta soprattutto nella metafisi, mentre la testa contiene in gran parte midollo giallo.",
    "Yellow bone marrow of femur": YEL_IT + "del femore. In caso di forte perdita di sangue può tornare in parte a produrre cellule sanguigne.",
    "Yellow bone marrow of tibia": YEL_IT + "della tibia. Dopo una frattura gocce del suo grasso possono entrare in circolo e causare un'embolia adiposa.",
    "Yellow bone marrow of fibula": YEL_IT + "del perone, stretta e circondata da una corticale spessa.",
    "Yellow bone marrow of humerus": YEL_IT + "dell'omero, fra il collo chirurgico e il terzo distale, dove il canale si chiude sopra la fossa olecranica.",
    "Yellow bone marrow of radius": YEL_IT + "del radio, dal di sotto della tuberosità fino al terzo distale.",
    "Yellow bone marrow of ulna": YEL_IT + "dell'ulna, che si restringe verso il polso.",
    "Subcutaneous tissue of head": FAT_TXT + "della testa. Nel cuoio capelluto è denso e aderente, ricco di vasi; nella guancia è più spesso e morbido.",
    "Subcutaneous tissue of neck": FAT_TXT + "del collo. Nella parte anteriore e laterale contiene il platisma e le vene giugulari esterna e anteriore.",
    "Subcutaneous tissue of thorax": FAT_TXT + "del torace. Sul gran pettorale accoglie la mammella; sullo sterno è molto sottile.",
    "Subcutaneous tissue of abdomen": FAT_TXT + "della parete addominale. Sotto l'ombelico si distinguono uno strato superficiale adiposo (fascia di Camper) e uno profondo membranoso (fascia di Scarpa).",
    "Subcutaneous tissue of back": FAT_TXT + "del dorso. È spesso e solcato da tralci fibrosi che fissano la pelle alla fascia, soprattutto lungo la linea mediana.",
    "Subcutaneous tissue of buttock": FAT_TXT + "della natica, uno dei depositi di grasso più spessi del corpo. Attutisce la pressione sul grande gluteo e sulla tuberosità ischiatica quando si sta seduti.",
    "Subcutaneous tissue of arm": FAT_TXT + "della spalla e del braccio. Vi decorrono le vene cefalica e basilica e i nervi cutanei; è più spesso dietro, sul tricipite.",
    "Subcutaneous tissue of forearm": FAT_TXT + "dell'avambraccio. È sottile e lascia vedere le vene superficiali, usate per i prelievi.",
    "Subcutaneous tissue of hand": FAT_TXT + "della mano. Sul palmo è diviso da setti fibrosi che fissano la pelle all'aponeurosi palmare; sul dorso è lasso e la pelle scorre.",
    "Subcutaneous tissue of thigh": FAT_TXT + "della coscia. Contiene la grande safena e i linfonodi inguinali superficiali; è più spesso nella parte alta e laterale.",
    "Subcutaneous tissue of leg": FAT_TXT + "della gamba. È quasi assente sulla faccia mediale della tibia, più spesso sul polpaccio, dove scorre la piccola safena.",
    "Subcutaneous tissue of foot": FAT_TXT + "del piede. Sotto il calcagno e le teste metatarsali forma cuscinetti di grasso chiusi fra setti fibrosi, che assorbono il carico del passo; sul dorso è sottile.",
}


def add(base, mesh, like, **kw):
    """P.add with the texts above."""
    if base in NAMES:
        kw["name_it"], kw["name_la"] = NAMES[base]
    for w, it, la in (("Red", "rosso", "rubra"), ("Yellow", "giallo", "flava")):
        if base.startswith(w + " bone marrow of "):
            b = base.split(" of ", 1)[1]
            kw["name_it"], kw["name_la"] = "Midollo osseo %s %s" % (it, BONES[b]), "Medulla ossium %s %s" % (la, BONES_LA[b])
    kw.pop("color", None)
    if LIFTED and wanted(base):
        v, f = mesh() if callable(mesh) else mesh
        mesh = LIFT.heart(v), f
    P.add(base, mesh, like, TEXT[base], **kw)



# ------------------------------------------------------------------ heart
heart, res = register([(bp3d(a)[0], S(b)) for a, b in (
    ("FJ2429", "Inferior papillary muscle of left ventricle"), ("FJ2437", "Septal papillary muscle of right ventricle"),
    ("FJ2439", "Right atrium"), ("FJ2438", "Left atrium"))])
print("BodyParts3D heart: scale %.4f, shift %s, residuals (median, p90) %s mm" % (heart.s, heart.t.round(1), res))


def hb(fj):
    v, f = bp3d(fj)
    return heart(v), f


def split_leaflet(v0, f0, reach=3.5, level=.76, rim=1.2):
    """BodyParts3D leaflets carry their chordae. Curtain and cords are told
    apart by the surface around each point: flat and wide, or a thin rod."""
    v, f = subdivide(v0, f0, 1.6)  # the first vertices stay those of v0
    c = v[f].mean(1)
    w = np.linalg.norm(np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]), axis=1)
    own = np.empty(len(v), int)
    own[f.ravel()] = np.repeat(np.arange(len(f)), 3)
    e = np.sort(np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]]), 1)
    o = np.lexsort(e.T)
    k = np.nonzero((e[o[1:]] == e[o[:-1]]).all(1))[0]
    near = [[] for _ in f]
    for i, j in zip((o[k] % len(f)).tolist(), (o[k + 1] % len(f)).tolist()):
        near[i].append(j)
        near[j].append(i)
    cl = c.tolist()
    s = np.empty(len(v0))
    for i, (x, y, z) in enumerate(v0.tolist()):
        todo, seen = [own[i]], {own[i]}  # only what is joined to the point within the ball
        while todo:
            for j in near[todo.pop()]:
                if j not in seen:
                    q = cl[j]
                    if (q[0] - x) ** 2 + (q[1] - y) ** 2 + (q[2] - z) ** 2 < reach ** 2:
                        seen.add(j)
                        todo.append(j)
        k = list(seen)
        q = c[k] - np.average(c[k], axis=0, weights=w[k] + 1e-9)
        ev = np.linalg.eigvalsh((q * w[k, None]).T @ q)
        s[i] = np.sqrt(max(ev[1], 0) / max(ev[2], 1e-9)) - level
    s = np.r_[s, np.zeros(len(v) - len(v0))]
    s = smooth(smooth(s, f, 12, fixed=np.arange(len(v0))), f, 4)
    k = (s > 0)[f].all(1)
    g = f[k]
    lab = components(len(v), g)
    cnt = np.bincount(lab[g[:, 0]], w[k], len(v))
    core = np.unique(g[cnt[lab[g[:, 0]]] > .25 * cnt.max()])  # its two faces
    # The curtain: its flat core and what lies within `rim` mm of it on the surface.
    a = np.concatenate([e, e[:, ::-1]])
    d = np.linalg.norm(v[a[:, 0]] - v[a[:, 1]], axis=1)

    def spread(start):
        far = np.full(len(v), 1e4)
        far[start] = 0
        for _ in range(80):
            np.minimum.at(far, a[:, 1], far[a[:, 0]] + d)
        return far
    far, reachout = spread(core), 2.8
    g = f[(far > reachout)[f].all(1)]
    lab = components(len(v), g)
    top = np.zeros(len(v))
    np.maximum.at(top, lab, np.where(far > reachout, far, 0))
    cord = spread((far > reachout) & (top[lab] > 7))
    far[cord > reachout - rim + .5] = 0  # the thick attached border is not a cord
    far[cord == 0] = 9
    s = smooth(np.clip(rim - far, -4, 4), f, 5)[:len(v0)]
    return close(*clip(v0, f0, s)[:2]), close(*clip(v0, f0, -s)[:2])


LEAFLETS = {"FJ2420": "Anterior leaflet of left atrioventricular valve", "FJ2432": "Posterior leaflet of left atrioventricular valve",
            "FJ2421": "Superior leaflet of right atrioventricular valve", "FJ2433": "Inferior leaflet of right atrioventricular valve",
            "FJ2436": "Septal leaflet of right atrioventricular valve"}
LEAF = "Posterior leaflet of left atrioventricular valve"
SPLIT = {k: split_leaflet(*hb(k)) for k in LEAFLETS} if wanted("chordae", *LEAFLETS.values()) else {}
if SPLIT:
    for fj, n in LEAFLETS.items():
        add(n, SPLIT[fj][0], LEAF, source="%s, FMA%d" % (fj, FMA[fj]), tissue="Tendon", **({"replaces": [n]} if n in R.by else {}))
    add("Chordae tendineae of left atrioventricular valve", lambda: join(SPLIT["FJ2420"][1], SPLIT["FJ2432"][1]), LEAF, source="FJ2420 e FJ2432, FMA7242")
    add("Chordae tendineae of right atrioventricular valve", lambda: join(*[SPLIT[k][1] for k in ("FJ2421", "FJ2433", "FJ2436")]), LEAF, source="FJ2421, FJ2433 e FJ2436, FMA7238")
add("Superior papillary muscle of left ventricle", lambda: hb("FJ2418"), "Inferior papillary muscle of left ventricle",
      source="FJ2418, FMA7265", parent="Left ventricle", tissue="Myocardium")


def rims(name):
    """Boundary loops of an open mesh, points in order."""
    v, f = R.mesh(name)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    after = {}
    for i, j in e[cnt[inv.ravel()] == 1].tolist():
        after.setdefault(i, []).append(j)
    out = []
    while after:
        a = next(iter(after))
        ring = [a]
        while ring[-1] in after:
            q = after[ring[-1]]
            j = q.pop()
            if not q:
                del after[ring[-1]]
            if j == a:
                break
            ring.append(j)
        out.append(v[ring])
    return out


def rim_near(name, c):
    return min((r for r in rims(name) if len(r) > 5), key=lambda r: np.linalg.norm(r.mean(0) - c))


def even(ring, n, soft=3):
    """Closed curve: smoothed and resampled evenly."""
    for _ in range(soft):
        ring = ring + .5 * ((np.roll(ring, 1, 0) + np.roll(ring, -1, 0)) / 2 - ring)
    return resample(np.vstack([ring, ring[:1]]), n + 1)[:-1]


def ring_tube(ring, r, sides=10, n=90):
    """Closed tube along a closed curve."""
    c = even(ring, n)
    t = unit(np.roll(c, -1, 0) - np.roll(c, 1, 0))
    axis = np.linalg.svd(c - c.mean(0))[2][2]
    a = unit(np.cross(t, axis))
    b = np.cross(t, a)
    g = np.linspace(0, 2 * np.pi, sides, endpoint=False)
    v = (c[:, None] + r * (np.cos(g)[None, :, None] * a[:, None] + np.sin(g)[None, :, None] * b[:, None])).reshape(-1, 3)
    i, j = np.meshgrid(np.arange(n), np.arange(sides), indexing="ij")
    p, q, i2 = i * sides + j, i * sides + (j + 1) % sides, (i + 1) % n * sides
    f = np.concatenate([np.stack([p, q, i2 + (j + 1) % sides], -1).reshape(-1, 3), np.stack([p, i2 + (j + 1) % sides, i2 + j], -1).reshape(-1, 3)])
    return (v, f) if volume(v, f) > 0 else (v, f[:, ::-1])


MIT = rim_near("Left ventricle", (23.5, 4, 1286))
AOR = rim_near("Left ventricle", (12, -24, 1316))
TRI = rim_near("Right ventricle", (-10.5, -30, 1284))
PUL = min(rims("Pulmonary trunk"), key=lambda r: r.mean(0)[2])
HEART = "Left ventricle"
SKEL = dict(group="Fibrous skeleton of heart", tissue="Tendon")


def plate(points, faces, r, step=.9):
    """Rounded plate over a few triangles, 2 r thick."""
    p = np.array(points, float)
    t = Surf(*subdivide(p, np.array(faces), 3.0))
    return isosurface(lambda x: t.dist(x) - r, p.min(0) - r - 2, p.max(0) + r + 2, step, tidy=4)


add("Left fibrous ring", lambda: ring_tube(MIT, 1.3), HEART, **SKEL)
add("Right fibrous ring", lambda: ring_tube(TRI, 1.3), HEART, **SKEL)
add("Aortic fibrous ring", lambda: ring_tube(AOR, 1.2), HEART, **SKEL)
add("Pulmonary fibrous ring", lambda: ring_tube(PUL, 1.1), HEART, **SKEL)
add("Right fibrous trigone", lambda: plate([(8, -11.5, 1305), (11, -9.5, 1307), (-2, -17.5, 1292), (15.5, -5.5, 1290), (-1.5, -14, 1283), (12.5, -7, 1283)],
                                             [(0, 1, 3), (0, 3, 2), (2, 3, 4), (4, 3, 5)], 1.2), HEART, **SKEL)
add("Left fibrous trigone", lambda: plate([(22, -12.5, 1318.5), (25.5, -14.5, 1321), (26, -1.5, 1301), (33, 4.5, 1301.5), (27, -6, 1308)],
                                            [(0, 1, 4), (0, 4, 2), (4, 3, 2)], 1.1), HEART, **SKEL)

# ---- papillary muscles, moderator band, conducting system: on the inner
# faces of the ventricles (BodyParts3D cavities of the same heart).
LVC, RVC, RAC, LAC = (Surf(*hb(k)) for k in ("FJ2422", "FJ2423", "FJ2424", "FJ2425"))


def on_wall(cavity, pts, depth, n=None):
    """Curve through `pts` laid on the inner face of a cavity, `depth` mm into the wall."""
    c = spline(pts, n or max(6, int(np.linalg.norm(np.diff(pts, axis=0), axis=1).sum() / 1.5)))
    for _ in range(3):
        c = np.array([(lambda q: q[0] + q[1] * depth)(cavity.near(x)) for x in c])
        c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
    return c


def moderator():
    a, b = (30, -44, 1263), (39, -72, 1257)
    c = spline([a, (31, -53, 1258), (35, -63, 1254.5), b], 14)
    r = np.interp(np.linspace(0, 1, 14), [0, .22, .5, .8, 1], [4.2, 2.9, 2.4, 2.8, 4.4])
    legs = sd_tube([a, (24, -36, 1272)], [3.4, 1.6]), sd_tube([a, (35, -49, 1254)], [3.2, 1.6])
    inside = sd_surf(RVC)
    return isosurface(both(blend(4, sd_tube(c, r), *legs), lambda p: inside(p) - 1.2), (14, -84, 1244), (50, -28, 1282), 1.0)


add("Septomarginal trabecula", moderator, HEART, parent="Right ventricle", tissue="Myocardium")

NODES = dict(group="Conducting system of heart", tissue="Nerve")


def sa_node():
    ra = S("Right atrium")
    c = []
    for p in spline([(-31, -26, 1335), (-34, -23, 1328), (-37, -19, 1320)], 9):
        q, n, _ = ra.near(p)
        c.append(q + n * .2)
    n = unit(np.mean([ra.near(p)[1] for p in c], 0))
    return tube(c, [.7, 1.3, 1.7, 1.9, 1.9, 1.7, 1.4, 1.0, .5], sides=12, flat=.45, up=n, step=.8)


HIS = [(0, -11, 1278), (1.2, -13.6, 1284), (3.5, -15.5, 1291), (6.3, -18.5, 1297), (9, -21.5, 1298)]
add("Sinu-atrial node", sa_node, HEART, **NODES)
add("Atrioventricular node", lambda: isosurface(sd_ellipsoid((-.2, -10.6, 1277), (3.2, 1.7, 1.1), ((.15, -.3, .94), (-.5, .75, .3), (.8, .55, .05))),
                                                  (-6, -17, 1271), (6, -4, 1283), .4), HEART, **NODES)
add("Atrioventricular bundle", lambda: tube(HIS, 1.0, sides=10, step=1), HEART, **NODES)
RB = [(9, -21.5, 1298), (13, -26, 1290), (19, -32, 1279), (25, -38, 1270), (30, -45, 1263)]
add("Right bundle branch", lambda: tube(np.vstack([[HIS[-1]], on_wall(RVC, RB[1:], .5), spline([(31, -53, 1258.6), (35, -63, 1255), (39, -71, 1257)], 10)]),
                                          .75, sides=8, step=1.2), HEART, **NODES)
LB = [[(9, -21.5, 1298), (13, -21.5, 1294), (17, -22, 1287)],
      [(17, -22, 1287), (24, -29, 1281), (32, -39, 1275), (38, -46, 1270)],
      [(17, -22, 1287), (24, -26, 1276), (34, -34, 1265), (44, -42, 1257)],
      [(17, -22, 1287), (20, -14, 1276), (30, -5, 1262), (44, -4, 1255), (56, -12, 1255)]]


def left_branch():
    out = []
    for k, pts in enumerate(LB):
        c = on_wall(LVC, pts, .45)
        n = unit(np.mean([LVC.near(p)[1] for p in c], 0))
        r = np.linspace(1.3, 3.0, len(c)) if k == 0 else np.linspace(1.8, .7, len(c))
        if k == 0:
            c = np.vstack([[HIS[-1]], c[1:]])
        out.append(tube(c, r, sides=10, flat=.3, up=n, step=1.2))
    return join(*out)


def twigs():
    """Subendocardial network: walks over the inner faces, forking on the way."""
    rng, out = np.random.default_rng(4), []

    def walk(cav, p, d, left, r):
        c = [p]
        fork = rng.uniform(8, 16)
        while left > 0:
            q, n, _ = cav.near(p)
            d = unit(d + rng.normal(size=3) * .22)
            d = unit(d - n * (d @ n))
            q, n, _ = cav.near(p + d * 2.2)
            p = q + n * .15
            c.append(p)
            left -= 2.2
            fork -= 2.2
            if fork < 0 and left > 8:
                side = unit(np.cross(n, d))
                walk(cav, p, unit(d + side * rng.choice([-.8, .8])), left * .7, r * .8)
                fork = rng.uniform(9, 17)
        if len(c) > 3:
            out.append(tube(c, np.linspace(r, .18, len(c)), sides=5, step=2.2))
    for b in LB[1:]:
        c = on_wall(LVC, b, .3)
        for k in (len(c) // 2, 3 * len(c) // 4, len(c) - 1):
            t = unit(c[k] - c[k - 2])
            for w in (-.7, .7):
                n = LVC.near(c[k])[1]
                walk(LVC, c[k], unit(t + w * np.cross(n, t)), 42, .42)
    root = RVC.near((40, -73, 1256))[0]
    for ang in np.linspace(0, 2 * np.pi, 7, endpoint=False):
        n = RVC.near(root)[1]
        u = unit(np.cross(n, Z))
        walk(RVC, root, np.cos(ang) * u + np.sin(ang) * np.cross(n, u), 48, .42)
    return join(*out)


add("Left bundle branch", left_branch, HEART, **NODES)
add("Subendocardial branches", twigs, HEART, **NODES)


# The chambers themselves (the curated corrections hold their texts).
for n in ("Right ventricle", "Left ventricle", "Right atrium", "Left atrium", "Inferior papillary muscle of left ventricle", "Anterior papillary muscle of right ventricle",
          "Inferior papillary muscle of right ventricle", "Septal papillary muscle of right ventricle"):
    P.add(n, lambda: (LIFT.heart(R.mesh(n)[0]), R.mesh(n)[1]), n, "Parete del cuore, da Z-Anatomy, adattata al diaframma.", source="za", open_ok=True, replaces=[n],
          tissue="Myocardium", **({"parent": R.by[n]["parent"]} if R.by[n].get("parent") else {}))
LIFTED = False


# ------------------------------------------------------------------ serous membranes
PL = pieces(*R.mesh("Pleura"), 3)
PL.sort(key=lambda m: (m[0][:, 0].mean() < 0, -abs(volume(*m))))
# Each side: parietal layer (outer and inner face), then visceral layer.
for side, k in (("l", 0), ("r", 4)):
    add("Parietal pleura", lambda: join(*PL[k:k + 2]), "Pleura", side=side, source="za", tissue="Serosa",
          group="Pleura", **({"replaces": ["Pleura"]} if side == "l" else {}))
    add("Visceral pleura", lambda: join(*PL[k + 2:k + 4]), "Pleura", side=side, source="za", tissue="Serosa", group="Pleura")


def axis_of(name):
    """Centre line and radius of a Z-Anatomy vessel (rings of six points)."""
    o = R.by[name]
    p = np.frombuffer(R.raw[o["offset"]:o["offset"] + o["vcount"] * 12], "<f4").reshape(-1, 6, 3).astype(float) * 1000
    c = p.mean(1)
    return c, np.linalg.norm(p - c[:, None], axis=2).mean(1)


class Grid:
    """A field sampled once: blurred, then read by trilinear interpolation."""

    def __init__(self, fn, lo, hi, step):
        self.lo, self.step = np.asarray(lo, float), step
        self.n = np.ceil((np.asarray(hi) - self.lo) / step).astype(int) + 1
        g = np.stack(np.meshgrid(*[self.lo[k] + step * np.arange(self.n[k]) for k in range(3)], indexing="ij"), -1).reshape(-1, 3)
        self.hi = self.lo + step * (self.n - 1)
        self.d = fn(g).reshape(self.n)

    def blur(self, rounds):
        d = self.d
        for _ in range(rounds):
            for k in range(3):
                q = np.moveaxis(np.pad(d, [(1, 1) if i == k else (0, 0) for i in range(3)], mode="edge"), k, 0)
                d = np.moveaxis((q[:-2] + 2 * q[1:-1] + q[2:]) / 4, 0, k)
        g = Grid.__new__(Grid)
        g.__dict__.update(self.__dict__, d=d)
        return g

    def __call__(self, p):
        x = np.clip((p - self.lo) / self.step, 0, self.n - 1.001)
        i = x.astype(int)
        t = x - i
        out = np.zeros(len(p))
        for c in np.ndindex(2, 2, 2):
            w = np.prod(np.where(np.array(c), t, 1 - t), axis=1)
            out += w * self.d[tuple((i + np.array(c)).T)]
        return out


def soft_rim(v, f, rounds=12):
    """Evens out the jagged border a cut leaves."""
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    r = e[cnt[inv.ravel()] == 1]
    r = np.concatenate([r, r[:, ::-1]])
    n = np.bincount(r[:, 0], minlength=len(v))
    k = n > 0
    for _ in range(rounds):
        m = np.stack([np.bincount(r[:, 0], v[r[:, 1], i], len(v)) for i in range(3)], 1)[k] / n[k, None]
        v = v.copy()
        v[k] += .5 * (m - v[k])
    return smooth(v, f, 2, .3)


def pericardium():
    lo, hi = (-46, -92, 1228), (94, 46, 1368)
    up = lambda s: Surf(LIFT.heart(s.v), s.f)  # noqa: E731
    solids = [up(Surf(*hb(k))) for k in ("FJ2428", "FJ2438", "FJ2439")] + [up(s) for s in (LVC, RVC, RAC, LAC)]
    ao, svc = (axis_of(n) for n in ("Ascending aorta", "Superior vena cava"))
    ivc = np.array([(-14.3, -15.6, 1247), (-15, -17.6, 1258)], float), [10.4, 11.2]  # as in parts_vasi.py
    veins = [[(38, 12, 1316), (47, 9, 1318)], [(37, 23, 1295), (47, 22, 1294)], [(-10, 12, 1309), (-24, 10, 1313)], [(0, 20, 1296), (-15, 25, 1295)]]
    trunk = spline([(28, -48, 1328), (29, -42, 1337), (29.5, -33, 1344), (29, -26, 1346)], 8)
    tubes = [sd_tube(ao[0], ao[1]), sd_tube(svc[0], svc[1]), sd_tube(ivc[0], ivc[1]), sd_tube(trunk, 15.5)] + [sd_tube(v, 5.0) for v in veins]

    def body(p):
        return np.minimum(np.min([sd_surf(s)(p) for s in solids], 0), np.min([t(p) for t in tubes], 0))
    raw = Grid(body, lo, hi, 3.2)
    # Closing: far enough out the hollows between the chambers fill up.
    far = raw.blur(10)
    lung = [Surf(*PL[k]) for k in (0, 4)]
    dia = S("Diaphragm")
    room = Grid(lambda p: np.min([sd_surf(s)(p) for s in lung + [dia]], 0), lo, hi, 3.2)

    ends = [((-5, -27, 1351.5), (-.12, 0, 1), 60, 60), ((29.5, -31, 1344.5), (-.02, .75, .66), 31, 60), ((-15, -17, 1249.5), (.05, .15, -.98), 24, 30), ((-4, -10, 1336), (0, .3, 1), 8.5, 26)]
    ends += [(np.array(a) + .75 * (np.array(b) - a), np.array(b, float) - a, 10, 26) for a, b in veins]
    mouths = np.array([c for c, _, _, _ in ends[1:]] + [(5, -30, 1351), (-15.6, -19.5, 1352)], float)

    def field(p):
        r = raw(p)
        near = np.min([np.linalg.norm(p - m, axis=1) for m in mouths], 0)  # there the sac closes on the vessel
        loose = np.maximum(far(p) - 2.2, r - 1.2 - .5 * np.maximum(near - 14, 0))
        return np.minimum(np.maximum(loose, .55 - room(p)), r - .9)
    v, f = isosurface(Grid(field, lo, hi, 3.0).blur(1), lo, hi, 3.0, tidy=3)
    v, f = pieces(v, f)[0]
    print("  sac to heart, mm (p1, median, p99):", np.percentile(raw(v), [1, 50, 99]).round(2))
    # Openings: the sac ends as a sleeve on each great vessel.
    for c, n, reach, deep in ends:
        d, n = v - np.array(c, float), unit(np.array(n, float))
        h = d @ n
        side = np.linalg.norm(d - h[:, None] * n, axis=1)
        s = np.maximum(-h, np.maximum(side - reach, h - deep))
        v, f, _ = clip(v, f, s)
    lab = components(len(v), f)[f[:, 0]]
    v, f = compact(v, f[lab == np.bincount(lab).argmax()])
    return sheet(soft_rim(smooth(v, f, 2), f), f, .8)


add("Fibrous pericardium", pericardium, HEART, group="Pericardium", tissue="Tendon")


# ------------------------------------------------------------------ bronchi
def common_stem():
    """Short trunk from the lobar bronchus to where BVII and BVIII part. The
    source draws the variant trunk on top of the anterior basal bronchus."""
    c, r = axis_of("(Anteromedial basal segmental bronchus of left lung)")
    top = axis_of("Medial basal segmental bronchus of left lung (BVII)")[0][0]
    end = axis_of("Anterior basal segmental bronchus of left lung (BVIII)")[0][0]
    return tube(spline([top, c[0], end], 8), r[:3].mean() * 1.12, sides=12, step=1.5)


STEM = "(Anteromedial basal segmental bronchus of left lung)"
add(STEM, common_stem, STEM, parent="Left inferior lobar bronchus", replaces=[STEM])


# ------------------------------------------------------------------ bone marrow
def inner(bone, wall, step, *limits, blur=0):
    """The inside of a bone, `wall` mm below its surface, within `limits` (fields)."""
    s = S(bone) if isinstance(bone, str) else bone
    fs = sd_surf(s)
    lo, hi = s.v.min(0), s.v.max(0)
    for b in limits:
        if isinstance(b, tuple):
            lo, hi = np.maximum(lo, b[0]), np.minimum(hi, b[1])
    lo, hi = lo - 2 * step, hi + 2 * step
    g = Grid(fs, lo, hi, step)
    flat = [b for b in limits if not isinstance(b, tuple)]

    def field(p):
        return np.max([g(p) + wall] + [b(p) for b in flat], 0)
    return isosurface(Grid(field, lo, hi, step).blur(blur) if blur else field, lo, hi, step, tidy=3)


def shaft(bone, u0, u1, share, n=24):
    """Marrow core of a long bone: `share` of the free radius at each level."""
    s = S(bone)
    fs = sd_surf(s)
    z0, z1 = s.v[:, 2].min(), s.v[:, 2].max()
    c, r = [], []
    for z in np.linspace(z0 + (z1 - z0) * u0, z0 + (z1 - z0) * u1, n):
        t = s.v[s.f]
        k = (t[:, :, 2].min(1) < z) & (t[:, :, 2].max(1) > z)
        m = t[k].reshape(-1, 3).mean(0)
        m[2] = z
        for span in (8, 3, 1):
            g = np.linspace(-span, span, 9)
            q = m + np.array([(x, y, 0) for x in g for y in g])
            m = q[np.argmin(fs(q))]
        c.append(m)
        r.append(-fs(m[None])[0])
    c, r = np.array(c), np.array(r)
    for _ in range(4):
        c[1:-1] = (c[:-2] + 2 * c[1:-1] + c[2:]) / 4
        r[1:-1] = (r[:-2] + 2 * r[1:-1] + r[2:]) / 4
    print("  %s: free radius %.1f..%.1f mm" % (bone, r.min(), r.max()))
    r = r * share * np.interp(np.linspace(0, 1, n), [0, .06, .94, 1], [.75, 1, 1, .75])
    return tube(c, r, sides=14, step=5)


RED = dict(group="Red bone marrow", tissue="Marrow", color=[.27, .013, .01])
YEL = dict(group="Yellow bone marrow", tissue="Marrow", color=[.83, .56, .12])


def sternum():
    return join(*[pieces(*inner(n, 1.8, 2.3, blur=1))[0] for n in ("Manubrium of sternum", "Body of sternum")])


def bodies():
    out = []
    names = ["Axis (C2)"] + ["Vertebra C%d" % i for i in range(3, 8)] + ["Vertebra T%d" % i for i in range(1, 13)] + ["Vertebra L%d" % i for i in range(1, 6)]
    for n in names:
        s = S(n)
        # Midline profile: where the body begins and where the canal behind it does.
        start = s.v[:, 1].min() - 5
        rows = []
        for z in np.arange(s.v[:, 2].min() + 1, s.v[:, 2].max(), 1.0):
            h = s.b.ray_cast(Vector((.1, start, z)), Vector((0, 1, 0)))[0]
            k = h and s.b.ray_cast(Vector((.1, h[1] + .05, z)), Vector((0, 1, 0)))[0]
            if k and h[1] - start < 24 and k[1] - start < 52 and k[1] - h[1] > 9:
                rows.append((z, h[1], k[1]))
        rows = np.array(rows)
        a1, a0 = np.polyfit(rows[:, 0], rows[:, 2], 1)  # back wall of the body
        back = lambda p: p[:, 1] - np.interp(p[:, 2], [-1e4, 1e4], [a0 - a1 * 1e4, a0 + a1 * 1e4]) + 1.9  # noqa: E731
        w = 9 if "C" in n else 30
        depth = np.median(rows[:, 2] - rows[:, 1])
        big = n[9:10] == "L" or n in ("Vertebra T%d" % i for i in range(6, 13))
        m = inner(s, 1.7 if not big else 2.0, 1.8 if not big else 3.0,
                  (np.array([-w - 1., -1e4, rows[:, 0].min() - 6]), np.array([w + 1., rows[:, 2].max() + 1, 1e4])), back, lambda p: np.abs(p[:, 0]) - w)
        m = pieces(*m)[0]
        print("  %s: body depth %.1f, marrow %.1f cm3" % (n, depth, volume(*m) / 1000))
        out.append(m)
    return join(*out)


add("Red bone marrow of sternum", sternum, "Body of sternum", **RED)
add("Red bone marrow of vertebral bodies", bodies, "Vertebra T8", region="Dorso", **RED)
add("Red bone marrow of sacrum", lambda: pieces(*inner("Sacrum", 2.2, 2.4))[0], "Sacrum", **RED)


def hip():
    """Where the two tables of the bone almost touch (middle of the iliac
    wing, floor of the acetabulum) the marrow stops at a clean oval edge."""
    s = S("Hip bone.l")
    vn = vnormals(s.v, s.f)
    cuts = []
    k = np.arange(0, len(s.v), 3)
    thick = np.array([(s.b.ray_cast(Vector(s.v[i] - vn[i] * .05), Vector(-vn[i]))[3] or 99) for i in k])
    mid = s.v[k] - vn[k] * thick[:, None] / 2
    for y, z, r in ((14, 966, 18), (19, 860, 7.5)):
        i = np.argmin(np.hypot(mid[:, 1] - y, mid[:, 2] - z) + 5 * np.maximum(thick - 6, 0))
        c, n = mid[i], vn[k][i]
        cuts.append(lambda p, c=c, n=n, r=r: r - np.sqrt(np.maximum(((p - c) ** 2).sum(1) - ((p - c) @ n) ** 2, 0)) - 1e3 * (np.abs((p - c) @ n) > 14))
    return join(*pieces(*inner(s, 1.2, 2.6, *cuts), 200))


add("Red bone marrow of hip bone", hip, "Hip bone.l", both_sides=True, **RED)
for bone, frac, wall in (("Femur", .79, 3.5), ("Humerus", .80, 3.0)):
    sf = S(bone + ".l")
    zc = sf.v[:, 2].min() + np.ptp(sf.v[:, 2]) * frac
    add("Red bone marrow of %s" % bone.lower(), lambda: pieces(*inner(sf, wall, 2.2, (np.array([-1e4, -1e4, zc - 6]), np.array([1e4] * 3)), lambda p: zc - p[:, 2]))[0],
          bone + ".l", both_sides=True, **RED)
for bone, u0, u1, share in (("Femur", .2, .79, .5), ("Tibia", .2, .82, .5), ("Fibula", .2, .82, .42), ("Humerus", .2, .8, .5), ("Radius", .2, .82, .45), ("Ulna", .2, .8, .45)):
    add("Yellow bone marrow of %s" % bone.lower(), lambda: shaft(bone + ".l", u0, u1, share), bone + ".l", both_sides=True, **YEL)


# ------------------------------------------------------------------ subcutaneous tissue
FAT = {  # part: (sides, thickest layer in mm, regions of the skin)
    "head": ("n", 9, "Frontal region|Eyebrow|Temporal region|Parietal region|Occipital region|Mastoid region|Buccal region|Zygomatic region|Infra-orbital region|"
                     "Parotideomasseteric region|Mental region|Mentolabial sulcus|Nasolabial sulcus"),
    "neck": ("n", 9, "Submental triangle|Submandibular triangle|Carotid triangle|Muscular triangle|Sternocleidomastoid region|Lateral region of neck|"
                     "Greater supraclavicular fossa|Lesser supraclavicular fossa|Posterior region of neck"),
    "thorax": ("n", 12, "Presternal region|Pectoral region|Mammary region|Inframammary region|Infraclavicular fossa|Deltopectoral triangle|Lateral region of thorax"),
    "abdomen": ("n", 18, "Epigastric region|Hypochondriac region|Umbilical region|Umbilicus|Lateral region of abdomen|Hypogastric region|Inguinal region"),
    "back": ("n", 12, "Vertebral region|Interscapular region|Scapular region|Infrascapular region|Triangle of auscultation|Lumbar region|Sacral region"),
    "buttock": ("l", 32, "Gluteal region|Gluteal fold|Hip region"),
    "arm": ("l", 9, "Deltoid region|Anterior region of arm|Posterior region of arm|Lateral bicipital groove|Medial bicipital groove|Anterior region of elbow|"
                    "Posterior region of elbow|Cubital fossa"),
    "forearm": ("l", 7, "Anterior region of forearm|Posterior region of forearm|Lateral border of forearm|Medial border of forearm"),
    "hand": ("l", 5, "Anterior region of wrist|Posterior region of wrist|Radial foveola|Palm|Dorsum of hand"),
    "thigh": ("l", 16, "Anterior region of thigh|Posterior region of thigh|Femoral triangle|Anterior region of knee|Posterior region of knee|Popliteal fossa"),
    "leg": ("l", 10, "Anterior region of leg|Posterior region of leg|Anterior region of ankle|Lateral malleolus|Medial malleolus|Lateral retromalleolar region|"
                     "Medial retromalleolar region"),
    "foot": ("l", 10, "Dorsum of foot|Metatarsal region|Heel region|Sole|Medial border of foot|Lateral border of foot|Hallucial eminence|Distal transverse arch of foot|"
                      "Proximal transverse arch of foot|Medial part of longitudinal arch of foot|Lateral part of longitudinal arch of foot")}
FAT_IT = {"head": "della testa", "neck": "del collo", "thorax": "del torace", "abdomen": "dell'addome", "back": "del dorso", "buttock": "della natica",
          "arm": "del braccio", "forearm": "dell'avambraccio", "hand": "della mano", "thigh": "della coscia", "leg": "della gamba", "foot": "del piede"}
FAT_LA = {"head": "capitis", "neck": "colli", "thorax": "thoracis", "abdomen": "abdominis", "back": "dorsi", "buttock": "natis", "arm": "brachii",
          "forearm": "antebrachii", "hand": "manus", "thigh": "femoris", "leg": "cruris", "foot": "pedis"}
SKIN = 3.0  # thickness of the Z-Anatomy skin patches


def skin_outside(names):
    """Outer face of skin patches, joined. Each patch was thickened inwards:
    its first half of points is the outer face, the second the inner one."""
    vs, fs, k = [], [], 0
    for n in names:
        o = R.by[n]
        a, c, t = o["offset"], o["vcount"], o["tcount"]
        v = np.frombuffer(R.raw[a:a + c * 12], "<f4").reshape(-1, 3).astype(float) * 1000
        f = np.frombuffer(R.raw[a + c * 24:a + c * 24 + t * 12], "<u4").reshape(-1, 3).astype(int)
        h = c // 2
        assert c % 2 == 0 and abs(np.median(np.linalg.norm(v[:h] - v[h:], axis=1)) - SKIN) < .6, n
        vs.append(v[:h])
        fs.append(f[(f < h).all(1)] + k)
        k += h
    v, f = np.concatenate(vs), np.concatenate(fs)
    _, first, inv = np.unique(np.round(v / .3), axis=0, return_index=True, return_inverse=True)
    f = inv.ravel()[f]
    f = f[(f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 0] != f[:, 2])]
    f = f[np.unique(np.sort(f, 1), axis=0, return_index=True)[1]]
    return compact(v[first], f)


def deep_parts():
    """Everything the fat must stay out of: muscles, fasciae and bones."""
    skip = ("platysma",)
    out = [n for n, o in R.by.items() if o["kind"] == "mesh" and o["vcount"] and o["collections"] and o["collections"][0][:2] in ("1:", "4:")
           and not n.endswith(".r") and not any(w in n.lower() for w in skip)]
    return union(*[Surf(*R.mesh(n)) for n in out])


def fat_layer(names, limit, deep, body):
    v, f = subdivide(*skin_outside(names), 9.0)
    n = unit(smooth(vnormals(v, f), f, 1))
    top = v - n * (SKIN + .35)
    t = np.zeros(len(v))
    for i, p in enumerate(top):
        d = -n[i]
        # The right side lies on the mirror image of the left deep parts.
        flip = p[0] < 0
        while t[i] < limit:
            q = p + d * t[i]
            g = deep.near(q * [-1, 1, 1] if flip else q)[2] - .45
            if g < .1 or body.near(q)[2] < .6 * (t[i] + SKIN):  # muscle, or another fold of the skin
                break
            t[i] += min(g, limit - t[i], 3.0)
    t = np.minimum(np.maximum(smooth(t, f, 4), .3), np.maximum(t, .3))
    t = np.minimum(smooth(t, f, 2), np.maximum(t, .3))
    k = len(v)
    e = np.concatenate([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    _, inv, cnt = np.unique(np.sort(e, 1), axis=0, return_inverse=True, return_counts=True)
    r = e[cnt[inv.ravel()] == 1]
    w = np.vstack([top, top - n * t[:, None]])
    g = np.vstack([f, f[:, ::-1] + k, np.stack([r[:, 1], r[:, 0], r[:, 0] + k], 1), np.stack([r[:, 1], r[:, 0] + k, r[:, 1] + k], 1)])
    print("  layer, mm (p10, median, p90): %s" % np.percentile(t, [10, 50, 90]).round(1))
    return (w, g) if volume(w, g) > 0 else (w, g[:, ::-1])


if wanted(*["Subcutaneous tissue of " + k for k in FAT]):
    DEEP = deep_parts()
    every = [r + s for _, _, rs in FAT.values() for r in rs.split("|") for s in (".l", ".r")]
    BODY = Surf(*skin_outside(every))
    for part, (sides, limit, regions) in FAT.items():
        names = [r + s for r in regions.split("|") for s in ((".l", ".r") if sides == "n" else (".l",))]
        add("Subcutaneous tissue of " + part, lambda: fat_layer(names, limit, DEEP, BODY), names[0], both_sides=sides == "l",
              tissue="Fat", group="Subcutaneous tissue", name_it="Tela sottocutanea " + FAT_IT[part], name_la="Tela subcutanea " + FAT_LA[part])
P.write()

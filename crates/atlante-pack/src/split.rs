//! Splitting of Z-Anatomy objects that hold several anatomical structures as
//! separate loose parts (e.g. the four dorsal interossei of the hand are one
//! object made of four disconnected shells).
//!
//! Each [`Spec`] names a raw object base, the number of loose parts it must
//! have and a rule that orders the parts anatomically. The parts become new
//! raw objects (same collections, side, colour) whose keys are children of
//! the original key, so the original key survives as a mesh-less group and
//! every curated reference (cards, movements, attachments) still resolves.
//!
//! Nothing is guessed: if an object does not have exactly the expected number
//! of parts (after dropping exact duplicate shells and stray fragments) or a
//! reference bone is missing, it is left whole and the report says why.
//!
//! Works on raw Blender coordinates (metres, Z up, anterior = -Y, +X = the
//! subject's left), before any axis conversion.

use crate::keys::normalize_key;
use crate::raw::RawObject;
use std::collections::HashMap;

/// Display names of one part.
#[derive(Debug, Clone, Copy)]
pub struct Part {
    /// English base name (raw-object style, becomes the structure key).
    pub en: &'static str,
    pub it: &'static str,
    pub la: &'static str,
}

/// How the loose parts are put in anatomical order.
#[derive(Debug, Clone, Copy)]
pub enum Rule {
    /// Sort by projection of the part centroid on the vector from the
    /// centroid of bone `from` to the centroid of bone `to` (same side as the
    /// object). E.g. first metacarpal -> fifth metacarpal: radial to ulnar.
    Axis {
        from: &'static str,
        to: &'static str,
    },
    /// Longus colli: the most medial part is the vertical (intermediate)
    /// part; of the other two the higher one is the superior oblique part.
    LongusColli,
}

#[derive(Debug, Clone, Copy)]
pub struct Spec {
    /// Raw object base (without side suffix).
    pub base: &'static str,
    pub rule: Rule,
    /// Parts in anatomical order (the length is the expected part count).
    pub parts: &'static [Part],
}

const MC: Rule = Rule::Axis {
    from: "First metacarpal bone",
    to: "Fifth metacarpal bone",
};
const MT: Rule = Rule::Axis {
    from: "First metatarsal bone",
    to: "Fifth metatarsal bone",
};

pub const SPECS: &[Spec] = &[
    Spec {
        base: "Dorsal interossei muscles of hand",
        rule: MC,
        parts: &[
            Part {
                en: "First dorsal interosseous of hand",
                it: "Primo interosseo dorsale della mano",
                la: "Musculus interosseus dorsalis primus manus",
            },
            Part {
                en: "Second dorsal interosseous of hand",
                it: "Secondo interosseo dorsale della mano",
                la: "Musculus interosseus dorsalis secundus manus",
            },
            Part {
                en: "Third dorsal interosseous of hand",
                it: "Terzo interosseo dorsale della mano",
                la: "Musculus interosseus dorsalis tertius manus",
            },
            Part {
                en: "Fourth dorsal interosseous of hand",
                it: "Quarto interosseo dorsale della mano",
                la: "Musculus interosseus dorsalis quartus manus",
            },
        ],
    },
    Spec {
        base: "Lumbrical muscles of hand",
        rule: MC,
        parts: &[
            Part {
                en: "First lumbrical of hand",
                it: "Primo lombricale della mano",
                la: "Musculus lumbricalis primus manus",
            },
            Part {
                en: "Second lumbrical of hand",
                it: "Secondo lombricale della mano",
                la: "Musculus lumbricalis secundus manus",
            },
            Part {
                en: "Third lumbrical of hand",
                it: "Terzo lombricale della mano",
                la: "Musculus lumbricalis tertius manus",
            },
            Part {
                en: "Fourth lumbrical of hand",
                it: "Quarto lombricale della mano",
                la: "Musculus lumbricalis quartus manus",
            },
        ],
    },
    Spec {
        base: "Dorsal interossei muscles of foot",
        rule: MT,
        parts: &[
            Part {
                en: "First dorsal interosseous of foot",
                it: "Primo interosseo dorsale del piede",
                la: "Musculus interosseus dorsalis primus pedis",
            },
            Part {
                en: "Second dorsal interosseous of foot",
                it: "Secondo interosseo dorsale del piede",
                la: "Musculus interosseus dorsalis secundus pedis",
            },
            Part {
                en: "Third dorsal interosseous of foot",
                it: "Terzo interosseo dorsale del piede",
                la: "Musculus interosseus dorsalis tertius pedis",
            },
            Part {
                en: "Fourth dorsal interosseous of foot",
                it: "Quarto interosseo dorsale del piede",
                la: "Musculus interosseus dorsalis quartus pedis",
            },
        ],
    },
    Spec {
        base: "Plantar interossei muscles",
        rule: MT,
        parts: &[
            Part {
                en: "First plantar interosseous",
                it: "Primo interosseo plantare",
                la: "Musculus interosseus plantaris primus",
            },
            Part {
                en: "Second plantar interosseous",
                it: "Secondo interosseo plantare",
                la: "Musculus interosseus plantaris secundus",
            },
            Part {
                en: "Third plantar interosseous",
                it: "Terzo interosseo plantare",
                la: "Musculus interosseus plantaris tertius",
            },
        ],
    },
    Spec {
        base: "Longus colli muscle",
        rule: Rule::LongusColli,
        parts: &[
            Part {
                en: "Vertical part of longus colli",
                it: "Parte verticale del lungo del collo",
                la: "Pars verticalis musculi longi colli",
            },
            Part {
                en: "Superior oblique part of longus colli",
                it: "Parte obliqua superiore del lungo del collo",
                la: "Pars obliqua superior musculi longi colli",
            },
            Part {
                en: "Inferior oblique part of longus colli",
                it: "Parte obliqua inferiore del lungo del collo",
                la: "Pars obliqua inferior musculi longi colli",
            },
        ],
    },
    Spec {
        base: "Sesamoid bones of foot",
        rule: MT,
        parts: &[
            Part {
                en: "Medial sesamoid bone of hallux",
                it: "Osso sesamoide mediale dell'alluce",
                la: "Os sesamoideum mediale hallucis",
            },
            Part {
                en: "Lateral sesamoid bone of hallux",
                it: "Osso sesamoide laterale dell'alluce",
                la: "Os sesamoideum laterale hallucis",
            },
        ],
    },
    Spec {
        base: "Articular capsules of metacarpophalangeal joints",
        rule: MC,
        parts: &[
            Part {
                en: "Articular capsule of metacarpophalangeal joint of thumb",
                it: "Capsula articolare dell'articolazione metacarpo-falangea del pollice",
                la: "Capsula articularis articulationis metacarpophalangeae pollicis",
            },
            Part {
                en: "Articular capsule of metacarpophalangeal joint of index finger",
                it: "Capsula articolare dell'articolazione metacarpo-falangea dell'indice",
                la: "Capsula articularis articulationis metacarpophalangeae indicis",
            },
            Part {
                en: "Articular capsule of metacarpophalangeal joint of middle finger",
                it: "Capsula articolare dell'articolazione metacarpo-falangea del medio",
                la: "Capsula articularis articulationis metacarpophalangeae digiti medii",
            },
            Part {
                en: "Articular capsule of metacarpophalangeal joint of ring finger",
                it: "Capsula articolare dell'articolazione metacarpo-falangea dell'anulare",
                la: "Capsula articularis articulationis metacarpophalangeae digiti anularis",
            },
            Part {
                en: "Articular capsule of metacarpophalangeal joint of little finger",
                it: "Capsula articolare dell'articolazione metacarpo-falangea del mignolo",
                la: "Capsula articularis articulationis metacarpophalangeae digiti minimi",
            },
        ],
    },
    Spec {
        base: "Articular capsules of metatarsophalangeal joints",
        rule: MT,
        parts: &[
            Part {
                en: "Articular capsule of metatarsophalangeal joint of great toe",
                it: "Capsula articolare dell'articolazione metatarso-falangea dell'alluce",
                la: "Capsula articularis articulationis metatarsophalangeae hallucis",
            },
            Part {
                en: "Articular capsule of metatarsophalangeal joint of second toe",
                it: "Capsula articolare dell'articolazione metatarso-falangea del secondo dito del piede",
                la: "Capsula articularis articulationis metatarsophalangeae digiti secundi pedis",
            },
            Part {
                en: "Articular capsule of metatarsophalangeal joint of third toe",
                it: "Capsula articolare dell'articolazione metatarso-falangea del terzo dito del piede",
                la: "Capsula articularis articulationis metatarsophalangeae digiti tertii pedis",
            },
            Part {
                en: "Articular capsule of metatarsophalangeal joint of fourth toe",
                it: "Capsula articolare dell'articolazione metatarso-falangea del quarto dito del piede",
                la: "Capsula articularis articulationis metatarsophalangeae digiti quarti pedis",
            },
            Part {
                en: "Articular capsule of metatarsophalangeal joint of little toe",
                it: "Capsula articolare dell'articolazione metatarso-falangea del quinto dito del piede",
                la: "Capsula articularis articulationis metatarsophalangeae digiti minimi pedis",
            },
        ],
    },
];

/// Fragments with fewer vertices than this are dropped (stray vertices and
/// slivers left by the modelling, never a whole muscle).
pub const MIN_PART_VERTS: usize = 12;

/// Key of the group a split part belongs to (the original object's key).
pub fn parent_of(key: &str) -> Option<String> {
    SPECS.iter().find_map(|s| {
        s.parts
            .iter()
            .any(|p| normalize_key(p.en) == key)
            .then(|| normalize_key(s.base))
    })
}

/// Names of a split part, by structure key.
pub fn part_names(key: &str) -> Option<&'static Part> {
    SPECS
        .iter()
        .flat_map(|s| s.parts.iter())
        .find(|p| normalize_key(p.en) == key)
}

/// Mesh in raw (Blender) coordinates.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct RawMesh {
    pub pos: Vec<[f32; 3]>,
    pub nrm: Vec<[f32; 3]>,
    pub tri: Vec<[u32; 3]>,
}

impl RawMesh {
    pub fn read(bytes: &[u8], offset: u64, vcount: u32, tcount: u32) -> anyhow::Result<RawMesh> {
        let (v, t, s) = (vcount as usize, tcount as usize, offset as usize);
        let end = s + v * 24 + t * 12;
        anyhow::ensure!(end <= bytes.len(), "object outside meshes.raw");
        let f = |i: usize| f32::from_le_bytes(bytes[i..i + 4].try_into().unwrap());
        let u = |i: usize| u32::from_le_bytes(bytes[i..i + 4].try_into().unwrap());
        let v3 = |b: usize| [f(b), f(b + 4), f(b + 8)];
        Ok(RawMesh {
            pos: (0..v).map(|i| v3(s + i * 12)).collect(),
            nrm: (0..v).map(|i| v3(s + v * 12 + i * 12)).collect(),
            tri: (0..t)
                .map(|i| {
                    let b = s + v * 24 + i * 12;
                    [u(b), u(b + 4), u(b + 8)]
                })
                .collect(),
        })
    }

    /// Appends the raw-contract bytes (positions, normals, indices).
    pub fn write(&self, out: &mut Vec<u8>) {
        for p in self.pos.iter().chain(&self.nrm) {
            for c in p {
                out.extend_from_slice(&c.to_le_bytes());
            }
        }
        for t in &self.tri {
            for i in t {
                out.extend_from_slice(&i.to_le_bytes());
            }
        }
    }

    pub fn centroid(&self) -> [f32; 3] {
        let n = self.pos.len().max(1) as f64;
        let mut c = [0f64; 3];
        for p in &self.pos {
            for a in 0..3 {
                c[a] += p[a] as f64;
            }
        }
        [(c[0] / n) as f32, (c[1] / n) as f32, (c[2] / n) as f32]
    }

    /// Connected components by shared vertex index (Blender "loose parts"),
    /// each re-indexed, in order of their first vertex.
    pub fn components(&self) -> Vec<RawMesh> {
        let n = self.pos.len();
        let mut parent: Vec<usize> = (0..n).collect();
        fn find(p: &mut [usize], mut a: usize) -> usize {
            while p[a] != a {
                p[a] = p[p[a]];
                a = p[a];
            }
            a
        }
        for t in &self.tri {
            let a = find(&mut parent, t[0] as usize);
            for &o in &t[1..] {
                let b = find(&mut parent, o as usize);
                parent[b] = a;
            }
        }
        let mut comp_of_root: HashMap<usize, usize> = HashMap::new();
        let mut out: Vec<RawMesh> = Vec::new();
        let mut remap = vec![u32::MAX; n];
        for v in 0..n {
            let r = find(&mut parent, v);
            let ci = *comp_of_root.entry(r).or_insert_with(|| {
                out.push(RawMesh::default());
                out.len() - 1
            });
            remap[v] = out[ci].pos.len() as u32;
            out[ci].pos.push(self.pos[v]);
            out[ci].nrm.push(self.nrm[v]);
        }
        for t in &self.tri {
            let ci = comp_of_root[&find(&mut parent, t[0] as usize)];
            out[ci].tri.push([
                remap[t[0] as usize],
                remap[t[1] as usize],
                remap[t[2] as usize],
            ]);
        }
        out.retain(|m| !m.tri.is_empty());
        out
    }

    /// Same shell as `other` up to float noise: same vertex count and every
    /// vertex within 10 µm of a vertex of `other`.
    fn same_shell(&self, other: &RawMesh) -> bool {
        const TOL2: f32 = 1e-10; // (10 µm)^2
        if self.pos.len() != other.pos.len() {
            return false;
        }
        let d2 = |a: &[f32; 3], b: &[f32; 3]| {
            (a[0] - b[0]).powi(2) + (a[1] - b[1]).powi(2) + (a[2] - b[2]).powi(2)
        };
        self.pos
            .iter()
            .enumerate()
            .all(|(i, a)| d2(a, &other.pos[i]) < TOL2 || other.pos.iter().any(|b| d2(a, b) < TOL2))
    }
}

/// Components without stray fragments and without exact duplicate shells
/// (Z-Anatomy sometimes stacks two identical copies of a part).
pub fn distinct_parts(m: &RawMesh) -> Vec<RawMesh> {
    let mut out: Vec<RawMesh> = Vec::new();
    for c in m.components() {
        if c.pos.len() < MIN_PART_VERTS || out.iter().any(|o| o.same_shell(&c)) {
            continue;
        }
        out.push(c);
    }
    out
}

fn sub(a: [f32; 3], b: [f32; 3]) -> [f32; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}
fn dot(a: [f32; 3], b: [f32; 3]) -> f32 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

/// Indices of `centroids` in anatomical order for `rule`. `refs` gives the
/// (from, to) bone centroids for [`Rule::Axis`]. `None` if ambiguous
/// (two parts at the same position along the axis).
pub fn order(
    rule: Rule,
    centroids: &[[f32; 3]],
    refs: Option<([f32; 3], [f32; 3])>,
) -> Option<Vec<usize>> {
    let mut idx: Vec<usize> = (0..centroids.len()).collect();
    match rule {
        Rule::Axis { .. } => {
            let (a, b) = refs?;
            let axis = sub(b, a);
            let len = dot(axis, axis).sqrt();
            if len < 1e-6 {
                return None;
            }
            let t: Vec<f32> = centroids
                .iter()
                .map(|c| dot(sub(*c, a), axis) / len)
                .collect();
            idx.sort_by(|&i, &j| t[i].total_cmp(&t[j]));
            // Parts must be distinct along the axis (at least 1 mm apart).
            if idx.windows(2).any(|w| (t[w[1]] - t[w[0]]).abs() < 1e-3) {
                return None;
            }
            Some(idx)
        }
        Rule::LongusColli => {
            if centroids.len() != 3 {
                return None;
            }
            idx.sort_by(|&i, &j| centroids[i][0].abs().total_cmp(&centroids[j][0].abs()));
            let vertical = idx[0];
            let (mut a, mut b) = (idx[1], idx[2]);
            if centroids[a][2] < centroids[b][2] {
                std::mem::swap(&mut a, &mut b);
            }
            Some(vec![vertical, a, b])
        }
    }
}

/// Result of [`apply`] for the report.
#[derive(Debug, Default, serde::Serialize)]
pub struct SplitReport {
    /// object name -> new part names (in anatomical order)
    pub split: Vec<(String, Vec<String>)>,
    /// object name -> reason it was left whole
    pub kept_whole: Vec<(String, String)>,
    /// base of a split object -> its definition text: it describes the
    /// whole group, so it goes to the mesh-less group that keeps the key.
    #[serde(skip)]
    pub group_definitions: Vec<(String, String)>,
}

/// Replaces every object matching a [`Spec`] with its parts; part meshes are
/// appended to `raw`.
pub fn apply(objects: &mut Vec<RawObject>, raw: &mut Vec<u8>) -> anyhow::Result<SplitReport> {
    let mut rep = SplitReport::default();
    let by_name: HashMap<String, usize> = objects
        .iter()
        .enumerate()
        .map(|(i, o)| (o.name.clone(), i))
        .collect();
    let centroid_of = |name: &str, raw: &[u8]| -> Option<[f32; 3]> {
        let o = &objects[*by_name.get(name)?];
        RawMesh::read(raw, o.offset, o.vcount, o.tcount)
            .ok()
            .map(|m| m.centroid())
    };
    let mut replace: Vec<(usize, Vec<RawObject>)> = Vec::new();
    for (oi, o) in objects.iter().enumerate() {
        if o.kind != "mesh" {
            continue;
        }
        let Some(spec) = SPECS.iter().find(|s| s.base == o.base) else {
            continue;
        };
        let mesh = RawMesh::read(raw, o.offset, o.vcount, o.tcount)?;
        let parts = distinct_parts(&mesh);
        if parts.len() != spec.parts.len() {
            rep.kept_whole.push((
                o.name.clone(),
                format!("{} parti, attese {}", parts.len(), spec.parts.len()),
            ));
            continue;
        }
        let suffix = o
            .side
            .as_deref()
            .map(|s| format!(".{s}"))
            .unwrap_or_default();
        let refs = match spec.rule {
            Rule::Axis { from, to } => {
                let a = centroid_of(&format!("{from}{suffix}"), raw);
                let b = centroid_of(&format!("{to}{suffix}"), raw);
                match (a, b) {
                    (Some(a), Some(b)) => Some((a, b)),
                    _ => {
                        rep.kept_whole
                            .push((o.name.clone(), "ossa di riferimento assenti".into()));
                        continue;
                    }
                }
            }
            Rule::LongusColli => None,
        };
        let cents: Vec<[f32; 3]> = parts.iter().map(|p| p.centroid()).collect();
        let Some(ord) = order(spec.rule, &cents, refs) else {
            rep.kept_whole
                .push((o.name.clone(), "ordine anatomico ambiguo".into()));
            continue;
        };
        let mut new_objs = Vec::new();
        for (k, &pi) in ord.iter().enumerate() {
            let part = &parts[pi];
            let names = &spec.parts[k];
            let offset = raw.len() as u64;
            part.write(raw);
            let mut n = o.clone();
            n.name = format!("{}{suffix}", names.en);
            n.base = names.en.to_string();
            n.vcount = part.pos.len() as u32;
            n.tcount = part.tri.len() as u32;
            n.offset = offset;
            // The original definition text describes the whole group.
            n.definition = None;
            new_objs.push(n);
        }
        if let Some(d) = o.definition.as_deref().filter(|d| !d.trim().is_empty()) {
            if !rep.group_definitions.iter().any(|(b, _)| *b == o.base) {
                rep.group_definitions.push((o.base.clone(), d.to_string()));
            }
        }
        rep.split.push((
            o.name.clone(),
            new_objs.iter().map(|n| n.name.clone()).collect(),
        ));
        replace.push((oi, new_objs));
    }
    // Replace from the back so indices stay valid.
    for (oi, new_objs) in replace.into_iter().rev() {
        objects.splice(oi..oi + 1, new_objs);
    }
    Ok(rep)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A unit tetrahedron translated by `o`.
    fn tetra(o: [f32; 3]) -> RawMesh {
        let p = [
            [0.0, 0.0, 0.0],
            [0.01, 0.0, 0.0],
            [0.0, 0.01, 0.0],
            [0.0, 0.0, 0.01],
        ];
        RawMesh {
            pos: p
                .iter()
                .map(|v| [v[0] + o[0], v[1] + o[1], v[2] + o[2]])
                .collect(),
            nrm: vec![[0.0, 0.0, 1.0]; 4],
            tri: vec![[0, 2, 1], [0, 1, 3], [0, 3, 2], [1, 2, 3]],
        }
    }

    fn merge(parts: &[RawMesh]) -> RawMesh {
        let mut m = RawMesh::default();
        for p in parts {
            let base = m.pos.len() as u32;
            m.pos.extend(&p.pos);
            m.nrm.extend(&p.nrm);
            m.tri.extend(
                p.tri
                    .iter()
                    .map(|t| [t[0] + base, t[1] + base, t[2] + base]),
            );
        }
        m
    }

    fn big(o: [f32; 3]) -> RawMesh {
        // Several disjoint-index copies would be separate parts; to get a
        // part above MIN_PART_VERTS, fan a ring of 16 vertices around a hub.
        let mut m = RawMesh::default();
        m.pos.push(o);
        m.nrm.push([0.0, 0.0, 1.0]);
        for k in 0..16 {
            let a = k as f32 / 16.0 * std::f32::consts::TAU;
            m.pos
                .push([o[0] + 0.005 * a.cos(), o[1] + 0.005 * a.sin(), o[2]]);
            m.nrm.push([0.0, 0.0, 1.0]);
        }
        for k in 0..16u32 {
            m.tri.push([0, 1 + k, 1 + (k + 1) % 16]);
        }
        m
    }

    #[test]
    fn components_split_and_reindex() {
        let m = merge(&[tetra([0.0; 3]), tetra([1.0, 0.0, 0.0])]);
        let c = m.components();
        assert_eq!(c.len(), 2);
        for p in &c {
            assert_eq!(p.pos.len(), 4);
            assert_eq!(p.tri.len(), 4);
            assert!(p.tri.iter().flatten().all(|&i| i < 4));
        }
        assert!((c[1].centroid()[0] - 1.0025).abs() < 1e-4);
    }

    #[test]
    fn duplicates_and_fragments_are_dropped() {
        let a = big([0.0; 3]);
        let b = big([0.1, 0.0, 0.0]);
        let mut noisy = a.clone();
        for p in &mut noisy.pos {
            p[0] += 1.2e-7; // float noise as measured on Z-Anatomy duplicate shells
        }
        let m = merge(&[a, tetra([5.0, 5.0, 5.0]), b, noisy]);
        let parts = distinct_parts(&m);
        assert_eq!(
            parts.len(),
            2,
            "duplicate shell and 4-vertex sliver removed"
        );
    }

    #[test]
    fn raw_roundtrip() {
        let m = big([0.2, 0.3, 0.4]);
        let mut bytes = vec![0u8; 7];
        m.write(&mut bytes);
        let r = RawMesh::read(&bytes, 7, m.pos.len() as u32, m.tri.len() as u32).unwrap();
        assert_eq!(r, m);
    }

    /// Left hand of the model: the first metacarpal is lateral (larger x).
    /// The dorsal interossei centroids measured on the Z-Anatomy export must
    /// come out radial to ulnar.
    #[test]
    fn hand_parts_ordered_radial_to_ulnar() {
        let mc1 = [0.3032, -0.0400, 0.8254];
        let mc5 = [0.2434, -0.0316, 0.8084];
        // shuffled: II, IV, I, III (x 0.2814, 0.2482, 0.2967, 0.2653)
        let c = [
            [0.2814, -0.0273, 0.7908],
            [0.2482, -0.0308, 0.7908],
            [0.2967, -0.0290, 0.8019],
            [0.2653, -0.0279, 0.7883],
        ];
        assert_eq!(order(MC, &c, Some((mc1, mc5))), Some(vec![2, 0, 3, 1]));
        // Right hand is the mirror image: same order.
        let m = |v: [f32; 3]| [-v[0], v[1], v[2]];
        let cr: Vec<[f32; 3]> = c.iter().map(|v| m(*v)).collect();
        assert_eq!(
            order(MC, &cr, Some((m(mc1), m(mc5)))),
            Some(vec![2, 0, 3, 1])
        );
    }

    #[test]
    fn sesamoids_medial_first() {
        let mt1 = [0.0720, -0.0506, 0.0347];
        let mt5 = [0.1190, -0.0231, 0.0245];
        // lateral (x 0.077) listed first, medial (x 0.0671) second
        let c = [[0.0770, -0.0694, 0.0154], [0.0671, -0.0713, 0.0150]];
        assert_eq!(order(MT, &c, Some((mt1, mt5))), Some(vec![1, 0]));
    }

    #[test]
    fn ambiguous_axis_is_refused() {
        let c = [[0.1, 0.0, 0.0], [0.1, 0.0, 0.5]];
        assert_eq!(order(MC, &c, Some(([0.0; 3], [1.0, 0.0, 0.0]))), None);
    }

    #[test]
    fn longus_colli_parts() {
        // vertical (medial, long), superior oblique (high), inferior oblique (low)
        let c = [
            [0.0130, 0.0156, 1.4270], // inferior oblique
            [0.0066, 0.0036, 1.4791], // vertical
            [0.0164, 0.0038, 1.5172], // superior oblique
        ];
        assert_eq!(order(Rule::LongusColli, &c, None), Some(vec![1, 2, 0]));
        let cr: Vec<[f32; 3]> = c.iter().map(|v| [-v[0], v[1], v[2]]).collect();
        assert_eq!(order(Rule::LongusColli, &cr, None), Some(vec![1, 2, 0]));
    }

    #[test]
    fn part_keys_point_to_original_key() {
        assert_eq!(
            parent_of(&normalize_key("First dorsal interosseous of hand")).as_deref(),
            Some("dorsal interossei muscles of hand")
        );
        assert_eq!(
            parent_of(&normalize_key("Superior oblique part of longus colli")).as_deref(),
            Some("longus colli")
        );
        assert_eq!(parent_of("biceps brachii"), None);
        // Every part key is unique and differs from its group key.
        let mut seen = std::collections::HashSet::new();
        for s in SPECS {
            for p in s.parts {
                let k = normalize_key(p.en);
                assert!(seen.insert(k.clone()), "duplicate part key {k}");
                assert_ne!(k, normalize_key(s.base));
                assert!(!p.it.is_empty() && !p.la.is_empty());
            }
        }
    }
}

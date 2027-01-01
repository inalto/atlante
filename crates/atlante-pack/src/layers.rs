//! Peel depth (`Structure::layer`, 0 = most superficial).
//!
//! Scheme (approximate, fast, deterministic):
//! * Occluders are the contractile muscles (fasciae, bursae, tendon sheaths,
//!   retinacula, … do not occlude) on their layer mesh (LOD1-like, at the
//!   fixed ratio `LAYER_MESH_RATIO` of `build.rs`); bones are
//!   *blockers*. All their triangles go into one BVH.
//! * For each structure up to [`SAMPLES`] triangles of its layer mesh are
//!   picked evenly; from each centroid a ray is cast along the outward face
//!   normal for at most [`MAX_DIST`] metres. The sample's depth is the
//!   number of **distinct other** muscles the ray crosses. For muscles, a ray
//!   that meets a bone within that distance points inward and is discarded
//!   (if all rays are discarded, all are used).
//! * The structure's layer is the 33rd percentile (lower third) of its sample depths
//!   (so a muscle that is visible over a good part of its surface is layer
//!   0 even if some rays cross a neighbour or the opposite limb), clamped
//!   to [`MAX_MUSCLE_LAYER`].
//! * Muscles (and the non-contractile items of the muscular system),
//!   vessels, nerves, lymphatics and organs use that measure; skin/regions
//!   are 0; bones and ligaments (joints) are one layer below the deepest
//!   muscle so they are revealed last. Mesh-less groups take the minimum of
//!   their mesh descendants; mesh-less attachment holders are 0.
//! * The measured muscle layers are then refined ([`refine_muscle_layers`]):
//!   the heads/parts of one muscle share its shallowest layer, and a table of
//!   textbook superficial/deep pairs ([`ORDER`]) is enforced, because the ray
//!   test alone sees e.g. the upper gluteus medius uncovered and calls it
//!   superficial.

use atlante_core::glam::Vec3;
use atlante_core::MeshData;
use std::collections::HashSet;

pub const SAMPLES: usize = 48;
pub const MAX_DIST: f32 = 0.12;
pub const MAX_MUSCLE_LAYER: u8 = 6;

#[derive(Clone, Copy)]
struct Tri {
    a: Vec3,
    e1: Vec3,
    e2: Vec3,
    /// Occluder id, or `u32::MAX` for a blocker (bone).
    owner: u32,
}

#[derive(Clone, Copy)]
struct Node {
    min: Vec3,
    max: Vec3,
    /// Leaf: first triangle, count > 0. Inner: left child index, count == 0.
    start: u32,
    count: u32,
}

pub const BLOCKER: u32 = u32::MAX;

/// Bounding-volume hierarchy over triangles tagged with an owner id.
pub struct Bvh {
    tris: Vec<Tri>,
    nodes: Vec<Node>,
}

impl Bvh {
    /// `meshes`: (owner id or [`BLOCKER`], mesh).
    pub fn build(meshes: &[(u32, &MeshData)]) -> Bvh {
        let mut tris = Vec::new();
        for (owner, m) in meshes {
            for t in m.indices.as_chunks::<3>().0 {
                let p = |i: u32| Vec3::from(m.positions[i as usize]);
                let a = p(t[0]);
                tris.push(Tri {
                    a,
                    e1: p(t[1]) - a,
                    e2: p(t[2]) - a,
                    owner: *owner,
                });
            }
        }
        let mut bvh = Bvh {
            tris,
            nodes: Vec::new(),
        };
        if !bvh.tris.is_empty() {
            let n = bvh.tris.len();
            bvh.nodes.push(Node {
                min: Vec3::ZERO,
                max: Vec3::ZERO,
                start: 0,
                count: 0,
            });
            bvh.split(0, 0, n);
        }
        bvh
    }

    fn bounds(&self, lo: usize, hi: usize) -> (Vec3, Vec3) {
        let mut mn = Vec3::splat(f32::INFINITY);
        let mut mx = Vec3::splat(f32::NEG_INFINITY);
        for t in &self.tris[lo..hi] {
            for p in [t.a, t.a + t.e1, t.a + t.e2] {
                mn = mn.min(p);
                mx = mx.max(p);
            }
        }
        (mn, mx)
    }

    fn split(&mut self, node: usize, lo: usize, hi: usize) {
        let (mn, mx) = self.bounds(lo, hi);
        self.nodes[node].min = mn;
        self.nodes[node].max = mx;
        if hi - lo <= 4 {
            self.nodes[node].start = lo as u32;
            self.nodes[node].count = (hi - lo) as u32;
            return;
        }
        let ext = mx - mn;
        let axis = if ext.x >= ext.y && ext.x >= ext.z {
            0
        } else if ext.y >= ext.z {
            1
        } else {
            2
        };
        let mid = (lo + hi) / 2;
        let key = |t: &Tri| t.a[axis] + (t.e1[axis] + t.e2[axis]) / 3.0;
        self.tris[lo..hi].select_nth_unstable_by(mid - lo, |a, b| key(a).total_cmp(&key(b)));
        let left = self.nodes.len();
        let empty = Node {
            min: Vec3::ZERO,
            max: Vec3::ZERO,
            start: 0,
            count: 0,
        };
        self.nodes.push(empty);
        self.nodes.push(empty);
        self.nodes[node].start = left as u32;
        self.nodes[node].count = 0;
        self.split(left, lo, mid);
        self.split(left + 1, mid, hi);
    }

    /// Every hit `(t, owner)` with `0 < t <= tmax`, unsorted.
    pub fn hits(&self, origin: Vec3, dir: Vec3, tmax: f32, out: &mut Vec<(f32, u32)>) {
        out.clear();
        if self.nodes.is_empty() {
            return;
        }
        let inv = Vec3::new(1.0 / dir.x, 1.0 / dir.y, 1.0 / dir.z);
        let mut stack = vec![0usize];
        while let Some(ni) = stack.pop() {
            let n = self.nodes[ni];
            let t0 = (n.min - origin) * inv;
            let t1 = (n.max - origin) * inv;
            let tmin = t0.min(t1).max_element().max(0.0);
            let tm = t0.max(t1).min_element().min(tmax);
            if tmin > tm || tm.is_nan() {
                continue;
            }
            if n.count > 0 {
                for tri in &self.tris[n.start as usize..(n.start + n.count) as usize] {
                    if let Some(t) = intersect(origin, dir, tri) {
                        if t <= tmax {
                            out.push((t, tri.owner));
                        }
                    }
                }
            } else {
                stack.push(n.start as usize);
                stack.push(n.start as usize + 1);
            }
        }
    }
}

fn intersect(o: Vec3, d: Vec3, tri: &Tri) -> Option<f32> {
    let p = d.cross(tri.e2);
    let det = tri.e1.dot(p);
    if det.abs() < 1e-14 {
        return None;
    }
    let inv = 1.0 / det;
    let s = o - tri.a;
    let u = s.dot(p) * inv;
    if !(0.0..=1.0).contains(&u) {
        return None;
    }
    let q = s.cross(tri.e1);
    let v = d.dot(q) * inv;
    if v < 0.0 || u + v > 1.0 {
        return None;
    }
    let t = tri.e2.dot(q) * inv;
    (t > 1e-6).then_some(t)
}

/// Depth of one mesh (see module doc). `own` is the occluder id of the mesh
/// itself (hits on it are ignored); `blocked_by_bone` discards rays that
/// meet a bone before leaving; `absent` are the occluders of the other body.
pub fn depth_of(
    bvh: &Bvh,
    mesh: &MeshData,
    own: Option<u32>,
    blocked_by_bone: bool,
    absent: &HashSet<u32>,
) -> u8 {
    let ntri = mesh.triangles();
    if ntri == 0 {
        return 0;
    }
    let step = (ntri / SAMPLES).max(1);
    let mut depths: Vec<u32> = Vec::with_capacity(SAMPLES);
    let mut all: Vec<u32> = Vec::with_capacity(SAMPLES);
    let mut hits = Vec::new();
    let mut owners: Vec<u32> = Vec::new();
    for k in (0..ntri).step_by(step).take(SAMPLES) {
        let t = &mesh.indices[k * 3..k * 3 + 3];
        let p = |i: u32| Vec3::from(mesh.positions[i as usize]);
        let (a, b, c) = (p(t[0]), p(t[1]), p(t[2]));
        let n = (b - a).cross(c - a);
        if n.length_squared() < 1e-20 {
            continue;
        }
        let n = n.normalize();
        let origin = (a + b + c) / 3.0 + n * 1e-4;
        bvh.hits(origin, n, MAX_DIST, &mut hits);
        hits.sort_by(|x, y| x.0.total_cmp(&y.0));
        owners.clear();
        let mut blocked = false;
        for &(_, o) in &hits {
            if o == BLOCKER {
                if blocked_by_bone {
                    blocked = true;
                    break;
                }
                continue;
            }
            if Some(o) != own && !absent.contains(&o) && !owners.contains(&o) {
                owners.push(o);
            }
        }
        let d = owners.len() as u32;
        all.push(d);
        if !blocked {
            depths.push(d);
        }
    }
    let v = if depths.is_empty() {
        &mut all
    } else {
        &mut depths
    };
    if v.is_empty() {
        return 0;
    }
    v.sort_unstable();
    let q = v[v.len() / 3];
    q.min(MAX_MUSCLE_LAYER as u32) as u8
}

/// Known superficial -> deep muscle pairs (structure keys; a structure
/// matches when its own key or an ancestor's key is the one listed, so
/// `"gastrocnemius"` covers both heads and `"erector spinae"` all its
/// columns). After [`refine_muscle_layers`] every structure matching the
/// deep key is at least one layer below the deepest structure of the
/// superficial key (on either side: layers are mirrored first, so both
/// sides agree).
pub const ORDER: &[(&str, &str)] = &[
    ("gluteus maximus", "gluteus medius"),
    ("gluteus medius", "gluteus minimus"),
    ("trapezius", "rhomboid major"),
    ("trapezius", "rhomboid minor"),
    ("trapezius", "supraspinatus"),
    ("trapezius", "erector spinae"),
    ("latissimus dorsi", "erector spinae"),
    ("pectoralis major", "pectoralis minor"),
    ("gastrocnemius", "soleus"),
    ("rectus femoris", "vastus intermedius"),
    ("vastus lateralis", "vastus intermedius"),
    ("external abdominal oblique", "internal abdominal oblique"),
    ("internal abdominal oblique", "transversus abdominis"),
    ("deltoid", "supraspinatus"),
    ("deltoid", "infraspinatus"),
    ("deltoid", "teres minor"),
    ("deltoid", "subscapularis"),
    ("biceps brachii", "brachialis"),
    (
        "flexor digitorum superficialis",
        "flexor digitorum profundus",
    ),
    ("flexor digitorum profundus", "pronator quadratus"),
    ("extensor digitorum", "extensor indicis"),
    ("extensor digitorum", "extensor pollicis longus"),
    ("sternohyoid", "sternothyroid"),
    ("external intercostal", "internal intercostal"),
    ("internal intercostal", "innermost intercostal"),
    ("serratus posterior superior", "splenius capitis"),
    ("serratus posterior superior", "splenius colli"),
    ("semitendinosus", "semimembranosus"),
    ("soleus", "tibialis posterior"),
    ("soleus", "flexor digitorum longus"),
    ("soleus", "flexor hallucis longus"),
];

/// Left and right copies of one structure get the same layer: the
/// shallowest of the two (the ray test sees small mesh asymmetries, and
/// "togli uno strato" must strip both sides together). Structures without a
/// side and keys with one side only are untouched. Returns how many
/// structures changed.
pub fn mirror_layers(s: &mut [atlante_core::Structure]) -> usize {
    mirror_where(s, |_| true)
}

/// [`mirror_layers`] restricted to the structures `keep` accepts.
fn mirror_where(
    s: &mut [atlante_core::Structure],
    keep: impl Fn(&atlante_core::Structure) -> bool,
) -> usize {
    use atlante_core::{Body, Side, System};
    use std::collections::HashMap;
    // (key, system, body) -> (shallowest layer, number of sided copies): the
    // two bodies may both have a structure of this name.
    let mut min: HashMap<(String, System, Option<Body>), (u8, u8)> = HashMap::new();
    for x in s.iter().filter(|x| x.side != Side::None && keep(x)) {
        let e = min
            .entry((x.key.clone(), x.system, x.body))
            .or_insert((u8::MAX, 0));
        e.0 = e.0.min(x.layer);
        e.1 = e.1.saturating_add(1);
    }
    let mut changed = 0;
    for x in s.iter_mut().filter(|x| x.side != Side::None) {
        if !keep(x) {
            continue;
        }
        if let Some(&(l, n)) = min.get(&(x.key.clone(), x.system, x.body)) {
            if n > 1 && x.layer != l {
                x.layer = l;
                changed += 1;
            }
        }
    }
    changed
}

/// Post-processing of the measured muscle layers of the mesh structures
/// `s` (whose `parent` links may point outside the slice, to groups):
///
/// 1. left and right copies share the shallowest layer ([`mirror_layers`]);
/// 2. heads/parts of one muscle ("long head of biceps brachii", "acromial
///    part of deltoid", …: [`crate::keys::part_of_pattern`]) take the
///    shallowest layer among the parts of that muscle on the same side, so a
///    muscle is peeled as a whole;
/// 3. [`ORDER`] is enforced on the key, regardless of side (repeated until
///    stable, so chains such as external oblique -> internal oblique ->
///    transversus hold). Every step keeps the two sides equal.
///
/// Only `System::Muscoli` structures are touched. Ancestor keys are taken
/// from the part pattern and the composite table (the same rules that build
/// the groups), so the function does not need the groups themselves.
/// Returns the number of structures whose layer changed.
pub fn refine_muscle_layers(s: &mut [atlante_core::Structure]) -> usize {
    use crate::keys::{composite_parent, part_of_pattern};
    use atlante_core::{Body, Side, System};
    use std::collections::HashMap;

    let before: Vec<u8> = s.iter().map(|x| x.layer).collect();
    let muscle = |x: &atlante_core::Structure| x.system == System::Muscoli;

    // 0. mirror sides (muscles only here; the builder mirrors the rest).
    mirror_where(s, muscle);

    // 1. parts of one muscle peel together.
    let mut whole_min: HashMap<(String, Side, Option<Body>), u8> = HashMap::new();
    for x in s.iter().filter(|x| muscle(x)) {
        if let Some(w) = part_of_pattern(&x.key) {
            let e = whole_min.entry((w, x.side, x.body)).or_insert(u8::MAX);
            *e = (*e).min(x.layer);
        }
    }
    for x in s.iter_mut().filter(|x| muscle(x)) {
        if let Some(w) = part_of_pattern(&x.key) {
            x.layer = whole_min[&(w, x.side, x.body)];
        }
    }

    // 2. superficial/deep pairs.
    let chain = |key: &str| -> Vec<String> {
        let mut out = vec![key.to_string()];
        while out.len() < 8 {
            let last = out.last().unwrap();
            match part_of_pattern(last).or_else(|| composite_parent(last)) {
                Some(p) if !out.contains(&p) => out.push(p),
                _ => break,
            }
        }
        out
    };
    let chains: Vec<Vec<String>> = s.iter().map(|x| chain(&x.key)).collect();
    let matches = |i: usize, k: &str| chains[i].iter().any(|c| c == k);
    for _ in 0..ORDER.len() + 1 {
        let mut changed = false;
        for (sup, deep) in ORDER {
            let floor = s
                .iter()
                .enumerate()
                .filter(|(i, x)| muscle(x) && matches(*i, sup))
                .map(|(_, x)| x.layer)
                .max();
            let Some(floor) = floor else { continue };
            for (i, x) in s.iter_mut().enumerate() {
                if muscle(x) && matches(i, deep) && x.layer <= floor {
                    x.layer = floor + 1;
                    changed = true;
                }
            }
        }
        if !changed {
            break;
        }
    }
    s.iter().zip(before).filter(|(x, b)| x.layer != *b).count()
}

#[cfg(test)]
mod tests {
    use super::*;

    fn st(id: u32, key: &str, side: atlante_core::Side, layer: u8) -> atlante_core::Structure {
        atlante_core::Structure {
            id: atlante_core::StructureId(id),
            key: key.into(),
            name_it: key.into(),
            name_la: String::new(),
            name_en: key.into(),
            system: atlante_core::System::Muscoli,
            side,
            region: None,
            parent: None,
            layer,
            mesh: Some(id),
            attachments: Vec::new(),
            desc_it: None,
            desc_en: None,
            desc_source: None,
            desc_source_en: None,
            body: None,
        }
    }

    fn layer(v: &[atlante_core::Structure], key: &str, side: atlante_core::Side) -> u8 {
        v.iter()
            .find(|s| s.key == key && s.side == side)
            .unwrap()
            .layer
    }

    #[test]
    fn the_two_bodies_do_not_share_layers() {
        use atlante_core::{Body, Side};
        let mut s: Vec<_> = [(Body::Male, 2), (Body::Female, 1)]
            .iter()
            .flat_map(|&(b, l)| [(b, Side::Left, l), (b, Side::Right, l + 1)])
            .enumerate()
            .map(|(i, (b, side, l))| {
                let mut x = st(i as u32, "pubococcygeus", side, l);
                x.body = Some(b);
                x
            })
            .collect();
        refine_muscle_layers(&mut s);
        assert_eq!(s.iter().map(|x| x.layer).collect::<Vec<_>>(), [2, 2, 1, 1]);
    }

    #[test]
    fn known_pairs_are_ordered() {
        use atlante_core::Side::{Left as L, Right as R};
        // Measured layers as produced by the ray test on the real model:
        // gluteus medius shows through above the maximus (layer 0).
        let mut v = vec![
            st(0, "gluteus maximus", L, 0),
            st(1, "gluteus medius", L, 0),
            st(2, "gluteus minimus", L, 1),
            st(3, "gluteus maximus", R, 0),
            st(4, "gluteus medius", R, 0),
            st(5, "gluteus minimus", R, 0),
            st(6, "external abdominal oblique", L, 0),
            st(7, "internal abdominal oblique", L, 0),
            st(8, "transversus abdominis", L, 0),
            st(9, "clavicular head of pectoralis major", L, 0),
            st(10, "abdominal part of pectoralis major", L, 1),
            st(11, "pectoralis minor", L, 1),
            st(12, "lateral head of gastrocnemius", L, 0),
            st(13, "soleus", L, 0),
            st(14, "long head of biceps brachii", L, 0),
            st(15, "short head of biceps brachii", L, 1),
            st(16, "brachialis", L, 0),
            st(17, "iliocostalis lumborum", L, 0),
            st(18, "latissimus dorsi", L, 0),
            st(19, "rectus femoris", L, 0),
            st(20, "vastus intermedius", L, 0),
            st(21, "acromial part of deltoid", L, 0),
            st(22, "supraspinatus", L, 0),
            st(23, "descending part of trapezius", L, 0),
            st(24, "rhomboid major", L, 0),
            st(25, "sartorius", L, 0),
        ];
        let changed = refine_muscle_layers(&mut v);
        assert!(changed > 0);
        let l = |k: &str| layer(&v, k, L);
        assert!(l("gluteus medius") > l("gluteus maximus"));
        assert!(l("gluteus minimus") > l("gluteus medius"));
        assert!(layer(&v, "gluteus medius", R) > layer(&v, "gluteus maximus", R));
        assert!(layer(&v, "gluteus minimus", R) > layer(&v, "gluteus medius", R));
        assert!(l("internal abdominal oblique") > l("external abdominal oblique"));
        assert!(l("transversus abdominis") > l("internal abdominal oblique"));
        // Parts peel together, then the deep muscle sits below all of them.
        assert_eq!(
            l("abdominal part of pectoralis major"),
            l("clavicular head of pectoralis major")
        );
        assert!(l("pectoralis minor") > l("abdominal part of pectoralis major"));
        assert!(l("soleus") > l("lateral head of gastrocnemius"));
        assert_eq!(
            l("short head of biceps brachii"),
            l("long head of biceps brachii")
        );
        assert!(l("brachialis") > l("short head of biceps brachii"));
        assert!(l("iliocostalis lumborum") > l("latissimus dorsi"));
        assert!(l("iliocostalis lumborum") > l("descending part of trapezius"));
        assert!(l("vastus intermedius") > l("rectus femoris"));
        assert!(l("supraspinatus") > l("acromial part of deltoid"));
        assert!(l("rhomboid major") > l("descending part of trapezius"));
        // Unrelated muscles are untouched.
        assert_eq!(l("sartorius"), 0);
        // Idempotent.
        assert_eq!(refine_muscle_layers(&mut v), 0);
    }

    #[test]
    fn both_sides_peel_together() {
        use atlante_core::Side::{Left as L, Right as R};
        // Asymmetric measurements as found in the real model.
        let mut v = vec![
            st(0, "temporalis", L, 0),
            st(1, "temporalis", R, 1),
            st(2, "vastus medialis", L, 1),
            st(3, "vastus medialis", R, 0),
            st(4, "medial head of pronator teres", L, 0),
            st(5, "medial head of pronator teres", R, 1),
            st(6, "lateral head of pronator teres", L, 0),
            st(7, "lateral head of pronator teres", R, 1),
            st(8, "sternohyoid", L, 1),
            st(9, "sternohyoid", R, 1),
            st(10, "sternothyroid", L, 0),
            st(11, "sternothyroid", R, 2),
        ];
        refine_muscle_layers(&mut v);
        for k in [
            "temporalis",
            "vastus medialis",
            "medial head of pronator teres",
            "lateral head of pronator teres",
            "sternothyroid",
        ] {
            assert_eq!(layer(&v, k, L), layer(&v, k, R), "{k}");
        }
        assert_eq!(layer(&v, "temporalis", L), 0);
        assert!(layer(&v, "sternothyroid", L) > layer(&v, "sternohyoid", L));
        // Non-muscles go through the builder's mirror pass.
        let mut w = vec![st(0, "radial artery", L, 2), st(1, "radial artery", R, 1)];
        for x in &mut w {
            x.system = atlante_core::System::Arterie;
        }
        assert_eq!(mirror_layers(&mut w), 1);
        assert_eq!(w[0].layer, 1);
    }

    #[test]
    fn textbook_superficial_deep_pairs() {
        use atlante_core::Side::{Left as L, Right as R};
        // Layers read from the pack before the fix (inverted pairs).
        let mut v = vec![
            st(0, "external intercostal", L, 2),
            st(1, "external intercostal", R, 2),
            st(2, "internal intercostal", L, 2),
            st(3, "internal intercostal", R, 1),
            st(4, "innermost intercostal", L, 2),
            st(5, "innermost intercostal", R, 1),
            st(6, "serratus posterior superior", L, 2),
            st(7, "splenius capitis", L, 1),
            st(8, "semitendinosus", L, 1),
            st(9, "semimembranosus", L, 0),
            st(10, "soleus", L, 1),
            st(11, "flexor digitorum longus", L, 0),
            st(12, "tibialis posterior", L, 1),
            st(13, "flexor hallucis longus", L, 1),
            st(14, "extensor digitorum", L, 0),
            st(15, "extensor indicis", L, 0),
            st(16, "flexor digitorum superficialis", L, 0),
            st(17, "flexor digitorum profundus", L, 2),
            st(18, "pronator quadratus", L, 1),
        ];
        refine_muscle_layers(&mut v);
        let l = |k: &str| layer(&v, k, L);
        assert!(l("internal intercostal") > l("external intercostal"));
        assert!(l("innermost intercostal") > l("internal intercostal"));
        assert_eq!(
            layer(&v, "internal intercostal", R),
            l("internal intercostal")
        );
        assert!(l("splenius capitis") > l("serratus posterior superior"));
        assert!(l("semimembranosus") > l("semitendinosus"));
        for deep in [
            "flexor digitorum longus",
            "tibialis posterior",
            "flexor hallucis longus",
        ] {
            assert!(l(deep) > l("soleus"), "{deep}");
        }
        assert!(l("extensor indicis") > l("extensor digitorum"));
        assert!(l("pronator quadratus") > l("flexor digitorum profundus"));
        assert!(l("flexor digitorum profundus") > l("flexor digitorum superficialis"));
    }

    #[test]
    fn already_ordered_layers_are_kept() {
        use atlante_core::Side::Left as L;
        let mut v = vec![
            st(0, "gluteus maximus", L, 0),
            st(1, "gluteus medius", L, 2),
            st(2, "gluteus minimus", L, 3),
        ];
        assert_eq!(refine_muscle_layers(&mut v), 0);
        assert_eq!(layer(&v, "gluteus medius", L), 2);
    }

    #[test]
    fn non_muscles_are_ignored() {
        use atlante_core::Side::Left as L;
        let mut v = vec![
            st(0, "gluteus maximus", L, 0),
            st(1, "gluteus medius", L, 0),
        ];
        v[1].system = atlante_core::System::Legamenti;
        assert_eq!(refine_muscle_layers(&mut v), 0);
    }

    /// Axis-aligned box mesh, outward CCW.
    fn cuboid(min: [f32; 3], max: [f32; 3]) -> MeshData {
        let [x0, y0, z0] = min;
        let [x1, y1, z1] = max;
        let positions = vec![
            [x0, y0, z0],
            [x1, y0, z0],
            [x1, y1, z0],
            [x0, y1, z0],
            [x0, y0, z1],
            [x1, y0, z1],
            [x1, y1, z1],
            [x0, y1, z1],
        ];
        let indices = vec![
            0, 2, 1, 0, 3, 2, 4, 5, 6, 4, 6, 7, 0, 1, 5, 0, 5, 4, 2, 3, 7, 2, 7, 6, 1, 2, 6, 1, 6,
            5, 3, 0, 4, 3, 4, 7,
        ];
        MeshData {
            normals: positions.clone(),
            positions,
            indices,
            surface: Vec::new(),
        }
    }

    #[test]
    fn nested_shells_give_increasing_depth() {
        // Three concentric boxes = three muscle layers around a bone.
        let bone = cuboid([-0.01; 3], [0.01; 3]);
        let deep = cuboid([-0.02; 3], [0.02; 3]);
        let mid = cuboid([-0.03; 3], [0.03; 3]);
        let sup = cuboid([-0.04; 3], [0.04; 3]);
        let bvh = Bvh::build(&[(BLOCKER, &bone), (0, &deep), (1, &mid), (2, &sup)]);
        let none = HashSet::new();
        assert_eq!(depth_of(&bvh, &sup, Some(2), true, &none), 0);
        assert_eq!(depth_of(&bvh, &mid, Some(1), true, &none), 1);
        assert_eq!(depth_of(&bvh, &deep, Some(0), true, &none), 2);
        // Something inside the bone, not blocked (e.g. a vessel): 3 muscles.
        assert_eq!(depth_of(&bvh, &bone, None, false, &none), 3);
        // Far away rays (beyond MAX_DIST) do not count.
        let far = cuboid([1.0; 3], [1.02; 3]);
        assert_eq!(depth_of(&bvh, &far, None, false, &none), 0);
    }

    #[test]
    fn bvh_hits_match_brute_force() {
        let boxes: Vec<MeshData> = (0..20)
            .map(|i| {
                let o = i as f32 * 0.01;
                cuboid([o, -0.05, -0.05], [o + 0.005, 0.05, 0.05])
            })
            .collect();
        let list: Vec<(u32, &MeshData)> = boxes
            .iter()
            .enumerate()
            .map(|(i, m)| (i as u32, m))
            .collect();
        let bvh = Bvh::build(&list);
        let mut hits = Vec::new();
        bvh.hits(Vec3::new(-0.1, 0.001, 0.002), Vec3::X, 10.0, &mut hits);
        assert_eq!(hits.len(), 40); // enters and leaves each box
        bvh.hits(
            Vec3::new(-0.1, 0.001, 0.002),
            Vec3::X,
            0.1 + 0.0525,
            &mut hits,
        );
        let mut owners: Vec<u32> = hits.iter().map(|h| h.1).collect();
        owners.sort();
        owners.dedup();
        assert_eq!(owners, (0..6).collect::<Vec<u32>>());
    }
}

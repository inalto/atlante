//! Raw mesh reading, Blender -> app conversion, orientation checks and
//! decimation (meshoptimizer).
//!
//! The axis change `app = (x, z, −y)` is a proper rotation (determinant +1),
//! so triangle winding and normals stay consistent; [`orient`] still
//! verifies every mesh: winding is made to agree with the stored vertex
//! normals, and closed meshes with a negative signed volume (inside-out)
//! get both winding and normals flipped so that counter-clockwise =
//! outward everywhere.

use atlante_core::geometry::blender_to_app;
use atlante_core::glam::Vec3;
use atlante_core::MeshData;
use std::collections::HashMap;

/// Reads one object from `meshes.raw` (DESIGN.md §5) and converts it to app
/// coordinates.
pub fn read_raw(bytes: &[u8], offset: u64, vcount: u32, tcount: u32) -> anyhow::Result<MeshData> {
    let v = vcount as usize;
    let t = tcount as usize;
    let start = offset as usize;
    let len = v * 24 + t * 12;
    let end = start
        .checked_add(len)
        .filter(|&e| e <= bytes.len())
        .ok_or_else(|| anyhow::anyhow!("object outside meshes.raw ({start}+{len})"))?;
    let data = &bytes[start..end];
    let f = |i: usize| f32::from_le_bytes([data[i], data[i + 1], data[i + 2], data[i + 3]]);
    let mut positions = Vec::with_capacity(v);
    let mut normals = Vec::with_capacity(v);
    for i in 0..v {
        let b = i * 12;
        positions.push(blender_to_app([f(b), f(b + 4), f(b + 8)]));
    }
    let nb = v * 12;
    for i in 0..v {
        let b = nb + i * 12;
        normals.push(blender_to_app([f(b), f(b + 4), f(b + 8)]));
    }
    let ib = v * 24;
    let mut indices = Vec::with_capacity(t * 3);
    for i in 0..t * 3 {
        let b = ib + i * 4;
        let idx = u32::from_le_bytes([data[b], data[b + 1], data[b + 2], data[b + 3]]);
        anyhow::ensure!((idx as usize) < v, "index {idx} >= vcount {v}");
        indices.push(idx);
    }
    Ok(MeshData {
        positions,
        normals,
        indices,
        surface: Vec::new(),
    })
}

/// Signed volume (positive = counter-clockwise triangles face outward).
pub fn signed_volume(m: &MeshData) -> f64 {
    let c = centroid(m);
    let mut vol = 0.0f64;
    for t in m.indices.as_chunks::<3>().0 {
        let a = Vec3::from(m.positions[t[0] as usize]) - c;
        let b = Vec3::from(m.positions[t[1] as usize]) - c;
        let d = Vec3::from(m.positions[t[2] as usize]) - c;
        vol += a.dot(b.cross(d)) as f64;
    }
    vol / 6.0
}

pub fn centroid(m: &MeshData) -> Vec3 {
    if m.positions.is_empty() {
        return Vec3::ZERO;
    }
    let s: Vec3 = m.positions.iter().map(|p| Vec3::from(*p)).sum();
    s / m.positions.len() as f32
}

/// Fraction of edges used by exactly one triangle (0 = closed surface).
pub fn boundary_fraction(m: &MeshData) -> f32 {
    let mut edges: HashMap<(u32, u32), u32> = HashMap::with_capacity(m.indices.len());
    for t in m.indices.as_chunks::<3>().0 {
        for (a, b) in [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])] {
            *edges.entry((a.min(b), a.max(b))).or_insert(0) += 1;
        }
    }
    if edges.is_empty() {
        return 1.0;
    }
    edges.values().filter(|&&n| n == 1).count() as f32 / edges.len() as f32
}

/// Agreement between triangle winding and stored normals: sum over triangles
/// of (area-weighted face normal · mean vertex normal), normalised to −1..1.
pub fn winding_agreement(m: &MeshData) -> f32 {
    let mut num = 0.0f64;
    let mut den = 0.0f64;
    for t in m.indices.as_chunks::<3>().0 {
        let p = |i: u32| Vec3::from(m.positions[i as usize]);
        let n = |i: u32| Vec3::from(m.normals[i as usize]);
        let fnrm = (p(t[1]) - p(t[0])).cross(p(t[2]) - p(t[0]));
        let vn = (n(t[0]) + n(t[1]) + n(t[2])).normalize_or_zero();
        num += fnrm.dot(vn) as f64;
        den += fnrm.length() as f64;
    }
    if den <= 0.0 {
        1.0
    } else {
        (num / den) as f32
    }
}

#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct OrientFix {
    /// Winding reversed to agree with the normals.
    pub winding_flipped: bool,
    /// Closed mesh was inside-out: winding and normals flipped.
    pub inverted: bool,
    pub closed: bool,
}

fn flip_winding(m: &mut MeshData) {
    for t in m.indices.as_chunks_mut::<3>().0 {
        t.swap(1, 2);
    }
}

/// Makes winding and normals consistent and outward-facing (see module doc).
pub fn orient(m: &mut MeshData) -> OrientFix {
    let mut fix = OrientFix::default();
    if winding_agreement(m) < 0.0 {
        flip_winding(m);
        fix.winding_flipped = true;
    }
    fix.closed = boundary_fraction(m) < 0.01;
    if fix.closed && signed_volume(m) < 0.0 {
        flip_winding(m);
        for n in &mut m.normals {
            *n = [-n[0], -n[1], -n[2]];
        }
        fix.inverted = true;
    }
    fix
}

/// Bend between two triangles from which they belong to different sides of a
/// shell (cosine of 50 degrees).
const SHELL_EDGE: f32 = 0.642_787_6;

/// Normals of a thin closed shell (a region of the skin): at the rim each
/// vertex takes the normal of the widest smooth side it touches, not the
/// average with the narrow wall between the two faces. Averaged normals lean
/// into the joint and draw a dark groove between neighbouring regions.
pub fn shell_normals(m: &mut MeshData) {
    let tris = m.indices.as_chunks::<3>().0;
    let p = |i: u32| Vec3::from(m.positions[i as usize]);
    let area: Vec<Vec3> = tris
        .iter()
        .map(|t| (p(t[1]) - p(t[0])).cross(p(t[2]) - p(t[0])))
        .collect();
    let mut side: Vec<usize> = (0..tris.len()).collect();
    fn root(side: &mut [usize], mut i: usize) -> usize {
        while side[i] != i {
            side[i] = side[side[i]];
            i = side[i];
        }
        i
    }
    let mut edges: HashMap<(u32, u32), usize> = HashMap::with_capacity(m.indices.len());
    for (i, t) in tris.iter().enumerate() {
        for (a, b) in [(t[0], t[1]), (t[1], t[2]), (t[2], t[0])] {
            let Some(j) = edges.insert((a.min(b), a.max(b)), i) else {
                continue;
            };
            let flat = area[i].normalize_or_zero().dot(area[j].normalize_or_zero()) > SHELL_EDGE;
            if flat {
                let (x, y) = (root(&mut side, i), root(&mut side, j));
                side[x] = y;
            }
        }
    }
    let mut width = vec![0.0f32; tris.len()];
    for i in 0..tris.len() {
        let r = root(&mut side, i);
        width[r] += area[i].length();
        side[i] = r;
    }
    let mut widest: Vec<Option<usize>> = vec![None; m.positions.len()];
    for (t, &s) in tris.iter().zip(&side) {
        for &v in t {
            let w = &mut widest[v as usize];
            if w.is_none_or(|o| width[o] < width[s]) {
                *w = Some(s);
            }
        }
    }
    let mut sum = vec![Vec3::ZERO; m.positions.len()];
    for ((t, &s), a) in tris.iter().zip(&side).zip(&area) {
        for &v in t {
            if widest[v as usize] == Some(s) {
                sum[v as usize] += *a;
            }
        }
    }
    for (n, s) in m.normals.iter_mut().zip(sum) {
        if let Some(s) = s.try_normalize() {
            *n = s.into();
        }
    }
}

/// Reach of [`Joint`] and side of its cells, metres.
const JOINT_REACH: f32 = 0.0005;

/// Normals of all the regions of the skin by position, so that two regions
/// that meet are lit alike along their joint.
#[derive(Default)]
pub struct Joint(HashMap<[i32; 3], Vec<(Vec3, Vec3)>>);

impl Joint {
    fn cell(p: Vec3) -> [i32; 3] {
        (p / JOINT_REACH).floor().as_ivec3().to_array()
    }

    pub fn add(&mut self, m: &MeshData) {
        for (p, n) in m.positions.iter().zip(&m.normals) {
            let p = Vec3::from(*p);
            self.0
                .entry(Self::cell(p))
                .or_default()
                .push((p, Vec3::from(*n)));
        }
    }

    /// Mean with the vertices within reach that face the same way.
    pub fn smooth(&self, m: &mut MeshData) {
        for (p, n) in m.positions.iter().zip(&mut m.normals) {
            let (p, own) = (Vec3::from(*p), Vec3::from(*n));
            let c = Self::cell(p);
            let mut sum = Vec3::ZERO;
            for i in 0..27 {
                let at = [c[0] + i % 3 - 1, c[1] + i / 3 % 3 - 1, c[2] + i / 9 - 1];
                for (q, k) in self.0.get(&at).into_iter().flatten() {
                    if q.distance(p) < JOINT_REACH && k.dot(own) > 0.5 {
                        sum += *k;
                    }
                }
            }
            if let Some(s) = sum.try_normalize() {
                *n = s.into();
            }
        }
    }
}

#[derive(Clone, Copy, Default)]
#[repr(C)]
struct Vertex {
    p: [f32; 3],
    n: [f32; 3],
}

/// Decimates to about `target_tris` (never beyond `max_error`, relative to
/// the mesh extent), then optimises vertex cache and fetch order. Meshes at
/// or below the target are only optimised.
pub fn decimate(m: &MeshData, target_tris: usize, max_error: f32) -> MeshData {
    let mut indices = if m.triangles() > target_tris {
        let r = meshopt::simplify_decoder(
            &m.indices,
            &m.positions,
            target_tris.max(1) * 3,
            max_error,
            meshopt::SimplifyOptions::None,
            None,
        );
        if r.is_empty() {
            m.indices.clone()
        } else {
            r
        }
    } else {
        m.indices.clone()
    };
    meshopt::optimize_vertex_cache_in_place(&mut indices, m.positions.len());
    let verts: Vec<Vertex> = m
        .positions
        .iter()
        .zip(&m.normals)
        .map(|(p, n)| Vertex { p: *p, n: *n })
        .collect();
    let verts = meshopt::optimize_vertex_fetch(&mut indices, &verts);
    MeshData {
        positions: verts.iter().map(|v| v.p).collect(),
        normals: verts.iter().map(|v| v.n).collect(),
        indices,
        surface: Vec::new(),
    }
}

/// Per-mesh triangle targets for a total `budget`: `target_i =
/// clamp(raw_i · r · weight_i, floor_i, raw_i)` with the global ratio `r`
/// found by bisection; meshes at or below their floor are untouched.
pub fn allocate(raw: &[(usize, f32, usize)], budget: usize) -> Vec<usize> {
    allocate_ratio(raw, budget).0
}

/// Per-mesh targets for a fixed global ratio `r` (see [`allocate`]).
pub fn targets_for_ratio(raw: &[(usize, f32, usize)], r: f64) -> Vec<usize> {
    raw.iter()
        .map(|&(n, w, floor)| {
            if n <= floor {
                n
            } else {
                ((n as f64 * r * w as f64).round() as usize).clamp(floor, n)
            }
        })
        .collect()
}

/// [`allocate`] plus the global ratio it found.
pub fn allocate_ratio(raw: &[(usize, f32, usize)], budget: usize) -> (Vec<usize>, f64) {
    let targets = |r: f64| targets_for_ratio(raw, r);
    let total = |r: f64| targets(r).iter().sum::<usize>();
    let (mut lo, mut hi) = (0.0f64, 1.0f64);
    // Expand hi until it reaches the budget or no mesh is limited any more.
    while total(hi) < budget && hi < 1e6 {
        hi *= 2.0;
    }
    for _ in 0..60 {
        let mid = 0.5 * (lo + hi);
        if total(mid) > budget {
            hi = mid;
        } else {
            lo = mid;
        }
    }
    (targets(lo), lo)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Unit cube, 12 outward CCW triangles, written in Blender axes.
    fn cube_blender() -> (Vec<[f32; 3]>, Vec<u32>) {
        let p = vec![
            [0.0, 0.0, 0.0],
            [1.0, 0.0, 0.0],
            [1.0, 1.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [1.0, 0.0, 1.0],
            [1.0, 1.0, 1.0],
            [0.0, 1.0, 1.0],
        ];
        let i = vec![
            0, 2, 1, 0, 3, 2, // bottom (-z)
            4, 5, 6, 4, 6, 7, // top (+z)
            0, 1, 5, 0, 5, 4, // -y
            2, 3, 7, 2, 7, 6, // +y
            1, 2, 6, 1, 6, 5, // +x
            3, 0, 4, 3, 4, 7, // -x
        ];
        (p, i)
    }

    fn raw_bytes(p: &[[f32; 3]], n: &[[f32; 3]], i: &[u32]) -> Vec<u8> {
        let mut b = Vec::new();
        for v in p.iter().chain(n) {
            for c in v {
                b.extend_from_slice(&c.to_le_bytes());
            }
        }
        for x in i {
            b.extend_from_slice(&x.to_le_bytes());
        }
        b
    }

    fn outward_normals(p: &[[f32; 3]]) -> Vec<[f32; 3]> {
        p.iter()
            .map(|v| (Vec3::from(*v) - Vec3::splat(0.5)).normalize().to_array())
            .collect()
    }

    #[test]
    fn winding_survives_axis_conversion() {
        let (p, i) = cube_blender();
        let n = outward_normals(&p);
        let bytes = raw_bytes(&p, &n, &i);
        let mut m = read_raw(&bytes, 0, 8, 12).unwrap();
        // Positions converted: Blender (x,y,z) -> app (x,z,-y).
        assert_eq!(m.positions[1], [1.0, 0.0, 0.0]);
        assert_eq!(m.positions[3], [0.0, 0.0, -1.0]);
        assert_eq!(m.positions[4], [0.0, 1.0, 0.0]);
        let v = signed_volume(&m);
        assert!((v - 1.0).abs() < 1e-5, "volume {v}");
        assert!(winding_agreement(&m) > 0.5);
        assert_eq!(boundary_fraction(&m), 0.0);
        assert_eq!(
            orient(&mut m),
            OrientFix {
                winding_flipped: false,
                inverted: false,
                closed: true
            }
        );
    }

    #[test]
    fn rim_of_a_shell_keeps_the_normal_of_its_face() {
        let (mut p, i) = cube_blender();
        let n = outward_normals(&p);
        for v in &mut p {
            v[2] *= 0.02;
        }
        let mut m = read_raw(&raw_bytes(&p, &n, &i), 0, 8, 12).unwrap();
        shell_normals(&mut m);
        for (q, n) in m.positions.iter().zip(&m.normals) {
            let want = if q[1] > 0.01 { 1.0 } else { -1.0 };
            assert!((n[1] - want).abs() < 1e-5, "{q:?} {n:?}");
        }
    }

    #[test]
    fn regions_that_meet_share_the_normal() {
        let one = |x: f32, n: [f32; 3]| MeshData {
            positions: vec![[x, 0.0, 0.0]],
            normals: vec![Vec3::from(n).normalize().to_array()],
            indices: Vec::new(),
            surface: Vec::new(),
        };
        let (mut a, b) = (one(0.0, [0.3, 1.0, 0.0]), one(0.0001, [-0.3, 1.0, 0.0]));
        let (back, far) = (one(0.0, [0.0, -1.0, 0.0]), one(0.01, [1.0, 1.0, 0.0]));
        let mut j = Joint::default();
        for m in [&a, &b, &back, &far] {
            j.add(m);
        }
        j.smooth(&mut a);
        assert!((Vec3::from(a.normals[0]) - Vec3::Y).length() < 1e-5);
    }

    #[test]
    fn orient_fixes_flipped_meshes() {
        let (p, mut i) = cube_blender();
        let n = outward_normals(&p);
        for t in i.as_chunks_mut::<3>().0 {
            t.swap(1, 2);
        }
        // Winding inward, normals outward -> winding flipped back.
        let bytes = raw_bytes(&p, &n, &i);
        let mut m = read_raw(&bytes, 0, 8, 12).unwrap();
        let f = orient(&mut m);
        assert!(f.winding_flipped && !f.inverted);
        assert!(signed_volume(&m) > 0.0);
        // Winding and normals both inward -> inverted.
        let inward: Vec<[f32; 3]> = n.iter().map(|v| [-v[0], -v[1], -v[2]]).collect();
        let bytes = raw_bytes(&p, &inward, &i);
        let mut m = read_raw(&bytes, 0, 8, 12).unwrap();
        let f = orient(&mut m);
        assert!(!f.winding_flipped && f.inverted);
        assert!(signed_volume(&m) > 0.0);
        assert!(winding_agreement(&m) > 0.5);
    }

    #[test]
    fn read_raw_rejects_bad_data() {
        let (p, i) = cube_blender();
        let n = outward_normals(&p);
        let bytes = raw_bytes(&p, &n, &i);
        assert!(read_raw(&bytes, 4, 8, 12).is_err());
        let mut bad = i.clone();
        bad[0] = 8;
        assert!(read_raw(&raw_bytes(&p, &n, &bad), 0, 8, 12).is_err());
    }

    /// UV sphere with `n` rings/segments.
    fn sphere(n: usize) -> MeshData {
        let mut positions = Vec::new();
        for r in 0..=n {
            let th = std::f32::consts::PI * r as f32 / n as f32;
            for s in 0..n {
                let ph = 2.0 * std::f32::consts::PI * s as f32 / n as f32;
                positions.push([th.sin() * ph.cos(), th.cos(), th.sin() * ph.sin()]);
            }
        }
        let mut indices = Vec::new();
        for r in 0..n {
            for s in 0..n {
                let a = (r * n + s) as u32;
                let b = (r * n + (s + 1) % n) as u32;
                let c = ((r + 1) * n + s) as u32;
                let d = ((r + 1) * n + (s + 1) % n) as u32;
                indices.extend_from_slice(&[a, b, c, b, d, c]);
            }
        }
        let normals = positions.clone();
        MeshData {
            positions,
            normals,
            indices,
            surface: Vec::new(),
        }
    }

    #[test]
    fn decimation_reduces_and_compacts() {
        let m = sphere(64);
        let d = decimate(&m, 1000, 0.05);
        assert!(
            d.triangles() <= 1100 && d.triangles() > 200,
            "{}",
            d.triangles()
        );
        assert!(d.positions.len() < m.positions.len());
        assert!(d.indices.iter().all(|&i| (i as usize) < d.positions.len()));
        // Untouched when already small.
        let s = decimate(&m, 1_000_000, 0.05);
        assert_eq!(s.triangles(), m.triangles());
    }

    #[test]
    fn budget_allocation() {
        let raw = vec![(100, 1.0, 200), (10_000, 1.0, 200), (50_000, 0.5, 200)];
        let t = allocate(&raw, 10_000);
        assert_eq!(t[0], 100);
        let sum: usize = t.iter().sum();
        assert!((9_900..=10_000).contains(&sum), "{t:?}");
        assert!(t[1] > t[2] / 3, "weights respected: {t:?}");
        // Budget above total: everything untouched.
        let t = allocate(&raw, 1_000_000);
        assert_eq!(t, vec![100, 10_000, 50_000]);
    }
}

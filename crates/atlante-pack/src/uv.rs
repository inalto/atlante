//! Texture coordinates that follow the fibres.
//!
//! 1. *Fibre field*: on every connected piece a harmonic function runs from
//!    the origin to the insertion (the Z-Anatomy attachment patches when both
//!    touch the piece, else its two ends); its gradient is the direction of
//!    the fibres. Nerves branch, so they use the distance along the surface
//!    from one end instead.
//! 2. *Two maps*: the front and the back half of the piece, which overlap by
//!    a wide margin and are cross-faded in the shader, so no seam shows and
//!    no vertex is duplicated.
//! 3. *Unwrapping*: in each half, least squares on the edges find u, v whose
//!    differences match the real distances across and along the fibres. The
//!    texture keeps its size and stays aligned even where the muscle bends
//!    or fans out.

use atlante_core::glam::Vec3;
use atlante_core::tissue::{SurfaceVertex, Tissue, UV_RANGE};
use atlante_core::MeshData;
use std::cmp::Reverse;
use std::collections::{BinaryHeap, HashMap};

/// Where the fibres of a mesh start and end (points of the patches).
#[derive(Debug, Clone, Default)]
pub struct Ends {
    pub origin: Vec<Vec3>,
    pub insertion: Vec<Vec3>,
}

/// Fibre layout of a mesh.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Layout {
    /// From end to end.
    Along,
    /// Branching: away from one end.
    Tree,
    /// Around a centre (orbicularis, sphincters).
    Ring,
}

/// Exact key of a position, to weld vertices split by their normals.
pub fn key(p: &[f32; 3]) -> [u32; 3] {
    // +0.0 folds -0.0 onto 0.0.
    p.map(|c| (c + 0.0).to_bits())
}

struct Edge {
    a: u32,
    b: u32,
    w: f32,
}

/// Minimises `Σ w (x_b − x_a − d)²` with some entries held fixed, by
/// Jacobi-preconditioned conjugate gradients.
fn least_squares(edges: &[Edge], d: &[f32], x: &mut [f32], fixed: &[bool], iters: usize) {
    let n = x.len();
    let mut diag = vec![0.0f32; n];
    let mut r = vec![0.0f32; n];
    for (e, &d) in edges.iter().zip(d) {
        let (a, b) = (e.a as usize, e.b as usize);
        diag[a] += e.w;
        diag[b] += e.w;
        let q = e.w * (d - (x[b] - x[a]));
        r[a] -= q;
        r[b] += q;
    }
    let pre: Vec<f32> = (0..n)
        .map(|i| {
            if fixed[i] || diag[i] <= 0.0 {
                0.0
            } else {
                1.0 / diag[i]
            }
        })
        .collect();
    let dot =
        |a: &[f32], b: &[f32]| -> f64 { a.iter().zip(b).map(|(x, y)| *x as f64 * *y as f64).sum() };
    let mut z: Vec<f32> = r.iter().zip(&pre).map(|(r, p)| r * p).collect();
    let mut p = z.clone();
    let mut rz = dot(&r, &z);
    let stop = rz * 1e-8;
    for _ in 0..iters {
        if rz <= stop || rz <= 0.0 {
            break;
        }
        let mut ap = vec![0.0f32; n];
        for e in edges {
            let (a, b) = (e.a as usize, e.b as usize);
            let q = e.w * (p[b] - p[a]);
            ap[a] -= q;
            ap[b] += q;
        }
        for i in 0..n {
            if pre[i] == 0.0 {
                ap[i] = 0.0;
            }
        }
        let den = dot(&p, &ap);
        if den <= 0.0 {
            break;
        }
        let alpha = (rz / den) as f32;
        for i in 0..n {
            x[i] += alpha * p[i];
            r[i] -= alpha * ap[i];
            z[i] = r[i] * pre[i];
        }
        let next = dot(&r, &z);
        let beta = (next / rz) as f32;
        rz = next;
        for i in 0..n {
            p[i] = z[i] + beta * p[i];
        }
    }
}

/// Eigenvectors of a symmetric matrix, largest eigenvalue first (Jacobi).
fn principal_axes(mut a: [[f64; 3]; 3]) -> [Vec3; 3] {
    let mut v = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0f64]];
    for _ in 0..24 {
        for (p, q) in [(0, 1), (0, 2), (1, 2)] {
            if a[p][q].abs() < 1e-18 {
                continue;
            }
            let th = 0.5 * (2.0 * a[p][q]).atan2(a[q][q] - a[p][p]);
            let (s, c) = th.sin_cos();
            for row in &mut a {
                let (x, y) = (row[p], row[q]);
                row[p] = c * x - s * y;
                row[q] = s * x + c * y;
            }
            for k in 0..3 {
                let (x, y) = (a[p][k], a[q][k]);
                a[p][k] = c * x - s * y;
                a[q][k] = s * x + c * y;
            }
            for row in &mut v {
                let (x, y) = (row[p], row[q]);
                row[p] = c * x - s * y;
                row[q] = s * x + c * y;
            }
        }
    }
    let mut o = [0, 1, 2];
    o.sort_by(|&i, &j| a[j][j].total_cmp(&a[i][i]));
    o.map(|i| Vec3::new(v[0][i] as f32, v[1][i] as f32, v[2][i] as f32).normalize_or(Vec3::X))
}

fn smoothstep(a: f32, b: f32, x: f32) -> f32 {
    let t = ((x - a) / (b - a)).clamp(0.0, 1.0);
    t * t * (3.0 - 2.0 * t)
}

/// One connected piece, vertices welded by position.
struct Piece {
    pos: Vec<Vec3>,
    nrm: Vec<Vec3>,
    tris: Vec<[u32; 3]>,
    edges: Vec<Edge>,
}

impl Piece {
    fn new(pos: Vec<Vec3>, tris: Vec<[u32; 3]>) -> Piece {
        let mut nrm = vec![Vec3::ZERO; pos.len()];
        let mut w: HashMap<(u32, u32), f32> = HashMap::with_capacity(tris.len() * 2);
        for t in &tris {
            let p = t.map(|i| pos[i as usize]);
            let n = (p[1] - p[0]).cross(p[2] - p[0]);
            let area2 = n.length().max(1e-14);
            for k in 0..3 {
                nrm[t[k] as usize] += n;
                let (i, j, o) = (t[(k + 1) % 3], t[(k + 2) % 3], p[k]);
                let cot = (pos[i as usize] - o).dot(pos[j as usize] - o) / area2;
                *w.entry((i.min(j), i.max(j))).or_insert(0.0) += (0.5 * cot).clamp(0.02, 5.0);
            }
        }
        let mut edges: Vec<Edge> = w.into_iter().map(|((a, b), w)| Edge { a, b, w }).collect();
        edges.sort_by_key(|e| (e.a, e.b)); // same result at every run
        for n in &mut nrm {
            *n = n.normalize_or(Vec3::Y);
        }
        Piece {
            pos,
            nrm,
            tris,
            edges,
        }
    }

    /// Centre and principal axes (longest first), weighted by area.
    fn axes(&self) -> (Vec3, [Vec3; 3]) {
        let mut c = Vec3::ZERO;
        let mut area = 0.0f32;
        let faces: Vec<(Vec3, f32)> = self
            .tris
            .iter()
            .map(|t| {
                let p = t.map(|i| self.pos[i as usize]);
                let a = (p[1] - p[0]).cross(p[2] - p[0]).length();
                ((p[0] + p[1] + p[2]) / 3.0, a)
            })
            .collect();
        for (p, a) in &faces {
            c += *p * *a;
            area += a;
        }
        c /= area.max(1e-20);
        let mut m = [[0.0f64; 3]; 3];
        for (p, a) in &faces {
            let d = (*p - c).to_array();
            for i in 0..3 {
                for j in 0..3 {
                    m[i][j] += (*a / area.max(1e-20) * d[i] * d[j]) as f64 * 1e4;
                }
            }
        }
        (c, principal_axes(m))
    }

    /// Unit tangent direction of increasing `h` at every vertex, smoothed.
    fn direction(&self, h: &[f32], fallback: Vec3) -> Vec<Vec3> {
        let mut t = vec![Vec3::ZERO; self.pos.len()];
        for f in &self.tris {
            let p = f.map(|i| self.pos[i as usize]);
            let n = (p[1] - p[0]).cross(p[2] - p[0]);
            let a2 = n.length();
            if a2 < 1e-14 {
                continue;
            }
            let n = n / a2;
            let g: Vec3 = (0..3)
                .map(|k| n.cross(p[(k + 2) % 3] - p[(k + 1) % 3]) * h[f[k] as usize])
                .sum();
            let g = g.normalize_or_zero() * a2;
            for &i in f {
                t[i as usize] += g;
            }
        }
        let flatten = |t: &mut Vec<Vec3>| {
            for (t, n) in t.iter_mut().zip(&self.nrm) {
                *t = (*t - *n * t.dot(*n)).normalize_or_zero();
            }
        };
        flatten(&mut t);
        for _ in 0..8 {
            let mut s = t.clone();
            for e in &self.edges {
                s[e.a as usize] += t[e.b as usize] * 0.5;
                s[e.b as usize] += t[e.a as usize] * 0.5;
            }
            flatten(&mut s);
            t = s;
        }
        for (t, n) in t.iter_mut().zip(&self.nrm) {
            if *t == Vec3::ZERO {
                *t = (fallback - *n * fallback.dot(*n)).normalize_or(n.any_orthonormal_vector());
            }
        }
        t
    }

    fn harmonic(&self, ends: &Ends, long: Vec3) -> Vec<f32> {
        let n = self.pos.len();
        let near = |pts: &[Vec3]| -> Option<Vec<f32>> {
            if pts.is_empty() {
                return None;
            }
            // A few hundred points describe a patch well enough.
            let step = pts.len().div_ceil(300);
            let d: Vec<f32> = self
                .pos
                .iter()
                .map(|p| {
                    pts.iter()
                        .step_by(step)
                        .map(|q| p.distance_squared(*q))
                        .fold(f32::MAX, f32::min)
                        .sqrt()
                })
                .collect();
            let m = d.iter().copied().fold(f32::MAX, f32::min);
            (m < 0.012).then(|| d.iter().map(|d| d - m).collect())
        };
        let mut h = vec![0.5f32; n];
        let mut fixed = vec![false; n];
        let mut done = false;
        if let (Some(o), Some(i)) = (near(&ends.origin), near(&ends.insertion)) {
            for k in 0..n {
                if o[k].min(i[k]) < 0.004 {
                    fixed[k] = true;
                    h[k] = if o[k] <= i[k] { 0.0 } else { 1.0 };
                }
            }
            let has = |x: f32| (0..n).any(|k| fixed[k] && h[k] == x);
            done = has(0.0) && has(1.0);
        }
        if !done {
            fixed.fill(false);
            let s: Vec<f32> = self.pos.iter().map(|p| p.dot(long)).collect();
            let lo = s.iter().copied().fold(f32::MAX, f32::min);
            let hi = s.iter().copied().fold(f32::MIN, f32::max);
            let m = (hi - lo) * 0.04;
            for k in 0..n {
                h[k] = (s[k] - lo) / (hi - lo).max(1e-9);
                if s[k] <= lo + m {
                    (fixed[k], h[k]) = (true, 0.0);
                } else if s[k] >= hi - m {
                    (fixed[k], h[k]) = (true, 1.0);
                }
            }
        }
        let d = vec![0.0; self.edges.len()];
        least_squares(&self.edges, &d, &mut h, &fixed, 400);
        h
    }

    /// Distance along the edges from the vertex at one end of `long`.
    fn geodesic(&self, long: Vec3) -> Vec<f32> {
        let n = self.pos.len();
        let mut adj: Vec<Vec<(u32, f32)>> = vec![Vec::new(); n];
        for e in &self.edges {
            let d = self.pos[e.a as usize].distance(self.pos[e.b as usize]);
            adj[e.a as usize].push((e.b, d));
            adj[e.b as usize].push((e.a, d));
        }
        let start = (0..n)
            .max_by(|&i, &j| self.pos[i].dot(long).total_cmp(&self.pos[j].dot(long)))
            .unwrap_or(0);
        let mut dist = vec![f32::MAX; n];
        let mut heap = BinaryHeap::new();
        dist[start] = 0.0;
        // Micrometres: an integer key gives a total order.
        heap.push((Reverse(0u64), start as u32));
        while let Some((Reverse(k), i)) = heap.pop() {
            if k > (dist[i as usize] as f64 * 1e6) as u64 {
                continue;
            }
            for &(j, d) in &adj[i as usize] {
                let nd = dist[i as usize] + d;
                if nd < dist[j as usize] {
                    dist[j as usize] = nd;
                    heap.push((Reverse((nd as f64 * 1e6) as u64), j));
                }
            }
        }
        dist
    }

    /// `(uv front, uv back, front weight)` in tiles for every vertex.
    fn unwrap(&self, layout: Layout, ends: &Ends, tile: f32) -> Vec<([f32; 4], f32)> {
        let (centre, [long, _, thin]) = self.axes();
        if layout == Layout::Ring {
            return self.unwrap_ring(centre, thin, tile);
        }
        let h = match layout {
            Layout::Tree => self.geodesic(long),
            _ => self.harmonic(ends, long),
        };
        let t = self.direction(&h, long);
        let front: Vec<f32> = self
            .nrm
            .iter()
            .map(|n| smoothstep(-0.3, 0.3, n.dot(thin)))
            .collect();
        let mut out: Vec<([f32; 4], f32)> = front.iter().map(|w| ([0.0; 4], *w)).collect();
        for back in [false, true] {
            let used = |i: u32| {
                let w = front[i as usize];
                if back {
                    w < 1.0
                } else {
                    w > 0.0
                }
            };
            // Edges of the triangles that show this map.
            let mut keep: std::collections::HashSet<(u32, u32)> = Default::default();
            for f in &self.tris {
                if f.iter().any(|&i| used(i)) {
                    for k in 0..3 {
                        let (a, b) = (f[k], f[(k + 1) % 3]);
                        keep.insert((a.min(b), a.max(b)));
                    }
                }
            }
            let edges: Vec<Edge> = self
                .edges
                .iter()
                .filter(|e| keep.contains(&(e.a, e.b)))
                .map(|e| Edge { ..*e })
                .collect();
            if edges.is_empty() {
                continue;
            }
            let fixed = vec![false; self.pos.len()];
            for (axis, along) in [(0, false), (1, true)] {
                let dir = |i: usize| {
                    if along {
                        t[i]
                    } else {
                        self.nrm[i].cross(t[i])
                    }
                };
                let d: Vec<f32> = edges
                    .iter()
                    .map(|e| {
                        let (a, b) = (e.a as usize, e.b as usize);
                        (self.pos[b] - self.pos[a]).dot((dir(a) + dir(b)) * 0.5) / tile
                    })
                    .collect();
                let mut x: Vec<f32> = if along {
                    self.pos
                        .iter()
                        .map(|p| (*p - centre).dot(long) / tile)
                        .collect()
                } else {
                    vec![0.0; self.pos.len()]
                };
                least_squares(&edges, &d, &mut x, &fixed, 400);
                // Centre on zero: the stored range is symmetric.
                let (mut lo, mut hi) = (f32::MAX, f32::MIN);
                for e in &edges {
                    for i in [e.a, e.b] {
                        lo = lo.min(x[i as usize]);
                        hi = hi.max(x[i as usize]);
                    }
                }
                let mid = ((lo + hi) * 0.5).round();
                let at = axis + if back { 2 } else { 0 };
                for e in &edges {
                    for i in [e.a as usize, e.b as usize] {
                        out[i].0[at] = x[i] - mid;
                    }
                }
            }
        }
        out
    }

    fn unwrap_ring(&self, c: Vec3, axis: Vec3, tile: f32) -> Vec<([f32; 4], f32)> {
        let x = axis.any_orthonormal_vector();
        let y = axis.cross(x);
        let polar: Vec<(f32, f32)> = self
            .pos
            .iter()
            .map(|p| {
                let d = *p - c;
                let (a, b) = (d.dot(x), d.dot(y));
                (a.hypot(b), b.atan2(a))
            })
            .collect();
        let mean = polar.iter().map(|p| p.0).sum::<f32>() / polar.len().max(1) as f32;
        // A whole number of tiles around, so both maps agree.
        let turns = (std::f32::consts::TAU * mean / tile).round().max(1.0);
        polar
            .iter()
            .map(|&(r, a)| {
                let v = a / std::f32::consts::TAU * turns;
                let other = (a.rem_euclid(std::f32::consts::TAU)) / std::f32::consts::TAU * turns;
                let w = 1.0 - smoothstep(1.2, 1.9, a.abs());
                ([r / tile, v, r / tile, other], w)
            })
            .collect()
    }
}

/// Distance from `p` to the segment `a`-`b`.
fn segment_distance(p: Vec3, a: Vec3, b: Vec3) -> f32 {
    let u = b - a;
    let t = ((p - a).dot(u) / u.length_squared()).clamp(0.0, 1.0);
    p.distance(a + u * t)
}

/// Pigment of the genital skin: full along the cleft and around the anus,
/// none 17 mm beside it, where the skin of the thigh begins.
fn pigment(p: Vec3) -> f32 {
    // Commissures of the labia majora and anus, model space (m).
    const PATH: [Vec3; 3] = [
        Vec3::new(0.0, 0.795, 0.046),
        Vec3::new(0.0, 0.785, -0.026),
        Vec3::new(0.0, 0.792, -0.055),
    ];
    // Slower along the midline than to the sides.
    let near = |v: Vec3| Vec3::new(v.x, v.y * 0.6, v.z * 0.6);
    let d = PATH
        .windows(2)
        .map(|s| segment_distance(near(p), near(s[0]), near(s[1])))
        .fold(f32::MAX, f32::min);
    1.0 - smoothstep(0.004, 0.0165, d)
}

/// Share of the outer coat on the wall of the vagina: 1 outside, 0 on the
/// side of the lumen.
fn vaginal_coat(p: Vec3, n: Vec3) -> f32 {
    // Orifice and end of the straight part (external os), model space (m).
    const LOW: Vec3 = Vec3::new(0.0, 0.800, 0.003);
    const TOP: Vec3 = Vec3::new(0.0, 0.870, -0.0215);
    // Walls: depth under the flattened outer tube, which is 26 to 32 mm wide
    // and 9 to 10 mm thick.
    let axis = (TOP - LOW).normalize();
    let q = p - LOW;
    let s = q.dot(axis);
    let across = q.dot(axis.cross(Vec3::X));
    let t = (s / 0.066).clamp(0.0, 1.0);
    let (w, d) = (0.0132 + 0.003 * t, 0.0047 + 0.0004 * t);
    let r = ((q.x / w).abs().powf(2.7) + (across / d).abs().powf(2.5)).powf(1.0 / 2.6);
    let wall = smoothstep(0.62, 0.84, r);
    // Fornix: the lumen faces the cervix, which stands on the axis.
    let c = LOW + axis * 0.058;
    let vault = smoothstep(-0.15, 0.25, n.dot((p - c).normalize_or_zero()));
    let k = smoothstep(0.058, 0.064, s);
    wall + (vault - wall) * k
}

/// Fills `m.surface`: fibre-aligned UVs for fibrous tissues (polar ones for
/// every [`Layout::Ring`], such as the iris), and the share
/// of the secondary tissue looked up by position in `second` (worked out
/// here for the vagina and the genital skin).
pub fn surface(
    m: &MeshData,
    tissue: Tissue,
    layout: Layout,
    ends: &Ends,
    second: &HashMap<[u32; 3], u8>,
) -> Vec<SurfaceVertex> {
    let mut out: Vec<SurfaceVertex> = m
        .positions
        .iter()
        .map(|p| SurfaceVertex {
            second: second.get(&key(p)).copied().unwrap_or(0),
            ..Default::default()
        })
        .collect();
    let share: Option<fn(Vec3, Vec3) -> f32> = match tissue {
        Tissue::Vagina => Some(vaginal_coat),
        Tissue::GenitalSkin => Some(|p, _| pigment(p)),
        _ => None,
    };
    if let Some(share) = share {
        for ((s, p), n) in out.iter_mut().zip(&m.positions).zip(&m.normals) {
            let w = share(Vec3::from(*p), Vec3::from(*n));
            s.second = s.second.max((w * 255.0).round() as u8);
        }
    }
    if !tissue.is_fibrous() && layout != Layout::Ring {
        if out.iter().all(|s| s.second == 0) {
            out.clear();
        }
        return out;
    }
    // Weld, then split into connected pieces.
    let mut ids: HashMap<[u32; 3], u32> = HashMap::with_capacity(m.positions.len());
    let mut pos = Vec::new();
    let weld: Vec<u32> = m
        .positions
        .iter()
        .map(|p| {
            *ids.entry(key(p)).or_insert_with(|| {
                pos.push(Vec3::from(*p));
                pos.len() as u32 - 1
            })
        })
        .collect();
    let mut root: Vec<u32> = (0..pos.len() as u32).collect();
    fn find(root: &mut [u32], mut i: u32) -> u32 {
        while root[i as usize] != i {
            root[i as usize] = root[root[i as usize] as usize];
            i = root[i as usize];
        }
        i
    }
    let tris: Vec<[u32; 3]> = m
        .indices
        .as_chunks::<3>()
        .0
        .iter()
        .map(|t| t.map(|i| weld[i as usize]))
        .filter(|t| t[0] != t[1] && t[1] != t[2] && t[0] != t[2])
        .collect();
    for t in &tris {
        for k in 1..3 {
            let (a, b) = (find(&mut root, t[0]), find(&mut root, t[k]));
            root[a.max(b) as usize] = a.min(b);
        }
    }
    let mut by_root: std::collections::BTreeMap<u32, Vec<[u32; 3]>> = Default::default();
    for t in &tris {
        by_root.entry(find(&mut root, t[0])).or_default().push(*t);
    }
    let mut uv: Vec<([f32; 4], f32)> = vec![([0.0; 4], 1.0); pos.len()];
    for tris in by_root.values() {
        let mut local: HashMap<u32, u32> = HashMap::new();
        let mut back = Vec::new();
        let t: Vec<[u32; 3]> = tris
            .iter()
            .map(|t| {
                t.map(|i| {
                    *local.entry(i).or_insert_with(|| {
                        back.push(i);
                        back.len() as u32 - 1
                    })
                })
            })
            .collect();
        let piece = Piece::new(back.iter().map(|&i| pos[i as usize]).collect(), t);
        for (i, r) in piece
            .unwrap(layout, ends, tissue.tile())
            .into_iter()
            .enumerate()
        {
            uv[back[i] as usize] = r;
        }
    }
    for (s, &w) in out.iter_mut().zip(&weld) {
        let (uv, front) = uv[w as usize];
        s.uv = uv.map(|c| (c / UV_RANGE * 32767.0).round().clamp(-32767.0, 32767.0) as i16);
        s.front = (front * 255.0).round() as u8;
    }
    out
}

/// Ratios of texture length to real length, for every edge on both maps.
#[cfg(test)]
fn stretch(m: &MeshData, s: &[SurfaceVertex], tile: f32) -> Vec<f32> {
    let mut out = Vec::new();
    for t in m.indices.as_chunks::<3>().0 {
        for back in [0usize, 2] {
            if t.iter()
                .any(|&i| s[i as usize].front == if back == 0 { 0 } else { 255 })
            {
                continue;
            }
            for k in 0..3 {
                let (a, b) = (t[k] as usize, t[(k + 1) % 3] as usize);
                let d = |c: usize| {
                    (s[b].uv[back + c] as f32 - s[a].uv[back + c] as f32) / 32767.0
                        * UV_RANGE
                        * tile
                };
                let real = Vec3::from(m.positions[a]).distance(Vec3::from(m.positions[b]));
                out.push(d(0).hypot(d(1)) / real);
            }
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    /// A tube of radius 1 cm bent along a quarter circle of radius 10 cm.
    fn bent_tube() -> MeshData {
        let (rings, seg) = (40u32, 24u32);
        let mut m = MeshData::default();
        for i in 0..=rings {
            let r = atlante_core::glam::Mat3::from_rotation_z(
                i as f32 / rings as f32 * std::f32::consts::FRAC_PI_2,
            );
            for j in 0..seg {
                let a = j as f32 / seg as f32 * std::f32::consts::TAU;
                let n = Vec3::new(a.cos(), 0.0, a.sin());
                m.positions
                    .push((r * (Vec3::X * 0.1 + n * 0.01)).to_array());
                m.normals.push((r * n).to_array());
            }
        }
        for i in 0..rings {
            for j in 0..seg {
                let (a, b) = (i * seg + j, i * seg + (j + 1) % seg);
                m.indices.extend([a, a + seg, b, b, a + seg, b + seg]);
            }
        }
        m
    }

    #[test]
    fn bent_tube_keeps_scale_and_direction() {
        let m = bent_tube();
        let s = surface(
            &m,
            Tissue::Muscle,
            Layout::Along,
            &Ends::default(),
            &HashMap::new(),
        );
        assert_eq!(s.len(), m.positions.len());
        let mut r = stretch(&m, &s, Tissue::Muscle.tile());
        r.sort_by(f32::total_cmp);
        assert!(r.len() > 1000);
        let q = |f: f32| r[(f * (r.len() - 1) as f32) as usize];
        assert!(q(0.05) > 0.75 && q(0.95) < 1.25, "{} {}", q(0.05), q(0.95));
        // Going from ring to ring moves v, not u.
        let (mut du, mut dv) = (0.0, 0.0);
        for i in 0..m.positions.len() - 24 {
            for (c, w) in [
                (0, s[i].front.min(s[i + 24].front)),
                (2, 255 - s[i].front.max(s[i + 24].front)),
            ] {
                if w > 0 {
                    du += (s[i].uv[c] as f32 - s[i + 24].uv[c] as f32).abs();
                    dv += (s[i].uv[c + 1] as f32 - s[i + 24].uv[c + 1] as f32).abs();
                }
            }
        }
        assert!(du < 0.12 * dv, "u {du} v {dv}");
    }

    #[test]
    fn female_shares() {
        // Skin: dark in the midline, bare at the borders with the thigh and
        // the abdomen.
        let v = Vec3::new;
        assert!(pigment(v(0.004, 0.785, 0.01)) > 0.95);
        assert!(pigment(v(0.0, 0.790, -0.055)) > 0.95);
        for p in [
            v(0.0176, 0.79, 0.0),
            v(0.02, 0.84, 0.05),
            v(0.0, 0.84, 0.066),
            v(0.0, 0.74, -0.03),
        ] {
            assert_eq!(pigment(p), 0.0, "{p}");
        }
        // Vagina at mid length: front, lumen, side, back.
        let c = Vec3::new(0.0, 0.8354, -0.0094);
        let front = Vec3::new(0.0, 0.330, 0.944);
        assert!(vaginal_coat(c + front * 0.0047, front) > 0.95);
        assert!(vaginal_coat(c + front * 0.0006, -front) < 0.05);
        assert!(vaginal_coat(c - front * 0.0047, -front) > 0.95);
        assert!(vaginal_coat(c + Vec3::X * 0.0145, Vec3::X) > 0.9);
        let m = bent_tube();
        let s = |t| surface(&m, t, Layout::Along, &Ends::default(), &HashMap::new());
        assert_eq!(s(Tissue::Vagina).len(), m.positions.len());
        assert!(s(Tissue::Skin).is_empty());
    }

    #[test]
    fn deterministic_and_secondary_lookup() {
        let m = bent_tube();
        let second = HashMap::from([(key(&m.positions[5]), 200u8)]);
        let f = || surface(&m, Tissue::Muscle, Layout::Along, &Ends::default(), &second);
        let s = f();
        assert_eq!(s, f());
        assert_eq!(s[5].second, 200);
        assert_eq!(s.iter().filter(|s| s.second > 0).count(), 1);
        // Isotropic tissue: nothing to store without a secondary tissue.
        let b = |h: &HashMap<_, _>| surface(&m, Tissue::Bone, Layout::Along, &Ends::default(), h);
        assert!(b(&HashMap::new()).is_empty());
        assert_eq!(b(&second).len(), m.positions.len());
        // A ring needs its coordinates on any tissue (iris).
        let ring = surface(
            &m,
            Tissue::Mucosa,
            Layout::Ring,
            &Ends::default(),
            &HashMap::new(),
        );
        assert!(ring.iter().any(|s| s.uv != [0; 4]));
    }
}

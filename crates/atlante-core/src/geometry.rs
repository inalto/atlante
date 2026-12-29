//! Geometry helpers: axis-aligned boxes, rays, intersection tests used for
//! CPU picking, and conversion from Blender coordinates to app coordinates.
//!
//! App coordinate system (DESIGN.md §4): metres, right-handed, **+Y up,
//! +Z anterior, +X = subject's left**. Blender exports are Z-up with the
//! anterior direction along −Y, so `app = (x, z, −y)`.

use glam::Vec3;

/// Converts a Blender world-space vector (Z up, anterior −Y) to app space.
#[inline]
pub fn blender_to_app(v: [f32; 3]) -> [f32; 3] {
    [v[0], v[2], -v[1]]
}

/// Inverse of [`blender_to_app`].
#[inline]
pub fn app_to_blender(v: [f32; 3]) -> [f32; 3] {
    [v[0], -v[2], v[1]]
}

/// Converts a whole slice of positions or normals in place (a pure rotation,
/// so it is valid for both).
pub fn blender_to_app_in_place(vs: &mut [[f32; 3]]) {
    for v in vs {
        *v = blender_to_app(*v);
    }
}

/// Axis-aligned bounding box. An "empty" box has `min > max` on every axis
/// and grows correctly with [`Aabb::extend`].
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Aabb {
    pub min: Vec3,
    pub max: Vec3,
}

impl Default for Aabb {
    fn default() -> Self {
        Self::EMPTY
    }
}

impl Aabb {
    /// The empty box (identity for [`Aabb::union`]).
    pub const EMPTY: Aabb = Aabb {
        min: Vec3::splat(f32::INFINITY),
        max: Vec3::splat(f32::NEG_INFINITY),
    };

    pub fn new(min: Vec3, max: Vec3) -> Self {
        Self { min, max }
    }

    pub fn from_arrays(min: [f32; 3], max: [f32; 3]) -> Self {
        Self {
            min: Vec3::from(min),
            max: Vec3::from(max),
        }
    }

    /// Bounding box of a point set; [`Aabb::EMPTY`] if the set is empty.
    /// Non-finite coordinates are ignored.
    pub fn from_points<'a>(points: impl IntoIterator<Item = &'a [f32; 3]>) -> Self {
        let mut b = Self::EMPTY;
        for p in points {
            if p.iter().all(|c| c.is_finite()) {
                b.extend(Vec3::from(*p));
            }
        }
        b
    }

    pub fn is_empty(&self) -> bool {
        self.min.x > self.max.x || self.min.y > self.max.y || self.min.z > self.max.z
    }

    pub fn extend(&mut self, p: Vec3) {
        self.min = self.min.min(p);
        self.max = self.max.max(p);
    }

    pub fn union(&self, other: &Aabb) -> Aabb {
        Aabb {
            min: self.min.min(other.min),
            max: self.max.max(other.max),
        }
    }

    pub fn center(&self) -> Vec3 {
        (self.min + self.max) * 0.5
    }

    /// Size along each axis (zero for an empty box).
    pub fn extent(&self) -> Vec3 {
        if self.is_empty() {
            Vec3::ZERO
        } else {
            self.max - self.min
        }
    }

    /// Radius of the bounding sphere centred on [`Aabb::center`].
    pub fn radius(&self) -> f32 {
        self.extent().length() * 0.5
    }

    pub fn contains(&self, p: Vec3) -> bool {
        p.cmpge(self.min).all() && p.cmple(self.max).all()
    }

    pub fn min_array(&self) -> [f32; 3] {
        self.min.to_array()
    }

    pub fn max_array(&self) -> [f32; 3] {
        self.max.to_array()
    }
}

/// A ray `origin + t * dir`, `t >= 0`. `dir` need not be normalised; returned
/// distances are in units of `dir`'s length.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Ray {
    pub origin: Vec3,
    pub dir: Vec3,
}

impl Ray {
    pub fn new(origin: Vec3, dir: Vec3) -> Self {
        Self { origin, dir }
    }

    pub fn at(&self, t: f32) -> Vec3 {
        self.origin + self.dir * t
    }
}

/// Slab test. Returns the entry distance `t >= 0` (0 if the origin is inside),
/// or `None` if the ray misses the box or the box is empty.
pub fn ray_aabb(ray: &Ray, aabb: &Aabb) -> Option<f32> {
    if aabb.is_empty() {
        return None;
    }
    let mut t_min = 0.0f32;
    let mut t_max = f32::INFINITY;
    for axis in 0..3 {
        let o = ray.origin[axis];
        let d = ray.dir[axis];
        let lo = aabb.min[axis];
        let hi = aabb.max[axis];
        if d == 0.0 {
            if o < lo || o > hi {
                return None;
            }
            continue;
        }
        let inv = 1.0 / d;
        let mut t0 = (lo - o) * inv;
        let mut t1 = (hi - o) * inv;
        if t0 > t1 {
            std::mem::swap(&mut t0, &mut t1);
        }
        t_min = t_min.max(t0);
        t_max = t_max.min(t1);
        if t_min > t_max {
            return None;
        }
    }
    t_min.is_finite().then_some(t_min)
}

/// Möller–Trumbore, two-sided. Returns the hit distance `t > 0`.
pub fn ray_triangle(ray: &Ray, a: Vec3, b: Vec3, c: Vec3) -> Option<f32> {
    const EPS: f32 = 1e-12;
    let e1 = b - a;
    let e2 = c - a;
    let p = ray.dir.cross(e2);
    let det = e1.dot(p);
    if det.abs() < EPS {
        return None; // parallel or degenerate triangle
    }
    let inv_det = 1.0 / det;
    let s = ray.origin - a;
    let u = s.dot(p) * inv_det;
    if !(0.0..=1.0).contains(&u) {
        return None;
    }
    let q = s.cross(e1);
    let v = ray.dir.dot(q) * inv_det;
    if v < 0.0 || u + v > 1.0 {
        return None;
    }
    let t = e2.dot(q) * inv_det;
    (t > 1e-7 && t.is_finite()).then_some(t)
}

/// Nearest hit of `ray` against an indexed triangle list. Returns
/// `(t, triangle_index)`. Out-of-range indices are skipped, never panic.
pub fn ray_mesh(ray: &Ray, positions: &[[f32; 3]], indices: &[u32]) -> Option<(f32, usize)> {
    let mut best: Option<(f32, usize)> = None;
    for (tri, idx) in indices.as_chunks::<3>().0.iter().enumerate() {
        let (Some(a), Some(b), Some(c)) = (
            positions.get(idx[0] as usize),
            positions.get(idx[1] as usize),
            positions.get(idx[2] as usize),
        ) else {
            continue;
        };
        if let Some(t) = ray_triangle(ray, Vec3::from(*a), Vec3::from(*b), Vec3::from(*c)) {
            if best.is_none_or(|(bt, _)| t < bt) {
                best = Some((t, tri));
            }
        }
    }
    best
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn blender_conversion_axes() {
        // Blender up (+Z) becomes app up (+Y).
        assert_eq!(blender_to_app([0.0, 0.0, 1.0]), [0.0, 1.0, 0.0]);
        // Blender anterior (−Y) becomes app anterior (+Z).
        assert_eq!(blender_to_app([0.0, -1.0, 0.0]), [0.0, 0.0, 1.0]);
        // X unchanged.
        assert_eq!(blender_to_app([1.0, 0.0, 0.0]), [1.0, 0.0, 0.0]);
        let v = [0.3, -1.2, 2.5];
        assert_eq!(app_to_blender(blender_to_app(v)), v);
        // Proper rotation: handedness preserved.
        let x = Vec3::from(blender_to_app([1.0, 0.0, 0.0]));
        let y = Vec3::from(blender_to_app([0.0, 1.0, 0.0]));
        let z = Vec3::from(blender_to_app([0.0, 0.0, 1.0]));
        assert!((x.cross(y) - z).length() < 1e-6);
    }

    #[test]
    fn aabb_basics() {
        let b = Aabb::from_points(&[[0.0, 1.0, 2.0], [-1.0, 3.0, 0.0], [f32::NAN, 0.0, 0.0]]);
        assert_eq!(b.min, Vec3::new(-1.0, 1.0, 0.0));
        assert_eq!(b.max, Vec3::new(0.0, 3.0, 2.0));
        assert!(b.contains(Vec3::new(-0.5, 2.0, 1.0)));
        assert!(!b.contains(Vec3::new(1.0, 2.0, 1.0)));
        assert!(Aabb::EMPTY.is_empty());
        assert_eq!(Aabb::EMPTY.extent(), Vec3::ZERO);
        assert_eq!(Aabb::EMPTY.union(&b), b);
    }

    #[test]
    fn ray_aabb_hits_and_misses() {
        let b = Aabb::new(Vec3::splat(-1.0), Vec3::splat(1.0));
        let r = Ray::new(Vec3::new(0.0, 0.0, -5.0), Vec3::Z);
        assert!((ray_aabb(&r, &b).unwrap() - 4.0).abs() < 1e-6);
        // Inside -> 0.
        let r = Ray::new(Vec3::ZERO, Vec3::X);
        assert_eq!(ray_aabb(&r, &b), Some(0.0));
        // Pointing away.
        let r = Ray::new(Vec3::new(0.0, 0.0, -5.0), -Vec3::Z);
        assert_eq!(ray_aabb(&r, &b), None);
        // Parallel to slab, outside.
        let r = Ray::new(Vec3::new(2.0, 0.0, -5.0), Vec3::Z);
        assert_eq!(ray_aabb(&r, &b), None);
        // Diagonal.
        let r = Ray::new(Vec3::splat(-3.0), Vec3::ONE);
        assert!((ray_aabb(&r, &b).unwrap() - 2.0).abs() < 1e-6);
        // Empty box.
        assert_eq!(ray_aabb(&r, &Aabb::EMPTY), None);
        // Flat (zero-thickness) box still hittable.
        let flat = Aabb::new(Vec3::new(-1.0, -1.0, 0.0), Vec3::new(1.0, 1.0, 0.0));
        let r = Ray::new(Vec3::new(0.0, 0.0, -1.0), Vec3::Z);
        assert!((ray_aabb(&r, &flat).unwrap() - 1.0).abs() < 1e-6);
    }

    #[test]
    fn ray_triangle_cases() {
        let a = Vec3::new(-1.0, -1.0, 0.0);
        let b = Vec3::new(1.0, -1.0, 0.0);
        let c = Vec3::new(0.0, 1.0, 0.0);
        let r = Ray::new(Vec3::new(0.0, 0.0, -2.0), Vec3::Z);
        assert!((ray_triangle(&r, a, b, c).unwrap() - 2.0).abs() < 1e-6);
        // Two-sided.
        let r2 = Ray::new(Vec3::new(0.0, 0.0, 2.0), -Vec3::Z);
        assert!((ray_triangle(&r2, a, b, c).unwrap() - 2.0).abs() < 1e-6);
        // Miss outside.
        let r3 = Ray::new(Vec3::new(2.0, 0.0, -2.0), Vec3::Z);
        assert_eq!(ray_triangle(&r3, a, b, c), None);
        // Behind origin.
        let r4 = Ray::new(Vec3::new(0.0, 0.0, 2.0), Vec3::Z);
        assert_eq!(ray_triangle(&r4, a, b, c), None);
        // Parallel.
        let r5 = Ray::new(Vec3::new(0.0, 0.0, -2.0), Vec3::X);
        assert_eq!(ray_triangle(&r5, a, b, c), None);
        // Degenerate triangle.
        assert_eq!(ray_triangle(&r, a, a, a), None);
        // Non-normalised direction scales t.
        let r6 = Ray::new(Vec3::new(0.0, 0.0, -2.0), Vec3::Z * 2.0);
        assert!((ray_triangle(&r6, a, b, c).unwrap() - 1.0).abs() < 1e-6);
        assert!((r6.at(1.0) - Vec3::ZERO).length() < 1e-6);
    }

    #[test]
    fn ray_mesh_nearest() {
        let positions = [
            [-1.0, -1.0, 0.0],
            [1.0, -1.0, 0.0],
            [0.0, 1.0, 0.0],
            [-1.0, -1.0, 1.0],
            [1.0, -1.0, 1.0],
            [0.0, 1.0, 1.0],
        ];
        let indices = [3, 4, 5, 0, 1, 2, 0, 1, 99];
        let r = Ray::new(Vec3::new(0.0, 0.0, -2.0), Vec3::Z);
        let (t, tri) = ray_mesh(&r, &positions, &indices).unwrap();
        assert_eq!(tri, 1);
        assert!((t - 2.0).abs() < 1e-6);
        let r = Ray::new(Vec3::new(5.0, 0.0, -2.0), Vec3::Z);
        assert_eq!(ray_mesh(&r, &positions, &indices), None);
    }
}

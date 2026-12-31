//! Turntable orbit camera with animated framing (DESIGN.md §8).
//!
//! Conventions: app space is metres, +Y up, +Z anterior, +X subject's left.
//! `yaw = 0, pitch = 0` looks at the subject from the front (eye on +Z).
//! Screen coordinates are physical pixels of the render target, origin at
//! the top-left corner, +Y down.

use atlante_core::glam::{Mat4, Vec2, Vec3, Vec4};
use atlante_core::{Aabb, Ray};
use std::f32::consts::{FRAC_PI_2, PI, TAU};

/// Maximum |pitch| (±89°).
pub const MAX_PITCH: f32 = 89.0 * PI / 180.0;
/// Duration of animated camera transitions.
pub const ANIM_SECONDS: f32 = 0.45;
/// Share of the free viewport (per axis) a framed box may cover.
pub const FRAME_FILL: f32 = 0.9;

/// Rectangle of the render target the 3D scene is drawn into (pixels,
/// top-left origin).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Viewport {
    pub x: f32,
    pub y: f32,
    pub width: f32,
    pub height: f32,
}

impl Viewport {
    pub fn new(x: f32, y: f32, width: f32, height: f32) -> Self {
        Self {
            x,
            y,
            width,
            height,
        }
    }

    /// The whole target.
    pub fn full(width: u32, height: u32) -> Self {
        Self::new(0.0, 0.0, width as f32, height as f32)
    }

    pub fn aspect(&self) -> f32 {
        self.width.max(1.0) / self.height.max(1.0)
    }

    /// Pixel → normalised device coordinates (x right, y up, both in −1..1).
    pub fn to_ndc(&self, px: f32, py: f32) -> Vec2 {
        Vec2::new(
            (px - self.x) / self.width.max(1.0) * 2.0 - 1.0,
            1.0 - (py - self.y) / self.height.max(1.0) * 2.0,
        )
    }

    /// NDC → pixel.
    pub fn from_ndc(&self, ndc: Vec2) -> Vec2 {
        Vec2::new(
            self.x + (ndc.x + 1.0) * 0.5 * self.width,
            self.y + (1.0 - ndc.y) * 0.5 * self.height,
        )
    }

    pub fn contains(&self, px: f32, py: f32) -> bool {
        px >= self.x && py >= self.y && px < self.x + self.width && py < self.y + self.height
    }
}

/// Pixels of the viewport covered by UI panels on each side (used to frame
/// a structure inside the part of the viewport that is still visible).
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Insets {
    pub left: f32,
    pub right: f32,
    pub top: f32,
    pub bottom: f32,
}

impl Insets {
    pub const ZERO: Insets = Insets {
        left: 0.0,
        right: 0.0,
        top: 0.0,
        bottom: 0.0,
    };

    /// The free rectangle of `vp` once the insets are removed (never smaller
    /// than 1×1 pixel).
    pub fn free_rect(&self, vp: &Viewport) -> Viewport {
        let w = (vp.width - self.left.max(0.0) - self.right.max(0.0)).max(1.0);
        let h = (vp.height - self.top.max(0.0) - self.bottom.max(0.0)).max(1.0);
        Viewport::new(vp.x + self.left.max(0.0), vp.y + self.top.max(0.0), w, h)
    }
}

/// Preset view directions.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ViewPreset {
    /// Anterior view (eye on +Z).
    Front,
    /// Posterior view (eye on −Z).
    Back,
    /// The subject's left side (eye on +X).
    Left,
    /// The subject's right side (eye on −X).
    Right,
    /// From above (pitch +89°).
    Top,
}

impl ViewPreset {
    /// `(yaw, pitch)` in radians.
    pub fn angles(self) -> (f32, f32) {
        match self {
            ViewPreset::Front => (0.0, 0.0),
            ViewPreset::Back => (PI, 0.0),
            ViewPreset::Left => (FRAC_PI_2, 0.0),
            ViewPreset::Right => (-FRAC_PI_2, 0.0),
            ViewPreset::Top => (0.0, MAX_PITCH),
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct Pose {
    yaw: f32,
    pitch: f32,
    distance: f32,
    target: Vec3,
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct Anim {
    from: Pose,
    to: Pose,
    elapsed: f32,
}

/// Cubic ease-in-out on `0..=1`.
pub fn ease_in_out_cubic(t: f32) -> f32 {
    let t = t.clamp(0.0, 1.0);
    if t < 0.5 {
        4.0 * t * t * t
    } else {
        1.0 - (-2.0 * t + 2.0).powi(3) * 0.5
    }
}

fn wrap_angle(a: f32) -> f32 {
    let mut a = (a + PI).rem_euclid(TAU) - PI;
    if a <= -PI {
        a += TAU;
    }
    a
}

/// Turntable orbit camera.
#[derive(Debug, Clone, PartialEq)]
pub struct OrbitCamera {
    /// Rotation around +Y, radians (0 = front view).
    pub yaw: f32,
    /// Elevation, radians, clamped to ±[`MAX_PITCH`].
    pub pitch: f32,
    /// Eye–target distance (metres).
    pub distance: f32,
    /// Orbit centre.
    pub target: Vec3,
    /// Vertical field of view, radians.
    pub fov_y: f32,
    /// Distance limits applied by zoom.
    pub min_distance: f32,
    pub max_distance: f32,
    anim: Option<Anim>,
}

impl Default for OrbitCamera {
    fn default() -> Self {
        Self {
            yaw: 0.0,
            pitch: 0.0,
            distance: 3.0,
            target: Vec3::new(0.0, 1.0, 0.0),
            fov_y: 30f32.to_radians(),
            min_distance: 0.02,
            max_distance: 50.0,
            anim: None,
        }
    }
}

impl OrbitCamera {
    pub fn new(target: Vec3, distance: f32) -> Self {
        Self {
            target,
            distance,
            ..Default::default()
        }
    }

    /// Unit vector from the target towards the eye.
    pub fn back_dir(&self) -> Vec3 {
        let (sy, cy) = self.yaw.sin_cos();
        let (sp, cp) = self.pitch.sin_cos();
        Vec3::new(sy * cp, sp, cy * cp)
    }

    pub fn eye(&self) -> Vec3 {
        self.target + self.back_dir() * self.distance
    }

    /// Unit viewing direction (eye → target).
    pub fn forward(&self) -> Vec3 {
        -self.back_dir()
    }

    /// Camera right and up unit vectors.
    pub fn basis(&self) -> (Vec3, Vec3) {
        let f = self.forward();
        // Turntable: right never tilts, so it is well defined even at ±89°.
        let (sy, cy) = self.yaw.sin_cos();
        let right = Vec3::new(cy, 0.0, -sy);
        let up = right.cross(f).normalize();
        (right, up)
    }

    pub fn view(&self) -> Mat4 {
        let (_, up) = self.basis();
        atlante_core::glam::camera::rh::view::look_at_mat4(self.eye(), self.target, up)
    }

    /// Near plane distance (infinite far plane, reverse Z).
    pub fn near(&self) -> f32 {
        (self.distance * 0.01).clamp(0.0005, 0.05)
    }

    /// Reverse-Z infinite perspective projection (WebGPU depth range 0..1;
    /// depth 1 at the near plane, 0 at infinity).
    pub fn projection(&self, vp: &Viewport) -> Mat4 {
        atlante_core::glam::camera::rh::proj::directx::perspective_infinite_reverse(
            self.fov_y,
            vp.aspect(),
            self.near(),
        )
    }

    pub fn view_proj(&self, vp: &Viewport) -> Mat4 {
        self.projection(vp) * self.view()
    }

    /// Projects a world point to pixel coordinates. Returns `None` when the
    /// point is behind the camera.
    pub fn project(&self, vp: &Viewport, p: Vec3) -> Option<Vec2> {
        let c = self.view_proj(vp) * Vec4::new(p.x, p.y, p.z, 1.0);
        if c.w <= 1e-9 {
            return None;
        }
        Some(vp.from_ndc(Vec2::new(c.x / c.w, c.y / c.w)))
    }

    /// World-space ray through the pixel `(px, py)`; `dir` is normalised.
    pub fn ray(&self, vp: &Viewport, px: f32, py: f32) -> Ray {
        let ndc = vp.to_ndc(px, py);
        let (right, up) = self.basis();
        let t = (self.fov_y * 0.5).tan();
        let dir =
            (self.forward() + right * (ndc.x * t * vp.aspect()) + up * (ndc.y * t)).normalize();
        Ray::new(self.eye(), dir)
    }

    /// World units per pixel at the target distance, for a viewport of
    /// height `h` pixels.
    pub fn world_per_pixel(&self, h: f32) -> f32 {
        2.0 * self.distance * (self.fov_y * 0.5).tan() / h.max(1.0)
    }

    // ------------------------------------------------------------ interaction

    /// Orbits by a pixel delta (drag). Cancels any running animation.
    pub fn orbit(&mut self, dx_px: f32, dy_px: f32) {
        const RAD_PER_PX: f32 = 0.008;
        self.anim = None;
        self.yaw = wrap_angle(self.yaw - dx_px * RAD_PER_PX);
        self.pitch = (self.pitch + dy_px * RAD_PER_PX).clamp(-MAX_PITCH, MAX_PITCH);
    }

    /// Pans in the view plane so the content follows the pointer.
    pub fn pan(&mut self, dx_px: f32, dy_px: f32, vp: &Viewport) {
        self.anim = None;
        let s = self.world_per_pixel(vp.height);
        let (right, up) = self.basis();
        self.target += (-right * dx_px + up * dy_px) * s;
    }

    /// Zooms by `factor` (< 1 = closer) keeping the point under the pixel
    /// `(px, py)` fixed on screen (point taken on the plane through the
    /// target, perpendicular to the view direction).
    pub fn zoom_at(&mut self, factor: f32, px: f32, py: f32, vp: &Viewport) {
        self.anim = None;
        if !(factor.is_finite() && factor > 0.0) {
            return;
        }
        let new_d = (self.distance * factor).clamp(self.min_distance, self.max_distance);
        let f = new_d / self.distance;
        let ray = self.ray(vp, px, py);
        let denom = ray.dir.dot(self.forward());
        if denom > 1e-6 {
            let p = ray.at(self.distance / denom);
            self.target = p + (self.target - p) * f;
        }
        self.distance = new_d;
    }

    // ------------------------------------------------------------- animation

    fn pose(&self) -> Pose {
        Pose {
            yaw: self.yaw,
            pitch: self.pitch,
            distance: self.distance,
            target: self.target,
        }
    }

    fn set_pose(&mut self, p: Pose) {
        self.yaw = wrap_angle(p.yaw);
        self.pitch = p.pitch.clamp(-MAX_PITCH, MAX_PITCH);
        self.distance = p.distance;
        self.target = p.target;
    }

    fn animate_to(&mut self, to: Pose) {
        let from = self.pose();
        let mut to = to;
        // Shortest way round for yaw.
        to.yaw = from.yaw + wrap_angle(to.yaw - from.yaw);
        self.anim = Some(Anim {
            from,
            to,
            elapsed: 0.0,
        });
    }

    /// Whether an animated transition is running.
    pub fn is_animating(&self) -> bool {
        self.anim.is_some()
    }

    /// The camera as it will be once the running transition (if any) ends:
    /// what a decision taken now about "what will be on screen" must use.
    pub fn settled(&self) -> OrbitCamera {
        let mut c = self.clone();
        c.finish_animation();
        c
    }

    /// Jumps to the end of a running transition.
    pub fn finish_animation(&mut self) {
        if let Some(a) = self.anim.take() {
            self.set_pose(a.to);
        }
    }

    /// Advances the transition by `dt` seconds. Returns `true` while still
    /// animating (the caller should request another frame).
    pub fn tick(&mut self, dt: f32) -> bool {
        let Some(mut a) = self.anim else {
            return false;
        };
        a.elapsed += dt.max(0.0);
        let t = ease_in_out_cubic(a.elapsed / ANIM_SECONDS);
        // Interpolate distance geometrically so zooming feels uniform.
        let d = a.from.distance * (a.to.distance / a.from.distance).powf(t);
        let p = Pose {
            yaw: a.from.yaw + (a.to.yaw - a.from.yaw) * t,
            pitch: a.from.pitch + (a.to.pitch - a.from.pitch) * t,
            distance: if d.is_finite() { d } else { a.to.distance },
            target: a.from.target.lerp(a.to.target, t),
        };
        self.set_pose(p);
        if a.elapsed >= ANIM_SECONDS {
            self.set_pose(a.to);
            self.anim = None;
            false
        } else {
            self.anim = Some(a);
            true
        }
    }

    /// Pose that frames `aabb` inside the free part of `vp` (insets
    /// removed), at the given yaw/pitch: the box centre lands on the centre
    /// of the free rectangle and the projection of all eight corners fits in
    /// [`FRAME_FILL`] of it. Fitting the box rather than its bounding sphere
    /// matters for long shapes (a standing body in a portrait viewport).
    fn framing_pose(
        &self,
        aabb: &Aabb,
        vp: &Viewport,
        insets: &Insets,
        yaw: f32,
        pitch: f32,
    ) -> Pose {
        let center = if aabb.is_empty() {
            self.target
        } else {
            aabb.center()
        };
        let half = if aabb.is_empty() {
            Vec3::splat(0.005)
        } else {
            (aabb.extent() * 0.5).max(Vec3::splat(0.0025))
        };
        let free = insets.free_rect(vp);
        let mut probe = self.clone();
        probe.yaw = yaw;
        probe.pitch = pitch;
        let (right, up) = probe.basis();
        let back = probe.back_dir();
        // Pixels → tangent units at unit depth (vp.height spans 2·tan_half).
        let tan_half = (self.fov_y * 0.5).tan();
        let k = 2.0 * tan_half / vp.height.max(1.0);
        let tx = (free.width * 0.5 * k * FRAME_FILL).max(1e-5);
        let ty = (free.height * 0.5 * k * FRAME_FILL).max(1e-5);
        let vc = Vec2::new(vp.x + vp.width * 0.5, vp.y + vp.height * 0.5);
        let fc = Vec2::new(free.x + free.width * 0.5, free.y + free.height * 0.5);
        // Free-rect centre offset from the optical axis (x right, y down).
        let o = (fc - vc) * k;
        // The target is moved by (-right·o.x + up·o.y)·d so that the box
        // centre appears at `fc`. A corner at camera offsets (x, y, z) (z
        // towards the eye) then lies inside the free rect iff
        // d ≥ z + |x + o.x·z| / tx and d ≥ z + |y − o.y·z| / ty.
        let mut distance: f32 = 0.0;
        for i in 0..8 {
            let sgn = |b: usize| if i & b != 0 { 1.0 } else { -1.0 };
            let p = Vec3::new(sgn(1) * half.x, sgn(2) * half.y, sgn(4) * half.z);
            let (x, y, z) = (p.dot(right), p.dot(up), p.dot(back));
            let need = (z + (x + o.x * z).abs() / tx)
                .max(z + (y - o.y * z).abs() / ty)
                // Keep the whole box in front of the near plane.
                .max(z + half.length() * 0.05);
            distance = distance.max(need);
        }
        let distance = distance.clamp(self.min_distance, self.max_distance);
        let target = center - right * (o.x * distance) + up * (o.y * distance);
        Pose {
            yaw,
            pitch,
            distance,
            target,
        }
    }

    /// Starts a 450 ms transition framing `aabb` in the free part of the
    /// viewport (the part not covered by panels, given as `insets`).
    pub fn focus_on(&mut self, aabb: &Aabb, vp: &Viewport, insets: &Insets) {
        let (yaw, pitch) = self
            .anim
            .map_or((self.yaw, self.pitch), |a| (a.to.yaw, a.to.pitch));
        let to = self.framing_pose(aabb, vp, insets, yaw, pitch);
        self.animate_to(to);
    }

    /// Like [`OrbitCamera::focus_on`], from the direction `(yaw, pitch)`
    /// (shortest way round).
    pub fn focus_on_from(
        &mut self,
        aabb: &Aabb,
        vp: &Viewport,
        insets: &Insets,
        yaw: f32,
        pitch: f32,
    ) {
        let to = self.framing_pose(aabb, vp, insets, yaw, pitch);
        self.animate_to(to);
    }

    /// Same as [`OrbitCamera::focus_on`] without animation.
    pub fn frame_now(&mut self, aabb: &Aabb, vp: &Viewport, insets: &Insets) {
        self.anim = None;
        let p = self.framing_pose(aabb, vp, insets, self.yaw, self.pitch);
        self.set_pose(p);
    }

    /// Animates to a preset direction, re-framing `aabb` (e.g. the scene).
    pub fn set_preset(&mut self, preset: ViewPreset, aabb: &Aabb, vp: &Viewport, insets: &Insets) {
        let (yaw, pitch) = preset.angles();
        let to = self.framing_pose(aabb, vp, insets, yaw, pitch);
        self.animate_to(to);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn approx(a: Vec3, b: Vec3, eps: f32) -> bool {
        (a - b).length() < eps
    }

    #[test]
    fn front_view_conventions() {
        let c = OrbitCamera::new(Vec3::new(0.0, 1.0, 0.0), 2.0);
        assert!(approx(c.eye(), Vec3::new(0.0, 1.0, 2.0), 1e-6));
        let (r, u) = c.basis();
        // Looking at the subject's front, the subject's left (+X) is on screen right.
        assert!(approx(r, Vec3::X, 1e-6));
        assert!(approx(u, Vec3::Y, 1e-6));
        let vp = Viewport::full(800, 600);
        let p = c.project(&vp, Vec3::new(0.1, 1.0, 0.0)).unwrap();
        assert!(p.x > 400.0 && (p.y - 300.0).abs() < 1e-3);
        let p = c.project(&vp, Vec3::new(0.0, 1.2, 0.0)).unwrap();
        assert!(p.y < 300.0);
        // Left preset: eye on +X.
        let mut l = c.clone();
        (l.yaw, l.pitch) = ViewPreset::Left.angles();
        assert!(l.eye().x > 1.9);
    }

    #[test]
    fn depth_is_reverse_z() {
        let c = OrbitCamera::new(Vec3::ZERO, 2.0);
        let vp = Viewport::full(100, 100);
        let m = c.view_proj(&vp);
        let near = m * Vec4::new(0.0, 0.0, 2.0 - c.near(), 1.0);
        let mid = m * Vec4::new(0.0, 0.0, 0.0, 1.0);
        let far = m * Vec4::new(0.0, 0.0, -100.0, 1.0);
        assert!((near.z / near.w - 1.0).abs() < 1e-4);
        assert!(mid.z / mid.w < 1.0 && mid.z / mid.w > far.z / far.w && far.z / far.w > 0.0);
    }

    #[test]
    fn project_unproject_round_trip() {
        let mut c = OrbitCamera::new(Vec3::new(0.1, 0.9, -0.05), 1.7);
        c.yaw = 0.7;
        c.pitch = -0.4;
        let vp = Viewport::new(120.0, 40.0, 900.0, 500.0);
        for p in [
            Vec3::new(0.0, 1.0, 0.0),
            Vec3::new(0.3, 0.5, 0.2),
            Vec3::new(-0.4, 1.3, -0.3),
        ] {
            let s = c.project(&vp, p).unwrap();
            let ray = c.ray(&vp, s.x, s.y);
            // Distance of p from the ray must be ~0.
            let v = p - ray.origin;
            let along = v.dot(ray.dir);
            assert!(along > 0.0);
            let d = (v - ray.dir * along).length();
            assert!(d < 1e-4, "point {p:?} off ray by {d}");
            // And the ray point projects back to the same pixel.
            let s2 = c.project(&vp, ray.at(along * 0.5)).unwrap();
            assert!((s - s2).length() < 1e-2);
        }
        // Centre pixel ray goes through the target.
        let r = c.ray(&vp, vp.x + vp.width / 2.0, vp.y + vp.height / 2.0);
        assert!(approx(r.dir, c.forward(), 1e-5));
    }

    fn corners(a: &Aabb) -> Vec<Vec3> {
        (0..8)
            .map(|i| {
                Vec3::new(
                    if i & 1 != 0 { a.max.x } else { a.min.x },
                    if i & 2 != 0 { a.max.y } else { a.min.y },
                    if i & 4 != 0 { a.max.z } else { a.min.z },
                )
            })
            .collect()
    }

    fn box_inside(c: &OrbitCamera, vp: &Viewport, free: &Viewport, a: &Aabb) -> bool {
        corners(a).into_iter().all(|p| {
            let s = c.project(vp, p).unwrap();
            s.x >= free.x - 0.5
                && s.y >= free.y - 0.5
                && s.x <= free.x + free.width + 0.5
                && s.y <= free.y + free.height + 0.5
        })
    }

    #[test]
    fn focus_frames_box_in_free_viewport() {
        let vp = Viewport::new(0.0, 0.0, 1600.0, 900.0);
        let cases = [
            Insets::ZERO,
            Insets {
                left: 280.0,
                right: 380.0,
                top: 0.0,
                bottom: 0.0,
            },
            Insets {
                left: 0.0,
                right: 0.0,
                top: 0.0,
                bottom: 500.0,
            },
            Insets {
                left: 900.0,
                right: 0.0,
                top: 100.0,
                bottom: 0.0,
            },
        ];
        let aabb = Aabb::new(Vec3::new(0.15, 1.1, -0.05), Vec3::new(0.3, 1.45, 0.08));
        for (k, ins) in cases.iter().enumerate() {
            for (yaw, pitch) in [(0.0, 0.0), (1.2, 0.6), (-2.5, -1.0)] {
                let mut c = OrbitCamera::new(Vec3::ZERO, 4.0);
                c.yaw = yaw;
                c.pitch = pitch;
                c.focus_on(&aabb, &vp, ins);
                assert!(c.is_animating());
                let mut frames = 0;
                while c.tick(1.0 / 60.0) {
                    frames += 1;
                    assert!(frames < 100);
                }
                assert!((26..=28).contains(&frames), "frames {frames}");
                let free = ins.free_rect(&vp);
                assert!(box_inside(&c, &vp, &free, &aabb), "case {k} yaw {yaw}");
                // Box centre projects to the centre of the free rect.
                let s = c.project(&vp, aabb.center()).unwrap();
                let fc = Vec2::new(free.x + free.width / 2.0, free.y + free.height / 2.0);
                assert!((s - fc).length() < 1.0, "case {k}: {s:?} vs {fc:?}");
                // And it is not tiny: the projected box nearly touches the
                // free rect on one axis.
                let (mut lo, mut hi) = (Vec2::splat(f32::MAX), Vec2::splat(f32::MIN));
                for p in corners(&aabb) {
                    let q = c.project(&vp, p).unwrap();
                    lo = lo.min(q);
                    hi = hi.max(q);
                }
                let fill = ((hi.x - lo.x) / free.width).max((hi.y - lo.y) / free.height);
                assert!(fill > 0.75, "case {k}: fill {fill}");
            }
        }
    }

    #[test]
    fn tall_box_fills_portrait_viewport() {
        // A standing body (1.8 m × 0.9 m × 0.3 m) in a phone-like viewport.
        let vp = Viewport::new(0.0, 0.0, 400.0, 800.0);
        let aabb = Aabb::new(Vec3::new(-0.45, 0.0, -0.15), Vec3::new(0.45, 1.8, 0.15));
        let mut c = OrbitCamera::default();
        c.frame_now(&aabb, &vp, &Insets::ZERO);
        let free = Insets::ZERO.free_rect(&vp);
        assert!(box_inside(&c, &vp, &free, &aabb));
        let (mut lo, mut hi) = (Vec2::splat(f32::MAX), Vec2::splat(f32::MIN));
        for p in corners(&aabb) {
            let q = c.project(&vp, p).unwrap();
            lo = lo.min(q);
            hi = hi.max(q);
        }
        let fill = ((hi.x - lo.x) / vp.width).max((hi.y - lo.y) / vp.height);
        assert!(fill > 0.85, "fill {fill}");
    }

    #[test]
    fn orbit_clamps_and_zoom_keeps_point() {
        let mut c = OrbitCamera::new(Vec3::new(0.0, 1.0, 0.0), 2.0);
        c.orbit(0.0, 100000.0);
        assert!((c.pitch - MAX_PITCH).abs() < 1e-6);
        c.orbit(0.0, -100000.0);
        assert!((c.pitch + MAX_PITCH).abs() < 1e-6);
        c.pitch = 0.3;
        let vp = Viewport::new(0.0, 0.0, 1000.0, 700.0);
        let (px, py) = (730.0, 210.0);
        let r = c.ray(&vp, px, py);
        let p = r.at(c.distance / r.dir.dot(c.forward()));
        c.zoom_at(0.5, px, py, &vp);
        assert!((c.distance - 1.0).abs() < 1e-5);
        let s = c.project(&vp, p).unwrap();
        assert!((s - Vec2::new(px, py)).length() < 0.05, "{s:?}");
        // Pan moves content with the pointer.
        let before = c.project(&vp, c.target).unwrap();
        let t0 = c.target;
        c.pan(50.0, -20.0, &vp);
        let after = c.project(&vp, t0).unwrap();
        assert!((after - before - Vec2::new(50.0, -20.0)).length() < 0.05);
    }

    #[test]
    fn presets_and_easing() {
        assert_eq!(ease_in_out_cubic(0.0), 0.0);
        assert_eq!(ease_in_out_cubic(1.0), 1.0);
        assert!((ease_in_out_cubic(0.5) - 0.5).abs() < 1e-6);
        let mut c = OrbitCamera::new(Vec3::ZERO, 2.0);
        c.yaw = 3.0;
        let vp = Viewport::full(800, 600);
        let aabb = Aabb::new(Vec3::splat(-0.5), Vec3::splat(0.5));
        c.set_preset(ViewPreset::Back, &aabb, &vp, &Insets::ZERO);
        // Takes the short way from 3.0 to π.
        c.tick(0.2);
        assert!(c.yaw > 3.0 || c.yaw < -3.0);
        assert!(!c.tick(1.0));
        assert!((wrap_angle(c.yaw - PI)).abs() < 1e-5);
        c.set_preset(ViewPreset::Top, &aabb, &vp, &Insets::ZERO);
        let end = c.settled();
        assert!(c.is_animating() && !end.is_animating());
        assert!((end.pitch - MAX_PITCH).abs() < 1e-6);
        c.finish_animation();
        assert_eq!(c, end);
        // Framing from a given direction.
        c.focus_on_from(&aabb, &vp, &Insets::ZERO, PI, 0.2);
        let e = c.settled();
        assert!((wrap_angle(e.yaw - PI)).abs() < 1e-5 && (e.pitch - 0.2).abs() < 1e-6);
        assert!((e.target - aabb.center()).length() < 1e-4);
        assert!((c.pitch - MAX_PITCH).abs() < 1e-6);
        assert!(c.view().is_finite());
    }
}

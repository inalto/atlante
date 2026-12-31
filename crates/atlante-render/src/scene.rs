//! CPU side of the scene: merged geometry, per-object state, the object
//! data texture contents and CPU picking. No GPU types here, so everything
//! is unit-testable without an adapter.

use crate::camera::{OrbitCamera, Viewport};
use atlante_core::geometry::{ray_aabb, ray_triangle};
use atlante_core::glam::Vec3;
use atlante_core::{
    Aabb, AttachmentKind, Content, Pack, Ray, StructureId, SurfaceVertex, System, Tissue,
};
use std::collections::HashMap;
use std::ops::Range;
use std::time::{Duration, Instant};

/// Display state of a structure.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum Visibility {
    /// Drawn opaque.
    #[default]
    Visible,
    /// Drawn translucent (≈12 % alpha + fresnel edge); not pickable by default.
    Ghost,
    /// Not drawn, not pickable.
    Hidden,
}

/// What a render object is.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum ObjectKind {
    /// The structure's own mesh.
    Structure,
    /// Origin attachment patch of its owner muscle.
    Origin,
    /// Insertion attachment patch of its owner muscle.
    Insertion,
}

/// sRGB colour of origin patches (red, darker).
pub const ORIGIN_COLOR: [f32; 3] = [0.80, 0.16, 0.13];
/// sRGB colour of insertion patches (blue, lighter).
pub const INSERTION_COLOR: [f32; 3] = [0.42, 0.70, 1.0];

/// Width of the object data texture in texels (2 texels per object).
pub const TEXTURE_WIDTH: u32 = 512;
/// Texels per object.
pub const TEXELS_PER_OBJECT: u32 = 2;
const OBJECTS_PER_ROW: u32 = TEXTURE_WIDTH / TEXELS_PER_OBJECT;
/// Triangles per picking chunk (each chunk has its own AABB).
const CHUNK_TRIS: u32 = 64;
/// More runs than this and a pass draws the whole index buffer instead
/// (the vertex shader clips the objects that do not belong to the pass).
const MAX_RUNS: usize = 48;

/// Flag bits stored in the alpha channel of texel 0.
pub mod flags {
    pub const STATE_MASK: u8 = 0b11;
    pub const STATE_VISIBLE: u8 = 0;
    pub const STATE_GHOST: u8 = 1;
    pub const STATE_HIDDEN: u8 = 2;
    pub const SELECTED: u8 = 1 << 2;
    pub const HOVERED: u8 = 1 << 3;
    /// Attachment patch: pushed slightly along its normal to avoid z-fighting.
    pub const ATTACHMENT: u8 = 1 << 4;
    /// Transparent medium of the eye: drawn as glass, after the opaque pass.
    pub const CLEAR: u8 = 1 << 5;
    /// Inside a closed eyeball: no light, so that the pupil is black.
    pub const DARK: u8 = 1 << 6;
    /// Skin, nails, hair and lips: drawn a little nearer to the eye, so that thin
    /// deep parts (fasciae) do not show through where they graze the surface.
    pub const SKIN: u8 = 1 << 7;
}

/// Effective per-object parameters, as packed into the data texture.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ObjectState {
    /// sRGB tint, 0..1.
    pub tint: [f32; 3],
    pub visibility: Visibility,
    pub selected: bool,
    pub hovered: bool,
    pub attachment: bool,
    /// See [`flags::CLEAR`].
    pub clear: bool,
    /// See [`flags::DARK`].
    pub dark: bool,
    /// See [`flags::SKIN`].
    pub skin: bool,
    /// Role highlight colour (sRGB), mixed over the tint.
    pub highlight: Option<[f32; 3]>,
}

fn to_u8(v: f32) -> u8 {
    (v.clamp(0.0, 1.0) * 255.0).round() as u8
}

/// Packs an object state into its two RGBA8 texels.
///
/// * texel 0: tint RGB, A = flags ([`flags`]);
/// * texel 1: highlight RGB, A = 255 if a highlight is set, else 0.
pub fn pack_texels(s: &ObjectState) -> [u8; 8] {
    let state = match s.visibility {
        Visibility::Visible => flags::STATE_VISIBLE,
        Visibility::Ghost => flags::STATE_GHOST,
        Visibility::Hidden => flags::STATE_HIDDEN,
    };
    let mut f = state;
    if s.selected {
        f |= flags::SELECTED;
    }
    if s.hovered {
        f |= flags::HOVERED;
    }
    if s.attachment {
        f |= flags::ATTACHMENT;
    }
    if s.clear {
        f |= flags::CLEAR;
    }
    if s.dark {
        f |= flags::DARK;
    }
    if s.skin {
        f |= flags::SKIN;
    }
    let h = s.highlight.unwrap_or([0.0; 3]);
    [
        to_u8(s.tint[0]),
        to_u8(s.tint[1]),
        to_u8(s.tint[2]),
        f,
        to_u8(h[0]),
        to_u8(h[1]),
        to_u8(h[2]),
        if s.highlight.is_some() { 255 } else { 0 },
    ]
}

/// Inverse of [`pack_texels`] (colours quantised to 8 bits).
pub fn unpack_texels(t: &[u8; 8]) -> ObjectState {
    let f = t[3];
    let c = |i: usize| t[i] as f32 / 255.0;
    ObjectState {
        tint: [c(0), c(1), c(2)],
        visibility: match f & flags::STATE_MASK {
            flags::STATE_VISIBLE => Visibility::Visible,
            flags::STATE_GHOST => Visibility::Ghost,
            _ => Visibility::Hidden,
        },
        selected: f & flags::SELECTED != 0,
        hovered: f & flags::HOVERED != 0,
        attachment: f & flags::ATTACHMENT != 0,
        clear: f & flags::CLEAR != 0,
        dark: f & flags::DARK != 0,
        skin: f & flags::SKIN != 0,
        highlight: (t[7] != 0).then(|| [c(4), c(5), c(6)]),
    }
}

/// Texel coordinate of the first texel of object `i`.
pub fn texel_coord(object: u32) -> (u32, u32) {
    (
        (object % OBJECTS_PER_ROW) * TEXELS_PER_OBJECT,
        object / OBJECTS_PER_ROW,
    )
}

fn splitmix(mut x: u64) -> u64 {
    x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
    x = (x ^ (x >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    x = (x ^ (x >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    x ^ (x >> 31)
}

fn rgb_to_hsv([r, g, b]: [f32; 3]) -> [f32; 3] {
    let max = r.max(g).max(b);
    let min = r.min(g).min(b);
    let d = max - min;
    let h = if d <= 0.0 {
        0.0
    } else if max == r {
        ((g - b) / d).rem_euclid(6.0) / 6.0
    } else if max == g {
        ((b - r) / d + 2.0) / 6.0
    } else {
        ((r - g) / d + 4.0) / 6.0
    };
    let s = if max <= 0.0 { 0.0 } else { d / max };
    [h, s, max]
}

fn hsv_to_rgb([h, s, v]: [f32; 3]) -> [f32; 3] {
    let h6 = h.rem_euclid(1.0) * 6.0;
    let c = v * s;
    let x = c * (1.0 - ((h6 % 2.0) - 1.0).abs());
    let (r, g, b) = match h6 as u32 {
        0 => (c, x, 0.0),
        1 => (x, c, 0.0),
        2 => (0.0, c, x),
        3 => (0.0, x, c),
        4 => (x, 0.0, c),
        _ => (c, 0.0, x),
    };
    let m = v - c;
    [r + m, g + m, b + m]
}

/// Base tint of a structure: [`System::tint_f32`] with a subtle
/// deterministic variation (±5 % value, ±1.5 % hue, ±6 % saturation)
/// derived from the id, so adjacent structures can be told apart.
pub fn structure_tint(system: System, id: StructureId) -> [f32; 3] {
    vary(system.tint_f32(), splitmix(id.0 as u64 ^ 0xA71A_57E0), 1.0)
}

/// [`crate::material::natural_color`] with a smaller variation, by name: the
/// two sides of the body match.
fn natural_tint(tissue: Tissue, system: System, key: &str) -> [f32; 3] {
    let h = key
        .bytes()
        .fold(0xA71A_57E0u64, |h, b| splitmix(h ^ b as u64));
    // Organs made of several meshes (gyri, lobes, segments, skin regions)
    // must not look like patchwork.
    let amount = match tissue {
        Tissue::Muscle | Tissue::Bone | Tissue::Vessel | Tissue::Nerve | Tissue::Tendon => 0.6,
        _ => 0.15,
    };
    vary(
        crate::material::natural_color(tissue, system, key),
        h,
        amount,
    )
}

fn vary(color: [f32; 3], h: u64, amount: f32) -> [f32; 3] {
    let u = |shift: u32| (((h >> shift) & 0xFFFF) as f32 / 65535.0 * 2.0 - 1.0) * amount;
    let [hh, s, v] = rgb_to_hsv(color);
    let out = hsv_to_rgb([
        hh + 0.015 * u(0),
        (s * (1.0 + 0.06 * u(16))).clamp(0.0, 1.0),
        (v * (1.0 + 0.05 * u(32))).clamp(0.0, 1.0),
    ]);
    out.map(|c| c.clamp(0.0, 1.0))
}

/// Vessels that run in the grooves of the heart, but for the small branches
/// that leave them to cross the bare muscle.
const CORONARY: [&str; 10] = [
    "coronary artery",
    "coronary sinus",
    "anterior interventricular artery",
    "inferior interventricular artery",
    "posterior interventricular",
    "circumflex artery of heart",
    "circumflex branch of left coronary",
    "great cardiac vein",
    "middle cardiac vein",
    "small cardiac vein",
];

/// One draw object (a structure mesh or an attachment patch).
#[derive(Debug, Clone, PartialEq)]
pub struct ObjectInfo {
    pub owner: StructureId,
    pub kind: ObjectKind,
    /// Range in the scene index buffer (indices are global).
    pub indices: Range<u32>,
    /// Range in the scene vertex arrays.
    pub vertices: Range<u32>,
    pub aabb: Aabb,
    chunks: Range<u32>,
}

#[derive(Debug, Clone, Copy, PartialEq)]
struct Chunk {
    aabb: Aabb,
    /// Triangle range (global triangle indices).
    first_tri: u32,
    tri_count: u32,
}

#[derive(Debug, Clone, PartialEq)]
struct StructState {
    system: System,
    parent: Option<StructureId>,
    base_tint: [f32; 3],
    /// Natural colour, used instead of `base_tint` by the realistic look.
    natural: [f32; 3],
    key: String,
    tint_override: Option<[f32; 3]>,
    highlight: Option<[f32; 3]>,
    visibility: Visibility,
    selected: bool,
    hovered: bool,
    show_attachments: bool,
    object: Option<u32>,
    attachments: Vec<u32>,
    clear: bool,
    skin: bool,
    /// Eyes and lips: natural colours in both looks.
    face: bool,
    /// Sclera and iris that keep the light out of this part of the eye.
    shell: Option<[StructureId; 2]>,
    /// Union of the meshes of this structure and all its descendants.
    group_aabb: Aabb,
}

/// Merged scene geometry plus per-structure display state.
#[derive(Debug, Clone, Default)]
pub struct Scene {
    positions: Vec<[f32; 3]>,
    /// Normals as snorm8 ×4, the GPU vertex format; w = material, +64
    /// when the vertices have no texture coordinates.
    normals: Vec<[i8; 4]>,
    surface: Vec<SurfaceVertex>,
    realistic: bool,
    indices: Vec<u32>,
    objects: Vec<ObjectInfo>,
    chunks: Vec<Chunk>,
    structs: HashMap<StructureId, StructState>,
    selection: Vec<StructureId>,
    hover: Option<StructureId>,
    pick_ghosts: bool,
    texels: Vec<u8>,
    dirty_rows: Option<Range<u32>>,
    geometry_version: u64,
    state_version: u64,
    warnings: Vec<String>,
}

/// Packs a unit normal into snorm8×4.
fn pack_normal(n: [f32; 3], w: i8) -> [i8; 4] {
    let q = |v: f32| (v.clamp(-1.0, 1.0) * 127.0).round() as i8;
    [q(n[0]), q(n[1]), q(n[2]), w]
}

#[derive(Debug, Clone, Copy)]
struct Job {
    mesh: u32,
    owner: StructureId,
    kind: ObjectKind,
}

/// Incremental scene loader: decode a few meshes per frame with
/// [`SceneBuilder::step`] / [`SceneBuilder::step_for`] and show
/// [`SceneBuilder::progress`], or call [`Scene::load`] to do it all at once.
/// Structure meshes come first in the buffers, attachment patches last, so
/// the common "everything visible" case is a single contiguous draw.
#[derive(Debug)]
pub struct SceneBuilder {
    lod: usize,
    jobs: Vec<Job>,
    next: usize,
    scene: Scene,
    triangles_loaded: u64,
}

impl SceneBuilder {
    pub fn new(content: &Content, lod: usize) -> Self {
        let mut scene = Scene::default();
        let mut jobs = Vec::new();
        let mut attach_jobs = Vec::new();
        let shell = |side| {
            let part = |key| {
                content
                    .structures
                    .iter()
                    .find(|s| s.side == side && s.key == key)
            };
            Some([part("sclera")?.id, part("iris")?.id])
        };
        for s in &content.structures {
            let organ = s.system == System::Organi;
            scene.structs.insert(
                s.id,
                StructState {
                    system: s.system,
                    parent: s.parent,
                    base_tint: structure_tint(s.system, s.id),
                    natural: [0.0; 3],
                    key: s.key.clone(),
                    tint_override: None,
                    highlight: None,
                    visibility: Visibility::Visible,
                    selected: false,
                    hovered: false,
                    show_attachments: false,
                    object: None,
                    attachments: Vec::new(),
                    clear: organ && crate::material::is_clear(&s.key),
                    skin: s.system == System::Regioni || crate::material::is_lip(&s.key),
                    face: organ && crate::material::is_face_part(&s.key),
                    shell: (organ && crate::material::is_inside_eye(&s.key))
                        .then(|| shell(s.side))
                        .flatten(),
                    group_aabb: Aabb::EMPTY,
                },
            );
            if let Some(m) = s.mesh {
                jobs.push(Job {
                    mesh: m,
                    owner: s.id,
                    kind: ObjectKind::Structure,
                });
            }
            for a in &s.attachments {
                attach_jobs.push(Job {
                    mesh: a.mesh,
                    owner: s.id,
                    kind: match a.kind {
                        AttachmentKind::Origin => ObjectKind::Origin,
                        AttachmentKind::Insertion => ObjectKind::Insertion,
                    },
                });
            }
        }
        jobs.extend(attach_jobs);
        Self {
            lod,
            jobs,
            next: 0,
            scene,
            triangles_loaded: 0,
        }
    }

    /// Number of meshes to load in total.
    pub fn total(&self) -> usize {
        self.jobs.len()
    }

    /// Meshes processed so far.
    pub fn done_count(&self) -> usize {
        self.next
    }

    /// 0..=1.
    pub fn progress(&self) -> f32 {
        if self.jobs.is_empty() {
            1.0
        } else {
            self.next as f32 / self.jobs.len() as f32
        }
    }

    pub fn is_done(&self) -> bool {
        self.next >= self.jobs.len()
    }

    pub fn triangles_loaded(&self) -> u64 {
        self.triangles_loaded
    }

    /// Loads up to `max_meshes` meshes. Returns `true` when everything is
    /// loaded. Meshes that fail to decode are skipped and reported in
    /// [`Scene::warnings`].
    pub fn step(&mut self, pack: &Pack, max_meshes: usize) -> bool {
        let end = (self.next + max_meshes).min(self.jobs.len());
        while self.next < end {
            let job = self.jobs[self.next];
            self.next += 1;
            self.load_job(pack, job);
        }
        self.is_done()
    }

    /// Loads meshes until `budget` is spent (at least one mesh per call).
    pub fn step_for(&mut self, pack: &Pack, budget: Duration) -> bool {
        let start = Instant::now();
        while !self.is_done() {
            self.step(pack, 1);
            if start.elapsed() >= budget {
                break;
            }
        }
        self.is_done()
    }

    fn load_job(&mut self, pack: &Pack, job: Job) {
        let mesh = match pack.load_mesh_clamped(job.mesh, self.lod) {
            Ok(m) => m,
            Err(e) => {
                self.scene
                    .warnings
                    .push(format!("{} mesh {}: {e}", job.owner, job.mesh));
                return;
            }
        };
        self.triangles_loaded += mesh.triangles() as u64;
        self.scene.add_object(
            job.owner,
            job.kind,
            &mesh.positions,
            &mesh.normals,
            &mesh.indices,
            &mesh.surface,
            pack.mesh_toc()
                .get(job.mesh as usize)
                .and_then(|e| e.tissue()),
        );
    }

    /// Completes loading (synchronously loads what is left) and returns the
    /// scene.
    pub fn finish(mut self, pack: &Pack) -> Scene {
        let n = self.jobs.len();
        self.step(pack, n);
        self.scene.finalize();
        self.scene
    }
}

impl Scene {
    /// Loads every mesh of `content` at `lod` (clamped per mesh).
    pub fn load(pack: &Pack, content: &Content, lod: usize) -> Scene {
        SceneBuilder::new(content, lod).finish(pack)
    }

    /// Builds a scene from in-memory meshes `(owner, kind, positions,
    /// normals, indices)`; `content` provides structures and systems.
    /// Meshes whose owner is not in `content` are skipped.
    pub fn from_meshes(content: &Content, meshes: &[crate::synthetic::PartMesh]) -> Scene {
        let mut b = SceneBuilder::new(content, 0);
        b.jobs.clear();
        let mut scene = b.scene;
        for (owner, kind, p, n, i) in meshes {
            scene.add_object(*owner, *kind, p, n, i, &[], None);
        }
        scene.finalize();
        scene
    }

    #[allow(clippy::too_many_arguments)]
    fn add_object(
        &mut self,
        owner: StructureId,
        kind: ObjectKind,
        positions: &[[f32; 3]],
        normals: &[[f32; 3]],
        indices: &[u32],
        surface: &[SurfaceVertex],
        tissue: Option<Tissue>,
    ) {
        let Some(st) = self.structs.get_mut(&owner) else {
            self.warnings
                .push(format!("{owner}: mesh without structure"));
            return;
        };
        let tissue = tissue.unwrap_or(Tissue::for_system(st.system));
        if kind == ObjectKind::Structure {
            st.natural = natural_tint(tissue, st.system, &st.key);
        }
        let look = crate::material::look(tissue, st.system, &st.key);
        // The iris is not fibrous, but its rays need the angle.
        let has_uv = surface.len() == positions.len()
            && (tissue.is_fibrous() || surface.iter().any(|s| s.uv != [0; 4]));
        let code = look as i8 + if has_uv { 0 } else { 64 };
        let obj = self.objects.len() as u32;
        let base = self.positions.len() as u32;
        let first_index = self.indices.len() as u32;
        self.positions.extend_from_slice(positions);
        self.normals.extend(
            (0..positions.len())
                .map(|i| pack_normal(normals.get(i).copied().unwrap_or([0.0, 0.0, 1.0]), code)),
        );
        self.surface
            .extend((0..positions.len()).map(|i| surface.get(i).copied().unwrap_or_default()));
        let nv = positions.len() as u32;
        self.indices.extend(
            indices
                .as_chunks::<3>()
                .0
                .iter()
                .filter(|t| t.iter().all(|&i| i < nv))
                .flat_map(|t| t.map(|i| i + base)),
        );
        let last_index = self.indices.len() as u32;
        // Picking chunks.
        let first_chunk = self.chunks.len() as u32;
        let first_tri = first_index / 3;
        let tri_end = last_index / 3;
        let mut t = first_tri;
        let mut aabb = Aabb::EMPTY;
        while t < tri_end {
            let n = CHUNK_TRIS.min(tri_end - t);
            let mut cb = Aabb::EMPTY;
            for k in t * 3..(t + n) * 3 {
                cb.extend(Vec3::from(
                    self.positions[self.indices[k as usize] as usize],
                ));
            }
            aabb = aabb.union(&cb);
            self.chunks.push(Chunk {
                aabb: cb,
                first_tri: t,
                tri_count: n,
            });
            t += n;
        }
        self.objects.push(ObjectInfo {
            owner,
            kind,
            indices: first_index..last_index,
            vertices: base..base + nv,
            aabb,
            chunks: first_chunk..self.chunks.len() as u32,
        });
        let st = self.structs.get_mut(&owner).expect("checked above");
        match kind {
            ObjectKind::Structure => {
                if st.object.is_some() {
                    self.warnings.push(format!("{owner}: more than one mesh"));
                }
                st.object = Some(obj);
            }
            _ => st.attachments.push(obj),
        }
    }

    /// The fat of the heart lies along the coronary vessels and over the
    /// right ventricle: its share becomes the secondary tissue of the walls.
    fn grow_heart_fat(&mut self) {
        /// Reach of the fat around a coronary vessel, metres.
        const REACH: f32 = 0.011;
        let mut walls = Vec::new();
        let mut grid: std::collections::HashMap<[i32; 3], Vec<Vec3>> = Default::default();
        let cell = |p: Vec3| (p / REACH).floor().as_ivec3().to_array();
        for o in &self.objects {
            let (Some(s), ObjectKind::Structure) = (self.structs.get(&o.owner), o.kind) else {
                continue;
            };
            let k = s.key.as_str();
            let range = o.vertices.start as usize..o.vertices.end as usize;
            if s.system == System::Organi
                && (k.contains("ventricle") || k.contains("atrium"))
                && !k.contains("papillary")
                && !k.contains("valve")
            {
                walls.push((range, k.contains("right ventricle")));
            } else if (!k.contains("branch") || k.starts_with("circumflex"))
                && CORONARY.iter().any(|w| k.contains(w))
            {
                for p in self.positions[range].iter().step_by(3) {
                    grid.entry(cell((*p).into())).or_default().push((*p).into());
                }
            }
        }
        if grid.is_empty() {
            return;
        }
        for (range, right) in walls {
            for i in range {
                let p = Vec3::from(self.positions[i]);
                let [x, y, z] = cell(p);
                let mut d2 = REACH * REACH;
                for dx in -1..=1 {
                    for dy in -1..=1 {
                        for dz in -1..=1 {
                            for q in grid.get(&[x + dx, y + dy, z + dz]).into_iter().flatten() {
                                d2 = d2.min(p.distance_squared(*q));
                            }
                        }
                    }
                }
                let near = 1.0 - d2.sqrt() / REACH;
                let fat = if right { 0.12 + 0.88 * near } else { near };
                self.surface[i].second = (fat * 255.0) as u8;
            }
        }
    }

    fn finalize(&mut self) {
        self.grow_heart_fat();
        // Group AABBs: every mesh contributes to itself and its ancestors.
        let own: Vec<(StructureId, Aabb)> = self
            .structs
            .iter()
            .filter_map(|(id, s)| s.object.map(|o| (*id, self.objects[o as usize].aabb)))
            .collect();
        for (id, aabb) in own {
            let mut cur = Some(id);
            let mut guard = 0;
            while let Some(c) = cur {
                let Some(s) = self.structs.get_mut(&c) else {
                    break;
                };
                s.group_aabb = s.group_aabb.union(&aabb);
                cur = s.parent;
                guard += 1;
                if guard > 256 {
                    break;
                }
            }
        }
        let rows = (self.objects.len() as u32).div_ceil(OBJECTS_PER_ROW).max(1);
        self.texels = vec![0; (rows * TEXTURE_WIDTH * 4) as usize];
        for o in 0..self.objects.len() as u32 {
            self.write_object_texels(o);
        }
        self.dirty_rows = Some(0..rows);
        self.geometry_version += 1;
        self.state_version += 1;
    }

    // ------------------------------------------------------------- geometry

    pub fn positions(&self) -> &[[f32; 3]] {
        &self.positions
    }

    pub fn packed_normals(&self) -> &[[i8; 4]] {
        &self.normals
    }

    pub fn surface(&self) -> &[SurfaceVertex] {
        &self.surface
    }

    /// Natural tissue colours instead of the flat system tints.
    pub fn set_realistic(&mut self, on: bool) {
        if self.realistic != on {
            self.realistic = on;
            for o in 0..self.objects.len() as u32 {
                self.write_object_texels(o);
            }
            if !self.texels.is_empty() {
                self.dirty_rows = Some(0..self.texture_rows());
            }
        }
    }

    pub fn realistic(&self) -> bool {
        self.realistic
    }

    pub fn indices(&self) -> &[u32] {
        &self.indices
    }

    pub fn objects(&self) -> &[ObjectInfo] {
        &self.objects
    }

    pub fn triangle_count(&self) -> usize {
        self.indices.len() / 3
    }

    /// Decode problems met while loading (meshes skipped).
    pub fn warnings(&self) -> &[String] {
        &self.warnings
    }

    /// Increases whenever the geometry changes (used by the renderer).
    pub fn geometry_version(&self) -> u64 {
        self.geometry_version
    }

    /// Increases whenever any object state changes.
    pub fn state_version(&self) -> u64 {
        self.state_version
    }

    /// Bounding box of all structure meshes (attachment patches excluded).
    pub fn scene_aabb(&self) -> Aabb {
        self.objects
            .iter()
            .filter(|o| o.kind == ObjectKind::Structure)
            .fold(Aabb::EMPTY, |a, o| a.union(&o.aabb))
    }

    /// Bounding box of the structures that are currently visible or ghosted.
    pub fn visible_aabb(&self) -> Aabb {
        self.objects
            .iter()
            .enumerate()
            .filter(|(i, _)| self.object_state(*i as u32).visibility != Visibility::Hidden)
            .fold(Aabb::EMPTY, |a, (_, o)| a.union(&o.aabb))
    }

    /// AABB of the structure's own mesh, or of all its descendants' meshes
    /// if it has none (e.g. a group). `None` if nothing has geometry.
    pub fn structure_aabb(&self, id: StructureId) -> Option<Aabb> {
        let s = self.structs.get(&id)?;
        let a = match s.object {
            Some(o) => self.objects[o as usize].aabb,
            None => s.group_aabb,
        };
        (!a.is_empty()).then_some(a)
    }

    /// Union of the structure's attachment patches (whether shown or not).
    pub fn attachments_aabb(&self, id: StructureId) -> Option<Aabb> {
        let s = self.structs.get(&id)?;
        let a = s
            .attachments
            .iter()
            .fold(Aabb::EMPTY, |a, &o| a.union(&self.objects[o as usize].aabb));
        (!a.is_empty()).then_some(a)
    }

    /// Whether the structure has its own mesh in the scene.
    pub fn has_mesh(&self, id: StructureId) -> bool {
        self.structs.get(&id).is_some_and(|s| s.object.is_some())
    }

    // ---------------------------------------------------------------- state

    fn touch(&mut self, id: StructureId) {
        let Some(s) = self.structs.get(&id) else {
            return;
        };
        let objs: Vec<u32> = s
            .object
            .into_iter()
            .chain(s.attachments.iter().copied())
            .collect();
        for o in objs {
            self.write_object_texels(o);
        }
        self.state_version += 1;
    }

    fn write_object_texels(&mut self, o: u32) {
        let st = self.object_state(o);
        let (x, y) = texel_coord(o);
        let at = ((y * TEXTURE_WIDTH + x) * 4) as usize;
        if let Some(dst) = self.texels.get_mut(at..at + 8) {
            dst.copy_from_slice(&pack_texels(&st));
        }
        self.dirty_rows = Some(match self.dirty_rows.take() {
            Some(r) => r.start.min(y)..r.end.max(y + 1),
            None => y..y + 1,
        });
    }

    /// Effective state of render object `o`.
    pub fn object_state(&self, o: u32) -> ObjectState {
        let obj = &self.objects[o as usize];
        let s = &self.structs[&obj.owner];
        match obj.kind {
            ObjectKind::Structure => ObjectState {
                tint: s.tint_override.unwrap_or(if self.realistic || s.face {
                    s.natural
                } else {
                    s.base_tint
                }),
                visibility: s.visibility,
                selected: s.selected,
                hovered: s.hovered,
                attachment: false,
                clear: s.clear,
                dark: s
                    .shell
                    .is_some_and(|c| c.iter().all(|&i| self.visibility(i) == Visibility::Visible)),
                skin: s.skin,
                highlight: s.highlight,
            },
            kind => ObjectState {
                tint: if kind == ObjectKind::Origin {
                    ORIGIN_COLOR
                } else {
                    INSERTION_COLOR
                },
                // Patches follow their own switch, not the owner's visibility:
                // hiding the muscle to see its footprint on the bone is the
                // main use.
                visibility: if s.show_attachments {
                    Visibility::Visible
                } else {
                    Visibility::Hidden
                },
                selected: false,
                hovered: s.hovered,
                attachment: true,
                clear: false,
                dark: false,
                skin: false,
                highlight: None,
            },
        }
    }

    pub fn set_visibility(&mut self, id: StructureId, v: Visibility) {
        if let Some(s) = self.structs.get_mut(&id) {
            if s.visibility != v {
                s.visibility = v;
                let coat = s.face;
                self.touch(id);
                if coat {
                    // The eye opens or closes: its inside changes light.
                    let inside: Vec<StructureId> = self
                        .structs
                        .iter()
                        .filter(|(_, s)| s.shell.is_some_and(|c| c.contains(&id)))
                        .map(|(i, _)| *i)
                        .collect();
                    for i in inside {
                        self.touch(i);
                    }
                }
            }
        }
    }

    /// Sets every structure to `v`.
    pub fn set_visibility_all(&mut self, v: Visibility) {
        let ids: Vec<StructureId> = self.structs.keys().copied().collect();
        for id in ids {
            self.set_visibility(id, v);
        }
    }

    /// Visibility of a structure (`Hidden` for unknown ids).
    pub fn visibility(&self, id: StructureId) -> Visibility {
        self.structs
            .get(&id)
            .map_or(Visibility::Hidden, |s| s.visibility)
    }

    /// Replaces the system tint (sRGB 0..1), or restores it with `None`.
    pub fn set_tint_override(&mut self, id: StructureId, tint: Option<[f32; 3]>) {
        if let Some(s) = self.structs.get_mut(&id) {
            if s.tint_override != tint {
                s.tint_override = tint;
                self.touch(id);
            }
        }
    }

    /// Kinesiology role highlight colour (sRGB), mixed strongly over the tint.
    pub fn set_highlight(&mut self, id: StructureId, color: Option<[f32; 3]>) {
        if let Some(s) = self.structs.get_mut(&id) {
            if s.highlight != color {
                s.highlight = color;
                self.touch(id);
            }
        }
    }

    /// Removes every highlight.
    pub fn clear_highlights(&mut self) {
        let ids: Vec<StructureId> = self
            .structs
            .iter()
            .filter(|(_, s)| s.highlight.is_some())
            .map(|(id, _)| *id)
            .collect();
        for id in ids {
            self.set_highlight(id, None);
        }
    }

    /// Replaces the selection (outlined with a double rim when visible).
    pub fn set_selection(&mut self, ids: &[StructureId]) {
        let old = std::mem::take(&mut self.selection);
        for id in old {
            if let Some(s) = self.structs.get_mut(&id) {
                s.selected = false;
                self.touch(id);
            }
        }
        for &id in ids {
            if let Some(s) = self.structs.get_mut(&id) {
                if !s.selected {
                    s.selected = true;
                    self.selection.push(id);
                    self.touch(id);
                }
            }
        }
    }

    pub fn selection(&self) -> &[StructureId] {
        &self.selection
    }

    pub fn set_hover(&mut self, id: Option<StructureId>) {
        if self.hover == id {
            return;
        }
        if let Some(old) = self.hover.take() {
            if let Some(s) = self.structs.get_mut(&old) {
                s.hovered = false;
                self.touch(old);
            }
        }
        if let Some(new) = id {
            if let Some(s) = self.structs.get_mut(&new) {
                s.hovered = true;
                self.hover = Some(new);
                self.touch(new);
            }
        }
    }

    pub fn hover(&self) -> Option<StructureId> {
        self.hover
    }

    /// Shows or hides the origin/insertion patches of a structure. Patches
    /// shown stay visible even when the structure itself is ghosted or
    /// hidden (to see where a muscle attaches on the bone).
    pub fn show_attachments(&mut self, id: StructureId, show: bool) {
        if let Some(s) = self.structs.get_mut(&id) {
            if s.show_attachments != show {
                s.show_attachments = show;
                self.touch(id);
            }
        }
    }

    /// Whether the structure has attachment patches.
    pub fn has_attachments(&self, id: StructureId) -> bool {
        self.structs
            .get(&id)
            .is_some_and(|s| !s.attachments.is_empty())
    }

    /// Makes ghosted structures pickable ("select through").
    pub fn set_pick_ghosts(&mut self, on: bool) {
        self.pick_ghosts = on;
    }

    /// The data texture (RGBA8, [`TEXTURE_WIDTH`] wide).
    pub fn texels(&self) -> &[u8] {
        &self.texels
    }

    pub fn texture_rows(&self) -> u32 {
        (self.texels.len() / (TEXTURE_WIDTH as usize * 4)) as u32
    }

    /// Rows of the data texture changed since the last call.
    pub fn take_dirty_rows(&mut self) -> Option<Range<u32>> {
        self.dirty_rows.take()
    }

    /// Coalesced index ranges of objects drawn by a pass (`None` = the
    /// pass has too many runs; draw everything and let the shader clip).
    pub(crate) fn runs(&self, pred: impl Fn(&ObjectState) -> bool) -> Option<Vec<Range<u32>>> {
        let mut runs: Vec<Range<u32>> = Vec::new();
        for (i, o) in self.objects.iter().enumerate() {
            if o.indices.is_empty() || !pred(&self.object_state(i as u32)) {
                continue;
            }
            match runs.last_mut() {
                Some(r) if r.end == o.indices.start => r.end = o.indices.end,
                _ => {
                    if runs.len() >= MAX_RUNS {
                        return None;
                    }
                    runs.push(o.indices.clone());
                }
            }
        }
        Some(runs)
    }

    // -------------------------------------------------------------- picking

    /// Nearest pickable structure under the pixel `(px, py)` of viewport
    /// `vp`, with the hit distance in metres from the eye.
    pub fn pick(
        &self,
        camera: &OrbitCamera,
        vp: &Viewport,
        px: f32,
        py: f32,
    ) -> Option<(StructureId, f32)> {
        if !vp.contains(px, py) {
            return None;
        }
        self.pick_ray(&camera.ray(vp, px, py))
    }

    /// Nearest pickable hit along a ray (distance in units of `ray.dir`).
    /// Hidden objects are skipped, ghosts too unless
    /// [`Scene::set_pick_ghosts`] is on or the ghost is selected (a muscle
    /// turned translucent by "Mostra inserzioni" must stay tappable, or a
    /// tap on it would deselect it); attachment patches report their owner.
    /// The clear media of the eye let the ray through to what is seen behind
    /// them, and are hit only when nothing is.
    pub fn pick_ray(&self, ray: &Ray) -> Option<(StructureId, f32)> {
        self.pick_among(ray, false)
            .or_else(|| self.pick_among(ray, true))
    }

    fn pick_among(&self, ray: &Ray, clear: bool) -> Option<(StructureId, f32)> {
        let mut cands: Vec<(f32, u32)> = Vec::new();
        for (i, o) in self.objects.iter().enumerate() {
            let st = self.object_state(i as u32);
            let pickable = match st.visibility {
                Visibility::Visible => true,
                Visibility::Ghost => self.pick_ghosts || st.selected,
                Visibility::Hidden => false,
            };
            if !pickable || st.clear != clear {
                continue;
            }
            if let Some(t) = ray_aabb(ray, &o.aabb) {
                cands.push((t, i as u32));
            }
        }
        cands.sort_by(|a, b| a.0.total_cmp(&b.0));
        let mut best: Option<(f32, u32)> = None;
        for (t_box, oi) in cands {
            if best.is_some_and(|(bt, _)| t_box > bt) {
                break;
            }
            let o = &self.objects[oi as usize];
            for c in &self.chunks[o.chunks.start as usize..o.chunks.end as usize] {
                match ray_aabb(ray, &c.aabb) {
                    Some(tc) if best.is_none_or(|(bt, _)| tc <= bt) => {}
                    _ => continue,
                }
                for tri in c.first_tri..c.first_tri + c.tri_count {
                    let k = tri as usize * 3;
                    let p = |j: usize| Vec3::from(self.positions[self.indices[k + j] as usize]);
                    if let Some(t) = ray_triangle(ray, p(0), p(1), p(2)) {
                        if best.is_none_or(|(bt, _)| t < bt) {
                            best = Some((t, oi));
                        }
                    }
                }
            }
        }
        best.map(|(t, oi)| (self.objects[oi as usize].owner, t))
    }

    /// Whether object `o` has a triangle hit by `ray` at a distance in
    /// `(0, max_t)` (any hit, not the nearest: cheaper).
    fn object_hit_before(&self, o: u32, ray: &Ray, max_t: f32) -> bool {
        let obj = &self.objects[o as usize];
        if !ray_aabb(ray, &obj.aabb).is_some_and(|t| t < max_t) {
            return false;
        }
        for c in &self.chunks[obj.chunks.start as usize..obj.chunks.end as usize] {
            if !ray_aabb(ray, &c.aabb).is_some_and(|t| t < max_t) {
                continue;
            }
            for tri in c.first_tri..c.first_tri + c.tri_count {
                let k = tri as usize * 3;
                let p = |j: usize| Vec3::from(self.positions[self.indices[k + j] as usize]);
                if ray_triangle(ray, p(0), p(1), p(2)).is_some_and(|t| t < max_t) {
                    return true;
                }
            }
        }
        false
    }

    /// How much of `targets` is hidden behind *opaque* (visible) structures
    /// when seen with `camera`.
    ///
    /// Up to `max_samples` surface points of the targets' meshes (centroids
    /// of evenly spaced triangles) are tested: points outside `region`
    /// (pixels of `vp`, e.g. the part not covered by panels) and points
    /// whose vertex normals face away from the eye are skipped; for every
    /// other point the ray from the eye is tested against every visible
    /// structure mesh that is not a target, and all of them lying in front
    /// of the point are reported (so the whole stack can be ghosted at
    /// once, not one layer per tap). Ghosted, hidden and attachment objects
    /// never occlude.
    ///
    /// Cost with 64 samples on the desktop LOD (1.5 M triangles): 1–4 ms
    /// in release builds (`examples/shot.rs` prints it).
    pub fn occlusion(
        &self,
        camera: &OrbitCamera,
        vp: &Viewport,
        region: &Viewport,
        targets: &[StructureId],
        max_samples: usize,
    ) -> Occlusion {
        self.occlusion_limited(camera, vp, region, targets, max_samples, usize::MAX)
    }

    /// [`Scene::occlusion`] that gives up (and sets [`Occlusion::gave_up`])
    /// as soon as more than `max_occluders` distinct structures are found:
    /// cheap when comparing two points of view.
    pub fn occlusion_limited(
        &self,
        camera: &OrbitCamera,
        vp: &Viewport,
        region: &Viewport,
        targets: &[StructureId],
        max_samples: usize,
        max_occluders: usize,
    ) -> Occlusion {
        let mut out = Occlusion::default();
        let target_objs: Vec<u32> = targets
            .iter()
            .filter_map(|id| self.structs.get(id).and_then(|s| s.object))
            .collect();
        let tris = |o: u32| self.objects[o as usize].indices.len() as u32 / 3;
        let total: u32 = target_objs.iter().map(|&o| tris(o)).sum();
        if total == 0 || max_samples == 0 {
            return out;
        }
        let eye = camera.eye();
        // Candidates: centroids of every n-th triangle (4× the samples
        // wanted), kept when inside the region and facing the eye by their
        // vertex normals (cheaper than a ray against the target itself;
        // a thin sheet such as the diaphragm has two opposite faces).
        let want = (max_samples as u32 * 4).max(1);
        let stride = (total / want).max(1);
        let mut points: Vec<Vec3> = Vec::with_capacity(want as usize);
        let mut k = stride / 2;
        while k < total {
            // Global sample index → (object, triangle).
            let mut rem = k;
            for &o in &target_objs {
                let n = tris(o);
                if rem < n {
                    let first = self.objects[o as usize].indices.start as usize + rem as usize * 3;
                    let vi = |j: usize| self.indices[first + j] as usize;
                    let p = (0..3)
                        .map(|j| Vec3::from(self.positions[vi(j)]))
                        .sum::<Vec3>()
                        / 3.0;
                    let nrm = (0..3)
                        .map(|j| {
                            let q = self.normals[vi(j)];
                            Vec3::new(q[0] as f32, q[1] as f32, q[2] as f32)
                        })
                        .sum::<Vec3>();
                    if nrm.dot(eye - p) > 0.0
                        && camera
                            .project(vp, p)
                            .is_some_and(|s| region.contains(s.x, s.y))
                    {
                        points.push(p);
                    }
                    break;
                }
                rem -= n;
            }
            k += stride;
        }
        if points.is_empty() {
            return out;
        }
        // Evenly thinned to the wanted count.
        if points.len() > max_samples {
            let n = points.len();
            points = (0..max_samples)
                .map(|i| points[i * n / max_samples])
                .collect();
        }
        // Candidate occluders: visible structure meshes (not targets) whose
        // box meets the box spanned by the eye and the sample points.
        let mut span = Aabb::EMPTY;
        span.extend(eye);
        for &p in &points {
            span.extend(p);
        }
        let overlaps =
            |a: &Aabb| (0..3).all(|i| a.min[i] <= span.max[i] && span.min[i] <= a.max[i]);
        let cands: Vec<u32> = (0..self.objects.len() as u32)
            .filter(|&o| {
                let obj = &self.objects[o as usize];
                obj.kind == ObjectKind::Structure
                    && !target_objs.contains(&o)
                    && self.object_state(o).visibility == Visibility::Visible
                    && overlaps(&obj.aabb)
            })
            .collect();
        let mut known: Vec<u32> = Vec::new();
        for p in points {
            let d = p - eye;
            let dist = d.length();
            if dist <= 1e-6 {
                continue;
            }
            let ray = Ray::new(eye, d / dist);
            // Keep clear of the surface the point lies on.
            let max_t = dist - (0.0005 + dist * 1e-4);
            out.samples += 1;
            // Discovery: only objects not yet known to occlude need the
            // (costly, for misses) triangle test; known ones are tested
            // only when the ray found nothing new, to tell whether the
            // point is hidden.
            let mut hidden = false;
            for &o in &cands {
                if !known.contains(&o) && self.object_hit_before(o, &ray, max_t) {
                    hidden = true;
                    known.push(o);
                }
            }
            if !hidden {
                hidden = known
                    .iter()
                    .any(|&o| self.object_hit_before(o, &ray, max_t));
            }
            if hidden {
                out.occluded += 1;
            }
            if known.len() > max_occluders {
                out.gave_up = true;
                break;
            }
        }
        out.occluders = known
            .iter()
            .map(|&o| self.objects[o as usize].owner)
            .collect();
        out.occluders.sort_by_key(|id| id.0);
        out.occluders.dedup();
        out
    }
}

/// Result of [`Scene::occlusion`].
#[derive(Debug, Clone, Default, PartialEq)]
pub struct Occlusion {
    /// Surface points facing the camera inside the region.
    pub samples: u32,
    /// Of which hidden behind at least one opaque structure.
    pub occluded: u32,
    /// Opaque structures in front of at least one of the points (by id).
    pub occluders: Vec<StructureId>,
    /// [`Scene::occlusion_limited`] stopped early (too many occluders).
    pub gave_up: bool,
}

impl Occlusion {
    /// Share of the facing points that are hidden (0 with no samples).
    pub fn hidden_fraction(&self) -> f32 {
        if self.samples == 0 {
            0.0
        } else {
            self.occluded as f32 / self.samples as f32
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::synthetic;

    #[test]
    fn texel_packing_round_trip() {
        let s = ObjectState {
            tint: [0.2, 0.5, 1.0],
            visibility: Visibility::Ghost,
            selected: true,
            hovered: false,
            attachment: true,
            clear: true,
            dark: false,
            skin: true,
            highlight: Some([1.0, 0.0, 0.5]),
        };
        let t = pack_texels(&s);
        assert_eq!(
            t[3],
            flags::STATE_GHOST | flags::SELECTED | flags::ATTACHMENT | flags::CLEAR | flags::SKIN
        );
        assert_eq!(&t[0..3], &[51, 128, 255]);
        assert_eq!(t[7], 255);
        let back = unpack_texels(&t);
        assert_eq!(back.visibility, Visibility::Ghost);
        assert!(back.selected && !back.hovered && back.attachment);
        assert!(back.clear && !back.dark && back.skin);
        assert!((back.tint[1] - 0.5).abs() < 0.003);
        assert_eq!(back.highlight.map(|h| h[0]), Some(1.0));
        for v in [Visibility::Visible, Visibility::Ghost, Visibility::Hidden] {
            let s2 = ObjectState {
                visibility: v,
                highlight: None,
                ..s
            };
            assert_eq!(unpack_texels(&pack_texels(&s2)).visibility, v);
            assert_eq!(pack_texels(&s2)[7], 0);
        }
        assert_eq!(texel_coord(0), (0, 0));
        assert_eq!(texel_coord(1), (2, 0));
        assert_eq!(texel_coord(OBJECTS_PER_ROW), (0, 1));
    }

    #[test]
    fn scene_texels_follow_state() {
        let (content, scene_meshes) = synthetic::scene_parts();
        let mut sc = Scene::from_meshes(&content, &scene_meshes);
        assert!(sc.take_dirty_rows().is_some());
        let id = StructureId(1);
        let o = sc.structs[&id].object.unwrap();
        let read = |sc: &Scene, o: u32| {
            let (x, y) = texel_coord(o);
            let at = ((y * TEXTURE_WIDTH + x) * 4) as usize;
            unpack_texels(sc.texels()[at..at + 8].try_into().unwrap())
        };
        assert_eq!(read(&sc, o).visibility, Visibility::Visible);
        sc.set_visibility(id, Visibility::Ghost);
        assert_eq!(read(&sc, o).visibility, Visibility::Ghost);
        assert_eq!(sc.take_dirty_rows(), Some(0..1));
        assert_eq!(sc.take_dirty_rows(), None);
        sc.set_selection(&[id]);
        assert!(read(&sc, o).selected);
        sc.set_selection(&[]);
        assert!(!read(&sc, o).selected);
        sc.set_tint_override(id, Some([1.0, 0.0, 0.0]));
        assert_eq!(read(&sc, o).tint, [1.0, 0.0, 0.0]);
        sc.set_tint_override(id, None);
        assert_ne!(read(&sc, o).tint, [1.0, 0.0, 0.0]);
        // Attachments hidden until switched on, then visible even if the
        // owner is ghosted or hidden.
        let muscle = synthetic::MUSCLE_WITH_ATTACHMENTS;
        let atts = sc.structs[&muscle].attachments.clone();
        assert_eq!(atts.len(), 2);
        assert!(atts
            .iter()
            .all(|&a| read(&sc, a).visibility == Visibility::Hidden));
        sc.show_attachments(muscle, true);
        sc.set_visibility(muscle, Visibility::Ghost);
        assert!(atts
            .iter()
            .all(|&a| read(&sc, a).visibility == Visibility::Visible && read(&sc, a).attachment));
        sc.set_visibility(muscle, Visibility::Hidden);
        assert!(atts
            .iter()
            .all(|&a| read(&sc, a).visibility == Visibility::Visible));
        sc.show_attachments(muscle, false);
        assert!(atts
            .iter()
            .all(|&a| read(&sc, a).visibility == Visibility::Hidden));
    }

    #[test]
    fn tint_variation_is_subtle_and_deterministic() {
        let base = System::Muscoli.tint_f32();
        let a = structure_tint(System::Muscoli, StructureId(10));
        let b = structure_tint(System::Muscoli, StructureId(11));
        assert_eq!(a, structure_tint(System::Muscoli, StructureId(10)));
        assert_ne!(a, b);
        for t in [a, b] {
            for k in 0..3 {
                assert!((t[k] - base[k]).abs() < 0.08, "{t:?} vs {base:?}");
            }
        }
        // HSV round trip.
        for c in [
            [0.2, 0.4, 0.9],
            [0.9, 0.1, 0.1],
            [0.5, 0.5, 0.5],
            [0.0, 1.0, 0.3],
        ] {
            let r = hsv_to_rgb(rgb_to_hsv(c));
            for k in 0..3 {
                assert!((r[k] - c[k]).abs() < 1e-5);
            }
        }
    }

    #[test]
    fn picking_hit_miss_hidden_nearest() {
        let (content, meshes) = synthetic::scene_parts();
        let mut sc = Scene::from_meshes(&content, &meshes);
        // Synthetic layout: structure 1 (bone box) at x=0 z=0, structure 2
        // (muscle sphere) in front of it at z=+0.12.
        let ray = Ray::new(Vec3::new(0.0, 1.0, 3.0), Vec3::new(0.0, 0.0, -1.0));
        let (id, t) = sc.pick_ray(&ray).expect("hit");
        assert_eq!(id, synthetic::FRONT_SPHERE, "nearest wins");
        assert!(t > 2.0 && t < 3.0);
        // Miss.
        let miss = Ray::new(Vec3::new(5.0, 1.0, 3.0), Vec3::new(0.0, 0.0, -1.0));
        assert_eq!(sc.pick_ray(&miss), None);
        // Hidden skipped -> the box behind.
        sc.set_visibility(synthetic::FRONT_SPHERE, Visibility::Hidden);
        let (id2, t2) = sc.pick_ray(&ray).unwrap();
        assert_eq!(id2, synthetic::BACK_BOX);
        assert!(t2 > t);
        // Ghost skipped unless enabled.
        sc.set_visibility(synthetic::FRONT_SPHERE, Visibility::Ghost);
        assert_eq!(sc.pick_ray(&ray).unwrap().0, synthetic::BACK_BOX);
        sc.set_pick_ghosts(true);
        assert_eq!(sc.pick_ray(&ray).unwrap().0, synthetic::FRONT_SPHERE);
        // From behind, the box is nearest.
        sc.set_visibility(synthetic::FRONT_SPHERE, Visibility::Visible);
        let back = Ray::new(Vec3::new(0.0, 1.0, -3.0), Vec3::new(0.0, 0.0, 1.0));
        assert_eq!(sc.pick_ray(&back).unwrap().0, synthetic::BACK_BOX);
        // Through the camera API.
        let cam = OrbitCamera::new(Vec3::new(0.0, 1.0, 0.0), 3.0);
        let vp = Viewport::full(640, 480);
        assert_eq!(
            sc.pick(&cam, &vp, 320.0, 240.0).unwrap().0,
            synthetic::FRONT_SPHERE
        );
        assert_eq!(sc.pick(&cam, &vp, 2.0, 2.0), None);
        assert_eq!(sc.pick(&cam, &vp, 700.0, 240.0), None);
    }

    /// The synthetic scene as an eye: the cornea in front of the retina.
    fn eye() -> (Scene, [StructureId; 2]) {
        let (mut content, meshes) = synthetic::scene_parts();
        let mut shell = Vec::new();
        let mut names = ["sclera", "iris"].iter();
        for s in &mut content.structures {
            s.key = if s.id == synthetic::FRONT_SPHERE {
                "cornea".into()
            } else if s.id == synthetic::BACK_BOX {
                "retina".into()
            } else if let Some(k) = names.next() {
                shell.push(s.id);
                k.to_string()
            } else {
                continue;
            };
            s.system = System::Organi;
            s.side = atlante_core::Side::Left;
        }
        (Scene::from_meshes(&content, &meshes), [shell[0], shell[1]])
    }

    #[test]
    fn clear_media_let_the_pointer_through() {
        let (mut sc, _) = eye();
        let ray = Ray::new(Vec3::new(0.0, 1.0, 3.0), Vec3::new(0.0, 0.0, -1.0));
        assert_eq!(sc.pick_ray(&ray).unwrap().0, synthetic::BACK_BOX);
        sc.set_visibility(synthetic::BACK_BOX, Visibility::Hidden);
        assert_eq!(sc.pick_ray(&ray).unwrap().0, synthetic::FRONT_SPHERE);
    }

    #[test]
    fn the_inside_of_the_eye_is_dark_only_while_it_is_closed() {
        let (mut sc, shell) = eye();
        let retina = sc.structs[&synthetic::BACK_BOX].object.unwrap();
        let cornea = sc.structs[&synthetic::FRONT_SPHERE].object.unwrap();
        let flag = |sc: &Scene, o: u32| {
            let (x, y) = texel_coord(o);
            sc.texels[((y * TEXTURE_WIDTH + x) * 4 + 3) as usize]
        };
        assert_ne!(flag(&sc, retina) & flags::DARK, 0);
        assert_eq!(
            flag(&sc, cornea) & (flags::DARK | flags::CLEAR),
            flags::CLEAR
        );
        for part in shell {
            sc.set_visibility(part, Visibility::Hidden);
            assert_eq!(flag(&sc, retina) & flags::DARK, 0, "texel rewritten");
            sc.set_visibility(part, Visibility::Visible);
            assert_ne!(flag(&sc, retina) & flags::DARK, 0);
        }
    }

    #[test]
    fn selected_ghost_stays_pickable() {
        let (content, meshes) = synthetic::scene_parts();
        let mut sc = Scene::from_meshes(&content, &meshes);
        let ray = Ray::new(Vec3::new(0.0, 1.0, 3.0), Vec3::new(0.0, 0.0, -1.0));
        sc.set_visibility(synthetic::FRONT_SPHERE, Visibility::Ghost);
        assert_eq!(sc.pick_ray(&ray).unwrap().0, synthetic::BACK_BOX);
        sc.set_selection(&[synthetic::FRONT_SPHERE]);
        assert_eq!(
            sc.pick_ray(&ray).unwrap().0,
            synthetic::FRONT_SPHERE,
            "a selected ghost is still hit"
        );
        sc.set_visibility(synthetic::FRONT_SPHERE, Visibility::Hidden);
        assert_eq!(
            sc.pick_ray(&ray).unwrap().0,
            synthetic::BACK_BOX,
            "hidden never"
        );
    }

    #[test]
    fn occlusion_finds_the_structures_in_front() {
        let (content, meshes) = synthetic::scene_parts();
        let mut sc = Scene::from_meshes(&content, &meshes);
        let vp = Viewport::full(800, 600);
        let mut cam = OrbitCamera::new(Vec3::new(0.0, 1.0, 0.0), 3.0);
        // From the front the sphere is in plain view.
        let o = sc.occlusion(&cam, &vp, &vp, &[synthetic::FRONT_SPHERE], 64);
        assert!(o.samples > 10, "{o:?}");
        assert_eq!(o.occluded, 0, "{o:?}");
        // From behind it is entirely behind the bone box.
        cam.yaw = std::f32::consts::PI;
        let o = sc.occlusion(&cam, &vp, &vp, &[synthetic::FRONT_SPHERE], 64);
        assert!(o.samples > 10 && o.samples <= 64, "{o:?}");
        assert!(o.hidden_fraction() > 0.95, "{o:?}");
        assert_eq!(o.occluders, vec![synthetic::BACK_BOX]);
        // Ghosted or hidden structures do not occlude.
        sc.set_visibility(synthetic::BACK_BOX, Visibility::Ghost);
        let o = sc.occlusion(&cam, &vp, &vp, &[synthetic::FRONT_SPHERE], 64);
        assert_eq!(o.occluded, 0, "{o:?}");
        assert!(o.occluders.is_empty());
        // Points outside the region are not counted.
        let corner = Viewport::new(0.0, 0.0, 10.0, 10.0);
        let o = sc.occlusion(&cam, &vp, &corner, &[synthetic::FRONT_SPHERE], 64);
        assert_eq!(o.samples, 0);
        assert_eq!(o.hidden_fraction(), 0.0);
        // Early exit when comparing points of view.
        sc.set_visibility(synthetic::BACK_BOX, Visibility::Visible);
        let o = sc.occlusion_limited(&cam, &vp, &vp, &[synthetic::FRONT_SPHERE], 64, 0);
        assert!(o.gave_up && o.samples < 64, "{o:?}");
        // Unknown / meshless targets: nothing to test.
        assert_eq!(
            sc.occlusion(&cam, &vp, &vp, &[synthetic::GROUP], 64)
                .samples,
            0
        );
    }

    #[test]
    fn aabbs_and_runs() {
        let (content, meshes) = synthetic::scene_parts();
        let mut sc = Scene::from_meshes(&content, &meshes);
        let all = sc.scene_aabb();
        assert!(!all.is_empty());
        // Group structure (no mesh) gets the union of its children.
        let g = sc.structure_aabb(synthetic::GROUP).unwrap();
        assert!(g.contains(sc.structure_aabb(synthetic::FRONT_SPHERE).unwrap().center()));
        // Everything visible: one run for the opaque pass (attachments are at the end, hidden).
        let runs = sc.runs(|s| s.visibility == Visibility::Visible).unwrap();
        assert_eq!(runs.len(), 1);
        sc.set_selection(&[synthetic::FRONT_SPHERE]);
        let sel = sc
            .runs(|s| s.visibility == Visibility::Visible && s.selected)
            .unwrap();
        let o = &sc.objects[sc.structs[&synthetic::FRONT_SPHERE].object.unwrap() as usize];
        assert_eq!(sel, vec![o.indices.clone()]);
    }
}

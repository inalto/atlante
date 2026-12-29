//! The `atlante.pack` container, ATLP version 2 (DESIGN.md §7).
//!
//! ```text
//! "ATLP" | u32 version=2 | u32 n_sections                 (little-endian)
//! n_sections × { [u8;8] tag | u64 offset | u64 len | u64 raw_len }
//! data…
//! ```
//!
//! Sections:
//! * `CONTENT ` — serde JSON of [`Content`], one lz4 block (`len` compressed,
//!   `raw_len` decompressed).
//! * `MESHTOC ` — serde JSON of `Vec<MeshEntry>`, one lz4 block.
//! * `MESHDATA` — stored as is (`len == raw_len`): concatenation of mesh blobs,
//!   each one an independent lz4 block so meshes can be loaded lazily.
//!   [`LodEntry::offset`] is relative to the start of this section.
//!
//! Decompressed mesh blob (all little-endian), sizes from [`LodEntry`]:
//! * positions: `vcount × [u16;3]`, quantised on the mesh AABB
//!   (`p = min + q / 65535 · (max − min)`);
//! * normals: `vcount × [i8;2]`, octahedral encoding (snorm, /127);
//! * indices: `icount × u16` if `vcount <= 65535`, else `icount × u32`;
//! * with [`LodEntry::surface`]: `vcount × 10` bytes of [`SurfaceVertex`], see
//!   `encode_surface`.
//!
//! Offsets are absolute file offsets. Unknown sections are ignored by the reader.

use crate::geometry::Aabb;
use crate::model::Content;
use crate::tissue::{SurfaceVertex, Tissue};
use glam::{Vec2, Vec3};
use serde::{Deserialize, Serialize};
use std::borrow::Cow;
use std::io::Write;
use std::sync::Arc;

pub const MAGIC: [u8; 4] = *b"ATLP";
pub const VERSION: u32 = 2;
pub const TAG_CONTENT: [u8; 8] = *b"CONTENT ";
pub const TAG_MESHTOC: [u8; 8] = *b"MESHTOC ";
pub const TAG_MESHDATA: [u8; 8] = *b"MESHDATA";

const HEADER_LEN: usize = 12;
const SECTION_ENTRY_LEN: usize = 32;
const MAX_SECTIONS: u32 = 1024;
/// Upper bound for any single decompressed block (defends against hostile
/// `raw_len` values before allocating).
pub const MAX_DECOMPRESSED: u64 = 1 << 30;
/// LZ4 cannot expand by more than ~255:1.
const LZ4_MAX_RATIO: u64 = 255;

#[derive(Debug, thiserror::Error)]
pub enum PackError {
    #[error("I/O error: {0}")]
    Io(#[from] std::io::Error),
    #[error("file too short or truncated ({0})")]
    Truncated(&'static str),
    #[error("not an ATLP pack (bad magic)")]
    BadMagic,
    #[error("unsupported pack version {0} (expected {VERSION})")]
    UnsupportedVersion(u32),
    #[error("too many sections ({0})")]
    TooManySections(u32),
    #[error("section {tag} out of file bounds")]
    SectionOutOfBounds { tag: String },
    #[error("missing section {0}")]
    MissingSection(&'static str),
    #[error("decompression failed for {what}: {msg}")]
    Decompress { what: String, msg: String },
    #[error("JSON error in {what}: {source}")]
    Json {
        what: &'static str,
        #[source]
        source: serde_json::Error,
    },
    #[error("mesh index {0} out of range")]
    MeshIndex(u32),
    #[error("mesh {mesh} has no LOD {lod}")]
    LodIndex { mesh: u32, lod: usize },
    #[error("invalid mesh data: {0}")]
    InvalidMesh(String),
    #[error("block too large ({0} bytes)")]
    TooLarge(u64),
}

pub type Result<T, E = PackError> = std::result::Result<T, E>;

/// Raw section table entry.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct SectionInfo {
    pub tag: [u8; 8],
    pub offset: u64,
    pub len: u64,
    pub raw_len: u64,
}

impl SectionInfo {
    pub fn tag_str(&self) -> String {
        String::from_utf8_lossy(&self.tag).into_owned()
    }
}

/// One LOD of one mesh inside `MESHDATA`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
pub struct LodEntry {
    /// Byte offset of the lz4 block, relative to the MESHDATA section.
    pub offset: u64,
    /// Compressed length.
    pub len: u64,
    /// Decompressed blob length.
    pub raw_len: u64,
    pub vcount: u32,
    /// Number of indices (3 × triangles).
    pub icount: u32,
    /// The blob ends with the [`SurfaceVertex`] streams.
    #[serde(default)]
    pub surface: bool,
}

impl LodEntry {
    /// Size the decompressed blob must have for these counts.
    pub fn expected_raw_len(&self) -> u64 {
        blob_len(self.vcount as u64, self.icount as u64, self.surface)
    }

    pub fn triangles(&self) -> u32 {
        self.icount / 3
    }
}

/// Table-of-contents entry for one mesh (all LODs share the AABB used for
/// quantisation).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MeshEntry {
    pub aabb_min: [f32; 3],
    pub aabb_max: [f32; 3],
    pub lods: Vec<LodEntry>,
    /// [`Tissue`] code; `None` in packs written before the realistic look.
    #[serde(default)]
    pub tissue: Option<u8>,
}

impl MeshEntry {
    pub fn tissue(&self) -> Option<Tissue> {
        self.tissue.and_then(Tissue::from_u8)
    }

    pub fn aabb(&self) -> Aabb {
        Aabb::from_arrays(self.aabb_min, self.aabb_max)
    }
}

/// Decoded (or to-be-encoded) mesh, app coordinates.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct MeshData {
    pub positions: Vec<[f32; 3]>,
    pub normals: Vec<[f32; 3]>,
    pub indices: Vec<u32>,
    /// One per vertex, or empty.
    pub surface: Vec<SurfaceVertex>,
}

impl MeshData {
    pub fn vcount(&self) -> usize {
        self.positions.len()
    }
    pub fn triangles(&self) -> usize {
        self.indices.len() / 3
    }
}

fn blob_len(vcount: u64, icount: u64, surface: bool) -> u64 {
    let isize = if vcount <= 65535 { 2 } else { 4 };
    vcount * 6 + vcount * 2 + icount * isize + if surface { vcount * 10 } else { 0 }
}

/// Appends the surface streams: each UV component as wrapped differences
/// from the previous vertex (low bytes, then high bytes: compresses well),
/// then the two weights.
fn encode_surface(surface: &[SurfaceVertex], out: &mut Vec<u8>) {
    for c in 0..4 {
        let mut prev = 0i16;
        let d: Vec<[u8; 2]> = surface
            .iter()
            .map(|s| {
                let d = s.uv[c].wrapping_sub(prev);
                prev = s.uv[c];
                d.to_le_bytes()
            })
            .collect();
        out.extend(d.iter().map(|b| b[0]));
        out.extend(d.iter().map(|b| b[1]));
    }
    out.extend(surface.iter().map(|s| s.front));
    out.extend(surface.iter().map(|s| s.second));
}

/// Inverse of [`encode_surface`]; `b` is exactly `v * 10` bytes.
fn decode_surface(b: &[u8], v: usize) -> Vec<SurfaceVertex> {
    let mut out = vec![SurfaceVertex::default(); v];
    for c in 0..4 {
        let mut prev = 0i16;
        for (i, s) in out.iter_mut().enumerate() {
            let at = c * 2 * v + i;
            prev = prev.wrapping_add(i16::from_le_bytes([b[at], b[at + v]]));
            s.uv[c] = prev;
        }
    }
    for (i, s) in out.iter_mut().enumerate() {
        s.front = b[8 * v + i];
        s.second = b[9 * v + i];
    }
    out
}

// ---------------------------------------------------------------- encoding

/// Octahedral encoding of a unit vector into two snorm8 values. Picks the
/// best of the four neighbouring codes, so the angular error stays below ~1°.
/// Zero or non-finite input encodes +Z.
pub fn oct_encode(n: [f32; 3]) -> [i8; 2] {
    let v = Vec3::from(n);
    let l1 = v.x.abs() + v.y.abs() + v.z.abs();
    if !(l1.is_finite() && l1 > 0.0) {
        return [0, 0];
    }
    let v = v / l1;
    let mut p = Vec2::new(v.x, v.y);
    if v.z < 0.0 {
        p = Vec2::new((1.0 - v.y.abs()) * sign(v.x), (1.0 - v.x.abs()) * sign(v.y));
    }
    let target = Vec3::from(n).normalize_or_zero();
    let sx = (p.x.clamp(-1.0, 1.0) * 127.0).floor();
    let sy = (p.y.clamp(-1.0, 1.0) * 127.0).floor();
    let mut best = [0i8, 0i8];
    let mut best_dot = f32::NEG_INFINITY;
    for dx in [0.0, 1.0] {
        for dy in [0.0, 1.0] {
            let cand = [
                (sx + dx).clamp(-127.0, 127.0) as i8,
                (sy + dy).clamp(-127.0, 127.0) as i8,
            ];
            let d = Vec3::from(oct_decode(cand)).dot(target);
            if d > best_dot {
                best_dot = d;
                best = cand;
            }
        }
    }
    best
}

/// Inverse of [`oct_encode`]; always returns a unit vector.
pub fn oct_decode(e: [i8; 2]) -> [f32; 3] {
    let x = (e[0] as f32 / 127.0).max(-1.0);
    let y = (e[1] as f32 / 127.0).max(-1.0);
    let z = 1.0 - x.abs() - y.abs();
    let (x, y) = if z < 0.0 {
        ((1.0 - y.abs()) * sign(x), (1.0 - x.abs()) * sign(y))
    } else {
        (x, y)
    };
    let v = Vec3::new(x, y, z).normalize_or(Vec3::Z);
    v.to_array()
}

#[inline]
fn sign(x: f32) -> f32 {
    if x >= 0.0 {
        1.0
    } else {
        -1.0
    }
}

fn quantise(p: f32, min: f32, ext: f32) -> u16 {
    if ext.partial_cmp(&0.0) != Some(std::cmp::Ordering::Greater) || !p.is_finite() {
        return 0;
    }
    ((p - min) / ext * 65535.0).round().clamp(0.0, 65535.0) as u16
}

fn dequantise(q: u16, min: f32, ext: f32) -> f32 {
    min + (q as f32 / 65535.0) * ext
}

fn validate_mesh(positions: &[[f32; 3]], normals: &[[f32; 3]], indices: &[u32]) -> Result<()> {
    if normals.len() != positions.len() {
        return Err(PackError::InvalidMesh(format!(
            "{} normals for {} positions",
            normals.len(),
            positions.len()
        )));
    }
    if positions.len() > u32::MAX as usize || indices.len() > u32::MAX as usize {
        return Err(PackError::InvalidMesh("mesh too large".into()));
    }
    if !indices.len().is_multiple_of(3) {
        return Err(PackError::InvalidMesh(format!(
            "index count {} not a multiple of 3",
            indices.len()
        )));
    }
    if let Some(&bad) = indices.iter().find(|&&i| i as usize >= positions.len()) {
        return Err(PackError::InvalidMesh(format!(
            "index {bad} >= vertex count {}",
            positions.len()
        )));
    }
    if positions.iter().flatten().any(|c| !c.is_finite()) {
        return Err(PackError::InvalidMesh("non-finite position".into()));
    }
    Ok(())
}

/// Encodes one mesh into an (uncompressed) blob, quantising positions on
/// their own AABB. Returns the blob and that AABB.
pub fn encode_mesh(
    positions: &[[f32; 3]],
    normals: &[[f32; 3]],
    indices: &[u32],
) -> Result<(Vec<u8>, Aabb)> {
    let aabb = Aabb::from_points(positions);
    let blob = encode_mesh_in(&aabb, positions, normals, indices)?;
    Ok((blob, aabb))
}

/// Encodes one mesh quantising positions on the given `aabb` (which must
/// contain all positions; values outside are clamped).
pub fn encode_mesh_in(
    aabb: &Aabb,
    positions: &[[f32; 3]],
    normals: &[[f32; 3]],
    indices: &[u32],
) -> Result<Vec<u8>> {
    validate_mesh(positions, normals, indices)?;
    let vcount = positions.len();
    let mut out = Vec::with_capacity(blob_len(vcount as u64, indices.len() as u64, false) as usize);
    let (min, ext) = if aabb.is_empty() {
        (Vec3::ZERO, Vec3::ZERO)
    } else {
        (aabb.min, aabb.extent())
    };
    for p in positions {
        for a in 0..3 {
            out.extend_from_slice(&quantise(p[a], min[a], ext[a]).to_le_bytes());
        }
    }
    for n in normals {
        let [a, b] = oct_encode(*n);
        out.push(a as u8);
        out.push(b as u8);
    }
    if vcount <= 65535 {
        for &i in indices {
            out.extend_from_slice(&(i as u16).to_le_bytes());
        }
    } else {
        for &i in indices {
            out.extend_from_slice(&i.to_le_bytes());
        }
    }
    Ok(out)
}

/// Decodes an uncompressed blob. Validates sizes and index ranges.
/// The surface streams are read when the blob has their extra length.
pub fn decode_mesh(blob: &[u8], vcount: u32, icount: u32, aabb: &Aabb) -> Result<MeshData> {
    let v = vcount as usize;
    let ic = icount as usize;
    let plain = blob_len(v as u64, ic as u64, false);
    let has_surface = v > 0 && blob.len() as u64 == blob_len(v as u64, ic as u64, true);
    if blob.len() as u64 != plain && !has_surface {
        return Err(PackError::InvalidMesh(format!(
            "blob is {} bytes, expected {} for vcount {v} icount {ic}",
            blob.len(),
            plain
        )));
    }
    if !ic.is_multiple_of(3) {
        return Err(PackError::InvalidMesh(format!(
            "index count {ic} not a multiple of 3"
        )));
    }
    let (min, ext) = if aabb.is_empty() {
        (Vec3::ZERO, Vec3::ZERO)
    } else {
        (aabb.min, aabb.extent())
    };
    let (blob, surface_bytes) = blob.split_at(plain as usize);
    let surface = if has_surface {
        decode_surface(surface_bytes, v)
    } else {
        Vec::new()
    };
    let (pos_bytes, rest) = blob.split_at(v * 6);
    let (nrm_bytes, idx_bytes) = rest.split_at(v * 2);
    let positions = pos_bytes
        .as_chunks::<6>()
        .0
        .iter()
        .map(|c| {
            let q = |i: usize| u16::from_le_bytes([c[i], c[i + 1]]);
            [
                dequantise(q(0), min.x, ext.x),
                dequantise(q(2), min.y, ext.y),
                dequantise(q(4), min.z, ext.z),
            ]
        })
        .collect();
    let normals = nrm_bytes
        .as_chunks::<2>()
        .0
        .iter()
        .map(|c| oct_decode([c[0] as i8, c[1] as i8]))
        .collect();
    let indices: Vec<u32> = if v <= 65535 {
        idx_bytes
            .as_chunks::<2>()
            .0
            .iter()
            .map(|c| u16::from_le_bytes(*c) as u32)
            .collect()
    } else {
        idx_bytes
            .as_chunks::<4>()
            .0
            .iter()
            .map(|c| u32::from_le_bytes(*c))
            .collect()
    };
    if let Some(&bad) = indices.iter().find(|&&i| i >= vcount) {
        return Err(PackError::InvalidMesh(format!(
            "index {bad} >= vertex count {vcount}"
        )));
    }
    Ok(MeshData {
        positions,
        normals,
        indices,
        surface,
    })
}

fn lz4_decompress(data: &[u8], raw_len: u64, what: impl Fn() -> String) -> Result<Vec<u8>> {
    if raw_len > MAX_DECOMPRESSED {
        return Err(PackError::TooLarge(raw_len));
    }
    if raw_len
        > (data.len() as u64)
            .saturating_mul(LZ4_MAX_RATIO)
            .saturating_add(64)
    {
        return Err(PackError::Decompress {
            what: what(),
            msg: "implausible decompressed size".into(),
        });
    }
    let out =
        lz4_flex::block::decompress(data, raw_len as usize).map_err(|e| PackError::Decompress {
            what: what(),
            msg: e.to_string(),
        })?;
    if out.len() as u64 != raw_len {
        return Err(PackError::Decompress {
            what: what(),
            msg: format!("got {} bytes, expected {raw_len}", out.len()),
        });
    }
    Ok(out)
}

// ---------------------------------------------------------------- writer

/// Builds a pack in memory, then writes it to any `Write`.
#[derive(Debug, Default)]
pub struct PackWriter {
    content: Content,
    meshes: Vec<MeshEntry>,
    meshdata: Vec<u8>,
}

impl PackWriter {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn set_content(&mut self, content: Content) {
        self.content = content;
    }

    pub fn content_mut(&mut self) -> &mut Content {
        &mut self.content
    }

    pub fn mesh_count(&self) -> usize {
        self.meshes.len()
    }

    /// Adds one mesh with its LODs (index 0 = full detail). All LODs are
    /// quantised on the union AABB. Returns the mesh index for
    /// `Structure::mesh` / `Attachment::mesh`.
    pub fn add_mesh(&mut self, lods: &[MeshData]) -> Result<u32> {
        self.add_mesh_of(lods, None)
    }

    /// [`PackWriter::add_mesh`] with the tissue the mesh is made of.
    pub fn add_mesh_of(&mut self, lods: &[MeshData], tissue: Option<Tissue>) -> Result<u32> {
        if lods.is_empty() {
            return Err(PackError::InvalidMesh("mesh without LODs".into()));
        }
        let aabb = lods.iter().fold(Aabb::EMPTY, |acc, l| {
            acc.union(&Aabb::from_points(&l.positions))
        });
        let mut entries = Vec::with_capacity(lods.len());
        for l in lods {
            let mut blob = encode_mesh_in(&aabb, &l.positions, &l.normals, &l.indices)?;
            let surface = !l.surface.is_empty();
            if surface {
                if l.surface.len() != l.positions.len() {
                    return Err(PackError::InvalidMesh(format!(
                        "{} surface entries for {} positions",
                        l.surface.len(),
                        l.positions.len()
                    )));
                }
                encode_surface(&l.surface, &mut blob);
            }
            let compressed = lz4_flex::block::compress(&blob);
            entries.push(LodEntry {
                offset: self.meshdata.len() as u64,
                len: compressed.len() as u64,
                raw_len: blob.len() as u64,
                vcount: l.positions.len() as u32,
                icount: l.indices.len() as u32,
                surface,
            });
            self.meshdata.extend_from_slice(&compressed);
        }
        let (aabb_min, aabb_max) = if aabb.is_empty() {
            ([0.0; 3], [0.0; 3])
        } else {
            (aabb.min_array(), aabb.max_array())
        };
        let idx = u32::try_from(self.meshes.len())
            .map_err(|_| PackError::InvalidMesh("too many meshes".into()))?;
        self.meshes.push(MeshEntry {
            aabb_min,
            aabb_max,
            lods: entries,
            tissue: tissue.map(|t| t as u8),
        });
        Ok(idx)
    }

    /// Serialises the whole pack.
    pub fn write_to<W: Write>(&self, mut w: W) -> Result<()> {
        let content_json = serde_json::to_vec(&self.content).map_err(|source| PackError::Json {
            what: "CONTENT",
            source,
        })?;
        let toc_json = serde_json::to_vec(&self.meshes).map_err(|source| PackError::Json {
            what: "MESHTOC",
            source,
        })?;
        let content_lz = lz4_flex::block::compress(&content_json);
        let toc_lz = lz4_flex::block::compress(&toc_json);

        let sections: [(&[u8; 8], &[u8], u64); 3] = [
            (&TAG_CONTENT, &content_lz, content_json.len() as u64),
            (&TAG_MESHTOC, &toc_lz, toc_json.len() as u64),
            (&TAG_MESHDATA, &self.meshdata, self.meshdata.len() as u64),
        ];
        w.write_all(&MAGIC)?;
        w.write_all(&VERSION.to_le_bytes())?;
        w.write_all(&(sections.len() as u32).to_le_bytes())?;
        let mut offset = (HEADER_LEN + SECTION_ENTRY_LEN * sections.len()) as u64;
        for (tag, data, raw_len) in &sections {
            w.write_all(*tag)?;
            w.write_all(&offset.to_le_bytes())?;
            w.write_all(&(data.len() as u64).to_le_bytes())?;
            w.write_all(&raw_len.to_le_bytes())?;
            offset += data.len() as u64;
        }
        for (_, data, _) in &sections {
            w.write_all(data)?;
        }
        w.flush()?;
        Ok(())
    }

    pub fn to_bytes(&self) -> Result<Vec<u8>> {
        let mut v = Vec::new();
        self.write_to(&mut v)?;
        Ok(v)
    }
}

// ---------------------------------------------------------------- reader

/// Backing storage of a [`Pack`]: static (`include_bytes!`), owned, or shared.
#[derive(Debug, Clone)]
pub enum PackBytes {
    Static(&'static [u8]),
    Owned(Cow<'static, [u8]>),
    Shared(Arc<[u8]>),
}

impl PackBytes {
    fn as_slice(&self) -> &[u8] {
        match self {
            PackBytes::Static(s) => s,
            PackBytes::Owned(c) => c,
            PackBytes::Shared(a) => a,
        }
    }
}

/// Read-only view of an ATLP pack. Opening parses the header and the mesh
/// TOC; `CONTENT` and mesh blobs are decoded on demand.
#[derive(Debug, Clone)]
pub struct Pack {
    bytes: PackBytes,
    sections: Vec<SectionInfo>,
    toc: Vec<MeshEntry>,
    meshdata: std::ops::Range<usize>,
}

impl Pack {
    /// From `include_bytes!` data.
    pub fn from_static(bytes: &'static [u8]) -> Result<Self> {
        Self::open(PackBytes::Static(bytes))
    }

    /// From bytes read at runtime.
    pub fn from_vec(bytes: Vec<u8>) -> Result<Self> {
        Self::open(PackBytes::Owned(Cow::Owned(bytes)))
    }

    pub fn from_cow(bytes: Cow<'static, [u8]>) -> Result<Self> {
        Self::open(PackBytes::Owned(bytes))
    }

    pub fn from_arc(bytes: Arc<[u8]>) -> Result<Self> {
        Self::open(PackBytes::Shared(bytes))
    }

    /// Reads a pack file from disk (desktop override next to the executable).
    pub fn read_file(path: impl AsRef<std::path::Path>) -> Result<Self> {
        Self::from_vec(std::fs::read(path)?)
    }

    pub fn open(bytes: PackBytes) -> Result<Self> {
        let data = bytes.as_slice();
        if data.len() < HEADER_LEN {
            return Err(PackError::Truncated("header"));
        }
        if data[0..4] != MAGIC {
            return Err(PackError::BadMagic);
        }
        let version = read_u32(data, 4);
        if version != VERSION {
            return Err(PackError::UnsupportedVersion(version));
        }
        let n = read_u32(data, 8);
        if n > MAX_SECTIONS {
            return Err(PackError::TooManySections(n));
        }
        let table_end = HEADER_LEN + n as usize * SECTION_ENTRY_LEN;
        if data.len() < table_end {
            return Err(PackError::Truncated("section table"));
        }
        let mut sections = Vec::with_capacity(n as usize);
        for i in 0..n as usize {
            let base = HEADER_LEN + i * SECTION_ENTRY_LEN;
            let mut tag = [0u8; 8];
            tag.copy_from_slice(&data[base..base + 8]);
            let s = SectionInfo {
                tag,
                offset: read_u64(data, base + 8),
                len: read_u64(data, base + 16),
                raw_len: read_u64(data, base + 24),
            };
            let end = s.offset.checked_add(s.len);
            if end.is_none_or(|e| e > data.len() as u64) {
                return Err(PackError::SectionOutOfBounds { tag: s.tag_str() });
            }
            sections.push(s);
        }
        let find = |tag: &[u8; 8], name: &'static str| {
            sections
                .iter()
                .find(|s| &s.tag == tag)
                .copied()
                .ok_or(PackError::MissingSection(name))
        };
        find(&TAG_CONTENT, "CONTENT")?;
        let toc_s = find(&TAG_MESHTOC, "MESHTOC")?;
        let md = find(&TAG_MESHDATA, "MESHDATA")?;
        let meshdata = md.offset as usize..(md.offset + md.len) as usize;

        let toc_json = lz4_decompress(section_slice(data, &toc_s), toc_s.raw_len, || {
            "MESHTOC".into()
        })?;
        let toc: Vec<MeshEntry> =
            serde_json::from_slice(&toc_json).map_err(|source| PackError::Json {
                what: "MESHTOC",
                source,
            })?;
        for (mi, m) in toc.iter().enumerate() {
            if m.aabb_min.iter().chain(&m.aabb_max).any(|c| !c.is_finite()) {
                return Err(PackError::InvalidMesh(format!(
                    "mesh {mi}: non-finite AABB"
                )));
            }
            for (li, l) in m.lods.iter().enumerate() {
                let end = l.offset.checked_add(l.len);
                if end.is_none_or(|e| e > md.len) {
                    return Err(PackError::InvalidMesh(format!(
                        "mesh {mi} lod {li}: outside MESHDATA"
                    )));
                }
                if l.raw_len != l.expected_raw_len() || !l.icount.is_multiple_of(3) {
                    return Err(PackError::InvalidMesh(format!(
                        "mesh {mi} lod {li}: inconsistent sizes"
                    )));
                }
            }
        }
        Ok(Self {
            bytes,
            sections,
            toc,
            meshdata,
        })
    }

    pub fn bytes(&self) -> &[u8] {
        self.bytes.as_slice()
    }

    pub fn sections(&self) -> &[SectionInfo] {
        &self.sections
    }

    /// Decodes the `CONTENT ` section (JSON parse on each call: cache it).
    pub fn content(&self) -> Result<Content> {
        let s = self
            .sections
            .iter()
            .find(|s| s.tag == TAG_CONTENT)
            .ok_or(PackError::MissingSection("CONTENT"))?;
        let json = lz4_decompress(section_slice(self.bytes(), s), s.raw_len, || {
            "CONTENT".into()
        })?;
        serde_json::from_slice(&json).map_err(|source| PackError::Json {
            what: "CONTENT",
            source,
        })
    }

    pub fn mesh_toc(&self) -> &[MeshEntry] {
        &self.toc
    }

    pub fn mesh_count(&self) -> usize {
        self.toc.len()
    }

    /// Decompresses and dequantises one mesh LOD.
    pub fn load_mesh(&self, mesh_index: u32, lod: usize) -> Result<MeshData> {
        let entry = self
            .toc
            .get(mesh_index as usize)
            .ok_or(PackError::MeshIndex(mesh_index))?;
        let l = entry.lods.get(lod).ok_or(PackError::LodIndex {
            mesh: mesh_index,
            lod,
        })?;
        // Bounds were validated at open.
        let md = &self.bytes()[self.meshdata.clone()];
        let block = &md[l.offset as usize..(l.offset + l.len) as usize];
        let blob = lz4_decompress(block, l.raw_len, || format!("mesh {mesh_index} lod {lod}"))?;
        decode_mesh(&blob, l.vcount, l.icount, &entry.aabb())
    }

    /// Like [`Pack::load_mesh`] but clamps `lod` to the coarsest available.
    pub fn load_mesh_clamped(&self, mesh_index: u32, lod: usize) -> Result<MeshData> {
        let entry = self
            .toc
            .get(mesh_index as usize)
            .ok_or(PackError::MeshIndex(mesh_index))?;
        let n = entry.lods.len();
        if n == 0 {
            return Err(PackError::LodIndex {
                mesh: mesh_index,
                lod,
            });
        }
        self.load_mesh(mesh_index, lod.min(n - 1))
    }
}

fn section_slice<'a>(data: &'a [u8], s: &SectionInfo) -> &'a [u8] {
    &data[s.offset as usize..(s.offset + s.len) as usize]
}

fn read_u32(d: &[u8], at: usize) -> u32 {
    u32::from_le_bytes([d[at], d[at + 1], d[at + 2], d[at + 3]])
}

fn read_u64(d: &[u8], at: usize) -> u64 {
    let mut b = [0u8; 8];
    b.copy_from_slice(&d[at..at + 8]);
    u64::from_le_bytes(b)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Tiny deterministic PRNG (xorshift) so tests need no extra deps.
    struct Rng(u64);
    impl Rng {
        fn next(&mut self) -> u64 {
            self.0 ^= self.0 << 13;
            self.0 ^= self.0 >> 7;
            self.0 ^= self.0 << 17;
            self.0
        }
        fn f(&mut self) -> f32 {
            (self.next() >> 40) as f32 / (1u64 << 24) as f32
        }
        fn range(&mut self, a: f32, b: f32) -> f32 {
            a + (b - a) * self.f()
        }
        fn unit(&mut self) -> [f32; 3] {
            loop {
                let v = Vec3::new(
                    self.range(-1.0, 1.0),
                    self.range(-1.0, 1.0),
                    self.range(-1.0, 1.0),
                );
                let l = v.length();
                if l > 0.1 && l <= 1.0 {
                    return (v / l).to_array();
                }
            }
        }
    }

    fn random_mesh(rng: &mut Rng, vcount: usize, tris: usize) -> MeshData {
        let positions = (0..vcount)
            .map(|_| {
                [
                    rng.range(-0.3, 0.2),
                    rng.range(0.9, 1.7),
                    rng.range(-0.05, 0.12),
                ]
            })
            .collect();
        let normals = (0..vcount).map(|_| rng.unit()).collect();
        let indices = (0..tris * 3)
            .map(|_| (rng.next() % vcount as u64) as u32)
            .collect();
        MeshData {
            positions,
            normals,
            indices,
            surface: Vec::new(),
        }
    }

    #[test]
    fn surface_round_trip() {
        let mut rng = Rng(7);
        let mut m = random_mesh(&mut rng, 500, 300);
        m.surface = (0..500)
            .map(|_| SurfaceVertex {
                uv: [0; 4].map(|_: i32| rng.next() as i16),
                front: rng.next() as u8,
                second: rng.next() as u8,
            })
            .collect();
        let plain = random_mesh(&mut rng, 20, 10);
        let mut w = PackWriter::new();
        w.add_mesh_of(std::slice::from_ref(&m), Some(Tissue::Muscle))
            .unwrap();
        w.add_mesh(std::slice::from_ref(&plain)).unwrap();
        let p = Pack::from_vec(w.to_bytes().unwrap()).unwrap();
        assert_eq!(p.load_mesh(0, 0).unwrap().surface, m.surface);
        assert_eq!(p.mesh_toc()[0].tissue(), Some(Tissue::Muscle));
        assert!(p.load_mesh(1, 0).unwrap().surface.is_empty());
        assert_eq!(p.mesh_toc()[1].tissue(), None);
        m.surface.pop();
        assert!(w.add_mesh(&[m]).is_err());
    }

    fn angle_deg(a: [f32; 3], b: [f32; 3]) -> f32 {
        Vec3::from(a)
            .normalize()
            .dot(Vec3::from(b).normalize())
            .clamp(-1.0, 1.0)
            .acos()
            .to_degrees()
    }

    #[test]
    fn octahedral_accuracy() {
        let mut rng = Rng(0x1234_5678_9abc_def1);
        let mut worst = 0.0f32;
        let mut sum = 0.0f32;
        let n = 200_000;
        for _ in 0..n {
            let v = rng.unit();
            let d = oct_decode(oct_encode(v));
            assert!((Vec3::from(d).length() - 1.0).abs() < 1e-5);
            let a = angle_deg(v, d);
            worst = worst.max(a);
            sum += a;
        }
        // 8-bit octahedral with best-of-4 rounding: well under 1 degree.
        assert!(worst < 1.0, "worst angular error {worst}°");
        assert!(
            sum / (n as f32) < 0.5,
            "mean angular error {}°",
            sum / n as f32
        );
        // Axis-aligned and edge cases.
        for v in [
            [0.0, 0.0, 1.0],
            [0.0, 0.0, -1.0],
            [1.0, 0.0, 0.0],
            [-1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, -1.0, 0.0],
        ] {
            assert!(angle_deg(v, oct_decode(oct_encode(v))) < 0.5, "{v:?}");
        }
        assert_eq!(oct_encode([0.0, 0.0, 0.0]), [0, 0]);
        assert_eq!(oct_encode([f32::NAN, 0.0, 1.0]), [0, 0]);
        // Every code decodes to a unit vector (including -128).
        for a in i8::MIN..=i8::MAX {
            for b in i8::MIN..=i8::MAX {
                let d = Vec3::from(oct_decode([a, b]));
                assert!((d.length() - 1.0).abs() < 1e-4);
            }
        }
    }

    #[test]
    fn encode_decode_bounds() {
        let mut rng = Rng(42);
        let mesh = random_mesh(&mut rng, 500, 900);
        let (blob, aabb) = encode_mesh(&mesh.positions, &mesh.normals, &mesh.indices).unwrap();
        assert_eq!(blob.len() as u64, blob_len(500, 2700, false));
        let back = decode_mesh(&blob, 500, 2700, &aabb).unwrap();
        assert_eq!(back.indices, mesh.indices);
        let ext = aabb.extent();
        for (p, q) in mesh.positions.iter().zip(&back.positions) {
            for a in 0..3 {
                let bound = ext[a] / 65535.0 * 0.5 + 1e-6;
                assert!(
                    (p[a] - q[a]).abs() <= bound,
                    "axis {a}: {} vs {} (bound {bound})",
                    p[a],
                    q[a]
                );
            }
        }
        for (n, m) in mesh.normals.iter().zip(&back.normals) {
            assert!(angle_deg(*n, *m) < 1.0);
        }
    }

    #[test]
    fn flat_and_empty_meshes() {
        // Zero extent on one axis must not divide by zero.
        let positions = vec![[0.0, 1.0, 0.5], [1.0, 1.0, 0.5], [0.0, 2.0, 0.5]];
        let normals = vec![[0.0, 0.0, 1.0]; 3];
        let (blob, aabb) = encode_mesh(&positions, &normals, &[0, 1, 2]).unwrap();
        let back = decode_mesh(&blob, 3, 3, &aabb).unwrap();
        for (p, q) in positions.iter().zip(&back.positions) {
            for a in 0..3 {
                assert!((p[a] - q[a]).abs() < 1e-4);
            }
        }
        let (blob, aabb) = encode_mesh(&[], &[], &[]).unwrap();
        assert!(blob.is_empty());
        assert_eq!(
            decode_mesh(&blob, 0, 0, &aabb).unwrap(),
            MeshData::default()
        );
    }

    #[test]
    fn encode_rejects_bad_input() {
        let p = vec![[0.0; 3]; 3];
        let n = vec![[0.0, 0.0, 1.0]; 3];
        assert!(encode_mesh(&p, &n[..2], &[0, 1, 2]).is_err());
        assert!(encode_mesh(&p, &n, &[0, 1]).is_err());
        assert!(encode_mesh(&p, &n, &[0, 1, 3]).is_err());
        assert!(encode_mesh(&[[f32::NAN, 0.0, 0.0]], &[[0.0; 3]], &[]).is_err());
    }

    #[test]
    fn u32_indices_for_large_meshes() {
        let mut rng = Rng(7);
        let mesh = random_mesh(&mut rng, 70_000, 100);
        let (blob, aabb) = encode_mesh(&mesh.positions, &mesh.normals, &mesh.indices).unwrap();
        assert_eq!(blob.len(), 70_000 * 8 + 300 * 4);
        let back = decode_mesh(&blob, 70_000, 300, &aabb).unwrap();
        assert_eq!(back.indices, mesh.indices);
        assert!(back.indices.iter().any(|&i| i > 65535));
    }

    fn build_pack() -> (Vec<u8>, Content, Vec<Vec<MeshData>>) {
        let mut rng = Rng(99);
        let content = crate::model::tests::sample();
        let mut w = PackWriter::new();
        w.set_content(content.clone());
        let mut meshes = Vec::new();
        for i in 0..4 {
            let lod0 = random_mesh(&mut rng, 300 + i * 50, 400);
            let lod1 = random_mesh(&mut rng, 100, 120);
            let idx = w.add_mesh(&[lod0.clone(), lod1.clone()]).unwrap();
            assert_eq!(idx as usize, i);
            meshes.push(vec![lod0, lod1]);
        }
        (w.to_bytes().unwrap(), content, meshes)
    }

    #[test]
    fn pack_round_trip() {
        let (bytes, content, meshes) = build_pack();
        assert_eq!(&bytes[0..4], b"ATLP");
        let pack = Pack::from_vec(bytes.clone()).unwrap();
        assert_eq!(pack.sections().len(), 3);
        assert_eq!(pack.content().unwrap(), content);
        assert_eq!(pack.mesh_count(), 4);
        for (mi, lods) in meshes.iter().enumerate() {
            let entry = &pack.mesh_toc()[mi];
            assert_eq!(entry.lods.len(), 2);
            let ext = entry.aabb().extent();
            for (li, orig) in lods.iter().enumerate() {
                let m = pack.load_mesh(mi as u32, li).unwrap();
                assert_eq!(m.indices, orig.indices);
                assert_eq!(m.positions.len(), orig.positions.len());
                assert_eq!(entry.lods[li].vcount as usize, orig.positions.len());
                for (p, q) in orig.positions.iter().zip(&m.positions) {
                    for a in 0..3 {
                        assert!((p[a] - q[a]).abs() <= ext[a] / 65535.0 * 0.5 + 1e-6);
                    }
                }
                for (n, k) in orig.normals.iter().zip(&m.normals) {
                    assert!(angle_deg(*n, *k) < 1.0);
                }
            }
        }
        assert!(matches!(pack.load_mesh(4, 0), Err(PackError::MeshIndex(4))));
        assert!(matches!(
            pack.load_mesh(0, 2),
            Err(PackError::LodIndex { .. })
        ));
        assert_eq!(
            pack.load_mesh_clamped(0, 9).unwrap().indices,
            meshes[0][1].indices
        );

        // Same results from a leaked 'static slice and from an Arc.
        let leaked: &'static [u8] = Box::leak(bytes.clone().into_boxed_slice());
        let p2 = Pack::from_static(leaked).unwrap();
        assert_eq!(p2.load_mesh(2, 1).unwrap(), pack.load_mesh(2, 1).unwrap());
        let p3 = Pack::from_arc(Arc::from(bytes)).unwrap();
        assert_eq!(p3.content().unwrap(), content);
    }

    #[test]
    fn writer_rejects_empty_lods() {
        let mut w = PackWriter::new();
        assert!(w.add_mesh(&[]).is_err());
        // Empty pack is valid.
        let bytes = w.to_bytes().unwrap();
        let p = Pack::from_vec(bytes).unwrap();
        assert_eq!(p.mesh_count(), 0);
        assert_eq!(p.content().unwrap(), Content::default());
    }

    #[test]
    fn malformed_packs_never_panic() {
        let (bytes, _, _) = build_pack();
        assert!(matches!(
            Pack::from_vec(vec![]),
            Err(PackError::Truncated(_))
        ));
        assert!(matches!(
            Pack::from_vec(b"NOPE\x01\0\0\0\0\0\0\0".to_vec()),
            Err(PackError::BadMagic)
        ));
        // Older and newer formats are refused.
        for bad in [VERSION - 1, VERSION + 1] {
            let mut v = bytes.clone();
            v[4..8].copy_from_slice(&bad.to_le_bytes());
            assert!(matches!(
                Pack::from_vec(v),
                Err(PackError::UnsupportedVersion(x)) if x == bad
            ));
        }
        let mut v = bytes.clone();
        v[8..12].copy_from_slice(&u32::MAX.to_le_bytes());
        assert!(matches!(
            Pack::from_vec(v),
            Err(PackError::TooManySections(_))
        ));
        let mut v = bytes.clone();
        v[8..12].copy_from_slice(&500u32.to_le_bytes());
        let _ = Pack::from_vec(v); // garbage table: any result, no panic
                                   // Section offset overflow.
        let mut v = bytes.clone();
        v[12 + 8..12 + 16].copy_from_slice(&u64::MAX.to_le_bytes());
        assert!(matches!(
            Pack::from_vec(v),
            Err(PackError::SectionOutOfBounds { .. })
        ));
        // Hostile raw_len on CONTENT: open succeeds (lazy), content() errors.
        let mut v = bytes.clone();
        v[12 + 24..12 + 32].copy_from_slice(&u64::MAX.to_le_bytes());
        let p = Pack::from_vec(v).unwrap();
        assert!(p.content().is_err());
        // Missing section: rename MESHDATA tag.
        let mut v = bytes.clone();
        v[12 + 64..12 + 72].copy_from_slice(b"XXXXXXXX");
        assert!(matches!(
            Pack::from_vec(v),
            Err(PackError::MissingSection("MESHDATA"))
        ));

        // Every truncation.
        for cut in 0..bytes.len() {
            let r = Pack::from_vec(bytes[..cut].to_vec());
            assert!(r.is_err(), "truncated at {cut} should fail");
        }
        // Single-byte corruption anywhere: may succeed or fail, must not panic.
        let mut rng = Rng(5);
        for _ in 0..3000 {
            let mut v = bytes.clone();
            let i = (rng.next() % v.len() as u64) as usize;
            v[i] ^= 1 << (rng.next() % 8);
            if let Ok(p) = Pack::from_vec(v) {
                let _ = p.content();
                for m in 0..p.mesh_count() as u32 {
                    let _ = p.load_mesh(m, 0);
                    let _ = p.load_mesh(m, 1);
                }
            }
        }
        // Random garbage after a valid header.
        for seed in 1..200u64 {
            let mut rng = Rng(seed);
            let mut v = b"ATLP\x01\0\0\0\x03\0\0\0".to_vec();
            v.extend((0..(rng.next() % 400)).map(|_| rng.next() as u8));
            let _ = Pack::from_vec(v);
        }
    }

    #[test]
    fn corrupted_mesh_blob_is_an_error() {
        let (bytes, _, _) = build_pack();
        let p = Pack::from_vec(bytes.clone()).unwrap();
        let md = p
            .sections()
            .iter()
            .find(|s| s.tag == TAG_MESHDATA)
            .unwrap()
            .offset as usize;
        let l0 = p.mesh_toc()[0].lods[0];
        let mut v = bytes;
        // Overwrite the whole first compressed block: decompression must fail cleanly.
        for b in &mut v[md + l0.offset as usize..md + (l0.offset + l0.len) as usize] {
            *b = 0xFF;
        }
        let p = Pack::from_vec(v).unwrap();
        assert!(p.load_mesh(0, 0).is_err());
        assert!(p.load_mesh(1, 0).is_ok());
    }

    #[test]
    fn decode_rejects_bad_blobs() {
        let aabb = Aabb::EMPTY;
        assert!(decode_mesh(&[0; 10], 1, 0, &aabb).is_err()); // wrong size
                                                              // 3 vertices, 3 indices but index 7 out of range.
        let mut blob = vec![0u8; 3 * 8];
        blob.extend_from_slice(&[0, 0, 1, 0, 7, 0]);
        assert!(matches!(
            decode_mesh(&blob, 3, 3, &aabb),
            Err(PackError::InvalidMesh(_))
        ));
    }
}

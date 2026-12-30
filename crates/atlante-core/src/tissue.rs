//! What a surface is made of: picks the texture, colour and gloss of the
//! realistic 3D look.

use crate::System;
use serde::{Deserialize, Serialize};

/// Main tissue of a mesh (one byte in the pack's mesh table).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[repr(u8)]
pub enum Tissue {
    /// Secondary tissue: tendon.
    Muscle = 0,
    /// Tendons, ligaments, fasciae, capsules.
    Tendon = 1,
    /// Secondary tissue: cartilage.
    Bone = 2,
    Cartilage = 3,
    Vessel = 4,
    Nerve = 5,
    Organ = 6,
    Skin = 7,
    /// Secondary tissue: inner (cut) side.
    Brain = 8,
    /// Secondary tissue: root.
    Tooth = 9,
    /// Wet, smooth linings: mucosae, bursae, eye.
    Mucosa = 10,
    /// Lobulated yellow fat: omentum, mesenteries, fat pads.
    Fat = 11,
    /// Lobulated glands: pancreas, salivary glands, thymus.
    Gland = 12,
    /// Gut wall under its serous coat: vessels that branch around the tube.
    Serosa = 13,
    /// Smooth organs in a thin capsule: liver, spleen, kidney, thyroid.
    Capsule = 14,
    /// Lung under the pleura: polygonal lobules.
    Lung = 15,
    /// Nervous tissue without surface vessels: tracts, nuclei, cut faces.
    WhiteMatter = 16,
    /// Heart muscle with the fat of its grooves.
    Myocardium = 17,
    /// Back of the tongue: papillae.
    Tongue = 18,
    /// Spongy bone, marrow, cut kidney medulla: fine open mesh.
    Marrow = 19,
    /// Mucosa of the vagina with its transverse rugae. Secondary tissue: the
    /// fibromuscular coat on the outside.
    Vagina = 20,
    /// Skin of the vulva and around the anus. Secondary tissue: the darker
    /// pigment, which fades out before the borders with the other regions.
    GenitalSkin = 21,
}

impl Tissue {
    pub const ALL: [Tissue; 22] = [
        Tissue::Muscle,
        Tissue::Tendon,
        Tissue::Bone,
        Tissue::Cartilage,
        Tissue::Vessel,
        Tissue::Nerve,
        Tissue::Organ,
        Tissue::Skin,
        Tissue::Brain,
        Tissue::Tooth,
        Tissue::Mucosa,
        Tissue::Fat,
        Tissue::Gland,
        Tissue::Serosa,
        Tissue::Capsule,
        Tissue::Lung,
        Tissue::WhiteMatter,
        Tissue::Myocardium,
        Tissue::Tongue,
        Tissue::Marrow,
        Tissue::Vagina,
        Tissue::GenitalSkin,
    ];

    pub fn from_u8(v: u8) -> Option<Tissue> {
        Self::ALL.get(v as usize).copied()
    }

    /// Used when a mesh does not say (packs of format 1, test scenes).
    pub fn for_system(s: System) -> Tissue {
        match s {
            System::Ossa => Tissue::Bone,
            System::Muscoli => Tissue::Muscle,
            System::Legamenti => Tissue::Tendon,
            System::Nervi => Tissue::Nerve,
            System::Arterie | System::Vene | System::Linfatico => Tissue::Vessel,
            System::Organi => Tissue::Organ,
            System::Regioni => Tissue::Skin,
        }
    }

    /// Fibrous tissues have texture coordinates that follow the fibres; the
    /// others are projected from the three axes in the shader.
    pub fn is_fibrous(self) -> bool {
        matches!(self, Tissue::Muscle | Tissue::Tendon | Tissue::Nerve)
    }

    /// Side of one texture tile, metres.
    pub fn tile(self) -> f32 {
        match self {
            Tissue::Nerve => 0.016,
            Tissue::Tendon => 0.028,
            _ => 0.040,
        }
    }
}

/// Texture coordinates in tiles are stored as `i16 / 32767 * UV_RANGE`.
pub const UV_RANGE: f32 = 32.0;

/// Per-vertex surface data. Two overlapping UV maps (front and back of the
/// structure) are cross-faded, so no seam shows and no vertex is split.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq)]
pub struct SurfaceVertex {
    /// Front map (u, v), back map (u, v); v runs along the fibres.
    pub uv: [i16; 4],
    /// 255 = front map only, 0 = back map only.
    pub front: u8,
    /// Share of the secondary tissue (tendon on a muscle, ...).
    pub second: u8,
}

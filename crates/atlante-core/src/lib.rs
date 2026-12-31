//! Atlante core: domain model, ATLP pack format (read + write), search and
//! geometry helpers. No platform-specific dependencies.
//!
//! See `docs/DESIGN.md` §4–7 for the binding formats.

pub mod curated;
pub mod geometry;
pub mod model;
pub mod pack;
pub mod search;
pub mod tissue;

pub use geometry::{Aabb, Ray};
pub use model::{
    normalize_key, Attachment, AttachmentKind, Body, Content, Credit, GlossaryEntry, Joint,
    Movement, MovementRef, MuscleCard, Role, Side, Structure, StructureId, System,
};
pub use pack::{LodEntry, MeshData, MeshEntry, Pack, PackError, PackWriter};
pub use search::{SearchHit, SearchIndex, SearchTarget};
pub use tissue::{SurfaceVertex, Tissue};

/// Re-exported so dependants use the same glam version.
pub use glam;

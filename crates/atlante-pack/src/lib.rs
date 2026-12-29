//! Atlante packer (desktop-only build tool): turns the raw Blender export
//! (`build-data/raw`) plus curated data into `assets/atlante.pack`
//! (DESIGN.md §5–7). The binary `atlante-pack` exposes `build` and `info`.

pub mod build;
pub mod classify;
pub mod fixes;
pub mod info;
pub mod keys;
pub mod layers;
pub mod mesh;
pub mod meshless;
pub mod names_it;
pub mod raw;
pub mod split;
pub mod ta2;
pub mod text;
pub mod uv;

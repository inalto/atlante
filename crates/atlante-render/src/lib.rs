//! Atlante 3D renderer (DESIGN.md §8), built on wgpu 30.
//!
//! * One vertex buffer + one `u32` index buffer for the whole scene; each
//!   vertex carries its object id. Per-object parameters (tint, visible /
//!   ghost / hidden, selected, hovered, role highlight) live in a small RGBA8
//!   data texture read with `textureLoad`, so state changes only rewrite
//!   texels. No storage buffers and no optional features: WebGL2 / GLES3
//!   downlevel limits are enough.
//! * Passes: radial background → opaque → clear media of the eye → ghost (≈12 % alpha + fresnel, no
//!   depth write) → selection double rim (inverted hull, dark outer + white
//!   inner, constant width in screen space).
//! * Stylised "scientific plate" shading: half-Lambert with warm key, cool
//!   fill and cool rim lights fixed to the camera, hemispheric ambient, mild
//!   filmic tonemap, sRGB output for both sRGB and linear surface formats.
//! * Optional realistic look ([`SceneRenderer::set_realistic`]): natural
//!   colours, tissue textures with bump and roughness, studio reflections;
//!   fibrous tissues use the pack's fibre-aligned UVs, the others are
//!   projected from the three axes.
//! * [`OrbitCamera`]: turntable camera with orbit / pan / zoom-to-cursor and
//!   450 ms animated framing that respects panels covering the viewport.
//! * CPU picking against per-object AABBs, per-chunk AABBs, then triangles.
//!
//! Typical frame:
//! ```ignore
//! renderer.prepare(&queue);
//! renderer.render(&mut encoder, &view, (w, h), &viewport, &camera, &Background::dark());
//! // then draw the UI on top with LoadOp::Load
//! ```

pub mod camera;
pub mod material;
pub mod renderer;
pub mod scene;
pub mod synthetic;

pub use camera::{Insets, OrbitCamera, ViewPreset, Viewport};
pub use material::is_face_part;
pub use renderer::{
    request_headless_device, Background, OutlineColors, RenderError, SceneRenderer,
};
pub use scene::{ObjectKind, ObjectState, Occlusion, Scene, SceneBuilder, Visibility};

/// Re-exported so dependants use the same wgpu version.
pub use wgpu;

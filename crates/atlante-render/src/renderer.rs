//! GPU side: buffers, data texture, pipelines and the frame passes
//! (background → opaque → clear media of the eye → ghost depth → ghost colour (nearest layer) →
//! selection double rim).

use crate::camera::{OrbitCamera, Viewport};
use crate::material::Textures;
use crate::scene::{ObjectState, Scene, SceneBuilder, Visibility, TEXTURE_WIDTH};
use atlante_core::glam::Mat4;
use atlante_core::{Aabb, Content, Pack, StructureId};
use bytemuck::{Pod, Zeroable};
use std::ops::Range;
use wgpu::util::DeviceExt;

/// Format of the internal depth buffer (reverse Z; stencil marks the selection).
pub const DEPTH_FORMAT: wgpu::TextureFormat = wgpu::TextureFormat::Depth24PlusStencil8;
/// Base ghost opacity (the fresnel edge adds to it).
pub const GHOST_ALPHA: f32 = 0.12;
/// Selection outline widths in logical pixels: white inner rim and dark
/// outer rim (docs/research/ux.md: 2 px white + 1.5 px #06262B).
pub const OUTLINE_INNER_PX: f32 = 2.0;
pub const OUTLINE_OUTER_PX: f32 = 1.5;
/// sRGB colour of the outer (dark) rim.
pub const OUTLINE_DARK: [f32; 3] = [
    0x06 as f32 / 255.0,
    0x26 as f32 / 255.0,
    0x2B as f32 / 255.0,
];

/// sRGB colour of the inner rim by default (white).
pub const OUTLINE_LIGHT: [f32; 3] = [1.0, 1.0, 1.0];

/// Colours of the double selection outline, sRGB 0..1: `inner` is the rim
/// next to the silhouette, `outer` the thin rim around it. Two rims of
/// opposite lightness keep the outline visible on any background and on any
/// tint of the selected structure.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct OutlineColors {
    pub inner: [f32; 3],
    pub outer: [f32; 3],
}

impl Default for OutlineColors {
    fn default() -> Self {
        Self {
            inner: OUTLINE_LIGHT,
            outer: OUTLINE_DARK,
        }
    }
}

/// Radial-gradient background, colours in sRGB 0..1.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Background {
    pub inner: [f32; 3],
    pub outer: [f32; 3],
    /// Gradient centre in viewport uv (0..1, y down).
    pub center: [f32; 2],
    /// Radius in units of viewport height.
    pub radius: f32,
}

fn hex(c: u32) -> [f32; 3] {
    [
        ((c >> 16) & 0xFF) as f32 / 255.0,
        ((c >> 8) & 0xFF) as f32 / 255.0,
        (c & 0xFF) as f32 / 255.0,
    ]
}

impl Background {
    /// Dark theme: #243039 centre → #0F1418 edge.
    pub fn dark() -> Self {
        Self {
            inner: hex(0x243039),
            outer: hex(0x0F1418),
            center: [0.5, 0.42],
            radius: 0.95,
        }
    }

    /// Light theme: #CBD2D8 → #AEB8C0 (mid-tone on purpose: bone on white is 1.1:1).
    pub fn light() -> Self {
        Self {
            inner: hex(0xCBD2D8),
            outer: hex(0xAEB8C0),
            center: [0.5, 0.42],
            radius: 0.95,
        }
    }
}

impl Default for Background {
    fn default() -> Self {
        Self::dark()
    }
}

/// Errors of the headless helpers.
#[derive(Debug)]
pub enum RenderError {
    /// [`SceneRenderer::render_to_rgba`] needs an RGBA8/BGRA8 renderer.
    UnsupportedFormat(wgpu::TextureFormat),
    /// Read-back failed.
    Readback(String),
}

impl std::fmt::Display for RenderError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            RenderError::UnsupportedFormat(fmt) => write!(f, "unsupported target format {fmt:?}"),
            RenderError::Readback(m) => write!(f, "read-back failed: {m}"),
        }
    }
}

impl std::error::Error for RenderError {}

#[repr(C)]
#[derive(Debug, Clone, Copy, Pod, Zeroable)]
struct Vertex {
    position: [f32; 3],
    normal: [i8; 4],
    /// Object id (16 bits) | front-map weight (8) | secondary tissue (8).
    object: u32,
    uv: [i16; 4],
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Pod, Zeroable)]
struct Globals {
    view_proj: [[f32; 4]; 4],
    view: [[f32; 4]; 4],
    eye: [f32; 4],
    viewport: [f32; 4],
    params: [f32; 4],
    bg_inner: [f32; 4],
    bg_outer: [f32; 4],
    bg_center: [f32; 4],
    materials: [[[f32; 4]; 4]; crate::material::LOOKS],
}

#[repr(C)]
#[derive(Debug, Clone, Copy, Pod, Zeroable)]
struct PassParams {
    mode: [f32; 4],
    color: [f32; 4],
}

/// Uniform buffer layout: globals at 0, then from `PASS_START` one
/// `PassParams` block every
/// `PASS_STRIDE` bytes (256 = the largest allowed uniform offset alignment).
const PASS_STRIDE: u64 = 256;
const PASS_COUNT: usize = 6;
const PASS_START: u64 = (std::mem::size_of::<Globals>() as u64).next_multiple_of(PASS_STRIDE);
const UNIFORM_SIZE: u64 = PASS_START + PASS_STRIDE * PASS_COUNT as u64;

fn srgb_to_linear(c: f32) -> f32 {
    if c <= 0.04045 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    }
}

fn lin3(c: [f32; 3], a: f32) -> [f32; 4] {
    [
        srgb_to_linear(c[0]),
        srgb_to_linear(c[1]),
        srgb_to_linear(c[2]),
        a,
    ]
}

struct Targets {
    size: (u32, u32),
    msaa: Option<wgpu::TextureView>,
    depth: wgpu::TextureView,
}

struct Geometry {
    vertices: wgpu::Buffer,
    indices: wgpu::Buffer,
    /// `0..index_count`.
    full: Range<u32>,
}

#[derive(Default)]
struct RunCache {
    version: u64,
    opaque: Option<Vec<Range<u32>>>,
    clear: Option<Vec<Range<u32>>>,
    ghost: Option<Vec<Range<u32>>>,
    outline: Option<Vec<Range<u32>>>,
    any_ghost: bool,
    any_outline: bool,
}

/// The 3D scene renderer. Owns the [`Scene`] (geometry + per-structure
/// state); state setters only rewrite texels of the object data texture,
/// flushed by [`SceneRenderer::prepare`].
pub struct SceneRenderer {
    device: wgpu::Device,
    format: wgpu::TextureFormat,
    sample_count: u32,
    manual_srgb: bool,
    bg_pipeline: wgpu::RenderPipeline,
    opaque_pipeline: wgpu::RenderPipeline,
    clear_pipeline: wgpu::RenderPipeline,
    ghost_pipeline: wgpu::RenderPipeline,
    ghost_depth_pipeline: wgpu::RenderPipeline,
    outline_pipeline: wgpu::RenderPipeline,
    mark_pipeline: wgpu::RenderPipeline,
    group0_layout: wgpu::BindGroupLayout,
    uniforms: wgpu::Buffer,
    group0: wgpu::BindGroup,
    pass_groups: Vec<wgpu::BindGroup>,
    object_texture: wgpu::Texture,
    materials: Textures,
    materials_loaded: bool,
    realistic: bool,
    sampler: wgpu::Sampler,
    geometry: Option<Geometry>,
    uploaded_geometry: u64,
    targets: Option<Targets>,
    scene: Scene,
    runs: RunCache,
    /// Physical pixels per logical pixel (scales outline widths).
    pub pixels_per_point: f32,
    /// Ghosts show only their nearest layer: a depth-only pre-pass of the
    /// ghosts, then their colour where they are nearest. Without it the
    /// unsorted translucent layers pile up (ribs, abdominal wall, organs…
    /// in front of a revealed diaphragm become a grey fog whose look
    /// depends on draw order). On by default; costs one depth-only draw of
    /// the ghosts.
    pub ghost_nearest_layer: bool,
    /// Selection outline colours (default white inside, #06262B outside).
    outline_colors: OutlineColors,
}

impl SceneRenderer {
    /// Creates the pipelines for `target_format` and `sample_count` (1 or 4).
    /// Only WebGL2-level downlevel limits are needed.
    pub fn new(
        device: &wgpu::Device,
        _queue: &wgpu::Queue,
        target_format: wgpu::TextureFormat,
        sample_count: u32,
    ) -> Self {
        let sample_count = if sample_count >= 4 { 4 } else { 1 };
        let shader = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("atlante scene shader"),
            source: wgpu::ShaderSource::Wgsl(include_str!("scene.wgsl").into()),
        });
        let group0_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("atlante globals"),
            entries: &[
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: wgpu::BufferSize::new(
                            std::mem::size_of::<Globals>() as u64
                        ),
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 1,
                    visibility: wgpu::ShaderStages::VERTEX,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: false },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2Array,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 3,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2Array,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 4,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                wgpu::BindGroupLayoutEntry {
                    binding: 5,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
            ],
        });
        let group1_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("atlante pass"),
            entries: &[wgpu::BindGroupLayoutEntry {
                binding: 0,
                visibility: wgpu::ShaderStages::VERTEX_FRAGMENT,
                ty: wgpu::BindingType::Buffer {
                    ty: wgpu::BufferBindingType::Uniform,
                    has_dynamic_offset: false,
                    min_binding_size: wgpu::BufferSize::new(
                        std::mem::size_of::<PassParams>() as u64
                    ),
                },
                count: None,
            }],
        });
        let layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("atlante layout"),
            bind_group_layouts: &[Some(&group0_layout), Some(&group1_layout)],
            immediate_size: 0,
        });
        let uniforms = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("atlante uniforms"),
            size: UNIFORM_SIZE,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });
        let pass_groups = (0..PASS_COUNT)
            .map(|i| {
                device.create_bind_group(&wgpu::BindGroupDescriptor {
                    label: Some("atlante pass params"),
                    layout: &group1_layout,
                    entries: &[wgpu::BindGroupEntry {
                        binding: 0,
                        resource: wgpu::BindingResource::Buffer(wgpu::BufferBinding {
                            buffer: &uniforms,
                            offset: PASS_START + PASS_STRIDE * i as u64,
                            size: wgpu::BufferSize::new(std::mem::size_of::<PassParams>() as u64),
                        }),
                    }],
                })
            })
            .collect();

        let vertex_layout = wgpu::VertexBufferLayout {
            array_stride: std::mem::size_of::<Vertex>() as u64,
            step_mode: wgpu::VertexStepMode::Vertex,
            attributes: &wgpu::vertex_attr_array![0 => Float32x3, 1 => Snorm8x4, 2 => Uint32, 3 => Snorm16x4],
        };
        let multisample = wgpu::MultisampleState {
            count: sample_count,
            mask: !0,
            alpha_to_coverage_enabled: false,
        };
        let depth = |write: bool, compare: wgpu::CompareFunction, stencil: wgpu::StencilState| {
            Some(wgpu::DepthStencilState {
                format: DEPTH_FORMAT,
                depth_write_enabled: Some(write),
                depth_compare: Some(compare),
                stencil,
                bias: wgpu::DepthBiasState::default(),
            })
        };
        let stencil =
            |compare: wgpu::CompareFunction, pass_op: wgpu::StencilOperation, write: u32| {
                let face = wgpu::StencilFaceState {
                    compare,
                    fail_op: wgpu::StencilOperation::Keep,
                    depth_fail_op: wgpu::StencilOperation::Keep,
                    pass_op,
                };
                wgpu::StencilState {
                    front: face,
                    back: face,
                    read_mask: 0xFF,
                    write_mask: write,
                }
            };
        let mesh_pipeline = |label: &str,
                             fs: &str,
                             cull: Option<wgpu::Face>,
                             blend: Option<wgpu::BlendState>,
                             depth_stencil: Option<wgpu::DepthStencilState>,
                             write_mask: wgpu::ColorWrites| {
            device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
                label: Some(label),
                layout: Some(&layout),
                vertex: wgpu::VertexState {
                    module: &shader,
                    entry_point: Some("vs_main"),
                    compilation_options: Default::default(),
                    buffers: &[Some(vertex_layout.clone())],
                },
                primitive: wgpu::PrimitiveState {
                    topology: wgpu::PrimitiveTopology::TriangleList,
                    front_face: wgpu::FrontFace::Ccw,
                    cull_mode: cull,
                    ..Default::default()
                },
                depth_stencil,
                multisample,
                fragment: Some(wgpu::FragmentState {
                    module: &shader,
                    entry_point: Some(fs),
                    compilation_options: Default::default(),
                    targets: &[Some(wgpu::ColorTargetState {
                        format: target_format,
                        blend,
                        write_mask,
                    })],
                }),
                multiview_mask: None,
                cache: None,
            })
        };
        use wgpu::{ColorWrites, CompareFunction as Cmp, StencilOperation as Op};
        let no_stencil = wgpu::StencilState::default();
        // Opaque: two-sided (the shader flips normals towards the viewer).
        let opaque_pipeline = mesh_pipeline(
            "atlante opaque",
            "fs_opaque",
            None,
            None,
            depth(true, Cmp::Greater, no_stencil.clone()),
            ColorWrites::ALL,
        );
        // Cornea, lens…: a film of reflections over what is behind them. They
        // are few, nested and almost colourless, so their order is free.
        let clear_pipeline = mesh_pipeline(
            "atlante clear",
            "fs_clear",
            Some(wgpu::Face::Back),
            Some(wgpu::BlendState::PREMULTIPLIED_ALPHA_BLENDING),
            depth(false, Cmp::Greater, no_stencil.clone()),
            ColorWrites::ALL,
        );
        // Ghost colour: GreaterEqual so that, after the depth pre-pass, only
        // the nearest ghost surface of each pixel is blended (reverse Z;
        // positions are @invariant so both passes produce equal depths).
        let ghost_pipeline = mesh_pipeline(
            "atlante ghost",
            "fs_ghost",
            Some(wgpu::Face::Back),
            Some(wgpu::BlendState::ALPHA_BLENDING),
            depth(false, Cmp::GreaterEqual, no_stencil.clone()),
            ColorWrites::ALL,
        );
        let ghost_depth_pipeline = mesh_pipeline(
            "atlante ghost depth",
            "fs_outline",
            Some(wgpu::Face::Back),
            None,
            depth(true, Cmp::Greater, no_stencil.clone()),
            ColorWrites::empty(),
        );
        // Selection: mark the whole silhouette of the selected objects in
        // the stencil buffer, then draw the expanded hulls (dark, then
        // white) only outside it. Depth is ignored so the rim also shows
        // against touching neighbours and through occluders.
        let mark_pipeline = mesh_pipeline(
            "atlante selection mark",
            "fs_outline",
            None,
            None,
            depth(false, Cmp::Always, stencil(Cmp::Always, Op::Replace, 0xFF)),
            ColorWrites::empty(),
        );
        let outline_pipeline = mesh_pipeline(
            "atlante outline",
            "fs_outline",
            None,
            None,
            depth(false, Cmp::Always, stencil(Cmp::NotEqual, Op::Keep, 0)),
            ColorWrites::ALL,
        );
        let bg_pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("atlante background"),
            layout: Some(&layout),
            vertex: wgpu::VertexState {
                module: &shader,
                entry_point: Some("vs_background"),
                compilation_options: Default::default(),
                buffers: &[],
            },
            primitive: wgpu::PrimitiveState::default(),
            depth_stencil: depth(false, Cmp::Always, no_stencil),
            multisample,
            fragment: Some(wgpu::FragmentState {
                module: &shader,
                entry_point: Some("fs_background"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format: target_format,
                    blend: None,
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            multiview_mask: None,
            cache: None,
        });

        let object_texture = Self::make_object_texture(device, 1);
        let materials = Textures::placeholder(device);
        let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("atlante materials"),
            address_mode_u: wgpu::AddressMode::Repeat,
            address_mode_v: wgpu::AddressMode::Repeat,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            mipmap_filter: wgpu::MipmapFilterMode::Linear,
            // Fibres seen at a grazing angle; ignored where unsupported.
            anisotropy_clamp: 4,
            ..Default::default()
        });
        let group0 = Self::make_group0(
            device,
            &group0_layout,
            &uniforms,
            &object_texture,
            &materials,
            &sampler,
        );
        Self {
            device: device.clone(),
            format: target_format,
            sample_count,
            manual_srgb: !target_format.is_srgb(),
            bg_pipeline,
            opaque_pipeline,
            clear_pipeline,
            ghost_pipeline,
            ghost_depth_pipeline,
            outline_pipeline,
            mark_pipeline,
            group0_layout,
            uniforms,
            group0,
            pass_groups,
            object_texture,
            materials,
            materials_loaded: false,
            realistic: false,
            sampler,
            geometry: None,
            uploaded_geometry: 0,
            targets: None,
            scene: Scene::default(),
            runs: RunCache::default(),
            pixels_per_point: 1.0,
            ghost_nearest_layer: true,
            outline_colors: OutlineColors::default(),
        }
    }

    fn make_object_texture(device: &wgpu::Device, rows: u32) -> wgpu::Texture {
        device.create_texture(&wgpu::TextureDescriptor {
            label: Some("atlante object data"),
            size: wgpu::Extent3d {
                width: TEXTURE_WIDTH,
                height: rows.max(1),
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        })
    }

    fn make_group0(
        device: &wgpu::Device,
        layout: &wgpu::BindGroupLayout,
        uniforms: &wgpu::Buffer,
        tex: &wgpu::Texture,
        materials: &Textures,
        sampler: &wgpu::Sampler,
    ) -> wgpu::BindGroup {
        let view = tex.create_view(&wgpu::TextureViewDescriptor::default());
        device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("atlante globals"),
            layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: wgpu::BindingResource::Buffer(wgpu::BufferBinding {
                        buffer: uniforms,
                        offset: 0,
                        size: wgpu::BufferSize::new(std::mem::size_of::<Globals>() as u64),
                    }),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::TextureView(&view),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: wgpu::BindingResource::TextureView(&materials.color),
                },
                wgpu::BindGroupEntry {
                    binding: 3,
                    resource: wgpu::BindingResource::TextureView(&materials.surface),
                },
                wgpu::BindGroupEntry {
                    binding: 4,
                    resource: wgpu::BindingResource::TextureView(&materials.reflection),
                },
                wgpu::BindGroupEntry {
                    binding: 5,
                    resource: wgpu::BindingResource::Sampler(sampler),
                },
            ],
        })
    }

    pub fn target_format(&self) -> wgpu::TextureFormat {
        self.format
    }

    pub fn sample_count(&self) -> u32 {
        self.sample_count
    }

    // ------------------------------------------------------------- loading

    /// Loads the whole pack synchronously (see [`SceneBuilder`] to spread
    /// loading over several frames, then [`SceneRenderer::set_scene`]).
    pub fn load(&mut self, pack: &Pack, content: &Content, lod: usize) {
        self.set_scene(Scene::load(pack, content, lod));
    }

    /// Starts an incremental load; drive it with [`SceneBuilder::step_for`]
    /// and hand the result to [`SceneRenderer::set_scene`].
    pub fn builder(content: &Content, lod: usize) -> SceneBuilder {
        SceneBuilder::new(content, lod)
    }

    /// Replaces the scene; GPU buffers are (re)built by the next
    /// [`SceneRenderer::prepare`].
    pub fn set_scene(&mut self, scene: Scene) {
        self.scene = scene;
        self.scene.set_realistic(self.realistic);
        self.uploaded_geometry = 0;
        self.runs = RunCache::default();
    }

    pub fn scene(&self) -> &Scene {
        &self.scene
    }

    /// Direct access to all state setters of [`Scene`].
    pub fn scene_mut(&mut self) -> &mut Scene {
        &mut self.scene
    }

    /// Switches between the flat "scientific plate" look (default) and the
    /// realistic one. The textures are loaded the first time it is needed.
    pub fn set_realistic(&mut self, on: bool) {
        self.realistic = on;
        self.scene.set_realistic(on);
    }

    pub fn realistic(&self) -> bool {
        self.realistic
    }

    fn rebuild_group0(&mut self) {
        self.group0 = Self::make_group0(
            &self.device,
            &self.group0_layout,
            &self.uniforms,
            &self.object_texture,
            &self.materials,
            &self.sampler,
        );
    }

    // ------------------------------------------------------ state shortcuts

    pub fn set_visibility(&mut self, id: StructureId, v: Visibility) {
        self.scene.set_visibility(id, v);
    }

    pub fn visibility(&self, id: StructureId) -> Visibility {
        self.scene.visibility(id)
    }

    pub fn set_tint_override(&mut self, id: StructureId, tint: Option<[f32; 3]>) {
        self.scene.set_tint_override(id, tint);
    }

    pub fn set_highlight(&mut self, id: StructureId, color: Option<[f32; 3]>) {
        self.scene.set_highlight(id, color);
    }

    /// Sets the colours of the selection outline (the app passes its
    /// theme's selection colour for the inner rim).
    pub fn set_outline_colors(&mut self, colors: OutlineColors) {
        self.outline_colors = colors;
    }

    pub fn outline_colors(&self) -> OutlineColors {
        self.outline_colors
    }

    pub fn set_selection(&mut self, ids: &[StructureId]) {
        self.scene.set_selection(ids);
    }

    pub fn set_hover(&mut self, id: Option<StructureId>) {
        self.scene.set_hover(id);
    }

    pub fn show_attachments(&mut self, id: StructureId, show: bool) {
        self.scene.show_attachments(id, show);
    }

    pub fn structure_aabb(&self, id: StructureId) -> Option<Aabb> {
        self.scene.structure_aabb(id)
    }

    pub fn scene_aabb(&self) -> Aabb {
        self.scene.scene_aabb()
    }

    /// CPU picking, see [`Scene::pick`].
    pub fn pick(
        &self,
        camera: &OrbitCamera,
        vp: &Viewport,
        px: f32,
        py: f32,
    ) -> Option<(StructureId, f32)> {
        self.scene.pick(camera, vp, px, py)
    }

    // --------------------------------------------------------------- frame

    /// Uploads new geometry and dirty texels. Call once per frame before
    /// [`SceneRenderer::render`].
    pub fn prepare(&mut self, queue: &wgpu::Queue) {
        if self.realistic && !self.materials_loaded {
            self.materials = Textures::load(&self.device, queue);
            self.materials_loaded = true;
            self.rebuild_group0();
        }
        if self.uploaded_geometry != self.scene.geometry_version() {
            self.upload_geometry();
            self.uploaded_geometry = self.scene.geometry_version();
            let rows = self.scene.texture_rows();
            if self.object_texture.height() != rows.max(1) {
                self.object_texture = Self::make_object_texture(&self.device, rows);
                self.rebuild_group0();
            }
            // Fresh texture: rewrite everything.
            self.scene.take_dirty_rows();
            self.write_rows(queue, 0..rows);
        } else if let Some(rows) = self.scene.take_dirty_rows() {
            self.write_rows(queue, rows);
        }
        if self.runs.version != self.scene.state_version() {
            let s = &self.scene;
            let vis = |st: &ObjectState| st.visibility == Visibility::Visible && !st.clear;
            let clear = |st: &ObjectState| st.visibility == Visibility::Visible && st.clear;
            let ghost = |st: &ObjectState| st.visibility == Visibility::Ghost;
            let outl = |st: &ObjectState| {
                st.visibility != Visibility::Hidden && st.selected && !st.attachment
            };
            let ghost_runs = s.runs(ghost);
            let outline_runs = s.runs(outl);
            self.runs = RunCache {
                version: s.state_version(),
                opaque: s.runs(vis),
                clear: s.runs(clear),
                any_ghost: ghost_runs.as_ref().is_none_or(|r| !r.is_empty()),
                any_outline: outline_runs.as_ref().is_none_or(|r| !r.is_empty()),
                ghost: ghost_runs,
                outline: outline_runs,
            };
        }
    }

    fn write_rows(&self, queue: &wgpu::Queue, rows: Range<u32>) {
        let total = self.scene.texture_rows();
        let rows = rows.start.min(total)..rows.end.min(total);
        if rows.is_empty() {
            return;
        }
        let row_bytes = (TEXTURE_WIDTH * 4) as usize;
        let data =
            &self.scene.texels()[rows.start as usize * row_bytes..rows.end as usize * row_bytes];
        queue.write_texture(
            wgpu::TexelCopyTextureInfo {
                texture: &self.object_texture,
                mip_level: 0,
                origin: wgpu::Origin3d {
                    x: 0,
                    y: rows.start,
                    z: 0,
                },
                aspect: wgpu::TextureAspect::All,
            },
            data,
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(row_bytes as u32),
                rows_per_image: Some(rows.len() as u32),
            },
            wgpu::Extent3d {
                width: TEXTURE_WIDTH,
                height: rows.len() as u32,
                depth_or_array_layers: 1,
            },
        );
    }

    fn upload_geometry(&mut self) {
        let s = &self.scene;
        if s.indices().is_empty() {
            self.geometry = None;
            return;
        }
        let mut verts: Vec<Vertex> = Vec::with_capacity(s.positions().len());
        for (oi, o) in s.objects().iter().enumerate() {
            for v in o.vertices.clone() {
                verts.push(Vertex {
                    position: s.positions()[v as usize],
                    normal: s.packed_normals()[v as usize],
                    object: oi as u32
                        | (s.surface()[v as usize].front as u32) << 16
                        | (s.surface()[v as usize].second as u32) << 24,
                    uv: s.surface()[v as usize].uv,
                });
            }
        }
        let vertices = self
            .device
            .create_buffer_init(&wgpu::util::BufferInitDescriptor {
                label: Some("atlante vertices"),
                contents: bytemuck::cast_slice(&verts),
                usage: wgpu::BufferUsages::VERTEX,
            });
        let indices = self
            .device
            .create_buffer_init(&wgpu::util::BufferInitDescriptor {
                label: Some("atlante indices"),
                contents: bytemuck::cast_slice(s.indices()),
                usage: wgpu::BufferUsages::INDEX,
            });
        self.geometry = Some(Geometry {
            vertices,
            indices,
            full: 0..s.indices().len() as u32,
        });
    }

    fn ensure_targets(&mut self, size: (u32, u32)) {
        if self.targets.as_ref().is_some_and(|t| t.size == size) {
            return;
        }
        let extent = wgpu::Extent3d {
            width: size.0.max(1),
            height: size.1.max(1),
            depth_or_array_layers: 1,
        };
        let make = |label: &str, format: wgpu::TextureFormat| {
            self.device
                .create_texture(&wgpu::TextureDescriptor {
                    label: Some(label),
                    size: extent,
                    mip_level_count: 1,
                    sample_count: self.sample_count,
                    dimension: wgpu::TextureDimension::D2,
                    format,
                    usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
                    view_formats: &[],
                })
                .create_view(&wgpu::TextureViewDescriptor::default())
        };
        self.targets = Some(Targets {
            size,
            msaa: (self.sample_count > 1).then(|| make("atlante msaa", self.format)),
            depth: make("atlante depth", DEPTH_FORMAT),
        });
    }

    /// Records the scene into `encoder`, drawing into `viewport` (pixels) of
    /// `target` (`target_size` pixels, format given at creation). The whole
    /// target is cleared to the outer background colour first, so draw UI
    /// afterwards with `LoadOp::Load`. MSAA and depth buffers are internal
    /// and resized on demand. Call [`SceneRenderer::prepare`] first.
    #[allow(clippy::too_many_arguments)]
    pub fn render(
        &mut self,
        encoder: &mut wgpu::CommandEncoder,
        target: &wgpu::TextureView,
        target_size: (u32, u32),
        viewport: &Viewport,
        camera: &OrbitCamera,
        background: &Background,
    ) {
        let (tw, th) = (target_size.0.max(1), target_size.1.max(1));
        self.ensure_targets((tw, th));
        // Clamp the viewport to the target.
        let x0 = viewport.x.clamp(0.0, tw as f32);
        let y0 = viewport.y.clamp(0.0, th as f32);
        let x1 = (viewport.x + viewport.width).clamp(x0, tw as f32);
        let y1 = (viewport.y + viewport.height).clamp(y0, th as f32);
        let vp = Viewport::new(x0, y0, (x1 - x0).max(1.0), (y1 - y0).max(1.0));
        let empty = x1 - x0 < 1.0 || y1 - y0 < 1.0;

        // Uniforms go through the encoder so several renders per encoder
        // (e.g. thumbnails) each see their own camera.
        let view = camera.view();
        let view_proj: Mat4 = camera.view_proj(&vp);
        let globals = Globals {
            view_proj: view_proj.to_cols_array_2d(),
            view: view.to_cols_array_2d(),
            eye: camera.eye().extend(1.0).to_array(),
            viewport: [vp.x, vp.y, vp.width, vp.height],
            params: [
                if self.manual_srgb { 1.0 } else { 0.0 },
                GHOST_ALPHA,
                (camera.distance * 0.0006).clamp(0.0002, 0.003),
                if self.realistic { 1.0 } else { 0.0 },
            ],
            bg_inner: lin3(background.inner, 1.0),
            bg_outer: lin3(background.outer, 1.0),
            bg_center: [
                background.center[0],
                background.center[1],
                background.radius,
                0.0,
            ],
            materials: crate::material::uniforms(),
        };
        let ppp = self.pixels_per_point.max(0.25);
        let passes = [
            PassParams {
                mode: [0.0; 4],
                color: [0.0; 4],
            },
            PassParams {
                mode: [1.0, 0.0, 0.0, 0.0],
                color: [0.0; 4],
            },
            PassParams {
                mode: [2.0, (OUTLINE_INNER_PX + OUTLINE_OUTER_PX) * ppp, 0.0, 0.0],
                color: lin3(self.outline_colors.outer, 1.0),
            },
            PassParams {
                mode: [2.0, OUTLINE_INNER_PX * ppp, 0.0, 0.0],
                color: lin3(self.outline_colors.inner, 1.0),
            },
            PassParams {
                mode: [3.0, 0.0, 0.0, 0.0],
                color: [0.0; 4],
            },
            PassParams {
                mode: [4.0, 0.0, 0.0, 0.0],
                color: [0.0; 4],
            },
        ];
        let mut bytes = vec![0u8; UNIFORM_SIZE as usize];
        bytes[..std::mem::size_of::<Globals>()].copy_from_slice(bytemuck::bytes_of(&globals));
        for (i, p) in passes.iter().enumerate() {
            let at = PASS_START as usize + PASS_STRIDE as usize * i;
            bytes[at..at + std::mem::size_of::<PassParams>()]
                .copy_from_slice(bytemuck::bytes_of(p));
        }
        let staging = self
            .device
            .create_buffer_init(&wgpu::util::BufferInitDescriptor {
                label: Some("atlante uniforms staging"),
                contents: &bytes,
                usage: wgpu::BufferUsages::COPY_SRC,
            });
        encoder.copy_buffer_to_buffer(&staging, 0, &self.uniforms, 0, UNIFORM_SIZE);

        let targets = self.targets.as_ref().expect("targets created above");
        let outer = lin3(background.outer, 1.0);
        let clear = if self.manual_srgb {
            background.outer
        } else {
            [outer[0], outer[1], outer[2]]
        };
        let (color_view, resolve) = match &targets.msaa {
            Some(m) => (m, Some(target)),
            None => (target, None),
        };
        let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
            label: Some("atlante scene"),
            color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                view: color_view,
                depth_slice: None,
                resolve_target: resolve,
                ops: wgpu::Operations {
                    load: wgpu::LoadOp::Clear(wgpu::Color {
                        r: clear[0] as f64,
                        g: clear[1] as f64,
                        b: clear[2] as f64,
                        a: 1.0,
                    }),
                    store: wgpu::StoreOp::Store,
                },
            })],
            depth_stencil_attachment: Some(wgpu::RenderPassDepthStencilAttachment {
                view: &targets.depth,
                depth_ops: Some(wgpu::Operations {
                    load: wgpu::LoadOp::Clear(0.0),
                    store: wgpu::StoreOp::Discard,
                }),
                stencil_ops: Some(wgpu::Operations {
                    load: wgpu::LoadOp::Clear(0),
                    store: wgpu::StoreOp::Discard,
                }),
            }),
            timestamp_writes: None,
            occlusion_query_set: None,
            multiview_mask: None,
        });
        if empty {
            return;
        }
        pass.set_viewport(vp.x, vp.y, vp.width, vp.height, 0.0, 1.0);
        pass.set_scissor_rect(
            vp.x as u32,
            vp.y as u32,
            (vp.width as u32).min(tw - vp.x as u32).max(1),
            (vp.height as u32).min(th - vp.y as u32).max(1),
        );
        pass.set_bind_group(0, &self.group0, &[]);
        pass.set_bind_group(1, &self.pass_groups[0], &[]);
        pass.set_pipeline(&self.bg_pipeline);
        pass.draw(0..3, 0..1);

        self.draw_meshes(&mut pass);
        // Restore a full-target scissor before the pass ends: the GL backend
        // resolves MSAA with a framebuffer blit, which honours the scissor,
        // so a sub-rectangle scissor would leave the rest of the target
        // unresolved (seen on Intel GL).
        pass.set_viewport(0.0, 0.0, tw as f32, th as f32, 0.0, 1.0);
        pass.set_scissor_rect(0, 0, tw, th);
    }

    fn draw_meshes(&self, pass: &mut wgpu::RenderPass<'_>) {
        let Some(geo) = &self.geometry else { return };
        if self.uploaded_geometry != self.scene.geometry_version() {
            return; // prepare() not called since set_scene
        }
        pass.set_vertex_buffer(0, geo.vertices.slice(..));
        pass.set_index_buffer(geo.indices.slice(..), wgpu::IndexFormat::Uint32);
        let full = std::slice::from_ref(&geo.full);
        let draw = |pass: &mut wgpu::RenderPass<'_>, runs: &Option<Vec<Range<u32>>>| {
            let list: &[Range<u32>] = runs.as_deref().unwrap_or(full);
            for r in list {
                pass.draw_indexed(r.clone(), 0, 0..1);
            }
        };
        pass.set_pipeline(&self.opaque_pipeline);
        draw(pass, &self.runs.opaque);
        if self.runs.clear.as_ref().is_none_or(|r| !r.is_empty()) {
            pass.set_bind_group(1, &self.pass_groups[5], &[]);
            pass.set_pipeline(&self.clear_pipeline);
            draw(pass, &self.runs.clear);
        }
        if self.runs.any_ghost {
            pass.set_bind_group(1, &self.pass_groups[1], &[]);
            if self.ghost_nearest_layer {
                pass.set_pipeline(&self.ghost_depth_pipeline);
                draw(pass, &self.runs.ghost);
            }
            pass.set_pipeline(&self.ghost_pipeline);
            draw(pass, &self.runs.ghost);
        }
        if self.runs.any_outline {
            pass.set_stencil_reference(1);
            pass.set_pipeline(&self.mark_pipeline);
            pass.set_bind_group(1, &self.pass_groups[4], &[]);
            draw(pass, &self.runs.outline);
            pass.set_pipeline(&self.outline_pipeline);
            pass.set_bind_group(1, &self.pass_groups[2], &[]);
            draw(pass, &self.runs.outline);
            pass.set_bind_group(1, &self.pass_groups[3], &[]);
            draw(pass, &self.runs.outline);
        }
    }

    /// Headless render: draws into an offscreen texture of `size` and reads
    /// it back as tightly packed RGBA8 (sRGB) rows, top row first. The
    /// renderer must have been created with an RGBA8 or BGRA8 format.
    /// Blocks until the GPU is done.
    pub fn render_to_rgba(
        &mut self,
        queue: &wgpu::Queue,
        size: (u32, u32),
        viewport: &Viewport,
        camera: &OrbitCamera,
        background: &Background,
    ) -> Result<Vec<u8>, RenderError> {
        use wgpu::TextureFormat as F;
        let swap = match self.format {
            F::Rgba8Unorm | F::Rgba8UnormSrgb => false,
            F::Bgra8Unorm | F::Bgra8UnormSrgb => true,
            f => return Err(RenderError::UnsupportedFormat(f)),
        };
        let (w, h) = (size.0.max(1), size.1.max(1));
        let tex = self.device.create_texture(&wgpu::TextureDescriptor {
            label: Some("atlante offscreen"),
            size: wgpu::Extent3d {
                width: w,
                height: h,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: self.format,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        let view = tex.create_view(&wgpu::TextureViewDescriptor::default());
        self.prepare(queue);
        let mut encoder = self
            .device
            .create_command_encoder(&wgpu::CommandEncoderDescriptor {
                label: Some("atlante offscreen"),
            });
        self.render(&mut encoder, &view, (w, h), viewport, camera, background);
        let row = w * 4;
        let padded =
            row.div_ceil(wgpu::COPY_BYTES_PER_ROW_ALIGNMENT) * wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let readback = self.device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("atlante readback"),
            size: padded as u64 * h as u64,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });
        encoder.copy_texture_to_buffer(
            wgpu::TexelCopyTextureInfo {
                texture: &tex,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            wgpu::TexelCopyBufferInfo {
                buffer: &readback,
                layout: wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(padded),
                    rows_per_image: Some(h),
                },
            },
            wgpu::Extent3d {
                width: w,
                height: h,
                depth_or_array_layers: 1,
            },
        );
        queue.submit([encoder.finish()]);
        let (tx, rx) = std::sync::mpsc::channel();
        readback.map_async(wgpu::MapMode::Read, .., move |r| {
            let _ = tx.send(r);
        });
        self.device
            .poll(wgpu::PollType::wait_indefinitely())
            .map_err(|e| RenderError::Readback(e.to_string()))?;
        rx.recv()
            .map_err(|e| RenderError::Readback(e.to_string()))?
            .map_err(|e| RenderError::Readback(e.to_string()))?;
        let mut out = Vec::with_capacity((row * h) as usize);
        {
            let data = readback
                .get_mapped_range(..)
                .map_err(|e| RenderError::Readback(e.to_string()))?;
            for y in 0..h as usize {
                let start = y * padded as usize;
                out.extend_from_slice(&data[start..start + row as usize]);
            }
        }
        readback.unmap();
        if swap {
            for px in out.as_chunks_mut::<4>().0 {
                px.swap(0, 2);
            }
        }
        Ok(out)
    }
}

/// Creates a headless device: tries a high-performance adapter, then the
/// software fallback adapter. Requests only WebGL2-level downlevel limits
/// (raised to what the adapter supports) and no optional features.
/// Returns `None` if no adapter or device is available.
pub async fn request_headless_device() -> Option<(wgpu::Adapter, wgpu::Device, wgpu::Queue)> {
    let instance =
        wgpu::Instance::new(wgpu::InstanceDescriptor::new_without_display_handle_from_env());
    let mut adapter = None;
    for (power, fallback) in [
        (wgpu::PowerPreference::HighPerformance, false),
        (wgpu::PowerPreference::LowPower, true),
    ] {
        if let Ok(a) = instance
            .request_adapter(&wgpu::RequestAdapterOptions {
                power_preference: power,
                force_fallback_adapter: fallback,
                compatible_surface: None,
                apply_limit_buckets: false,
            })
            .await
        {
            adapter = Some(a);
            break;
        }
    }
    let adapter = adapter?;
    let limits = wgpu::Limits::downlevel_webgl2_defaults().using_resolution(adapter.limits());
    let (device, queue) = adapter
        .request_device(&wgpu::DeviceDescriptor {
            label: Some("atlante headless"),
            required_limits: limits,
            ..Default::default()
        })
        .await
        .ok()?;
    Some((adapter, device, queue))
}

//! Platform-independent application core: owns the egui context, the
//! [`AppState`], the incremental scene loader and the shell state. The
//! windowed loop (`platform.rs`) and the screenshot mode (`shot.rs`) both
//! drive it through [`App::frame`] and draw with [`Gpu`].

use crate::i18n::{t, tf};
use crate::settings::{Persisted, Storage};
use crate::shell::{self, Loading, ShellState};
use crate::state::{AppState, SceneBounds};
use crate::theme::{self, Palette, Tokens};
use atlante_core::{Content, Pack, Role};
use atlante_render::{Background, OutlineColors, Scene, SceneBuilder, SceneRenderer, Visibility};
use std::sync::Arc;
use std::time::Duration;

/// Where the pack comes from.
pub enum PackSource {
    Embedded,
    File(std::path::PathBuf),
}

/// The pack compiled into the binary.
pub static EMBEDDED_PACK: &[u8] = include_bytes!("../../../assets/atlante.pack");

/// Opens the pack: an explicit file, else (desktop) `atlante.pack` next to
/// the executable, else the embedded copy.
pub fn open_pack(explicit: Option<&std::path::Path>) -> Result<(Pack, PackSource), String> {
    if let Some(p) = explicit {
        return Pack::read_file(p)
            .map(|k| (k, PackSource::File(p.to_owned())))
            .map_err(|e| format!("pack {}: {e}", p.display()));
    }
    #[cfg(not(any(target_os = "android", target_os = "ios")))]
    if let Some(p) = std::env::current_exe()
        .ok()
        .and_then(|e| e.parent().map(|d| d.join("atlante.pack")))
        .filter(|p| p.is_file())
    {
        match Pack::read_file(&p) {
            Ok(k) => return Ok((k, PackSource::File(p))),
            Err(e) => log::warn!("{} ignorato: {e}", p.display()),
        }
    }
    Pack::from_static(EMBEDDED_PACK)
        .map(|k| (k, PackSource::Embedded))
        .map_err(|e| format!("pack incorporato: {e}"))
}

/// Default level of detail for this platform.
pub fn default_lod() -> usize {
    if cfg!(any(target_os = "android", target_os = "ios")) {
        1
    } else {
        0
    }
}

/// Realistic tissues by default? On mobile the extra texture reads per pixel
/// have not been measured, so they are opt-in there.
pub fn default_realistic() -> bool {
    !cfg!(any(target_os = "android", target_os = "ios"))
}

/// Default MSAA sample count for this platform.
pub fn default_msaa() -> u32 {
    if cfg!(any(target_os = "android", target_os = "ios")) {
        1
    } else {
        4
    }
}

/// Options of an [`App`].
pub struct AppOptions {
    pub storage: Storage,
    /// Overrides the LOD (else settings, else platform default).
    pub lod: Option<usize>,
    /// Time budget per frame for incremental loading.
    pub load_budget: Duration,
}

impl Default for AppOptions {
    fn default() -> Self {
        Self {
            storage: Storage::platform_default(),
            lod: None,
            load_budget: Duration::from_millis(12),
        }
    }
}

enum Phase {
    Loading(Box<SceneBuilder>),
    /// Scene finished but not yet handed to the renderer.
    Built(Box<Scene>),
    Ready,
}

/// A live change of level of detail: the new scene is decoded a few meshes
/// per frame while the current one stays on screen, then swapped in. The
/// selection, visibility and camera live in [`AppState`], so they survive.
struct Reload {
    lod: usize,
    /// `Loading` while decoding, then `Built` until a renderer takes it.
    phase: Phase,
}

/// Application core.
pub struct App {
    pub ctx: egui::Context,
    pub state: AppState,
    pub shell: ShellState,
    pack: Arc<Pack>,
    phase: Phase,
    storage: Storage,
    load_budget: Duration,
    synced_rev: u64,
    tokens: Option<Tokens>,
    seen_touch: bool,
    /// Level of detail of the scene on screen (or being loaded at start).
    pub lod: usize,
    /// `settings.lod` last acted upon (a change starts a [`Reload`]).
    lod_setting: Option<u8>,
    reload: Option<Reload>,
    started: std::time::Instant,
}

impl App {
    pub fn new(pack: Pack, opts: AppOptions) -> Result<Self, String> {
        let content: Content = pack
            .content()
            .map_err(|e| format!("contenuti del pack: {e}"))?;
        let content = Arc::new(content);
        let persisted: Persisted = opts.storage.load();
        let lod = opts
            .lod
            .or(persisted.settings.lod.map(usize::from))
            .unwrap_or_else(default_lod);
        let lod_setting = persisted.settings.lod;
        let state = AppState::open(content.clone(), persisted);
        let ctx = egui::Context::default();
        theme::install_fonts(&ctx);
        ctx.options_mut(|o| {
            o.input_options.max_click_dist = crate::viewport::TAP_SLOP;
        });
        let builder = SceneBuilder::new(&content, lod);
        Ok(Self {
            ctx,
            state,
            shell: ShellState::default(),
            pack: Arc::new(pack),
            phase: Phase::Loading(Box::new(builder)),
            storage: opts.storage,
            load_budget: opts.load_budget,
            synced_rev: 0,
            tokens: None,
            seen_touch: false,
            lod,
            lod_setting,
            reload: None,
            started: std::time::Instant::now(),
        })
    }

    /// The first scene is still loading (the loading screen is shown). A
    /// live change of quality is not "loading": see [`App::is_reloading`].
    pub fn is_loading(&self) -> bool {
        !matches!(self.phase, Phase::Ready)
    }

    /// A live change of level of detail is in progress.
    pub fn is_reloading(&self) -> bool {
        self.reload.is_some()
    }

    /// Level of detail wanted by the settings (`None` = platform default).
    fn wanted_lod(setting: Option<u8>) -> usize {
        setting.map(usize::from).unwrap_or_else(default_lod)
    }

    /// Reacts to a change of the quality setting: restarts the initial load,
    /// or starts / cancels a background reload.
    fn follow_lod_setting(&mut self) {
        let setting = self.state.settings.lod;
        if setting == self.lod_setting {
            return;
        }
        self.lod_setting = setting;
        let want = Self::wanted_lod(setting);
        match &mut self.phase {
            Phase::Loading(b) => {
                if want != self.lod {
                    **b = SceneBuilder::new(&self.state.all, want);
                    self.lod = want;
                }
                return;
            }
            Phase::Built(_) if want != self.lod => {
                // Not on screen yet: load the right one instead.
                self.phase = Phase::Loading(Box::new(SceneBuilder::new(&self.state.all, want)));
                self.lod = want;
                return;
            }
            _ => {}
        }
        if want == self.lod {
            if self.reload.take().is_some() {
                self.state.lod_reload = None;
                self.state.toast(t("Qualità 3D invariata"));
            }
            return;
        }
        if self.reload.as_ref().is_some_and(|r| r.lod == want) {
            return;
        }
        self.reload = Some(Reload {
            lod: want,
            phase: Phase::Loading(Box::new(SceneBuilder::new(&self.state.all, want))),
        });
        self.state.lod_reload = Some(0.0);
        self.state.toast(t("Aggiornamento della qualità 3D…"));
    }

    /// One frame of a background reload; swaps the scene in when done.
    fn step_reload(&mut self, renderer: Option<&mut SceneRenderer>) {
        let Some(rl) = &mut self.reload else {
            return;
        };
        if let Phase::Loading(b) = &mut rl.phase {
            // Smaller budget than the first load: the app stays interactive.
            let done = b.step_for(&self.pack, self.load_budget.min(Duration::from_millis(8)));
            let p = b.progress();
            self.state.lod_reload = Some(p);
            if done {
                if let Phase::Loading(b) = std::mem::replace(&mut rl.phase, Phase::Ready) {
                    rl.phase = Phase::Built(Box::new((*b).finish(&self.pack)));
                }
            } else {
                // Non-blocking progress: refresh the toast while it runs,
                // without covering a message raised meanwhile (Altro also
                // shows the percentage).
                let pct = (p * 100.0).round() as u32;
                self.state.progress_toast(
                    t("Aggiornamento della qualità 3D"),
                    tf("Aggiornamento della qualità 3D… {} %", &[&pct]),
                );
            }
        }
        let Some(r) = renderer else {
            return;
        };
        if !matches!(rl.phase, Phase::Built(_)) {
            return;
        }
        let lod = rl.lod;
        if let Some(Reload {
            phase: Phase::Built(scene),
            ..
        }) = self.reload.take()
        {
            self.state.bounds = SceneBounds::from_scene(&scene, &self.state.all);
            log::info!(
                "qualità 3D cambiata: {} triangoli (LOD {lod})",
                scene.triangle_count()
            );
            r.set_scene(*scene);
            self.lod = lod;
            self.synced_rev = 0;
            self.state.lod_reload = None;
            self.state.toast(if lod == 0 {
                t("Qualità 3D: alta")
            } else {
                t("Qualità 3D: leggera")
            });
            self.state.touch_scene();
        }
    }

    /// Loading progress in 0..=1 while the scene is being built.
    pub fn loading_progress(&self) -> Option<f32> {
        match &self.phase {
            Phase::Loading(b) => Some(b.progress()),
            Phase::Built(_) => Some(1.0),
            Phase::Ready => None,
        }
    }

    /// Whether the theme is dark (after resolving "Sistema").
    pub fn is_dark(&self) -> bool {
        self.tokens.is_none_or(|t| t.pal.dark)
    }

    pub fn background(&self) -> Background {
        if self.is_dark() {
            Background::dark()
        } else {
            Background::light()
        }
    }

    /// Selection outline: the selection amber as the inner rim, the dark
    /// rim of the UX spec around it. Selection is still shown by shape (the
    /// double rim), never by colour alone.
    pub fn outline_colors(&self) -> OutlineColors {
        outline_colors_for(if self.is_dark() {
            &Palette::DARK
        } else {
            &Palette::LIGHT
        })
    }

    /// Background colour behind the UI while nothing 3D is drawn.
    pub fn clear_color(&self) -> [f32; 3] {
        let c = if self.is_dark() {
            Palette::DARK.bg0
        } else {
            Palette::LIGHT.bg0
        };
        [
            c.r() as f32 / 255.0,
            c.g() as f32 / 255.0,
            c.b() as f32 / 255.0,
        ]
    }

    fn update_tokens(&mut self, raw: &egui::RawInput) {
        if raw
            .events
            .iter()
            .any(|e| matches!(e, egui::Event::Touch { .. }))
        {
            self.seen_touch = true;
        }
        let system_dark = raw.system_theme.map(|t| t == egui::Theme::Dark);
        let dark = self.state.settings.theme.is_dark(system_dark);
        let t = Tokens {
            pal: if dark { Palette::DARK } else { Palette::LIGHT },
            text_scale: self.state.settings.text_scale,
            reduce_motion: self.state.settings.reduce_motion,
            touch: self.seen_touch || cfg!(any(target_os = "android", target_os = "ios")),
        };
        if self.tokens != Some(t) {
            theme::apply(&self.ctx, t);
            self.tokens = Some(t);
        }
        theme::set_tokens(&self.ctx, t);
    }

    /// Advances loading, runs the UI for one frame, applies queued actions,
    /// ticks the camera and syncs the renderer. Returns egui's output and
    /// whether the app itself needs another frame soon (loading, camera
    /// animation).
    pub fn frame(
        &mut self,
        raw: egui::RawInput,
        mut renderer: Option<&mut SceneRenderer>,
    ) -> (egui::FullOutput, bool) {
        self.update_tokens(&raw);
        if let Some(t) = raw.time {
            self.state.time = t;
        }
        let dt = raw.predicted_dt.clamp(0.0, 0.1);

        // ---- loading
        let mut loading = None;
        if let Phase::Loading(b) = &mut self.phase {
            let done = b.step_for(&self.pack, self.load_budget);
            loading = Some(Loading {
                progress: b.progress(),
                meshes_done: b.done_count(),
                meshes_total: b.total(),
            });
            if done {
                if let Phase::Loading(b) = std::mem::replace(&mut self.phase, Phase::Ready) {
                    let scene = (*b).finish(&self.pack);
                    for w in scene.warnings().iter().take(5) {
                        log::warn!("{w}");
                    }
                    self.state.bounds = SceneBounds::from_scene(&scene, &self.state.all);
                    log::info!(
                        "scena pronta: {} triangoli (LOD {}) in {:.2} s",
                        scene.triangle_count(),
                        self.lod,
                        self.started.elapsed().as_secs_f32()
                    );
                    self.phase = Phase::Built(Box::new(scene));
                }
            }
        }
        if let (Phase::Built(_), Some(r)) = (&self.phase, renderer.as_deref_mut()) {
            if let Phase::Built(scene) = std::mem::replace(&mut self.phase, Phase::Ready) {
                r.set_scene(*scene);
                self.synced_rev = 0;
            }
        }
        if matches!(self.phase, Phase::Built(_)) {
            // Keep the loading screen until a renderer takes the scene.
            loading = Some(Loading {
                progress: 1.0,
                meshes_done: 0,
                meshes_total: 0,
            });
        }

        // ---- UI
        let scene_ref: Option<&Scene> = renderer.as_deref().map(|r| r.scene());
        let state = &mut self.state;
        let shell = &mut self.shell;
        let out = self
            .ctx
            .run_ui(raw, |ui| shell::ui(ui, state, shell, scene_ref, loading));
        self.state.apply_pending();

        // ---- level of detail changed in the settings: live reload
        self.follow_lod_setting();
        self.step_reload(renderer.as_deref_mut());

        // ---- camera + renderer
        let animating = self.state.camera.tick(dt);
        if let Some(r) = renderer {
            r.pixels_per_point = self.state.view.pixels_per_point;
            r.set_outline_colors(self.outline_colors());
            self.sync_renderer(r);
            // Auto-reveal needs the renderer's visibility to be current.
            if matches!(self.phase, Phase::Ready) && self.state.resolve_auto_reveal(r.scene()) {
                self.sync_renderer(r);
            }
        }

        // ---- persistence
        if self.state.persist_dirty {
            self.state.persist_dirty = false;
            self.storage.save(&self.state.persisted());
        }
        (out, animating || self.is_loading() || self.is_reloading())
    }

    /// Pushes visibility, selection, hover, highlights and attachment
    /// switches to the renderer when the state changed.
    fn sync_renderer(&mut self, r: &mut SceneRenderer) {
        if self.synced_rev == self.state.scene_rev {
            return;
        }
        self.synced_rev = self.state.scene_rev;
        r.set_realistic(
            self.state
                .settings
                .realistic
                .unwrap_or_else(default_realistic),
        );
        sync_scene(&self.state, r.scene_mut());
    }

    /// Frees egui textures etc. is handled by the caller's painter; this
    /// saves preferences one last time.
    pub fn shutdown(&mut self) {
        if self.state.persist_dirty {
            self.state.persist_dirty = false;
            self.storage.save(&self.state.persisted());
        }
    }
}

/// Writes visibility, selection, hover, highlights and attachment switches
/// of `st` into `scene` (all of them; the setters skip unchanged values).
pub(crate) fn sync_scene(st: &AppState, scene: &mut Scene) {
    {
        let content = st.content.clone();
        let role_rgb = |role: Role| {
            let [a, b, c] = role.color();
            [a as f32 / 255.0, b as f32 / 255.0, c as f32 / 255.0]
        };
        let attach: std::collections::HashSet<_> = if st.attachments {
            st.selection
                .iter()
                .flat_map(|&id| st.attachment_family(id))
                .collect()
        } else {
            Default::default()
        };
        // "Mostra inserzioni": the muscle turns to a ghost so its footprint
        // on the bone shows through, and the bones it attaches to are drawn
        // even when isolated or peeled away.
        let owners: Vec<_> = attach
            .iter()
            .copied()
            .filter(|id| st.bounds.patches.contains_key(id))
            .collect();
        let footprint_bones: std::collections::HashSet<_> =
            if owners.is_empty() || st.movement.is_some() {
                Default::default()
            } else {
                st.bounds
                    .bones_under_patches(&content, &owners, 0.004)
                    .into_iter()
                    .collect()
            };
        scene.set_pick_ghosts(st.settings.pick_ghosts);
        for s in &content.structures {
            let mut v = st.effective_visibility(s);
            if !footprint_bones.is_empty() {
                if attach.contains(&s.id) && v == Visibility::Visible {
                    v = Visibility::Ghost;
                } else if footprint_bones.contains(&s.id) {
                    v = Visibility::Visible;
                }
            }
            scene.set_visibility(s.id, v);
            let hl = st
                .movement
                .as_ref()
                .and_then(|m| m.role_of(s.id))
                .map(role_rgb);
            scene.set_highlight(s.id, hl);
            if !s.attachments.is_empty() {
                scene.show_attachments(s.id, attach.contains(&s.id));
            }
        }
        // The other body's structures are in the scene too.
        for s in st
            .all
            .structures
            .iter()
            .filter(|s| s.body == Some(st.settings.body.other()))
        {
            scene.set_visibility(s.id, Visibility::Hidden);
            scene.set_highlight(s.id, None);
            scene.show_attachments(s.id, false);
        }
        scene.set_selection(&st.selection_targets());
        scene.set_hover(st.hover);
    }
}

// ------------------------------------------------------------------ drawing

/// GPU resources shared by the window and the headless screenshot path:
/// the 3D renderer plus the egui renderer, both targeting `format`.
pub struct Gpu {
    pub device: wgpu::Device,
    pub queue: wgpu::Queue,
    pub format: wgpu::TextureFormat,
    pub scene: SceneRenderer,
    pub egui: egui_wgpu::Renderer,
}

impl Gpu {
    pub fn new(
        device: wgpu::Device,
        queue: wgpu::Queue,
        format: wgpu::TextureFormat,
        msaa: u32,
    ) -> Self {
        let scene = SceneRenderer::new(&device, &queue, format, msaa);
        let egui = egui_wgpu::Renderer::new(&device, format, egui_wgpu::RendererOptions::default());
        Self {
            device,
            queue,
            format,
            scene,
            egui,
        }
    }

    /// Draws one frame into `target` (`size` pixels): the 3D scene into the
    /// app's viewport (or a plain clear while loading), then the UI.
    pub fn draw(
        &mut self,
        app: &App,
        target: &wgpu::TextureView,
        size: (u32, u32),
        out: egui::FullOutput,
    ) -> wgpu::CommandBuffer {
        let ppp = out.pixels_per_point;
        for (id, deltas) in &out.textures_delta.set {
            for delta in deltas {
                self.egui
                    .update_texture(&self.device, &self.queue, *id, delta);
            }
        }
        let jobs = app.ctx.tessellate(out.shapes, ppp);
        let screen = egui_wgpu::ScreenDescriptor {
            size_in_pixels: [size.0, size.1],
            pixels_per_point: ppp,
        };
        let mut encoder = self
            .device
            .create_command_encoder(&wgpu::CommandEncoderDescriptor {
                label: Some("atlante frame"),
            });
        let extra =
            self.egui
                .update_buffers(&self.device, &self.queue, &mut encoder, &jobs, &screen);
        debug_assert!(extra.is_empty());
        if app.is_loading() {
            let c = app.clear_color();
            let lin = |v: f32| if self.format.is_srgb() { srgb_to_linear(v) } else { v } as f64;
            let _ = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("atlante clear"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: target,
                    depth_slice: None,
                    resolve_target: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(wgpu::Color {
                            r: lin(c[0]),
                            g: lin(c[1]),
                            b: lin(c[2]),
                            a: 1.0,
                        }),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
                multiview_mask: None,
            });
        } else {
            self.scene.prepare(&self.queue);
            self.scene.render(
                &mut encoder,
                target,
                size,
                &app.state.view.viewport,
                &app.state.camera,
                &app.background(),
            );
        }
        {
            let pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("atlante ui"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: target,
                    depth_slice: None,
                    resolve_target: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Load,
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
                multiview_mask: None,
            });
            let mut pass = pass.forget_lifetime();
            self.egui.render(&mut pass, &jobs, &screen);
        }
        for id in &out.textures_delta.free {
            self.egui.free_texture(id);
        }
        encoder.finish()
    }
}

fn srgb_to_linear(c: f32) -> f32 {
    if c <= 0.04045 {
        c / 12.92
    } else {
        ((c + 0.055) / 1.055).powf(2.4)
    }
}

/// Outline colours for a palette: inner rim = the selection amber, outer
/// rim = the spec's dark rim (#06262B). The light theme's `selection` is a
/// darkened amber (#9E4D00) made for text on light surfaces; on the red
/// muscles it would vanish next to the dark rim, so the 3D rim always uses
/// the bright amber (#FFB84D, the dark theme's `selection`).
pub(crate) fn outline_colors_for(pal: &Palette) -> OutlineColors {
    let c = if pal.dark {
        pal.selection
    } else {
        Palette::DARK.selection
    };
    OutlineColors {
        inner: [
            c.r() as f32 / 255.0,
            c.g() as f32 / 255.0,
            c.b() as f32 / 255.0,
        ],
        outer: atlante_render::renderer::OUTLINE_DARK,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn outline_uses_the_selection_amber_with_a_dark_rim() {
        for pal in [&Palette::DARK, &Palette::LIGHT] {
            let o = outline_colors_for(pal);
            let s = Palette::DARK.selection;
            assert_eq!(
                o.inner.map(|v| (v * 255.0).round() as u8),
                [s.r(), s.g(), s.b()]
            );
            assert_eq!(o.outer, atlante_render::renderer::OUTLINE_DARK);
        }
        // The two rims stay far apart in lightness (outline readable on any
        // background), in both themes.
        let luma = |c: [f32; 3]| 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
        for pal in [&Palette::DARK, &Palette::LIGHT] {
            let o = outline_colors_for(pal);
            assert!(luma(o.inner) - luma(o.outer) > 0.4, "{:?}", o);
        }
    }
}

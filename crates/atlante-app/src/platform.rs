//! Windowed run loop: winit `ApplicationHandler`, wgpu surface lifecycle
//! (created on `Resumed`, dropped on `Suspended` for Android), egui-winit
//! input and on-demand redraw.

use crate::app::{default_msaa, App, Gpu};
use crate::i18n::{t, tf};
use crate::update::Status;
use std::sync::Arc;
use std::time::{Duration, Instant};
use winit::application::ApplicationHandler;
use winit::event::{StartCause, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop};
use winit::window::{Window, WindowId};

struct SurfaceState {
    surface: wgpu::Surface<'static>,
    config: wgpu::SurfaceConfiguration,
}

/// The windowed application.
pub struct Platform {
    app: App,
    msaa: u32,
    instance: Option<wgpu::Instance>,
    adapter: Option<wgpu::Adapter>,
    window: Option<Arc<Window>>,
    surface: Option<SurfaceState>,
    gpu: Option<Gpu>,
    egui_state: Option<egui_winit::State>,
    last_frame: Instant,
    next_repaint: Option<Instant>,
    /// Frames drawn since `frames_since` (debug log of the redraw rate).
    frames: u32,
    frames_since: Instant,
    #[cfg(target_os = "android")]
    android: Option<winit::platform::android::activity::AndroidApp>,
}

/// Picks a surface format: a non-sRGB 8-bit format first (egui blends in
/// gamma space and the 3D renderer encodes sRGB itself), else whatever the
/// surface offers (the renderer and egui handle sRGB formats too).
fn pick_format(formats: &[wgpu::TextureFormat]) -> Option<wgpu::TextureFormat> {
    use wgpu::TextureFormat as F;
    [F::Bgra8Unorm, F::Rgba8Unorm]
        .into_iter()
        .find(|f| formats.contains(f))
        .or_else(|| formats.iter().copied().find(|f| f.is_srgb()))
        .or_else(|| formats.first().copied())
}

impl Platform {
    pub fn new(app: App, msaa: Option<u32>) -> Self {
        Self {
            app,
            msaa: msaa.unwrap_or_else(default_msaa),
            instance: None,
            adapter: None,
            window: None,
            surface: None,
            gpu: None,
            egui_state: None,
            last_frame: Instant::now(),
            next_repaint: None,
            frames: 0,
            frames_since: Instant::now(),
            #[cfg(target_os = "android")]
            android: None,
        }
    }

    /// Android: the activity handle (content rect for the safe area).
    #[cfg(target_os = "android")]
    pub fn with_android(mut self, android: winit::platform::android::activity::AndroidApp) -> Self {
        self.android = Some(android);
        self
    }

    fn create_surface(&mut self, event_loop: &ActiveEventLoop) -> Result<(), String> {
        let window = match &self.window {
            Some(w) => w.clone(),
            None => {
                let attrs = Window::default_attributes()
                    .with_title("Atlante")
                    .with_min_inner_size(winit::dpi::LogicalSize::new(360.0, 400.0))
                    .with_inner_size(winit::dpi::LogicalSize::new(1280.0, 800.0));
                #[cfg(windows)]
                let attrs = {
                    use winit::platform::windows::IconExtWindows;
                    // The icon of the executable (build.rs).
                    attrs.with_window_icon(winit::window::Icon::from_resource(1, None).ok())
                };
                let w = Arc::new(
                    event_loop
                        .create_window(attrs)
                        .map_err(|e| tf("creazione della finestra: {}", &[&e]))?,
                );
                self.window = Some(w.clone());
                w
            }
        };
        let instance = self
            .instance
            .get_or_insert_with(|| {
                wgpu::Instance::new(wgpu::InstanceDescriptor::new_with_display_handle_from_env(
                    Box::new(event_loop.owned_display_handle()),
                ))
            })
            .clone();
        let surface = instance
            .create_surface(window.clone())
            .map_err(|e| tf("superficie wgpu: {}", &[&e]))?;
        if self.adapter.is_none() {
            let adapter =
                pollster::block_on(instance.request_adapter(&wgpu::RequestAdapterOptions {
                    power_preference: wgpu::PowerPreference::HighPerformance,
                    force_fallback_adapter: false,
                    compatible_surface: Some(&surface),
                    apply_limit_buckets: false,
                }))
                .map_err(|e| tf("nessun adattatore grafico: {}", &[&e]))?;
            let info = adapter.get_info();
            log::info!("adattatore: {} ({:?})", info.name, info.backend);
            self.adapter = Some(adapter);
        }
        let adapter = self.adapter.as_ref().expect("adapter set above");
        let caps = surface.get_capabilities(adapter);
        let format =
            pick_format(&caps.formats).ok_or_else(|| t("la superficie non offre formati"))?;
        if self.gpu.as_ref().is_some_and(|g| g.format != format) {
            self.gpu = None;
        }
        if self.gpu.is_none() {
            let limits =
                wgpu::Limits::downlevel_webgl2_defaults().using_resolution(adapter.limits());
            let (device, queue) =
                pollster::block_on(adapter.request_device(&wgpu::DeviceDescriptor {
                    label: Some("atlante"),
                    required_limits: limits,
                    ..Default::default()
                }))
                .map_err(|e| tf("dispositivo grafico: {}", &[&e]))?;
            self.gpu = Some(Gpu::new(device, queue, format, self.msaa));
        }
        let size = window.inner_size();
        let present_mode = if caps.present_modes.contains(&wgpu::PresentMode::Fifo) {
            wgpu::PresentMode::Fifo
        } else {
            caps.present_modes[0]
        };
        let config = wgpu::SurfaceConfiguration {
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
            format,
            color_space: wgpu::SurfaceColorSpace::Auto,
            width: size.width.max(1),
            height: size.height.max(1),
            desired_maximum_frame_latency: 2,
            present_mode,
            alpha_mode: caps
                .alpha_modes
                .first()
                .copied()
                .unwrap_or(wgpu::CompositeAlphaMode::Auto),
            view_formats: vec![],
        };
        let gpu = self.gpu.as_ref().expect("gpu set above");
        surface.configure(&gpu.device, &config);
        self.surface = Some(SurfaceState { surface, config });
        if self.egui_state.is_none() {
            let max_tex = gpu.device.limits().max_texture_dimension_2d as usize;
            self.egui_state = Some(egui_winit::State::new(
                self.app.ctx.clone(),
                egui::ViewportId::ROOT,
                &*window,
                Some(window.scale_factor() as f32),
                window.theme(),
                Some(max_tex),
            ));
        }
        window.request_redraw();
        Ok(())
    }

    fn resize(&mut self, w: u32, h: u32) {
        if let (Some(s), Some(gpu)) = (&mut self.surface, &self.gpu) {
            if w > 0 && h > 0 && (s.config.width != w || s.config.height != h) {
                s.config.width = w;
                s.config.height = h;
                s.surface.configure(&gpu.device, &s.config);
            }
        }
    }

    fn redraw(&mut self, event_loop: &ActiveEventLoop) {
        let (Some(window), Some(egui_state)) = (self.window.clone(), self.egui_state.as_mut())
        else {
            return;
        };
        let now = Instant::now();
        let dt = now.duration_since(self.last_frame).as_secs_f32().min(0.1);
        self.last_frame = now;
        let mut raw = egui_state.take_egui_input(&window);
        raw.predicted_dt = dt.max(1.0 / 240.0);
        #[cfg(target_os = "android")]
        {
            if let Some(a) = &self.android {
                raw.safe_area_insets = Some(android_insets(a, &window));
            }
        }
        let renderer = self.gpu.as_mut().map(|g| &mut g.scene);
        let (out, busy) = self.app.frame(raw, renderer);
        let repaint_delay = out
            .viewport_output
            .get(&egui::ViewportId::ROOT)
            .map_or(Duration::MAX, |v| v.repaint_delay);
        let platform_output = out.platform_output.clone();
        egui_state.handle_platform_output_with_event_loop(&window, event_loop, platform_output);

        if let (Some(s), Some(gpu)) = (&mut self.surface, &mut self.gpu) {
            let frame = match s.surface.get_current_texture() {
                wgpu::CurrentSurfaceTexture::Success(t) => Some(t),
                wgpu::CurrentSurfaceTexture::Suboptimal(t) => {
                    // Present this one; reconfigure for the next.
                    s.surface.configure(&gpu.device, &s.config);
                    Some(t)
                }
                wgpu::CurrentSurfaceTexture::Outdated | wgpu::CurrentSurfaceTexture::Lost => {
                    s.surface.configure(&gpu.device, &s.config);
                    window.request_redraw();
                    None
                }
                _ => {
                    window.request_redraw();
                    None
                }
            };
            if let Some(frame) = frame {
                let view = frame
                    .texture
                    .create_view(&wgpu::TextureViewDescriptor::default());
                let cmd = gpu.draw(&self.app, &view, (s.config.width, s.config.height), out);
                gpu.queue.submit([cmd]);
                window.pre_present_notify();
                gpu.queue.present(frame);
            }
        }

        // Redraw rate, for spotting a scene that never rests (debug log).
        self.frames += 1;
        if now.duration_since(self.frames_since) >= Duration::from_secs(5) {
            if log::log_enabled!(log::Level::Debug) {
                log::debug!(
                    "{} fotogrammi in {:.1} s",
                    self.frames,
                    now.duration_since(self.frames_since).as_secs_f32()
                );
            }
            self.frames = 0;
            self.frames_since = now;
        }

        // On-demand redraw: only when egui, an animation or loading asks.
        if busy || repaint_delay.is_zero() {
            window.request_redraw();
            self.next_repaint = None;
        } else if repaint_delay < Duration::from_secs(3600) {
            self.next_repaint = Some(now + repaint_delay);
        } else {
            self.next_repaint = None;
        }
        event_loop.set_control_flow(match self.next_repaint {
            Some(t) => ControlFlow::WaitUntil(t),
            None => ControlFlow::Wait,
        });
    }
}

/// Safe-area insets from the activity content rectangle (status and
/// navigation bars, cut-outs), in points.
#[cfg(target_os = "android")]
fn android_insets(
    android: &winit::platform::android::activity::AndroidApp,
    window: &Window,
) -> egui::SafeAreaInsets {
    let r = android.content_rect();
    let size = window.inner_size();
    let ppp = window.scale_factor() as f32;
    let px = |v: i32| (v.max(0) as f32) / ppp;
    egui::SafeAreaInsets(egui::epaint::MarginF32 {
        left: px(r.left),
        top: px(r.top),
        right: px(size.width as i32 - r.right),
        bottom: px(size.height as i32 - r.bottom),
    })
}

impl ApplicationHandler for Platform {
    fn new_events(&mut self, _event_loop: &ActiveEventLoop, cause: StartCause) {
        if let StartCause::ResumeTimeReached { .. } = cause {
            if let Some(w) = &self.window {
                w.request_redraw();
            }
        }
    }

    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        if let Err(e) = self.create_surface(event_loop) {
            log::error!("{e}");
            crate::desktop::fatal(&e);
            event_loop.exit();
            return;
        }
        // Once per run (Android resumes many times, but does not check).
        let st = &mut self.app.state;
        if st.settings.check_updates && st.updates.status == Status::Idle {
            st.updates.start();
        }
    }

    fn suspended(&mut self, _event_loop: &ActiveEventLoop) {
        // Android destroys the native window: the surface must go.
        self.surface = None;
    }

    fn window_event(&mut self, event_loop: &ActiveEventLoop, _id: WindowId, event: WindowEvent) {
        let Some(window) = self.window.clone() else {
            return;
        };
        if let Some(st) = &mut self.egui_state {
            let r = st.on_window_event(&window, &event);
            // egui asks for a repaint on RedrawRequested too: answering that
            // with another request would redraw at the display rate forever
            // (the frame being handled is the repaint).
            if r.repaint && !matches!(event, WindowEvent::RedrawRequested) {
                window.request_redraw();
            }
        }
        match event {
            WindowEvent::CloseRequested => {
                self.app.shutdown();
                event_loop.exit();
            }
            WindowEvent::Resized(size) => {
                self.resize(size.width, size.height);
                window.request_redraw();
            }
            WindowEvent::ScaleFactorChanged { .. } => {
                let size = window.inner_size();
                self.resize(size.width, size.height);
                window.request_redraw();
            }
            WindowEvent::RedrawRequested => self.redraw(event_loop),
            _ => {}
        }
    }

    fn exiting(&mut self, _event_loop: &ActiveEventLoop) {
        self.app.shutdown();
    }
}

/// Runs the event loop until the window is closed.
pub fn run_event_loop(event_loop: EventLoop<()>, mut platform: Platform) -> Result<(), String> {
    event_loop.set_control_flow(ControlFlow::Wait);
    event_loop
        .run_app(&mut platform)
        .map_err(|e| tf("ciclo eventi: {}", &[&e]))
}

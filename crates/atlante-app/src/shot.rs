//! Headless UI screenshot mode:
//!
//! ```text
//! atlante --shot <out.png> --size <WxH> --scale <pixels_per_point>
//!         [--theme dark|light] [--screen <name>] [--select <key>]
//!         [--script <actions>] [--pack <file>] [--lod 0|1] [--msaa 1|4]
//!         [--look realistic|simple] [--loading]   (capture the loading screen part-way through)
//! ```
//!
//! Runs exactly the windowed UI code path ([`App::frame`] + [`Gpu::draw`])
//! offscreen with a fixed 60 Hz time step: frames until the scene is
//! loaded, then `--select` (as if opened from a list), `--screen`, the
//! script commands (one frame each, see [`crate::script`]), then enough
//! frames for animations to settle, and writes the last frame as PNG.

use crate::actions::Action;
use crate::app::{open_pack, App, AppOptions, Gpu};
use crate::script::{self, Cmd};
use crate::settings::Storage;
use crate::state::Screen;
use crate::theme::ThemePref;
use std::path::PathBuf;

/// Parsed `--shot` arguments.
#[derive(Debug, Clone, PartialEq)]
pub struct ShotArgs {
    pub out: PathBuf,
    /// Image size in pixels.
    pub size: (u32, u32),
    pub scale: f32,
    pub theme: Option<ThemePref>,
    pub screen: Option<Screen>,
    pub select: Option<String>,
    pub script: Vec<Cmd>,
    pub pack: Option<PathBuf>,
    pub lod: Option<usize>,
    pub msaa: u32,
    /// `--look realistic|simple`; default: the setting.
    pub realistic: Option<bool>,
    /// Capture the loading screen instead of the loaded UI.
    pub loading: bool,
}

const DT: f64 = 1.0 / 60.0;
const SETTLE_FRAMES: u32 = 60;

fn raw_input(args: &ShotArgs, frame: u64, system_dark: bool) -> egui::RawInput {
    let ppp = args.scale;
    let mut raw = egui::RawInput {
        screen_rect: Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(args.size.0 as f32 / ppp, args.size.1 as f32 / ppp),
        )),
        time: Some(frame as f64 * DT),
        predicted_dt: DT as f32,
        focused: true,
        system_theme: Some(if system_dark {
            egui::Theme::Dark
        } else {
            egui::Theme::Light
        }),
        max_texture_side: Some(8192),
        ..Default::default()
    };
    raw.viewports
        .entry(egui::ViewportId::ROOT)
        .or_default()
        .native_pixels_per_point = Some(ppp);
    raw
}

struct Runner {
    app: App,
    gpu: Gpu,
    target: wgpu::Texture,
    view: wgpu::TextureView,
    args: ShotArgs,
    frame: u64,
}

impl Runner {
    fn step(&mut self) {
        let raw = raw_input(&self.args, self.frame, true);
        self.frame += 1;
        let (out, _) = self.app.frame(raw, Some(&mut self.gpu.scene));
        let cmd = self.gpu.draw(&self.app, &self.view, self.args.size, out);
        self.gpu.queue.submit([cmd]);
        let _ = self.gpu.device.poll(wgpu::PollType::Poll);
    }

    fn run(&mut self, cmd: &Cmd) -> Result<(), String> {
        let st = &mut self.app.state;
        let find = |st: &crate::state::AppState, k: &str| {
            st.find_structure(k)
                .ok_or_else(|| format!("struttura non trovata: «{k}»"))
        };
        let a = match cmd {
            Cmd::Select(k) => Action::Select(find(st, k)?),
            Cmd::Add(k) => Action::ToggleSelect(find(st, k)?),
            Cmd::Open(k) => Action::OpenStructure(find(st, k)?),
            Cmd::Hover(k) => Action::Hover(Some(find(st, k)?)),
            Cmd::Focus => Action::Focus,
            Cmd::Reset => Action::ResetView,
            Cmd::View(p) => Action::ViewPreset(*p),
            Cmd::Zoom(_) | Cmd::Orbit(..) => {
                // Let a running camera move end first: it would undo this one.
                for _ in 0..90 {
                    self.step();
                }
                let st = &mut self.app.state;
                let vp = st.view.viewport;
                match cmd {
                    Cmd::Zoom(x) => {
                        let free = self
                            .app
                            .shell
                            .last_layout
                            .map_or(egui::pos2(vp.width / 2.0, vp.height / 2.0), |l| {
                                l.free.center()
                            });
                        let k = st.view.pixels_per_point;
                        st.camera.zoom_at(1.0 / x, free.x * k, free.y * k, &vp);
                    }
                    Cmd::Orbit(right, up) => {
                        let px = |deg: f32| deg.to_radians() / 0.008;
                        st.camera.orbit(-px(*right), px(*up));
                    }
                    _ => {}
                }
                return Ok(());
            }
            Cmd::Isolate => Action::Isolate,
            Cmd::Hide => Action::Hide,
            Cmd::Ghost => Action::GhostOthers,
            Cmd::ShowAll => Action::ShowAll,
            Cmd::Undo => Action::Undo,
            Cmd::Attachments(b) => Action::SetAttachments(*b),
            Cmd::Peel => Action::PeelLayer,
            Cmd::Unpeel => Action::RestoreLayer,
            Cmd::Layer(n) => Action::SetLayer(*n),
            Cmd::System(s, on) => Action::SetSystem(*s, *on),
            Cmd::Fasciae(on) => Action::SetFasciae(*on),
            Cmd::Movement { joint, movement } => Action::ShowMovement {
                joint: joint.clone(),
                movement: movement.clone(),
            },
            Cmd::MovementOff => Action::ClearMovement,
            Cmd::Sheet(d) => Action::SetSheet(*d),
            Cmd::Panel(open) => {
                if st.ui.panel_open != *open {
                    Action::TogglePanel
                } else {
                    return Ok(());
                }
            }
            Cmd::Layers(open) => {
                st.ui.layers_open = *open;
                return Ok(());
            }
            Cmd::Screen(s) => Action::Navigate(*s),
            Cmd::Search(q) => {
                st.apply(Action::Navigate(Screen::Search));
                Action::SetSearchQuery(q.clone())
            }
            Cmd::BrowseTab(t) => {
                st.ui.browse_tab = *t;
                if st.screen != Screen::Browse {
                    Action::Navigate(Screen::Browse)
                } else {
                    return Ok(());
                }
            }
            Cmd::StudyTab(t) => {
                st.ui.study_tab = *t;
                if st.screen != Screen::Study {
                    Action::Navigate(Screen::Study)
                } else {
                    return Ok(());
                }
            }
            Cmd::MoreTab(t) => {
                st.ui.more_tab = *t;
                if st.screen != Screen::More {
                    Action::Navigate(Screen::More)
                } else {
                    return Ok(());
                }
            }
            Cmd::Fav => match st.primary_selection() {
                Some(id) => Action::ToggleFavorite(id),
                None => return Err("fav: nessuna selezione".into()),
            },
            Cmd::Menu => {
                let Some(id) = st.primary_selection() else {
                    return Err("menu: nessuna selezione".into());
                };
                let free = self
                    .app
                    .shell
                    .last_layout
                    .map_or(egui::pos2(100.0, 100.0), |l| l.free.center());
                Action::OpenContextMenu {
                    target: id,
                    pos: free,
                }
            }
            Cmd::Theme(t) => Action::SetTheme(*t),
            Cmd::TextScale(x) => Action::SetTextScale(*x),
            Cmd::Lang(l) => Action::SetNameLang(*l),
            Cmd::DescLang(d) => Action::SetDescLang(*d),
            Cmd::Body(b) => Action::SetBody(*b),
            Cmd::LeftHanded(b) => Action::SetLeftHanded(*b),
            Cmd::ReduceMotion(b) => Action::SetReduceMotion(*b),
            Cmd::Wait(n) => {
                for _ in 0..*n {
                    self.step();
                }
                return Ok(());
            }
            Cmd::Back => Action::Back,
            Cmd::Update(v) => {
                self.app.state.updates.pretend(*v);
                return Ok(());
            }
        };
        self.app.state.apply(a);
        Ok(())
    }

    fn read_back(&self) -> Result<Vec<u8>, String> {
        let (w, h) = self.args.size;
        let row = w * 4;
        let padded =
            row.div_ceil(wgpu::COPY_BYTES_PER_ROW_ALIGNMENT) * wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let device = &self.gpu.device;
        let buf = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("atlante shot readback"),
            size: padded as u64 * h as u64,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });
        let mut enc = device.create_command_encoder(&wgpu::CommandEncoderDescriptor {
            label: Some("atlante shot copy"),
        });
        enc.copy_texture_to_buffer(
            wgpu::TexelCopyTextureInfo {
                texture: &self.target,
                mip_level: 0,
                origin: wgpu::Origin3d::ZERO,
                aspect: wgpu::TextureAspect::All,
            },
            wgpu::TexelCopyBufferInfo {
                buffer: &buf,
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
        self.gpu.queue.submit([enc.finish()]);
        let (tx, rx) = std::sync::mpsc::channel();
        buf.map_async(wgpu::MapMode::Read, .., move |r| {
            let _ = tx.send(r);
        });
        device
            .poll(wgpu::PollType::wait_indefinitely())
            .map_err(|e| format!("attesa della GPU: {e}"))?;
        rx.recv()
            .map_err(|e| e.to_string())?
            .map_err(|e| format!("lettura dell'immagine: {e}"))?;
        let mut out = Vec::with_capacity((row * h) as usize);
        {
            let data = buf
                .get_mapped_range(..)
                .map_err(|e| format!("lettura dell'immagine: {e}"))?;
            for y in 0..h as usize {
                let s = y * padded as usize;
                out.extend_from_slice(&data[s..s + row as usize]);
            }
        }
        buf.unmap();
        // Opaque output.
        for px in out.as_chunks_mut::<4>().0 {
            px[3] = 255;
        }
        Ok(out)
    }
}

fn write_png(path: &std::path::Path, w: u32, h: u32, rgba: &[u8]) -> Result<(), String> {
    if let Some(dir) = path.parent().filter(|d| !d.as_os_str().is_empty()) {
        std::fs::create_dir_all(dir).map_err(|e| format!("{}: {e}", dir.display()))?;
    }
    let file = std::fs::File::create(path).map_err(|e| format!("{}: {e}", path.display()))?;
    let mut enc = png::Encoder::new(std::io::BufWriter::new(file), w, h);
    enc.set_color(png::ColorType::Rgba);
    enc.set_depth(png::BitDepth::Eight);
    enc.set_source_srgb(png::SrgbRenderingIntent::Perceptual);
    enc.write_header()
        .and_then(|mut wr| wr.write_image_data(rgba))
        .map_err(|e| format!("PNG {}: {e}", path.display()))
}

/// Runs the screenshot mode.
pub fn run(args: ShotArgs) -> Result<(), String> {
    let t0 = std::time::Instant::now();
    let (pack, _) = open_pack(args.pack.as_deref())?;
    let mut app = App::new(
        pack,
        AppOptions {
            // Preferences stay in memory unless ATLANTE_CONFIG_DIR is set.
            storage: Storage::from_env().unwrap_or_else(Storage::in_memory),
            lod: args.lod,
            // Small steps when the loading screen itself is the subject.
            load_budget: std::time::Duration::from_millis(if args.loading { 1 } else { 40 }),
        },
    )?;
    if args.realistic.is_some() {
        app.state.settings.realistic = args.realistic;
    }
    if let Some(t) = args.theme {
        app.state.settings.theme = t;
    }
    let (_adapter, device, queue) = pollster::block_on(atlante_render::request_headless_device())
        .ok_or("nessun adattatore grafico disponibile")?;
    let format = wgpu::TextureFormat::Rgba8Unorm;
    let gpu = Gpu::new(device, queue, format, args.msaa);
    let (w, h) = args.size;
    let target = gpu.device.create_texture(&wgpu::TextureDescriptor {
        label: Some("atlante shot target"),
        size: wgpu::Extent3d {
            width: w,
            height: h,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
        view_formats: &[],
    });
    let view = target.create_view(&wgpu::TextureViewDescriptor::default());
    let mut r = Runner {
        app,
        gpu,
        target,
        view,
        args: args.clone(),
        frame: 0,
    };
    let mut guard = 0;
    if args.loading {
        // Capture the loading screen part-way through (about 40 %).
        while r.app.loading_progress().is_some_and(|p| p < 0.4) && guard < 5000 {
            r.step();
            guard += 1;
        }
        let rgba = r.read_back()?;
        write_png(&args.out, w, h, &rgba)?;
        println!(
            "scritto {} (schermata di caricamento, {} frame)",
            args.out.display(),
            r.frame
        );
        return Ok(());
    }
    while r.app.is_loading() {
        r.step();
        guard += 1;
        if guard > 5000 {
            return Err("caricamento della scena non terminato".into());
        }
    }
    // Two frames so the layout (viewport size) is known before framing.
    r.step();
    r.step();
    if let Some(k) = &args.select {
        let id = r
            .app
            .state
            .find_structure(k)
            .ok_or_else(|| format!("--select: struttura non trovata: «{k}»"))?;
        r.app.state.apply(Action::OpenStructure(id));
        r.step();
    }
    if let Some(s) = args.screen {
        r.app.state.apply(Action::Navigate(s));
        r.step();
    }
    for c in &args.script {
        r.run(c)?;
        r.step();
    }
    for _ in 0..SETTLE_FRAMES {
        r.step();
    }
    let rgba = r.read_back()?;
    write_png(&args.out, w, h, &rgba)?;
    println!(
        "scritto {} ({w}x{h}, scala {}, {} frame, {:.1} s)",
        args.out.display(),
        args.scale,
        r.frame,
        t0.elapsed().as_secs_f32()
    );
    Ok(())
}

/// Parses the arguments that follow the program name. Returns `Ok(None)`
/// when `--shot` is absent (windowed mode).
pub fn parse_args(args: &[String]) -> Result<Option<ShotArgs>, String> {
    let Some(_) = args.iter().position(|a| a == "--shot") else {
        return Ok(None);
    };
    let mut s = ShotArgs {
        out: PathBuf::new(),
        size: (1440, 900),
        scale: 1.0,
        theme: None,
        screen: None,
        select: None,
        script: Vec::new(),
        pack: None,
        lod: None,
        msaa: 4,
        realistic: None,
        loading: false,
    };
    let mut it = args.iter();
    while let Some(a) = it.next() {
        let mut val = |name: &str| {
            it.next()
                .cloned()
                .ok_or(format!("{name} richiede un valore"))
        };
        match a.as_str() {
            "--shot" => s.out = PathBuf::from(val("--shot")?),
            "--size" => {
                let v = val("--size")?;
                let (w, h) = v
                    .split_once(['x', 'X'])
                    .ok_or("--size LxA (es. 780x1688)")?;
                s.size = (
                    w.trim().parse().map_err(|e| format!("--size: {e}"))?,
                    h.trim().parse().map_err(|e| format!("--size: {e}"))?,
                );
                if s.size.0 < 64 || s.size.1 < 64 || s.size.0 > 8192 || s.size.1 > 8192 {
                    return Err("--size fuori dai limiti (64..8192)".into());
                }
            }
            "--scale" => {
                s.scale = val("--scale")?
                    .parse()
                    .map_err(|e| format!("--scale: {e}"))?;
                if !(0.5..=4.0).contains(&s.scale) {
                    return Err("--scale fuori dai limiti (0,5..4)".into());
                }
            }
            "--theme" => {
                s.theme = Some(match val("--theme")?.as_str() {
                    "dark" => ThemePref::Dark,
                    "light" => ThemePref::Light,
                    "system" => ThemePref::System,
                    o => return Err(format!("--theme: valore sconosciuto «{o}»")),
                })
            }
            "--screen" => {
                let v = val("--screen")?;
                s.screen =
                    Some(Screen::from_name(&v).ok_or(format!("--screen: «{v}» sconosciuta"))?);
            }
            "--select" => s.select = Some(val("--select")?),
            "--script" => s.script = script::parse(&val("--script")?)?,
            "--pack" => s.pack = Some(PathBuf::from(val("--pack")?)),
            "--lod" => s.lod = Some(val("--lod")?.parse().map_err(|e| format!("--lod: {e}"))?),
            "--loading" => s.loading = true,
            "--look" => {
                s.realistic = Some(match val("--look")?.as_str() {
                    "realistic" => true,
                    "simple" => false,
                    o => return Err(format!("--look: valore sconosciuto «{o}»")),
                })
            }
            "--msaa" => s.msaa = val("--msaa")?.parse().map_err(|e| format!("--msaa: {e}"))?,
            o => return Err(format!("opzione sconosciuta «{o}»")),
        }
    }
    if s.out.as_os_str().is_empty() {
        return Err("--shot richiede il percorso del PNG".into());
    }
    Ok(Some(s))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn v(s: &[&str]) -> Vec<String> {
        s.iter().map(|x| x.to_string()).collect()
    }

    #[test]
    fn parses_shot_args() {
        let a = parse_args(&v(&[
            "--shot",
            "out.png",
            "--size",
            "780x1688",
            "--scale",
            "2",
            "--theme",
            "light",
            "--screen",
            "browse",
            "--select",
            "biceps brachii",
            "--script",
            "isolate;sheet:full",
        ]))
        .unwrap()
        .unwrap();
        assert_eq!(a.size, (780, 1688));
        assert_eq!(a.scale, 2.0);
        assert_eq!(a.theme, Some(ThemePref::Light));
        assert_eq!(a.screen, Some(Screen::Browse));
        assert_eq!(a.select.as_deref(), Some("biceps brachii"));
        assert_eq!(a.script.len(), 2);
        assert!(parse_args(&v(&["--pack", "x"])).unwrap().is_none());
        assert!(parse_args(&v(&["--shot", "a.png", "--size", "10"])).is_err());
        assert!(parse_args(&v(&["--shot", "a.png", "--bogus"])).is_err());
        assert!(parse_args(&v(&["--shot", "a.png", "--script", "nope"])).is_err());
    }

    #[test]
    fn raw_input_is_fixed_step() {
        let a = parse_args(&v(&[
            "--shot", "a.png", "--size", "780x1688", "--scale", "2",
        ]))
        .unwrap()
        .unwrap();
        let r = raw_input(&a, 60, true);
        assert_eq!(r.time, Some(1.0));
        assert_eq!(r.screen_rect.unwrap().size(), egui::vec2(390.0, 844.0));
    }
}

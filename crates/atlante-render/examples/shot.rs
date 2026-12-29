//! Headless screenshots and timings of the Atlante renderer.
//!
//! ```text
//! cargo run -p atlante-render --release --example shot -- [PACK] [--lod N]
//!     [--select KEY] [--msaa 1|4] [--size WxH] [--dir DIR] [--prefix P]
//!     [--only NAME[,NAME…]] [--context K] [--light] [--realistic]
//!     [--reveal KEY] [--movement ID] [--ghosts nearest|all]
//!     [--yaw RAD] [--pitch RAD] [--with KEY[,KEY…]]
//! ```
//!
//! Writes a suite of 1280×800 images into `build-data/shots/` (or `--dir`),
//! named `<prefix><shot>.png` where the prefix defaults to `lod<N>_`:
//!
//! | shot | content |
//! |---|---|
//! | `front`, `back` | whole body, default visibility (skin, fasciae hidden) |
//! | `muscles_bones` | only Muscoli + Ossa |
//! | `selected` | `--select` muscle (default biceps brachii) outlined, camera focused on it, default visibility |
//! | `isolated` | the same muscle, everything else ghosted |
//! | `attachments` | its origin/insertion patches on the bones, muscle hidden |
//! | `skeleton` | Ossa only |
//! | `vessels_nerves` | Nervi + Arterie + Vene over ghosted bones |
//! | `light_front` | `front` on the light-theme background |
//! | `reveal` | `--reveal` structure (default diaphragm) framed from the front with the structures covering it ghosted, as the app's auto-reveal does |
//! | `movement` | `--movement` (default shoulder_abduction): role colours over ghosted bones, as the app's movement overlay |
//! | `parts` | the `--select` structure's mesh parts, each in its own colour (legend printed), with the bones opaque and everything else hidden: to check split/imported parts against their neighbours |
//!
//! `--ghosts all` draws every ghost layer (unsorted blending, the renderer
//! before the nearest-layer pre-pass); the default draws only the nearest.
//! `--context K` frames the featured muscle with K× its size (default 1.6).
//! `--only` restricts the suite; `--light` renders every shot on the light
//! background. If the pack does not exist, a small synthetic pack is used.
//! Timings (open, decode, upload, frame, pick) are printed.

use atlante_core::{Aabb, AttachmentKind, Content, Pack, Side, StructureId, System};
use atlante_render::{
    request_headless_device, synthetic, Background, Insets, OrbitCamera, SceneRenderer, ViewPreset,
    Viewport, Visibility,
};
use std::path::{Path, PathBuf};
use std::time::Instant;

const DEFAULT_PACK: &str = "D:/Apps/atlante/atlante-rs/assets/atlante.pack";
const SHOTS_DIR: &str = "D:/Apps/atlante/atlante-rs/build-data/shots";
const SUITE: &[&str] = &[
    "front",
    "back",
    "muscles_bones",
    "selected",
    "isolated",
    "attachments",
    "skeleton",
    "vessels_nerves",
    "light_front",
    "reveal",
    "movement",
    "parts",
];

/// Distinct colours for the `parts` shot (legend order).
const PART_COLOURS: &[(&str, [f32; 3])] = &[
    ("rosso", [0.85, 0.15, 0.12]),
    ("verde", [0.15, 0.70, 0.20]),
    ("blu", [0.15, 0.35, 0.90]),
    ("giallo", [0.95, 0.80, 0.10]),
    ("magenta", [0.80, 0.20, 0.75]),
    ("ciano", [0.10, 0.75, 0.80]),
];

struct Args {
    pack: PathBuf,
    lod: usize,
    select: String,
    light: bool,
    realistic: bool,
    msaa: u32,
    size: (u32, u32),
    dir: PathBuf,
    prefix: Option<String>,
    only: Option<Vec<String>>,
    context: f32,
    reveal: String,
    movement: String,
    ghosts_all: bool,
    /// Feature camera yaw / pitch override (radians).
    yaw: Option<f32>,
    pitch: Option<f32>,
    /// Extra structure keys shown (own colours) in the `parts` shot.
    with: Vec<String>,
}

fn parse_args() -> Result<Args, String> {
    let mut a = Args {
        pack: PathBuf::from(DEFAULT_PACK),
        lod: 0,
        select: "biceps brachii".into(),
        light: false,
        realistic: false,
        msaa: 4,
        size: (1280, 800),
        dir: PathBuf::from(SHOTS_DIR),
        prefix: None,
        only: None,
        context: 1.6,
        reveal: "diaphragm".into(),
        movement: "shoulder_abduction".into(),
        ghosts_all: false,
        yaw: None,
        pitch: None,
        with: Vec::new(),
    };
    let mut it = std::env::args().skip(1);
    while let Some(arg) = it.next() {
        let mut val = |name: &str| it.next().ok_or(format!("{name} needs a value"));
        match arg.as_str() {
            "--lod" => a.lod = val("--lod")?.parse().map_err(|e| format!("--lod: {e}"))?,
            "--select" => a.select = val("--select")?,
            "--yaw" => a.yaw = Some(val("--yaw")?.parse().map_err(|e| format!("--yaw: {e}"))?),
            "--pitch" => {
                a.pitch = Some(
                    val("--pitch")?
                        .parse()
                        .map_err(|e| format!("--pitch: {e}"))?,
                )
            }
            "--with" => {
                a.with = val("--with")?
                    .split(',')
                    .map(|k| k.trim().to_string())
                    .collect()
            }
            "--light" => a.light = true,
            "--realistic" => a.realistic = true,
            "--msaa" => a.msaa = val("--msaa")?.parse().map_err(|e| format!("--msaa: {e}"))?,
            "--size" => {
                let v = val("--size")?;
                let (w, h) = v.split_once('x').ok_or("--size WxH")?;
                a.size = (
                    w.parse().map_err(|e| format!("--size: {e}"))?,
                    h.parse().map_err(|e| format!("--size: {e}"))?,
                );
            }
            "--context" => {
                a.context = val("--context")?
                    .parse()
                    .map_err(|e| format!("--context: {e}"))?
            }
            "--dir" => a.dir = PathBuf::from(val("--dir")?),
            "--reveal" => a.reveal = val("--reveal")?,
            "--movement" => a.movement = val("--movement")?,
            "--ghosts" => {
                a.ghosts_all = match val("--ghosts")?.as_str() {
                    "all" => true,
                    "nearest" => false,
                    o => return Err(format!("--ghosts: nearest|all, not {o}")),
                }
            }
            "--prefix" => a.prefix = Some(val("--prefix")?),
            "--only" => {
                a.only = Some(
                    val("--only")?
                        .split(',')
                        .map(|s| s.trim().to_string())
                        .collect(),
                )
            }
            "-h" | "--help" => {
                println!(
                    "usage: shot [PACK] [--lod N] [--select KEY] [--msaa 1|4] [--size WxH] \
                     [--dir DIR] [--prefix P] [--only NAME,..] [--light] [--reveal KEY] \
                     [--movement ID] [--ghosts nearest|all]\nshots: {}",
                    SUITE.join(", ")
                );
                std::process::exit(0);
            }
            s if s.starts_with("--") => return Err(format!("unknown option {s}")),
            s => a.pack = PathBuf::from(s),
        }
    }
    if let Some(only) = &a.only {
        for n in only {
            if !SUITE.contains(&n.as_str()) {
                return Err(format!("unknown shot {n} (known: {})", SUITE.join(", ")));
            }
        }
    }
    Ok(a)
}

fn write_png(path: &Path, w: u32, h: u32, rgba: &[u8]) -> Result<(), Box<dyn std::error::Error>> {
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let file = std::io::BufWriter::new(std::fs::File::create(path)?);
    let mut enc = png::Encoder::new(file, w, h);
    enc.set_color(png::ColorType::Rgba);
    enc.set_depth(png::BitDepth::Eight);
    enc.set_source_srgb(png::SrgbRenderingIntent::Perceptual);
    enc.write_header()?.write_image_data(rgba)?;
    Ok(())
}

/// Structures hidden in the default view: skin/regions and the fasciae and
/// aponeuroses that would veil the muscles.
fn veiling(s: &atlante_core::Structure) -> bool {
    s.system == System::Regioni || s.key.contains("fascia") || s.key.contains("aponeurosis")
}

/// The structure to feature: `key` (exact, else substring), preferring the
/// subject's left side and whole muscles (groups) over parts.
fn pick_feature(content: &Content, key: &str) -> Option<StructureId> {
    let mut v = content.structures_by_key(key);
    if v.is_empty() {
        let kl = key.to_lowercase();
        v = content
            .structures
            .iter()
            .filter(|s| {
                s.key.contains(&kl)
                    || s.name_en.to_lowercase().contains(&kl)
                    || s.name_it.to_lowercase().contains(&kl)
            })
            .collect();
        v.sort_by_key(|s| s.key.len());
    }
    // Prefer the side whose family has the most attachment patches (the
    // export lacks some on one side), then the subject's left.
    let patches = |id: StructureId| {
        feature_family(content, id)
            .1
            .iter()
            .filter_map(|&m| content.structure(m))
            .map(|s| s.attachments.len())
            .sum::<usize>()
    };
    v.retain(|s| !content.mesh_descendants(s.id).is_empty());
    let shortest = v.iter().map(|s| s.key.len()).min()?;
    v.retain(|s| s.key.len() == shortest);
    v.sort_by_key(|s| (std::cmp::Reverse(patches(s.id)), s.side != Side::Left));
    v.first().map(|s| s.id)
}

/// Everything the "feature" structure stands for: itself and its mesh
/// descendants (a group such as "biceps brachii" = its heads).
fn feature_family(content: &Content, id: StructureId) -> (Vec<StructureId>, Vec<StructureId>) {
    let meshes: Vec<StructureId> = content.mesh_descendants(id).iter().map(|s| s.id).collect();
    // Attachments may hang on the group or on any descendant.
    let mut all = vec![id];
    let mut i = 0;
    while i < all.len() {
        let cur = all[i];
        all.extend(content.children(cur).map(|c| c.id));
        i += 1;
    }
    (meshes, all)
}

fn union_aabb(r: &SceneRenderer, ids: &[StructureId]) -> Aabb {
    ids.iter()
        .filter_map(|&id| r.structure_aabb(id))
        .fold(Aabb::EMPTY, |a, b| a.union(&b))
}

fn scale_about_center(a: &Aabb, k: f32) -> Aabb {
    let c = a.center();
    let h = a.extent() * 0.5 * k;
    Aabb::new(c - h, c + h)
}

fn ms(d: std::time::Duration) -> f64 {
    d.as_secs_f64() * 1e3
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = parse_args()?;
    let (w, h) = args.size;
    let t0 = Instant::now();
    let (pack, pack_bytes) = if args.pack.exists() {
        let p = Pack::read_file(&args.pack)?;
        let n = p.bytes().len();
        println!("pack: {} ({n} bytes)", args.pack.display());
        (p, n)
    } else {
        println!(
            "pack {} not found: using the synthetic scene",
            args.pack.display()
        );
        let p = Pack::from_vec(synthetic::pack_bytes())?;
        let n = p.bytes().len();
        (p, n)
    };
    let content = pack.content()?;
    let t_open = t0.elapsed();

    let Some((adapter, device, queue)) = pollster::block_on(request_headless_device()) else {
        return Err("no wgpu adapter available".into());
    };
    let info = adapter.get_info();
    println!(
        "adapter: {} ({:?}, {:?}, driver {} {})",
        info.name, info.backend, info.device_type, info.driver, info.driver_info
    );

    let mut r = SceneRenderer::new(
        &device,
        &queue,
        wgpu::TextureFormat::Rgba8UnormSrgb,
        args.msaa,
    );
    r.ghost_nearest_layer = !args.ghosts_all;
    r.set_realistic(args.realistic);
    let t1 = Instant::now();
    r.load(&pack, &content, args.lod);
    let t_load = t1.elapsed();
    let t2 = Instant::now();
    r.prepare(&queue);
    let t_upload = t2.elapsed();
    {
        let scene = r.scene();
        println!(
            "lod {}: pack {:.2} MiB; open+content {:.0} ms, decode+merge {:.0} ms, GPU upload {:.0} ms; {} objects, {} triangles, {} vertices",
            args.lod,
            pack_bytes as f64 / (1024.0 * 1024.0),
            ms(t_open),
            ms(t_load),
            ms(t_upload),
            scene.objects().len(),
            scene.triangle_count(),
            scene.positions().len()
        );
        for wmsg in scene.warnings().iter().take(10) {
            println!("warning: {wmsg}");
        }
    }

    let all_ids: Vec<StructureId> = content.structures.iter().map(|s| s.id).collect();
    let system_of = |id: StructureId| content.structure(id).map(|s| s.system);
    let default_vis = |r: &mut SceneRenderer| {
        r.set_selection(&[]);
        for s in &content.structures {
            r.show_attachments(s.id, false);
            r.set_visibility(
                s.id,
                if veiling(s) {
                    Visibility::Hidden
                } else {
                    Visibility::Visible
                },
            );
        }
    };
    // Visible systems, others hidden; optional ghosted systems.
    let systems_vis = |r: &mut SceneRenderer, visible: &[System], ghost: &[System]| {
        r.set_selection(&[]);
        for s in &content.structures {
            r.show_attachments(s.id, false);
            let v = if veiling(s) {
                Visibility::Hidden
            } else if visible.contains(&s.system) {
                Visibility::Visible
            } else if ghost.contains(&s.system) {
                Visibility::Ghost
            } else {
                Visibility::Hidden
            };
            r.set_visibility(s.id, v);
        }
    };

    default_vis(&mut r);
    let vp = Viewport::full(w, h);
    let body = r.scene().visible_aabb();
    let mut front = OrbitCamera::default();
    let (y, p) = ViewPreset::Front.angles();
    front.yaw = y;
    front.pitch = p;
    front.frame_now(&body, &vp, &Insets::ZERO);
    let mut back = front.clone();
    back.yaw = ViewPreset::Back.angles().0;
    back.frame_now(&body, &vp, &Insets::ZERO);

    let bg = |light: bool| {
        if light || args.light {
            Background::light()
        } else {
            Background::dark()
        }
    };

    // ---- timings on the default front view
    let _ = r.render_to_rgba(&queue, (w, h), &vp, &front, &bg(false))?; // warm-up
    let mut frame_ms = Vec::new();
    for _ in 0..10 {
        let t = Instant::now();
        let _ = r.render_to_rgba(&queue, (w, h), &vp, &front, &bg(false))?;
        frame_ms.push(ms(t.elapsed()));
    }
    frame_ms.sort_by(f64::total_cmp);
    // GPU frame without readback: render into a texture, submit, wait.
    let target = device.create_texture(&wgpu::TextureDescriptor {
        label: Some("shot timing target"),
        size: wgpu::Extent3d {
            width: w,
            height: h,
            depth_or_array_layers: 1,
        },
        mip_level_count: 1,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: wgpu::TextureFormat::Rgba8UnormSrgb,
        usage: wgpu::TextureUsages::RENDER_ATTACHMENT,
        view_formats: &[],
    });
    let tview = target.create_view(&Default::default());
    let mut gpu_ms = Vec::new();
    for _ in 0..10 {
        let t = Instant::now();
        r.prepare(&queue);
        let mut enc = device.create_command_encoder(&Default::default());
        r.render(&mut enc, &tview, (w, h), &vp, &front, &bg(false));
        queue.submit([enc.finish()]);
        device.poll(wgpu::PollType::wait_indefinitely())?;
        gpu_ms.push(ms(t.elapsed()));
    }
    gpu_ms.sort_by(f64::total_cmp);
    let n_picks = 400u32;
    let t = Instant::now();
    let mut hits = 0;
    for i in 0..n_picks {
        let px = (i % 20) as f32 / 20.0 * w as f32 + 16.0;
        let py = (i / 20) as f32 / 20.0 * h as f32 + 10.0;
        if r.pick(&front, &vp, px, py).is_some() {
            hits += 1;
        }
    }
    let pick_avg = ms(t.elapsed()) / n_picks as f64;
    // Picks on the body only (the grid above is mostly background).
    let mut body_hits = 0;
    let mut body_max: f64 = 0.0;
    let t = Instant::now();
    for i in 0..n_picks {
        let px = w as f32 * (0.42 + 0.16 * (i % 20) as f32 / 19.0);
        let py = h as f32 * (0.1 + 0.8 * (i / 20) as f32 / 19.0);
        let ti = Instant::now();
        if r.pick(&front, &vp, px, py).is_some() {
            body_hits += 1;
        }
        body_max = body_max.max(ms(ti.elapsed()));
    }
    let body_avg = ms(t.elapsed()) / n_picks as f64;
    println!(
        "frame {w}x{h} msaa {}: render+submit+wait median {:.2} ms (min {:.2}, max {:.2}); with readback median {:.2} ms",
        r.sample_count(),
        gpu_ms[gpu_ms.len() / 2],
        gpu_ms[0],
        gpu_ms[gpu_ms.len() - 1],
        frame_ms[frame_ms.len() / 2],
    );
    println!(
        "pick: grid avg {pick_avg:.3} ms ({hits}/{n_picks} hits); on-body avg {body_avg:.3} ms, max {body_max:.3} ms ({body_hits}/{n_picks} hits)"
    );
    if let Some((id, _)) = r.pick(&front, &vp, w as f32 / 2.0, h as f32 * 0.35) {
        if let Some(s) = content.structure(id) {
            println!(
                "pick at chest: {} '{}' ({:?})",
                s.display_name_it(),
                s.key,
                s.system
            );
        }
    }

    // ---- the featured muscle
    let feature = pick_feature(&content, &args.select);
    let (feat_meshes, feat_all) =
        feature.map_or((vec![], vec![]), |id| feature_family(&content, id));
    if let Some(id) = feature {
        let s = content.structure(id).expect("picked from content");
        let names: Vec<String> = feat_meshes
            .iter()
            .filter_map(|&m| content.structure(m).map(|s| s.display_name_it()))
            .collect();
        let atts: Vec<String> = feat_all
            .iter()
            .filter_map(|&m| content.structure(m))
            .flat_map(|s| {
                s.attachments
                    .iter()
                    .map(move |a| format!("{} {:?}", s.key, a.kind))
            })
            .collect();
        println!(
            "feature: {} '{}' -> meshes {names:?}; attachments {atts:?}",
            s.display_name_it(),
            s.key
        );
    } else {
        println!("feature '{}' not found", args.select);
    }
    let feat_box = union_aabb(&r, &feat_meshes);
    // Camera on the feature: three-quarter view from the subject's side of
    // the muscle (left muscle → eye towards +X), panel inset on the right.
    let side_sign = feature
        .and_then(|id| content.structure(id))
        .map_or(1.0, |s| if s.side == Side::Right { -1.0 } else { 1.0 });
    // No panel inset in the stills (the app passes its panel rect here).
    let insets = Insets::ZERO;
    let mut cam_feat = front.clone();
    cam_feat.yaw = 0.45 * side_sign;
    cam_feat.pitch = 0.10;
    if let Some(y) = args.yaw {
        cam_feat.yaw = y;
    }
    if let Some(p) = args.pitch {
        cam_feat.pitch = p;
    }
    if !feat_box.is_empty() {
        cam_feat.frame_now(&scale_about_center(&feat_box, args.context), &vp, &insets);
    }

    let prefix = args
        .prefix
        .clone()
        .unwrap_or_else(|| format!("lod{}_", args.lod));
    let wanted = |name: &str| {
        args.only
            .as_ref()
            .is_none_or(|o| o.iter().any(|n| n == name))
    };
    let mut written = Vec::new();
    let mut shoot = |r: &mut SceneRenderer,
                     name: &str,
                     cam: &OrbitCamera,
                     light: bool|
     -> Result<(), Box<dyn std::error::Error>> {
        let img = r.render_to_rgba(&queue, (w, h), &vp, cam, &bg(light))?;
        let path = args.dir.join(format!("{prefix}{name}.png"));
        write_png(&path, w, h, &img)?;
        println!("wrote {}", path.display());
        written.push(path);
        Ok(())
    };

    if wanted("front") {
        default_vis(&mut r);
        shoot(&mut r, "front", &front, false)?;
    }
    if wanted("back") {
        default_vis(&mut r);
        shoot(&mut r, "back", &back, false)?;
    }
    if wanted("light_front") {
        default_vis(&mut r);
        shoot(&mut r, "light_front", &front, true)?;
    }
    if wanted("muscles_bones") {
        systems_vis(&mut r, &[System::Muscoli, System::Ossa], &[]);
        shoot(&mut r, "muscles_bones", &front, false)?;
    }
    if wanted("skeleton") {
        systems_vis(&mut r, &[System::Ossa], &[]);
        shoot(&mut r, "skeleton", &front, false)?;
    }
    if wanted("vessels_nerves") {
        systems_vis(
            &mut r,
            &[System::Nervi, System::Arterie, System::Vene],
            &[System::Ossa],
        );
        shoot(&mut r, "vessels_nerves", &front, false)?;
    }
    if !feat_meshes.is_empty() {
        if wanted("selected") {
            default_vis(&mut r);
            r.set_selection(&feat_meshes);
            shoot(&mut r, "selected", &cam_feat, false)?;
        }
        if wanted("parts") {
            for &id in &all_ids {
                let v = match system_of(id) {
                    Some(System::Ossa) => Visibility::Visible,
                    _ => Visibility::Hidden,
                };
                r.set_visibility(id, v);
            }
            for (k, &id) in feat_meshes.iter().enumerate() {
                let (cname, c) = PART_COLOURS[k % PART_COLOURS.len()];
                r.set_visibility(id, Visibility::Visible);
                r.set_tint_override(id, Some(c));
                if let Some(s) = content.structure(id) {
                    println!(
                        "  part {cname}: {} [{}] {:?}",
                        s.display_name_it(),
                        s.key,
                        s.side
                    );
                }
            }
            for k in &args.with {
                for s in content.structures_by_key(k) {
                    for m in content.mesh_descendants(s.id) {
                        r.set_visibility(m.id, Visibility::Visible);
                    }
                }
            }
            r.set_selection(&[]);
            shoot(&mut r, "parts", &cam_feat, false)?;
            for &id in &feat_meshes {
                r.set_tint_override(id, None);
            }
        }
        if wanted("isolated") {
            for &id in &all_ids {
                let v = match system_of(id) {
                    Some(System::Regioni) => Visibility::Hidden,
                    _ if content.structure(id).is_some_and(veiling) => Visibility::Hidden,
                    Some(System::Ossa | System::Muscoli) => Visibility::Ghost,
                    _ => Visibility::Hidden,
                };
                r.set_visibility(id, v);
            }
            for &id in &feat_meshes {
                r.set_visibility(id, Visibility::Visible);
            }
            r.set_selection(&feat_meshes);
            shoot(&mut r, "isolated", &cam_feat, false)?;
        }
        if wanted("attachments") {
            systems_vis(&mut r, &[System::Ossa], &[]);
            for &id in &feat_all {
                r.show_attachments(id, true);
            }
            // Frame muscle + patches, seen from the front-side.
            let mut a = feat_box;
            for &id in &feat_all {
                if let Some(p) = r.scene().attachments_aabb(id) {
                    a = a.union(&p);
                }
            }
            let n_or = feat_all
                .iter()
                .filter_map(|&id| content.structure(id))
                .flat_map(|s| s.attachments.iter())
                .fold((0, 0), |(o, i), a| match a.kind {
                    AttachmentKind::Origin => (o + 1, i),
                    AttachmentKind::Insertion => (o, i + 1),
                });
            println!(
                "attachments shown: {} origin, {} insertion patches",
                n_or.0, n_or.1
            );
            let mut cam = cam_feat.clone();
            cam.frame_now(&scale_about_center(&a, 1.15), &vp, &insets);
            shoot(&mut r, "attachments", &cam, false)?;
        }
    }
    drop(shoot);

    // ---- ghost-heavy states: auto-reveal and movement overlay
    let gpu_median =
        |r: &mut SceneRenderer, cam: &OrbitCamera| -> Result<f64, Box<dyn std::error::Error>> {
            let mut v = Vec::new();
            for i in 0..11 {
                let t = Instant::now();
                r.prepare(&queue);
                let mut enc = device.create_command_encoder(&Default::default());
                r.render(&mut enc, &tview, (w, h), &vp, cam, &bg(false));
                queue.submit([enc.finish()]);
                device.poll(wgpu::PollType::wait_indefinitely())?;
                if i > 0 {
                    v.push(ms(t.elapsed()));
                }
            }
            v.sort_by(f64::total_cmp);
            Ok(v[v.len() / 2])
        };
    let mut extra = Vec::new();
    {
        // Worst case for the ghost passes: "Sfuma le altre" on the whole body.
        default_vis(&mut r);
        for s in &content.structures {
            if !veiling(s) {
                r.set_visibility(s.id, Visibility::Ghost);
            }
        }
        if let Some(&m) = feat_meshes.first() {
            r.set_visibility(m, Visibility::Visible);
        }
        println!(
            "frame with the whole body ghosted: median {:.2} ms",
            gpu_median(&mut r, &front)?
        );
    }
    if wanted("reveal") {
        if let Some(rid) = pick_feature(&content, &args.reveal) {
            let (meshes, _) = feature_family(&content, rid);
            default_vis(&mut r);
            r.set_selection(&meshes);
            let a = union_aabb(&r, &meshes);
            let mut cam = front.clone();
            cam.frame_now(&scale_about_center(&a, 1.35), &vp, &insets);
            let t = Instant::now();
            let occ = r.scene().occlusion(&cam, &vp, &vp, &meshes, 64);
            let t_occ = ms(t.elapsed());
            println!(
                "reveal {}: {}/{} points covered, {} structures in front, occlusion test {t_occ:.2} ms",
                args.reveal,
                occ.occluded,
                occ.samples,
                occ.occluders.len()
            );
            if occ.hidden_fraction() > 0.5 {
                for id in &occ.occluders {
                    r.set_visibility(*id, Visibility::Ghost);
                }
            }
            println!(
                "frame with reveal ghosts: median {:.2} ms",
                gpu_median(&mut r, &cam)?
            );
            let img = r.render_to_rgba(&queue, (w, h), &vp, &cam, &bg(false))?;
            let path = args.dir.join(format!("{prefix}reveal.png"));
            write_png(&path, w, h, &img)?;
            println!("wrote {}", path.display());
            extra.push(path);
        } else {
            println!("reveal '{}' not found", args.reveal);
        }
    }
    if wanted("movement") {
        let mv = content
            .joints
            .iter()
            .flat_map(|j| j.movements.iter().map(move |m| (j, m)))
            .find(|(_, m)| m.id == args.movement);
        if let Some((joint, mv)) = mv {
            let mut roles: Vec<(StructureId, atlante_core::Role)> = Vec::new();
            for (keys, role) in [
                (&mv.agonists, atlante_core::Role::Agonist),
                (&mv.synergists, atlante_core::Role::Synergist),
                (&mv.antagonists, atlante_core::Role::Antagonist),
            ] {
                for k in keys {
                    if let Some(s) = content.structure_by_key_side(k, Side::Left) {
                        for m in content.mesh_descendants(s.id) {
                            if !roles.iter().any(|(i, _)| *i == m.id) {
                                roles.push((m.id, role));
                            }
                        }
                    }
                }
            }
            r.set_selection(&[]);
            for s in &content.structures {
                r.show_attachments(s.id, false);
                let role = roles.iter().find(|(i, _)| *i == s.id).map(|(_, r)| *r);
                let v = if role.is_some() {
                    Visibility::Visible
                } else if s.system == System::Ossa && !veiling(s) {
                    Visibility::Ghost
                } else {
                    Visibility::Hidden
                };
                r.set_visibility(s.id, v);
                r.set_highlight(s.id, role.map(|ro| ro.color().map(|c| c as f32 / 255.0)));
            }
            let mut frame: Vec<StructureId> = roles.iter().map(|(i, _)| *i).collect();
            for b in &joint.bones {
                if let Some(s) = content.structure_by_key_side(b, Side::Left) {
                    frame.extend(content.mesh_descendants(s.id).iter().map(|m| m.id));
                }
            }
            let a = union_aabb(&r, &frame);
            let mut cam = front.clone();
            cam.frame_now(&scale_about_center(&a, 1.15), &vp, &insets);
            println!(
                "movement {}: {} role meshes; frame median {:.2} ms",
                mv.id,
                roles.len(),
                gpu_median(&mut r, &cam)?
            );
            let img = r.render_to_rgba(&queue, (w, h), &vp, &cam, &bg(false))?;
            let path = args.dir.join(format!("{prefix}movement.png"));
            write_png(&path, w, h, &img)?;
            println!("wrote {}", path.display());
            extra.push(path);
            for s in &content.structures {
                r.set_highlight(s.id, None);
            }
        } else {
            println!("movement '{}' not found", args.movement);
        }
    }
    println!("{} images written", written.len() + extra.len());
    Ok(())
}

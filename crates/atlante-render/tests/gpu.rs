//! Headless GPU tests on the synthetic scene. Skipped (not failed) when no
//! wgpu adapter is available.

// Pixels and rows are handled as plain `&[u8]` slices here on purpose.
#![allow(clippy::chunks_exact_to_as_chunks)]

use atlante_core::Pack;
use atlante_render::{
    request_headless_device, synthetic, Background, Insets, OrbitCamera, OutlineColors,
    SceneRenderer, Viewport, Visibility,
};

const W: u32 = 320;
const H: u32 = 240;

fn device() -> Option<(wgpu::Device, wgpu::Queue)> {
    match pollster::block_on(request_headless_device()) {
        Some((a, d, q)) => {
            eprintln!("adapter: {:?}", a.get_info().name);
            Some((d, q))
        }
        None => {
            eprintln!("SKIPPED: no wgpu adapter available");
            None
        }
    }
}

fn setup(
    device: &wgpu::Device,
    queue: &wgpu::Queue,
    format: wgpu::TextureFormat,
    msaa: u32,
) -> (SceneRenderer, OrbitCamera) {
    let pack = Pack::from_vec(synthetic::pack_bytes()).unwrap();
    let content = pack.content().unwrap();
    let mut r = SceneRenderer::new(device, queue, format, msaa);
    r.load(&pack, &content, 0);
    let mut cam = OrbitCamera::default();
    cam.frame_now(&r.scene_aabb(), &Viewport::full(W, H), &Insets::ZERO);
    (r, cam)
}

fn is_white(p: &[u8]) -> bool {
    p[0] >= 245 && p[1] >= 245 && p[2] >= 245
}

fn is_dark_rim(p: &[u8]) -> bool {
    // #06262B, allowing for MSAA blending at the edges.
    p[0] < 40 && p[1] < 75 && p[2] < 85
}

fn count(img: &[u8], f: impl Fn(&[u8]) -> bool) -> usize {
    img.chunks_exact(4).filter(|p| f(p)).count()
}

#[test]
fn renders_scene_with_selection_outline() {
    let Some((device, queue)) = device() else {
        return;
    };
    for msaa in [1, 4] {
        let (mut r, cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, msaa);
        let vp = Viewport::full(W, H);
        let bg = Background::dark();
        let plain = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
        assert_eq!(plain.len(), (W * H * 4) as usize);
        // Not uniform.
        let first = &plain[0..4];
        let differing = plain.chunks_exact(4).filter(|p| p != &first).count();
        assert!(
            differing > (W * H / 10) as usize,
            "image almost uniform ({differing})"
        );
        // Background corner is close to the outer background colour (#0F1418).
        let c = &plain[0..3];
        assert!(c[0] < 40 && c[1] < 45 && c[2] < 50, "corner {c:?}");

        r.set_selection(&[synthetic::FRONT_SPHERE]);
        let sel = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
        let white_plain = count(&plain, is_white);
        let white_sel = count(&sel, is_white);
        // Pixels that became the dark rim colour because of the selection.
        let dark_new = plain
            .chunks_exact(4)
            .zip(sel.chunks_exact(4))
            .filter(|(a, b)| a != b && is_dark_rim(b))
            .count();
        eprintln!(
            "msaa {msaa}: white {white_plain} -> {white_sel}, new dark rim pixels {dark_new}"
        );
        assert!(white_sel > white_plain + 80, "white inner rim missing");
        assert!(dark_new > 40, "dark outer rim missing");

        // The outline pixels lie around the sphere: its centre pixel is unchanged.
        let centre = cam
            .project(
                &vp,
                r.structure_aabb(synthetic::FRONT_SPHERE).unwrap().center(),
            )
            .unwrap();
        let k = ((centre.y as u32 * W + centre.x as u32) * 4) as usize;
        assert_eq!(&plain[k..k + 4], &sel[k..k + 4]);
        // CPU picking agrees with what is drawn there.
        assert_eq!(
            r.pick(&cam, &vp, centre.x, centre.y).map(|h| h.0),
            Some(synthetic::FRONT_SPHERE)
        );
    }
}

#[test]
fn outline_inner_rim_takes_the_configured_colour() {
    let Some((device, queue)) = device() else {
        return;
    };
    let (mut r, cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 1);
    let vp = Viewport::full(W, H);
    let bg = Background::dark();
    r.set_selection(&[synthetic::FRONT_SPHERE]);
    // Amber #FFB84D, the dark theme's selection colour.
    let amber = |p: &[u8]| p[0] >= 245 && (170..=200).contains(&p[1]) && (60..=95).contains(&p[2]);
    let white = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    assert_eq!(r.outline_colors(), OutlineColors::default());
    r.set_outline_colors(OutlineColors {
        inner: [1.0, 0xB8 as f32 / 255.0, 0x4D as f32 / 255.0],
        ..OutlineColors::default()
    });
    let coloured = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let (a0, a1) = (count(&white, amber), count(&coloured, amber));
    let (w0, w1) = (count(&white, is_white), count(&coloured, is_white));
    eprintln!("amber {a0} -> {a1}, white {w0} -> {w1}");
    assert!(a1 > a0 + 80, "amber inner rim missing");
    assert!(w1 + 80 < w0, "white rim still drawn");
    // The dark outer rim is unchanged.
    assert_eq!(count(&white, is_dark_rim), count(&coloured, is_dark_rim));
}

#[test]
fn ghost_and_hidden_change_the_image() {
    let Some((device, queue)) = device() else {
        return;
    };
    let (mut r, cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 1);
    let vp = Viewport::full(W, H);
    let bg = Background::dark();
    let centre = cam
        .project(
            &vp,
            r.structure_aabb(synthetic::BACK_BOX).unwrap().center()
                + atlante_core::glam::Vec3::new(0.1, 0.2, 0.0),
        )
        .unwrap();
    let k = ((centre.y as u32 * W + centre.x as u32) * 4) as usize;
    let opaque = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    r.set_visibility(synthetic::BACK_BOX, Visibility::Ghost);
    let ghost = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    r.set_visibility(synthetic::BACK_BOX, Visibility::Hidden);
    let hidden = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let lum = |img: &[u8]| img[k] as u32 + img[k + 1] as u32 + img[k + 2] as u32;
    eprintln!(
        "box pixel: opaque {:?} ghost {:?} hidden {:?}",
        &opaque[k..k + 3],
        &ghost[k..k + 3],
        &hidden[k..k + 3]
    );
    // Bone is bright, the ghost lets the dark background through, hidden shows only background.
    assert!(lum(&opaque) > lum(&ghost) + 150);
    assert!(lum(&ghost) > lum(&hidden));
}

#[test]
fn linear_and_srgb_targets_match() {
    let Some((device, queue)) = device() else {
        return;
    };
    let vp = Viewport::full(W, H);
    let bg = Background::light();
    let (mut a, cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 1);
    let (mut b, _) = setup(&device, &queue, wgpu::TextureFormat::Bgra8Unorm, 1);
    let ia = a.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let ib = b.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let diff: u64 = ia
        .iter()
        .zip(&ib)
        .map(|(x, y)| (*x as i32 - *y as i32).unsigned_abs() as u64)
        .sum();
    let mean = diff as f64 / ia.len() as f64;
    eprintln!("mean abs difference sRGB vs manual encoding: {mean:.3}");
    assert!(mean < 1.5, "mean difference {mean}");
}

#[test]
fn viewport_subrect_leaves_outside_as_background() {
    let Some((device, queue)) = device() else {
        return;
    };
    let (mut r, mut cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 4);
    // Scene in the right half only; left half covered by a "panel".
    let vp = Viewport::new(W as f32 / 2.0, 0.0, W as f32 / 2.0, H as f32);
    cam.frame_now(&r.scene_aabb(), &vp, &Insets::ZERO);
    let bg = Background::dark();
    let img = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let left_px: Vec<&[u8]> = img
        .chunks_exact((W * 4) as usize)
        .flat_map(|row| row[..(W * 2) as usize].chunks_exact(4))
        .collect();
    let odd: Vec<(usize, &[u8])> = left_px
        .iter()
        .enumerate()
        .filter(|(_, p)| **p != left_px[0])
        .map(|(i, p)| (i, *p))
        .collect();
    if let Some((i, p)) = odd.first() {
        let half = (W / 2) as usize;
        eprintln!(
            "{} odd pixels in the left half, first at ({}, {}) = {:?}, clear = {:?}",
            odd.len(),
            i % half,
            i / half,
            p,
            left_px[0]
        );
    }
    assert!(odd.is_empty(), "left half must be a flat clear colour");
    // ... equal to the outer background colour #0F1418.
    let c = left_px[0];
    assert!(
        c[0].abs_diff(0x0F) <= 2
            && c[1].abs_diff(0x14) <= 2
            && c[2].abs_diff(0x18) <= 2
            && c[3] == 255,
        "{c:?}"
    );
    let right_distinct = img
        .chunks_exact((W * 4) as usize)
        .flat_map(|row| row[(W * 2) as usize..].chunks_exact(4))
        .filter(|p| *p != left_px[0])
        .count();
    assert!(right_distinct > 1000);
}

/// The realistic look changes the picture, keeps the silhouettes, works for
/// meshes without texture coordinates, and switching it off restores the
/// flat look exactly.
#[test]
fn realistic_look_toggles() {
    let Some((device, queue)) = device() else {
        return;
    };
    let (mut r, cam) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 1);
    let vp = Viewport::full(W, H);
    let bg = Background::dark();
    let flat = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    r.set_realistic(true);
    assert!(r.realistic() && r.scene().realistic());
    let real = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let changed = flat
        .chunks_exact(4)
        .zip(real.chunks_exact(4))
        .filter(|(a, b)| a != b)
        .count();
    let (mut hidden, _) = setup(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 1);
    hidden.scene_mut().set_visibility_all(Visibility::Hidden);
    let empty = hidden
        .render_to_rgba(&queue, (W, H), &vp, &cam, &bg)
        .unwrap();
    let body = count_diff(&flat, &empty);
    assert!(body > 500, "synthetic scene too small ({body})");
    assert!(changed * 10 > body * 9, "{changed} of {body} changed");
    // Background pixels are untouched, and nothing turned black or NaN.
    assert_eq!(count_diff(&real, &empty), body);
    let black = real.chunks_exact(4).filter(|p| p[..3] == [0, 0, 0]).count();
    assert_eq!(black, 0);

    // A highlight still dominates the texture.
    r.set_highlight(synthetic::FRONT_SPHERE, Some([0.1, 0.9, 0.2]));
    let hl = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    let green = count(&hl, |p| {
        p[1] > p[0].saturating_add(40) && p[1] > p[2].saturating_add(40)
    });
    assert!(green > 100, "highlight lost ({green})");
    r.set_highlight(synthetic::FRONT_SPHERE, None);

    r.set_realistic(false);
    let back = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
    assert_eq!(back, flat);
}

/// The cornea lets the structure behind it show, in both looks.
#[test]
fn clear_media_are_translucent() {
    let Some((device, queue)) = device() else {
        return;
    };
    let vp = Viewport::full(W, H);
    let bg = Background::dark();
    let shot = |key: &str, behind: Visibility, realistic: bool| {
        let (mut content, meshes) = synthetic::scene_parts();
        for s in &mut content.structures {
            if s.id == synthetic::FRONT_SPHERE {
                s.key = key.into();
                s.system = atlante_core::System::Organi;
            }
        }
        let mut r = SceneRenderer::new(&device, &queue, wgpu::TextureFormat::Rgba8UnormSrgb, 4);
        r.set_scene(atlante_render::Scene::from_meshes(&content, &meshes));
        r.set_realistic(realistic);
        r.set_visibility(synthetic::BACK_BOX, behind);
        let mut cam = OrbitCamera::default();
        cam.frame_now(
            &r.structure_aabb(synthetic::FRONT_SPHERE).unwrap(),
            &vp,
            &Insets::ZERO,
        );
        let img = r.render_to_rgba(&queue, (W, H), &vp, &cam, &bg).unwrap();
        let at = ((H * 9 / 16 * W + W * 9 / 16) * 4) as usize;
        [img[at], img[at + 1], img[at + 2]].map(i32::from)
    };
    let apart = |a: [i32; 3], b: [i32; 3]| (0..3).map(|i| (a[i] - b[i]).abs()).sum::<i32>();
    for look in [false, true] {
        let change = |key| {
            apart(
                shot(key, Visibility::Visible, look),
                shot(key, Visibility::Hidden, look),
            )
        };
        assert!(change("cornea") > 90, "realistic {look}");
        assert_eq!(change("sclera"), 0, "realistic {look}");
    }
}

fn count_diff(a: &[u8], b: &[u8]) -> usize {
    a.chunks_exact(4)
        .zip(b.chunks_exact(4))
        .filter(|(a, b)| a != b)
        .count()
}

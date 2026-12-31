//! Behaviour checks on the real data pack (no GPU): visibility and undo,
//! layer peeling, persistence of favourites across two app runs, CPU
//! picking at a known screen position, the attachments footprint, the
//! camera turning to face posterior muscles, auto-reveal of deep structures,
//! picking through ghosts and the live change of level of detail.

use crate::actions::Action;
use crate::app::{App, AppOptions, EMBEDDED_PACK};
use crate::settings::{Persisted, Storage};
use crate::state::{AppState, SceneBounds};
use atlante_core::{Content, Pack, SearchIndex, Side, StructureId, System};
use atlante_render::{Insets, OrbitCamera, Scene, ViewPreset, Viewport, Visibility as V};
use std::sync::{Arc, OnceLock};

struct Fixture {
    pack: Pack,
    content: Arc<Content>,
    search: Arc<SearchIndex>,
    bounds: SceneBounds,
    scene: Scene,
}

/// Pack, content and the LOD 1 scene bounds, built once for all tests.
fn fixture() -> &'static Fixture {
    static F: OnceLock<Fixture> = OnceLock::new();
    F.get_or_init(|| {
        let pack = Pack::from_static(EMBEDDED_PACK).expect("pack incorporato");
        let content = Arc::new(pack.content().expect("contenuti"));
        let search = Arc::new(SearchIndex::build(&content));
        let scene = Scene::load(&pack, &content, 1);
        let bounds = SceneBounds::from_scene(&scene, &content);
        Fixture {
            pack,
            content,
            search,
            bounds,
            scene,
        }
    })
}

fn state() -> AppState {
    let f = fixture();
    let mut st = AppState::new(f.content.clone(), f.search.clone(), Persisted::default());
    st.bounds = f.bounds.clone();
    st
}

fn id(st: &AppState, key: &str) -> StructureId {
    st.find_structure(key)
        .unwrap_or_else(|| panic!("{key} non trovato"))
}

fn vis(st: &AppState, i: StructureId) -> V {
    st.effective_visibility(st.content.structure(i).unwrap())
}

#[test]
fn isolate_hide_undo_and_show_all_on_real_data() {
    let mut st = state();
    let biceps = id(&st, "biceps brachii");
    let deltoid = id(&st, "deltoid");
    let nerve = st
        .content
        .structures
        .iter()
        .find(|s| s.system == System::Nervi && s.mesh.is_some())
        .unwrap()
        .id;
    assert_eq!(vis(&st, nerve), V::Hidden, "nerves are off by default");

    st.apply(Action::Select(biceps));
    st.apply(Action::Isolate);
    assert_eq!(vis(&st, deltoid), V::Hidden);
    let heads = st.selection_targets();
    assert!(!heads.is_empty());
    assert!(heads.iter().all(|&h| vis(&st, h) == V::Visible));
    st.apply(Action::Undo);
    assert_eq!(vis(&st, deltoid), V::Visible, "undo restores after isolate");

    st.apply(Action::Hide);
    assert!(heads.iter().all(|&h| vis(&st, h) == V::Hidden));
    st.apply(Action::Undo);
    assert!(
        heads.iter().all(|&h| vis(&st, h) == V::Visible),
        "undo restores after hide"
    );

    st.apply(Action::Select(deltoid));
    st.apply(Action::GhostOthers);
    assert_eq!(vis(&st, heads[0]), V::Ghost);
    st.apply(Action::Select(biceps));
    st.apply(Action::Hide);
    st.apply(Action::ShowAll);
    assert_eq!(
        vis(&st, heads[0]),
        V::Visible,
        "Mostra tutto clears hide and ghost"
    );
    assert_eq!(vis(&st, deltoid), V::Visible);
}

#[test]
fn peeling_removes_superficial_muscles_first() {
    let mut st = state();
    let layer = |k: &str| {
        let s = st.content.structure(id(&st, k)).unwrap();
        s.layer
    };
    // Pairs (superficial, deeper) of the same region.
    let pairs = [
        ("deltoid", "supraspinatus"),
        ("pectoralis major", "pectoralis minor"),
        ("gastrocnemius", "soleus"),
        ("gluteus maximus", "gluteus minimus"),
    ];
    for (a, b) in pairs {
        assert!(
            layer(a) < layer(b),
            "{a} ({}) sopra {b} ({})",
            layer(a),
            layer(b)
        );
    }
    let deltoid = id(&st, "deltoid");
    let supra = id(&st, "supraspinatus");
    let target = layer("deltoid") + 1;
    st.apply(Action::SetLayer(target));
    assert_eq!(
        vis(&st, deltoid),
        V::Hidden,
        "the superficial muscle goes first"
    );
    assert_eq!(vis(&st, supra), V::Visible, "the deeper one stays");
    // Every visible muscle is at least as deep as the peel depth.
    for s in st
        .content
        .structures
        .iter()
        .filter(|s| s.system == System::Muscoli)
    {
        if s.layer < target {
            assert_eq!(vis(&st, s.id), V::Hidden, "{}", s.key);
        }
    }
    st.apply(Action::Undo);
    assert_eq!(vis(&st, deltoid), V::Visible);
}

fn temp_dir(name: &str) -> std::path::PathBuf {
    let d = std::env::temp_dir().join(format!("atlante-test-{name}-{}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    d
}

fn run_frame(app: &mut App) {
    let raw = egui::RawInput {
        screen_rect: Some(egui::Rect::from_min_size(
            egui::Pos2::ZERO,
            egui::vec2(390.0, 844.0),
        )),
        time: Some(0.0),
        ..Default::default()
    };
    let (mut out, _) = app.frame(raw, None);
    out.textures_delta.clear();
}

#[test]
fn favourites_persist_across_two_runs() {
    let dir = temp_dir("preferiti");
    let opts = || AppOptions {
        storage: Storage::at(&dir),
        lod: Some(1),
        load_budget: std::time::Duration::from_millis(1),
    };
    let biceps;
    {
        let mut app = App::new(Pack::from_static(EMBEDDED_PACK).unwrap(), opts()).unwrap();
        biceps = app.state.find_structure("biceps brachii").unwrap();
        app.state.apply(Action::ToggleFavorite(biceps));
        run_frame(&mut app); // saves at the end of the frame
        app.shutdown();
    }
    let file = Storage::at(&dir).path().unwrap();
    let text = std::fs::read_to_string(&file).expect("file delle preferenze scritto");
    assert!(text.contains("biceps brachii"), "{text}");
    {
        let app = App::new(Pack::from_static(EMBEDDED_PACK).unwrap(), opts()).unwrap();
        assert!(
            app.state.is_favorite(biceps),
            "favourite restored on the second run"
        );
        assert_eq!(app.state.favorite_ids(), vec![biceps]);
    }
    let _ = std::fs::remove_dir_all(&dir);
}

#[test]
fn tap_on_the_biceps_picks_the_biceps() {
    let f = fixture();
    let st = state();
    let mut scene = Scene::load(&f.pack, &f.content, 1);
    for s in &f.content.structures {
        scene.set_visibility(s.id, st.effective_visibility(s));
    }
    let biceps = id(&st, "biceps brachii");
    let family = st.attachment_family(biceps);
    let a = f.bounds.union(&family);
    let vp = Viewport::full(800, 1200);
    let mut cam = OrbitCamera::new(a.center(), 1.0);
    (cam.yaw, cam.pitch) = ViewPreset::Front.angles();
    cam.frame_now(&a, &vp, &Insets::default());
    // The belly of the muscle: a bit above the centre of its box.
    let p = cam
        .project(&vp, a.center())
        .expect("in front of the camera");
    let (hit, _) = scene
        .pick(&cam, &vp, p.x, p.y)
        .expect("something under the finger");
    assert!(
        family.contains(&hit),
        "atteso il bicipite, colpito {:?}",
        f.content.structure(hit).map(|s| &s.key)
    );
    // Hidden structures are not pickable: hide the biceps and tap again.
    for &h in &family {
        scene.set_visibility(h, V::Hidden);
    }
    if let Some((h, _)) = scene.pick(&cam, &vp, p.x, p.y) {
        assert!(!family.contains(&h));
    }
    // Empty background (corner of a whole-body front view): nothing.
    cam.frame_now(&f.bounds.scene, &vp, &Insets::default());
    assert!(scene.pick(&cam, &vp, 2.0, 2.0).is_none());
}

#[test]
fn attachments_show_the_bones_the_muscle_attaches_to() {
    let st = state();
    let biceps = id(&st, "biceps brachii");
    let owners: Vec<_> = st
        .attachment_family(biceps)
        .into_iter()
        .filter(|i| st.bounds.patches.contains_key(i))
        .collect();
    assert!(
        !owners.is_empty(),
        "the biceps has origin/insertion patches"
    );
    let bones = st.bounds.bones_under_patches(&st.content, &owners, 0.004);
    let keys: Vec<&str> = bones
        .iter()
        .filter_map(|&b| st.content.structure(b))
        .map(|s| s.key.as_str())
        .collect();
    assert!(keys.iter().any(|k| k.contains("scapula")), "{keys:?}");
    assert!(keys.iter().any(|k| k.contains("radius")), "{keys:?}");
}

#[test]
fn opening_a_posterior_muscle_turns_the_model() {
    let mut st = state();
    st.view.viewport = Viewport::full(1440, 900);
    for (key, want) in [
        ("gastrocnemius", Some(ViewPreset::Back)),
        ("gluteus maximus", Some(ViewPreset::Back)),
    ] {
        let i = id(&st, key);
        let t = st.mesh_targets(i);
        assert_eq!(st.facing_side(&t), want, "{key}");
    }
    // Front muscles never turn the model round.
    for key in [
        "biceps brachii",
        "rectus abdominis",
        "pectoralis major",
        "quadriceps femoris",
    ] {
        let t = st.mesh_targets(id(&st, key));
        assert_ne!(st.facing_side(&t), Some(ViewPreset::Back), "{key}");
    }
    let g = id(&st, "gastrocnemius");
    st.apply(Action::OpenStructure(g));
    st.camera.finish_animation();
    assert!(st.camera.yaw.cos() < 0.0, "looking from behind");
}

// ------------------------------------------------------------ auto-reveal

/// State + its own copy of the LOD 1 scene, kept in sync like the app does.
fn state_and_scene() -> (AppState, Scene) {
    let mut st = state();
    st.view.viewport = Viewport::full(1440, 900);
    let mut scene = fixture().scene.clone();
    crate::app::sync_scene(&st, &mut scene);
    (st, scene)
}

/// What the app does at the end of a frame: sync, auto-reveal, sync.
fn end_frame(st: &mut AppState, scene: &mut Scene) -> bool {
    crate::app::sync_scene(st, scene);
    let changed = st.resolve_auto_reveal(scene);
    crate::app::sync_scene(st, scene);
    changed
}

fn hidden_fraction(st: &AppState, scene: &Scene) -> f32 {
    let vp = st.view.viewport;
    let t = st.selection_targets();
    scene
        .occlusion(
            &st.camera.settled(),
            &vp,
            &vp,
            &t,
            crate::actions::REVEAL_SAMPLES,
        )
        .hidden_fraction()
}

/// Opens `key` as a list / search result would and checks that it ends up
/// visible in context: before, mostly covered; after, the covering
/// structures are ghosts (undoable), the target is opaque and mostly in
/// view, and the time spent is within budget.
fn check_auto_reveal(key: &str) -> (AppState, Scene) {
    let (mut st, mut scene) = state_and_scene();
    let target = id(&st, key);
    st.apply(Action::OpenStructure(target));
    crate::app::sync_scene(&st, &mut scene);
    let before = hidden_fraction(&st, &scene);
    assert!(
        before > crate::actions::REVEAL_MIN_HIDDEN,
        "{key}: coperto solo al {before}"
    );
    let hidden_before = st.vis.count(V::Hidden);
    let t0 = std::time::Instant::now();
    assert!(
        st.resolve_auto_reveal(&scene),
        "{key}: nessuna struttura sfumata"
    );
    let ms = t0.elapsed().as_secs_f64() * 1e3;
    crate::app::sync_scene(&st, &mut scene);
    // < 5 ms is the budget in release; debug builds are ~10× slower.
    let budget = if cfg!(debug_assertions) { 80.0 } else { 5.0 };
    assert!(ms < budget, "{key}: auto-reveal {ms:.1} ms");
    let ghosts = st.vis.auto_ghost_count();
    assert!(ghosts > 0);
    // Ghosts, not hidden: the context stays on screen.
    assert_eq!(st.vis.count(V::Hidden), hidden_before);
    for &t in &st.selection_targets() {
        assert_eq!(vis(&st, t), V::Visible, "{key}: the target stays opaque");
        assert!(!st.vis.is_auto_ghost(t));
    }
    let after = hidden_fraction(&st, &scene);
    assert!(
        after < 0.15,
        "{key}: still {after} covered after the reveal"
    );
    assert!(
        st.ui
            .toast
            .as_ref()
            .is_some_and(|t| t.text.contains("Sfumat")),
        "{key}: {:?}",
        st.ui.toast
    );
    eprintln!("{key}: coperto {before:.2} -> {after:.2}, {ghosts} sfumate, {ms:.2} ms");
    (st, scene)
}

#[test]
fn auto_reveal_diaphragm() {
    check_auto_reveal("diaphragm");
}

#[test]
fn auto_reveal_supraspinatus() {
    let (st, _) = check_auto_reveal("supraspinatus");
    // From the front it lies under clavicle, pectorals and deltoid; from
    // behind under the trapezius only: the model turns round.
    assert!(st.camera.settled().yaw.cos() < 0.0, "looking from behind");
    let keys: Vec<&str> = st
        .content
        .structures
        .iter()
        .filter(|s| st.vis.is_auto_ghost(s.id))
        .map(|s| s.key.as_str())
        .collect();
    assert!(
        keys.iter()
            .any(|k| k.contains("trapezius") || k.contains("deltoid")),
        "{keys:?}"
    );
}

#[test]
fn auto_reveal_psoas_major() {
    let (st, _) = check_auto_reveal("psoas major");
    assert!(
        st.camera.settled().yaw.cos() > 0.0,
        "the psoas is seen from the front"
    );
}

#[test]
fn a_tap_never_turns_the_model() {
    let (mut st, mut scene) = state_and_scene();
    let yaw = st.camera.yaw;
    st.apply(Action::Select(id(&st, "supraspinatus")));
    end_frame(&mut st, &mut scene);
    assert_eq!(st.camera.settled().yaw, yaw);
}

#[test]
fn auto_reveal_is_undoable_and_cleared() {
    let (mut st, mut scene) = check_auto_reveal("diaphragm");
    let ghosted: Vec<StructureId> = st
        .content
        .structures
        .iter()
        .filter(|s| st.vis.is_auto_ghost(s.id))
        .map(|s| s.id)
        .collect();
    // Undo: one step brings the covering structures back.
    st.apply(Action::Undo);
    assert_eq!(st.vis.auto_ghost_count(), 0);
    assert!(ghosted.iter().all(|&g| vis(&st, g) == V::Visible));
    assert_eq!(st.selection.len(), 1, "undo does not touch the selection");

    // A new selection drops it (and undo does not bring it back).
    let (mut st, mut scene2) = check_auto_reveal("diaphragm");
    let biceps = id(&st, "biceps brachii");
    st.apply(Action::Select(biceps));
    end_frame(&mut st, &mut scene2);
    assert_eq!(
        st.vis.auto_ghost_count(),
        0,
        "a superficial muscle needs no reveal"
    );
    st.apply(Action::Undo);
    assert_eq!(
        st.vis.auto_ghost_count(),
        0,
        "undo must not restore an old reveal"
    );

    // "Mostra tutto" clears it.
    let (mut st, _) = check_auto_reveal("diaphragm");
    st.apply(Action::ShowAll);
    assert_eq!(st.vis.auto_ghost_count(), 0);

    // Explicit choices win: an occluder made visible with the eye stays
    // opaque; after Isola nothing is ghosted automatically.
    let first = ghosted[0];
    let mut st2 = state();
    st2.view.viewport = Viewport::full(1440, 900);
    st2.vis.push_undo();
    st2.vis
        .set_override(first, crate::state::VisOverride::Visible);
    st2.apply(Action::OpenStructure(id(&st2, "diaphragm")));
    end_frame(&mut st2, &mut scene);
    assert!(st2.vis.auto_ghost_count() > 0);
    assert_eq!(vis(&st2, first), V::Visible, "explicit choice kept");
    st2.apply(Action::Isolate);
    assert_eq!(st2.vis.auto_ghost_count(), 0);
    let d = id(&st2, "diaphragm");
    st2.apply(Action::OpenStructure(d));
    end_frame(&mut st2, &mut scene);
    assert_eq!(st2.vis.auto_ghost_count(), 0, "isolated: nothing covers it");
}

#[test]
fn superficial_muscle_is_not_revealed() {
    let (mut st, mut scene) = state_and_scene();
    st.apply(Action::OpenStructure(id(&st, "biceps brachii")));
    assert!(!end_frame(&mut st, &mut scene));
    assert_eq!(st.vis.auto_ghost_count(), 0);
}

#[test]
fn selecting_a_structure_of_a_system_that_is_off_shows_only_it() {
    let mut st = state();
    let nerves: Vec<StructureId> = st
        .content
        .structures
        .iter()
        .filter(|s| s.system == System::Nervi && s.mesh.is_some())
        .map(|s| s.id)
        .take(2)
        .collect();
    assert_eq!(vis(&st, nerves[0]), V::Hidden);
    st.apply(Action::Select(nerves[0]));
    assert_eq!(vis(&st, nerves[0]), V::Visible);
    assert_eq!(vis(&st, nerves[1]), V::Hidden, "not the whole system");
    assert!(!st.vis.system_on(System::Nervi));
    let toast = st.ui.toast.clone().expect("toast").text;
    assert!(toast.contains("Nervi spento"), "{toast}");
    st.apply(Action::Undo);
    assert_eq!(vis(&st, nerves[0]), V::Hidden);
}

// ------------------------------------------------------- pick through ghosts

#[test]
fn tap_on_a_muscle_ghosted_by_attachments_keeps_it_selected() {
    let (mut st, mut scene) = state_and_scene();
    let biceps = id(&st, "biceps brachii");
    st.apply(Action::Select(biceps));
    st.apply(Action::SetAttachments(true));
    end_frame(&mut st, &mut scene);
    let heads = st.selection_targets();
    assert!(
        heads.iter().all(|&h| scene.visibility(h) == V::Ghost),
        "muscle ghosted"
    );
    let family = st.attachment_family(biceps);
    let a = st.bounds.union(&heads);
    let vp = Viewport::full(800, 1200);
    let mut cam = OrbitCamera::new(a.center(), 1.0);
    (cam.yaw, cam.pitch) = ViewPreset::Front.angles();
    cam.frame_now(&a, &vp, &Insets::default());
    let p = cam.project(&vp, a.center()).unwrap();
    let (hit, _) = scene.pick(&cam, &vp, p.x, p.y).expect("hit");
    assert!(
        family.contains(&hit),
        "{:?}",
        st.content.structure(hit).map(|s| &s.key)
    );
}

#[test]
fn tap_through_auto_reveal_ghosts_reaches_the_deep_structure() {
    let (mut st, mut scene) = state_and_scene();
    let d = id(&st, "diaphragm");
    st.apply(Action::OpenStructure(d));
    crate::app::sync_scene(&st, &mut scene);
    let cam = st.camera.settled();
    let vp = st.view.viewport;
    let targets = st.selection_targets();
    // Screen points of the diaphragm covered before the reveal.
    let mut covered = Vec::new();
    for s in &st.content.structures {
        if !targets.contains(&s.id) {
            continue;
        }
        let Some(a) = scene.structure_aabb(s.id) else {
            continue;
        };
        for i in 0..64 {
            let f = |k: u32| (((i * 7 + k * 13) % 64) as f32 + 0.5) / 64.0;
            let q = a.min + (a.max - a.min) * atlante_core::glam::Vec3::new(f(1), f(2), f(3));
            if let Some(px) = cam.project(&vp, q) {
                if let Some((h, _)) = scene.pick(&cam, &vp, px.x, px.y) {
                    if !targets.contains(&h) {
                        covered.push(px);
                    }
                }
            }
        }
    }
    assert!(covered.len() > 10);
    assert!(end_frame(&mut st, &mut scene));
    let through = covered
        .iter()
        .filter(|px| {
            scene
                .pick(&cam, &vp, px.x, px.y)
                .is_some_and(|(h, _)| targets.contains(&h))
        })
        .count();
    assert!(
        through * 3 >= covered.len(),
        "only {through}/{} taps reach the diaphragm",
        covered.len()
    );
    // Tapping it keeps it selected and does not undo the reveal.
    let ghosts = st.vis.auto_ghost_count();
    st.apply(Action::Select(d));
    end_frame(&mut st, &mut scene);
    assert_eq!(st.vis.auto_ghost_count(), ghosts);
}

// ------------------------------------------------------------ live LOD

#[test]
fn quality_change_applies_live_keeping_selection_visibility_and_camera() {
    let Some((_a, device, queue)) = pollster::block_on(atlante_render::request_headless_device())
    else {
        eprintln!("SKIPPED: no wgpu adapter available");
        return;
    };
    let mut r =
        atlante_render::SceneRenderer::new(&device, &queue, wgpu::TextureFormat::Rgba8Unorm, 1);
    let mut app = App::new(
        Pack::from_static(EMBEDDED_PACK).unwrap(),
        AppOptions {
            storage: Storage::in_memory(),
            lod: Some(1),
            load_budget: std::time::Duration::from_millis(50),
        },
    )
    .unwrap();
    let frame = |app: &mut App, r: &mut atlante_render::SceneRenderer| {
        let raw = egui::RawInput {
            screen_rect: Some(egui::Rect::from_min_size(
                egui::Pos2::ZERO,
                egui::vec2(1440.0, 900.0),
            )),
            ..Default::default()
        };
        let (mut out, _) = app.frame(raw, Some(r));
        out.textures_delta.clear();
    };
    let mut guard = 0;
    while app.is_loading() {
        frame(&mut app, &mut r);
        guard += 1;
        assert!(guard < 2000);
    }
    for _ in 0..3 {
        frame(&mut app, &mut r); // initial framing settles
    }
    let tris_light = r.scene().triangle_count();
    let biceps = app.state.find_structure("biceps brachii").unwrap();
    let deltoid = app.state.find_structure("deltoid").unwrap();
    app.state.apply(Action::Select(deltoid));
    app.state.apply(Action::Hide);
    app.state.apply(Action::Select(biceps));
    app.state.camera.finish_animation();
    app.state.camera.yaw = 0.7;
    frame(&mut app, &mut r);
    let cam = app.state.camera.clone();

    app.state.apply(Action::SetLod(Some(0)));
    frame(&mut app, &mut r);
    assert!(app.is_reloading(), "a background reload starts");
    assert!(!app.is_loading(), "no loading screen");
    assert!(app.state.lod_reload.is_some());
    assert!(app
        .state
        .ui
        .toast
        .as_ref()
        .is_some_and(|t| t.text.contains("qualità 3D")));
    guard = 0;
    while app.is_reloading() {
        // The old scene stays drawable meanwhile.
        assert_eq!(r.scene().triangle_count(), tris_light);
        frame(&mut app, &mut r);
        guard += 1;
        assert!(guard < 5000);
    }
    assert_eq!(app.lod, 0);
    assert!(app.state.lod_reload.is_none());
    assert!(
        r.scene().triangle_count() > tris_light,
        "the detailed scene is on screen"
    );
    assert_eq!(app.state.selection, vec![biceps]);
    assert_eq!(app.state.camera.yaw, cam.yaw);
    assert_eq!(app.state.camera.distance, cam.distance);
    let d = app.state.content.structure(deltoid).unwrap();
    assert_eq!(
        app.state.effective_visibility(d),
        V::Hidden,
        "visibility kept"
    );
    for t in app.state.mesh_targets(deltoid) {
        assert_eq!(
            r.scene().visibility(t),
            V::Hidden,
            "renderer synced after the swap"
        );
    }
    assert!(r
        .scene()
        .selection()
        .iter()
        .all(|s| app.state.selection_targets().contains(s)));
    assert!(!r.scene().selection().is_empty());
    // Back to the same level: nothing to do.
    app.state.apply(Action::SetLod(None)); // automatic = 0 on desktop
    frame(&mut app, &mut r);
    assert!(!app.is_reloading());
}

#[test]
fn the_skin_comes_with_eyes_and_lips() {
    let mut st = state();
    let find = |st: &AppState, key: &str, side: Side| {
        let s = st
            .content
            .structures
            .iter()
            .find(|s| s.key == key && s.side == side);
        s.unwrap_or_else(|| panic!("{key} non trovato")).id
    };
    let mut face: Vec<StructureId> = ["sclera", "iris", "cornea", "choroid"]
        .iter()
        .flat_map(|k| [Side::Left, Side::Right].map(|s| find(&st, k, s)))
        .collect();
    face.extend([id(&st, "upper lip"), id(&st, "lower lip")]);
    let stomach = id(&st, "stomach");
    let all = |st: &AppState, v: V| face.iter().all(|&i| vis(st, i) == v);
    assert!(all(&st, V::Hidden), "organs and skin are off at start");

    st.apply(Action::SetSystem(System::Regioni, true));
    assert!(!st.vis.system_on(System::Organi));
    assert!(all(&st, V::Visible));
    assert_eq!(vis(&st, stomach), V::Hidden, "no other organ comes along");
    // The eyes can still be hidden, and come back with the skin.
    st.apply(Action::Select(face[0]));
    st.apply(Action::Hide);
    assert_eq!(vis(&st, face[0]), V::Hidden);
    st.apply(Action::SetSystem(System::Regioni, false));
    assert!(all(&st, V::Hidden));
    st.apply(Action::SetSystem(System::Regioni, true));
    assert!(all(&st, V::Visible));
    // Both systems on, then only the organs.
    st.apply(Action::SetSystem(System::Organi, true));
    st.apply(Action::SetSystem(System::Regioni, false));
    assert!(all(&st, V::Visible));
}

#[test]
fn an_isolated_group_comes_without_its_coverings() {
    let mut st = state();
    let (heart, sac) = (id(&st, "heart"), id(&st, "fibrous pericardium"));
    let wall = id(&st, "left ventricle");
    st.apply(Action::Select(heart));
    st.apply(Action::Isolate);
    assert_eq!((vis(&st, wall), vis(&st, sac)), (V::Visible, V::Hidden));
    // Chosen by itself, a covering shows.
    st.apply(Action::Select(sac));
    st.apply(Action::Isolate);
    assert_eq!((vis(&st, wall), vis(&st, sac)), (V::Hidden, V::Visible));
}

#[test]
fn the_other_body_replaces_only_its_own_parts() {
    use atlante_core::Body;
    let mut st = AppState::open(fixture().content.clone(), Persisted::default());
    st.bounds = fixture().bounds.clone();
    let (prostate, humerus) = (id(&st, "prostate"), id(&st, "humerus"));
    st.apply(Action::SetSystem(System::Nervi, true));
    st.apply(Action::Select(humerus));
    let male = st.content.clone();
    st.apply(Action::SetBody(Body::Female));
    assert!(st.content.structure(prostate).is_none());
    assert_eq!(st.vis.effective(prostate), V::Hidden);
    assert!(st.search.search("prostata", 20).iter().all(|h| {
        !matches!(h.target, atlante_core::SearchTarget::Structure(i) if i == prostate)
    }));
    assert_eq!(
        st.selection,
        vec![humerus],
        "what both bodies have stays selected"
    );
    assert!(st.vis.system_on(System::Nervi), "the switches stay");
    assert!(st.persisted().settings.body == Body::Female);
    st.apply(Action::SetBody(Body::Male));
    assert!(
        Arc::ptr_eq(&st.content, &male),
        "the same content comes back"
    );
    assert!(st.content.structure(prostate).is_some());
}

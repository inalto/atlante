//! Root UI: lays out navigation, panels, sheet and the 3D view for the
//! current size class, and hosts the screens.

use crate::actions::Action;
use crate::i18n::{t, tf};
use crate::layout::{self, dim, LayoutInput, ShellLayout, SizeClass};
use crate::screens::{self, Host, HostKind};
use crate::state::{AppState, Screen, SheetDetent};
use crate::theme::{self, radius, space, TextSize, Weight};
use crate::viewport::{self, Gestures};
use crate::widgets;
use atlante_render::{Insets, Scene, Viewport};
use egui::{pos2, vec2, Align2, CornerRadius, Rect, Sense, Stroke, Ui};

/// Shell state that is not part of the app model (animations, gestures).
#[derive(Debug, Clone, Default)]
pub struct ShellState {
    /// Current animated sheet height (points); `None` before the first frame.
    sheet_h: Option<f32>,
    /// Height at drag start and accumulated drag.
    sheet_drag: Option<(f32, f32)>,
    sheet_vel: f32,
    pub gestures: Gestures,
    pub last_layout: Option<ShellLayout>,
}

/// Progress information shown by the loading screen.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Loading {
    pub progress: f32,
    pub meshes_done: usize,
    pub meshes_total: usize,
}

/// Draws the whole UI for one frame.
pub fn ui(
    ui: &mut Ui,
    app: &mut AppState,
    shell: &mut ShellState,
    scene: Option<&Scene>,
    loading: Option<Loading>,
) {
    let ctx = ui.ctx().clone();
    if let Some(l) = loading {
        loading_screen(ui, l);
        return;
    }
    let screen_rect = ctx.viewport_rect();
    let safe = ctx.content_rect();
    let dt = ctx.input(|i| i.stable_dt).clamp(0.0, 0.1);

    // ---- sheet height animation (compact)
    let class = SizeClass::from_size(safe.width(), safe.height());
    let body = (safe.height() - dim::BOTTOM_BAR).max(0.0);
    let target = layout::detent_height(app.ui.sheet, body);
    let mut h = shell.sheet_h.unwrap_or(target);
    if let Some((start, acc)) = shell.sheet_drag {
        h = (start - acc).clamp(layout::sheet_heights(body)[0] * 0.8, body);
    } else if (h - target).abs() > 0.5 {
        let tk = theme::tokens(&ctx);
        if tk.reduce_motion || class != SizeClass::Compact {
            h = target;
        } else {
            // Critically damped approach, ~300 ms.
            let k = 1.0 - (-dt / 0.07).exp();
            h += (target - h) * k;
            if (h - target).abs() <= 0.5 {
                h = target;
            }
            ctx.request_repaint();
        }
    } else {
        h = target;
    }
    shell.sheet_h = Some(h);

    // Expanded: the detail pane exists only while there is something to
    // show in it (a selection or a movement); otherwise the 3D view gets
    // the whole width.
    let detail_open = !app.selection.is_empty() || app.movement.is_some();
    let lay = layout::compute(&LayoutInput {
        screen: screen_rect,
        safe,
        current: app.screen,
        sheet_height: h,
        panel_open: app.ui.panel_open,
        detail_open,
        left_handed: app.settings.left_handed,
    });

    // ---- view geometry for the renderer and for framing (pixels)
    let ppp = ctx.pixels_per_point();
    let vp = Viewport::new(
        lay.viewport.left() * ppp,
        lay.viewport.top() * ppp,
        lay.viewport.width() * ppp,
        lay.viewport.height() * ppp,
    );
    let [l, r, t, b] = lay.covered();
    app.view.viewport = vp;
    app.view.insets = Insets {
        left: l * ppp,
        right: r * ppp,
        top: t * ppp,
        bottom: b * ppp,
    };
    app.view.pixels_per_point = ppp;
    for (pi, panel_open) in [false, true].into_iter().enumerate() {
        for (di, d) in [SheetDetent::Peek, SheetDetent::Half, SheetDetent::Full]
            .into_iter()
            .enumerate()
        {
            let settled = layout::compute(&LayoutInput {
                screen: screen_rect,
                safe,
                current: app.screen,
                sheet_height: layout::detent_height(d, body),
                panel_open,
                detail_open,
                left_handed: app.settings.left_handed,
            });
            let [l, r, t, b] = settled.covered();
            app.view.settled[pi][di] = Insets {
                left: l * ppp,
                right: r * ppp,
                top: t * ppp,
                bottom: b * ppp,
            };
        }
    }
    if app.needs_initial_frame && app.bounds.loaded {
        app.needs_initial_frame = false;
        app.frame_visible(Some(atlante_render::ViewPreset::Front));
        app.camera.finish_animation();
    }

    // ---- 3D view interaction (first = lowest in the hit test)
    viewport::interact(ui, app, &lay, scene, &mut shell.gestures);

    // ---- floating controls
    viewport::controls(ui, app, &lay);

    // ---- panels
    match lay.class {
        SizeClass::Compact => compact_sheet(ui, app, shell, &lay),
        SizeClass::PhoneLandscape => {
            if let Some(r) = lay.side_sheet {
                widgets::float_surface(ui, r, radius::CARD);
                let _ = ui.interact(
                    r,
                    ui.scope_id().with("side-sheet-block"),
                    Sense::click_and_drag(),
                );
                let inner = r.shrink2(vec2(space::L, space::M));
                host_screen(ui, app, inner, HostKind::SideSheet, app.screen);
            }
        }
        SizeClass::Medium => {
            if let Some(r) = lay.right_pane {
                widgets::side_panel(ui, r, "side-panel", true, |ui| {
                    let inner = Rect::from_min_max(
                        pos2(r.left() + space::L, safe.top() + space::L),
                        pos2(r.right().min(safe.right()) - space::L, safe.bottom()),
                    );
                    host_screen(ui, app, inner, HostKind::SidePanel, app.screen);
                });
            }
        }
        SizeClass::Expanded => {
            if let Some(r) = lay.left_pane {
                widgets::side_panel(ui, r, "left-pane", false, |ui| {
                    let inner = Rect::from_min_max(
                        pos2(r.left() + space::L, safe.top() + space::L),
                        pos2(r.right() - space::L, safe.bottom()),
                    );
                    host_screen(ui, app, inner, HostKind::LeftPane, app.screen);
                });
            }
            if let Some(r) = lay.right_pane {
                widgets::side_panel(ui, r, "detail-pane", true, |ui| {
                    let inner = Rect::from_min_max(
                        pos2(r.left() + space::L, safe.top() + space::L),
                        pos2(r.right().min(safe.right()) - space::L, safe.bottom()),
                    );
                    host_screen(ui, app, inner, HostKind::DetailPane, Screen::Explore);
                });
            }
        }
    }

    // ---- desktop hint while the detail pane is collapsed
    if lay.class == SizeClass::Expanded
        && app.screen == Screen::Explore
        && lay.right_pane.is_none()
        && app.ui.toast.is_none()
    {
        gesture_hint(ui, lay.viewport);
    }

    // ---- navigation
    if let Some(bar) = lay.bottom_bar {
        bottom_bar(ui, app, bar, safe);
    }
    if let Some(rail) = lay.rail {
        nav_rail(ui, app, rail, safe, lay.class);
    }

    // ---- overlays
    viewport::context_menu(&ctx, app);
    viewport::keyboard(&ctx, app);
    crate::update::overlay(&ctx, app, &lay);
    if let Some(toast) = app.ui.toast.clone() {
        let left = toast.until - app.time;
        if left <= 0.0 {
            app.ui.toast = None;
        } else {
            let opacity = (left / 0.25).min(1.0) as f32;
            let area = layout::toast_area(&lay, space::M);
            widgets::toast(&ctx, area, &toast.text, opacity);
            ctx.request_repaint_after(std::time::Duration::from_millis(50));
        }
    }
    shell.last_layout = Some(lay);
}

/// Draws `screen` inside `rect`, publishing the [`Host`] information.
fn host_screen(ui: &mut Ui, app: &mut AppState, rect: Rect, kind: HostKind, screen: Screen) {
    screens::set_host(
        ui.ctx(),
        Host {
            kind,
            width: rect.width(),
        },
    );
    let mut child = ui.new_child(
        egui::UiBuilder::new()
            .id_salt(("screen", kind as u8))
            .max_rect(rect)
            .layout(egui::Layout::top_down(egui::Align::Min)),
    );
    child.set_clip_rect(rect.intersect(ui.clip_rect()));
    screens::show(screen, &mut child, app);
}

fn compact_sheet(ui: &mut Ui, app: &mut AppState, shell: &mut ShellState, lay: &ShellLayout) {
    let Some(sheet) = lay.sheet else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    widgets::sheet_frame(ui, sheet);
    // Body blocks the 3D view; drags on it do nothing (content scrolls).
    let _ = ui.interact(
        sheet,
        ui.scope_id().with("sheet-body"),
        Sense::click_and_drag(),
    );
    let handle = Rect::from_min_size(sheet.min, vec2(sheet.width(), 28.0));
    let resp = widgets::sheet_handle(
        ui,
        handle,
        ui.scope_id().with("sheet-handle"),
        t("Trascina o tocca per cambiare l'altezza"),
    );
    let body = lay.sheet_body;
    if resp.drag_started() {
        shell.sheet_drag = Some((sheet.height(), 0.0));
        shell.sheet_vel = 0.0;
    }
    if resp.dragged() {
        if let Some((_, acc)) = &mut shell.sheet_drag {
            *acc += resp.drag_delta().y;
        }
        let dt = ui.ctx().input(|i| i.stable_dt).max(1e-3);
        shell.sheet_vel = 0.6 * shell.sheet_vel + 0.4 * resp.drag_delta().y / dt;
    }
    if resp.drag_stopped() {
        let d = layout::snap_detent(sheet.height(), shell.sheet_vel, body);
        shell.sheet_drag = None;
        app.apply(Action::SetSheet(d));
        ui.ctx().request_repaint();
    } else if resp.clicked() {
        app.apply(Action::SetSheet(app.ui.sheet.next()));
    }
    let inner = Rect::from_min_max(
        pos2(sheet.left() + space::L, handle.bottom()),
        pos2(sheet.right() - space::L, sheet.bottom()),
    );
    if inner.height() > 8.0 {
        host_screen(ui, app, inner, HostKind::Sheet, app.screen);
    }
    // Hairline above the bar for separation.
    ui.painter().hline(
        sheet.x_range(),
        sheet.bottom(),
        Stroke::new(1.0, tk.pal.divider),
    );
}

/// Hint pill at the bottom right of the 3D view of the expanded layout,
/// on the row of the view-preset buttons, shown while nothing is selected
/// (the detail pane is collapsed then): mouse gestures and the main keys.
/// Purely visual, never intercepts input.
fn gesture_hint(ui: &mut Ui, viewport: Rect) {
    let tk = theme::tokens(ui.ctx());
    let text = t("Clic: seleziona  ·  trascina: ruota  ·  tasto destro: sposta  ·  rotella: zoom  ·  F inquadra  ·  I isola");
    let lead = 28.0 * tk.icon_scale();
    // Leave the left part of the row to the view-preset buttons.
    let room = viewport.width() - 440.0 - space::M;
    if room < 240.0 {
        return;
    }
    let p = ui.painter();
    let g = p.layout(
        text.to_owned(),
        tk.font(TextSize::Caption, Weight::Medium),
        tk.pal.text2,
        (room - lead - space::L * 2.0).min(900.0),
    );
    let size = vec2(
        g.size().x + lead + space::L * 2.0,
        (g.size().y + space::S * 2.0).max(36.0),
    );
    let rect = Rect::from_min_size(
        pos2(
            viewport.right() - space::M - size.x,
            viewport.bottom() - space::M - 4.0 - size.y,
        ),
        size,
    );
    let r = CornerRadius::same(18);
    widgets::paint_shadow(ui, rect, 18, 0);
    let p = ui.painter();
    p.rect_filled(rect, r, tk.pal.float_bg);
    p.rect_stroke(
        rect,
        r,
        Stroke::new(1.0, tk.pal.divider),
        egui::StrokeKind::Inside,
    );
    widgets::paint_icon(
        p,
        rect.left() + space::L + lead / 2.0 - 4.0,
        rect.center().y,
        egui_phosphor::regular::HAND_TAP,
        tk.icon_font(18.0),
        tk.pal.accent,
    );
    p.galley(
        pos2(
            rect.left() + space::L + lead,
            rect.center().y - g.size().y / 2.0,
        ),
        g,
        tk.pal.text2,
    );
}

fn bottom_bar(ui: &mut Ui, app: &mut AppState, bar: Rect, safe: Rect) {
    let tk = theme::tokens(ui.ctx());
    ui.painter()
        .rect_filled(bar, CornerRadius::ZERO, tk.pal.bg1);
    let _ = ui.interact(
        bar,
        ui.scope_id().with("bar-block"),
        Sense::click_and_drag(),
    );
    let row = Rect::from_min_max(
        pos2(safe.left(), bar.top()),
        pos2(safe.right(), bar.top() + dim::BOTTOM_BAR),
    );
    let n = Screen::ALL.len() as f32;
    let w = row.width() / n;
    for (i, s) in Screen::ALL.iter().enumerate() {
        let r = Rect::from_min_size(
            pos2(row.left() + i as f32 * w, row.top()),
            vec2(w, row.height()),
        );
        if widgets::nav_item(ui, r, s.icon(), t(s.label_it()), app.screen == *s).clicked() {
            app.apply(Action::Navigate(*s));
        }
    }
}

fn nav_rail(ui: &mut Ui, app: &mut AppState, rail: Rect, safe: Rect, class: SizeClass) {
    let tk = theme::tokens(ui.ctx());
    ui.painter()
        .rect_filled(rail, CornerRadius::ZERO, tk.pal.bg1);
    ui.painter().vline(
        rail.right(),
        rail.y_range(),
        Stroke::new(1.0, tk.pal.divider),
    );
    let _ = ui.interact(
        rail,
        ui.scope_id().with("rail-block"),
        Sense::click_and_drag(),
    );
    let compact = class == SizeClass::PhoneLandscape;
    let item_h = if compact { 60.0 } else { 72.0 };
    let mut y = safe.top() + if compact { space::S } else { space::L };
    if !compact {
        // Brand mark.
        let c = pos2(rail.center().x.min(safe.left() + 40.0), y + 20.0);
        ui.painter().circle_filled(c, 20.0, tk.pal.accent_soft());
        ui.painter().text(
            c,
            Align2::CENTER_CENTER,
            "A",
            tk.title_font(TextSize::Title),
            tk.pal.accent,
        );
        y += 40.0 + space::XL;
    }
    let x0 = rail.right() - class.rail_width();
    for s in Screen::ALL {
        let r = Rect::from_min_size(pos2(x0, y), vec2(class.rail_width(), item_h));
        if widgets::nav_item(ui, r, s.icon(), t(s.label_it()), app.screen == s).clicked() {
            app.apply(Action::Navigate(s));
        }
        y += item_h + if compact { 0.0 } else { space::XS };
    }
}

fn loading_screen(ui: &mut Ui, l: Loading) {
    let ctx = ui.ctx().clone();
    let tk = theme::tokens(&ctx);
    let screen = ctx.viewport_rect();
    let safe = ctx.content_rect();
    let p = ui.painter();
    p.rect_filled(screen, CornerRadius::ZERO, tk.pal.bg0);
    let c = safe.center();
    let w = (safe.width() - 64.0).clamp(200.0, 360.0);
    // Mark.
    p.circle_filled(pos2(c.x, c.y - 92.0), 36.0, tk.pal.accent_soft());
    p.text(
        pos2(c.x, c.y - 92.0),
        Align2::CENTER_CENTER,
        egui_phosphor::regular::PERSON_SIMPLE,
        tk.icon_font(36.0),
        tk.pal.accent,
    );
    p.text(
        pos2(c.x, c.y - 36.0),
        Align2::CENTER_CENTER,
        "Atlante",
        tk.title_font(TextSize::Display),
        tk.pal.text,
    );
    p.text(
        pos2(c.x, c.y - 6.0),
        Align2::CENTER_CENTER,
        t("Anatomia umana, muscoli e cinesiologia"),
        tk.font(TextSize::Body, Weight::Regular),
        tk.pal.text2,
    );
    // Progress bar.
    let bar = Rect::from_center_size(pos2(c.x, c.y + 40.0), vec2(w, 6.0));
    p.rect_filled(bar, CornerRadius::same(3), tk.pal.bg3);
    let fill = Rect::from_min_size(
        bar.min,
        vec2(bar.width() * l.progress.clamp(0.0, 1.0), bar.height()),
    );
    p.rect_filled(fill, CornerRadius::same(3), tk.pal.accent);
    p.text(
        pos2(c.x, bar.bottom() + space::M),
        Align2::CENTER_TOP,
        tf(
            "Caricamento del modello… {} %",
            &[&((l.progress * 100.0).round() as u32)],
        ),
        tk.font(TextSize::Caption, Weight::Medium),
        tk.pal.text2,
    );
    // Wrapped and centred: one line on wide screens, two on phones.
    let mut job = egui::text::LayoutJob::simple(
        t("Dati aperti: Z-Anatomy, BodyParts3D, Wikidata. Licenza CC BY-SA 4.0.").to_owned(),
        tk.font(TextSize::Caption, Weight::Regular),
        tk.pal.text3,
        (safe.width() - 2.0 * space::L).max(120.0),
    );
    job.halign = egui::Align::Center;
    let credit = ctx.fonts_mut(|f| f.layout_job(job));
    p.galley(
        pos2(c.x, safe.bottom() - space::XL - credit.size().y),
        credit,
        tk.pal.text3,
    );
    let _ = (l.meshes_done, l.meshes_total);
    ctx.request_repaint();
}

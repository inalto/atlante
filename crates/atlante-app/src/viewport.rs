//! The 3D view: gestures, keyboard shortcuts, floating controls, the
//! layers popover and the context menu (ux.md §3).
//!
//! | action | touch | mouse / keyboard |
//! |---|---|---|
//! | orbit | 1-finger drag | left drag |
//! | pan | 2-finger drag | right / middle drag, Shift + left drag |
//! | zoom | pinch | wheel towards the pointer, `+` / `-` |
//! | select | tap | click, Ctrl+click adds |
//! | focus | double tap | double click, `F` |
//! | menu | long press 500 ms | right click |
//! | deselect | tap on empty space | `Esc` |

use crate::actions::Action;
use crate::i18n::{t, tf};
use crate::layout::{fab_column, ShellLayout, SizeClass};
use crate::state::AppState;
use crate::theme::{self, radius, space, TextSize, Weight};
use crate::widgets::{self, ButtonKind};
use atlante_core::{Body, Role, StructureId, System};
use atlante_render::{Scene, ViewPreset};
use egui::{pos2, vec2, Align2, Context, Key, PointerButton, Pos2, Rect, Sense, Ui};
use egui_phosphor::regular as icon;

/// Tap-vs-drag threshold (points).
pub const TAP_SLOP: f32 = 8.0;
/// Long press duration (seconds).
pub const LONG_PRESS: f64 = 0.5;

#[derive(Debug, Clone, Copy, PartialEq)]
struct Press {
    origin: Pos2,
    time: f64,
    moved: bool,
    long_fired: bool,
    touch: bool,
}

/// Gesture recogniser state kept across frames by the shell.
#[derive(Debug, Clone, Default)]
pub struct Gestures {
    press: Option<Press>,
    last_hover: Option<Pos2>,
    was_multi: bool,
}

/// Picks the structure under a point (points) of the 3D view.
pub fn pick(app: &AppState, scene: Option<&Scene>, pos: Pos2) -> Option<StructureId> {
    let scene = scene?;
    let ppp = app.view.pixels_per_point;
    scene
        .pick(&app.camera, &app.view.viewport, pos.x * ppp, pos.y * ppp)
        .map(|(id, _)| id)
}

/// Handles pointer and touch input on the 3D view. Must run before any
/// overlay is added so overlays win the hit test.
pub fn interact(
    ui: &mut Ui,
    app: &mut AppState,
    layout: &ShellLayout,
    scene: Option<&Scene>,
    g: &mut Gestures,
) {
    let rect = layout.viewport;
    let id = ui.scope_id().with("viewport3d");
    let resp = ui.interact(rect, id, Sense::click_and_drag());
    let ctx = ui.ctx().clone();
    let ppp = app.view.pixels_per_point;
    let vp = app.view.viewport;
    let (multi, zoom, pan2, modifiers, any_touches, time, events) = ctx.input(|i| {
        (
            i.multi_touch(),
            i.zoom_delta(),
            i.multi_touch().map(|m| m.translation_delta),
            i.modifiers,
            i.any_touches(),
            i.time,
            i.events.clone(),
        )
    });

    // ---- multi-touch: pinch zoom + two-finger pan (cancels the 1-finger gesture)
    if let Some(m) = multi {
        if resp.contains_pointer() || resp.dragged() || g.was_multi {
            g.was_multi = true;
            g.press = None;
            let c = m.center_pos;
            if (zoom - 1.0).abs() > 1e-4 {
                app.camera.zoom_at(1.0 / zoom, c.x * ppp, c.y * ppp, &vp);
            }
            if let Some(d) = pan2 {
                app.camera.pan(d.x * ppp, d.y * ppp, &vp);
            }
            ctx.request_repaint();
        }
        return;
    }
    if g.was_multi {
        // Wait until every finger is lifted before starting a new gesture.
        if !any_touches {
            g.was_multi = false;
        }
        return;
    }

    // ---- press tracking (tap slop + long press)
    if resp.is_pointer_button_down_on() {
        let pos = resp.interact_pointer_pos();
        match (&mut g.press, pos) {
            (None, Some(p)) => {
                g.press = Some(Press {
                    origin: p,
                    time,
                    moved: false,
                    long_fired: false,
                    touch: any_touches,
                })
            }
            (Some(pr), Some(p)) if p.distance(pr.origin) > TAP_SLOP => pr.moved = true,
            _ => {}
        }
    }
    if let Some(pr) = &mut g.press {
        let primary = ctx.input(|i| i.pointer.button_down(PointerButton::Primary));
        if pr.touch && primary && !pr.moved && !pr.long_fired {
            let elapsed = time - pr.time;
            if elapsed >= LONG_PRESS {
                pr.long_fired = true;
                if let Some(t) = pick(app, scene, pr.origin) {
                    app.apply(Action::OpenContextMenu {
                        target: t,
                        pos: pr.origin,
                    });
                }
            } else {
                ctx.request_repaint_after(std::time::Duration::from_secs_f64(
                    LONG_PRESS - elapsed + 0.01,
                ));
            }
        }
    }

    // ---- drag: orbit / pan
    if resp.dragged() {
        let moved = g.press.is_none_or(|p| p.moved);
        let d = resp.drag_delta();
        if moved && d != egui::Vec2::ZERO {
            let pan = resp.dragged_by(PointerButton::Secondary)
                || resp.dragged_by(PointerButton::Middle)
                || (resp.dragged_by(PointerButton::Primary) && modifiers.shift);
            if pan {
                app.camera.pan(d.x * ppp, d.y * ppp, &vp);
            } else {
                app.camera.orbit(d.x, d.y);
            }
            app.ui.context_menu = None;
        }
    }

    // ---- taps
    let long_fired = g.press.is_some_and(|p| p.long_fired);
    if resp.double_clicked() {
        if let Some(pos) = resp.interact_pointer_pos() {
            match pick(app, scene, pos) {
                Some(t) => {
                    app.apply(Action::Select(t));
                    app.apply(Action::Focus);
                }
                None => app.apply(Action::ResetView),
            }
        }
    } else if resp.clicked() && !long_fired {
        if let Some(pos) = resp.interact_pointer_pos() {
            app.ui.context_menu = None;
            app.ui.layers_open = false;
            match pick(app, scene, pos) {
                Some(t) if modifiers.command => app.apply(Action::ToggleSelect(t)),
                Some(t) => {
                    app.apply(Action::Select(t));
                    if app.ui.sheet == crate::state::SheetDetent::Full {
                        app.apply(Action::SetSheet(crate::state::SheetDetent::Half));
                    }
                }
                None => app.apply(Action::ClearSelection),
            }
        }
    } else if resp.secondary_clicked() {
        if let Some(pos) = resp.interact_pointer_pos() {
            match pick(app, scene, pos) {
                Some(t) => app.apply(Action::OpenContextMenu { target: t, pos }),
                None => app.apply(Action::CloseContextMenu),
            }
        }
    }
    if !resp.is_pointer_button_down_on() && !resp.dragged() {
        g.press = None;
    }

    // ---- wheel zoom towards the pointer (no modifier; Ctrl+wheel and
    // trackpad pinch arrive as zoom_delta)
    if resp.contains_pointer() {
        let hover = ctx.input(|i| i.pointer.hover_pos());
        if let Some(h) = hover {
            let mut factor = 1.0f32;
            for e in &events {
                if let egui::Event::MouseWheel {
                    unit,
                    delta,
                    modifiers,
                    ..
                } = e
                {
                    if modifiers.command || modifiers.ctrl {
                        continue;
                    }
                    let dy = match unit {
                        egui::MouseWheelUnit::Point => delta.y,
                        egui::MouseWheelUnit::Line => delta.y * 40.0,
                        egui::MouseWheelUnit::Page => delta.y * rect.height(),
                    };
                    factor *= (-dy * 0.0018).exp();
                }
            }
            if (zoom - 1.0).abs() > 1e-4 {
                factor /= zoom;
            }
            if (factor - 1.0).abs() > 1e-5 {
                app.camera.zoom_at(factor, h.x * ppp, h.y * ppp, &vp);
                ctx.request_repaint();
            }
        }
    }

    // ---- desktop hover highlight
    let hover_pos = (!any_touches && resp.hovered() && !resp.dragged())
        .then(|| ctx.input(|i| i.pointer.hover_pos()))
        .flatten();
    if hover_pos != g.last_hover {
        g.last_hover = hover_pos;
        let h = hover_pos.and_then(|p| pick(app, scene, p));
        app.apply(Action::Hover(h));
    }
    if hover_pos.is_some() && app.hover.is_some() {
        ctx.set_cursor_icon(egui::CursorIcon::PointingHand);
    }
}

/// Keyboard shortcuts (ux.md §3). Ignored while a text field has focus.
pub fn keyboard(ctx: &Context, app: &mut AppState) {
    if ctx.egui_wants_keyboard_input() {
        return;
    }
    let mut acts: Vec<Action> = Vec::new();
    let vp = app.view.viewport;
    ctx.input_mut(|i| {
        let m = i.modifiers;
        let k = |i: &mut egui::InputState, key: Key| i.key_pressed(key) && !m.command && !m.alt;
        if i.consume_key(egui::Modifiers::COMMAND, Key::Z) {
            acts.push(Action::Undo);
        }
        if k(i, Key::I) {
            acts.push(Action::Isolate);
        }
        if k(i, Key::H) {
            acts.push(if m.shift {
                Action::ShowAll
            } else {
                Action::Hide
            });
        }
        if k(i, Key::G) {
            acts.push(Action::GhostOthers);
        }
        if k(i, Key::F) {
            acts.push(Action::Focus);
        }
        if k(i, Key::R) || i.key_pressed(Key::Home) {
            acts.push(Action::ResetView);
        }
        if k(i, Key::A) && m.shift {
            acts.push(Action::ToggleAttachments);
        }
        if i.key_pressed(Key::OpenBracket) {
            acts.push(Action::PeelLayer);
        }
        if i.key_pressed(Key::CloseBracket) {
            acts.push(Action::RestoreLayer);
        }
        if i.key_pressed(Key::Num1) || i.key_pressed(Key::Num3) || i.key_pressed(Key::Num7) {
            let p = if i.key_pressed(Key::Num1) {
                if m.command {
                    ViewPreset::Back
                } else {
                    ViewPreset::Front
                }
            } else if i.key_pressed(Key::Num3) {
                if m.command {
                    ViewPreset::Right
                } else {
                    ViewPreset::Left
                }
            } else {
                ViewPreset::Top
            };
            acts.push(Action::ViewPreset(p));
        }
        if i.key_pressed(Key::Plus) || i.key_pressed(Key::Equals) {
            app.camera
                .zoom_at(0.85, vp.x + vp.width / 2.0, vp.y + vp.height / 2.0, &vp);
        }
        if i.key_pressed(Key::Minus) {
            app.camera.zoom_at(
                1.0 / 0.85,
                vp.x + vp.width / 2.0,
                vp.y + vp.height / 2.0,
                &vp,
            );
        }
        if i.key_pressed(Key::Escape) {
            acts.push(if app.ui.context_menu.is_some() || app.ui.layers_open {
                Action::Back
            } else if app.movement.is_some() {
                Action::ClearMovement
            } else if !app.selection.is_empty() {
                Action::ClearSelection
            } else {
                Action::Back
            });
        }
        if i.key_pressed(Key::BrowserBack) {
            acts.push(Action::Back);
        }
    });
    for a in acts {
        app.apply(a);
    }
}

// ----------------------------------------------------------------- controls

struct Ctl {
    icon: &'static str,
    label: &'static str,
    action: Action,
    enabled: bool,
    active: bool,
}

/// Floating controls over the 3D view: FAB column on compact layouts, a
/// toolbar + view presets on medium / expanded ones.
pub fn controls(ui: &mut Ui, app: &mut AppState, layout: &ShellLayout) {
    let peel = app.vis.peel();
    let max = app.vis.max_layer();
    let has_sel = !app.selection.is_empty();
    let undo = app.vis.can_undo() || app.movement.is_some();
    let ctls = [
        Ctl {
            icon: icon::ARROW_COUNTER_CLOCKWISE,
            label: "Annulla",
            action: Action::Undo,
            enabled: undo,
            active: false,
        },
        Ctl {
            icon: icon::ARROWS_CLOCKWISE,
            label: "Ripristina vista",
            action: Action::ResetView,
            enabled: true,
            active: false,
        },
        Ctl {
            icon: icon::STACK,
            label: "Strati",
            action: Action::ToggleLayersPanel,
            enabled: true,
            active: app.ui.layers_open,
        },
        Ctl {
            icon: icon::STACK_MINUS,
            label: "Togli uno strato",
            action: Action::PeelLayer,
            enabled: peel < max,
            active: false,
        },
        Ctl {
            icon: icon::STACK_PLUS,
            label: "Rimetti uno strato",
            action: Action::RestoreLayer,
            enabled: peel > 0,
            active: false,
        },
        Ctl {
            icon: icon::EYE,
            label: "Mostra tutto",
            action: Action::ShowAll,
            enabled: true,
            active: false,
        },
    ];
    let tk = theme::tokens(ui.ctx());
    let mut layers_anchor: Option<Rect> = None;
    if layout.class.uses_fabs() {
        let size = 48.0;
        let bottom = match (layout.sheet, layout.side_sheet) {
            (Some(s), _) => s.top(),
            _ => layout.viewport.bottom(),
        };
        let area = Rect::from_min_max(
            pos2(
                layout.free.left(),
                layout.viewport.top().max(ui.ctx().content_rect().top()),
            ),
            pos2(layout.free.right(), layout.viewport.bottom()),
        );
        let rects = fab_column(
            area,
            bottom,
            ctls.len(),
            size,
            space::S,
            layout.controls_left,
        );
        // Lowest (most reachable) first; the tail is dropped when space is short.
        let priority = [2usize, 0, 1, 3, 4, 5];
        for (c, r) in priority.iter().map(|&i| &ctls[i]).zip(rects) {
            ui.add_enabled_ui(c.enabled, |ui| {
                if widgets::icon_button_at(ui, r, c.icon, t(c.label), ButtonKind::Float, c.active)
                    .clicked()
                {
                    app.apply(c.action.clone());
                }
            });
            if c.label == "Strati" {
                layers_anchor = Some(r);
            }
        }
        if has_sel
            && layout.class == SizeClass::Compact
            && app.ui.sheet != crate::state::SheetDetent::Full
        {
            selection_chip(ui, app, layout);
        }
    } else {
        // Toolbar centred at the top of the viewport.
        let n = ctls.len()
            + if layout.class == SizeClass::Medium {
                1
            } else {
                0
            };
        let b = 40.0;
        let w = n as f32 * b + (n as f32 - 1.0) * 4.0 + 2.0 * 6.0 + 2.0 * space::S;
        let top = ui.ctx().content_rect().top() + space::M;
        let bar = Rect::from_center_size(
            pos2(layout.viewport.center().x, top + (b + 12.0) / 2.0),
            vec2(w, b + 12.0),
        );
        widgets::paint_shadow(ui, bar, radius::CARD, 1);
        ui.painter()
            .rect_filled(bar, egui::CornerRadius::same(radius::CARD), tk.pal.float_bg);
        ui.painter().rect_stroke(
            bar,
            egui::CornerRadius::same(radius::CARD),
            egui::Stroke::new(1.0, tk.pal.divider),
            egui::StrokeKind::Inside,
        );
        let _ = ui.interact(bar, ui.scope_id().with("toolbar-block"), Sense::click());
        let mut x = bar.left() + 6.0;
        let order = [2usize, 3, 4, usize::MAX, 0, 5, 1];
        for &i in &order {
            if i == usize::MAX {
                ui.painter().vline(
                    x + space::S / 2.0,
                    (bar.top() + 12.0)..=(bar.bottom() - 12.0),
                    egui::Stroke::new(1.0, tk.pal.divider),
                );
                x += space::S;
                continue;
            }
            let c = &ctls[i];
            let r = Rect::from_min_size(pos2(x, bar.top() + 6.0), vec2(b, b));
            ui.add_enabled_ui(c.enabled, |ui| {
                if widgets::icon_button_at(ui, r, c.icon, t(c.label), ButtonKind::Ghost, c.active)
                    .clicked()
                {
                    app.apply(c.action.clone());
                }
            });
            if i == 2 {
                layers_anchor = Some(r);
            }
            x += b + 4.0;
        }
        if layout.class == SizeClass::Medium {
            let r = Rect::from_min_size(pos2(x + space::S - 4.0, bar.top() + 6.0), vec2(b, b));
            let label = if app.ui.panel_open {
                t("Chiudi il pannello")
            } else {
                t("Apri il pannello")
            };
            if widgets::icon_button_at(
                ui,
                r,
                icon::SIDEBAR_SIMPLE,
                label,
                ButtonKind::Ghost,
                app.ui.panel_open,
            )
            .clicked()
            {
                app.apply(Action::TogglePanel);
            }
        }
        presets_row(ui, app, layout);
    }
    if app.movement.is_some() && !movement_card_docked(layout, app.screen) {
        movement_legend(ui, app, layout);
    }
    if app.ui.layers_open {
        if let Some(anchor) = layers_anchor {
            layers_popover(ui.ctx(), app, layout, anchor);
        }
    }
}

const PRESETS: [(ViewPreset, &str); 5] = [
    (ViewPreset::Front, "Fronte"),
    (ViewPreset::Back, "Retro"),
    (ViewPreset::Left, "Sinistra"),
    (ViewPreset::Right, "Destra"),
    (ViewPreset::Top, "Alto"),
];

fn presets_row(ui: &mut Ui, app: &mut AppState, layout: &ShellLayout) {
    let tk = theme::tokens(ui.ctx());
    let h = 40.0;
    let y = ui.ctx().content_rect().bottom() - space::M - h;
    let area = Rect::from_min_size(
        pos2(layout.viewport.left() + space::M, y),
        vec2(layout.viewport.width() - 2.0 * space::M, h),
    );
    let mut child = ui.new_child(
        egui::UiBuilder::new()
            .max_rect(area)
            .layout(egui::Layout::left_to_right(egui::Align::Center)),
    );
    child.spacing_mut().item_spacing.x = space::XS;
    child.set_clip_rect(layout.viewport.intersect(child.clip_rect()));
    let _ = tk;
    // Text-only chips on every size: the same cube glyph on all five said
    // nothing and only fitted on wide viewports, so tablet and desktop
    // showed two forms of one control.
    for (p, label) in PRESETS {
        if widgets::chip(&mut child, t(label), None, None, false)
            .on_hover_text(tf("Vista: {}", &[&t(label)]))
            .clicked()
        {
            app.apply(Action::ViewPreset(p));
        }
    }
}

/// Compact: chip with the selected structure name under the status bar.
fn selection_chip(ui: &mut Ui, app: &mut AppState, layout: &ShellLayout) {
    let Some(id) = app.primary_selection() else {
        return;
    };
    let Some(s) = app.content.structure(id) else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    let (name, _) = app.names(s);
    let extra = if app.selection.len() > 1 {
        format!("  +{}", app.selection.len() - 1)
    } else {
        String::new()
    };
    let text = format!("{name}{extra}");
    let max_w = layout.free.width() - 2.0 * space::M - 56.0;
    let font = tk.font(TextSize::Body, Weight::Medium);
    // One line, cut with "…" when too long (the full name is in the card).
    let mut job = egui::text::LayoutJob::simple_singleline(text.clone(), font, tk.pal.text);
    job.wrap = egui::text::TextWrapping::truncate_at_width((max_w - 40.0).max(48.0));
    let g = ui.ctx().fonts_mut(|f| f.layout_job(job));
    let elided = g.elided;
    let size = vec2(g.size().x + 40.0, (g.size().y + 16.0).max(40.0));
    let pos = if layout.controls_left {
        pos2(
            layout.free.right() - space::M - size.x,
            ui.ctx().content_rect().top() + space::S,
        )
    } else {
        pos2(
            layout.free.left() + space::M,
            ui.ctx().content_rect().top() + space::S,
        )
    };
    let rect = Rect::from_min_size(pos, size);
    let resp = ui.interact(rect, ui.scope_id().with("selchip"), Sense::click());
    widgets::paint_shadow(ui, rect, radius::PILL, 1);
    let p = ui.painter();
    p.rect_filled(
        rect,
        egui::CornerRadius::same(radius::PILL),
        tk.pal.float_bg,
    );
    p.rect_stroke(
        rect,
        egui::CornerRadius::same(radius::PILL),
        egui::Stroke::new(1.0, tk.pal.selection.gamma_multiply(0.7)),
        egui::StrokeKind::Inside,
    );
    p.circle_filled(
        pos2(rect.left() + 18.0, rect.center().y),
        5.0,
        tk.system_color(s.system),
    );
    let gh = g.size().y;
    p.galley(
        pos2(rect.left() + 30.0, rect.center().y - gh / 2.0),
        g,
        tk.pal.text,
    );
    let resp = if elided {
        resp.on_hover_text(text)
    } else {
        resp
    };
    if resp.clicked() {
        app.apply(Action::SetSheet(crate::state::SheetDetent::Half));
    }
}

/// True when a docked panel already shows the full movement card (Esplora
/// in the tablet side panel, the desktop detail pane or the phone-landscape
/// side sheet): the floating legend would repeat it, with a second close
/// button over the model. On a phone in portrait the sheet may be at its
/// peek height, so the legend stays.
pub(crate) fn movement_card_docked(layout: &ShellLayout, screen: crate::state::Screen) -> bool {
    use crate::state::Screen;
    match layout.class {
        SizeClass::Expanded => layout.right_pane.is_some(),
        SizeClass::Medium => layout.right_pane.is_some() && screen == Screen::Explore,
        SizeClass::PhoneLandscape => layout.side_sheet.is_some() && screen == Screen::Explore,
        SizeClass::Compact => false,
    }
}

/// Legend of the movement shown on the model, with a close button.
fn movement_legend(ui: &mut Ui, app: &mut AppState, layout: &ShellLayout) {
    let Some(m) = app.movement.clone() else {
        return;
    };
    let Some((joint, mv)) = app.content.movement(&m.movement) else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    let title = format!("{} · {}", mv.name_it, joint.name_it);
    let w = (layout.free.width() - 2.0 * space::M).min(360.0);
    let h = 76.0;
    let (x, y) = if layout.class.uses_fabs() {
        let top = ui.ctx().content_rect().top()
            + space::S
            + if app.selection.is_empty() { 0.0 } else { 48.0 };
        let x = if layout.controls_left {
            layout.free.right() - space::M - w
        } else {
            layout.free.left() + space::M
        };
        (x, top)
    } else {
        (
            layout.viewport.left() + space::M,
            ui.ctx().content_rect().bottom() - space::M - 40.0 - space::S - h,
        )
    };
    let rect = Rect::from_min_size(pos2(x, y), vec2(w, h));
    let _ = ui.interact(rect, ui.scope_id().with("mv-legend"), Sense::click());
    widgets::float_surface(ui, rect, radius::CARD);
    let p = ui.painter().clone();
    // Single line, elided before the close button.
    let mut job = egui::text::LayoutJob::simple_singleline(
        title.clone(),
        tk.font(TextSize::Body, Weight::SemiBold),
        tk.pal.text,
    );
    job.wrap = egui::text::TextWrapping::truncate_at_width(w - space::L - 48.0);
    let galley = ui.ctx().fonts_mut(|f| f.layout_job(job));
    let elided = galley.elided;
    p.galley(
        rect.left_top() + vec2(space::L, space::M),
        galley,
        tk.pal.text,
    );
    if elided {
        let _ = ui
            .interact(rect, ui.scope_id().with("mv-legend-tip"), Sense::hover())
            .on_hover_text(title);
    }
    let mut cx = rect.left() + space::L;
    let cy = rect.bottom() - space::M - 10.0;
    for role in [Role::Agonist, Role::Synergist, Role::Antagonist] {
        // Muscles as listed in the kinesiology data (the same counts as the
        // movement page in Sfoglia), not the mesh parts coloured.
        let n = match role {
            Role::Agonist => mv.agonists.len(),
            Role::Synergist => mv.synergists.len(),
            Role::Antagonist => mv.antagonists.len(),
        };
        let c = tk.role_color(role);
        p.text(
            pos2(cx + 7.0, cy),
            Align2::CENTER_CENTER,
            theme::role_icon(role),
            tk.icon_fill_font(15.0),
            c,
        );
        let label = match role {
            Role::Agonist => t("Agonisti"),
            Role::Synergist => t("Sinergisti"),
            Role::Antagonist => t("Antagonisti"),
        };
        let r = p.text(
            pos2(cx + 18.0, cy),
            Align2::LEFT_CENTER,
            format!("{label} {n}"),
            tk.font(TextSize::Caption, Weight::Medium),
            tk.pal.text2,
        );
        cx = r.right() + space::M;
    }
    let close = Rect::from_min_size(
        pos2(rect.right() - 44.0, rect.top() + 4.0),
        vec2(40.0, 40.0),
    );
    if widgets::icon_button_at(
        ui,
        close,
        icon::X,
        t("Chiudi il movimento"),
        ButtonKind::Ghost,
        false,
    )
    .clicked()
    {
        app.apply(Action::ClearMovement);
    }
}

/// "Strati" popover: peel stepper, system switches, fasciae, view presets.
fn layers_popover(ctx: &Context, app: &mut AppState, layout: &ShellLayout, anchor: Rect) {
    let tk = theme::tokens(ctx);
    let w = 300.0f32.min(layout.viewport.width() - 2.0 * space::M);
    let screen = ctx.content_rect();
    let pos = if layout.class.uses_fabs() {
        let x = if layout.controls_left {
            anchor.right() + space::S
        } else {
            anchor.left() - space::S - w
        };
        pos2(x, (anchor.bottom() - 520.0).max(screen.top() + space::S))
    } else {
        pos2(
            (anchor.center().x - w / 2.0).max(layout.viewport.left() + space::S),
            anchor.bottom() + space::M,
        )
    };
    let bottom = if layout.class.uses_fabs() {
        anchor.bottom()
    } else {
        screen.bottom() - space::M
    };
    let max_h = (bottom - pos.y).max(200.0);
    let area = egui::Area::new(egui::Id::unique("atlante-layers"))
        .order(egui::Order::Foreground)
        .fixed_pos(pos)
        .show(ctx, |ui| {
            egui::Frame::new()
                .fill(tk.pal.bg1)
                .stroke(egui::Stroke::new(1.0, tk.pal.divider))
                .corner_radius(egui::CornerRadius::same(radius::CARD))
                .shadow(egui::epaint::Shadow {
                    offset: [0, 8],
                    blur: 24,
                    spread: 0,
                    color: tk.pal.shadow,
                })
                .inner_margin(egui::Margin::same(space::M as i8))
                .show(ui, |ui| {
                    ui.set_width(w - 2.0 * space::M);
                    // The Area's max rect is last frame's size, so force the
                    // scroll viewport to the room we actually have (it still
                    // shrinks to the content when that is shorter).
                    egui::ScrollArea::vertical()
                        .max_height(max_h - 2.0 * space::M)
                        .min_scrolled_height(max_h - 2.0 * space::M)
                        .show(ui, |ui| layers_content(ui, app));
                });
        });
    // Close when clicking elsewhere.
    if ctx.input(|i| i.pointer.any_pressed()) {
        if let Some(p) = ctx.input(|i| i.pointer.interact_pos()) {
            if !area.response.rect.contains(p) && !anchor.contains(p) {
                app.ui.layers_open = false;
            }
        }
    }
}

/// Male / female switch (layers panel and settings).
pub fn body_choice(ui: &mut Ui, app: &mut AppState) {
    let mut i = (app.settings.body == Body::Female) as usize;
    if widgets::segmented(ui, &mut i, &Body::ALL.map(|b| t(b.name_it()))) {
        app.apply(Action::SetBody(Body::ALL[i]));
    }
    ui.add_space(space::S);
    widgets::caption(
        ui,
        t("Scheletro e muscoli sono in gran parte gli stessi nei due corpi. Cambiano gli organi genitali, le mammelle e le ossa dell'anca."),
    );
}

fn layers_content(ui: &mut Ui, app: &mut AppState) {
    let tk = theme::tokens(ui.ctx());
    ui.horizontal(|ui| {
        ui.label(
            egui::RichText::new(t("Strati"))
                .font(tk.font(TextSize::Title, Weight::SemiBold))
                .color(tk.pal.text),
        );
    });
    ui.add_space(space::XS);
    // Peel stepper.
    let peel = app.vis.peel();
    let max = app.vis.max_layer();
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = space::S;
        ui.add_enabled_ui(peel < max, |ui| {
            if widgets::icon_button(
                ui,
                icon::MINUS,
                t("Togli uno strato"),
                ButtonKind::Tonal,
                false,
            )
            .clicked()
            {
                app.apply(Action::PeelLayer);
            }
        });
        let label = if peel == 0 {
            t("Tutti gli strati").to_owned()
        } else {
            tf("Strato {} di {}", &[&peel, &max])
        };
        ui.add_sized(
            vec2(ui.available_width() - 48.0 - space::S, 32.0),
            egui::Label::new(
                egui::RichText::new(label)
                    .font(tk.font(TextSize::Body, Weight::Medium))
                    .color(tk.pal.text),
            ),
        );
        ui.add_enabled_ui(peel > 0, |ui| {
            if widgets::icon_button(
                ui,
                icon::PLUS,
                t("Rimetti uno strato"),
                ButtonKind::Tonal,
                false,
            )
            .clicked()
            {
                app.apply(Action::RestoreLayer);
            }
        });
    });
    if app.all.has_bodies() {
        widgets::section_header(ui, t("Corpo"));
        body_choice(ui, app);
    }
    widgets::section_header(ui, t("Sistemi"));
    for s in System::ALL {
        let mut on = app.vis.system_on(s);
        let (rect_before, _) = (ui.cursor(), ());
        if widgets::switch_row(ui, t(s.name_it()), None, &mut on) {
            app.apply(Action::SetSystem(s, on));
        }
        // Colour dot in the left margin of the row.
        let y = rect_before.top() + 22.0;
        ui.painter()
            .circle_filled(pos2(rect_before.left() + 3.0, y), 3.0, tk.system_color(s));
    }
    let mut f = app.vis.fasciae_on();
    if widgets::switch_row(
        ui,
        t("Fasce e rivestimenti"),
        Some(t("Nascosti all'avvio perché coprono muscoli e organi")),
        &mut f,
    ) {
        app.apply(Action::SetFasciae(f));
    }
    widgets::section_header(ui, t("Vista"));
    widgets::wrap_row(ui, |ui| {
        for (p, label) in PRESETS {
            if widgets::chip(ui, t(label), None, Some(icon::CUBE), false).clicked() {
                app.apply(Action::ViewPreset(p));
            }
        }
    });
}

/// Context menu of a structure (long press / right click).
pub fn context_menu(ctx: &Context, app: &mut AppState) {
    let Some(menu) = app.ui.context_menu else {
        return;
    };
    let Some(s) = app.content.structure(menu.target) else {
        app.ui.context_menu = None;
        return;
    };
    let tk = theme::tokens(ctx);
    let (name, latin) = app.names(s);
    let fav = app.is_favorite(menu.target);
    let screen = ctx.content_rect();
    let w = 240.0;
    let h_est = 6.0 * 44.0 + 72.0;
    let pos = pos2(
        menu.pos
            .x
            .min(screen.right() - w - space::S)
            .max(screen.left() + space::S),
        menu.pos
            .y
            .min(screen.bottom() - h_est - space::S)
            .max(screen.top() + space::S),
    );
    let items: [(&str, &str, Action); 5] = [
        (icon::SELECTION_FOREGROUND, t("Isola"), Action::Isolate),
        (icon::EYE_SLASH, t("Nascondi"), Action::Hide),
        (icon::GHOST, t("Sfuma le altre"), Action::GhostOthers),
        (icon::FRAME_CORNERS, t("Inquadra"), Action::Focus),
        (
            icon::STAR,
            if fav {
                t("Rimuovi dai preferiti")
            } else {
                t("Aggiungi ai preferiti")
            },
            Action::ToggleFavorite(menu.target),
        ),
    ];
    let mut chosen: Option<Action> = None;
    let area = egui::Area::new(egui::Id::unique("atlante-context-menu"))
        .order(egui::Order::Foreground)
        .fixed_pos(pos)
        .show(ctx, |ui| {
            egui::Frame::new()
                .fill(tk.pal.bg1)
                .stroke(egui::Stroke::new(1.0, tk.pal.divider))
                .corner_radius(egui::CornerRadius::same(radius::CARD))
                .shadow(egui::epaint::Shadow {
                    offset: [0, 8],
                    blur: 24,
                    spread: 0,
                    color: tk.pal.shadow,
                })
                .inner_margin(egui::Margin::same(space::S as i8))
                .show(ui, |ui| {
                    ui.set_width(w - 2.0 * space::S);
                    ui.add(
                        egui::Label::new(
                            egui::RichText::new(name)
                                .font(tk.font(TextSize::Body, Weight::SemiBold))
                                .color(tk.pal.text),
                        )
                        .wrap(),
                    );
                    if !latin.is_empty() {
                        widgets::latin_label(ui, &latin, TextSize::Body);
                    }
                    ui.add_space(space::XS);
                    ui.spacing_mut().item_spacing.y = 0.0;
                    for (ic, label, a) in items.iter() {
                        if widgets::list_row(
                            ui,
                            widgets::RowSpec {
                                dot: None,
                                icon: Some(ic),
                                icon_color: None,
                                title: label,
                                subtitle: None,
                                subtitle_latin: false,
                                trailing: None,
                                selected: false,
                            },
                        )
                        .clicked()
                        {
                            chosen = Some(a.clone());
                        }
                    }
                });
        });
    if let Some(a) = chosen {
        app.ui.context_menu = None;
        app.apply(a);
    } else if ctx.input(|i| i.pointer.any_pressed()) {
        if let Some(p) = ctx.input(|i| i.pointer.interact_pos()) {
            if !area.response.rect.contains(p) {
                app.ui.context_menu = None;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::Screen;

    fn lay(class: SizeClass, pane: bool, side: bool) -> ShellLayout {
        let r = Rect::from_min_size(pos2(0.0, 0.0), vec2(100.0, 100.0));
        ShellLayout {
            class,
            rail: None,
            bottom_bar: None,
            left_pane: None,
            right_pane: pane.then_some(r),
            sheet: None,
            side_sheet: side.then_some(r),
            sheet_body: 0.0,
            viewport: r,
            free: r,
            controls_left: false,
        }
    }

    #[test]
    fn movement_legend_is_not_repeated_next_to_the_card() {
        let docked = movement_card_docked;
        // Desktop: the detail pane always hosts Esplora.
        assert!(docked(
            &lay(SizeClass::Expanded, true, false),
            Screen::Browse
        ));
        assert!(!docked(
            &lay(SizeClass::Expanded, false, false),
            Screen::Explore
        ));
        // Tablet: only while the side panel shows Esplora.
        assert!(docked(
            &lay(SizeClass::Medium, true, false),
            Screen::Explore
        ));
        assert!(!docked(
            &lay(SizeClass::Medium, true, false),
            Screen::Browse
        ));
        assert!(!docked(
            &lay(SizeClass::Medium, false, false),
            Screen::Explore
        ));
        assert!(docked(
            &lay(SizeClass::PhoneLandscape, false, true),
            Screen::Explore
        ));
        // Phone portrait: the sheet may be at peek height.
        assert!(!docked(
            &lay(SizeClass::Compact, false, false),
            Screen::Explore
        ));
    }
}

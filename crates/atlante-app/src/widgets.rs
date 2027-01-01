//! Reusable components shared by every screen. They read the design tokens
//! from [`crate::theme::tokens`] and respect the minimum target sizes
//! (48 dp on touch, 32 px with a pointer).
//!
//! | component | function |
//! |---|---|
//! | navigation item (bar / rail) | [`nav_item`] |
//! | icon button with tooltip | [`icon_button`] |
//! | labelled action button | [`action_button`] |
//! | chip (filter / system / role) | [`chip`], [`system_chip`], [`role_chip`] |
//! | section header | [`section_header`] |
//! | card | [`card`] |
//! | structure list row | [`structure_row`] |
//! | generic list row | [`list_row`] |
//! | segmented control | [`segmented`] |
//! | switch row | [`switch_row`] |
//! | bottom sheet handle + frame | [`sheet_frame`], [`sheet_handle`] |
//! | side panel frame | [`side_panel`] |
//! | toast | [`toast`] |
//! | empty state | [`empty_state`] |
//! | Latin name label | [`latin_label`] |

use crate::state::AppState;
use crate::theme::{self, radius, space, TextSize, Tokens, Weight};
use atlante_core::{Role, Structure, System};
use egui::{
    pos2, vec2, Align2, Color32, CornerRadius, Rect, Response, RichText, Sense, Stroke, StrokeKind,
    Ui, Vec2,
};

fn t(ui: &Ui) -> Tokens {
    theme::tokens(ui.ctx())
}

/// Whether the control being drawn is meant for fingers: the primary input
/// is touch, or the host is a phone container (bottom sheet / side sheet),
/// which is operated by touch even in a desktop window.
pub fn touch_host(ui: &Ui) -> bool {
    use crate::screens::{host, HostKind};
    t(ui).touch || matches!(host(ui.ctx()).kind, HostKind::Sheet | HostKind::SideSheet)
}

/// Minimum interaction target (points): 48 for fingers, 32 for a pointer.
pub fn target(ui: &Ui) -> f32 {
    if touch_host(ui) {
        theme::target::TOUCH
    } else {
        theme::target::POINTER
    }
}

/// Paints a soft drop shadow under a floating surface (light theme
/// elevation; subtle in dark).
pub fn paint_shadow(ui: &Ui, rect: Rect, r: u8, level: u8) {
    let tk = t(ui);
    let (blur, dy, alpha) = match level {
        0 => (2u8, 1i8, 0.6),
        1 => (12, 4, 0.8),
        _ => (32, 12, 1.0),
    };
    let shadow = egui::epaint::Shadow {
        offset: [0, dy],
        blur,
        spread: 0,
        color: tk.pal.shadow.gamma_multiply(alpha),
    };
    ui.painter()
        .add(shadow.as_shape(rect, CornerRadius::same(r)));
}

// ------------------------------------------------------------ navigation

/// One destination of the bottom bar or the rail: icon over label, with a
/// pill indicator behind the icon when selected.
pub fn nav_item(ui: &mut Ui, rect: Rect, icon: &str, label: &str, selected: bool) -> Response {
    let tk = t(ui);
    let id = ui.scope_id().with(("nav", label));
    let resp = ui.interact(rect, id, Sense::click());
    let p = ui.painter();
    let sel =
        ui.ctx()
            .animate_bool_with_time(id.with("sel"), selected, tk.anim(theme::motion::FADE));
    let icon_size = 24.0;
    let pill = Rect::from_center_size(
        pos2(rect.center().x, rect.top() + 6.0 + 16.0),
        vec2(56.0 * (0.6 + 0.4 * sel), 32.0),
    );
    if sel > 0.0 {
        p.rect_filled(
            pill,
            CornerRadius::same(radius::PILL),
            tk.pal.accent_soft().gamma_multiply(sel),
        );
    } else if resp.hovered() {
        p.rect_filled(pill, CornerRadius::same(radius::PILL), tk.pal.bg3);
    }
    let fg = if selected {
        tk.pal.accent
    } else {
        tk.pal.text2
    };
    p.text(
        pill.center(),
        Align2::CENTER_CENTER,
        icon,
        tk.icon_font_fixed(icon_size),
        fg,
    );
    let mut label_font = tk.font(
        TextSize::Caption,
        if selected {
            Weight::SemiBold
        } else {
            Weight::Medium
        },
    );
    // Navigation labels grow with the text scale only up to 130 % (the bar
    // has a fixed height) and shrink to fit their slot rather than collide
    // with the neighbours; the screens themselves get the full scale.
    let base = label_font.size / tk.text_scale.max(0.01);
    label_font.size = label_font.size.min(base * 1.3);
    let fg = if selected { tk.pal.text } else { tk.pal.text2 };
    let natural = p
        .layout_no_wrap(label.to_owned(), label_font.clone(), fg)
        .size()
        .x;
    let room = rect.width() - 4.0;
    if natural > room {
        label_font.size = (label_font.size * room / natural).max(9.0);
    }
    p.text(
        pos2(rect.center().x, pill.bottom() + 4.0),
        Align2::CENTER_TOP,
        label,
        label_font,
        fg,
    );
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

// --------------------------------------------------------------- buttons

/// Visual weight of a button.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ButtonKind {
    /// Accent fill (primary action).
    Filled,
    /// Soft surface fill.
    Tonal,
    /// No fill until hovered.
    Ghost,
    /// Floating over the 3D view (translucent surface + shadow).
    Float,
}

fn button_colors(tk: &Tokens, kind: ButtonKind, active: bool) -> (Color32, Color32) {
    match (kind, active) {
        (ButtonKind::Filled, _) | (_, true) => (tk.pal.accent, tk.pal.on_accent),
        (ButtonKind::Tonal, _) => (tk.pal.bg2, tk.pal.text),
        (ButtonKind::Ghost, _) => (Color32::TRANSPARENT, tk.pal.text),
        (ButtonKind::Float, _) => (tk.pal.float_bg, tk.pal.text),
    }
}

/// Square icon button of at least the minimum target size, with a tooltip
/// (also its accessible label). `active` shows it toggled on.
pub fn icon_button(
    ui: &mut Ui,
    icon: &str,
    tooltip: &str,
    kind: ButtonKind,
    active: bool,
) -> Response {
    let size = target(ui).max(if kind == ButtonKind::Float { 44.0 } else { 0.0 });
    let (rect, resp) = ui.allocate_exact_size(Vec2::splat(size), Sense::click());
    paint_icon_button(ui, rect, &resp, icon, kind, active);
    resp.on_hover_text(tooltip)
}

/// Same as [`icon_button`] at a given rectangle (floating controls).
pub fn icon_button_at(
    ui: &mut Ui,
    rect: Rect,
    icon: &str,
    tooltip: &str,
    kind: ButtonKind,
    active: bool,
) -> Response {
    let id = ui.scope_id().with(("icon_at", tooltip));
    let resp = ui.interact(rect, id, Sense::click());
    paint_icon_button(ui, rect, &resp, icon, kind, active);
    resp.on_hover_text(tooltip)
}

fn paint_icon_button(
    ui: &Ui,
    rect: Rect,
    resp: &Response,
    icon: &str,
    kind: ButtonKind,
    active: bool,
) {
    let tk = t(ui);
    let (mut bg, fg) = button_colors(&tk, kind, active);
    let r = if kind == ButtonKind::Float {
        radius::CARD
    } else {
        radius::CONTROL
    };
    if kind == ButtonKind::Float {
        paint_shadow(ui, rect, r, 1);
    }
    if resp.is_pointer_button_down_on() {
        bg = if bg == Color32::TRANSPARENT {
            tk.pal.bg3
        } else {
            bg.gamma_multiply(0.85)
        };
    } else if resp.hovered() && !active && kind != ButtonKind::Filled {
        bg = tk.pal.bg3;
    }
    let p = ui.painter();
    p.rect_filled(rect, CornerRadius::same(r), bg);
    if kind == ButtonKind::Float && !active {
        p.rect_stroke(
            rect,
            CornerRadius::same(r),
            Stroke::new(1.0, tk.pal.divider),
            StrokeKind::Inside,
        );
    }
    if resp.has_focus() {
        p.rect_stroke(
            rect.expand(2.0),
            CornerRadius::same(r + 2),
            Stroke::new(2.0, tk.pal.accent),
            StrokeKind::Outside,
        );
    }
    let enabled = ui.is_enabled();
    p.text(
        rect.center(),
        Align2::CENTER_CENTER,
        icon,
        tk.icon_font_fixed(22.0),
        if enabled { fg } else { fg.gamma_multiply(0.4) },
    );
}

/// Button with an icon and a label (e.g. "Isola"). `width` = `None` sizes
/// to content; `Some(w)` fills `w`. Labels wrap at large text scales.
pub fn action_button(
    ui: &mut Ui,
    icon: &str,
    label: &str,
    kind: ButtonKind,
    width: Option<f32>,
) -> Response {
    let tk = t(ui);
    let font = tk.font(TextSize::Body, Weight::Medium);
    let (_, fg) = button_colors(&tk, kind, false);
    let pad = vec2(space::M, space::S);
    let isc = tk.icon_scale();
    let icon_w = if icon.is_empty() {
        0.0
    } else {
        20.0 * isc + space::S
    };
    let max_text = width.map_or(f32::INFINITY, |w| (w - pad.x * 2.0 - icon_w).max(24.0));
    let galley = ui.painter().layout(label.to_owned(), font, fg, max_text);
    let w = width.unwrap_or(galley.size().x + icon_w + pad.x * 2.0);
    let h = (galley.size().y + pad.y * 2.0).max(target(ui));
    let (rect, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    let (mut bg, fg) = button_colors(&tk, kind, false);
    if resp.is_pointer_button_down_on() {
        bg = if bg == Color32::TRANSPARENT {
            tk.pal.bg3
        } else {
            bg.gamma_multiply(0.85)
        };
    } else if resp.hovered() && kind != ButtonKind::Filled {
        bg = tk.pal.bg3;
    }
    let p = ui.painter();
    if kind == ButtonKind::Float {
        paint_shadow(ui, rect, radius::CONTROL, 1);
    }
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), bg);
    if kind == ButtonKind::Ghost {
        p.rect_stroke(
            rect,
            CornerRadius::same(radius::CONTROL),
            Stroke::new(1.0, tk.pal.divider),
            StrokeKind::Inside,
        );
    }
    let content_w = icon_w + galley.size().x;
    let x0 = rect.center().x - content_w / 2.0;
    if !icon.is_empty() {
        paint_icon(
            p,
            x0 + 10.0 * isc,
            rect.center().y,
            icon,
            tk.icon_font(20.0),
            fg,
        );
    }
    p.galley(
        pos2(x0 + icon_w, rect.center().y - galley.size().y / 2.0),
        galley,
        fg,
    );
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

// ------------------------------------------------------------------ chips

/// Visual height of a chip row (grows with the caption text at large scales).
fn chip_height(text_h: f32) -> f32 {
    (text_h + 12.0).max(32.0)
}

/// Size of the interactive area of a chip: the visual chip is 32 high; the
/// touch target grows to 44 so every chip passes the minimum target size.
fn chip_hit_height(ui: &Ui, visual: f32) -> f32 {
    visual.max(if touch_host(ui) { 44.0 } else { 32.0 })
}

/// Width reserved at the start of a chip for its dot / icon.
fn chip_lead(tk: &Tokens) -> f32 {
    16.0 * tk.icon_scale() + 2.0
}

/// Draws an icon glyph centred on `(cx, cy)` where `cy` is the centre of
/// the neighbouring text line, shifted so that the glyph's optical centre
/// sits on the text's x-height / cap-height centre rather than on the
/// middle of the (taller) icon-font line box.
pub fn paint_icon(
    p: &egui::Painter,
    cx: f32,
    cy: f32,
    glyph: &str,
    font: egui::FontId,
    color: Color32,
) {
    let off = font.size * ICON_OPTICAL_OFFSET;
    p.text(
        pos2(cx, cy + off),
        Align2::CENTER_CENTER,
        glyph,
        font,
        color,
    );
}

/// Vertical correction of an icon next to text, as a fraction of the icon
/// size (negative = up). Measured on the screenshots of the chips.
pub const ICON_OPTICAL_OFFSET: f32 = -0.07;

/// Chip: rounded label with an optional leading dot colour or icon.
pub fn chip(
    ui: &mut Ui,
    label: &str,
    dot: Option<Color32>,
    icon: Option<&str>,
    selected: bool,
) -> Response {
    chip_impl(ui, label, dot, icon, selected, true)
}

/// Informational chip: same look as [`chip`] but not clickable (no hover
/// state, no click sense), at full text contrast.
pub fn static_chip(ui: &mut Ui, label: &str, dot: Option<Color32>, icon: Option<&str>) -> Response {
    chip_impl(ui, label, dot, icon, false, false)
}

fn chip_impl(
    ui: &mut Ui,
    label: &str,
    dot: Option<Color32>,
    icon: Option<&str>,
    selected: bool,
    interactive: bool,
) -> Response {
    let tk = t(ui);
    let font = tk.font(TextSize::Caption, Weight::Medium);
    let fg = if selected {
        tk.pal.on_accent
    } else {
        tk.pal.text
    };
    let lead = if dot.is_some() || icon.is_some() {
        chip_lead(&tk)
    } else {
        0.0
    };
    // One line normally; a label longer than the whole row (large text
    // scales, narrow panes) wraps inside the chip instead of being clipped.
    let row_w = ui.max_rect().width().min(ui.clip_rect().width());
    let max_text = (row_w - lead - space::M * 2.0).max(40.0);
    let galley = ui.painter().layout(label.to_owned(), font, fg, max_text);
    let w = galley.size().x + lead + space::M * 2.0;
    let h = chip_height(galley.size().y);
    let (outer, resp) = if interactive {
        ui.allocate_exact_size(vec2(w, chip_hit_height(ui, h)), Sense::click())
    } else {
        ui.allocate_exact_size(vec2(w, h), Sense::hover())
    };
    let rect = Rect::from_center_size(outer.center(), vec2(w, h));
    let bg = if selected {
        tk.pal.accent
    } else if interactive && resp.hovered() {
        tk.pal.bg3
    } else {
        tk.pal.bg2
    };
    let p = ui.painter();
    p.rect_filled(rect, CornerRadius::same(radius::CHIP), bg);
    if !selected {
        // Hairline so chips stay visible on card surfaces (same fill).
        p.rect_stroke(
            rect,
            CornerRadius::same(radius::CHIP),
            Stroke::new(1.0, tk.pal.divider),
            StrokeKind::Inside,
        );
    }
    let mut x = rect.left() + space::M;
    if let Some(c) = dot {
        let r = 5.0 * tk.icon_scale();
        p.circle_filled(pos2(x + r, rect.center().y), r, c);
        x += lead;
    } else if let Some(i) = icon {
        paint_icon(
            p,
            x + lead / 2.0 - 1.0,
            rect.center().y,
            i,
            tk.icon_font(16.0),
            fg,
        );
        x += lead;
    }
    p.galley(pos2(x, rect.center().y - galley.size().y / 2.0), galley, fg);
    resp
}

/// Toggle chip (e.g. "Sistemi visibili"): `on` = accent border and soft
/// fill, a filled dot / check mark and semibold text; off = plain outline,
/// hollow dot and secondary text. State never rests on colour alone (fill
/// vs ring + check). Both states keep text contrast >= 4.5:1 (see the
/// theme tests). Returns the click response; the caller flips the value.
pub fn toggle_chip(ui: &mut Ui, label: &str, dot: Color32, on: bool) -> Response {
    let tk = t(ui);
    let font = tk.font(
        TextSize::Caption,
        if on { Weight::SemiBold } else { Weight::Medium },
    );
    let fg = if on { tk.pal.text } else { tk.pal.text2 };
    let lead = chip_lead(&tk);
    let check_w = if on {
        16.0 * tk.icon_scale() + space::XS
    } else {
        0.0
    };
    let row_w = ui.max_rect().width().min(ui.clip_rect().width());
    let max_text = (row_w - lead - check_w - space::M * 2.0).max(40.0);
    let galley = ui.painter().layout(label.to_owned(), font, fg, max_text);
    let w = galley.size().x + lead + check_w + space::M * 2.0;
    let h = chip_height(galley.size().y);
    let (outer, resp) = ui.allocate_exact_size(vec2(w, chip_hit_height(ui, h)), Sense::click());
    let rect = Rect::from_center_size(outer.center(), vec2(w, h));
    let surface = tk.pal.bg1;
    let bg = if on {
        // Opaque soft accent over the card surface.
        lerp_color(
            tk.pal.bg2,
            tk.pal.accent,
            if tk.pal.dark { 0.20 } else { 0.14 },
        )
    } else if resp.hovered() {
        tk.pal.bg3
    } else {
        surface
    };
    let r = CornerRadius::same(radius::CHIP);
    let p = ui.painter();
    p.rect_filled(rect, r, bg);
    let stroke = if on {
        Stroke::new(1.5, tk.pal.accent)
    } else {
        Stroke::new(1.0, tk.pal.border)
    };
    p.rect_stroke(rect, r, stroke, StrokeKind::Inside);
    if resp.has_focus() {
        p.rect_stroke(
            rect.expand(2.0),
            CornerRadius::same(radius::CHIP + 2),
            Stroke::new(2.0, tk.pal.accent),
            StrokeKind::Outside,
        );
    }
    let cy = rect.center().y;
    let x = rect.left() + space::M;
    let dr = 5.0 * tk.icon_scale();
    if on {
        p.circle_filled(pos2(x + dr, cy), dr, dot);
    } else {
        p.circle_stroke(pos2(x + dr, cy), dr - 0.5, Stroke::new(1.5, dot));
    }
    p.galley(pos2(x + lead, cy - galley.size().y / 2.0), galley, fg);
    if on {
        paint_icon(
            p,
            rect.right() - space::M - check_w / 2.0 + 2.0,
            cy,
            icon_check(),
            tk.icon_font(16.0),
            tk.pal.text,
        );
    }
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn icon_check() -> &'static str {
    egui_phosphor::regular::CHECK
}

/// Non-interactive chip naming a system, with its colour dot.
pub fn system_chip(ui: &mut Ui, system: System) -> Response {
    let tk = t(ui);
    static_chip(ui, system.name_it(), Some(tk.system_color(system)), None)
}

/// Kinesiology role chip: role icon + colour + text (never colour alone).
pub fn role_chip(ui: &mut Ui, role: Role, label: &str) -> Response {
    let tk = t(ui);
    let c = tk.role_color(role);
    let font = tk.font(TextSize::Caption, Weight::Medium);
    let lead = chip_lead(&tk);
    let row_w = ui.max_rect().width().min(ui.clip_rect().width());
    let max_text = (row_w - lead - space::M * 2.0).max(40.0);
    let galley = ui
        .painter()
        .layout(label.to_owned(), font, tk.pal.text, max_text);
    let w = galley.size().x + lead + space::M * 2.0;
    let h = chip_height(galley.size().y);
    let (outer, resp) = ui.allocate_exact_size(vec2(w, chip_hit_height(ui, h)), Sense::click());
    let rect = Rect::from_center_size(outer.center(), vec2(w, h));
    let p = ui.painter();
    let bg = if resp.hovered() {
        tk.pal.bg3
    } else {
        tk.pal.bg2
    };
    p.rect_filled(rect, CornerRadius::same(radius::CHIP), bg);
    p.rect_stroke(
        rect,
        CornerRadius::same(radius::CHIP),
        Stroke::new(1.0, c.gamma_multiply(0.7)),
        StrokeKind::Inside,
    );
    paint_icon(
        p,
        rect.left() + space::M + lead / 2.0 - 1.0,
        rect.center().y,
        theme::role_icon(role),
        tk.icon_fill_font(15.0),
        c,
    );
    p.galley(
        pos2(
            rect.left() + space::M + lead,
            rect.center().y - galley.size().y / 2.0,
        ),
        galley,
        tk.pal.text,
    );
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

// ------------------------------------------------------------ text pieces

/// Uppercase-free section header (Medium 12, text-3), with top spacing.
pub fn section_header(ui: &mut Ui, text: &str) {
    let tk = t(ui);
    ui.add_space(space::S);
    ui.label(
        RichText::new(text)
            .font(tk.font(TextSize::Caption, Weight::SemiBold))
            .color(tk.pal.text3),
    );
}

/// Title of a screen (Headline, semibold) with bottom spacing.
pub fn screen_title(ui: &mut Ui, text: &str) {
    let tk = t(ui);
    ui.add(
        egui::Label::new(
            RichText::new(text)
                .font(tk.font(TextSize::Headline, Weight::SemiBold))
                .color(tk.pal.text),
        )
        .wrap(),
    );
    ui.add_space(space::S);
}

/// A Latin (TA2) name in Source Serif 4 italic.
pub fn latin_label(ui: &mut Ui, text: &str, size: TextSize) -> Response {
    let tk = t(ui);
    ui.add(
        egui::Label::new(
            RichText::new(text)
                .font(tk.latin_font(size))
                .color(tk.pal.text2),
        )
        .wrap(),
    )
}

/// Wrapped body text.
pub fn body_text(ui: &mut Ui, text: &str) -> Response {
    let tk = t(ui);
    ui.add(
        egui::Label::new(
            RichText::new(text)
                .font(tk.font(TextSize::Body, Weight::Regular))
                .line_height(Some(TextSize::Body.line_height() * tk.text_scale))
                .color(tk.pal.text),
        )
        .wrap(),
    )
}

/// Small heading made of an icon and a caption-size label, aligned on the
/// text line (role headings: "Agonisti", "Sinergisti", ...).
pub fn icon_caption(ui: &mut Ui, glyph: &str, color: Color32, text: &str, filled: bool) {
    let tk = t(ui);
    let font = tk.font(TextSize::Caption, Weight::SemiBold);
    let lead = chip_lead(&tk) + 2.0;
    let galley = ui.painter().layout(
        text.to_owned(),
        font,
        tk.pal.text2,
        (ui.available_width() - lead).max(40.0),
    );
    let h = galley.size().y.max(18.0 * tk.icon_scale());
    let (rect, _) = ui.allocate_exact_size(vec2(lead + galley.size().x, h), Sense::hover());
    let icon_font = if filled {
        tk.icon_fill_font(14.0)
    } else {
        tk.icon_font(14.0)
    };
    paint_icon(
        ui.painter(),
        rect.left() + lead / 2.0 - 1.0,
        rect.center().y,
        glyph,
        icon_font,
        color,
    );
    ui.painter().galley(
        pos2(rect.left() + lead, rect.center().y - galley.size().y / 2.0),
        galley,
        tk.pal.text2,
    );
}

/// Small secondary text (captions, sources, licences).
/// Separator of meta lines ("Muscoli · Arto superiore · Destra e
/// sinistra"): a no-break space before the dot keeps it at the end of the
/// line when the text wraps (large text sizes), never at the start of the
/// next one.
pub const META_SEP: &str = "\u{a0}· ";

/// Joins meta facts with [`META_SEP`].
pub fn meta_join<S: AsRef<str>>(parts: &[S]) -> String {
    parts
        .iter()
        .map(AsRef::as_ref)
        .collect::<Vec<_>>()
        .join(META_SEP)
}

pub fn caption(ui: &mut Ui, text: &str) -> Response {
    let tk = t(ui);
    ui.add(
        egui::Label::new(
            RichText::new(text)
                .font(tk.font(TextSize::Caption, Weight::Regular))
                .color(tk.pal.text3),
        )
        .wrap(),
    )
}

// ------------------------------------------------------------- containers

/// Card: raised surface with radius 16 and a hairline border.
pub fn card<R>(ui: &mut Ui, add: impl FnOnce(&mut Ui) -> R) -> R {
    let tk = t(ui);
    egui::Frame::new()
        .fill(tk.pal.bg2)
        .stroke(Stroke::new(1.0, tk.pal.divider))
        .corner_radius(CornerRadius::same(radius::CARD))
        .inner_margin(egui::Margin::same(space::L as i8))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            add(ui)
        })
        .inner
}

/// List row for a structure: system colour dot, primary name, Latin name
/// in serif italic, chevron. Respects the name-language setting.
pub fn structure_row(ui: &mut Ui, app: &AppState, s: &Structure, selected: bool) -> Response {
    let (primary, secondary) = app.names(s);
    let tk = t(ui);
    let latin_second = matches!(
        app.settings.name_lang,
        crate::settings::NameLang::It | crate::settings::NameLang::En
    );
    list_row(
        ui,
        RowSpec {
            dot: Some(tk.system_color(s.system)),
            icon: None,
            icon_color: None,
            title: &primary,
            subtitle: (!secondary.is_empty()).then_some(secondary.as_str()),
            subtitle_latin: latin_second,
            trailing: Some(egui_phosphor::regular::CARET_RIGHT),
            selected,
        },
    )
}

/// Content of a [`list_row`].
#[derive(Debug, Clone, Copy)]
pub struct RowSpec<'a> {
    pub dot: Option<Color32>,
    pub icon: Option<&'a str>,
    /// Colour of the leading icon (default text-2).
    pub icon_color: Option<Color32>,
    pub title: &'a str,
    pub subtitle: Option<&'a str>,
    /// Subtitle in serif italic (Latin name).
    pub subtitle_latin: bool,
    pub trailing: Option<&'a str>,
    pub selected: bool,
}

/// Generic full-width list row (min height = target size, wraps text).
pub fn list_row(ui: &mut Ui, spec: RowSpec<'_>) -> Response {
    let tk = t(ui);
    let w = ui.available_width();
    let isc = tk.icon_scale();
    let lead = if spec.dot.is_some() || spec.icon.is_some() {
        28.0 * isc.max(1.0)
    } else {
        0.0
    };
    let trail = if spec.trailing.is_some() {
        24.0 * isc.max(1.0)
    } else {
        0.0
    };
    let text_w = (w - space::M * 2.0 - lead - trail).max(40.0);
    let p = ui.painter().clone();
    let title = p.layout(
        spec.title.to_owned(),
        tk.font(TextSize::Body, Weight::Medium),
        tk.pal.text,
        text_w,
    );
    let sub = spec.subtitle.map(|s| {
        p.layout(
            s.to_owned(),
            if spec.subtitle_latin {
                tk.latin_font(TextSize::Body)
            } else {
                tk.font(TextSize::Caption, Weight::Regular)
            },
            tk.pal.text2,
            text_w,
        )
    });
    let text_h = title.size().y + sub.as_ref().map_or(0.0, |g| g.size().y + 2.0);
    let h = (text_h + space::S * 2.0 + 4.0).max(target(ui).max(44.0));
    let (rect, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    let bg = if spec.selected {
        tk.pal.selection_soft()
    } else if resp.is_pointer_button_down_on() {
        tk.pal.bg3
    } else if resp.hovered() {
        tk.pal.bg2
    } else {
        Color32::TRANSPARENT
    };
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), bg);
    if spec.selected {
        p.rect_filled(
            Rect::from_min_size(
                rect.left_top() + vec2(0.0, 8.0),
                vec2(3.0, rect.height() - 16.0),
            ),
            CornerRadius::same(2),
            tk.pal.selection,
        );
    }
    let mut x = rect.left() + space::M;
    if let Some(c) = spec.dot {
        p.circle_filled(pos2(x + 6.0, rect.center().y), 6.0, c);
        x += lead;
    } else if let Some(i) = spec.icon {
        paint_icon(
            &p,
            x + 10.0 * isc,
            rect.center().y,
            i,
            tk.icon_font(20.0),
            spec.icon_color.unwrap_or(tk.pal.text2),
        );
        x += lead;
    }
    let y0 = rect.center().y - text_h / 2.0;
    let th = title.size().y;
    p.galley(pos2(x, y0), title, tk.pal.text);
    if let Some(g) = sub {
        p.galley(pos2(x, y0 + th + 2.0), g, tk.pal.text2);
    }
    if let Some(tr) = spec.trailing {
        p.text(
            pos2(rect.right() - space::M - 6.0 * isc, rect.center().y),
            Align2::CENTER_CENTER,
            tr,
            tk.icon_font(16.0),
            tk.pal.text3,
        );
    }
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Segmented control; returns true when the selection changed.
///
/// The segments share one row while every label fits on one line; when
/// they do not (narrow panes, large text scales) the segments stack into
/// a column instead of breaking words letter by letter.
pub fn segmented(ui: &mut Ui, selected: &mut usize, labels: &[&str]) -> bool {
    let tk = t(ui);
    let w = ui.available_width();
    let n = labels.len().max(1);
    let p = ui.painter().clone();
    let font_on = tk.font(TextSize::Body, Weight::SemiBold);
    let natural: Vec<f32> = labels
        .iter()
        .map(|l| {
            p.layout_no_wrap((*l).to_owned(), font_on.clone(), tk.pal.text)
                .size()
                .x
                + 16.0
        })
        .collect();
    let inner_w = w - 4.0;
    let even = inner_w / n as f32;
    // Equal segments when every label fits; else segments sized to their
    // labels (sharing the slack) when the total fits; else stacked.
    let widths: Option<Vec<f32>> = if natural.iter().all(|&x| x <= even) {
        Some(vec![even; n])
    } else {
        let sum: f32 = natural.iter().sum();
        (sum <= inner_w).then(|| {
            let extra = (inner_w - sum) / n as f32;
            natural.iter().map(|x| x + extra).collect()
        })
    };
    let horizontal = widths.is_some();
    let seg_h = target(ui).max(36.0) - 4.0;
    // Stacked: each segment as tall as its (wrapped) label needs.
    let heights: Vec<f32> = if horizontal {
        vec![seg_h]
    } else {
        labels
            .iter()
            .map(|l| {
                let g = p.layout(
                    (*l).to_owned(),
                    font_on.clone(),
                    tk.pal.text,
                    w - 4.0 - 16.0,
                );
                (g.size().y + 12.0).max(seg_h)
            })
            .collect()
    };
    let total_h = heights.iter().sum::<f32>() + 4.0;
    let (rect, _) = ui.allocate_exact_size(vec2(w, total_h), Sense::hover());
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), tk.pal.bg2);
    let mut changed = false;
    let mut y = rect.top() + 2.0;
    let mut x = rect.left() + 2.0;
    for (i, label) in labels.iter().enumerate() {
        let r = if let Some(ws) = &widths {
            let r = Rect::from_min_size(pos2(x, y), vec2(ws[i], seg_h));
            x += ws[i];
            r
        } else {
            let r = Rect::from_min_size(pos2(rect.left() + 2.0, y), vec2(inner_w, heights[i]));
            y += heights[i];
            r
        };
        let resp = ui.interact(r, ui.scope_id().with(("seg", i, *label)), Sense::click());
        let on = *selected == i;
        if on {
            p.rect_filled(r, CornerRadius::same(radius::CONTROL - 2), tk.pal.bg1);
            p.rect_stroke(
                r,
                CornerRadius::same(radius::CONTROL - 2),
                Stroke::new(1.0, tk.pal.divider),
                StrokeKind::Inside,
            );
        } else if resp.hovered() {
            p.rect_filled(r, CornerRadius::same(radius::CONTROL - 2), tk.pal.bg3);
        }
        if resp.has_focus() {
            p.rect_stroke(
                r.shrink(1.0),
                CornerRadius::same(radius::CONTROL - 2),
                Stroke::new(2.0, tk.pal.accent),
                StrokeKind::Inside,
            );
        }
        let g = p.layout(
            (*label).to_owned(),
            tk.font(
                TextSize::Body,
                if on { Weight::SemiBold } else { Weight::Medium },
            ),
            if on { tk.pal.text } else { tk.pal.text2 },
            r.width() - 8.0,
        );
        let gs = g.size();
        p.galley(r.center() - gs / 2.0, g, tk.pal.text);
        let resp = resp.on_hover_cursor(egui::CursorIcon::PointingHand);
        if resp.clicked() && !on {
            *selected = i;
            changed = true;
        }
    }
    changed
}

/// A row with a label (and optional description) and a switch.
/// Returns true when toggled.
pub fn switch_row(ui: &mut Ui, label: &str, description: Option<&str>, value: &mut bool) -> bool {
    let tk = t(ui);
    let w = ui.available_width();
    let switch = vec2(44.0, 26.0);
    let text_w = (w - switch.x - space::M * 3.0).max(40.0);
    let p = ui.painter().clone();
    let g = p.layout(
        label.to_owned(),
        tk.font(TextSize::Body, Weight::Medium),
        tk.pal.text,
        text_w,
    );
    let d = description.map(|d| {
        p.layout(
            d.to_owned(),
            tk.font(TextSize::Caption, Weight::Regular),
            tk.pal.text2,
            text_w,
        )
    });
    let text_h = g.size().y + d.as_ref().map_or(0.0, |d| d.size().y + 2.0);
    let h = (text_h + space::M).max(target(ui).max(44.0));
    let (rect, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    if resp.hovered() {
        p.rect_filled(rect, CornerRadius::same(radius::CONTROL), tk.pal.bg2);
    }
    let y0 = rect.center().y - text_h / 2.0;
    let gh = g.size().y;
    p.galley(pos2(rect.left() + space::M, y0), g, tk.pal.text);
    if let Some(d) = d {
        p.galley(pos2(rect.left() + space::M, y0 + gh + 2.0), d, tk.pal.text2);
    }
    let mut changed = false;
    if resp.clicked() {
        *value = !*value;
        changed = true;
    }
    let on =
        ui.ctx()
            .animate_bool_with_time(resp.id.with("sw"), *value, tk.anim(theme::motion::FADE));
    let sr = Rect::from_center_size(
        pos2(rect.right() - space::M - switch.x / 2.0, rect.center().y),
        switch,
    );
    let track = lerp_color(tk.pal.bg3, tk.pal.accent, on);
    p.rect_filled(sr, CornerRadius::same(radius::PILL), track);
    if on < 0.5 {
        p.rect_stroke(
            sr,
            CornerRadius::same(radius::PILL),
            Stroke::new(1.0, tk.pal.border),
            StrokeKind::Inside,
        );
    }
    let knob_x = sr.left() + 13.0 + on * (sr.width() - 26.0);
    p.circle_filled(
        pos2(knob_x, sr.center().y),
        9.0,
        if on > 0.5 {
            tk.pal.on_accent
        } else {
            tk.pal.text2
        },
    );
    changed
}

/// Linear interpolation of two colours (sRGB, fine for UI states).
pub fn lerp_color(a: Color32, b: Color32, t: f32) -> Color32 {
    let t = t.clamp(0.0, 1.0);
    let l = |x: u8, y: u8| (x as f32 + (y as f32 - x as f32) * t).round() as u8;
    Color32::from_rgba_unmultiplied(
        l(a.r(), b.r()),
        l(a.g(), b.g()),
        l(a.b(), b.b()),
        l(a.a(), b.a()),
    )
}

// ------------------------------------------------------------ sheet / panel

/// Paints the bottom sheet surface (radius 24 on top, shadow) at `rect`.
pub fn sheet_frame(ui: &Ui, rect: Rect) {
    let tk = t(ui);
    let r = radius::SHEET;
    let cr = CornerRadius {
        nw: r,
        ne: r,
        sw: 0,
        se: 0,
    };
    let shadow = egui::epaint::Shadow {
        offset: [0, -2],
        blur: 24,
        spread: 0,
        color: tk.pal.shadow,
    };
    let p = ui.painter();
    p.add(shadow.as_shape(rect, cr));
    p.rect_filled(rect, cr, tk.pal.bg1);
    p.rect_stroke(
        rect,
        cr,
        Stroke::new(1.0, tk.pal.divider),
        StrokeKind::Inside,
    );
}

/// The grab handle at the top of a sheet (draggable and tappable). Returns
/// the response of the whole `rect` (the handle zone).
pub fn sheet_handle(ui: &mut Ui, rect: Rect, id: egui::Id, hint: &str) -> Response {
    let tk = t(ui);
    let resp = ui.interact(rect, id, Sense::click_and_drag());
    let bar = Rect::from_center_size(pos2(rect.center().x, rect.top() + 12.0), vec2(36.0, 4.0));
    let c = if resp.hovered() || resp.dragged() {
        tk.pal.text2
    } else {
        tk.pal.border
    };
    ui.painter().rect_filled(bar, CornerRadius::same(2), c);
    resp.on_hover_cursor(egui::CursorIcon::ResizeVertical)
        .on_hover_text(hint)
}

/// Side panel / pane surface with a divider on the side facing the 3D view,
/// and a vertical scroll area for the contents.
pub fn side_panel<R>(
    ui: &mut Ui,
    rect: Rect,
    id: &str,
    divider_left: bool,
    add: impl FnOnce(&mut Ui) -> R,
) -> R {
    let tk = t(ui);
    ui.painter()
        .rect_filled(rect, CornerRadius::ZERO, tk.pal.bg1);
    let x = if divider_left {
        rect.left()
    } else {
        rect.right()
    };
    ui.painter()
        .vline(x, rect.y_range(), Stroke::new(1.0, tk.pal.divider));
    // Block clicks / drags from reaching the 3D view underneath.
    let _ = ui.interact(
        rect,
        ui.scope_id().with((id, "block")),
        Sense::click_and_drag(),
    );
    let mut child = ui.new_child(
        egui::UiBuilder::new()
            .id_salt(id)
            .max_rect(rect)
            .layout(egui::Layout::top_down(egui::Align::Min)),
    );
    child.set_clip_rect(rect);
    add(&mut child)
}

/// Floating card surface (popovers, side sheet).
pub fn float_surface(ui: &Ui, rect: Rect, r: u8) {
    let tk = t(ui);
    paint_shadow(ui, rect, r, 2);
    let p = ui.painter();
    p.rect_filled(rect, CornerRadius::same(r), tk.pal.bg1);
    p.rect_stroke(
        rect,
        CornerRadius::same(r),
        Stroke::new(1.0, tk.pal.divider),
        StrokeKind::Inside,
    );
}

/// Toast centred at the bottom of `area`.
pub fn toast(ctx: &egui::Context, area: Rect, text: &str, opacity: f32) {
    let tk = theme::tokens(ctx);
    let painter = ctx.layer_painter(egui::LayerId::new(
        egui::Order::Tooltip,
        egui::Id::unique("atlante-toast"),
    ));
    let (bg, fg) = if tk.pal.dark {
        (
            crate::theme::Palette::LIGHT.bg1,
            crate::theme::Palette::LIGHT.text,
        )
    } else {
        (
            crate::theme::Palette::DARK.bg2,
            crate::theme::Palette::DARK.text,
        )
    };
    let g = painter.layout(
        text.to_owned(),
        tk.font(TextSize::Body, Weight::Medium),
        fg,
        (area.width() - 64.0).clamp(120.0, 420.0),
    );
    let size = g.size() + vec2(space::L * 2.0, space::M * 2.0);
    let rect = Rect::from_center_size(pos2(area.center().x, area.bottom() - size.y / 2.0), size);
    let shadow = egui::epaint::Shadow {
        offset: [0, 4],
        blur: 16,
        spread: 0,
        color: Color32::from_black_alpha((60.0 * opacity) as u8),
    };
    painter.add(shadow.as_shape(rect, CornerRadius::same(radius::CONTROL)));
    painter.rect_filled(
        rect,
        CornerRadius::same(radius::CONTROL),
        bg.gamma_multiply(opacity),
    );
    painter.galley(
        rect.min + vec2(space::L, space::M),
        g,
        fg.gamma_multiply(opacity),
    );
}

/// Designed empty state: large icon in a soft circle, title, body text.
pub fn empty_state(ui: &mut Ui, icon: &str, title: &str, body: &str) {
    let tk = t(ui);
    ui.vertical_centered(|ui| {
        ui.add_space(space::XL);
        let (r, _) = ui.allocate_exact_size(Vec2::splat(72.0), Sense::hover());
        ui.painter()
            .circle_filled(r.center(), 36.0, tk.pal.accent_soft());
        ui.painter().text(
            r.center(),
            Align2::CENTER_CENTER,
            icon,
            tk.icon_font(32.0),
            tk.pal.accent,
        );
        ui.add_space(space::L);
        ui.add(
            egui::Label::new(
                RichText::new(title)
                    .font(tk.font(TextSize::Title, Weight::SemiBold))
                    .color(tk.pal.text),
            )
            .wrap()
            .halign(egui::Align::Center),
        );
        ui.add_space(space::XS);
        ui.add(
            egui::Label::new(
                RichText::new(body)
                    .font(tk.font(TextSize::Body, Weight::Regular))
                    .color(tk.pal.text2),
            )
            .wrap()
            .halign(egui::Align::Center),
        );
        ui.add_space(space::XL);
    });
}

/// Small helper: a horizontal wrap of items with 8-point gaps.
pub fn wrap_row<R>(ui: &mut Ui, add: impl FnOnce(&mut Ui) -> R) -> R {
    ui.horizontal_wrapped(|ui| {
        ui.spacing_mut().item_spacing = vec2(space::S, space::S);
        add(ui)
    })
    .inner
}

/// Paints a coloured dot (system / legend).
pub fn dot(ui: &mut Ui, color: Color32, label: &str) {
    let tk = t(ui);
    ui.horizontal(|ui| {
        let (r, _) = ui.allocate_exact_size(vec2(12.0, 16.0), Sense::hover());
        ui.painter().circle_filled(r.center(), 5.0, color);
        ui.label(
            RichText::new(label)
                .font(tk.font(TextSize::Caption, Weight::Medium))
                .color(tk.pal.text2),
        );
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn meta_separator_never_starts_a_wrapped_line() {
        let text = meta_join(&["Muscoli", "Arto superiore", "Destra e sinistra"]);
        assert_eq!(
            text,
            "Muscoli\u{a0}· Arto superiore\u{a0}· Destra e sinistra"
        );
        // Wrapped narrowly, no line begins with the dot.
        let ctx = egui::Context::default();
        theme::install_fonts(&ctx);
        let mut full = ctx.run_ui(Default::default(), |ui| {
            // From the width where the longest unbreakable chunk
            // ("superiore" + no-break space + "·") fits: below it egui
            // breaks inside words anyway.
            for w in (200..=560).step_by(4) {
                let g = ui.painter().layout(
                    text.clone(),
                    egui::FontId::proportional(28.0),
                    Color32::WHITE,
                    w as f32,
                );
                for row in &g.rows {
                    let first = row.glyphs.iter().find(|gl| !gl.chr.is_whitespace());
                    assert_ne!(first.map(|gl| gl.chr), Some('·'), "width {w}");
                }
            }
        });
        full.textures_delta.clear();
    }

    #[test]
    fn color_lerp_endpoints() {
        let a = Color32::from_rgb(0, 0, 0);
        let b = Color32::from_rgb(200, 100, 50);
        assert_eq!(lerp_color(a, b, 0.0), a);
        assert_eq!(lerp_color(a, b, 1.0), b);
        assert_eq!(lerp_color(a, b, 0.5), Color32::from_rgb(100, 50, 25));
    }

    /// Runs `add` in a headless frame hosted like a phone bottom sheet.
    fn in_sheet(
        scale: f32,
        add: impl FnOnce(&mut Ui) -> Vec<(&'static str, Rect)>,
    ) -> Vec<(&'static str, Rect)> {
        let ctx = egui::Context::default();
        theme::install_fonts(&ctx);
        theme::apply(
            &ctx,
            Tokens {
                text_scale: scale,
                ..Tokens::default()
            },
        );
        crate::screens::set_host(
            &ctx,
            crate::screens::Host {
                kind: crate::screens::HostKind::Sheet,
                width: 358.0,
            },
        );
        let mut out = Vec::new();
        let mut add = Some(add);
        let input = egui::RawInput {
            screen_rect: Some(Rect::from_min_size(pos2(0.0, 0.0), vec2(390.0, 844.0))),
            ..Default::default()
        };
        let mut full = ctx.run_ui(input, |ui| {
            if let Some(f) = add.take() {
                out = f(ui);
            }
        });
        full.textures_delta.clear();
        out
    }

    /// Every control of the shared components is at least 44 pt tall on a
    /// phone sheet, at 100 % and 200 % text.
    #[test]
    fn controls_meet_touch_target_on_compact() {
        for scale in [1.0, 2.0] {
            let got = in_sheet(scale, |ui| {
                let spacing = ui.spacing().item_spacing.y;
                // Height consumed by a widget that returns no Response.
                let used = |ui: &mut Ui, f: &dyn Fn(&mut Ui)| {
                    let top = ui.cursor().top();
                    f(ui);
                    ui.cursor().top() - top - spacing
                };
                let mut v = vec![
                    (
                        "chip",
                        chip(ui, "Lato sinistro", None, Some("a"), false).rect,
                    ),
                    (
                        "toggle on",
                        toggle_chip(ui, "Muscoli", Color32::RED, true).rect,
                    ),
                    (
                        "toggle off",
                        toggle_chip(ui, "Nervi", Color32::RED, false).rect,
                    ),
                    (
                        "role chip",
                        role_chip(ui, Role::Agonist, "Bicipite brachiale").rect,
                    ),
                    (
                        "icon button",
                        icon_button(ui, "a", "x", ButtonKind::Tonal, false).rect,
                    ),
                    (
                        "action button",
                        action_button(ui, "a", "Isola", ButtonKind::Tonal, None).rect,
                    ),
                    (
                        "list row",
                        list_row(
                            ui,
                            RowSpec {
                                dot: None,
                                icon: Some("a"),
                                icon_color: None,
                                title: "Titolo",
                                subtitle: None,
                                subtitle_latin: false,
                                trailing: None,
                                selected: false,
                            },
                        )
                        .rect,
                    ),
                ];
                let h = used(ui, &|ui| {
                    switch_row(ui, "Opzione", None, &mut false);
                });
                v.push((
                    "switch row",
                    Rect::from_min_size(pos2(0.0, 0.0), vec2(300.0, h)),
                ));
                let h = used(ui, &|ui| {
                    segmented(ui, &mut 0, &["Sistemi", "Regioni"]);
                });
                v.push((
                    "segmented",
                    Rect::from_min_size(pos2(0.0, 0.0), vec2(300.0, h)),
                ));
                v
            });
            for (name, r) in got {
                assert!(
                    r.height() >= 44.0 - 0.01,
                    "{name} at {scale}: height {}",
                    r.height()
                );
            }
        }
    }

    #[test]
    fn chips_stay_pointer_sized_off_compact() {
        let ctx = egui::Context::default();
        theme::install_fonts(&ctx);
        theme::apply(&ctx, Tokens::default());
        crate::screens::set_host(
            &ctx,
            crate::screens::Host {
                kind: crate::screens::HostKind::LeftPane,
                width: 248.0,
            },
        );
        let mut h = 0.0;
        let input = egui::RawInput {
            screen_rect: Some(Rect::from_min_size(pos2(0.0, 0.0), vec2(800.0, 600.0))),
            ..Default::default()
        };
        let mut full = ctx.run_ui(input, |ui| {
            h = toggle_chip(ui, "Ossa", Color32::RED, true).rect.height();
        });
        full.textures_delta.clear();
        assert!((32.0..44.0).contains(&h), "{h}");
    }
}

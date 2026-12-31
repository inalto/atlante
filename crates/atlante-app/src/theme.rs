//! Design tokens (docs/research/ux.md §4–5) and their mapping onto egui's
//! [`egui::Style`].
//!
//! Screen code reads the tokens with [`tokens`] (`let t = theme::tokens(ui.ctx());`)
//! and never hard-codes colours, sizes or radii:
//!
//! * colours: [`Palette`] (`t.pal.text`, `t.pal.accent`, …), system tints with
//!   [`Tokens::system_color`], kinesiology roles with [`Tokens::role_color`];
//! * type: [`Tokens::font`] with a [`TextSize`] and a [`Weight`], Latin names
//!   with [`Tokens::latin_font`]; sizes already include the user's text scale;
//! * spacing [`space`], radii [`radius`], motion [`motion`] constants.

use atlante_core::{Role, System};
use egui::{Color32, CornerRadius, FontData, FontDefinitions, FontFamily, FontId, Stroke};
use std::sync::Arc;

/// Spacing scale (points).
pub mod space {
    pub const XS: f32 = 4.0;
    pub const S: f32 = 8.0;
    pub const M: f32 = 12.0;
    pub const L: f32 = 16.0;
    pub const XL: f32 = 24.0;
    pub const XXL: f32 = 32.0;
    pub const XXXL: f32 = 48.0;
}

/// Corner radii (points).
pub mod radius {
    pub const CHIP: u8 = 6;
    pub const CONTROL: u8 = 10;
    pub const CARD: u8 = 16;
    pub const SHEET: u8 = 24;
    pub const PILL: u8 = 255;
}

/// Motion durations (seconds) and easing.
pub mod motion {
    pub const PRESS: f32 = 0.10;
    pub const FADE: f32 = 0.20;
    pub const SHEET: f32 = 0.30;
    pub const CAMERA: f32 = 0.45;

    /// Standard easing, cubic-bezier(0.2, 0, 0, 1) approximated by a
    /// quintic ease-out (indistinguishable at UI durations).
    pub fn standard(t: f32) -> f32 {
        let t = t.clamp(0.0, 1.0);
        1.0 - (1.0 - t).powi(4)
    }
}

/// Interaction target sizes (points).
pub mod target {
    /// Minimum touch target (48 dp).
    pub const TOUCH: f32 = 48.0;
    /// Minimum pointer target (32 px).
    pub const POINTER: f32 = 32.0;
}

/// Font family names registered by [`font_definitions`].
pub mod family {
    pub const MEDIUM: &str = "inter-medium";
    pub const SEMIBOLD: &str = "inter-semibold";
    pub const SERIF_ITALIC: &str = "serif-italic";
    pub const SERIF: &str = "serif";
    pub const SERIF_SEMIBOLD: &str = "serif-semibold";
    pub const ICON_FILL: &str = "phosphor-fill";
    /// Regular Phosphor icons first: Inter carries a few glyphs in the
    /// Private Use Area that would otherwise shadow some icons.
    pub const ICON: &str = "phosphor-regular";
}

/// User theme preference (Impostazioni → Tema).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, serde::Serialize, serde::Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum ThemePref {
    #[default]
    System,
    Dark,
    Light,
}

impl ThemePref {
    pub fn label_it(self) -> &'static str {
        match self {
            ThemePref::System => "Sistema",
            ThemePref::Dark => "Scuro",
            ThemePref::Light => "Chiaro",
        }
    }

    /// Resolves `System` with the platform theme (dark if unknown).
    pub fn is_dark(self, system_dark: Option<bool>) -> bool {
        match self {
            ThemePref::Dark => true,
            ThemePref::Light => false,
            ThemePref::System => system_dark.unwrap_or(true),
        }
    }
}

const fn hex(c: u32) -> Color32 {
    Color32::from_rgb((c >> 16) as u8, (c >> 8) as u8, c as u8)
}

/// UI colours of one theme.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Palette {
    pub dark: bool,
    /// App background (behind everything).
    pub bg0: Color32,
    /// Surfaces: panels, sheets, bars.
    pub bg1: Color32,
    /// Raised surfaces: cards, chips, controls.
    pub bg2: Color32,
    /// Highest surfaces: pressed controls, popovers on cards.
    pub bg3: Color32,
    pub text: Color32,
    pub text2: Color32,
    pub text3: Color32,
    pub accent: Color32,
    pub on_accent: Color32,
    /// Selection accent (amber); never the only selection cue.
    pub selection: Color32,
    pub danger: Color32,
    pub success: Color32,
    pub border: Color32,
    /// Hairline divider (lower contrast than `border`).
    pub divider: Color32,
    /// Shadow colour (light theme elevation; dark uses surface steps).
    pub shadow: Color32,
    /// Floating controls over the 3D view.
    pub float_bg: Color32,
}

impl Palette {
    pub const DARK: Palette = Palette {
        dark: true,
        bg0: hex(0x0F1418),
        bg1: hex(0x161D23),
        bg2: hex(0x1F2830),
        bg3: hex(0x2A3540),
        text: hex(0xE8EDF1),
        text2: hex(0xA9B4BE),
        text3: hex(0x8794A0),
        accent: hex(0x5CC8D6),
        on_accent: hex(0x06262B),
        selection: hex(0xFFB84D),
        danger: hex(0xFF8A80),
        success: hex(0x6FD39A),
        border: hex(0x7A8C9B),
        divider: hex(0x2E3A45),
        shadow: Color32::from_rgba_premultiplied(0, 0, 0, 90),
        float_bg: Color32::from_rgba_premultiplied(0x16, 0x1D, 0x23, 0xE6),
    };

    pub const LIGHT: Palette = Palette {
        dark: false,
        bg0: hex(0xF6F4EF),
        bg1: hex(0xFFFFFF),
        bg2: hex(0xECE9E2),
        bg3: hex(0xDEDAD1),
        text: hex(0x1A2127),
        text2: hex(0x4A5661),
        text3: hex(0x5A6671),
        accent: hex(0x0B6E7C),
        on_accent: hex(0xFFFFFF),
        selection: hex(0x9E4D00),
        danger: hex(0xB3261E),
        success: hex(0x17703F),
        border: hex(0x6C7781),
        divider: hex(0xDEDAD1),
        // #1A2127 at ~12 %.
        shadow: Color32::from_rgba_premultiplied(3, 4, 5, 30),
        float_bg: Color32::from_rgba_premultiplied(0xF0, 0xF0, 0xF0, 0xF0),
    };

    /// `accent` at low opacity, for selected rows and active nav items.
    pub fn accent_soft(&self) -> Color32 {
        self.accent
            .gamma_multiply(if self.dark { 0.18 } else { 0.14 })
    }

    /// `selection` at low opacity (selected structure row background).
    pub fn selection_soft(&self) -> Color32 {
        self.selection
            .gamma_multiply(if self.dark { 0.16 } else { 0.12 })
    }
}

/// Type scale (ux.md §4): size / line height in points.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TextSize {
    /// 12/16
    Caption,
    /// 14/20 (body)
    Body,
    /// 16/24
    BodyLarge,
    /// 18/26
    Title,
    /// 22/28
    Headline,
    /// 28/34
    Display,
}

impl TextSize {
    pub fn points(self) -> f32 {
        match self {
            TextSize::Caption => 12.0,
            TextSize::Body => 14.0,
            TextSize::BodyLarge => 16.0,
            TextSize::Title => 18.0,
            TextSize::Headline => 22.0,
            TextSize::Display => 28.0,
        }
    }

    pub fn line_height(self) -> f32 {
        match self {
            TextSize::Caption => 16.0,
            TextSize::Body => 20.0,
            TextSize::BodyLarge => 24.0,
            TextSize::Title => 26.0,
            TextSize::Headline => 28.0,
            TextSize::Display => 34.0,
        }
    }
}

/// Font weights available (Inter 400 / 500 / 600).
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Weight {
    Regular,
    Medium,
    SemiBold,
}

/// Everything a screen needs to style itself, for the current frame.
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Tokens {
    pub pal: Palette,
    /// User text scale (1.0 = 100 %), already applied by [`Tokens::font`].
    pub text_scale: f32,
    pub reduce_motion: bool,
    /// Whether the primary input is touch (bigger targets).
    pub touch: bool,
}

impl Default for Tokens {
    fn default() -> Self {
        Self {
            pal: Palette::DARK,
            text_scale: 1.0,
            reduce_motion: false,
            touch: false,
        }
    }
}

impl Tokens {
    pub fn font(&self, size: TextSize, weight: Weight) -> FontId {
        let fam = match weight {
            Weight::Regular => FontFamily::Proportional,
            Weight::Medium => FontFamily::Name(family::MEDIUM.into()),
            Weight::SemiBold => FontFamily::Name(family::SEMIBOLD.into()),
        };
        FontId::new(size.points() * self.text_scale, fam)
    }

    /// Source Serif 4 italic, for Latin (TA2) names.
    pub fn latin_font(&self, size: TextSize) -> FontId {
        FontId::new(
            size.points() * self.text_scale,
            FontFamily::Name(family::SERIF_ITALIC.into()),
        )
    }

    /// Source Serif 4 semibold, for card titles (scientific-plate feel).
    pub fn title_font(&self, size: TextSize) -> FontId {
        FontId::new(
            size.points() * self.text_scale,
            FontFamily::Name(family::SERIF_SEMIBOLD.into()),
        )
    }

    /// Factor applied to icons together with the text size: follows the
    /// user's text scale but stays within 0.9..=1.5, so icons grow with
    /// the text without overflowing their targets at 200 %.
    pub fn icon_scale(&self) -> f32 {
        self.text_scale.clamp(0.9, 1.5)
    }

    /// Phosphor icon glyph font (regular weight) at `px` points, scaled
    /// (bounded) with the text-size setting, see [`Tokens::icon_scale`].
    /// Use [`Tokens::icon_font_fixed`] inside fixed-size chrome.
    pub fn icon_font(&self, px: f32) -> FontId {
        FontId::new(
            px * self.icon_scale(),
            FontFamily::Name(family::ICON.into()),
        )
    }

    /// Filled Phosphor icons (e.g. a filled star), scaled like [`Tokens::icon_font`].
    pub fn icon_fill_font(&self, px: f32) -> FontId {
        FontId::new(
            px * self.icon_scale(),
            FontFamily::Name(family::ICON_FILL.into()),
        )
    }

    /// Icon at an exact size (navigation bar, floating buttons: chrome
    /// with a fixed height keeps its icons at a fixed size).
    pub fn icon_font_fixed(&self, px: f32) -> FontId {
        FontId::new(px, FontFamily::Name(family::ICON.into()))
    }

    /// Minimum interaction target for the current input type.
    pub fn target(&self) -> f32 {
        if self.touch {
            target::TOUCH
        } else {
            target::POINTER
        }
    }

    /// Tint of a system suitable for text/chips on the current surfaces.
    pub fn system_color(&self, s: System) -> Color32 {
        let [r, g, b] = if self.pal.dark {
            s.tint()
        } else {
            s.tint_light()
        };
        Color32::from_rgb(r, g, b)
    }

    /// Kinesiology role colour (always shown with an icon and a label).
    pub fn role_color(&self, r: Role) -> Color32 {
        if self.pal.dark {
            let [a, b, c] = r.color();
            Color32::from_rgb(a, b, c)
        } else {
            match r {
                Role::Agonist => hex(0xB8261F),
                Role::Synergist => hex(0x7D6400),
                Role::Antagonist => hex(0x2B5FAE),
            }
        }
    }

    /// Duration scaled by the reduce-motion setting (0 = jump).
    pub fn anim(&self, seconds: f32) -> f32 {
        if self.reduce_motion {
            0.0
        } else {
            seconds
        }
    }
}

/// Icon glyph for a kinesiology role (ux.md: filled / hatched / outline).
pub fn role_icon(r: Role) -> &'static str {
    use egui_phosphor::regular as i;
    match r {
        Role::Agonist => i::CIRCLE,
        Role::Synergist => i::CIRCLE_HALF,
        Role::Antagonist => i::CIRCLE_DASHED,
    }
}

const TOKENS_ID: &str = "atlante-theme-tokens";

/// Tokens of the current frame (set by the shell before any UI runs).
pub fn tokens(ctx: &egui::Context) -> Tokens {
    ctx.data(|d| d.get_temp::<Tokens>(egui::Id::unique(TOKENS_ID)))
        .unwrap_or_default()
}

pub(crate) fn set_tokens(ctx: &egui::Context, t: Tokens) {
    ctx.data_mut(|d| d.insert_temp(egui::Id::unique(TOKENS_ID), t));
}

// ---------------------------------------------------------------- fonts

static INTER_REGULAR: &[u8] = include_bytes!("../../../assets/fonts/Inter-Regular.ttf");
static INTER_MEDIUM: &[u8] = include_bytes!("../../../assets/fonts/Inter-Medium.ttf");
static INTER_SEMIBOLD: &[u8] = include_bytes!("../../../assets/fonts/Inter-SemiBold.ttf");
static SERIF_ITALIC: &[u8] = include_bytes!("../../../assets/fonts/SourceSerif4-It.ttf");
static SERIF_REGULAR: &[u8] = include_bytes!("../../../assets/fonts/SourceSerif4-Regular.ttf");
static SERIF_SEMIBOLD: &[u8] = include_bytes!("../../../assets/fonts/SourceSerif4-Semibold.ttf");

/// Inter for UI, Source Serif 4 for Latin names and titles, Phosphor icons
/// as a fallback of every family (so `"\u{E30C} Cerca"` works in any label).
pub fn font_definitions() -> FontDefinitions {
    let mut fonts = FontDefinitions::empty();
    let mut add = |name: &str, bytes: &'static [u8]| {
        fonts
            .font_data
            .insert(name.to_owned(), Arc::new(FontData::from_static(bytes)));
    };
    add("inter", INTER_REGULAR);
    add(family::MEDIUM, INTER_MEDIUM);
    add(family::SEMIBOLD, INTER_SEMIBOLD);
    add(family::SERIF_ITALIC, SERIF_ITALIC);
    add(family::SERIF, SERIF_REGULAR);
    add(family::SERIF_SEMIBOLD, SERIF_SEMIBOLD);
    let icon = egui_phosphor::Variant::Regular.font_data();
    fonts
        .font_data
        .insert("phosphor".to_owned(), Arc::new(icon));
    fonts.font_data.insert(
        family::ICON_FILL.to_owned(),
        Arc::new(egui_phosphor::Variant::Fill.font_data()),
    );
    let fam = |v: &[&str]| v.iter().map(|s| (*s).to_owned()).collect::<Vec<_>>();
    fonts
        .families
        .insert(FontFamily::Proportional, fam(&["inter", "phosphor"]));
    fonts
        .families
        .insert(FontFamily::Monospace, fam(&["inter", "phosphor"]));
    for (name, primary) in [
        (family::MEDIUM, family::MEDIUM),
        (family::SEMIBOLD, family::SEMIBOLD),
        (family::SERIF_ITALIC, family::SERIF_ITALIC),
        (family::SERIF, family::SERIF),
        (family::SERIF_SEMIBOLD, family::SERIF_SEMIBOLD),
    ] {
        fonts.families.insert(
            FontFamily::Name(name.into()),
            fam(&[primary, "inter", "phosphor"]),
        );
    }
    fonts.families.insert(
        FontFamily::Name(family::ICON_FILL.into()),
        fam(&[family::ICON_FILL, "inter"]),
    );
    fonts.families.insert(
        FontFamily::Name(family::ICON.into()),
        fam(&["phosphor", "inter"]),
    );
    fonts
}

// ---------------------------------------------------------------- egui style

fn cr(r: u8) -> CornerRadius {
    CornerRadius::same(r)
}

/// The complete egui [`egui::Style`] for a palette and text scale.
pub fn style(pal: &Palette, text_scale: f32, touch: bool) -> egui::Style {
    use egui::{style::*, Margin, TextStyle, Vec2};
    let mut s = egui::Style::default();
    let ts = text_scale;
    let f = |size: f32, fam: FontFamily| FontId::new(size * ts, fam);
    s.text_styles = [
        (TextStyle::Small, f(12.0, FontFamily::Proportional)),
        (TextStyle::Body, f(14.0, FontFamily::Proportional)),
        (
            TextStyle::Button,
            f(14.0, FontFamily::Name(family::MEDIUM.into())),
        ),
        (
            TextStyle::Heading,
            f(22.0, FontFamily::Name(family::SEMIBOLD.into())),
        ),
        (TextStyle::Monospace, f(13.0, FontFamily::Monospace)),
    ]
    .into();

    let sp = &mut s.spacing;
    sp.item_spacing = Vec2::new(space::S, space::S);
    sp.button_padding = Vec2::new(space::M, space::S);
    sp.window_margin = Margin::same(space::L as i8);
    sp.menu_margin = Margin::same(space::S as i8);
    sp.indent = space::L;
    let min = if touch {
        target::TOUCH
    } else {
        target::POINTER
    };
    sp.interact_size = Vec2::new(min, min);
    sp.icon_width = 18.0;
    sp.icon_width_inner = 10.0;
    sp.icon_spacing = space::S;
    sp.text_edit_width = 240.0;
    sp.combo_height = 320.0;
    sp.tooltip_width = 280.0;
    sp.menu_width = 220.0;
    sp.slider_width = 160.0;
    sp.slider_rail_height = 6.0;
    sp.scroll = ScrollStyle {
        floating: true,
        bar_width: 6.0,
        floating_width: 3.0,
        floating_allocated_width: 0.0,
        handle_min_length: 24.0,
        bar_inner_margin: 2.0,
        bar_outer_margin: 2.0,
        foreground_color: true,
        dormant_background_opacity: 0.0,
        active_background_opacity: 0.0,
        interact_background_opacity: 0.15,
        dormant_handle_opacity: 0.0,
        active_handle_opacity: 0.45,
        interact_handle_opacity: 0.7,
        ..sp.scroll
    };

    s.interaction.tooltip_delay = 0.45;
    s.interaction.selectable_labels = false;
    s.animation_time = motion::FADE;

    let v = &mut s.visuals;
    *v = if pal.dark {
        egui::Visuals::dark()
    } else {
        egui::Visuals::light()
    };
    v.dark_mode = pal.dark;
    v.override_text_color = None;
    v.hyperlink_color = pal.accent;
    v.faint_bg_color = pal.bg2;
    v.extreme_bg_color = if pal.dark { pal.bg0 } else { pal.bg1 };
    v.text_edit_bg_color = Some(pal.bg2);
    v.warn_fg_color = pal.selection;
    v.error_fg_color = pal.danger;
    v.window_corner_radius = cr(radius::CARD);
    v.menu_corner_radius = cr(radius::CONTROL);
    v.window_fill = pal.bg1;
    v.panel_fill = pal.bg1;
    v.window_stroke = Stroke::new(1.0, pal.divider);
    v.window_shadow = egui::epaint::Shadow {
        offset: [0, 4],
        blur: 16,
        spread: 0,
        color: pal.shadow,
    };
    v.popup_shadow = egui::epaint::Shadow {
        offset: [0, 4],
        blur: 12,
        spread: 0,
        color: pal.shadow,
    };
    v.selection = Selection {
        bg_fill: pal.accent.gamma_multiply(0.35),
        stroke: Stroke::new(1.5, pal.accent),
    };
    v.text_cursor.stroke = Stroke::new(2.0, pal.accent);
    v.button_frame = true;
    v.collapsing_header_frame = false;
    v.indent_has_left_vline = false;
    v.slider_trailing_fill = true;
    v.handle_shape = HandleShape::Circle;
    v.interact_cursor = Some(egui::CursorIcon::PointingHand);

    let w = &mut v.widgets;
    let base = |bg: Color32, stroke: Color32, fg: Color32| WidgetVisuals {
        bg_fill: bg,
        weak_bg_fill: bg,
        bg_stroke: Stroke::new(1.0, stroke),
        corner_radius: cr(radius::CONTROL),
        fg_stroke: Stroke::new(1.5, fg),
        expansion: 0.0,
    };
    w.noninteractive = WidgetVisuals {
        bg_stroke: Stroke::new(1.0, pal.divider),
        ..base(pal.bg1, pal.divider, pal.text)
    };
    w.inactive = base(pal.bg2, pal.bg2, pal.text);
    w.hovered = base(pal.bg3, pal.border, pal.text);
    w.active = WidgetVisuals {
        expansion: 0.0,
        ..base(pal.bg3, pal.accent, pal.text)
    };
    w.open = base(pal.bg3, pal.border, pal.text);
    s
}

/// Installs fonts once.
pub fn install_fonts(ctx: &egui::Context) {
    ctx.set_fonts(font_definitions());
}

/// Applies palette + text scale to egui and publishes the [`Tokens`].
pub fn apply(ctx: &egui::Context, t: Tokens) {
    let st = style(&t.pal, t.text_scale, t.touch);
    let theme = if t.pal.dark {
        egui::Theme::Dark
    } else {
        egui::Theme::Light
    };
    ctx.set_style_of(theme, st);
    ctx.set_theme(theme);
    set_tokens(ctx, t);
}

#[cfg(test)]
mod tests {
    use super::*;

    fn lum(c: Color32) -> f32 {
        let f = |v: u8| {
            let v = v as f32 / 255.0;
            if v <= 0.04045 {
                v / 12.92
            } else {
                ((v + 0.055) / 1.055).powf(2.4)
            }
        };
        0.2126 * f(c.r()) + 0.7152 * f(c.g()) + 0.0722 * f(c.b())
    }

    fn contrast(a: Color32, b: Color32) -> f32 {
        let (x, y) = (lum(a), lum(b));
        (x.max(y) + 0.05) / (x.min(y) + 0.05)
    }

    /// `fg` (possibly translucent) painted over the opaque `bg`.
    fn over(fg: Color32, bg: Color32) -> Color32 {
        let k = 1.0 - fg.a() as f32 / 255.0;
        let m = |f: u8, b: u8| (f as f32 + b as f32 * k).round().min(255.0) as u8;
        Color32::from_rgb(m(fg.r(), bg.r()), m(fg.g(), bg.g()), m(fg.b(), bg.b()))
    }

    const BODY: f32 = 4.5;
    const LARGE: f32 = 3.0;

    fn check(fails: &mut Vec<String>, theme: &str, what: &str, fg: Color32, bg: Color32, min: f32) {
        let c = contrast(fg, bg);
        if c < min {
            fails.push(format!("{theme}: {what} = {c:.2} (min {min})"));
        }
    }

    /// Every text / background pair of the tokens, both themes (WCAG 2.x):
    /// body and caption text >= 4.5, secondary text on the highest
    /// surface, icons, role/system colours and component borders >= 3.
    #[test]
    fn token_pairs_meet_wcag() {
        let mut fails = Vec::new();
        for p in [Palette::DARK, Palette::LIGHT] {
            let th = if p.dark { "dark" } else { "light" };
            let surfaces = [("bg0", p.bg0), ("bg1", p.bg1), ("bg2", p.bg2)];
            for (n, bg) in surfaces {
                check(&mut fails, th, &format!("text/{n}"), p.text, bg, BODY);
                check(&mut fails, th, &format!("text2/{n}"), p.text2, bg, BODY);
                // text3 carries 12-pt captions and section headers: body ratio.
                check(&mut fails, th, &format!("text3/{n}"), p.text3, bg, BODY);
                check(&mut fails, th, &format!("accent/{n}"), p.accent, bg, BODY);
                check(
                    &mut fails,
                    th,
                    &format!("selection/{n}"),
                    p.selection,
                    bg,
                    BODY,
                );
                check(&mut fails, th, &format!("danger/{n}"), p.danger, bg, BODY);
                check(&mut fails, th, &format!("success/{n}"), p.success, bg, BODY);
                check(&mut fails, th, &format!("border/{n}"), p.border, bg, LARGE);
                for sys in System::ALL {
                    let t = Tokens {
                        pal: p,
                        ..Tokens::default()
                    };
                    check(
                        &mut fails,
                        th,
                        &format!("system {sys:?}/{n}"),
                        t.system_color(sys),
                        bg,
                        LARGE,
                    );
                }
                for r in [Role::Agonist, Role::Synergist, Role::Antagonist] {
                    let t = Tokens {
                        pal: p,
                        ..Tokens::default()
                    };
                    check(
                        &mut fails,
                        th,
                        &format!("role {r:?}/{n}"),
                        t.role_color(r),
                        bg,
                        LARGE,
                    );
                }
            }
            // The highest surface (pressed / hovered controls).
            check(&mut fails, th, "text/bg3", p.text, p.bg3, BODY);
            check(&mut fails, th, "text2/bg3", p.text2, p.bg3, BODY);
            check(&mut fails, th, "text3/bg3", p.text3, p.bg3, LARGE);
            check(&mut fails, th, "border/bg3", p.border, p.bg3, LARGE);
            // Filled accent buttons and chips.
            check(
                &mut fails,
                th,
                "on_accent/accent",
                p.on_accent,
                p.accent,
                BODY,
            );
            // Floating controls over the 3D view (translucent over both
            // extremes of the background gradient).
            for under in [p.bg0, p.bg3] {
                let float = over(p.float_bg, under);
                check(&mut fails, th, "text/float_bg", p.text, float, BODY);
                check(&mut fails, th, "text2/float_bg", p.text2, float, BODY);
            }
            // Soft tints behind selected rows and active chips.
            for (n, bg) in surfaces {
                let acc = over(p.accent_soft(), bg);
                check(
                    &mut fails,
                    th,
                    &format!("text/accent_soft@{n}"),
                    p.text,
                    acc,
                    BODY,
                );
                check(
                    &mut fails,
                    th,
                    &format!("text2/accent_soft@{n}"),
                    p.text2,
                    acc,
                    BODY,
                );
                let sel = over(p.selection_soft(), bg);
                check(
                    &mut fails,
                    th,
                    &format!("text/selection_soft@{n}"),
                    p.text,
                    sel,
                    BODY,
                );
                check(
                    &mut fails,
                    th,
                    &format!("text2/selection_soft@{n}"),
                    p.text2,
                    sel,
                    BODY,
                );
            }
        }
        assert!(
            fails.is_empty(),
            "WCAG failures:
{}",
            fails.join(
                "
"
            )
        );
    }

    #[test]
    fn icons_scale_with_text_but_bounded() {
        let at = |s: f32| Tokens {
            text_scale: s,
            ..Tokens::default()
        };
        assert_eq!(at(1.0).icon_font(20.0).size, 20.0);
        assert!((at(1.2).icon_font(20.0).size - 24.0).abs() < 1e-4);
        assert_eq!(at(2.0).icon_font(20.0).size, 30.0, "capped at 150 %");
        assert!(
            (at(0.85).icon_font(20.0).size - 18.0).abs() < 1e-4,
            "floor 90 %"
        );
        assert_eq!(at(2.0).icon_font_fixed(24.0).size, 24.0);
    }

    #[test]
    fn theme_pref_resolution() {
        assert!(ThemePref::System.is_dark(None));
        assert!(!ThemePref::System.is_dark(Some(false)));
        assert!(ThemePref::Dark.is_dark(Some(false)));
        assert!(!ThemePref::Light.is_dark(Some(true)));
    }

    #[test]
    fn fonts_have_all_families() {
        let f = font_definitions();
        for name in [
            family::MEDIUM,
            family::SEMIBOLD,
            family::SERIF_ITALIC,
            family::SERIF_SEMIBOLD,
            family::ICON_FILL,
            family::ICON,
        ] {
            assert!(f.families.contains_key(&FontFamily::Name(name.into())));
        }
    }
}

//! Destination screens. **Extension contract for screen authors** — you
//! only ever edit your own file (`search.rs`, `browse.rs`, `study.rs`,
//! `more.rs`); the shell (layout, navigation, 3D view, sheets, theme) is
//! never touched.
//!
//! # Signature
//!
//! Every module exposes exactly
//!
//! ```ignore
//! pub fn ui(ui: &mut egui::Ui, app: &mut crate::state::AppState)
//! ```
//!
//! called once per frame while the destination is current. The shell
//! passes a `Ui` whose `max_rect` is the whole content area of the host
//! container (inner margin already applied, see [`Host`]). The shell does
//! **not** add a scroll area: wrap scrolling content in
//! `egui::ScrollArea::vertical().auto_shrink([false, false])` yourself
//! (keep a fixed header such as a search field above it if you like).
//!
//! # Hosting per size class
//!
//! | size class | host | width (points) |
//! |---|---|---|
//! | Compact (< 600) | bottom sheet raised to 92 % (the model peeks above) | window width − 32 |
//! | Phone landscape | floating side sheet on the right | 320 − 32 |
//! | Medium (600–839) | right side panel (replaces the structure card) | 360 − 32 |
//! | Expanded (≥ 840) | left pane; the structure card stays in the right pane | 280 − 32 |
//!
//! Read it with [`host`]`(ui.ctx())` if your layout depends on it. Content
//! must reflow from 248 points wide up to ~600, and survive a text scale
//! of 200 % (wrap, never truncate anatomical terms).
//!
//! # What a screen may use
//!
//! * **State** (read freely): `app.content` (`Arc<Content>`: structures,
//!   muscle cards, joints/movements, glossary, credits), `app.search`
//!   (`Arc<SearchIndex>`), `app.settings`, `app.favorites` /
//!   `app.favorite_ids()` / `app.is_favorite(id)`, `app.selection`,
//!   `app.movement`, `app.vis` (visibility, `system_on`, `peel`),
//!   `app.names(&structure)` (primary/secondary name per language
//!   setting), `app.find_structure(text)`, `app.time`.
//! * **Shell UI state** you may read and write directly: `app.ui.search_query`,
//!   `app.ui.browse_tab`, `app.ui.study_tab`, `app.ui.more_tab` (the
//!   screenshot script sets these too).
//! * **Your own state**: `app.slots.get::<MyState>()` (any `Default + Send`
//!   type, created on first use) or, for the quiz, `app.quiz`
//!   (`Option<Box<dyn Any + Send>>`). Do not add fields to `AppState`.
//! * **Mutations**: only through [`crate::actions::Action`] —
//!   `app.apply(Action::…)` now, or `app.queue(Action::…)` while you hold a
//!   borrow of `app` (applied right after the frame). Typical ones:
//!   `OpenStructure(id)` (select, frame, show the card, go to Esplora),
//!   `ShowMovement { joint, movement }`, `ToggleFavorite(id)`,
//!   `Navigate(screen)`, `SetTheme`, `SetTextScale`, `SetReduceMotion`,
//!   `SetLeftHanded`, `SetNameLang`, `SetLod`, `SetPickGhosts`,
//!   `SetSystem`, `Toast(text)`.
//! * **Components**: [`crate::widgets`] (`screen_title`, `segmented`,
//!   `structure_row`, `list_row`, `section_header`, `card`, `chip`,
//!   `system_chip`, `role_chip`, `switch_row`, `action_button`,
//!   `icon_button`, `empty_state`, `body_text`, `caption`, `latin_label`,
//!   `wrap_row`, `dot`).
//! * **Tokens**: `let t = crate::theme::tokens(ui.ctx());` — `t.pal.*`
//!   colours, `t.font(TextSize, Weight)`, `t.latin_font(size)`,
//!   `t.title_font(size)`, `t.system_color(system)`, `t.role_color(role)`,
//!   `t.target()`; constants in `theme::space`, `theme::radius`,
//!   `theme::motion`; icons from `egui_phosphor::regular`, always drawn
//!   with `t.icon_font(px)` (or `t.icon_fill_font(px)` for
//!   `egui_phosphor::fill`) — never mixed into a body-text string, because
//!   Inter has glyphs in the Private Use Area that shadow some icons.
//! * Text is Italian with correct accents; never hard-code colours.

pub mod browse;
pub mod explore;
pub mod more;
pub mod search;
pub mod study;

use crate::state::{AppState, Screen};

/// The container a screen is shown in.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum HostKind {
    /// Compact: bottom sheet.
    #[default]
    Sheet,
    /// Phone landscape: floating side sheet.
    SideSheet,
    /// Medium: docked right panel.
    SidePanel,
    /// Expanded: docked left pane.
    LeftPane,
    /// Expanded: right detail pane (structure card only).
    DetailPane,
}

/// Host information for the current frame.
#[derive(Debug, Clone, Copy, PartialEq, Default)]
pub struct Host {
    pub kind: HostKind,
    /// Width available to the screen content (points).
    pub width: f32,
}

const HOST_ID: &str = "atlante-screen-host";

/// Host of the screen being drawn.
pub fn host(ctx: &egui::Context) -> Host {
    ctx.data(|d| d.get_temp::<Host>(egui::Id::unique(HOST_ID)))
        .unwrap_or_default()
}

pub(crate) fn set_host(ctx: &egui::Context, h: Host) {
    ctx.data_mut(|d| d.insert_temp(egui::Id::unique(HOST_ID), h));
}

/// Draws `screen` into `ui` (called by the shell).
pub(crate) fn show(screen: Screen, ui: &mut egui::Ui, app: &mut AppState) {
    match screen {
        Screen::Explore => explore::ui(ui, app),
        Screen::Search => search::ui(ui, app),
        Screen::Browse => browse::ui(ui, app),
        Screen::Study => study::ui(ui, app),
        Screen::More => more::ui(ui, app),
    }
}

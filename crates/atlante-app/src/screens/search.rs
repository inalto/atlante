//! Cerca — search over structures, joints and movements.
//!
//! * Search field (autofocus on open, clear button) with results as you
//!   type, grouped under **Strutture**, **Movimenti** and **Articolazioni**.
//! * Filter chips by system (structures only).
//! * Empty query: recent searches (session memory) and starting points.
//! * Keyboard: arrows move the highlighted row, Enter opens it, Esc clears.
//! * A joint row expands in place to list its movements.
//!
//! The screen keeps its own state in `app.slots` ([`SearchState`]); all
//! effects on the app go through `Action`s.

use crate::actions::Action;
use crate::i18n::{t, tf, Lang};
use crate::screens::{host, HostKind};
use crate::state::{AppState, Screen};
use crate::theme::{self, radius, space, TextSize, Tokens, Weight};
use crate::widgets::{self, ButtonKind};
use atlante_core::search::{normalize, MatchField};
use atlante_core::{SearchTarget, Side, StructureId, System};
use egui::{
    pos2, vec2, Align2, Color32, CornerRadius, Id, Key, Margin, Modifiers, Rect, RichText, Sense,
    Stroke, StrokeKind,
};
use egui_phosphor::regular as icon;

/// Most hits shown per group (the index returns best first).
const MAX_STRUCTURES: usize = 100;
const MAX_MOVEMENTS: usize = 40;
const MAX_JOINTS: usize = 20;
const MAX_RECENT: usize = 8;
/// A screen not drawn for this long counts as freshly opened (autofocus).
const REOPEN_GAP: f64 = 0.3;

/// Search terms offered as starting points when the query is empty.
const STARTERS: [&str; 6] = [
    "bicipite brachiale",
    "deltoide",
    "femore",
    "grande gluteo",
    "cuore",
    "flessione gomito",
];

// ---------------------------------------------------------------- state

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Kind {
    Structure(StructureId),
    Joint(usize),
    Movement { joint: usize, movement: usize },
}

/// One precomputed result row.
#[derive(Debug, Clone)]
struct Row {
    kind: Kind,
    system: Option<System>,
    title: String,
    sub: String,
    /// `sub` is a Latin name (serif italic).
    sub_latin: bool,
    meta: String,
    /// Child row of an expanded joint.
    indent: bool,
}

#[derive(Debug, Clone, Default)]
struct Group {
    title: &'static str,
    rows: Vec<Row>,
    /// Hits beyond the cap.
    more: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
struct CacheKey {
    query: String,
    filter: Option<System>,
    expanded: Option<usize>,
    lang: Lang,
}

#[derive(Default)]
struct SearchState {
    /// Structures only the other body has for a query (see [`other_body_hint`]).
    other: Option<(String, usize)>,
    last_time: f64,
    filter: Option<System>,
    recent: Vec<String>,
    highlight: usize,
    kb_used: bool,
    scroll_to_highlight: bool,
    expanded_joint: Option<usize>,
    key: Option<CacheKey>,
    groups: Vec<Group>,
    starters: Option<Vec<Row>>,
}

impl SearchState {
    fn total(&self) -> usize {
        self.groups.iter().map(|g| g.rows.len()).sum()
    }

    fn nth(&self, mut n: usize) -> Option<&Row> {
        for g in &self.groups {
            if n < g.rows.len() {
                return g.rows.get(n);
            }
            n -= g.rows.len();
        }
        None
    }

    fn remember(&mut self, query: &str) {
        let q = query.trim();
        if q.is_empty() {
            return;
        }
        self.recent.retain(|r| !r.eq_ignore_ascii_case(q));
        self.recent.insert(0, q.to_owned());
        self.recent.truncate(MAX_RECENT);
    }
}

// ----------------------------------------------------------- row building

fn capitalize(s: &str) -> String {
    let mut c = s.chars();
    match c.next() {
        Some(f) => f.to_uppercase().collect::<String>() + c.as_str(),
        None => String::new(),
    }
}

fn structure_row(
    app: &AppState,
    id: StructureId,
    field: Option<(MatchField, &str)>,
) -> Option<Row> {
    let c = &app.content;
    let s = c.structure(id)?;
    let (title, sub) = app.plain_names(s);
    let mut parts: Vec<String> = vec![t(s.system.name_it()).to_owned()];
    if let Some(r) = s.region.as_deref().filter(|r| !r.is_empty()) {
        parts.push(t(&capitalize(r)).to_owned());
    }
    let siblings = c.structures_by_key(&s.key);
    let has_l = siblings.iter().any(|x| x.side == Side::Left);
    let has_r = siblings.iter().any(|x| x.side == Side::Right);
    if has_l && has_r {
        parts.push(t("Destra e sinistra").into());
    } else if s.side != Side::None {
        parts.push(capitalize(t(s.side.label_it())));
    }
    if let Some((f, label)) = field {
        let explains = match f {
            MatchField::NameEn | MatchField::Group => true,
            MatchField::NameIt => app.settings.lang == Lang::En,
            _ => false,
        };
        if explains && !label.is_empty() {
            parts.push(tf("«{}»", &[&label]));
        }
    }
    Some(Row {
        kind: Kind::Structure(id),
        system: Some(s.system),
        title,
        sub,
        sub_latin: true,
        meta: widgets::meta_join(&parts),
        indent: false,
    })
}

fn movement_row(app: &AppState, joint: usize, movement: usize, indent: bool) -> Option<Row> {
    let j = app.content.joints.get(joint)?;
    let m = j.movements.get(movement)?;
    let mut meta = Vec::new();
    if !m.plane_it.is_empty() {
        meta.push(tf("Piano {}", &[&m.plane_it.to_lowercase()]));
    }
    if !m.rom_it.is_empty() {
        meta.push(m.rom_it.clone());
    }
    Some(Row {
        kind: Kind::Movement { joint, movement },
        system: None,
        title: m.name_it.clone(),
        sub: if indent {
            String::new()
        } else {
            j.name_it.clone()
        },
        sub_latin: false,
        meta: widgets::meta_join(&meta),
        indent,
    })
}

fn joint_row(app: &AppState, joint: usize) -> Option<Row> {
    let j = app.content.joints.get(joint)?;
    let n = j.movements.len();
    let mut meta = Vec::new();
    if !j.type_it.is_empty() {
        meta.push(capitalize(&j.type_it));
    }
    meta.push(match n {
        0 => t("Nessun movimento").to_owned(),
        1 => t("1 movimento").to_owned(),
        n => tf("{} movimenti", &[&n]),
    });
    Some(Row {
        kind: Kind::Joint(joint),
        system: None,
        title: j.name_it.clone(),
        sub: String::new(),
        sub_latin: false,
        meta: widgets::meta_join(&meta),
        indent: false,
    })
}

fn build_groups(app: &AppState, st: &SearchState, query: &str) -> Vec<Group> {
    let q = query.trim();
    let mut structures = Group {
        title: "Strutture",
        ..Group::default()
    };
    let mut movements = Group {
        title: "Movimenti",
        ..Group::default()
    };
    let mut joints = Group {
        title: "Articolazioni",
        ..Group::default()
    };

    if q.is_empty() {
        // Filter only: every structure of the system, alphabetical.
        if let Some(sys) = st.filter {
            let mut seen = std::collections::HashSet::new();
            let mut list: Vec<(String, StructureId)> = app
                .content
                .structures
                .iter()
                .filter(|s| s.system == sys)
                .filter(|s| seen.insert(s.key.to_ascii_lowercase()))
                .map(|s| (normalize(&app.plain_names(s).0), s.id))
                .collect();
            list.sort();
            let total = list.len();
            structures.more = total.saturating_sub(MAX_STRUCTURES);
            for (_, id) in list.into_iter().take(MAX_STRUCTURES) {
                structures.rows.extend(structure_row(app, id, None));
            }
        }
        return [structures]
            .into_iter()
            .filter(|g| !g.rows.is_empty())
            .collect();
    }

    let hits = app.search.search(q, 600);
    let qn = atlante_core::search::normalize(q);
    let (mut n_s, mut n_m, mut n_j) = (0usize, 0usize, 0usize);
    for h in &hits {
        match h.target {
            SearchTarget::Structure(id) => {
                if let Some(f) = st.filter {
                    if app.content.structure(id).is_none_or(|s| s.system != f) {
                        continue;
                    }
                }
                n_s += 1;
                if structures.rows.len() < MAX_STRUCTURES {
                    // The English / group label only explains a hit the visible
                    // names do not already explain.
                    let shown = app.content.structure(id).is_some_and(|s| {
                        let (a, b) = app.plain_names(s);
                        normalize(&a).contains(&qn) || normalize(&b).contains(&qn)
                    });
                    let field = (!shown).then_some((h.field, h.label.as_str()));
                    structures.rows.extend(structure_row(app, id, field));
                }
            }
            SearchTarget::Movement { joint, movement } if st.filter.is_none() => {
                n_m += 1;
                if movements.rows.len() < MAX_MOVEMENTS {
                    movements
                        .rows
                        .extend(movement_row(app, joint, movement, false));
                }
            }
            SearchTarget::Joint(j) if st.filter.is_none() => {
                n_j += 1;
                if joints.rows.len() < MAX_JOINTS {
                    joints.rows.extend(joint_row(app, j));
                    if st.expanded_joint == Some(j) {
                        let count = app.content.joints.get(j).map_or(0, |x| x.movements.len());
                        for m in 0..count {
                            joints.rows.extend(movement_row(app, j, m, true));
                        }
                    }
                }
            }
            _ => {}
        }
    }
    structures.more = n_s.saturating_sub(MAX_STRUCTURES);
    movements.more = n_m.saturating_sub(MAX_MOVEMENTS);
    joints.more = n_j.saturating_sub(MAX_JOINTS);
    [structures, movements, joints]
        .into_iter()
        .filter(|g| !g.rows.is_empty())
        .collect()
}

/// Starting points: the best hit of each [`STARTERS`] term.
fn build_starters(app: &AppState) -> Vec<Row> {
    let mut out = Vec::new();
    for term in STARTERS {
        let Some(h) = app
            .search
            .search(t(term), 6)
            .into_iter()
            .find(|h| !matches!(h.target, SearchTarget::Joint(_)))
        else {
            continue;
        };
        let row = match h.target {
            SearchTarget::Structure(id) => structure_row(app, id, None),
            SearchTarget::Movement { joint, movement } => movement_row(app, joint, movement, false),
            SearchTarget::Joint(j) => joint_row(app, j),
        };
        out.extend(row);
    }
    out
}

// ------------------------------------------------------------- painting

fn result_row(ui: &mut egui::Ui, tk: &Tokens, row: &Row, highlighted: bool) -> egui::Response {
    let w = ui.available_width();
    let indent = if row.indent { space::XL } else { 0.0 };
    let lead = 28.0;
    let trail = 24.0;
    let text_w = (w - space::M * 2.0 - lead - trail - indent).max(40.0);
    let p = ui.painter().clone();
    let title = p.layout(
        row.title.clone(),
        tk.font(TextSize::Body, Weight::Medium),
        tk.pal.text,
        text_w,
    );
    let sub = (!row.sub.is_empty()).then(|| {
        p.layout(
            row.sub.clone(),
            if row.sub_latin {
                tk.latin_font(TextSize::Body)
            } else {
                tk.font(TextSize::Caption, Weight::Regular)
            },
            tk.pal.text2,
            text_w,
        )
    });
    let meta = (!row.meta.is_empty()).then(|| {
        p.layout(
            row.meta.clone(),
            tk.font(TextSize::Caption, Weight::Regular),
            tk.pal.text3,
            text_w,
        )
    });
    let mut text_h = title.size().y;
    for g in [&sub, &meta].into_iter().flatten() {
        text_h += g.size().y + 2.0;
    }
    let h = (text_h + space::S * 2.0 + 4.0).max(widgets::target(ui).max(44.0));
    let (rect, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    let bg = if resp.is_pointer_button_down_on() {
        tk.pal.bg3
    } else if highlighted {
        tk.pal.selection_soft()
    } else if resp.hovered() {
        tk.pal.bg2
    } else {
        Color32::TRANSPARENT
    };
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), bg);
    if highlighted {
        p.rect_filled(
            Rect::from_min_size(
                rect.left_top() + vec2(0.0, 8.0),
                vec2(3.0, rect.height() - 16.0),
            ),
            CornerRadius::same(2),
            tk.pal.selection,
        );
    }
    if resp.has_focus() {
        p.rect_stroke(
            rect,
            CornerRadius::same(radius::CONTROL),
            Stroke::new(2.0, tk.pal.accent),
            StrokeKind::Inside,
        );
    }
    let x = rect.left() + space::M + indent;
    let cy = rect.top() + space::S + 2.0 + title.size().y / 2.0;
    match (row.system, row.kind) {
        (Some(s), _) => {
            p.circle_filled(pos2(x + 6.0, cy), 6.0, tk.system_color(s));
        }
        (None, Kind::Joint(_)) => {
            p.text(
                pos2(x + 8.0, cy),
                Align2::CENTER_CENTER,
                icon::BONE,
                tk.icon_font(18.0),
                tk.pal.text2,
            );
        }
        (None, _) => {
            p.text(
                pos2(x + 8.0, cy),
                Align2::CENTER_CENTER,
                icon::BARBELL,
                tk.icon_font(18.0),
                tk.pal.text2,
            );
        }
    }
    let tx = x + lead;
    let mut y = rect.top() + space::S + 2.0;
    let th = title.size().y;
    p.galley(pos2(tx, y), title, tk.pal.text);
    y += th + 2.0;
    for g in [sub, meta].into_iter().flatten() {
        let gh = g.size().y;
        p.galley(pos2(tx, y), g, tk.pal.text2);
        y += gh + 2.0;
    }
    let trailing = match row.kind {
        Kind::Joint(_) => icon::CARET_DOWN,
        _ => icon::CARET_RIGHT,
    };
    p.text(
        pos2(rect.right() - space::M - 6.0, cy),
        Align2::CENTER_CENTER,
        trailing,
        tk.icon_font(16.0),
        tk.pal.text3,
    );
    resp.on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn query_row(ui: &mut egui::Ui, tk: &Tokens, text: &str) -> egui::Response {
    let w = ui.available_width();
    let text_w = (w - space::M * 2.0 - 28.0 - 24.0).max(40.0);
    let p = ui.painter().clone();
    let g = p.layout(
        text.to_owned(),
        tk.font(TextSize::Body, Weight::Regular),
        tk.pal.text,
        text_w,
    );
    let h = (g.size().y + space::S * 2.0 + 4.0).max(widgets::target(ui).max(44.0));
    let (rect, resp) = ui.allocate_exact_size(vec2(w, h), Sense::click());
    let bg = if resp.is_pointer_button_down_on() {
        tk.pal.bg3
    } else if resp.hovered() {
        tk.pal.bg2
    } else {
        Color32::TRANSPARENT
    };
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), bg);
    if resp.has_focus() {
        p.rect_stroke(
            rect,
            CornerRadius::same(radius::CONTROL),
            Stroke::new(2.0, tk.pal.accent),
            StrokeKind::Inside,
        );
    }
    p.text(
        pos2(rect.left() + space::M + 8.0, rect.center().y),
        Align2::CENTER_CENTER,
        icon::CLOCK_COUNTER_CLOCKWISE,
        tk.icon_font(18.0),
        tk.pal.text2,
    );
    let gh = g.size().y;
    p.galley(
        pos2(rect.left() + space::M + 28.0, rect.center().y - gh / 2.0),
        g,
        tk.pal.text,
    );
    p.text(
        pos2(rect.right() - space::M - 6.0, rect.center().y),
        Align2::CENTER_CENTER,
        icon::ARROW_UP_LEFT,
        tk.icon_font(16.0),
        tk.pal.text3,
    );
    resp.on_hover_text(t("Usa questa ricerca"))
        .on_hover_cursor(egui::CursorIcon::PointingHand)
}

fn group_header(ui: &mut egui::Ui, tk: &Tokens, title: &str, count: usize) {
    ui.add_space(space::S);
    ui.label(
        RichText::new(format!("{title} · {count}"))
            .font(tk.font(TextSize::Caption, Weight::SemiBold))
            .color(tk.pal.text3),
    );
    ui.add_space(space::XS);
}

/// The search field. Returns whether it has keyboard focus.
fn search_field(
    ui: &mut egui::Ui,
    tk: &Tokens,
    app: &mut AppState,
    id: Id,
    autofocus: bool,
) -> bool {
    let focused = ui.memory(|m| m.has_focus(id));
    let stroke = if focused {
        Stroke::new(2.0, tk.pal.accent)
    } else {
        Stroke::new(1.0, tk.pal.border)
    };
    let frame = egui::Frame::new()
        .fill(tk.pal.bg2)
        .stroke(stroke)
        .corner_radius(CornerRadius::same(radius::CONTROL))
        .inner_margin(Margin::symmetric(space::M as i8, 0));
    let min_h = widgets::target(ui).max(44.0);
    frame.show(ui, |ui| {
        ui.set_width(ui.available_width());
        ui.horizontal(|ui| {
            ui.set_min_height(min_h);
            ui.spacing_mut().item_spacing.x = space::S;
            ui.label(
                RichText::new(icon::MAGNIFYING_GLASS)
                    .font(tk.icon_font(20.0))
                    .color(tk.pal.text2),
            );
            let clear_w = if app.ui.search_query.is_empty() {
                0.0
            } else {
                widgets::target(ui)
            };
            let edit_w = (ui.available_width() - clear_w - space::S).max(60.0);
            let resp = ui.add(
                egui::TextEdit::singleline(&mut app.ui.search_query)
                    .id(id)
                    .hint_text(t("Cerca muscoli, ossa, movimenti…"))
                    .font(tk.font(
                        if host(ui.ctx()).width < 340.0 {
                            TextSize::Body
                        } else {
                            TextSize::BodyLarge
                        },
                        Weight::Regular,
                    ))
                    .text_color(tk.pal.text)
                    .frame(egui::Frame::new())
                    .desired_width(edit_w)
                    .align(Align2::LEFT_CENTER)
                    .min_size(vec2(0.0, min_h - 4.0))
                    .margin(Margin::symmetric(0, 2)),
            );
            if autofocus {
                resp.request_focus();
            }
            if !app.ui.search_query.is_empty()
                && widgets::icon_button(
                    ui,
                    icon::X,
                    t("Cancella ricerca"),
                    ButtonKind::Ghost,
                    false,
                )
                .clicked()
            {
                app.ui.search_query.clear();
                resp.request_focus();
            }
        });
    });
    focused
}

// ------------------------------------------------------------------- ui

pub fn ui(ui: &mut egui::Ui, app: &mut AppState) {
    // Own state is taken out of the slot map so `app` stays usable.
    let mut st = std::mem::take(app.slots.get::<SearchState>());
    run(ui, app, &mut st);
    *app.slots.get::<SearchState>() = st;
}

fn run(ui: &mut egui::Ui, app: &mut AppState, st: &mut SearchState) {
    let tk = theme::tokens(ui.ctx());
    let field_id = Id::unique("atlante-search-field");
    let host_kind = host(ui.ctx()).kind;
    let opening = app.time - st.last_time > REOPEN_GAP;
    st.last_time = app.time;

    widgets::screen_title(ui, t("Cerca"));

    // Results are rebuilt only when their inputs change.
    let key = CacheKey {
        query: app.ui.search_query.trim().to_owned(),
        filter: st.filter,
        expanded: st.expanded_joint,
        lang: app.settings.lang,
    };
    if st.key.as_ref() != Some(&key) {
        let query_changed = st
            .key
            .as_ref()
            .is_none_or(|k| k.query != key.query || k.filter != key.filter);
        st.groups = build_groups(app, st, &key.query);
        st.key = Some(key);
        if query_changed {
            st.highlight = 0;
            st.expanded_joint = None;
            st.scroll_to_highlight = true;
        }
    }
    if st.starters.is_none() {
        st.starters = Some(build_starters(app));
    }

    // Keyboard, consumed before the text field sees it.
    let focused = ui.memory(|m| m.has_focus(field_id));
    let total = st.total();
    let mut activate: Option<Row> = None;
    if focused {
        let (down, up, enter, esc) = ui.input_mut(|i| {
            (
                i.consume_key(Modifiers::NONE, Key::ArrowDown),
                i.consume_key(Modifiers::NONE, Key::ArrowUp),
                i.consume_key(Modifiers::NONE, Key::Enter),
                !app.ui.search_query.is_empty() && i.consume_key(Modifiers::NONE, Key::Escape),
            )
        });
        if down && total > 0 {
            st.highlight = (st.highlight + 1).min(total - 1);
            st.kb_used = true;
            st.scroll_to_highlight = true;
        }
        if up && total > 0 {
            st.highlight = st.highlight.saturating_sub(1);
            st.kb_used = true;
            st.scroll_to_highlight = true;
        }
        if enter {
            activate = st.nth(st.highlight.min(total.saturating_sub(1))).cloned();
        }
        if esc {
            app.ui.search_query.clear();
        }
    }

    search_field(ui, &tk, app, field_id, opening);

    // System filter chips.
    ui.add_space(space::S);
    let mut chips = |ui: &mut egui::Ui| {
        if widgets::chip(ui, t("Tutto"), None, None, st.filter.is_none()).clicked() {
            st.filter = None;
        }
        for sys in System::ALL {
            let on = st.filter == Some(sys);
            if widgets::chip(ui, t(sys.name_it()), Some(tk.system_color(sys)), None, on).clicked() {
                st.filter = if on { None } else { Some(sys) };
            }
        }
    };
    if host(ui.ctx()).width < 520.0 {
        // Narrow hosts: one scrollable row instead of a tall wrapped block.
        egui::ScrollArea::horizontal()
            .id_salt("search-chips")
            .auto_shrink([false, true])
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = space::S;
                    chips(ui);
                });
            });
    } else {
        widgets::wrap_row(ui, chips);
    }
    ui.add_space(space::XS);

    // Results.
    let query = app.ui.search_query.trim().to_owned();
    let mut chosen: Option<Row> = None;
    let mut reuse: Option<String> = None;
    let show_highlight = focused && !query.is_empty() && (st.kb_used || !tk.touch);
    let highlight = st.highlight;
    let scroll_hl = std::mem::take(&mut st.scroll_to_highlight) && focused;

    egui::ScrollArea::vertical()
        .id_salt("search-results")
        .auto_shrink([false, false])
        .scroll_bar_visibility(egui::scroll_area::ScrollBarVisibility::VisibleWhenNeeded)
        .show(ui, |ui| {
            ui.spacing_mut().item_spacing.y = 2.0;
            if query.is_empty() && st.filter.is_none() {
                empty_query_view(ui, &tk, st, &mut chosen, &mut reuse);
            } else if st.groups.is_empty() {
                no_results(ui, st, &query);
                other_body_hint(ui, app, st, &query);
            } else {
                let mut idx = 0usize;
                for g in &st.groups {
                    group_header(ui, &tk, t(g.title), g.rows.len() + g.more);
                    for row in &g.rows {
                        let hl = show_highlight && idx == highlight;
                        let resp = result_row(ui, &tk, row, hl);
                        if hl && scroll_hl {
                            resp.scroll_to_me(None);
                        }
                        if resp.clicked() {
                            st.highlight = idx;
                            chosen = Some(row.clone());
                        }
                        idx += 1;
                    }
                    if g.more > 0 {
                        ui.add_space(space::XS);
                        let more = if g.more == 1 {
                            t("Un altro risultato: scrivi di più per restringere la ricerca.")
                                .to_owned()
                        } else {
                            tf(
                                "Altri {} risultati: scrivi di più per restringere la ricerca.",
                                &[&g.more],
                            )
                        };
                        widgets::caption(ui, &more);
                    }
                }
                other_body_hint(ui, app, st, &query);
                ui.add_space(space::L);
            }
        });

    if let Some(q) = reuse {
        app.ui.search_query = q;
        st.highlight = 0;
    }
    if let Some(row) = chosen.or(activate) {
        open_row(app, st, &row, host_kind);
    }
}

/// Structures the search would find in the other body only: how many, and a
/// button that shows it.
fn other_body_hint(ui: &mut egui::Ui, app: &mut AppState, st: &mut SearchState, query: &str) {
    if query.is_empty() || !app.all.has_bodies() {
        return;
    }
    if st.other.as_ref().is_none_or(|(q, _)| q != query) {
        let hits = app.other_search().search(query, 600);
        let only_there = |h: &&atlante_core::SearchHit| matches!(h.target, SearchTarget::Structure(id) if app.content.structure(id).is_none());
        st.other = Some((query.to_owned(), hits.iter().filter(only_there).count()));
    }
    let n = st.other.as_ref().map_or(0, |o| o.1);
    if n == 0 {
        return;
    }
    let other = app.settings.body.other();
    ui.add_space(space::M);
    let body = t(other.name_it()).to_lowercase();
    let more = if n == 1 {
        tf("Un altro risultato nel corpo {}.", &[&body])
    } else {
        tf("Altri {} risultati nel corpo {}.", &[&n, &body])
    };
    widgets::caption(ui, &more);
    ui.add_space(space::S);
    let label = tf("Passa al corpo {}", &[&body]);
    if widgets::action_button(ui, "", &label, widgets::ButtonKind::Tonal, None).clicked() {
        app.queue(crate::actions::Action::SetBody(other));
    }
}

fn no_results(ui: &mut egui::Ui, st: &mut SearchState, query: &str) {
    if query.is_empty() {
        // Filter alone always lists something; keep a defensive state.
        widgets::empty_state(
            ui,
            icon::MAGNIFYING_GLASS_MINUS,
            t("Nessuna struttura"),
            t("Prova con un altro sistema."),
        );
        return;
    }
    widgets::empty_state(
        ui,
        icon::MAGNIFYING_GLASS_MINUS,
        &tf("Nessun risultato per «{}».", &[&query]),
        t("Prova con il nome latino."),
    );
    if st.filter.is_some() {
        ui.vertical_centered(|ui| {
            if widgets::action_button(ui, icon::X, t("Togli il filtro"), ButtonKind::Tonal, None)
                .clicked()
            {
                st.filter = None;
            }
        });
    }
}

fn empty_query_view(
    ui: &mut egui::Ui,
    tk: &Tokens,
    st: &mut SearchState,
    chosen: &mut Option<Row>,
    reuse: &mut Option<String>,
) {
    if !st.recent.is_empty() {
        ui.add_space(space::S);
        ui.horizontal(|ui| {
            ui.label(
                RichText::new(t("Ricerche recenti"))
                    .font(tk.font(TextSize::Caption, Weight::SemiBold))
                    .color(tk.pal.text3),
            );
            ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                if widgets::action_button(ui, icon::TRASH, t("Cancella"), ButtonKind::Ghost, None)
                    .clicked()
                {
                    st.recent.clear();
                }
            });
        });
        for r in st.recent.clone() {
            if query_row(ui, tk, &r).clicked() {
                *reuse = Some(r);
            }
        }
    }
    widgets::section_header(ui, t("Per cominciare"));
    ui.add_space(space::XS);
    if let Some(rows) = &st.starters {
        for row in rows {
            if result_row(ui, tk, row, false).clicked() {
                *chosen = Some(row.clone());
            }
        }
    }
    ui.add_space(space::L);
    widgets::caption(ui, t("Scrivi il nome italiano, latino o inglese di una struttura, di un movimento o di un’articolazione."));
    ui.add_space(space::L);
}

/// Acts on a chosen result.
fn open_row(app: &mut AppState, st: &mut SearchState, row: &Row, kind: HostKind) {
    match row.kind {
        Kind::Structure(id) => {
            let q = app.ui.search_query.clone();
            st.remember(&q);
            app.apply(Action::OpenStructure(id));
            // Wide layouts keep the results in the left pane while the card
            // opens on the right: come straight back to Cerca.
            if kind == HostKind::LeftPane {
                app.queue(Action::Navigate(Screen::Search));
            }
        }
        Kind::Movement { joint, movement } => {
            let ids = app.content.joints.get(joint).and_then(|j| {
                j.movements
                    .get(movement)
                    .map(|m| (j.id.clone(), m.id.clone()))
            });
            if let Some((joint, movement)) = ids {
                let q = app.ui.search_query.clone();
                st.remember(&q);
                app.apply(Action::ShowMovement { joint, movement });
                if kind == HostKind::LeftPane {
                    app.queue(Action::Navigate(Screen::Search));
                }
            }
        }
        Kind::Joint(j) => {
            st.expanded_joint = if st.expanded_joint == Some(j) {
                None
            } else {
                Some(j)
            };
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::i18n;

    /// Every starting point finds its structure or movement in both languages.
    #[test]
    fn starters_find_something_in_both_languages() {
        let path =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../assets/atlante.pack");
        let Some(mut c) = atlante_core::Pack::read_file(&path)
            .ok()
            .and_then(|p| p.content().ok())
        else {
            return; // no pack built
        };
        let wanted = [
            "biceps brachii",
            "deltoid",
            "femur",
            "gluteus maximus",
            "heart",
            "elbow_flexion",
        ];
        for lang in Lang::ALL {
            i18n::set(lang);
            if lang == Lang::En {
                // The names of the movement, also in a pack without English.
                for (it, en) in [
                    ("Flessione", "Flexion"),
                    (
                        "Gomito (articolazioni omero-ulnare e omero-radiale)",
                        "Elbow (humero-ulnar and humeroradial joints)",
                    ),
                ] {
                    c.english.entry(it.into()).or_insert_with(|| en.into());
                }
                c = c.in_english();
            }
            let index = atlante_core::SearchIndex::build(&c);
            for (term, want) in STARTERS.into_iter().zip(wanted) {
                let hits = index.search(t(term), 6);
                let hit = hits
                    .iter()
                    .find(|h| !matches!(h.target, SearchTarget::Joint(_)))
                    .unwrap_or_else(|| panic!("{}: no hit", t(term)));
                let found = match hit.target {
                    SearchTarget::Structure(id) => c.structure(id).unwrap().key.to_lowercase(),
                    SearchTarget::Movement { joint, movement } => {
                        c.joints[joint].movements[movement].id.clone()
                    }
                    SearchTarget::Joint(_) => unreachable!(),
                };
                assert!(found.starts_with(want), "{}: {found}", t(term));
            }
        }
        i18n::set(Lang::It);
    }
}

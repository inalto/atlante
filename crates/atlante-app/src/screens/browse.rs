//! Sfoglia — Sistemi | Regioni | Movimenti.
//!
//! * **Sistemi**: one row per system (colour, count, visibility, «Solo»),
//!   expanding into a virtualised tree built from `Structure::parent`, plus
//!   the peel-layer control («Strati»).
//! * **Regioni**: the eight body regions as cards; a region page lists its
//!   structures grouped by system and isolates + frames them on request.
//! * **Movimenti**: joints → movements → Agonisti / Sinergisti /
//!   Antagonisti, with «Mostra nel 3D» (`Action::ShowMovement`).
//!
//! All the screen's own state lives in `app.slots` ([`BrowseState`]). Clicks
//! are collected as [`Intent`]s while drawing and applied after the lists,
//! so the rows never change under the virtual list being drawn.
//!
//! For headless screenshots the environment variable `ATLANTE_SFOGLIA`
//! opens a page when the screen is first shown:
//! `sistemi:Muscoli,Ossa>biceps brachii` (open systems, then open the nodes
//! with that key), `regioni:Arto superiore`, `movimenti:shoulder` or
//! `movimenti:shoulder/shoulder_flexion`.

use super::{host, Host, HostKind};
use crate::actions::Action;
use crate::i18n::{t, tf, Lang};
use crate::state::{
    default_system_on, is_veiling, AppState, BrowseTab, Screen, SheetDetent, VisOverride,
};
use crate::theme::{self, radius, space, TextSize, Weight};
use crate::widgets::{self, ButtonKind};
use atlante_core::search::normalize;
use atlante_core::{normalize_key, Content, Role, Side, Structure, StructureId, System};
use atlante_render::Visibility;
use egui::{
    pos2, vec2, Align2, Color32, CornerRadius, Id, Rect, Response, RichText, Sense, Stroke,
    StrokeKind, Ui, UiBuilder, Vec2,
};
use egui_phosphor::regular as icon;
use std::collections::{HashMap, HashSet};
use std::hash::Hash;
use std::sync::Arc;

/// The eight body regions, in head-to-toe order (`Structure::region`).
pub const REGIONS: [&str; 8] = [
    "Testa",
    "Collo",
    "Torace",
    "Addome",
    "Dorso",
    "Pelvi",
    "Arto superiore",
    "Arto inferiore",
];

const ROLES: [Role; 3] = [Role::Agonist, Role::Synergist, Role::Antagonist];

// ------------------------------------------------------------------ state

/// Pages reachable inside the screen (for back navigation).
#[derive(Debug, Clone, PartialEq)]
enum Page {
    RegionRoot,
    Region(usize),
    MovementRoot,
    Joint(String),
}

/// Something the user asked for while the screen was drawn.
#[derive(Debug, Clone, PartialEq)]
enum Intent {
    ToggleSystemOpen(System),
    ToggleNode(StructureId),
    SystemVisible(System, bool),
    Solo(System),
    SetVisible(Vec<StructureId>, bool),
    /// Select + focus (stay in Sfoglia).
    Focus(StructureId),
    Layer(u8),
    Go(Page),
    OpenMovement(String, String),
    ShowRegion(usize),
    ShowMovement(String, String),
    ExitMovement,
}

/// Rows of the Sistemi list.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
enum SysRow {
    Layers,
    System(System),
    Node(StructureId, u8),
}

/// Rows of a region page.
#[derive(Debug, Clone, PartialEq, Eq, Hash)]
enum RegRow {
    Header(usize),
    System(System),
    Item(StructureId),
}

/// Measured row heights of a virtual list.
struct VList<K> {
    heights: HashMap<K, f32>,
    width: f32,
    scale: f32,
}

impl<K> Default for VList<K> {
    fn default() -> Self {
        Self {
            heights: HashMap::new(),
            width: 0.0,
            scale: 0.0,
        }
    }
}

/// Lookups derived from the content, rebuilt when the pack or the name
/// language changes.
struct Index {
    content_ptr: usize,
    lang: Lang,
    /// Children of every structure, sorted by displayed name.
    children: HashMap<StructureId, Vec<StructureId>>,
    /// Tree roots per system (indexed like `System::ALL`).
    roots: Vec<Vec<StructureId>>,
    sys_count: [usize; 9],
    /// Per region: structures grouped by system (non-empty groups only).
    regions: Vec<Vec<(System, Vec<StructureId>)>>,
    region_count: [usize; 8],
}

#[derive(Default)]
struct BrowseState {
    init: bool,
    open_systems: HashSet<System>,
    open_nodes: HashSet<StructureId>,
    /// Keys whose nodes are opened once the index exists (screenshot hook).
    pending_open: Vec<String>,
    region: Option<usize>,
    joint: Option<String>,
    movement: Option<String>,
    index: Option<Index>,
    sys_list: VList<SysRow>,
    reg_list: VList<RegRow>,
    /// Primary selection last seen (the tree reveals new selections).
    last_selection: Option<StructureId>,
    /// Tree row to bring into view, with the frames left to try (row
    /// heights converge while rows get measured).
    scroll_to: Option<(StructureId, u8)>,
}

impl BrowseState {
    /// Opens the system and the ancestors of `id` in the Sistemi tree and
    /// asks the list to scroll to it.
    fn reveal(&mut self, c: &Content, id: StructureId) {
        let Some(s) = c.structure(id) else {
            return;
        };
        self.open_systems.insert(s.system);
        for a in c.self_and_ancestors(id).skip(1) {
            if a.system == s.system {
                self.open_nodes.insert(a.id);
            }
        }
        self.scroll_to = Some((id, 12));
    }

    fn apply_env(&mut self, app: &mut AppState) {
        let Ok(v) = std::env::var("ATLANTE_SFOGLIA") else {
            return;
        };
        let (tab, rest) = v.split_once(':').unwrap_or((v.as_str(), ""));
        match tab.trim().to_lowercase().as_str() {
            "sistemi" => {
                app.ui.browse_tab = BrowseTab::Sistemi;
                let (systems, keys) = rest.split_once('>').unwrap_or((rest, ""));
                for name in systems.split(',') {
                    if let Some(s) = System::ALL
                        .iter()
                        .find(|s| s.name_it().eq_ignore_ascii_case(name.trim()))
                    {
                        self.open_systems.insert(*s);
                    }
                }
                self.pending_open = keys
                    .split(',')
                    .map(|k| k.trim().to_lowercase())
                    .filter(|k| !k.is_empty())
                    .collect();
            }
            "regioni" => {
                app.ui.browse_tab = BrowseTab::Regioni;
                self.region = REGIONS
                    .iter()
                    .position(|r| r.eq_ignore_ascii_case(rest.trim()));
            }
            "movimenti" => {
                app.ui.browse_tab = BrowseTab::Movimenti;
                let mut p = rest.splitn(2, '/');
                self.joint = p
                    .next()
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(String::from);
                self.movement = p
                    .next()
                    .map(str::trim)
                    .filter(|s| !s.is_empty())
                    .map(String::from);
            }
            _ => {}
        }
    }

    fn ensure_index(&mut self, app: &AppState) {
        let ptr = Arc::as_ptr(&app.content) as usize;
        let lang = app.settings.lang;
        if self
            .index
            .as_ref()
            .is_some_and(|i| i.content_ptr == ptr && i.lang == lang)
        {
            return;
        }
        self.index = Some(Index::build(app));
        self.sys_list = VList::default();
        self.reg_list = VList::default();
        if !self.pending_open.is_empty() {
            let keys = std::mem::take(&mut self.pending_open);
            for s in &app.content.structures {
                if keys.iter().any(|k| s.key.eq_ignore_ascii_case(k)) {
                    self.open_nodes.insert(s.id);
                }
            }
        }
    }

    fn go(&mut self, p: Page) {
        match p {
            Page::RegionRoot => self.region = None,
            Page::Region(i) => self.region = Some(i),
            Page::MovementRoot => {
                self.joint = None;
                self.movement = None;
            }
            Page::Joint(j) => {
                self.joint = Some(j);
                self.movement = None;
            }
        }
    }
}

fn sys_i(s: System) -> usize {
    System::ALL.iter().position(|&x| x == s).unwrap_or(0)
}

impl Index {
    fn build(app: &AppState) -> Index {
        let c = &app.content;
        let sort_key: HashMap<StructureId, String> = c
            .structures
            .iter()
            .map(|s| (s.id, normalize(&app.names(s).0)))
            .collect();
        let by_name = |v: &mut Vec<StructureId>| {
            v.sort_by(|a, b| sort_key.get(a).cmp(&sort_key.get(b)).then(a.cmp(b)));
        };
        let mut children: HashMap<StructureId, Vec<StructureId>> = HashMap::new();
        let mut roots: Vec<Vec<StructureId>> = vec![Vec::new(); System::ALL.len()];
        let mut sys_count = [0usize; 9];
        for s in &c.structures {
            sys_count[sys_i(s.system)] += 1;
            let parent = s.parent.and_then(|p| c.structure(p));
            match parent {
                Some(p) => {
                    children.entry(p.id).or_default().push(s.id);
                    if p.system != s.system {
                        roots[sys_i(s.system)].push(s.id);
                    }
                }
                None => roots[sys_i(s.system)].push(s.id),
            }
        }
        for v in children.values_mut() {
            by_name(v);
        }
        for v in &mut roots {
            by_name(v);
        }
        let mut regions = Vec::with_capacity(REGIONS.len());
        let mut region_count = [0usize; 8];
        for (ri, r) in REGIONS.iter().enumerate() {
            let mut groups = Vec::new();
            for sys in System::ALL {
                let mut ids: Vec<StructureId> = c
                    .structures
                    .iter()
                    .filter(|s| {
                        s.system == sys
                            && s.region
                                .as_deref()
                                .is_some_and(|x| x.eq_ignore_ascii_case(r))
                    })
                    .map(|s| s.id)
                    .collect();
                if ids.is_empty() {
                    continue;
                }
                by_name(&mut ids);
                region_count[ri] += ids.len();
                groups.push((sys, ids));
            }
            regions.push(groups);
        }
        Index {
            content_ptr: Arc::as_ptr(&app.content) as usize,
            lang: app.settings.lang,
            children,
            roots,
            sys_count,
            regions,
            region_count,
        }
    }

    fn children(&self, id: StructureId) -> &[StructureId] {
        self.children.get(&id).map_or(&[], |v| v.as_slice())
    }

    /// `id` and its descendants that have geometry.
    fn mesh_targets(&self, c: &Content, id: StructureId) -> Vec<StructureId> {
        let mut out = Vec::new();
        let mut stack = vec![id];
        let mut seen = HashSet::new();
        while let Some(cur) = stack.pop() {
            if !seen.insert(cur) || seen.len() > 8192 {
                continue;
            }
            if c.structure(cur).is_some_and(|s| s.mesh.is_some()) {
                out.push(cur);
            }
            stack.extend_from_slice(self.children(cur));
        }
        out
    }
}

// ------------------------------------------------------------------ entry

pub fn ui(ui: &mut Ui, app: &mut AppState) {
    let mut st = std::mem::take(app.slots.get::<BrowseState>());
    if !st.init {
        st.init = true;
        st.apply_env(app);
    }
    st.ensure_index(app);
    let sel = app.primary_selection();
    if sel != st.last_selection {
        st.last_selection = sel;
        if let Some(id) = sel {
            st.reveal(&app.content.clone(), id);
        }
    }
    let h = host(ui.ctx());

    widgets::screen_title(ui, t("Sfoglia"));
    let tabs = [BrowseTab::Sistemi, BrowseTab::Regioni, BrowseTab::Movimenti];
    let mut i = tabs
        .iter()
        .position(|t| *t == app.ui.browse_tab)
        .unwrap_or(0);
    if widgets::segmented(ui, &mut i, &[t("Sistemi"), t("Regioni"), t("Movimenti")]) {
        app.ui.browse_tab = tabs[i];
    }
    ui.add_space(space::S);

    let mut intents = Vec::new();
    match app.ui.browse_tab {
        BrowseTab::Sistemi => systems_tab(ui, app, &mut st, &mut intents),
        BrowseTab::Regioni => match st.region {
            Some(r) => region_page(ui, app, &mut st, r, &mut intents),
            None => regions_root(ui, &st, &mut intents),
        },
        BrowseTab::Movimenti => movements_tab(ui, app, &st, &mut intents),
    }
    apply_intents(app, &mut st, intents, h);
    *app.slots.get::<BrowseState>() = st;
}

// ------------------------------------------------------------- helpers

fn is_compact(ui: &Ui) -> bool {
    matches!(host(ui.ctx()).kind, HostKind::Sheet | HostKind::SideSheet)
}

/// Minimum interaction size: 48 on compact hosts (phones), otherwise the
/// size for the current input type.
fn target(ui: &Ui) -> f32 {
    if is_compact(ui) {
        theme::target::TOUCH
    } else {
        theme::tokens(ui.ctx()).target()
    }
}

fn plural(n: usize, one: &str, many: &str) -> String {
    if n == 1 {
        format!("1 {one}")
    } else {
        format!("{n} {many}")
    }
}

/// Name of a structure without the side, per the name-language setting:
/// `(primary, secondary)`.
fn role_title(r: Role) -> &'static str {
    match r {
        Role::Agonist => "Agonisti",
        Role::Synergist => "Sinergisti",
        Role::Antagonist => "Antagonisti",
    }
}

fn role_empty(r: Role) -> &'static str {
    match r {
        Role::Agonist => "Nessun agonista indicato.",
        Role::Synergist => "Nessun sinergista indicato.",
        Role::Antagonist => "Nessun antagonista indicato.",
    }
}

/// Structure for a curated key (exact, then normalised), on `side`.
fn resolve<'a>(c: &'a Content, key: &str, side: Side) -> Option<&'a Structure> {
    c.structure_by_key_side(key, side)
        .or_else(|| c.structure_by_key_side(&normalize_key(key), side))
}

/// Side used to resolve muscles and bones of movements.
fn working_side(app: &AppState) -> Side {
    if let Some(m) = &app.movement {
        return m.side;
    }
    app.primary_selection()
        .and_then(|id| app.content.structure(id))
        .map(|s| s.side)
        .filter(|s| *s != Side::None)
        .unwrap_or(Side::Left)
}

/// First clause of a joint type («Enartrosi (sinoviale sferoidea)» →
/// «Enartrosi»); the full text is on the joint page.
fn short_type(t: &str) -> &str {
    let end = t.find([';', '(', ',']).unwrap_or(t.len());
    t[..end].trim()
}

fn capitalize(s: &str) -> String {
    let mut c = s.chars();
    match c.next() {
        Some(f) => f.to_uppercase().collect::<String>() + c.as_str(),
        None => String::new(),
    }
}

fn focus_ring(ui: &Ui, rect: Rect, r: u8) {
    let tk = theme::tokens(ui.ctx());
    ui.painter().rect_stroke(
        rect,
        CornerRadius::same(r),
        Stroke::new(2.0, tk.pal.accent),
        StrokeKind::Inside,
    );
}

/// Square icon button painted inside `rect` (the hit area).
fn icon_btn(
    ui: &mut Ui,
    rect: Rect,
    id: Id,
    glyph: &str,
    tip: &str,
    color: Color32,
    active: bool,
) -> Response {
    let tk = theme::tokens(ui.ctx());
    let resp = ui.interact(rect, id, Sense::click());
    let vis = Rect::from_center_size(
        rect.center(),
        Vec2::splat(rect.width().min(rect.height()).min(40.0)),
    );
    let bg = if active {
        tk.pal.accent_soft()
    } else if resp.is_pointer_button_down_on() || resp.hovered() {
        tk.pal.bg3
    } else {
        Color32::TRANSPARENT
    };
    let p = ui.painter();
    p.rect_filled(vis, CornerRadius::same(radius::CONTROL), bg);
    p.text(
        vis.center(),
        Align2::CENTER_CENTER,
        glyph,
        tk.icon_font(20.0),
        color,
    );
    if resp.has_focus() {
        focus_ring(ui, vis, radius::CONTROL);
    }
    resp.on_hover_text(tip)
        .on_hover_cursor(egui::CursorIcon::PointingHand)
}

/// Leading mark of a row.
#[derive(Clone, Copy)]
enum Lead<'a> {
    None,
    Dot(Color32),
    Icon(&'a str, Color32),
    FillIcon(&'a str, Color32),
}

struct RowSpec<'a> {
    id: Id,
    lead: Lead<'a>,
    title: &'a str,
    title_color: Option<Color32>,
    title_weight: Weight,
    /// Latin name, on its own line under the title.
    latin: Option<&'a str>,
    sub: Option<&'a str>,
    trailing: Option<&'a str>,
    selected: bool,
    indent: f32,
    /// Space left of the lead mark kept for an expander (painted by caller).
    left_reserve: f32,
    /// Space on the right kept for buttons (painted by caller).
    right_reserve: f32,
    interactive: bool,
}

impl<'a> RowSpec<'a> {
    fn new(id: Id, title: &'a str) -> Self {
        Self {
            id,
            lead: Lead::None,
            title,
            title_color: None,
            title_weight: Weight::Medium,
            latin: None,
            sub: None,
            trailing: None,
            selected: false,
            indent: 0.0,
            left_reserve: 0.0,
            right_reserve: 0.0,
            interactive: true,
        }
    }
}

/// Full-width list row: wraps its text, at least one target high.
/// Returns the response, the row rectangle and the y of the first text
/// line's centre (to align marks painted by the caller).
fn row(ui: &mut Ui, s: RowSpec<'_>) -> (Response, Rect, f32) {
    let tk = theme::tokens(ui.ctx());
    let tgt = target(ui);
    let w = ui.available_width();
    let lead_w = match s.lead {
        Lead::None => 0.0,
        Lead::Dot(_) => 20.0,
        Lead::Icon(..) | Lead::FillIcon(..) => 28.0,
    };
    let x_lead = s.indent
        + if s.left_reserve > 0.0 {
            s.left_reserve
        } else {
            space::M
        };
    let trail_w = if s.trailing.is_some() { 28.0 } else { 0.0 };
    let text_w = (w - x_lead - lead_w - trail_w - s.right_reserve - space::S).max(48.0);
    let p = ui.painter().clone();
    let title_color = s.title_color.unwrap_or(tk.pal.text);
    let title = p.layout(
        s.title.to_owned(),
        tk.font(TextSize::Body, s.title_weight),
        title_color,
        text_w,
    );
    let small = |text: &str, font| p.layout(text.to_owned(), font, tk.pal.text2, text_w);
    let latin = s.latin.map(|x| small(x, tk.latin_font(TextSize::Body)));
    let sub = s
        .sub
        .map(|x| small(x, tk.font(TextSize::Caption, Weight::Regular)));
    let under = [latin, sub];
    let text_h = title.size().y
        + under
            .iter()
            .flatten()
            .map(|g| g.size().y + 2.0)
            .sum::<f32>();
    let h = (text_h + space::S * 2.0).max(tgt);
    let (rect, _) = ui.allocate_exact_size(vec2(w, h), Sense::hover());
    let sense = if s.interactive {
        Sense::click()
    } else {
        Sense::hover()
    };
    let resp = ui.interact(rect, s.id, sense);
    let bg = if s.selected {
        tk.pal.selection_soft()
    } else if s.interactive && resp.is_pointer_button_down_on() {
        tk.pal.bg3
    } else if s.interactive && resp.hovered() {
        tk.pal.bg2
    } else {
        Color32::TRANSPARENT
    };
    p.rect_filled(rect, CornerRadius::same(radius::CONTROL), bg);
    if s.selected {
        p.rect_filled(
            Rect::from_min_size(
                rect.left_top() + vec2(0.0, 8.0),
                vec2(3.0, rect.height() - 16.0),
            ),
            CornerRadius::same(2),
            tk.pal.selection,
        );
    }
    let x = rect.left() + x_lead;
    let y0 = rect.center().y - text_h / 2.0;
    // Lead marks align with the first text line.
    let first_h = title
        .rows
        .first()
        .map_or(title.size().y, |r| r.rect().height());
    let lead_y = y0 + first_h / 2.0;
    match s.lead {
        Lead::None => {}
        Lead::Dot(c) => {
            p.circle_filled(pos2(x + 6.0, lead_y), 6.0, c);
        }
        Lead::Icon(g, c) => {
            widgets::paint_icon(&p, x + 10.0, lead_y, g, tk.icon_font(20.0), c);
        }
        Lead::FillIcon(g, c) => {
            widgets::paint_icon(&p, x + 10.0, lead_y, g, tk.icon_fill_font(18.0), c);
        }
    }
    let tx = x + lead_w;
    let mut y = y0 + title.size().y + 2.0;
    p.galley(pos2(tx, y0), title, title_color);
    for g in under.into_iter().flatten() {
        let gh = g.size().y;
        p.galley(pos2(tx, y), g, tk.pal.text2);
        y += gh + 2.0;
    }
    if let Some(tr) = s.trailing {
        p.text(
            pos2(
                rect.right() - s.right_reserve - space::M - 6.0,
                rect.center().y,
            ),
            Align2::CENTER_CENTER,
            tr,
            tk.icon_font(16.0),
            tk.pal.text3,
        );
    }
    if s.interactive && resp.has_focus() {
        focus_ring(ui, rect, radius::CONTROL);
    }
    let resp = if s.interactive {
        resp.on_hover_cursor(egui::CursorIcon::PointingHand)
    } else {
        resp
    };
    (resp, rect, lead_y)
}

/// Variable-height virtual list: only rows intersecting the viewport are
/// laid out; their measured heights are cached (estimates for the rest).
fn virtual_list<K: Hash + Eq + Clone + std::fmt::Debug>(
    ui: &mut Ui,
    salt: impl Hash + std::fmt::Debug,
    cache: &mut VList<K>,
    rows: &[K],
    estimate: impl Fn(&K) -> f32,
    scroll_to: Option<usize>,
    mut draw: impl FnMut(&mut Ui, &K),
) {
    let scale = theme::tokens(ui.ctx()).text_scale;
    egui::ScrollArea::vertical()
        .id_salt(salt)
        .auto_shrink([false, false])
        .show_viewport(ui, |ui, vp| {
            let w = ui.available_width();
            if (cache.width - w).abs() > 0.5 || cache.scale != scale {
                cache.heights.clear();
                cache.width = w;
                cache.scale = scale;
            }
            let hs: Vec<f32> = rows
                .iter()
                .map(|k| cache.heights.get(k).copied().unwrap_or_else(|| estimate(k)))
                .collect();
            let total: f32 = hs.iter().sum();
            let origin = ui.max_rect().min;
            ui.set_min_size(vec2(w, total));
            if let Some(i) = scroll_to.filter(|&i| i < rows.len()) {
                let y: f32 = hs[..i].iter().sum();
                if y < vp.min.y || y + hs[i] > vp.max.y {
                    let r = Rect::from_min_size(origin + vec2(0.0, y), vec2(w, hs[i]));
                    ui.scroll_to_rect(r, Some(egui::Align::Center));
                }
            }
            let mut y = 0.0;
            let mut changed = false;
            for (k, &h) in rows.iter().zip(&hs) {
                if y > vp.max.y {
                    break;
                }
                if y + h >= vp.min.y {
                    let r = Rect::from_min_size(origin + vec2(0.0, y), vec2(w, h.max(1.0)));
                    let mut child = ui.new_child(
                        UiBuilder::new()
                            .id_salt(k)
                            .max_rect(r)
                            .layout(egui::Layout::top_down(egui::Align::Min)),
                    );
                    draw(&mut child, k);
                    let m = child.min_rect().height();
                    if (m - h).abs() > 0.5 {
                        cache.heights.insert(k.clone(), m);
                        changed = true;
                    }
                }
                y += h;
            }
            if changed {
                ui.ctx().request_repaint();
            }
        });
}

/// Back navigation: a back row on compact hosts, a breadcrumb otherwise.
/// `crumbs` are the ancestors of the current page (root first).
fn nav_header(ui: &mut Ui, crumbs: &[(String, Page)], intents: &mut Vec<Intent>) {
    let tk = theme::tokens(ui.ctx());
    let Some((label, page)) = crumbs.last() else {
        return;
    };
    if is_compact(ui) {
        let mut spec = RowSpec::new(Id::unique(("browse-back", label)), label);
        spec.lead = Lead::Icon(icon::ARROW_LEFT, tk.pal.accent);
        spec.title_color = Some(tk.pal.accent);
        spec.left_reserve = space::XS;
        let (r, _, _) = row(ui, spec);
        if r.on_hover_text(t("Indietro")).clicked() {
            intents.push(Intent::Go(page.clone()));
        }
        return;
    }
    let tgt = target(ui);
    let full_w = ui.available_width();
    widgets::wrap_row(ui, |ui| {
        ui.spacing_mut().item_spacing = vec2(space::XS, 0.0);
        for (i, (label, page)) in crumbs.iter().enumerate() {
            if i > 0 {
                let (r, _) = ui.allocate_exact_size(vec2(14.0, tgt), Sense::hover());
                ui.painter().text(
                    r.center(),
                    Align2::CENTER_CENTER,
                    icon::CARET_RIGHT,
                    tk.icon_font(12.0),
                    tk.pal.text3,
                );
            }
            let g = ui.painter().layout(
                label.clone(),
                tk.font(TextSize::Body, Weight::Medium),
                tk.pal.accent,
                full_w - 8.0,
            );
            let size = vec2(g.size().x + 8.0, (g.size().y + 8.0).max(tgt));
            let (rect, _) = ui.allocate_exact_size(size, Sense::hover());
            let resp = ui.interact(rect, Id::unique(("browse-crumb", i, label)), Sense::click());
            if resp.hovered() {
                ui.painter()
                    .rect_filled(rect, CornerRadius::same(radius::CHIP), tk.pal.bg2);
            }
            let gs = g.size();
            ui.painter()
                .galley(rect.center() - gs / 2.0, g, tk.pal.accent);
            if resp.has_focus() {
                focus_ring(ui, rect, radius::CHIP);
            }
            if resp
                .on_hover_text(t("Torna qui"))
                .on_hover_cursor(egui::CursorIcon::PointingHand)
                .clicked()
            {
                intents.push(Intent::Go(page.clone()));
            }
        }
        // Trailing separator (the current page, titled below, follows),
        // only when it fits on the line of the last crumb.
        if ui.available_size_before_wrap().x >= 14.0 {
            let (r, _) = ui.allocate_exact_size(vec2(14.0, tgt), Sense::hover());
            ui.painter().text(
                r.center(),
                Align2::CENTER_CENTER,
                icon::CARET_RIGHT,
                tk.icon_font(12.0),
                tk.pal.text3,
            );
        }
    });
}

/// Page title in the serif title face.
fn page_title(ui: &mut Ui, text: &str) {
    let tk = theme::tokens(ui.ctx());
    ui.add(
        egui::Label::new(
            RichText::new(text)
                .font(tk.title_font(TextSize::Headline))
                .color(tk.pal.text),
        )
        .wrap(),
    );
}

/// Compact legend of the kinesiological roles (icon + colour + text).
/// Each item is one allocation so the row wraps on narrow panes.
fn role_legend(ui: &mut Ui) {
    let tk = theme::tokens(ui.ctx());
    widgets::wrap_row(ui, |ui| {
        ui.spacing_mut().item_spacing = vec2(space::M, space::XS);
        for r in ROLES {
            let g = ui.painter().layout_no_wrap(
                t(role_title(r)).to_owned(),
                tk.font(TextSize::Caption, Weight::Medium),
                tk.pal.text2,
            );
            let size = vec2(16.0 + space::XS + g.size().x, g.size().y.max(18.0));
            let (rect, _) = ui.allocate_exact_size(size, Sense::hover());
            let p = ui.painter();
            p.text(
                pos2(rect.left() + 8.0, rect.center().y),
                Align2::CENTER_CENTER,
                theme::role_icon(r),
                tk.icon_fill_font(14.0),
                tk.role_color(r),
            );
            let gy = rect.center().y - g.size().y / 2.0;
            p.galley(pos2(rect.left() + 16.0 + space::XS, gy), g, tk.pal.text2);
        }
    });
}

/// Buttons laid out in one row when they fit, stacked otherwise.
/// Returns the index of the clicked button.
fn button_row(ui: &mut Ui, items: &[(&str, &str, ButtonKind)]) -> Option<usize> {
    let avail = ui.available_width();
    let n = items.len().max(1);
    let side_by_side = n > 1 && avail >= 180.0 * n as f32;
    let mut clicked = None;
    if side_by_side {
        let w = ((avail - space::S * (n as f32 - 1.0)) / n as f32).floor();
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = space::S;
            for (i, (ic, label, kind)) in items.iter().enumerate() {
                if widgets::action_button(ui, ic, label, *kind, Some(w)).clicked() {
                    clicked = Some(i);
                }
            }
        });
    } else {
        for (i, (ic, label, kind)) in items.iter().enumerate() {
            if widgets::action_button(ui, ic, label, *kind, Some(avail)).clicked() {
                clicked = Some(i);
            }
        }
    }
    clicked
}

// ------------------------------------------------------------- Sistemi

fn systems_tab(ui: &mut Ui, app: &AppState, st: &mut BrowseState, intents: &mut Vec<Intent>) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    let mut rows = vec![SysRow::Layers];
    for s in System::ALL {
        if idx.sys_count[sys_i(s)] == 0 {
            continue;
        }
        rows.push(SysRow::System(s));
        if st.open_systems.contains(&s) {
            // Depth-first walk over the opened nodes.
            let mut stack: Vec<(StructureId, u8)> = idx.roots[sys_i(s)]
                .iter()
                .rev()
                .map(|&id| (id, 0))
                .collect();
            while let Some((id, d)) = stack.pop() {
                rows.push(SysRow::Node(id, d));
                if st.open_nodes.contains(&id) && rows.len() < 20_000 {
                    let kids = idx.children(id);
                    for &k in kids.iter().rev() {
                        if app.content.structure(k).is_some_and(|c| c.system == s) {
                            stack.push((k, d.saturating_add(1)));
                        }
                    }
                }
            }
        }
    }
    let tgt = target(ui);
    let scroll_to = st.scroll_to.and_then(|(id, _)| {
        rows.iter()
            .position(|r| matches!(r, SysRow::Node(x, _) if *x == id))
    });
    st.scroll_to = match st.scroll_to {
        Some((id, n)) if n > 1 => Some((id, n - 1)),
        _ => None,
    };
    let mut list = std::mem::take(&mut st.sys_list);
    let st_ref: &BrowseState = st;
    virtual_list(
        ui,
        "browse-sistemi",
        &mut list,
        &rows,
        |r| match r {
            SysRow::Layers => 160.0,
            SysRow::System(_) => tgt.max(52.0),
            SysRow::Node(..) => tgt.max(56.0),
        },
        scroll_to,
        |ui, r| match r {
            SysRow::Layers => layers_card(ui, app, intents),
            SysRow::System(s) => system_row(ui, app, st_ref, *s, intents),
            SysRow::Node(id, d) => {
                if let Some(s) = app.content.structure(*id) {
                    node_row(ui, app, st_ref, s, Some(*d), intents);
                }
            }
        },
    );
    st.sys_list = list;
}

fn layers_card(ui: &mut Ui, app: &AppState, intents: &mut Vec<Intent>) {
    let tk = theme::tokens(ui.ctx());
    let tgt = target(ui);
    let peel = app.vis.peel();
    let max = app.vis.max_layer();
    widgets::card(ui, |ui| {
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = space::S;
            ui.label(
                RichText::new(icon::STACK)
                    .font(tk.icon_font(20.0))
                    .color(tk.pal.accent),
            );
            ui.add(
                egui::Label::new(
                    RichText::new(t("Strati"))
                        .font(tk.font(TextSize::BodyLarge, Weight::SemiBold))
                        .color(tk.pal.text),
                )
                .wrap(),
            );
        });
        let state = if max == 0 {
            t("Strati non disponibili").to_owned()
        } else if peel == 0 {
            t("Tutti gli strati sono visibili").to_owned()
        } else if peel >= max {
            t("Restano solo ossa e legamenti").to_owned()
        } else if peel == 1 {
            tf("Tolto 1 strato di muscoli su {}", &[&max])
        } else {
            tf("Tolti {} strati di muscoli su {}", &[&peel, &max])
        };
        widgets::caption(ui, &state);
        ui.add_space(space::XS);
        let w = ui.available_width();
        let end_font = tk.font(TextSize::Caption, Weight::Medium);
        let label_w = |t: &str| {
            ui.painter()
                .layout_no_wrap(t.to_owned(), end_font.clone(), tk.pal.text2)
                .size()
                .x
        };
        let two_lines = label_w(t("superficiale")) + label_w(t("profondo")) + space::M > w;
        let (rect, _) = ui.allocate_exact_size(vec2(w, tgt), Sense::hover());
        let minus = Rect::from_min_size(rect.min, Vec2::splat(tgt));
        let plus = Rect::from_min_size(pos2(rect.right() - tgt, rect.top()), Vec2::splat(tgt));
        let on = |b: bool| if b { tk.pal.text } else { tk.pal.text3 };
        if icon_btn(
            ui,
            minus,
            Id::unique("browse-layer-minus"),
            icon::MINUS,
            t("Rimetti uno strato"),
            on(peel > 0),
            false,
        )
        .clicked()
            && peel > 0
        {
            intents.push(Intent::Layer(peel - 1));
        }
        if icon_btn(
            ui,
            plus,
            Id::unique("browse-layer-plus"),
            icon::PLUS,
            t("Togli uno strato"),
            on(peel < max),
            false,
        )
        .clicked()
            && peel < max
        {
            intents.push(Intent::Layer(peel + 1));
        }
        // Track: superficial (left) → deep (right); click to jump.
        let track = Rect::from_min_max(
            pos2(minus.right() + space::M, rect.top()),
            pos2(plus.left() - space::M, rect.bottom()),
        );
        if track.width() > 20.0 && max > 0 {
            let resp = ui.interact(track, Id::unique("browse-layer-track"), Sense::click());
            let bar = Rect::from_center_size(track.center(), vec2(track.width(), 6.0));
            let p = ui.painter();
            p.rect_filled(bar, CornerRadius::same(3), tk.pal.bg3);
            let frac = peel as f32 / max as f32;
            p.rect_filled(
                Rect::from_min_size(bar.min, vec2(bar.width() * frac, bar.height())),
                CornerRadius::same(3),
                tk.pal.accent,
            );
            for i in 0..=max {
                let x = bar.left() + bar.width() * i as f32 / max as f32;
                let c = if i <= peel {
                    tk.pal.accent
                } else {
                    tk.pal.border
                };
                p.circle_filled(
                    pos2(x, bar.center().y),
                    if i == peel { 7.0 } else { 3.5 },
                    c,
                );
            }
            if resp.has_focus() {
                focus_ring(ui, track, radius::CONTROL);
                // Arrow keys move one layer while the track has focus.
                let (l, r) = ui.input(|i| {
                    (
                        i.key_pressed(egui::Key::ArrowLeft),
                        i.key_pressed(egui::Key::ArrowRight),
                    )
                });
                if l && peel > 0 {
                    intents.push(Intent::Layer(peel - 1));
                } else if r && peel < max {
                    intents.push(Intent::Layer(peel + 1));
                }
            }
            // End labels under the track.
            let font = tk.font(TextSize::Caption, Weight::Medium);
            let a = p.layout_no_wrap(t("superficiale").to_owned(), font.clone(), tk.pal.text2);
            let b = p.layout_no_wrap(t("profondo").to_owned(), font, tk.pal.text2);
            let ly = rect.bottom() + 2.0;
            // At large text sizes the second label drops below the first.
            let by = if two_lines { ly + a.size().y } else { ly };
            let (aw, bw) = (a.size().x, b.size().x);
            p.galley(
                pos2(rect.left().max(bar.left() - aw / 2.0), ly),
                a,
                tk.pal.text2,
            );
            p.galley(
                pos2(rect.right().min(bar.right() + bw / 2.0) - bw, by),
                b,
                tk.pal.text2,
            );
            let resp = resp
                .on_hover_text(t("Profondità degli strati: tocca per scegliere"))
                .on_hover_cursor(egui::CursorIcon::PointingHand);
            if resp.clicked() {
                if let Some(pt) = resp.interact_pointer_pos() {
                    let f = ((pt.x - bar.left()) / bar.width()).clamp(0.0, 1.0);
                    let n = (f * max as f32).round() as u8;
                    if n != peel {
                        intents.push(Intent::Layer(n));
                    }
                }
            }
        }
        // Room for the end labels painted under the track.
        let lines = if two_lines { 2.0 } else { 1.0 };
        ui.add_space(TextSize::Caption.line_height() * tk.text_scale * lines);
    });
    ui.add_space(space::M);
    widgets::section_header(ui, t("Sistemi"));
    ui.add_space(space::XS);
}

fn system_row(ui: &mut Ui, app: &AppState, st: &BrowseState, s: System, intents: &mut Vec<Intent>) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    let tgt = target(ui);
    let on = app.vis.system_on(s);
    let solo = on && System::ALL.iter().all(|&x| x == s || !app.vis.system_on(x));
    let open = st.open_systems.contains(&s);
    let count = plural(idx.sys_count[sys_i(s)], t("struttura"), t("strutture"));
    // «Solo» pill.
    let pill_g = ui.painter().layout_no_wrap(
        t("Solo").to_owned(),
        tk.font(TextSize::Caption, Weight::SemiBold),
        if solo { tk.pal.on_accent } else { tk.pal.text },
    );
    let pill_w = pill_g.size().x + space::L * 1.5;
    let reserve = tgt + space::XS + pill_w;
    // When the name or the count would not fit beside the controls (narrow
    // pane, large text), the controls move to a second line.
    let p = ui.painter().clone();
    let name_w = p
        .layout_no_wrap(
            t(s.name_it()).to_owned(),
            tk.font(TextSize::Body, Weight::SemiBold),
            tk.pal.text,
        )
        .size()
        .x;
    let count_g = p.layout_no_wrap(
        count.clone(),
        tk.font(TextSize::Caption, Weight::Regular),
        tk.pal.text2,
    );
    let w = ui.available_width();
    let stacked = name_w.max(count_g.size().x) > w - 32.0 - 20.0 - reserve - space::S;
    let mut spec = RowSpec::new(Id::unique(("browse-sys", s)), t(s.name_it()));
    spec.lead = Lead::Dot(tk.system_color(s));
    spec.title_weight = Weight::SemiBold;
    spec.title_color = Some(if on { tk.pal.text } else { tk.pal.text2 });
    spec.sub = Some(count.as_str());
    spec.left_reserve = 32.0;
    spec.right_reserve = if stacked { 0.0 } else { reserve };
    let (resp, rect, line_y) = row(ui, spec);
    let ctrl = if stacked {
        ui.allocate_exact_size(vec2(w, tgt), Sense::hover()).0
    } else {
        rect
    };
    ui.painter().text(
        pos2(rect.left() + 18.0, line_y),
        Align2::CENTER_CENTER,
        if open {
            icon::CARET_DOWN
        } else {
            icon::CARET_RIGHT
        },
        tk.icon_font(16.0),
        tk.pal.text2,
    );
    if resp
        .on_hover_text(if open {
            t("Chiudi l'elenco")
        } else {
            t("Apri l'elenco")
        })
        .clicked()
    {
        intents.push(Intent::ToggleSystemOpen(s));
    }
    // Eye.
    let eye = Rect::from_min_size(
        pos2(ctrl.right() - tgt, ctrl.center().y - tgt / 2.0),
        Vec2::splat(tgt),
    );
    let (g, tip, c) = if on {
        (icon::EYE, t("Nascondi il sistema nel 3D"), tk.pal.text)
    } else {
        (icon::EYE_SLASH, t("Mostra il sistema nel 3D"), tk.pal.text3)
    };
    if icon_btn(ui, eye, Id::unique(("browse-sys-eye", s)), g, tip, c, false).clicked() {
        intents.push(Intent::SystemVisible(s, !on));
    }
    // Solo.
    let pill_hit = Rect::from_min_size(
        pos2(eye.left() - space::XS - pill_w, ctrl.center().y - tgt / 2.0),
        vec2(pill_w, tgt),
    );
    let pr = ui.interact(pill_hit, Id::unique(("browse-sys-solo", s)), Sense::click());
    let pill = Rect::from_center_size(pill_hit.center(), vec2(pill_w, 28.0));
    let bg = if solo {
        tk.pal.accent
    } else if pr.hovered() || pr.is_pointer_button_down_on() {
        tk.pal.bg3
    } else {
        tk.pal.bg2
    };
    let p = ui.painter();
    p.rect_filled(pill, CornerRadius::same(radius::PILL), bg);
    if !solo {
        p.rect_stroke(
            pill,
            CornerRadius::same(radius::PILL),
            Stroke::new(1.0, tk.pal.divider),
            StrokeKind::Inside,
        );
    }
    let gs = pill_g.size();
    p.galley(pill.center() - gs / 2.0, pill_g, tk.pal.text);
    if pr.has_focus() {
        focus_ring(ui, pill, radius::PILL);
    }
    if pr
        .on_hover_text(if solo {
            t("Mostra di nuovo gli altri sistemi")
        } else {
            t("Mostra solo questo sistema")
        })
        .on_hover_cursor(egui::CursorIcon::PointingHand)
        .clicked()
    {
        intents.push(Intent::Solo(s));
    }
}

/// A structure row with eye toggle; `depth` = Some for tree rows (with an
/// expander), None for flat lists.
fn node_row(
    ui: &mut Ui,
    app: &AppState,
    st: &BrowseState,
    s: &Structure,
    depth: Option<u8>,
    intents: &mut Vec<Intent>,
) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    let tgt = target(ui);
    let kids = idx
        .children(s.id)
        .iter()
        .filter(|&&k| {
            app.content
                .structure(k)
                .is_some_and(|c| c.system == s.system)
        })
        .count();
    let targets = idx.mesh_targets(&app.content, s.id);
    let visible = targets
        .iter()
        .any(|&t| app.vis.effective(t) != Visibility::Hidden);
    let (primary, latin) = app.names(s);
    let sub = if kids > 0 {
        Some(plural(kids, t("parte"), t("parti")))
    } else if targets.is_empty() {
        Some(t("Senza modello 3D").to_owned())
    } else {
        None
    };
    let open = st.open_nodes.contains(&s.id);
    let mut spec = RowSpec::new(Id::unique(("browse-node", s.id)), &primary);
    spec.lead = Lead::Dot(tk.system_color(s.system));
    spec.title_color = Some(if visible || targets.is_empty() {
        tk.pal.text
    } else {
        tk.pal.text3
    });
    spec.latin = (!latin.is_empty()).then_some(latin.as_str());
    spec.sub = sub.as_deref();
    spec.selected = app.selection.contains(&s.id);
    spec.right_reserve = tgt;
    if let Some(d) = depth {
        spec.indent = 8.0 + 14.0 * d.min(5) as f32;
        spec.left_reserve = 24.0;
    }
    let (resp, rect, line_y) = row(ui, spec);
    if resp.on_hover_text(t("Seleziona e inquadra")).clicked() {
        intents.push(Intent::Focus(s.id));
    }
    if let (Some(d), true) = (depth, kids > 0) {
        let x0 = rect.left() + 8.0 + 14.0 * d.min(5) as f32;
        let hit = Rect::from_min_max(
            pos2(x0 - 4.0, rect.top()),
            pos2(x0 + (tgt - 4.0).max(28.0), rect.bottom()),
        );
        let er = ui.interact(hit, Id::unique(("browse-exp", s.id)), Sense::click());
        if er.hovered() {
            ui.painter().rect_filled(
                Rect::from_center_size(pos2(x0 + 12.0, line_y), Vec2::splat(28.0)),
                CornerRadius::same(radius::CHIP),
                tk.pal.bg3,
            );
        }
        ui.painter().text(
            pos2(x0 + 12.0, line_y),
            Align2::CENTER_CENTER,
            if open {
                icon::CARET_DOWN
            } else {
                icon::CARET_RIGHT
            },
            tk.icon_font(14.0),
            tk.pal.text2,
        );
        if er.has_focus() {
            focus_ring(ui, hit, radius::CHIP);
        }
        if er
            .on_hover_text(if open {
                t("Chiudi le parti")
            } else {
                t("Mostra le parti")
            })
            .on_hover_cursor(egui::CursorIcon::PointingHand)
            .clicked()
        {
            intents.push(Intent::ToggleNode(s.id));
        }
    }
    if !targets.is_empty() {
        let eye = Rect::from_min_size(
            pos2(rect.right() - tgt, rect.center().y - tgt / 2.0),
            Vec2::splat(tgt),
        );
        let (g, tip, c) = if visible {
            (icon::EYE, t("Nascondi nel 3D"), tk.pal.text2)
        } else {
            (icon::EYE_SLASH, t("Mostra nel 3D"), tk.pal.text3)
        };
        if icon_btn(ui, eye, Id::unique(("browse-eye", s.id)), g, tip, c, false).clicked() {
            intents.push(Intent::SetVisible(targets, !visible));
        }
    }
}

// ------------------------------------------------------------- Regioni

fn regions_root(ui: &mut Ui, st: &BrowseState, intents: &mut Vec<Intent>) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    let tk = theme::tokens(ui.ctx());
    egui::ScrollArea::vertical()
        .id_salt("browse-regioni")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            widgets::caption(
                ui,
                t("Le strutture di ogni parte del corpo, raggruppate per sistema."),
            );
            ui.add_space(space::M);
            let w = ui.available_width();
            let cols = if w >= 520.0 {
                3
            } else if w >= 236.0 {
                2
            } else {
                1
            };
            let gap = space::S;
            let cw = ((w - gap * (cols as f32 - 1.0)) / cols as f32).floor();
            let pad = space::M;
            let tw = cw - pad * 2.0;
            let p = ui.painter().clone();
            for chunk in (0..REGIONS.len()).collect::<Vec<_>>().chunks(cols) {
                let galleys: Vec<_> = chunk
                    .iter()
                    .map(|&i| {
                        let name = p.layout(
                            t(REGIONS[i]).to_owned(),
                            tk.font(TextSize::Body, Weight::SemiBold),
                            tk.pal.text,
                            tw,
                        );
                        let cap = p.layout(
                            plural(idx.region_count[i], t("struttura"), t("strutture")),
                            tk.font(TextSize::Caption, Weight::Regular),
                            tk.pal.text2,
                            tw,
                        );
                        (name, cap)
                    })
                    .collect();
                let h = galleys
                    .iter()
                    .map(|(n, c)| {
                        pad * 2.0 + 32.0 + space::S + n.size().y + 2.0 + c.size().y + space::S + 8.0
                    })
                    .fold(target(ui), f32::max);
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = gap;
                    for (&i, (name, cap)) in chunk.iter().zip(galleys) {
                        let (rect, _) = ui.allocate_exact_size(vec2(cw, h), Sense::hover());
                        let resp = ui.interact(
                            rect,
                            Id::unique(("browse-region-card", i)),
                            Sense::click(),
                        );
                        let p = ui.painter();
                        let bg = if resp.is_pointer_button_down_on() || resp.hovered() {
                            tk.pal.bg3
                        } else {
                            tk.pal.bg2
                        };
                        p.rect_filled(rect, CornerRadius::same(radius::CARD), bg);
                        p.rect_stroke(
                            rect,
                            CornerRadius::same(radius::CARD),
                            Stroke::new(1.0, tk.pal.divider),
                            StrokeKind::Inside,
                        );
                        let ic = pos2(rect.left() + pad + 16.0, rect.top() + pad + 16.0);
                        p.circle_filled(ic, 16.0, tk.pal.accent_soft());
                        p.text(
                            ic,
                            Align2::CENTER_CENTER,
                            icon::MAP_PIN,
                            tk.icon_font(18.0),
                            tk.pal.accent,
                        );
                        let mut y = rect.top() + pad + 32.0 + space::S;
                        let nh = name.size().y;
                        p.galley(pos2(rect.left() + pad, y), name, tk.pal.text);
                        y += nh + 2.0;
                        let chh = cap.size().y;
                        p.galley(pos2(rect.left() + pad, y), cap, tk.pal.text2);
                        y += chh + space::S;
                        // Systems present in the region.
                        let mut x = rect.left() + pad + 4.0;
                        for (sys, _) in &idx.regions[i] {
                            p.circle_filled(pos2(x, y + 4.0), 4.0, tk.system_color(*sys));
                            x += 12.0;
                        }
                        if resp.has_focus() {
                            focus_ring(ui, rect, radius::CARD);
                        }
                        if resp
                            .on_hover_text(tf("Apri {}", &[&t(REGIONS[i])]))
                            .on_hover_cursor(egui::CursorIcon::PointingHand)
                            .clicked()
                        {
                            intents.push(Intent::Go(Page::Region(i)));
                        }
                    }
                });
                ui.add_space(gap - ui.spacing().item_spacing.y);
            }
            ui.add_space(space::XL);
        });
}

fn region_page(
    ui: &mut Ui,
    app: &AppState,
    st: &mut BrowseState,
    r: usize,
    intents: &mut Vec<Intent>,
) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    let mut rows = vec![RegRow::Header(r)];
    for (sys, ids) in &idx.regions[r] {
        rows.push(RegRow::System(*sys));
        rows.extend(ids.iter().map(|&id| RegRow::Item(id)));
    }
    let tgt = target(ui);
    let mut list = std::mem::take(&mut st.reg_list);
    let st_ref: &BrowseState = st;
    virtual_list(
        ui,
        ("browse-regione", r),
        &mut list,
        &rows,
        |row| match row {
            RegRow::Header(_) => 220.0,
            RegRow::System(_) => 40.0,
            RegRow::Item(_) => tgt.max(56.0),
        },
        None,
        |ui, row| match row {
            RegRow::Header(r) => region_header(ui, st_ref, *r, intents),
            RegRow::System(s) => {
                let n = idx.regions[r]
                    .iter()
                    .find(|(x, _)| x == s)
                    .map_or(0, |(_, v)| v.len());
                system_header(ui, *s, n);
            }
            RegRow::Item(id) => {
                if let Some(s) = app.content.structure(*id) {
                    node_row(ui, app, st_ref, s, None, intents);
                }
            }
        },
    );
    st.reg_list = list;
}

fn region_header(ui: &mut Ui, st: &BrowseState, r: usize, intents: &mut Vec<Intent>) {
    let Some(idx) = st.index.as_ref() else {
        return;
    };
    nav_header(ui, &[(t("Regioni").to_owned(), Page::RegionRoot)], intents);
    ui.add_space(space::XS);
    page_title(ui, t(REGIONS[r]));
    widgets::caption(
        ui,
        &tf(
            "{} in {}",
            &[
                &plural(idx.region_count[r], t("struttura"), t("strutture")),
                &plural(idx.regions[r].len(), t("sistema"), t("sistemi")),
            ],
        ),
    );
    ui.add_space(space::M);
    if widgets::action_button(
        ui,
        icon::CUBE_FOCUS,
        t("Mostra nel 3D"),
        ButtonKind::Filled,
        Some(ui.available_width()),
    )
    .on_hover_text(t("Isola la regione e la inquadra"))
    .clicked()
    {
        intents.push(Intent::ShowRegion(r));
    }
    ui.add_space(space::XS);
    widgets::caption(
        ui,
        t("Isola le strutture della regione dei sistemi accesi e le inquadra; «Annulla» ripristina la vista."),
    );
}

fn system_header(ui: &mut Ui, s: System, n: usize) {
    let tk = theme::tokens(ui.ctx());
    ui.add_space(space::S);
    ui.horizontal(|ui| {
        ui.spacing_mut().item_spacing.x = space::S;
        let (r, _) = ui.allocate_exact_size(vec2(12.0, 18.0), Sense::hover());
        ui.painter()
            .circle_filled(r.center(), 5.0, tk.system_color(s));
        ui.label(
            RichText::new(t(s.name_it()))
                .font(tk.font(TextSize::Body, Weight::SemiBold))
                .color(tk.pal.text),
        );
        ui.label(
            RichText::new(n.to_string())
                .font(tk.font(TextSize::Caption, Weight::Medium))
                .color(tk.pal.text3),
        );
    });
    ui.add_space(space::XS);
}

// ------------------------------------------------------------ Movimenti

fn movements_tab(ui: &mut Ui, app: &AppState, st: &BrowseState, intents: &mut Vec<Intent>) {
    let content = app.content.clone();
    let joint = st.joint.as_deref().and_then(|j| content.joint(j));
    let mv = joint.and_then(|j| {
        st.movement
            .as_deref()
            .and_then(|m| j.movements.iter().find(|x| x.id == m))
    });
    let salt = (
        "browse-movimenti",
        joint.map(|j| j.id.clone()),
        mv.map(|m| m.id.clone()),
    );
    egui::ScrollArea::vertical()
        .id_salt(salt)
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            match (joint, mv) {
                (Some(j), Some(m)) => movement_page(ui, app, j, m, intents),
                (Some(j), None) => joint_page(ui, app, j, intents),
                _ => joints_list(ui, app, intents),
            }
            ui.add_space(space::XL);
        });
}

/// Card for the movement currently shown on the model.
fn active_banner(ui: &mut Ui, app: &AppState, intents: &mut Vec<Intent>, offer_open: bool) {
    let tk = theme::tokens(ui.ctx());
    let Some(view) = &app.movement else {
        return;
    };
    let content = app.content.clone();
    let Some((joint, mv)) = content.movement(&view.movement) else {
        return;
    };
    widgets::card(ui, |ui| {
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = space::XS;
            ui.label(
                RichText::new(icon::PLAY)
                    .font(tk.icon_fill_font(14.0))
                    .color(tk.pal.accent),
            );
            ui.label(
                RichText::new(t("Movimento mostrato nel 3D"))
                    .font(tk.font(TextSize::Caption, Weight::SemiBold))
                    .color(tk.pal.accent),
            );
        });
        ui.add(
            egui::Label::new(
                RichText::new(format!("{} · {}", mv.name_it, joint.name_it))
                    .font(tk.font(TextSize::Body, Weight::SemiBold))
                    .color(tk.pal.text),
            )
            .wrap(),
        );
        ui.add_space(space::XS);
        role_legend(ui);
        ui.add_space(space::S);
        let mut items = Vec::new();
        if offer_open {
            items.push((icon::ARROW_RIGHT, t("Apri"), ButtonKind::Ghost));
        }
        items.push((icon::X, t("Esci dal movimento"), ButtonKind::Ghost));
        match button_row(ui, &items) {
            Some(0) if offer_open => {
                intents.push(Intent::OpenMovement(joint.id.clone(), mv.id.clone()));
            }
            Some(_) => intents.push(Intent::ExitMovement),
            None => {}
        }
    });
    ui.add_space(space::M);
}

fn joints_list(ui: &mut Ui, app: &AppState, intents: &mut Vec<Intent>) {
    let tk = theme::tokens(ui.ctx());
    active_banner(ui, app, intents, true);
    let content = app.content.clone();
    if content.joints.is_empty() {
        widgets::empty_state(
            ui,
            icon::BARBELL,
            t("Nessun movimento"),
            t("Questo pacchetto dati non contiene la cinesiologia."),
        );
        return;
    }
    widgets::caption(
        ui,
        t("Scegli un'articolazione, poi un movimento: vedrai agonisti, sinergisti e antagonisti."),
    );
    ui.add_space(space::S);
    widgets::section_header(ui, t("Articolazioni"));
    ui.add_space(space::XS);
    for j in &content.joints {
        let count = plural(j.movements.len(), t("movimento"), t("movimenti"));
        let kind = short_type(&j.type_it);
        let sub = if kind.is_empty() {
            count
        } else {
            format!("{kind} · {count}")
        };
        let active = app.movement.as_ref().is_some_and(|m| m.joint == j.id);
        let mut spec = RowSpec::new(Id::unique(("browse-joint", &j.id)), &j.name_it);
        spec.lead = Lead::Icon(
            icon::ANGLE,
            if active { tk.pal.accent } else { tk.pal.text2 },
        );
        spec.sub = Some(&sub);
        spec.trailing = Some(icon::CARET_RIGHT);
        let (r, _, _) = row(ui, spec);
        if r.clicked() {
            intents.push(Intent::Go(Page::Joint(j.id.clone())));
        }
    }
}

fn joint_page(ui: &mut Ui, app: &AppState, j: &atlante_core::Joint, intents: &mut Vec<Intent>) {
    let tk = theme::tokens(ui.ctx());
    nav_header(
        ui,
        &[(t("Movimenti").to_owned(), Page::MovementRoot)],
        intents,
    );
    ui.add_space(space::XS);
    page_title(ui, &j.name_it);
    if !j.type_it.is_empty() {
        ui.add_space(space::XS);
        widgets::caption(ui, &j.type_it);
    }
    if app.movement.as_ref().is_some_and(|m| m.joint != j.id) {
        ui.add_space(space::M);
        active_banner(ui, app, intents, true);
    }
    let content = app.content.clone();
    let side = working_side(app);
    if !j.bones.is_empty() {
        widgets::section_header(ui, t("Ossa"));
        ui.add_space(space::XS);
        widgets::wrap_row(ui, |ui| {
            for b in &j.bones {
                match resolve(&content, b, side) {
                    Some(s) => {
                        let (n, _) = app.plain_names(s);
                        let sel = app.selection.contains(&s.id);
                        if widgets::chip(ui, &n, Some(tk.system_color(s.system)), None, sel)
                            .on_hover_text(t("Seleziona e inquadra"))
                            .clicked()
                        {
                            intents.push(Intent::Focus(s.id));
                        }
                    }
                    None => {
                        ui.add_enabled(false, |ui: &mut Ui| {
                            widgets::chip(ui, &capitalize(b), None, None, false)
                        });
                    }
                }
            }
        });
    }
    if !j.ligaments.is_empty() {
        ui.add_space(space::S);
        widgets::section_header(ui, t("Capsula e legamenti"));
        ui.add_space(space::XS);
        widgets::wrap_row(ui, |ui| {
            for k in &j.ligaments {
                match resolve(&content, k, side) {
                    Some(s) => {
                        let (n, _) = app.plain_names(s);
                        let sel = app.selection.contains(&s.id);
                        if widgets::chip(ui, &n, Some(tk.system_color(s.system)), None, sel)
                            .on_hover_text(t("Seleziona e inquadra"))
                            .clicked()
                        {
                            intents.push(Intent::Focus(s.id));
                        }
                    }
                    None => {
                        ui.add_enabled(false, |ui: &mut Ui| {
                            widgets::chip(ui, &capitalize(k), None, None, false)
                        });
                    }
                }
            }
        });
    }
    ui.add_space(space::S);
    widgets::section_header(ui, t("Movimenti"));
    ui.add_space(space::XS);
    for m in &j.movements {
        let mut facts = Vec::new();
        if !m.plane_it.is_empty() {
            facts.push(tf("Piano {}", &[&m.plane_it.to_lowercase()]));
        }
        if !m.rom_it.is_empty() {
            facts.push(m.rom_it.clone());
        }
        let sub = widgets::meta_join(&facts);
        let active = app.movement.as_ref().is_some_and(|v| v.movement == m.id);
        let mut spec = RowSpec::new(Id::unique(("browse-mv", &m.id)), &m.name_it);
        spec.lead = Lead::Icon(
            if active {
                icon::PLAY
            } else {
                icon::ARROW_ARC_RIGHT
            },
            if active { tk.pal.accent } else { tk.pal.text2 },
        );
        spec.sub = (!sub.is_empty()).then_some(sub.as_str());
        spec.trailing = Some(icon::CARET_RIGHT);
        spec.selected = active;
        let (r, _, _) = row(ui, spec);
        if r.on_hover_text(if active {
            t("Nel 3D ora")
        } else {
            t("Apri il movimento")
        })
        .clicked()
        {
            intents.push(Intent::OpenMovement(j.id.clone(), m.id.clone()));
        }
    }
}

fn movement_page(
    ui: &mut Ui,
    app: &AppState,
    j: &atlante_core::Joint,
    m: &atlante_core::Movement,
    intents: &mut Vec<Intent>,
) {
    let tk = theme::tokens(ui.ctx());
    nav_header(
        ui,
        &[
            (t("Movimenti").to_owned(), Page::MovementRoot),
            (j.name_it.clone(), Page::Joint(j.id.clone())),
        ],
        intents,
    );
    ui.add_space(space::XS);
    // The joint is already named by the back link / breadcrumb above.
    page_title(ui, &m.name_it);
    let active = app.movement.as_ref().is_some_and(|v| v.movement == m.id);
    if app.movement.is_some() && !active {
        ui.add_space(space::M);
        active_banner(ui, app, intents, true);
    }

    // Facts.
    let facts: Vec<(&str, &str)> = [
        ("Piano", m.plane_it.as_str()),
        ("Asse", m.axis_it.as_str()),
        ("Escursione articolare", m.rom_it.as_str()),
    ]
    .into_iter()
    .filter(|(_, v)| !v.trim().is_empty())
    .collect();
    if !facts.is_empty() {
        ui.add_space(space::M);
        widgets::card(ui, |ui| {
            for (i, (label, value)) in facts.iter().enumerate() {
                if i > 0 {
                    ui.add_space(space::XS);
                }
                ui.label(
                    RichText::new(t(label))
                        .font(tk.font(TextSize::Caption, Weight::SemiBold))
                        .color(tk.pal.text3),
                );
                widgets::body_text(ui, value);
            }
        });
    }
    if !m.note_it.trim().is_empty() {
        widgets::section_header(ui, t("Nota"));
        widgets::body_text(ui, &m.note_it);
    }

    // Actions.
    ui.add_space(space::M);
    let mut items = vec![(icon::CUBE_FOCUS, t("Mostra nel 3D"), ButtonKind::Filled)];
    if active {
        items.push((icon::X, t("Esci dal movimento"), ButtonKind::Ghost));
    }
    match button_row(ui, &items) {
        Some(0) => intents.push(Intent::ShowMovement(j.id.clone(), m.id.clone())),
        Some(_) => intents.push(Intent::ExitMovement),
        None => {}
    }
    ui.add_space(space::XS);
    if active {
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = space::XS;
            ui.label(
                RichText::new(icon::CHECK_CIRCLE)
                    .font(tk.icon_font(16.0))
                    .color(tk.pal.success),
            );
            ui.add(
                egui::Label::new(
                    RichText::new(t(
                        "Mostrato nel 3D: muscoli colorati per ruolo, ossa sfumate.",
                    ))
                    .font(tk.font(TextSize::Caption, Weight::Medium))
                    .color(tk.pal.text2),
                )
                .wrap(),
            );
        });
        role_legend(ui);
    } else {
        widgets::caption(
            ui,
            t("Colora i muscoli per ruolo sulle ossa sfumate e li inquadra."),
        );
    }

    // Roles.
    let content = app.content.clone();
    let side = working_side(app);
    for role in ROLES {
        let keys = match role {
            Role::Agonist => &m.agonists,
            Role::Synergist => &m.synergists,
            Role::Antagonist => &m.antagonists,
        };
        ui.add_space(space::L);
        let c = tk.role_color(role);
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = space::S;
            ui.label(
                RichText::new(theme::role_icon(role))
                    .font(tk.icon_fill_font(18.0))
                    .color(c),
            );
            ui.label(
                RichText::new(t(role_title(role)))
                    .font(tk.font(TextSize::BodyLarge, Weight::SemiBold))
                    .color(tk.pal.text),
            );
            if !keys.is_empty() {
                ui.label(
                    RichText::new(keys.len().to_string())
                        .font(tk.font(TextSize::Caption, Weight::Medium))
                        .color(tk.pal.text3),
                );
            }
        });
        // Coloured rule under the heading (role colour, paired with text).
        let (r, _) = ui.allocate_exact_size(vec2(ui.available_width(), 2.0), Sense::hover());
        ui.painter().rect_filled(
            Rect::from_min_size(r.min, vec2(32.0, 2.0)),
            CornerRadius::same(1),
            c,
        );
        ui.add_space(space::XS);
        if keys.is_empty() {
            widgets::caption(ui, t(role_empty(role)));
            continue;
        }
        for key in keys {
            match resolve(&content, key, side) {
                Some(s) => {
                    let (n, second) = app.plain_names(s);
                    let mut spec =
                        RowSpec::new(Id::unique(("browse-role", role_title(role), key)), &n);
                    spec.lead = Lead::FillIcon(theme::role_icon(role), c);
                    spec.latin = (!second.is_empty()).then_some(second.as_str());
                    spec.trailing = Some(icon::CROSSHAIR_SIMPLE);
                    spec.selected = app.selection.contains(&s.id);
                    let (r, _, _) = row(ui, spec);
                    if r.on_hover_text(t("Seleziona e inquadra")).clicked() {
                        intents.push(Intent::Focus(s.id));
                    }
                }
                None => {
                    let name = capitalize(key);
                    let mut spec =
                        RowSpec::new(Id::unique(("browse-role-x", role_title(role), key)), &name);
                    spec.lead = Lead::FillIcon(theme::role_icon(role), c);
                    spec.title_color = Some(tk.pal.text2);
                    spec.title_weight = Weight::Regular;
                    spec.sub = Some(t("Non presente nel modello 3D"));
                    spec.interactive = false;
                    let _ = row(ui, spec);
                }
            }
        }
    }
}

// ------------------------------------------------------------- effects

fn apply_intents(app: &mut AppState, st: &mut BrowseState, intents: Vec<Intent>, h: Host) {
    let compact = matches!(h.kind, HostKind::Sheet | HostKind::SideSheet);
    for it in intents {
        match it {
            Intent::ToggleSystemOpen(s) => {
                if !st.open_systems.remove(&s) {
                    st.open_systems.insert(s);
                }
            }
            Intent::ToggleNode(id) => {
                if !st.open_nodes.remove(&id) {
                    st.open_nodes.insert(id);
                }
            }
            Intent::SystemVisible(s, on) => app.apply(Action::SetSystem(s, on)),
            Intent::Solo(s) => solo_system(app, s),
            Intent::SetVisible(ids, on) => set_visible(app, &ids, on),
            Intent::Focus(id) => select_and_focus(app, id, compact),
            Intent::Layer(n) => app.apply(Action::SetLayer(n)),
            Intent::Go(p) => st.go(p),
            Intent::OpenMovement(j, m) => {
                st.joint = Some(j);
                st.movement = Some(m);
            }
            Intent::ShowRegion(r) => show_region(app, r, compact),
            Intent::ShowMovement(joint, movement) => {
                app.apply(Action::ShowMovement { joint, movement });
                // On wide screens the browser stays open next to the model
                // (the structure pane shows the movement card).
                if h.kind == HostKind::LeftPane && app.movement.is_some() {
                    app.apply(Action::Navigate(Screen::Browse));
                }
            }
            Intent::ExitMovement => app.apply(Action::ClearMovement),
        }
    }
}

/// Select + make visible + frame, staying in Sfoglia (on phones the sheet
/// drops to half height so the model shows above the list).
fn select_and_focus(app: &mut AppState, id: StructureId, compact: bool) {
    // Select reveals a hidden target itself (one undo step, with a toast).
    app.apply(Action::Select(id));
    if compact && app.ui.sheet == SheetDetent::Full {
        app.apply(Action::SetSheet(SheetDetent::Half));
    }
    app.apply(Action::Focus);
}

/// Per-structure eye toggle (one undo step).
fn set_visible(app: &mut AppState, ids: &[StructureId], on: bool) {
    if ids.is_empty() {
        return;
    }
    app.movement = None;
    app.vis.push_undo();
    let o = if on {
        VisOverride::Visible
    } else {
        VisOverride::Hidden
    };
    for &id in ids {
        app.vis.set_override(id, o);
    }
    app.touch_scene();
}

/// «Solo»: only `s` on; pressed again, the default systems come back.
fn solo_system(app: &mut AppState, s: System) {
    let solo = app.vis.system_on(s) && System::ALL.iter().all(|&x| x == s || !app.vis.system_on(x));
    app.movement = None;
    app.vis.push_undo();
    for x in System::ALL {
        let on = if solo {
            x == s || default_system_on(x)
        } else {
            x == s
        };
        if app.vis.system_on(x) != on {
            app.vis.set_system(x, on);
        }
    }
    app.touch_scene();
}

/// Mesh structures of region `r` drawn by the current system toggles (all
/// of the region if none is on).
fn region_targets(app: &AppState, r: usize) -> Vec<StructureId> {
    let in_region: Vec<&Structure> = app
        .content
        .structures
        .iter()
        .filter(|s| {
            s.mesh.is_some()
                && s.region
                    .as_deref()
                    .is_some_and(|x| x.eq_ignore_ascii_case(REGIONS[r]))
        })
        .collect();
    let on: Vec<StructureId> = in_region
        .iter()
        .filter(|s| app.vis.system_on(s.system) && (!is_veiling(s) || app.vis.fasciae_on()))
        .map(|s| s.id)
        .collect();
    if on.is_empty() {
        in_region.iter().map(|s| s.id).collect()
    } else {
        on
    }
}

/// «Mostra nel 3D» of a region: isolate (one undo step) and frame.
fn show_region(app: &mut AppState, r: usize, compact: bool) {
    let ids = region_targets(app, r);
    if ids.is_empty() {
        app.apply(Action::Toast(
            t("Nessuna struttura da mostrare in questa regione").into(),
        ));
        return;
    }
    app.movement = None;
    app.vis.push_undo();
    app.vis.isolate(&ids);
    app.touch_scene();
    if compact {
        app.apply(Action::Navigate(Screen::Explore));
    }
    app.focus_on(&ids, 1.05);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::tests::state;

    #[test]
    fn index_builds_tree_and_regions() {
        let a = state();
        let idx = Index::build(&a);
        // Biceps group (1) has its two heads as children, sorted by name.
        // «Capo breve» sorts before «Capo lungo».
        assert_eq!(
            idx.children(StructureId(1)),
            &[StructureId(3), StructureId(2)]
        );
        assert_eq!(idx.sys_count[sys_i(System::Muscoli)], 7);
        let au = REGIONS.iter().position(|r| *r == "Arto superiore").unwrap();
        assert_eq!(idx.region_count[au], 9);
        let t = idx.mesh_targets(&a.content, StructureId(1));
        assert!(t.contains(&StructureId(2)) && t.contains(&StructureId(3)));
        assert!(!t.contains(&StructureId(1)), "group without mesh");
    }

    #[test]
    fn solo_toggles_and_eye_is_undoable() {
        let mut a = state();
        solo_system(&mut a, System::Nervi);
        assert!(a.vis.system_on(System::Nervi));
        assert!(!a.vis.system_on(System::Ossa));
        solo_system(&mut a, System::Nervi);
        assert!(a.vis.system_on(System::Ossa) && a.vis.system_on(System::Nervi));
        set_visible(&mut a, &[StructureId(4)], false);
        assert_eq!(a.vis.effective(StructureId(4)), Visibility::Hidden);
        a.apply(Action::Undo);
        assert_eq!(a.vis.effective(StructureId(4)), Visibility::Visible);
    }

    #[test]
    fn region_isolates_and_movement_keeps_wide_browser() {
        let mut a = state();
        // Test content: every structure is in «Arto superiore»; nerves are off.
        show_region(&mut a, 6, false);
        assert_eq!(a.vis.effective(StructureId(0)), Visibility::Visible);
        assert_eq!(
            a.vis.effective(StructureId(7)),
            Visibility::Hidden,
            "system off stays off"
        );
        a.apply(Action::Undo);
        let mut st = BrowseState::default();
        a.apply(Action::Navigate(Screen::Browse));
        let wide = Host {
            kind: HostKind::LeftPane,
            width: 248.0,
        };
        apply_intents(
            &mut a,
            &mut st,
            vec![Intent::ShowMovement("elbow".into(), "elbow_flexion".into())],
            wide,
        );
        assert!(a.movement.is_some());
        assert_eq!(a.screen, Screen::Browse, "the left pane stays open");
        apply_intents(
            &mut a,
            &mut st,
            vec![
                Intent::ExitMovement,
                Intent::Go(Page::Joint("elbow".into())),
            ],
            wide,
        );
        assert!(a.movement.is_none());
        assert_eq!(st.joint.as_deref(), Some("elbow"));
        // Select + focus from a list keeps the user in Sfoglia.
        apply_intents(&mut a, &mut st, vec![Intent::Focus(StructureId(7))], wide);
        assert_eq!(a.selection, vec![StructureId(7)]);
        assert_eq!(a.screen, Screen::Browse);
    }

    #[test]
    fn short_joint_types() {
        assert_eq!(short_type("Enartrosi (sinoviale sferoidea)"), "Enartrosi");
        assert_eq!(
            short_type("Atlanto-occipitale: condilartrosi; atlanto-assiale"),
            "Atlanto-occipitale: condilartrosi"
        );
        assert_eq!(short_type(""), "");
    }

    #[test]
    fn keys_resolve_on_side() {
        let a = state();
        let s = resolve(&a.content, "biceps brachii", Side::Right).unwrap();
        assert_eq!(s.id, StructureId(8));
        assert!(resolve(&a.content, "Biceps brachii muscle", Side::Left).is_some());
        assert!(resolve(&a.content, "nonexistent", Side::Left).is_none());
        assert_eq!(plural(1, "parte", "parti"), "1 parte");
        assert_eq!(plural(3, "parte", "parti"), "3 parti");
    }
}

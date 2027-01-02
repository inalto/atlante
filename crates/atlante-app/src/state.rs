//! Application state shared by every screen. Mutations go through
//! [`crate::actions::Action`] and [`AppState::apply`] (see `actions.rs`);
//! screens read fields directly.

use crate::i18n::{self, t, Lang};
use crate::settings::{FavoriteRef, Persisted, Settings};
use atlante_core::{Aabb, Body, Content, Role, SearchIndex, Side, Structure, StructureId, System};
use atlante_render::{is_face_part, Insets, OrbitCamera, Viewport, Visibility};
use std::any::{Any, TypeId};
use std::collections::HashMap;
use std::sync::Arc;

// ------------------------------------------------------------------ screens

/// Top-level destinations (ux.md §1).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default)]
pub enum Screen {
    #[default]
    Explore,
    Search,
    Browse,
    Study,
    More,
}

impl Screen {
    pub const ALL: [Screen; 5] = [
        Screen::Explore,
        Screen::Search,
        Screen::Browse,
        Screen::Study,
        Screen::More,
    ];

    pub fn label_it(self) -> &'static str {
        match self {
            Screen::Explore => "Esplora",
            Screen::Search => "Cerca",
            Screen::Browse => "Sfoglia",
            Screen::Study => "Studio",
            Screen::More => "Altro",
        }
    }

    pub fn icon(self) -> &'static str {
        use egui_phosphor::regular as i;
        match self {
            Screen::Explore => i::PERSON_SIMPLE,
            Screen::Search => i::MAGNIFYING_GLASS,
            Screen::Browse => i::TREE_STRUCTURE,
            Screen::Study => i::GRADUATION_CAP,
            Screen::More => i::DOTS_THREE_OUTLINE,
        }
    }

    /// Name used by `--screen` and the shot script.
    pub fn from_name(s: &str) -> Option<Screen> {
        Some(match s.trim().to_lowercase().as_str() {
            "explore" | "esplora" => Screen::Explore,
            "search" | "cerca" => Screen::Search,
            "browse" | "sfoglia" => Screen::Browse,
            "study" | "studio" => Screen::Study,
            "more" | "altro" => Screen::More,
            _ => return None,
        })
    }
}

/// Sfoglia segments.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum BrowseTab {
    #[default]
    Sistemi,
    Regioni,
    Movimenti,
}

/// Studio segments.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum StudyTab {
    #[default]
    Preferiti,
    Quiz,
}

/// Altro segments.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum MoreTab {
    #[default]
    Impostazioni,
    Glossario,
    Crediti,
}

/// The three detents of the compact bottom sheet.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum SheetDetent {
    /// 96 dp: title row only.
    #[default]
    Peek,
    /// 45 % of the body height.
    Half,
    /// 92 % of the body height.
    Full,
}

impl SheetDetent {
    pub const ALL: [SheetDetent; 3] = [SheetDetent::Peek, SheetDetent::Half, SheetDetent::Full];

    /// Tap on the handle: peek → half → full → peek.
    pub fn next(self) -> SheetDetent {
        match self {
            SheetDetent::Peek => SheetDetent::Half,
            SheetDetent::Half => SheetDetent::Full,
            SheetDetent::Full => SheetDetent::Peek,
        }
    }
}

/// An open context menu (long press / right click on the 3D view).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ContextMenu {
    pub target: StructureId,
    /// Screen position in points.
    pub pos: egui::Pos2,
}

/// A transient message at the bottom of the screen.
#[derive(Debug, Clone, PartialEq)]
pub struct Toast {
    pub text: String,
    /// `AppState::time` at which it disappears.
    pub until: f64,
}

/// Purely visual shell state that screens may read and (through actions)
/// change.
#[derive(Debug, Clone, PartialEq)]
pub struct UiState {
    pub sheet: SheetDetent,
    /// Medium layout: side panel open.
    pub panel_open: bool,
    /// Layers popover ("Strati") open.
    pub layers_open: bool,
    pub context_menu: Option<ContextMenu>,
    pub toast: Option<Toast>,
    /// Text of the search field (Cerca).
    pub search_query: String,
    pub browse_tab: BrowseTab,
    pub study_tab: StudyTab,
    pub more_tab: MoreTab,
    /// Incremented whenever the detail content changes (scroll back to top).
    pub detail_epoch: u64,
}

impl Default for UiState {
    fn default() -> Self {
        Self {
            sheet: SheetDetent::Peek,
            panel_open: true,
            layers_open: false,
            context_menu: None,
            toast: None,
            search_query: String::new(),
            browse_tab: BrowseTab::default(),
            study_tab: StudyTab::default(),
            more_tab: MoreTab::default(),
            detail_epoch: 0,
        }
    }
}

/// Typed per-screen storage: a screen keeps its own state here without
/// adding fields to [`AppState`] (`app.slots.get::<MyState>()`).
#[derive(Default)]
pub struct Slots(HashMap<TypeId, Box<dyn Any + Send>>);

impl Slots {
    /// The slot of type `T`, created with `T::default()` on first use.
    pub fn get<T: Default + Send + 'static>(&mut self) -> &mut T {
        self.0
            .entry(TypeId::of::<T>())
            .or_insert_with(|| Box::new(T::default()))
            .downcast_mut::<T>()
            .expect("slot type matches its TypeId")
    }

    pub fn remove<T: 'static>(&mut self) {
        self.0.remove(&TypeId::of::<T>());
    }
}

impl std::fmt::Debug for Slots {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Slots({} entries)", self.0.len())
    }
}

/// One step of back navigation.
#[derive(Debug, Clone, PartialEq)]
pub struct HistoryEntry {
    pub screen: Screen,
    pub selection: Vec<StructureId>,
}

// --------------------------------------------------------------- visibility

/// Per-structure user override of the automatic visibility.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
pub enum VisOverride {
    /// Follows the system toggles, the fascia toggle and the peel depth.
    #[default]
    Auto,
    Visible,
    Ghost,
    Hidden,
}

#[derive(Debug, Clone, PartialEq)]
struct VisSnapshot {
    overrides: Vec<VisOverride>,
    auto_ghost: Vec<bool>,
    systems: [bool; 9],
    fasciae: bool,
    peel: u8,
}

/// Saved visibility plus undo history (see [`VisibilityModel::checkpoint`]).
#[derive(Debug, Clone)]
pub struct VisCheckpoint {
    state: VisSnapshot,
    undo: Vec<VisSnapshot>,
}

/// Structure visibility with an undo stack.
///
/// Effective visibility of a structure: its explicit override if any,
/// otherwise *Hidden* when its system is off, when it is a veiling fascia /
/// aponeurosis and those are off, or when its layer is above the peel depth;
/// *Ghost* when auto-reveal ghosted it (it covers the selection); *Visible*
/// otherwise.
///
/// Auto-reveal ghosts only act on structures without an explicit override,
/// so they never fight Isola / Nascondi / Sfuma or the per-structure eye;
/// they are part of the undo snapshots.
#[derive(Debug, Clone)]
pub struct VisibilityModel {
    ids: Vec<StructureId>,
    index: HashMap<StructureId, usize>,
    system: Vec<System>,
    layer: Vec<u8>,
    veil: Vec<bool>,
    /// Eyes and lips: shown with the skin too, or the face would have empty
    /// sockets and a torn mouth.
    face: Vec<bool>,
    overrides: Vec<VisOverride>,
    /// Ghosted by auto-reveal (see [`VisibilityModel::set_auto_ghost`]).
    auto_ghost: Vec<bool>,
    /// Indexed like [`System::ALL`].
    systems: [bool; 9],
    fasciae: bool,
    peel: u8,
    max_layer: u8,
    undo: Vec<VisSnapshot>,
}

/// Maximum undo depth.
pub const UNDO_LIMIT: usize = 64;

fn sys_index(s: System) -> usize {
    System::ALL.iter().position(|&x| x == s).unwrap_or(0)
}

/// Sheets, sacs and fat that wrap an organ and hide it, besides the fasciae.
const COVERS: &[&str] = &[
    "anterior layer of rectus sheath",
    "buccal fat pad",
    "cranial dura",
    "fibrous pericardium",
    "greater omentum",
    "laryngeal mucosa",
    "mesometrium",
    "mesosalpinx",
    "mesovarium",
    "orbital fat body",
    "orbital septum",
    "palmar carpal ligament",
    "parietal peritoneum",
    "parietal pleura",
    "perirenal fat capsule",
    "posterior layer of rectus sheath",
    "spermatic cord",
    "spinal dura",
    "sternal membrane",
    "triradiate cartilage",
    "tunica vaginalis testis",
    "tympanic cavity",
    "visceral pleura",
];

/// Structures hidden by default because they veil what lies below: a fascia
/// or an aponeurosis as a whole word of the key ("fascia lata", "palmar
/// aponeurosis"), so the tensor fasciae latae muscle is not one of them;
/// the subcutaneous tissue; the organ coverings of [`COVERS`].
pub fn is_veiling(s: &Structure) -> bool {
    s.key.starts_with("subcutaneous tissue")
        || COVERS.contains(&s.key.as_str())
        || s.key
            .split(|c: char| !c.is_alphanumeric())
            .any(|w| w == "fascia" || w == "aponeurosis")
}

/// Systems visible at start.
pub fn default_system_on(s: System) -> bool {
    matches!(s, System::Ossa | System::Muscoli | System::Legamenti)
}

impl VisibilityModel {
    /// The same switches and overrides over the content of another body;
    /// the undo history does not follow.
    pub fn carried_to(&self, content: &Content) -> Self {
        let mut m = Self::new(content);
        m.systems = self.systems;
        m.fasciae = self.fasciae;
        m.peel = self.peel.min(m.max_layer);
        for (i, id) in m.ids.iter().enumerate() {
            if let Some(&j) = self.index.get(id) {
                m.overrides[i] = self.overrides[j];
            }
        }
        m
    }

    pub fn new(content: &Content) -> Self {
        let n = content.structures.len();
        let mut m = Self {
            ids: Vec::with_capacity(n),
            index: HashMap::with_capacity(n),
            system: Vec::with_capacity(n),
            layer: Vec::with_capacity(n),
            veil: Vec::with_capacity(n),
            face: Vec::with_capacity(n),
            overrides: vec![VisOverride::Auto; n],
            auto_ghost: vec![false; n],
            systems: System::ALL.map(default_system_on),
            fasciae: false,
            peel: 0,
            max_layer: 0,
            undo: Vec::new(),
        };
        for (i, s) in content.structures.iter().enumerate() {
            m.ids.push(s.id);
            m.index.insert(s.id, i);
            m.system.push(s.system);
            m.layer.push(s.layer);
            m.veil.push(is_veiling(s));
            m.face
                .push(s.system == System::Organi && is_face_part(&s.key));
            if s.mesh.is_some() {
                m.max_layer = m.max_layer.max(s.layer);
            }
        }
        m
    }

    pub fn len(&self) -> usize {
        self.ids.len()
    }

    pub fn is_empty(&self) -> bool {
        self.ids.is_empty()
    }

    pub fn ids(&self) -> &[StructureId] {
        &self.ids
    }

    fn idx(&self, id: StructureId) -> Option<usize> {
        self.index.get(&id).copied()
    }

    fn snapshot(&self) -> VisSnapshot {
        VisSnapshot {
            overrides: self.overrides.clone(),
            auto_ghost: self.auto_ghost.clone(),
            systems: self.systems,
            fasciae: self.fasciae,
            peel: self.peel,
        }
    }

    /// Records the current state so the next change can be undone.
    pub fn push_undo(&mut self) {
        let snap = self.snapshot();
        if self.undo.last() == Some(&snap) {
            return;
        }
        self.undo.push(snap);
        if self.undo.len() > UNDO_LIMIT {
            self.undo.remove(0);
        }
    }

    /// Restores the last recorded state. Returns false if there was none.
    pub fn undo(&mut self) -> bool {
        // Skip snapshots identical to the present (no-op operations).
        while let Some(s) = self.undo.pop() {
            if s != self.snapshot() {
                self.overrides = s.overrides;
                self.auto_ghost = s.auto_ghost;
                self.systems = s.systems;
                self.fasciae = s.fasciae;
                self.peel = s.peel;
                return true;
            }
        }
        false
    }

    pub fn can_undo(&self) -> bool {
        self.undo.iter().any(|s| *s != self.snapshot())
    }

    pub fn undo_depth(&self) -> usize {
        self.undo.len()
    }

    /// The current visibility and its whole undo history, to be put back
    /// with [`VisibilityModel::restore`] after a temporary scene (the
    /// highlight quiz), so its internal steps never reach the user's undo.
    pub fn checkpoint(&self) -> VisCheckpoint {
        VisCheckpoint {
            state: self.snapshot(),
            undo: self.undo.clone(),
        }
    }

    /// Restores a [`VisibilityModel::checkpoint`]: visibility and undo
    /// stack exactly as they were.
    pub fn restore(&mut self, cp: VisCheckpoint) {
        let s = cp.state;
        self.overrides = s.overrides;
        self.auto_ghost = s.auto_ghost;
        self.systems = s.systems;
        self.fasciae = s.fasciae;
        self.peel = s.peel;
        self.undo = cp.undo;
    }

    fn auto_visibility(&self, i: usize) -> Visibility {
        if !(self.systems[sys_index(self.system[i])]
            || self.face[i] && self.system_on(System::Regioni))
            || (self.veil[i] && !self.fasciae)
            || self.layer[i] < self.peel
        {
            Visibility::Hidden
        } else if self.auto_ghost[i] {
            Visibility::Ghost
        } else {
            Visibility::Visible
        }
    }

    fn effective_at(&self, i: usize) -> Visibility {
        match self.overrides[i] {
            VisOverride::Auto => self.auto_visibility(i),
            VisOverride::Visible => Visibility::Visible,
            VisOverride::Ghost => Visibility::Ghost,
            VisOverride::Hidden => Visibility::Hidden,
        }
    }

    /// Effective visibility (`Hidden` for unknown ids).
    pub fn effective(&self, id: StructureId) -> Visibility {
        self.idx(id)
            .map_or(Visibility::Hidden, |i| self.effective_at(i))
    }

    pub fn override_of(&self, id: StructureId) -> VisOverride {
        self.idx(id)
            .map_or(VisOverride::Auto, |i| self.overrides[i])
    }

    pub fn set_override(&mut self, id: StructureId, o: VisOverride) {
        if let Some(i) = self.idx(id) {
            self.overrides[i] = o;
        }
    }

    pub fn system_on(&self, s: System) -> bool {
        self.systems[sys_index(s)]
    }

    pub fn set_system(&mut self, s: System, on: bool) {
        self.systems[sys_index(s)] = on;
        // Clear explicit "hidden"/"visible" overrides of that system so the
        // toggle has a visible effect.
        for i in 0..self.ids.len() {
            if self.system[i] == s || self.face[i] && s == System::Regioni {
                self.overrides[i] = VisOverride::Auto;
            }
        }
    }

    pub fn fasciae_on(&self) -> bool {
        self.fasciae
    }

    pub fn set_fasciae(&mut self, on: bool) {
        self.fasciae = on;
        for i in 0..self.ids.len() {
            if self.veil[i] {
                self.overrides[i] = VisOverride::Auto;
            }
        }
    }

    pub fn peel(&self) -> u8 {
        self.peel
    }

    pub fn max_layer(&self) -> u8 {
        self.max_layer
    }

    pub fn set_peel(&mut self, p: u8) {
        self.peel = p.min(self.max_layer);
    }

    /// Hides `targets`.
    pub fn hide(&mut self, targets: &[StructureId]) {
        for &id in targets {
            self.set_override(id, VisOverride::Hidden);
        }
    }

    /// `targets` visible, everything else currently shown → hidden.
    pub fn isolate(&mut self, targets: &[StructureId]) {
        self.auto_ghost.fill(false);
        for i in 0..self.ids.len() {
            if self.effective_at(i) != Visibility::Hidden {
                self.overrides[i] = VisOverride::Hidden;
            }
        }
        for &id in targets {
            self.set_override(id, VisOverride::Visible);
        }
    }

    /// `targets` visible, everything else currently shown → ghost.
    pub fn ghost_others(&mut self, targets: &[StructureId]) {
        self.auto_ghost.fill(false);
        for i in 0..self.ids.len() {
            if self.effective_at(i) != Visibility::Hidden {
                self.overrides[i] = VisOverride::Ghost;
            }
        }
        for &id in targets {
            self.set_override(id, VisOverride::Visible);
        }
    }

    /// Clears every override, the auto-reveal ghosts and the peel depth
    /// (system toggles stay).
    pub fn show_all(&mut self) {
        self.overrides.fill(VisOverride::Auto);
        self.auto_ghost.fill(false);
        self.peel = 0;
    }

    /// Auto-reveal: ghosts `ids` (structures covering the selection) as
    /// long as they have no explicit override. Replaces the previous set.
    pub fn set_auto_ghost(&mut self, ids: &[StructureId]) {
        self.auto_ghost.fill(false);
        for &id in ids {
            if let Some(i) = self.idx(id) {
                self.auto_ghost[i] = true;
            }
        }
    }

    /// Structures currently ghosted by auto-reveal (whatever their override).
    pub fn auto_ghost_count(&self) -> usize {
        self.auto_ghost.iter().filter(|&&g| g).count()
    }

    pub fn is_auto_ghost(&self, id: StructureId) -> bool {
        self.idx(id).is_some_and(|i| self.auto_ghost[i])
    }

    /// Drops the auto-reveal ghosts. With `forget`, they are removed from
    /// the undo history too (the selection they were computed for is gone,
    /// so undo must not bring them back). Returns whether any was set.
    pub fn clear_auto_ghost(&mut self, forget: bool) -> bool {
        let any = self.auto_ghost.iter().any(|&g| g);
        self.auto_ghost.fill(false);
        if forget {
            for s in &mut self.undo {
                s.auto_ghost.fill(false);
            }
            // Snapshots that became identical to their predecessor.
            self.undo.dedup();
        }
        any
    }

    /// Ensures `targets` are drawn (used when opening a structure whose
    /// system is off or which was hidden).
    pub fn reveal(&mut self, targets: &[StructureId]) {
        for &id in targets {
            if self.effective(id) == Visibility::Hidden {
                self.set_override(id, VisOverride::Visible);
            }
        }
    }

    /// Count of structures (with any state) per effective visibility.
    pub fn count(&self, v: Visibility) -> usize {
        (0..self.ids.len())
            .filter(|&i| self.effective_at(i) == v)
            .count()
    }
}

// ------------------------------------------------------------------ scene

/// Bounding boxes extracted from the loaded scene (so actions such as
/// "Inquadra" stay pure CPU logic).
#[derive(Debug, Clone, Default)]
pub struct SceneBounds {
    pub loaded: bool,
    pub scene: Aabb,
    pub structures: HashMap<StructureId, Aabb>,
    pub attachments: HashMap<StructureId, Aabb>,
    /// Bounding box of each single origin/insertion patch, by owner.
    pub patches: HashMap<StructureId, Vec<Aabb>>,
}

impl SceneBounds {
    pub fn from_scene(scene: &atlante_render::Scene, content: &Content) -> Self {
        let mut b = SceneBounds {
            loaded: true,
            scene: scene.scene_aabb(),
            ..Default::default()
        };
        for s in &content.structures {
            if let Some(a) = scene.structure_aabb(s.id) {
                b.structures.insert(s.id, a);
            }
            if let Some(a) = scene.attachments_aabb(s.id) {
                b.attachments.insert(s.id, a);
            }
        }
        for o in scene.objects() {
            if o.kind != atlante_render::scene::ObjectKind::Structure {
                b.patches.entry(o.owner).or_default().push(o.aabb);
            }
        }
        b
    }

    /// Bones whose box touches one of the patches of `owners` (the bones a
    /// muscle attaches to), within `margin` metres.
    pub fn bones_under_patches(
        &self,
        content: &Content,
        owners: &[StructureId],
        margin: f32,
    ) -> Vec<StructureId> {
        let patches: Vec<Aabb> = owners
            .iter()
            .filter_map(|o| self.patches.get(o))
            .flatten()
            .copied()
            .collect();
        if patches.is_empty() {
            return Vec::new();
        }
        let touches = |a: &Aabb, b: &Aabb| {
            (0..3).all(|i| a.min[i] - margin <= b.max[i] && b.min[i] - margin <= a.max[i])
        };
        content
            .structures
            .iter()
            .filter(|s| s.system == System::Ossa && s.mesh.is_some() && !is_veiling(s))
            .filter(|s| {
                self.structures
                    .get(&s.id)
                    .is_some_and(|a| patches.iter().any(|p| touches(a, p)))
            })
            .map(|s| s.id)
            .collect()
    }

    pub fn union(&self, ids: &[StructureId]) -> Aabb {
        ids.iter()
            .filter_map(|id| self.structures.get(id))
            .fold(Aabb::EMPTY, |a, b| a.union(b))
    }
}

/// Where the 3D view is on the render target, in physical pixels, and how
/// much of it is covered by panels (for framing).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct ViewGeometry {
    pub viewport: Viewport,
    pub insets: Insets,
    pub pixels_per_point: f32,
    /// Insets once the panels have settled, indexed by
    /// `[panel_open as usize][detent index]`. Framing uses these so a focus
    /// issued together with a sheet / panel change targets the final layout.
    pub settled: [[Insets; 3]; 2],
}

impl Default for ViewGeometry {
    fn default() -> Self {
        Self {
            viewport: Viewport::new(0.0, 0.0, 1280.0, 800.0),
            insets: Insets::ZERO,
            pixels_per_point: 1.0,
            settled: [[Insets::ZERO; 3]; 2],
        }
    }
}

impl ViewGeometry {
    /// Insets the layout will have once `detent` / `panel_open` are reached.
    pub fn settled_insets(&self, detent: SheetDetent, panel_open: bool) -> Insets {
        let d = match detent {
            SheetDetent::Peek => 0,
            SheetDetent::Half => 1,
            SheetDetent::Full => 2,
        };
        self.settled[panel_open as usize][d]
    }
}

// -------------------------------------------------------------- movements

/// A movement shown on the model (roles coloured, bones ghosted).
#[derive(Debug, Clone, PartialEq)]
pub struct MovementView {
    pub joint: String,
    pub movement: String,
    pub side: Side,
    /// Mesh structures taking part, with their role.
    pub roles: Vec<(StructureId, Role)>,
}

impl MovementView {
    pub fn role_of(&self, id: StructureId) -> Option<Role> {
        self.roles.iter().find(|(i, _)| *i == id).map(|(_, r)| *r)
    }
}

// ------------------------------------------------------------------- state

/// Everything the UI shows and edits.
pub struct AppState {
    /// Both bodies: what the pack holds and the scene draws from.
    pub all: Arc<Content>,
    /// The body on screen; every list, search and quiz reads this one.
    pub content: Arc<Content>,
    pub search: Arc<SearchIndex>,
    /// Bodies shown so far, indexed like [`Body::ALL`] (kept, so that the
    /// address of a content identifies it).
    bodies: [Option<(Arc<Content>, Arc<SearchIndex>)>; 2],
    pub settings: Settings,
    pub favorites: Vec<FavoriteRef>,
    /// Current destination.
    pub screen: Screen,
    pub history: Vec<HistoryEntry>,
    /// Selected structures (logical ids: may be groups such as
    /// "biceps brachii"; the renderer outlines their meshes).
    pub selection: Vec<StructureId>,
    pub hover: Option<StructureId>,
    pub vis: VisibilityModel,
    /// Origin / insertion patches of the selection shown.
    pub attachments: bool,
    pub movement: Option<MovementView>,
    pub camera: OrbitCamera,
    pub view: ViewGeometry,
    pub bounds: SceneBounds,
    pub ui: UiState,
    /// Free slot for the quiz (owned by `screens/study.rs`).
    pub quiz: Option<Box<dyn Any + Send>>,
    /// Typed per-screen state, see [`Slots`].
    pub slots: Slots,
    /// Check for a newer release.
    pub updates: crate::update::Updates,
    /// Seconds since start (fixed step in screenshot mode).
    pub time: f64,
    /// Live change of the 3D quality: loading progress (0..=1) of the new
    /// level of detail while the current scene stays on screen; `None`
    /// when no change is in progress. Set by [`crate::app::App`].
    pub lod_reload: Option<f32>,
    /// The selection changed programmatically or by a tap: check at the end
    /// of the frame whether it is hidden and auto-reveal it (see
    /// [`AppState::resolve_auto_reveal`]).
    pub(crate) reveal_pending: bool,
    /// The pending auto-reveal may also turn the model round when the
    /// structure is much less covered from the opposite side (set when a
    /// structure is opened from a list, never on a tap).
    pub(crate) reveal_turn: bool,
    /// Actions queued by UI code, applied by the shell after the frame.
    pub(crate) pending: Vec<crate::actions::Action>,
    /// Bumped on every change the renderer must see.
    pub(crate) scene_rev: u64,
    /// Settings/favourites changed and must be saved.
    pub(crate) persist_dirty: bool,
    /// The camera must frame the visible scene once the view size is known.
    pub(crate) needs_initial_frame: bool,
}

impl AppState {
    pub fn new(content: Arc<Content>, search: Arc<SearchIndex>, persisted: Persisted) -> Self {
        let vis = VisibilityModel::new(&content);
        Self {
            all: content.clone(),
            bodies: Default::default(),
            content,
            search,
            settings: persisted.settings.sanitized(),
            favorites: persisted.favorites,
            screen: Screen::Explore,
            history: Vec::new(),
            selection: Vec::new(),
            hover: None,
            vis,
            attachments: false,
            movement: None,
            camera: OrbitCamera::default(),
            view: ViewGeometry::default(),
            bounds: SceneBounds::default(),
            ui: UiState::default(),
            quiz: None,
            slots: Slots::default(),
            updates: Default::default(),
            time: 0.0,
            lod_reload: None,
            reveal_pending: false,
            reveal_turn: false,
            pending: Vec::new(),
            scene_rev: 1,
            persist_dirty: false,
            needs_initial_frame: true,
        }
    }

    /// State over the content of a pack, on the body of the settings.
    pub fn open(all: Arc<Content>, persisted: Persisted) -> Self {
        let Settings { body, lang, .. } = persisted.settings;
        i18n::set(lang);
        let mut bodies = Default::default();
        let (content, search) = Self::body_content(&all, &mut bodies, body, lang);
        let mut st = Self::new(content, search, persisted);
        st.all = all;
        st.bodies = bodies;
        st
    }

    fn body_content(
        all: &Arc<Content>,
        bodies: &mut [Option<(Arc<Content>, Arc<SearchIndex>)>; 2],
        body: Body,
        lang: Lang,
    ) -> (Arc<Content>, Arc<SearchIndex>) {
        bodies[(body == Body::Female) as usize]
            .get_or_insert_with(|| {
                let c = if all.has_bodies() {
                    Arc::new(all.for_body(body))
                } else {
                    all.clone()
                };
                let c = match lang {
                    Lang::It => c,
                    Lang::En => Arc::new(c.in_english()),
                };
                let search = Arc::new(SearchIndex::build(&c));
                (c, search)
            })
            .clone()
    }

    /// Search index of the body that is not on screen.
    pub fn other_search(&mut self) -> Arc<SearchIndex> {
        let Settings { body, lang, .. } = self.settings;
        Self::body_content(&self.all, &mut self.bodies, body.other(), lang).1
    }

    /// Shows the other body. Selection, visibility and favourites stay for
    /// what both have; a running quiz ends, since its questions may not.
    pub(crate) fn set_body(&mut self, body: Body) {
        if body == self.settings.body {
            return;
        }
        crate::screens::study::end_quiz(self);
        self.slots = Slots::default();
        self.quiz = None;
        self.movement = None;
        self.ui.context_menu = None;
        self.hover = None;
        self.settings.body = body;
        self.persist_dirty = true;
        let lang = self.settings.lang;
        let (content, search) = Self::body_content(&self.all, &mut self.bodies, body, lang);
        self.vis = self.vis.carried_to(&content);
        self.content = content;
        self.search = search;
        self.selection
            .retain(|&id| self.content.structure(id).is_some());
        for h in &mut self.history {
            h.selection
                .retain(|&id| self.content.structure(id).is_some());
        }
        self.touch_scene();
    }

    /// Puts the whole app in another language. A running quiz ends: its
    /// questions are written in the old one.
    pub(crate) fn set_lang(&mut self, lang: Lang) {
        if lang == self.settings.lang {
            return;
        }
        crate::screens::study::end_quiz(self);
        i18n::set(lang);
        self.settings.lang = lang;
        self.persist_dirty = true;
        self.slots = Slots::default();
        self.quiz = None;
        self.bodies = Default::default();
        let body = self.settings.body;
        (self.content, self.search) = Self::body_content(&self.all, &mut self.bodies, body, lang);
    }

    /// Queues an action, applied right after the current frame's UI code.
    /// Use this while you hold borrows of `self` (e.g. iterating content).
    pub fn queue(&mut self, a: crate::actions::Action) {
        self.pending.push(a);
    }

    pub fn persisted(&self) -> Persisted {
        Persisted {
            version: Persisted::VERSION,
            settings: self.settings.clone(),
            favorites: self.favorites.clone(),
        }
    }

    pub fn structure(&self, id: StructureId) -> Option<&Structure> {
        self.content.structure(id)
    }

    /// The first selected structure.
    pub fn primary_selection(&self) -> Option<StructureId> {
        self.selection.first().copied()
    }

    /// `(name, Latin name)`: the name in the language of the app, with the
    /// side ("(lato sinistro)"), and always the Latin one where there is one.
    pub fn names(&self, s: &Structure) -> (String, String) {
        let (name, latin) = self.plain_names(s);
        let side = t(s.side.label_it());
        if side.is_empty() {
            (name, latin)
        } else {
            (format!("{name} ({side})"), latin)
        }
    }

    /// The same without the side, for lists that show a structure once.
    pub fn plain_names(&self, s: &Structure) -> (String, String) {
        let name = match self.settings.lang {
            Lang::En if !s.name_en.trim().is_empty() => &s.name_en,
            _ => &s.name_it,
        };
        (name.clone(), s.name_la.clone())
    }

    /// Mesh structures that stand for `id` (itself and/or its descendants).
    pub fn mesh_targets(&self, id: StructureId) -> Vec<StructureId> {
        let mut v: Vec<StructureId> = self
            .content
            .mesh_descendants(id)
            .iter()
            .map(|s| s.id)
            .collect();
        if !v.contains(&id) {
            v.push(id);
        }
        v
    }

    /// Whether `id` has anything to draw: its own mesh or a descendant's.
    /// Curated muscles absent from the Z-Anatomy models have none ("Senza
    /// modello 3D"): they cannot be framed, isolated, hidden or ghosted.
    pub fn has_model(&self, id: StructureId) -> bool {
        !self.content.mesh_descendants(id).is_empty()
    }

    /// Whether at least one selected structure has a 3D model.
    pub fn selection_has_model(&self) -> bool {
        self.selection.iter().any(|&id| self.has_model(id))
    }

    /// Mesh targets of the whole selection.
    pub fn selection_targets(&self) -> Vec<StructureId> {
        let mut out = Vec::new();
        for &id in &self.selection {
            for t in self.mesh_targets(id) {
                if !out.contains(&t) {
                    out.push(t);
                }
            }
        }
        out
    }

    /// Mesh targets of the selection to be shown: a group (the heart, the
    /// kidney) comes without the coverings that would hide it, unless they
    /// are switched on, selected themselves, or all there is.
    pub fn shown_targets(&self) -> Vec<StructureId> {
        let all = self.selection_targets();
        if self.vis.fasciae_on() {
            return all;
        }
        let bare: Vec<StructureId> = all
            .iter()
            .copied()
            .filter(|t| {
                self.selection.contains(t)
                    || self.content.structure(*t).is_none_or(|s| !is_veiling(s))
            })
            .collect();
        if bare
            .iter()
            .any(|&t| self.content.structure(t).is_some_and(|s| s.mesh.is_some()))
        {
            bare
        } else {
            all
        }
    }

    /// Structures whose attachment patches belong to `id`: itself and its
    /// descendants, or — for a head without its own patches — the family of
    /// its parent muscle.
    pub fn attachment_family(&self, id: StructureId) -> Vec<StructureId> {
        let family = |root: StructureId| {
            let mut all = vec![root];
            let mut i = 0;
            while i < all.len() && all.len() < 4096 {
                let cur = all[i];
                all.extend(self.content.children(cur).map(|c| c.id));
                i += 1;
            }
            all
        };
        let has = |ids: &[StructureId]| {
            ids.iter()
                .filter_map(|&i| self.content.structure(i))
                .any(|s| !s.attachments.is_empty())
        };
        let f = family(id);
        if has(&f) {
            return f;
        }
        if let Some(p) = self.content.structure(id).and_then(|s| s.parent) {
            let pf = family(p);
            if has(&pf) {
                return pf;
            }
        }
        f
    }

    /// Whether the selection has origin/insertion patches.
    pub fn selection_has_attachments(&self) -> bool {
        self.selection.iter().any(|&id| {
            self.attachment_family(id)
                .iter()
                .filter_map(|&i| self.content.structure(i))
                .any(|s| !s.attachments.is_empty())
        })
    }

    /// Effective visibility including the movement overlay.
    pub fn effective_visibility(&self, s: &Structure) -> Visibility {
        if let Some(m) = &self.movement {
            if m.role_of(s.id).is_some() {
                return Visibility::Visible;
            }
            if s.system == System::Ossa && !is_veiling(s) {
                return Visibility::Ghost;
            }
            return Visibility::Hidden;
        }
        self.vis.effective(s.id)
    }

    pub fn is_favorite(&self, id: StructureId) -> bool {
        self.favorites
            .iter()
            .any(|f| self.favorite_id(f) == Some(id))
    }

    /// The structure a favourite stands for. One saved on the left or right
    /// group of an older pack is the side-less group of this one.
    pub fn favorite_id(&self, f: &FavoriteRef) -> Option<StructureId> {
        self.content
            .structure_by_key_side(&f.key, f.side)
            .map(|s| s.id)
    }

    /// Favourites resolved to structures of this pack (missing ones skipped).
    pub fn favorite_ids(&self) -> Vec<StructureId> {
        let mut ids = Vec::new();
        for id in self.favorites.iter().filter_map(|f| self.favorite_id(f)) {
            if !ids.contains(&id) {
                ids.push(id);
            }
        }
        ids
    }

    /// Resolves a structure from a key typed in a script or deep link:
    /// exact key (optionally with a `|l` / `|r` side suffix), else a
    /// substring of the key / Italian / English name. Prefers whole
    /// structures with geometry, then an unpaired (side-less) structure,
    /// then the subject's left side.
    pub fn find_structure(&self, query: &str) -> Option<StructureId> {
        let (key, side) = match query.rsplit_once('|') {
            Some((k, "l")) => (k, Some(Side::Left)),
            Some((k, "r")) => (k, Some(Side::Right)),
            _ => (query, None),
        };
        let key = key.trim().to_lowercase();
        let c = &self.content;
        let mut v: Vec<&Structure> = c.structures_by_key(&key);
        if v.is_empty() {
            v = c
                .structures
                .iter()
                .filter(|s| {
                    s.key.contains(&key)
                        || s.name_en.to_lowercase().contains(&key)
                        || s.name_it.to_lowercase().contains(&key)
                })
                .collect();
        }
        // Prefer structures with a model; a curated muscle without one
        // ("Senza modello 3D") is still found when nothing else matches.
        if v.iter().any(|s| !c.mesh_descendants(s.id).is_empty()) {
            v.retain(|s| !c.mesh_descendants(s.id).is_empty());
        }
        let shortest = v.iter().map(|s| s.key.len()).min()?;
        v.retain(|s| s.key.len() == shortest);
        v.sort_by_key(|s| match side {
            Some(want) => ((s.side != want) as u8, 0u8),
            None => ((s.side != Side::None) as u8, (s.side != Side::Left) as u8),
        });
        v.first().map(|s| s.id)
    }

    pub(crate) fn touch_scene(&mut self) {
        self.scene_rev += 1;
    }

    /// Progress message of a long background task (the live 3D-quality
    /// reload): shown only while no other message is on screen, so a toast
    /// raised meanwhile ("Aggiunto ai preferiti", …) is not overwritten on
    /// the next frame. `prefix` identifies the task's own toasts.
    pub fn progress_toast(&mut self, prefix: &str, text: impl Into<String>) {
        let free = self
            .ui
            .toast
            .as_ref()
            .is_none_or(|t| t.text.starts_with(prefix) || t.until <= self.time);
        if free {
            self.toast(text);
        }
    }

    pub fn toast(&mut self, text: impl Into<String>) {
        self.ui.toast = Some(Toast {
            text: text.into(),
            until: self.time + 2.6,
        });
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use atlante_core::{Attachment, AttachmentKind, Joint, Movement, MuscleCard};

    fn st(id: u32, key: &str, it: &str, system: System, side: Side) -> Structure {
        Structure {
            id: StructureId(id),
            key: key.into(),
            name_it: it.into(),
            name_la: format!("Musculus {key}"),
            name_en: key.into(),
            system,
            side,
            region: Some("Arto superiore".into()),
            parent: None,
            layer: 0,
            mesh: Some(id),
            attachments: vec![],
            desc_it: None,
            desc_en: None,
            desc_source: None,
            desc_source_en: None,
            body: None,
        }
    }

    /// 0 humerus (bone, layer 2), 1 biceps group (no mesh), 2/3 heads,
    /// 4 triceps, 5 brachialis, 6 fascia, 7 nerve, 8 biceps right group.
    pub(crate) fn content() -> Content {
        let mut s = vec![
            st(0, "humerus", "Omero", System::Ossa, Side::Left),
            st(
                1,
                "biceps brachii",
                "Bicipite brachiale",
                System::Muscoli,
                Side::Left,
            ),
            st(
                2,
                "long head of biceps brachii",
                "Capo lungo",
                System::Muscoli,
                Side::Left,
            ),
            st(
                3,
                "short head of biceps brachii",
                "Capo breve",
                System::Muscoli,
                Side::Left,
            ),
            st(
                4,
                "triceps brachii",
                "Tricipite brachiale",
                System::Muscoli,
                Side::Left,
            ),
            st(5, "brachialis", "Brachiale", System::Muscoli, Side::Left),
            st(
                6,
                "brachial fascia",
                "Fascia brachiale",
                System::Muscoli,
                Side::Left,
            ),
            st(
                7,
                "radial nerve",
                "Nervo radiale",
                System::Nervi,
                Side::Left,
            ),
            st(
                8,
                "biceps brachii",
                "Bicipite brachiale",
                System::Muscoli,
                Side::Right,
            ),
        ];
        s[0].layer = 2;
        s[5].layer = 1;
        s[1].mesh = None;
        s[2].parent = Some(StructureId(1));
        s[3].parent = Some(StructureId(1));
        s[1].attachments = vec![Attachment {
            kind: AttachmentKind::Origin,
            mesh: 20,
        }];
        Content {
            structures: s,
            muscles: vec![MuscleCard {
                key: "biceps brachii".into(),
                name_it: "Bicipite brachiale".into(),
                origin_it: vec!["Tubercolo sovraglenoideo".into()],
                antagonists: vec!["triceps brachii".into()],
                ..Default::default()
            }],
            joints: vec![Joint {
                id: "elbow".into(),
                name_it: "Gomito".into(),
                bones: vec!["humerus".into()],
                movements: vec![Movement {
                    id: "elbow_flexion".into(),
                    name_it: "Flessione".into(),
                    agonists: vec!["biceps brachii".into(), "brachialis".into()],
                    antagonists: vec!["triceps brachii".into()],
                    ..Default::default()
                }],
                ..Default::default()
            }],
            ..Default::default()
        }
    }

    pub(crate) fn state() -> AppState {
        let c = Arc::new(content());
        let idx = Arc::new(SearchIndex::build(&c));
        AppState::new(c, idx, Persisted::default())
    }

    #[test]
    fn progress_toast_does_not_overwrite_other_messages() {
        let mut a = state();
        a.progress_toast("Carico", "Carico… 10 %");
        assert_eq!(a.ui.toast.as_ref().unwrap().text, "Carico… 10 %");
        a.progress_toast("Carico", "Carico… 20 %");
        assert_eq!(a.ui.toast.as_ref().unwrap().text, "Carico… 20 %");
        a.toast("Aggiunto ai preferiti");
        a.progress_toast("Carico", "Carico… 30 %");
        assert_eq!(a.ui.toast.as_ref().unwrap().text, "Aggiunto ai preferiti");
        // Once that message has expired, progress shows again.
        a.time += 10.0;
        a.progress_toast("Carico", "Carico… 40 %");
        assert_eq!(a.ui.toast.as_ref().unwrap().text, "Carico… 40 %");
    }

    #[test]
    fn veils_are_fasciae_and_aponeuroses_not_the_tensor_fasciae_latae() {
        let mk = |key: &str| st(0, key, key, System::Muscoli, Side::Left);
        for k in [
            "fascia lata",
            "brachial fascia",
            "palmar aponeurosis",
            "superficial layer of temporal fascia",
            "renal fascia",
            "fibrous pericardium",
            "subcutaneous tissue of thigh",
        ] {
            assert!(is_veiling(&mk(k)), "{k}");
        }
        for k in [
            "tensor fasciae latae",
            "biceps brachii",
            "sclera",
            "subcutaneous olecranon bursa",
        ] {
            assert!(!is_veiling(&mk(k)), "{k}");
        }
    }

    #[test]
    fn default_visibility() {
        let a = state();
        let v = |i| a.vis.effective(StructureId(i));
        assert_eq!(v(0), Visibility::Visible);
        assert_eq!(v(2), Visibility::Visible);
        assert_eq!(v(6), Visibility::Hidden, "fascia hidden by default");
        assert_eq!(v(7), Visibility::Hidden, "nerves off by default");
        assert_eq!(a.vis.max_layer(), 2);
    }

    #[test]
    fn undo_stack_restores_states_in_order() {
        let mut m = VisibilityModel::new(&content());
        assert!(!m.can_undo());
        m.push_undo();
        m.hide(&[StructureId(4)]);
        m.push_undo();
        m.isolate(&[StructureId(2)]);
        assert_eq!(m.effective(StructureId(0)), Visibility::Hidden);
        assert_eq!(m.effective(StructureId(2)), Visibility::Visible);
        assert!(m.undo());
        assert_eq!(m.effective(StructureId(0)), Visibility::Visible);
        assert_eq!(m.effective(StructureId(4)), Visibility::Hidden);
        assert!(m.undo());
        assert_eq!(m.effective(StructureId(4)), Visibility::Visible);
        assert!(!m.undo());
    }

    #[test]
    fn undo_is_bounded_and_skips_noops() {
        let mut m = VisibilityModel::new(&content());
        for _ in 0..(UNDO_LIMIT + 10) {
            m.push_undo();
            m.set_peel(if m.peel() == 0 { 1 } else { 0 });
        }
        assert!(m.undo_depth() <= UNDO_LIMIT);
        let mut m = VisibilityModel::new(&content());
        m.push_undo();
        m.push_undo(); // identical snapshot is not stored twice
        assert_eq!(m.undo_depth(), 1);
        assert!(!m.can_undo(), "nothing changed since the snapshot");
    }

    #[test]
    fn ghost_peel_systems() {
        let mut m = VisibilityModel::new(&content());
        m.ghost_others(&[StructureId(5)]);
        assert_eq!(m.effective(StructureId(5)), Visibility::Visible);
        assert_eq!(m.effective(StructureId(0)), Visibility::Ghost);
        assert_eq!(
            m.effective(StructureId(7)),
            Visibility::Hidden,
            "hidden stays hidden"
        );
        m.show_all();
        m.set_peel(1);
        assert_eq!(m.effective(StructureId(2)), Visibility::Hidden);
        assert_eq!(m.effective(StructureId(5)), Visibility::Visible);
        m.set_peel(99);
        assert_eq!(m.peel(), 2);
        assert_eq!(
            m.effective(StructureId(0)),
            Visibility::Visible,
            "bones last"
        );
        m.set_peel(0);
        m.set_system(System::Nervi, true);
        assert_eq!(m.effective(StructureId(7)), Visibility::Visible);
        m.set_fasciae(true);
        assert_eq!(m.effective(StructureId(6)), Visibility::Visible);
    }

    #[test]
    fn find_and_families() {
        let a = state();
        assert_eq!(a.find_structure("biceps brachii"), Some(StructureId(1)));
        assert_eq!(a.find_structure("biceps brachii|r"), Some(StructureId(8)));
        assert_eq!(a.find_structure("bicipite"), Some(StructureId(1)));
        assert_eq!(a.find_structure("nonexistent"), None);
        // Side-less structure of one key beats left/right copies when no side is asked.
        let mut c2 = content();
        c2.structures.push(st(
            50,
            "paired organ",
            "Organo pari sx",
            System::Organi,
            Side::Left,
        ));
        c2.structures.push(st(
            51,
            "paired organ",
            "Organo pari dx",
            System::Organi,
            Side::Right,
        ));
        c2.structures.push(st(
            52,
            "paired organ",
            "Organo intero",
            System::Organi,
            Side::None,
        ));
        c2.structures.push(st(
            53,
            "single organ",
            "Organo unico",
            System::Organi,
            Side::None,
        ));
        let c2 = Arc::new(c2);
        let idx2 = Arc::new(SearchIndex::build(&c2));
        let a2 = AppState::new(c2, idx2, Persisted::default());
        assert_eq!(a2.find_structure("paired organ"), Some(StructureId(52)));
        assert_eq!(a2.find_structure("paired organ|l"), Some(StructureId(50)));
        // Favourites saved when the organ had a left and a right group.
        let mut a2 = a2;
        for side in [Side::Left, Side::Right] {
            a2.favorites.push(FavoriteRef {
                key: "single organ".into(),
                side,
            });
        }
        assert_eq!(a2.favorite_ids(), vec![StructureId(53)]);
        assert!(a2.is_favorite(StructureId(53)));
        a2.apply(crate::actions::Action::ToggleFavorite(StructureId(53)));
        assert!(a2.favorites.is_empty());
        // English names, and the Latin one even when it says the same.
        a2.set_lang(Lang::En);
        let mut s = a2.content.structure(StructureId(53)).unwrap().clone();
        s.name_en = "Larynx".into();
        s.name_la = "larynx".into();
        assert_eq!(a2.names(&s), ("Larynx".into(), "larynx".into()));
        s.name_la = "Os".into();
        s.side = Side::Left;
        assert_eq!(a2.names(&s), ("Larynx (left)".into(), "Os".into()));
        assert_eq!(a2.plain_names(&s), ("Larynx".into(), "Os".into()));
        // L/R-only keys still resolve to the subject's left.
        assert_eq!(a.find_structure("humerus"), Some(StructureId(0)));
        let t = a.mesh_targets(StructureId(1));
        assert!(t.contains(&StructureId(2)) && t.contains(&StructureId(3)));
        // A head without patches uses its parent's family.
        let f = a.attachment_family(StructureId(2));
        assert!(f.contains(&StructureId(1)));
    }

    #[test]
    fn slots_are_typed() {
        #[derive(Default)]
        struct S(u32);
        let mut s = Slots::default();
        s.get::<S>().0 = 7;
        assert_eq!(s.get::<S>().0, 7);
        assert_eq!(*s.get::<u8>(), 0);
    }
}

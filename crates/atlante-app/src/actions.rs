//! The single entry point through which every screen changes the state.
//!
//! ```ignore
//! app.apply(Action::OpenStructure(id));          // immediately
//! app.queue(Action::Navigate(Screen::Explore));  // after this frame's UI
//! ```

use crate::i18n::{t, tf, Lang};
use crate::settings::FavoriteRef;
use crate::state::{
    AppState, ContextMenu, HistoryEntry, MovementView, Screen, SheetDetent, VisOverride,
};
use crate::theme::ThemePref;
use atlante_core::{Aabb, Role, Side, StructureId, System};
use atlante_render::{Scene, ViewPreset, Visibility};

/// Every state change of the app.
#[derive(Debug, Clone, PartialEq)]
pub enum Action {
    // ---- selection
    /// Replaces the selection with one structure (no camera move). If it
    /// is hidden (its system is off, peeled, hidden) it is made visible —
    /// only it, not its whole system — with a toast; if it is mostly
    /// covered from where the camera is going, the structures in front are
    /// ghosted (auto-reveal, one undo step).
    Select(StructureId),
    /// Adds / removes a structure from the selection (Ctrl+click).
    ToggleSelect(StructureId),
    ClearSelection,
    /// Desktop hover highlight.
    Hover(Option<StructureId>),
    /// Select + go to Esplora + make it visible + frame it + show the card.
    /// What lists, search results and links call.
    OpenStructure(StructureId),
    // ---- camera
    /// Frames the selection (or the visible body when nothing is selected).
    Focus,
    /// Front view framing the visible body.
    ResetView,
    ViewPreset(ViewPreset),
    // ---- visibility (all undoable)
    /// Selection visible, everything else hidden.
    Isolate,
    /// Hides the selection.
    Hide,
    /// Selection visible, everything else ghosted.
    GhostOthers,
    /// Clears hide/isolate/ghost and the peel depth.
    ShowAll,
    Undo,
    ToggleSystem(System),
    SetSystem(System, bool),
    /// Fasciae and aponeuroses (hidden at start: they cover the muscles).
    SetFasciae(bool),
    /// Peel depth: structures with `layer < n` are hidden.
    SetLayer(u8),
    /// "Togli uno strato".
    PeelLayer,
    /// "Rimetti uno strato".
    RestoreLayer,
    /// Origin (red) / insertion (blue) patches of the selection.
    ToggleAttachments,
    SetAttachments(bool),
    // ---- kinesiology
    /// Colours agonists red, synergists yellow, antagonists blue, isolates
    /// them over ghosted bones and frames them.
    ShowMovement {
        joint: String,
        movement: String,
    },
    ClearMovement,
    // ---- library
    ToggleFavorite(StructureId),
    // ---- navigation
    Navigate(Screen),
    /// Back navigation (Android back button, "Indietro").
    Back,
    SetSheet(SheetDetent),
    /// Medium layout: open / close the side panel.
    TogglePanel,
    ToggleLayersPanel,
    OpenContextMenu {
        target: StructureId,
        pos: egui::Pos2,
    },
    CloseContextMenu,
    Toast(String),
    SetSearchQuery(String),
    // ---- settings (persisted)
    SetTheme(ThemePref),
    SetTextScale(f32),
    SetReduceMotion(bool),
    SetLeftHanded(bool),
    SetLang(Lang),
    /// Male or female body.
    SetBody(atlante_core::Body),
    /// `None` = automatic. Applied live: the app rebuilds the scene in the
    /// background (progress in [`AppState::lod_reload`]).
    SetLod(Option<u8>),
    SetRealistic(Option<bool>),
    SetPickGhosts(bool),
    /// Quiz difficulty (0 Base, 1 Intermedio, 2 Avanzato).
    SetQuizLevel(u8),
    SetCheckUpdates(bool),
    /// Do not offer this release again.
    SkipVersion(crate::update::Version),
    /// Looks for a newer release now (also shows a skipped one again).
    CheckUpdates,
}

/// Extra framing context around a focused structure (× its size).
pub(crate) const FOCUS_CONTEXT: f32 = 1.35;
/// Auto-reveal: surface points of the selection tested for occlusion.
pub const REVEAL_SAMPLES: usize = 64;
/// Auto-reveal: share of the facing points that must be covered by opaque
/// structures before the covering ones are ghosted.
pub const REVEAL_MIN_HIDDEN: f32 = 0.5;
/// Framing context (× size) when auto-reveal turns the model round.
pub const REVEAL_TURN_CONTEXT: f32 = 2.2;
const HISTORY_LIMIT: usize = 50;
/// Toast for Isola / Nascondi / Sfuma / Inquadra on a structure that has no
/// mesh in the Z-Anatomy models.
pub const NO_MODEL_TOAST: &str =
    "Senza modello 3D: questa struttura non si può mostrare nella vista";

fn scale_about_center(a: &Aabb, k: f32) -> Aabb {
    if a.is_empty() {
        return *a;
    }
    let c = a.center();
    let h = a.extent() * 0.5 * k;
    Aabb::new(c - h, c + h)
}

impl AppState {
    /// Applies every queued action (called by the shell after the UI pass).
    pub fn apply_pending(&mut self) -> bool {
        if self.pending.is_empty() {
            return false;
        }
        let list = std::mem::take(&mut self.pending);
        for a in list {
            self.apply(a);
        }
        true
    }

    /// Why an action on the selection does nothing in the view.
    fn toast_no_model(&mut self) {
        self.toast(t(NO_MODEL_TOAST));
    }

    /// The reducer.
    pub fn apply(&mut self, action: Action) {
        use Action as A;
        match action {
            A::Select(id) => {
                if self.content.structure(id).is_none() {
                    return;
                }
                self.set_selection(vec![id]);
                if self.movement.is_none() {
                    let targets = self.shown_targets();
                    self.reveal_hidden(&targets);
                }
                self.reveal_pending = true;
            }
            A::ToggleSelect(id) => {
                let mut sel = self.selection.clone();
                let added = if let Some(p) = sel.iter().position(|&s| s == id) {
                    sel.remove(p);
                    false
                } else {
                    sel.push(id);
                    true
                };
                self.set_selection(sel);
                if added && self.movement.is_none() {
                    let mut targets = self.shown_targets();
                    let new = self.mesh_targets(id);
                    targets.retain(|t| new.contains(t));
                    self.reveal_hidden(&targets);
                }
                self.reveal_pending = !self.selection.is_empty();
            }
            A::ClearSelection => {
                self.set_selection(Vec::new());
                self.ui.context_menu = None;
            }
            A::Hover(h) => {
                if self.hover != h {
                    self.hover = h;
                    self.touch_scene();
                }
            }
            A::OpenStructure(id) => {
                if self.content.structure(id).is_none() {
                    return;
                }
                self.push_history();
                self.screen = Screen::Explore;
                self.movement = None;
                self.set_selection(vec![id]);
                let targets = self.shown_targets();
                self.reveal_hidden(&targets);
                self.reveal_pending = true;
                self.reveal_turn = true;
                if self.ui.sheet == SheetDetent::Peek || self.ui.sheet == SheetDetent::Full {
                    self.ui.sheet = SheetDetent::Half;
                }
                self.ui.panel_open = true;
                self.focus_facing(&targets, FOCUS_CONTEXT);
                self.touch_scene();
            }
            A::Focus => {
                if self.selection.is_empty() {
                    self.frame_visible(None);
                } else if !self.selection_has_model() {
                    self.toast_no_model();
                } else {
                    let t = self.selection_targets();
                    self.focus_on(&t, FOCUS_CONTEXT);
                }
            }
            A::ResetView => self.frame_visible(Some(ViewPreset::Front)),
            A::ViewPreset(p) => self.frame_visible(Some(p)),
            A::Isolate => {
                self.reveal_pending = false;
                let t = self.shown_targets();
                if !t.is_empty() && !self.selection_has_model() {
                    self.toast_no_model();
                } else if !t.is_empty() {
                    self.movement = None;
                    self.vis.push_undo();
                    self.vis.isolate(&t);
                    self.touch_scene();
                }
            }
            A::Hide => {
                self.reveal_pending = false;
                let t = self.selection_targets();
                if !t.is_empty() && !self.selection_has_model() {
                    self.toast_no_model();
                } else if !t.is_empty() {
                    self.movement = None;
                    self.vis.push_undo();
                    self.vis.hide(&t);
                    self.set_selection(Vec::new());
                    self.touch_scene();
                }
            }
            A::GhostOthers => {
                self.reveal_pending = false;
                let t = self.shown_targets();
                if !t.is_empty() && !self.selection_has_model() {
                    self.toast_no_model();
                } else if !t.is_empty() {
                    self.movement = None;
                    self.vis.push_undo();
                    self.vis.ghost_others(&t);
                    self.touch_scene();
                }
            }
            A::ShowAll => {
                self.reveal_pending = false;
                self.movement = None;
                self.vis.push_undo();
                self.vis.show_all();
                self.touch_scene();
            }
            A::Undo => {
                // Leaving a movement view counts as one undo step.
                if self.movement.take().is_some() || self.vis.undo() {
                    self.touch_scene();
                } else {
                    self.toast(t("Niente da annullare"));
                }
            }
            A::ToggleSystem(s) => {
                let on = !self.vis.system_on(s);
                self.apply(A::SetSystem(s, on));
            }
            A::SetSystem(s, on) => {
                if self.vis.system_on(s) != on {
                    self.vis.push_undo();
                    self.vis.set_system(s, on);
                    self.touch_scene();
                }
            }
            A::SetFasciae(on) => {
                if self.vis.fasciae_on() != on {
                    self.vis.push_undo();
                    self.vis.set_fasciae(on);
                    self.touch_scene();
                }
            }
            A::SetLayer(n) => {
                let n = n.min(self.vis.max_layer());
                if n != self.vis.peel() {
                    self.vis.push_undo();
                    self.vis.set_peel(n);
                    self.touch_scene();
                }
            }
            A::PeelLayer => {
                let n = self.vis.peel().saturating_add(1);
                if n > self.vis.max_layer() {
                    self.toast(t("Sei già allo strato più profondo"));
                } else {
                    self.apply(A::SetLayer(n));
                }
            }
            A::RestoreLayer => {
                if self.vis.peel() == 0 {
                    self.toast(t("Tutti gli strati sono già visibili"));
                } else {
                    self.apply(A::SetLayer(self.vis.peel() - 1));
                }
            }
            A::ToggleAttachments => {
                let on = !self.attachments;
                self.apply(A::SetAttachments(on));
            }
            A::SetAttachments(on) => {
                if self.attachments != on {
                    self.attachments = on;
                    if on && !self.selection.is_empty() && !self.selection_has_attachments() {
                        self.toast(t("Nessuna inserzione disponibile per questa struttura"));
                    }
                    self.touch_scene();
                }
            }
            A::ShowMovement { joint, movement } => self.show_movement(&joint, &movement),
            A::ClearMovement => {
                if self.movement.take().is_some() {
                    self.touch_scene();
                }
            }
            A::ToggleFavorite(id) => {
                let Some(s) = self.content.structure(id) else {
                    return;
                };
                let r = FavoriteRef {
                    key: s.key.clone(),
                    side: s.side,
                };
                if self.is_favorite(id) {
                    let gone = |f: &FavoriteRef| self.favorite_id(f) == Some(id);
                    let keep = self
                        .favorites
                        .iter()
                        .filter(|f| !gone(f))
                        .cloned()
                        .collect();
                    self.favorites = keep;
                    self.toast(t("Rimosso dai preferiti"));
                } else {
                    self.favorites.push(r);
                    self.toast(t("Aggiunto ai preferiti"));
                }
                self.persist_dirty = true;
            }
            A::Navigate(screen) => {
                if screen != self.screen {
                    self.push_history();
                    self.screen = screen;
                }
                self.ui.context_menu = None;
                self.ui.layers_open = false;
                self.ui.sheet = match screen {
                    Screen::Explore if self.selection.is_empty() => SheetDetent::Peek,
                    Screen::Explore => SheetDetent::Half,
                    _ => SheetDetent::Full,
                };
                self.ui.panel_open = true;
            }
            A::Back => self.back(),
            A::SetSheet(d) => self.ui.sheet = d,
            A::TogglePanel => self.ui.panel_open = !self.ui.panel_open,
            A::ToggleLayersPanel => self.ui.layers_open = !self.ui.layers_open,
            A::OpenContextMenu { target, pos } => {
                if !self.selection.contains(&target) {
                    self.set_selection(vec![target]);
                }
                self.ui.context_menu = Some(ContextMenu { target, pos });
            }
            A::CloseContextMenu => self.ui.context_menu = None,
            A::Toast(t) => self.toast(t),
            A::SetSearchQuery(q) => self.ui.search_query = q,
            A::SetTheme(t) => self.set_setting(|s| s.theme = t),
            A::SetTextScale(x) => self.set_setting(|s| s.text_scale = x),
            A::SetReduceMotion(b) => self.set_setting(|s| s.reduce_motion = b),
            A::SetLeftHanded(b) => self.set_setting(|s| s.left_handed = b),
            A::SetLang(l) => self.set_lang(l),
            A::SetBody(b) => self.set_body(b),
            A::SetLod(l) => self.set_setting(|s| s.lod = l),
            A::SetRealistic(r) => {
                self.set_setting(|s| s.realistic = r);
                self.touch_scene();
            }
            A::SetQuizLevel(l) => self.set_setting(|s| s.quiz_level = l),
            A::SetCheckUpdates(b) => self.set_setting(|s| s.check_updates = b),
            A::SkipVersion(v) => self.set_setting(|s| s.skip_version = Some(v)),
            A::CheckUpdates => {
                self.set_setting(|s| s.skip_version = None);
                self.updates.later = false;
                self.updates.start();
            }
            A::SetPickGhosts(b) => {
                self.set_setting(|s| s.pick_ghosts = b);
                self.touch_scene();
            }
        }
    }

    fn set_setting(&mut self, f: impl FnOnce(&mut crate::settings::Settings)) {
        let before = self.settings.clone();
        f(&mut self.settings);
        self.settings = self.settings.clone().sanitized();
        if self.settings != before {
            self.persist_dirty = true;
        }
    }

    fn set_selection(&mut self, sel: Vec<StructureId>) {
        if sel != self.selection {
            self.selection = sel;
            self.ui.detail_epoch += 1;
            // Auto-reveal belongs to the old selection: drop it, also from
            // the undo history.
            self.reveal_pending = false;
            self.reveal_turn = false;
            self.vis.clear_auto_ghost(true);
            if self.selection.is_empty() {
                self.ui.context_menu = None;
            }
            self.touch_scene();
        }
    }

    /// Makes `targets` visible when they are hidden (only them, not their
    /// system), as one undo step, and says why in a toast.
    fn reveal_hidden(&mut self, targets: &[StructureId]) {
        let hidden: Vec<StructureId> = targets
            .iter()
            .copied()
            .filter(|&t| {
                self.vis.effective(t) == Visibility::Hidden
                    && self.bounds.structures.contains_key(&t)
            })
            .collect();
        if hidden.is_empty() {
            return;
        }
        let off = hidden
            .iter()
            .filter_map(|&t| self.content.structure(t))
            .map(|s| s.system)
            .find(|&sys| !self.vis.system_on(sys));
        self.vis.push_undo();
        self.vis.reveal(targets);
        let msg = match off {
            Some(sys) => tf(
                "{} spento: mostro solo questa struttura",
                &[&t(sys.name_it())],
            ),
            None => t("Era nascosta: ora è visibile").to_owned(),
        };
        self.toast(msg);
        self.touch_scene();
    }

    /// Auto-reveal, run by the app at the end of a frame in which the
    /// selection was set by a list, search, quiz, link or tap: when more
    /// than [`REVEAL_MIN_HIDDEN`] of the selection is covered by opaque
    /// structures as seen from where the camera is going, those structures
    /// are ghosted (only the ones without an explicit Isola / Nascondi /
    /// Sfuma / eye choice). One undo step; cleared by a new selection and
    /// by "Mostra tutto". Returns whether anything changed.
    ///
    /// When the structure was opened from a list ([`Action::OpenStructure`])
    /// the opposite side of the body is tried too, and the camera turns
    /// round when far fewer structures cover it from there (the
    /// supraspinatus is under the trapezius alone seen from behind, under
    /// the clavicle, pectorals and deltoid seen from the front).
    ///
    /// Waits (stays pending) while `scene` is still empty.
    pub fn resolve_auto_reveal(&mut self, scene: &Scene) -> bool {
        if !self.reveal_pending || scene.objects().is_empty() {
            return false;
        }
        self.reveal_pending = false;
        let may_turn = std::mem::take(&mut self.reveal_turn);
        if self.movement.is_some() || self.selection.is_empty() || self.vis.auto_ghost_count() > 0 {
            return false;
        }
        let targets: Vec<StructureId> = self
            .selection_targets()
            .into_iter()
            .filter(|&t| scene.has_mesh(t) && scene.visibility(t) != Visibility::Hidden)
            .collect();
        if targets.is_empty() {
            return false;
        }
        let cam = self.camera.settled();
        let vp = self.view.viewport;
        let region = self
            .view
            .settled_insets(self.ui.sheet, self.ui.panel_open)
            .free_rect(&vp);
        let t0 = std::time::Instant::now();
        let mut occ = scene.occlusion(&cam, &vp, &region, &targets, REVEAL_SAMPLES);
        if occ.samples == 0 || occ.hidden_fraction() <= REVEAL_MIN_HIDDEN {
            return false;
        }
        let mut turned = false;
        if may_turn && occ.occluders.len() > 2 {
            // Same framing from the opposite side; it must be clearly
            // better (the early exit keeps a losing test cheap).
            let a = scale_about_center(&self.bounds.union(&targets), FOCUS_CONTEXT);
            let insets = self.view.settled_insets(self.ui.sheet, self.ui.panel_open);
            let mut alt = cam.clone();
            alt.yaw += std::f32::consts::PI;
            alt.frame_now(&a, &vp, &insets);
            let limit = occ.occluders.len() * 2 / 3;
            let o2 = scene.occlusion_limited(&alt, &vp, &region, &targets, REVEAL_SAMPLES, limit);
            log::debug!(
                "auto-reveal, lato opposto: {}/{} punti coperti, {} strutture{}",
                o2.occluded,
                o2.samples,
                o2.occluders.len(),
                if o2.gave_up { " (abbandonato)" } else { "" }
            );
            if !o2.gave_up && o2.samples * 2 >= occ.samples {
                // A turned view shows more around it: the bones it lies on.
                let wide = scale_about_center(&self.bounds.union(&targets), REVEAL_TURN_CONTEXT);
                self.camera
                    .focus_on_from(&wide, &vp, &insets, alt.yaw, alt.pitch);
                if self.settings.reduce_motion {
                    self.camera.finish_animation();
                }
                occ = o2;
                turned = true;
            }
        }
        log::debug!(
            "auto-reveal: {}/{} punti coperti, {} strutture davanti{}, {:.2} ms",
            occ.occluded,
            occ.samples,
            occ.occluders.len(),
            if turned { " (vista girata)" } else { "" },
            t0.elapsed().as_secs_f64() * 1e3
        );
        if occ.hidden_fraction() <= REVEAL_MIN_HIDDEN {
            return turned;
        }
        let ghost: Vec<StructureId> = occ
            .occluders
            .iter()
            .copied()
            .filter(|&id| self.vis.override_of(id) == VisOverride::Auto)
            .collect();
        if ghost.is_empty() {
            return turned;
        }
        self.vis.push_undo();
        self.vis.set_auto_ghost(&ghost);
        let n = ghost.len();
        let msg = if n == 1 {
            t("Sfumata la struttura che la copriva").to_owned()
        } else {
            tf("Sfumate {} strutture che la coprivano", &[&n])
        };
        // Keep a message set in the same frame (e.g. "Nervi spento: …").
        let text = match &self.ui.toast {
            Some(t) if t.until >= self.time + 2.5 => format!("{} · {msg}", t.text),
            _ => msg,
        };
        self.toast(text);
        self.touch_scene();
        true
    }

    fn push_history(&mut self) {
        let e = HistoryEntry {
            screen: self.screen,
            selection: self.selection.clone(),
        };
        if self.history.last() != Some(&e) {
            self.history.push(e);
            if self.history.len() > HISTORY_LIMIT {
                self.history.remove(0);
            }
        }
    }

    fn back(&mut self) {
        if self.ui.context_menu.take().is_some() || std::mem::take(&mut self.ui.layers_open) {
            return;
        }
        match self.history.pop() {
            Some(e) => {
                self.screen = e.screen;
                self.set_selection(e.selection);
                self.ui.sheet = match self.screen {
                    Screen::Explore if self.selection.is_empty() => SheetDetent::Peek,
                    Screen::Explore => SheetDetent::Half,
                    _ => SheetDetent::Full,
                };
            }
            None if !self.selection.is_empty() => self.set_selection(Vec::new()),
            None => {}
        }
    }

    /// Camera transition framing `ids` (× `context` of their size).
    pub(crate) fn focus_on(&mut self, ids: &[StructureId], context: f32) {
        let a = self.bounds.union(ids);
        if a.is_empty() {
            return;
        }
        let a = scale_about_center(&a, context);
        let (vp, ins) = (
            self.view.viewport,
            self.view.settled_insets(self.ui.sheet, self.ui.panel_open),
        );
        self.camera.focus_on(&a, &vp, &ins);
        if self.settings.reduce_motion {
            self.camera.finish_animation();
        }
    }

    /// Like [`Self::focus_on`], but turns the model when the structure lies
    /// on the far side of the skeleton from the camera (a calf or back
    /// muscle opened from a list while looking at the front).
    pub(crate) fn focus_facing(&mut self, ids: &[StructureId], context: f32) {
        let Some(side) = self.facing_side(ids) else {
            self.focus_on(ids, context);
            return;
        };
        let yaw = self.camera.yaw;
        let looking_from_front = yaw.cos() >= 0.0;
        let want_front = side == ViewPreset::Front;
        if looking_from_front == want_front {
            self.focus_on(ids, context);
            return;
        }
        let a = self.bounds.union(ids);
        if a.is_empty() {
            return;
        }
        let a = scale_about_center(&a, context);
        let (vp, ins) = (
            self.view.viewport,
            self.view.settled_insets(self.ui.sheet, self.ui.panel_open),
        );
        self.camera.set_preset(side, &a, &vp, &ins);
        if self.settings.reduce_motion {
            self.camera.finish_animation();
        }
    }

    /// Front or Back: on which side of the bones at its height a structure
    /// lies (`None` when it is not clearly in front of or behind them).
    pub(crate) fn facing_side(&self, ids: &[StructureId]) -> Option<ViewPreset> {
        let a = self.bounds.union(ids);
        if a.is_empty() {
            return None;
        }
        let c = a.center();
        let mut bones = Aabb::EMPTY;
        for s in &self.content.structures {
            if s.system != System::Ossa || s.mesh.is_none() || ids.contains(&s.id) {
                continue;
            }
            let Some(b) = self.bounds.structures.get(&s.id) else {
                continue;
            };
            if b.min.x <= c.x && c.x <= b.max.x && b.min.y <= c.y && c.y <= b.max.y {
                bones = bones.union(b);
            }
        }
        if bones.is_empty() {
            return None;
        }
        let dz = c.z - bones.center().z;
        let margin = 0.25 * bones.extent().z.max(0.02);
        if dz < -margin {
            Some(ViewPreset::Back)
        } else if dz > margin {
            Some(ViewPreset::Front)
        } else {
            None
        }
    }

    /// Frames everything currently drawn, optionally from a preset.
    pub(crate) fn frame_visible(&mut self, preset: Option<ViewPreset>) {
        let ids: Vec<StructureId> = self
            .content
            .structures
            .iter()
            .filter(|s| s.mesh.is_some() && self.effective_visibility(s) != Visibility::Hidden)
            .map(|s| s.id)
            .collect();
        let mut a = self.bounds.union(&ids);
        if a.is_empty() {
            a = self.bounds.scene;
        }
        if a.is_empty() {
            return;
        }
        let (vp, ins) = (
            self.view.viewport,
            self.view.settled_insets(self.ui.sheet, self.ui.panel_open),
        );
        match preset {
            Some(p) => self.camera.set_preset(p, &a, &vp, &ins),
            None => self.camera.focus_on(&a, &vp, &ins),
        }
        if self.settings.reduce_motion {
            self.camera.finish_animation();
        }
    }

    fn show_movement(&mut self, joint_id: &str, movement_id: &str) {
        let content = self.content.clone();
        let Some(joint) = content.joint(joint_id) else {
            self.toast(t("Movimento non trovato"));
            return;
        };
        let Some(mv) = joint.movements.iter().find(|m| m.id == movement_id) else {
            self.toast(t("Movimento non trovato"));
            return;
        };
        // Side: the side of the current selection, else the subject's left.
        let side = self
            .primary_selection()
            .and_then(|id| content.structure(id))
            .map(|s| s.side)
            .filter(|s| *s != Side::None)
            .unwrap_or(Side::Left);
        let mut roles: Vec<(StructureId, Role)> = Vec::new();
        for (keys, role) in [
            (&mv.agonists, Role::Agonist),
            (&mv.synergists, Role::Synergist),
            (&mv.antagonists, Role::Antagonist),
        ] {
            for key in keys {
                let Some(s) = content.structure_by_key_side(key, side) else {
                    continue;
                };
                for m in content.mesh_descendants(s.id) {
                    if !roles.iter().any(|(i, _)| *i == m.id) {
                        roles.push((m.id, role));
                    }
                }
            }
        }
        let mut frame_ids: Vec<StructureId> = roles.iter().map(|(i, _)| *i).collect();
        for b in &joint.bones {
            if let Some(s) = content.structure_by_key_side(b, side) {
                frame_ids.extend(content.mesh_descendants(s.id).iter().map(|m| m.id));
            }
        }
        self.movement = Some(MovementView {
            joint: joint.id.clone(),
            movement: mv.id.clone(),
            side,
            roles,
        });
        self.screen = Screen::Explore;
        if self.ui.sheet == SheetDetent::Full {
            self.ui.sheet = SheetDetent::Half;
        }
        self.focus_on(&frame_ids, 1.15);
        self.touch_scene();
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::tests::state;
    use atlante_core::glam::Vec3;
    use atlante_render::Visibility as V;

    fn loaded() -> AppState {
        let mut a = state();
        a.bounds.loaded = true;
        for s in &a.content.clone().structures {
            let c = Vec3::new(s.id.0 as f32 * 0.1, 1.0, 0.0);
            a.bounds.structures.insert(
                s.id,
                Aabb::new(c - Vec3::splat(0.05), c + Vec3::splat(0.05)),
            );
        }
        a.bounds.scene = a.bounds.union(a.vis.ids());
        a
    }

    #[test]
    fn select_isolate_undo() {
        let mut a = loaded();
        let rev = a.scene_rev;
        a.apply(Action::Select(StructureId(1)));
        assert_eq!(a.selection, vec![StructureId(1)]);
        assert!(a.scene_rev > rev);
        a.apply(Action::Isolate);
        assert_eq!(
            a.vis.effective(StructureId(2)),
            V::Visible,
            "heads of the group"
        );
        assert_eq!(a.vis.effective(StructureId(0)), V::Hidden);
        a.apply(Action::Undo);
        assert_eq!(a.vis.effective(StructureId(0)), V::Visible);
        a.apply(Action::GhostOthers);
        assert_eq!(a.vis.effective(StructureId(4)), V::Ghost);
        a.apply(Action::ShowAll);
        assert_eq!(a.vis.effective(StructureId(4)), V::Visible);
        a.apply(Action::Hide);
        assert!(a.selection.is_empty());
        assert_eq!(a.vis.effective(StructureId(2)), V::Hidden);
        a.apply(Action::Undo);
        assert_eq!(a.vis.effective(StructureId(2)), V::Visible);
    }

    #[test]
    fn a_structure_without_a_model_is_never_isolated_hidden_or_framed() {
        // The brachialis (5) as a curated muscle with no Z-Anatomy mesh.
        let mut c = crate::state::tests::content();
        c.structures[5].mesh = None;
        let c = std::sync::Arc::new(c);
        let idx = std::sync::Arc::new(atlante_core::SearchIndex::build(&c));
        let mut a = AppState::new(c, idx, Default::default());
        a.bounds.loaded = true;
        for s in &a.content.clone().structures {
            if s.mesh.is_some() {
                let p = Vec3::new(s.id.0 as f32 * 0.1, 1.0, 0.0);
                a.bounds.structures.insert(
                    s.id,
                    Aabb::new(p - Vec3::splat(0.05), p + Vec3::splat(0.05)),
                );
            }
        }
        assert!(!a.has_model(StructureId(5)));
        assert!(
            a.has_model(StructureId(1)),
            "a group with meshed heads has a model"
        );
        assert_eq!(
            a.find_structure("brachialis"),
            Some(StructureId(5)),
            "still found by key"
        );
        a.apply(Action::OpenStructure(StructureId(5)));
        assert_eq!(a.selection, vec![StructureId(5)]);
        assert!(!a.camera.is_animating(), "nothing to frame");
        for act in [
            Action::Isolate,
            Action::GhostOthers,
            Action::Hide,
            Action::Focus,
        ] {
            a.ui.toast = None;
            a.apply(act.clone());
            assert_eq!(
                a.ui.toast.as_ref().map(|t| t.text.as_str()),
                Some(NO_MODEL_TOAST),
                "{act:?}"
            );
            assert!(!a.vis.can_undo(), "{act:?} changed the visibility");
            assert!(!a.camera.is_animating(), "{act:?}");
        }
        assert_eq!(
            a.vis.effective(StructureId(0)),
            V::Visible,
            "nothing hidden around it"
        );
        assert_eq!(
            a.selection,
            vec![StructureId(5)],
            "Nascondi keeps the selection"
        );
    }

    #[test]
    fn toggle_select_and_clear() {
        let mut a = loaded();
        a.apply(Action::ToggleSelect(StructureId(4)));
        a.apply(Action::ToggleSelect(StructureId(5)));
        assert_eq!(a.selection.len(), 2);
        a.apply(Action::ToggleSelect(StructureId(4)));
        assert_eq!(a.selection, vec![StructureId(5)]);
        a.apply(Action::ClearSelection);
        assert!(a.selection.is_empty());
    }

    #[test]
    fn open_structure_reveals_navigates_and_focuses() {
        let mut a = loaded();
        a.apply(Action::Navigate(Screen::Search));
        assert_eq!(a.ui.sheet, SheetDetent::Full);
        a.apply(Action::OpenStructure(StructureId(7))); // a nerve: system off
        assert_eq!(a.screen, Screen::Explore);
        assert_eq!(a.vis.effective(StructureId(7)), V::Visible);
        assert!(a.camera.is_animating());
        assert_eq!(a.ui.sheet, SheetDetent::Half);
        a.apply(Action::Back);
        assert_eq!(a.screen, Screen::Search);
        a.apply(Action::Back);
        assert_eq!(a.screen, Screen::Explore);
    }

    #[test]
    fn movement_roles_and_overlay() {
        let mut a = loaded();
        a.apply(Action::ShowMovement {
            joint: "elbow".into(),
            movement: "elbow_flexion".into(),
        });
        let m = a.movement.clone().expect("movement shown");
        assert_eq!(m.role_of(StructureId(2)), Some(Role::Agonist));
        assert_eq!(m.role_of(StructureId(5)), Some(Role::Agonist));
        assert_eq!(m.role_of(StructureId(4)), Some(Role::Antagonist));
        assert_eq!(m.role_of(StructureId(8)), None, "other side not included");
        let c = a.content.clone();
        let vis = |i: u32| a.effective_visibility(c.structure(StructureId(i)).unwrap());
        assert_eq!(vis(0), V::Ghost, "bones ghosted");
        assert_eq!(vis(2), V::Visible);
        assert_eq!(vis(7), V::Hidden);
        a.apply(Action::Undo); // leaves the movement first
        assert!(a.movement.is_none());
        a.apply(Action::ShowMovement {
            joint: "nope".into(),
            movement: "x".into(),
        });
        assert!(a.movement.is_none());
        assert!(a.ui.toast.is_some());
    }

    #[test]
    fn layers_systems_and_settings() {
        let mut a = loaded();
        a.apply(Action::PeelLayer);
        assert_eq!(a.vis.peel(), 1);
        a.apply(Action::PeelLayer);
        a.apply(Action::PeelLayer); // clamped at max (2)
        assert_eq!(a.vis.peel(), 2);
        a.apply(Action::RestoreLayer);
        assert_eq!(a.vis.peel(), 1);
        a.apply(Action::ToggleSystem(System::Nervi));
        assert!(a.vis.system_on(System::Nervi));
        a.apply(Action::Undo);
        assert!(!a.vis.system_on(System::Nervi));
        assert!(!a.persist_dirty);
        a.apply(Action::SetTextScale(5.0));
        assert_eq!(a.settings.text_scale, 2.0);
        assert!(a.persist_dirty);
        a.apply(Action::ToggleFavorite(StructureId(1)));
        assert!(a.is_favorite(StructureId(1)));
        assert!(
            !a.is_favorite(StructureId(8)),
            "other side is a different favourite"
        );
        a.apply(Action::ToggleFavorite(StructureId(1)));
        assert!(a.favorites.is_empty());
    }

    #[test]
    fn queued_actions_apply_after_frame() {
        let mut a = loaded();
        a.queue(Action::Select(StructureId(4)));
        assert!(a.selection.is_empty());
        assert!(a.apply_pending());
        assert_eq!(a.selection, vec![StructureId(4)]);
        assert!(!a.apply_pending());
    }
}

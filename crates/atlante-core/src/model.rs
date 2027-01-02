//! Domain model: the serde types stored in the `CONTENT ` section of the pack
//! (DESIGN.md §6–7) plus lookup helpers.

use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::fmt;

/// The one join-key normalisation shared by the packer and the app:
/// lower case, trimmed, whitespace runs collapsed to one space, a name fully
/// wrapped in parentheses unwrapped, and a final word `muscle`/`muscles`
/// dropped. `"Biceps brachii muscle"`, `"biceps  brachii"` → `"biceps brachii"`.
pub fn normalize_key(s: &str) -> String {
    let mut t = s.trim();
    if t.starts_with('(') && t.ends_with(')') && t.len() >= 2 {
        t = t[1..t.len() - 1].trim();
    }
    let lower = t.to_lowercase();
    let mut words: Vec<&str> = lower.split_whitespace().collect();
    if words.len() > 1 && matches!(words.last(), Some(&"muscle") | Some(&"muscles")) {
        words.pop();
    }
    words.join(" ")
}

/// Stable identifier of a [`Structure`] inside one pack.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
#[serde(transparent)]
pub struct StructureId(pub u32);

impl fmt::Display for StructureId {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "#{}", self.0)
    }
}

/// Anatomical system a structure belongs to.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, PartialOrd, Ord, Serialize, Deserialize)]
pub enum System {
    Ossa,
    Muscoli,
    Legamenti,
    Nervi,
    Arterie,
    Vene,
    Linfatico,
    Organi,
    /// Skin and surface regions ("Cute/Regioni").
    Regioni,
}

impl System {
    pub const ALL: [System; 9] = [
        System::Ossa,
        System::Muscoli,
        System::Legamenti,
        System::Nervi,
        System::Arterie,
        System::Vene,
        System::Linfatico,
        System::Organi,
        System::Regioni,
    ];

    /// Italian label for the UI.
    pub fn name_it(self) -> &'static str {
        match self {
            System::Ossa => "Ossa",
            System::Muscoli => "Muscoli",
            System::Legamenti => "Legamenti",
            System::Nervi => "Nervi",
            System::Arterie => "Arterie",
            System::Vene => "Vene",
            System::Linfatico => "Linfatico",
            System::Organi => "Organi",
            System::Regioni => "Cute e regioni",
        }
    }

    /// Default tint for the dark theme; also the 3D material albedo
    /// (sRGB, from docs/research/ux.md "System tints").
    pub fn tint(self) -> [u8; 3] {
        match self {
            System::Ossa => [0xE3, 0xD9, 0xC3],
            System::Muscoli => [0xC9, 0x6F, 0x5E],
            System::Legamenti => [0x9F, 0xB7, 0xC4],
            System::Nervi => [0xE6, 0xC4, 0x45],
            System::Arterie => [0xEC, 0x6A, 0x62],
            System::Vene => [0x5B, 0x8F, 0xD9],
            System::Linfatico => [0x7C, 0xC0, 0x8A],
            System::Organi => [0xB8, 0x8B, 0xC9],
            System::Regioni => [0xD9, 0xA9, 0x8C],
        }
    }

    /// Tint for chips and text on light-theme surfaces (sRGB).
    pub fn tint_light(self) -> [u8; 3] {
        match self {
            System::Ossa => [0x7A, 0x6A, 0x45],
            System::Muscoli => [0xA8, 0x44, 0x2F],
            System::Legamenti => [0x4B, 0x6B, 0x7C],
            System::Nervi => [0x7D, 0x64, 0x00],
            System::Arterie => [0xB8, 0x26, 0x1F],
            System::Vene => [0x2B, 0x5F, 0xAE],
            System::Linfatico => [0x2E, 0x7A, 0x45],
            System::Organi => [0x7D, 0x4B, 0x94],
            System::Regioni => [0x9A, 0x5A, 0x38],
        }
    }

    /// [`System::tint`] as linear-ish floats in 0..=1 (plain /255, still sRGB).
    pub fn tint_f32(self) -> [f32; 3] {
        let [r, g, b] = self.tint();
        [r as f32 / 255.0, g as f32 / 255.0, b as f32 / 255.0]
    }
}

impl fmt::Display for System {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.name_it())
    }
}

/// One of the two bodies of the atlas. They share skeleton, muscles and
/// most organs; see [`Structure::body`] and [`Content::for_body`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Body {
    #[default]
    Male,
    Female,
}

impl Body {
    pub const ALL: [Body; 2] = [Body::Male, Body::Female];

    pub fn name_it(self) -> &'static str {
        match self {
            Body::Male => "Maschile",
            Body::Female => "Femminile",
        }
    }

    pub fn other(self) -> Body {
        match self {
            Body::Male => Body::Female,
            Body::Female => Body::Male,
        }
    }
}

/// Body side of a structure. `None` = midline / unpaired.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Side {
    #[default]
    None,
    Left,
    Right,
}

impl Side {
    /// Parses the raw-export side marker (`"l"`, `"r"`, anything else = None).
    pub fn from_raw(s: Option<&str>) -> Side {
        match s.map(str::trim) {
            Some("l") | Some("L") | Some("left") => Side::Left,
            Some("r") | Some("R") | Some("right") => Side::Right,
            _ => Side::None,
        }
    }

    /// Italian adjective (masculine), empty for `None`.
    pub fn name_it(self) -> &'static str {
        match self {
            Side::None => "",
            Side::Left => "sinistro",
            Side::Right => "destro",
        }
    }

    /// Gender-neutral Italian label ("lato sinistro"), empty for `None`.
    /// Used after structure names, whose head noun may be feminine
    /// ("Tibia (lato sinistro)", never "Tibia (sinistro)").
    pub fn label_it(self) -> &'static str {
        match self {
            Side::None => "",
            Side::Left => "lato sinistro",
            Side::Right => "lato destro",
        }
    }

    pub fn opposite(self) -> Side {
        match self {
            Side::None => Side::None,
            Side::Left => Side::Right,
            Side::Right => Side::Left,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum AttachmentKind {
    Origin,
    Insertion,
}

/// An origin/insertion zone drawn with its own mesh.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Attachment {
    pub kind: AttachmentKind,
    /// Index into the pack's MESHTOC.
    pub mesh: u32,
}

/// One anatomical structure (usually one mesh, one side).
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct Structure {
    pub id: StructureId,
    /// Join key: lower-case English base name without side (e.g. `"biceps brachii"`).
    pub key: String,
    pub name_it: String,
    #[serde(default)]
    pub name_la: String,
    #[serde(default)]
    pub name_en: String,
    pub system: System,
    #[serde(default)]
    pub side: Side,
    /// Body region key (e.g. `"arto superiore"`), if known.
    #[serde(default)]
    pub region: Option<String>,
    #[serde(default)]
    pub parent: Option<StructureId>,
    /// Depth for "peel one layer" (0 = most superficial).
    #[serde(default)]
    pub layer: u8,
    /// Index into MESHTOC, if this structure has geometry.
    #[serde(default)]
    pub mesh: Option<u32>,
    #[serde(default)]
    pub attachments: Vec<Attachment>,
    #[serde(default)]
    pub desc_it: Option<String>,
    #[serde(default)]
    pub desc_en: Option<String>,
    /// Attribution of the description text (source + licence).
    #[serde(default)]
    pub desc_source: Option<String>,
    /// Attribution of `desc_en`.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub desc_source_en: Option<String>,
    /// The only body that has it; `None` = both.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub body: Option<Body>,
}

impl Structure {
    /// Italian name with side suffix, e.g. "Bicipite brachiale (lato
    /// sinistro)". The suffix is gender-neutral (see [`Side::label_it`]).
    pub fn display_name_it(&self) -> String {
        match self.side {
            Side::None => self.name_it.clone(),
            s => format!("{} ({})", self.name_it, s.label_it()),
        }
    }

    /// English name with side suffix, e.g. "Hip bone (left)".
    pub fn display_name_en(&self) -> String {
        let base = if self.name_en.trim().is_empty() {
            self.name_it.as_str()
        } else {
            self.name_en.as_str()
        };
        match self.side {
            Side::None => base.to_string(),
            Side::Left => format!("{base} (left)"),
            Side::Right => format!("{base} (right)"),
        }
    }
}

/// Curated muscle card (DESIGN.md §6), keyed by structure key.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct MuscleCard {
    pub key: String,
    pub name_it: String,
    #[serde(default)]
    pub group_it: String,
    #[serde(default)]
    pub origin_it: Vec<String>,
    #[serde(default)]
    pub insertion_it: Vec<String>,
    #[serde(default)]
    pub action_it: Vec<String>,
    #[serde(default)]
    pub innervation_it: String,
    #[serde(default)]
    pub blood_it: String,
    /// Structure keys of antagonist muscles.
    #[serde(default)]
    pub antagonists: Vec<String>,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub notes_it: Option<String>,
}

/// One movement of a joint (kinesiology schema).
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct Movement {
    pub id: String,
    pub name_it: String,
    #[serde(default)]
    pub plane_it: String,
    #[serde(default)]
    pub axis_it: String,
    #[serde(default)]
    pub rom_it: String,
    /// Structure keys.
    #[serde(default)]
    pub agonists: Vec<String>,
    #[serde(default)]
    pub synergists: Vec<String>,
    #[serde(default)]
    pub antagonists: Vec<String>,
    #[serde(default)]
    pub note_it: String,
}

impl Movement {
    /// Role of the muscle `key` in this movement, if it takes part.
    /// If a key is listed under several roles, Agonist wins over Synergist
    /// over Antagonist.
    pub fn role_of(&self, key: &str) -> Option<Role> {
        let has = |v: &Vec<String>| v.iter().any(|k| k.eq_ignore_ascii_case(key));
        if has(&self.agonists) {
            Some(Role::Agonist)
        } else if has(&self.synergists) {
            Some(Role::Synergist)
        } else if has(&self.antagonists) {
            Some(Role::Antagonist)
        } else {
            None
        }
    }
}

#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct Joint {
    pub id: String,
    pub name_it: String,
    #[serde(default)]
    pub type_it: String,
    /// Structure keys of the bones involved.
    #[serde(default)]
    pub bones: Vec<String>,
    /// Structure keys of the capsules, ligaments, discs and labra that
    /// stabilise the joint (passive stabilisers), most important first.
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub ligaments: Vec<String>,
    #[serde(default)]
    pub movements: Vec<Movement>,
}

/// Kinesiological role of a muscle in a movement.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub enum Role {
    Agonist,
    Synergist,
    Antagonist,
}

impl Role {
    pub fn name_it(self) -> &'static str {
        match self {
            Role::Agonist => "Agonista",
            Role::Synergist => "Sinergista",
            Role::Antagonist => "Antagonista",
        }
    }

    /// UI colour from docs/research/ux.md (always paired with icon + text).
    pub fn color(self) -> [u8; 3] {
        match self {
            Role::Agonist => [0xEC, 0x6A, 0x62],
            Role::Synergist => [0xE6, 0xC4, 0x45],
            Role::Antagonist => [0x5B, 0x8F, 0xD9],
        }
    }
}

#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct GlossaryEntry {
    pub term_it: String,
    pub def_it: String,
}

/// Attribution for one data/asset source.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct Credit {
    pub name: String,
    pub license: String,
    #[serde(default)]
    pub url: String,
    #[serde(default)]
    pub attribution: String,
}

/// A movement reference returned by [`Content::movements_for_muscle`].
#[derive(Debug, Clone, Copy)]
pub struct MovementRef<'a> {
    pub joint: &'a Joint,
    pub movement: &'a Movement,
    pub role: Role,
}

/// Everything in the `CONTENT ` section.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct Content {
    #[serde(default)]
    pub structures: Vec<Structure>,
    #[serde(default)]
    pub muscles: Vec<MuscleCard>,
    #[serde(default)]
    pub joints: Vec<Joint>,
    #[serde(default)]
    pub glossary: Vec<GlossaryEntry>,
    #[serde(default)]
    pub credits: Vec<Credit>,
    /// English of the curated Italian texts (muscle cards, joints, glossary,
    /// credits), by the Italian text.
    #[serde(default, skip_serializing_if = "BTreeMap::is_empty")]
    pub english: BTreeMap<String, String>,
}

impl Content {
    /// Calls `f` on every curated text written in Italian.
    fn curated_texts(&mut self, mut f: impl FnMut(&mut String)) {
        for m in &mut self.muscles {
            for s in [
                &mut m.name_it,
                &mut m.group_it,
                &mut m.innervation_it,
                &mut m.blood_it,
            ] {
                f(s);
            }
            let lists = [&mut m.origin_it, &mut m.insertion_it, &mut m.action_it];
            lists.into_iter().flatten().for_each(&mut f);
            m.notes_it.iter_mut().for_each(&mut f);
        }
        for j in &mut self.joints {
            f(&mut j.name_it);
            f(&mut j.type_it);
            for m in &mut j.movements {
                for s in [
                    &mut m.name_it,
                    &mut m.plane_it,
                    &mut m.axis_it,
                    &mut m.rom_it,
                    &mut m.note_it,
                ] {
                    f(s);
                }
            }
        }
        for g in &mut self.glossary {
            f(&mut g.term_it);
            f(&mut g.def_it);
        }
        for c in &mut self.credits {
            f(&mut c.attribution);
        }
    }

    /// The same content with the curated texts in English: the `_it` fields
    /// then hold English (Italian where a translation is missing).
    pub fn in_english(&self) -> Content {
        let mut c = self.clone();
        c.curated_texts(|s| {
            if let Some(en) = self.english.get(s.as_str()) {
                s.clone_from(en);
            }
        });
        c
    }

    /// Curated Italian texts without an English one.
    pub fn untranslated(&self) -> Vec<String> {
        let mut out = std::collections::BTreeSet::new();
        self.clone().curated_texts(|s| {
            if !s.trim().is_empty() && !self.english.contains_key(s.as_str()) {
                out.insert(s.clone());
            }
        });
        out.into_iter().collect()
    }

    /// Whether some structures belong to one body only.
    pub fn has_bodies(&self) -> bool {
        self.structures.iter().any(|s| s.body.is_some())
    }

    /// The atlas of one body: without the structures of the other one and
    /// without whatever refers to them. Ids stay the same.
    pub fn for_body(&self, body: Body) -> Content {
        let mut c = self.clone();
        c.structures.retain(|s| s.body.is_none_or(|b| b == body));
        let ids: std::collections::HashSet<StructureId> =
            c.structures.iter().map(|s| s.id).collect();
        for s in &mut c.structures {
            s.parent = s.parent.filter(|p| ids.contains(p));
        }
        let keys = |c: &Content| -> std::collections::HashSet<String> {
            c.structures
                .iter()
                .map(|s| s.key.to_ascii_lowercase())
                .collect()
        };
        let here = keys(&c);
        // Only keys this body lacks and the other one has.
        let gone: std::collections::HashSet<String> =
            keys(self).difference(&here).cloned().collect();
        let keep = |k: &String| !gone.contains(&k.to_ascii_lowercase());
        c.muscles.retain(|m| keep(&m.key));
        for m in &mut c.muscles {
            m.antagonists.retain(keep);
        }
        for j in &mut c.joints {
            j.ligaments.retain(keep);
            for m in &mut j.movements {
                m.agonists.retain(keep);
                m.synergists.retain(keep);
                m.antagonists.retain(keep);
            }
        }
        c
    }

    /// Structure by id. O(1) when `structures[i].id == i` (what the packer
    /// emits), otherwise falls back to a binary/linear search.
    pub fn structure(&self, id: StructureId) -> Option<&Structure> {
        if let Some(s) = self.structures.get(id.0 as usize) {
            if s.id == id {
                return Some(s);
            }
        }
        // Ids are in order in one body's content too, with gaps.
        match self.structures.binary_search_by_key(&id, |s| s.id) {
            Ok(i) => Some(&self.structures[i]),
            Err(_) => self.structures.iter().find(|s| s.id == id),
        }
    }

    /// All structures sharing `key` (both sides), case-insensitive.
    pub fn structures_by_key(&self, key: &str) -> Vec<&Structure> {
        self.structures
            .iter()
            .filter(|s| s.key.eq_ignore_ascii_case(key))
            .collect()
    }

    /// The structure with `key` on `side`. Falls back to `Side::None` when
    /// asking for a side of an unpaired structure, and — when asking with
    /// `Side::None` (from an unpaired structure, e.g. the diaphragm's
    /// antagonists) for a paired one — to its left, then right, copy.
    pub fn structure_by_key_side(&self, key: &str, side: Side) -> Option<&Structure> {
        let mut unpaired = None;
        let mut paired = None;
        for s in self
            .structures
            .iter()
            .filter(|s| s.key.eq_ignore_ascii_case(key))
        {
            if s.side == side {
                return Some(s);
            }
            match s.side {
                Side::None => unpaired = Some(s),
                Side::Left => paired = Some(s),
                Side::Right => paired = paired.or(Some(s)),
            }
        }
        unpaired.or(if side == Side::None { paired } else { None })
    }

    /// Direct children of `id`.
    pub fn children(&self, id: StructureId) -> impl Iterator<Item = &Structure> + '_ {
        self.structures.iter().filter(move |s| s.parent == Some(id))
    }

    /// Top-level structures (no parent).
    pub fn roots(&self) -> impl Iterator<Item = &Structure> + '_ {
        self.structures.iter().filter(|s| s.parent.is_none())
    }

    pub fn structures_in_system(&self, system: System) -> impl Iterator<Item = &Structure> + '_ {
        self.structures.iter().filter(move |s| s.system == system)
    }

    /// Structures whose region equals `region` (case-insensitive).
    pub fn structures_in_region<'a>(
        &'a self,
        region: &'a str,
    ) -> impl Iterator<Item = &'a Structure> + 'a {
        self.structures.iter().filter(move |s| {
            s.region
                .as_deref()
                .is_some_and(|r| r.eq_ignore_ascii_case(region))
        })
    }

    /// Distinct region names, in first-seen order.
    pub fn regions(&self) -> Vec<&str> {
        let mut out: Vec<&str> = Vec::new();
        for r in self.structures.iter().filter_map(|s| s.region.as_deref()) {
            if !out.contains(&r) {
                out.push(r);
            }
        }
        out
    }

    pub fn muscle_card(&self, key: &str) -> Option<&MuscleCard> {
        self.muscles
            .iter()
            .find(|m| m.key.eq_ignore_ascii_case(key))
    }

    /// Muscle card for a structure: the card of its own key, else the card of
    /// the nearest ancestor that has one (a head/part of a muscle shows the
    /// card of the whole muscle).
    pub fn muscle_card_for(&self, id: StructureId) -> Option<&MuscleCard> {
        self.self_and_ancestors(id)
            .find_map(|s| self.muscle_card(&s.key))
    }

    /// `id` itself followed by its parent chain (nearest first). Stops on a
    /// missing parent and is cycle-safe.
    pub fn self_and_ancestors(&self, id: StructureId) -> impl Iterator<Item = &Structure> + '_ {
        let limit = self.structures.len();
        let mut next = self.structure(id);
        let mut steps = 0usize;
        std::iter::from_fn(move || {
            let cur = next?;
            steps += 1;
            next = if steps > limit {
                None
            } else {
                cur.parent.and_then(|p| self.structure(p))
            };
            Some(cur)
        })
    }

    /// Movements of a structure: those of its own key, else those of the
    /// nearest ancestor whose key takes part in at least one movement.
    pub fn movements_for_structure(&self, id: StructureId) -> Vec<MovementRef<'_>> {
        for s in self.self_and_ancestors(id) {
            let v = self.movements_for_muscle(&s.key);
            if !v.is_empty() {
                return v;
            }
        }
        Vec::new()
    }

    /// `id` and all its descendants that have geometry (for groups without
    /// a mesh, e.g. "biceps brachii" = its two heads). Cycle-safe.
    pub fn mesh_descendants(&self, id: StructureId) -> Vec<&Structure> {
        let mut out = Vec::new();
        let mut seen = std::collections::HashSet::new();
        let mut stack = vec![id];
        while let Some(cur) = stack.pop() {
            if !seen.insert(cur) {
                continue;
            }
            if let Some(s) = self.structure(cur) {
                if s.mesh.is_some() {
                    out.push(s);
                }
            }
            stack.extend(self.children(cur).map(|c| c.id));
        }
        out.sort_by_key(|s| s.id);
        out
    }

    pub fn joint(&self, id: &str) -> Option<&Joint> {
        self.joints.iter().find(|j| j.id == id)
    }

    /// Joints that list `id` (or the nearest ancestor that is listed at
    /// all, e.g. the group of the per-finger capsules) among their
    /// [`Joint::ligaments`].
    pub fn joints_stabilised_by(&self, id: StructureId) -> Vec<&Joint> {
        for s in self.self_and_ancestors(id) {
            let v: Vec<&Joint> = self
                .joints
                .iter()
                .filter(|j| j.ligaments.iter().any(|k| k.eq_ignore_ascii_case(&s.key)))
                .collect();
            if !v.is_empty() {
                return v;
            }
        }
        Vec::new()
    }

    /// Movement by id, with its joint.
    pub fn movement(&self, id: &str) -> Option<(&Joint, &Movement)> {
        self.joints
            .iter()
            .find_map(|j| j.movements.iter().find(|m| m.id == id).map(|m| (j, m)))
    }

    /// Every movement the muscle `key` takes part in, with its role.
    pub fn movements_for_muscle(&self, key: &str) -> Vec<MovementRef<'_>> {
        let mut out = Vec::new();
        for joint in &self.joints {
            for movement in &joint.movements {
                if let Some(role) = movement.role_of(key) {
                    out.push(MovementRef {
                        joint,
                        movement,
                        role,
                    });
                }
            }
        }
        out
    }

    pub fn glossary_term(&self, term: &str) -> Option<&GlossaryEntry> {
        let t = crate::search::normalize(term);
        self.glossary
            .iter()
            .find(|g| crate::search::normalize(&g.term_it) == t)
    }

    /// Consistency checks useful to the packer. Returns human-readable
    /// problems (empty = consistent).
    pub fn validate(&self, mesh_count: Option<usize>) -> Vec<String> {
        use std::collections::HashSet;
        let mut problems = Vec::new();
        let mut ids = HashSet::new();
        let keys: HashSet<String> = self
            .structures
            .iter()
            .map(|s| s.key.to_ascii_lowercase())
            .collect();
        for s in &self.structures {
            if !ids.insert(s.id) {
                problems.push(format!("duplicate structure id {}", s.id));
            }
        }
        for s in &self.structures {
            if let Some(p) = s.parent {
                if !ids.contains(&p) {
                    problems.push(format!("{} '{}': parent {} not found", s.id, s.key, p));
                }
                let of = self.structure(p).and_then(|p| p.body);
                if of.is_some() && of != s.body {
                    problems.push(format!(
                        "{} '{}': parent {} is of one body only",
                        s.id, s.key, p
                    ));
                }
            }
            if let Some(n) = mesh_count {
                let meshes = s
                    .mesh
                    .into_iter()
                    .chain(s.attachments.iter().map(|a| a.mesh));
                for m in meshes {
                    if m as usize >= n {
                        problems.push(format!("{} '{}': mesh {} out of range", s.id, s.key, m));
                    }
                }
            }
        }
        for m in &self.muscles {
            if !keys.contains(&m.key.to_ascii_lowercase()) {
                problems.push(format!(
                    "muscle card '{}': no structure with that key",
                    m.key
                ));
            }
            for a in &m.antagonists {
                if !keys.contains(&a.to_ascii_lowercase()) {
                    problems.push(format!(
                        "muscle card '{}': unknown antagonist '{}'",
                        m.key, a
                    ));
                }
            }
        }
        for j in &self.joints {
            for k in &j.ligaments {
                if !keys.contains(&k.to_ascii_lowercase()) {
                    problems.push(format!("joint '{}': unknown ligament '{}'", j.id, k));
                }
            }
            for mv in &j.movements {
                for k in mv
                    .agonists
                    .iter()
                    .chain(&mv.synergists)
                    .chain(&mv.antagonists)
                {
                    if !keys.contains(&k.to_ascii_lowercase()) {
                        problems.push(format!("movement '{}': unknown muscle '{}'", mv.id, k));
                    }
                }
            }
        }
        problems
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;

    pub(crate) fn structure(
        id: u32,
        key: &str,
        it: &str,
        la: &str,
        en: &str,
        system: System,
        side: Side,
    ) -> Structure {
        Structure {
            id: StructureId(id),
            key: key.into(),
            name_it: it.into(),
            name_la: la.into(),
            name_en: en.into(),
            system,
            side,
            region: None,
            parent: None,
            layer: 0,
            mesh: None,
            attachments: vec![],
            desc_it: None,
            desc_en: None,
            desc_source: None,
            desc_source_en: None,
            body: None,
        }
    }

    /// Small hand-made sample used by several test modules.
    pub(crate) fn sample() -> Content {
        let mut s = vec![
            structure(
                0,
                "upper limb",
                "Arto superiore",
                "Membrum superius",
                "Upper limb",
                System::Regioni,
                Side::None,
            ),
            structure(
                1,
                "biceps brachii",
                "Bicipite brachiale",
                "Musculus biceps brachii",
                "Biceps brachii",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                2,
                "biceps brachii",
                "Bicipite brachiale",
                "Musculus biceps brachii",
                "Biceps brachii",
                System::Muscoli,
                Side::Right,
            ),
            structure(
                3,
                "triceps brachii",
                "Tricipite brachiale",
                "Musculus triceps brachii",
                "Triceps brachii",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                4,
                "triceps surae",
                "Tricipite surale",
                "Musculus triceps surae",
                "Triceps surae",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                5,
                "biceps femoris",
                "Bicipite femorale",
                "Musculus biceps femoris",
                "Biceps femoris",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                6,
                "humerus",
                "Òmero",
                "Humerus",
                "Humerus",
                System::Ossa,
                Side::Left,
            ),
            structure(
                7,
                "levator scapulae",
                "Elevatore della scàpola",
                "Musculus levator scapulae",
                "Levator scapulae",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                8,
                "brachialis",
                "Brachiale",
                "Musculus brachialis",
                "Brachialis",
                System::Muscoli,
                Side::Left,
            ),
            structure(
                9,
                "sternohyoid",
                "Sterno-ioideo",
                "Musculus sternohyoideus",
                "Sternohyoid",
                System::Muscoli,
                Side::None,
            ),
        ];
        for st in s.iter_mut().skip(1) {
            st.region = Some("arto superiore".into());
            st.parent = Some(StructureId(0));
        }
        s[4].region = Some("arto inferiore".into());
        s[5].region = Some("arto inferiore".into());
        s[1].mesh = Some(0);
        s[1].attachments = vec![Attachment {
            kind: AttachmentKind::Origin,
            mesh: 1,
        }];
        Content {
            structures: s,
            muscles: vec![
                MuscleCard {
                    key: "biceps brachii".into(),
                    name_it: "Bicipite brachiale".into(),
                    group_it: "Loggia anteriore del braccio".into(),
                    antagonists: vec!["triceps brachii".into()],
                    ..Default::default()
                },
                MuscleCard {
                    key: "brachialis".into(),
                    name_it: "Brachiale".into(),
                    group_it: "Loggia anteriore del braccio".into(),
                    ..Default::default()
                },
                MuscleCard {
                    key: "triceps surae".into(),
                    name_it: "Tricipite surale".into(),
                    group_it: "Loggia posteriore della gamba".into(),
                    ..Default::default()
                },
            ],
            joints: vec![Joint {
                id: "elbow".into(),
                name_it: "Gomito".into(),
                type_it: "Ginglimo".into(),
                bones: vec!["humerus".into()],
                ligaments: vec![],
                movements: vec![
                    Movement {
                        id: "elbow_flexion".into(),
                        name_it: "Flessione".into(),
                        agonists: vec!["brachialis".into(), "biceps brachii".into()],
                        antagonists: vec!["triceps brachii".into()],
                        ..Default::default()
                    },
                    Movement {
                        id: "elbow_extension".into(),
                        name_it: "Estensione".into(),
                        agonists: vec!["triceps brachii".into()],
                        antagonists: vec!["biceps brachii".into(), "brachialis".into()],
                        ..Default::default()
                    },
                    Movement {
                        id: "forearm_supination".into(),
                        name_it: "Supinazione dell'avambraccio".into(),
                        synergists: vec!["biceps brachii".into()],
                        ..Default::default()
                    },
                ],
            }],
            glossary: vec![GlossaryEntry {
                term_it: "Agonista".into(),
                def_it: "Muscolo principale di un movimento.".into(),
            }],
            english: Default::default(),
            credits: vec![Credit {
                name: "Z-Anatomy".into(),
                license: "CC BY-SA 4.0".into(),
                url: "https://www.z-anatomy.com".into(),
                attribution: "Mesh 3D".into(),
            }],
        }
    }

    #[test]
    fn lookups() {
        let c = sample();
        assert_eq!(c.structure(StructureId(3)).unwrap().key, "triceps brachii");
        assert!(c.structure(StructureId(99)).is_none());
        assert_eq!(c.structures_by_key("Biceps Brachii").len(), 2);
        assert_eq!(
            c.structure_by_key_side("biceps brachii", Side::Right)
                .unwrap()
                .id,
            StructureId(2)
        );
        assert_eq!(
            c.structure_by_key_side("sternohyoid", Side::Left)
                .unwrap()
                .id,
            StructureId(9)
        );
        // Asked without a side (from an unpaired structure): the left copy.
        assert_eq!(
            c.structure_by_key_side("biceps brachii", Side::None)
                .unwrap()
                .side,
            Side::Left
        );
        assert!(c.structure_by_key_side("nonexistent", Side::None).is_none());
        assert_eq!(c.children(StructureId(0)).count(), 9);
        assert_eq!(c.roots().count(), 1);
        assert_eq!(c.structures_in_system(System::Ossa).count(), 1);
        assert_eq!(c.structures_in_region("Arto inferiore").count(), 2);
        assert_eq!(c.regions(), vec!["arto superiore", "arto inferiore"]);
        assert_eq!(
            c.muscle_card_for(StructureId(2)).unwrap().name_it,
            "Bicipite brachiale"
        );
        assert_eq!(c.joint("elbow").unwrap().name_it, "Gomito");
        assert_eq!(c.movement("elbow_extension").unwrap().0.id, "elbow");
        assert!(c.glossary_term("agonista").is_some());
    }

    #[test]
    fn key_normalisation() {
        assert_eq!(normalize_key("Biceps brachii muscle"), "biceps brachii");
        assert_eq!(normalize_key("  biceps   brachii "), "biceps brachii");
        assert_eq!(normalize_key("Multifidus muscles"), "multifidus");
        assert_eq!(
            normalize_key("(Abdominal part of pectoralis major muscle)"),
            "abdominal part of pectoralis major"
        );
        assert_eq!(
            normalize_key("Opponens digiti minimi muscle of hand"),
            "opponens digiti minimi muscle of hand"
        );
        assert_eq!(normalize_key("Muscle"), "muscle");
        assert_eq!(normalize_key("Femur"), "femur");
    }

    #[test]
    fn parent_chain_helpers() {
        let mut c = sample();
        // 10 = group "triceps surae" (no mesh), parent of 4; 11 = a head of
        // biceps (mesh 3) under 1.
        let mut g = structure(
            10,
            "triceps surae group",
            "G",
            "",
            "",
            System::Muscoli,
            Side::Left,
        );
        g.parent = Some(StructureId(0));
        c.structures.push(g);
        let mut head = structure(
            11,
            "long head of biceps brachii",
            "Capo lungo",
            "",
            "",
            System::Muscoli,
            Side::Left,
        );
        head.parent = Some(StructureId(1));
        head.mesh = Some(3);
        c.structures.push(head);
        assert_eq!(
            c.muscle_card_for(StructureId(11)).unwrap().key,
            "biceps brachii"
        );
        let chain: Vec<u32> = c
            .self_and_ancestors(StructureId(11))
            .map(|s| s.id.0)
            .collect();
        assert_eq!(chain, vec![11, 1, 0]);
        assert_eq!(c.movements_for_structure(StructureId(11)).len(), 3);
        assert!(c.movements_for_structure(StructureId(6)).is_empty());
        let d: Vec<u32> = c
            .mesh_descendants(StructureId(1))
            .iter()
            .map(|s| s.id.0)
            .collect();
        assert_eq!(d, vec![1, 11]);
        // Cycle safety.
        c.structures[0].parent = Some(StructureId(11));
        assert!(c.self_and_ancestors(StructureId(11)).count() <= c.structures.len() + 1);
        assert_eq!(c.mesh_descendants(StructureId(0)).len(), 2);
    }

    #[test]
    fn joint_ligaments() {
        let mut c = sample();
        // 10 = group of capsules (no mesh), 11 = one capsule under it.
        let mut g = structure(
            10,
            "articular capsules of elbow",
            "Capsule",
            "",
            "",
            System::Legamenti,
            Side::Left,
        );
        g.parent = Some(StructureId(0));
        c.structures.push(g);
        let mut cap = structure(
            11,
            "articular capsule of elbow joint",
            "Capsula",
            "",
            "",
            System::Legamenti,
            Side::Left,
        );
        cap.parent = Some(StructureId(10));
        cap.mesh = Some(2);
        c.structures.push(cap);
        assert!(c.joints_stabilised_by(StructureId(11)).is_empty());
        c.joints[0].ligaments = vec!["articular capsules of elbow".into()];
        assert!(c.validate(Some(3)).is_empty(), "{:?}", c.validate(Some(3)));
        let j = c.joints_stabilised_by(StructureId(11));
        assert_eq!(j.len(), 1);
        assert_eq!(j[0].id, "elbow");
        // The nearest listed key wins over an ancestor's.
        c.joints.push(Joint {
            id: "other".into(),
            name_it: "Altra".into(),
            ligaments: vec!["Articular capsule of elbow joint".into()],
            ..Default::default()
        });
        let j = c.joints_stabilised_by(StructureId(11));
        assert_eq!(
            j.iter().map(|j| j.id.as_str()).collect::<Vec<_>>(),
            vec!["other"]
        );
        assert!(c.joints_stabilised_by(StructureId(6)).is_empty());
        c.joints[0].ligaments.push("no such ligament".into());
        let p = c.validate(Some(3));
        assert_eq!(p.len(), 1, "{p:?}");
        assert!(p[0].contains("unknown ligament"));
        // Absent in older packs, omitted when empty.
        let j: Joint = serde_json::from_str(r#"{"id":"x","name_it":"X"}"#).unwrap();
        assert!(j.ligaments.is_empty());
        assert!(!serde_json::to_string(&j).unwrap().contains("ligaments"));
    }

    #[test]
    fn lookup_unsorted_ids() {
        let mut c = sample();
        c.structures.reverse();
        assert_eq!(c.structure(StructureId(3)).unwrap().key, "triceps brachii");
        assert_eq!(c.structure(StructureId(0)).unwrap().key, "upper limb");
    }

    #[test]
    fn movements_with_roles() {
        let c = sample();
        let mv = c.movements_for_muscle("biceps brachii");
        let roles: Vec<(&str, Role)> = mv
            .iter()
            .map(|m| (m.movement.id.as_str(), m.role))
            .collect();
        assert_eq!(
            roles,
            vec![
                ("elbow_flexion", Role::Agonist),
                ("elbow_extension", Role::Antagonist),
                ("forearm_supination", Role::Synergist)
            ]
        );
        assert!(c.movements_for_muscle("humerus").is_empty());
    }

    #[test]
    fn each_body_leaves_out_the_other() {
        let mut c = sample();
        assert!(!c.has_bodies());
        assert_eq!(c.for_body(Body::Female), c);
        let key = c.muscles[0].key.clone();
        let n = c.structures.len();
        for s in c.structures.iter_mut().filter(|s| s.key == key) {
            s.body = Some(Body::Male);
        }
        let (m, f) = (c.for_body(Body::Male), c.for_body(Body::Female));
        assert_eq!(m, c);
        assert!(f.structures.len() < n);
        assert!(f.structures.iter().all(|s| s.key != key));
        assert!(f
            .muscles
            .iter()
            .all(|m| m.key != key && !m.antagonists.contains(&key)));
        assert!(f
            .joints
            .iter()
            .flat_map(|j| &j.movements)
            .all(|m| m.role_of(&key).is_none()));
        assert_eq!(f.validate(None), Vec::<String>::new());
        for s in &c.structures {
            assert_eq!(f.structure(s.id).is_some(), s.body.is_none());
        }
        let back: Content = serde_json::from_str(&serde_json::to_string(&c).unwrap()).unwrap();
        assert_eq!(back, c);
    }

    #[test]
    fn validate_finds_problems() {
        let mut c = sample();
        assert!(c.validate(Some(2)).is_empty(), "{:?}", c.validate(Some(2)));
        c.muscles[0].antagonists.push("nonexistent".into());
        c.structures[3].parent = Some(StructureId(1234));
        let p = c.validate(Some(1));
        assert_eq!(p.len(), 3, "{p:?}");
    }

    #[test]
    fn serde_shapes() {
        let c = sample();
        let json = serde_json::to_string(&c).unwrap();
        assert!(json.contains("\"side\":\"left\""));
        assert!(json.contains("\"system\":\"Muscoli\""));
        assert!(json.contains("\"kind\":\"origin\""));
        assert!(json.contains("\"id\":1,"));
        let back: Content = serde_json::from_str(&json).unwrap();
        assert_eq!(back, c);
        // Minimal structure with defaults.
        let s: Structure =
            serde_json::from_str(r#"{"id":5,"key":"x","name_it":"X","system":"Ossa"}"#).unwrap();
        assert_eq!(s.side, Side::None);
        assert_eq!(s.mesh, None);
    }

    #[test]
    fn system_tints_and_names() {
        assert_eq!(System::ALL.len(), 9);
        assert_eq!(System::Muscoli.tint(), [0xC9, 0x6F, 0x5E]);
        assert_eq!(System::Regioni.name_it(), "Cute e regioni");
        assert_eq!(Side::from_raw(Some("l")), Side::Left);
        assert_eq!(Side::from_raw(None), Side::None);
        let st = sample();
        assert_eq!(
            st.structures[1].display_name_it(),
            "Bicipite brachiale (lato sinistro)"
        );
        // Gender-neutral: feminine head nouns stay grammatical.
        let mut tibia = st.structures[1].clone();
        tibia.name_it = "Tibia".into();
        tibia.side = Side::Right;
        assert_eq!(tibia.display_name_it(), "Tibia (lato destro)");
        assert_eq!(Side::None.label_it(), "");
    }
}

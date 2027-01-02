//! Studio — Preferiti | Quiz.
//!
//! * **Preferiti**: the favourite structures, tap to open (select + frame),
//!   remove with an undo bar, designed empty state.
//! * **Quiz**: three types (muscolo evidenziato, azione principale,
//!   antagonista), a region filter, 10 / 20 questions, "Verifica" ->
//!   feedback -> "Avanti", a final score card with the missed items.
//!
//! The question generation, option selection and scoring live in the pure
//! [`logic`] module (std only, deterministic: the pseudo-random generator is
//! seeded from a counter kept in the screen state, so the screenshot mode
//! is reproducible).
//!
//! Difficulty: Base / Intermedio / Avanzato (see [`logic::Level`]), chosen on
//! the start card, Base by default; questions asked earlier in the session are
//! not asked again until the level has nothing new left.
//!
//! Screenshot hook (the only place the app reads this variable): the
//! headless `--shot` mode has no way to tap buttons and `script.rs` has no
//! quiz actions, so `tools/shots-matrix.sh` drives the quiz through the
//! environment variable `ATLANTE_STUDIO_DEMO`, `;`-separated steps
//! (`start:a|b|c`, `level:b|i|a`, `len:20`, `region:<nome>`, `pick:<n>`,
//! `verify`, `next`, `retry`, `new`, `exit`, `tab:quiz|preferiti`,
//! `fav:<chiave>`, `unfav`), run one per frame. It is read once and is
//! completely inert when unset or empty; end users never set it. It can be
//! removed once the script language gets quiz actions.

use crate::actions::Action;
use crate::i18n::{t, tf, Lang};
use crate::state::{AppState, Screen, SheetDetent, StudyTab};
use crate::theme::{self, space, TextSize, Tokens, Weight};
use crate::widgets::{self, ButtonKind, RowSpec};
use atlante_core::{Role, StructureId};
use egui::{pos2, vec2, Align, Align2, CornerRadius, Layout, Sense, Stroke, StrokeKind, Ui};
use egui_phosphor::regular as icon;
use logic::{Level, Muscle, QuizKind, Rng};
use std::collections::HashSet;

// =========================================================================
// Pure quiz logic
// =========================================================================

/// Question generation, option selection and scoring. No UI, no egui, no
/// global state: everything is a function of its arguments.
pub mod logic {
    use crate::i18n::Lang;
    use atlante_core::{Content, Side, StructureId, System};
    use std::collections::{HashMap, HashSet};

    /// splitmix64: tiny, well distributed, deterministic.
    #[derive(Debug, Clone)]
    pub struct Rng(u64);

    impl Rng {
        pub fn new(seed: u64) -> Self {
            Rng(seed)
        }

        pub fn next_u64(&mut self) -> u64 {
            self.0 = self.0.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = self.0;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            z ^ (z >> 31)
        }

        /// Uniform-enough integer in `0..n` (`0` when `n == 0`).
        pub fn below(&mut self, n: usize) -> usize {
            if n == 0 {
                0
            } else {
                (self.next_u64() % n as u64) as usize
            }
        }

        /// Fisher-Yates.
        pub fn shuffle<T>(&mut self, v: &mut [T]) {
            for i in (1..v.len()).rev() {
                let j = self.below(i + 1);
                v.swap(i, j);
            }
        }
    }

    /// Seed of the quiz number `counter` (the counter lives in the state).
    pub fn seed_for(counter: u64) -> u64 {
        Rng::new(counter.wrapping_add(1).wrapping_mul(0xD1B5_4A32_D192_ED03)).next_u64()
    }

    #[derive(Debug, Clone, Copy, PartialEq, Eq, Default)]
    pub enum QuizKind {
        /// "Quale muscolo è evidenziato?" (3D).
        #[default]
        Highlight,
        /// "Qual è l'azione principale?"
        Action,
        /// "Chi è l'antagonista?"
        Antagonist,
    }

    impl QuizKind {
        pub const ALL: [QuizKind; 3] =
            [QuizKind::Highlight, QuizKind::Action, QuizKind::Antagonist];

        pub fn prompt(self) -> &'static str {
            match self {
                QuizKind::Highlight => "Quale muscolo è evidenziato?",
                QuizKind::Action => "Qual è l'azione principale?",
                QuizKind::Antagonist => "Chi è l'antagonista?",
            }
        }
    }

    /// Quiz difficulty. Ordered: each level includes the previous ones.
    #[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash, Default)]
    pub enum Level {
        /// The large, commonly taught muscles.
        #[default]
        Base,
        /// Base plus the rest of the limb and trunk muscles.
        Intermedio,
        /// Everything that has a card and a model.
        Avanzato,
    }

    impl Level {
        pub const ALL: [Level; 3] = [Level::Base, Level::Intermedio, Level::Avanzato];

        pub fn label(self) -> &'static str {
            match self {
                Level::Base => "Base",
                Level::Intermedio => "Intermedio",
                Level::Avanzato => "Avanzato",
            }
        }

        pub fn hint(self) -> &'static str {
            match self {
                Level::Base => "I grandi muscoli superficiali che si studiano per primi.",
                Level::Intermedio => "Aggiunge gli altri muscoli di arti e tronco.",
                Level::Avanzato => "Tutti i muscoli, anche testa, collo e profondi.",
            }
        }
    }

    /// Muscles taught first, by join key (TA2 English name, lower case).
    /// Data alone cannot tell "famous" from "obscure" (the layer and the
    /// number of movements are noisy for small muscles), so Base is this
    /// short curated list; [`classify`] uses the data for the other tiers.
    pub const BASE_KEYS: &[&str] = &[
        "biceps brachii",
        "triceps brachii",
        "deltoid",
        "brachialis",
        "brachioradialis",
        "pronator teres",
        "flexor carpi radialis",
        "flexor carpi ulnaris",
        "palmaris longus",
        "extensor digitorum",
        "supraspinatus",
        "infraspinatus",
        "teres minor",
        "teres major",
        "subscapularis",
        "pectoralis major",
        "pectoralis minor",
        "trapezius",
        "latissimus dorsi",
        "rhomboid major",
        "serratus anterior",
        "erector spinae",
        "rectus abdominis",
        "external abdominal oblique",
        "internal abdominal oblique",
        "transversus abdominis",
        "diaphragm",
        "psoas major",
        "gluteus maximus",
        "gluteus medius",
        "tensor fasciae latae",
        "rectus femoris",
        "vastus lateralis",
        "vastus medialis",
        "vastus intermedius",
        "biceps femoris",
        "semitendinosus",
        "semimembranosus",
        "sartorius",
        "gracilis",
        "adductor longus",
        "gastrocnemius",
        "soleus",
        "tibialis anterior",
        "fibularis longus",
        "sternocleidomastoid",
        "masseter",
        "temporalis",
    ];

    /// Regions whose muscles reach Intermedio (limbs and trunk).
    const LIMB_TRUNK: &[&str] = &[
        "Arto superiore",
        "Arto inferiore",
        "Torace",
        "Dorso",
        "Addome",
    ];

    /// The lowest level at which a muscle appears. Base: the curated list
    /// (it must still be a limb/trunk/head muscle with a real model).
    /// Intermedio: a limb or trunk muscle that is superficial (peel layer 0)
    /// or takes part in at least one kinesiology movement. Avanzato: the rest
    /// (face, eye, larynx, pharynx, pelvic floor, muscles with no movement).
    pub fn classify(key: &str, region: &str, layer: u8, movements: usize) -> Level {
        if BASE_KEYS.contains(&key) {
            Level::Base
        } else if LIMB_TRUNK.contains(&region) && (layer == 0 || movements >= 1) {
            Level::Intermedio
        } else {
            Level::Avanzato
        }
    }

    /// A name in every language (the display follows the name setting).
    #[derive(Debug, Clone, PartialEq, Eq, Default)]
    pub struct Label {
        pub it: String,
        pub la: String,
        /// Empty for the actions, whose `it` already follows the content.
        pub en: String,
    }

    impl Label {
        pub fn new(it: impl Into<String>, la: impl Into<String>) -> Self {
            Label {
                it: it.into(),
                la: la.into(),
                en: String::new(),
            }
        }

        pub fn with_en(mut self, en: impl Into<String>) -> Self {
            self.en = en.into();
            self
        }

        /// The name in `lang`, or the Italian one when it has none.
        pub fn text(&self, lang: Lang) -> &str {
            match lang {
                Lang::En if !self.en.is_empty() => &self.en,
                _ => &self.it,
            }
        }
    }

    /// A muscle that may appear in a quiz: it has a curated card **and**
    /// geometry.
    #[derive(Debug, Clone, PartialEq)]
    pub struct Muscle {
        /// Normalised key (see [`norm_key`]).
        pub key: String,
        pub id: StructureId,
        pub label: Label,
        pub region: String,
        pub group: String,
        /// Non-empty `action_it` entries of the card; the first is the
        /// "main" action.
        pub actions: Vec<String>,
        /// Peel layer of the structure (0 = superficial).
        pub layer: u8,
        /// Kinesiology movements the muscle takes part in.
        pub movements: usize,
        pub level: Level,
    }

    /// One question, fully materialised.
    #[derive(Debug, Clone, PartialEq)]
    pub struct Question {
        pub kind: QuizKind,
        /// Stable identity of what is asked (kind + muscle, or movement), so
        /// a session never asks the same thing twice.
        pub uid: String,
        /// "Qual è l'azione principale?" asks about this muscle.
        pub subject: Option<Label>,
        /// "Chi è l'antagonista?": the movement ("Gomito — Flessione") and its
        /// agonists.
        pub movement: String,
        pub agonists: Vec<Label>,
        pub options: Vec<Label>,
        pub correct: usize,
        /// Structure to isolate and frame in 3D (type a).
        pub target: Option<StructureId>,
        /// Structure opened from the list of missed items.
        pub open: Option<StructureId>,
    }

    impl Question {
        pub fn answer(&self) -> &Label {
            &self.options[self.correct]
        }
    }

    /// Case, accent-agnostic-enough comparison form of a text.
    pub fn norm(s: &str) -> String {
        s.split_whitespace()
            .collect::<Vec<_>>()
            .join(" ")
            .to_lowercase()
    }

    /// Join key: lower case, without the "muscle" suffix some TA2 keys carry.
    pub fn norm_key(k: &str) -> String {
        let k = norm(k);
        k.strip_suffix(" muscle").map(str::to_owned).unwrap_or(k)
    }

    /// Every muscle with a card and a mesh, one per key (the subject's left
    /// side, or the unpaired structure), in structure order.
    pub fn muscle_pool(c: &Content) -> Vec<Muscle> {
        let mut out: Vec<Muscle> = Vec::new();
        let mut seen: HashMap<String, ()> = HashMap::new();
        let mut taking_part: HashMap<String, usize> = HashMap::new();
        for mv in c.joints.iter().flat_map(|j| &j.movements) {
            let mut keys: Vec<String> = mv
                .agonists
                .iter()
                .chain(&mv.synergists)
                .chain(&mv.antagonists)
                .map(|k| norm_key(k))
                .collect();
            keys.sort();
            keys.dedup();
            for k in keys {
                *taking_part.entry(k).or_default() += 1;
            }
        }
        for s in &c.structures {
            if s.system != System::Muscoli || s.side == Side::Right {
                continue;
            }
            let key = norm_key(&s.key);
            if seen.contains_key(&key) {
                continue;
            }
            let Some(card) = c.muscle_card(&s.key) else {
                continue;
            };
            if c.mesh_descendants(s.id).is_empty() {
                continue;
            }
            seen.insert(key.clone(), ());
            let it = if card.name_it.trim().is_empty() {
                s.name_it.clone()
            } else {
                card.name_it.trim().to_owned()
            };
            let region = s.region.clone().unwrap_or_default();
            let movements = taking_part.get(&key).copied().unwrap_or(0);
            out.push(Muscle {
                level: classify(&key, &region, s.layer, movements),
                layer: s.layer,
                movements,
                key,
                id: s.id,
                label: Label::new(it, s.name_la.clone()).with_en(s.name_en.trim()),
                region,
                group: card.group_it.trim().to_owned(),
                actions: card
                    .action_it
                    .iter()
                    .map(|a| a.trim().to_owned())
                    .filter(|a| !a.is_empty())
                    .collect(),
            });
        }
        out
    }

    /// Distinct regions of the pool with their muscle count, alphabetical.
    pub fn regions(pool: &[Muscle], level: Level) -> Vec<(String, usize)> {
        let mut v: Vec<(String, usize)> = Vec::new();
        for m in pool {
            if m.region.is_empty() || m.level > level {
                continue;
            }
            match v.iter_mut().find(|(r, _)| *r == m.region) {
                Some(e) => e.1 += 1,
                None => v.push((m.region.clone(), 1)),
            }
        }
        v.sort_by(|a, b| a.0.cmp(&b.0));
        v
    }

    fn in_region(m: &Muscle, region: Option<&str>) -> bool {
        region.is_none_or(|r| m.region == r)
    }

    /// Picks `n` options (the correct one included, shuffled) without
    /// duplicates. Distractors come from `tiers` in order (most plausible
    /// first; each tier is shuffled), never equal (after [`norm`]) to the
    /// correct answer, to `excluded` or to each other. Returns the options
    /// and the index of the correct one. May return fewer than `n` when the
    /// tiers run dry.
    pub fn choose_options(
        rng: &mut Rng,
        correct: &Label,
        tiers: &[Vec<Label>],
        excluded: &[String],
        n: usize,
    ) -> (Vec<Label>, usize) {
        let correct_norm = norm(&correct.it);
        let mut used: Vec<String> = excluded.to_vec();
        used.push(correct_norm.clone());
        let mut chosen: Vec<Label> = Vec::new();
        'tiers: for tier in tiers {
            let mut t = tier.clone();
            rng.shuffle(&mut t);
            for l in t {
                if chosen.len() + 1 >= n {
                    break 'tiers;
                }
                let k = norm(&l.it);
                if k.is_empty() || used.contains(&k) {
                    continue;
                }
                used.push(k);
                chosen.push(l);
            }
        }
        chosen.push(correct.clone());
        rng.shuffle(&mut chosen);
        let ci = chosen
            .iter()
            .position(|l| norm(&l.it) == correct_norm)
            .unwrap_or(0);
        (chosen, ci)
    }

    /// Italian name without side, heads and parentheses ("Bicipite brachiale
    /// (capo lungo) sinistro" -> "bicipite brachiale").
    pub fn base_name(it: &str) -> String {
        let mut s = String::new();
        let mut depth = 0u32;
        for ch in it.chars() {
            match ch {
                '(' | '[' => depth += 1,
                ')' | ']' => depth = depth.saturating_sub(1),
                c if depth == 0 => s.push(c),
                _ => {}
            }
        }
        let s = norm(&s);
        let cut = [" capo ", " testa "]
            .iter()
            .filter_map(|m| s.find(m))
            .min()
            .unwrap_or(s.len());
        s[..cut]
            .split(' ')
            .filter(|w| {
                !matches!(
                    *w,
                    "sinistro" | "destro" | "sinistra" | "destra" | "left" | "right"
                )
            })
            .collect::<Vec<_>>()
            .join(" ")
    }

    /// `true` when `b` is the same muscle as `a` (other side) or one of its
    /// heads: such a muscle is never a valid distractor.
    pub fn related(a: &Muscle, b: &Muscle) -> bool {
        if a.key == b.key || base_name(&a.label.it) == base_name(&b.label.it) {
            return true;
        }
        let head_of = |x: &str, y: &str| {
            y.strip_prefix(x)
                .and_then(|rest| rest.strip_prefix(' '))
                .is_some_and(|rest| {
                    rest.split(' ')
                        .any(|w| matches!(w, "head" | "caput" | "left" | "right"))
                })
        };
        head_of(&a.key, &b.key) || head_of(&b.key, &a.key)
    }

    /// The muscles of `pool` visible at `level`.
    pub fn at_level(pool: &[Muscle], level: Level) -> Vec<Muscle> {
        pool.iter().filter(|m| m.level <= level).cloned().collect()
    }

    /// Plausibility tiers for a muscle: same card group, same region, all.
    fn tiers_for(
        pool: &[Muscle],
        mi: usize,
        label: impl Fn(&Muscle) -> Option<Label>,
    ) -> Vec<Vec<Label>> {
        let m = &pool[mi];
        let pick = |f: &dyn Fn(&Muscle) -> bool| -> Vec<Label> {
            pool.iter()
                .enumerate()
                .filter(|(i, o)| *i != mi && !related(m, o) && f(o))
                .filter_map(|(_, o)| label(o))
                .collect()
        };
        vec![
            if m.group.is_empty() {
                Vec::new()
            } else {
                pick(&|o| o.group == m.group)
            },
            if m.region.is_empty() {
                Vec::new()
            } else {
                pick(&|o| o.region == m.region)
            },
            pick(&|_| true),
        ]
    }

    /// One antagonist item: a movement, its correct antagonist and agonists.
    #[derive(Debug, Clone, PartialEq)]
    pub struct AntItem {
        pub joint: usize,
        pub movement: usize,
        /// Index in the pool of the correct antagonist.
        pub antagonist: usize,
        /// Pool indexes of the agonists of the movement.
        pub agonists: Vec<usize>,
    }

    fn key_index(pool: &[Muscle]) -> HashMap<&str, usize> {
        pool.iter()
            .enumerate()
            .map(|(i, m)| (m.key.as_str(), i))
            .collect()
    }

    /// Every (movement, antagonist) pair of the kinesiology data whose
    /// muscles are eligible; with a region filter the antagonist must belong
    /// to it.
    pub fn antagonist_items(c: &Content, pool: &[Muscle], region: Option<&str>) -> Vec<AntItem> {
        let idx = key_index(pool);
        let find = |keys: &[String]| -> Vec<usize> {
            let mut v: Vec<usize> = Vec::new();
            for k in keys {
                if let Some(&i) = idx.get(norm_key(k).as_str()) {
                    if !v.contains(&i) {
                        v.push(i);
                    }
                }
            }
            v
        };
        let mut out = Vec::new();
        for (ji, j) in c.joints.iter().enumerate() {
            for (mi, mv) in j.movements.iter().enumerate() {
                let ags = find(&mv.agonists);
                if ags.is_empty() {
                    continue;
                }
                for ant in find(&mv.antagonists) {
                    if in_region(&pool[ant], region) && !ags.contains(&ant) {
                        out.push(AntItem {
                            joint: ji,
                            movement: mi,
                            antagonist: ant,
                            agonists: ags.clone(),
                        });
                    }
                }
            }
        }
        out
    }

    /// How many questions of `kind` can be generated with this filter.
    pub fn available(
        c: &Content,
        pool: &[Muscle],
        kind: QuizKind,
        region: Option<&str>,
        level: Level,
    ) -> usize {
        let pool = &at_level(pool, level)[..];
        match kind {
            QuizKind::Highlight => pool.iter().filter(|m| in_region(m, region)).count(),
            QuizKind::Action => pool
                .iter()
                .filter(|m| in_region(m, region) && !m.actions.is_empty())
                .count(),
            QuizKind::Antagonist => antagonist_items(c, pool, region).len(),
        }
    }

    /// Options per question.
    pub const OPTIONS: usize = 4;

    /// Generates up to `len` distinct questions. Deterministic for a given
    /// `rng` state and content.
    pub fn generate(
        c: &Content,
        pool: &[Muscle],
        kind: QuizKind,
        region: Option<&str>,
        len: usize,
        rng: &mut Rng,
    ) -> Vec<Question> {
        generate_at(
            c,
            pool,
            kind,
            region,
            Level::Avanzato,
            len,
            &HashSet::new(),
            rng,
        )
    }

    /// Identity of an antagonist question.
    pub fn antagonist_uid(movement_id: &str, key: &str) -> String {
        format!("Antagonist:{movement_id}:{key}")
    }

    /// Identity of a muscle question of `kind`.
    pub fn uid_of(kind: QuizKind, key: &str) -> String {
        format!("{kind:?}:{key}")
    }

    /// Like [`generate`], restricted to `level` (muscles, distractors and
    /// the agonists of antagonist items all come from it) and skipping every
    /// question whose `uid` is in `exclude`.
    #[allow(clippy::too_many_arguments)]
    pub fn generate_at(
        c: &Content,
        full_pool: &[Muscle],
        kind: QuizKind,
        region: Option<&str>,
        level: Level,
        len: usize,
        exclude: &HashSet<String>,
        rng: &mut Rng,
    ) -> Vec<Question> {
        let sub = at_level(full_pool, level);
        let pool = &sub[..];
        let mut out = Vec::new();
        match kind {
            QuizKind::Highlight | QuizKind::Action => {
                let mut items: Vec<usize> = (0..pool.len())
                    .filter(|&i| {
                        in_region(&pool[i], region)
                            && (kind == QuizKind::Highlight || !pool[i].actions.is_empty())
                            && !exclude.contains(&uid_of(kind, &pool[i].key))
                    })
                    .collect();
                rng.shuffle(&mut items);
                for mi in items {
                    if out.len() >= len {
                        break;
                    }
                    let m = &pool[mi];
                    let q = if kind == QuizKind::Highlight {
                        let tiers = tiers_for(pool, mi, |o| Some(o.label.clone()));
                        let (options, correct) =
                            choose_options(rng, &m.label, &tiers, &[], OPTIONS);
                        Question {
                            kind,
                            uid: uid_of(kind, &m.key),
                            subject: None,
                            movement: String::new(),
                            agonists: Vec::new(),
                            options,
                            correct,
                            target: Some(m.id),
                            open: Some(m.id),
                        }
                    } else {
                        let tiers = tiers_for(pool, mi, |o| {
                            o.actions.first().map(|a| Label::new(a.clone(), ""))
                        });
                        let own: Vec<String> = m.actions.iter().map(|a| norm(a)).collect();
                        let correct_label = Label::new(m.actions[0].clone(), "");
                        let (options, correct) =
                            choose_options(rng, &correct_label, &tiers, &own, OPTIONS);
                        Question {
                            kind,
                            uid: uid_of(kind, &m.key),
                            subject: Some(m.label.clone()),
                            movement: String::new(),
                            agonists: Vec::new(),
                            options,
                            correct,
                            target: None,
                            open: Some(m.id),
                        }
                    };
                    if q.options.len() >= 2 {
                        out.push(q);
                    }
                }
            }
            QuizKind::Antagonist => {
                let mut items = antagonist_items(c, pool, region);
                items.retain(|it| {
                    !exclude.contains(&antagonist_uid(
                        &c.joints[it.joint].movements[it.movement].id,
                        &pool[it.antagonist].key,
                    ))
                });
                rng.shuffle(&mut items);
                let idx = key_index(pool);
                for it in items {
                    if out.len() >= len {
                        break;
                    }
                    let joint = &c.joints[it.joint];
                    let mv = &joint.movements[it.movement];
                    let ant = &pool[it.antagonist];
                    // Muscles that take part in this movement can never be
                    // distractors.
                    let excluded: Vec<String> = mv
                        .agonists
                        .iter()
                        .chain(&mv.synergists)
                        .chain(&mv.antagonists)
                        .filter_map(|k| idx.get(norm_key(k).as_str()))
                        .map(|&i| norm(&pool[i].label.it))
                        .collect();
                    let excluded_keys: Vec<String> = mv
                        .agonists
                        .iter()
                        .chain(&mv.synergists)
                        .chain(&mv.antagonists)
                        .map(|k| norm_key(k))
                        .collect();
                    let ok = |m: &Muscle| !excluded_keys.contains(&m.key) && !related(ant, m);
                    // Tier 0: muscles of the other movements of the same joint.
                    let mut joint_keys: Vec<usize> = Vec::new();
                    for (oi, other) in joint.movements.iter().enumerate() {
                        if oi == it.movement {
                            continue;
                        }
                        for k in other
                            .agonists
                            .iter()
                            .chain(&other.synergists)
                            .chain(&other.antagonists)
                        {
                            if let Some(&i) = idx.get(norm_key(k).as_str()) {
                                if ok(&pool[i]) && !joint_keys.contains(&i) {
                                    joint_keys.push(i);
                                }
                            }
                        }
                    }
                    let lab = |i: usize| pool[i].label.clone();
                    let tiers = vec![
                        joint_keys.iter().map(|&i| lab(i)).collect::<Vec<_>>(),
                        pool.iter()
                            .enumerate()
                            .filter(|(_, m)| {
                                ok(m) && !ant.region.is_empty() && m.region == ant.region
                            })
                            .map(|(i, _)| lab(i))
                            .collect(),
                        pool.iter()
                            .enumerate()
                            .filter(|(_, m)| ok(m))
                            .map(|(i, _)| lab(i))
                            .collect(),
                    ];
                    let (options, correct) =
                        choose_options(rng, &ant.label, &tiers, &excluded, OPTIONS);
                    if options.len() < 2 {
                        continue;
                    }
                    out.push(Question {
                        kind,
                        uid: antagonist_uid(&mv.id, &ant.key),
                        subject: None,
                        movement: format!("{} — {}", joint.name_it, mv.name_it),
                        agonists: it.agonists.iter().take(3).map(|&i| lab(i)).collect(),
                        options,
                        correct,
                        target: None,
                        open: Some(ant.id),
                    });
                }
            }
        }
        out
    }

    /// Number of correct answers (`None` = unanswered = wrong).
    pub fn score(questions: &[Question], answers: &[Option<usize>]) -> usize {
        questions
            .iter()
            .zip(answers)
            .filter(|(q, a)| **a == Some(q.correct))
            .count()
    }

    /// Indexes of the questions answered wrongly or not at all.
    pub fn missed(questions: &[Question], answers: &[Option<usize>]) -> Vec<usize> {
        (0..questions.len())
            .filter(|&i| answers.get(i).copied().flatten() != Some(questions[i].correct))
            .collect()
    }

    /// Whole-number percentage (0 for an empty quiz).
    pub fn percent(correct: usize, total: usize) -> u32 {
        (correct * 100 + total / 2)
            .checked_div(total)
            .map_or(0, |p| p as u32)
    }

    #[cfg(test)]
    mod tests {
        use super::*;
        use atlante_core::{Joint, Movement, MuscleCard, Structure};
        use std::collections::HashSet;

        fn st(id: u32, key: &str, it: &str, side: Side, mesh: bool, region: &str) -> Structure {
            Structure {
                id: StructureId(id),
                key: key.into(),
                name_it: it.into(),
                name_la: format!("Musculus {key}"),
                name_en: key.into(),
                system: System::Muscoli,
                side,
                region: Some(region.into()),
                parent: None,
                layer: 0,
                mesh: mesh.then_some(id),
                attachments: vec![],
                desc_it: None,
                desc_en: None,
                desc_source: None,
                desc_source_en: None,
                body: None,
            }
        }

        fn card(key: &str, it: &str, group: &str, actions: &[&str]) -> MuscleCard {
            MuscleCard {
                key: key.into(),
                name_it: it.into(),
                group_it: group.into(),
                action_it: actions.iter().map(|s| s.to_string()).collect(),
                ..Default::default()
            }
        }

        /// Eight upper-limb muscles (one without mesh, one without card, one
        /// right-hand duplicate) and two lower-limb ones.
        pub(crate) fn content() -> Content {
            let up = "Arto superiore";
            let lo = "Arto inferiore";
            let structures = vec![
                st(0, "biceps brachii muscle", "Bicipite", Side::Left, true, up),
                st(
                    1,
                    "biceps brachii muscle",
                    "Bicipite",
                    Side::Right,
                    true,
                    up,
                ),
                st(2, "triceps brachii", "Tricipite", Side::Left, true, up),
                st(3, "brachialis", "Brachiale", Side::Left, true, up),
                st(4, "deltoid", "Deltoide", Side::Left, true, up),
                st(5, "brachioradialis", "Brachioradiale", Side::Left, true, up),
                st(6, "no mesh muscle", "Senza mesh", Side::Left, false, up),
                st(7, "no card muscle", "Senza scheda", Side::Left, true, up),
                st(
                    8,
                    "coracobrachialis",
                    "Coracobrachiale",
                    Side::Left,
                    true,
                    up,
                ),
                st(
                    9,
                    "pronator teres",
                    "Pronatore rotondo",
                    Side::Left,
                    true,
                    up,
                ),
                st(10, "quadriceps", "Quadricipite", Side::Left, true, lo),
                st(11, "hamstrings", "Ischiocrurali", Side::Left, true, lo),
            ];
            let g = "Loggia del braccio";
            let muscles = vec![
                card(
                    "biceps brachii muscle",
                    "Bicipite brachiale",
                    g,
                    &["Flette il gomito", "Supina l'avambraccio"],
                ),
                card(
                    "triceps brachii",
                    "Tricipite brachiale",
                    g,
                    &["Estende il gomito"],
                ),
                card("brachialis", "Brachiale", g, &["Flette il gomito"]),
                card("deltoid", "Deltoide", "Spalla", &["Abduce il braccio"]),
                card(
                    "brachioradialis",
                    "Brachioradiale",
                    "Avambraccio",
                    &["Flette il gomito a avambraccio in semipronazione"],
                ),
                card("no mesh muscle", "Senza mesh", g, &["Niente"]),
                card(
                    "coracobrachialis",
                    "Coracobrachiale",
                    g,
                    &["Adduce il braccio"],
                ),
                card(
                    "pronator teres",
                    "Pronatore rotondo",
                    "Avambraccio",
                    &["Pronazione dell'avambraccio"],
                ),
                card(
                    "quadriceps",
                    "Quadricipite femorale",
                    "Coscia",
                    &["Estende il ginocchio"],
                ),
                card(
                    "hamstrings",
                    "Ischiocrurali",
                    "Coscia",
                    &["Flette il ginocchio"],
                ),
            ];
            let mv = |id: &str, name: &str, ag: &[&str], sy: &[&str], an: &[&str]| Movement {
                id: id.into(),
                name_it: name.into(),
                agonists: ag.iter().map(|s| s.to_string()).collect(),
                synergists: sy.iter().map(|s| s.to_string()).collect(),
                antagonists: an.iter().map(|s| s.to_string()).collect(),
                ..Default::default()
            };
            let joints = vec![
                Joint {
                    id: "elbow".into(),
                    name_it: "Gomito".into(),
                    movements: vec![
                        mv(
                            "elbow_flexion",
                            "Flessione",
                            &["biceps brachii"],
                            &["brachialis"],
                            &["triceps brachii"],
                        ),
                        mv(
                            "elbow_extension",
                            "Estensione",
                            &["triceps brachii"],
                            &[],
                            &["biceps brachii", "brachialis"],
                        ),
                        mv(
                            "forearm_pronation",
                            "Pronazione",
                            &["pronator teres"],
                            &[],
                            &[],
                        ),
                    ],
                    ..Default::default()
                },
                Joint {
                    id: "knee".into(),
                    name_it: "Ginocchio".into(),
                    movements: vec![mv(
                        "knee_ext",
                        "Estensione",
                        &["quadriceps"],
                        &[],
                        &["hamstrings"],
                    )],
                    ..Default::default()
                },
            ];
            Content {
                structures,
                muscles,
                joints,
                ..Default::default()
            }
        }

        #[test]
        fn rng_is_deterministic_and_bounded() {
            let mut a = Rng::new(seed_for(7));
            let mut b = Rng::new(seed_for(7));
            let xs: Vec<u64> = (0..16).map(|_| a.next_u64()).collect();
            let ys: Vec<u64> = (0..16).map(|_| b.next_u64()).collect();
            assert_eq!(xs, ys);
            assert_ne!(seed_for(7), seed_for(8));
            let mut r = Rng::new(1);
            assert_eq!(r.below(0), 0);
            assert!((0..1000).all(|_| r.below(5) < 5));
            let mut v: Vec<u32> = (0..50).collect();
            r.shuffle(&mut v);
            let mut s = v.clone();
            s.sort();
            assert_eq!(s, (0..50).collect::<Vec<_>>(), "a permutation");
            assert_ne!(v, s, "actually shuffled");
        }

        #[test]
        fn pool_needs_card_and_mesh_and_dedups_sides() {
            let c = content();
            let p = muscle_pool(&c);
            let keys: Vec<&str> = p.iter().map(|m| m.key.as_str()).collect();
            assert!(
                keys.contains(&"biceps brachii"),
                "suffix stripped: {keys:?}"
            );
            assert_eq!(keys.iter().filter(|k| **k == "biceps brachii").count(), 1);
            assert!(!keys.contains(&"no mesh muscle"));
            assert!(!keys.contains(&"no card muscle"));
            assert_eq!(p.len(), 9);
            assert_eq!(p[0].id, StructureId(0), "left side kept");
            let r = regions(&p, Level::Avanzato);
            assert_eq!(
                r,
                vec![
                    ("Arto inferiore".to_string(), 2),
                    ("Arto superiore".to_string(), 7)
                ]
            );
        }

        #[test]
        fn choose_options_has_no_duplicates() {
            let mut rng = Rng::new(3);
            let correct = Label::new("Alfa", "");
            let tier = |xs: &[&str]| xs.iter().map(|s| Label::new(*s, "")).collect::<Vec<_>>();
            let tiers = vec![
                tier(&["Beta", "beta ", "Alfa", "Gamma"]),
                tier(&["Delta", "Gamma", "Eps"]),
            ];
            for seed in 0..50 {
                let mut r = Rng::new(seed);
                let (opts, ci) = choose_options(&mut r, &correct, &tiers, &["eps".to_string()], 4);
                assert_eq!(opts.len(), 4);
                assert_eq!(opts[ci].it, "Alfa");
                let mut n: Vec<String> = opts.iter().map(|o| norm(&o.it)).collect();
                n.sort();
                n.dedup();
                assert_eq!(n.len(), 4, "{opts:?}");
                assert!(!opts.iter().any(|o| norm(&o.it) == "eps"), "excluded");
            }
            // Short pool: fewer options, still containing the answer.
            let (opts, ci) = choose_options(&mut rng, &correct, &[tier(&["Beta"])], &[], 4);
            assert_eq!(opts.len(), 2);
            assert_eq!(opts[ci].it, "Alfa");
        }

        #[test]
        fn tier_order_prefers_same_group() {
            let c = content();
            let p = muscle_pool(&c);
            let mi = p.iter().position(|m| m.key == "triceps brachii").unwrap();
            let tiers = tiers_for(&p, mi, |o| Some(o.label.clone()));
            // Same group "Loggia del braccio": bicipite, brachiale, coracobrachiale.
            assert_eq!(tiers[0].len(), 3);
            assert!(tiers[0].iter().all(|l| [
                "Bicipite brachiale",
                "Brachiale",
                "Coracobrachiale"
            ]
            .contains(&l.it.as_str())));
            assert_eq!(tiers[2].len(), p.len() - 1);
        }

        #[test]
        fn highlight_questions() {
            let c = content();
            let p = muscle_pool(&c);
            let qs = generate(
                &c,
                &p,
                QuizKind::Highlight,
                None,
                5,
                &mut Rng::new(seed_for(1)),
            );
            assert_eq!(qs.len(), 5);
            let mut targets: Vec<_> = qs.iter().map(|q| q.target.unwrap()).collect();
            targets.sort();
            targets.dedup();
            assert_eq!(targets.len(), 5, "no repeated muscle");
            for q in &qs {
                assert_eq!(q.options.len(), OPTIONS);
                let m = p.iter().find(|m| Some(m.id) == q.target).unwrap();
                assert_eq!(q.answer(), &m.label);
            }
            // Region filter.
            let lo = generate(
                &c,
                &p,
                QuizKind::Highlight,
                Some("Arto inferiore"),
                10,
                &mut Rng::new(1),
            );
            assert_eq!(lo.len(), 2, "capped to the pool");
            assert!(
                lo.iter().all(|q| q.options.len() == OPTIONS),
                "distractors come from other regions"
            );
        }

        #[test]
        fn action_questions_never_offer_the_muscles_other_actions() {
            let c = content();
            let p = muscle_pool(&c);
            for seed in 0..40 {
                let qs = generate(&c, &p, QuizKind::Action, None, 20, &mut Rng::new(seed));
                assert!(!qs.is_empty());
                for q in qs {
                    let subject = q.subject.clone().unwrap();
                    let m = p.iter().find(|m| m.label == subject).unwrap();
                    assert_eq!(q.answer().it, m.actions[0]);
                    for (i, o) in q.options.iter().enumerate() {
                        if i != q.correct {
                            assert!(
                                !m.actions.iter().any(|a| norm(a) == norm(&o.it)),
                                "{} offered for {}",
                                o.it,
                                subject.it
                            );
                        }
                    }
                    let mut n: Vec<String> = q.options.iter().map(|o| norm(&o.it)).collect();
                    n.sort();
                    let len = n.len();
                    n.dedup();
                    assert_eq!(n.len(), len);
                }
            }
        }

        #[test]
        fn antagonist_items_and_questions() {
            let c = content();
            let p = muscle_pool(&c);
            let items = antagonist_items(&c, &p, None);
            // flexion: triceps; extension: biceps, brachialis; knee: hamstrings.
            assert_eq!(items.len(), 4);
            assert_eq!(antagonist_items(&c, &p, Some("Arto inferiore")).len(), 1);
            assert_eq!(
                available(&c, &p, QuizKind::Antagonist, None, Level::Avanzato),
                4
            );
            for seed in 0..30 {
                let qs = generate(&c, &p, QuizKind::Antagonist, None, 10, &mut Rng::new(seed));
                assert_eq!(qs.len(), 4);
                for q in &qs {
                    assert!(q.movement.contains('—'));
                    assert!(!q.agonists.is_empty());
                    let ans = &q.answer().it;
                    for (i, o) in q.options.iter().enumerate() {
                        assert!(!q.agonists.contains(o), "agonist offered as option");
                        if i != q.correct {
                            assert_ne!(&o.it, ans);
                        }
                    }
                    // Antagonists of the movement are the only valid answers.
                    let valid = [
                        ("Gomito — Flessione", vec!["Tricipite brachiale"]),
                        (
                            "Gomito — Estensione",
                            vec!["Bicipite brachiale", "Brachiale"],
                        ),
                        ("Ginocchio — Estensione", vec!["Ischiocrurali"]),
                    ];
                    let v = valid.iter().find(|(m, _)| *m == q.movement).unwrap();
                    assert!(v.1.contains(&ans.as_str()), "{} -> {}", q.movement, ans);
                    // Wrong options are never other antagonists of that movement.
                    for (i, o) in q.options.iter().enumerate() {
                        if i != q.correct {
                            assert!(
                                !v.1.contains(&o.it.as_str()),
                                "{} offered in {}",
                                o.it,
                                q.movement
                            );
                        }
                    }
                }
            }
        }

        #[test]
        fn generation_is_reproducible() {
            let c = content();
            let p = muscle_pool(&c);
            for kind in QuizKind::ALL {
                let a = generate(&c, &p, kind, None, 6, &mut Rng::new(seed_for(5)));
                let b = generate(&c, &p, kind, None, 6, &mut Rng::new(seed_for(5)));
                assert_eq!(a, b, "{kind:?}");
                let d = generate(&c, &p, kind, None, 6, &mut Rng::new(seed_for(6)));
                assert_ne!(a, d, "{kind:?}: another counter, another quiz");
            }
        }

        #[test]
        fn scoring() {
            let c = content();
            let p = muscle_pool(&c);
            let qs = generate(&c, &p, QuizKind::Highlight, None, 4, &mut Rng::new(2));
            let mut answers: Vec<Option<usize>> = qs.iter().map(|q| Some(q.correct)).collect();
            assert_eq!(score(&qs, &answers), 4);
            assert!(missed(&qs, &answers).is_empty());
            answers[1] = Some((qs[1].correct + 1) % qs[1].options.len());
            answers[3] = None;
            assert_eq!(score(&qs, &answers), 2);
            assert_eq!(missed(&qs, &answers), vec![1, 3]);
            assert_eq!(percent(2, 4), 50);
            assert_eq!(percent(7, 10), 70);
            assert_eq!(percent(1, 3), 33);
            assert_eq!(percent(0, 0), 0);
        }

        fn real_content() -> Option<Content> {
            let path =
                std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../assets/atlante.pack");
            atlante_core::Pack::read_file(&path).ok()?.content().ok()
        }

        fn level_of(p: &[Muscle], key: &str) -> Level {
            p.iter()
                .find(|m| m.key == key)
                .unwrap_or_else(|| panic!("{key} not in pool"))
                .level
        }

        #[test]
        fn classify_rules() {
            assert_eq!(
                classify("biceps brachii", "Arto superiore", 0, 8),
                Level::Base
            );
            assert_eq!(
                classify("anconeus", "Arto superiore", 0, 2),
                Level::Intermedio
            );
            assert_eq!(
                classify("popliteus", "Arto inferiore", 1, 3),
                Level::Intermedio
            );
            assert_eq!(
                classify("innermost intercostal", "Torace", 1, 0),
                Level::Avanzato,
                "no movement, not superficial"
            );
            assert_eq!(
                classify("zygomaticus major", "Testa", 0, 0),
                Level::Avanzato
            );
            assert_eq!(classify("cricothyroid", "Collo", 2, 0), Level::Avanzato);
            assert!(Level::Base < Level::Intermedio && Level::Intermedio < Level::Avanzato);
            assert_eq!(Level::default(), Level::Base);
        }

        #[test]
        fn tiers_on_the_real_pack() {
            let Some(c) = real_content() else { return };
            let p = muscle_pool(&c);
            for k in ["biceps brachii", "deltoid", "gluteus maximus"] {
                assert_eq!(level_of(&p, k), Level::Base, "{k}");
            }
            for k in [
                "intertransversarii",
                "interspinales",
                "cricothyroid",
                "thyro-arytenoid",
                "posterior crico-arytenoid",
                "lateral crico-arytenoid",
                "transverse arytenoid",
                "oblique arytenoid",
            ] {
                if p.iter().any(|m| m.key == k) {
                    assert_ne!(level_of(&p, k), Level::Base, "{k}");
                }
            }
            let n = |l: Level| p.iter().filter(|m| m.level <= l).count();
            eprintln!(
                "Base {} / Intermedio {} / Avanzato {}",
                n(Level::Base),
                n(Level::Intermedio),
                n(Level::Avanzato)
            );
            assert!(
                (25..=60).contains(&n(Level::Base)),
                "Base size {}",
                n(Level::Base)
            );
            assert!(n(Level::Intermedio) > n(Level::Base) + 30);
            assert!(n(Level::Avanzato) > n(Level::Intermedio) + 30);
            // Every curated Base key exists in the pack with a card and a model.
            for k in BASE_KEYS {
                assert!(
                    p.iter().any(|m| m.key == *k),
                    "BASE_KEYS: {k} missing from the pool"
                );
            }
            // And it is a real muscle of the data, not an orphan of the list.
            for m in p.iter().filter(|m| m.level == Level::Base) {
                assert!(
                    m.layer == 0 || m.movements >= 1,
                    "{} has no data support",
                    m.key
                );
            }
        }

        #[test]
        fn base_name_and_related() {
            assert_eq!(
                base_name("Bicipite brachiale (capo lungo) sinistro"),
                "bicipite brachiale"
            );
            assert_eq!(
                base_name("Tricipite brachiale capo laterale"),
                "tricipite brachiale"
            );
            assert_eq!(base_name("Deltoide destro"), "deltoide");
            let mk = |key: &str, it: &str| Muscle {
                key: key.into(),
                id: StructureId(0),
                label: Label::new(it, ""),
                region: String::new(),
                group: String::new(),
                actions: vec![],
                layer: 0,
                movements: 0,
                level: Level::Base,
            };
            let a = mk("biceps brachii", "Bicipite brachiale");
            assert!(
                related(&a, &mk("biceps brachii", "Bicipite brachiale destro")),
                "other side"
            );
            assert!(
                related(
                    &a,
                    &mk(
                        "biceps brachii long head",
                        "Bicipite brachiale (capo lungo)"
                    )
                ),
                "a head"
            );
            assert!(
                related(&a, &mk("biceps brachii short head", "Altro nome")),
                "a head by key"
            );
            assert!(!related(&a, &mk("biceps femoris", "Bicipite femorale")));
            assert!(!related(
                &mk("extensor digitorum", "Estensore delle dita"),
                &mk("extensor digitorum longus", "Estensore lungo delle dita")
            ));
        }

        #[test]
        fn leveled_questions_stay_in_level_with_plausible_distractors() {
            let Some(c) = real_content() else { return };
            let p = muscle_pool(&c);
            for level in Level::ALL {
                let sub = at_level(&p, level);
                for kind in QuizKind::ALL {
                    for seed in 0..6 {
                        let qs = generate_at(
                            &c,
                            &p,
                            kind,
                            None,
                            level,
                            20,
                            &HashSet::new(),
                            &mut Rng::new(seed),
                        );
                        assert!(qs.len() >= 8, "{level:?} {kind:?}: {}", qs.len());
                        let mut uids: Vec<&String> = qs.iter().map(|q| &q.uid).collect();
                        uids.sort();
                        uids.dedup();
                        assert_eq!(uids.len(), qs.len(), "repeated question within a quiz");
                        for q in &qs {
                            assert!(q.options.len() >= 3);
                            let ans_m = match kind {
                                QuizKind::Highlight => sub.iter().find(|m| m.label == *q.answer()),
                                QuizKind::Action => {
                                    sub.iter().find(|m| Some(&m.label) == q.subject.as_ref())
                                }
                                QuizKind::Antagonist => sub.iter().find(|m| m.label == *q.answer()),
                            };
                            let ans_m = ans_m.unwrap_or_else(|| {
                                panic!("{level:?} {kind:?}: answer outside the level")
                            });
                            if kind == QuizKind::Action {
                                continue;
                            }
                            for (i, o) in q.options.iter().enumerate() {
                                let om = sub.iter().find(|m| m.label == *o).unwrap_or_else(|| {
                                    panic!("{level:?}: option {} outside level", o.it)
                                });
                                if i != q.correct {
                                    assert!(
                                        !related(ans_m, om),
                                        "{} offered for {}",
                                        o.it,
                                        ans_m.label.it
                                    );
                                }
                            }
                        }
                    }
                }
            }
        }

        #[test]
        fn base_quiz_has_no_obscure_muscles_and_enough_questions() {
            let Some(c) = real_content() else { return };
            let p = muscle_pool(&c);
            for kind in QuizKind::ALL {
                let qs = generate_at(
                    &c,
                    &p,
                    kind,
                    None,
                    Level::Base,
                    20,
                    &HashSet::new(),
                    &mut Rng::new(seed_for(3)),
                );
                eprintln!("Base {kind:?}: {}", qs.len());
                assert!(qs.len() >= 10, "{kind:?}: only {}", qs.len());
            }
            let qs = generate_at(
                &c,
                &p,
                QuizKind::Highlight,
                None,
                Level::Base,
                200,
                &HashSet::new(),
                &mut Rng::new(1),
            );
            for q in &qs {
                let m = p.iter().find(|m| Some(m.id) == q.target).unwrap();
                assert!(BASE_KEYS.contains(&m.key.as_str()), "{}", m.key);
            }
        }

        #[test]
        fn no_question_repeats_until_the_level_is_exhausted() {
            let Some(c) = real_content() else { return };
            let p = muscle_pool(&c);
            for kind in QuizKind::ALL {
                let total = available(&c, &p, kind, None, Level::Base);
                let mut seen: HashSet<String> = HashSet::new();
                let mut asked = 0;
                for seed in 0..40 {
                    let qs = generate_at(
                        &c,
                        &p,
                        kind,
                        None,
                        Level::Base,
                        10,
                        &seen,
                        &mut Rng::new(seed),
                    );
                    for q in &qs {
                        assert!(
                            seen.insert(q.uid.clone()),
                            "{kind:?}: {} asked twice",
                            q.uid
                        );
                    }
                    asked += qs.len();
                    if qs.is_empty() {
                        break;
                    }
                }
                assert_eq!(asked, seen.len());
                assert!(asked <= total, "{kind:?}: {asked} > {total}");
            }
        }

        #[test]
        fn real_pack_generates_every_kind() {
            let path =
                std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../assets/atlante.pack");
            let Ok(pack) = atlante_core::Pack::read_file(&path) else {
                return; // pack not available in this checkout
            };
            let c = pack.content().expect("content");
            let p = muscle_pool(&c);
            assert!(p.len() > 50, "pool {}", p.len());
            for (r, n) in regions(&p, Level::Avanzato) {
                eprintln!("regione {r}: {n}");
            }
            for kind in QuizKind::ALL {
                let n = available(&c, &p, kind, None, Level::Avanzato);
                let qs = generate(&c, &p, kind, None, 20, &mut Rng::new(seed_for(0)));
                eprintln!("{kind:?}: {n} disponibili, {} generate", qs.len());
                assert!(qs.len() >= 10, "{kind:?}: {}", qs.len());
                for q in &qs {
                    assert!(q.options.len() >= 3, "{kind:?}");
                    assert!(q.correct < q.options.len());
                }
            }
        }
    }
}

// =========================================================================
// Screen state
// =========================================================================

const LENGTHS: [usize; 2] = [10, 20];
const UNDO_SECONDS: f64 = 7.0;

/// A favourite just removed (for the undo bar).
struct Removed {
    id: StructureId,
    name: String,
    index: usize,
    until: f64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
enum Phase {
    Answering,
    Feedback,
    Done,
}

/// A quiz in progress (or finished).
struct Run {
    kind: QuizKind,
    seed: u64,
    questions: Vec<logic::Question>,
    answers: Vec<Option<usize>>,
    index: usize,
    selected: Option<usize>,
    phase: Phase,
    /// Question whose 3D scene is currently set up.
    scene_for: Option<usize>,
    /// The user's visibility and undo history before a highlight quiz,
    /// put back when it ends (the quiz's own steps never reach undo).
    saved_vis: Option<crate::state::VisCheckpoint>,
}

#[derive(Default)]
struct Study {
    /// Quizzes started so far: the seed of the next one.
    counter: u64,
    kind: QuizKind,
    region: Option<String>,
    /// Difficulty chosen before starting (Base by default). Mirrors
    /// `Settings::quiz_level`, so the choice is remembered between starts.
    level: Level,
    /// Questions already asked in this session (see [`logic::Question::uid`]).
    seen: HashSet<String>,
    len_idx: usize,
    run: Option<Run>,
    removed: Option<Removed>,
    pool: Option<(usize, Vec<Muscle>)>,
    demo: Option<Vec<String>>,
    demo_read: bool,
}

impl Study {
    fn len(&self) -> usize {
        LENGTHS[self.len_idx.min(LENGTHS.len() - 1)]
    }
}

/// The muscle pool, rebuilt only when the content changes.
fn pool<'a>(st: &'a mut Study, app: &AppState) -> &'a [Muscle] {
    let key = std::sync::Arc::as_ptr(&app.content) as usize;
    if st.pool.as_ref().is_none_or(|(k, _)| *k != key) {
        st.pool = Some((key, logic::muscle_pool(&app.content)));
    }
    &st.pool.as_ref().expect("just set").1
}

// =========================================================================
// Entry point
// =========================================================================

pub fn ui(ui: &mut Ui, app: &mut AppState) {
    let mut st = std::mem::take(app.slots.get::<Study>());
    st.level = level_from_setting(app.settings.quiz_level);
    run_demo_step(&mut st, app);
    // While a quiz question is on screen the header gives way to the quiz.
    let focus_mode = app.ui.study_tab == StudyTab::Quiz
        && st.run.as_ref().is_some_and(|r| r.phase != Phase::Done);
    if !focus_mode {
        header(ui, app);
    }
    match app.ui.study_tab {
        StudyTab::Preferiti => favourites(ui, app, &mut st),
        StudyTab::Quiz => quiz(ui, app, &mut st),
    }
    let chosen = level_setting(st.level);
    if chosen != app.settings.quiz_level {
        app.apply(Action::SetQuizLevel(chosen));
    }
    *app.slots.get::<Study>() = st;
}

/// `Settings::quiz_level` → [`Level`] (out-of-range values mean Base).
fn level_from_setting(v: u8) -> Level {
    Level::ALL.get(v as usize).copied().unwrap_or_default()
}

/// [`Level`] → `Settings::quiz_level`.
fn level_setting(l: Level) -> u8 {
    Level::ALL.iter().position(|x| *x == l).unwrap_or(0) as u8
}

fn header(ui: &mut Ui, app: &mut AppState) {
    widgets::screen_title(ui, t("Studio"));
    let tabs = [StudyTab::Preferiti, StudyTab::Quiz];
    let mut i = tabs
        .iter()
        .position(|t| *t == app.ui.study_tab)
        .unwrap_or(0);
    if widgets::segmented(ui, &mut i, &[t("Preferiti"), t("Quiz")]) {
        app.ui.study_tab = tabs[i];
    }
    ui.add_space(space::S);
}

// =========================================================================
// Preferiti
// =========================================================================

fn favourites(ui: &mut Ui, app: &mut AppState, st: &mut Study) {
    let tk = theme::tokens(ui.ctx());
    let ids = app.favorite_ids();
    if st.removed.as_ref().is_some_and(|r| app.time >= r.until) {
        st.removed = None;
    }
    if st.removed.is_some() {
        ui.ctx()
            .request_repaint_after(std::time::Duration::from_millis(250));
    }
    egui::ScrollArea::vertical()
        .id_salt("study-fav")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            undo_bar(ui, app, st, &tk);
            if ids.is_empty() {
                widgets::empty_state(
                    ui,
                    icon::STAR,
                    t("Non hai ancora preferiti."),
                    t("Apri la scheda di una struttura e tocca la stella per tenerla qui, a portata di mano."),
                );
                ui.vertical_centered(|ui| {
                    if widgets::action_button(
                        ui,
                        icon::PERSON_SIMPLE,
                        t("Vai a Esplora"),
                        ButtonKind::Tonal,
                        None,
                    )
                    .clicked()
                    {
                        app.queue(Action::Navigate(Screen::Explore));
                    }
                });
                return;
            }
            widgets::section_header(
                ui,
                &if ids.len() == 1 {
                    t("1 preferito").to_owned()
                } else {
                    tf("{} preferiti", &[&ids.len()])
                },
            );
            let btn = widgets::target(ui);
            for id in ids {
                let Some(s) = app.content.structure(id).cloned() else {
                    continue;
                };
                let (primary, secondary) = app.names(&s);
                let dot = tk.system_color(s.system);
                // The row is the standard list row (>= target height); the
                // remove button is laid over its right end, centred on it, so
                // the pair is exactly one row tall (a `horizontal` wrapper
                // used to add ~26 pt per row).
                let mut remove = false;
                // Unique ids: the remove button id is derived from its tooltip.
                ui.push_id(id, |ui| {
                    let full_w = ui.available_width();
                    let rw = (full_w - btn - space::XS).max(60.0);
                    let top = ui.cursor().min;
                    let open = ui
                        .scope_builder(
                            egui::UiBuilder::new()
                                .max_rect(egui::Rect::from_min_size(top, vec2(rw, f32::INFINITY))),
                            |ui| {
                                widgets::list_row(
                                    ui,
                                    RowSpec {
                                        dot: Some(dot),
                                        icon: None,
                                        icon_color: None,
                                        title: &primary,
                                        subtitle: (!secondary.is_empty()).then_some(secondary.as_str()),
                                        subtitle_latin: true,
                                        trailing: None,
                                        selected: app.selection.contains(&id),
                                    },
                                )
                            },
                        )
                        .inner;
                    if open.clicked() {
                        app.queue(Action::OpenStructure(id));
                    }
                    let btn_rect = egui::Rect::from_center_size(
                        pos2(top.x + full_w - btn / 2.0, open.rect.center().y),
                        vec2(btn, btn),
                    );
                    if widgets::icon_button_at(
                        ui,
                        btn_rect,
                        icon::TRASH,
                        t("Rimuovi dai preferiti"),
                        ButtonKind::Ghost,
                        false,
                    )
                    .clicked()
                    {
                        remove = true;
                    }
                });
                if remove {
                    remove_favourite(app, st, id, primary);
                }
            }
            ui.add_space(space::XL);
        });
}

fn remove_favourite(app: &mut AppState, st: &mut Study, id: StructureId, name: String) {
    let index = app
        .favorites
        .iter()
        .position(|f| app.favorite_id(f) == Some(id))
        .unwrap_or(app.favorites.len());
    app.apply(Action::ToggleFavorite(id));
    // The undo bar replaces the generic toast.
    app.ui.toast = None;
    st.removed = Some(Removed {
        id,
        name,
        index,
        until: app.time + UNDO_SECONDS,
    });
}

fn undo_bar(ui: &mut Ui, app: &mut AppState, st: &mut Study, tk: &Tokens) {
    let Some(r) = st.removed.as_ref() else {
        return;
    };
    let (id, index, name) = (r.id, r.index, r.name.clone());
    let mut undo = false;
    egui::Frame::new()
        .fill(tk.pal.bg3)
        .stroke(Stroke::new(1.0, tk.pal.divider))
        .corner_radius(CornerRadius::same(theme::radius::CONTROL))
        .inner_margin(egui::Margin::same(space::M as i8))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            widgets::body_text(ui, &tf("«{}» rimosso dai preferiti.", &[&name]));
            ui.add_space(space::XS);
            if widgets::action_button(
                ui,
                icon::ARROW_COUNTER_CLOCKWISE,
                t("Annulla"),
                ButtonKind::Tonal,
                None,
            )
            .clicked()
            {
                undo = true;
            }
        });
    ui.add_space(space::S);
    if undo {
        app.apply(Action::ToggleFavorite(id));
        app.ui.toast = None;
        // Back to its old place in the list.
        if app.is_favorite(id) {
            let last = app.favorites.len() - 1;
            let f = app.favorites.remove(last);
            app.favorites.insert(index.min(app.favorites.len()), f);
        }
        st.removed = None;
    }
}

// =========================================================================
// Quiz
// =========================================================================

fn quiz(ui: &mut Ui, app: &mut AppState, st: &mut Study) {
    let tk = theme::tokens(ui.ctx());
    let key = st.run.as_ref().map(|r| (r.seed, r.index, r.phase));
    egui::ScrollArea::vertical()
        .id_salt(("study-quiz", key))
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            match st.run.as_ref().map(|r| r.phase) {
                None => start_card(ui, app, st, &tk),
                Some(Phase::Done) => results(ui, app, st, &tk),
                Some(_) => question(ui, app, st, &tk),
            }
            ui.add_space(space::XL);
        });
}

fn kind_icon(k: QuizKind) -> &'static str {
    match k {
        QuizKind::Highlight => icon::EYE,
        QuizKind::Action => icon::LIGHTNING,
        QuizKind::Antagonist => icon::ARROWS_LEFT_RIGHT,
    }
}

fn kind_hint(k: QuizKind) -> &'static str {
    match k {
        QuizKind::Highlight => "Riconosci il muscolo isolato sul modello 3D.",
        QuizKind::Action => "Dal nome del muscolo alla sua azione.",
        QuizKind::Antagonist => "Le coppie agonista e antagonista di ogni movimento.",
    }
}

fn start_card(ui: &mut Ui, app: &mut AppState, st: &mut Study, tk: &Tokens) {
    let content = app.content.clone();
    let level = st.level;
    let mut regions = logic::regions(pool(st, app), level);
    // Alphabetical as shown.
    regions.sort_by(|a, b| t(&a.0).cmp(t(&b.0)));
    // The filter may name a region of another pack, or one the level hides.
    if st
        .region
        .as_ref()
        .is_some_and(|r| !regions.iter().any(|(n, _)| n == r))
    {
        st.region = None;
    }
    widgets::section_header(ui, t("Livello"));
    let mut li = Level::ALL.iter().position(|l| *l == st.level).unwrap_or(0);
    let level_labels: Vec<&str> = Level::ALL.iter().map(|l| t(l.label())).collect();
    if widgets::segmented(ui, &mut li, &level_labels) {
        st.level = Level::ALL[li];
    }
    ui.add_space(space::XS);
    widgets::caption(ui, t(st.level.hint()));

    widgets::section_header(ui, t("Tipo di quiz"));
    for k in QuizKind::ALL {
        let r = widgets::list_row(
            ui,
            RowSpec {
                dot: None,
                icon: Some(kind_icon(k)),
                icon_color: Some(if st.kind == k {
                    tk.pal.accent
                } else {
                    tk.pal.text2
                }),
                title: t(k.prompt()),
                subtitle: Some(t(kind_hint(k))),
                subtitle_latin: false,
                trailing: (st.kind == k).then_some(icon::CHECK),
                selected: st.kind == k,
            },
        );
        if r.clicked() {
            st.kind = k;
        }
    }

    widgets::section_header(ui, t("Regione"));
    widgets::wrap_row(ui, |ui| {
        if widgets::chip(ui, t("Tutte"), None, None, st.region.is_none()).clicked() {
            st.region = None;
        }
        for (name, _) in &regions {
            let on = st.region.as_deref() == Some(name.as_str());
            if widgets::chip(ui, t(name), None, None, on).clicked() {
                st.region = if on { None } else { Some(name.clone()) };
            }
        }
    });

    widgets::section_header(ui, t("Numero di domande"));
    let mut li = st.len_idx.min(LENGTHS.len() - 1);
    let labels: Vec<String> = LENGTHS.iter().map(|n| tf("{} domande", &[n])).collect();
    let label_refs: Vec<&str> = labels.iter().map(String::as_str).collect();
    if widgets::segmented(ui, &mut li, &label_refs) {
        st.len_idx = li;
    }

    let avail = {
        let region = st.region.clone();
        let (kind, level) = (st.kind, st.level);
        logic::available(&content, pool(st, app), kind, region.as_deref(), level)
    };
    ui.add_space(space::S);
    let n = avail.min(st.len());
    if avail == 0 {
        widgets::caption(ui, t("Nessuna domanda disponibile con questo filtro."));
    } else if avail < st.len() {
        widgets::caption(
            ui,
            &tf(
                "Con questo filtro ci sono solo {} domande: le userò tutte.",
                &[&avail],
            ),
        );
    } else {
        widgets::caption(
            ui,
            &tf("{} domande scelte tra {} disponibili.", &[&n, &avail]),
        );
    }
    ui.add_space(space::M);
    ui.add_enabled_ui(avail > 0, |ui| {
        let w = ui.available_width();
        if widgets::action_button(
            ui,
            icon::PLAY,
            t("Inizia il quiz"),
            ButtonKind::Filled,
            Some(w),
        )
        .clicked()
        {
            st.counter += 1;
            let seed = logic::seed_for(st.counter);
            begin_run(app, st, seed);
        }
    });
    ui.add_space(space::S);
    widgets::caption(
        ui,
        t("Sono ammessi solo i muscoli che hanno sia la scheda sia il modello 3D."),
    );
}

/// Generates the questions for the current setup and shows the first one.
/// Questions already asked in this session are skipped; once the level has
/// nothing new left the session history for this kind starts over.
fn begin_run(app: &mut AppState, st: &mut Study, seed: u64) {
    let content = app.content.clone();
    let (kind, region, level, len) = (st.kind, st.region.clone(), st.level, st.len());
    let full = pool(st, app).to_vec();
    let want = logic::available(&content, &full, kind, region.as_deref(), level).min(len);
    let gen = |exclude: &HashSet<String>| {
        logic::generate_at(
            &content,
            &full,
            kind,
            region.as_deref(),
            level,
            len,
            exclude,
            &mut Rng::new(seed),
        )
    };
    let mut questions = gen(&st.seen);
    if questions.len() < want {
        // Everything new has been asked: forget this kind's history and top
        // up with questions that were asked before.
        let prefix = if kind == QuizKind::Antagonist {
            "Antagonist:".to_owned()
        } else {
            logic::uid_of(kind, "")
        };
        st.seen.retain(|u| !u.starts_with(&prefix));
        let have: HashSet<String> = questions.iter().map(|q| q.uid.clone()).collect();
        let mut more = gen(&have);
        more.truncate(want - questions.len());
        questions.extend(more);
    }
    if questions.is_empty() {
        app.toast(t("Nessuna domanda disponibile con questo filtro."));
        return;
    }
    st.seen.extend(questions.iter().map(|q| q.uid.clone()));
    start_run(app, st, seed, kind, questions);
}

/// Shows the first question of `questions`.
fn start_run(
    app: &mut AppState,
    st: &mut Study,
    seed: u64,
    kind: QuizKind,
    questions: Vec<logic::Question>,
) {
    let n = questions.len();
    st.run = Some(Run {
        kind,
        seed,
        questions,
        answers: vec![None; n],
        index: 0,
        selected: None,
        phase: Phase::Answering,
        scene_for: None,
        saved_vis: (kind == QuizKind::Highlight).then(|| app.vis.checkpoint()),
    });
    if kind == QuizKind::Highlight {
        // Make room for the model on a phone: the sheet at half height.
        app.apply(Action::SetSheet(SheetDetent::Half));
    }
}

/// "Riprova": the very same questions again.
fn retry_run(app: &mut AppState, st: &mut Study) {
    if let Some(mut r) = st.run.take() {
        restore_scene_of(app, &mut r);
        start_run(app, st, r.seed, r.kind, r.questions);
    }
}

/// Isolates and frames the muscle of question `index` (type a): everything
/// else ghosted, no selection (so the name stays hidden).
fn show_target(app: &mut AppState, id: StructureId) {
    app.apply(Action::ShowAll);
    app.apply(Action::Select(id));
    app.apply(Action::GhostOthers);
    // Frame it from the side it is on (a back muscle from behind).
    let targets = app.selection_targets();
    app.focus_facing(&targets, crate::actions::FOCUS_CONTEXT);
    app.apply(Action::ClearSelection);
}

/// "Avanti" / "Vedi il risultato": the next question, or the results with
/// the scene restored.
fn go_next(app: &mut AppState, st: &mut Study) {
    let Some(run) = st.run.as_mut() else {
        return;
    };
    if run.phase != Phase::Feedback {
        return;
    }
    if run.index + 1 < run.questions.len() {
        run.index += 1;
        run.selected = None;
        run.phase = Phase::Answering;
    } else {
        run.phase = Phase::Done;
        if let Some(r) = st.run.as_mut() {
            restore_scene_of(app, r);
        }
    }
}

/// Ends the 3D part of a highlight quiz: the user's visibility and undo
/// history come back exactly as before the quiz. Idempotent.
fn restore_scene_of(app: &mut AppState, run: &mut Run) {
    let had_scene = run.scene_for.take().is_some();
    if run.kind == QuizKind::Highlight && had_scene {
        app.apply(Action::ClearSelection);
        app.apply(Action::ResetView);
    }
    // After clearing the selection, which may itself touch visibility.
    if let Some(cp) = run.saved_vis.take() {
        app.vis.restore(cp);
        app.touch_scene();
    }
}

/// Ends a running quiz from outside this screen (change of language), with
/// the scene as it was before it.
pub(crate) fn end_quiz(app: &mut AppState) {
    if let Some(mut r) = app.slots.get::<Study>().run.take() {
        restore_scene_of(app, &mut r);
    }
}

fn progress_bar(ui: &mut Ui, tk: &Tokens, frac: f32) {
    let (rect, _) = ui.allocate_exact_size(vec2(ui.available_width(), 8.0), Sense::hover());
    let p = ui.painter();
    p.rect_filled(rect, CornerRadius::same(4), tk.pal.bg3);
    let mut fill = rect;
    fill.set_width((rect.width() * frac.clamp(0.0, 1.0)).max(if frac > 0.0 { 8.0 } else { 0.0 }));
    p.rect_filled(fill, CornerRadius::same(4), tk.pal.accent);
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum OptState {
    Idle,
    Selected,
    Correct,
    Wrong,
    Dim,
}

/// A selectable answer: radio marker, wrapped text, a state icon after the
/// verification (never colour alone).
fn option_row(
    ui: &mut Ui,
    tk: &Tokens,
    text: &str,
    latin: bool,
    state: OptState,
    interactive: bool,
) -> egui::Response {
    let w = ui.available_width();
    let pad = space::M;
    let lead = 26.0;
    let font = if latin {
        tk.latin_font(TextSize::BodyLarge)
    } else {
        tk.font(TextSize::Body, Weight::Medium)
    };
    let fg = if state == OptState::Dim {
        tk.pal.text2
    } else {
        tk.pal.text
    };
    let galley = ui.painter().layout(
        text.to_owned(),
        font,
        fg,
        (w - pad * 2.0 - lead - space::XS).max(40.0),
    );
    let h = (galley.size().y + pad * 2.0).max(widgets::target(ui).max(44.0));
    let (rect, resp) = ui.allocate_exact_size(
        vec2(w, h),
        if interactive {
            Sense::click()
        } else {
            Sense::hover()
        },
    );
    let (bg, stroke) = match state {
        OptState::Selected => (tk.pal.accent_soft(), Stroke::new(2.0, tk.pal.accent)),
        OptState::Correct => (
            widgets::lerp_color(tk.pal.bg1, tk.pal.success, 0.18),
            Stroke::new(2.0, tk.pal.success),
        ),
        OptState::Wrong => (
            widgets::lerp_color(tk.pal.bg1, tk.pal.danger, 0.18),
            Stroke::new(2.0, tk.pal.danger),
        ),
        OptState::Dim => (tk.pal.bg1, Stroke::new(1.0, tk.pal.divider)),
        OptState::Idle => (
            if resp.hovered() && interactive {
                tk.pal.bg3
            } else {
                tk.pal.bg2
            },
            Stroke::new(1.0, tk.pal.divider),
        ),
    };
    let p = ui.painter();
    let cr = CornerRadius::same(theme::radius::CONTROL);
    p.rect_filled(rect, cr, bg);
    p.rect_stroke(rect, cr, stroke, StrokeKind::Inside);
    let c = pos2(rect.left() + pad + 11.0, rect.center().y);
    match state {
        OptState::Correct => {
            p.text(
                c,
                Align2::CENTER_CENTER,
                icon::CHECK_CIRCLE,
                tk.icon_fill_font(22.0),
                tk.pal.success,
            );
        }
        OptState::Wrong => {
            p.text(
                c,
                Align2::CENTER_CENTER,
                icon::X_CIRCLE,
                tk.icon_fill_font(22.0),
                tk.pal.danger,
            );
        }
        OptState::Selected => {
            p.circle_stroke(c, 9.0, Stroke::new(2.0, tk.pal.accent));
            p.circle_filled(c, 5.0, tk.pal.accent);
        }
        OptState::Idle | OptState::Dim => {
            p.circle_stroke(c, 9.0, Stroke::new(1.5, tk.pal.border));
        }
    }
    let gy = rect.center().y - galley.size().y / 2.0;
    p.galley(pos2(rect.left() + pad + lead + space::XS, gy), galley, fg);
    if resp.has_focus() {
        p.rect_stroke(
            rect.expand(2.0),
            CornerRadius::same(theme::radius::CONTROL + 2),
            Stroke::new(2.0, tk.pal.accent),
            StrokeKind::Outside,
        );
    }
    if interactive {
        resp.on_hover_cursor(egui::CursorIcon::PointingHand)
    } else {
        resp
    }
}

/// A role line: icon + label that wraps (long muscle names).
fn role_line(ui: &mut Ui, tk: &Tokens, role: Role, text: &str) {
    ui.horizontal_top(|ui| {
        ui.spacing_mut().item_spacing.x = space::S;
        let (r, _) = ui.allocate_exact_size(vec2(18.0, 20.0), Sense::hover());
        ui.painter().text(
            r.center(),
            Align2::CENTER_CENTER,
            theme::role_icon(role),
            tk.icon_fill_font(16.0),
            tk.role_color(role),
        );
        ui.add(
            egui::Label::new(
                egui::RichText::new(format!("{}: {text}", t(role.name_it())))
                    .font(tk.font(TextSize::Body, Weight::Medium))
                    .color(tk.pal.text),
            )
            .wrap(),
        );
    });
}

/// The four answers; returns the clicked index.
fn draw_options(
    ui: &mut Ui,
    tk: &Tokens,
    q: &logic::Question,
    selected: Option<usize>,
    verified: bool,
    lang: Lang,
) -> Option<usize> {
    let mut picked = None;
    ui.spacing_mut().item_spacing.y = 0.0;
    for (i, o) in q.options.iter().enumerate() {
        let state = if verified {
            if i == q.correct {
                OptState::Correct
            } else if selected == Some(i) {
                OptState::Wrong
            } else {
                OptState::Dim
            }
        } else if selected == Some(i) {
            OptState::Selected
        } else {
            OptState::Idle
        };
        if option_row(ui, tk, o.text(lang), false, state, !verified).clicked() {
            picked = Some(i);
        }
        ui.add_space(space::S);
    }
    picked
}

/// "Corretto" / "Non proprio: …" with the correct answer.
fn feedback_card(ui: &mut Ui, tk: &Tokens, q: &logic::Question, ok: bool, lang: Lang) {
    let (col, ic) = if ok {
        (tk.pal.success, icon::CHECK_CIRCLE)
    } else {
        (tk.pal.danger, icon::X_CIRCLE)
    };
    let answer = q.answer().text(lang).to_owned();
    egui::Frame::new()
        .fill(widgets::lerp_color(tk.pal.bg1, col, 0.14))
        .stroke(Stroke::new(1.0, col))
        .corner_radius(CornerRadius::same(theme::radius::CARD))
        .inner_margin(egui::Margin::same(space::L as i8))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal_top(|ui| {
                ui.spacing_mut().item_spacing.x = space::S;
                let (r, _) = ui.allocate_exact_size(vec2(24.0, 24.0), Sense::hover());
                ui.painter().text(
                    r.center(),
                    Align2::CENTER_CENTER,
                    ic,
                    tk.icon_fill_font(22.0),
                    col,
                );
                ui.vertical(|ui| {
                    let head = if ok {
                        t("Corretto").to_owned()
                    } else if q.kind == QuizKind::Action {
                        tf("Non proprio: l'azione principale è {}.", &[&answer])
                    } else {
                        tf("Non proprio: la risposta giusta è {}.", &[&answer])
                    };
                    ui.add(
                        egui::Label::new(
                            egui::RichText::new(head)
                                .font(tk.font(TextSize::BodyLarge, Weight::SemiBold))
                                .color(tk.pal.text),
                        )
                        .wrap(),
                    );
                    // Empty for the actions, which are not structures.
                    let latin = &q.answer().la;
                    if !latin.is_empty() {
                        widgets::latin_label(ui, latin, TextSize::Body);
                    }
                    match q.kind {
                        QuizKind::Highlight => {
                            widgets::caption(ui, t("Il muscolo è selezionato nel modello 3D."));
                        }
                        QuizKind::Antagonist => {
                            if ok {
                                ui.add_space(space::XS);
                                role_line(ui, tk, Role::Antagonist, &answer);
                            }
                        }
                        QuizKind::Action => {}
                    }
                });
            });
        });
}

fn question(ui: &mut Ui, app: &mut AppState, st: &mut Study, tk: &Tokens) {
    let lang = app.settings.lang;
    // The 3D scene of type (a) is set once per question.
    if let Some(run) = st.run.as_mut() {
        if run.kind == QuizKind::Highlight && run.scene_for != Some(run.index) {
            run.scene_for = Some(run.index);
            if let Some(t) = run.questions[run.index].target {
                show_target(app, t);
            }
        }
    }
    let Some(run) = st.run.as_mut() else {
        return;
    };
    let total = run.questions.len();
    let idx = run.index;
    let q = run.questions[idx].clone();
    let verified = run.phase == Phase::Feedback;
    let wide = super::host(ui.ctx()).kind != super::HostKind::Sheet;
    let mut exit = false;
    let mut reframe = false;

    // ---- progress
    ui.horizontal(|ui| {
        ui.label(
            egui::RichText::new(tf("Domanda {} di {}", &[&(idx + 1), &total]))
                .font(tk.font(TextSize::Body, Weight::SemiBold))
                .color(tk.pal.text2),
        );
        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if widgets::icon_button(ui, icon::X, t("Esci dal quiz"), ButtonKind::Ghost, false)
                .clicked()
            {
                exit = true;
            }
        });
    });
    progress_bar(ui, tk, (idx + usize::from(verified)) as f32 / total as f32);
    ui.add_space(space::M);

    // ---- the question
    match q.kind {
        QuizKind::Highlight => {
            ui.horizontal(|ui| {
                let bw = widgets::target(ui);
                let w = (ui.available_width() - bw - space::S).max(60.0);
                ui.allocate_ui_with_layout(vec2(w, 0.0), Layout::top_down(Align::Min), |ui| {
                    ui.set_width(w);
                    ui.add(
                        egui::Label::new(
                            egui::RichText::new(t(q.kind.prompt()))
                                .font(tk.font(TextSize::Title, Weight::SemiBold))
                                .color(tk.pal.text),
                        )
                        .wrap(),
                    );
                    if wide {
                        widgets::caption(
                            ui,
                            t("Il muscolo isolato sul modello è quello da riconoscere; il resto è attenuato."),
                        );
                    }
                });
                if widgets::icon_button(
                    ui,
                    icon::CROSSHAIR,
                    t("Inquadra di nuovo il muscolo"),
                    ButtonKind::Tonal,
                    false,
                )
                .clicked()
                {
                    reframe = true;
                }
            });
        }
        _ => {
            widgets::card(ui, |ui| {
                ui.add(
                    egui::Label::new(
                        egui::RichText::new(t(q.kind.prompt()))
                            .font(tk.font(TextSize::Title, Weight::SemiBold))
                            .color(tk.pal.text),
                    )
                    .wrap(),
                );
                if let Some(s) = &q.subject {
                    ui.add_space(space::S);
                    ui.add(
                        egui::Label::new(
                            egui::RichText::new(s.text(lang))
                                .font(tk.title_font(TextSize::Headline))
                                .color(tk.pal.text),
                        )
                        .wrap(),
                    );
                    if !s.la.is_empty() {
                        widgets::latin_label(ui, &s.la, TextSize::BodyLarge);
                    }
                }
                if q.kind == QuizKind::Antagonist {
                    ui.add_space(space::S);
                    widgets::caption(ui, &tf("Movimento: {}", &[&q.movement]));
                    ui.add_space(space::XS);
                    for a in &q.agonists {
                        role_line(ui, tk, Role::Agonist, a.text(lang));
                    }
                }
            });
        }
    }
    ui.add_space(space::M);

    // ---- feedback first (so it is visible under a half-height sheet), then
    // the options, then the primary button
    let mut verify = false;
    let mut next = false;
    if verified {
        let ok = run.selected == Some(q.correct);
        feedback_card(ui, tk, &q, ok, lang);
        ui.add_space(space::M);
        let w = ui.available_width();
        let label = if idx + 1 == total {
            t("Vedi il risultato")
        } else {
            t("Avanti")
        };
        if widgets::action_button(ui, icon::ARROW_RIGHT, label, ButtonKind::Filled, Some(w))
            .clicked()
        {
            next = true;
        }
        ui.add_space(space::M);
        widgets::section_header(ui, t("Le risposte"));
    }
    if let Some(i) = draw_options(ui, tk, &q, run.selected, verified, lang) {
        run.selected = Some(i);
    }
    if !verified {
        ui.add_space(space::XS);
        ui.add_enabled_ui(run.selected.is_some(), |ui| {
            let w = ui.available_width();
            if widgets::action_button(ui, icon::CHECK, t("Verifica"), ButtonKind::Filled, Some(w))
                .clicked()
            {
                verify = true;
            }
        });
    }

    // ---- transitions
    if verify {
        run.answers[idx] = run.selected;
        run.phase = Phase::Feedback;
        if let Some(t) = q.target {
            app.apply(Action::Select(t));
        }
    }
    if reframe {
        if let Some(t) = q.target {
            show_target(app, t);
            if verified {
                app.apply(Action::Select(t));
            }
        }
    }
    if next {
        go_next(app, st);
    }
    if exit {
        if let Some(mut r) = st.run.take() {
            restore_scene_of(app, &mut r);
        }
    }
}

fn results(ui: &mut Ui, app: &mut AppState, st: &mut Study, tk: &Tokens) {
    let lang = app.settings.lang;
    let Some(run) = st.run.as_ref() else {
        return;
    };
    let total = run.questions.len();
    let correct = logic::score(&run.questions, &run.answers);
    let pct = logic::percent(correct, total);
    let missed = logic::missed(&run.questions, &run.answers);
    let (headline, col) = match pct {
        90.. => (t("Ottimo lavoro!"), tk.pal.success),
        60..=89 => (t("Buon risultato."), tk.pal.accent),
        _ => (t("Continua a esercitarti."), tk.pal.selection),
    };
    let mut retry = false;
    let mut fresh = false;
    let mut open: Option<StructureId> = None;

    widgets::card(ui, |ui| {
        ui.vertical_centered(|ui| {
            ui.add(
                egui::Label::new(
                    egui::RichText::new(headline)
                        .font(tk.font(TextSize::Title, Weight::SemiBold))
                        .color(tk.pal.text),
                )
                .wrap()
                .halign(Align::Center),
            );
            ui.add_space(space::S);
            ui.label(
                egui::RichText::new(format!("{correct} / {total}"))
                    .font(tk.title_font(TextSize::Display))
                    .color(col),
            );
            widgets::caption(ui, &tf("{}% di risposte corrette", &[&pct]));
        });
        ui.add_space(space::M);
        progress_bar(ui, tk, correct as f32 / total.max(1) as f32);
        ui.add_space(space::M);
        let w = ui.available_width();
        if widgets::action_button(ui, icon::REPEAT, t("Riprova"), ButtonKind::Filled, Some(w))
            .clicked()
        {
            retry = true;
        }
        ui.add_space(space::S);
        if widgets::action_button(
            ui,
            icon::SPARKLE,
            t("Nuovo quiz"),
            ButtonKind::Ghost,
            Some(w),
        )
        .clicked()
        {
            fresh = true;
        }
    });

    if missed.is_empty() {
        ui.add_space(space::M);
        widgets::caption(ui, t("Nessun errore: tutte le risposte sono corrette."));
    } else {
        widgets::section_header(ui, &tf("Da rivedere ({})", &[&missed.len()]));
        for &i in &missed {
            let q = &run.questions[i];
            let answer = q.answer().text(lang);
            let given = run.answers[i]
                .and_then(|a| q.options.get(a))
                .map(|o| o.text(lang).to_owned());
            let (title, sub) = match q.kind {
                QuizKind::Highlight => (answer.to_owned(), given),
                QuizKind::Action => (
                    q.subject
                        .as_ref()
                        .map_or(String::new(), |s| s.text(lang).to_owned()),
                    Some(tf("Azione: {}", &[&answer])),
                ),
                QuizKind::Antagonist => {
                    (tf("{} — antagonista: {}", &[&q.movement, &answer]), given)
                }
            };
            let sub = match (q.kind, sub) {
                (QuizKind::Action, s) => s.unwrap_or_default(),
                (_, Some(g)) => tf("Hai risposto: {}", &[&g]),
                (_, None) => t("Senza risposta").to_owned(),
            };
            // The Latin name of the muscle the row is about.
            let latin = match q.kind {
                QuizKind::Action => q.subject.as_ref().map_or("", |s| s.la.as_str()),
                _ => q.answer().la.as_str(),
            };
            let sub = if latin.is_empty() {
                sub
            } else {
                format!("{latin} · {sub}")
            };
            let r = widgets::list_row(
                ui,
                RowSpec {
                    dot: None,
                    icon: Some(kind_icon(q.kind)),
                    icon_color: Some(tk.pal.danger),
                    title: &title,
                    subtitle: Some(&sub),
                    subtitle_latin: false,
                    trailing: q.open.map(|_| icon::CARET_RIGHT),
                    selected: false,
                },
            );
            if r.clicked() {
                open = q.open;
            }
        }
    }

    if let Some(id) = open {
        app.queue(Action::OpenStructure(id));
    }
    if retry {
        retry_run(app, st);
    }
    if fresh {
        st.run = None;
    }
}

// =========================================================================
// Screenshot test hook
// =========================================================================

fn run_demo_step(st: &mut Study, app: &mut AppState) {
    if !st.demo_read {
        st.demo_read = true;
        if let Some(s) = std::env::var("ATLANTE_STUDIO_DEMO")
            .ok()
            .filter(|s| !s.trim().is_empty())
        {
            let mut v: Vec<String> = s
                .split(';')
                .map(|x| x.trim().to_owned())
                .filter(|x| !x.is_empty())
                .collect();
            v.reverse();
            st.demo = Some(v);
        }
    }
    let Some(step) = st.demo.as_mut().and_then(Vec::pop) else {
        return;
    };
    let (name, arg) = step.split_once(':').unwrap_or((step.as_str(), ""));
    match name {
        "start" => {
            app.ui.study_tab = StudyTab::Quiz;
            st.kind = match arg {
                "b" => QuizKind::Action,
                "c" => QuizKind::Antagonist,
                _ => QuizKind::Highlight,
            };
            st.counter += 1;
            let seed = logic::seed_for(st.counter);
            begin_run(app, st, seed);
        }
        "len" => st.len_idx = usize::from(arg == "20"),
        "region" => st.region = Some(arg.to_owned()),
        "pick" => {
            if let (Some(r), Ok(n)) = (st.run.as_mut(), arg.parse::<usize>()) {
                if r.phase == Phase::Answering {
                    r.selected = Some(n.min(r.questions[r.index].options.len() - 1));
                }
            }
        }
        "verify" => {
            if let Some(r) = st.run.as_mut() {
                if r.phase == Phase::Answering && r.selected.is_some() {
                    r.answers[r.index] = r.selected;
                    r.phase = Phase::Feedback;
                    if let Some(t) = r.questions[r.index].target {
                        app.apply(Action::Select(t));
                    }
                }
            }
        }
        "next" => go_next(app, st),
        "retry" => {
            retry_run(app, st);
        }
        "level" => {
            st.level = match arg {
                "i" => Level::Intermedio,
                "a" => Level::Avanzato,
                _ => Level::Base,
            };
        }
        "new" | "exit" => st.run = None,
        "tab" => {
            app.ui.study_tab = if arg == "quiz" {
                StudyTab::Quiz
            } else {
                StudyTab::Preferiti
            };
        }
        "fav" => {
            if let Some(id) = app.find_structure(arg) {
                app.apply(Action::ToggleFavorite(id));
            }
        }
        "unfav" => {
            if let Some(id) = app.favorite_ids().first().copied() {
                let name = app
                    .content
                    .structure(id)
                    .map(|s| app.names(s).0)
                    .unwrap_or_default();
                remove_favourite(app, st, id, name);
            }
        }
        _ => {}
    }
}

#[cfg(test)]
mod level_setting_tests {
    use super::*;

    #[test]
    fn quiz_level_is_remembered_in_the_settings() {
        for l in Level::ALL {
            assert_eq!(level_from_setting(level_setting(l)), l);
        }
        assert_eq!(level_from_setting(9), Level::Base);
        let mut a = crate::state::tests::state();
        a.apply(Action::SetQuizLevel(1));
        assert_eq!(level_from_setting(a.settings.quiz_level), Level::Intermedio);
        assert!(a.persist_dirty, "saved with the other preferences");
    }
}

#[cfg(test)]
mod quiz_scene_tests {
    use super::*;

    /// The highlight quiz sets up a ghosted scene per question; none of
    /// that may reach the user's undo, and the scene before the quiz comes
    /// back when it ends.
    #[test]
    fn highlight_quiz_leaves_the_users_scene_and_undo_alone() {
        let mut a = crate::state::tests::state();
        let ids: Vec<StructureId> = a
            .content
            .structures
            .iter()
            .filter(|s| s.mesh.is_some())
            .map(|s| s.id)
            .collect();
        assert!(ids.len() >= 3, "sample content has meshes");
        let vis_of = |a: &AppState| -> Vec<_> {
            ids.iter()
                .map(|&i| a.effective_visibility(a.content.structure(i).unwrap()))
                .collect()
        };
        let initial = vis_of(&a);
        a.apply(Action::Select(ids[0]));
        a.apply(Action::Isolate);
        a.apply(Action::ClearSelection);
        let before = vis_of(&a);
        assert_ne!(before, initial, "Isola changed the scene");
        let depth = a.vis.undo_depth();
        assert!(depth > 0);

        let mut st = Study::default();
        start_run(&mut a, &mut st, 1, QuizKind::Highlight, Vec::new());
        for &t in &ids {
            show_target(&mut a, t);
            a.apply(Action::Select(t)); // "Verifica" selects the answer
        }
        {
            let r = st.run.as_mut().unwrap();
            r.scene_for = Some(0);
            r.phase = Phase::Feedback;
        }
        go_next(&mut a, &mut st);
        assert_eq!(st.run.as_ref().unwrap().phase, Phase::Done);
        assert_eq!(vis_of(&a), before, "scene before the quiz is back");
        assert_eq!(a.vis.undo_depth(), depth, "no quiz step on the undo stack");
        assert!(a.selection.is_empty());
        // The first Undo now undoes the user's own Isola.
        a.apply(Action::Undo);
        assert_eq!(vis_of(&a), initial);
    }

    #[test]
    fn changing_language_ends_the_quiz_and_restores_the_scene() {
        let mut a = crate::state::tests::state();
        let t = a
            .content
            .structures
            .iter()
            .find(|s| s.mesh.is_some())
            .unwrap()
            .id;
        let vis_of = |a: &AppState| -> Vec<_> {
            let all = a.content.structures.iter();
            all.map(|s| a.effective_visibility(s)).collect()
        };
        let (before, depth) = (vis_of(&a), a.vis.undo_depth());
        let mut st = Study::default();
        start_run(&mut a, &mut st, 1, QuizKind::Highlight, Vec::new());
        show_target(&mut a, t);
        st.run.as_mut().unwrap().scene_for = Some(0);
        *a.slots.get::<Study>() = st;
        assert_ne!(vis_of(&a), before);
        a.apply(Action::SetLang(Lang::En));
        assert!(a.slots.get::<Study>().run.is_none());
        assert_eq!(vis_of(&a), before);
        assert_eq!(a.vis.undo_depth(), depth);
        crate::i18n::set(Lang::It);
    }

    #[test]
    fn leaving_a_highlight_quiz_midway_restores_too() {
        let mut a = crate::state::tests::state();
        let t = a
            .content
            .structures
            .iter()
            .find(|s| s.mesh.is_some())
            .unwrap()
            .id;
        let depth = a.vis.undo_depth();
        let mut st = Study::default();
        start_run(&mut a, &mut st, 1, QuizKind::Highlight, Vec::new());
        show_target(&mut a, t);
        st.run.as_mut().unwrap().scene_for = Some(0);
        let mut r = st.run.take().unwrap();
        restore_scene_of(&mut a, &mut r);
        assert_eq!(a.vis.undo_depth(), depth);
        assert!(!a.vis.can_undo());
        // Idempotent.
        restore_scene_of(&mut a, &mut r);
        assert_eq!(a.vis.undo_depth(), depth);
    }
}

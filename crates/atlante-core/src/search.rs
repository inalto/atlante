//! Diacritic- and case-insensitive search over structure names (Italian,
//! Latin, English), muscle group names, movements and joints.
//!
//! Build a [`SearchIndex`] once from [`Content`]; each query is a linear scan
//! over pre-normalised strings (fast enough per keystroke for ~10k entries).
//!
//! Ranking, best first: **exact** > **prefix** (whole string starts with the
//! query) > **word-prefix** (every query token starts some word) >
//! **substring** (every token occurs somewhere, or the query with spaces and
//! punctuation removed occurs in the name with them removed). Within a class,
//! Italian names beat Latin/English, which beat group names; shorter names
//! win ties.

use crate::model::{Content, StructureId, System};
use std::collections::{HashMap, HashSet};

/// Everyday Italian terms that no structure name contains (structure key,
/// term). Each becomes an extra Italian-name entry of the structure with
/// that key, shown under the structure's own name. Only unambiguous,
/// standard synonyms belong here.
pub const SYNONYMS: &[(&str, &str)] = &[
    ("calcaneal tendon", "Tendine di Achille"),
    ("calcaneal tendon", "Tendine d'Achille"),
    // Whole organs (mesh-less groups over Z-Anatomy's parts).
    ("brain", "Cervello"),
    ("kidney", "Reni"),
    // Hand and elbow.
    ("bicipital aponeurosis", "Lacerto fibroso"),
    ("bicipital aponeurosis", "Lacertus fibrosus"),
    ("extensor expansion of hand", "Cuffia degli estensori"),
    ("extensor expansion of hand", "Cappuccio degli estensori"),
    ("annular part of fibrous sheath", "Pulegge dei flessori"),
    ("palmar metacarpophalangeal ligaments", "Placche volari"),
    // Common clinical names of ligaments.
    ("patellar ligament", "Tendine rotuleo"),
    ("medial meniscus", "Menisco interno"),
    ("lateral meniscus", "Menisco esterno"),
    (
        "superficial part of tibial collateral ligament",
        "Legamento collaterale mediale del ginocchio",
    ),
    (
        "fibular collateral ligament",
        "Legamento collaterale laterale del ginocchio",
    ),
    (
        "ulnar collateral ligament",
        "Legamento collaterale mediale del gomito",
    ),
    (
        "radial collateral ligament",
        "Legamento collaterale laterale del gomito",
    ),
    (
        "descending part of iliofemoral ligament",
        "Legamento ileofemorale",
    ),
    (
        "descending part of iliofemoral ligament",
        "Legamento di Bertin",
    ),
    (
        "medial sesamoid bone of hallux",
        "Sesamoide tibiale dell'alluce",
    ),
    (
        "lateral sesamoid bone of hallux",
        "Sesamoide peroneale dell'alluce",
    ),
    // Digestive tract.
    ("bile duct", "Coledoco"),
    ("bile duct", "Dotto biliare comune"),
    ("extrahepatic bile ducts", "Vie biliari"),
    ("major duodenal papilla", "Papilla di Vater"),
    ("pancreatic duct", "Dotto di Wirsung"),
    ("accessory pancreatic duct", "Dotto di Santorini"),
    ("ileal papilla", "Papilla ileale"),
    ("ileal papilla", "Valvola di Bauhin"),
    ("omental appendices", "Appendici omentali"),
    ("meso-appendix", "Mesenteriolo"),
    ("sigmoid mesocolon", "Mesosigma"),
    ("sigmoid colon", "Sigma"),
    ("posterior segment of liver (i)", "Lobo caudato"),
    ("vallate papillae", "Papille vallate"),
    ("palatine tonsil", "Tonsille"),
    ("pharyngeal tonsil", "Adenoidi"),
    ("splenorenal ligament", "Legamento lienorenale"),
    ("gastrosplenic ligament", "Legamento gastrolienale"),
    ("gallbladder", "Colecisti"),
    ("greater omentum", "Grande epiploon"),
    ("parotid duct", "Dotto di Stenone"),
    ("submandibular duct", "Dotto di Wharton"),
    // Urogenital and endocrine.
    ("renal medulla", "Piramidi renali"),
    ("renal medulla", "Papille renali"),
    ("renal cortex", "Colonne renali"),
    ("renal cortex", "Corteccia renale"),
    ("renal pelvis", "Calici renali"),
    ("renal pelvis", "Bacinetto renale"),
    ("perirenal fat capsule", "Grasso perirenale"),
    ("renal fascia", "Fascia di Gerota"),
    ("bulbo-urethral gland", "Ghiandola di Cowper"),
    ("seminal gland", "Vescichetta seminale"),
    ("ductus deferens", "Vaso deferente"),
    ("ductus deferens", "Canale deferente"),
    ("spermatic cord", "Cordone spermatico"),
    ("testis", "Didimo"),
    ("perineal body", "Centro tendineo del perineo"),
    (
        "fibromuscular tissue of prostate",
        "Stroma fibromuscolare anteriore",
    ),
    (
        "fibromuscular tissue of prostate",
        "Anterior fibromuscular stroma",
    ),
    (
        "transitional zone of prostate",
        "Transition zone of prostate",
    ),
    ("ureteric orifice", "Orifizio ureterale"),
    ("ureteric orifice", "Orifizi ureterali"),
    (
        "male external urethral sphincter",
        "Sfintere striato dell'uretra",
    ),
    ("infundibular stalk", "Infundibolo"),
    ("infundibular stalk", "Peduncolo ipofisario"),
    ("hypophysis", "Ghiandola pituitaria"),
    ("pineal gland", "Epifisi cerebrale"),
    ("suprarenal gland", "Surrene"),
    ("thyroid gland", "Tiroide"),
    ("superior parathyroid gland", "Paratiroide superiore"),
    ("inferior parathyroid gland", "Paratiroide inferiore"),
    ("left corpus cavernosum of penis", "Corpi cavernosi"),
    ("right corpus cavernosum of penis", "Corpi cavernosi"),
    // Head and larynx.
    ("lens", "Lente"),
    ("zonular fibres", "Zonula di Zinn"),
    ("optic disc", "Papilla ottica"),
    ("auditory tube", "Tromba di Eustachio"),
    ("external acoustic meatus", "Condotto uditivo esterno"),
    ("tympanic cavity", "Cassa del timpano"),
    ("cochlea", "Chiocciola"),
    ("vocal fold", "Plica vocale"),
    ("vestibular fold", "Falsa corda vocale"),
    ("buccal fat pad", "Bolla di Bichat"),
    ("upper third molar tooth", "Dente del giudizio superiore"),
    ("lower third molar tooth", "Dente del giudizio inferiore"),
    ("orbital fat body", "Grasso orbitario"),
    ("maxillary sinus", "Antro di Highmore"),
    ("medial palpebral ligament", "Tendine cantale mediale"),
    // Central nervous system.
    ("white matter of telencephalon", "Corona radiata"),
    ("white matter of telencephalon", "Sostanza bianca cerebrale"),
    ("white matter of cerebellum", "Albero della vita"),
    ("white matter of cerebellum", "Arbor vitae"),
    ("spinal dura", "Sacco durale"),
    ("spinal dura", "Dura madre"),
    ("cranial dura", "Dura madre"),
    ("cranial dura", "Pachimeninge"),
    ("diaphragma sellae", "Tenda dell'ipofisi"),
    ("filum terminale internum", "Filum terminale"),
    ("filum terminale externum", "Legamento coccigeo"),
    ("substantia nigra", "Locus niger"),
    ("substantia nigra", "Substantia nigra"),
    ("subthalamic nucleus", "Corpo di Luys"),
    ("claustrum", "Antimuro"),
    ("middle cerebellar peduncle", "Braccio del ponte"),
    ("inferior cerebellar peduncle", "Corpo restiforme"),
    ("spinal cord", "Cono midollare"),
    ("posterolateral tract", "Fascio di Lissauer"),
    ("gracile fasciculus", "Fascio di Goll"),
    ("cuneate fasciculus", "Fascio di Burdach"),
    ("transverse temporal gyri", "Giri di Heschl"),
    ("insula", "Lobo dell'insula"),
    // Peripheral nerves.
    ("vagus nerve (x)", "Nervo pneumogastrico"),
    ("recurrent laryngeal nerve", "Nervo ricorrente"),
    ("cervicothoracic ganglion", "Ganglio stellato"),
    ("coeliac plexus", "Plesso solare"),
    ("coeliac ganglion", "Ganglio semilunare"),
    ("trigeminal ganglion", "Ganglio di Gasser"),
    ("trigeminal ganglion", "Ganglio semilunare di Gasser"),
    ("pterygopalatine ganglion", "Ganglio sfenopalatino"),
    ("greater occipital nerve", "Nervo di Arnold"),
    ("superior hypogastric plexus", "Nervo presacrale"),
    ("inferior hypogastric plexus", "Plesso pelvico"),
    ("inferior anal nerves", "Nervi emorroidari inferiori"),
    ("infra-orbital nerve", "Nervo sottorbitario"),
    ("supra-orbital nerve", "Nervo sopraorbitario"),
    ("supratrochlear nerve", "Nervo sopratrocleare"),
    (
        "lateral cord of brachial plexus",
        "Tronco secondario laterale del plesso brachiale",
    ),
    (
        "medial cord of brachial plexus",
        "Tronco secondario mediale del plesso brachiale",
    ),
    ("ansa cervicalis", "Ansa dell'ipoglosso"),
    ("sacral plexus", "Plesso ischiatico"),
    ("spinal ganglion", "Ganglio della radice dorsale"),
    ("abdominal aortic plexus", "Plesso intermesenterico"),
    ("sympathetic trunk", "Catena del simpatico"),
    ("auriculotemporal nerve", "Nervo auricolo-temporale"),
    (
        "lateral sural cutaneous nerve",
        "Nervo cutaneo laterale del polpaccio",
    ),
    // Muscles and joints.
    ("pubo-analis", "Puborettale"),
    ("pubo-analis", "Pubo-anale"),
    ("radial foveola", "Tabacchiera anatomica"),
    ("ligament of head of femur", "Legamento rotondo del femore"),
    ("tendon of quadriceps femoris", "Tendine quadricipitale"),
    ("common extensor tendon", "Tendine comune degli estensori"),
    ("common flexor tendon", "Tendine comune dei flessori"),
    ("central tendon", "Centro frenico"),
    ("lacunar ligament", "Legamento di Gimbernat"),
    ("anterior meniscofemoral ligament", "Legamento di Humphrey"),
    ("posterior meniscofemoral ligament", "Legamento di Wrisberg"),
    ("inferior pubic ligament", "Legamento arcuato del pube"),
    ("rectus sheath", "Guaina dei retti"),
    ("subcutaneous olecranon bursa", "Borsa olecranica"),
    ("plantar calcaneonavicular ligament", "Spring ligament"),
    ("calcaneonavicular ligament", "Legamento calcaneo-scafoideo"),
    ("talonavicular ligament", "Legamento astragalo-scafoideo"),
    ("frenula capsulae", "Retinacoli di Weitbrecht"),
    ("psoas minor", "Psoas minore"),
    // Vessels and nodes.
    (
        "superior anorectal artery",
        "Arteria emorroidaria superiore",
    ),
    ("middle anorectal artery", "Arteria emorroidaria media"),
    (
        "inferior anorectal artery",
        "Arteria emorroidaria inferiore",
    ),
    ("superior anorectal vein", "Vena emorroidaria superiore"),
    (
        "right gastro-omental artery",
        "Arteria gastro-omentale destra",
    ),
    (
        "left gastro-omental artery",
        "Arteria gastro-omentale sinistra",
    ),
    ("right gastro-omental vein", "Vena gastro-omentale destra"),
    ("left gastro-omental vein", "Vena gastro-omentale sinistra"),
    ("great cerebral vein", "Vena di Galeno"),
    ("superior anastomotic vein", "Vena di Trolard"),
    ("inferior anastomotic vein", "Vena di Labbé"),
    ("basal vein", "Vena di Rosenthal"),
    (
        "superficial middle cerebral vein",
        "Vena silviana superficiale",
    ),
    ("confluence of sinuses", "Torculare di Erofilo"),
    ("great radicular artery", "Arteria di Adamkiewicz"),
    (
        "inferior interventricular artery",
        "Arteria discendente posteriore",
    ),
    (
        "anterior interventricular artery",
        "Arteria discendente anteriore",
    ),
    ("right marginal vein of heart", "Vena marginale destra"),
    ("left marginal vein of heart", "Vena marginale sinistra"),
    (
        "inferior vein of left ventricle",
        "Vena posteriore del ventricolo sinistro",
    ),
    (
        "dorsal scapular artery",
        "Ramo profondo dell'arteria trasversa del collo",
    ),
    ("intermediate hepatic vein", "Vena epatica media"),
    ("splenic artery", "Arteria lienale"),
    ("suprascapular vein", "Vena trasversa della scapola"),
    ("ligamentum arteriosum", "Legamento di Botallo"),
    ("cisterna chyli", "Cisterna di Pecquet"),
    ("lateral aortic nodes", "Linfonodi para-aortici"),
    ("lateral caval nodes", "Linfonodi paracavali"),
    ("right lymphatic duct", "Grande vena linfatica"),
    // Thorax.
    ("atrioventricular bundle", "Fascio di His"),
    ("sinu-atrial node", "Nodo del seno"),
    ("sinu-atrial node", "Nodo di Keith e Flack"),
    ("atrioventricular node", "Nodo di Aschoff-Tawara"),
    ("subendocardial branches", "Fibre di Purkinje"),
    ("septomarginal trabecula", "Banda moderatrice"),
    (
        "superior papillary muscle of left ventricle",
        "Muscolo papillare anterolaterale",
    ),
    (
        "inferior papillary muscle of left ventricle",
        "Muscolo papillare posteromediale",
    ),
    (
        "superior leaflet of right atrioventricular valve",
        "Lembo anteriore della tricuspide",
    ),
    (
        "inferior leaflet of right atrioventricular valve",
        "Lembo posteriore della tricuspide",
    ),
    ("subcutaneous tissue", "Ipoderma"),
    ("subcutaneous tissue", "Grasso sottocutaneo"),
    ("red bone marrow", "Midollo rosso"),
    ("yellow bone marrow", "Midollo giallo"),
    ("skin", "Pelle"),
];

/// Lower-cases, strips diacritics (precomposed Latin-1/Latin Extended-A
/// letters and combining marks), maps every non-alphanumeric run to a single
/// space and trims. `"Dell'Òmero-Sx"` → `"dell omero sx"`.
pub fn normalize(s: &str) -> String {
    let mut out = String::with_capacity(s.len());
    let mut pending_space = false;
    for ch in s.chars() {
        if ('\u{0300}'..='\u{036F}').contains(&ch) {
            continue; // combining diacritical marks (decomposed input)
        }
        let mapped = fold_char(ch);
        match mapped {
            Folded::One(c) if c.is_alphanumeric() => {
                if pending_space && !out.is_empty() {
                    out.push(' ');
                }
                pending_space = false;
                for l in c.to_lowercase() {
                    out.push(l);
                }
            }
            Folded::Two(a, b) => {
                if pending_space && !out.is_empty() {
                    out.push(' ');
                }
                pending_space = false;
                out.push(a);
                out.push(b);
            }
            Folded::One(_) => pending_space = true,
        }
    }
    out
}

enum Folded {
    One(char),
    Two(char, char),
}

fn fold_char(c: char) -> Folded {
    use Folded::*;
    let lc = match c {
        'À'..='Å' | 'à'..='å' | 'Ā' | 'ā' | 'Ă' | 'ă' | 'Ą' | 'ą' => 'a',
        'Æ' | 'æ' => return Two('a', 'e'),
        'Ç' | 'ç' | 'Ć' | 'ć' | 'Č' | 'č' => 'c',
        'Ď' | 'ď' | 'Đ' | 'đ' => 'd',
        'È'..='Ë' | 'è'..='ë' | 'Ē' | 'ē' | 'Ė' | 'ė' | 'Ę' | 'ę' | 'Ě' | 'ě' => 'e',
        'Ì'..='Ï' | 'ì'..='ï' | 'Ī' | 'ī' | 'Į' | 'į' | 'İ' | 'ı' => 'i',
        'Ñ' | 'ñ' | 'Ń' | 'ń' | 'Ň' | 'ň' => 'n',
        'Ò'..='Ö' | 'Ø' | 'ò'..='ö' | 'ø' | 'Ō' | 'ō' | 'Ő' | 'ő' => 'o',
        'Œ' | 'œ' => return Two('o', 'e'),
        'Ř' | 'ř' => 'r',
        'Ś' | 'ś' | 'Š' | 'š' | 'Ş' | 'ş' => 's',
        'ß' => return Two('s', 's'),
        'Ť' | 'ť' | 'Ţ' | 'ţ' => 't',
        'Ù'..='Ü' | 'ù'..='ü' | 'Ū' | 'ū' | 'Ů' | 'ů' | 'Ű' | 'ű' => 'u',
        'Ý' | 'ý' | 'ÿ' | 'Ÿ' => 'y',
        'Ź' | 'ź' | 'Ż' | 'ż' | 'Ž' | 'ž' => 'z',
        other => other,
    };
    One(lc)
}

/// What a hit points to. Joint/movement values are indices into
/// `Content::joints` / `Joint::movements`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SearchTarget {
    /// Representative structure of a key (first in content order; both sides
    /// share one hit — use `Content::structures_by_key` for all of them).
    Structure(StructureId),
    Joint(usize),
    Movement {
        joint: usize,
        movement: usize,
    },
}

/// Match class, best first (`Exact < Prefix < …` in `Ord`).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum MatchKind {
    Exact,
    Prefix,
    WordPrefix,
    Substring,
    /// At most one typo (insertion, deletion, substitution or adjacent
    /// swap) in one query word of five or more letters.
    Fuzzy,
}

impl MatchKind {
    /// Dominant term of the score.
    fn rank(self) -> u32 {
        match self {
            MatchKind::Exact => 5,
            MatchKind::Prefix => 4,
            MatchKind::WordPrefix => 3,
            MatchKind::Substring => 2,
            MatchKind::Fuzzy => 1,
        }
    }
}

/// Which field matched.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum MatchField {
    NameIt,
    NameLa,
    NameEn,
    /// Muscle group (`MuscleCard::group_it`).
    Group,
    Movement,
    Joint,
}

impl MatchField {
    /// Italian name > joint/movement > Latin > English > group.
    fn rank(self) -> u32 {
        match self {
            MatchField::NameIt => 4,
            MatchField::Movement | MatchField::Joint => 3,
            MatchField::NameLa => 2,
            MatchField::NameEn => 1,
            MatchField::Group => 0,
        }
    }
}

// Score layout (u32, higher is better), each term strictly dominating the
// next so the order is lexicographic and deterministic:
//   class * 10_000_000   exact > prefix > word-prefix > substring > fuzzy
// + field * 1_000_000    Italian > Latin > English > group
// + quality * 200_000    0..=3, boundary / first-word refinements
// + prior (< 200_000)    structure importance, see `structure_prior`
// + (999 - name length)  shorter name wins the remaining ties
const CLASS_UNIT: u32 = 10_000_000;
const FIELD_UNIT: u32 = 1_000_000;
const QUALITY_UNIT: u32 = 200_000;
const PRIOR_MAX: u32 = 199_000;
const LEN_CAP: usize = 999;
/// Fuzzy matching only runs when fewer targets than this matched exactly.
const FUZZY_FALLBACK: usize = 5;

/// Importance of a structure derived only from [`Content`]: group
/// structures (those other structures are parts of) above their parts, then
/// muscles with a card, structures with geometry, muscles/bones, and finally
/// how many movements cite the structure (a "commonness" proxy).
fn structure_prior(
    has_children: bool,
    has_card: bool,
    has_mesh: bool,
    core: bool,
    movements: u32,
) -> u32 {
    let mut p = 0;
    if has_children {
        p += 100_000;
    }
    if has_card {
        p += 40_000;
    }
    if has_mesh {
        p += 20_000;
    }
    if core {
        p += 10_000;
    }
    p += movements.min(30) * 500;
    p.min(PRIOR_MAX)
}

#[derive(Debug, Clone, PartialEq)]
pub struct SearchHit {
    pub target: SearchTarget,
    /// Higher is better; only meaningful for ordering.
    pub score: u32,
    pub kind: MatchKind,
    pub field: MatchField,
    /// The matched text as written in the content (e.g. "Flessione (Gomito)").
    pub label: String,
}

#[derive(Debug, Clone)]
struct Entry {
    target: SearchTarget,
    field: MatchField,
    label: String,
    norm: String,
    /// Normalised with spaces removed (for "sternoioideo" vs "sterno-ioideo").
    compact: String,
    /// Structure importance (0 for joints and movements).
    prior: u32,
}

/// Prebuilt search index.
#[derive(Debug, Clone, Default)]
pub struct SearchIndex {
    entries: Vec<Entry>,
}

impl SearchIndex {
    pub fn build(content: &Content) -> Self {
        let mut idx = SearchIndex::default();

        // Key-level facts used for the structure prior.
        let key_of: HashMap<StructureId, String> = content
            .structures
            .iter()
            .map(|s| (s.id, s.key.to_ascii_lowercase()))
            .collect();
        let mut groups: HashSet<String> = HashSet::new();
        let mut meshes: HashSet<String> = HashSet::new();
        for s in &content.structures {
            if let Some(k) = s.parent.and_then(|p| key_of.get(&p)) {
                groups.insert(k.clone());
            }
            if s.mesh.is_some() {
                meshes.insert(key_of[&s.id].clone());
            }
        }
        let cards: HashSet<String> = content
            .muscles
            .iter()
            .map(|m| m.key.to_ascii_lowercase())
            .collect();
        let mut moves: HashMap<String, u32> = HashMap::new();
        for mv in content.joints.iter().flat_map(|j| &j.movements) {
            let keys = mv
                .agonists
                .iter()
                .chain(&mv.synergists)
                .chain(&mv.antagonists);
            for k in keys {
                *moves.entry(k.to_ascii_lowercase()).or_insert(0) += 1;
            }
        }

        let mut rep: HashMap<String, StructureId> = HashMap::new();
        let mut prior_of: HashMap<StructureId, u32> = HashMap::new();
        for s in &content.structures {
            let k = s.key.to_ascii_lowercase();
            if rep.contains_key(&k) {
                continue;
            }
            let prior = structure_prior(
                groups.contains(&k),
                cards.contains(&k),
                meshes.contains(&k),
                matches!(s.system, System::Muscoli | System::Ossa),
                moves.get(&k).copied().unwrap_or(0),
            );
            rep.insert(k, s.id);
            prior_of.insert(s.id, prior);
            let t = SearchTarget::Structure(s.id);
            idx.push(t, MatchField::NameIt, &s.name_it, prior);
            idx.push(t, MatchField::NameLa, &s.name_la, prior);
            idx.push(t, MatchField::NameEn, &s.name_en, prior);
            for (_, term) in SYNONYMS.iter().filter(|(sk, _)| *sk == s.key) {
                idx.push_as(t, MatchField::NameIt, &s.name_it, term, prior);
            }
        }
        for m in &content.muscles {
            let Some(&id) = rep.get(&m.key.to_ascii_lowercase()) else {
                continue;
            };
            let t = SearchTarget::Structure(id);
            let prior = prior_of.get(&id).copied().unwrap_or(0);
            idx.push(t, MatchField::NameIt, &m.name_it, prior);
            idx.push(t, MatchField::Group, &m.group_it, prior);
        }
        for (ji, j) in content.joints.iter().enumerate() {
            idx.push(SearchTarget::Joint(ji), MatchField::Joint, &j.name_it, 0);
            for (mi, mv) in j.movements.iter().enumerate() {
                let t = SearchTarget::Movement {
                    joint: ji,
                    movement: mi,
                };
                let label = if j.name_it.is_empty() {
                    mv.name_it.clone()
                } else {
                    format!("{} ({})", mv.name_it, j.name_it)
                };
                idx.push(t, MatchField::Movement, &label, 0);
            }
        }
        idx
    }

    fn push(&mut self, target: SearchTarget, field: MatchField, text: &str, prior: u32) {
        self.push_as(target, field, text, text, prior);
    }

    /// Entry matched on `text` but labelled `label` (synonyms).
    fn push_as(
        &mut self,
        target: SearchTarget,
        field: MatchField,
        label: &str,
        text: &str,
        prior: u32,
    ) {
        let norm = normalize(text);
        if norm.is_empty() {
            return;
        }
        // Skip exact duplicates for the same target (e.g. Latin == English).
        if self
            .entries
            .iter()
            .rev()
            .take(8)
            .any(|e| e.target == target && e.norm == norm)
        {
            return;
        }
        let compact = norm.replace(' ', "");
        self.entries.push(Entry {
            target,
            field,
            label: label.to_owned(),
            norm,
            compact,
            prior,
        });
    }

    pub fn len(&self) -> usize {
        self.entries.len()
    }

    pub fn is_empty(&self) -> bool {
        self.entries.is_empty()
    }

    /// Up to `limit` hits, best first, one per target. Deterministic: equal
    /// scores fall back to index (content) order.
    pub fn search(&self, query: &str, limit: usize) -> Vec<SearchHit> {
        let q = normalize(query);
        if q.is_empty() || limit == 0 {
            return Vec::new();
        }
        let tokens: Vec<&str> = q.split(' ').collect();
        let q_compact = q.replace(' ', "");
        let allow_fuzzy = q_compact.chars().count() >= 5;
        // (hit, entry index) per target.
        let mut best: HashMap<SearchTarget, (SearchHit, usize)> = HashMap::new();
        let consider = |best: &mut HashMap<SearchTarget, (SearchHit, usize)>,
                        i: usize,
                        e: &Entry,
                        kind: MatchKind,
                        quality: u32| {
            let len = e.norm.len().min(LEN_CAP) as u32;
            let score = kind.rank() * CLASS_UNIT
                + e.field.rank() * FIELD_UNIT
                + quality.min(3) * QUALITY_UNIT
                + e.prior.min(PRIOR_MAX)
                + (LEN_CAP as u32 - len);
            let better = best
                .get(&e.target)
                .is_none_or(|(h, hi)| score > h.score || (score == h.score && i < *hi));
            if better {
                best.insert(
                    e.target,
                    (
                        SearchHit {
                            target: e.target,
                            score,
                            kind,
                            field: e.field,
                            label: e.label.clone(),
                        },
                        i,
                    ),
                );
            }
        };
        for (i, e) in self.entries.iter().enumerate() {
            if let Some((kind, quality)) = classify(e, &q, &tokens, &q_compact) {
                consider(&mut best, i, e, kind, quality);
            }
        }
        // Typo tolerance is a fallback: with plenty of real matches, fuzzy
        // noise ("aorta" ~ "porta") would only add clutter.
        if allow_fuzzy && best.len() < FUZZY_FALLBACK {
            for (i, e) in self.entries.iter().enumerate() {
                if fuzzy_match(&e.norm, &tokens) {
                    consider(&mut best, i, e, MatchKind::Fuzzy, 0);
                }
            }
        }
        let mut hits: Vec<(SearchHit, usize)> = best.into_values().collect();
        hits.sort_by(|a, b| b.0.score.cmp(&a.0.score).then(a.1.cmp(&b.1)));
        hits.truncate(limit);
        hits.into_iter().map(|(h, _)| h).collect()
    }
}

/// Returns the match class plus a quality refinement (0..=1) within it.
fn classify(e: &Entry, q: &str, tokens: &[&str], q_compact: &str) -> Option<(MatchKind, u32)> {
    if e.norm == q {
        return Some((MatchKind::Exact, 0));
    }
    if e.norm.starts_with(q) {
        // Bonus when the query ends on a word boundary ("bicipite" in
        // "bicipite brachiale" vs "bici" in "bicipite").
        let boundary = e.norm.as_bytes().get(q.len()) == Some(&b' ');
        return Some((MatchKind::Prefix, u32::from(boundary)));
    }
    if tokens
        .iter()
        .all(|t| e.norm.split(' ').any(|w| w.starts_with(t)))
    {
        let first = e
            .norm
            .split(' ')
            .next()
            .is_some_and(|w| w.starts_with(tokens[0]));
        return Some((MatchKind::WordPrefix, u32::from(first)));
    }
    if tokens.iter().all(|t| e.norm.contains(t)) || e.compact.contains(q_compact) {
        return Some((MatchKind::Substring, 0));
    }
    None
}

/// Every token is a word prefix, except exactly one token of >= 5 letters
/// that is within one edit of a word (or of a same-length-ish word prefix).
fn fuzzy_match(norm: &str, tokens: &[&str]) -> bool {
    let mut typo_used = false;
    for t in tokens {
        if norm.split(' ').any(|w| w.starts_with(t)) {
            continue;
        }
        if typo_used || t.len() < 5 {
            return false;
        }
        if !norm.split(' ').any(|w| fuzzy_word(t, w)) {
            return false;
        }
        typo_used = true;
    }
    typo_used
}

/// `token` within one edit of `word` or of a prefix of `word` of similar
/// length (the user may still be typing).
fn fuzzy_word(token: &str, word: &str) -> bool {
    let (t, w) = (token.as_bytes(), word.as_bytes());
    if w.len() + 1 < t.len() {
        return false;
    }
    (t.len().saturating_sub(1)..=t.len() + 1)
        .filter(|&n| n <= w.len())
        .any(|n| within_one_edit(t, &w[..n]))
}

/// Damerau-style distance <= 1 (insert, delete, substitute, swap adjacent).
fn within_one_edit(a: &[u8], b: &[u8]) -> bool {
    if a.len().abs_diff(b.len()) > 1 {
        return false;
    }
    if a.len() == b.len() {
        let Some(i) = a.iter().zip(b).position(|(x, y)| x != y) else {
            return true;
        };
        if a[i + 1..] == b[i + 1..] {
            return true; // substitution
        }
        return i + 1 < a.len() && a[i] == b[i + 1] && a[i + 1] == b[i] && a[i + 2..] == b[i + 2..];
    }
    let (long, short) = if a.len() > b.len() { (a, b) } else { (b, a) };
    let i = long
        .iter()
        .zip(short)
        .position(|(x, y)| x != y)
        .unwrap_or(short.len());
    long[i + 1..] == short[i..]
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::model::tests::sample;
    use crate::model::{Side, Structure, System};

    #[test]
    fn normalization() {
        assert_eq!(normalize("Òmero"), "omero");
        assert_eq!(normalize("  Dell'Avambraccio--SX "), "dell avambraccio sx");
        assert_eq!(normalize("BÌCÌPITE"), "bicipite");
        assert_eq!(normalize("Bicipite\u{0301}"), "bicipite"); // combining acute
        assert_eq!(normalize("Œsophagus"), "oesophagus");
        assert_eq!(normalize("Straße"), "strasse");
        assert_eq!(normalize("C5–C7"), "c5 c7");
        assert_eq!(normalize("!!!"), "");
    }

    fn targets(hits: &[SearchHit]) -> Vec<SearchTarget> {
        hits.iter().map(|h| h.target).collect()
    }

    #[test]
    fn bicipite() {
        let c = sample();
        let idx = SearchIndex::build(&c);
        let hits = idx.search("bicipite", 10);
        let t = targets(&hits);
        // Both sides of biceps brachii collapse into one hit.
        assert_eq!(t.len(), 2, "{hits:?}");
        assert!(t.contains(&SearchTarget::Structure(StructureId(1))));
        assert!(t.contains(&SearchTarget::Structure(StructureId(5))));
        assert!(hits.iter().all(|h| h.kind == MatchKind::Prefix));
        // Accents and case in the query are ignored.
        assert_eq!(targets(&idx.search("BÌCIPITE", 10)), t);
        // Exact beats prefix.
        let hits = idx.search("bicipite femorale", 10);
        assert_eq!(hits[0].target, SearchTarget::Structure(StructureId(5)));
        assert_eq!(hits[0].kind, MatchKind::Exact);
    }

    #[test]
    fn synonyms_find_the_structure_under_its_own_name() {
        use crate::model::tests::structure;
        use crate::model::Side;
        let c = Content {
            structures: vec![structure(
                0,
                "calcaneal tendon",
                "Tendine calcaneare",
                "Tendo calcaneus",
                "Calcaneal tendon",
                System::Muscoli,
                Side::Left,
            )],
            ..Default::default()
        };
        let idx = SearchIndex::build(&c);
        for q in ["tendine di achille", "achille", "tendine d'achille"] {
            let hits = idx.search(q, 5);
            assert_eq!(hits.len(), 1, "{q}: {hits:?}");
            assert_eq!(hits[0].label, "Tendine calcaneare");
            assert_eq!(hits[0].field, MatchField::NameIt);
        }
        for (k, t) in SYNONYMS {
            assert_eq!(crate::normalize_key(k), *k);
            assert!(!t.is_empty());
        }
    }

    #[test]
    fn tricipite_surale() {
        let c = sample();
        let idx = SearchIndex::build(&c);
        let hits = idx.search("tricipite surale", 10);
        assert_eq!(hits.len(), 1, "{hits:?}");
        assert_eq!(hits[0].target, SearchTarget::Structure(StructureId(4)));
        assert_eq!(hits[0].kind, MatchKind::Exact);
        // Word prefixes in any order.
        let hits = idx.search("sur tric", 10);
        assert_eq!(hits[0].target, SearchTarget::Structure(StructureId(4)));
        assert_eq!(hits[0].kind, MatchKind::WordPrefix);
        // Plain "tricipite" returns both, the Italian names win.
        let hits = idx.search("tricipite", 10);
        assert_eq!(hits.len(), 2);
    }

    #[test]
    fn ranking_order() {
        let mut c = sample();
        // Build a set exercising all four classes for the query "brachiale".
        c.structures.push(Structure {
            name_it: "Arteria profonda brachiale".into(),
            ..c.structures[8].clone()
        });
        let n = c.structures.len() as u32 - 1;
        c.structures.last_mut().unwrap().id = StructureId(n);
        c.structures.last_mut().unwrap().key = "deep brachial artery".into();
        c.structures.last_mut().unwrap().system = System::Arterie;
        c.structures.push(Structure {
            id: StructureId(n + 1),
            key: "coracobrachialis".into(),
            name_it: "Coracobrachiale".into(),
            name_la: String::new(),
            name_en: String::new(),
            side: Side::Left,
            ..c.structures[8].clone()
        });
        let idx = SearchIndex::build(&c);
        let hits = idx.search("brachiale", 10);
        let kinds: Vec<MatchKind> = hits.iter().map(|h| h.kind).collect();
        assert_eq!(hits[0].target, SearchTarget::Structure(StructureId(8)));
        assert_eq!(kinds[0], MatchKind::Exact);
        let pos = |id: u32| {
            hits.iter()
                .position(|h| h.target == SearchTarget::Structure(StructureId(id)))
                .unwrap()
        };
        // word-prefix ("Bicipite brachiale") before substring ("Coracobrachiale").
        assert!(pos(1) < pos(n + 1));
        assert_eq!(hits[pos(n + 1)].kind, MatchKind::Substring);
        assert_eq!(hits[pos(1)].kind, MatchKind::WordPrefix);
        // Sorted by score.
        assert!(hits.windows(2).all(|w| w[0].score >= w[1].score));
        assert!(kinds.windows(2).all(|w| w[0] <= w[1]));
        // Limit.
        assert_eq!(idx.search("brachiale", 2).len(), 2);
        assert!(idx.search("", 10).is_empty());
        assert!(idx.search("   ", 10).is_empty());
        assert!(idx.search("zzzz", 10).is_empty());
    }

    #[test]
    fn accents_in_content() {
        let c = sample();
        let idx = SearchIndex::build(&c);
        assert_eq!(
            idx.search("omero", 5)[0].target,
            SearchTarget::Structure(StructureId(6))
        );
        assert_eq!(idx.search("omero", 5)[0].kind, MatchKind::Exact);
        let h = idx.search("scapola", 5);
        assert_eq!(h[0].target, SearchTarget::Structure(StructureId(7)));
        // Punctuation-insensitive compact match.
        let h = idx.search("sternoioideo", 5);
        assert_eq!(h[0].target, SearchTarget::Structure(StructureId(9)));
        assert_eq!(h[0].kind, MatchKind::Substring);
    }

    #[test]
    fn latin_english_group_movement_joint() {
        let c = sample();
        let idx = SearchIndex::build(&c);
        let h = idx.search("musculus biceps", 5);
        assert_eq!(h[0].field, MatchField::NameLa);
        let h = idx.search("triceps surae", 5);
        assert_eq!(h[0].target, SearchTarget::Structure(StructureId(4)));
        // Muscle group returns its members.
        let h = idx.search("loggia anteriore", 10);
        let t = targets(&h);
        assert!(t.contains(&SearchTarget::Structure(StructureId(1))));
        assert!(t.contains(&SearchTarget::Structure(StructureId(8))));
        assert!(h.iter().all(|x| x.field == MatchField::Group));
        // Movements.
        let h = idx.search("flessione", 5);
        assert_eq!(
            h[0].target,
            SearchTarget::Movement {
                joint: 0,
                movement: 0
            }
        );
        assert_eq!(h[0].label, "Flessione (Gomito)");
        let h = idx.search("estensione gomito", 5);
        assert_eq!(
            h[0].target,
            SearchTarget::Movement {
                joint: 0,
                movement: 1
            }
        );
        let h = idx.search("supinazione avambraccio", 5);
        assert_eq!(
            h[0].target,
            SearchTarget::Movement {
                joint: 0,
                movement: 2
            }
        );
        // Joint itself ranks above its movements for the joint name.
        let h = idx.search("gomito", 5);
        assert_eq!(h[0].target, SearchTarget::Joint(0));
    }

    #[test]
    fn scales_to_thousands() {
        let mut c = sample();
        let words = ["muscolo", "arteria", "nervo", "vena", "legamento", "osso"];
        let adj = [
            "superiore",
            "inferiore",
            "laterale",
            "mediale",
            "profondo",
            "superficiale",
            "lungo",
            "breve",
        ];
        for i in 0..6000u32 {
            let it = format!(
                "{} {} {} {}",
                words[i as usize % 6],
                adj[(i as usize / 6) % 8],
                adj[(i as usize / 48) % 8],
                i
            );
            c.structures.push(Structure {
                id: StructureId(100 + i),
                key: format!("k{i}"),
                name_it: it.clone(),
                name_la: format!("latinum {i}"),
                name_en: format!("english {i}"),
                ..c.structures[1].clone()
            });
        }
        let idx = SearchIndex::build(&c);
        assert!(idx.len() > 18_000);
        let start = std::time::Instant::now();
        let queries = [
            "m",
            "mu",
            "mus",
            "musc",
            "muscolo l",
            "muscolo lat",
            "arteria prof",
            "e",
            "zz",
        ];
        for q in queries {
            let _ = idx.search(q, 50);
        }
        let per_query = start.elapsed() / queries.len() as u32;
        // Generous bound so the test holds in unoptimised debug builds.
        assert!(per_query.as_millis() < 100, "per query {per_query:?}");
        let h = idx.search("nervo mediale breve 1234", 5);
        assert!(h.iter().all(|x| x.label.contains("1234")));
    }

    fn real_index() -> Option<(Content, SearchIndex)> {
        let path =
            std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../assets/atlante.pack");
        if !path.exists() {
            eprintln!("atlante.pack assente: test sul pack reale saltato");
            return None;
        }
        let pack = crate::pack::Pack::read_file(path).expect("pack");
        let c = pack.content().expect("contenuti");
        let idx = SearchIndex::build(&c);
        Some((c, idx))
    }

    /// (query, expected prefix of the top hit's label), on the real pack.
    const REAL_TOP: &[(&str, &str)] = &[
        ("bicip", "Bicipite brachiale"),
        ("BÌCIP", "Bicipite brachiale"),
        ("bicipte", "Bicipite brachiale"),
        ("bicipite brachiale", "Bicipite brachiale"),
        ("bicipite fem", "Bicipite femorale"),
        ("tricipite", "Tricipite brachiale"),
        ("tricipte", "Tricipite brachiale"),
        ("delt", "Deltoide"),
        ("deltoide", "Deltoide"),
        ("gluteo", "Grande gluteo"),
        ("femore", "Femore"),
        ("FÈMORE", "Femore"),
        ("omero", "Omero"),
        ("quadric", "Quadricipite femorale"),
        ("diafr", "Diaframma"),
        ("nervo sciatico", "Nervo ischiatico (sciatico)"),
        ("nervo sciatco", "Nervo ischiatico (sciatico)"),
        ("aorta", "Aorta"),
        ("sternocl", "Sternocleidomastoideo"),
        ("grande pettorale", "Grande pettorale"),
        ("pettorale grande", "Grande pettorale"),
        ("gran dorsale", "Grande dorsale"),
        ("trapezio", "Trapezio"),
        ("sartorio", "Sartorio"),
        ("gastrocnemio", "Gastrocnemio"),
        ("tibia", "Tibia"),
        ("clavicola", "Clavicola"),
        ("rotula", "Rotula"),
        ("fegato", "Fegato"),
        ("arteria femorale", "Arteria femorale"),
        ("vena cava", "Vena cava superiore"),
        ("retto addome", "Retto dell'addome"),
        ("gomito", "Gomito"),
        ("flessione gomito", "Flessione"),
        ("spalla", "Spalla"),
        ("tendine di achille", "Tendine calcaneare"),
        ("achille", "Tendine calcaneare"),
        ("valvola tricuspide", "Lembo"),
        ("cuore", "Cuore"),
        ("encefalo", "Encefalo"),
        ("rene", "Rene"),
        ("tendine rotuleo", "Legamento rotuleo"),
        ("menisco interno", "Menisco mediale"),
        (
            "collaterale mediale del ginocchio",
            "Parte superficiale del legamento collaterale tibiale",
        ),
        (
            "legamento di bertin",
            "Parte discendente del legamento ileofemorale",
        ),
        (
            "primo interosseo dorsale della mano",
            "Primo interosseo dorsale della mano",
        ),
        ("sesamoide tibiale", "Osso sesamoide mediale dell'alluce"),
        ("lacerto fibroso", "Aponeurosi bicipitale"),
        ("cuffia degli estensori", "Espansione degli estensori"),
        ("puleggia a2 indice", "Puleggia A2 dell'indice"),
        ("placche volari", "Legamenti palmari"),
    ];

    #[test]
    fn real_pack_table() {
        let Some((_, idx)) = real_index() else { return };
        for (q, want) in REAL_TOP {
            let hits = idx.search(q, 20);
            let top = hits
                .first()
                .unwrap_or_else(|| panic!("nessun risultato per {q:?}"));
            assert!(
                top.label.starts_with(want),
                "{q:?}: atteso {want:?}, primo {:?} ({:?}); {:?}",
                top.label,
                top.kind,
                hits.iter()
                    .take(5)
                    .map(|h| h.label.as_str())
                    .collect::<Vec<_>>()
            );
        }
        assert!(REAL_TOP.len() >= 25);
    }

    /// Split parts, capsules and organ groups added from open data: card
    /// join through the parent, joint stabilisers, curated descriptions.
    #[test]
    fn real_pack_new_structures() {
        let Some((c, idx)) = real_index() else { return };
        let one = |key: &str| {
            c.structure_by_key_side(key, crate::Side::Left)
                .unwrap_or_else(|| panic!("{key} assente"))
        };
        for (part, card) in [
            (
                "first dorsal interosseous of hand",
                "dorsal interossei muscles of hand",
            ),
            ("fourth lumbrical of hand", "lumbrical muscles of hand"),
            ("third plantar interosseous", "plantar interossei"),
            ("vertical part of longus colli", "longus colli"),
        ] {
            let s = one(part);
            assert!(s.mesh.is_some(), "{part}");
            assert_eq!(c.muscle_card_for(s.id).map(|m| m.key.as_str()), Some(card));
            assert!(!c.movements_for_structure(s.id).is_empty(), "{part}");
            assert!(s.desc_it.is_some(), "{part}");
        }
        let joints = |key: &str| -> Vec<String> {
            c.joints_stabilised_by(one(key).id)
                .iter()
                .map(|j| j.id.clone())
                .collect()
        };
        assert_eq!(
            joints("articular capsule of metacarpophalangeal joint of index finger"),
            vec!["finger_mcp"]
        );
        assert_eq!(
            joints("articular capsule of metacarpophalangeal joint of thumb"),
            vec!["thumb_mcp_ip"]
        );
        assert_eq!(
            joints("calcaneofibular ligament"),
            vec!["ankle", "subtalar"]
        );
        assert!(joints("anterior cruciate ligament").contains(&"knee".to_string()));
        // Original hand models: named in Italian, grouped, linked to a joint.
        for (key, name, group, joint) in [
            (
                "a2 pulley of index finger",
                "Puleggia A2 dell'indice",
                "annular part of fibrous sheath",
                "finger_ip",
            ),
            (
                "extensor expansion of ring finger",
                "Espansione degli estensori dell'anulare",
                "extensor expansion of hand",
                "finger_mcp",
            ),
        ] {
            let s = one(key);
            assert_eq!(s.name_it, name);
            let parent = c.structure(s.parent.expect("gruppo")).expect("gruppo");
            assert_eq!(parent.key, group);
            assert!(joints(key).iter().any(|j| j == joint), "{key}");
        }
        for j in &c.joints {
            for k in &j.ligaments {
                assert!(!c.structures_by_key(k).is_empty(), "{}: {k}", j.id);
            }
        }
        for (q, want) in [("cervello", "Encefalo"), ("reni", "Rene")] {
            assert!(
                idx.search(q, 5).iter().any(|h| h.label == want),
                "{q}: {:?}",
                idx.search(q, 5)
            );
        }
    }

    #[test]
    fn real_pack_invariants() {
        let Some((c, idx)) = real_index() else { return };
        // The known defect: biceps brachii before biceps femoris.
        let hits = idx.search("bicip", 20);
        let pos = |name: &str| hits.iter().position(|h| h.label == name).unwrap();
        assert!(pos("Bicipite brachiale") < pos("Bicipite femorale"));
        // Group before its heads and parts.
        let hits = idx.search("tricipite brachiale", 20);
        assert_eq!(hits[0].label, "Tricipite brachiale");
        assert_eq!(hits[0].kind, MatchKind::Exact);
        // Both word orders find the same structure in the top 3.
        for q in ["grande pettorale", "pettorale grande"] {
            assert!(
                idx.search(q, 3)
                    .iter()
                    .any(|h| h.label == "Grande pettorale"),
                "{q}"
            );
        }
        // Italian name beats the Latin/English name of the same class.
        let hits = idx.search("biceps", 10);
        assert!(hits
            .iter()
            .all(|h| h.kind != MatchKind::Exact || h.field != MatchField::NameIt));
        // Left/right pairs collapse to one hit; targets are unique.
        let hits = idx.search("muscolo", 600);
        let mut seen = HashSet::new();
        assert!(hits.iter().all(|h| seen.insert(h.target)));
        let mut keys = HashSet::new();
        for h in &hits {
            if let SearchTarget::Structure(id) = h.target {
                let s = c.structures.iter().find(|s| s.id == id).unwrap();
                assert!(
                    keys.insert(s.key.to_ascii_lowercase()),
                    "coppia non collassata: {}",
                    s.key
                );
            }
        }
        // Deterministic and sorted by score.
        for q in ["bicip", "a", "nervo", "femor"] {
            let a = idx.search(q, 100);
            assert_eq!(a, idx.search(q, 100), "{q}");
            assert!(a.windows(2).all(|w| w[0].score >= w[1].score), "{q}");
        }
        // No typo tolerance below five letters.
        assert!(
            idx.search("bicp", 5).is_empty() || idx.search("bicp", 5)[0].kind != MatchKind::Fuzzy
        );
    }

    #[test]
    fn real_pack_latency() {
        let Some((_, idx)) = real_index() else { return };
        for q in ["b", "bicipitefem"] {
            let n = 50;
            let start = std::time::Instant::now();
            for _ in 0..n {
                std::hint::black_box(idx.search(q, 600));
            }
            let per = start.elapsed() / n;
            eprintln!("latenza {q:?}: {per:?} per ricerca");
            assert!(per.as_millis() < 100, "{q}: {per:?}");
        }
    }

    #[test]
    fn edit_distance_one() {
        let w = |a: &str, b: &str| within_one_edit(a.as_bytes(), b.as_bytes());
        assert!(w("bicipite", "bicipite"));
        assert!(w("bicipte", "bicipite")); // deletion
        assert!(w("biciipite", "bicipite")); // insertion
        assert!(w("bicepite", "bicipite")); // substitution
        assert!(w("bicipiet", "bicipite")); // adjacent swap
        assert!(!w("bicpte", "bicipite"));
        assert!(!w("abcd", "badc"));
        assert!(!w("abc", "abcde"));
    }

    #[test]
    fn fuzzy_needs_five_letters_and_one_typo() {
        let c = sample();
        let idx = SearchIndex::build(&c);
        let h = idx.search("bicipte", 5);
        assert!(!h.is_empty());
        assert!(h.iter().all(|x| x.kind == MatchKind::Fuzzy));
        assert!(idx.search("bicp", 5).is_empty());
        assert!(idx.search("bicpte", 5).is_empty()); // two edits away
    }

    #[test]
    fn prior_orders_equal_matches() {
        // Group with parts, carded and moving structures outrank obscure ones.
        assert!(
            structure_prior(true, false, false, false, 0)
                > structure_prior(false, true, true, true, 30)
        );
        assert!(
            structure_prior(false, true, false, false, 0)
                > structure_prior(false, false, true, true, 0)
        );
        assert!(
            structure_prior(false, false, false, false, 5)
                > structure_prior(false, false, false, false, 1)
        );
        assert!(structure_prior(true, true, true, true, 99) <= PRIOR_MAX);
    }
}

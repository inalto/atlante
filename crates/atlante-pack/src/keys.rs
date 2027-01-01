//! Join keys and grouping rules.
//!
//! Every key stored in the pack (structure keys, muscle-card keys,
//! antagonist lists, kinesiology bones and muscles) goes through the single
//! normalisation [`atlante_core::normalize_key`] (lower case, trimmed,
//! collapsed spaces, outer parentheses removed, final `muscle`/`muscles`
//! dropped) so that `"biceps brachii muscle"` (curated) and
//! `"Biceps brachii muscle"` (`attach_of`) meet.
//!
//! Grouping: many muscles exist only as parts in the model (`"Long head of
//! biceps brachii"`), many bones only as members of a set the kinesiology
//! refers to (`"ribs"`, `"cervical vertebrae"`). [`parent_key`] gives the key
//! of the mesh-less group structure a part belongs to; the builder creates
//! one group per side and chains groups through [`group_parent_key`].

pub use atlante_core::normalize_key;
use atlante_core::{Side, System};
use std::collections::HashSet;

/// Words that, followed by `of`, make "<qualifier> <word> of <whole>" a part.
const PART_WORDS: &[&str] = &[
    "head", "heads", "part", "parts", "belly", "portion", "portions",
];

/// Composite muscles that are not expressed by name patterns: child key ->
/// parent key (all normalised).
pub const COMPOSITE: &[(&str, &str)] = &[
    ("rectus femoris", "quadriceps femoris"),
    ("vastus lateralis", "quadriceps femoris"),
    ("vastus intermedius", "quadriceps femoris"),
    ("vastus medialis", "quadriceps femoris"),
    ("gastrocnemius", "triceps surae"),
    ("soleus", "triceps surae"),
    ("iliacus", "iliopsoas"),
    ("psoas major", "iliopsoas"),
    ("pubococcygeus", "levator ani"),
    ("iliococcygeus", "levator ani"),
    ("pubo-analis", "levator ani"),
    ("pubovaginalis", "levator ani"),
    ("puboperinealis", "levator ani"),
    ("puboprostaticus", "levator ani"),
    ("multifidus colli", "multifidus"),
    ("multifidus thoracis", "multifidus"),
    ("multifidus lumborum", "multifidus"),
    ("interspinales colli", "interspinales"),
    ("interspinales thoracis", "interspinales"),
    ("interspinales lumborum", "interspinales"),
    ("lateral intertransversarii lumborum", "intertransversarii"),
    ("levatores breves costarum", "levatores costarum"),
    ("levatores longi costarum", "levatores costarum"),
    ("adductor minimus", "adductor magnus"),
    ("iliocostalis lumborum", "erector spinae"),
    ("iliocostalis thoracis", "erector spinae"),
    ("iliocostalis colli", "erector spinae"),
    ("longissimus thoracis", "erector spinae"),
    ("longissimus colli", "erector spinae"),
    ("longissimus capitis", "erector spinae"),
    ("spinalis thoracis", "erector spinae"),
    ("spinalis colli", "erector spinae"),
    ("spinalis capitis", "erector spinae"),
    // bones
    ("body of sternum", "sternum"),
    ("manubrium of sternum", "sternum"),
    ("xiphoid process", "sternum"),
    ("atlas (c1)", "cervical vertebrae"),
    ("axis (c2)", "cervical vertebrae"),
    // heart
    ("conducting system of heart", "heart"),
    ("fibrous skeleton of heart", "heart"),
    ("pericardium", "heart"),
];

/// One group over the parts of every side: whole-body coverings plus
/// unpaired organs whose parts are exported on both the left and the right
/// side (clitoral crura/corpora, labia, paired laryngeal cartilages).
pub const ONE_GROUP: &[&str] = &[
    "skin",
    "subcutaneous tissue",
    "red bone marrow",
    "yellow bone marrow",
    "clitoris",
    "vulva",
    "larynx",
];

/// Groups that belong to no body region (coverings of the whole body).
/// Unpaired organs in [`ONE_GROUP`] do keep the region of their parts.
pub const REGIONLESS_WHOLE_BODY: &[&str] = &[
    "skin",
    "subcutaneous tissue",
    "red bone marrow",
    "yellow bone marrow",
];

/// Side of a mesh-less group collecting `key`: whole-body / unpaired groups
/// gather left and right parts under one side-less entry.
pub fn group_side(key: &str, child_side: Side) -> Side {
    if ONE_GROUP.contains(&key) {
        Side::None
    } else {
        child_side
    }
}

/// Spelling variants in Z-Anatomy object names that denote one structure
/// (normalised key -> canonical normalised key). Without this the left and
/// right copies end up on two keys and never pair. The canonical spelling
/// is the one `TA2.csv` uses, or a clean TA synonym when the object name
/// carries a raw editor marker.
pub const KEY_ALIAS: &[(&str, &str)] = &[
    (
        "middle cerebral artery (m3 segment)",
        "middle cerebral artery (m3-segment)",
    ),
    (
        "insular branches of middle cerebral artery (m2-segment)",
        "insular branches of middle cerebral artery (m2)",
    ),
    (
        "inferior vein of left ventricle (//posterior '')",
        "posterior vein of left ventricle",
    ),
];

/// Canonical key of a normalised key (see [`KEY_ALIAS`]).
pub fn canonical_key(key: &str) -> String {
    KEY_ALIAS
        .iter()
        .find(|(from, _)| *from == key)
        .map_or_else(|| key.to_string(), |(_, to)| (*to).to_string())
}

/// `"long head of biceps brachii"` -> `"biceps brachii"`. Input must be a
/// normalised key.
pub fn part_of_pattern(key: &str) -> Option<String> {
    let words: Vec<&str> = key.split(' ').collect();
    for i in 1..words.len().saturating_sub(2) {
        if PART_WORDS.contains(&words[i]) && words[i + 1] == "of" {
            let whole = normalize_key(&words[i + 2..].join(" "));
            if !whole.is_empty() {
                return Some(whole);
            }
        }
    }
    None
}

const ORDINALS: &[&str] = &[
    "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth",
    "eleventh", "twelfth",
];

/// Set-of-bones rules (`"third rib"` -> `"ribs"`, `"vertebra t7"` ->
/// `"thoracic vertebrae"`, `"distal phalanx of third finger of hand"` ->
/// `"distal phalanx of hand"`, ...).
pub fn bone_set(key: &str) -> Option<String> {
    let w: Vec<&str> = key.split(' ').collect();
    match w.as_slice() {
        [o, "rib"] if ORDINALS.contains(o) => Some("ribs".into()),
        ["costal", "cartilage", "of", o, "rib"] if ORDINALS.contains(o) => {
            Some("costal cartilages".into())
        }
        [o, "metacarpal", "bone"] if ORDINALS.contains(o) => Some("metacarpal bones".into()),
        [o, "metatarsal", "bone"] if ORDINALS.contains(o) => Some("metatarsal bones".into()),
        [p @ ("distal" | "middle" | "proximal"), "phalanx", "of", o, "finger", "of", limb @ ("hand" | "foot")]
            if ORDINALS.contains(o) =>
        {
            Some(format!("{p} phalanx of {limb}"))
        }
        ["vertebra", v] => {
            let (c, n) = v.split_at(1);
            if n.is_empty() || !n.chars().all(|ch| ch.is_ascii_digit()) {
                return None;
            }
            match c {
                "c" => Some("cervical vertebrae".into()),
                "t" => Some("thoracic vertebrae".into()),
                "l" => Some("lumbar vertebrae".into()),
                _ => None,
            }
        }
        _ => None,
    }
}

/// Parent group key of a mesh structure, or `None`.
///
/// Muscles: name pattern ("… head/part/belly of X"), then the composite
/// table, then the deepest collection-path element that names a known
/// muscle (e.g. the "Deltoid muscle" collection). Bones: [`bone_set`], the
/// composite table, then known collection names ("Sternum", "Ribs").
/// `known` holds normalised keys referenced by curated data / attachments.
pub fn parent_key(
    key: &str,
    system: System,
    collections: &[String],
    known: &HashSet<String>,
) -> Option<String> {
    // Parts split out of one Z-Anatomy object (any system).
    if let Some(p) = crate::split::parent_of(key) {
        return Some(p);
    }
    let from_rules = match system {
        System::Muscoli => part_of_pattern(key).or_else(|| composite_parent(key)),
        System::Ossa => bone_set(key).or_else(|| composite_parent(key)),
        _ => None,
    };
    if from_rules.is_some() {
        return from_rules;
    }
    if !matches!(system, System::Muscoli | System::Ossa) {
        return None;
    }
    collections
        .iter()
        .skip(2) // "<n>: System" / "System" roots
        .rev()
        .map(|c| normalize_key(c))
        .find(|c| c != key && known.contains(c))
}

pub fn composite_parent(key: &str) -> Option<String> {
    COMPOSITE
        .iter()
        .find(|(c, _)| *c == key)
        .map(|(_, p)| (*p).to_string())
}

/// Parent of a group (groups only chain through the composite table).
pub fn group_parent_key(key: &str) -> Option<String> {
    composite_parent(key)
}

/// Contractile muscle (as opposed to fascia, bursa, tendon sheath, ...):
/// only these occlude in the layer computation.
pub fn is_contractile(key: &str) -> bool {
    const NON: &[&str] = &[
        "fascia",
        "bursa",
        "bursae",
        "sheath",
        "sheaths",
        "retinaculum",
        "aponeurosis",
        "septum",
        "ligament",
        "tract",
        "tendon",
        "linea alba",
        "arch",
        "ring",
        "trochlea",
        "tarsus",
    ];
    !NON.iter()
        .any(|n| key.split(' ').any(|w| w == *n) || (n.contains(' ') && key.contains(n)))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn known() -> HashSet<String> {
        [
            "deltoid",
            "pectoralis major",
            "erector spinae",
            "ribs",
            "sternum",
            "rotatores",
        ]
        .iter()
        .map(|s| s.to_string())
        .collect()
    }

    #[test]
    fn normalisation_joins_sources() {
        assert_eq!(normalize_key("biceps brachii muscle"), "biceps brachii");
        assert_eq!(normalize_key("Biceps brachii muscle"), "biceps brachii");
        assert_eq!(normalize_key("Gluteus maximus muscle"), "gluteus maximus");
        assert_eq!(normalize_key("multifidus muscles"), "multifidus");
        assert_eq!(normalize_key("Femur"), "femur");
        assert_eq!(normalize_key("(Adductor minimus)"), "adductor minimus");
    }

    #[test]
    fn part_patterns() {
        let k = |s: &str| part_of_pattern(&normalize_key(s));
        assert_eq!(
            k("Long head of biceps brachii").as_deref(),
            Some("biceps brachii")
        );
        assert_eq!(
            k("Acromial part of deltoid muscle").as_deref(),
            Some("deltoid")
        );
        assert_eq!(
            k("Anterior belly of digastric muscle").as_deref(),
            Some("digastric")
        );
        assert_eq!(
            k("(Abdominal part of pectoralis major muscle)").as_deref(),
            Some("pectoralis major")
        );
        assert_eq!(
            k("Humero-ulnar head of flexor digitorum superficialis").as_deref(),
            Some("flexor digitorum superficialis")
        );
        assert_eq!(
            k("Dorsal parts of lateral intertransversarii lumborum muscles").as_deref(),
            Some("lateral intertransversarii lumborum")
        );
        assert_eq!(k("Biceps brachii muscle"), None);
        assert_eq!(k("Head of femur"), None); // needs a qualifier before "head"
    }

    #[test]
    fn bone_sets() {
        assert_eq!(bone_set("third rib").as_deref(), Some("ribs"));
        assert_eq!(
            bone_set("vertebra t10").as_deref(),
            Some("thoracic vertebrae")
        );
        assert_eq!(
            bone_set("vertebra c3").as_deref(),
            Some("cervical vertebrae")
        );
        assert_eq!(bone_set("vertebra l5").as_deref(), Some("lumbar vertebrae"));
        assert_eq!(
            bone_set("distal phalanx of third finger of hand").as_deref(),
            Some("distal phalanx of hand")
        );
        assert_eq!(
            bone_set("first metatarsal bone").as_deref(),
            Some("metatarsal bones")
        );
        assert_eq!(
            bone_set("costal cartilage of first rib").as_deref(),
            Some("costal cartilages")
        );
        assert_eq!(bone_set("femur"), None);
        assert_eq!(bone_set("vertebra x"), None);
    }

    #[test]
    fn parent_keys_from_rules_and_collections() {
        let kn = known();
        let coll = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let c = coll(&[
            "4: Muscular system",
            "Muscular system",
            "Muscles of upper limb",
            "Deltoid muscle",
        ]);
        assert_eq!(
            parent_key("acromial part of deltoid", System::Muscoli, &c, &kn).as_deref(),
            Some("deltoid")
        );
        let c = coll(&[
            "4: Muscular system",
            "Muscular system",
            "Dorsal part of muscular system",
            "Erector spinae",
        ]);
        assert_eq!(
            parent_key("iliocostalis colli", System::Muscoli, &c, &kn).as_deref(),
            Some("erector spinae")
        );
        let c = coll(&["4: Muscular system", "Muscular system", "Rotatores"]);
        assert_eq!(parent_key("rotatores", System::Muscoli, &c, &kn), None);
        assert_eq!(
            parent_key("vastus medialis", System::Muscoli, &[], &kn).as_deref(),
            Some("quadriceps femoris")
        );
        assert_eq!(
            parent_key("lateral head of gastrocnemius", System::Muscoli, &[], &kn).as_deref(),
            Some("gastrocnemius")
        );
        assert_eq!(
            group_parent_key("gastrocnemius").as_deref(),
            Some("triceps surae")
        );
        let c = coll(&[
            "1: Skeletal system",
            "Skeletal system",
            "Thoracic skeleton",
            "Sternum",
        ]);
        assert_eq!(
            parent_key("body of sternum", System::Ossa, &c, &kn).as_deref(),
            Some("sternum")
        );
        // Other systems are never grouped by these rules.
        assert_eq!(
            parent_key("long head of biceps brachii", System::Nervi, &[], &kn),
            None
        );
    }

    #[test]
    fn spelling_variants_share_one_key() {
        let k = |s: &str| canonical_key(&normalize_key(s));
        assert_eq!(
            k("Middle cerebral artery (M3 segment)"),
            k("Middle cerebral artery (M3-segment)")
        );
        assert_eq!(
            k("Insular branches of middle cerebral artery (M2-segment)"),
            k("Insular branches of middle cerebral artery (M2)")
        );
        let v = k("Inferior vein of left ventricle (//Posterior '')");
        assert!(!v.contains('/') && !v.contains('\''), "{v}");
        assert_eq!(k("Biceps brachii"), "biceps brachii");
        for (from, to) in KEY_ALIAS {
            assert_eq!(normalize_key(from), *from);
            assert_eq!(canonical_key(to), *to, "aliases do not chain");
        }
    }

    #[test]
    fn contractile() {
        assert!(is_contractile("biceps brachii"));
        assert!(is_contractile("tensor fasciae latae"));
        assert!(!is_contractile("fascia lata"));
        assert!(!is_contractile("subdeltoid bursa"));
        assert!(!is_contractile("iliotibial tract"));
        assert!(!is_contractile("linea alba"));
        assert!(!is_contractile("tendinous arch of levator ani"));
    }

    #[test]
    fn unpaired_organ_groups_unify_sides_but_keep_regions() {
        assert_eq!(group_side("clitoris", Side::Left), Side::None);
        assert_eq!(group_side("vulva", Side::Right), Side::None);
        assert_eq!(group_side("larynx", Side::Left), Side::None);
        assert_eq!(group_side("labium minus", Side::Left), Side::Left);
        for k in ["clitoris", "vulva", "larynx"] {
            assert!(ONE_GROUP.contains(&k));
            assert!(!REGIONLESS_WHOLE_BODY.contains(&k));
        }
        assert_eq!(
            composite_parent("pubovaginalis").as_deref(),
            Some("levator ani")
        );
        assert_eq!(
            composite_parent("puboprostaticus").as_deref(),
            Some("levator ani")
        );
    }
}

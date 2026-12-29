//! System and body-region classification.
//!
//! **System** comes from the top-level collection of the raw export:
//! `1` Ossa, `3: Joints` Legamenti, `4` Muscoli (bursae, tendon and fibrous
//! sheaths, retinacula and ligaments -> Legamenti), `5` Arterie / Vene (by the
//! collection path, then the material name, then the object name; the heart
//! itself -> Organi), `6` Linfatico, `7` Nervi (CNS included; eye/ear parts
//! -> Organi), `8` Organi, `9` Regioni. `2: Muscular insertions` holds the
//! attachment patches, which are not structures.
//!
//! **Region** is one of a small fixed Italian set ([`REGIONS`]). The
//! exporter's `regions` tags are used when specific (limb > back > head >
//! neck > thorax > abdomen > pelvis); objects tagged only "Trunk" or not at
//! all are placed by their centroid against skeletal landmarks measured on
//! the model itself ([`Landmarks`]).

use crate::uv::Layout;
use atlante_core::Tissue;
use atlante_core::System;

pub const TESTA: &str = "Testa";
pub const COLLO: &str = "Collo";
pub const TORACE: &str = "Torace";
pub const ADDOME: &str = "Addome";
pub const DORSO: &str = "Dorso";
pub const PELVI: &str = "Pelvi";
pub const ARTO_SUP: &str = "Arto superiore";
pub const ARTO_INF: &str = "Arto inferiore";
pub const REGIONS: [&str; 8] = [
    TESTA, COLLO, TORACE, ADDOME, DORSO, PELVI, ARTO_SUP, ARTO_INF,
];

/// System of a raw object; `None` for attachment patches / unknown roots.
pub fn system_for(collections: &[String], material: Option<&str>, name: &str) -> Option<System> {
    let top = collections.first()?.as_str();
    let num = top.split(':').next().unwrap_or("").trim();
    let path_has = |needle: &str| {
        collections
            .iter()
            .any(|c| c.to_lowercase().contains(needle))
    };
    Some(match num {
        "1" => System::Ossa,
        "2" => return None,
        "3" => System::Legamenti,
        // Synovial bursae, tendon sheaths, retinacula and the few ligaments
        // filed under the muscular system are connective tissue: drawn and
        // filtered with the ligaments, not as (red) muscle.
        "4" if path_has("bursae") || path_has("tendon sheaths") || is_connective_name(name) => {
            System::Legamenti
        }
        "4" => System::Muscoli,
        "5" => {
            if collections.iter().any(|c| c == "Heart") {
                System::Organi
            } else if path_has("vein") {
                System::Vene
            } else if path_has("arter") || path_has("aorta") {
                System::Arterie
            } else {
                let m = material.unwrap_or("").to_lowercase();
                let n = name.to_lowercase();
                if m.contains("vein") || m.contains("venous") {
                    System::Vene
                } else if m.contains("arter") {
                    System::Arterie
                } else if n.contains("vein") || n.contains("venous") || n.contains("sinus") {
                    System::Vene
                } else {
                    System::Arterie
                }
            }
        }
        "6" => System::Linfatico,
        // Sense organs (eye, ear, lacrimal apparatus) are organs, not
        // nerves; in the export most eye parts sit directly under the
        // top-level collection, so the name decides too.
        "7" if collections[1..]
            .iter()
            .any(|c| c.eq_ignore_ascii_case("sense organs"))
            || is_sense_organ_part(name) =>
        {
            System::Organi
        }
        "7" => System::Nervi,
        "8" => System::Organi,
        "9" => System::Regioni,
        _ => return None,
    })
}

/// What the surface looks like. Z-Anatomy's material names say it better than
/// the system: fasciae and the linea alba are filed among the muscles.
pub fn tissue_for(o: &crate::raw::RawObject, system: Option<System>) -> Tissue {
    let Some(system) = system else {
        return Tissue::Bone; // attachment patches lie on bones
    };
    let mat = o
        .materials
        .first()
        .or(o.material.as_ref())
        .map(|m| m.to_lowercase())
        .unwrap_or_default();
    let has = |list: &[&str]| list.iter().any(|w| mat.starts_with(w));
    if has(&["teeth", "nail"]) {
        Tissue::Tooth
    } else if has(&["cartilage"]) {
        Tissue::Cartilage
    } else if has(&["tendon", "ligament", "fascia", "articular capsule", "peritoneum"]) {
        Tissue::Tendon
    } else if has(&["bursa", "mucosa", "intestine", "eye", "cornea", "iris", "gallbladder", "lcr"]) {
        Tissue::Mucosa
    } else if system == System::Nervi
        && has(&["brain", "cerebellum", "frontal", "temporal", "parietal", "occipital", "interlobar", "insula", "nucleus", "white matter"])
    {
        Tissue::Brain
    } else if system == System::Organi && has(&["trapezius", "orbicularis", "ingestion"]) {
        Tissue::Muscle // heart, muscles of the eye and pharynx
    } else {
        Tissue::for_system(system)
    }
}

/// How the fibres run.
pub fn fibre_layout(o: &crate::raw::RawObject, tissue: Tissue) -> Layout {
    let n = o.base.to_lowercase();
    if tissue == Tissue::Nerve {
        Layout::Tree
    } else if tissue == Tissue::Muscle && (n.contains("orbicularis") || n.contains("sphincter")) {
        Layout::Ring
    } else {
        Layout::Along
    }
}

/// Non-contractile bands that the export files among the muscles.
fn is_connective_name(name: &str) -> bool {
    let n = name.to_lowercase();
    [
        "bursa",
        "retinaculum",
        "ligament",
        "tendon sheath",
        "synovial sheath",
        "fibrous sheath",
    ]
    .iter()
    .any(|w| n.contains(w))
}

/// Parts of the eye and ear (by object name) that the export files directly
/// under "7: Nervous system & Sense organs".
fn is_sense_organ_part(name: &str) -> bool {
    let n = name.to_lowercase();
    let base = n.split('.').next().unwrap_or("");
    const WORDS: [&str; 12] = [
        "eyeball", "cornea", "iris", "lens", "retina", "sclera", "vitreous", "zonular", "ciliary",
        "choroid", "lacrimal", "tympanic",
    ];
    base.split(|c: char| !c.is_alphanumeric())
        .any(|w| WORDS.contains(&w))
        || base.contains("auditory tube")
}

/// Region from the exporter's `regions` tags, if they are specific enough.
pub fn region_from_tags(tags: &[String]) -> Option<&'static str> {
    let has = |s: &str| tags.iter().any(|t| t.eq_ignore_ascii_case(s));
    let any_suffix = |s: &str| tags.iter().any(|t| t.to_lowercase().ends_with(s));
    if any_suffix("upper limb") || any_suffix(" hand") {
        Some(ARTO_SUP)
    } else if any_suffix("lower limb") || any_suffix(" foot") {
        Some(ARTO_INF)
    } else if has("Back") {
        Some(DORSO)
    } else if has("Head") {
        Some(TESTA)
    } else if has("Neck") {
        Some(COLLO)
    } else if has("Thorax") {
        Some(TORACE)
    } else if has("Abdomen") {
        Some(ADDOME)
    } else if has("Pelvis") {
        Some(PELVI)
    } else {
        None
    }
}

/// Body landmarks in app coordinates (metres, +Y up, +Z anterior).
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Landmarks {
    /// Above this: head (centre of the atlas).
    pub head_neck_y: f32,
    /// Above this (and below head): neck (top of the manubrium).
    pub neck_thorax_y: f32,
    /// Below this: abdomen (xiphoid process).
    pub thorax_abdomen_y: f32,
    /// Below this: pelvis (iliac crest = top of the hip bone).
    pub abdomen_pelvis_y: f32,
    /// Below this: lower limb (bottom of the hip bone).
    pub pelvis_limb_y: f32,
    /// Lateral half-width of the trunk (ribs); beyond it: upper limb.
    pub trunk_half_width: f32,
    /// Anterior-posterior position of the vertebral bodies; behind it: back.
    pub spine_z: f32,
}

impl Landmarks {
    /// Reasonable proportions for a 1.75 m body standing on y = 0, used
    /// when a landmark bone is missing.
    pub fn default_for_height(top_y: f32) -> Landmarks {
        let h = top_y.max(0.5);
        Landmarks {
            head_neck_y: 0.87 * h,
            neck_thorax_y: 0.82 * h,
            thorax_abdomen_y: 0.70 * h,
            abdomen_pelvis_y: 0.60 * h,
            pelvis_limb_y: 0.47 * h,
            trunk_half_width: 0.085 * h,
            spine_z: -0.03 * h,
        }
    }

    /// Region of a point (structure centroid).
    pub fn region_of(&self, c: [f32; 3]) -> &'static str {
        let [x, y, z] = c;
        if y >= self.head_neck_y {
            TESTA
        } else if y < self.pelvis_limb_y {
            ARTO_INF
        } else if x.abs() > self.trunk_half_width && y > self.abdomen_pelvis_y {
            ARTO_SUP
        } else if y >= self.neck_thorax_y {
            COLLO
        } else if z < self.spine_z - 0.015 {
            DORSO
        } else if y >= self.thorax_abdomen_y {
            TORACE
        } else if y >= self.abdomen_pelvis_y {
            ADDOME
        } else {
            PELVI
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn c(v: &[&str]) -> Vec<String> {
        v.iter().map(|s| s.to_string()).collect()
    }

    #[test]
    fn systems() {
        assert_eq!(
            system_for(&c(&["1: Skeletal system"]), None, "Femur"),
            Some(System::Ossa)
        );
        assert_eq!(system_for(&c(&["2: Muscular insertions"]), None, "x"), None);
        assert_eq!(
            system_for(&c(&["3: Joints", "Arthrology"]), None, "x"),
            Some(System::Legamenti)
        );
        assert_eq!(
            system_for(&c(&["4: Muscular system"]), None, "x"),
            Some(System::Muscoli)
        );
        let m4 = |p: &str, n: &str| {
            system_for(&c(&["4: Muscular system", "Muscular system", p]), None, n)
        };
        assert_eq!(m4("Bursae", "Anserine bursa"), Some(System::Legamenti));
        assert_eq!(
            m4("Tendon sheaths", "Tendon sheath of tibialis anterior"),
            Some(System::Legamenti)
        );
        assert_eq!(
            m4(
                "Muscular system of upper limb",
                "Flexor retinaculum of wrist"
            ),
            Some(System::Legamenti)
        );
        assert_eq!(
            m4("Abdominal part of muscular system", "Inguinal ligament"),
            Some(System::Legamenti)
        );
        assert_eq!(
            m4("Muscular system of upper limb", "Biceps brachii muscle"),
            Some(System::Muscoli)
        );
        assert_eq!(m4("Fascia", "Brachial fascia"), Some(System::Muscoli));
        assert_eq!(
            m4("Muscles of hand", "Fibrous sheath of digit of hand"),
            Some(System::Legamenti)
        );
        assert_eq!(
            m4(
                "Muscles of hand",
                "Cruciform part of fibrous sheath of digit of hand"
            ),
            Some(System::Legamenti)
        );
        let cv = |p: &[&str], m: Option<&str>, n: &str| {
            let mut v = vec!["5: Cardiovascular system", "Cardiovascular system"];
            v.extend_from_slice(p);
            system_for(&c(&v), m, n)
        };
        assert_eq!(
            cv(&["Heart"], Some("Trapezius"), "Left ventricle"),
            Some(System::Organi)
        );
        assert_eq!(cv(&["Systemic veins"], None, "x"), Some(System::Vene));
        assert_eq!(
            cv(&["Pulmonary vessels", "Pulmonary arteries"], None, "x"),
            Some(System::Arterie)
        );
        assert_eq!(
            cv(&["Systemic arteries", "Aorta"], None, "x"),
            Some(System::Arterie)
        );
        assert_eq!(
            cv(&["Cardiac vessels", "Cardiac veins"], None, "x"),
            Some(System::Vene)
        );
        assert_eq!(cv(&[], Some("Vein"), "x"), Some(System::Vene));
        assert_eq!(cv(&[], Some("Artery"), "x"), Some(System::Arterie));
        assert_eq!(cv(&[], None, "Great saphenous vein"), Some(System::Vene));
        assert_eq!(
            system_for(&c(&["6: Lymphoid organs"]), None, "x"),
            Some(System::Linfatico)
        );
        assert_eq!(
            system_for(
                &c(&[
                    "7: Nervous system & Sense organs",
                    "Nervous system",
                    "Sense organs"
                ]),
                None,
                "Iris"
            ),
            Some(System::Organi)
        );
        let n7 = |n: &str| system_for(&c(&["7: Nervous system & Sense organs"]), None, n);
        assert_eq!(n7("Sclera.l"), Some(System::Organi));
        assert_eq!(n7("Lens.r"), Some(System::Organi));
        assert_eq!(n7("Anterior chamber of eyeball.l"), Some(System::Organi));
        assert_eq!(n7("Auditory tube.r"), Some(System::Organi));
        assert_eq!(n7("Medulla oblongata.r"), Some(System::Nervi));
        assert_eq!(n7("Spinal ganglion.l"), Some(System::Nervi));
        assert_eq!(
            system_for(
                &c(&[
                    "7: Nervous system & Sense organs",
                    "Nervous system",
                    "Peripheral nervous system"
                ]),
                None,
                "Ulnar nerve.l"
            ),
            Some(System::Nervi)
        );
        assert_eq!(
            system_for(&c(&["8: Visceral systems"]), None, "x"),
            Some(System::Organi)
        );
        assert_eq!(
            system_for(&c(&["9: Regions of human body"]), None, "x"),
            Some(System::Regioni)
        );
        assert_eq!(system_for(&c(&["Bonus collection"]), None, "x"), None);
        assert_eq!(system_for(&[], None, "x"), None);
    }

    #[test]
    fn regions_from_tags() {
        assert_eq!(region_from_tags(&c(&["Head"])), Some(TESTA));
        assert_eq!(region_from_tags(&c(&["Neck", "Trunk"])), Some(COLLO));
        assert_eq!(
            region_from_tags(&c(&["Back", "Neck", "Trunk"])),
            Some(DORSO)
        );
        assert_eq!(
            region_from_tags(&c(&["Right foot", "Right lower limb"])),
            Some(ARTO_INF)
        );
        assert_eq!(
            region_from_tags(&c(&["Left upper limb", "Trunk"])),
            Some(ARTO_SUP)
        );
        assert_eq!(region_from_tags(&c(&["Thorax", "Trunk"])), Some(TORACE));
        assert_eq!(region_from_tags(&c(&["Abdomen", "Trunk"])), Some(ADDOME));
        assert_eq!(region_from_tags(&c(&["Pelvis", "Trunk"])), Some(PELVI));
        assert_eq!(region_from_tags(&c(&["Trunk"])), None);
        assert_eq!(region_from_tags(&c(&["Regions of trunk", "Trunk"])), None);
        assert_eq!(region_from_tags(&[]), None);
    }

    #[test]
    fn regions_from_landmarks() {
        let l = Landmarks::default_for_height(1.75);
        assert_eq!(l.region_of([0.0, 1.65, 0.0]), TESTA);
        assert_eq!(l.region_of([0.0, 1.47, 0.0]), COLLO);
        assert_eq!(l.region_of([0.0, 1.3, 0.05]), TORACE);
        assert_eq!(l.region_of([0.0, 1.3, -0.12]), DORSO);
        assert_eq!(l.region_of([0.0, 1.1, 0.05]), ADDOME);
        assert_eq!(l.region_of([0.0, 0.95, 0.05]), PELVI);
        assert_eq!(l.region_of([0.1, 0.4, 0.0]), ARTO_INF);
        assert_eq!(l.region_of([0.3, 1.1, 0.0]), ARTO_SUP);
        assert!(REGIONS.contains(&l.region_of([0.0, 0.0, 0.0])));
    }
}

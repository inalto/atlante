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
use atlante_core::System;
use atlante_core::Tissue;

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

/// What the surface looks like: the explicit choice of a correction or of an
/// original model, else the name of the organ, else Z-Anatomy's material
/// name, which says it better than the system (fasciae and the linea alba are
/// filed among the muscles), else the system.
pub fn tissue_for(o: &crate::raw::RawObject, system: Option<System>) -> Tissue {
    if let Some(t) = o.set.tissue {
        return female_tissue(o, t);
    }
    let Some(system) = system else {
        return Tissue::Bone; // attachment patches lie on bones
    };
    // A muscle with a large tendon lists it first; the belly comes after, and
    // `tissue.raw` says where the tendon is.
    let belly = (system == System::Muscoli)
        .then(|| {
            o.materials
                .iter()
                .find(|m| !m.eq_ignore_ascii_case("tendon"))
        })
        .flatten();
    let mat = belly
        .or(o.materials.first())
        .or(o.material.as_ref())
        .map(|m| m.to_lowercase())
        .unwrap_or_default();
    let has = |list: &[&str]| list.iter().any(|w| mat.starts_with(w));
    let name = o.base.to_lowercase();
    if let Some(t) = tissue_by_name(&name, &mat, system) {
        return t;
    }
    if has(&["teeth", "nail"]) {
        Tissue::Tooth
    } else if has(&["cartilage"]) {
        Tissue::Cartilage
    } else if has(&["fat"]) {
        Tissue::Fat
    } else if has(&[
        "tendon",
        "ligament",
        "fascia",
        "articular capsule",
        "peritoneum",
    ]) {
        Tissue::Tendon
    } else if has(&["intestine"]) {
        Tissue::Serosa
    } else if has(&[
        "bursa",
        "mucosa",
        "eye",
        "cornea",
        "iris",
        "gallbladder",
        "lcr",
        "ductus",
    ]) {
        Tissue::Mucosa
    } else if system == System::Nervi
        && has(&[
            "frontal",
            "temporal",
            "parietal",
            "occipital",
            "interlobar",
            "insula",
            "brain",
            "cerebellum",
        ])
    {
        Tissue::Brain
    } else if system == System::Nervi && has(&["nucleus", "white matter"]) {
        Tissue::WhiteMatter
    } else if system == System::Organi && has(&["trapezius"]) {
        Tissue::Myocardium
    } else if system == System::Organi && has(&["orbicularis", "ingestion"]) {
        Tissue::Muscle // muscles of the eye and pharynx
    } else {
        match system {
            System::Organi if has(&["gland"]) => Tissue::Gland,
            System::Organi if has(&["lung"]) => Tissue::Lung,
            _ => Tissue::for_system(system),
        }
    }
}

/// Tissues of the female body that the exports only know as mucosa or skin.
fn female_tissue(o: &crate::raw::RawObject, t: Tissue) -> Tissue {
    if o.set.body != Some(atlante_core::Body::Female) {
        return t;
    }
    match (t, o.base.to_lowercase().as_str()) {
        (
            Tissue::Mucosa,
            "anterior wall of vagina" | "posterior wall of vagina" | "vaginal fornix",
        ) => Tissue::Vagina,
        // As in the male body.
        (Tissue::Mucosa, "parietal peritoneum") => Tissue::Serosa,
        (
            Tissue::Skin,
            "mons pubis"
            | "labium majus"
            | "anterior commissure of labia majora"
            | "posterior commissure of labia majora"
            | "urogenital region"
            | "anal region",
        ) => Tissue::GenitalSkin,
        _ => t,
    }
}

/// Organs whose name says more than their material. Vessels, nerves, nodes
/// and ligaments that carry the name of an organ are left alone.
fn tissue_by_name(n: &str, mat: &str, system: System) -> Option<Tissue> {
    let any = |list: &[&str]| list.iter().any(|w| n.contains(w));
    match system {
        System::Organi => {
            if any(&["duct", "canalicul", "lacrimal sac", "ureter", "urethra"]) {
                return Some(Tissue::Mucosa);
            }
            if any(&["trachea", "bronch"]) {
                return Some(Tissue::Cartilage);
            }
            if any(&["taenia", "zonular"]) {
                return Some(Tissue::Tendon);
            }
            if any(&["leaflet", "cusp", "chordae"]) {
                return None;
            }
            if any(&[
                "omentum",
                "omental",
                "mesocolon",
                "meso-appendix",
                "mesentery",
                "epiploic",
                "perirenal fat",
                "adipose",
            ]) {
                return Some(Tissue::Fat);
            }
            if any(&["choroid plexus"]) {
                return Some(Tissue::Gland);
            }
            // Smooth organs; "suprarenal" is wrinkled and not a kidney.
            if any(&["suprarenal", "adrenal", "prostate", "epididymis"]) {
                return Some(Tissue::Organ);
            }
            if any(&[
                "segment of liver",
                "lobe of liver",
                "kidney",
                "thyroid gland",
                "testis",
                "ovary",
                "hypophys",
                "pituitary",
                "pineal",
                "pleura",
                "spleen",
            ]) || n == "liver"
                || n.contains("thyroid") && n.contains("lobe")
            {
                return Some(Tissue::Capsule);
            }
            if any(&[
                "pancreas",
                "parotid",
                "submandibular gland",
                "sublingual gland",
                "lacrimal gland",
                "seminal",
                "thymus",
            ]) {
                return Some(Tissue::Gland);
            }
            if any(&["mucosa"]) {
                return Some(Tissue::Mucosa);
            }
            if any(&[
                "stomach",
                "duodenum",
                "jejunum",
                "ileum",
                "colon",
                "caecum",
                "appendix",
                "rectum",
                "intestine",
                "bladder",
                "esophag",
                "uterus",
            ]) {
                return Some(Tissue::Serosa);
            }
            if any(&["lobe of left lung", "lobe of right lung"])
                || matches!(n, "lung" | "left lung" | "right lung")
            {
                return Some(Tissue::Lung);
            }
            if any(&["tonsil"]) {
                return Some(Tissue::Mucosa);
            }
            if n == "tongue" || any(&["dorsum of tongue", "body of tongue", "root of tongue"]) {
                return Some(Tissue::Tongue);
            }
            let heart = [
                "left ventricle",
                "right ventricle",
                "left atrium",
                "right atrium",
                "left auricle",
                "right auricle",
                "interventricular septum",
                "myocardium",
            ];
            (any(&heart) && !mat.starts_with("cartilage") && !mat.starts_with("ligament"))
                .then_some(Tissue::Myocardium)
        }
        System::Linfatico => {
            if any(&["node"]) {
                Some(Tissue::Organ)
            } else if any(&["spleen"]) {
                Some(Tissue::Capsule)
            } else if any(&["thymus"]) {
                Some(Tissue::Gland)
            } else if any(&["tonsil"]) {
                Some(Tissue::Mucosa)
            } else {
                None
            }
        }
        System::Nervi => {
            if any(&["falx", "tentorium", "dura", "diaphragma sellae"]) {
                return Some(Tissue::Tendon);
            }
            if any(&["choroid plexus"]) {
                return Some(Tissue::Gland);
            }
            if mat.starts_with("nerve") || mat.starts_with("lcr") {
                return None;
            }
            if n.contains("root of") && n.contains("nerve") {
                return Some(Tissue::Nerve);
            }
            any(&[
                "callosum",
                "commissure",
                "fornix",
                "tract",
                "fascicul",
                "internal capsule",
                "corona radiata",
                "septum pellucidum",
                "stria ",
                "nucle",
                "horn",
                "intermediate substance",
                "putamen",
                "pallid",
                "thalam",
                "colliculus",
                "geniculate",
                "mamillary",
                "habenula",
                "hippocampus",
                "amygdal",
                "olive",
                "pyramid of medulla",
                "medulla oblongata",
                "pons",
                "midbrain",
                "interpeduncular",
                "peduncle",
            ])
            .then_some(Tissue::WhiteMatter)
        }
        System::Ossa => any(&["marrow", "spongy", "trabecular"]).then_some(Tissue::Marrow),
        System::Legamenti => any(&["fat pad", "adipose"]).then_some(Tissue::Fat),
        System::Regioni => any(&["hair", "eyelash", "perionyx"]).then_some(Tissue::Skin),
        _ => None,
    }
}

/// How the fibres run.
pub fn fibre_layout(o: &crate::raw::RawObject, tissue: Tissue) -> Layout {
    let n = o.base.to_lowercase();
    if tissue == Tissue::Nerve {
        Layout::Tree
    } else if (tissue == Tissue::Muscle && (n.contains("orbicularis") || n.contains("sphincter")))
        || (tissue == Tissue::Mucosa && n == "iris")
    {
        // The rays of the iris need the angle around the pupil.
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
    fn tissues() {
        let raw = |base: &str, mat: Option<&str>| -> crate::raw::RawObject {
            serde_json::from_value(serde_json::json!({
                "name": base, "base": base, "kind": "mesh", "vcount": 0, "tcount": 0,
                "offset": 0, "material": mat,
            }))
            .unwrap()
        };
        use System::*;
        use Tissue::*;
        for (base, mat, system, want) in [
            ("Spleen", "Organ", Linfatico, Capsule),
            ("Left lobe of thymus", "Gland", Linfatico, Gland),
            ("Palatine tonsil", "Lymph-2", Linfatico, Mucosa),
            ("Splenic nodes", "Lymph-5", Linfatico, Organ),
            ("Thoracic duct", "Lymph-1", Linfatico, Vessel),
            ("Greater omentum", "Peritoneum", Organi, Fat),
            ("Mesocolon", "Peritoneum", Organi, Fat),
            ("Omental taenia", "Ligament", Organi, Tendon),
            ("Liver", "Organ", Organi, Capsule),
            (
                "Left medial segment of liver (IV)",
                "Organ-4",
                Organi,
                Capsule,
            ),
            ("Kidney", "", Organi, Capsule),
            ("Suprarenal gland", "Gland", Organi, Organ),
            ("Thyroid gland", "Gland", Organi, Capsule),
            ("Testis", "Mucosa", Organi, Capsule),
            ("Prostate", "Gland", Organi, Organ),
            ("Pancreas", "Gland", Organi, Gland),
            ("Pancreatic duct", "Gland", Organi, Mucosa),
            ("Parotid gland", "Gland", Organi, Gland),
            ("Stomach", "Intestine", Organi, Serosa),
            ("Mucosa of stomach", "Mucosa of stomach", Organi, Mucosa),
            ("Jejunum", "Intestine", Organi, Serosa),
            ("Sigmoid colon", "Intestine", Organi, Serosa),
            ("Rectum", "", Organi, Serosa),
            ("Gallbladder", "Gallbladder", Organi, Serosa),
            ("Urinary bladder", "Organ", Organi, Serosa),
            ("Superior lobe of left lung", "Lung-1", Organi, Lung),
            (
                "Anterior segmental bronchus of left lung (BIII)",
                "Bronchi-3",
                Organi,
                Cartilage,
            ),
            ("Left ventricle", "Trapezius", Organi, Myocardium),
            (
                "Septal leaflet of right atrioventricular valve",
                "Ligament",
                Organi,
                Tendon,
            ),
            ("Tongue", "Mucosa", Organi, Tongue),
            ("Iris", "Iris", Organi, Mucosa),
            ("Corpus callosum", "Frontal lobe", Nervi, WhiteMatter),
            (
                "Lateral corticospinal tract",
                "White matter",
                Nervi,
                WhiteMatter,
            ),
            ("Thalamus", "Nucleus", Nervi, WhiteMatter),
            ("Optic tract", "Nerve", Nervi, Nerve),
            (
                "Sensory root of trigeminal nerve",
                "Nucleus (afferent fibers)",
                Nervi,
                Nerve,
            ),
            ("Precentral gyrus", "Brain-Inner", Nervi, Brain),
            ("Lateral ventricle", "LCR", Nervi, Mucosa),
            ("Falx cerebri", "Cartilage", Nervi, Tendon),
            ("Spinal dura", "Fascia", Nervi, Tendon),
            ("Nail plate", "Nail", Regioni, Tooth),
            ("Infrapatellar fat pad", "Fat", Legamenti, Fat),
            ("Femur", "Bone", Ossa, Bone),
            ("Splenic artery", "Artery", Arterie, Vessel),
            ("Hepatic veins", "Vein", Vene, Vessel),
            ("Biceps brachii", "Biarticular", Muscoli, Muscle),
            ("Diaphragm", "Diaphragm", Muscoli, Muscle),
        ] {
            let mut o = raw(base, Some(mat).filter(|m| !m.is_empty()));
            assert_eq!(tissue_for(&o, Some(system)), want, "{base}");
            // An explicit choice wins over every rule.
            o.set.tissue = Some(Marrow);
            assert_eq!(tissue_for(&o, Some(system)), Marrow, "{base}");
        }
        // Special tissues only in the female body, and only over the general
        // ones.
        for (base, given, want) in [
            ("Vaginal fornix", Mucosa, Vagina),
            ("Labium majus", Skin, GenitalSkin),
            ("Anal region", Skin, GenitalSkin),
            ("Anal region", Fat, Fat),
            ("Labium minus", Skin, Skin),
            ("Parietal peritoneum", Mucosa, Serosa),
        ] {
            let mut o = raw(base, None);
            o.set.tissue = Some(given);
            assert_eq!(tissue_for(&o, Some(Organi)), given, "{base}");
            o.set.body = Some(atlante_core::Body::Female);
            assert_eq!(tissue_for(&o, Some(Organi)), want, "{base}");
        }
        assert_eq!(tissue_for(&raw("x", None), None), Bone);
        // Tendon listed before the belly: still a muscle; alone: a tendon.
        let mut o = raw("Semitendinosus muscle", Some("Tendon"));
        assert_eq!(tissue_for(&o, Some(Muscoli)), Tendon);
        o.materials = vec!["Tendon".into(), "Flexion".into()];
        assert_eq!(tissue_for(&o, Some(Muscoli)), Muscle);
        assert_eq!(fibre_layout(&raw("Iris", None), Mucosa), Layout::Ring);
        assert_eq!(
            fibre_layout(&raw("Sciatic nerve", None), Nerve),
            Layout::Tree
        );
        assert_eq!(
            fibre_layout(&raw("Biceps brachii", None), Muscle),
            Layout::Along
        );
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

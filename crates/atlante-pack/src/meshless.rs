//! Curated muscles that Z-Anatomy does not model ("senza modello 3D").
//!
//! Every muscle key the curated data refers to (cards, antagonists,
//! kinesiology roles) gets a structure. When the raw export has no object
//! for it, the builder adds a mesh-less, childless structure in the
//! muscular system so the card, its movements and its antagonist links stay
//! reachable from search and browse; the app recognises such entries by
//! `Content::mesh_descendants(id)` being empty and no attachments and shows
//! its own caption; the card's `notes_it` does not repeat it ([`NOTE`] is
//! removed if present, see [`without_note`]).
//!
//! The list below was checked against `build-data/raw/manifest.json` (every
//! object base name, collection and attachment target, by substring search
//! on the Latin and English stems): none of these has a mesh, under any
//! spelling. The tongue and soft palate exist only as whole organs, the
//! larynx lacks the internal (vocal) part of the thyro-arytenoid, the
//! perineal and middle-ear muscles are absent altogether.

/// The explanation the app shows for mesh-less cards (formerly appended to
/// `notes_it`; now only stripped from it).
pub const NOTE: &str =
    "Senza modello 3D: questo muscolo non è presente nei modelli di Z-Anatomy usati dall'atlante.";

/// Region (one of [`crate::classify::REGIONS`]) of each known mesh-less muscle.
pub const REGION: &[(&str, &str)] = &[
    ("depressor supercilii", "Testa"),
    ("transversus menti", "Testa"),
    ("auricularis anterior", "Testa"),
    ("auricularis superior", "Testa"),
    ("auricularis posterior", "Testa"),
    ("tensor tympani", "Testa"),
    ("stapedius", "Testa"),
    ("styloglossus", "Testa"),
    ("superior longitudinal lingual", "Testa"),
    ("inferior longitudinal lingual", "Testa"),
    ("transversus linguae", "Testa"),
    ("verticalis linguae", "Testa"),
    ("levator veli palatini", "Testa"),
    ("tensor veli palatini", "Testa"),
    ("musculus uvulae", "Testa"),
    ("palatoglossus", "Testa"),
    ("salpingopharyngeus", "Collo"),
    ("vocalis", "Collo"),
    ("semispinalis capitis", "Dorso"),
    ("subcostal", "Torace"),
    ("cremaster", "Pelvi"),
    ("superficial transverse perineal", "Pelvi"),
    ("ischiocavernosus", "Pelvi"),
    ("bulbospongiosus", "Pelvi"),
    ("deep transverse perineal", "Pelvi"),
    ("male external urethral sphincter", "Pelvi"),
    ("female external urethral sphincter", "Pelvi"),
    ("compressor urethrae", "Pelvi"),
    ("sphincter urethrovaginalis", "Pelvi"),
    ("psoas minor", "Addome"),
    ("articularis cubiti", "Arto superiore"),
    ("palmaris brevis", "Arto superiore"),
];

pub fn region_of(key: &str) -> Option<&'static str> {
    REGION.iter().find(|(k, _)| *k == key).map(|(_, r)| *r)
}

/// `notes_it` without [`NOTE`] (the app shows the same explanation as a
/// caption), `None` if nothing else is left.
pub fn without_note(notes: Option<&str>) -> Option<String> {
    let n = notes?.replace(NOTE, "");
    let n = n.split_whitespace().collect::<Vec<_>>().join(" ");
    (!n.is_empty()).then_some(n)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::classify::REGIONS;

    #[test]
    fn regions_are_valid_and_keys_normalised() {
        for (k, r) in REGION {
            assert!(REGIONS.contains(r), "{k}: {r}");
            assert_eq!(atlante_core::normalize_key(k), *k);
        }
        assert_eq!(region_of("psoas minor"), Some("Addome"));
        assert_eq!(region_of("biceps brachii"), None);
    }

    #[test]
    fn note_is_not_repeated_in_notes() {
        assert_eq!(without_note(None), None);
        assert_eq!(without_note(Some("  ")), None);
        assert_eq!(without_note(Some(NOTE)), None);
        assert_eq!(
            without_note(Some(&format!("Incostante. {NOTE}"))).as_deref(),
            Some("Incostante.")
        );
        assert_eq!(without_note(Some("Incostante.")).as_deref(), Some("Incostante."));
    }
}

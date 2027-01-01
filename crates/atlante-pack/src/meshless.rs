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
//! At present every curated muscle key already has geometry (Z-Anatomy,
//! BodyParts3D or the `tools/parts_*.py` models, including the female
//! perineal muscles); [`REGION`] is kept as a fallback in case a raw export
//! stops providing one of them.

/// The explanation the app shows for mesh-less cards (formerly appended to
/// `notes_it`; now only stripped from it).
pub const NOTE: &str =
    "Senza modello 3D: questo muscolo non è presente nei modelli di Z-Anatomy usati dall'atlante.";

/// Region (one of [`crate::classify::REGIONS`]) of each known mesh-less muscle.
pub const REGION: &[(&str, &str)] = &[
    ("female external urethral sphincter", "Pelvi"),
    ("compressor urethrae", "Pelvi"),
    ("sphincter urethrovaginalis", "Pelvi"),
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
        assert_eq!(region_of("compressor urethrae"), Some("Pelvi"));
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
        assert_eq!(
            without_note(Some("Incostante.")).as_deref(),
            Some("Incostante.")
        );
    }
}

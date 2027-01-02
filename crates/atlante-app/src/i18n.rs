//! The language of the whole app: one setting for menus, names, cards and
//! descriptions. Latin is not a language of the interface: every structure
//! shows its Latin name next to the one in the chosen language.
//!
//! The source text of the interface is Italian and is also the key of its
//! translation: `t("Cerca")`, `tf("e altre {} parti", &[&n])`. The English
//! texts are in `lang/en/*.json`; a test checks that none is missing. Clinical
//! texts (muscle cards, movements, glossary) are translated in the pack, see
//! [`atlante_core::Content::in_english`].

use serde::{Deserialize, Deserializer, Serialize};
use std::cell::Cell;
use std::collections::HashMap;
use std::fmt::Display;
use std::sync::OnceLock;

/// Language of the app (Impostazioni → Lingua).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Lang {
    #[default]
    It,
    En,
}

impl Lang {
    pub const ALL: [Lang; 2] = [Lang::It, Lang::En];

    /// Its own name, never translated.
    pub fn label(self) -> &'static str {
        match self {
            Lang::It => "Italiano",
            Lang::En => "English",
        }
    }
}

/// Up to 0.4 names and descriptions had a language each, and names could be
/// in Latin first ("la"): that reads as Italian now.
impl<'de> Deserialize<'de> for Lang {
    fn deserialize<D: Deserializer<'de>>(d: D) -> Result<Self, D::Error> {
        let s = String::deserialize(d)?;
        Ok(if s == "en" { Lang::En } else { Lang::It })
    }
}

thread_local! {
    /// The interface is drawn by one thread; tests have one each.
    static LANG: Cell<Lang> = const { Cell::new(Lang::It) };
}

pub fn set(l: Lang) {
    LANG.with(|c| c.set(l));
}

pub fn lang() -> Lang {
    LANG.with(Cell::get)
}

/// The translations, one file per area of the interface.
const EN: [&str; 5] = [
    include_str!("../lang/en/common.json"),
    include_str!("../lang/en/browse.json"),
    include_str!("../lang/en/explore.json"),
    include_str!("../lang/en/study.json"),
    include_str!("../lang/en/shell.json"),
];

fn english() -> &'static HashMap<String, String> {
    static MAP: OnceLock<HashMap<String, String>> = OnceLock::new();
    MAP.get_or_init(|| {
        EN.iter()
            .flat_map(|f| {
                serde_json::from_str::<HashMap<String, String>>(f).expect("lang/en is valid JSON")
            })
            .collect()
    })
}

/// `it` in the language of the app (Italian where a translation is missing).
pub fn t(it: &str) -> &str {
    match lang() {
        Lang::It => it,
        Lang::En => english().get(it).map_or(it, String::as_str),
    }
}

/// [`t`] of a text with `{}` places, filled in order.
pub fn tf(it: &str, args: &[&dyn Display]) -> String {
    let mut out = String::new();
    let mut args = args.iter();
    let mut parts = t(it).split("{}");
    out.push_str(parts.next().unwrap_or_default());
    for p in parts {
        if let Some(a) = args.next() {
            out.push_str(&a.to_string());
        }
        out.push_str(p);
    }
    out
}

/// Set phrases of the attributions and credits, which also carry names, licences and
/// addresses that stay as they are. Longer phrases first.
const SOURCES: [(&str, &str); 25] = [
    (
        "Modello 3D originale del progetto Atlante",
        "Original 3D model of the Atlante project",
    ),
    (
        "costruito sulle strutture di Z-Anatomy",
        "built on the structures of Z-Anatomy",
    ),
    (
        "costruito sulle ossa di Z-Anatomy",
        "built on the bones of Z-Anatomy",
    ),
    (
        "suddiviso e adattato dal progetto Atlante",
        "divided and adapted by the Atlante project",
    ),
    (
        "adattato dal progetto Atlante al bacino e al torace dell'atlante",
        "adapted by the Atlante project to the pelvis and thorax of the atlas",
    ),
    (
        "Posizione adattata nel corpo femminile per fare spazio a utero e annessi",
        "Position adapted in the female body to make room for the uterus and adnexa",
    ),
    (
        "Geometria riallineata e partizionata senza sovrapposizioni per Atlante",
        "Geometry realigned and divided without overlaps for Atlante",
    ),
    ("segmentazioni Visible Human", "Visible Human segmentations"),
    (
        "gerarchia anatomica e mesh del pacchetto Atlante",
        "anatomical hierarchy and meshes of the Atlante pack",
    ),
    (
        "e morfologia dell'osso dell'anca nel pacchetto Atlante",
        "and morphology of the hip bone in the Atlante pack",
    ),
    (
        "con i rami già presenti in Z-Anatomy",
        "with the branches already in Z-Anatomy",
    ),
    (
        "Descrizioni bilingui EN+IT (curate Atlante)",
        "Bilingual descriptions EN+IT (curated by Atlante)",
    ),
    (
        "Testo originale del progetto Atlante",
        "Original text of the Atlante project",
    ),
    ("Contenuti originali Atlante", "Original Atlante content"),
    ("descrizioni curate", "curated descriptions"),
    ("secondo Z-Anatomy", "according to Z-Anatomy"),
    ("testo EN:", "English text:"),
    ("file percorso lungo", "files, long path,"),
    ("Testo EN originale Atlante", "Original Atlante text"),
    ("Testo originale Atlante", "Original Atlante text"),
    ("Atlante, testo originale", "Atlante, original text"),
    ("fonti PubMed verificate", "verified PubMed sources"),
    ("Modello 3D", "3D model"),
    (" e H. ", " and H. "),
    (" e FJ", " and FJ"),
];

/// An attribution ("Fonte") in the language of the app.
pub fn source(it: &str) -> String {
    match lang() {
        Lang::It => it.to_owned(),
        Lang::En => SOURCES
            .iter()
            .fold(it.to_owned(), |s, (a, b)| s.replace(a, b)),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// String literals passed to `t(` and `tf(` in a source file.
    fn keys(src: &str) -> Vec<String> {
        let mut out = Vec::new();
        for call in ["t(", "tf("] {
            for (at, _) in src.match_indices(call) {
                let before = src[..at].chars().next_back().unwrap_or(' ');
                if before.is_alphanumeric() || before == '_' || before == '.' || before == '!' {
                    continue;
                }
                let Some(body) = src[at + call.len()..].trim_start().strip_prefix('"') else {
                    continue;
                };
                let mut s = String::new();
                let mut c = body.chars().peekable();
                while let Some(x) = c.next() {
                    match x {
                        '"' => break,
                        '\\' => match c.next() {
                            Some('\n') | Some('\r') => {
                                while c.peek().is_some_and(|w| w.is_whitespace()) {
                                    c.next();
                                }
                            }
                            Some('n') => s.push('\n'),
                            Some(o) => s.push(o),
                            None => {}
                        },
                        x => s.push(x),
                    }
                }
                out.push(s);
            }
        }
        out
    }

    #[test]
    fn every_text_has_its_english() {
        let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/src");
        let mut files = vec![];
        for d in [dir.to_owned(), format!("{dir}/screens")] {
            for e in std::fs::read_dir(d).unwrap() {
                let p = e.unwrap().path();
                if p.extension().is_some_and(|x| x == "rs") && !p.ends_with("i18n.rs") {
                    files.push(p);
                }
            }
        }
        let mut missing = vec![];
        let mut seen = 0;
        for f in files {
            for k in keys(&std::fs::read_to_string(&f).unwrap()) {
                seen += 1;
                if !english().contains_key(&k) {
                    missing.push(format!("{}: {k:?}", f.file_name().unwrap().display()));
                }
            }
        }
        // Labels of the core, translated where they are shown.
        let core = atlante_core::System::ALL
            .iter()
            .map(|s| s.name_it())
            .chain(atlante_core::Body::ALL.iter().map(|b| b.name_it()))
            .chain(["lato sinistro", "lato destro", "sinistro", "destro"])
            .chain(["Agonista", "Sinergista", "Antagonista"]);
        for k in core {
            if !english().contains_key(k) {
                missing.push(format!("core: {k:?}"));
            }
        }
        assert!(
            missing.is_empty(),
            "{} missing:\n{}",
            missing.len(),
            missing.join("\n")
        );
        assert!(seen > 20, "the sources are read");
    }

    #[test]
    fn translations_keep_their_places() {
        for (it, en) in english() {
            assert!(!en.trim().is_empty(), "{it:?}");
            assert_eq!(it.matches("{}").count(), en.matches("{}").count(), "{it:?}");
        }
    }

    #[test]
    fn texts_follow_the_language() {
        assert_eq!(t("Cerca"), "Cerca");
        assert_eq!(tf("{} di {}", &[&2, &"x"]), "2 di x");
        set(Lang::En);
        assert_eq!(t("Cerca"), "Search");
        assert_eq!(t("testo senza traduzione"), "testo senza traduzione");
        set(Lang::It);
    }

    #[test]
    fn attributions_follow_the_language() {
        let it = "Testo originale Atlante (CC BY-SA 4.0); gerarchia anatomica e mesh \
                  del pacchetto Atlante; testo EN: Wikipedia (en)";
        assert_eq!(source(it), it);
        set(Lang::En);
        assert_eq!(
            source(it),
            "Original Atlante text (CC BY-SA 4.0); anatomical hierarchy and meshes \
             of the Atlante pack; English text: Wikipedia (en)"
        );
        assert_eq!(
            source("CC BY 4.0 (secondo Z-Anatomy)"),
            "CC BY 4.0 (according to Z-Anatomy)"
        );
        set(Lang::It);
    }

    #[test]
    fn old_settings_still_read() {
        let l = |s: &str| serde_json::from_str::<Lang>(s).unwrap();
        assert_eq!(
            (l("\"en\""), l("\"it\""), l("\"la\"")),
            (Lang::En, Lang::It, Lang::It)
        );
    }
}

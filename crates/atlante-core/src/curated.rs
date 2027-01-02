//! Source files under `data/curated/` (DESIGN.md §6) and their loaders, so
//! the packer and tests share one definition.
//!
//! * `muscles_<area>.json` — array of [`MuscleCard`]
//! * `kinesiology.json` — [`KinesiologyFile`] `{ joints, glossary }`
//! * `credits.json` — array of [`Credit`]
//! * `english/*.json` (optional) — Italian text → English text, for the texts
//!   of the three files above
//! * `descriptions.json` — array of [`StructureNote`] (Italian descriptions
//!   of structures without a muscle card; entries may also carry `desc_en`)
//! * `descriptions_it_wiki.json` (optional) — Italian texts from Wikipedia
//! * `descriptions_bilingual.json` (optional) — original texts in Italian and
//!   mostly in English too
//!
//! The notes apply in this order. One without `replace` only fills a language
//! that has no text yet, so the first file wins.

use crate::model::{Body, Content, Credit, GlossaryEntry, Joint, MuscleCard};
use serde::de::DeserializeOwned;
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

#[derive(Debug, thiserror::Error)]
pub enum CuratedError {
    #[error("cannot read {path}: {source}")]
    Io {
        path: PathBuf,
        #[source]
        source: std::io::Error,
    },
    #[error("invalid JSON in {path}: {source}")]
    Json {
        path: PathBuf,
        #[source]
        source: serde_json::Error,
    },
    #[error("duplicate muscle key '{key}' (in {first} and {second})")]
    DuplicateMuscle {
        key: String,
        first: PathBuf,
        second: PathBuf,
    },
}

/// `kinesiology.json`.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct KinesiologyFile {
    #[serde(default)]
    pub joints: Vec<Joint>,
    #[serde(default)]
    pub glossary: Vec<GlossaryEntry>,
}

/// One curated description entry for a structure key (both sides by
/// default; groups included). Legacy entries give only `desc_it`; bilingual
/// research entries give `desc_it` + `desc_en`, optional `source`, and
/// `replace = true` to improve an existing text.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
pub struct StructureNote {
    pub key: String,
    #[serde(default)]
    pub desc_it: String,
    #[serde(default)]
    pub desc_en: Option<String>,
    #[serde(default)]
    pub replace: bool,
    #[serde(default)]
    pub source: Option<String>,
    #[serde(default)]
    pub body: Option<Body>,
}

/// Everything found in a curated directory.
#[derive(Debug, Clone, PartialEq, Default)]
pub struct CuratedData {
    pub muscles: Vec<MuscleCard>,
    pub kinesiology: KinesiologyFile,
    pub credits: Vec<Credit>,
    pub english: BTreeMap<String, String>,
    /// Applied to the structures by the packer (not part of [`Content`]).
    pub descriptions: Vec<StructureNote>,
}

impl CuratedData {
    /// Moves the curated parts into a [`Content`] (structures untouched;
    /// `descriptions` are left to the caller).
    pub fn apply_to(self, content: &mut Content) {
        content.muscles = self.muscles;
        content.joints = self.kinesiology.joints;
        content.glossary = self.kinesiology.glossary;
        content.credits = self.credits;
        content.english = self.english;
    }
}

fn read_json<T: DeserializeOwned>(path: &Path) -> Result<T, CuratedError> {
    let text = std::fs::read_to_string(path).map_err(|source| CuratedError::Io {
        path: path.to_owned(),
        source,
    })?;
    parse_json(&text, path)
}

/// Parses JSON text (a leading UTF-8 BOM is tolerated); `path` is only used
/// for error messages.
pub fn parse_json<T: DeserializeOwned>(text: &str, path: &Path) -> Result<T, CuratedError> {
    let text = text.strip_prefix('\u{feff}').unwrap_or(text);
    serde_json::from_str(text).map_err(|source| CuratedError::Json {
        path: path.to_owned(),
        source,
    })
}

pub fn load_muscle_cards(path: impl AsRef<Path>) -> Result<Vec<MuscleCard>, CuratedError> {
    read_json(path.as_ref())
}

pub fn load_kinesiology(path: impl AsRef<Path>) -> Result<KinesiologyFile, CuratedError> {
    read_json(path.as_ref())
}

pub fn load_credits(path: impl AsRef<Path>) -> Result<Vec<Credit>, CuratedError> {
    read_json(path.as_ref())
}

pub fn load_descriptions(path: impl AsRef<Path>) -> Result<Vec<StructureNote>, CuratedError> {
    read_json(path.as_ref())
}

/// Loads `muscles_*.json` (sorted by file name, duplicate keys rejected),
/// `kinesiology.json`, `credits.json` and `descriptions.json` from `dir`.
/// Missing optional files (kinesiology, credits, descriptions, or no muscle
/// files at all) yield empty data.
pub fn load_dir(dir: impl AsRef<Path>) -> Result<CuratedData, CuratedError> {
    let dir = dir.as_ref();
    let io = |source| CuratedError::Io {
        path: dir.to_owned(),
        source,
    };
    let mut muscle_files: Vec<PathBuf> = std::fs::read_dir(dir)
        .map_err(io)?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| {
            p.file_name()
                .and_then(|n| n.to_str())
                .is_some_and(|n| n.starts_with("muscles_") && n.ends_with(".json"))
        })
        .collect();
    muscle_files.sort();

    let mut muscles: Vec<MuscleCard> = Vec::new();
    let mut origin: std::collections::HashMap<String, PathBuf> = Default::default();
    for f in &muscle_files {
        for card in load_muscle_cards(f)? {
            let k = card.key.to_ascii_lowercase();
            if let Some(first) = origin.get(&k) {
                return Err(CuratedError::DuplicateMuscle {
                    key: card.key,
                    first: first.clone(),
                    second: f.clone(),
                });
            }
            origin.insert(k, f.clone());
            muscles.push(card);
        }
    }
    let kin_path = dir.join("kinesiology.json");
    let kinesiology = if kin_path.exists() {
        load_kinesiology(&kin_path)?
    } else {
        KinesiologyFile::default()
    };
    let cred_path = dir.join("credits.json");
    let credits = if cred_path.exists() {
        load_credits(&cred_path)?
    } else {
        Vec::new()
    };
    let desc_path = dir.join("descriptions.json");
    let mut descriptions = if desc_path.exists() {
        load_descriptions(&desc_path)?
    } else {
        Vec::new()
    };
    for extra_name in ["descriptions_it_wiki.json", "descriptions_bilingual.json"] {
        let extra_path = dir.join(extra_name);
        if extra_path.exists() {
            descriptions.extend(load_descriptions(&extra_path)?);
        }
    }
    let mut english = BTreeMap::new();
    let en_dir = dir.join("english");
    if en_dir.is_dir() {
        let mut files: Vec<PathBuf> = std::fs::read_dir(&en_dir)
            .map_err(io)?
            .filter_map(|e| e.ok().map(|e| e.path()))
            .filter(|p| p.extension().is_some_and(|x| x == "json"))
            .collect();
        files.sort();
        for f in files {
            english.extend(read_json::<BTreeMap<String, String>>(&f)?);
        }
    }
    Ok(CuratedData {
        muscles,
        kinesiology,
        credits,
        english,
        descriptions,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parse_documented_shapes() {
        let p = Path::new("muscles_test.json");
        let cards: Vec<MuscleCard> = parse_json(
            r#"[{ "key":"biceps brachii", "name_it":"Bicipite brachiale", "group_it":"Loggia anteriore del braccio",
                 "origin_it":["a","b"], "insertion_it":["c"], "action_it":["d"],
                 "innervation_it":"Nervo muscolocutaneo (C5–C7)", "blood_it":"Arteria brachiale",
                 "antagonists":["triceps brachii"] }]"#,
            p,
        )
        .unwrap();
        assert_eq!(cards[0].antagonists, vec!["triceps brachii"]);
        assert_eq!(cards[0].notes_it, None);

        let k: KinesiologyFile = parse_json(
            "\u{feff}{ \"joints\":[ { \"id\":\"shoulder\", \"name_it\":\"Spalla\", \"type_it\":\"Enartrosi\", \"bones\":[\"humerus\",\"scapula\"], \"ligaments\":[\"coracohumeral ligament\"],
                \"movements\":[ { \"id\":\"shoulder_flexion\", \"name_it\":\"Flessione\", \"plane_it\":\"Sagittale\",
                  \"axis_it\":\"Trasversale\", \"rom_it\":\"0–180°\", \"agonists\":[\"deltoid\"], \"synergists\":[],
                  \"antagonists\":[], \"note_it\":\"\" } ] } ],
              \"glossary\":[ { \"term_it\":\"Agonista\", \"def_it\":\"x\" } ] }",
            Path::new("kinesiology.json"),
        )
        .unwrap();
        assert_eq!(k.joints[0].movements[0].agonists, vec!["deltoid"]);
        assert_eq!(k.joints[0].ligaments, vec!["coracohumeral ligament"]);
        assert_eq!(k.glossary.len(), 1);

        let c: Vec<Credit> = parse_json(
            r#"[{"name":"Z-Anatomy","license":"CC BY-SA 4.0","url":"u","attribution":"a"}]"#,
            p,
        )
        .unwrap();
        assert_eq!(c[0].license, "CC BY-SA 4.0");

        let err = parse_json::<Vec<Credit>>("[{]", Path::new("bad.json")).unwrap_err();
        assert!(err.to_string().contains("bad.json"));
    }

    #[test]
    fn load_directory() {
        let dir = std::env::temp_dir().join(format!("atlante-core-curated-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(
            dir.join("muscles_b.json"),
            r#"[{"key":"brachialis","name_it":"Brachiale"}]"#,
        )
        .unwrap();
        std::fs::write(
            dir.join("muscles_a.json"),
            r#"[{"key":"biceps brachii","name_it":"Bicipite brachiale"}]"#,
        )
        .unwrap();
        std::fs::write(dir.join("credits.json"), r#"[{"name":"n","license":"l"}]"#).unwrap();
        std::fs::write(dir.join("other.json"), "not json").unwrap();
        let d = load_dir(&dir).unwrap();
        assert_eq!(
            d.muscles.iter().map(|m| m.key.as_str()).collect::<Vec<_>>(),
            vec!["biceps brachii", "brachialis"]
        );
        assert_eq!(d.credits.len(), 1);
        assert!(d.kinesiology.joints.is_empty());
        assert!(d.descriptions.is_empty());
        std::fs::write(
            dir.join("descriptions.json"),
            "\u{feff}[{\"key\":\"medial meniscus\",\"desc_it\":\"Fibrocartilagine.\"}]",
        )
        .unwrap();
        let d = load_dir(&dir).unwrap();
        assert_eq!(d.descriptions[0].key, "medial meniscus");
        assert_eq!(d.descriptions[0].desc_it, "Fibrocartilagine.");
        let mut content = Content::default();
        d.apply_to(&mut content);
        assert_eq!(content.muscles.len(), 2);

        std::fs::write(
            dir.join("muscles_c.json"),
            r#"[{"key":"Brachialis","name_it":"Dup"}]"#,
        )
        .unwrap();
        assert!(matches!(
            load_dir(&dir),
            Err(CuratedError::DuplicateMuscle { .. })
        ));
        let _ = std::fs::remove_dir_all(&dir);
        assert!(matches!(load_dir(&dir), Err(CuratedError::Io { .. })));
    }
}

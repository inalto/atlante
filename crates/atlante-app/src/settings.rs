//! User settings and favourites, persisted as one small JSON file.
//!
//! Location: desktop = OS config dir (`directories::ProjectDirs`), Android =
//! the app's internal data path, iOS = `$HOME/Documents`. Every failure is
//! logged and ignored (the app then runs with defaults / without saving).

use crate::theme::ThemePref;
use atlante_core::{Body, Side};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

/// File name inside the storage directory.
pub const FILE_NAME: &str = "atlante-preferenze.json";

/// Which name is shown first (Impostazioni → Lingua dei nomi).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum NameLang {
    /// Italian first, Latin as subtitle.
    #[default]
    It,
    /// Latin (TA2) first, Italian as subtitle.
    La,
    /// English first, Latin (TA2) as subtitle.
    En,
}

impl NameLang {
    pub fn label_it(self) -> &'static str {
        match self {
            NameLang::It => "Italiano",
            NameLang::La => "Latino",
            NameLang::En => "English",
        }
    }
}

/// Language(s) of the structure description (Impostazioni → Descrizioni, or card switch).
#[derive(Debug, Clone, Copy, PartialEq, Eq, Default, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum DescLang {
    /// Italian description (falls back to English when Italian is absent).
    #[default]
    It,
    /// English description (falls back to Italian when English is absent).
    En,
    /// Both Italian and English shown together (whichever exist).
    Both,
}

impl DescLang {
    pub fn label_it(self) -> &'static str {
        match self {
            DescLang::It => "Italiano",
            DescLang::En => "English",
            DescLang::Both => "IT + EN",
        }
    }
}

/// Persistent user settings. Unknown / missing fields fall back to defaults.
#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Settings {
    pub theme: ThemePref,
    /// Text scale, 0.85 ..= 2.0 (1.0 = 100 %).
    pub text_scale: f32,
    pub reduce_motion: bool,
    /// Mirrors the floating controls to the left edge.
    pub left_handed: bool,
    pub name_lang: NameLang,
    /// Preferred description language(s) for the structure card.
    pub desc_lang: DescLang,
    /// Which of the two bodies is shown.
    pub body: Body,
    /// Level of detail override (0 = full, 1 = light); `None` = automatic
    /// (0 on desktop, 1 on mobile). Applied live (the scene is rebuilt).
    pub lod: Option<u8>,
    /// Tissue textures, relief and reflections; `None` = automatic (on
    /// desktop, off on mobile, where the extra work per pixel costs battery).
    pub realistic: Option<bool>,
    /// Ghosted structures can be picked ("Seleziona attraverso").
    pub pick_ghosts: bool,
    /// Quiz difficulty: 0 Base, 1 Intermedio, 2 Avanzato.
    pub quiz_level: u8,
    /// Look for a newer release when the window opens (desktop).
    pub check_updates: bool,
    /// Release the user does not want to be told about again.
    pub skip_version: Option<crate::update::Version>,
}

impl Default for Settings {
    fn default() -> Self {
        Self {
            theme: ThemePref::System,
            text_scale: 1.0,
            reduce_motion: false,
            left_handed: false,
            name_lang: NameLang::It,
            desc_lang: DescLang::It,
            body: Body::Male,
            lod: None,
            realistic: None,
            pick_ghosts: false,
            quiz_level: 0,
            check_updates: true,
            skip_version: None,
        }
    }
}

impl Settings {
    pub const MIN_TEXT_SCALE: f32 = 0.85;
    pub const MAX_TEXT_SCALE: f32 = 2.0;

    /// Clamps values read from disk into their valid ranges.
    pub fn sanitized(mut self) -> Self {
        if !self.text_scale.is_finite() {
            self.text_scale = 1.0;
        }
        self.text_scale = self
            .text_scale
            .clamp(Self::MIN_TEXT_SCALE, Self::MAX_TEXT_SCALE);
        self.lod = self.lod.map(|l| l.min(1));
        self.quiz_level = self.quiz_level.min(2);
        self
    }
}

/// A favourite structure, stored by key + side so it survives pack rebuilds
/// (ids are not stable across builds).
#[derive(Debug, Clone, PartialEq, Eq, Hash, Serialize, Deserialize)]
pub struct FavoriteRef {
    pub key: String,
    #[serde(default)]
    pub side: Side,
}

/// On-disk document.
#[derive(Debug, Clone, PartialEq, Default, Serialize, Deserialize)]
#[serde(default)]
pub struct Persisted {
    pub version: u32,
    pub settings: Settings,
    pub favorites: Vec<FavoriteRef>,
}

impl Persisted {
    pub const VERSION: u32 = 1;

    pub fn to_json(&self) -> String {
        let mut p = self.clone();
        p.version = Self::VERSION;
        serde_json::to_string_pretty(&p).unwrap_or_default()
    }

    /// Parses a document; malformed input yields `None`.
    pub fn from_json(s: &str) -> Option<Self> {
        let mut p: Persisted = serde_json::from_str(s).ok()?;
        p.settings = p.settings.sanitized();
        Some(p)
    }
}

/// Where preferences live (or `None` = in memory only).
#[derive(Debug, Clone, Default)]
pub struct Storage {
    pub dir: Option<PathBuf>,
}

impl Storage {
    pub fn in_memory() -> Self {
        Self { dir: None }
    }

    pub fn at(dir: impl Into<PathBuf>) -> Self {
        Self {
            dir: Some(dir.into()),
        }
    }

    /// Directory from the `ATLANTE_CONFIG_DIR` environment variable, if set
    /// and not empty (tests, portable installs, the screenshot mode).
    pub fn from_env() -> Option<Self> {
        std::env::var_os("ATLANTE_CONFIG_DIR")
            .filter(|v| !v.is_empty())
            .map(Self::at)
    }

    /// Platform default location (desktop / iOS); Android passes its own
    /// directory with [`Storage::at`]. `ATLANTE_CONFIG_DIR` overrides it.
    pub fn platform_default() -> Self {
        if let Some(s) = Self::from_env() {
            return s;
        }
        #[cfg(any(target_os = "windows", target_os = "macos", target_os = "linux"))]
        {
            if let Some(p) = directories::ProjectDirs::from("org", "Atlante", "Atlante") {
                return Self::at(p.config_dir());
            }
        }
        #[cfg(target_os = "ios")]
        {
            if let Some(home) = std::env::var_os("HOME") {
                return Self::at(PathBuf::from(home).join("Documents"));
            }
        }
        Self::in_memory()
    }

    pub fn path(&self) -> Option<PathBuf> {
        self.dir.as_ref().map(|d| d.join(FILE_NAME))
    }

    /// Loads the document, or defaults when absent / unreadable.
    pub fn load(&self) -> Persisted {
        let Some(path) = self.path() else {
            return Persisted::default();
        };
        match std::fs::read_to_string(&path) {
            Ok(s) => Persisted::from_json(&s).unwrap_or_else(|| {
                log::warn!(
                    "preferenze non valide in {}: uso i valori predefiniti",
                    path.display()
                );
                Persisted::default()
            }),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Persisted::default(),
            Err(e) => {
                log::warn!("lettura di {} non riuscita: {e}", path.display());
                Persisted::default()
            }
        }
    }

    /// Writes atomically (temp file + rename). Returns whether it worked.
    pub fn save(&self, p: &Persisted) -> bool {
        let Some(path) = self.path() else {
            return false;
        };
        match write_atomic(&path, p.to_json().as_bytes()) {
            Ok(()) => true,
            Err(e) => {
                log::warn!("salvataggio di {} non riuscito: {e}", path.display());
                false
            }
        }
    }
}

fn write_atomic(path: &Path, bytes: &[u8]) -> std::io::Result<()> {
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let tmp = path.with_extension("json.tmp");
    std::fs::write(&tmp, bytes)?;
    std::fs::rename(&tmp, path)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn round_trip_json() {
        let p = Persisted {
            version: 1,
            settings: Settings {
                theme: ThemePref::Light,
                text_scale: 1.5,
                reduce_motion: true,
                left_handed: true,
                name_lang: NameLang::La,
                desc_lang: DescLang::Both,
                body: Body::Female,
                lod: Some(1),
                realistic: Some(false),
                pick_ghosts: true,
                check_updates: false,
                skip_version: Some(crate::update::Version(0, 3, 0)),
                quiz_level: 2,
            },
            favorites: vec![FavoriteRef {
                key: "biceps brachii".into(),
                side: Side::Left,
            }],
        };
        let back = Persisted::from_json(&p.to_json()).unwrap();
        assert_eq!(back, p);
    }

    #[test]
    fn partial_and_bad_input() {
        let p = Persisted::from_json(r#"{"settings":{"text_scale":9.0,"lod":4,"quiz_level":7}}"#)
            .unwrap();
        assert_eq!(p.settings.text_scale, Settings::MAX_TEXT_SCALE);
        assert_eq!(p.settings.quiz_level, 2);
        assert_eq!(
            Persisted::from_json(r#"{"settings":{}}"#)
                .unwrap()
                .settings
                .quiz_level,
            0,
            "Base by default"
        );
        assert_eq!(p.settings.lod, Some(1));
        assert_eq!(p.settings.theme, ThemePref::System);
        assert!(p.favorites.is_empty());
        // Settings saved by 0.3, before the description language.
        let old = Persisted::from_json(r#"{"settings":{"name_lang":"la"}}"#).unwrap();
        assert_eq!(old.settings.name_lang, NameLang::La);
        assert_eq!(old.settings.desc_lang, DescLang::It);
        assert!(Persisted::from_json("not json").is_none());
    }

    #[test]
    fn storage_round_trip_on_disk() {
        let dir = std::env::temp_dir().join(format!("atlante-test-{}", std::process::id()));
        let st = Storage::at(&dir);
        assert_eq!(st.load(), Persisted::default());
        let mut p = Persisted::default();
        p.settings.left_handed = true;
        assert!(st.save(&p));
        assert!(st.load().settings.left_handed);
        let _ = std::fs::remove_dir_all(&dir);
        assert!(!Storage::in_memory().save(&p));
    }
}

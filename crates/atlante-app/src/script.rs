//! The small action script of the screenshot mode (`--script`).
//!
//! Commands are separated by `;`; a command is `name` or `name:argument`.
//! Whitespace around commands is ignored; names are case-insensitive.
//!
//! | command | effect |
//! |---|---|
//! | `select:<key>` | select a structure by key (`biceps brachii`, `biceps brachii|r`), substring of key / Italian / English name also accepted; no camera move |
//! | `add:<key>` | add a structure to the selection |
//! | `open:<key>` | like tapping it in a list: select, show the card, frame it |
//! | `focus` / `reset` | Inquadra / Ripristina vista |
//! | `view:front|back|left|right|top` | view preset |
//! | `zoom:<x>` | bring the camera x times closer to the centre of the view |
//! | `orbit:<right>,<up>` | turn the camera, degrees |
//! | `isolate` / `hide` / `ghost` / `showall` / `undo` | 3D actions |
//! | `attachments:on|off` | Mostra inserzioni |
//! | `peel` / `unpeel` / `layer:<n>` | peel depth |
//! | `system:<name>:on|off` | system toggle (`ossa`, `muscoli`, `legamenti`, `nervi`, `arterie`, `vene`, `linfatico`, `organi`, `regioni`, `fasce`) |
//! | `movement:<joint>/<movement>` / `movement:off` | show a movement |
//! | `sheet:peek|half|full` | compact sheet detent |
//! | `panel:open|closed` | medium side panel |
//! | `layers:open|closed` | layers popover |
//! | `screen:<name>` | explore, search, browse, study, more (or the Italian names) |
//! | `search:<text>` | go to Cerca with this query |
//! | `tab:<name>` | sistemi, regioni, movimenti, preferiti, quiz, impostazioni, glossario, crediti |
//! | `fav` | toggle favourite of the selection |
//! | `menu` | open the context menu of the selection at the viewport centre |
//! | `theme:dark|light|system`, `textscale:<x>`, `lang:it|la|en`, `desclang:it|en|both`, `lefthanded:on|off`, `reducemotion:on|off` | settings |
//! | `hover:<key>` | desktop hover highlight |
//! | `wait:<frames>` | run extra frames before the next command |
//! | `back` | back navigation |
//!
//! Example: `select:biceps brachii;isolate;attachments:on;sheet:full`.

use crate::settings::{DescLang, NameLang};
use crate::state::{BrowseTab, MoreTab, Screen, SheetDetent, StudyTab};
use crate::theme::ThemePref;
use atlante_core::System;
use atlante_render::ViewPreset;

/// One parsed command.
#[derive(Debug, Clone, PartialEq)]
pub enum Cmd {
    Select(String),
    Add(String),
    Open(String),
    Hover(String),
    Focus,
    Reset,
    View(ViewPreset),
    Zoom(f32),
    Orbit(f32, f32),
    Isolate,
    Hide,
    Ghost,
    ShowAll,
    Undo,
    Attachments(bool),
    Peel,
    Unpeel,
    Layer(u8),
    System(System, bool),
    Fasciae(bool),
    Movement {
        joint: String,
        movement: String,
    },
    MovementOff,
    Sheet(SheetDetent),
    Panel(bool),
    Layers(bool),
    Screen(Screen),
    Search(String),
    BrowseTab(BrowseTab),
    StudyTab(StudyTab),
    MoreTab(MoreTab),
    Fav,
    Menu,
    Theme(ThemePref),
    TextScale(f32),
    Lang(NameLang),
    DescLang(DescLang),
    Body(atlante_core::Body),
    LeftHanded(bool),
    ReduceMotion(bool),
    Wait(u32),
    Back,
    /// Shows the offer of this release, as if the check had found it.
    Update(crate::update::Version),
}

fn on_off(v: &str) -> Result<bool, String> {
    match v.trim().to_lowercase().as_str() {
        "on" | "1" | "true" | "si" | "sì" | "open" | "aperto" => Ok(true),
        "off" | "0" | "false" | "no" | "closed" | "chiuso" => Ok(false),
        o => Err(format!("valore on/off atteso, trovato «{o}»")),
    }
}

pub fn system_from_name(s: &str) -> Option<System> {
    Some(match s.trim().to_lowercase().as_str() {
        "ossa" | "bones" => System::Ossa,
        "muscoli" | "muscles" => System::Muscoli,
        "legamenti" | "ligaments" => System::Legamenti,
        "nervi" | "nerves" => System::Nervi,
        "arterie" | "arteries" => System::Arterie,
        "vene" | "veins" => System::Vene,
        "linfatico" | "lymph" => System::Linfatico,
        "organi" | "organs" => System::Organi,
        "regioni" | "cute" | "skin" => System::Regioni,
        _ => return None,
    })
}

fn parse_one(cmd: &str) -> Result<Cmd, String> {
    let (name, arg) = match cmd.split_once(':') {
        Some((n, a)) => (n.trim().to_lowercase(), Some(a.trim())),
        None => (cmd.trim().to_lowercase(), None),
    };
    let need = |what: &str| {
        arg.filter(|a| !a.is_empty())
            .ok_or(format!("«{name}» richiede {what}"))
    };
    Ok(match name.as_str() {
        "select" => Cmd::Select(need("una chiave")?.to_owned()),
        "add" => Cmd::Add(need("una chiave")?.to_owned()),
        "open" => Cmd::Open(need("una chiave")?.to_owned()),
        "hover" => Cmd::Hover(need("una chiave")?.to_owned()),
        "focus" => Cmd::Focus,
        "reset" => Cmd::Reset,
        "view" => Cmd::View(match need("una vista")?.to_lowercase().as_str() {
            "front" | "fronte" => ViewPreset::Front,
            "back" | "retro" => ViewPreset::Back,
            "left" | "sinistra" => ViewPreset::Left,
            "right" | "destra" => ViewPreset::Right,
            "top" | "alto" => ViewPreset::Top,
            o => return Err(format!("vista sconosciuta «{o}»")),
        }),
        "zoom" => Cmd::Zoom(
            need("un numero")?
                .parse()
                .ok()
                .filter(|x: &f32| *x > 0.0 && x.is_finite())
                .ok_or("zoom: numero positivo atteso")?,
        ),
        "orbit" => {
            let a = need("<destra>,<alto> in gradi")?;
            let (x, y) = a.split_once(',').ok_or("orbit:<destra>,<alto>")?;
            let deg = |v: &str| v.trim().parse::<f32>().map_err(|e| format!("orbit: {e}"));
            Cmd::Orbit(deg(x)?, deg(y)?)
        }
        "isolate" => Cmd::Isolate,
        "hide" => Cmd::Hide,
        "ghost" => Cmd::Ghost,
        "showall" => Cmd::ShowAll,
        "undo" => Cmd::Undo,
        "attachments" => Cmd::Attachments(on_off(need("on/off")?)?),
        "peel" => Cmd::Peel,
        "unpeel" => Cmd::Unpeel,
        "layer" => Cmd::Layer(
            need("un numero")?
                .parse()
                .map_err(|e| format!("layer: {e}"))?,
        ),
        "system" => {
            let a = need("<nome>:on|off")?;
            let (s, v) = a.rsplit_once(':').ok_or("system:<nome>:on|off")?;
            let on = on_off(v)?;
            if matches!(s.trim().to_lowercase().as_str(), "fasce" | "fasciae") {
                Cmd::Fasciae(on)
            } else {
                Cmd::System(
                    system_from_name(s).ok_or(format!("sistema sconosciuto «{s}»"))?,
                    on,
                )
            }
        }
        "movement" => {
            let a = need("<articolazione>/<movimento>")?;
            if a.eq_ignore_ascii_case("off") {
                Cmd::MovementOff
            } else {
                let (j, m) = a
                    .split_once('/')
                    .ok_or("movement:<articolazione>/<movimento>")?;
                Cmd::Movement {
                    joint: j.trim().to_owned(),
                    movement: m.trim().to_owned(),
                }
            }
        }
        "sheet" => Cmd::Sheet(match need("peek|half|full")?.to_lowercase().as_str() {
            "peek" | "min" => SheetDetent::Peek,
            "half" | "mid" => SheetDetent::Half,
            "full" | "max" => SheetDetent::Full,
            o => return Err(format!("altezza del foglio sconosciuta «{o}»")),
        }),
        "panel" => Cmd::Panel(on_off(need("open|closed")?)?),
        "layers" => Cmd::Layers(on_off(need("open|closed")?)?),
        "screen" => {
            let a = need("un nome")?;
            Cmd::Screen(Screen::from_name(a).ok_or(format!("schermata sconosciuta «{a}»"))?)
        }
        "search" => Cmd::Search(arg.unwrap_or_default().to_owned()),
        "tab" => match need("un nome")?.to_lowercase().as_str() {
            "sistemi" => Cmd::BrowseTab(BrowseTab::Sistemi),
            "regioni" => Cmd::BrowseTab(BrowseTab::Regioni),
            "movimenti" => Cmd::BrowseTab(BrowseTab::Movimenti),
            "preferiti" => Cmd::StudyTab(StudyTab::Preferiti),
            "quiz" => Cmd::StudyTab(StudyTab::Quiz),
            "impostazioni" => Cmd::MoreTab(MoreTab::Impostazioni),
            "glossario" => Cmd::MoreTab(MoreTab::Glossario),
            "crediti" => Cmd::MoreTab(MoreTab::Crediti),
            o => return Err(format!("scheda sconosciuta «{o}»")),
        },
        "fav" => Cmd::Fav,
        "menu" => Cmd::Menu,
        "theme" => Cmd::Theme(match need("dark|light|system")?.to_lowercase().as_str() {
            "dark" | "scuro" => ThemePref::Dark,
            "light" | "chiaro" => ThemePref::Light,
            "system" | "sistema" => ThemePref::System,
            o => return Err(format!("tema sconosciuto «{o}»")),
        }),
        "textscale" => Cmd::TextScale(
            need("un numero")?
                .parse()
                .map_err(|e| format!("textscale: {e}"))?,
        ),
        "lang" => Cmd::Lang(match need("it|la|en")?.to_lowercase().as_str() {
            "it" => NameLang::It,
            "la" => NameLang::La,
            "en" => NameLang::En,
            o => return Err(format!("lingua sconosciuta «{o}»")),
        }),
        "desclang" => Cmd::DescLang(match need("it|en|both")?.to_lowercase().as_str() {
            "it" => DescLang::It,
            "en" => DescLang::En,
            "both" | "it+en" => DescLang::Both,
            o => return Err(format!("lingua descrizione sconosciuta «{o}»")),
        }),
        "body" => Cmd::Body(match need("m|f")?.to_lowercase().as_str() {
            "m" | "male" | "maschile" => atlante_core::Body::Male,
            "f" | "female" | "femminile" => atlante_core::Body::Female,
            o => return Err(format!("corpo sconosciuto «{o}»")),
        }),
        "lefthanded" => Cmd::LeftHanded(on_off(need("on/off")?)?),
        "reducemotion" => Cmd::ReduceMotion(on_off(need("on/off")?)?),
        "wait" => Cmd::Wait(
            need("un numero di frame")?
                .parse()
                .map_err(|e| format!("wait: {e}"))?,
        ),
        "back" => Cmd::Back,
        "update" => Cmd::Update(
            crate::update::Version::parse(need("una versione")?)
                .ok_or("update: versione non valida")?,
        ),
        o => return Err(format!("comando sconosciuto «{o}»")),
    })
}

/// Parses a whole script. Empty commands (`;;`) are skipped.
pub fn parse(script: &str) -> Result<Vec<Cmd>, String> {
    script
        .split(';')
        .map(str::trim)
        .filter(|c| !c.is_empty())
        .map(|c| parse_one(c).map_err(|e| format!("script, «{c}»: {e}")))
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_the_documented_example() {
        let v = parse(
            "select:biceps brachii;isolate;attachments:on;sheet:full;\
             movement:elbow/elbow_flexion;search:bicip;tab:movimenti",
        )
        .unwrap();
        assert_eq!(
            v,
            vec![
                Cmd::Select("biceps brachii".into()),
                Cmd::Isolate,
                Cmd::Attachments(true),
                Cmd::Sheet(SheetDetent::Full),
                Cmd::Movement {
                    joint: "elbow".into(),
                    movement: "elbow_flexion".into()
                },
                Cmd::Search("bicip".into()),
                Cmd::BrowseTab(BrowseTab::Movimenti),
            ]
        );
    }

    #[test]
    fn parses_settings_and_systems() {
        let v = parse(" theme:light ; system:nervi:on;system:fasce:off;textscale:1.5;wait:3;;view:top;lang:la").unwrap();
        assert_eq!(v[0], Cmd::Theme(ThemePref::Light));
        assert_eq!(v[1], Cmd::System(System::Nervi, true));
        assert_eq!(v[2], Cmd::Fasciae(false));
        assert_eq!(v[3], Cmd::TextScale(1.5));
        assert_eq!(v[4], Cmd::Wait(3));
        assert_eq!(v[5], Cmd::View(ViewPreset::Top));
        assert_eq!(v[6], Cmd::Lang(NameLang::La));
        assert_eq!(parse("lang:en").unwrap(), vec![Cmd::Lang(NameLang::En)]);
        assert_eq!(
            parse("desclang:en").unwrap(),
            vec![Cmd::DescLang(DescLang::En)]
        );
        assert_eq!(
            parse("desclang:both").unwrap(),
            vec![Cmd::DescLang(DescLang::Both)]
        );
        assert_eq!(parse("").unwrap(), vec![]);
        assert_eq!(
            parse("select:biceps brachii|r").unwrap(),
            vec![Cmd::Select("biceps brachii|r".into())]
        );
    }

    #[test]
    fn rejects_bad_input() {
        assert_eq!(
            parse("add:iris;zoom:2.5;orbit:-30, 10").unwrap(),
            vec![
                Cmd::Add("iris".into()),
                Cmd::Zoom(2.5),
                Cmd::Orbit(-30.0, 10.0)
            ]
        );
        for bad in ["explode", "zoom:0", "zoom:x", "orbit:3"] {
            assert!(parse(bad).is_err(), "{bad}");
        }
        assert!(parse("select").is_err());
        assert!(parse("attachments:maybe").is_err());
        assert!(parse("movement:elbow").is_err());
        assert!(parse("system:cuore:on").is_err());
        assert!(parse("wait:x").is_err());
        let e = parse("isolate;tab:nope").unwrap_err();
        assert!(e.contains("tab:nope"), "{e}");
    }
}

//! Text of a structure for the clipboard, and where to send reports and
//! corrections: the public issue page of the project.
//!
//! Nothing is sent by the app: the buttons open the page in the browser,
//! with the name of the structure and the version already written.

use crate::i18n::{t, tf, Lang};
use crate::state::AppState;
use crate::theme::space;
use crate::widgets::{self, ButtonKind};
use atlante_core::{MuscleCard, Structure};
use egui::Ui;
use egui_phosphor::regular as icon;

pub const ISSUES_URL: &str = "https://github.com/inalto/atlante/issues";

/// The description in the language of the app, or the other one.
pub struct Description<'a> {
    pub title: &'static str,
    pub text: &'a str,
    pub source: Option<&'a str>,
}

pub fn description(lang: Lang, s: &Structure) -> Option<Description<'_>> {
    fn full(x: &Option<String>) -> Option<&str> {
        x.as_deref().map(str::trim).filter(|d| !d.is_empty())
    }
    let it = full(&s.desc_it).map(|d| (d, full(&s.desc_source)));
    let en = full(&s.desc_en).map(|d| (d, full(&s.desc_source_en)));
    let (title, (text, source)) = match (lang, it, en) {
        (_, None, None) => return None,
        (Lang::It, Some(i), _) => (t("Descrizione"), i),
        (Lang::En, _, Some(e)) => (t("Descrizione"), e),
        (Lang::En, Some(i), None) => (t("Descrizione (solo in italiano)"), i),
        (Lang::It, None, Some(e)) => (t("Descrizione (solo in inglese)"), e),
    };
    Some(Description {
        title,
        text,
        source,
    })
}

fn muscle_lines(c: &MuscleCard) -> Vec<String> {
    [
        (t("Origine"), c.origin_it.join("; ")),
        (t("Inserzione"), c.insertion_it.join("; ")),
        (t("Azione"), c.action_it.join("; ")),
        (t("Innervazione"), c.innervation_it.clone()),
        (t("Vascolarizzazione"), c.blood_it.clone()),
        (t("Note"), c.notes_it.clone().unwrap_or_default()),
    ]
    .into_iter()
    .filter(|(_, x)| !x.trim().is_empty())
    .map(|(k, x)| format!("{k}: {x}"))
    .collect()
}

/// Name, Latin name, muscle card, description and its source, as plain text.
pub fn clipboard_text(app: &AppState, s: &Structure) -> String {
    let (name, latin) = app.names(s);
    let mut blocks = vec![if latin.is_empty() {
        name
    } else {
        format!("{name}\n{latin}")
    }];
    if let Some(c) = app.content.muscle_card_for(s.id) {
        let lines = muscle_lines(c);
        if !lines.is_empty() {
            blocks.push(lines.join("\n"));
        }
    }
    if let Some(d) = description(app.settings.lang, s) {
        blocks.push(d.text.to_owned());
        // The licence of the texts asks for it.
        if let Some(src) = d.source {
            blocks.push(tf("Fonte: {}", &[&crate::i18n::source(src)]));
        }
    }
    blocks.join("\n\n")
}

fn encode(s: &str) -> String {
    let mut out = String::new();
    for b in s.bytes() {
        match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'-' | b'.' | b'_' | b'~' => {
                out.push(b as char)
            }
            b => out.push_str(&format!("%{b:02X}")),
        }
    }
    out
}

/// Page for a new report, about `s` if given.
pub fn new_report_url(app: &AppState, s: Option<&Structure>) -> String {
    let version = env!("CARGO_PKG_VERSION");
    let (title, about) = match s {
        Some(s) => {
            let (name, latin) = app.names(s);
            let body = t(app.settings.body.name_it());
            (
                tf("Correzione: {}", &[&name]),
                format!(
                    "{}\n",
                    tf(
                        "Struttura: {} ({})\nCodice: {}\nCorpo: {}",
                        &[&name, &latin, &s.key, &body]
                    )
                ),
            )
        }
        None => (String::new(), String::new()),
    };
    let text = format!(
        "{about}{}\n\n{}\n\n\n{}\n\n",
        tf("Versione di Atlante: {}", &[&version]),
        t("Che cosa non va, o che cosa andrebbe corretto:"),
        t("Fonte che lo conferma (libro, articolo, sito):"),
    );
    format!(
        "{ISSUES_URL}/new?title={}&body={}",
        encode(&title),
        encode(&text)
    )
}

/// "Segnalazioni e correzioni" in Altro.
pub fn card(ui: &mut Ui, app: &AppState) {
    widgets::body_text(
        ui,
        t("Hai trovato un errore in un nome, in una descrizione o in un modello 3D, oppure un malfunzionamento? Scrivilo nella pagina delle segnalazioni del progetto su GitHub. Serve un account gratuito e quello che scrivi è pubblico: non inserire dati personali o sanitari."),
    );
    ui.add_space(space::S);
    widgets::body_text(
        ui,
        t("Aiuta indicare: la struttura e il lato, il corpo maschile o femminile, che cosa andrebbe corretto e la fonte che lo conferma. Dalla scheda di una struttura, «Segnala un errore» compila già nome e versione."),
    );
    ui.add_space(space::M);
    let open = |ui: &Ui, url: String| ui.ctx().open_url(egui::OpenUrl::new_tab(url));
    if widgets::action_button(
        ui,
        icon::ARROW_SQUARE_OUT,
        t("Nuova segnalazione"),
        ButtonKind::Tonal,
        None,
    )
    .clicked()
    {
        open(ui, new_report_url(app, None));
    }
    ui.add_space(space::S);
    if widgets::action_button(
        ui,
        icon::ARROW_SQUARE_OUT,
        t("Segnalazioni già inviate"),
        ButtonKind::Ghost,
        None,
    )
    .clicked()
    {
        open(ui, ISSUES_URL.to_owned());
    }
    ui.add_space(space::S);
    widgets::caption(ui, ISSUES_URL);
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::state::tests::state as app;
    use atlante_core::StructureId;

    fn sample() -> Structure {
        let mut s = app().content.structure(StructureId(0)).unwrap().clone();
        s.name_la = "Os".into();
        (s.desc_it, s.desc_source) = (Some("testo".into()), Some("fonte".into()));
        (s.desc_en, s.desc_source_en) = (Some("text".into()), Some("source".into()));
        s
    }

    #[test]
    fn each_description_shows_its_own_source() {
        let mut s = sample();
        let show = |l, s: &Structure| {
            description(l, s).map(|d| (d.text.to_owned(), d.source.unwrap().to_owned()))
        };
        let it = Some(("testo".to_owned(), "fonte".to_owned()));
        let en = Some(("text".to_owned(), "source".to_owned()));
        assert_eq!(
            (show(Lang::It, &s), show(Lang::En, &s)),
            (it.clone(), en.clone())
        );
        s.desc_it = Some("  ".into());
        assert_eq!(show(Lang::It, &s), en);
        s.desc_en = None;
        assert!(description(Lang::En, &s).is_none());
        s.desc_it = Some("testo".into());
        assert_eq!(show(Lang::En, &s), it);
    }

    #[test]
    fn the_copy_has_names_text_and_source() {
        let a = app();
        let s = sample();
        let text = clipboard_text(&a, &s);
        let (name, _) = a.names(&s);
        assert!(text.starts_with(&format!("{name}\nOs\n\n")), "{text}");
        assert!(text.ends_with("testo\n\nFonte: fonte"), "{text}");
    }

    #[test]
    fn report_page_is_filled_in() {
        let a = app();
        let url = new_report_url(&a, Some(&sample()));
        assert!(
            url.starts_with("https://github.com/inalto/atlante/issues/new?title=Correzione%3A%20")
        );
        assert!(url.contains(env!("CARGO_PKG_VERSION")));
        let query = url.split_once('?').unwrap().1;
        assert!(query
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"-._~%=&".contains(&b)));
    }
}

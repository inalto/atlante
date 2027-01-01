//! Altro — Impostazioni, Glossario, Crediti e licenze.
//!
//! Settings change through `Action`s (applied at once). The glossary filter
//! and the text-scale preview live in this screen's own slot
//! ([`MoreState`]); the slot is taken out for the frame so the borrows of
//! `app` stay simple. The "Informazioni" block is at the end of
//! Impostazioni, since the shell's `MoreTab` has only three segments.

use crate::actions::Action;
use crate::settings::{DescLang, NameLang, Settings};
use crate::state::{AppState, MoreTab};
use crate::theme::{self, radius, space, TextSize, ThemePref, Tokens, Weight};
use crate::widgets;
use atlante_core::search::normalize;
use atlante_core::GlossaryEntry;
use egui::{CornerRadius, FontFamily, FontId, Frame, Label, Margin, RichText, Slider, Stroke, Ui};
use egui_phosphor::regular as icon;

/// Per-screen state of Altro (kept in `app.slots`).
#[derive(Default)]
pub struct MoreState {
    /// Slider position while the user drags it; `None` follows the settings.
    scale_drag: Option<f32>,
    /// Glossary search text (accents ignored when filtering).
    glossary_query: String,
    /// Which licence texts are expanded in Crediti (see [`LICENCES`]).
    licence_open: [bool; LICENCES.len()],
    /// The licence texts, reflowed once for wrapped display.
    licence_text: Option<[String; LICENCES.len()]>,
    /// Publisher's logo and whether it is the one for the dark theme.
    logo: Option<(bool, egui::TextureHandle)>,
    /// Screenshot hook already applied (see [`licence_section`]).
    shot_hook_done: bool,
}

/// Full texts of the SIL Open Font Licence of the bundled fonts: they
/// ship inside the app (the OFL requires the licence to accompany the
/// font software), shown in Altro > Crediti.
const OFL_INTER: &str = include_str!("../../../../assets/fonts/Inter-OFL.txt");
const OFL_SERIF: &str = include_str!("../../../../assets/fonts/SourceSerif4-OFL.txt");
/// Licence of the app's own code: phones have no file beside the program,
/// so the copy the GPL asks for travels inside it.
const GPL: &str = include_str!("../../../../LICENSE");

/// Name, licence and full text of each expandable entry in Crediti.
const LICENCES: [(&str, &str, &str); 3] = [
    ("Inter", "SIL Open Font License 1.1", OFL_INTER),
    ("Source Serif 4", "SIL Open Font License 1.1", OFL_SERIF),
    (
        "Atlante",
        "GNU General Public License, versione 3 (in inglese)",
        GPL,
    ),
];
const LICENCE_FONTS: std::ops::Range<usize> = 0..2;
const LICENCE_APP: std::ops::Range<usize> = 2..3;

const SOURCE_URL: &str = "https://github.com/inalto/atlante";

/// Joins the hard-wrapped lines of a licence text into paragraphs (a new
/// line starts at a blank line or at a numbered clause "1)") so it wraps to
/// the width of the screen; dashed rulers are dropped.
fn reflow(text: &str) -> String {
    let mut out = String::new();
    let mut line = String::new();
    let flush = |out: &mut String, line: &mut String| {
        if !line.is_empty() {
            out.push_str(line);
            out.push('\n');
            line.clear();
        }
    };
    for raw in text.lines() {
        let l = raw.trim();
        let numbered = l.split_once(')').is_some_and(|(n, _)| {
            !n.is_empty() && n.len() <= 2 && n.chars().all(|c| c.is_ascii_digit())
        });
        // Section titles ("PREAMBLE", "PERMISSION AND CONDITIONS") stand alone.
        let heading = l.len() <= 40
            && l.chars().any(|c| c.is_alphabetic())
            && !l.chars().any(|c| c.is_lowercase());
        if heading {
            flush(&mut out, &mut line);
            if !out.is_empty() && !out.ends_with("\n\n") {
                out.push('\n');
            }
            out.push_str(l);
            out.push('\n');
            continue;
        }
        if l.is_empty() || l.chars().all(|c| c == '-') {
            flush(&mut out, &mut line);
            if !out.ends_with("\n\n") && !out.is_empty() {
                out.push('\n');
            }
        } else {
            if numbered {
                flush(&mut out, &mut line);
            }
            if !line.is_empty() {
                line.push(' ');
            }
            line.push_str(l);
        }
    }
    flush(&mut out, &mut line);
    out.trim_end().to_owned()
}

const ORDER_THEMES: [ThemePref; 3] = [ThemePref::Light, ThemePref::Dark, ThemePref::System];
const ORDER_NAMES: [NameLang; 3] = [NameLang::It, NameLang::La, NameLang::En];
const ORDER_DESCS: [DescLang; 3] = [DescLang::It, DescLang::En, DescLang::Both];

/// Caption under "Qualità 3D": the change applies live; while the scene is
/// being rebuilt it says how far along it is.
fn lod_caption(reload: Option<f32>) -> String {
    const BASE: &str = "Alta: massimo dettaglio. Leggera: più rapida sui telefoni meno potenti. \
                        Il cambio si applica subito.";
    match reload {
        Some(p) => format!(
            "{BASE} Aggiornamento in corso: {} %.",
            (p.clamp(0.0, 1.0) * 100.0).round() as u32
        ),
        None => BASE.to_owned(),
    }
}

/// Whether the pack's credits already name the Phosphor icons.
fn has_phosphor_credit(credits: &[atlante_core::Credit]) -> bool {
    credits
        .iter()
        .any(|c| c.name.to_lowercase().contains("phosphor"))
}

/// One-of-N choice as a segmented control (the same component as the tabs
/// of Sfoglia and Studio; it stacks its segments when the labels do not
/// fit on one row). Returns the value picked this frame, if it changed.
fn choice<T: Copy + PartialEq>(ui: &mut Ui, current: T, options: &[(T, &str)]) -> Option<T> {
    let labels: Vec<&str> = options.iter().map(|(_, l)| *l).collect();
    let mut i = options.iter().position(|(v, _)| *v == current).unwrap_or(0);
    if widgets::segmented(ui, &mut i, &labels) {
        options.get(i).map(|(v, _)| *v)
    } else {
        None
    }
}

pub fn ui(ui: &mut Ui, app: &mut AppState) {
    widgets::screen_title(ui, "Altro");
    let tabs = [
        (MoreTab::Impostazioni, "Impostazioni"),
        (MoreTab::Glossario, "Glossario"),
        (MoreTab::Crediti, "Crediti"),
    ];
    if let Some(tab) = choice(ui, app.ui.more_tab, &tabs) {
        app.ui.more_tab = tab;
    }
    ui.add_space(space::S);

    let mut st = std::mem::take(app.slots.get::<MoreState>());
    match app.ui.more_tab {
        MoreTab::Impostazioni => settings_tab(ui, app, &mut st),
        MoreTab::Glossario => glossary_tab(ui, app, &mut st),
        MoreTab::Crediti => credits_tab(ui, app, &mut st),
    }
    *app.slots.get::<MoreState>() = st;
}

// ------------------------------------------------------------ impostazioni

fn settings_tab(ui: &mut Ui, app: &mut AppState, st: &mut MoreState) {
    egui::ScrollArea::vertical()
        .id_salt("altro-impostazioni")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());

            widgets::section_header(ui, "Aspetto");
            widgets::card(ui, |ui| {
                field_label(ui, "Tema");
                ui.add_space(space::S);
                let options = ORDER_THEMES.map(|t| (t, t.label_it()));
                if let Some(theme) = choice(ui, app.settings.theme, &options) {
                    app.apply(Action::SetTheme(theme));
                }
            });

            widgets::section_header(ui, "Testo");
            widgets::card(ui, |ui| text_scale(ui, app, st));

            widgets::section_header(ui, "Movimento e comandi");
            widgets::card(ui, |ui| {
                let mut reduce = app.settings.reduce_motion;
                if widgets::switch_row(
                    ui,
                    "Riduci animazioni",
                    Some("Niente scorrimenti animati di fogli e transizioni della camera."),
                    &mut reduce,
                ) {
                    app.apply(Action::SetReduceMotion(reduce));
                }
                let mut left = app.settings.left_handed;
                if widgets::switch_row(
                    ui,
                    "Mano sinistra",
                    Some("Sposta i pulsanti flottanti sul lato sinistro."),
                    &mut left,
                ) {
                    app.apply(Action::SetLeftHanded(left));
                }
            });

            if app.all.has_bodies() {
                widgets::section_header(ui, "Corpo");
                widgets::card(ui, |ui| crate::viewport::body_choice(ui, app));
            }

            widgets::section_header(ui, "Nomi");
            widgets::card(ui, |ui| {
                field_label(ui, "Lingua dei nomi");
                ui.add_space(space::S);
                let options = ORDER_NAMES.map(|l| (l, l.label_it()));
                if let Some(lang) = choice(ui, app.settings.name_lang, &options) {
                    app.apply(Action::SetNameLang(lang));
                }
                ui.add_space(space::S);
                widgets::caption(
                    ui,
                    "Il nome scelto compare per primo. Sotto c'è quello latino o, se hai scelto il latino, quello italiano. Menu e pulsanti restano in italiano.",
                );
            });

            widgets::section_header(ui, "Descrizioni");
            widgets::card(ui, |ui| {
                field_label(ui, "Lingua delle descrizioni");
                ui.add_space(space::S);
                let options = ORDER_DESCS.map(|l| (l, l.label_it()));
                if let Some(d) = choice(ui, app.settings.desc_lang, &options) {
                    app.apply(Action::SetDescLang(d));
                }
                ui.add_space(space::S);
                widgets::caption(
                    ui,
                    "Se un testo manca nella lingua scelta, compare nell'altra. Nelle schede che li hanno entrambi puoi cambiare anche da lì.",
                );
            });

            widgets::section_header(ui, "Grafica 3D");
            widgets::card(ui, |ui| {
                field_label(ui, "Aspetto dei tessuti");
                ui.add_space(space::S);
                let options = [
                    (None, "Automatico"),
                    (Some(true), "Realistico"),
                    (Some(false), "Semplice"),
                ];
                if let Some(real) = choice(ui, app.settings.realistic, &options) {
                    app.apply(Action::SetRealistic(real));
                }
                ui.add_space(space::S);
                widgets::caption(
                    ui,
                    "Realistico: fibre, rilievo e riflessi. Semplice: tinte piatte per sistema, più leggero. Automatico: realistico sul computer, semplice su telefono e tablet.",
                );
                ui.add_space(space::M);
                field_label(ui, "Qualità 3D");
                ui.add_space(space::S);
                let options = [
                    (None, "Automatica"),
                    (Some(0), "Alta"),
                    (Some(1), "Leggera"),
                ];
                if let Some(lod) = choice(ui, app.settings.lod, &options) {
                    app.apply(Action::SetLod(lod));
                }
                ui.add_space(space::S);
                widgets::caption(ui, &lod_caption(app.lod_reload));
            });

            if crate::update::SUPPORTED {
                widgets::section_header(ui, "Aggiornamenti");
                widgets::card(ui, |ui| crate::update::settings_card(ui, app));
            }

            widgets::section_header(ui, "Informazioni");
            widgets::card(ui, |ui| {
                let tk = theme::tokens(ui.ctx());
                ui.add(
                    Label::new(
                        RichText::new("Atlante")
                            .font(tk.title_font(TextSize::Headline))
                            .color(tk.pal.text),
                    )
                    .wrap(),
                );
                widgets::caption(
                    ui,
                    &format!("Versione {}", env!("CARGO_PKG_VERSION")),
                );
                ui.add_space(space::S);
                widgets::caption(
                    ui,
                    "Atlante di anatomia umana, muscoli e cinesiologia, con dati aperti.",
                );
                ui.add_space(space::S);
                widgets::body_text(
                    ui,
                    "Atlante è uno strumento didattico. Non è un dispositivo medico e \
                     non sostituisce il parere di un medico o di un altro professionista \
                     sanitario.",
                );
                ui.add_space(space::L);
                publisher(ui, &tk, st);
            });
            ui.add_space(space::XL);
        });
}

const PUBLISHER_URL: &str = "https://martini-multimedia.net/";
/// Logo from the publisher's site (`assets/branding/*.svg`), drawn at three
/// times the size it has here: for light and for dark cards.
const PUBLISHER_LOGO: [&[u8]; 2] = [
    include_bytes!("../../../../assets/branding/martini-multimedia.png"),
    include_bytes!("../../../../assets/branding/martini-multimedia-white.png"),
];

fn decode_png(bytes: &[u8]) -> Option<egui::ColorImage> {
    let mut r = png::Decoder::new(std::io::Cursor::new(bytes))
        .read_info()
        .ok()?;
    let mut buf = vec![0; r.output_buffer_size()?];
    let i = r.next_frame(&mut buf).ok()?;
    (i.color_type == png::ColorType::Rgba).then(|| {
        egui::ColorImage::from_rgba_unmultiplied(
            [i.width as usize, i.height as usize],
            &buf[..i.buffer_size()],
        )
    })
}

/// Who publishes the app: logo, company and link to the site.
fn publisher(ui: &mut Ui, tk: &Tokens, st: &mut MoreState) {
    let dark = tk.pal.dark;
    if st.logo.as_ref().is_none_or(|(d, _)| *d != dark) {
        st.logo = decode_png(PUBLISHER_LOGO[dark as usize]).map(|i| {
            (
                dark,
                ui.ctx()
                    .load_texture("martini-multimedia", i, egui::TextureOptions::LINEAR),
            )
        });
    }
    if let Some((_, t)) = &st.logo {
        let size = t.resolution_vec2();
        let w = (ui.available_width()).min(size.x / 3.0);
        ui.add(
            egui::Image::new((t.id(), egui::vec2(w, w * size.y / size.x)))
                .alt_text("Martini Multimedia"),
        );
        ui.add_space(space::S);
    }
    widgets::body_text(ui, "Martini Multimedia s.a.s.");
    ui.add_space(space::S);
    let label = "martini-multimedia.net";
    if widgets::action_button(
        ui,
        icon::ARROW_SQUARE_OUT,
        label,
        widgets::ButtonKind::Ghost,
        None,
    )
    .clicked()
    {
        ui.ctx().open_url(egui::OpenUrl::new_tab(PUBLISHER_URL));
    }
}

/// Text-scale slider (85 %–200 %) with a live sample. The UI itself
/// changes when the user releases the slider, so the slider does not
/// jump under the finger while dragging.
fn text_scale(ui: &mut Ui, app: &mut AppState, st: &mut MoreState) {
    let tk = theme::tokens(ui.ctx());
    let committed = app.settings.text_scale;
    let mut value = st.scale_drag.unwrap_or(committed);

    field_label(ui, "Dimensione testo");
    ui.add_space(space::XS);
    let resp = ui
        .scope(|ui| {
            ui.spacing_mut().interact_size.y = widgets::target(ui);
            // Room for the value ("200 %") beside the rail at any text scale.
            let reserve = 64.0 * tk.text_scale + 24.0;
            ui.spacing_mut().slider_width = (ui.available_width() - reserve).max(96.0);
            // The unfilled part of the rail must stand out on card surfaces.
            ui.visuals_mut().widgets.inactive.bg_fill = tk.pal.border;
            ui.add(
                Slider::new(
                    &mut value,
                    Settings::MIN_TEXT_SCALE..=Settings::MAX_TEXT_SCALE,
                )
                .step_by(0.05)
                .custom_formatter(|v, _| format!("{:.0} %", v * 100.0)),
            )
        })
        .inner;

    if resp.dragged() {
        st.scale_drag = Some(value);
    } else {
        st.scale_drag = None;
        if (resp.drag_stopped() || resp.changed()) && (value - committed).abs() > 1e-4 {
            app.apply(Action::SetTextScale(value));
        }
    }

    ui.add_space(space::M);
    preview(ui, &tk, value);
}

/// Sample text at the scale being dragged (independent of the global scale).
fn preview(ui: &mut Ui, tk: &Tokens, scale: f32) {
    Frame::new()
        .fill(tk.pal.bg1)
        .stroke(Stroke::new(1.0, tk.pal.divider))
        .corner_radius(CornerRadius::same(radius::CONTROL))
        .inner_margin(Margin::same(space::M as i8))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            widgets::caption(ui, "Anteprima");
            ui.add_space(space::XS);
            let medium = FontId::new(
                TextSize::BodyLarge.points() * scale,
                FontFamily::Name(theme::family::MEDIUM.into()),
            );
            let latin = FontId::new(
                TextSize::BodyLarge.points() * scale,
                FontFamily::Name(theme::family::SERIF_ITALIC.into()),
            );
            let body = FontId::new(TextSize::Body.points() * scale, FontFamily::Proportional);
            ui.add(
                Label::new(
                    RichText::new("Bicipite brachiale")
                        .font(medium)
                        .color(tk.pal.text),
                )
                .wrap(),
            );
            ui.add(
                Label::new(
                    RichText::new("Biceps brachii")
                        .font(latin)
                        .color(tk.pal.text2),
                )
                .wrap(),
            );
            ui.add_space(space::XS);
            ui.add(
                Label::new(
                    RichText::new("Il testo delle schede si adatta alla dimensione scelta.")
                        .font(body)
                        .color(tk.pal.text),
                )
                .wrap(),
            );
        });
}

fn field_label(ui: &mut Ui, text: &str) {
    let tk = theme::tokens(ui.ctx());
    ui.add(
        Label::new(
            RichText::new(text)
                .font(tk.font(TextSize::Body, Weight::SemiBold))
                .color(tk.pal.text),
        )
        .wrap(),
    );
}

// --------------------------------------------------------------- glossario

fn glossary_tab(ui: &mut Ui, app: &mut AppState, st: &mut MoreState) {
    search_field(ui, &mut st.glossary_query, "Cerca un termine");
    ui.add_space(space::S);

    let content = app.content.clone();
    let query = normalize(&st.glossary_query);
    let mut items: Vec<(String, &GlossaryEntry)> = content
        .glossary
        .iter()
        .map(|g| (normalize(&g.term_it), g))
        .filter(|(term, g)| {
            query.is_empty() || term.contains(&query) || normalize(&g.def_it).contains(&query)
        })
        .collect();
    items.sort_by(|a, b| a.0.cmp(&b.0));

    let count = items.len();
    widgets::caption(
        ui,
        &if count == 1 {
            "1 termine".to_owned()
        } else {
            format!("{count} termini")
        },
    );

    egui::ScrollArea::vertical()
        .id_salt("altro-glossario")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            if items.is_empty() {
                widgets::empty_state(
                    ui,
                    icon::MAGNIFYING_GLASS,
                    "Nessun termine trovato",
                    "Prova con un'altra parola: il filtro ignora gli accenti.",
                );
                return;
            }
            let mut letter: Option<char> = None;
            for (term, entry) in &items {
                let first = term
                    .chars()
                    .next()
                    .map(|c| c.to_ascii_uppercase())
                    .filter(|c| c.is_ascii_alphabetic())
                    .unwrap_or('#');
                if letter != Some(first) {
                    widgets::section_header(ui, &first.to_string());
                    letter = Some(first);
                }
                glossary_entry(ui, entry);
            }
            ui.add_space(space::XL);
        });
}

fn glossary_entry(ui: &mut Ui, entry: &GlossaryEntry) {
    let tk = theme::tokens(ui.ctx());
    ui.add(
        Label::new(
            RichText::new(&entry.term_it)
                .font(tk.font(TextSize::BodyLarge, Weight::SemiBold))
                .color(tk.pal.text),
        )
        .wrap(),
    );
    ui.add(
        Label::new(
            RichText::new(&entry.def_it)
                .font(tk.font(TextSize::Body, Weight::Regular))
                .line_height(Some(TextSize::Body.line_height() * tk.text_scale))
                .color(tk.pal.text2),
        )
        .wrap(),
    );
    ui.add_space(space::M);
}

/// Search field: magnifier, text, full-width, one touch target high.
fn search_field(ui: &mut Ui, query: &mut String, hint: &str) {
    let tk = theme::tokens(ui.ctx());
    Frame::new()
        .fill(tk.pal.bg2)
        .stroke(Stroke::new(1.0, tk.pal.border))
        .corner_radius(CornerRadius::same(radius::CONTROL))
        .inner_margin(Margin::symmetric(space::M as i8, 0))
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            ui.horizontal(|ui| {
                ui.set_min_height(widgets::target(ui));
                ui.label(
                    RichText::new(icon::MAGNIFYING_GLASS)
                        .font(tk.icon_font(20.0))
                        .color(tk.pal.text2),
                );
                ui.add(
                    egui::TextEdit::singleline(query)
                        .hint_text(hint)
                        .frame(Frame::new())
                        .font(tk.font(TextSize::BodyLarge, Weight::Regular))
                        .align(egui::Align2::LEFT_CENTER)
                        .min_size(egui::vec2(0.0, widgets::target(ui)))
                        .desired_width(ui.available_width()),
                );
            });
        });
}

// ----------------------------------------------------------------- crediti

fn credits_tab(ui: &mut Ui, app: &mut AppState, st: &mut MoreState) {
    let content = app.content.clone();
    egui::ScrollArea::vertical()
        .id_salt("altro-crediti")
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());

            widgets::section_header(ui, "Dati aperti");
            widgets::card(ui, |ui| {
                widgets::body_text(
                    ui,
                    "Atlante usa solo dati a licenza aperta. Ogni fonte è elencata qui \
                     con licenza e attribuzione.",
                );
                ui.add_space(space::S);
                widgets::body_text(
                    ui,
                    "Il pack dei dati anatomici (atlante.pack) è distribuito con licenza \
                     CC BY-SA 4.0. Il codice dell'applicazione ha una licenza propria.",
                );
                ui.add_space(space::S);
                widgets::body_text(
                    ui,
                    "Le descrizioni tratte da Wikipedia sono attribuite in ciascuna scheda.",
                );
            });

            widgets::section_header(ui, "Fonti");
            if content.credits.is_empty() {
                widgets::caption(ui, "L'elenco delle fonti non è incluso in questa build.");
                ui.add_space(space::M);
            }
            for c in &content.credits {
                credit_card(ui, &c.name, &c.license, &c.attribution, &c.url);
            }
            // The icons belong to the app, not the pack: credited here too
            // when an older pack does not list them.
            if !has_phosphor_credit(&content.credits) {
                credit_card(
                    ui,
                    "Icone Phosphor",
                    "MIT",
                    "Icone Phosphor, © Phosphor Icons, distribuite con licenza MIT.",
                    "https://phosphoricons.com",
                );
            }

            widgets::section_header(ui, "Codice dell'applicazione");
            widgets::card(ui, |ui| {
                widgets::body_text(
                    ui,
                    "Copyright © 2026 Martini Multimedia s.a.s. Atlante è software libero: \
                     puoi usarlo, studiarlo, modificarlo e ridistribuirlo secondo la GNU \
                     General Public License, versione 3 o, a tua scelta, successiva.",
                );
                ui.add_space(space::S);
                widgets::body_text(
                    ui,
                    "È distribuito senza alcuna garanzia, nei limiti consentiti dalla legge. \
                     Il codice sorgente è pubblico:",
                );
                ui.add_space(space::S);
                link_row(ui, SOURCE_URL);
            });
            ui.add_space(space::S);
            licence_section(ui, st, LICENCE_APP);

            widgets::section_header(ui, "Licenze dei caratteri");
            widgets::card(ui, |ui| {
                widgets::body_text(
                    ui,
                    "Inter e Source Serif 4 sono distribuiti con licenza SIL Open Font \
                     License 1.1, che consente uso, copia e ridistribuzione con le \
                     condizioni del testo ufficiale.",
                );
                ui.add_space(space::S);
                link_row(ui, "https://openfontlicense.org");
            });
            ui.add_space(space::S);
            licence_section(ui, st, LICENCE_FONTS);
            ui.add_space(space::XL);
        });
}

/// Expandable full licence texts: the given entries of [`LICENCES`].
fn licence_section(ui: &mut Ui, st: &mut MoreState, entries: std::ops::Range<usize>) {
    let tk = theme::tokens(ui.ctx());
    let texts = st
        .licence_text
        .get_or_insert_with(|| LICENCES.map(|(_, _, text)| reflow(text)));
    // Screenshot hook (like ATLANTE_SFOGLIA), on the first frame:
    // ATLANTE_CREDITI=licenze opens the first font licence, =gpl the app's.
    let first = entries.start;
    let hook = if entries == LICENCE_APP {
        "gpl"
    } else {
        "licenze"
    };
    let mut scroll_here = false;
    if !st.shot_hook_done && std::env::var("ATLANTE_CREDITI").is_ok_and(|v| v.contains(hook)) {
        st.shot_hook_done = true;
        st.licence_open[first] = true;
        scroll_here = true;
    }
    for i in entries {
        let (name, licence, _) = LICENCES[i];
        let open = st.licence_open[i];
        if scroll_here && i == first {
            ui.scroll_to_cursor(Some(egui::Align::Min));
        }
        let title = format!("{name}: testo completo della licenza");
        let r = widgets::list_row(
            ui,
            widgets::RowSpec {
                dot: None,
                icon: Some(icon::FILE_TEXT),
                icon_color: None,
                title: &title,
                subtitle: Some(licence),
                subtitle_latin: false,
                trailing: Some(if open {
                    icon::CARET_UP
                } else {
                    icon::CARET_DOWN
                }),
                selected: open,
            },
        );
        if r.clicked() {
            st.licence_open[i] = !open;
        }
        if open {
            ui.add_space(space::XS);
            widgets::card(ui, |ui| {
                ui.add(
                    Label::new(
                        RichText::new(&texts[i])
                            .font(tk.font(TextSize::Caption, Weight::Regular))
                            .line_height(Some(
                                TextSize::Caption.line_height() * tk.text_scale * 1.1,
                            ))
                            .color(tk.pal.text),
                    )
                    .wrap(),
                );
            });
            ui.add_space(space::S);
        }
    }
}

fn credit_card(ui: &mut Ui, name: &str, license: &str, attribution: &str, url: &str) {
    let tk = theme::tokens(ui.ctx());
    widgets::card(ui, |ui| {
        ui.add(
            Label::new(
                RichText::new(name)
                    .font(tk.title_font(TextSize::Title))
                    .color(tk.pal.text),
            )
            .wrap(),
        );
        widgets::caption(ui, &format!("Dati aperti: {name}, licenza {license}."));
        if !attribution.is_empty() {
            ui.add_space(space::XS);
            widgets::body_text(ui, attribution);
        }
        if !url.is_empty() {
            ui.add_space(space::XS);
            link_row(ui, url);
        }
    });
    ui.add_space(space::M);
}

/// Tappable URL: wraps like text and is at least one touch target high
/// (the whole block is the hit area, not just the glyphs).
fn link_row(ui: &mut Ui, url: &str) {
    let tk = theme::tokens(ui.ctx());
    let galley = ui.painter().layout(
        url.to_owned(),
        tk.font(TextSize::Body, Weight::Medium),
        tk.pal.accent,
        ui.available_width(),
    );
    let h = (galley.size().y + space::S).max(widgets::target(ui));
    let (rect, resp) =
        ui.allocate_exact_size(egui::vec2(ui.available_width(), h), egui::Sense::click());
    let top = rect.center().y - galley.size().y / 2.0;
    let color = if resp.hovered() {
        tk.pal.text
    } else {
        tk.pal.accent
    };
    // Underline of each line, so the link is not only a colour.
    let p = ui.painter();
    for row in &galley.rows {
        let y = top + row.rect().bottom() - 1.0;
        p.hline(
            rect.left() + row.rect().left()..=rect.left() + row.rect().right(),
            y,
            Stroke::new(1.0, color),
        );
    }
    p.galley_with_override_text_color(egui::pos2(rect.left(), top), galley, color);
    if resp
        .on_hover_cursor(egui::CursorIcon::PointingHand)
        .clicked()
    {
        ui.ctx().open_url(egui::OpenUrl::new_tab(url));
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn licence_texts_ship_in_the_app() {
        for t in [OFL_INTER, OFL_SERIF] {
            assert!(t.contains("SIL OPEN FONT LICENSE Version 1.1"));
            assert!(t.contains("PERMISSION"));
            assert!(t.len() > 4000, "the whole text, not an excerpt");
        }
        assert!(OFL_INTER.contains("Inter Project Authors"));
        assert!(OFL_SERIF.contains("Source"));
        assert!(GPL.contains("GNU GENERAL PUBLIC LICENSE"));
        assert!(GPL.contains("Version 3, 29 June 2007"));
        assert!(GPL.contains("END OF TERMS AND CONDITIONS"));
    }

    #[test]
    fn lod_caption_says_the_change_is_live() {
        let idle = lod_caption(None);
        assert!(idle.contains("si applica subito"));
        assert!(!idle.contains("prossimo avvio"));
        assert!(lod_caption(Some(0.42)).ends_with("Aggiornamento in corso: 42 %."));
        assert!(lod_caption(Some(7.0)).contains("100 %"));
    }

    #[test]
    fn phosphor_is_credited_once() {
        let c = |name: &str| atlante_core::Credit {
            name: name.to_owned(),
            license: "MIT".to_owned(),
            url: String::new(),
            attribution: String::new(),
        };
        assert!(has_phosphor_credit(&[c("Z-Anatomy"), c("Phosphor Icons")]));
        assert!(!has_phosphor_credit(&[c("Z-Anatomy")]));
    }

    #[test]
    fn reflow_joins_wrapped_lines_and_keeps_clauses() {
        let r = reflow(OFL_INTER);
        assert!(r.lines().all(|l| !l.starts_with("---")));
        // Paragraph lines are joined: far fewer lines than the source.
        assert!(r.lines().count() < OFL_INTER.lines().count());
        // Numbered clauses stay on their own line.
        assert!(
            r.lines().any(|l| l == "PREAMBLE"),
            "titles stay on their own line"
        );
        assert!(r
            .lines()
            .any(|l| l.starts_with("1) Neither the Font Software")));
        assert!(r.lines().any(|l| l.starts_with("5) The Font Software")));
        // No words lost.
        let words = |t: &str| {
            t.split_whitespace()
                .filter(|w| !w.chars().all(|c| c == '-'))
                .count()
        };
        assert_eq!(words(&r), words(OFL_INTER));
        assert_eq!(words(&reflow(GPL)), words(GPL));
    }
}

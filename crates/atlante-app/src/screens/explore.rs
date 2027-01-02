//! Esplora — the structure card shown over the 3D view (bottom sheet,
//! side sheet, side panel or right pane depending on the size class).

use super::{host, HostKind};
use crate::actions::Action;
use crate::i18n::{t, tf};
use crate::report;
use crate::state::AppState;
use crate::theme::{self, space, TextSize, Tokens, Weight};
use crate::widgets::{self, ButtonKind, RowSpec};
use atlante_core::{normalize_key, Role, Side, Structure, StructureId, System};
use egui::{vec2, RichText, Ui};
use egui_phosphor::regular as icon;

pub fn ui(ui: &mut Ui, app: &mut AppState) {
    let epoch = app.ui.detail_epoch;
    egui::ScrollArea::vertical()
        .id_salt(("explore-detail", epoch))
        .auto_shrink([false, false])
        .show(ui, |ui| {
            ui.set_width(ui.available_width());
            if app.movement.is_some() && app.selection.is_empty() {
                movement_card(ui, app);
            }
            match app.primary_selection() {
                Some(id) => detail(ui, app, id),
                None if app.movement.is_none() => empty(ui, app),
                None => {}
            }
            ui.add_space(space::XL);
        });
}

fn empty(ui: &mut Ui, app: &mut AppState) {
    let compact_peek =
        host(ui.ctx()).kind == HostKind::Sheet && app.ui.sheet == crate::state::SheetDetent::Peek;
    let tk = theme::tokens(ui.ctx());
    if compact_peek {
        // One line fits in the peek height.
        ui.horizontal(|ui| {
            ui.label(
                RichText::new(icon::HAND_TAP)
                    .font(tk.icon_font(20.0))
                    .color(tk.pal.accent),
            );
            ui.add(
                egui::Label::new(
                    RichText::new(t("Tocca una struttura per vedere la scheda."))
                        .font(tk.font(TextSize::Body, Weight::Medium))
                        .color(tk.pal.text2),
                )
                .wrap(),
            );
        });
        return;
    }
    let title_text = t("Tocca una struttura per vedere la scheda.");
    let body = t("Trascina per ruotare il modello, pizzica o usa la rotella per ingrandire. Da Cerca e Sfoglia puoi aprire qualunque struttura.");
    if matches!(host(ui.ctx()).kind, HostKind::Sheet | HostKind::SideSheet) {
        // Small hosts: a compact header so the system toggles stay above
        // the fold of the half-height sheet.
        ui.add_space(space::XS);
        let lead = 28.0 * tk.icon_scale();
        let title = ui.painter().layout(
            title_text.to_owned(),
            tk.font(TextSize::BodyLarge, Weight::SemiBold),
            tk.pal.text,
            (ui.available_width() - lead - space::S).max(60.0),
        );
        let (r, _) = ui.allocate_exact_size(
            vec2(ui.available_width(), title.size().y.max(lead)),
            egui::Sense::hover(),
        );
        widgets::paint_icon(
            ui.painter(),
            r.left() + lead / 2.0,
            // Centred on the first line of the title.
            r.top() + title.size().y / title.rows.len().max(1) as f32 / 2.0,
            icon::HAND_TAP,
            tk.icon_font(22.0),
            tk.pal.accent,
        );
        ui.painter().galley(
            egui::pos2(
                r.left() + lead + space::S,
                r.center().y - title.size().y / 2.0,
            ),
            title,
            tk.pal.text,
        );
        widgets::body_text(ui, body);
    } else {
        widgets::empty_state(ui, icon::HAND_TAP, title_text, body);
    }
    let tk = theme::tokens(ui.ctx());
    widgets::section_header(ui, t("Sistemi visibili"));
    let mut toggled = None;
    widgets::wrap_row(ui, |ui| {
        for s in System::ALL {
            let on = app.vis.system_on(s);
            if widgets::toggle_chip(ui, t(s.name_it()), tk.system_color(s), on)
                .on_hover_text(if on {
                    t("Nascondi questo sistema")
                } else {
                    t("Mostra questo sistema")
                })
                .clicked()
            {
                toggled = Some((s, !on));
            }
        }
    });
    if let Some((s, on)) = toggled {
        app.apply(Action::SetSystem(s, on));
    }
}

/// The two names, a favourite star and the chips.
fn header(ui: &mut Ui, app: &mut AppState, s: &Structure, tk: &Tokens) {
    let (primary, secondary) = app.names(s);
    let fav = app.is_favorite(s.id);
    let star_w = widgets::target(ui);
    ui.horizontal_top(|ui| {
        let w = (ui.available_width() - star_w - space::S).max(80.0);
        ui.vertical(|ui| {
            ui.set_width(w);
            ui.add(
                egui::Label::new(
                    RichText::new(&primary)
                        .font(tk.title_font(TextSize::Headline))
                        .color(tk.pal.text),
                )
                .wrap(),
            );
            if !secondary.is_empty() {
                widgets::latin_label(ui, &secondary, TextSize::BodyLarge);
            }
        });
        let (star_icon, tip) = if fav {
            (icon::STAR, t("Rimuovi dai preferiti"))
        } else {
            (icon::STAR, t("Aggiungi ai preferiti"))
        };
        let (rect, resp) = ui.allocate_exact_size(vec2(star_w, star_w), egui::Sense::click());
        let bg = if resp.hovered() {
            tk.pal.bg2
        } else {
            egui::Color32::TRANSPARENT
        };
        ui.painter()
            .rect_filled(rect, egui::CornerRadius::same(theme::radius::CONTROL), bg);
        let font = if fav {
            tk.icon_fill_font(24.0)
        } else {
            tk.icon_font(24.0)
        };
        ui.painter().text(
            rect.center(),
            egui::Align2::CENTER_CENTER,
            star_icon,
            font,
            if fav { tk.pal.selection } else { tk.pal.text2 },
        );
        if resp.on_hover_text(tip).clicked() {
            app.apply(Action::ToggleFavorite(s.id));
        }
    });
    ui.add_space(space::S);
    let content = app.content.clone();
    widgets::wrap_row(ui, |ui| {
        widgets::system_chip(ui, s.system);
        if s.side != Side::None {
            let side = match s.side {
                Side::Left => t("Lato sinistro"),
                Side::Right => t("Lato destro"),
                Side::None => "",
            };
            widgets::static_chip(ui, side, None, Some(icon::ARROWS_LEFT_RIGHT));
        }
        if let Some(r) = &s.region {
            widgets::static_chip(ui, t(r), None, Some(icon::MAP_PIN));
        }
        if !app.has_model(s.id) {
            widgets::static_chip(ui, t(NO_MODEL_BADGE), None, Some(icon::CUBE));
        }
        if let Some(card) = content.muscle_card_for(s.id) {
            if !card.group_it.is_empty() {
                widgets::static_chip(ui, &card.group_it, None, Some(icon::FOLDERS));
            }
        }
    });
}

/// Chip on the card of a structure without a mesh.
pub(crate) const NO_MODEL_BADGE: &str = "Senza modello 3D";

/// Whether the card of `id` shows Isola / Nascondi / Sfuma / Inquadra: the
/// same rule as the actions themselves, which act on the whole selection
/// (so a mesh-less primary with a modelled structure Ctrl+clicked next to
/// it still gets them).
pub(crate) fn card_actions_available(app: &AppState, id: StructureId) -> bool {
    if app.selection.contains(&id) {
        app.selection_has_model()
    } else {
        app.has_model(id)
    }
}

fn actions_grid(ui: &mut Ui, app: &mut AppState) {
    let items: [(&str, &str, Action); 4] = [
        (icon::SELECTION_FOREGROUND, t("Isola"), Action::Isolate),
        (icon::EYE_SLASH, t("Nascondi"), Action::Hide),
        (icon::GHOST, t("Sfuma le altre"), Action::GhostOthers),
        (icon::FRAME_CORNERS, t("Inquadra"), Action::Focus),
    ];
    let avail = ui.available_width();
    let gap = space::S;
    // Four across on wide hosts, else two; one per row when a label would
    // have to break inside a word (large text scales).
    let tk = theme::tokens(ui.ctx());
    let font = tk.font(TextSize::Body, Weight::Medium);
    let widest = items
        .iter()
        .flat_map(|(_, l, _)| l.split(' '))
        .map(|word| {
            ui.painter()
                .layout_no_wrap(word.to_owned(), font.clone(), tk.pal.text)
                .size()
                .x
        })
        .fold(0.0_f32, f32::max);
    let need = widest + 20.0 + space::S + space::M * 2.0;
    let col_w = |n: usize| (avail - gap * (n as f32 - 1.0)) / n as f32;
    let cols = if avail >= 520.0 && col_w(4) >= need {
        4
    } else if col_w(2) >= need {
        2
    } else {
        1
    };
    let w = col_w(cols).floor();
    let mut clicked = None;
    for row in items.chunks(cols) {
        ui.horizontal(|ui| {
            ui.spacing_mut().item_spacing.x = gap;
            for (ic, label, a) in row {
                if widgets::action_button(ui, ic, label, ButtonKind::Tonal, Some(w)).clicked() {
                    clicked = Some(a.clone());
                }
            }
        });
        ui.add_space(gap - ui.spacing().item_spacing.y);
    }
    if let Some(a) = clicked {
        app.apply(a);
    }
}

fn bullet_list(ui: &mut Ui, items: &[String], tk: &Tokens) {
    for it in items {
        ui.horizontal_top(|ui| {
            ui.spacing_mut().item_spacing.x = space::S;
            ui.label(
                RichText::new("•")
                    .font(tk.font(TextSize::Body, Weight::Regular))
                    .color(tk.pal.text3),
            );
            widgets::body_text(ui, it);
        });
    }
}

fn field(ui: &mut Ui, title: &str, text: &str) {
    if text.trim().is_empty() {
        return;
    }
    widgets::section_header(ui, title);
    widgets::body_text(ui, text);
}

fn detail(ui: &mut Ui, app: &mut AppState, id: StructureId) {
    let tk = theme::tokens(ui.ctx());
    let content = app.content.clone();
    let Some(s) = content.structure(id) else {
        return;
    };
    header(ui, app, s, &tk);

    // Parent ("Parte di").
    if let Some(p) = s.parent.and_then(|p| content.structure(p)) {
        ui.add_space(space::XS);
        let (pn, latin) = app.names(p);
        let subtitle = if latin.is_empty() {
            t("Parte di").to_owned()
        } else {
            format!("{} · {latin}", t("Parte di"))
        };
        let r = widgets::list_row(
            ui,
            RowSpec {
                dot: None,
                icon: Some(icon::ARROW_BEND_LEFT_UP),
                icon_color: None,
                title: &pn,
                subtitle: Some(&subtitle),
                subtitle_latin: false,
                trailing: Some(icon::CARET_RIGHT),
                selected: false,
            },
        );
        if r.clicked() {
            app.apply(Action::OpenStructure(p.id));
        }
    }
    if app.selection.len() > 1 {
        ui.add_space(space::XS);
        widgets::caption(
            ui,
            &tf(
                "Altre {} strutture selezionate: le azioni valgono per tutte.",
                &[&(app.selection.len() - 1)],
            ),
        );
    }
    ui.add_space(space::M);
    if card_actions_available(app, id) {
        if !app.has_model(id) {
            widgets::caption(
                ui,
                t("Questa struttura non ha un modello 3D: le azioni valgono per le altre strutture selezionate."),
            );
            ui.add_space(space::XS);
        }
        actions_grid(ui, app);
    } else {
        widgets::caption(
            ui,
            t("Questa struttura non è presente nei modelli 3D di Z-Anatomy usati dall'atlante: la scheda c'è, ma non si può inquadrare né isolare nella vista."),
        );
    }

    if app.movement.is_some() {
        ui.add_space(space::M);
        movement_card(ui, app);
    }

    // Muscle card.
    if let Some(card) = content.muscle_card_for(id) {
        ui.add_space(space::M);
        widgets::card(ui, |ui| {
            if app.has_model(id) {
                attachments_toggle(ui, app, &tk);
            }
            if !card.origin_it.is_empty() {
                widgets::section_header(ui, t("Origine"));
                bullet_list(ui, &card.origin_it, &tk);
            }
            if !card.insertion_it.is_empty() {
                widgets::section_header(ui, t("Inserzione"));
                bullet_list(ui, &card.insertion_it, &tk);
            }
            if !card.action_it.is_empty() {
                widgets::section_header(ui, t("Azione"));
                bullet_list(ui, &card.action_it, &tk);
            }
            field(ui, t("Innervazione"), &card.innervation_it);
            field(ui, t("Vascolarizzazione"), &card.blood_it);
            if !card.antagonists.is_empty() {
                widgets::section_header(ui, t("Antagonisti"));
                let mut open = None;
                widgets::wrap_row(ui, |ui| {
                    for key in &card.antagonists {
                        let found = content
                            .structure_by_key_side(key, s.side)
                            .or_else(|| content.structure_by_key_side(&normalize_key(key), s.side));
                        match found {
                            Some(a) => {
                                let (n, _) = app.plain_names(a);
                                if widgets::chip(
                                    ui,
                                    &n,
                                    Some(tk.system_color(a.system)),
                                    None,
                                    false,
                                )
                                .on_hover_text(t("Apri la scheda"))
                                .clicked()
                                {
                                    open = Some(a.id);
                                }
                            }
                            None => {
                                widgets::static_chip(ui, key, None, None);
                            }
                        }
                    }
                });
                if let Some(a) = open {
                    app.apply(Action::OpenStructure(a));
                }
            }
            if let Some(n) = card.notes_it.as_deref().filter(|n| !n.trim().is_empty()) {
                field(ui, t("Note"), n);
            }
            ui.add_space(space::S);
            widgets::caption(
                ui,
                t("Scheda: contenuti originali Atlante, licenza CC BY-SA 4.0."),
            );
        });
    } else if app.selection_has_attachments() {
        ui.add_space(space::M);
        widgets::card(ui, |ui| attachments_toggle(ui, app, &tk));
    }

    // Movements.
    let movements = content.movements_for_structure(id);
    if !movements.is_empty() {
        ui.add_space(space::M);
        widgets::section_header(ui, t("Movimenti a cui partecipa"));
        let mut show = None;
        for m in &movements {
            let title = format!("{} · {}", m.movement.name_it, m.joint.name_it);
            let active = app
                .movement
                .as_ref()
                .is_some_and(|v| v.movement == m.movement.id);
            let r = widgets::list_row(
                ui,
                RowSpec {
                    dot: None,
                    icon: Some(theme::role_icon(m.role)),
                    icon_color: Some(tk.role_color(m.role)),
                    title: &title,
                    subtitle: Some(t(m.role.name_it())),
                    subtitle_latin: false,
                    trailing: Some(icon::PLAY),
                    selected: active,
                },
            );
            if r.on_hover_text(t("Mostra nel 3D")).clicked() {
                show = Some((m.joint.id.clone(), m.movement.id.clone()));
            }
        }
        if let Some((joint, movement)) = show {
            app.apply(Action::ShowMovement { joint, movement });
        }
    }

    // Joints this capsule / ligament stabilises (kinesiology data).
    let joints = content.joints_stabilised_by(id);
    if !joints.is_empty() {
        ui.add_space(space::M);
        widgets::section_header(ui, t("Stabilizza l'articolazione"));
        let names: Vec<String> = joints.iter().map(|j| j.name_it.clone()).collect();
        bullet_list(ui, &names, &tk);
        widgets::caption(ui, t("Movimenti e muscoli in Sfoglia › Movimenti."));
    }

    // Parts (heads of a muscle, members of a group).
    let children: Vec<&Structure> = content.children(id).collect();
    if !children.is_empty() {
        ui.add_space(space::M);
        widgets::section_header(ui, t("Parti"));
        let mut open = None;
        for c in children.iter().take(60) {
            let sel = app.selection.contains(&c.id);
            if widgets::structure_row(ui, app, c, sel).clicked() {
                open = Some(c.id);
            }
        }
        if children.len() > 60 {
            widgets::caption(ui, &tf("e altre {} parti", &[&(children.len() - 60)]));
        }
        if let Some(c) = open {
            app.apply(Action::OpenStructure(c));
        }
    }

    // Description in the language of the app (or the other, saying so).
    if let Some(d) = report::description(app.settings.lang, s) {
        ui.add_space(space::M);
        widgets::section_header(ui, d.title);
        widgets::body_text(ui, d.text);
        if let Some(src) = d.source {
            ui.add_space(space::XS);
            widgets::caption(ui, &tf("Fonte: {}", &[&crate::i18n::source(src)]));
        }
    }

    ui.add_space(space::M);
    if widgets::action_button(
        ui,
        icon::COPY,
        t("Copia nome e descrizione"),
        ButtonKind::Tonal,
        None,
    )
    .clicked()
    {
        copy(ui, app, s);
    }
    ui.add_space(space::S);
    if widgets::action_button(
        ui,
        icon::FLAG,
        t("Segnala un errore"),
        ButtonKind::Ghost,
        None,
    )
    .on_hover_text(t(
        "Apre nel browser la pagina delle segnalazioni, già compilata",
    ))
    .clicked()
    {
        let url = report::new_report_url(app, Some(s));
        ui.ctx().open_url(egui::OpenUrl::new_tab(url));
    }
    ui.add_space(space::S);
}

/// Puts names and description of `s` on the clipboard.
fn copy(ui: &Ui, app: &mut AppState, s: &Structure) {
    ui.ctx().copy_text(report::clipboard_text(app, s));
    app.toast(t("Nome e descrizione copiati"));
}

fn attachments_toggle(ui: &mut Ui, app: &mut AppState, tk: &Tokens) {
    let available = app.selection_has_attachments();
    let mut on = app.attachments && available;
    ui.add_enabled_ui(available, |ui| {
        if widgets::switch_row(
            ui,
            t("Mostra inserzioni"),
            Some(if available {
                t("Il muscolo diventa trasparente e mostra dove si attacca alle ossa")
            } else {
                t("Zone non disponibili per questa struttura")
            }),
            &mut on,
        ) {
            app.apply(Action::SetAttachments(on));
        }
    });
    if on {
        ui.horizontal(|ui| {
            ui.add_space(space::M);
            let o = atlante_render::scene::ORIGIN_COLOR;
            let i = atlante_render::scene::INSERTION_COLOR;
            let c = |v: [f32; 3]| {
                egui::Color32::from_rgb(
                    (v[0] * 255.0) as u8,
                    (v[1] * 255.0) as u8,
                    (v[2] * 255.0) as u8,
                )
            };
            widgets::dot(ui, c(o), t("Origine"));
            ui.add_space(space::M);
            widgets::dot(ui, c(i), t("Inserzione"));
        });
    }
    let _ = tk;
}

/// The movement currently shown on the model.
fn movement_card(ui: &mut Ui, app: &mut AppState) {
    let tk = theme::tokens(ui.ctx());
    let Some(view) = app.movement.clone() else {
        return;
    };
    let content = app.content.clone();
    let Some((joint, mv)) = content.movement(&view.movement) else {
        return;
    };
    widgets::card(ui, |ui| {
        ui.label(
            RichText::new(format!("{} · {}", mv.name_it, joint.name_it))
                .font(tk.font(TextSize::Title, Weight::SemiBold))
                .color(tk.pal.text),
        );
        let mut facts = Vec::new();
        if !joint.type_it.is_empty() {
            facts.push(joint.type_it.clone());
        }
        if !mv.plane_it.is_empty() {
            facts.push(tf("piano {}", &[&mv.plane_it.to_lowercase()]));
        }
        if !mv.rom_it.is_empty() {
            facts.push(tf("escursione {}", &[&mv.rom_it]));
        }
        if !facts.is_empty() {
            widgets::caption(ui, &widgets::meta_join(&facts));
        }
        let mut open = None;
        for role in [Role::Agonist, Role::Synergist, Role::Antagonist] {
            let ids: Vec<StructureId> = view
                .roles
                .iter()
                .filter(|(_, r)| *r == role)
                .map(|(i, _)| *i)
                .collect();
            if ids.is_empty() {
                continue;
            }
            let title = match role {
                Role::Agonist => t("Agonisti"),
                Role::Synergist => t("Sinergisti"),
                Role::Antagonist => t("Antagonisti"),
            };
            ui.add_space(space::XS);
            widgets::icon_caption(ui, theme::role_icon(role), tk.role_color(role), title, true);
            // Group heads under their muscle: show distinct top names.
            let mut names: Vec<(String, &str, StructureId)> = Vec::new();
            for id in ids {
                let top = content
                    .self_and_ancestors(id)
                    .find(|a| content.muscle_card(&a.key).is_some())
                    .or_else(|| content.structure(id));
                if let Some(t) = top {
                    if !names.iter().any(|(_, key, _)| *key == t.key) {
                        names.push((app.plain_names(t).0, &t.key, t.id));
                    }
                }
            }
            widgets::wrap_row(ui, |ui| {
                for (n, _, id) in &names {
                    if widgets::role_chip(ui, role, n).clicked() {
                        open = Some(*id);
                    }
                }
            });
        }
        if !mv.note_it.trim().is_empty() {
            ui.add_space(space::XS);
            widgets::caption(ui, &mv.note_it);
        }
        ui.add_space(space::S);
        if widgets::action_button(
            ui,
            icon::X,
            t("Chiudi il movimento"),
            ButtonKind::Ghost,
            None,
        )
        .clicked()
        {
            app.apply(Action::ClearMovement);
        }
        if let Some(id) = open {
            app.apply(Action::Select(id));
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    use std::sync::Arc;

    #[test]
    fn card_actions_follow_the_whole_selection() {
        let mut c = crate::state::tests::content();
        c.structures[5].mesh = None; // brachialis without a model
        let idx = Arc::new(atlante_core::SearchIndex::build(&c));
        let mut a = AppState::new(Arc::new(c), idx, Default::default());
        let (brachialis, triceps) = (StructureId(5), StructureId(4));
        a.selection = vec![brachialis];
        assert!(!card_actions_available(&a, brachialis));
        // Ctrl+click on a modelled muscle: the actions act on it, so the
        // card offers them (as the keyboard shortcuts do).
        a.selection = vec![brachialis, triceps];
        assert!(a.selection_has_model());
        assert!(card_actions_available(&a, brachialis));
        // A card opened outside the selection follows its own structure.
        a.selection = vec![triceps];
        assert!(!card_actions_available(&a, brachialis));
        assert!(card_actions_available(&a, triceps));
    }
}

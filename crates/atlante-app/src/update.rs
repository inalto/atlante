//! Looks for a newer release on GitHub and offers it.
//!
//! One anonymous GET of the public "latest release" of the project, in a
//! background thread; nothing about the user or the atlas is sent. The app
//! never downloads or installs anything by itself: the offer opens the
//! release page in the browser. Desktop only: on phones the stores update.
//!
//! The window asks for the check when it opens (unless the setting is off);
//! tests and the screenshot mode never do.

use crate::actions::Action;
use crate::i18n::{t, tf};
use crate::layout::{self, ShellLayout};
use crate::state::AppState;
use crate::theme::{self, space, TextSize};
use crate::widgets::{self, ButtonKind};
use egui::{Label, RichText};
use egui_phosphor::regular as icon;
use serde::{Deserialize, Serialize};
use std::sync::mpsc::{channel, Receiver, TryRecvError};
use std::time::Duration;

const LATEST: &str = "https://api.github.com/repos/inalto/atlante/releases/latest";
/// Only pages below this address are ever opened.
const PAGES: &str = "https://github.com/inalto/atlante/releases/";
/// Whether this platform checks at all.
pub const SUPPORTED: bool = !cfg!(any(target_os = "android", target_os = "ios"));
/// A release answer is a few kB; more than this is not one.
#[cfg(not(any(target_os = "android", target_os = "ios")))]
const MAX_ANSWER: u64 = 1024 * 1024;

/// `major.minor.patch`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Serialize, Deserialize)]
pub struct Version(pub u32, pub u32, pub u32);

impl Version {
    /// `0.3.0` or `v0.3.0`; anything else (pre-releases too) is no version.
    pub fn parse(s: &str) -> Option<Self> {
        let s = s.trim();
        let mut it = s
            .strip_prefix('v')
            .unwrap_or(s)
            .split('.')
            .map(|p| p.parse().ok());
        let v = Self(it.next()??, it.next()??, it.next()??);
        it.next().is_none().then_some(v)
    }

    pub fn current() -> Self {
        Self::parse(env!("CARGO_PKG_VERSION")).unwrap_or(Self(0, 0, 0))
    }
}

impl std::fmt::Display for Version {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "{}.{}.{}", self.0, self.1, self.2)
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Release {
    pub version: Version,
    pub url: String,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Failure {
    /// No connection, timeout, server error.
    Network,
    /// The server answered that there is no public release.
    NoRelease,
    /// The answer is not a release of this app.
    Answer,
}

#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub enum Status {
    #[default]
    Idle,
    Checking,
    UpToDate,
    Available(Release),
    Failed(Failure),
}

/// State of the check, kept in [`AppState`].
#[derive(Debug, Default)]
pub struct Updates {
    pub status: Status,
    /// The offer was closed with "Più tardi": not shown again until restart.
    pub later: bool,
    answer: Option<Receiver<Result<Release, Failure>>>,
}

impl Updates {
    /// Starts a check unless one is running.
    pub fn start(&mut self) {
        if SUPPORTED && self.answer.is_none() {
            self.start_at(LATEST.to_owned());
        }
    }

    fn start_at(&mut self, url: String) {
        let (tx, rx) = channel();
        let spawned = std::thread::Builder::new()
            .name("aggiornamenti".into())
            .spawn(move || {
                let _ = tx.send(fetch(&url));
            });
        if spawned.is_ok() {
            self.status = Status::Checking;
            self.answer = Some(rx);
        } else {
            self.status = Status::Failed(Failure::Network);
        }
    }

    /// Takes the answer if it came; `true` while still waiting.
    fn poll(&mut self) -> bool {
        let Some(rx) = &self.answer else {
            return false;
        };
        let r = match rx.try_recv() {
            Ok(r) => r,
            Err(TryRecvError::Empty) => return true,
            Err(TryRecvError::Disconnected) => Err(Failure::Network),
        };
        self.answer = None;
        self.status = match r {
            Ok(r) if r.version > Version::current() => Status::Available(r),
            Ok(_) => Status::UpToDate,
            Err(e) => {
                log::info!("controllo aggiornamenti non riuscito: {e:?}");
                Status::Failed(e)
            }
        };
        false
    }

    /// Pretends that `version` is out (screenshots).
    pub fn pretend(&mut self, version: Version) {
        self.later = false;
        self.status = Status::Available(Release {
            version,
            url: format!("{PAGES}tag/v{version}"),
        });
    }

    /// The release to offer, if any and not put off or skipped.
    pub fn offer(&self, skipped: Option<Version>) -> Option<&Release> {
        match &self.status {
            Status::Available(r) if !self.later && skipped != Some(r.version) => Some(r),
            _ => None,
        }
    }
}

/// Reads GitHub's description of a release.
fn parse_release(json: &str) -> Result<Release, Failure> {
    #[derive(Deserialize)]
    struct Answer {
        tag_name: String,
        html_url: String,
        #[serde(default)]
        draft: bool,
        #[serde(default)]
        prerelease: bool,
    }
    let a: Answer = serde_json::from_str(json).map_err(|_| Failure::Answer)?;
    let version = Version::parse(&a.tag_name).ok_or(Failure::Answer)?;
    if a.draft || a.prerelease || !a.html_url.starts_with(PAGES) {
        return Err(Failure::Answer);
    }
    Ok(Release {
        version,
        url: a.html_url,
    })
}

#[cfg(not(any(target_os = "android", target_os = "ios")))]
fn fetch(url: &str) -> Result<Release, Failure> {
    let agent: ureq::Agent = ureq::Agent::config_builder()
        .timeout_global(Some(Duration::from_secs(15)))
        .build()
        .into();
    let mut answer = agent
        .get(url)
        .header("User-Agent", "atlante")
        .header("Accept", "application/vnd.github+json")
        .call()
        .map_err(|e| match e {
            ureq::Error::StatusCode(404) => Failure::NoRelease,
            _ => Failure::Network,
        })?;
    let text = answer
        .body_mut()
        .with_config()
        .limit(MAX_ANSWER)
        .read_to_string()
        .map_err(|_| Failure::Network)?;
    parse_release(&text)
}

#[cfg(any(target_os = "android", target_os = "ios"))]
fn fetch(_url: &str) -> Result<Release, Failure> {
    Err(Failure::Network)
}

// ---------------------------------------------------------------------- UI

fn download_button(ui: &mut egui::Ui, url: &str, width: Option<f32>) {
    let b = widgets::action_button(
        ui,
        icon::DOWNLOAD_SIMPLE,
        t("Scarica"),
        ButtonKind::Filled,
        width,
    );
    if b.on_hover_text(t("Apre la pagina della release nel browser"))
        .clicked()
    {
        ui.ctx().open_url(egui::OpenUrl::new_tab(url));
    }
}

/// Takes the answer of a running check and draws the offer over the view.
pub fn overlay(ctx: &egui::Context, app: &mut AppState, lay: &ShellLayout) {
    if app.updates.poll() {
        // The answer comes from another thread: look again soon.
        ctx.request_repaint_after(Duration::from_millis(300));
    }
    let Some(r) = app.updates.offer(app.settings.skip_version).cloned() else {
        return;
    };
    let area = layout::toast_area(lay, space::M);
    let width = (area.width() - space::M * 2.0).clamp(200.0, 420.0);
    egui::Area::new(egui::Id::unique("atlante-update"))
        .order(egui::Order::Foreground)
        .pivot(egui::Align2::CENTER_BOTTOM)
        .fixed_pos(egui::pos2(area.center().x, area.bottom()))
        .constrain(true)
        .show(ctx, |ui| {
            ui.set_width(width);
            widgets::card(ui, |ui| {
                let tk = theme::tokens(ui.ctx());
                ui.add(
                    Label::new(
                        RichText::new(tf("È disponibile Atlante {}", &[&r.version]))
                            .font(tk.title_font(TextSize::Headline))
                            .color(tk.pal.text),
                    )
                    .wrap(),
                );
                widgets::caption(
                    ui,
                    &tf(
                        "Stai usando la versione {}. Il download si apre nel browser.",
                        &[&Version::current()],
                    ),
                );
                ui.add_space(space::S);
                widgets::wrap_row(ui, |ui| {
                    download_button(ui, &r.url, None);
                    if widgets::action_button(ui, "", t("Più tardi"), ButtonKind::Ghost, None)
                        .clicked()
                    {
                        app.updates.later = true;
                    }
                    if widgets::action_button(
                        ui,
                        "",
                        t("Salta questa versione"),
                        ButtonKind::Ghost,
                        None,
                    )
                    .clicked()
                    {
                        app.apply(Action::SkipVersion(r.version));
                    }
                });
            });
        });
}

/// What the last check found, in words.
pub fn status_text(s: &Status) -> String {
    match s {
        Status::Idle => t("Non ancora controllato in questa sessione.").into(),
        Status::Checking => t("Controllo in corso…").into(),
        Status::UpToDate => t("Hai la versione più recente.").into(),
        Status::Available(r) => tf("È disponibile la versione {}.", &[&r.version]),
        Status::Failed(Failure::Network) => {
            t("Controllo non riuscito: verifica la connessione e riprova.").into()
        }
        Status::Failed(Failure::NoRelease) => t("Non risultano versioni pubblicate.").into(),
        Status::Failed(Failure::Answer) => {
            t("Controllo non riuscito: risposta non riconosciuta.").into()
        }
    }
}

/// "Aggiornamenti" card of the settings.
pub fn settings_card(ui: &mut egui::Ui, app: &mut AppState) {
    let mut on = app.settings.check_updates;
    if widgets::switch_row(
        ui,
        t("Cerca aggiornamenti all'avvio"),
        Some(t(
            "Chiede a GitHub qual è l'ultima versione pubblicata. Non invia dati personali.",
        )),
        &mut on,
    ) {
        app.apply(Action::SetCheckUpdates(on));
    }
    ui.add_space(space::S);
    widgets::caption(ui, &status_text(&app.updates.status));
    ui.add_space(space::S);
    if let Status::Available(r) = app.updates.status.clone() {
        download_button(ui, &r.url, Some(ui.available_width()));
        ui.add_space(space::S);
    }
    let again = widgets::action_button(
        ui,
        icon::ARROWS_CLOCKWISE,
        t("Controlla ora"),
        ButtonKind::Ghost,
        Some(ui.available_width()),
    );
    if again.clicked() {
        app.apply(Action::CheckUpdates);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};

    fn json(tag: &str, url: &str, pre: bool) -> String {
        serde_json::json!({"tag_name": tag, "html_url": url, "draft": false, "prerelease": pre, "assets": []}).to_string()
    }

    #[test]
    fn versions_compare_by_number() {
        let v = |s| Version::parse(s);
        assert_eq!(v("v0.2.0"), Some(Version(0, 2, 0)));
        assert!(v("0.10.0") > v("v0.9.9"));
        for bad in ["", "v1", "1.2", "1.2.3.4", "1.2.3-beta", "1.2.x"] {
            assert_eq!(v(bad), None, "{bad}");
        }
        assert_eq!(Version::current().to_string(), env!("CARGO_PKG_VERSION"));
    }

    #[test]
    fn only_releases_of_this_project_are_accepted() {
        let page = format!("{PAGES}tag/v9.0.0");
        assert_eq!(
            parse_release(&json("v9.0.0", &page, false))
                .unwrap()
                .version,
            Version(9, 0, 0)
        );
        for bad in [
            json(
                "v9.0.0",
                "https://github.com.example.org/inalto/atlante/releases/x",
                false,
            ),
            json(
                "v9.0.0",
                "https://github.com/altri/atlante/releases/tag/v9.0.0",
                false,
            ),
            json("v9.0.0", &page, true),
            json("nightly", &page, false),
            "<html>".into(),
        ] {
            assert_eq!(parse_release(&bad), Err(Failure::Answer), "{bad}");
        }
    }

    /// One answer from a local server, through the real client and thread.
    fn check(status: &str, body: String) -> (Status, String) {
        let srv = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}/latest", srv.local_addr().unwrap());
        let head = format!(
            "HTTP/1.1 {status}\r\nContent-Length: {}\r\nConnection: close\r\n\r\n",
            body.len()
        );
        let t = std::thread::spawn(move || {
            let (mut s, _) = srv.accept().unwrap();
            let (mut got, mut b) = (Vec::new(), [0u8; 1024]);
            while !got.windows(4).any(|w| w == b"\r\n\r\n") {
                let n = s.read(&mut b).unwrap();
                assert!(n > 0, "request cut short");
                got.extend_from_slice(&b[..n]);
            }
            s.write_all(head.as_bytes()).unwrap();
            s.write_all(body.as_bytes()).unwrap();
            String::from_utf8_lossy(&got).into_owned()
        });
        let mut u = Updates::default();
        u.start_at(url);
        assert_eq!(u.status, Status::Checking);
        while u.poll() {
            std::thread::sleep(Duration::from_millis(5));
        }
        (u.status, t.join().unwrap())
    }

    #[test]
    fn check_through_http() {
        let page = |v: &str| format!("{PAGES}tag/v{v}");
        let now = env!("CARGO_PKG_VERSION");
        let (s, request) = check("200 OK", json("v99.1.0", &page("99.1.0"), false));
        assert!(
            matches!(&s, Status::Available(r) if r.version == Version(99, 1, 0)),
            "{s:?}"
        );
        assert!(
            request.to_lowercase().contains("user-agent: atlante\r\n"),
            "{request}"
        );
        assert_eq!(
            check("200 OK", json(now, &page(now), false)).0,
            Status::UpToDate
        );
        assert_eq!(
            check("200 OK", json("v0.0.1", &page("0.0.1"), false)).0,
            Status::UpToDate
        );
        assert_eq!(
            check("404 Not Found", "{}".into()).0,
            Status::Failed(Failure::NoRelease)
        );
        assert_eq!(
            check("500 Oops", String::new()).0,
            Status::Failed(Failure::Network)
        );
        assert_eq!(
            check("200 OK", "ciao".into()).0,
            Status::Failed(Failure::Answer)
        );
    }

    #[test]
    fn offer_can_be_put_off_or_skipped() {
        let mut u = Updates::default();
        assert_eq!(u.offer(None), None);
        u.pretend(Version(9, 0, 0));
        assert!(u.offer(None).is_some());
        assert!(
            u.offer(Some(Version(8, 0, 0))).is_some(),
            "an older skipped version does not count"
        );
        assert!(u.offer(Some(Version(9, 0, 0))).is_none());
        u.later = true;
        assert!(u.offer(None).is_none());
    }
}

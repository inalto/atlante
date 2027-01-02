//! Atlante application: adaptive winit + egui shell over the wgpu 3D
//! renderer, for Windows, Linux, macOS, Android and iOS.
//!
//! Entry points: [`run`] (desktop `main`), `android_main` (Android
//! GameActivity), `atlante_ios_main` (iOS, C ABI).
//!
//! Module map:
//! * `platform` — winit event loop, surface lifecycle, on-demand redraw;
//! * `app` — platform-independent core ([`app::App`]) and frame drawing
//!   ([`app::Gpu`]), shared with the screenshot mode (`shot`);
//! * `state`, `actions` — the model and its single reducer;
//! * `theme`, `widgets`, `layout`, `shell`, `viewport` — the UI shell;
//! * `screens` — one module per destination (contract in `screens/mod.rs`);
//! * `settings` — persisted preferences; `script` — screenshot scripts.

pub mod actions;
pub mod app;
#[cfg(test)]
mod behaviour_tests;
pub mod desktop;
pub mod i18n;
pub mod layout;
pub mod platform;
pub mod report;
pub mod screens;
pub mod script;
pub mod settings;
pub mod shell;
pub mod shot;
pub mod state;
pub mod theme;
pub mod update;
pub mod viewport;
pub mod widgets;

use std::path::PathBuf;

/// Minimal logger (`ATLANTE_LOG=debug` for more): stderr on desktop,
/// logcat on Android, the unified log (Console.app / Xcode) on iOS.
struct Logger(log::LevelFilter);

impl log::Log for Logger {
    fn enabled(&self, m: &log::Metadata<'_>) -> bool {
        m.level() <= self.0
    }
    fn log(&self, r: &log::Record<'_>) {
        // Our own messages at the chosen level; other crates only warnings.
        let ours = r.target().starts_with("atlante");
        if self.enabled(r.metadata()) && (ours || r.level() <= log::Level::Warn) {
            let line = format!("{}: {}", r.target(), r.args());
            sys_log::write(r.level(), &line);
        }
    }
    fn flush(&self) {}
}

/// Platform log sinks, without extra crates: Android's `liblog`
/// (`__android_log_write`, always present in the NDK) and, on iOS,
/// Foundation's `NSLog`, which writes to the unified logging system
/// (os_log) since iOS 10. The desktop variant is what runs here; the
/// Android one is type-checked with `cargo check --target
/// aarch64-linux-android`; the iOS one cannot be built on this machine (no
/// Mac, no iOS target) and follows the documented C signatures.
mod sys_log {
    /// Interior NULs would cut the C string: replace them.
    #[cfg(any(target_os = "android", target_os = "ios"))]
    fn c_text(s: &str) -> std::ffi::CString {
        std::ffi::CString::new(s.replace('\0', "\u{FFFD}")).unwrap_or_default()
    }

    #[cfg(target_os = "android")]
    pub fn write(level: log::Level, line: &str) {
        use std::ffi::{c_char, c_int};
        #[link(name = "log")]
        extern "C" {
            fn __android_log_write(prio: c_int, tag: *const c_char, text: *const c_char) -> c_int;
        }
        // android/log.h: VERBOSE 2, DEBUG 3, INFO 4, WARN 5, ERROR 6.
        let prio: c_int = match level {
            log::Level::Trace => 2,
            log::Level::Debug => 3,
            log::Level::Info => 4,
            log::Level::Warn => 5,
            log::Level::Error => 6,
        };
        let text = c_text(line);
        // SAFETY: both pointers are valid NUL-terminated strings for the
        // duration of the call; liblog copies them.
        unsafe {
            __android_log_write(prio, c"atlante".as_ptr(), text.as_ptr());
        }
    }

    #[cfg(target_os = "ios")]
    pub fn write(level: log::Level, line: &str) {
        use std::ffi::{c_char, c_void};
        type CFStringRef = *const c_void;
        #[link(name = "CoreFoundation", kind = "framework")]
        extern "C" {
            fn CFStringCreateWithCString(
                alloc: *const c_void,
                c_str: *const c_char,
                encoding: u32,
            ) -> CFStringRef;
            fn CFRelease(cf: *const c_void);
        }
        #[link(name = "Foundation", kind = "framework")]
        extern "C" {
            fn NSLog(format: CFStringRef, ...);
        }
        const UTF8: u32 = 0x0800_0100; // kCFStringEncodingUTF8
        let text = c_text(&format!("[{level}] {line}"));
        // SAFETY: CFStringCreateWithCString copies the bytes; both strings
        // are released after NSLog returns; "%@" consumes exactly one
        // object argument (a CFString is toll-free bridged to NSString).
        unsafe {
            let fmt = CFStringCreateWithCString(std::ptr::null(), c"%@".as_ptr(), UTF8);
            let msg = CFStringCreateWithCString(std::ptr::null(), text.as_ptr(), UTF8);
            if !fmt.is_null() && !msg.is_null() {
                NSLog(fmt, msg);
            }
            if !msg.is_null() {
                CFRelease(msg);
            }
            if !fmt.is_null() {
                CFRelease(fmt);
            }
        }
    }

    #[cfg(not(any(target_os = "android", target_os = "ios")))]
    pub fn write(level: log::Level, line: &str) {
        eprintln!("[{level}] {line}");
    }
}

fn init_logging() {
    let level = match std::env::var("ATLANTE_LOG").as_deref() {
        Ok("debug") => log::LevelFilter::Debug,
        Ok("trace") => log::LevelFilter::Trace,
        Ok("warn") => log::LevelFilter::Warn,
        Ok("error") => log::LevelFilter::Error,
        _ => log::LevelFilter::Info,
    };
    if log::set_boxed_logger(Box::new(Logger(level))).is_ok() {
        log::set_max_level(level);
    }
}

/// Desktop options (`atlante [--pack FILE] [--lod 0|1] [--msaa 1|4]`).
#[derive(Debug, Default, Clone, PartialEq)]
pub struct DesktopArgs {
    pub pack: Option<PathBuf>,
    pub lod: Option<usize>,
    pub msaa: Option<u32>,
}

/// Parses desktop arguments (the screenshot ones are handled by
/// [`shot::parse_args`]).
pub fn parse_desktop_args(args: &[String]) -> Result<DesktopArgs, String> {
    let mut d = DesktopArgs::default();
    let mut it = args.iter();
    while let Some(a) = it.next() {
        let mut val = |n: &str| it.next().cloned().ok_or(format!("{n} richiede un valore"));
        match a.as_str() {
            "--pack" => d.pack = Some(PathBuf::from(val("--pack")?)),
            "--lod" => d.lod = Some(val("--lod")?.parse().map_err(|e| format!("--lod: {e}"))?),
            "--msaa" => d.msaa = Some(val("--msaa")?.parse().map_err(|e| format!("--msaa: {e}"))?),
            "-h" | "--help" => {
                println!(
                    "atlante [--pack FILE] [--lod 0|1] [--msaa 1|4]\n\
                     atlante --shot OUT.png --size LxA --scale S [--theme dark|light] \
                     [--screen explore|search|browse|study|more] [--select CHIAVE] [--script AZIONI] [--look realistic|simple] [--loading]"
                );
                std::process::exit(0);
            }
            o => return Err(format!("opzione sconosciuta «{o}» (usa --help)")),
        }
    }
    Ok(d)
}

/// Desktop entry point: windowed app, or the screenshot mode with `--shot`.
/// Exits the process with status 1 on failure.
pub fn run() {
    desktop::attach();
    init_logging();
    let args: Vec<String> = std::env::args().skip(1).collect();
    let result = match shot::parse_args(&args) {
        Ok(Some(s)) => shot::run(s),
        Ok(None) => parse_desktop_args(&args).and_then(run_windowed),
        Err(e) => Err(e),
    };
    if let Err(e) = result {
        desktop::fatal(&e);
        std::process::exit(1);
    }
}

fn run_windowed(d: DesktopArgs) -> Result<(), String> {
    desktop::mark_running();
    let (pack, source) = app::open_pack(d.pack.as_deref())?;
    if let app::PackSource::File(p) = &source {
        log::info!("pack: {}", p.display());
    }
    let app = app::App::new(
        pack,
        app::AppOptions {
            lod: d.lod,
            ..Default::default()
        },
    )?;
    let event_loop =
        winit::event_loop::EventLoop::new().map_err(|e| i18n::tf("ciclo eventi: {}", &[&e]))?;
    platform::run_event_loop(event_loop, platform::Platform::new(app, d.msaa))
}

/// Android entry point (GameActivity loads `libatlante_app.so`).
#[cfg(target_os = "android")]
#[no_mangle]
pub fn android_main(android: winit::platform::android::activity::AndroidApp) {
    use winit::platform::android::EventLoopBuilderExtAndroid;
    init_logging();
    let storage = match android.internal_data_path() {
        Some(p) => settings::Storage::at(p),
        None => settings::Storage::in_memory(),
    };
    let result = (|| -> Result<(), String> {
        let (pack, _) = app::open_pack(None)?;
        let app = app::App::new(
            pack,
            app::AppOptions {
                storage,
                ..Default::default()
            },
        )?;
        let event_loop = winit::event_loop::EventLoop::builder()
            .with_android_app(android.clone())
            .build()
            .map_err(|e| i18n::tf("ciclo eventi: {}", &[&e]))?;
        platform::run_event_loop(
            event_loop,
            platform::Platform::new(app, None).with_android(android),
        )
    })();
    if let Err(e) = result {
        log::error!("{e}");
    }
}

/// iOS entry point, called from the Xcode project's `main`. Never returns
/// on success (UIKit owns the run loop); returns 1 on failure.
#[cfg(target_os = "ios")]
#[no_mangle]
pub extern "C" fn atlante_ios_main() -> i32 {
    init_logging();
    let result = (|| -> Result<(), String> {
        let (pack, _) = app::open_pack(None)?;
        let app = app::App::new(pack, app::AppOptions::default())?;
        let event_loop =
            winit::event_loop::EventLoop::new().map_err(|e| i18n::tf("ciclo eventi: {}", &[&e]))?;
        platform::run_event_loop(event_loop, platform::Platform::new(app, None))
    })();
    match result {
        Ok(()) => 0,
        Err(e) => {
            log::error!("{e}");
            1
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn desktop_args() {
        let v = |s: &[&str]| s.iter().map(|x| x.to_string()).collect::<Vec<_>>();
        let d = parse_desktop_args(&v(&["--pack", "a.pack", "--lod", "1", "--msaa", "1"])).unwrap();
        assert_eq!(d.pack, Some(PathBuf::from("a.pack")));
        assert_eq!(d.lod, Some(1));
        assert_eq!(d.msaa, Some(1));
        assert!(parse_desktop_args(&v(&["--wat"])).is_err());
    }
}

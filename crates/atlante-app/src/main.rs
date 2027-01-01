//! Desktop binary: windowed app, or `--shot` headless screenshots.

// No console window on Windows; see `desktop.rs` for what `--shot` prints.
#![windows_subsystem = "windows"]

fn main() {
    atlante_app::run();
}

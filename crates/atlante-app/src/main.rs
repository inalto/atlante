//! Desktop binary: windowed app, or `--shot` headless screenshots.

// The console subsystem is kept on Windows on purpose: `--shot` prints its
// result and errors there, and reviewers run it from a terminal.

fn main() {
    atlante_app::run();
}

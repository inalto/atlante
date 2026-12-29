# Rust UI + 3D stack for the anatomy atlas (checked 2026-12-08)

## Recommendation: (a) winit + wgpu + egui with a custom event loop (not eframe)

Pin this set; it resolves to a single wgpu and type-checks on the Windows host. It was not built for Android or iOS (no mobile Rust targets are installed on this machine).

```toml
egui       = "0.38.0"
egui-wgpu  = { version = "0.38.0", features = ["winit"] }
egui-winit = { version = "0.38.0", default-features = false, features = ["android-game-activity"] } # add clipboard/links/x11/wayland on desktop
wgpu       = "30.0.2"     # NOT 31
winit      = { version = "0.30.13", features = ["android-game-activity"] }
# transitive: android-activity 0.6.1, naga 30.0.2
```

- **Do not use wgpu 31.0.1** (released 2026-12-04/05): egui-wgpu 0.38.0 requires `wgpu ^30.0`.
- **Do not use winit 0.31.0-beta.5**: egui-winit 0.38.0 requires `winit ^0.30.13`.
- **MSRV**: egui 0.38 needs Rust 1.95; cargo 1.100 is fine.
- **Probe**: the first `cargo check` failed once in `libm 0.2.16` (195 errors); an immediate re-run finished cleanly with no changes, so I treat it as transient.

### Why this stack
- **Triangle budget**: you own the wgpu render pass, so there is no batch clamp like macroquad's. Use static vertex/index buffers per mesh, `u32` indices and `multi_draw_indexed` where available.
- **Picking**: render an ID pass (`R32Uint` + depth) and read back one pixel on tap.
- **Highlight**: per-object uniform or an outline pass.
- **Transparency**: a depth pre-pass plus a sorted or weighted-blended OIT pass.
- **Phone performance**: 1–3 M triangles on phones is my estimate, not benchmarked. Plan LOD or meshlets and frustum culling, and avoid MSAA 4x on tile GPUs.
- **UI in the same pass**: draw egui after the 3D scene with `egui_wgpu::Renderer`, or embed 3D in a panel through `egui_wgpu::CallbackTrait` (present in 0.38).
- **UI quality**: custom fonts via `FontDefinitions`, full `Style`/`Visuals` theming, `animate_bool`/`animate_value`. 0.37 added kinetic scrolling with rubber-banding (#8662/#8663); 0.35 made drag-to-scroll touch-only (#8181).
- **Why not eframe**: its Android support is only `NativeOptions.android_app`. A custom loop lets you control surface loss on Suspend/Resume, insets and the keyboard.

### Android entry point: GameActivity
- Use `android-activity 0.6.1` through winit's `android-game-activity` feature, with `#[no_mangle] fn android_main(app: AndroidApp)` and `EventLoop::builder().with_android_app(app)`.
- android-activity 0.6.1 (2026-03) requires the Gradle dependency `androidx.games:games-activity:4.4.0` and is no longer compatible with 2.0.2.
- It adds `TextInputAction` and `InputEvent::TextAction`.
- GameActivity is the only route to real IME (GameTextInput). NativeActivity gives a keyboard with key events only, which is the cause of the current macroquad keyboard patch.
- AccessKit in eframe is also GameActivity-only (a `compile_error!` otherwise).
- **Build from Windows**:
  1. `rustup target add aarch64-linux-android armv7-linux-androideabi x86_64-linux-android`
  2. `cargo install cargo-ndk` (4.1.2)
  3. `cargo ndk -t arm64-v8a -o app/src/main/jniLibs build --release`
  4. `gradlew assembleRelease` in a small Gradle project with a `GameActivity` subclass. This produces APK or AAB.
- **Tool status**:

| Tool | Version | Status |
|---|---|---|
| cargo-ndk | 4.1.2 | Recommended; needs Gradle for packaging |
| cargo-apk | 0.10.0 (2023-11) | NativeActivity only, no Java compile; unsuitable for GameActivity |
| cargo-apk2 | 1.5.0 (2026-10) | Active, compiles Java/Kotlin; a single-maintainer alternative, not tested |
| xbuild | 0.2.0 on crates.io (2022) | Repo description says "(unmaintained)"; Slint docs say use the git version; avoid |
| cargo-mobile2 | 0.23.0 (2026-11) | Active but Tauri-oriented |

### iOS
- winit 0.30 uses UIKit and wgpu uses Metal. Build a `staticlib` or bin for `aarch64-apple-ios` and `aarch64-apple-ios-sim`.
- Wrap it in an Xcode project with `cargo-xcode` 1.11.2 or a hand-made project via xcodegen.
- It needs a Mac for build and signing; it is not possible from Windows.
- egui-winit 0.38 already fills `safe_area_insets` on iOS (`safe_area.rs`, iOS-only).

### Known pitfalls
1. **Android safe area**: egui-winit has no Android implementation. Read insets yourself (`AndroidApp::content_rect()` or JNI `WindowInsets`) and set `RawInput.safe_area_insets` or pad the root panel.
2. **Android IME**: winit 0.30.x shows the keyboard via `Window::set_ime_allowed` but emits no `Ime` events.
   - The real-IME PRs are still unmerged drafts: rust-windowing/winit #4451 (0.30.x), #4459 (master), #4837.
   - egui issues #5590 ("Keyboard not opening under Android"), #3890 and #3802 are still open.
   - Budget for a small JNI/GameTextInput shim, or search-field input via key events, plus re-calling `set_ime_allowed(true)` on tap. The keyboard height comes from insets.
3. **Surface lifecycle**: create the wgpu surface on `Resumed` and drop it on `Suspended`. egui 0.34.3 fixed related hangs (#8171).
4. **iOS keyboard**: winit's FEATURES.md marks "Keyboard events" as unsupported on iOS; text arrives through IME.
5. **Android clipboard and links**: these are cfg'd out in egui-winit; use JNI.
6. **Old Android GPUs**: keep both `vulkan` and `gles` wgpu features. Driver quirks on Adreno/Mali were not verified.
7. **Upgrade cadence**: egui releases roughly every 6–8 weeks and wgpu quarterly. Upgrade both together.

## Fallback: (d) Slint 1.19.1 with its wgpu integration
- Features `unstable-wgpu-30`, `renderer-femtovg-wgpu`, `backend-android-activity-06`.
- It has the best-documented mobile story: safe-area and virtual-keyboard-area support since 1.15, safe-area Window properties in 1.16, iOS since 1.12 (tech preview then), and official Android docs covering cargo-apk, cargo-apk2 and cargo-ndk + Gradle.
- Caveats:
  - The wgpu API is marked `unstable-*`.
  - The Android docs require `NativeActivity`, min SDK 26, and recommend NDK r30 (you have r27; the Skia renderer may crash, so use femtovg or set `FORCE_SKIA_BUILD=1`).
  - The licence is `GPL-3.0-only OR Slint-Royalty-free-2.0 OR commercial`. Read the royalty-free terms before committing; it is not MIT/Apache like egui, wgpu and winit.

## Why not the others

| Option | Versions today | Verdict |
|---|---|---|
| (b) Bevy + bevy_egui | bevy 0.20.1 (MSRV 1.97.1), bevy_egui 0.43.1 | bevy_egui requires `egui ^0.36`, two releases behind. Same winit 0.30/wgpu 30 underneath, so the same IME and safe-area gaps, plus ECS weight and breaking migrations every ~4 months. Binary-size claim (typically much larger) is not measured. |
| (c) macroquad/miniquad | macroquad 0.4.16 (2026-07), miniquad 0.4.11, egui-macroquad 0.17.3 (2025-05), egui-miniquad 0.16.0 | The egui bridge is stale against egui 0.38. GL-only, with the batch clamp and patched keyboard you already hit. Dead end for 1–3 M triangles. |
| (e) Makepad | makepad-widgets 1.0.0 on crates.io (2025-05); repo pushed today | Development is effectively git-only. Custom DSL and shaders, own build tool (`cargo makepad`), no wgpu. Embedding custom 3D meshes and picking is unverified. Risky. |
| (f) Dioxus/Tauri + WebGL | dioxus 0.7.10 (0.8.0-alpha.4), tauri 2.13.0 (3.0.0-alpha.6), cargo-mobile2 0.23.0 | Best native keyboard, IME and text. But 3D runs in the system WebView (WebGL2/WebGPU, JS/wasm boundary, variable Android WebView performance and memory limits), and it is not a pure-Rust renderer. Only viable if the UI were mostly text. |

## Not verified
- Android and iOS compilation of the recommended set.
- Real-device frame rates at 1–3 M triangles.
- Binary sizes. My estimate, unmeasured: egui+wgpu release `.so` around 8–15 MB per ABI with `opt-level="z"`, LTO and strip; Bevy larger; macroquad smallest.
- cargo-apk2 behaviour on a Windows host.
- Whether Slint 1.19 iOS is still a tech preview.
- Bevy 0.20 mobile notes.

## Sources
- crates.io API (`cargo search`, `/api/v1/crates/<name>` and dependency endpoints)
- https://github.com/emilk/egui/releases
- https://github.com/rust-windowing/winit/pull/4451
- https://raw.githubusercontent.com/rust-windowing/winit/v0.30.x/FEATURES.md
- https://raw.githubusercontent.com/rust-mobile/android-activity/main/android-activity/CHANGELOG.md
- https://docs.slint.dev/latest/docs/slint/guide/platforms/mobile/android/
- https://slint.dev/blog/slint-1.15-released
- https://github.com/rust-mobile/xbuild
- https://github.com/emilk/egui/issues?q=is%3Aissue+is%3Aopen+android+keyboard

Probe project (scratch, safe to delete): C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/stackres/probe/Cargo.toml
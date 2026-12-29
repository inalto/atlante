# Audit: D:/Apps/atlante/atlante-rs (read-only, no build run)

Everything below was read from source unless marked UNVERIFIED. No dataset content reproduced.

## 0. Environment mismatches found (verified by `ls` / `rustup` / `cargo search`)
- `C:/Users/alain/AppData/Local/Android/Sdk` has **no `ndk/` dir**, only `build-tools/33.0.2` and `platforms/android-33`. `build_apk.py` hardcodes `build-tools/36.0.0` + `platforms/android-35`; `atlante-rs/.cargo/config.toml` hardcodes `ndk/27.2.12479018/.../aarch64-linux-android26-clang.cmd`. The script cannot run as-is on this machine.
- `rustup target list --installed` gives only `x86_64-pc-windows-msvc` (no `aarch64-linux-android`).
- `miniquad-0.4.11` sources are not in `~/.cargo/registry/src` (the script needs its `java/` folder).
- JDK/JRE used by the script live inside the repo: `D:/Apps/atlante/work/jdk/jdk-21.0.13.1+2`, `work/jre/jdk-21.0.13.1+2-jre`.
- Stack in `Cargo.lock`: macroquad 0.4.16, miniquad 0.4.11, egui-macroquad 0.17.3 (egui 0.31.1, egui-miniquad 0.16.0), glam 0.27.0, quad-snd 0.2.8. `cargo search` today: macroquad 0.4.16, miniquad 0.4.11, egui-macroquad 0.17.3 are still latest; egui is at 0.38.0, so this stack is pinned 7 egui releases behind.
- `docs/platforms.md` states the old dataset and all `work/export_*.py` scripts derive from a proprietary Unity app; coordinate conventions, view cameras, pins and audio maps all come from it.

## 1. Reuse vs drop

**Generic, worth porting**
- `crates/atlas-render/src/format.rs` (346 lines, std-only): `AMSH2` container. Header: texture-stem table, then per-mesh index (name, structure id, u64 offset, vertex/index counts, flags normals/uvs, texture index, RGBA tint), then raw LE f32/u32 blobs. `MeshDb::open` (file, seek per mesh) / `MeshDb::from_bytes` (memory), `MeshDbWriter` (streams to temp file, then prepends index). Clean. Limits: no bounding boxes, no LOD field, no compression/quantisation, u32 indices always, `for_structure` is a linear scan, `Mem` path copies bytes per load, `File` path reopens the file per load.
- Chunking in `scene.rs::to_gpu_impl`: splits triangles into ≤9,900 verts / ≤4,900 indices with a per-chunk remap. **Only needed for macroquad's batcher**; drop it on wgpu or similar. The baked Lambert-into-vertex-colour (0.35 + 0.65·N·L, fixed light) is a macroquad workaround too.
- `MeshPart` grouping by texture, and AABB → `center`/`radius` for camera framing: generic idea, trivially rewritten.
- `PackVfs` / `Vfs` trait in `atlas-data/src/dataset.rs` lines 30-87: `APACK1` pack (count, name/offset/len index, raw data), `DirVfs` vs in-memory. Generic. Note the offsets are absolute into the buffer and `read` copies.
- `atlas-data/src/obj.rs` (74 lines): minimal OBJ parser. Takes only the position index from `f` tuples (wrong for OBJs with separate vn/vt indices), no polygon triangulation. Replace with `tobj` or a glTF importer rather than reuse.
- Orbit camera (`App::camera`, `update_camera`): yaw/pitch spherical orbit around the bounds centre, reach = radius × 2.2 × zoom, pitch clamp ±1.5 rad, zoom clamp 0.2..10. About 40 lines, portable.
- Picking (`pick_pin`): projects marker points with the view-projection matrix and takes the nearest within 18-20 px; click-vs-drag threshold 6 px. Reusable for markers only. **There is no mesh picking** (no ray cast, no ID buffer).
- Lazy texture loading (`tex_queue` / `tex_known` / `tex_cache`, `pump_textures`): one PNG decoded per frame on the main thread, cache never evicted. Pattern reusable, implementation should become background decode + LRU.
- IME bridge (end of `App::ui`): `ctx.output(|o| o.ime.is_some())` → `miniquad::window::show_keyboard`. Idea reusable; code is egui-macroquad-specific.
- Headless screenshot mode (`--shot file --query q | --id sid`): useful test harness pattern.
- Search algorithm shape in `search.rs` (prefix-index hits, then name prefix rank 100, substring rank 200, dedup, truncate): reusable shape, but it is O(n) per keystroke, has no diacritic folding, and its header says it mirrors the original app's search manager.

**Dataset-specific, drop**
- `atlas-data/src/dataset.rs` (except Vfs/PackVfs), `model.rs` (XML/JSON registry schemas, word index, Latin terms, content entries, mesh join tables), `LANGUAGES`, `definition_text`.
- `atlas-cli` entirely; `atlas-render/src/bin/meshconv.rs` and `viewer.rs` (tied to `Dataset`).
- `scene.rs`: `Frame::{Inspect,Upright}` axis swaps, LH→RH X mirror + winding flip, `to_gpu_baked`, `load_baked`, `NodeXform`, `load_structures` with its main-scene variant map, the LOD-by-name dedupe and name-substring fallback in `load_structure`.
- `atlas-app/src/lib.rs`: all seven `set_*` JSON loaders (audio index, landmarks, views, main scene, attachments, microviews, eye scene), `apply_view` / `apply_micro_view` camera conversions (÷10, y−1.5), `pin_pos`, and the structs `ViewSub`, `MicroView`, `AttachPin`, `Pin`.
- All of `D:/Apps/atlante/work/export_*.py`, `pack_dataset.py` contents, `work/dataset`, `work/extract`, `work/dump`, `il2cppdumper`, and `D:/Apps/atlante/origin`.

## 2. atlas-app/src/lib.rs architecture (1296 lines, one file)
- **State**: one `App` struct with ~30 fields mixing data (`Dataset`, `MeshDb`), UI state (search text, results, `selected`, language), the current scene (`Option<Loaded>`), caches (textures, sounds), seven dataset maps, and camera (`yaw`, `pitch`, `dist`, optional absolute view target/distance). Held in a `RefCell`.
- **UI**: a single `egui::SidePanel::left` (default 300 px): title, language combo, search box, results list (max height 220), then the selected structure: name + audio button, id/system/region line, Latin terms, definition scroll, view buttons, microview buttons, landmark list (max height 180), attachment label, mesh stats.
- **Input**: polled macroquad mouse state. Left-drag orbits, wheel zooms, click picks a marker, gated by `ctx.wants_pointer_input()`.
- **Loop** (`run()`): Android shows a two-line loading screen and `load_file`s whole assets into RAM; desktop opens a directory. Per frame: egui pass → `pump_textures().await` → `pump_audio().await` → `update_camera` → `draw_scene` (clear, `draw_mesh` per chunk, `draw_sphere` markers) → `egui_macroquad::draw()` → `next_frame()`.
- **Entry points**: `main.rs` `#[macroquad::main]`; Android `#[macroquad::main(window_conf)]` with `sample_count: 0` plus an exported `quad_main` shim.

**Weaknesses**
- No touch gestures: no pinch zoom, no two-finger pan, no pan at all; wheel-only zoom means Android cannot zoom. Orbit gain is fixed (`delta × 4.0`), no inertia, no camera animation.
- Fixed 300 px side panel, no responsive or portrait layout, no safe-area insets, no DPI scaling, default egui theme and fonts (emoji button glyph depends on font coverage).
- No whole-body scene, layers, hide/isolate/transparency, or tap-to-select on the model; one structure (or one curated set) at a time.
- No depth-correct translucency, no real lighting (baked shade does not follow the camera), no MSAA on Android, markers are spheres with no occlusion handling or labels.
- All work on the main thread: mesh load and chunking on selection, PNG decode, audio decode. Android holds the 530 MB mesh file plus the content pack in RAM (`load_file` returns `Vec<u8>`), and the APK is about 774 MB.
- Renders continuously (no on-demand redraw), bad for battery.
- UI strings hardcoded in English, search language fixed by the combo; search runs only when non-empty (stale results on clear); `.expect()` panics on missing data; errors silently swallowed elsewhere.
- No browse/hierarchy, history, favourites, back navigation or persisted settings. `select()` linearly scans the structure list and Latin terms.
- Three near-identical copies of the tint/part-merge loop in `scene.rs`; pointer arithmetic to recover an index in `load_baked`.
- Workspace cannot use `[workspace.dependencies]` (comment in root `Cargo.toml`, cargo-quad-apk legacy).

## 3. Android pipeline: D:/Apps/atlante/work/build_apk.py (192 lines)
1. `cargo build --release --lib -p atlas-app --target aarch64-linux-android` → `target/aarch64-linux-android/release/libatlas_app.so` (linker/ar from `.cargo/config.toml`, NDK clang API 26).
2. Write an inline `AndroidManifest.xml`: package `dev.atlante.app`, min SDK 26, target 35, GLES 3.0 required, fullscreen no-action-bar theme, `.MainActivity` with `configChanges`. It has no `android.app.lib_name` meta-data, because miniquad uses its own Java activity, not NativeActivity.
3. Copy miniquad's `java/MainActivity.java` + `QuadNative.java` from the cargo registry, replace `TARGET_PACKAGE_NAME` and `LIBRARY_NAME`, and apply three string patches: (a) `requestFocus()` + `SHOW_FORCED`; (b) `onCreateInputConnection` returns a `BaseInputConnection` forwarding `commitText` / `deleteSurroundingText` as native char and key events (Enter 66, Del 67); (c) remove char emission from `onKey` to avoid doubled characters. These are brittle exact-match replaces with no check that they applied.
4. `javac -cp android.jar` → `.class`; `java -cp build-tools/lib/d8.jar com.android.tools.r8.D8 --lib android.jar` → `classes.dex`.
5. `aapt2 link -o unsigned.apk -I android.jar --manifest … -A <assets> -0 pack -0 bin -0 png -0 ogg -0 json` (stored uncompressed because miniquad does a single `AAsset_read`).
6. Python `zipfile` appends `lib/arm64-v8a/libatlas_app.so` (STORED) and `classes.dex`.
7. `zipalign -f -p 4`.
8. `keytool -genkeypair` debug keystore (`dist/debug.keystore`, standard debug alias/passwords) if missing.
9. `apksigner.jar sign`, then `verify --verbose` → `D:/Apps/atlante/dist/atlante.apk`.

**Adapting to another windowing stack**: steps 5-9 are stack-neutral. For winit + `android-activity` (NativeActivity), steps 3-4 disappear: set `android:hasCode="false"`, use `android.app.NativeActivity` with `<meta-data android:name="android.app.lib_name" android:value="…">`. GameActivity would instead need its Java/AAR classes dexed. Gaps to fix regardless: arm64 only, debug signing only, no AAB, no resources or icon (`aapt2 compile` step absent), `zipalign -p 4` is 4 KB alignment while 16 KB page-size devices need `-P 16` and a 16 KB-aligned `.so` (UNVERIFIED whether NDK 27 defaults suffice; check current Play requirements), and SDK/NDK versions must be auto-detected rather than hardcoded. UNVERIFIED: whether `cargo-apk2` / `xbuild` / `cargo-ndk` are currently a better replacement; I did not check the web.

iOS: the docs give only an untested `cargo-mobile2` recipe; nothing has been built for macOS or iOS.
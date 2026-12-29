# Pacchetti di piattaforma (desktop)

## Linux

Pacchetti di sviluppo necessari per compilare (Debian/Ubuntu; i nomi di altre distribuzioni sono analoghi):

```
sudo apt install build-essential pkg-config libx11-dev libxcb1-dev libxkbcommon-dev \
  libxkbcommon-x11-dev libwayland-dev libxcursor-dev libxi-dev libxrandr-dev \
  libvulkan-dev libgl1-mesa-dev
```

Per eseguire servono solo: un driver Vulkan (o OpenGL) per la GPU, `libxkbcommon`, e X11 o Wayland
(`wayland-dlopen` è attivo: le librerie Wayland si caricano a runtime).
La feature `clipboard` di egui-winit usa X11/Wayland; senza di essi il copia/incolla non funziona.

NON verificato: la build completa di `atlante-app` su Linux (su Windows e' stato provato solo
`cargo check --target x86_64-unknown-linux-gnu`, che passa; il collegamento no).

Installazione manuale del lanciatore (dopo `tools/build-desktop.sh`):

```
install -Dm755 dist-open/linux-x86_64/atlante ~/.local/bin/atlante
install -Dm644 dist-open/linux-x86_64/atlante.pack ~/.local/bin/atlante.pack
install -Dm644 packaging/linux/atlante.desktop ~/.local/share/applications/atlante.desktop
# Icona: copiare un PNG 256x256 (da produrre) in ~/.local/share/icons/hicolor/256x256/apps/atlante.png
```

## macOS (bundle .app, NON TESTATO)

Struttura minima, da creare a mano dopo `tools/build-desktop.sh` (richiede Mac):

```
Atlante.app/Contents/Info.plist
Atlante.app/Contents/MacOS/atlante
Atlante.app/Contents/Resources/atlante.pack      (facoltativo: il pack e' gia' incorporato)
Atlante.app/Contents/Resources/Atlante.icns      (da produrre)
```

`Info.plist` minimo: `CFBundleExecutable=atlante`, `CFBundleIdentifier=app.atlante.anatomia`,
`CFBundleName=Atlante`, `CFBundlePackageType=APPL`, `CFBundleShortVersionString=0.2.0`,
`LSMinimumSystemVersion=11.0`, `NSHighResolutionCapable=true`.

Firma e notarizzazione: `codesign --deep --options runtime --sign "Developer ID Application: ..." Atlante.app`
poi `xcrun notarytool submit`. Binario universale: compilare `aarch64-apple-darwin` e `x86_64-apple-darwin`
e unirli con `lipo -create`. Il pack e' gia' incorporato nell'eseguibile (include_bytes), quindi il file accanto e' facoltativo.

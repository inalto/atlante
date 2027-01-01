# Pacchetti di piattaforma (desktop)

## Windows

`tools\build-desktop.ps1` compila e prepara in `dist-open/` la cartella, lo zip e, se c'è
[Inno Setup 6](https://jrsoftware.org/isdl.php), `atlante-<versione>-windows-x86_64-setup.exe`, ciascuno con la somma SHA-256.

L'installer (`packaging/windows/atlante.iss`) installa in `%LOCALAPPDATA%\Programs\Atlante` senza diritti di amministratore e
aggiunge Atlante al menu Start e all'elenco delle app. Una versione nuova si installa sopra la vecchia e le preferenze restano.
Se Atlante è aperto chiede di chiuderlo. Opzioni utili: `/VERYSILENT` e `/ALLUSERS` (per tutti gli utenti, da amministratore).

L'installer e l'eseguibile non sono firmati: Windows può mostrare un avviso di SmartScreen. Per firmarli con SignPath
Foundation: [istruzioni](../docs/firma-windows.md). `-Eseguibile <file>` crea i pacchetti da un `atlante.exe` già pronto.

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

`tools/build-desktop.sh` compila e prepara `dist-open/linux-<arch>/` e `dist-open/atlante-<versione>-linux-<arch>.tar.gz`
con la somma SHA-256. Dopo averlo estratto, `sh installa.sh` copia Atlante in `~/.local/share/atlante` e lo aggiunge al menu
delle applicazioni; `sh installa.sh --rimuovi` lo toglie.

## macOS

Sul Mac servono Rust con i due target e gli strumenti da riga di comando di Xcode:

```
rustup target add aarch64-apple-darwin x86_64-apple-darwin
tools/build-desktop.sh
```

Lo script crea `Atlante.app` universale (Apple Silicon e Intel, macOS 11 o successivo), con icona e `Info.plist`
(`packaging/macos/Info.plist`, versione presa da `Cargo.toml`), e lo zip con la somma SHA-256.

Senza altre indicazioni la firma è locale («ad hoc») e su un altro Mac Gatekeeper blocca l'app. Per distribuirla serve un
certificato «Developer ID Application» e un profilo di `notarytool`:

```
xcrun notarytool store-credentials atlante        # una volta sola; chiede le credenziali Apple
FIRMA="Developer ID Application: ..." NOTARIZZA=atlante tools/build-desktop.sh
```

Va eseguito nel Terminale del Mac: da SSH il portachiavi è bloccato e la firma non riesce.

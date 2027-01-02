# Atlante

Atlante è un atlante 3D di **anatomia umana, muscoli e cinesiologia**, scritto in Rust per
Windows, Linux, macOS, Android e iOS. È un progetto originale che usa **solo dati con licenza aperta**:
si può ruotare e ingrandire il corpo, selezionare le strutture, isolarle o sfumarle, togliere
gli strati uno alla volta e vedere i movimenti articolari con i ruoli di agonisti, sinergisti e antagonisti.
L'interfaccia è in italiano o in inglese, sempre con il nome latino accanto, e si adatta a telefono, tablet e desktop.

Stato: **versione 0.5.0, in sviluppo**. Una sola lingua per tutta l'applicazione (italiano o inglese) con il nome latino sempre visibile, copia di nome e descrizione negli appunti, pagina per segnalazioni e correzioni, vasi linfatici superficiali riportati sotto la pelle. Il corpo femminile è provvisorio (vedi Limiti noti). Tutte le schermate (Esplora, Cerca, Sfoglia, Studio con preferiti e quiz,
Altro con impostazioni, glossario e crediti) funzionano su desktop; le piattaforme mobili non sono ancora
state compilate (vedi la tabella di verifica).

## Dati e licenze

| Dato | Fonte | Licenza |
|---|---|---|
| Modelli 3D, zone di inserzione, nomi multilingue | Z-Anatomy (si basa su BodyParts3D) | CC BY-SA 4.0 |
| Modello 3D dei reni (file FJ3145, FJ3147), identificativi FMA | BodyParts3D 4.0 | CC BY 4.0 (verificata sulla pagina ufficiale, aggiornata il 27/02/2025). Il `License.txt` di Z-Anatomy cita per BodyParts3D la licenza precedente, CC BY-SA 2.1 JP: i crediti riportano entrambe le attribuzioni |
| Superfici della corteccia cerebrale (giri e solchi, tramite Z-Anatomy) | "Brain for Blender" di Anderson M. Winkler (brainder.org) | CC BY-SA 3.0 (verificata sulla pagina della fonte; provenienza controllata con `tools/check_brainder.py`) |
| Lobi della ghiandola mammaria, dotti e seni galattofori | Human Reference Atlas (HuBMAP), K. Browne e H. Schlehlein | CC BY 4.0 (geometria adattata) |
| Zone della prostata (periferica, di transizione, centrale), stroma fibromuscolare della prostata e proporzioni dell'utricolo prostatico | Human Reference Atlas (HuBMAP), K. Browne e H. Schlehlein (segmentazioni prostata VH, DOI `10.48539/HBM545.CTNV.442`) | CC BY 4.0 (geometria riallineata e partizionata su griglia condivisa senza sovrapposizioni nell'involucro della prostata dell'atlante; nel pack sotto CC BY-SA 4.0 con attribuzione per scheda) |
| Posizione dei 4 rilievi schematici dei meati ureterici (maschili e femminili, sinistro e destro) | Human Reference Atlas (HuBMAP), da trigono e orifizi delle vesciche VH maschile e femminile (DOI `10.48539/HBM722.RMHQ.397`, `10.48539/HBM595.LMKX.573`); forma del rilievo schematica | CC BY 4.0 (allineamento posizionale) e CC BY-SA 4.0 (forma schematica; attribuzione completa nella scheda) |
| Sfinteri uretrali interni (maschile e femminile) | Modelli originali costruiti sul collo vescicale dell'atlante (`tools/parts_zz_verified.py`) | CC BY-SA 4.0 (schematici, non da scansione) |
| Ossa dell'anca femminili dedicate (sx/dx) e relativo midollo osseo rosso | Deformazione morbida delle mesh `Hip bone` di Z-Anatomy e del midollo schematico originale dell'anca dell'atlante (`tools/parts_female_pelvis.py`) | CC BY-SA 4.0 (schematici, non da scansione) |
| Fatti sui muscoli (origine, inserzione, innervazione, azione) | Wikidata | CC0 |
| Brevi testi introduttivi | Wikipedia (it) | CC BY-SA 4.0 |
| Brevi descrizioni in inglese (definizioni incluse in Z-Anatomy) | Wikipedia (en) | CC BY-SA 3.0 |
| 100 descrizioni in italiano (`data/curated/descriptions_it_wiki.json`), con titolo e indirizzo della voce nella riga «Fonte» | Wikipedia (it) | CC BY-SA 4.0 |
| 509 note originali in italiano, 407 anche in inglese (`data/curated/descriptions_bilingual.json`) | Scritte per Atlante; quelle verificate su studi specifici ne citano il PMID | CC BY-SA 4.0 |
| Schede muscolo, cinesiologia (con capsule e legamenti di ogni articolazione), descrizioni di legamenti, capsule e parti di muscolo, glossario | scritti per Atlante (`data/curated/`) | CC BY-SA 4.0 |
| 48 modelli 3D originali: legamenti cranio-cervicali, cartilagini articolari di anca, spalla, ginocchio e caviglia, tre legamenti di ginocchio e caviglia, pulegge A1–A5, placche palmari, espansioni degli estensori, aponeurosi bicipitale (schematici, non da scansione) | costruiti per Atlante sulle ossa e sui tendini di Z-Anatomy (`tools/model_original.py`, `tools/model_hand.py`) | CC BY-SA 4.0 |
| Circa 1000 parti aggiunte o rifatte (apparato digerente, urogenitale maschile, testa e organi di senso, encefalo e midollo, nervi, muscoli e legamenti minori, vasi e linfatici, torace, cute e midollo osseo) | in gran parte costruite per Atlante sulle strutture di Z-Anatomy; circa 80 usano direttamente la geometria di BodyParts3D 4.0 (`tools/parts_*.py`; la fonte è scritta nella scheda di ciascuna) | CC BY-SA 4.0 (BodyParts3D: CC BY 4.0) |
| Caratteri Inter e Source Serif 4 | — | SIL OFL 1.1 |
| Icone dell'interfaccia (parte dell'app, non del pack) | Phosphor Icons via `egui-phosphor` | MIT |

* **Pack dati** (`assets/atlante.pack`): CC BY-SA 4.0. Chi lo ridistribuisce deve attribuire le fonti
  e mantenere la stessa licenza. Dettagli e testi di attribuzione in [`LICENSE-DATA.md`](LICENSE-DATA.md);
  l'app li mostra in Altro > Crediti.
* **Codice sorgente** e texture: [GNU GPL, versione 3 o successiva](LICENSE) (`GPL-3.0-or-later`), © 2026 Martini Multimedia s.a.s.
  La GPL non riguarda i dati, che restano CC BY-SA 4.0 (vedi `LICENSE-DATA.md`).
* Escluse dal pack perché derivate da fonti non commerciali o senza licenza verificabile: orecchio interno,
  rene di Z-Anatomy (sostituito dal rene di BodyParts3D) e sostanza bianca cerebrale. Orecchio interno e sostanza bianca
  presenti nell'atlante sono modelli originali. I **nervi cranici** (54 oggetti) sono inclusi per decisione del proprietario,
  con la licenza CC BY 4.0 dichiarata da Z-Anatomy per il modello dell'Università di Dundee, non verificabile
  alla fonte (vedi `LICENSE-DATA.md`).
* **Le cartelle `crates/atlas-*` (e il loro `assets`) e `meshes/` (modelli estratti da un'app commerciale, comprese le
  versioni rielaborate in `meshes/improved`) non sono nel repository. Le prime sono codice precedente e NON fanno parte
  dell'app a dati aperti**: Atlante non le usa, non le legge e non le distribuisce.

## Struttura del repository

```
crates/
  atlante-core     modello di dominio, formato pack (lettura/scrittura), ricerca
  atlante-pack     strumento desktop: export grezzo + dati curati -> assets/atlante.pack
  atlante-render   renderer wgpu: scena, camera, picking, contorni, ghost
  atlante-app      winit + egui: interfaccia adattiva; libreria (android_main, atlante_ios_main) + binario `atlante`
  atlas-*          codice precedente, NON parte di Atlante (non compilarlo, non usarlo)
tools/             make_textures.py (texture dei tessuti), blender_export.py, import_bp3d.py, model_original.py, model_hand.py, parts_common.py, parts_<area>.py (parti aggiunte), parts_zz_verified.py con i moduli parts_zz_common.py, parts_voxpart.py, parts_relax.py, zz_boundary.py (passo di completamento verificato) e parts_female_pelvis.py (ossa dell'anca e midollo femminili dedicati), check_raw.py, check_brainder.py, fetch_wikidata.py, script di build (build-*.ps1/.sh)
data/curated/      JSON scritti a mano (muscoli, cinesiologia, descrizioni, glossario, crediti); corrections/ = correzioni all'export
data/wikidata/     export normalizzati (CC0 / estratti Wikipedia)
build-data/        sorgenti scaricate, export grezzo, screenshot (grande, non versionato)
assets/            atlante.pack, textures/, fonts/
android/           progetto Gradle (GameActivity)
ios/               project.yml per XcodeGen
packaging/         .desktop Linux, note sul bundle macOS e sui pacchetti di sistema
dist-open/         output degli script di build desktop
docs/              DESIGN.md (contratto), research/ (stack, UX, modelli, dati)
```

Con Cargo usare sempre `-p atlante-app` (o gli altri crate `atlante-*`), mai l'intero workspace.

## Ricostruire il pack dati da zero

Il pack incluso (`assets/atlante.pack`) è già pronto; questi passi servono solo per rigenerarlo.

1. **Sorgenti**: `build-data/sources/zanatomy/` con `Z-Anatomy.zip` (contiene `Startup.blend`) e `TA2.csv`
   dal repository Z-Anatomy. Il `.blend` non va mai eseguito con gli script automatici abilitati.
2. **Export da Blender** (Blender installato, modalità senza interfaccia):
   ```
   blender -b --factory-startup --disable-autoexec <Startup.blend> --python tools/blender_export.py -- build-data/raw
   ```
   produce `build-data/raw/manifest.json`, `meshes.raw`, `tissue.raw` ed `export_log.json` (contratto in `docs/DESIGN.md`, sezione 5).
   Controllo: `python tools/check_raw.py` (serve numpy; va bene il Python incluso in Blender).
3. **Reni da BodyParts3D** (facoltativo): scaricare dall'archivio ufficiale
   <https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/> `partof_BP3D_4.0_obj_99.zip` e
   `isa_BP3D_4.0_obj_99.zip`, estrarli in `build-data/sources/bp3d/obj/`, poi
   `python tools/import_bp3d.py` (numpy). Scrive `build-data/raw_bp3d/` (stesso contratto dell'export,
   più `validation.json` con le distanze di controllo); il packer la usa da sola se esiste.
   **Modelli originali Atlante**: `blender -b --factory-startup --python tools/model_original.py` (circa 20 s) scrive
   `build-data/raw_atlante/`; anche questa cartella viene usata da sola se esiste. Legge solo `build-data/raw` e si ferma
   se un pezzo non è chiuso, non tocca le ossa a cui si fissa o entra nell'osso per più di 2 mm.
   **Parti aggiunte per area**: `blender -b --factory-startup --python tools/parts_<area>.py` scrive `build-data/raw_<area>/`.
   Alcune aree si adattano a quelle già scritte, quindi l'ordine conta: `testa`, `encefalo`, `muscoli`, `torace`, `digestivo`,
   `urogenitale`, `vasi`, `nervi`, `pelle`, poi `femminile_interni`, `femminile_perineo`, `femminile_vasi`. Blender esce con codice 0 anche se lo script si ferma: controllare nel registro la riga
   `wrote N objects`. Le correzioni agli oggetti di Z-Anatomy (lato, nome, oggetti doppi o fuori posto) sono dichiarate in
   `data/curated/corrections/*.json`; una regola che non trova il suo oggetto ferma la costruzione del pack.
   **Mammella**: il modello finito (`mammella_femminile.glb` e `parti.json`, prodotti da `tools/parts_femminile_mammella.py`
   con i modelli dello Human Reference Atlas in `build-data/sources/hra/female`) sta in `build-data/consegna_mammella/`;
   `blender -b --factory-startup --python tools/import_mammella.py` lo converte in `build-data/raw_femminile_mammella/`,
   aggiunge il lato destro e apre il tessuto sottocutaneo del torace. Specifica in `docs/prompt-mammella-femminile.md`.
   **Passo di completamento anatomico verificato** (1 gennaio 2027): richiede i GLB del Visible Human dello Human Reference Atlas
   `build-data/sources/hra/do/3d-vh-m-prostate.glb` (DOI `10.48539/HBM545.CTNV.442`), `3d-vh-m-urinary-bladder.glb`
   (`10.48539/HBM722.RMHQ.397`), `3d-vh-f-urinary-bladder.glb` (`10.48539/HBM595.LMKX.573`) e
   `build-data/sources/hra/library/VH_Male__v1.2__VH_M_Urethra.glb` (per l'allineamento dell'uretra prostatica), dalla libreria 3D
   <https://humanatlas.io/3d-reference-library>. Un unico comando:
   ```
   blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tools/parts_zz_verified.py
   ```
   Scrive `build-data/raw_zz_verified/`, che il packer legge per ultima fra le cartelle `raw_*`. Scarta i pezzi aperti, quelli che
   escono dall'organo e quelli che attraversano i vicini; i motivi sono in `build-data/zz_verified_report.json`. Le correzioni
   di sola classificazione (20 legamenti e 9 cartilagini della laringe) sono in `data/curated/corrections/zz_completeness.json`.
   **Bacino osseo femminile dedicato** (1 gennaio 2027): non usa GLB esterni né l'HRA; legge le mesh baseline `Hip bone.l/.r`
   di Z-Anatomy e il midollo schematico dell'anca dell'atlante (più `content_after.json`, se presente, per classificare il
   sistema dei vicini nella soglia di verifica). Comando:
   ```
   blender -b --factory-startup --disable-autoexec --python-exit-code 1 --python tools/parts_female_pelvis.py
   ```
   Scrive `build-data/raw_zz_fem_pelvis/` (4 oggetti `body` femminile: `Hip bone` sx/dx e `Red bone marrow of hip bone` sx/dx).
   Le regole in `data/curated/corrections/zz_female_pelvis.json` assegnano `body` maschile alle 4 ossa/midolli dell'anca
   preesistenti senza rimuoverle. Sacro, coccige, femori, acetaboli condivisi e muscoli restano con `body` nullo.
4. **Dati Wikidata** (facoltativo, già in `data/wikidata/`): `python tools/fetch_wikidata.py` (solo libreria standard).
5. **Costruzione del pack**:
   ```
   cargo run --release -p atlante-pack -- build
   cargo run --release -p atlante-pack -- info assets/atlante.pack
   ```
   I percorsi predefiniti sono relativi alla radice del repository (`--raw`, `--extra-raw`, `--curated`,
   `--wikidata`, `--ta2`, `--out`, `--report`). `--extra-raw` sostituisce l'export aggiuntivo predefinito
   (ogni cartella `build-data/raw_*` con un manifest; una stessa cartella si carica una volta sola), `--no-extra-raw` costruisce dal solo `--raw`.
   Il rapporto è in `build-data/pack_report.json` (anche le suddivisioni fatte, sezione `split`, i gruppi d'organo,
   `organ_groups`, le correzioni alla gerarchia dell'export, `hierarchy_fixes`, e gli oggetti esclusi per licenza,
   `excluded_licence`).
   Controllo facoltativo della provenienza della corteccia: scaricare da <https://brainder.org/research/brain-for-blender/>
   `pial_Full_obj.tar.bz2` e `pial_Destrieux_obj.tar.bz2`, estrarli in `build-data/sources/brainder/pial_full/` e
   `.../pial_destrieux/`, poi `python tools/check_brainder.py` (numpy; va bene il Python di Blender).
6. Ricompilare l'app: il pack viene incorporato con `include_bytes!`.

## Eseguire e compilare

Requisiti comuni: Rust stabile recente (egui 0.38 richiede Rust 1.95 o successivo) e una GPU con Vulkan, Metal o DirectX 12.

### Windows
```
cargo run --release -p atlante-app
tools\build-desktop.ps1          # produce in dist-open\ la cartella, lo zip e l'installer
```
L'installer richiede Inno Setup 6: vedi `packaging/README.md`. L'app non apre una console; lanciata da un terminale vi
scrive i messaggi, ma PowerShell e cmd non aspettano la fine: per `--shot` in uno script usare `Start-Process -Wait`.

### Linux
Pacchetti di sistema e file `.desktop`: vedi `packaging/README.md`.
```
tools/build-desktop.sh           # produce dist-open/linux-<arch>/
```
### macOS
```
tools/build-desktop.sh           # produce dist-open/macos-universal/Atlante.app e lo zip; firma: vedi packaging/README.md
```
### Android
Prerequisiti (lo script li controlla e dà istruzioni in italiano): target Rust
`aarch64-linux-android` e `x86_64-linux-android`, `cargo install cargo-ndk`, Android SDK
(`ANDROID_HOME`, piattaforma 35), un NDK (consigliato r28+: pagine da 16 KB di default), JDK 17+,
Gradle 8.9+ (una volta: `cd android; gradle wrapper --gradle-version 8.10.2`; il jar del wrapper non è nel repository).
```
tools\build-android.ps1 -ControllaSolo   # solo verifica dei prerequisiti
tools\build-android.ps1                  # APK debug in android\app\build\outputs\apk\
tools\build-android.ps1 -Variante release
```
Equivale a: `cargo ndk -t arm64-v8a -t x86_64 -o android/app/src/main/jniLibs build --release -p atlante-app --lib`
seguito da `gradlew assembleDebug` in `android/`. Versione richiesta da android-activity 0.6.1:
`androidx.games:games-activity:4.4.0`. Su mobile il livello di dettaglio predefinito è LOD 1 (~0,8 M triangoli) e MSAA 1.

### iOS (richiede un Mac)
```
tools/build-ios.sh [sim|device|both]     # cargo (staticlib) + xcodegen + xcodebuild
```
Per il dispositivo servono un Team ID Apple (`DEVELOPMENT_TEAM=...`) e la firma.

### Opzioni da riga di comando (desktop)
`--pack <file>` usa un pack diverso (altrimenti `atlante.pack` accanto all'eseguibile, poi quello incorporato),
`--lod 0|1`, `--msaa 1|4`, `--help`. Il registro è su stderr (su Android in logcat con tag `atlante`,
su iOS nel registro del dispositivo tramite NSLog); `ATLANTE_LOG=info` lo abilita.
`ATLANTE_CONFIG_DIR=<cartella>` sposta il file delle preferenze (`atlante-preferenze.json`), utile per test e
installazioni portatili.

## Code signing policy

Le versioni per Windows non sono ancora firmate. È in preparazione la domanda a SignPath Foundation: regole di firma, ruoli e
privacy sono in [docs/code-signing-policy.md](docs/code-signing-policy.md), i passaggi in [docs/firma-windows.md](docs/firma-windows.md).

## Modalità screenshot

Rende una vista fuori schermo con lo stesso percorso di disegno dell'app e scrive un PNG (utile per i test visivi):
```
atlante --shot out.png --size 780x1688 --scale 2 --theme dark --select "biceps brachii"
atlante --shot out.png --size 1440x900 --scale 1 --screen sfoglia --script "tab:regioni;wait:10"
```
Parametri: `--size LxA` (64..8192), `--scale` (0,5..4), `--theme dark|light`,
`--screen esplora|cerca|sfoglia|studio|altro`, `--select <chiave o nome>`, `--script "cmd;cmd;..."`.
Comandi dello script (`nome[:argomento]`): `select`, `open`, `hover`, `focus`, `reset`, `view:front|back|left|right|top`,
`isolate`, `hide`, `ghost`, `showall`, `undo`, `attachments:on|off`, `peel`, `unpeel`, `layer:<n>`, `system:<nome>:on|off`,
`movement:<articolazione>/<movimento>`, `movement:off`, `sheet:peek|half|full`, `panel:open|closed`, `layers:open|closed`,
`screen:<nome>`, `search:<testo>`, `tab:<nome>`, `fav`, `menu`, `back`, `wait:<frame>`, `theme`, `textscale`,
`lang:it|en`, `body:m|f`,
`lefthanded`, `reducemotion`, `add:<chiave>`, `zoom:<x>`, `orbit:<destra>,<su>`. Per `select`, `open` e `hover` si può
aggiungere il lato alla chiave (`hip bone|l` o `|r`). In caso di errore il processo termina con codice diverso da zero.
`--loading` cattura la schermata di caricamento a circa il 40 %. Ganci per i test visivi (variabili d'ambiente,
inattive se assenti): `ATLANTE_SFOGLIA` apre una pagina di Sfoglia (es. `movimenti:elbow/elbow_flexion`),
`ATLANTE_STUDIO_DEMO` esegue passi del quiz (es. `level:i;start:a;pick:1;verify`), `ATLANTE_CREDITI=licenze` apre
il testo della licenza del primo font in Crediti (`gpl` quello della GPL), `ATLANTE_CONFIG_DIR` rende persistenti le preferenze anche in
modalità screenshot.

La matrice completa (telefono 390×844 pt a 2×, tablet 820×1180, desktop 1440×900; tema scuro e chiaro;
tutte le schermate, caricamento e testo al 200 %) si rigenera con `tools/shots-matrix.sh`
in `build-data/ui-shots/final/`. `ATLANTE_BIN=<eseguibile>` usa un'altra build (utile se
`target/release/atlante.exe` è in esecuzione e quindi bloccato).

## Aspetto realistico e texture

Altro › Impostazioni › Grafica 3D › «Aspetto dei tessuti»: **Realistico** (fibre, rilievo, rugosità e riflessi),
**Semplice** (tinte piatte per sistema) o **Automatico** (realistico sul computer, semplice su telefono e tablet).
Negli screenshot: `--look realistic|simple`.

Le texture in `assets/textures/` sono disegnate da zero da uno script e incorporate nell'eseguibile; per rigenerarle
(circa 50 s, serve numpy: va bene il Python incluso in Blender) e poi ricompilare l'app:
```
python tools/make_textures.py [--only bone]
```

### Lingua

`Altro › Impostazioni › Lingua` vale per tutta l'applicazione: menu, pulsanti, nomi, schede dei muscoli, movimenti, glossario,
quiz e descrizioni, in *Italiano* o *English*. Il nome latino compare sotto quello della lingua scelta.

* Se una descrizione manca nella lingua scelta compare nell'altra, e il titolo lo dice. Ogni testo ha la propria riga «Fonte».
* Frasi dell'interfaccia: in italiano nel codice, dentro `t("…")` o `tf("…", …)`; l'inglese è in
  `crates/atlante-app/lang/en/*.json`. Un test fallisce se una frase non ha la traduzione.
* Testi clinici (schede, articolazioni, movimenti, glossario): italiano in `data/curated/*.json`, inglese in
  `data/curated/english/*.json`, con la frase italiana come chiave. Chi cambia una frase italiana deve cambiare anche la chiave.
* Nomi latini aggiunti dal progetto: `data/curated/corrections/zz_latino.json`; ogni regola dice se il termine è ufficiale
  (TA2 o TA98) o solo descrittivo.
* Il packer parte dalle definizioni inglesi di Z-Anatomy e applica, nell'ordine, `descriptions.json` (111 note),
  `descriptions_it_wiki.json` (100) e `descriptions_bilingual.json` (509). Una nota riempie solo le lingue senza testo; con
  `replace` sostituisce quelli esistenti. Con `body` vale per un solo corpo.

### Copia e segnalazioni

Nella scheda di ogni struttura «Copia nome e descrizione» mette negli appunti nome, nome latino, dati del muscolo, descrizione e
fonte. «Segnala un errore» apre nel browser una nuova segnalazione su <https://github.com/inalto/atlante/issues>, già compilata
con struttura, corpo e versione; l'app non invia nulla da sola. La stessa pagina si raggiunge da
`Altro › Impostazioni › Segnalazioni e correzioni`.

## Stato della verifica

**2 gennaio 2027, versione 0.5.0** (Windows 11 x86_64): pack con 4463 strutture, 52,1 MB, 0 problemi di validazione; 229 test
superati, 0 falliti; `clippy` senza avvisi.

* **Vasi linfatici superficiali degli arti**: uscivano dalla pelle fino a 12,5 mm (gamba) e 7,8 mm (braccio). Ora 221
  strutture linfatiche su 222 sono tutte sotto la pelle nei due corpi; in quella dell'arto inferiore destro lo 0,6 % dei punti
  sporge al massimo di 0,2 mm. In cambio, dove la pelle quasi tocca l'osso, sfiorano la tibia fino a circa 2 mm.
* **Inglese**: 2024 testi clinici su 2024 tradotti e riletti con un controllo automatico indipendente, **non da un anatomista
  né da un madrelingua**. Nessuna struttura è più senza nome latino: degli 82 nomi aggiunti 29 sono ufficiali, 53 descrittivi.
* **Non provati** a mano il tasto di copia e l'apertura del browser; il testo copiato e l'indirizzo sono coperti dai test.

**1 gennaio 2027, versione 0.4.1** (Windows 11 x86_64): stessi dati della 0.4.0; 220 test superati, 0 falliti; `clippy`
senza avvisi. Installer provato in modalità silenziosa: installazione, aggiornamento da una versione precedente, rifiuto con
Atlante aperto, disinstallazione senza residui. Avviso di aggiornamento provato con la finestra aperta: la 0.3.0 pubblicata
propone la 0.4.0. **Non provati** su un altro PC e con l'installazione per tutti gli utenti (`/ALLUSERS`).

**1 gennaio 2027, versione 0.4.0** (Windows 11 x86_64): pack con 4463 strutture (263 solo femminili, 160 solo maschili),
4305 con modello 3D, 52,0 MB; 0 problemi di validazione, 233 schede di muscolo su 233 con il modello; 220 test superati, 0
falliti; `clippy` senza avvisi.

* **Parti nuove**: zone della prostata, stroma fibromuscolare e utricolo, sfinteri uretrali interni, meati ureterici, ossa
  dell'anca femminili con il loro midollo. Le mesh sono state controllate con misure e riguardate nell'app.
* **Anca femminile**: è quella maschile deformata. Le ali iliache sono più larghe di circa 5 mm per lato; l'acetabolo e la
  sinfisi restano quasi fermi.
* **Descrizioni**: nessuna struttura ne è priva (prima erano 658). I 608 testi aggiunti sono stati riletti uno per uno
  con un controllo automatico indipendente, che ne ha fatti correggere 365. Fra gli errori trovati, le falangi descritte come la
  falange militare greca: uno era già nella 0.3.0, insieme al palmo della mano descritto come una palma.
* **Nessun anatomista** ha rivisto parti e testi nuovi. **Non provato** su telefono, su WebGL e con la finestra aperta.

**31 dicembre 2026, versione 0.3.0** (corpo femminile): pack con 4452 strutture (260 solo femminili, 148 solo
maschili; 51,8 MB), 0 problemi di validazione, 233 schede di muscolo su 233 con il modello; 216 test superati, 0 falliti;
`clippy` senza avvisi. Nomi, descrizioni e livelli del corpo maschile non cambiano con l'aggiunta della mammella. Le giunzioni
della pelle del torace femminile sono state controllate con misure sulle mesh e un'analisi automatica di cinque viste, **non a
vista**. **Nessun anatomista** ha rivisto il corpo femminile. Le descrizioni delle strutture comuni ai due corpi
sono state rilette per i riferimenti a organi di un solo sesso: 16 testi riscritti o aggiunti.

**29 dicembre 2026, versione 0.2.0** (circa 1000 parti aggiunte o rifatte): pack con 4195 strutture e 4044 modelli 3D
(LOD 0 3 001 139 triangoli, LOD 1 800 127; 44,9 MB), 0 problemi di validazione, 136/136 capsule, legamenti e cartilagini
delle articolazioni risolti, 230 schede di muscolo su 233 con il modello; 207 test superati, 0 falliti; `clippy` senza
avvisi. Un controllo indipendente dell'insieme (nomi, lati, doppioni, compenetrazioni a campione, oltre 60 schermate) ha
trovato quattro difetti, poi corretti: 18 muscoli disegnati come tendini, i nomi scambiati di parte ascendente e
discendente del trapezio, macchie sul retto femorale destro, colore del legamento rotondo del fegato. Fotogramma
1920×1200 su RTX 3080 Ti Laptop: LOD 0 con MSAA 4× 1,9 ms, LOD 1 senza MSAA 0,8 ms; scena pronta in 1,1–1,9 s.
Matrice di 172 schermate rigenerata senza errori, otto riguardate. **Non provato** su telefono, su WebGL/GLES e nella finestra interattiva.

**29 dicembre 2026, texture e aspetto realistico**: pack in formato 2 (24 990 930 byte, rigenerato identico,
0 problemi di validazione); 196 test superati, 0 falliti; `clippy` senza avvisi; circa venti schermate dell'app
controllate a vista. Fotogramma 1920×1200 su RTX 3080 Ti Laptop: LOD 0 con MSAA 4× 1,50 ms (semplice 1,08 ms), LOD 1
senza MSAA 0,62 ms (semplice 0,47 ms). **Non provato** su telefono, su WebGL/GLES e nella finestra interattiva; la
matrice completa di screenshot non è stata rigenerata.

**29 dicembre 2026**, dopo l'aggiunta dei 48 modelli originali (stessa macchina): pack con 3446 strutture e 3993 mesh, 0 problemi
di validazione, 136/136 capsule, legamenti e cartilagini delle articolazioni risolti; 190 test superati, 0 falliti; `clippy`
senza avvisi; nuove parti controllate a vista in alcune schermate dell'app. La matrice completa di screenshot non è stata
rigenerata. La tabella riporta le prove dell'8 e 9 dicembre.

La tabella riguarda le prove su **questa macchina Windows 11 (x86_64)** dell'8 e 9 dicembre 2026, salvo dove indicato. "Provato" significa eseguito qui con esito reale.

| Cosa | Esito |
|---|---|
| `cargo build --release -p atlante-app` | Provato il 9 dicembre 2026: nessun avviso (in `target/release`) |
| `cargo clippy -p atlante-core -p atlante-pack -p atlante-render -p atlante-app --all-targets -- -D warnings` | Provato: nessun avviso |
| `cargo test --release -p atlante-core -p atlante-pack -p atlante-render -p atlante-app` | Provato il 9 dicembre 2026: 190 test superati (app 88, core 41, pack 41 + 1 del binario, render 14 + 5 su GPU, eseguiti su RTX 3080 Ti), 0 falliti; 3 esempi di documentazione ignorati |
| `atlante-pack build` + `atlante-pack info` | Provato il 9 dicembre 2026: 0 problemi di validazione, `info` esce con 0; 3349 strutture (3902 mesh; LOD0 1 506 769 triangoli, LOD1 510 382), 233/233 schede collegate (201 con modello 3D, 32 «Senza modello 3D»), 79/79 movimenti con tutte le chiavi risolte (74 con un modello per ogni muscolo), 113/113 capsule e legamenti delle articolazioni risolti, 62 descrizioni curate applicate a 119 strutture; 2 strutture con nome italiano ancora inglese; nessun oggetto escluso dal packer per licenza (nervi cranici reintegrati); pack 21 145 801 byte. Tronco encefalico, cervelletto, sesamoidi, capsule, «togli uno strato» e crediti controllati a vista in `build-data/ui-shots/finale-r2/` |
| Test di comportamento sul pack reale (`behaviour_tests`): isola/nascondi/annulla, Mostra tutto, strati, preferiti in due avvii, tocco sul bicipite, inserzioni, vista posteriore, rivelazione automatica (diaframma, grande psoas, sovraspinato con rotazione), cambio di qualità 3D dal vivo | Provati: superati |
| Ricerca sul pack reale (38 interrogazioni, comprese «spalla», «tendine di achille», «valvola tricuspide», es. «bicip» → Bicipite brachiale prima di Bicipite femorale; tolleranza di un errore di battitura) | Provata: test superati (compreso quello di latenza) |
| Avvio dell'app con finestra (release, GPU NVIDIA RTX 3080 Ti Laptop, Vulkan) | Provato il 9 dicembre 2026: viva dopo 20 s, nessun panic né errore nel registro, scena LOD 0 (1,51 M triangoli) pronta in 1,3–1,5 s, ~310 MB di working set. **A riposo** (finestra ferma, nessun input) usa circa l'1 % di un core: la build precedente ridisegnava di continuo alla frequenza dello schermo (~165 fotogrammi/s, 30–37 % di un core) perché rispondeva con un nuovo ridisegno a ogni `RedrawRequested`; corretto. Con `ATLANTE_LOG=debug` il registro riporta i fotogrammi disegnati (nessuna riga se la scena è ferma). Trascinamento col mouse simulato via Win32 (`SetCursorPos`/`mouse_event`): ~580 fotogrammi in 5 s durante il trascinamento, poi di nuovo nessuno; l'effetto visivo della rotazione in finestra non è stato guardato |
| Matrice di 172 screenshot (26 viste × 3 dimensioni × 2 temi + caricamento e 7 viste al 200 % sul telefono, nei due temi) con `tools/shots-matrix.sh` | Rigenerata il 9 dicembre 2026 dopo la revisione in `build-data/ui-shots/final-r2/`, 0 errori (4 min 7 s); controllate a vista Esplora iniziale (rispetto al pack precedente alle suddivisioni differisce lo 0,7 % dei pixel campionati: decimazione), cuore, quiz e crediti. Matrice precedente: Le 5 viste nuove (`nuovo_*`: interossei dorsali della mano, capsula metacarpofalangea dell'indice, lungo del collo, pagina del ginocchio con capsula e legamenti, cuore) controllate a vista; Esplora iniziale confrontata con la matrice precedente: invariata; vedi `build-data/ui-shots/final/` |
| `cargo check -p atlante-app --target x86_64-unknown-linux-gnu` | Provato in una passata precedente (solo controllo dei tipi); **non ripetuto** dopo le ultime modifiche |
| `cargo check -p atlante-app --target aarch64-linux-android` | **Fallito** per mancanza dell'NDK: `android-activity` compila C++ e non trova `clang++`. Il codice Rust specifico di Android (`android_main`, inset, percorso delle preferenze, logger per logcat) quindi **non è stato compilato** |
| `cargo check -p atlante-core -p atlante-render --target aarch64-linux-android` | Provato in una passata precedente: riuscito |
| `tools/build-android.ps1 -ControllaSolo` | Provato in una passata precedente: elenca i prerequisiti mancanti e trova il JDK di Android Studio |
| Build dell'APK, progetto Gradle, versioni di AGP/Kotlin, installazione su dispositivo o emulatore | **Non provato** (NDK, Gradle e cargo-ndk assenti) |
| Build Linux (x86_64) con `tools/build-desktop.sh` | Provato il 31 dicembre 2026: compila e disegna una schermata fuori schermo. **Non provati** la finestra interattiva e il lanciatore nel menu |
| Build macOS universale con `tools/build-desktop.sh` | Provato il 31 dicembre 2026 su un Mac Apple Silicon: gli eseguibili arm64 e x86_64 (questo con Rosetta) disegnano la schermata iniziale. **Non provati** la finestra interattiva e un Mac Intel vero |
| iOS (`ios/project.yml`, `tools/build-ios.sh`, `atlante_ios_main`, logger NSLog) | **Non provato** |
| Prestazioni su telefono reale con 0,5–1,5 M triangoli | **Non misurate** |
| Tastiera su schermo (IME) e inset su Android | **Non provati**; note in `docs/research/stack.md` |
| Clic e tasti reali dentro Cerca, Sfoglia e Studio | **Non provati** a mano: coperti da test unitari e dai ganci degli screenshot |

**Controllo aggiornamenti** (`crates/atlante-app/src/update.rs`, solo computer): all'apertura l'app chiede a GitHub l'ultima
release pubblica e, se è più recente, propone di aprirne la pagina; non scarica né installa nulla da sola e non invia dati
personali. Si disattiva in Altro > Impostazioni. Provato con un server locale nei test e con una richiesta vera. La versione è quella di `Cargo.toml`; il tag della
release deve essere `vX.Y.Z`.

Limiti noti:

* **BodyParts3D**: la pagina ufficiale della licenza (aggiornata il 27/02/2025) indica CC BY 4.0; il `License.txt`
  di Z-Anatomy, scritto prima, chiede l'attribuzione «BodyParts3D - The Database Center for Life Science -
  CC-BY-SA 2.1 Japan». `credits.json` riporta entrambe le attribuzioni (dettagli in `LICENSE-DATA.md`).
* **Nervi cranici**: inclusi per decisione del proprietario; la licenza CC BY 4.0 del modello di origine (Università di Dundee) è dichiarata da Z-Anatomy ma non verificata alla fonte (vedi `LICENSE-DATA.md`).
* **Il corpo femminile è provvisorio.** Si sceglie fra corpo maschile e femminile; il femminile ha organi interni, perineo, vasi e
  mammella propri, e ora anche ossa dell'anca e loro midollo osseo rosso dedicati; usa per il resto le strutture del maschile
  (resto dello scheletro — compresi sacro, coccige e femori —, muscoli, proporzioni). Difetti aperti:
  * perineo: sotto il grande labbro la fascia lata femminile rientra e l'adduttore lungo affiora per circa 1,5 cm² per
    lato, fino a 5 mm; restano contatti fino a circa 3 mm fra parti vicine;
  * mammella: alcuni vasi e nervi passano dentro il grande pettorale, i lobi modellati sono 10 invece di 15-20, il confine
    fra regione pettorale e regione laterale del torace è a zig-zag, un legamento affiora di circa 1 mm.
* **Molte parti aggiunte sono schematiche**: posizione, forma e misure seguono l'anatomia tipica descritta dalle fonti, non
  una scansione; la scheda di ogni parte lo dice. Restano piccole compenetrazioni fra parti morbide vicine (per lo
  più sotto i 3 mm, fino a circa 1 cm fra mesentere, anse e loro vasi). Le varianti anatomiche non sono rappresentate.
* **Anche le parti aggiunte nella 0.4.0 sono schematiche.** Le zone della prostata seguono segmentazioni del Visible Human
  adattate alla prostata dell'atlante. Le ossa dell'anca femminili mostrano solo in parte le differenze reali: apertura
  superiore e arcata pubica sono quasi quelle maschili. Muscoli, legamenti e zone di inserzione restano quelli comuni, quindi
  alcuni muscoli toccano di più l'ala iliaca; selezionando il medio gluteo di lato, l'osso si sfuma da solo.
* **Lingua delle descrizioni**: 1619 strutture hanno il testo in italiano e in inglese, 1586 solo in italiano, 1258 solo in
  inglese: queste compaiono nell'altra lingua, con un avviso nel titolo.
* **Strutture fuori dalla pelle**: il nervo trasverso del collo (fino a 7 mm), il grande auricolare (5 mm) e l'arteria discendente
  del ginocchio (8 mm) affiorano in parte.
* **Classificazione di alcune parti del cervello**:
  Alcuni giri e solchi della corteccia cerebrale, lobuli cerebellari e radici o canali nervosi e liquorali precedentemente senza
  descrizione appartengono al sistema `Nervi` perché nel ramo di gerarchia dell'atlante ereditano il sistema di
  *Cervello*/*Cervelletto*/*Tronco encefalico*: le loro descrizioni ne descrivono correttamente la natura anatomica
  (solco/giro/lobulo/canale liquorale, non nervo periferico), ma la loro classificazione di sistema non è stata cambiata.
* Borse, guaine e retinacoli sono nel sistema Legamenti (il modello non ha sistemi dedicati): in Cerca e
  nelle schede una borsa, per esempio la «Borsa bicipitoradiale», compare quindi come «Legamenti».
* «Cuore», «Encefalo» (con «Cervello», «Cervelletto», «Tronco encefalico») sono voci di gruppo senza mesh propria
  sopra le parti di Z-Anatomy; il rene viene da BodyParts3D. Alcuni errori di gerarchia dell'export sono corretti
  dal packer (`fix_hierarchy` in `atlante-pack/src/raw.rs`): midollo allungato destro senza collezione, base del
  peduncolo e nucleo del trocleare messi sotto il mesencefalo, parti sinistre agganciate al gemello destro. Il nucleo
  del nervo accessorio resta fuori dal tronco encefalico: Z-Anatomy lo mette nel midollo spinale, come la
  Terminologia Anatomica, anche se la sua mesh si trova all'altezza del midollo allungato. Sinonimi comuni non presenti nei nomi si aggiungono a
  mano in `SYNONYMS` (`atlante-core/src/search.rs`): tendine di Achille, cervello → encefalo, reni, tendine rotuleo,
  menischi interno/esterno, collaterali di ginocchio e gomito, legamento di Bertin, sesamoidi tibiale/peroneale,
  lacerto fibroso, cuffia degli estensori, placche volari. Le pulegge e l'espansione degli estensori del pollice
  non sono modellate.
* Le capsule e i legamenti delle articolazioni (`ligaments` in `kinesiology.json`) coprono 19 articolazioni su 20:
  la trapezio-metacarpale
  del pollice non ha una capsula propria nel modello.
* Alcuni nomi italiani di TA2 erano sbagliati (vena polmonare chiamata «polmone», «valvola canina», cuspidi
  aortiche dette «valvola», refusi nei bronchi e nelle arterie polmonari): quelli trovati sono corretti in
  `FIX_IT` (`atlante-pack/src/names_it.rs`), ma i circa 3300 nomi non sono stati riletti uno per uno.
* Gli strati di «Togli uno strato» vengono da un test a raggi più una tabella di coppie superficiale/profondo
  (`ORDER` in `atlante-pack/src/layers.rs`); il lato sinistro e il destro hanno sempre lo stesso strato.
  Le coppie non in tabella possono restare in un ordine approssimativo. Il test usa mesh semplificate con un
  rapporto fisso (`LAYER_MESH_RATIO`), indipendente dal budget dei LOD, e conta come un solo muscolo le parti
  suddivise di uno stesso oggetto: aggiungere geometria altrove non sposta più gli strati delle altre strutture
  (rispetto al pack precedente alle suddivisioni cambiano solo i muscoli cricoaritenoidei laterale e posteriore,
  uno strato più in profondità).
* Due oggetti di Z-Anatomy restano doppi: «Central canal» (mesh e curva) e la vena del ventricolo
  sinistro disegnata due volte («Vena inferiore» e «Vena posteriore del ventricolo sinistro», sinonimi TA).
* Le strutture sfumate (ghost) restano molto trasparenti (12 % più l'effetto bordo): in tema scuro una zona
  sfumata davanti allo sfondo, accanto a muscoli opachi, si legge come un grigio tenue.
* Il livello di dettaglio cambia dal vivo, ma la scena viene ricostruita a pezzi per qualche istante
  (avanzamento in un avviso e in Impostazioni); provato dal test automatico, non a mano.
* Il logger per logcat (Android) e per il registro di iOS è scritto ma non è mai stato compilato.
* Le icone del lanciatore per Android sono segnaposto; iOS non ne ha.

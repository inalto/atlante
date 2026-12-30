# Atlante — progetto (dati aperti)

Atlante di anatomia umana, muscoli e cinesiologia. Applicazione Rust originale
per Windows, Linux, macOS, Android e iOS. Usa **solo dati a licenza aperta**.
I vecchi crate `atlas-*` e i loro asset NON vengono usati né letti dal nuovo codice.

Report di ricerca completi: `docs/research/*.md` (stack, modelli-3d, dati-muscoli, ux, codice-esistente).

## 1. Stack (versioni verificate il 2026-12-08)

```toml
egui       = "0.38.0"
egui-wgpu  = { version = "0.38.0", features = ["winit"] }
egui-winit = { version = "0.38.0", default-features = false }   # + feature per piattaforma
wgpu       = "30.0.2"      # NON 31
winit      = "0.30.13"     # NON 0.31 beta; su Android feature "android-game-activity"
glam       = recente compatibile
lz4_flex   = puro Rust (compressione del pack)
```

Loop eventi custom (`winit::ApplicationHandler`), non eframe. Surface creata su
`Resumed`, distrutta su `Suspended`. Ridisegno su richiesta (niente render continuo).
Android: GameActivity + `cargo-ndk` + progetto Gradle in `android/`. iOS: staticlib + progetto Xcode (serve un Mac).

## 2. Fonti dei dati e licenze

| Dato | Fonte | Licenza |
|---|---|---|
| Mesh 3D, zone di inserzione, nomi multilingue (`TA2.csv`) | Z-Anatomy | CC BY-SA 4.0 |
| ID FMA (facoltativo); mesh dei reni (`tools/import_bp3d.py` → `build-data/raw_bp3d`, stesso contratto della sezione 5) | BodyParts3D 4.0 | CC BY 4.0 |
| Lobi, dotti e seni galattofori (`tools/parts_femminile_mammella.py`) | Human Reference Atlas (HuBMAP) | CC BY 4.0 |
| Fatti sui muscoli (origine, inserzione, nervo, arteria, azione) | Wikidata | CC0 |
| Estratti descrittivi (facoltativi, attribuiti) | Wikipedia it/en | CC BY-SA 4.0 |
| Schede muscolo in italiano, cinesiologia, glossario | scritti ex novo per questo progetto (`data/curated/`) | CC BY-SA 4.0 |
| Font Inter, Source Serif 4 | — | SIL OFL 1.1 |

Esclusi dal pack (derivati da fonti non commerciali o senza licenza chiara secondo
`License.txt` di Z-Anatomy): orecchio interno, rene (sostituito da quello di BodyParts3D), sostanza bianca cerebrale.
I nervi cranici sono inclusi per decisione del proprietario (licenza CC BY 4.0 dichiarata da Z-Anatomy per il modello di Dundee, non verificata alla fonte). La corteccia cerebrale
di Z-Anatomy deriva da "Brain for Blender" (A. M. Winkler, CC BY-SA 3.0), attribuito nei crediti.
Il pack dati risultante è CC BY-SA 4.0; il codice resta separato.

## 3. Layout del repository

```
atlante-rs/
  crates/
    atlante-core     modello di dominio, formato pack (lettura+scrittura), ricerca. Nessuna dipendenza di piattaforma.
    atlante-pack     tool desktop: raw export + dati curati -> assets/atlante.pack
    atlante-render   renderer wgpu: scena, camera, picking CPU, contorni, ghost
    atlante-app      winit + egui: UI adattiva; lib (android_main) + bin `atlante`
  tools/             blender_export.py, script di fetch
  data/curated/      JSON scritti a mano (muscoli, cinesiologia, glossario, crediti)
  data/wikidata/     export normalizzati (CC0)
  build-data/        sorgenti scaricate + export grezzo (grande, non versionato)
  assets/            atlante.pack, fonts/
  android/  ios/     progetti di packaging
```

Workspace: i nuovi crate vanno in `members` e `default-members`; i vecchi `atlas-*` restano dove sono, intatti.

## 4. Sistema di coordinate dell'app

Metri, destrorso, **Y in alto, +Z anteriore, +X = sinistra del soggetto**.
Da Blender (Z su, anteriore −Y): `app = (x, z, −y)`.

## 5. Export grezzo (contratto exporter → packer)

`build-data/raw/manifest.json`
```json
{ "units":"m", "axes":"blender", "objects":[ {
  "name":"Biceps brachii.l", "base":"Biceps brachii", "side":"l|r|null",
  "kind":"mesh|curve|attachment_origin|attachment_insertion",
  "collections":["…dal root alla foglia…"], "parent":"nome|null",
  "attach_of":"base del muscolo se attachment, altrimenti null",
  "color":[r,g,b] , "vcount":0, "tcount":0, "offset":0,
  "definition":"testo o null" } ] }
```
`build-data/raw/meshes.raw`: per oggetto, a `offset`: posizioni `f32 LE ×3×vcount`,
normali `f32×3×vcount`, indici `u32×3×tcount`. Coordinate Blender mondo, triangolato.
Campi facoltativi: `note_it` / `note_source` (descrizione italiana e attribuzione della geometria, usati
per le parti importate da altre fonti); `name_it` / `name_la` / `group` (nomi e gruppo senza mesh delle
strutture che nessuna terminologia elenca singolarmente, es. le pulegge); `materials` (nomi dei materiali)
e `tissue` (offset in `tissue.raw`: un byte per vertice, solo per i primi `tissue_count` se c'è, 1 = tessuto secondario, cioè tendine su un muscolo,
cartilagine su un osso, radice su un dente, parte interna sull'encefalo). Esportazioni aggiuntive con lo stesso contratto (es.
`build-data/raw_bp3d` e le `build-data/raw_<area>` scritte da `tools/parts_<area>.py`) vengono unite dal packer (`--extra-raw`;
di serie tutte le `build-data/raw_*`). Altri campi facoltativi: `replaces` (oggetti che la parte sostituisce) e `set`
(regione, sistema, tessuto, descrizione imposti). `data/curated/corrections/*.json` contiene le correzioni dichiarate
(`atlante-pack/src/fixes.rs`: lato, nome, gruppo, genitore, eliminazione), applicate prima di tutto il resto. `set.body` (`male` | `female`) lega l'oggetto a un solo corpo; senza, è comune ai due. La versione femminile di un oggetto si chiama
`<base> (female)` e ne condivide la voce. Il packer divide in strutture
separate gli oggetti elencati in `crates/atlante-pack/src/split.rs` (parti staccate di uno stesso oggetto).

## 6. Dati curati (contratto autori → packer)

Chiave di join: **nome inglese base in minuscolo** come in `TA2.csv` / Z-Anatomy, senza lato (es. `"biceps brachii"`).

`data/curated/muscles_<area>.json` — array di:
```json
{ "key":"biceps brachii", "name_it":"Bicipite brachiale", "group_it":"Loggia anteriore del braccio",
  "origin_it":["…"], "insertion_it":["…"], "action_it":["…"],
  "innervation_it":"Nervo muscolocutaneo (C5–C7)", "blood_it":"Arteria brachiale",
  "antagonists":["triceps brachii"], "notes_it":"facoltativo" }
```
`data/curated/kinesiology.json`
```json
{ "joints":[ { "id":"shoulder", "name_it":"…", "type_it":"Enartrosi", "bones":["humerus","scapula"],
    "ligaments":["articular capsule of glenohumeral joint","coracohumeral ligament"],
    "movements":[ { "id":"shoulder_flexion", "name_it":"Flessione", "plane_it":"Sagittale",
      "axis_it":"Trasversale", "rom_it":"0–180°", "agonists":["…"], "synergists":["…"],
      "antagonists":["…"], "note_it":"" } ] } ],
  "glossary":[ { "term_it":"Agonista", "def_it":"…" } ] }
```
`ligaments` (facoltativo): chiavi di capsule, legamenti, dischi e labbri che stabilizzano l'articolazione.
L'app li mostra nella pagina dell'articolazione (Sfoglia › Movimenti, «Capsula e legamenti») e, nella scheda
della struttura, la voce «Stabilizza l'articolazione» (cercata anche sugli antenati: una capsula del singolo dito
eredita l'articolazione del gruppo). Chiavi sconosciute = problema di validazione.

`data/curated/descriptions.json` — array di `{ "key":"anterior cruciate ligament", "desc_it":"…" }`: descrizione
italiana originale per ogni struttura con quella chiave (entrambi i lati, gruppi compresi), con fonte
«Atlante, testo originale (CC BY-SA 4.0)». Non sostituisce una descrizione italiana già presente (es. la nota
sull'origine dei reni BodyParts3D); il rapporto del packer la elenca in `curated_descriptions`.
Tutto il testo curato è scritto con parole proprie (fatti anatomici standard), mai copiato da manuali.

## 7. Formato `atlante.pack` (ATLP v2)

```
"ATLP" | u32 version=2 | u32 n_sections
per sezione: [u8;8] tag | u64 offset | u64 len_compressa | u64 len_originale
dati…
```
Sezioni: `CONTENT ` (JSON serde lz4: strutture, muscoli, cinesiologia, glossario, crediti),
`MESHTOC ` (JSON lz4: per mesh e per LOD offset/len dentro MESHDATA, conteggi, AABB),
`MESHDATA` (blob per mesh/LOD, ciascuno lz4 singolarmente → caricamento pigro).
Blob mesh (decompresso): posizioni `u16×3` quantizzate sull'AABB della mesh, normali
ottaedriche `i8×2`, indici `u16` se vcount ≤ 65535 altrimenti `u32`; se il LOD ha `surface`, altri 10 byte per vertice:
due mappe UV (fronte e retro) `i16×4` con v lungo le fibre, peso della mappa frontale `u8`, quota di tessuto
secondario `u8`. MESHTOC riporta anche il tessuto principale (`atlante_core::Tissue`).
Le UV sono calcolate dal packer (`uv.rs`): direzione delle fibre da un campo armonico fra le zone di origine e
inserzione (o fra le due estremità), distanza geodetica per i nervi, anelli per gli orbicolari.
Due LOD: 0 = desktop (~3,0 M triangoli totali), 1 = mobile (~800 k).
L'app incorpora il pack con `include_bytes!` (nessuna API asset di piattaforma); su desktop un file `atlante.pack` accanto all'eseguibile ha la precedenza.

Struttura (in CONTENT): `id u32`, `key`, `name_it`, `name_la`, `name_en`, `system`
(Ossa, Muscoli, Legamenti, Nervi, Arterie, Vene, Linfatico, Organi, Cute/Regioni),
`side`, `region`, `parent`, `layer` (profondità per "togli uno strato"), `mesh` (indice in MESHTOC o none),
`attachments` (zone origine/inserzione con propria mesh), `desc` + attribuzione.

## 8. Renderer

- Un solo vertex buffer + index buffer per tutta la scena; ogni vertice porta l'id oggetto.
  Parametri per oggetto (tinta, stato: visibile/ghost/nascosto, selezionato, hover) in una **data texture** letta con `textureLoad` → 2–3 draw call per frame anche su telefono, nessuno storage buffer.
- Passate: sfondo a gradiente radiale → opachi → ghost (alpha 12 %, fresnel, senza depth write) → contorno selezione a doppio bordo (hull invertito: bianco interno, scuro esterno) → egui.
- La cute (sistema Regioni e labbra, flag `SKIN`) è spostata di 1,5 mm verso l'occhio (`SKIN_LIFT` in `scene.wgsl`), così le fasce sottili che la toccano non affiorano.
- Ombreggiatura stilizzata "tavola scientifica": half-Lambert a 3 luci (key calda, fill fredda, rim), ambient emisferico (aspetto «Semplice»).
- Aspetto «Realistico» (`SceneRenderer::set_realistic`; automatico = acceso su desktop, spento su mobile): colori
  naturali per tessuto (`material.rs`), due texture array 512² × 22 strati (colore + cavità; normale + rugosità +
  altezza) con mipmap e una mappa di riflessione da studio a 5 livelli di sfocatura. Muscoli, tendini e nervi usano
  le UV del pack; gli altri tessuti sono proiettati dai tre assi. Contorni, ghost ed evidenziazioni non cambiano;
  le zone di origine/inserzione restano a tinta piatta. Iride e lamelle del cervelletto sono disegnate dallo shader; cornea,
  camere, cristallino, vitreo e congiuntiva sono vetro in una passata a parte. Texture generate da `tools/make_textures.py`.
- Picking: raggio su CPU (AABB per oggetto, poi triangoli), sincrono; i ghost non sono selezionabili.
- Camera orbitale turntable, elevazione ±89°, pan, zoom verso il cursore, animazione di messa a fuoco 450 ms easeInOutCubic che tiene conto dell'area coperta dai pannelli.
- MSAA 4× desktop, ridotto su mobile. Modalità `--shot file.png` per render fuori schermo (test visivi).

## 9. UX (sintesi; dettagli e token in `docs/research/ux.md`)

Destinazioni: **Esplora** (3D), **Cerca**, **Sfoglia** (Sistemi | Regioni | Movimenti), **Studio** (Preferiti, Quiz), **Altro** (Impostazioni, Crediti e licenze).
La scheda struttura è sempre un pannello sopra il 3D, mai una pagina separata.

| Classe | Layout |
|---|---|
| Compatta (< 600 dp) | barra in basso + foglio a 3 altezze (96 dp / 45 % / 92 %); pulsanti flottanti a destra nei due terzi bassi |
| Telefono orizzontale (altezza < 480 dp) | rail 56 dp a sinistra + pannello laterale 320 dp |
| Media (600–839 dp) | rail 80 dp + viewport + pannello 360 dp richiudibile |
| Estesa (≥ 840 dp) | tre pannelli 280 / flessibile / 380 dp |

Gesti: 1 dito orbita, 2 dita pan, pinch zoom, tocco seleziona, doppio tocco inquadra, pressione lunga menu.
Mouse: sinistro orbita, destro/centrale pan, rotella zoom; tasti I/H/G (isola/nascondi/sfuma), Shift+H mostra tutto, F inquadra, R ripristina, Esc deseleziona, Ctrl+Z annulla, [ ] strati.
Ogni gesto ha un pulsante equivalente. Bersagli 48 dp al tocco, 32 px col puntatore.
Tema scuro e chiaro con i token della specifica UX; selezione mai affidata al solo colore (doppio contorno).
Ruoli cinesiologici: Agonista rosso pieno, Sinergista giallo, Antagonista blu, sempre con icona e testo.
Font: Inter (UI), Source Serif 4 corsivo (nomi latini). Interfaccia in italiano.

## 10. Verifica

`cargo test` sui crate core/pack; `cargo clippy`; avvio su Windows con `--shot` e confronto visivo degli screenshot; `cargo check` per Linux e Android dove la toolchain lo consente. macOS/iOS e APK Android non sono verificabili su questa macchina (niente Mac, NDK assente) e vanno dichiarati come tali.

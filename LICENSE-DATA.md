# Licenza dei dati di Atlante

## Stato

Il file `assets/atlante.pack` (e ogni sua copia: il pack incorporato nell'eseguibile, nell'APK
o nell'app iOS, e le esportazioni dei suoi contenuti) è un'**opera derivata di materiale
CC BY-SA 4.0** (modelli 3D e nomi di Z-Anatomy) ed è quindi distribuito con la licenza

**Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)**
<https://creativecommons.org/licenses/by-sa/4.0/legalcode.it>

Questo significa che chiunque può copiarlo, ridistribuirlo e modificarlo, anche a fini commerciali, a
condizione di (1) **attribuire** le fonti elencate sotto, (2) **indicare le modifiche** apportate
e (3) distribuire le opere derivate con la **stessa licenza** (CC BY-SA 4.0).

La condizione di condivisione alle stesse condizioni riguarda i dati (il pack e i suoi derivati).
Non si estende automaticamente al codice sorgente dell'applicazione, che è un'opera separata: vedi
la sezione "Codice sorgente".

## Texture

Le immagini in `assets/textures/` (colore, rilievo, rugosità, riflessi) sono opera originale del progetto, generate da
`tools/make_textures.py` senza fotografie né immagini di terzi. Non fanno parte del pack; per la loro licenza vale
quanto scritto in "Codice sorgente".

## Modifiche rispetto alle fonti

Il pack è prodotto da `atlante-pack` a partire dalla scena Blender di Z-Anatomy: i modelli sono
stati triangolati, ricampionati in due livelli di dettaglio, quantizzati (posizioni a 16 bit, normali
ottaedriche) e compressi con LZ4; le coordinate sono state convertite nel sistema dell'app
(metri, Y in alto); sono stati aggiunti strati di profondità, regioni, gruppi di muscoli e i testi
curati. Sono stati esclusi i modelli per cui la licenza di Z-Anatomy indica una fonte non
commerciale o senza licenza chiara: orecchio interno, rene, sostanza bianca cerebrale, nervi cranici
(vedi le note sotto).

Altre modifiche alla geometria:

* **Modelli originali aggiunti** (`tools/model_original.py`, `tools/model_hand.py`): 48 strutture assenti in Z-Anatomy (legamenti
  cranio-cervicali, cartilagini articolari, tre legamenti di ginocchio e caviglia,
  pulegge anulari A1–A5, placche palmari metacarpofalangee, espansioni degli estensori, aponeurosi bicipitale),
  costruite sulle ossa e sui tendini di Z-Anatomy.
  Sono opere derivate di Z-Anatomy, con licenza CC BY-SA 4.0. Sono schematiche e non derivano da una scansione.

* **Parti aggiunte o rifatte per area** (`tools/parts_*.py`): circa 1000 oggetti (apparato digerente, urogenitale maschile, testa e organi di senso, encefalo e midollo, nervi, muscoli e legamenti minori, vasi e linfatici, torace, cute e midollo osseo). La maggior parte è costruita da zero o adattata sulle strutture di Z-Anatomy; circa 80
  oggetti usano direttamente la geometria di BodyParts3D 4.0 (CC BY 4.0), allineata al corpo di Z-Anatomy. La fonte di
  ciascuna parte (con i file FJ di BodyParts3D) è nella scheda e negli script. Orecchio interno e sostanza bianca sono modelli
  originali: gli oggetti esclusi di Z-Anatomy non sono stati usati. Sono opere derivate con licenza CC BY-SA 4.0,
  schematiche, non da scansione. Le pagine web consultate sono servite solo a verificare i fatti.
* **Corpo femminile** (`tools/parts_femminile_*.py`, `tools/import_mammella.py`): 258 strutture proprie del corpo femminile
  (organi interni, perineo, vasi e nervi, mammella e pelle vicina). Sono originali o adattate da Z-Anatomy, tranne lobi,
  dotti e seni galattofori, che derivano dal modello della ghiandola mammaria dello Human Reference Atlas (CC BY 4.0,
  <https://doi.org/10.48539/HBM533.BNJL.834>), adattato alla posizione eretta e al torace dell'atlante, semplificato e
  specchiato a destra. Sono schematiche e non sono state riviste da un anatomista.
* **Parti della prostata e riferimenti dei meati ureterici da Human Reference Atlas** (`tools/parts_zz_verified.py`): 9 oggetti
  con attribuzione HRA (5 parti maschili sotto la prostata — zona periferica, di transizione, centrale e stroma fibromuscolare,
  più la sacca dell'utricolo — e 4 rilievi schematici dei meati ureterici: sinistro e destro maschili, sinistro e destro femminili).
  Le zone della prostata usano come priore spaziale le segmentazioni della prostata del Visible Human nel Human Reference Atlas
  (K. Browne e H. Schlehlein, CC BY 4.0, <https://doi.org/10.48539/HBM545.CTNV.442>) e l'utricolo ne ricava le proporzioni; la
  distribuzione in zone non sovrapposte è calcolata per partizione su griglia condivisa a etichette disgiunte
  (`tools/parts_voxpart.py`) dentro l'involucro esterno della prostata dell'atlante, escludendo uretra e dotti. I 4 meati ureterici
  sono rilievi mucosi schematici la cui posizione allinea i trigoni e gli orifizi segmentati delle vesciche maschile e femminile
  del Visible Human (<https://doi.org/10.48539/HBM722.RMHQ.397> e <https://doi.org/10.48539/HBM595.LMKX.573>) ai trigoni della
  vescica dell'atlante. I DOI sono scritti in ogni singola scheda e in `credits.json`; le parti CC BY 4.0 restano attribuite per
  scheda e sono distribuite insieme al resto del pack sotto CC BY-SA 4.0 (la CC BY 4.0 lo consente).
* **Sfinteri uretrali interni** (`tools/parts_zz_verified.py`): 2 modelli originali, maschile e femminile, costruiti sulle mesh
  dell'atlante. Sono schematici, non da scansione, con licenza CC BY-SA 4.0. Lo spostamento di 20 legamenti e 9 cartilagini
  della laringe in un altro sistema non aggiunge geometria e non cambia licenze.
* **Ossa dell'anca e midollo osseo rosso dell'anca femminili dedicati** (`tools/parts_female_pelvis.py`): 4 oggetti
  nuovi in `build-data/raw_zz_fem_pelvis` — `Hip bone (female).l/.r` e `Red bone marrow of hip bone (female).l/.r`, tutti
  `body` femminile. Le ossa dell'anca femminili derivano dalle mesh `Hip bone.l/.r` di Z-Anatomy (CC BY-SA 4.0, attribuzione
  Z-Anatomy in scheda e `source` «za») con deformazione morbida gaussiana schematica; i midolli derivano dai modelli
  schematici originali del midollo dell'anca del progetto Atlante (`raw_torace`, CC BY-SA 4.0, costruiti su Z-Anatomy) con la
  stessa deformazione dell'osso e riproiezione interna alla corticale. Le regole in
  `data/curated/corrections/zz_female_pelvis.json` marcano `body` maschile i 4 corrispondenti modelli condivisi preesistenti
  (senza cancellarli: restano nell'anca del corpo maschile). Nessuna geometria del modello «3d-vh-f-pelvis» dello Human
  Reference Atlas è stata usata nel pack: nessun DOI HRA aggiuntivo. Modelli schematici, non da scansione e non rivisti da
  un anatomista; licenza CC BY-SA 4.0. Il midollo osseo rosso resta un unico gruppo condiviso (senza lato, `body` nullo) che
  comprende anche i due midolli femminili dedicati.
* **Correzioni dichiarate** (`data/curated/corrections/*.json`): lato, nome, gruppo o eliminazione di oggetti di Z-Anatomy
  sbagliati, doppi o sostituiti, con il motivo di ciascuna.
* **Suddivisione di oggetti Z-Anatomy in parti separate** (`crates/atlante-pack/src/split.rs`): gli
  oggetti che in Z-Anatomy riuniscono più strutture come parti staccate sono divisi nelle singole
  strutture, numerate secondo la loro posizione rispetto alle ossa (primo-quinto metacarpo o
  metatarso): interossei dorsali della mano e del piede, lombricali della mano, interossei plantari,
  parti del lungo del collo, sesamoidi dell'alluce, capsule metacarpo-falangee e metatarso-falangee.
  Le copie duplicate di una stessa parte sono state rimosse. La geometria resta quella di Z-Anatomy
  (CC BY-SA 4.0).
* **Reni da BodyParts3D** (`tools/import_bp3d.py`): poiché il rene di Z-Anatomy deriva da un modello
  CC BY-NC ed è escluso, il pack contiene i reni di BodyParts3D 4.0 (file `FJ3145` rene sinistro,
  `FJ3147` rene destro, CC BY 4.0, licenza verificata sulla pagina ufficiale
  <https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html>, aggiornata il 27/02/2025). I modelli
  sono convertiti da millimetri a metri e traslati di (0; 98,15; 74,78) mm, cioè della stessa
  traslazione con cui Z-Anatomy ha posizionato gli organi addominali presi da BodyParts3D (milza e
  ghiandole surrenali coincidono vertice per vertice con i file BodyParts3D, scarto < 0,001 mm).
  Attribuzione: «BodyParts3D, © The Database Center for Life Science licensed under CC Attribution
  4.0 International».

* **Correzioni alla gerarchia dell'export** (`fix_hierarchy` in `crates/atlante-pack/src/raw.rs`): il
  midollo allungato destro riceve la collezione del sinistro, la base del peduncolo e il nucleo del nervo
  trocleare sono messi sotto il mesencefalo, le parti sinistre agganciate in Blender al gemello destro del
  genitore (nuclei del bulbo e del ponte, alcune arterie e nervi) passano al genitore dello stesso lato.
  Nessuna geometria cambia.

## Attribuzione (da `data/curated/credits.json`)

Chi ridistribuisce il pack o un'applicazione che lo contiene deve riportare almeno queste righe
(l'app le mostra in Altro > Crediti):

| Fonte | Licenza | Testo di attribuzione |
|---|---|---|
| **Z-Anatomy** — <https://github.com/Z-Anatomy/Models-of-human-anatomy> | CC BY-SA 4.0 | Modelli 3D e nomi anatomici multilingue: Z-Anatomy, di Gauthier Kervyn. Il progetto si basa su BodyParts3D. Licenza CC BY-SA 4.0. |
| **BodyParts3D** — <https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html> | CC BY 4.0 (CC BY-SA 2.1 JP secondo Z-Anatomy, vedi nota) | BodyParts3D, © The Database Center for Life Science licensed under CC Attribution 4.0 International. Per la geometria ricevuta tramite Z-Anatomy, anche: BodyParts3D - The Database Center for Life Science - CC-BY-SA 2.1 Japan |
| **Brainder** (Anderson M. Winkler) — <https://brainder.org/research/brain-for-blender/> | CC BY-SA 3.0 | Superfici della corteccia cerebrale (giri e solchi) dei modelli di Z-Anatomy, che le cita come "Brainder": "Brain for Blender" di Anderson M. Winkler (brainder.org), licenza CC BY-SA 3.0 Unported, semplificate e rese simmetriche da Z-Anatomy. |
| **Human Reference Atlas (HuBMAP)** — <https://humanatlas.io/3d-reference-library> | CC BY 4.0 | Lobi della ghiandola mammaria, dotti e seni galattofori (modello della mammella sinistra); zone della prostata (periferica, di transizione, centrale) e stroma fibromuscolare della prostata e proporzioni dell'utricolo; allineamento posizionale dei 4 rilievi schematici dei meati ureterici (M/F, sx/dx): segmentazioni del Visible Human di K. Browne e H. Schlehlein, Human Reference Atlas (HuBMAP), CC BY 4.0 — <https://doi.org/10.48539/HBM533.BNJL.834>, <https://doi.org/10.48539/HBM545.CTNV.442>, <https://doi.org/10.48539/HBM722.RMHQ.397>, <https://doi.org/10.48539/HBM595.LMKX.573>. Geometria modificata, riallineata e partizionata sulle mesh dell'atlante. |
| **Wikidata** — <https://www.wikidata.org> | CC0 1.0 | Fatti su origine, inserzione, innervazione e azione dei muscoli: Wikidata, dominio pubblico (CC0). |
| **Wikipedia** (it) — <https://it.wikipedia.org> | CC BY-SA 4.0 | Testi introduttivi dagli articoli indicati nelle singole schede. |
| **Wikipedia (en) via Z-Anatomy** — <https://en.wikipedia.org> | CC BY-SA 3.0 | Brevi descrizioni in inglese tratte dalle definizioni incluse in Z-Anatomy, che le attribuisce a Wikipedia con licenza CC BY-SA 3.0; il collegamento all'articolo originale è indicato in ogni scheda. |
| **Inter** — <https://github.com/rsms/inter> | SIL OFL 1.1 | Carattere Inter, Copyright (c) 2016 The Inter Project Authors. Licenza SIL Open Font License 1.1: può essere usato, incorporato e ridistribuito, ma non venduto da solo. |
| **Source Serif 4** — <https://github.com/adobe-fonts/source-serif> | SIL OFL 1.1 | Carattere Source Serif 4, Copyright 2014-2023 Adobe, con Reserved Font Name 'Source'. Licenza SIL Open Font License 1.1: non vendibile da solo; le versioni modificate non possono usare il nome riservato. |
| **Phosphor Icons** — <https://github.com/phosphor-icons/web> | MIT | Icone dell'interfaccia: Phosphor Icons, licenza MIT, incluse tramite il crate egui-phosphor (MIT OR Apache-2.0). Parte dell'applicazione, non dei dati del pack. |
| **Contenuti originali Atlante** — <https://creativecommons.org/licenses/by-sa/4.0/> | CC BY-SA 4.0 | Schede muscolo, cinesiologia e glossario scritti per il progetto Atlante. Licenza CC BY-SA 4.0. |
| **Wikipedia (it), descrizioni curate** — <https://it.wikipedia.org> | CC BY-SA 4.0 | 100 descrizioni in italiano tratte da Wikipedia in italiano, adattate; titolo e indirizzo della voce sono nella scheda, alla riga «Fonte». |
| **Descrizioni bilingui EN+IT (curate Atlante)** — <https://creativecommons.org/licenses/by-sa/4.0/> | CC BY-SA 4.0 | Descrizioni anatomiche originali in inglese e in italiano scritte per il progetto Atlante (data/curated/descriptions_bilingual.json) secondo Terminologia Anatomica (TA2), la gerarchia e i modelli 3D dell'atlante. Le schede che citano fonti bibliografiche indicano i PMID PubMed degli studi anatomici consultati per verificare i fatti (nessun abstract copiato testualmente). Licenza CC BY-SA 4.0. |

I testi delle licenze dei font sono in `assets/fonts/Inter-OFL.txt` e `assets/fonts/SourceSerif4-OFL.txt`.

### Note da verificare prima di una distribuzione pubblica

* **BodyParts3D, due licenze citate.** La pagina ufficiale della licenza
  (<https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html>, «Last updated: 2025/02/27», consultata il
  09/12/2026) indica CC BY 4.0, con il testo di attribuzione riportato sopra e i collegamenti all'atto
  by/4.0. (La copia più vecchia di `README_e.html` salvata in `build-data/sources/bp3d`, del 25/02/2025,
  aveva ancora il collegamento di sintesi verso by-sa/2.1/jp; la pagina attuale no.) Il `License.txt` di
  Z-Anatomy, scritto prima di quell'aggiornamento, chiede di attribuire la geometria derivata da BodyParts3D
  come «BodyParts3D - The Database Center for Life Science - CC-BY-SA 2.1 Japan». `credits.json` riporta
  entrambe le attribuzioni. I reni presi direttamente da BodyParts3D 4.0 (file con intestazione FJ3145/FJ3147,
  FMA7205/FMA7204) ricadono nella licenza attuale, CC BY 4.0. Il pack nel suo insieme resta CC BY-SA 4.0.
* **Wikipedia.** Le descrizioni inglesi del pack (`desc_en`) vengono dalle definizioni di Z-Anatomy,
  che le attribuisce a Wikipedia con CC BY-SA 3.0: hanno una riga propria (sopra) e la loro
  `desc_source_en` dice "CC BY-SA 3.0". La riga "Wikipedia (it), CC BY-SA 4.0" vale solo per gli
  estratti italiani di `data/wikidata/wikipedia_it.json`.
  Le **100 note** di `data/curated/descriptions_it_wiki.json` vengono da Wikipedia in italiano, che pubblica i testi con
  licenza CC BY-SA 4.0; sono adattate, e la scheda indica titolo e indirizzo della voce.
* I testi di Wikipedia incorporati devono mantenere il collegamento all'articolo originale, indicato
  nelle singole schede.
  Il testo italiano e quello inglese di una stessa scheda hanno ciascuno la propria fonte.
* **Descrizioni originali (`data/curated/descriptions_bilingual.json`)**: 509 note scritte per Atlante, 407 delle quali
  anche in inglese, con licenza CC BY-SA 4.0. I PMID indicano gli studi consultati per verificare i fatti.
* **Encefalo.** Il `License.txt` di Z-Anatomy dice che i modelli "Brainder" e "White matter"
  dell'Università di Washington sono stati usati come riferimento o inclusi, senza indicarne la
  licenza. La pagina di "Brain for Blender" (<https://brainder.org/research/brain-for-blender/>,
  consultata il 09/12/2026) indica come autore Anderson M. Winkler e la licenza CC BY-SA 3.0 Unported,
  compatibile con il pack (la 3.0 permette di distribuire gli adattamenti con una versione successiva della
  stessa licenza); non nomina l'Università di Washington, ma il Research Imaging Institute (UTHSCSA), dove sono
  state acquisite le immagini. La corrispondenza è stata **verificata sulla geometria** con `tools/check_brainder.py`:
  i nomi degli oggetti della corteccia di Z-Anatomy sono le etichette dell'atlante Destrieux di FreeSurfer
  (es. "Lat_Fis-post", "Sulcus interm_prim-Jensen"), lo stesso atlante con cui "Brain for Blender" distribuisce
  una superficie per regione; allineando i baricentri di 26 regioni corrispondenti, l'emisfero sinistro di
  Z-Anatomy coincide con l'emisfero sinistro di Brain for Blender con uno scarto mediano di 2,1 mm (distanza
  mediana fra le superfici delle regioni 1,6 mm), contro 5,3 mm (3,0 mm) per l'emisfero destro dello stesso
  soggetto specchiato, usato come controllo; l'emisfero destro di Z-Anatomy è lo specchio del sinistro. Z-Anatomy
  ha quindi semplificato e reso simmetrica la corteccia sinistra di Brain for Blender. L'attribuzione è in
  `credits.json`. La sostanza bianca ("White matter", licenza non indicata) resta esclusa. La voce di gruppo
  "Encefalo" non aggiunge geometria.
* **Nervi cranici inclusi per decisione del proprietario (09/12/2026).** Il `License.txt` di Z-Anatomy elenca
  tra i modelli "usati come riferimento o inclusi e adattati" anche "Cranial Nerves and Foramina - by University
  of Dundee, CAHID - CC-BY 4.0". La pagina del modello
  (<https://sketchfab.com/3d-models/cranial-nerves-and-foramina-a9358ee7a6dd4ea18a3622114405a4c7>, account
  "University of Dundee, CAHID", realizzato da Sophia Lappe; consultata il 09/12/2026) non indica alcuna licenza
  e non permette di scaricare il modello: la licenza CC BY 4.0 poggia quindi sulla sola dichiarazione di
  Z-Anatomy e **non è verificata alla fonte**. I 54 oggetti della collezione "Cranial nerves" (nervi I–XII, rami
  e radici del trigemino, nervo cocleare) sono nel pack con l'attribuzione in `credits.json`. Per escluderli di
  nuovo basta rimettere "Cranial nerves" in `EXCLUDED_COLLECTIONS` (`crates/atlante-pack/src/build.rs`). Prima di
  una distribuzione pubblica conviene chiedere conferma scritta della licenza al titolare.
* Z-Anatomy elenca modelli di riferimento con licenze non commerciali (orecchio interno, rene) e
  materiale dell'Università di Washington: orecchio interno, rene e sostanza bianca non
  sono inclusi nel pack (il rene presente viene da BodyParts3D, vedi sopra), e ogni nuova esportazione deve
  continuare a escluderli.
* Le icone Phosphor (crate `egui-phosphor`, licenza MIT) usate dall'interfaccia sono codice/grafica
  dell'app, non dati del pack; sono citate in `credits.json` e nella schermata Crediti.

## Codice sorgente

Copyright © 2026 Martini Multimedia s.a.s.

Il codice di Atlante (crate `atlante-*`, script in `tools/`, file in `packaging/`, progetti in `android/` e `ios/`) e le
texture in `assets/textures/` sono software libero: si possono ridistribuire e modificare secondo la **GNU General Public
License, versione 3 o, a scelta, successiva** (`GPL-3.0-or-later`), senza alcuna garanzia. Il testo completo è nel file
[`LICENSE`](LICENSE) e nell'app in Altro > Crediti.

La GPL non riguarda i dati: `assets/atlante.pack` e i contenuti di `data/curated/` restano CC BY-SA 4.0, anche quando il
pack è incorporato nell'eseguibile, e i caratteri restano SIL OFL 1.1. Il nome e il logo Martini Multimedia
(`assets/branding/martini-multimedia*`) identificano l'editore: la GPL non concede diritti sui marchi.

Le dipendenze Rust di terze parti (egui, wgpu, winit, ecc.) mantengono le proprie licenze
(in prevalenza MIT/Apache-2.0); un elenco completo si ottiene con `cargo tree` o `cargo about`.

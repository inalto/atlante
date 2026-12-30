# Prompt: modello 3D della mammella femminile per Atlante

> **Come usarlo.** Il prompt comincia dalla sezione 1 e può essere dato intero a un modellatore 3D o a uno
> strumento che produca geometria per parti separate. I generatori "da testo a 3D" che restituiscono una sola
> mesh non bastano: servono le parti elencate, ciascuna come oggetto a sé.
> Insieme al prompt vanno consegnati i file di riferimento della sezione 3.
> La sezione 11 riguarda solo l'integrazione nel progetto e si può omettere.

## 1. Compito

Crea il modello anatomico 3D della mammella di una donna adulta (20-40 anni), non in gravidanza né in
allattamento, per un atlante di anatomia destinato a studenti. Il risultato è un modello didattico a strati, come
in un trattato: pelle, areola e capezzolo, corpo adiposo, ghiandola con i dotti, legamenti sospensori, vasi, nervi
e linfatici. Ogni struttura si deve poter mostrare, nascondere e selezionare da sola.

Stile clinico e neutro: solo torace, in posizione anatomica (in piedi, braccia lungo i fianchi), senza volto,
posa, abiti o ambientazione.

Modella il lato **sinistro**; il destro è il suo specchio rispetto a x = 0.

## 2. Coordinate

- Unità: millimetri. Terna destrorsa.
- **+X** = sinistra del soggetto, **−Y** = davanti, **+Z** = alto. Piano mediano x = 0.
- Coordinate assolute dell'atlante: non ricentrare, non ruotare, non scalare. Trasformazioni degli oggetti
  applicate (posizione 0, rotazione 0, scala 1).

## 3. Riferimenti già presenti nell'atlante

Sono nell'archivio `riferimenti_mammella.zip`, da consegnare insieme a questo prompt: 81 strutture in OBJ
(millimetri, stesse coordinate) e in un unico GLB (metri, Y in alto), il contorno fisso della pelle in
`bordo_pelle.json` e un `LEGGIMI.txt`. Servono per l'adattamento e **non** vanno modificati, tranne le cinque
regioni cutanee del gruppo `1_pelle_da_sostituire`. Ingombri del lato sinistro, in mm:

| Struttura | X | Y | Z |
|---|---|---|---|
| Incisura giugulare (punto) | 1 | −46 | 1400 |
| Corpo dello sterno | −25…25 | −112…−69 | 1240…1359 |
| Seconda costa | 17…99 | −67…45 | 1345…1436 |
| Quarta costa | 16…125 | −93…77 | 1278…1395 |
| Sesta costa | 16…139 | −99…97 | 1206…1344 |
| Grande pettorale, capo sternocostale | 3…193 | −126…16 | 1213…1395 |
| Tessuto sottocutaneo del torace (due lati) | −179…179 | −128…122 | 1130…1433 |
| Fascia pettorale | 0…172 | −127…−12 | 1218…1415 |
| Dentato anteriore | 62…149 | −62…110 | 1148…1423 |
| Regione mammaria (pelle, maschile) | 70…148 | −129…−70 | 1244…1325 |
| Regione pettorale (pelle) | 20…156 | −131…−18 | 1227…1401 |
| Regione presternale (pelle) | 0…28 | −126…−54 | 1223…1403 |
| Regione sottomammaria (pelle) | 7…82 | −131…−114 | 1179…1245 |
| Regione toracica laterale (pelle) | 80…181 | −123…125 | 1129…1373 |
| Capezzolo maschile | 112…120 | −124…−117 | 1277…1285 |
| Arteria toracica interna | 28…45 | −103…0 | 1241…1425 |
| Arteria toracica laterale | 108…131 | −67…5 | 1185…1396 |
| Rami intercostali anteriori | 31…133 | −106…−39 | 1096…1326 |
| Linfonodi ascellari anteriori | 111…126 | −40…−16 | 1303…1347 |
| Linfonodi ascellari centrali | 128…141 | 7…17 | 1327…1355 |
| Linfonodi parasternali | 16…26 | −103…−59 | 1241…1365 |

Gli ingombri servono a orientarsi. Per l'appoggio usa le superfici vere, non i loro parallelepipedi.

## 4. Misure

| Misura | Obiettivo | Intervallo accettabile | Origine |
|---|---|---|---|
| Incisura giugulare – capezzolo, sulla pelle | 198 mm | 185…210 | [1] |
| Capezzolo – capezzolo | 203 mm | 190…215 | [1] |
| Capezzolo – solco sottomammario, sulla pelle | 77 mm | 65…90 | [1] |
| Diametro dell'areola | 40 mm | 34…45 | [1][2][3] |
| Diametro del capezzolo | 12 mm | 10…13 | [2] |
| Altezza del capezzolo | 9 mm | 7…10 | [2] |
| Dotti principali: numero | 9-10 | 4…18 | [4] |
| Dotti principali: diametro | 2 mm | 1,5…2,5 | [4] |
| Sporgenza della mammella dalla parete | 50 mm | 45…55 | scelta di progetto |
| Volume di un lato | circa 400 ml | 300…450 | scelta di progetto |
| Spessore della pelle | 3 mm | fisso | pelle dell'atlante |

Lo spessore di 3 mm è una convenzione delle mesh esistenti, più del vero: serve a farla combaciare.

Le misure sono medie di campioni precisi e nella realtà variano molto. Il modello rappresenta **una** forma
tipica, non un ideale.

**Posizione calcolata per questo torace**

- Capezzolo sinistro: circa (102, −160, 1278), con tolleranza di 8 mm; all'altezza del quarto spazio intercostale.
- Centro della base: circa (90, −121, 1284). Asse in avanti e in fuori: (0,31; −0,95; 0).
- Bordo della base dal centro: 64 mm in dentro, 68 in fuori, 69 in basso, 80 in alto. Le distanze sono misurate
  lungo la parete, che è curva.
- Solco sottomammario: circa z 1215 nel punto più basso.
- Processo ascellare: segue circa (128, −83, 1318) → (140, −62, 1332) → (149, −42, 1343).

## 5. Forma

- Base fra la seconda e la sesta costa, dal margine dello sterno verso la linea ascellare media. Circa due terzi
  poggiano sul grande pettorale, il resto su dentato anteriore e obliquo esterno.
- Profilo superiore quasi diritto o lievemente concavo; metà inferiore più piena e convessa. Non una semisfera.
- Leggera discesa per gravità, solco sottomammario riconoscibile ma morbido.
- Capezzolo rivolto in avanti, poco in fuori e appena in alto.
- Solco intermammario piatto sullo sterno: le due mammelle non si toccano.
- Il quadrante superiore esterno contiene più ghiandola e si prolunga nel processo ascellare.
- Raccordo graduale con il torace: nessun gradino e nessun bordo visibile.

## 6. Parti da consegnare

Un oggetto per riga, con esattamente questo nome e il suffisso `.l`. I triangoli sono per lato.

### Pelle

| Nome oggetto | Italiano | Latino | Triangoli | Indicazioni |
|---|---|---|---|---|
| `Mammary region (female)` | Regione mammaria | Regio mammaria | 12-20 mila | Tutta la pelle della mammella, fino al bordo della base |
| `Pectoral region (female)` | Regione pettorale | Regio pectoralis | 3-6 mila | Attorno alla mammella |
| `Presternal region (female)` | Regione presternale | Regio presternalis | 1-3 mila | Metà sinistra: bordo esatto su x = 0 |
| `Inframammary region (female)` | Regione sottomammaria | Regio inframammaria | 1-3 mila | Sotto il solco |
| `Lateral region of thorax (female)` | Regione toracica laterale | Regio thoracica lateralis | 3-6 mila | Fianco e processo ascellare |
| `Areola (female)` | Areola | Areola mammae | 5-8 mila | Disco appena rilevato (0,2-0,8 mm), bordo lievemente irregolare |
| `Areolar tubercles (female)` | Tubercoli areolari | Tubercula areolae | 2-4 mila | 10-15 rilievi, larghi 2-3 mm e alti 0,7-1 mm, distribuiti senza regolarità |
| `Nipple (female)` | Capezzolo | Papilla mammaria | 2-4 mila | Cilindro arrotondato con solchi fini; 9-10 piccole depressioni sulla punta per gli sbocchi |

**Bordo fisso.** Il contorno esterno dell'insieme delle cinque regioni deve restare identico a quello attuale
(errore sotto 0,05 mm), perché confina con pelle comune ai due corpi. I suoi punti
sono in `bordo_pelle.json`. I bordi interni fra le cinque regioni si
possono spostare, ma devono combaciare vertice per vertice.

### Ghiandola e tessuto di sostegno

| Nome oggetto | Italiano | Latino | Triangoli | Indicazioni |
|---|---|---|---|---|
| `Fat body of breast (female)` | Corpo adiposo della mammella | Corpus adiposum mammae | 10-20 mila | Riempie lo spazio fra pelle e fascia, processo ascellare compreso; superficie a lobuli morbidi |
| `Lobes of mammary gland (female)` | Lobi della ghiandola mammaria | Lobi glandulae mammariae | 20-40 mila | 15-20 lobi a raggiera, a grappolo, di grandezza diversa; più densi nel quadrante superiore esterno |
| `Lactiferous ducts (female)` | Dotti galattofori | Ductus lactiferi | 10-15 mila | Albero ramificato, un ramo per lobo; convergono sotto l'areola e salgono nel capezzolo |
| `Lactiferous sinuses (female)` | Seni galattofori | Sinus lactiferi | 3-5 mila | Dilatazioni lievi (al massimo 3 mm) sotto l'areola |
| `Suspensory ligaments of breast (female)` | Legamenti sospensori della mammella | Ligamenta suspensoria mammaria | 10-15 mila | 30-40 lamine sottili (0,6-0,8 mm) dalla fascia pettorale al derma, curve e irregolari, svasate agli attacchi |

- **Dotti e lobi.** I trattati parlano di 15-20 lobi con un dotto ciascuno, l'ecografia trova in media 9-10
  dotti principali [4]. Modella 15-20 lobi i cui dotti confluiscono in 9-10 tronchi prima del capezzolo.
- **Seni.** L'ecografia non trova le dilatazioni tipiche dei trattati [4]. Tienili come oggetto separato e
  discreto: la scheda dirà che la loro presenza è discussa.

### Vasi, nervi e linfatici

Tubi chiusi che si assottigliano verso l'estremità e partono **dalla superficie** dei tronchi già presenti
(compenetrazione di 0,3-1 mm, nessuno stacco).

| Nome oggetto | Italiano | Latino | Diametro | Percorso |
|---|---|---|---|---|
| `Medial mammary branches of internal thoracic artery (female)` | Rami mammari mediali dell'arteria toracica interna | Rami mammarii mediales arteriae thoracicae internae | 1,5 → 0,5 mm | Attraversano gli spazi intercostali 2-4 accanto allo sterno e il grande pettorale, poi vanno all'areola |
| `Lateral mammary branches of lateral thoracic artery (female)` | Rami mammari laterali dell'arteria toracica laterale | Rami mammarii laterales arteriae thoracicae lateralis | 1,5 → 0,5 mm | Girano attorno al margine laterale del grande pettorale |
| `Lateral mammary branches of posterior intercostal artery (female)` | Rami mammari laterali delle arterie intercostali posteriori | Rami mammarii laterales arteriae intercostalis posterioris | 1 → 0,4 mm | Spazi 2-4, dalla linea ascellare in avanti |
| `Areolar venous plexus (female)` | Plesso venoso areolare | Plexus venosus areolaris | 0,8-1,2 mm | Anello irregolare sotto l'areola, con 4-6 vene verso le vene toraciche interna e laterale |
| `Lateral mammary branches of intercostal nerve (female)` | Rami mammari laterali dei nervi intercostali | Rami mammarii laterales nervi intercostalis | 0,8 → 0,4 mm | Dai nervi intercostali 3-5; quello del quarto raggiunge il capezzolo |
| `Medial mammary branches of intercostal nerve (female)` | Rami mammari mediali dei nervi intercostali | Rami mammarii mediales nervi intercostalis | 0,6 → 0,3 mm | Dai rami cutanei anteriori accanto allo sterno, spazi 2-4 |
| `Paramammary nodes (female)` | Linfonodi paramammari | Nodi paramammarii | 4-6 mm | 2-3 nodi a fagiolo sul margine laterale della mammella |
| `Lymphatic vessels of breast (female)` | Vasi linfatici della mammella | Vasa lymphatica mammae | 0,5-0,8 mm | Dalla rete sotto l'areola: la maggior parte ai linfonodi ascellari anteriori, pochi ai parasternali |

Da 5 a 10 mila triangoli per oggetto. L'arteria toracica interna è la fonte principale; la laterale contribuisce
in modo variabile [5].

## 7. Ordine degli strati

Dalla superficie alla profondità, senza intersezioni non volute:

1. pelle (3 mm); areola e capezzolo poggiano su di essa;
2. grasso, con ghiandola, dotti, legamenti, vasi e nervi al suo interno;
3. spazio retromammario, 0,5-1 mm;
4. fascia pettorale e muscoli esistenti.

Regole:

- Il tessuto sottocutaneo già presente occupa lo stesso spazio del corpo adiposo: ignoralo nell'area della
  mammella, dove il corpo adiposo lo sostituisce. Fuori dalla base resta com'è.
- Pelle e grasso non entrano mai nella fascia o nei muscoli.
- Ghiandola e lobi: almeno 3 mm dalla pelle e 3 mm dalla fascia, tranne sotto l'areola.
- Dal piano interno della pelle al grasso: 0,2-0,5 mm.
- Solo questi elementi possono attraversare altri strati: i dotti nel capezzolo, i legamenti ai due attacchi, i
  vasi e i nervi nel punto in cui bucano muscolo o fascia.

## 8. Qualità delle mesh

- Ogni oggetto è chiuso, con normali verso l'esterno e volume positivo. I gruppi di lobi, tubercoli o linfonodi
  possono essere più gusci chiusi nello stesso oggetto.
- 0 bordi aperti, 0 spigoli non-manifold, 0 triangoli degeneri, 0 vertici doppi, nessuna auto-intersezione
  visibile.
- Solo triangoli, di grandezza regolare, più fitti su capezzolo, areola e solco.
- Totale per lato: 120-230 mila triangoli, meglio sotto i 180 mila.
- Superfici organiche: niente primitive riconoscibili, ripetizioni regolari o segni di voxel.
- Il dettaglio più fine di 0,3 mm va descritto nel materiale e non modellato.

## 9. Materiali

L'atlante calcola da sé coordinate UV, colore e rilievo in base al tessuto: **le texture non sono richieste**.
Per ogni oggetto indica solo tessuto e colore di base (sRGB):

| Parte | Tessuto | Colore | Aspetto |
|---|---|---|---|
| Regioni cutanee | Skin | come la pelle attuale | Pori fini, riflesso morbido |
| Areola, tubercoli | Skin | `#A8745A` | Più scura, finemente rugosa, bordo sfumato |
| Capezzolo | Skin | `#94604A` | Solchi fini, poco lucido |
| Grasso | Fat | `#EDC25F` | Lobuli gialli, lucido e umido |
| Lobi | Gland | `#CC8F7E` | Rosa-bruno, granuloso |
| Dotti e seni | Gland | `#E0C08A` | Crema, liscio e umido |
| Legamenti | Tendon | `#DBD6C2` | Bianco avorio, fibroso |
| Arterie, vene, nervi | Vessel / Nerve | come l'atlante | — |
| Linfonodi | Gland | `#B0987A` | Bruno chiaro |

Se vengono prodotte anche texture: 2048 × 2048 px, PNG, colore base sRGB senza luci o ombre incorporate, normali
OpenGL (Y+), rugosità in scala di grigi lineare, senza cuciture visibili.

## 10. Consegna

1. `mammella_femminile.glb` **oppure** un `.obj` per oggetto. In OBJ: millimetri e assi della sezione 2. In GLB
   lo standard impone metri e Y in alto: usa l'esportazione normale e dichiara la conversione in `LEGGIMI.txt`.
2. `parti.json`: un elenco con, per ogni oggetto, `name`, `name_it`, `name_la`, `tissue`, `color`, `triangles`,
   `source` e `desc_it` (descrizione in italiano di 2-4 frasi: posizione, rapporti, funzione).
3. `controlli.json`: per ogni oggetto bordi aperti, spigoli non-manifold, volume, minimo e massimo in mm; più le
   misure della sezione 4 ottenute sul modello finito.
4. `LEGGIMI.txt`: programmi usati, origine e licenza di ogni geometria, parti approssimate o incomplete.

**Origine e licenza.** Solo geometria originale oppure dati aperti compatibili con CC BY-SA 4.0, con
attribuzione. È utilizzabile il modello *Mammary gland* dello Human Reference Atlas (HuBMAP, CC BY 4.0,
K. Browne e H. Schlehlein: [sinistra](https://doi.org/10.48539/HBM533.BNJL.834),
[destra](https://doi.org/10.48539/HBM235.CHRK.259)). Contiene grasso, lobi, dotti, seni, legamenti, areola,
tubercoli e capezzolo, ma viene da un corpo disteso: va adattato alla posizione eretta, non solo scalato. Non
copiare né ricalcare modelli commerciali, app di anatomia o illustrazioni protette. Se uno strumento generativo
limita l'uso o la licenza del risultato, dichiaralo.

**Accettazione**

- [ ] Tutti i 21 oggetti presenti, con i nomi esatti
- [ ] Misure negli intervalli della sezione 4
- [ ] 0 bordi aperti e 0 spigoli non-manifold
- [ ] Contorno esterno della pelle entro 0,05 mm dall'originale
- [ ] Nessuna parte dentro muscoli, fascia o coste, salvo gli attraversamenti ammessi
- [ ] Vasi, nervi e linfatici collegati ai tronchi esistenti
- [ ] Nessun gradino fra le regioni, viste di fronte, di lato e a tre quarti
- [ ] Origine e licenza dichiarate per ogni parte

## 11. Integrazione in Atlante (solo per il progetto)

- Le parti diventano `build-data/raw_femminile_mammella/` (`manifest.json`, `meshes.raw`, `validation.json`),
  con `tools/parts_common.py`: `P.add(..., both_sides=True, body="female", region="Torace")`. Formato nella
  sezione 5 di `docs/DESIGN.md`. Il raw è in metri.
- Il nome di base è quello senza `(female)`: così i due corpi condividono la voce.
- Marcare maschili anche `Pectoral region`, `Presternal region`, `Inframammary region` e
  `Lateral region of thorax`. `Mammary region`, `Areola` e `Nipple` lo sono già in `corpo_maschile.json`.
- **Da correggere prima:** `crates/atlante-pack/src/fixes.rs` applica le regole anche per nome di base. Senza
  correzione `corpo_maschile.json` renderebbe maschili le nuove parti, e `urogenitale.json` darebbe alla regione
  mammaria femminile la descrizione maschile.
- Fare una variante femminile di `Subcutaneous tissue of thorax`, aperta nell'area della mammella, e marcare
  maschile quella attuale.
- I riferimenti si rigenerano con `python -X utf8 tools/export_chest_reference.py`, che scrive
  `build-data/riferimenti_mammella/` e lo zip (cartella esclusa da git).
- Raggruppare ghiandola, dotti, seni, legamenti e grasso sotto `Breast` (Mammella, *Mamma*).
- Alzare `LOD0_BUDGET` e `LOD1_BUDGET` in `crates/atlante-pack/src/build.rs`, così le altre strutture non perdono
  dettaglio.
- **Fatto il 30/12/2026** con `tools/import_mammella.py`: legge il modello consegnato in `build-data/consegna_mammella/`,
  prodotto da `tools/parts_femminile_mammella.py` e `tools/mammella_delivery.py`. Difetti rimasti nel README, "Limiti noti".

## Fonti

1. [Misure della mammella in 54 donne nullipare di 20-25 anni, 2019](https://pmc.ncbi.nlm.nih.gov/articles/PMC6756646):
   medie 19,8 / 20,3 / 7,7 cm; areola 4,5 cm.
2. [Sanuki e altri, 2009, 600 mammelle](https://link.springer.com/doi/10.1007/s00266-008-9194-y): areola 4,0 cm,
   capezzolo largo 1,3 cm e alto 0,9 cm.
3. [Misure in 128 donne vietnamite nullipare di 18-25 anni, 2023](https://link.springer.com/10.1007/s00238-023-02134-5): areola in
   media 3,4 cm.
4. [Ramsay e altri, 2005, ecografia di 21 donne in allattamento](https://pubmed.ncbi.nlm.nih.gov/15960763/): in
   media 9,6 e 9,2 dotti principali, diametro circa 2 mm, nessun seno tipico.
5. [Irrorazione del complesso areola-capezzolo, 27 dissezioni](https://pubmed.ncbi.nlm.nih.gov/15633023/):
   arteria toracica interna in 27 casi su 27, laterale in 19 su 27.

Le cifre vengono da riassunti e risultati di ricerca, non dalla lettura integrale degli articoli. Gli intervalli
della sezione 4 e i diametri di vasi e nervi sono scelte di progetto. Prima della pubblicazione il modello va
rivisto da un anatomista.

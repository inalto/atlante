# Confronto dei modelli 3D: lista di riferimento vs pack open (Z-Anatomy)

*Generato il 2026-12-09. Confronto per **nomi** (identita' anatomica), non per geometria.*

## 1. Sintesi

Sono state confrontate **3006 voci** della lista di riferimento con le **1885 chiavi** del pack open (`build-data/confronto/open_keys.tsv`, sinistra/destra gia' unite) e con l'export grezzo Z-Anatomy (`build-data/raw/manifest.json`, 3859 oggetti).

| Stato | Voci | % |
|---|---:|---:|
| presente (struttura equivalente nel pack) | 1223 | 40.7 |
| parziale (c'e' l'oggetto padre/aggregato, non la suddivisione) | 573 | 19.1 |
| mancante | 1166 | 38.8 |
| non struttura (etichette, gruppi vuoti, refusi) | 44 | 1.5 |
| **totale** | **3006** | 100 |

**Avvertenze**

- Il confronto e' fatto sui **nomi**, abbinati per identita' anatomica (nomenclatura clinica inglese vs Terminologia Anatomica). Non dice nulla sulla qualita', risoluzione o posizione delle mesh.
- La lista di riferimento proviene da un prodotto commerciale ed e' usata **solo come checklist**. Nessun dato, mesh o nome proprietario va copiato: tutto cio' che manca puo' essere aggiunto **solo da fonti aperte** (Z-Anatomy/BodyParts3D, Wikidata, ecc.).
- La lista di riferimento contiene duplicati (varianti maschio/femmina `#Male~...`, doppie grafie, voci "see also"): i conteggi sono per voce, non per struttura unica.

**Verifica del packer.** Tutti i 3859 oggetti del manifest Z-Anatomy hanno una chiave corrispondente nel pack, salvo 3 curve senza nome (`????????`, `?x.l`, `?x.r`). Le 203 basi che non coincidono letteralmente differiscono solo per normalizzazione del nome (suffisso "muscle" rimosso, parentesi tolte). **Non ci sono quindi strutture "presenti in Z-Anatomy ma perse dal packer"**: ogni voce mancante e' assente gia' nella sorgente.

**Verifica a campione (20 controlli su manifest.json e open_keys.tsv).** Confermati come assenti anche in Z-Anatomy: alar ligament, legamenti/membrane atlanto-occipitali e atlanto-assiali, anococcygeal, bicipital aponeurosis (c'e' solo il solco bicipitale), phrenic nerve (ci sono solo vasi frenici), thoracic duct e cisterna chyli, rectum/cecum/anal canal, uterus/vagina, tectorial membrane e legamento trasverso dell'atlante, great auricular e nervi occipitali, pericardium, sternalis, olecranon bursa, vocal folds/ligament, cochlea e canali semicircolari, nervi splancnici e tronchi vagali, capsule zigapofisarie, trigono vescicale, lateral/medial cord (esistono solo le collezioni dei loro rami), lumbosacral trunk. **Corretti** (le classificazioni ricevute erano sbagliate):
- *Palmar (volar) radiocarpal ligament* -> **parziale** (`radioscaphocapitate ligament`): CORRETTO (era "mancante"): in Z-Anatomy esiste la collezione "Palmar radiocarpal ligament" con Radioscaphocapitate e Radiocapitate ligament, entrambi nel pack; mancano i legamenti radiolunati lungo e corto
- *Distal intercarpal ligaments* -> **parziale** (`capitohamate interosseous ligament`): CORRETTO (era "mancante"): presenti i singoli legamenti della fila distale (capitohamate interosseous, palmar capitohamate, trapeziotrapezoidal interosseous, trapezoideocapitate interosseous, palmar trapezoideocapitate); manca solo la voce di gruppo
- *Deltoid (medial) ligament (anterior tibiotalar part)* -> **mancante** (`-`): manca solo la parte tibiotalare anteriore: le altre parti del legamento deltoideo (tibiocalcaneal, tibionavicular, posterior tibiotalar) sono nel pack
- *Radiate carpal ligament, capitohamate* -> **presente** (`palmar capitohamate ligament`): CORRETTO (era "parziale"): presente come legamento specifico
- *Radiate carpal ligament, lunotriquetral* -> **presente** (`palmar lunotriquetral ligament`): CORRETTO (era "parziale"): presente come legamento specifico (anche lunotriquetral interosseous ligament)
- *Radiate carpal ligament, scapholunate* -> **presente** (`scapholunate interosseous ligament`): CORRETTO (era "parziale"): presente come legamento specifico
- *Radiate carpal ligament, trapeziotrapezoid* -> **presente** (`trapeziotrapezoidal interosseous ligament`): CORRETTO (era "parziale"): presente come legamento specifico (anche scaphotrapeziotrapezoidal ligament)
- *Ischiogluteal bursa* -> **presente** (`sciatic bursa of gluteus maximus`): CORRETTO (era "mancante"): la borsa ischiatica del grande gluteo e' la borsa ischioglutea
- *Fibular bursa* -> **presente** (`inferior subtendinous bursa of biceps femoris`): CORRETTO (era "mancante", corrispondenza probabile): la borsa tra tendine del bicipite femorale e legamento collaterale fibulare e' in TA la borsa sottotendinea inferiore del bicipite femorale

## 2. Conteggi per categoria (dopo le correzioni)

| Categoria | presente | parziale | mancante | non struttura | totale |
|---|---:|---:|---:|---:|---:|
| Ossa | 132 | 13 | 3 | 1 | 149 |
| Dettagli ossei | 4 | 7 | 28 | 0 | 39 |
| Muscoli | 242 | 49 | 10 | 0 | 301 |
| Legamenti e articolazioni | 156 | 118 | 54 | 2 | 330 |
| Borse e guaine | 31 | 5 | 7 | 0 | 43 |
| Denti | 29 | 0 | 15 | 0 | 44 |
| Arterie | 182 | 51 | 117 | 2 | 352 |
| Vene | 61 | 12 | 75 | 1 | 149 |
| Linfatico | 63 | 20 | 68 | 2 | 153 |
| Nervi | 95 | 139 | 285 | 1 | 520 |
| Encefalo e midollo | 88 | 41 | 45 | 1 | 175 |
| Organi di senso | 20 | 25 | 38 | 0 | 83 |
| Cuore | 23 | 7 | 36 | 0 | 66 |
| Respiratorio | 36 | 17 | 22 | 0 | 75 |
| Digerente | 36 | 35 | 33 | 0 | 104 |
| Urinario | 4 | 8 | 36 | 0 | 48 |
| Riproduttivo | 11 | 8 | 43 | 0 | 62 |
| Endocrino | 7 | 4 | 5 | 0 | 16 |
| Cute e annessi | 2 | 14 | 37 | 1 | 54 |
| Microanatomia | 0 | 0 | 198 | 15 | 213 |
| Altro | 1 | 0 | 11 | 18 | 30 |
| **Totale** | **1223** | **573** | **1166** | **44** | **3006** |

## 3. Strutture mancanti per categoria

Per ogni categoria: (a) presenti nella sorgente Z-Anatomy ma non nel pack, recuperabili correggendo il packer; (b) assenti anche in Z-Anatomy, servono altre fonti aperte o non sono aggiungibili. Il nome italiano e' indicato solo dove la corrispondenza e' certa.

### Ossa (3 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano |
|---|---|
| Epiphyseal plates | cartilagini di accrescimento (piatti epifisari) |
| Periosteum | periostio |
| Superior orbital fissure | fessura orbitaria superiore |

### Dettagli ossei (28 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano |
|---|---|
| Carotid canal | canale carotico |
| Condyloid foramen | canale condiloideo |
| Foramen cecum | forame cieco |
| Foramen lacerum, occipital surface | forame lacero, margine occipitale |
| Foramen lacerum, sphenoidal surface | forame lacero, margine sfenoidale |
| Foramen lacerum, temporal surface | forame lacero, margine temporale |
| Foramen magnum | grande forame occipitale |
| Foramen ovale | forame ovale |
| Foramen rotundum | forame rotondo |
| Foramen spinosum | forame spinoso |
| Hypoglossal canal | canale dell'ipoglosso |
| Infraorbital canal and foramen | canale e forame infraorbitario |
| Internal auditory (acoustic) meatus | meato acustico interno |
| Jugular foramen, occipital surface | forame giugulare, margine occipitale |
| Jugular foramen, temporal surface | forame giugulare, margine temporale |
| Mandible, mandibular foramen | forame mandibolare |
| Mandible, mental foramen | forame mentale |
| Mastoid foramen | forame mastoideo |
| Medullary cavity | cavita' midollare |
| Mental foramen | forame mentale |
| Nutrient foramen | forame nutritizio |
| Optic foramen | canale ottico |
| Pterygoid canal | canale pterigoideo |
| Stylomastoid foramen | forame stilomastoideo |
| Zygomatic, zygomatic orbital foramen | forame zigomatico-orbitario |
| Zygomatic, zygomaticofacial foramen | forame zigomatico-facciale |
| Zygomatic, zygomaticotemporal foramen | forame zigomatico-temporale |
| Zygomaticofacial foramen | forame zigomatico-facciale |

### Muscoli (10 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano | Nota |
|---|---|---|
| Anal sphincter, internal | muscolo sfintere interno dell'ano |  |
| Bicipital aponeurosis | aponeurosi bicipitale (lacerto fibroso) |  |
| Central tendon of urogenital diaphragm | centro tendineo del perineo |  |
| Extensor expansion (dorsal digital, digital expansion, dorsal hood), 1st digit | espansione dorsale degli estensori, I dito |  |
| Extensor expansion (dorsal digital, digital expansion, dorsal hood), 2nd digit | espansione dorsale degli estensori, II dito |  |
| Extensor expansion (dorsal digital, digital expansion, dorsal hood), 3rd digit | espansione dorsale degli estensori, III dito |  |
| Extensor expansion (dorsal digital, digital expansion, dorsal hood), 4th digit | espansione dorsale degli estensori, IV dito |  |
| Extensor expansion (dorsal digital, digital expansion, dorsal hood), 5th digit | espansione dorsale degli estensori, V dito |  |
| Posterior intermuscular septum (upper leg) | setto intermuscolare posteriore della coscia | presenti setti intermuscolari femorali mediale e laterale |
| Sternalis | muscolo sternale |  |

### Legamenti e articolazioni (54 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano | Nota |
|---|---|---|
| Alar ligament | legamenti alari |  |
| Anococcygeal ligament | legamento anococcigeo |  |
| Anterior atlanto-axial ligament | legamento atlanto-assiale anteriore |  |
| Anterior atlanto-occipital ligament | membrana atlanto-occipitale anteriore |  |
| Anterior ligament of malleus | legamento anteriore del martello |  |
| Anterolateral ligament (ALL) | legamento anterolaterale del ginocchio |  |
| Apical ligament of the dens | legamento apicale del dente dell'epistrofeo |  |
| Articular cartilage (distal end) | cartilagine articolare (estremita' distale) |  |
| Articular cartilage, acetabulum | cartilagine articolare dell'acetabolo |  |
| Articular cartilage, posterior part of femoral head | cartilagine articolare della testa del femore |  |
| Atlanto-axial capsule | capsula atlanto-assiale |  |
| Atlanto-occipital capsule | capsula atlanto-occipitale |  |
| Coronary ligament | legamento coronario | ambiguo: se del ginocchio coincide con i legamenti menisco-tibiali (presenti); se del fegato, assente |
| Cricotracheal ligament | legamento cricotracheale |  |
| Deltoid (medial) ligament (anterior tibiotalar part) | parte tibiotalare anteriore del legamento deltoideo | manca solo la parte tibiotalare anteriore: le altre parti del legamento deltoideo (tibiocalcaneal, tibionavicular, posterior tibiotalar) sono nel pack |
| Distal commissural ligament | legamento commissurale distale |  |
| Hyoepiglottic ligament | legamento ioepiglottico |  |
| Lateral ligament of malleus | legamento laterale del martello |  |
| Lateral metatarsosesamoid ligament (hallux) | legamento metatarso-sesamoideo laterale dell'alluce |  |
| Lateral patellofemoral ligament | legamento femoro-rotuleo laterale |  |
| Lateral phalangeosesamoid ligament (hallux) | legamento falango-sesamoideo laterale dell'alluce |  |
| Longitudinal fascicles (part of the cruciform ligament of the atlas) | fascicoli longitudinali del legamento crociato dell'atlante |  |
| Medial metatarsosesamoid ligament (hallux) | legamento metatarso-sesamoideo mediale dell'alluce |  |
| Medial phalangeosesamoid ligament (hallux) | legamento falango-sesamoideo mediale dell'alluce |  |
| Medial umbilical ligament (cord of umbilical artery) | legamento ombelicale mediale |  |
| Palmar (volar) carpal ligament | legamento carpale palmare | distinto dal retinacolo dei flessori, che e' presente |
| Palmar (volar) plate of metacarpophalangeal (MCP) joint, 1st digit | placca volare MCF, I dito | presenti solo legamenti collaterali MCF e capsule |
| Palmar (volar) plate of metacarpophalangeal (MCP) joint, 2nd digit | placca volare MCF, II dito |  |
| Palmar (volar) plate of metacarpophalangeal (MCP) joint, 3rd digit | placca volare MCF, III dito |  |
| Palmar (volar) plate of metacarpophalangeal (MCP) joint, 4th digit | placca volare MCF, IV dito |  |
| Palmar (volar) plate of metacarpophalangeal (MCP) joint, 5th digit | placca volare MCF, V dito |  |
| Palmar carpal ligament | legamento carpale palmare |  |
| Perineal membrane | membrana perineale |  |
| Perineal membrane#female~300013-03 | membrana perineale (femminile) |  |
| Phalangoglenoid ligament, 1st digit | legamento falango-glenoideo, I dito |  |
| Phalangoglenoid ligaments, 2nd digit | legamenti falango-glenoidei, II dito |  |
| Phalangoglenoid ligaments, 3rd digit | legamenti falango-glenoidei, III dito |  |
| Phalangoglenoid ligaments, 4th digit | legamenti falango-glenoidei, IV dito |  |
| Phalangoglenoid ligaments, 5th digit | legamenti falango-glenoidei, V dito |  |
| Posterior atlanto-occipital membrane | membrana atlanto-occipitale posteriore |  |
| Posterior atlantoaxial ligament | legamento atlanto-assiale posteriore |  |
| Posterior ligament of incus | legamento posteriore dell'incudine |  |
| Proximal commissural ligament | legamento commissurale prossimale |  |
| Pubourethral ligament | legamento pubouretrale |  |
| Pubourethral ligament#female~300015-03 | legamento pubouretrale (femminile) |  |
| Radiate sternocostal ligaments | legamenti sternocostali raggiati |  |
| Tectorial membrane | membrana tectoria |  |
| Tectorial membrane (deep accessory part) | membrana tectoria, parte profonda accessoria |  |
| Tectorial membrane of atlanto-axial joint | membrana tectoria dell'articolazione atlanto-assiale |  |
| Transverse ligament (part of the cruciform ligament of the atlas) | legamento trasverso dell'atlante |  |
| Triangular ligament | legamento triangolare | ambiguo (fegato o complesso fibrocartilagineo triangolare del polso); assente in entrambe le accezioni |
| Uterosacral ligament | legamento uterosacrale |  |
| Vocal ligament | legamento vocale |  |
| Zygapophyseal joint capsules | capsule delle articolazioni zigapofisarie |  |

### Borse e guaine (7 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano | Nota |
|---|---|---|
| Fibulopopliteal bursa | borsa fibulo-poplitea |  |
| Metatarsal bursa | borsa intermetatarsale |  |
| Metatarsophalangeal bursa | borsa metatarsofalangea |  |
| Olecranon bursa | borsa sottocutanea olecranica |  |
| Subcoracoid bursa | borsa sottocoracoidea | possibile sovrapposizione con coracobrachial bursa (presente) |
| Subpopliteal (recess) bursa | recesso sottopopliteo |  |
| Subscapularis bursa | borsa sottotendinea del sottoscapolare |  |

### Denti (15 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano | Nota |
|---|---|---|
| [01] Molar, third (wisdom) | terzo molare superiore destro (18) |  |
| [16] Molar, third (wisdom) | terzo molare superiore sinistro (28) |  |
| [17] Molar, third (wisdom) | terzo molare inferiore sinistro (38) |  |
| [32] Molar, third (wisdom) | terzo molare inferiore destro (48) |  |
| Apical foramen | forame apicale |  |
| Apical foramina | forami apicali |  |
| Cementum | cemento |  |
| Dentin | dentina |  |
| Enamel | smalto |  |
| Periodontal ligament | legamento parodontale | presente la gengiva |
| Periodontal ligament, lower left portion | legamento parodontale, inf. sx |  |
| Periodontal ligament, lower right portion | legamento parodontale, inf. dx |  |
| Periodontal ligament, upper left portion | legamento parodontale, sup. sx |  |
| Periodontal ligament, upper right portion | legamento parodontale, sup. dx |  |
| Pulp | polpa dentaria |  |

### Arterie (117 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Anastomosis (superior mesenteric and inferior pancreatic) |  |
| Anterior artery of right ventricle |  |
| Anterior auricular |  |
| Anterior choroidal |  |
| Anterior radicular arteries |  |
| Anterior scrotal |  |
| Anterior superior alveolar |  |
| Anterior tibial recurrent |  |
| Anterolateral malleolar |  |
| Anterolateral malleolar branches |  |
| Anteromedial frontal branch |  |
| Anteromedial malleolar |  |
| Anteromedial malleolar branches |  |
| Artery of vestibular bulb |  |
| Artery to tail of pancreas |  |
| Articular branch of descending genicular |  |
| Ascending cervical |  |
| Calcarine branch |  |
| Cingular branch |  |
| Communicating branch of posterior tibial and fibular arteries |  |
| Cystic |  |
| Cystic#Artery~000051-02 |  |
| Cystic#Artery~000051-03 |  |
| Deep circumflex iliac |  |
| Deep clitoral |  |
| Descending genicular |  |
| Dorsal callosal branch |  |
| Dorsal clitoral |  |
| Dorsal nasal |  |
| Dorsal pancreatic |  |
| Esophageal |  |
| Gonadal (ovarian) | modello maschile: solo vasi testicolari |
| Gonadal (ovarian), tubal branch |  |
| Great pancreatic (pancreatica magna) |  |
| Hypophyseal |  |
| Inerlobular arteries |  |
| Inferior hypophyseal |  |
| Inferior hypophyseal artery |  |
| Inferior lateral palpebral |  |
| Inferior lateral palpebral artery |  |
| Inferior medial palpebral |  |
| Inferior medial palpebral artery |  |
| Inferior palpebral arterial arch |  |
| Inferior pancreatic |  |
| Inferior rectal |  |
| Inferior segmental artery |  |
| Inferior thyroid (thyroidea ima) |  |
| Inferior vesical |  |
| Interlobar arteries |  |
| Interlobular arteries |  |
| Interlobular artery |  |
| Intrinsic arteries |  |
| Jejunal and ileal branches |  |
| Labial branches |  |
| Labyrinthine |  |
| Lateral circumflex femoral, ascending branch |  |
| Lateral circumflex femoral, transverse branch |  |
| Lateral posterior choroidal |  |
| Medial frontobasal |  |
| Medial hallux branch (of dorsal metatarsal) |  |
| Medial posterior choroidal |  |
| Middle hypophyseal |  |
| Middle rectal |  |
| Middle temporal branch |  |
| Nutrient artery |  |
| Ovarian artery | modello maschile: solo a. testicolare |
| Pancreatic branch of splenic artery | presente a. splenica |
| Pancreatic branches |  |
| Pancreatic branches to head (caput) |  |
| Pancreatic branches, caudal |  |
| Pancreatic branches, superior |  |
| Pancreaticoduodenal, anterior superior | presenti solo anteriore inferiore e pancreaticoduodenale inferiore |
| Pancreaticoduodenal, posterior inferior |  |
| Pancreaticoduodenal, posterior superior |  |
| Paracentral branches |  |
| Periosteal artery |  |
| Polar frontal |  |
| Posterior auricular |  |
| Posterior interventricular branch (posterior descending) of right coronary artery |  |
| Posterior labial |  |
| Posterior meningeal |  |
| Posterior radicular arteries |  |
| Posterior scrotal |  |
| Posterior spinal arteries |  |
| Posterior tibial recurrent |  |
| Posteromedial frontal branch |  |
| Precuneal branches |  |
| Princeps pollicis |  |
| Proximal perforating branches |  |
| Radial recurrent |  |
| Right gastric |  |
| Saphenous branch of descending genicular |  |
| Short gastric |  |
| Superficial circumflex iliac |  |
| Superficial temporal, parietal branch |  |
| Superior hypophyseal |  |
| Superior hypophyseal artery |  |
| Superior lateral palpebral |  |
| Superior lateral palpebral artery |  |
| Superior medial palpebral |  |
| Superior medial palpebral artery |  |
| Superior mesenteric artery, arcade |  |
| Superior mesenteric artery, vasa recta |  |
| Superior palpebral arterial arch |  |
| Superior thoracic |  |
| Superior thyroid artery, sternocleidomastoid branch |  |
| Superior vesical |  |
| Thoracoacromial, acromial branch |  |
| Thoracoacromial, clavicular branch |  |
| Thoracoacromial, deltoid branch |  |
| Thyroid ima |  |
| Umbilical |  |
| Ureteric branch of renal artery |  |
| Uterine |  |
| Uterine, ovarian branch |  |
| Uterine, vaginal branch |  |
| Vaginal |  |

### Vene (75 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Accessory cephalic |  |
| Anterior cardiac veins of right ventricle |  |
| Anterior cardiac veins of right ventricle#Coronary vein~000720-04 |  |
| Anterior cardiac veins of right ventricle#Coronary vein~000720-05 |  |
| Anterior external plexus |  |
| Anterior internal plexus |  |
| Anterior radicular veins |  |
| Anterior spinal vein |  |
| Arcuate vein |  |
| Arcuate veins |  |
| Bridging veins |  |
| Central retinal veins |  |
| Cerebral veins |  |
| Confluence of sinuses |  |
| Cystic#Vein~000398-01 |  |
| Cystic#Vein~000398-02 |  |
| Cystic#Vein~000398-03 |  |
| Deep dorsal clitoral |  |
| Esophageal#Vein~300582-01 |  |
| Esophageal#Vein~300582-05 |  |
| Hypophyseal portal |  |
| Hypophyseal portal veins |  |
| Hypophyseal veins |  |
| Inferior anastomotic vein (of Labbe) |  |
| Inferior cerebral |  |
| Inferior lateral palpebral vein |  |
| Inferior medial palpebral vein |  |
| Inferior palpebral venous arch |  |
| Interlobar veins |  |
| Interlobular vein |  |
| Interlobular veins |  |
| Intervertebral vein |  |
| Intrinsic veins |  |
| Jugular venous arch |  |
| Lacrimal vein |  |
| Middle thyroid |  |
| Obliterated umbilical vein (in ligamentum teres) |  |
| Ovarian vein | solo v. testicolare |
| Ovarian venous plexus |  |
| Pampiniform plexus | presente solo v. testicolare |
| Parietal emissary vein |  |
| Periosteal vein |  |
| Posterior external plexus |  |
| Posterior intercostal veins |  |
| Posterior internal plexus |  |
| Posterior radicular veins |  |
| Posterior spinal vein |  |
| Posterolateral spinal veins |  |
| Prepyloric |  |
| Prepyloric#Vein~300592-03 |  |
| Prostatic venous plexus |  |
| Pterygoid plexus |  |
| Short gastric#Vein~300583-01 |  |
| Short gastric#Vein~300583-05 |  |
| Small cardiac vein |  |
| Sphenoparietal sinus |  |
| Superficial middle cerebral |  |
| Superior anastomotic vein (of Trolard) |  |
| Superior cerebral |  |
| Superior lateral palpebral vein |  |
| Superior medial palpebral vein |  |
| Superior mesenteric vein, arcade |  |
| Superior mesenteric vein, vasa recta |  |
| Superior palpebral venous arch |  |
| Supraorbital vein |  |
| Supratrochlear vein |  |
| Thoracoepigastric |  |
| Transverse facial vein |  |
| Ureteric branch of renal vein |  |
| Uterine venous plexus |  |
| Vaginal venous plexus |  |
| Vein of vestibular bulb |  |
| Vesical venous plexus |  |
| Vorticose (vortex) |  |
| Vorticose (vortex) veins |  |

### Linfatico (68 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Accessory lymph vessel |
| Anterior axillary (pectoral) lymph vessels |
| Anterior jugular lymph vessel |
| Branches of parasternal lymph vessels |
| Branches of submandibular lymph vessel |
| Branches of the lumbar lymph vessels |
| Bronchomediastinal trunk |
| Celiac lymph vessels |
| Cisterna chyli |
| Cisterna chyli#Female~020423-02 |
| Cisterna chyli#Female~020423-03 |
| Cisterna chyli#Female~020423-04 |
| Cisterna chyli#Male~020094-02 |
| Cisterna chyli#Male~020094-03 |
| Cisterna chyli#Male~020094-04 |
| Collecting lymph vessels from glans penis |
| External jugular lymph vessel |
| Facial lymph vessel |
| Femoral group of lymph vessels |
| Fibular group of lymph vessels |
| Gastro-omental lymph vessel |
| Gonadal lymph vessel |
| Hepatic lymph vessels |
| Inferior tracheobronchial lymph vessels |
| Inframammary lymph nodes |
| Intercalated lymph node |
| Intercostal lymph vessels |
| Internal iliac (epigastric) lymph nodes |
| Internal jugular lymph vessel |
| Interpectoral lymph vessels |
| Intestinal lymphatics |
| Intestinal trunk |
| Jugulo-omohyoid lymph node |
| Jugulofacial venous junction lymph nodes |
| Lateral aortic lymph vessels |
| Left gastric lymph nodes |
| Left lymphatic (thoracic) duct |
| Lingual tonsils |
| Lumbar trunk |
| Lymph vessels of the bladder |
| Marginal plexus |
| Mucosa-associated lymphoid tissue (MALT) |
| Occipital lymph vessel |
| Pancreatic lymph vessels |
| Parasternal lymph vessels |
| Paratracheal lymph vessels |
| Parotid-auricular lymph vessel |
| Preaortic inferior mesenteric lymph vessels |
| Prepancreatic |
| Presymphyseal lymph node |
| Promontory lymph node |
| Radial group of lymph vessels |
| Right lymphatic (thoracic) duct |
| Sacral lymph vessels |
| Splenic (lienal) lymph vessels |
| Sternocleidomastoid lymph nodes |
| Subclavian trunk |
| Submandibular lymph vessel |
| Submental lymph vessels |
| Subparotid lymph node |
| Superficial inguinal lymph vessels |
| Superficial lymph vessels from the penis |
| Superior mesenteric lymph vessels |
| Testis and epididymis lymph vessels |
| Thoracic duct |
| Tibial group of lymph vessels |
| Ulnar group of lymph vessels |
| Uterine branch of lymph vessels |

### Nervi (285 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nome italiano | Nota |
|---|---|---|
| 1st lumbar splanchnic |  |  |
| 2nd lumbar splanchnic |  |  |
| 3rd lumbar splanchnic |  |  |
| 4th lumbar splanchnic |  |  |
| 5th lumbar splanchnic nerve |  |  |
| Anococcygeal |  |  |
| Ansa cervicalis, branch to omohyoid |  |  |
| Ansa cervicalis, branch to omohyoid (superior belly) |  |  |
| Ansa cervicalis, branch to sternohyoid |  |  |
| Ansa cervicalis, branch to sternothyroid |  |  |
| Ansa cervicalis, inferior branch |  |  |
| Ansa cervicalis, superior branch |  |  |
| Ansa subclavia |  |  |
| Anterior scrotal (branch of ilioinguinal) |  |  |
| Anterior vagal trunk |  |  |
| Branches to the extrinsic muscles of the tongue |  |  |
| Branches to the intrinsic muscles of the tongue |  |  |
| C01 Spinal nerve (ventral ramus) |  |  |
| C02 Spinal nerve (ventral ramus) |  |  |
| C03 Contribution to ansa cervicalis |  |  |
| C03 Dorsal ramus |  |  |
| C03 Dorsal ramus, lateral branch |  |  |
| C03 Dorsal ramus, medial branch |  |  |
| C03 Spinal nerve (ventral ramus) |  |  |
| C04 Dorsal ramus |  |  |
| C04 Dorsal ramus, lateral branch |  |  |
| C04 Dorsal ramus, medial branch |  |  |
| C04 Spinal nerve (ventral ramus) |  |  |
| C05 Dorsal ramus |  |  |
| C05 Dorsal ramus, lateral branch |  |  |
| C05 Dorsal ramus, medial branch |  |  |
| C06 Dorsal ramus |  |  |
| C06 Dorsal ramus, lateral branch |  |  |
| C06 Dorsal ramus, medial branch |  |  |
| C07 Dorsal ramus |  |  |
| C07 Dorsal ramus, lateral branch |  |  |
| C07 Dorsal ramus, medial branch |  |  |
| C08 Dorsal ramus |  |  |
| C08 Dorsal ramus, lateral branch |  |  |
| C08 Dorsal ramus, medial branch |  |  |
| Cardiac plexus |  |  |
| Celiac ganglia |  |  |
| CN 01 (I) Olfactory, lateral stria |  |  |
| CN 01 (I) Olfactory, medial stria |  |  |
| CN 05 (V) Anterior ethmoidal |  |  |
| CN 05 (V) Anterior superior alveolar |  |  |
| CN 05 (V) Auriculotemporal branch |  |  |
| CN 05 (V) Ciliary ganglion |  |  |
| CN 05 (V) Deep petrosal |  |  |
| CN 05 (V) Frontal branch |  |  |
| CN 05 (V) Ganglionic branches |  |  |
| CN 05 (V) Greater palatine |  |  |
| CN 05 (V) Infraorbital |  |  |
| CN 05 (V) Infratrochlear |  |  |
| CN 05 (V) Lacrimal |  |  |
| CN 05 (V) Long ciliary |  |  |
| CN 05 (V) Middle superior alveolar |  |  |
| CN 05 (V) Nasociliary branch |  |  |
| CN 05 (V) Nasopalatine |  |  |
| CN 05 (V) Nerve of pterygoid canal |  |  |
| CN 05 (V) Ophthalmic, ciliary branch |  |  |
| CN 05 (V) Ophthalmic, frontal branch |  |  |
| CN 05 (V) Orbital branches |  |  |
| CN 05 (V) Otic ganglion |  |  |
| CN 05 (V) Parasympathetic root ganglion |  |  |
| CN 05 (V) Pharyngeal |  |  |
| CN 05 (V) Posterior ethmoidal |  |  |
| CN 05 (V) Posterior superior alveolar |  |  |
| CN 05 (V) Pterygopalatine (sphenopalatine) ganglion |  |  |
| CN 05 (V) Sensory root ganglion |  |  |
| CN 05 (V) Short ciliary nerves |  |  |
| CN 05 (V) Submandibular ganglion |  |  |
| CN 05 (V) Supraorbital |  |  |
| CN 05 (V) Supratrochlear |  |  |
| CN 05 (V) Sympathetic root ganglion |  |  |
| CN 05 (V) Zygomatic |  |  |
| CN 05 (V) Zygomaticofacial |  |  |
| CN 05 (V) Zygomaticotemporal |  |  |
| CN 05 (V)Zygomatic |  |  |
| CN 07 (VII) Buccal branches |  |  |
| CN 07 (VII) Cervical |  |  |
| CN 07 (VII) Geniculate ganglion |  |  |
| CN 07 (VII) Mandibular |  |  |
| CN 07 (VII) Marginal mandibular branch |  |  |
| CN 07 (VII) Posterior auricular |  |  |
| CN 07 (VII) Temporal |  |  |
| CN 07 (VII) Zygomatic |  |  |
| CN 08 (VIII) Vestibulocochlear (statoacoustic), inferior ganglion |  |  |
| CN 08 (VIII) Vestibulocochlear (statoacoustic), superior ganglion |  |  |
| CN 09 (IX) Carotid branch |  |  |
| CN 09 (IX) Glossopharyngeal: Pharyngeal, tonsillar, and lingual branches |  |  |
| CN 09 (IX) Inferior ganglion |  |  |
| CN 09 (IX) Superior ganglion |  |  |
| CN 10 (X) Inferior cervical (vagal) cardiac branch |  |  |
| CN 10 (X) Inferior ganglion |  |  |
| CN 10 (X) Pharyngeal branch |  |  |
| CN 10 (X) Superior cervical (vagal) cardiac nerve |  |  |
| CN 10 (X) Superior ganglion |  |  |
| CN 10 (X) Superior laryngeal nerve |  |  |
| CN 10 (X) Vagus: Recurrent laryngeal |  |  |
| CN 11 (XI) Internal branch |  |  |
| Coccygeal |  |  |
| Deep petrosal |  |  |
| Esophageal plexus |  |  |
| External iliac plexus |  |  |
| Ganglionic branches |  |  |
| Gray rami communicantes |  |  |
| Gray rami communicantes, cervical region |  |  |
| Gray rami communicantes, lumbar region |  |  |
| Gray rami communicantes, sacral region |  |  |
| Gray rami communicantes, thoracic region |  |  |
| Great auricular | nervo grande auricolare |  |
| Greater (superficial) petrosal |  |  |
| Greater occipital | nervo grande occipitale |  |
| Greater splanchnic nerves |  |  |
| Hepatic plexus |  |  |
| Hypogastric |  |  |
| Ileocolic plexus |  |  |
| Inferior cervical (sympathetic) cardiac nerve |  |  |
| Inferior clunial (cluneal) | nervi clunei inferiori |  |
| Inferior hypogastric plexus |  |  |
| Inferior mesenteric ganglion |  |  |
| Inferior mesenteric plexus |  |  |
| Intermesenteric (aortic) plexus |  |  |
| Internal carotid plexus |  |  |
| Internal iliac plexus |  |  |
| Jugular nerve |  |  |
| L01 Dorsal ramus |  |  |
| L01 Dorsal ramus, lateral branch |  |  |
| L01 Dorsal ramus, medial branch |  |  |
| L01 Spinal nerve |  |  |
| L02 Dorsal ramus |  |  |
| L02 Dorsal ramus, lateral branch |  |  |
| L02 Dorsal ramus, medial branch |  |  |
| L02 Spinal nerve |  |  |
| L03 Dorsal ramus |  |  |
| L03 Dorsal ramus, lateral branch |  |  |
| L03 Dorsal ramus, medial branch |  |  |
| L03 Spinal nerve |  |  |
| L04 Dorsal ramus |  |  |
| L04 Dorsal ramus, lateral branch |  |  |
| L04 Dorsal ramus, medial branch |  |  |
| L04 Spinal nerve |  |  |
| L05 Dorsal ramus |  |  |
| L05 Dorsal ramus, lateral branch |  |  |
| L05 Dorsal ramus, medial branch |  |  |
| L05 Spinal nerve |  |  |
| Lateral cord (C05-C07) | fascicolo laterale del plesso brachiale | solo la collezione dei suoi rami |
| Lateral sural cutaneous | nervo cutaneo laterale della sura |  |
| Least splanchnic nerve |  |  |
| Left aorticorenal ganglion |  |  |
| Left colic plexus |  |  |
| Left gastric plexus |  |  |
| Lesser occipital | nervo piccolo occipitale |  |
| Lesser palatine |  |  |
| Lesser splanchnic nerves |  |  |
| Lumbosacral trunk | tronco lombosacrale | esiste solo la collezione Lumbosacral plexus |
| Masseteric | nervo masseterino |  |
| Medial clunial (cluneal) | nervi clunei medi |  |
| Medial cord (C08, T01) | fascicolo mediale del plesso brachiale | solo la collezione dei suoi rami |
| Median, lateral root | radice laterale del nervo mediano |  |
| Median, medial root | radice mediale del nervo mediano |  |
| Middle cervical (sympathetic) cardiac nerve |  |  |
| Middle fascicle |  |  |
| Middle superior alveolar |  |  |
| Nasopalatine |  |  |
| Nerve of pterygoid canal |  |  |
| Nerve to levator ani | nervo dell'elevatore dell'ano | presente solo il muscolo |
| Orbital branches |  |  |
| Ovarian plexus |  |  |
| Pelvic splanchnic nerves |  |  |
| Perineal |  | presenti nervo pudendo e a. pudenda interna, non i rami perineali |
| Periosteal nerve |  |  |
| Pharyngeal |  |  |
| Phrenic nerve (C03-C05) | nervo frenico |  |
| Posterior brachial cutaneous | nervo cutaneo posteriore del braccio |  |
| Posterior fascicle |  |  |
| Posterior vagal branch to lesser curvature |  |  |
| Posterior vagal trunk |  |  |
| Principal anterior vagal branch to lesser curvature of stomach |  |  |
| Prostatic plexus |  |  |
| Pterygopalatine (sphenopalatine) ganglion |  |  |
| Pulmonary plexus |  |  |
| Renal plexus |  |  |
| Right aorticorenal ganglion |  |  |
| Right colic plexus |  |  |
| S01 Spinal nerve |  |  |
| S02 Spinal nerve |  |  |
| S03 Spinal nerve |  |  |
| S04 Spinal nerve |  |  |
| S05 Spinal nerve, contribution to coccygeal plexus |  |  |
| Sacral splanchnic nerves |  |  |
| Sigmoid plexus |  |  |
| Splenic plexus |  |  |
| Suboccipital | nervo sottooccipitale |  |
| Superior cervical (sympathetic) cardiac nerve |  |  |
| Superior clunial (cluneal) | nervi clunei superiori |  |
| Superior hypogastric plexus |  |  |
| Superior mesenteric ganglion |  |  |
| Superior mesenteric nerve |  |  |
| Superior mesenteric plexus |  |  |
| Superior mesenteric plexus branches |  |  |
| Superior rectal plexus |  |  |
| Supraclavicular | nervi sopraclavicolari |  |
| Suprarenal plexus |  |  |
| T01 Cutaneous branches, anterior |  |  |
| T01 Cutaneous branches, lateral |  |  |
| T01 Dorsal ramus |  |  |
| T01 Dorsal ramus, lateral branch |  |  |
| T01 Dorsal ramus, medial branch |  |  |
| T02 Cutaneous branches, anterior |  |  |
| T02 Dorsal ramus |  |  |
| T02 Dorsal ramus, lateral branch |  |  |
| T02 Dorsal ramus, medial branch |  |  |
| T02 Intercostobrachial |  |  |
| T03 Cutaneous branches, anterior |  |  |
| T03 Cutaneous branches, lateral |  |  |
| T03 Dorsal ramus |  |  |
| T03 Dorsal ramus, lateral branch |  |  |
| T03 Dorsal ramus, medial branch |  |  |
| T03 Intercostobrachial |  |  |
| T04 Cutaneous branches, anterior |  |  |
| T04 Cutaneous branches, lateral |  |  |
| T04 Dorsal ramus |  |  |
| T04 Dorsal ramus, lateral branch |  |  |
| T04 Dorsal ramus, medial branch |  |  |
| T05 Cutaneous branches, anterior |  |  |
| T05 Cutaneous branches, lateral |  |  |
| T05 Dorsal ramus |  |  |
| T05 Dorsal ramus, lateral branch |  |  |
| T05 Dorsal ramus, medial branch |  |  |
| T06 Cutaneous branches, anterior |  |  |
| T06 Cutaneous branches, lateral |  |  |
| T06 Dorsal ramus |  |  |
| T06 Dorsal ramus, lateral branch |  |  |
| T06 Dorsal ramus, medial branch |  |  |
| T07 Cutaneous branches, anterior |  |  |
| T07 Cutaneous branches, lateral |  |  |
| T07 Dorsal ramus |  |  |
| T07 Dorsal ramus, lateral branch |  |  |
| T07 Dorsal ramus, medial branch |  |  |
| T08 Cutaneous branches, anterior |  |  |
| T08 Cutaneous branches, lateral |  |  |
| T08 Dorsal ramus |  |  |
| T08 Dorsal ramus, lateral branch |  |  |
| T08 Dorsal ramus, medial branch |  |  |
| T09 Cutaneous branches, anterior |  |  |
| T09 Cutaneous branches, lateral |  |  |
| T09 Dorsal ramus |  |  |
| T09 Dorsal ramus, lateral branch |  |  |
| T09 Dorsal ramus, medial branch |  |  |
| T10 Cutaneous branches, anterior |  |  |
| T10 Cutaneous branches, lateral |  |  |
| T10 Dorsal ramus |  |  |
| T10 Dorsal ramus, lateral branch |  |  |
| T10 Dorsal ramus, medial branch |  |  |
| T11 Cutaneous branches, anterior |  |  |
| T11 Cutaneous branches, lateral |  |  |
| T11 Dorsal ramus |  |  |
| T11 Dorsal ramus, lateral branch |  |  |
| T11 Dorsal ramus, medial branch |  |  |
| T12 (subcostal) Cutaneous branches, anterior |  |  |
| T12 (subcostal) Cutaneous branches, lateral |  |  |
| T12 (subcostal) Spinal nerve (ventral ramus) |  |  |
| T12 Dorsal ramus |  |  |
| T12 Dorsal ramus, lateral branch |  |  |
| T12 Dorsal ramus, medial branch |  |  |
| Temporal |  |  |
| Testicular plexus |  |  |
| Third (least) occipital | terzo nervo occipitale |  |
| Thoracic (sympathetic) cardiac branches |  |  |
| Thoracic aortic plexus |  |  |
| Tympanic nerve, branch of CN IX (glossopharyngeal) |  |  |
| Ureter plexus |  |  |
| Ureteric plexus |  |  |
| Vagal branch to fundus and body of stomach |  |  |
| Vagal branch to fundus and cardiac part of stomach |  |  |
| Vesical plexus |  |  |
| White rami communicantes |  |  |
| White rami communicantes, lumbar region |  |  |
| White rami communicantes, thoracic region |  |  |
| Zygomatic |  |  |
| Zygomaticofacial |  |  |
| Zygomaticoorbital |  |  |
| Zygomaticotemporal |  |  |

### Encefalo e midollo (45 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Angular sulcus (portion of superior temporal sulcus) (inferior parietal lobule) |  |
| Anterior column |  |
| Anterior median fissure |  |
| Arachnoid mater |  |
| Arachnoid trabeculae |  |
| Arachnoid villi |  |
| Arbor vitae |  |
| Arcuate nucleus |  |
| Callosal sulcus |  |
| Cerebral cortex (gray matter) |  |
| Cerebral medulla (white matter) |  |
| Cerebrospinal fluid (in subarachnoid space) |  |
| Conus medullaris |  |
| Dentate gyrus |  |
| Diaphragma sellae |  |
| Dura mater, meningeal layer |  |
| Dura mater, periosteal layer |  |
| Extradural fat (in epidural space) |  |
| Filum terminale |  |
| Forebrain segment |  |
| Frontal pole |  |
| Hypothalamohypophyseal tract |  |
| Indusium griseum |  |
| Interthalamic adhesion, left side |  |
| Interthalamic adhesion, right side |  |
| Lateral sulcus (Sylvian fissure) |  |
| Paraventricular nucleus | solo ipotalamo intero |
| Pia mater | solo dura spinale |
| Posterior median sulcus |  |
| Preoccipital notch |  |
| Rexed lamina I |  |
| Rexed lamina II |  |
| Rexed lamina III |  |
| Rexed lamina IV |  |
| Rexed lamina IX |  |
| Rexed lamina V |  |
| Rexed lamina VI |  |
| Rexed lamina VII |  |
| Rexed lamina VIII |  |
| Rexed lamina X |  |
| Suprachiasmatic nucleus |  |
| Supraoptic nucleus |  |
| Tuberoinfundibular (tuberohypophyseal) tract |  |
| Uncus |  |
| White matter |  |

### Organi di senso (38 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Ampulla of lateral semicircular canal |  |
| Ampulla of posterior semicircular canal |  |
| Ampulla of superior semicircular canal |  |
| Auricular (ear) cartilage |  |
| Auricular cartilage |  |
| Basilar membrane |  |
| Boettcher's cells |  |
| Bony spiral lamina |  |
| Bony wall |  |
| Border cells |  |
| Canal of Schlemm |  |
| Choroid |  |
| Ciliary muscles |  |
| Ciliary processes |  |
| Cochlea |  |
| Cochlear cupula |  |
| Cochlear duct |  |
| External acoustic (auditory) meatus |  |
| External auditory (acoustic) meatus |  |
| Hyaloid canal |  |
| Lacrimal gland, excretory ducts |  |
| Lacrimal puncta |  |
| Lateral semicircular canal |  |
| Middle ear chamber (tympanic cavity) |  |
| Nuel's space |  |
| Optic disc | presenti retina e nervo ottico |
| Ora serrata |  |
| Oval window | presente solo la staffa |
| Posterior semicircular canal |  |
| Round window |  |
| Scala tympani |  |
| Scala vestibuli |  |
| Spiral ligament |  |
| Spiral limbus |  |
| Stria vascularis |  |
| Superior semicircular canal |  |
| Vestibular (Reissner's) membrane |  |
| Vestibule |  |

### Cuore (36 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Anterior fascicle |  |
| Anterior internodal bundle |  |
| Aortic valve annulus |  |
| Atrial branch |  |
| Atrioventricular bundle (bundle of His) |  |
| Atrioventricular node |  |
| Branch to sinoatrial node |  |
| Bundle branch |  |
| Conus arteriosus |  |
| Conus branch |  |
| Endocardium |  |
| Fibrous pericardium |  |
| Interatrial (Bachmann's) bundle |  |
| Interventricular septum |  |
| Interventricular septum#back surface~002614-05 |  |
| Interventricular septum#front surface~000704-04 |  |
| Interventricular septum#front surface~000704-05 |  |
| Middle internodal bundle |  |
| Mitral (bicuspid) valve, annulus |  |
| Mitral (bicuspid) valve, anterior commissure |  |
| Mitral (bicuspid) valve, antermedial (septal) leaflet |  |
| Mitral (bicuspid) valve, chordae tendineae |  |
| Mitral (bicuspid) valve, posterior commissure |  |
| Moderator band (septomarginal trabecula) |  |
| Pericardial cavity |  |
| Pericardium | solo linfonodi pericardici |
| Posterior internodal bundle |  |
| Pulmonary valve, annulus |  |
| Purkinje fibers |  |
| Serous pericardium, parietal layer |  |
| Serous pericardium, visceral layer (epicardium) |  |
| Sinoatrial node |  |
| Tricuspid valve, annulus |  |
| Tricuspid valve, anterior leaflet |  |
| Tricuspid valve, chordae tendineae |  |
| Tricuspid valve, commissure |  |

### Respiratorio (22 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Bronchiolar smooth muscle |  |
| Corniculate tubercles* (see also: digestive system) |  |
| Corniculate tubercles* (see also: respiratory system) |  |
| Cuneiform tubercles* (see also: digestive system) |  |
| Cuneiform tubercles* (see also: respiratory system) |  |
| Hiatus semilunaris |  |
| Horizontal fissure |  |
| Maxillary sinus |  |
| Maxillary sinuses (membranes) |  |
| Oblique fissure | ci sono i lobi polmonari, non le fessure |
| Piriform sinus (fossa)* (see also: respiratory system) |  |
| Primary cartilaginous rings |  |
| Pulmonary ligament |  |
| Root (hilum) of lung |  |
| Secondary cartilaginous rings |  |
| Terminal bronchiole |  |
| Tracheal cartilaginous rings |  |
| Ventricles of larynx |  |
| Vestibular folds (false vocal cords) |  |
| Vestibule of larynx* (see also: digestive system) |  |
| Vestibule of larynx* (see also: respiratory system) |  |
| Vocal folds (true vocal cords) |  |

### Digerente (33 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento | Nota |
|---|---|
| Anal canal |  |
| Cardiac (gastroesophageal, lower esophageal) sphincter, front portion |  |
| Cecum (caecum) |  |
| Circular (middle) muscle layer |  |
| Circular folds |  |
| Circular muscle layer |  |
| Circumvallate (vallate) papillae |  |
| Common hepatic duct |  |
| Cystic duct |  |
| Duodenal papilla, main (ampulla of Vater, hepatopancreatic ampulla) |  |
| Duodenal papilla, minor |  |
| Epiglottic vallecula* (see also: digestive system) |  |
| Epiglottic vallecula* (see also: respiratory system) |  |
| Falciform ligament |  |
| Filiform papillae |  |
| Fungiform papillae |  |
| Ileocecal valve |  |
| Ileum (posterior intestine, distal intestine) |  |
| Ligament of Treitz (suspensory muscle of the duodenum) |  |
| Ligamentum teres (round ligament of the liver, ligamentum teres hepatis) (with obliterated umbilical vein) |  |
| Ligamentum venosum (remnant of ductus venosus) |  |
| Longitudinal (outer) muscle layer |  |
| Median sulcus |  |
| Mesentery |  |
| Oblique (inner) muscle layer |  |
| Oral cavity | solo regione orale di superficie |
| Parietal peritoneum, abdominal | solo grande/piccolo omento |
| Parietal peritoneum, pelvic |  |
| Peritoneum | solo grande/piccolo omento |
| Piriform sinus (fossa)* (see also: digestive system) | presente laringofaringe intera |
| Pyloric sphincter (valve), front portion |  |
| Rectum |  |
| Visceral peritoneum, pelvic |  |

### Urinario (36 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Ascending limb of loop of Henle |
| Bowman's capsule |
| Collecting duct |
| Detrusor muscle |
| Internal urethral sphincter |
| Internal urethral sphincter#Female~300542-03 |
| Internal urethral sphincter#Male~300069-03 |
| Kidney, back half |
| Kidney, front half |
| Major calyces of the renal pelvis |
| Major calyx of renal pelvis |
| Minor calyces of renal pelvis |
| Minor calyces of the renal pelvis |
| Renal capsule |
| Renal capsule, back half |
| Renal capsule, front half |
| Renal columns |
| Renal columns, back half |
| Renal columns, front half |
| Renal cortex |
| Renal cortex, back half |
| Renal cortex, front half |
| Renal medulla, front half |
| Renal papillae of pyramids |
| Renal papillae, back half |
| Renal papillae, front half |
| Renal pelvis |
| Renal pyramids |
| Renal pyramids, back half |
| Renal pyramids, front half |
| Renal sinus, back half |
| Renal sinus, front half |
| Trigone of bladder |
| Ureteral orifice |
| Urethral orifice |
| Verumontanum (seminal colliculus) of prostatic urethra |

### Riproduttivo (43 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Breast |
| Buck's fascia (lower) |
| Buck's fascia (lower)#Male~300073-03 |
| Buck's fascia (upper) |
| Buck's fascia (upper)#Male~300072-03 |
| Bulbourethral (Cowper's) glands |
| Cardinal ligament |
| Clitoral crus |
| Clitoral glans |
| Clitoral shaft |
| Dartos fascia |
| Dartos fascia#Male~300071-03 |
| Developing corpus luteum |
| Developing Corpus luteum |
| Fallopian tube (oviduct, uterine tubes, salpinx) |
| Fimbriae |
| Foreskin (prepuce) |
| Greater vestibular gland (Bartholin's gland) |
| Labia minora |
| Lactiferous ducts |
| Mammary gland lobules |
| Ovarian ligament (utero-ovarian ligament, proper ovarian ligament) |
| Ovary, anterior half |
| Ovary, posterior half |
| Prepuce (hood) |
| Prostatic capsule |
| Round ligament of uterus |
| Ruptured antrum |
| Secondary oocyte |
| Spermatic fascia |
| Suspensory ligament of ovary (infundibulopelvic ligament) |
| Tunica albuginea |
| Tunica albuginea#Male~300074-03 |
| Uterus |
| Uterus, body |
| Uterus, cervix (neck) |
| Uterus, cornu |
| Uterus, endometrium |
| Uterus, fundus |
| Vagina |
| Vagina#Female~001467-02 |
| Vagina#Female~001467-03 |
| Vestibular bulb (clitoral bulb) |

### Endocrino (5 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Beta cells |
| Capillary plexus of the posterior pituitary |
| Coccygeal body |
| Primary capillary plexus |
| Secondary capillary plexus |

### Cute e annessi (37 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Apocrine sweat gland |
| Arrector pili |
| Cuticle |
| Dermal papilla |
| Dermis (papillary) |
| Dermis (reticular) |
| Eccrine sweat gland |
| External root sheath |
| Female (skin) abdomen |
| Female (skin) back |
| Female (skin) foot |
| Female (skin) hand |
| Female (skin) head |
| Female (skin) labia majora |
| Female (skin) leg, lower |
| Female (skin) leg, upper |
| Female (skin) neck |
| Female (skin) pelvis |
| Female (skin) perineum |
| Female (skin) shoulder and arm |
| Female (skin) thorax |
| Glassy membrane |
| Hair follicle |
| Hair matrix |
| Hair shaft |
| Male (skin) penis |
| Male (skin) scrotum |
| Sebaceous (oil) gland |
| Skin, female |
| Skin, male |
| Stratum basale |
| Stratum corneum |
| Stratum granulosum |
| Stratum spinosum |
| Subcutaneous adipose tissue (fat) |
| Subcutaneous areolar connective tissue |
| Sweat |

### Microanatomia (198 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Absorptive cells |
| Actin (thin) filament |
| Adipose tissue |
| Afferent arteriole |
| Alpha cells |
| Alveolar cavitites |
| Alveolar duct |
| Alveolar macrophage |
| Alveolar pore |
| Alveolar pores |
| Alveolar sac |
| Alveolar sac cross section |
| Alveoli |
| Alveolus |
| alveolus |
| Apical dendrite |
| Arterial vasocorona |
| Arteriole |
| Artery of central (Haversian) canal |
| Artery of perforating (Volkmann's) canal |
| Artery of spongy bone |
| Astrocyte |
| Astrocyte, nucleus |
| Axon |
| Axon membrane |
| Axons |
| Basal dendrites |
| Basement membrane |
| Bile canaliculi |
| Bone, blood vessels |
| Bone, cancellous (spongy) bone |
| Bone, compact lining |
| Bone, cortical (compact) bone |
| Bone, osteon |
| Bone, spongy lining |
| Cell body (soma) |
| Central (Haversian) canal |
| Central artery |
| Central nerve |
| Central vein |
| Central veins |
| Centroacinar cells |
| Circumferential lamellae |
| Claudius' cells |
| Collagen fibers |
| Compact bone (of diaphysis) |
| Compact bone (of distal epiphysis) |
| Compact bone (of proximal epiphysis) |
| Concentric lamellae |
| Corona radiata |
| Corpus albicans |
| Corpus luteum |
| Corti tunnel |
| Cytoplasm |
| Delta cells |
| Descending limb of loop of Henle |
| Distal convoluted tubule |
| Duodenal glands |
| Efferent arteriole |
| Endocrine cells |
| Endomysium |
| Endoneurium |
| Endothelium (tunica intima) |
| Enteroendocrine cells |
| Epimysium |
| Epsilon cell |
| External elastic membrane (tunica media) |
| Fascicles |
| Fatty tissue |
| Free nerve endings |
| Germinal epithelium |
| Glomerular capsule |
| Glomerulus |
| Goblet cells |
| Golgi complex |
| Granulosa cells |
| Healthy bone, cancellous (spongy) bone |
| Healthy bone, compact lining |
| Healthy bone, cortical (compact) bone |
| Healthy bone, spongy lining |
| Hensen's cells |
| Hepatocytes |
| Initiation zone (axon hillock and initial segment) |
| Inner (interfascicular) epineurium |
| Inner hair cells |
| Inner hairs |
| Inner phalangeal cells |
| Inner pillars (rods) |
| Intercalated ducts |
| Interlobular ducts |
| Internal elastic membrane (tunica intima) |
| Internal root sheath |
| Internal spiral sulcus |
| Interstitial lamellae |
| Intestinal glands (crypts) |
| Intestinal villi |
| Intralobular ducts |
| Lacteal |
| Lacunae |
| Lamellae |
| Lamellar (Pacinian) corpuscles |
| Lamina propria |
| Langerhan's cells |
| Longitudinal muscle layer |
| Lysosomes |
| Magnocellular neurosecretory cells |
| Melanocytes |
| Microfilaments |
| Microglia |
| Microglia, nuclei |
| Microtubules |
| Microvilli |
| Mitochondria |
| Muscularis mucosae |
| Myelin sheath gaps (nodes of Ranvier) |
| Myelin sheaths |
| Myelinated axon |
| Myofibrils |
| Myosin (thick) filament |
| Nerve fibers |
| Nerve of central (Haversian) canal |
| Nerve of perforating (Volkmann's) canal |
| Neurofilaments |
| Neurosecretory cells |
| Nonmyelinating Schwann cell |
| Nucleolus |
| Nucleus |
| Oligodendrocyte, nuclei |
| Oligodendrocytes |
| Osteocytes |
| Osteocytes in lacunae |
| Outer (epifascicular) epineurium |
| Outer hair cells (row 1) |
| Outer hair cells (row 2) |
| Outer hair cells (row 3) |
| Outer hairs (row 1) |
| Outer hairs (row 2) |
| Outer hairs (row 3) |
| Outer phalangeal (Deiters') cells ( row 1) |
| Outer phalangeal (Deiters') cells (row 2) |
| Outer phalangeal (Deiters') cells (row 3) |
| Outer pillars (rods) |
| Pancreatic acinar cells |
| Pancreatic acinus |
| Pancreatic islet (islet of Langerhans) |
| Pancreatic lobule |
| Parvocellular neurosecretory cells |
| Perforating (Sharpey's) fibers |
| Perforating (Volkmann's) canal |
| Perforating (Volkmann's) canal [variante tipografica] |
| Perimysium |
| Perineural septa |
| Perineurium |
| Peritubular capillaries |
| Peroxisomes |
| Proximal convoluted tubule |
| Respiratory bronchiole |
| Reticular membrane (lamina) |
| Ribosomes |
| Ribosomes, free |
| Rough endoplasmic reticulum |
| Rough endoplasmic reticulum with ribosomes (Nissl bodies) |
| Sarcolemma |
| Sarcomere |
| Sarcoplasmic reticulum |
| Schwann cell nuclei |
| Schwann cell nucleus |
| Serosa |
| Sinusoids |
| Smooth endoplasmic reticulum |
| Smooth muscle (tunica media) |
| Spongy bone (of diaphysis) |
| Spongy bone (of distal epiphysis) |
| Spongy bone (of proximal epiphysis) |
| Spongy bone with endosteum |
| Subendothelial layer (tunica intima) |
| Submucosa |
| Surfactant |
| Synaptic end bulbs |
| Synaptic vesicles |
| T-tubules |
| Tactile (Meissner's) corpuscles |
| Tactile (Merkel) epithelial cells |
| Taste buds |
| Theca cells |
| Tunica externa (adventitia) |
| Type I alveolar cell |
| Type II alveolar cell |
| Unmyelinated axons |
| Vasa recta |
| Vein of central (Haversian) canal |
| Vein of perforating (Volkmann's) canal |
| Vein of spongy bone |
| Venous vasocorona |
| Vesa recta |
| Yellow bone marrow |
| Zona pellucida |
| Zymogen granules |

### Altro (11 mancanti)

**(a) Presenti in Z-Anatomy ma non nel pack:** nessuna.

**(b) Assenti anche in Z-Anatomy:**

| Nome di riferimento |
|---|
| Ampulla |
| Antrum |
| Basal |
| Bronchial |
| Carotid sheath |
| Cecal |
| Endopelvic fascia |
| Frenulum |
| Pubocervical fascia |
| Rectovaginal fascia |
| Rectovaginal fascia#female~300014-03 |

## 4. Strutture parziali (cosa manca)

L'oggetto citato in "Chiave open" esiste nel pack; la suddivisione o la variante richiesta dal riferimento no.

### Ossa (13 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Cranium (neurocranium, braincase) | `frontal bone` | ossa singole presenti, non l'aggregato neurocranio |
| Frontal sinuses (membranes) | `sinus of frontal bone` | manca la mucosa dei seni frontali |
| Hard palate (roof of mouth, bony palate) | `palatine bone` | palato duro non come oggetto unico |
| Ilium | `hip bone` | solo osso dell'anca intero |
| Ischium | `hip bone` | solo osso dell'anca intero |
| Pubis | `hip bone` | solo osso dell'anca intero |
| Sesamoid, lateral | `sesamoid bones of foot` | gruppo sesamoidi del piede, non separati |
| Sesamoid, medial | `sesamoid bones of foot` | gruppo sesamoidi del piede, non separati |
| Stapes (stirrup), anterior crus | `stapes` | staffa intera |
| Stapes (stirrup), foot plate | `stapes` | staffa intera |
| Stapes (stirrup), head | `stapes` | staffa intera |
| Stapes (stirrup), neck | `stapes` | staffa intera |
| Stapes (stirrup), posterior crus | `stapes` | staffa intera |

### Dettagli ossei (7 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Ethmoid, cribriform plate | `ethmoid bone` | solo etmoide intero |
| Ethmoid, crista galli | `ethmoid bone` | solo etmoide intero |
| Ethmoid, perpendicular plate | `ethmoid bone` | solo etmoide intero |
| Mandible, body | `mandible` | mandibola intera |
| Maxilla, hard palate | `maxilla` | palato duro non separato; presenti mascella e osso palatino |
| Nasal conchae (turbinates), middle | `ethmoid bone` | concha media inclusa nell'etmoide |
| Nasal conchae (turbinates), superior (upper) | `ethmoid bone` | concha superiore inclusa nell'etmoide |

### Muscoli (49 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Antebrachial fascia, anterior compartment | `antebrachial fascia` | fascia intera, non divisa per compartimento |
| Antebrachial fascia, posterior compartment | `antebrachial fascia` | fascia intera, non divisa per compartimento |
| Brachial fascia, anterior compartment | `brachial fascia` | fascia intera, non divisa per loggia |
| Brachial fascia, posterior compartment | `brachial fascia` | fascia intera, non divisa per loggia |
| Crural fascia, anterior compartment | `crural fascia` | fascia crurale intera, compartimenti non distinti |
| Crural fascia, lateral compartment | `crural fascia` | fascia crurale intera, compartimenti non distinti |
| Crural fascia, superficial posterior compartment | `crural fascia` | fascia crurale intera, compartimenti non distinti |
| Digastric fibrous loop | `intermediate tendon of digastric` | presente il tendine intermedio, non l'ansa fibrosa |
| Dorsal interosseous 1st | `dorsal interossei muscles of hand` | solo gruppo dei 4 interossei dorsali |
| Dorsal interosseous 2nd | `dorsal interossei muscles of hand` | solo gruppo dei 4 interossei dorsali |
| Dorsal interosseous 3rd | `dorsal interossei muscles of hand` | solo gruppo dei 4 interossei dorsali |
| Dorsal interosseous 4th | `dorsal interossei muscles of hand` | solo gruppo dei 4 interossei dorsali |
| Dorsal interosseus 1st | `dorsal interossei muscles of hand` | duplicato (piede?); solo gruppo |
| Dorsal interosseus 2nd | `dorsal interossei muscles of hand` | duplicato (piede?); solo gruppo |
| Dorsal interosseus 3rd | `dorsal interossei muscles of hand` | duplicato (piede?); solo gruppo |
| Dorsal interosseus 4th | `dorsal interossei muscles of hand` | duplicato (piede?); solo gruppo |
| Fascia lata, anterior compartment | `fascia lata` | fascia lata intera |
| Fascia lata, medial compartment | `fascia lata` | fascia lata intera |
| Fascia lata, posterior compartment | `fascia lata` | fascia lata intera |
| Inferior pharyngeal constrictor (cricopharyngeal part) | `inferior pharyngeal constrictor` | costrittore non diviso in parti |
| Inferior pharyngeal constrictor (thyropharyngeal part) | `inferior pharyngeal constrictor` | costrittore non diviso in parti |
| Intercostal [11] | `internal intercostal` | muscoli e nervi intercostali solo come oggetti complessivi |
| Intertransversarii anteriores cervicis | `intertransversarii` | solo gruppo generico |
| Intertransversarii mediales lumborum | `intertransversarii` | solo laterali lombari (parti dorsali/ventrali) e gruppo generico |
| Intertransversarii posteriores cervicis | `intertransversarii` | solo gruppo generico |
| Longus colli (inferior oblique) | `longus colli` | muscolo intero, parti non separate |
| Longus colli (superior oblique) | `longus colli` | muscolo intero, parti non separate |
| Longus colli (vertical) | `longus colli` | muscolo intero, parti non separate |
| Lumbrical 1st | `lumbrical muscles of hand` | lombricali della mano come oggetto unico |
| Lumbrical 2nd | `lumbrical muscles of hand` | lombricali della mano come oggetto unico |
| Lumbrical 3rd | `lumbrical muscles of hand` | lombricali della mano come oggetto unico |
| Lumbrical 4th | `lumbrical muscles of hand` | lombricali della mano come oggetto unico |
| Nasalis, alar portion | `nasalis` | nasale intero |
| Nasalis, transverse portion | `nasalis` | nasale intero |
| Palmar aponeurosis, longitudinal fascicles | `palmar aponeurosis` | manca la suddivisione in fascicoli |
| Palmar aponeurosis, transverse fascicles | `palmar aponeurosis` | manca la suddivisione in fascicoli; esiste il legamento metacarpale trasverso superficiale |
| Palmar interosseous 1st | `palmar interossei` | gruppo unico |
| Palmar interosseous 2nd | `palmar interossei` | gruppo unico |
| Palmar interosseous 3rd | `palmar interossei` | gruppo unico |
| Prerectal fibers (part of levator ani) | `levator ani` | presenti levator ani, pubococcigeo, pubo-anale; non le fibre prerettali |
| Puborectalis (part of levator ani) | `levator ani` | nessun puborettale separato; compreso nel levator ani |
| Rotatores breves | `rotatores` | solo muscolo generico rotatores |
| Rotatores longi | `rotatores` | solo muscolo generico rotatores |
| Rotatores thoracis breves | `rotatores` | solo muscolo generico rotatores |
| Rotatores thoracis longi | `rotatores` | solo muscolo generico rotatores |
| Semispinalis capitis (lateral fascicle) | `semispinalis capitis` | muscolo intero, non i fascicoli |
| Semispinalis capitis (medial fascicle) | `semispinalis capitis` | muscolo intero, non i fascicoli |
| Temporal fascia | `superficial layer of temporal fascia` | manca lo strato profondo |
| Triceps (triceps brachii) tendon | `triceps brachii` | tendine non separato |

### Legamenti e articolazioni (118 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Annular ligaments, 1st digit | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme della guaina fibrosa; nessuna parte anulare (pulegge A1-A5) |
| Annular ligaments, 2nd digit | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme; nessuna parte anulare |
| Annular ligaments, 3rd digit | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme; nessuna parte anulare |
| Annular ligaments, 4th digit | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme; nessuna parte anulare |
| Annular ligaments, 5th digit | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme; nessuna parte anulare |
| Anterior longitudinal ligament, cervical region | `anterior longitudinal ligament` | legamento intero, non diviso per regione |
| Anterior longitudinal ligament, lumbar region | `anterior longitudinal ligament` | legamento intero, non diviso per regione |
| Anterior longitudinal ligament, sacral region | `anterior longitudinal ligament` | legamento intero, non diviso per regione |
| Anterior longitudinal ligament, thoracic region | `anterior longitudinal ligament` | legamento intero, non diviso per regione |
| Articular capsule of 1st digit (thumb, pollex), interphalangeal joint | `articular capsules of proximal interphalangeal joints` | solo capsule IP della mano aggregate; nessuna capsula IP del pollice separata |
| Articular capsule of 1st digit (thumb, pollex), metacarpophalangeal (MCP) joint | `articular capsules of metacarpophalangeal joints` | solo capsule MCP aggregate |
| Articular capsule of 2nd digit (index finger), distal interphalangeal (DIP) joint | `articular capsules of distal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 2nd digit (index finger), metacarpophalangeal (MCP) joint | `articular capsules of metacarpophalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 2nd digit (index finger), proximal interphalangeal (PIP) joint | `articular capsules of proximal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 3rd digit (middle finger), distal interphalangeal (DIP) joint | `articular capsules of distal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 3rd digit (middle finger), metacarpophalangeal (MCP) joint | `articular capsules of metacarpophalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 3rd digit (middle finger), proximal interphalangeal (PIP) joint | `articular capsules of proximal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 4th digit (ring finger), distal interphalangeal (DIP) joint | `articular capsules of distal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 4th digit (ring finger), metacarpophalangeal (MCP) joint | `articular capsules of metacarpophalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 4th digit (ring finger), proximal interphalangeal (PIP) joint | `articular capsules of proximal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 5th digit (pinky, little finger), distal interphalangeal (DIP) joint | `articular capsules of distal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 5th digit (pinky, little finger), metacarpophalangeal (MCP) joint | `articular capsules of metacarpophalangeal joints` | oggetto aggregato per tutte le dita |
| Articular capsule of 5th digit (pinky, little finger), proximal interphalangeal (PIP) joint | `articular capsules of proximal interphalangeal joints` | oggetto aggregato per tutte le dita |
| Bifurcate (calcaneocuboid and calcaneonavicular) ligament | `calcaneonavicular ligament` | presenti le due componenti, non il legamento biforcato come insieme |
| Collateral ligaments (2nd digit, index toe) | `collateral metatarsophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments (3rd digit, middle toe) | `collateral metatarsophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments (4th digit, 4th toe) | `collateral metatarsophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments (5th digit, pinky toe) | `collateral metatarsophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments (hallux) | `collateral metatarsophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of distal interphalangeal (DIP) joint capsule, (2nd digit, index toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of distal interphalangeal (DIP) joint capsule, (3rd digit, middle toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of distal interphalangeal (DIP) joint capsule, (4th digit, 4th toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of distal interphalangeal (DIP) joint capsule, (5th digit, pinky toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of distal interphalangeal (DIP) joint, 1st digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of distal interphalangeal (DIP) joint, 2nd digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of distal interphalangeal (DIP) joint, 3rd digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of distal interphalangeal (DIP) joint, 4th digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of distal interphalangeal (DIP) joint, 5th digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of interphalangeal joint capsule, hallux | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of metacarpophalangeal (MCP) joint, 1st digit | `collateral metacarpophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of metacarpophalangeal (MCP) joint, 2nd digit | `collateral metacarpophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of metacarpophalangeal (MCP) joint, 3rd digit | `collateral metacarpophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of metacarpophalangeal (MCP) joint, 4th digit | `collateral metacarpophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of metacarpophalangeal (MCP) joint, 5th digit | `collateral metacarpophalangeal ligaments` | oggetto cumulativo per tutte le dita |
| Collateral ligaments of proximal interphalangeal (PIP) joint capsule, (2nd digit, index toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of proximal interphalangeal (PIP) joint capsule, (3rd digit, middle toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of proximal interphalangeal (PIP) joint capsule, (4th digit, 4th toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of proximal interphalangeal (PIP) joint capsule, (5th digit, pinky toe) | `collateral interphalangeal ligaments of foot` | oggetto cumulativo per le dita del piede |
| Collateral ligaments of proximal interphalangeal (PIP) joint, 2nd digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of proximal interphalangeal (PIP) joint, 3rd digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of proximal interphalangeal (PIP) joint, 4th digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Collateral ligaments of proximal interphalangeal (PIP) joint, 5th digit | `collateral interphalangeal ligaments of hand` | oggetto cumulativo per le dita della mano |
| Cruciate (cruciform) ligaments, 2nd digit | `cruciform part of fibrous sheath of digit of hand` | oggetto cumulativo per tutte le dita |
| Cruciate (cruciform) ligaments, 3rd digit | `cruciform part of fibrous sheath of digit of hand` | oggetto cumulativo per tutte le dita |
| Cruciate (cruciform) ligaments, 4th digit | `cruciform part of fibrous sheath of digit of hand` | oggetto cumulativo per tutte le dita |
| Cruciate (cruciform) ligaments, 5th digit | `cruciform part of fibrous sheath of digit of hand` | oggetto cumulativo per tutte le dita |
| Distal intercarpal ligaments | `capitohamate interosseous ligament` | CORRETTO (era "mancante"): presenti i singoli legamenti della fila distale (capitohamate interosseous, palmar capitohamate, trapeziotrapezoidal interosseous, trapezoideocapitate interosseous, palmar trapezoideocapitate); manca solo la voce di gruppo |
| Distal interphalangeal (DIP) joint capsule (2nd digit, index toe) | `articular capsules of distal interphalangeal joints of foot` | capsule raggruppate per piede |
| Distal interphalangeal (DIP) joint capsule (3rd digit, middle toe) | `articular capsules of distal interphalangeal joints of foot` | capsule raggruppate per piede |
| Distal interphalangeal (DIP) joint capsule (4th digit, 4th toe) | `articular capsules of distal interphalangeal joints of foot` | capsule raggruppate per piede |
| Distal interphalangeal (DIP) joint capsule (5th digit, pinky toe) | `articular capsules of distal interphalangeal joints of foot` | capsule raggruppate per piede |
| Distal interphalangeal (DIP) joint capsule, (2nd digit, index toe) | `articular capsules of distal interphalangeal joints of foot` | duplicato; capsule raggruppate |
| Distal interphalangeal (DIP) joint capsule, (3rd digit, middle toe) | `articular capsules of distal interphalangeal joints of foot` | duplicato; capsule raggruppate |
| Distal interphalangeal (DIP) joint capsule, (4th digit, 4th toe) | `articular capsules of distal interphalangeal joints of foot` | duplicato; capsule raggruppate |
| Distal interphalangeal (DIP) joint capsule, (5th digit, pinky toe) | `articular capsules of distal interphalangeal joints of foot` | duplicato; capsule raggruppate |
| Iliofemoral ligament | `descending part of iliofemoral ligament` | presenti parte discendente e trasversa (insieme coprono il legamento) |
| Infrapatellar | `infrapatellar fat pad` | voce ambigua; presenti corpo adiposo, borse infrapatellari, ramo infrapatellare del safeno |
| Intertransverse (cervical) ligaments | `intertransverse ligaments` | unico oggetto, non per regione |
| Intertransverse (lumbar) ligaments | `intertransverse ligaments` | unico oggetto, non per regione |
| Intertransverse (thoracic) ligaments | `intertransverse ligaments` | unico oggetto, non per regione |
| Intertransverse ligaments, cervical region | `intertransverse ligaments` | unico oggetto, non per regione |
| Intertransverse ligaments, lumbar region | `intertransverse ligaments` | unico oggetto, non per regione |
| Intertransverse ligaments, thoracic region | `intertransverse ligaments` | unico oggetto, non per regione |
| Ligamenta flava, cervical region | `ligamenta flava` | unico oggetto non diviso per regione |
| Ligamenta flava, lumbar region | `ligamenta flava` | unico oggetto non diviso per regione |
| Ligamenta flava, thoracic region | `ligamenta flava` | unico oggetto non diviso per regione |
| Medial patellofemoral ligament | `medial patellar retinaculum` | MPFL non separato; presente il retinacolo patellare mediale |
| Metatarsophalangeal articular capsule (2nd digit, index toe) | `articular capsules of metatarsophalangeal joints` | oggetto unico per tutte le dita |
| Metatarsophalangeal articular capsule (3rd digit, middle toe) | `articular capsules of metatarsophalangeal joints` | oggetto unico per tutte le dita |
| Metatarsophalangeal articular capsule (4th digit, 4th toe) | `articular capsules of metatarsophalangeal joints` | oggetto unico per tutte le dita |
| Metatarsophalangeal articular capsule (5th digit, pinky toe) | `articular capsules of metatarsophalangeal joints` | oggetto unico per tutte le dita |
| Metatarsophalangeal articular capsule of hallux | `articular capsules of metatarsophalangeal joints` | oggetto unico per tutte le dita |
| Palmar (volar) carpometacarpal ligaments, 1st digit | `palmar carpometacarpal ligaments` | gruppo unico, non per dito |
| Palmar (volar) plate of distal interphalangeal (DIP) joint, 1st digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of distal interphalangeal (DIP) joint, 2nd digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of distal interphalangeal (DIP) joint, 3rd digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of distal interphalangeal (DIP) joint, 4th digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of distal interphalangeal (DIP) joint, 5th digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of proximal interphalangeal (PIP) joint, 2nd digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of proximal interphalangeal (PIP) joint, 3rd digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of proximal interphalangeal (PIP) joint, 4th digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) plate of proximal interphalangeal (PIP) joint, 5th digit | `palmar interphalangeal ligaments` | gruppo unico per tutte le dita |
| Palmar (volar) radiocarpal ligament | `radioscaphocapitate ligament` | CORRETTO (era "mancante"): in Z-Anatomy esiste la collezione "Palmar radiocarpal ligament" con Radioscaphocapitate e Radiocapitate ligament, entrambi nel pack; mancano i legamenti radiolunati lungo e corto |
| Plantar plate (2nd digit, index toe) | `plantar metatarsophalangeal ligaments` | gruppo unico, non per dito |
| Plantar plate (3rd digit, middle toe) | `plantar metatarsophalangeal ligaments` | gruppo unico, non per dito |
| Plantar plate (4th digit, 4th toe) | `plantar metatarsophalangeal ligaments` | gruppo unico, non per dito |
| Plantar plate (5th digit, pinky toe) | `plantar metatarsophalangeal ligaments` | gruppo unico, non per dito |
| Plantar plate (hallux) | `plantar metatarsophalangeal ligaments` | gruppo unico, non per dito |
| Posterior longitudinal ligament, cervical region | `posterior longitudinal ligament` | legamento intero, non per regione |
| Posterior longitudinal ligament, lumbar region | `posterior longitudinal ligament` | legamento intero, non per regione |
| Posterior longitudinal ligament, thoracic region | `posterior longitudinal ligament` | legamento intero, non per regione |
| Posterior sacroiliac ligament, lower | `posterior sacro-iliac ligament` | legamento intero |
| Posterior sacroiliac ligament, upper | `posterior sacro-iliac ligament` | legamento intero |
| Proximal interphalangeal (PIP) joint capsule (2nd digit, index toe) | `articular capsules of proximal interphalangeal joints of foot` | capsula raggruppata, non per dito |
| Proximal interphalangeal (PIP) joint capsule (3rd digit, middle toe) | `articular capsules of proximal interphalangeal joints of foot` | capsula raggruppata, non per dito |
| Proximal interphalangeal (PIP) joint capsule (4th digit, 4th toe) | `articular capsules of proximal interphalangeal joints of foot` | capsula raggruppata, non per dito |
| Proximal interphalangeal (PIP) joint capsule (5th digit, pinky toe) | `articular capsules of proximal interphalangeal joints of foot` | capsula raggruppata, non per dito |
| Proximal interphalangeal (PIP) joint capsule, (2nd digit, index toe) | `articular capsules of proximal interphalangeal joints of foot` | duplicato; capsula raggruppata |
| Proximal interphalangeal (PIP) joint capsule, (3rd digit, middle toe) | `articular capsules of proximal interphalangeal joints of foot` | duplicato; capsula raggruppata |
| Proximal interphalangeal (PIP) joint capsule, (4th digit, 4th toe) | `articular capsules of proximal interphalangeal joints of foot` | duplicato; capsula raggruppata |
| Radiate carpal ligament, capitotrapezial | `palmar trapezoideocapitate ligament` | corrispondenza incerta (trapezio vs trapezoide); presente anche il legamento radiato intero |
| Supraspinous ligament, lumbar region | `supraspinous ligament` | legamento unico |
| Supraspinous ligament, sacral region | `supraspinous ligament` | legamento unico |
| Supraspinous ligament, thoracic region | `supraspinous ligament` | legamento unico |
| Tendinous arch | `tendinous arch of levator ani` | solo arco tendineo del levator ani, non quello della fascia pelvica |
| Thyrohyoid membrane | `median thyrohyoid ligament` | presenti legamenti tiroioidei mediano e laterale, non la lamina intera |
| Ulnar collateral ligament, anterior | `ulnar collateral ligament` | fascio anteriore non separato |
| Ulnar collateral ligament, transverse | `ulnar collateral ligament` | fascio trasverso non separato |

### Borse e guaine (5 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Calcaneal (of medial malleolus) bursa | `subcutaneous bursa of medial malleolus` | corrispondenza incerta; presenti anche subcutaneous e subtendinous calcaneal bursa |
| Common digital tendon sheath | `synovial sheaths of digits of hand` | guaine sinoviali delle dita in blocco |
| Common flexor tendon sheath, radial portion | `common flexor tendon sheath` | guaina intera, non separata radiale/ulnare |
| Common flexor tendon sheath, ulnar portion | `common flexor tendon sheath` | guaina intera, non separata radiale/ulnare |
| Fibrous sheath | `cruciform part of fibrous sheath of digit of hand` | solo parte cruciforme della guaina fibrosa delle dita della mano |

### Arterie (51 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Anterior cerebral segment | `anterior cerebral artery` | arteria intera, senza segmenti A1/A2 |
| Anterior inferior segmental artery | `anterior branch of renal artery` | solo ramo anteriore dell'arteria renale, niente arterie segmentali |
| Anterior meningeal | `anterior ethmoidal artery` | presente solo il vaso di origine (a. etmoidale anteriore) |
| Anterior superior segmental artery | `anterior branch of renal artery` | solo ramo anteriore dell'arteria renale, niente arterie segmentali |
| Ascending pharyngeal, meningeal branch | `ascending pharyngeal artery` | solo il tronco |
| Ascending pharyngeal, pharyngeal branch | `ascending pharyngeal artery` | solo il tronco |
| Branches of hepatic artery | `proper hepatic artery` | diramazioni intraepatiche assenti |
| Cerebral arteries | `anterior cerebral artery` | etichetta di gruppo; presenti ACA, MCA (segmenti), PCA |
| Common plantar | `common plantar digital arteries` | presenti arterie digitali plantari comuni e rami nervosi |
| Dorsal common digital | `dorsal digital arteries of hand` | voce ambigua; solo arterie digitali dorsali |
| Dorsal digital | `dorsal digital arteries of hand` | voce generica; presenti arterie, vene e rami nervosi digitali dorsali |
| Dorsal metatarsal and digital branches | `dorsal metatarsal arteries` | presenti anche dorsal digital arteries of foot |
| First intercostal | `first posterior intercostal artery` | voce ambigua; presenti a. intercostale posteriore I e gruppi intercostali |
| Infraorbital | `infra-orbital artery` | voce ambigua; solo l'arteria, nervo e vena assenti |
| Intermediomedial frontal branch | `frontal branches of callosomarginal artery` | rami frontali in blocco |
| Internal carotid, cavernous part | `internal carotid artery` | arteria intera, senza parti |
| Internal carotid, cerebral part | `internal carotid artery` | arteria intera, senza parti |
| Internal carotid, cervical part | `internal carotid artery` | arteria intera, senza parti |
| Internal carotid, petrous part | `internal carotid artery` | arteria intera, senza parti |
| Lateral calcaneal | `calcaneal branches of fibular artery` | voce ambigua; solo rami calcaneari arteriosi |
| Lateral nasal | `posterior lateral nasal branches of sphenopalatine artery.` | solo rami nasali laterali posteriori della sfenopalatina |
| Medial circumflex femoral, acetabular branch | `medial circumflex femoral artery` | ramo non separato |
| Medial circumflex femoral, ascending branch | `medial circumflex femoral artery` | ramo non separato |
| Medial circumflex femoral, deep branch | `medial circumflex femoral artery` | ramo non separato |
| Medial circumflex femoral, descending branch | `medial circumflex femoral artery` | ramo non separato |
| Medial circumflex femoral, superficial branch | `medial circumflex femoral artery` | ramo non separato |
| Medial plantar, deep branch | `medial plantar artery` | ramo profondo non separato |
| Obturator | `obturator artery` | voce ambigua; presenti arteria e nervo otturatorio, manca la vena |
| Occipital artery, sternocleidomastoid branches | `occipital artery` | manca il ramo sternocleidomastoideo |
| Palmar digital | `proper palmar digital arteries` | voce generica; presenti arterie digitali palmari comuni/proprie, rami nervosi, vene |
| Parietal branch | `parietal branches of middle cerebral artery` | manca ad es. il ramo parietale della temporale superficiale |
| Perforating branches | `perforating branches of plantar metatarsal arteries` | voce generica; presenti anche arterie perforanti femorali e vene perforanti |
| Plantar digital | `proper plantar digital arteries` | voce generica; presenti arterie digitali plantari, rami nervosi, vene |
| Pontine | `medial pontine branches of basilar artery` | presenti rami pontini mediali e laterali; nessuna vena pontina |
| Posterior ciliary | `short posterior ciliary arteries` | presenti brevi e lunghe separate |
| Posterior ciliary arteries | `short posterior ciliary arteries` | presenti brevi e lunghe separate |
| Proper hepatic, left branch | `proper hepatic artery` | ramo sinistro non separato |
| Proper hepatic, right branch | `proper hepatic artery` | ramo destro non separato |
| Pulmonary arteries (base of) | `right pulmonary artery` | presenti aa. polmonari dx/sx, tronco e biforcazione |
| Pulmonary trunk (base of) | `pulmonary trunk` | tronco polmonare intero |
| Radial, dorsal carpal branch | `dorsal carpal anastomosis` | presenti rete carpale dorsale e ramo carpale dorsale dell'ulnare |
| Second intercostal | `second posterior intercostal artery` | voce ambigua; presenti a. intercostale posteriore II e nervi intercostali (gruppo) |
| Segmental arteries | `anterior segmental artery of left lung` | presenti arterie segmentali polmonari singole |
| Sigmoid | `sigmoid arteries` | voce ambigua; presenti arterie, vene, linfonodi sigmoidei e colon sigmoideo |
| Sphenopalatine | `posterior septal branches of sphenopalatine artery` | solo rami, non il tronco |
| Subcostal [12] | `subcostal artery` | voce ambigua; presenti a. e vv. sottocostali, manca il nervo |
| Superior alveolar | `posterior superior alveolar artery` | solo a. alveolare superiore posteriore |
| Superior mesenteric artery, branches | `superior mesenteric artery` | presenti ileocolica, appendicolare, pancreaticoduodenale inf.; mancano digiunali/ileali, colica media e destra |
| Superior thyroid | `superior thyroid vein` | presente solo la vena |
| Ulnar recurrent, anterior | `ulnar recurrent artery` | ramo anteriore non separato |
| Ulnar recurrent, posterior | `ulnar recurrent artery` | ramo posteriore non separato |

### Vene (12 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Branches of hepatic portal vein | `hepatic portal vein` | diramazioni intraepatiche assenti |
| Dorsal venous arch, perforating branch | `perforating veins` | ramo specifico non distinto |
| Gastroepiploic (gastro-omental) | `left gastro-omental vein` | presenti vene sx/dx; manca l'arteria |
| Hepatic vein, intermediate | `hepatic veins` | vene epatiche non distinte |
| Inferior vena cava (base of) | `inferior vena cava (thoracic part)` | manca la base separata |
| Intercapitular | `intercapitular veins of foot` | solo vene del piede; quelle della mano assenti |
| Lateral sacral | `lateral sacral veins` | presenti le vene; arteria assente |
| Lumbar, union between ascending lumbar | `left ascending lumbar vein` | presente la vena lombare ascendente, non l'anastomosi |
| Pulmonary veins (base of) | `left superior pulmonary vein` | presenti le 4 vene polmonari intere |
| Superficial (dorsal) digital | `dorsal digital veins of hand` | voce ambigua; presenti vene/arterie/rami digitali dorsali di mano e piede |
| Superficial (dorsal) metatarsal | `dorsal metatarsal veins` | voce ambigua; presenti vene e arterie metatarsali dorsali |
| Superior mesenteric vein, branches | `superior mesenteric vein` | solo il tronco |

### Linfatico (20 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Anterior deep cervical lymph nodes | `pretracheal nodes` | presenti pretracheal, thyroid, paratracheal nodes; mancano prelaryngeal nodes e voce di gruppo |
| Common iliac lymph nodes | `medial common iliac nodes` | nodi divisi in mediali/intermedi/laterali, non il gruppo intero |
| Deep inguinal lymph nodes | `intermediate deep inguinal node` | solo nodi profondi intermedio e prossimale |
| External iliac lymph nodes | `intermediate external iliac nodes` | presenti intermedio e mediale, manca il laterale |
| Gastric (cardiac nodes of stomach) lymph nodes | `right gastric nodes` | presenti right gastric e pilorici; mancano left gastric/cardiaci |
| Gastroepiploic (gastro-omental) lymph nodes | `right gastro-omental nodes` | manca il gruppo sinistro |
| Hepatic lymph nodes | `cystic node` | presente solo il cystic node (sottogruppo) |
| Pancreaticoduodenal lymph nodes | `superior pancreaticoduodenal nodes` | manca il gruppo inferiore |
| Popliteal lymph nodes | `deep popliteal nodes` | presenti profondi e superficiali separati |
| Posterior lateral superficial cervical (spinal accessory) lymph nodes | `superficial lateral cervical nodes` | gruppo laterale superficiale, non la sottodivisione accessoria |
| Preaortic (inferior mesenteric) lymph nodes | `pre-aortic nodes` | gruppo preaortico generico |
| Preaortic (superior mesenteric) lymph nodes | `central superior mesenteric nodes` | presenti pre-aortic, central e paracolic superior mesenteric nodes |
| Subclavian lymph node | `apical axillary nodes` | nessun nodo succlavio esplicito; piu vicini apicali ascellari e infraclavicolari |
| Superficial inguinal lymph nodes (horizontal tract) | `superolateral superficial inguinal nodes` | presenti superolaterali/superomediali, non la divisione come tale |
| Superficial inguinal lymph nodes (vertical tract) | `inferior superficial inguinal nodes` | presenti nodi inguinali superficiali inferiori |
| Superior deep lateral cervical (internal jugular) lymph nodes | `lateral superior jugular node` | corrispondenza approssimata (presente anche jugulodigastric node) |
| Superior lateral superficial cervical (external jugular) lymph node | `superficial lateral cervical nodes` | gruppo in blocco |
| Superior thyroid lymph nodes | `thyroid nodes` | gruppo tiroideo generico |
| Suprahyoid lymph node | `submental nodes` | solo linfonodi sottomentali in blocco |
| Virchow's node | `supraclavicular nodes` | solo gruppo sovraclaveare generico |

### Nervi (139 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Anterior divisions | `anterior division of superior trunk of brachial plexus` | presenti le tre divisioni anteriori del plesso brachiale, nessuna voce di gruppo |
| C01 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C01 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C01 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C02 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C02 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C02 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C03 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C03 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C03 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C04 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C04 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C04 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C05 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C05 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C05 Spinal nerve (ventral ramus) | `roots of brachial plexus` | solo come radice del plesso brachiale aggregata |
| C05 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C06 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C06 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C06 Spinal nerve (ventral ramus) | `roots of brachial plexus` | solo come radice del plesso brachiale aggregata |
| C06 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C07 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C07 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C07 Spinal nerve (ventral ramus) | `roots of brachial plexus` | solo come radice del plesso brachiale aggregata |
| C07 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| C08 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| C08 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| C08 Spinal nerve (ventral ramus) | `roots of brachial plexus` | solo come radice del plesso brachiale aggregata |
| C08 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| Cervical sympathetic trunk | `sympathetic trunk` | tronco simpatico intero, non il tratto cervicale |
| Cervicothoracic (stellate) ganglion | `ganglia of sympathetic trunk` | gangli in blocco, stellato non separato |
| CN 01 (I) Olfactory, olfactory bulb | `olfactory nerve (i)` | oggetto unico bulbo+tratto |
| CN 01 (I) Olfactory, olfactory tract | `olfactory nerve (i)` | oggetto unico bulbo+tratto |
| CN 05 (V) Mandibular | `anterior division of mandibular nerve` | presenti divisioni anteriore/posteriore e trigemino intero, non il tronco mandibolare |
| CN 05 (V) Trigeminal (semilunar) ganglion | `trigeminal nerve (v)` | trigemino e radici sensitiva/motoria; ganglio non separato |
| CN 07 (VII) Facial, ear segment | `facial nerve (vii)` | nervo facciale intero |
| CN 08 (VIII) Vestibulocochlear (statoacoustic), branches of inferior ganglion | `vestibular nerve` | nervo vestibolare intero |
| CN 08 (VIII) Vestibulocochlear (statoacoustic), branches of superior ganglion | `vestibular nerve` | nervo vestibolare intero |
| CN 11 (XI) Spinal portion | `accessory nerve (xi)` | nervo accessorio intero e nucleo |
| Deep fibular (peroneal), lateral branch | `deep fibular nerve` | ramo laterale non separato |
| Deep fibular (peroneal), medial branch | `dorsal digital branches of deep fibular nerve` | presenti solo i rami digitali dorsali terminali |
| Dorsal penile nerve (branch of pudendal) | `pudendal nerve` | nervo dorsale del pene non separato dal pudendo |
| Ganglion impar | `ganglia of sympathetic trunk` | ganglio impari non separato |
| L01 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| L01 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| L01 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| L02 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| L02 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| L02 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| L03 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| L03 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| L03 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| L04 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| L04 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| L04 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| L05 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| L05 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico, non per livello |
| L05 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| Lingual | `lingual nerve` | voce ambigua; presenti nervo e vena linguale, arteria linguale assente |
| Medial calcaneal | `calcaneal branches of posterior tibial artery` | nervo assente; presenti solo rami calcaneari arteriosi |
| Median, recurrent branch | `muscular branches of median nerve` | ramo ricorrente non separato |
| Middle cervical sympathetic ganglion | `ganglia of sympathetic trunk` | gangli in blocco |
| Posterior division | `posterior division of mandibular nerve` | etichetta generica; varie divisioni posteriori presenti |
| S01 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| S01 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico |
| S01 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| S02 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| S02 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico |
| S02 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| S03 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| S03 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico |
| S03 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| S04 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| S04 Dorsal root ganglion | `spinal ganglion` | ganglio spinale generico |
| S04 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| S05 Dorsal root | `posterior root of spinal nerve` | radice posteriore generica, non per livello |
| S05 Ventral root | `anterior root of spinal nerve` | radice anteriore generica, non per livello |
| Sacral ganglion | `ganglia of sympathetic trunk` | gangli del tronco simpatico in generale |
| Sciatic, adductor magnus branch | `sciatic nerve` | solo tronco, senza rami muscolari |
| Sciatic, biceps femoris long head branch | `sciatic nerve` | solo tronco, senza rami muscolari |
| Sciatic, biceps femoris short head branch | `sciatic nerve` | solo tronco, senza rami muscolari |
| Sciatic, semimembranosus branch | `sciatic nerve` | solo tronco, senza rami muscolari |
| Sciatic, semitendinosus branches | `sciatic nerve` | solo tronco, senza rami muscolari |
| Spinal nerves | `posterior root of spinal nerve` | solo radici e ganglio spinale generici |
| Superior cervical sympathetic ganglion | `ganglia of sympathetic trunk` | gangli in blocco |
| Sympathetic ganglion, lumbar region | `ganglia of sympathetic trunk` | gangli in blocco |
| Sympathetic ganglion, thoracic region | `ganglia of sympathetic trunk` | gangli in blocco |
| Sympathetic trunk, cervical region | `sympathetic trunk` | tronco unico |
| Sympathetic trunk, lumbar region | `sympathetic trunk` | tronco unico |
| Sympathetic trunk, sacral region | `sympathetic trunk` | tronco unico |
| Sympathetic trunk, thoracic region | `sympathetic trunk` | tronco unico |
| T01 Contribution | `roots of brachial plexus` | radici del plesso brachiale in blocco |
| T01 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T01 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T01 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T01 Ventral root | `anterior root of spinal nerve` | radice generica |
| T02 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T02 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T02 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T02 Ventral root | `anterior root of spinal nerve` | radice generica |
| T03 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T03 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T03 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T03 Ventral root | `anterior root of spinal nerve` | radice generica |
| T04 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T04 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T04 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T04 Ventral root | `anterior root of spinal nerve` | radice generica |
| T05 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T05 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T05 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T05 Ventral root | `anterior root of spinal nerve` | radice generica |
| T06 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T06 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T06 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T06 Ventral root | `anterior root of spinal nerve` | radice generica |
| T07 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T07 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T07 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T07 Ventral root | `anterior root of spinal nerve` | radice generica |
| T08 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T08 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T08 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T08 Ventral root | `anterior root of spinal nerve` | radice generica |
| T09 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T09 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T09 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T09 Ventral root | `anterior root of spinal nerve` | radice generica |
| T10 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T10 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T10 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T10 Ventral root | `anterior root of spinal nerve` | radice generica |
| T11 Dorsal root | `posterior root of spinal nerve` | radice generica |
| T11 Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T11 Spinal nerve (ventral ramus) | `intercostal nerves` | nervi intercostali in blocco |
| T11 Ventral root | `anterior root of spinal nerve` | radice generica |
| T12 (subcostal) Dorsal root | `posterior root of spinal nerve` | radice generica |
| T12 (subcostal) Dorsal root ganglion | `spinal ganglion` | ganglio generico |
| T12 (subcostal) Ventral root | `anterior root of spinal nerve` | radice generica |

### Encefalo e midollo (41 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Anterior nucleus (anterior hypothalamic area) | `hypothalamus` | ipotalamo intero, senza nuclei |
| Anterior thalamic nucleus | `thalamus` | talamo intero, senza nuclei |
| Anterolateral system | `anterior spinothalamic tract` | coperto solo dai tratti spinotalamici anteriore e laterale |
| Cerebellar peduncle | `superior cerebellar peduncle` | solo peduncolo superiore; mancano medio e inferiore |
| Cerebellum, anterior lobe | `anterior quadrangular lobule` | lobuli singoli, non il lobo anteriore intero |
| Cerebellum, posterior lobe | `posterior quadrangular lobule` | lobuli singoli, non il lobo posteriore intero |
| Cerebrum | `precentral gyrus` | giri/solchi/lobuli, non il cervello intero come oggetto unico |
| Cingulate gyrus (limbic lobe) | `cingulate gyrus (posteroventral part*)` | giro cingolato suddiviso in parti, non intero |
| Cingulate sulcus | `cingulate sulcus (marginal part*)` | solo parte marginale e oggetti combinati giro+solco |
| Dorsal hypothalamic area | `hypothalamus` | solo ipotalamo intero |
| Dorsomedial nucleus | `hypothalamus` | solo ipotalamo intero |
| Dura mater | `spinal dura` | solo dura spinale, falce cerebrale, tentorio |
| Dura mater, cervical region | `spinal dura` | dura spinale unica |
| Dura mater, head region | `falx cerebri` | dura cranica assente; solo falce e tentorio |
| Dura mater, lumbar region | `spinal dura` | dura spinale unica |
| Dura mater, sacral region | `spinal dura` | dura spinale unica |
| Dura mater, thoracic region | `spinal dura` | dura spinale unica |
| Fourth ventricle, central part | `fourth ventricle` | solo quarto ventricolo intero |
| Fourth ventricle, lateral recess | `fourth ventricle` | solo quarto ventricolo intero |
| Globus pallidus, lateral | `globus pallidus` | non diviso in segmenti |
| Globus pallidus, medial | `globus pallidus` | non diviso in segmenti |
| Gray matter | `anterior horn of spinal cord` | presenti corna anteriori/posteriori del midollo; nessuna mesh unica |
| Intermediate column | `intermediomedial nucleus` | presenti i nuclei intermediomediale e intermediolaterale |
| Lateral column | `intermediolateral nucleus` | presente il nucleo intermediolaterale |
| Lateral nucleus (lateral hypothalamic area) | `hypothalamus` | ipotalamo intero |
| Lateral preoptic nucleus | `hypothalamus` | ipotalamo intero |
| Lateral thalamic nuclei | `thalamus` | talamo intero |
| Lateral ventricle, central part | `lateral ventricle` | ventricolo intero |
| Lateral ventricle, frontal (anterior) horn | `lateral ventricle` | ventricolo intero |
| Lateral ventricle, occipital (posterior) horn | `lateral ventricle` | ventricolo intero |
| Lateral ventricle, temporal (inferior) horn | `lateral ventricle` | ventricolo intero |
| Medial preoptic nucleus | `hypothalamus` | ipotalamo intero |
| Medial thalamic nuclei | `thalamus` | talamo intero |
| Posterior column | `posterior horn of spinal cord` | ambiguo: corno posteriore presente; colonna bianca = fascicoli gracile/cuneato, senza oggetto complessivo |
| Posterior nucleus (posterior hypothalamic area) | `hypothalamus` | solo ipotalamo intero |
| Precentral sulcus | `precentral sulcus (inferior part)*` | presenti parti inferiore e superiore separate |
| Pulvinar | `thalamus` | talamo intero |
| Spinal cord | `anterior horn of spinal cord` | solo corna, tratti e dura spinale; manca il midollo intero |
| Ventromedial nucleus | `hypothalamus` | solo ipotalamo intero |
| Vermis, left side | `folium of vermis` | presenti solo i lobuli del verme, non il verme intero |
| Vermis, right side | `folium of vermis` | presenti solo i lobuli del verme, non il verme intero |

### Organi di senso (25 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Auricle (external ear or pinna), antihelical fold | `antihelix` | presenti antihelix e crura of antihelix |
| Auricle (external ear or pinna), crus of helix | `helix` | crus dell'elice non separato |
| Cartilage of auditory tube | `auditory tube` | tuba presente, cartilagine no |
| Cartilage of Eustachian tube | `auditory tube` | tuba presente, cartilagine no |
| Central retinal | `central retinal artery` | solo l'arteria, manca la vena |
| Eye | `anterior segment of eyeball` | bulbo solo come parti (segmenti, cornea, sclera, retina, cristallino, corpo vitreo) |
| Fovea centralis (macula) | `retina` | solo retina intera |
| Incus (anvil), body | `incus` | solo incudine intera |
| Incus (anvil), facet for malleus | `incus` | solo incudine intera |
| Incus (anvil), lenticular process | `incus` | solo incudine intera |
| Incus (anvil), long crus | `incus` | solo incudine intera |
| Incus (anvil), short crus | `incus` | solo incudine intera |
| Inferior lacrimal canaliculus | `lacrimal canaliculus` | canalicolo non distinto sup/inf |
| Lacrimal gland, orbital part | `lacrimal gland` | ghiandola intera |
| Lacrimal gland, palpebral part | `lacrimal gland` | ghiandola intera |
| Malleus (hammer), anterior process | `malleus` | martello intero |
| Malleus (hammer), facet for incus | `malleus` | martello intero |
| Malleus (hammer), head | `malleus` | martello intero |
| Malleus (hammer), lateral process | `malleus` | martello intero |
| Malleus (hammer), manubrium | `malleus` | martello intero |
| Malleus (hammer), neck | `malleus` | martello intero |
| Pupil | `iris` | definita dalla mesh dell'iride |
| Pupillary dilator | `iris` | solo iride intera |
| Pupillary sphincter | `iris` | solo iride intera |
| Superior lacrimal canaliculus | `lacrimal canaliculus` | canalicolo generico |

### Cuore (7 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Aorta (base of) | `ascending aorta` | radice aortica coperta solo dall'aorta ascendente intera |
| Branch of coronary artery | `left coronary artery` | etichetta generica; presenti coronarie dx/sx, circonflessa, ramo inferolaterale dx |
| Branch of coronary vein | `great cardiac vein` | etichetta generica; presenti vena cardiaca magna/media e seno coronarico |
| Coronary trunk | `left coronary artery` | parte iniziale della coronaria sinistra, non separata |
| Heart, diaphragmatic surface | `left ventricle` | solo camere cardiache |
| Heart, sternocostal surface | `right ventricle` | solo camere cardiache |
| Myocardium | `left ventricle` | miocardio non separato; presenti le camere come pareti |

### Respiratorio (17 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Aryepiglottic fold | `quadrangular membrane` | presente la membrana quadrangolare (margine libero = plica); la plica mucosa no |
| Larynx | `thyroid cartilage` | organo non unico: cartilagini, muscoli e legamenti laringei separati |
| Lingular bronchus | `superior lingular segmental bronchus of left lung (biv)` | presenti solo i bronchi segmentali lingulari BIV e BV |
| Lung | `superior lobe of right lung` | presenti i 5 lobi, non il polmone come oggetto unico |
| Nasal cavity | `mucosa of nasal cavity` | presente la mucosa della cavita nasale |
| Parietal pleura, cervical | `pleura` | solo pleura intera |
| Parietal pleura, costovertebral | `pleura` | solo pleura intera |
| Parietal pleura, diaphragmatic | `pleura` | solo pleura intera |
| Parietal pleura, mediastinal | `pleura` | solo pleura intera |
| Secondary (lobar) bronchi | `middle lobar bronchus` | presenti i 5 bronchi lobari singoli |
| Superior division bronchus | `left superior lobar bronchus` | solo bronco lobare superiore |
| Superior lobe, anterior segment (III) | `anterior segmental bronchus of left lung (biii)` | solo bronco/arteria segmentari e lobo intero |
| Superior lobe, apical segment (I) | `apical segmental bronchus of right lung (bi)` | solo bronco/arteria segmentari e lobo intero |
| Superior lobe, inferior lingular segment (V) | `inferior lingular segmental bronchus of left lung (bv)` | solo bronco/arteria/vena |
| Superior lobe, posterior segment (II) | `posterior segmental bronchus of right lung (bii)` | solo bronco/arteria segmentari |
| Superior lobe, superior lingular segment (IV) | `superior lingular segmental bronchus of left lung (biv)` | solo bronco/arteria/vena |
| Visceral pleura | `pleura` | solo pleura generica |

### Digerente (35 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| (IV) Liver, medial segment (superior subsegment) | `left medial segment of liver (iv)` | solo segmento IV intero, nessuna suddivisione IVa/IVb |
| (IVa) Liver, medial segment, superior subsegment | `left medial segment of liver (iv)` | solo segmento IV intero, senza IVa/IVb |
| (IVb) Liver, medial segment (inferior subsegment including quadrate lobe) | `left medial segment of liver (iv)` | solo segmento IV intero; nessun lobo quadrato separato |
| (IVb) Liver, medial segment, inferior subsegment (includes quadrate lobe) | `left medial segment of liver (iv)` | solo segmento IV intero, senza IVa/IVb |
| Ascending colon, taenia (tenia) coli | `free taenia` | tenie generiche (free, mesocolic, omental), non per segmento |
| Branches of bile duct | `bile duct` | dotto biliare presente, diramazioni intraepatiche no |
| Cecum (caecum), taenia (tenia) coli | `free taenia` | solo tenie generiche; cieco assente |
| Descending colon, taenia (tenia) coli | `free taenia` | solo tenie generiche |
| Duodenum, sectioned (back) | `duodenum` | solo duodeno intero |
| Duodenum, sectioned (front) | `duodenum` | solo duodeno intero |
| Gingiva, lower left portion | `gingiva` | gengiva unica |
| Gingiva, lower right portion | `gingiva` | gengiva unica |
| Gingiva, upper left portion | `gingiva` | gengiva unica |
| Gingiva, upper right portion | `gingiva` | gengiva unica |
| Greater omentum, gastrocolic ligament (visceral peritoneum) | `greater omentum` | solo grande omento intero |
| Greater omentum, gastrophrenic ligament (visceral peritoneum) | `greater omentum` | solo grande omento intero |
| Greater omentum, gastrosplenic ligament (visceral peritoneum) | `greater omentum` | solo grande omento intero |
| Greater omentum, lower portion (visceral peritoneum) | `greater omentum` | solo grande omento intero |
| Hepatic duct | `bile duct` | presente solo il dotto biliare |
| Lesser omentum, hepatoduodenal ligament (visceral peritoneum) | `lesser omentum` | solo piccolo omento intero |
| Lesser omentum, hepatogastric ligament (visceral peritoneum) | `lesser omentum` | solo piccolo omento intero |
| Mucosa | `mucosa of stomach` | solo mucosa di stomaco e cavita nasale |
| Pancreas, body | `pancreas` | solo organo intero |
| Pancreas, head | `pancreas` | solo organo intero |
| Pancreas, tail | `pancreas` | solo organo intero |
| Sigmoid colon, taenia (tenia) coli | `free taenia` | solo tenie generiche |
| Stomach, cardiac cap | `stomach` | solo stomaco intero (e mucosa) |
| Stomach, fundic and pyloric cap-layered | `stomach` | solo stomaco intero (e mucosa) |
| Stomach, serosa and mucosa | `mucosa of stomach` | presente la mucosa, non la sierosa |
| Tongue, apex | `tongue` | solo lingua intera |
| Tongue, body | `tongue` | solo lingua intera |
| Tongue, root | `tongue` | solo lingua intera |
| Transverse colon, taenia (tenia) coli | `free taenia` | solo tenie generiche |
| Transverse mesocolon (visceral peritoneum) | `mesocolon` | solo mesocolon generico |
| Visceral peritoneum, abdominal | `greater omentum` | solo pieghe peritoneali (omenti, mesocolon) |

### Urinario (8 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Bladder, body | `urinary bladder` | solo vescica intera |
| Bladder, inner surface | `urinary bladder` | solo vescica intera |
| Bladder, neck | `urinary bladder` | solo vescica intera |
| Bladder, neck#Female~300028-03 | `urinary bladder` | duplicato femminile; solo vescica intera |
| Bladder, trigone | `urinary bladder` | solo vescica intera |
| Urethra, membranous | `urethra` | tratto non separato |
| Urethra, prostatic portion | `urethra` | tratto non separato |
| Urethra, spongy portion (penile) | `urethra` | tratto non separato |

### Riproduttivo (8 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Prostate anterior lobe | `prostate` | prostata intera |
| Prostate anterior lobe#Male~300087-03 | `prostate` | prostata intera |
| Prostate lateral lobe | `prostate` | prostata intera |
| Prostate lateral lobe#Male~300089-03 | `prostate` | prostata intera |
| Prostate median lobe | `prostate` | prostata intera |
| Prostate median lobe#Male~300090-03 | `prostate` | prostata intera |
| Prostate posterior lobe | `prostate` | prostata intera |
| Prostate posterior lobe#Male~300088-03 | `prostate` | prostata intera |

### Endocrino (4 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Infundibulum | `neurohypophysis` | peduncolo ipofisario non separato |
| Pars distalis | `adenohypophysis` | solo adenoipofisi intera |
| Pars intermedialis | `adenohypophysis` | solo adenoipofisi intera |
| Pars tuberalis | `adenohypophysis` | solo adenoipofisi intera |

### Cute e annessi (14 parziali)

| Nome di riferimento | Chiave open | Cosa manca |
|---|---|---|
| Female (skin) hair | `hairs of head` | capelli generici |
| Female (skin) hair skull cap | `hairs of head` | capelli generici |
| Male (skin) abdomen | `umbilical region` | cute come regioni superficiali (ombelicale, epigastrica, ipocondri, fianchi) |
| Male (skin) back | `vertebral region` | cute come regioni (vertebrale, scapolare, lombare, sacrale) |
| Male (skin) foot | `dorsum of foot` | cute come regioni (dorso, pianta, margini, dita) |
| Male (skin) hand | `dorsum of hand` | cute come regioni (dorso, palmo, dita) |
| Male (skin) head | `frontal region` | cute come regioni (frontale, parietale, occipitale, orbitaria, orale) |
| Male (skin) leg, lower | `anterior region of leg` | cute come regioni anteriore/posteriore della gamba |
| Male (skin) leg, upper | `anterior region of thigh` | cute come regioni anteriore/posteriore della coscia |
| Male (skin) neck | `lateral region of neck` | cute come regioni del collo |
| Male (skin) pelvis | `gluteal region` | cute come regioni (glutea, inguinale, sacrale) |
| Male (skin) perineum | `urogenital region` | cute come regione urogenitale e anale |
| Male (skin) shoulder and arm | `deltoid region` | cute come regioni (deltoidea, anteriore/posteriore del braccio) |
| Male (skin) thorax | `pectoral region` | cute come regioni (pettorale, presternale, mammaria, laterale) |

### Riclassificate come presenti dopo la verifica

| Nome di riferimento | Chiave open | Nota |
|---|---|---|
| Fibular bursa | `inferior subtendinous bursa of biceps femoris` | CORRETTO (era "mancante", corrispondenza probabile): la borsa tra tendine del bicipite femorale e legamento collaterale fibulare e' in TA la borsa sottotendinea inferiore del bicipite femorale |
| Ischiogluteal bursa | `sciatic bursa of gluteus maximus` | CORRETTO (era "mancante"): la borsa ischiatica del grande gluteo e' la borsa ischioglutea |
| Radiate carpal ligament, capitohamate | `palmar capitohamate ligament` | CORRETTO (era "parziale"): presente come legamento specifico |
| Radiate carpal ligament, lunotriquetral | `palmar lunotriquetral ligament` | CORRETTO (era "parziale"): presente come legamento specifico (anche lunotriquetral interosseous ligament) |
| Radiate carpal ligament, scapholunate | `scapholunate interosseous ligament` | CORRETTO (era "parziale"): presente come legamento specifico |
| Radiate carpal ligament, trapeziotrapezoid | `trapeziotrapezoidal interosseous ligament` | CORRETTO (era "parziale"): presente come legamento specifico (anche scaphotrapeziotrapezoidal ligament) |

## 5. Raccomandazioni per un atlante di muscoli e cinesiologia

Il quadro di partenza e' buono: ossa (132 presenti su 149), muscoli (242 su 301) e legamenti (156 su 330) sono ben coperti. Gran parte dei "parziali" di queste categorie dipende dal fatto che Z-Anatomy modella come **oggetto unico** cio' che il riferimento divide per dito o per regione (capsule, collaterali e placche delle dita, interossei, lombricali, legamenti longitudinali, legamenti gialli). Il gap vero si concentra in pochi punti. Visto che il packer non perde nulla, ogni aggiunta richiede **nuova geometria da fonti aperte** oppure una **suddivisione delle mesh esistenti**.

> **Aggiornamento 09/12/2026.** Dopo la revisione i **nervi cranici sono stati tolti** dal pack (licenza della fonte non verificabile, vedi sezione 6). Aggiunti al pack: interossei dorsali e palmari del piede, interossei dorsali e lombricali della mano uno per uno, parti del lungo del collo (verticale, obliqua superiore, obliqua inferiore), sesamoidi mediale e laterale dell'alluce, capsule metacarpo-falangee e metatarso-falangee per dito (suddivisione delle mesh Z-Anatomy), reni (BodyParts3D), voci di gruppo "Cuore" ed "Encefalo" (con "Cervello", "Cervelletto", "Tronco encefalico"). Gli interossei palmari della mano e i lombricali del piede restano interi: in Z-Anatomy sono un unico pezzo.

### Priorita' 1: rachide cervicale alto e articolazioni (alto valore cinesiologico, oggi assenti)
- Complesso cranio-cervicale: legamenti alari, legamento apicale del dente, legamento crociato dell'atlante (trasverso + fascicoli longitudinali), membrana tectoria, membrane atlanto-occipitali anteriore/posteriore, legamenti atlanto-assiali, capsule atlanto-occipitali e atlanto-assiali.
- Capsule delle articolazioni zigapofisarie (faccette) a tutti i livelli.
- Cartilagini articolari (testa del femore, acetabolo, estremita' distali): oggi non esiste nessuna cartilagine articolare.
- Legamenti del ginocchio: anterolaterale (ALL), patellofemorali mediale e laterale (il mediale oggi e' coperto solo dal retinacolo).
- Parte tibiotalare anteriore del legamento deltoideo; legamenti radiolunati (lungo/corto) del radiocarpo palmare.
- Legamenti sternocostali raggiati.

### Priorita' 2: muscoli e tessuti connettivi funzionali
- Aponeurosi bicipitale (lacerto fibroso), espansioni dorsali degli estensori (cuffie) delle dita, placche volari MCF e legamenti falango-glenoidei, pulegge anulari A1-A5 delle guaine flessorie (oggi c'e' solo la parte cruciforme).
- Suddivisione per singolo muscolo di interossei dorsali/palmari e lombricali della mano (oggi un oggetto per gruppo): utile per azioni muscolari dito per dito.
- Fasce compartimentali (antibrachiale, brachiale, crurale, fascia lata) per loggia; strato profondo della fascia temporale.
- Parti di muscoli oggi interi: longus colli (verticale, obliqui), costrittore inferiore della faringe (tiro/cricofaringeo), puborettale, rotatori brevi/lunghi, intertrasversari cervicali e lombari mediali, semispinale della testa (fascicoli).
- Sfintere anale interno, muscolo sternale (variante), centro tendineo del perineo.

### Priorita' 3: borse, ossa e dettagli ossei
- Borse: olecranica, sottoscapolare, sottocoracoidea, fibulo-poplitea, recesso sottopopliteo, metatarsali.
- Ossa: suddivisione dell'osso dell'anca in ileo/ischio/pube, sesamoidi dell'alluce mediale/laterale, parti della staffa; periostio e cartilagini di accrescimento (didattica).
- Forami e canali del cranio (forame magno, ovale, rotondo, spinoso, giugulare, canale carotico, ipoglosso, meato acustico interno, forami zigomatici, mentale, mandibolare): sono vuoti nella mesh ossea; per un atlante conviene rappresentarli come **punti/etichette di riferimento** sulle ossa esistenti, non come mesh.

### Priorita' 4: nervi motori utili alla cinesiologia
- Nervo frenico, tronco lombosacrale, fascicoli laterale e mediale del plesso brachiale (esistono solo come collezioni di rami), radici del nervo mediano, ramo ricorrente del mediano, rami muscolari dello sciatico (bicipite, semitendinoso, semimembranoso, grande adduttore), nervo dell'elevatore dell'ano, nervo masseterino, rami dorsali dei nervi spinali.
- I nervi spinali per livello (C1-S5: radici, gangli, rami ventrali e dorsali) sono la voce piu' numerosa fra i mancanti/parziali (circa 250 voci), ma valgono come dettaglio neuroanatomico, non cinesiologico: priorita' bassa.

### Bassa priorita' o da non perseguire per questo atlante
- Microanatomia (198 voci: cellule, organelli, istologia di osso/rene/coclea/cute): fuori scopo per un atlante macroscopico.
- Apparato riproduttivo femminile e cute femminile (Z-Anatomy modella solo il corpo maschile): andrebbero aggiunti solo se l'atlante ha una variante femminile.
- Visceri (retto, cieco, ileo, utero, rene interno, pericardio, valvole cardiache, sistema di conduzione): non prioritari per muscoli/cinesiologia, salvo per contesto topografico (es. pericardio e diaframma).

### Fonti aperte possibili
- **BodyParts3D** (DBCLS; licenza attuale CC BY 4.0, verificata sulla pagina ufficiale aggiornata il 27/02/2025; il `License.txt` di Z-Anatomy, precedente, cita ancora CC BY-SA 2.1 JP e i crediti riportano entrambe le attribuzioni): e' la base di Z-Anatomy. Verifica del 09/12/2026 sulla release 4.0: **non** contiene cartilagini articolari (solo costali, laringee e nasali), capsule, borse, legamenti cranio-cervicali o nervi spinali/degli arti. Contiene il rene (usato nel pack: `tools/import_bp3d.py`), il puborettale e le parti del lungo del collo; il puborettale non e' stato importato perche' l'allineamento con le ossa e con il pubococcigeo di Z-Anatomy resta di 2-4 mm all'inserzione pubica.
- **Z-Anatomy** stesso (CC BY-SA 4.0): conviene controllare il file .blend originale e le versioni piu' recenti, perche' il manifest attuale potrebbe non includere oggetti nascosti o in collezioni escluse dall'export.
- **Open Anatomy Project / Anatomography** (Harvard SPL, atlanti di cervello, ginocchio, testa e collo in licenza aperta): segmentazioni con legamenti e cartilagini del ginocchio e strutture della testa.
- **NIH 3D (ex NIH 3D Print Exchange)**: modelli anatomici con licenze varie (molti CC BY / CC0); da controllare licenza per licenza.
- **Embodi3D, Sketchfab** con filtro CC BY / CC0: fonti puntuali per singole strutture (es. legamenti craniocervicali), sempre con verifica della licenza e dell'attribuzione.
- **Wikidata / FMA / TA2** (CC0 / aperti): per nomi, sinonimi italiani, identificatori e gerarchie (parte di, ramo di) delle nuove voci; non forniscono geometria.
- Per suddivisioni di mesh gia' esistenti (dita, regioni dei legamenti, logge fasciali, parti dei muscoli) non serve una nuova fonte: basta segmentare la geometria Z-Anatomy, mantenendo la licenza CC BY-SA.

## 6. Aggiornamento

*Aggiunto il 2026-12-09 dopo il rapporto. Le sezioni 1-5 restano quelle originali (salvo le correzioni gia' segnate); qui solo cio' che e' cambiato nel pack.*

### Strutture aggiunte (geometria da fonti aperte)
| Voce del rapporto | Ora nel pack | Fonte e metodo |
|---|---|---|
| Interossei dorsali della mano I-IV | 4 strutture per lato, sotto il gruppo "Interossei dorsali della mano" | Z-Anatomy (CC BY-SA 4.0), parti staccate della mesh ordinate lungo l'asse 1o-5o metacarpale |
| Lombricali della mano 1-4 | 4 strutture per lato | come sopra |
| Interossei dorsali del piede 1-4, interossei plantari 1-3 | 4 + 3 strutture per lato | come sopra, asse 1o-5o metatarsale |
| Lungo del collo: parte verticale, obliqua superiore, obliqua inferiore | 3 strutture per lato | Z-Anatomy, suddivisione della mesh |
| Sesamoidi mediale e laterale dell'alluce | 2 strutture per lato | Z-Anatomy, suddivisione della mesh |
| Capsule metacarpo-falangee e metatarso-falangee per dito | 5 + 5 strutture per lato | Z-Anatomy, suddivisione della mesh |
| Rene | sinistro e destro | BodyParts3D 4.0 FJ3145/FJ3147 (CC BY 4.0), stessa traslazione misurata su milza e surreni |
| Cuore, encefalo (cervello, cervelletto, tronco encefalico) | voci di gruppo senza mesh propria sopra le parti esistenti | nessuna geometria nuova |

### Contenuti curati aggiunti
- `kinesiology.json`: per 18 articolazioni su 20 l'elenco di capsula, legamenti, dischi e labbri che le stabilizzano (113 chiavi, tutte presenti nel pack); l'app li mostra nella pagina dell'articolazione e nella scheda della struttura ("Stabilizza l'articolazione").
- `descriptions.json`: 62 descrizioni originali in italiano (funzione, cosa limita o stabilizza) per le parti suddivise, le capsule per dito, i sesamoidi, i gruppi d'organo e i principali legamenti di ginocchio, anca, spalla, caviglia e gomito.
- Le schede muscolo di interossei, lombricali e lungo del collo valgono anche per ogni singola parte (risalendo al gruppo); i 32 muscoli "Senza modello 3D" non cambiano, perche' nessuno di loro e' fra le aggiunte.

### Correzioni e rimozioni dopo la revisione (09/12/2026)
| Cosa | Prima | Ora | Motivo |
|---|---|---|---|
| **Nervi cranici** (54 oggetti della collezione Z-Anatomy "Cranial nerves": nervi I-XII, divisioni e rami del trigemino, radici motoria e sensitiva del trigemino, corda del timpano, nervo cocleare e vestibolare) | presenti | **rimossi dal pack** | Z-Anatomy dichiara di aver usato e adattato "Cranial Nerves and Foramina" (Univ. of Dundee, CAHID) come CC BY 4.0, ma la pagina del modello su Sketchfab non indica alcuna licenza e il modello non e' scaricabile: licenza non verificabile alla fonte. Le voci del rapporto sui nervi cranici classificate "presente" o "parziale" nelle sezioni 3-4 vanno quindi lette come **mancanti**. Restano i nuclei dei nervi cranici nel tronco encefalico |
| Corteccia cerebrale (giri e solchi) | presente, provenienza non confermata | presente, **provenienza verificata** | coincide con l'emisfero sinistro di "Brain for Blender" (A. M. Winkler, CC BY-SA 3.0), semplificato e reso simmetrico da Z-Anatomy: scarto mediano 2,1 mm contro 5,3 mm del controllo (`tools/check_brainder.py`) |
| Tronco encefalico (voce di gruppo) | mancavano il midollo allungato destro con i suoi nuclei, la base del peduncolo e il nucleo del trocleare | completo e simmetrico (48 parti con mesh, 24 per lato, piu' 2 mediane) | correzione della gerarchia dell'export (`fix_hierarchy`); la base del peduncolo (crus cerebri) era sotto il cervelletto |
| Ossa sesamoidi del piede, interossei dorsali della mano (voci di gruppo) | senza descrizione dopo la suddivisione | descrizione inglese di Z-Anatomy/Wikipedia ripristinata | |
| Capsule metacarpo- e metatarso-falangee, interfalangee (voci di gruppo) | nome latino sbagliato ("glenohumerae", refusi) | nome latino corretto | |
| Sesamoidi dell'alluce | testo: il mediale "di solito il piu' grande" | testo precisa che nel modello il mediale e' il piu' piccolo | le due mesh sono chiuse e complete (170 e 387 mm3), non frammenti |
| Strati di "togli uno strato" | 70 strutture cambiate dopo le aggiunte (es. pronatore rotondo 0 -> 1) | come prima delle aggiunte, salvo i due cricoaritenoidei | test a raggi su mesh con rapporto di semplificazione fisso, parti suddivise contate come un solo muscolo |

### Ancora mancanti (nessuna fonte aperta allineata)
Nervi cranici (rimossi, vedi sopra), legamenti e membrane cranio-cervicali, capsule zigapofisarie, cartilagini articolari, legamento anterolaterale e patellofemorali del ginocchio, parte tibiotalare anteriore del deltoideo, legamenti radiolunati e sternocostali raggiati, aponeurosi bicipitale, espansioni degli estensori, placche volari MCF, pulegge A1-A5, interossei palmari della mano e lombricali del piede uno per uno (pezzo unico), fasce per loggia, puborettale (allineamento oltre 2 mm), rotatori brevi/lunghi, borse olecranica/sottoscapolare/sottocoracoidea, ileo/ischio/pube, forami del cranio come etichette (manca anche un meccanismo di etichette a punto nell'app), nervi motori della priorita' 4. Nessuna struttura e' stata ricostruita a mano.

### Aggiornamento del 09/12/2026: nervi cranici reintegrati

Per decisione del proprietario i 54 oggetti della collezione "Cranial nerves" di Z-Anatomy sono di nuovo nel pack, con attribuzione al modello dell'Università di Dundee secondo quanto dichiara Z-Anatomy (CC BY 4.0, non verificata alla fonte). La riga della tabella qui sopra che li dà per rimossi è superata.

### Aggiornamento del 29/12/2026: 18 modelli originali

`tools/model_original.py` costruisce da zero, sulle ossa di Z-Anatomy e secondo l'anatomia dei testi, 18 strutture che nessuna fonte aperta allineata offriva (31 mesh contando i due lati):

- **Cranio-cervicali**: legamento trasverso dell'atlante, legamenti alari, legamento apicale del dente, membrana tettoria, membrane atlanto-occipitali anteriore e posteriore.
- **Cartilagini articolari**: testa del femore, acetabolo, testa dell'omero, cavità glenoidea, femore distale, tibia prossimale, rotula, troclea dell'astragalo, tibia distale.
- **Ginocchio e caviglia**: legamento anterolaterale, legamento patellofemorale mediale, legamento tibioastragalico anteriore.

Sono modelli schematici, non scansioni; la scheda lo dichiara. La cartella `meshes/` non è stata usata, nemmeno come riferimento: `meshes/models` è estratta da un'app commerciale e `meshes/improved` ne conserva i vertici, aggiungendo suddivisioni.

Ancora mancanti fra le priorità 1 e 2: fascicoli longitudinali del crociato, legamenti atlanto-assiali, capsule atlanto-occipitali, atlanto-assiali e zigapofisarie, legamenti radiolunati e sternocostali raggiati, cartilagini delle altre articolazioni, pulegge ed espansione degli estensori del pollice. La frase «Nessuna struttura è stata ricostruita a mano» qui sopra è superata.

### Secondo gruppo del 29/12/2026: mano e gomito (30 modelli)

`tools/model_hand.py`, eseguito da `model_original.py`, aggiunge 30 strutture (60 mesh contando i due lati), con le stesse regole:

- **Pulegge anulari A1-A5** delle dita dal secondo al quinto: ogni anello segue il percorso più corto attorno alla sezione reale dei tendini flessori e si fissa ai due lati dell'osso.
- **Placche palmari metacarpofalangee** delle cinque dita (quelle interfalangee erano già in Z-Anatomy).
- **Espansioni degli estensori** delle dita dal secondo al quinto: cappuccio, due bande laterali e tendine terminale. La banda centrale è il tendine estensore di Z-Anatomy.
- **Aponeurosi bicipitale**: dal tendine del bicipite alla fascia dell'avambraccio.

Semplificazioni: A1, A3 e A5 sono fissate all'osso accanto alla placca, non alla placca stessa; le pulegge crociate restano quelle di Z-Anatomy.

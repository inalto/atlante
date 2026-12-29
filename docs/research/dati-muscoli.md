# Open structured data for muscles / kinesiology — verified 2026-12-08

All counts below come from live queries run today with `curl` against `https://query.wikidata.org/sparql` (UA `anatomy-atlas-research/0.1`). Nothing in `D:/Apps/atlante` was touched.

**Two findings change the plan:**
- **OpenStax A&P 2e is no longer CC BY.** It was relicensed to CC BY-NC-SA 4.0 on 2026-03-19, so it cannot be used as planned.
- **Wikidata is thin for muscle facts.** Only 37 of 329 named muscles have origin, insertion, nerve, action and artery all filled.

## Files
Root: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/`
- Queries: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/queries/` (`01_props.rq` … `11_export_core_muscles.rq`)
- Raw JSON: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/results/` (same basenames, `.json`)
- Bulk export of the core muscle set (3.4 MB, 2899 rows, 329 muscles, en/it labels on values): `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/results/11_export_core_muscles.json`
- Wikipedia samples: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/results/wikipedia/`
- UBERON dump: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/dl_uberon/uberon.obo`
- OpenStax pages: `C:/Users/alain/AppData/Local/Temp/claude/s/664354061950/scratchpad/kinesio-data/dl_openstax/`

Run a query with:
`curl -s -A 'anatomy-atlas-research/0.1' -H 'Accept: application/sparql-results+json' --data-urlencode "query@queries/X.rq" https://query.wikidata.org/sparql`

## Wikidata property ids (CC0, verified by label lookup)
| Meaning | Property |
|---|---|
| muscle origin | P3490 |
| muscle insertion | P3491 |
| innervated by | P3189 (inverse "innervates" P3190) |
| segmental innervation | P4882 |
| arterial supply | P2286 |
| venous drainage | P2289 |
| antagonist muscle | P2329 |
| muscle action | P3310 |
| FMA ID | P1402 |
| TA98 ID | P1323 |
| TA98 Latin term | P3982 |
| TA2 ID | P7173 |
| UBERON ID | P1554 |
| part of / has parts | P361 / P527 |
| subclass of (carries the regional group) | P279 |
| anatomical location | P927 |
| image / Commons category | P18 / P373 |

- Latin names come from P3982 or from the `la` label; there is no separate "Latin name" property.
- Muscle root class is Q7365 ("muscle"); Q1048687 is "skeletal muscle".
- Real muscle items are mostly `P31 = Q125984341` (chiral muscle organ type) plus a P279 regional class such as "muscle of anterior compartment of arm".
- Working selector: `{?m wdt:P279* wd:Q7365} UNION {?m wdt:P31/wdt:P279* wd:Q7365}`.

## Muscle counts
The full Q7365 tree holds many bare FMA-import stubs, so the usable set is the tree filtered to items with a TA98 or TA2 id.

| | All Q7365 tree | Core (has TA98 or TA2) |
|---|---|---|
| total | 1659 | **329** |
| origin | 162 | 151 |
| insertion | 155 | 144 |
| innervation | 244 | 204 |
| arterial supply | 62 | 60 |
| action | 133 | 130 |
| antagonist | 88 | 79 |
| FMA id | 1488 | 300 |
| UBERON id | 354 | 250 |
| TA98 id / TA2 id | 296 / 326 | n/a |
| TA98 Latin term | 325 | 323 |
| image | 232 | 224 |
| label en | 1586 | 329 |
| label it | 233 | 221 |
| label la | 264 | 250 |
| itwiki / enwiki sitelink | 224 / 287 | 215 / 252 |
| origin + insertion + nerve + action + artery all present | n/a | **37** |

- **Italian labels on the values are sparse.** Counted over all subjects using each property:

| Property | Distinct values | With Italian label |
|---|---|---|
| muscle action (P3310) | 77 | 28 |
| muscle origin (P3490) | 187 | 65 |
| muscle insertion (P3491) | 141 | 55 |
| innervated by (P3189) | 192 | 76 |
| arterial supply (P2286) | 228 | 137 |
| antagonist muscle (P2329) | 81 | 65 |

- **Action is a controlled vocabulary of 77 items** (e.g. Q28792851 "flexion of the knee joint" / "flessione del ginocchio"). It is small enough to translate by hand once.

## Sample rows (from `06_samples.json`)
- **Q201363 biceps brachii**
  - Names: it "muscolo bicipite brachiale"; la "musculus biceps brachii".
  - Ids: TA98 A04.6.02.013; TA2 2464; UBERON 0001507; **no FMA id**.
  - Origin: supraglenoid tubercle, coracoid process, glenoid labrum.
  - Insertion: radial tuberosity.
  - Nerve: musculocutaneous (C5–C7).
  - Artery: brachial, anterior humeral circumflex.
  - Action: elbow flexion, forearm supination, shoulder flexion.
  - Antagonist: triceps brachii.
  - Part of: muscle of anterior compartment of arm.
- **Q1633822 rectus femoris**
  - Names: it "muscolo retto femorale".
  - Ids: TA98 A04.7.02.018; TA2 2614; FMA 22430; UBERON 0001378.
  - Origin: anterior inferior iliac spine, supra-acetabular groove, intertrochanteric line (the last looks doubtful).
  - Insertion: base of patella, tibial tuberosity.
  - Nerve: rectus femoris branch of femoral nerve.
  - Artery: **missing**.
  - Action: hip flexion, knee extension.
  - Antagonist: hamstring muscles.
  - Part of: quadriceps femoris, anterior compartment of thigh.
- **Q130243 deltoid**
  - Names: it "muscolo deltoide".
  - Ids: TA98 A04.6.02.002; TA2 2452; FMA 32521; UBERON 0001476.
  - Origin: clavicle, acromion, scapula.
  - Insertion: deltoid tuberosity.
  - Nerve: axillary (C5–C6).
  - Artery: thoracoacromial, anterior and posterior humeral circumflex.
  - Action: only "abduction of the arm at the shoulder" (incomplete).
  - Antagonist: latissimus dorsi.

## Other structures (class tree, P279* or P31/P279*)
| Kind (class) | Total | FMA | TA98 | TA2 | UBERON | label it |
|---|---|---|---|---|---|---|
| bone (Q265868) | 13729 | 504 | 107 | 131 | 219 | 131 |
| joint (Q9644) | 779 | 743 | 120 | 143 | 135 | 35 |
| nerve (Q9620) | 6143 | 6034 | 300 | 342 | 143 | 106 |
| artery (Q9655) | 4452 | 4347 | 544 | 540 | 274 | 182 |

- The bone tree is polluted with non-human and specimen items; filter it by FMA or TA id.
- Italian labels are scarce everywhere, so Italian names need our own translation layer (Latin TA term to standard Italian term).

## Other sources
- **Wikipedia REST summary** (text CC BY-SA 4.0): works in both languages.
  - `https://it.wikipedia.org/api/rest_v1/page/summary/Muscolo_bicipite_brachiale` and `https://en.wikipedia.org/api/rest_v1/page/summary/Biceps` both returned 200.
  - The response carries `wikibase_item` (the join key to Wikidata), `description`, `extract`, `revision` and `content_urls`.
  - A batch alternative also works: `https://it.wikipedia.org/w/api.php?action=query&prop=extracts|pageprops|info&exintro=1&explaintext=1&exsentences=2&ppprop=wikibase_item&inprop=url&titles=A|B&format=json&formatversion=2`.
  - Coverage of the core set: 215 itwiki and 252 enwiki articles.
  - Reuse requires attribution (title, URL, revision, licence), and share-alike applies to those text fields.
- **OpenStax Anatomy & Physiology 2e: no longer CC BY.**
  - The CMS API (`https://openstax.org/apps/cms/api/v2/pages/?type=books.Book&slug=anatomy-and-physiology-2e&fields=title,license_name,license_version`) returns "Creative Commons Attribution-NonCommercial-ShareAlike License" 4.0.
  - The book pages link `creativecommons.org/licenses/by-nc-sa/4.0`.
  - In `github.com/openstax/osbooks-anatomy-physiology`, commit `fdfa6e21` (2026-03-19, "updating license to CC BY NC-SA") changed the LICENSE file.
  - The parent commit `b0058a743bdd2cc08196abaaa7d5469970c0d80c` still carries a LICENSE reading "Attribution 4.0 International".
  - Content checked out at that commit was published under CC BY 4.0, and CC licences are irrevocable for copies already released. This is a legal judgement for the owner to confirm; pin to that commit and keep proof.
  - The safest use is as a fact-checking reference only, not as copied text or tables.
  - Sections 9.5 (types of body movements, 1 table) and 11.5 (pectoral girdle and upper limb muscles, 2 tables) exist and returned 200.
- **UBERON**: release `v2026-11-05`, and the file header states CC BY 3.0 (`dcterms-license http://creativecommons.org/licenses/by/3.0/`).
  - `http://purl.obolibrary.org/obo/uberon.obo` is 22.5 MB; `uberon.json` (55 MB) and `uberon-base.obo` (13 MB) also resolve.
  - It has 26397 terms, 6604 FMA xrefs and 1072 terms with "muscle" in the name.
  - It is good for the is_a / part_of hierarchy and for FMA-to-UBERON mapping. It has no origin, insertion or action data, and it is multi-species (use `human_subset`).
- **FMA**: `http://purl.obolibrary.org/obo/fma.owl` redirects to `sig.biostr.washington.edu/.../fma.owl` (208 MB, version 5.1.0).
  - OBO Foundry lists its licence as "CUSTOM", and the licence page only shows a 2006 draft.
  - I could **not verify** the often-cited CC BY 3.0 status. Do not bundle the FMA dump; use only the FMA ids from Wikidata (CC0) and the hierarchy from UBERON.
  - BioPortal returned 403 to curl.

## Recommended pipeline (offline, build-time; ship a baked SQLite/JSON)
1. **Seed** from `11_export_core_muscles.rq`: 329 muscles keyed by QID, with TA98, TA2, FMA and UBERON ids. Names are en label, it label, and la from P3982 (expand "m." to "musculus") or the `la` label.
2. **Relations** from P3490, P3491, P3189, P4882, P2286, P3310 and P2329. Resolve the target QIDs into our own entity tables for bones and landmarks, nerves, arteries and actions.
3. **Group / region** from P279 and P361 (compartment classes), with the UBERON `part_of` chain as a fallback through P1554.
4. **Short description**: write our own one or two sentences. Optionally add the Wikipedia extract as a separately attributed, CC BY-SA-tagged field, storing revision id and URL.
5. **Provenance** column per fact: `wikidata:QID` (CC0), `uberon` (CC BY 3.0), `wikipedia` (CC BY-SA 4.0) or `original`.
6. **Validation pass**: flag muscles missing any of origin, insertion, action or nerve, and review suspicious statements such as the two noted in the samples.

## Gaps and legitimate fills
- **Coverage**:

| Field | Filled in core set (of 329) |
|---|---|
| arterial supply | 18% |
| antagonist | 24% |
| action | 40% |
| insertion | 44% |
| origin | 46% |
| innervation | 62% |

- **Fill method**: write original summaries of standard anatomical facts into a curated overlay file (e.g. `overrides.toml` keyed by TA2 id), cross-checked against several references. Facts are not copyrightable; do not copy wording or table layout from any textbook.
- **Give back**: optionally contribute the fixes to Wikidata.
- **Italian terminology**: about 108 muscle names, most landmark, nerve and artery labels, and 49 of the 77 action labels need our own translation table.
- **Kinesiology concepts** (movement types, planes, joint classes, agonist/synergist roles) are not structured in Wikidata beyond P3310 and P2329. Author them ourselves as a small original dataset.
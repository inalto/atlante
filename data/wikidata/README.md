# data/wikidata

Normalised, reproducible export of human muscle facts from Wikidata plus short
Italian Wikipedia intros. Regenerate with `python tools/fetch_wikidata.py`
(standard library only; generic User-Agent; Wikipedia requests at 1 req/s, 20 titles each).

Fetch date: 2026-12-08.

## Files
- `muscles.json` - array, one object per muscle:
  `qid, label_en, label_it, label_la, ta98, ta2, fma, uberon,
  origin[], insertion[], innervation[], artery[], action[], antagonist[], part_of[],
  itwiki_title, enwiki_title`. Relation entries are `{qid, en, it}`, deduplicated by QID
  (`en`/`it` may be null when Wikidata has no label in that language).
  Latin name = `la` label, else the TA98 Latin term (P3982) with "m." expanded to "musculus".
  `part_of` merges P361 and P279; it includes regional compartments but also some generic
  classes (e.g. "particular anatomical entity"), so filter before display.
  Muscle selection: Q7365 tree items having a TA98 (P1323) or TA2 (P7173) id.
  Properties: origin P3490, insertion P3491, innervation P3189, artery P2286,
  action P3310, antagonist P2329.
- `wikipedia_it.json` - `{ "<qid>": { title, url, revision, extract, license } }`,
  2-sentence intro (`exsentences=2`) of the Italian Wikipedia article.

## Sources and licences
- Wikidata: CC0 1.0 (https://www.wikidata.org). No attribution required.
- Wikipedia text (`wikipedia_it.json`): CC BY-SA 4.0. Attribution is required: show the
  article title, link to `url` and name the licence; each entry stores `title`, `url`,
  `revision` (lastrevid) and `license`. Share-alike applies to these text extracts.

## Coverage (329 muscles)
| field | muscles with value |
|---|---|
| label_en | 329 |
| label_it | 221 |
| label_la | 323 |
| ta98 | 296 |
| ta2 | 326 |
| fma | 300 |
| uberon | 250 |
| origin | 151 |
| insertion | 144 |
| innervation | 203 |
| artery | 60 |
| action | 130 |
| antagonist | 79 |
| part_of | 329 |
| itwiki_title | 215 |
| enwiki_title | 252 |
| origin+insertion+innervation+action+artery all present | 37 |

`wikipedia_it.json`: 215 extracts (every muscle with an itwiki sitelink).

Wikidata is sparse for muscle facts and Italian labels on related items are often
missing; gaps are to be filled by the original curated data in `data/curated/`.

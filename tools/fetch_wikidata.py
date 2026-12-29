#!/usr/bin/env python3
"""Fetch and normalise the CC0 Wikidata muscle export for Atlante.

Outputs (in data/wikidata/):
  muscles.json       one object per muscle (Wikidata, CC0)
  wikipedia_it.json  2-sentence intro extracts from it.wikipedia.org (CC BY-SA 4.0)

Usage:  python tools/fetch_wikidata.py [--raw results.json] [--skip-wikipedia]
  --raw  reuse a previously saved SPARQL JSON result instead of querying.
Only the Python standard library is used. Requests carry a generic User-Agent.
"""
import argparse, json, time, urllib.parse, urllib.request
from pathlib import Path

UA = "anatomy-atlas-research/0.1"
SPARQL = "https://query.wikidata.org/sparql"
WIKI_API = "https://it.wikipedia.org/w/api.php"
OUT = Path(__file__).resolve().parent.parent / "data" / "wikidata"

# Core muscle set: items in the muscle tree (Q7365) having a TA98 or TA2 id,
# one row per (muscle, property, value).
QUERY = """
SELECT ?m ?en ?it ?la ?ta98 ?ta2 ?fma ?uberon ?taLatin ?prop ?v ?vEn ?vIt ?itwiki ?enwiki WHERE {
  { SELECT DISTINCT ?m WHERE { { ?m wdt:P279* wd:Q7365 } UNION { ?m wdt:P31/wdt:P279* wd:Q7365 } { ?m wdt:P1323 [] } UNION { ?m wdt:P7173 [] } } }
  OPTIONAL { ?m rdfs:label ?en FILTER(LANG(?en)="en") } OPTIONAL { ?m rdfs:label ?it FILTER(LANG(?it)="it") } OPTIONAL { ?m rdfs:label ?la FILTER(LANG(?la)="la") }
  OPTIONAL { ?m wdt:P1323 ?ta98 } OPTIONAL { ?m wdt:P7173 ?ta2 } OPTIONAL { ?m wdt:P1402 ?fma } OPTIONAL { ?m wdt:P1554 ?uberon } OPTIONAL { ?m wdt:P3982 ?taLatin }
  OPTIONAL { ?itwiki schema:about ?m ; schema:isPartOf <https://it.wikipedia.org/> }
  OPTIONAL { ?enwiki schema:about ?m ; schema:isPartOf <https://en.wikipedia.org/> }
  OPTIONAL { VALUES ?p { wdt:P3490 wdt:P3491 wdt:P3189 wdt:P4882 wdt:P2286 wdt:P2289 wdt:P3310 wdt:P2329 wdt:P361 wdt:P279 wdt:P927 wdt:P18 }
    ?m ?p ?v . BIND(STRAFTER(STR(?p),"direct/") AS ?prop)
    OPTIONAL { ?v rdfs:label ?vEn FILTER(LANG(?vEn)="en") } OPTIONAL { ?v rdfs:label ?vIt FILTER(LANG(?vIt)="it") } }
}
"""

PROP_FIELD = {
    "P3490": "origin", "P3491": "insertion", "P3189": "innervation",
    "P2286": "artery", "P3310": "action", "P2329": "antagonist",
    "P361": "part_of", "P279": "part_of",
}


def http_get(url, data=None, headers=None):
    h = {"User-Agent": UA}
    h.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=h)
    for attempt in range(8):
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 502, 503, 504) or attempt == 7:
                raise
            wait = int(e.headers.get("Retry-After", 0) or 0) or 20 * (attempt + 1)
            print("HTTP", e.code, "retrying in", wait, "s")
            time.sleep(wait)


def fetch_sparql():
    body = urllib.parse.urlencode({"query": QUERY}).encode()
    raw = http_get(SPARQL, body, {"Accept": "application/sparql-results+json",
                                  "Content-Type": "application/x-www-form-urlencoded"})
    return json.loads(raw)


def qid_of(uri):
    return uri.rsplit("/", 1)[-1]


def title_of(url):
    return urllib.parse.unquote(url.rsplit("/wiki/", 1)[-1]).replace("_", " ")


def normalise(res):
    muscles = {}
    for b in res["results"]["bindings"]:
        g = lambda k: b[k]["value"] if k in b else None
        q = qid_of(b["m"]["value"])
        m = muscles.setdefault(q, {
            "qid": q, "label_en": None, "label_it": None, "label_la": None,
            "ta98": None, "ta2": None, "fma": None, "uberon": None,
            "origin": {}, "insertion": {}, "innervation": {}, "artery": {},
            "action": {}, "antagonist": {}, "part_of": {},
            "itwiki_title": None, "enwiki_title": None})
        for k, src in (("label_en", "en"), ("label_it", "it"), ("label_la", "la"),
                       ("ta98", "ta98"), ("ta2", "ta2"), ("fma", "fma"), ("uberon", "uberon")):
            if m[k] is None and g(src):
                m[k] = g(src)
        if m["label_la"] is None and g("taLatin"):
            t = g("taLatin")
            m["label_la"] = ("musculus " + t[3:]) if t.startswith("m. ") else t
        if m["itwiki_title"] is None and g("itwiki"):
            m["itwiki_title"] = title_of(g("itwiki"))
        if m["enwiki_title"] is None and g("enwiki"):
            m["enwiki_title"] = title_of(g("enwiki"))
        field = PROP_FIELD.get(g("prop"))
        if field and "v" in b and b["v"]["type"] == "uri":
            vq = qid_of(b["v"]["value"])
            if not vq.startswith("Q"):
                continue
            ent = m[field].setdefault(vq, {"qid": vq, "en": None, "it": None})
            ent["en"] = ent["en"] or g("vEn")
            ent["it"] = ent["it"] or g("vIt")
    out = []
    for q in sorted(muscles, key=lambda s: int(s[1:])):
        m = muscles[q]
        for f in ("origin", "insertion", "innervation", "artery", "action", "antagonist", "part_of"):
            m[f] = sorted(m[f].values(), key=lambda e: e["qid"] and int(e["qid"][1:]))
        out.append(m)
    return out


def fetch_wikipedia(muscles):
    by_title = {}
    for m in muscles:
        if m["itwiki_title"]:
            by_title[m["itwiki_title"]] = m["qid"]
    titles = sorted(by_title)
    result = {}
    for i in range(0, len(titles), 20):
        chunk = titles[i:i + 20]
        params = {"action": "query", "prop": "extracts|info", "exintro": "1",
                  "explaintext": "1", "exsentences": "2", "inprop": "url",
                  "titles": "|".join(chunk), "format": "json", "formatversion": "2",
                  "redirects": "1"}
        data = json.loads(http_get(WIKI_API + "?" + urllib.parse.urlencode(params)))
        q = data.get("query", {})
        # map any normalisation / redirect back to the requested title
        back = {t: t for t in chunk}
        for n in q.get("normalized", []):
            back[n["to"]] = back.get(n["from"], n["from"])
        for r in q.get("redirects", []):
            back[r["to"]] = back.get(r["from"], r["from"])
        for p in q.get("pages", []):
            if p.get("missing") or not p.get("extract"):
                continue
            orig = back.get(p["title"], p["title"])
            qid = by_title.get(orig)
            if not qid:
                continue
            result[qid] = {"title": p["title"], "url": p["fullurl"],
                           "revision": p.get("lastrevid"),
                           "extract": p["extract"].strip(), "license": "CC BY-SA 4.0"}
        time.sleep(1.0)
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw")
    ap.add_argument("--skip-wikipedia", action="store_true")
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    if a.raw:
        res = json.load(open(a.raw, encoding="utf-8"))
    else:
        res = fetch_sparql()
    muscles = normalise(res)
    (OUT / "muscles.json").write_text(
        json.dumps(muscles, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("muscles:", len(muscles))
    if not a.skip_wikipedia:
        wp = fetch_wikipedia(muscles)
        (OUT / "wikipedia_it.json").write_text(
            json.dumps(wp, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        print("wikipedia_it extracts:", len(wp))


if __name__ == "__main__":
    main()

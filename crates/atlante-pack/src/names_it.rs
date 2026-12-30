//! Italian display names for structures whose TA2 row has no Italian term.
//!
//! Order of preference (see [`italian_fallback`]):
//! 1. [`EXPLICIT`]: hand-checked translations of whole names (Italian
//!    anatomical terminology; neuroanatomy follows the Destrieux atlas labels
//!    Z-Anatomy uses).
//! 2. [`translate_rule`]: a small term dictionary for the regular English
//!    pattern "adjective… noun" (optionally followed by one parenthesised
//!    qualifier of the same shape), turned into "noun adjective…" with gender
//!    and number agreement. It only answers when **every** word is known.
//! 3. Otherwise `None`: the caller falls back to the Latin name (never an
//!    invented translation), and only when there is no Latin either, to English.
//!
//! [`fix_it`] cleans the Italian names that *do* come from TA2 (outer
//! parentheses marking non-official terms, abbreviations, typos).

use crate::text::capitalise;

/// Z-Anatomy markers in English names: `*` (Destrieux label variants),
/// trailing `'` / `.`, outer parentheses, double spaces.
pub fn clean_en(name: &str) -> String {
    let mut t: String = name.replace('*', "");
    t = t.split_whitespace().collect::<Vec<_>>().join(" ");
    let mut s = t.trim().trim_end_matches(['\'', '.']).trim().to_string();
    if s.starts_with('(') && s.ends_with(')') && s.len() >= 2 {
        s = s[1..s.len() - 1].trim().to_string();
    }
    s
}

/// Whole-name translations (keys: [`clean_en`] output, lower case).
pub const EXPLICIT: &[(&str, &str)] = &[
    // Cerebral cortex (Destrieux labels) and other CNS parts.
    ("cauda equina", "Cauda equina"),
    ("central canal", "Canale centrale del midollo spinale"),
    ("chorda tympani", "Corda del timpano"),
    (
        "cingulate gyrus (posteroventral part)",
        "Giro del cingolo (parte posteroventrale)",
    ),
    (
        "cingulate gyrus and sulcus (middle anterior part)",
        "Giro e solco del cingolo (parte media anteriore)",
    ),
    (
        "cingulate gyrus and sulcus (middle posterior part)",
        "Giro e solco del cingolo (parte media posteriore)",
    ),
    (
        "cingulate gyrus and sulcus (posterior dorsal part)",
        "Giro e solco del cingolo (parte posteriore dorsale)",
    ),
    (
        "cingulate sulcus (marginal part)",
        "Solco del cingolo (parte marginale)",
    ),
    ("culmen", "Culmine"),
    ("declive", "Declive"),
    (
        "inferior occipital gyrus and sulcus",
        "Giro e solco occipitale inferiore",
    ),
    (
        "insula (subcentral gyrus and ant. and post. sulci)",
        "Giro sottocentrale e solchi sottocentrali anteriore e posteriore",
    ),
    (
        "lat_fis-ant-horizont",
        "Ramo anteriore orizzontale del solco laterale",
    ),
    (
        "lat_fis-ant-vertical",
        "Ramo anteriore ascendente del solco laterale",
    ),
    ("lat_fis-post", "Ramo posteriore del solco laterale"),
    (
        "lateral occipital gyrus (middle occipital gyrus)",
        "Giro occipitale laterale (giro occipitale medio)",
    ),
    (
        "medial occipitotemporal gyrus (parahippocampal)",
        "Giro occipitotemporale mediale (paraippocampale)",
    ),
    (
        "orbital gyri (frontomarginal gyrus and sulcus)",
        "Giri orbitali (giro e solco frontomarginale)",
    ),
    (
        "orbital sulci (h-shaped orbital sulci)",
        "Solchi orbitali (solchi orbitali a H)",
    ),
    (
        "orbital sulci (lateral orbital sulcus)",
        "Solchi orbitali (solco orbitale laterale)",
    ),
    ("paracentral gyrus and sulcus", "Giro e solco paracentrale"),
    ("putamen", "Putamen"),
    ("straight gyrus (gyrus rectus)", "Giro retto"),
    (
        "sulcus interm_prim-jensen",
        "Solco intermedio primario (di Jensen)",
    ),
    (
        "transverse frontopolar gyrus and sulcus",
        "Giro e solco frontopolare trasverso",
    ),
    // Original Atlante models (tools/model_original.py) without a TA2 entry.
    (
        "articular cartilage of head of femur",
        "Cartilagine articolare della testa del femore",
    ),
    (
        "articular cartilage of acetabulum",
        "Cartilagine articolare dell'acetabolo",
    ),
    (
        "articular cartilage of head of humerus",
        "Cartilagine articolare della testa dell'omero",
    ),
    (
        "articular cartilage of glenoid cavity",
        "Cartilagine articolare della cavità glenoidea",
    ),
    (
        "articular cartilage of distal end of femur",
        "Cartilagine articolare dell'estremità distale del femore",
    ),
    (
        "articular cartilage of proximal end of tibia",
        "Cartilagine articolare dell'estremità prossimale della tibia",
    ),
    (
        "articular cartilage of patella",
        "Cartilagine articolare della rotula",
    ),
    (
        "articular cartilage of trochlea of talus",
        "Cartilagine articolare della troclea dell'astragalo",
    ),
    (
        "articular cartilage of distal end of tibia",
        "Cartilagine articolare dell'estremità distale della tibia",
    ),
    (
        "anterolateral ligament of knee",
        "Legamento anterolaterale del ginocchio",
    ),
    (
        "medial patellofemoral ligament",
        "Legamento patellofemorale mediale",
    ),
    // Arteries.
    ("artery of central sulcus", "Arteria del solco centrale"),
    (
        "artery of precentral sulcus",
        "Arteria del solco precentrale",
    ),
    ("branch to angular gyrus", "Ramo del giro angolare"),
    (
        "posterior lateral nasal branches of sphenopalatine artery",
        "Rami nasali posteriori laterali dell'arteria sfenopalatina",
    ),
    // Veins.
    // Canonical key of Z-Anatomy's "Inferior vein of left ventricle
    // (//Posterior '')" (see `keys::KEY_ALIAS`), a TA synonym.
    (
        "posterior vein of left ventricle",
        "Vena posteriore del ventricolo sinistro",
    ),
    (
        "inferior vein of left ventricle",
        "Vena inferiore del ventricolo sinistro",
    ),
    // Fibrous sheaths, bursae, tendon sheaths.
    (
        "cruciform part of fibrous sheath of digit of hand",
        "Parte crociata della guaina fibrosa delle dita della mano",
    ),
    (
        "fibrous sheath of digit of hand",
        "Guaina fibrosa delle dita della mano",
    ),
    (
        "subfacial prepatellar bursa",
        "Borsa prepatellare sottofasciale",
    ),
    (
        "trochanteric bursa of gluteus medius muscle",
        "Borsa trocanterica del muscolo medio gluteo",
    ),
    (
        "trochanteric bursa of gluteus medius",
        "Borsa trocanterica del muscolo medio gluteo",
    ),
    (
        "tendon sheath of extensor digiti minimi manus",
        "Guaina tendinea del muscolo estensore del mignolo",
    ),
    (
        "tendon sheath of extensors carpi radialis",
        "Guaina tendinea dei muscoli estensori radiali del carpo",
    ),
    // Same word in Italian.
    ("fascia lata", "Fascia lata"),
    ("linea alba", "Linea alba"),
    ("cornea", "Cornea"),
    ("retina", "Retina"),
    ("sclera", "Sclera"),
    ("trachea", "Trachea"),
    ("pleura", "Pleura"),
    ("pancreas", "Pancreas"),
    ("mesocolon", "Mesocolon"),
    ("tibia", "Tibia"),
    ("ulna", "Ulna"),
];

/// Corrections of Italian TA2 terms (abbreviations, typos), by the term as
/// it appears after outer parentheses are removed.
pub const FIX_IT: &[(&str, &str)] = &[
    ("Tube di Falloppio", "Tuba uterina"),
    (
        "Fascia del muscolom piriforme",
        "Fascia del muscolo piriforme",
    ),
    (
        "Opponente del quindo dito del piede",
        "Opponente del quinto dito del piede",
    ),
    // The TA2 term calls the aponeurosis a "sheath" (Aponeurosis extensoria).
    (
        "Guaina fibrosa dei muscoli estensori della mano",
        "Espansione degli estensori della mano",
    ),
    (
        "Parte anulare della guaina fibrosa",
        "Parte anulare della guaina fibrosa delle dita (pulegge anulari)",
    ),
    // Wrong gender/term in TA2; standard Italian names of the deltoid parts.
    (
        "Legamento tibioastragalica anteriore",
        "Legamento tibioastragalico anteriore",
    ),
    (
        "Legamento tibioastragalica posteriore",
        "Legamento tibioastragalico posteriore",
    ),
    // TA2's Italian column repeats the Latin; the Italian term is standard.
    ("Chorda tympani", "Corda del timpano"),
    (
        "Guaina dei tend. dei m. abd. lungo ed est. breve del pollice",
        "Guaina dei tendini dei muscoli abduttore lungo ed estensore breve del pollice",
    ),
    (
        "Capsule articolari delle art. interfalangee distali del piede",
        "Capsule articolari delle articolazioni interfalangee distali del piede",
    ),
    (
        "Capsule articolari delle art. interfalangee pross. del piede",
        "Capsule articolari delle articolazioni interfalangee prossimali del piede",
    ),
    (
        "Capsule articolari delle art. interfalangee prossimali",
        "Capsule articolari delle articolazioni interfalangee prossimali",
    ),
    (
        "Capsula articolare dell'art. interfalangea dell'alluce",
        "Capsula articolare dell'articolazione interfalangea dell'alluce",
    ),
    (
        "Capsula articolare dell'articolazione tibioperoneale sup.",
        "Capsula articolare dell'articolazione tibioperoneale superiore",
    ),
    (
        "Capo omero-ulnare del m. flessore superficiale delle dita",
        "Capo omero-ulnare del muscolo flessore superficiale delle dita",
    ),
    (
        "Ramo anteriore dell'art. pancreaticoduodenale inf.",
        "Ramo anteriore dell'arteria pancreaticoduodenale inferiore",
    ),
    (
        "Bronco segmentario basale ant. del polmone destro (BVIII)",
        "Bronco segmentario basale anteriore del polmone destro (BVIII)",
    ),
    (
        "Bronco segmentario apicoposteriore del polmone sin. (BI+BII)",
        "Bronco segmentario apicoposteriore del polmone sinistro (BI+BII)",
    ),
    (
        "Bronco segmentario lingulare inferiore del polmone sin. (BV)",
        "Bronco segmentario lingulare inferiore del polmone sinistro (BV)",
    ),
    (
        "Bronco segmentario lingulare superiore del polmone sin. (BIV)",
        "Bronco segmentario lingulare superiore del polmone sinistro (BIV)",
    ),
    (
        "Bronco segmentario basale anteromediale-polmone sinistro",
        "Bronco segmentario basale anteromediale del polmone sinistro",
    ),
    (
        "Bronco segmentario basale anteriore -polmone sinistro(BVIII)",
        "Bronco segmentario basale anteriore del polmone sinistro (BVIII)",
    ),
    // Typos ("linguare") and a missing preposition in TA2's lung arteries.
    (
        "Arteria linguare superiore del polmone sinistro",
        "Arteria lingulare superiore del polmone sinistro",
    ),
    (
        "Arteria linguare inferiore del polmone sinistro",
        "Arteria lingulare inferiore del polmone sinistro",
    ),
    (
        "Arteria segmento basale laterale del polmone destro",
        "Arteria del segmento basale laterale del polmone destro",
    ),
    (
        "Arteria segmento mediale del polmone destro",
        "Arteria del segmento mediale del polmone destro",
    ),
    // Mistranslations in TA2's Italian column (heart and great vessels).
    // "Vena pulmonalis dextra superior" is a vein, not a lung.
    (
        "Polmone superiore destro",
        "Vena polmonare superiore destra",
    ),
    // The right atrioventricular valve is the tricuspid ("canina" is a
    // mistranslation, "destra" is redundant).
    (
        "Lembo settale della valvola canina destra",
        "Lembo settale della valvola tricuspide",
    ),
    (
        "Lembo inferiore della valvola tricuspide destra",
        "Lembo inferiore della valvola tricuspide",
    ),
    (
        "Lembo posteriore della valvola mitrale sinistra",
        "Lembo posteriore della valvola mitrale",
    ),
    // Cusps of the aortic valve (not valves; feminine agreement).
    (
        "Valvola coronarica destro",
        "Cuspide coronarica destra della valvola aortica",
    ),
    (
        "Valvola coronarica sinistro",
        "Cuspide coronarica sinistra della valvola aortica",
    ),
    (
        "Valvola non coronarica",
        "Cuspide non coronarica della valvola aortica",
    ),
    (
        "Guaina del muscolo retto dell'adddome",
        "Guaina del muscolo retto dell'addome",
    ),
    (
        "Intertrasversali laterali lombari",
        "Intertrasversari laterali dei lombi",
    ),
    // Latin slips.
    ("Skeleton flbrosum cordis", "Skeleton fibrosum cordis"),
    ("Medullae rubrae ossium", "Medulla ossium rubra"),
    ("Medulla flava ossis", "Medulla ossium flava"),
    // Latin column of the capsule groups (fix_it also cleans Latin): the
    // MTP row says "glenohumerae", the others misspell or mis-decline.
    (
        "Capsulae articulareae articulationes glenohumerae",
        "Capsulae articulares articulationum metatarsophalangearum",
    ),
    (
        "Capsulae articulariae articulationes metacarpophalnageae",
        "Capsulae articulares articulationum metacarpophalangearum",
    ),
    (
        "Capsulae articulareae art. interphalangeae proximalis",
        "Capsulae articulares articulationum interphalangearum proximalium manus",
    ),
    (
        "Capsulae articulareae articulationes interphalangeae distalis",
        "Capsulae articulares articulationum interphalangearum distalium manus",
    ),
    (
        "Capsulae articulares distali art. interphalangelorum pedis",
        "Capsulae articulares articulationum interphalangearum distalium pedis",
    ),
    (
        "Capsulae articulares art. interphalangelorum prox. pedis",
        "Capsulae articulares articulationum interphalangearum proximalium pedis",
    ),
];

/// Latin names the TA2 table shortens or puts in the wrong order (key,
/// official term).
const LATIN: &[(&str, &str)] = &[
    ("adductor hallucis", "Musculus adductor hallucis"),
    ("adductor minimus", "Musculus adductor minimus"),
    ("adductor pollicis", "Musculus adductor pollicis"),
    ("compressor urethrae", "Musculus compressor urethrae"),
    ("cremaster", "Musculus cremaster"),
    ("erector spinae", "Musculus erector spinae"),
    ("extensor carpi ulnaris", "Musculus extensor carpi ulnaris"),
    ("external anal sphincter", "Musculus sphincter ani externus"),
    (
        "female external urethral sphincter",
        "Musculus sphincter urethrae externus femininus",
    ),
    ("flexor carpi ulnaris", "Musculus flexor carpi ulnaris"),
    (
        "flexor digitorum superficialis",
        "Musculus flexor digitorum superficialis",
    ),
    ("flexor hallucis brevis", "Musculus flexor hallucis brevis"),
    ("flexor pollicis brevis", "Musculus flexor pollicis brevis"),
    ("iliopsoas", "Musculus iliopsoas"),
    ("internal anal sphincter", "Musculus sphincter ani internus"),
    ("levatores costarum", "Musculi levatores costarum"),
    (
        "male external urethral sphincter",
        "Musculus sphincter urethrae externus masculinus",
    ),
    ("masseter", "Musculus masseter"),
    ("pronator teres", "Musculus pronator teres"),
    (
        "sphincter urethrovaginalis",
        "Musculus sphincter urethrovaginalis",
    ),
];

/// See [`LATIN`].
pub fn latin_of(key: &str) -> Option<&'static str> {
    LATIN.iter().find(|(k, _)| *k == key).map(|(_, l)| *l)
}

/// Cleans an Italian (or Latin) TA2 term for display: outer parentheses
/// (TA2's mark for non-official terms) removed, whitespace collapsed,
/// [`FIX_IT`] applied, first letter capitalised.
pub fn fix_it(it: &str) -> String {
    let mut t = it.split_whitespace().collect::<Vec<_>>().join(" ");
    if t.starts_with('(') && t.ends_with(')') && t.len() >= 2 && balanced_inner(&t) {
        t = t[1..t.len() - 1].trim().to_string();
    }
    let t = capitalise(&t);
    let t = FIX_IT
        .iter()
        .find(|(from, _)| *from == t)
        .map_or(t, |(_, to)| (*to).to_string());
    // TA2 glitches seen in several rows: "sinistro(BIX)" (no space before
    // a parenthesis), "(Segmento M2)" (capital inside a qualifier).
    let mut out = String::with_capacity(t.len() + 4);
    for c in t.chars() {
        if c == '(' && out.chars().last().is_some_and(char::is_alphanumeric) {
            out.push(' ');
        }
        out.push(c);
    }
    out.replace("(Segmento ", "(segmento ")
}

/// True if removing the outer pair of `(…)` leaves balanced parentheses
/// (so "(a) b (c)" is not unwrapped).
fn balanced_inner(t: &str) -> bool {
    let mut depth = 0i32;
    for c in t[1..t.len() - 1].chars() {
        match c {
            '(' => depth += 1,
            ')' => {
                depth -= 1;
                if depth < 0 {
                    return false;
                }
            }
            _ => {}
        }
    }
    depth == 0
}

#[derive(Clone, Copy, PartialEq, Debug)]
enum Gender {
    M,
    F,
}

/// English noun -> (Italian singular, Italian plural, gender, plural?).
fn noun(w: &str) -> Option<(&'static str, Gender, bool)> {
    use Gender::*;
    Some(match w {
        "artery" => ("arteria", F, false),
        "arteries" => ("arterie", F, true),
        "branch" => ("ramo", M, false),
        "branches" => ("rami", M, true),
        "sulcus" => ("solco", M, false),
        "sulci" => ("solchi", M, true),
        "gyrus" => ("giro", M, false),
        "gyri" => ("giri", M, true),
        "vein" => ("vena", F, false),
        "veins" => ("vene", F, true),
        "nerve" => ("nervo", M, false),
        "nerves" => ("nervi", M, true),
        "bursa" => ("borsa", F, false),
        "part" => ("parte", F, false),
        "segment" => ("segmento", M, false),
        _ => return None,
    })
}

/// English adjective -> Italian stem class: `Ok(base)` for invariable-in-
/// gender adjectives ending in `-e` (plural `-i`), `Err(stem)` for
/// four-form adjectives (`-o/-a/-i/-e`).
fn adjective(w: &str) -> Option<Result<&'static str, &'static str>> {
    Some(match w {
        "anterior" => Ok("anteriore"),
        "posterior" => Ok("posteriore"),
        "superior" => Ok("superiore"),
        "inferior" => Ok("inferiore"),
        "lateral" => Ok("laterale"),
        "medial" => Ok("mediale"),
        "proximal" => Ok("prossimale"),
        "distal" => Ok("distale"),
        "superficial" => Ok("superficiale"),
        "temporal" => Ok("temporale"),
        "parietal" => Ok("parietale"),
        "occipital" => Ok("occipitale"),
        "frontal" => Ok("frontale"),
        "prefrontal" => Ok("prefrontale"),
        "frontobasal" => Ok("frontobasale"),
        "precentral" => Ok("precentrale"),
        "postcentral" => Ok("postcentrale"),
        "central" => Ok("centrale"),
        "collateral" => Ok("collaterale"),
        "genicular" => Ok("genicolare"),
        "cerebral" => Ok("cerebrale"),
        "insular" => Ok("insulare"),
        "marginal" => Ok("marginale"),
        "temporo-occipital" => Ok("temporo-occipitale"),
        "occipitotemporal" => Ok("occipitotemporale"),
        "middle" => Err("medi"),
        "deep" => Err("profond"),
        "transverse" => Err("trasvers"),
        "striate" => Err("striat"),
        "internal" => Err("intern"),
        "external" => Err("estern"),
        _ => return None,
    })
}

fn agree(adj: Result<&'static str, &'static str>, g: Gender, plural: bool) -> String {
    match adj {
        Ok(base) if plural => format!("{}i", &base[..base.len() - 1]),
        Ok(base) => base.to_string(),
        Err(stem) => {
            let end = match (g, plural) {
                (Gender::M, false) => "o",
                (Gender::F, false) => "a",
                (Gender::M, true) => "i",
                (Gender::F, true) => "e",
            };
            format!("{stem}{end}")
        }
    }
}

/// "adj… noun" -> "noun adj…" (Italian order: the adjective nearest the
/// noun in English stays nearest in Italian). `None` unless every word is in
/// the dictionary and the phrase ends with a noun.
fn translate_phrase(p: &str) -> Option<String> {
    let words: Vec<String> = p.split_whitespace().map(|w| w.to_lowercase()).collect();
    let (last, adjs) = words.split_last()?;
    let (n, g, pl) = noun(last)?;
    let mut out = vec![n.to_string()];
    for a in adjs.iter().rev() {
        out.push(agree(adjective(a)?, g, pl));
    }
    Some(out.join(" "))
}

/// Rule-based translation of "adj… noun" optionally followed by one
/// "(adj… noun)" qualifier. See the module doc.
pub fn translate_rule(en: &str) -> Option<String> {
    let t = clean_en(en);
    let (head, qual) = match t.find('(') {
        Some(i) if t.ends_with(')') => (t[..i].trim(), Some(t[i + 1..t.len() - 1].trim())),
        Some(_) => return None,
        None => (t.as_str(), None),
    };
    let mut out = translate_phrase(head)?;
    if let Some(q) = qual {
        out = format!("{out} ({})", translate_phrase(q)?);
    }
    Some(capitalise(&out))
}

/// Italian name for an English-only structure name, or `None` when no
/// reliable translation exists.
pub fn italian_fallback(en: &str) -> Option<String> {
    let k = clean_en(en).to_lowercase();
    EXPLICIT
        .iter()
        .find(|(e, _)| *e == k)
        .map(|(_, it)| (*it).to_string())
        .or_else(|| translate_rule(en))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn cleaning() {
        assert_eq!(
            clean_en("Anterior occipital sulcus*"),
            "Anterior occipital sulcus"
        );
        assert_eq!(clean_en("Central canal'"), "Central canal");
        assert_eq!(
            clean_en("Posterior lateral nasal branches of sphenopalatine artery."),
            "Posterior lateral nasal branches of sphenopalatine artery"
        );
        assert_eq!(clean_en("(Adductor minimus)"), "Adductor minimus");
        assert_eq!(fix_it("(Borsa ileopettinea)"), "Borsa ileopettinea");
        assert_eq!(fix_it("Vena  basale superiore"), "Vena basale superiore");
        assert_eq!(fix_it("(a) b (c)"), "(a) b (c)");
        assert_eq!(
            fix_it("Fascia del muscolom piriforme"),
            "Fascia del muscolo piriforme"
        );
        assert_eq!(fix_it("Chorda tympani"), "Corda del timpano");
        assert_eq!(
            fix_it("Bronco segmentario basale laterale del polmone sinistro(BIX)"),
            "Bronco segmentario basale laterale del polmone sinistro (BIX)"
        );
        assert_eq!(
            fix_it("Bronco segmentario basale anteriore -polmone sinistro(BVIII)"),
            "Bronco segmentario basale anteriore del polmone sinistro (BVIII)"
        );
        assert_eq!(
            fix_it("Arteria cerebrale media (Segmento M3)"),
            "Arteria cerebrale media (segmento M3)"
        );
        assert_eq!(
            fix_it("Arteria linguare superiore del polmone sinistro"),
            "Arteria lingulare superiore del polmone sinistro"
        );
        // Mistranslations of heart structures in TA2's Italian column.
        assert_eq!(
            fix_it("Polmone superiore destro"),
            "Vena polmonare superiore destra"
        );
        assert_eq!(
            fix_it("Lembo settale della valvola canina destra"),
            "Lembo settale della valvola tricuspide"
        );
        assert_eq!(
            fix_it("Valvola coronarica destro"),
            "Cuspide coronarica destra della valvola aortica"
        );
        for (from, to) in FIX_IT {
            assert_ne!(from, to);
            assert_eq!(fix_it(to), *to, "corrections are stable: {to}");
        }
        assert_eq!(
            fix_it("Guaina dei tend. dei m. abd. lungo ed est. breve del pollice"),
            "Guaina dei tendini dei muscoli abduttore lungo ed estensore breve del pollice"
        );
    }

    #[test]
    fn rules_translate_regular_phrases() {
        let t = |s: &str| translate_rule(s);
        assert_eq!(
            t("Posterior parietal artery").as_deref(),
            Some("Arteria parietale posteriore")
        );
        assert_eq!(
            t("Middle genicular artery").as_deref(),
            Some("Arteria genicolare media")
        );
        assert_eq!(
            t("Proximal lateral striate branches").as_deref(),
            Some("Rami striati laterali prossimali")
        );
        assert_eq!(
            t("Posterior transverse collateral sulcus").as_deref(),
            Some("Solco collaterale trasverso posteriore")
        );
        assert_eq!(
            t("Anterior occipital sulcus*").as_deref(),
            Some("Solco occipitale anteriore")
        );
        assert_eq!(
            t("Superior temporal gyrus (Lateral part)").as_deref(),
            Some("Giro temporale superiore (parte laterale)")
        );
        assert_eq!(
            t("Precentral sulcus (inferior part)*").as_deref(),
            Some("Solco precentrale (parte inferiore)")
        );
        assert_eq!(
            t("Temporo-occipital branch").as_deref(),
            Some("Ramo temporo-occipitale")
        );
        // Unknown words: no guess.
        assert_eq!(t("Posterior gizmo artery"), None);
        assert_eq!(t("Artery of central sulcus"), None);
        assert_eq!(t("Lateral"), None);
    }

    #[test]
    fn explicit_table_wins_and_is_consistent() {
        assert_eq!(
            italian_fallback("Trochanteric bursa of gluteus medius muscle").as_deref(),
            Some("Borsa trocanterica del muscolo medio gluteo")
        );
        assert_eq!(
            italian_fallback("Lat_Fis-post").as_deref(),
            Some("Ramo posteriore del solco laterale")
        );
        assert_eq!(italian_fallback("Unknown thing of somewhere"), None);
        for (en, it) in EXPLICIT {
            assert_eq!(*en, en.to_lowercase(), "keys are lower case");
            assert_eq!(clean_en(en).to_lowercase(), *en, "keys are cleaned: {en}");
            assert!(it.chars().next().unwrap().is_uppercase(), "{it}");
        }
    }
}

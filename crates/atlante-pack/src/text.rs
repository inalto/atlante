//! Text helpers: capitalisation, Italian name clean-up, and the short
//! English summary cut from Z-Anatomy definitions.

/// Upper-cases the first character.
pub fn capitalise(s: &str) -> String {
    let mut c = s.chars();
    match c.next() {
        Some(f) => f.to_uppercase().chain(c).collect(),
        None => String::new(),
    }
}

/// `"Muscolo bicipite brachiale"` -> `"Bicipite brachiale"` (Italian display
/// only; Latin names keep "Musculus").
pub fn strip_muscolo(it: &str) -> String {
    let t = it.trim();
    for p in ["Muscolo ", "muscolo ", "Muscoli ", "muscoli "] {
        if let Some(rest) = t.strip_prefix(p) {
            if !rest.trim().is_empty() {
                return capitalise(rest.trim());
            }
        }
    }
    capitalise(t)
}

/// Readable English fallback name: outer parentheses removed, capitalised.
pub fn readable_en(base: &str) -> String {
    let t = base.trim();
    let t = if t.starts_with('(') && t.ends_with(')') && t.len() >= 2 {
        &t[1..t.len() - 1]
    } else {
        t
    };
    capitalise(t.trim())
}

/// Collapses whitespace and removes the empty-parenthesis leftovers that
/// Wikipedia extracts keep after stripping pronunciations/templates:
/// `"The femur (, pl. femurs)"` -> `"The femur (pl. femurs)"`, `"x ( ) y"` -> `"x y"`.
pub fn clean_wiki_artifacts(s: &str) -> String {
    let mut t = s.split_whitespace().collect::<Vec<_>>().join(" ");
    loop {
        let before = t.len();
        for (from, to) in [
            ("(, ", "("),
            ("(; ", "("),
            (" ()", ""),
            (" ( )", ""),
            ("()", ""),
            (" ;)", ")"),
            (" ,)", ")"),
            ("; )", ")"),
            (" )", ")"),
            (", )", ")"),
            (" ,", ","),
            (" .", "."),
        ] {
            t = t.replace(from, to);
        }
        if t.len() == before {
            break;
        }
    }
    t
}

fn is_title_line(l: &str) -> bool {
    let letters: Vec<char> = l.chars().filter(|c| c.is_alphabetic()).collect();
    !letters.is_empty() && letters.iter().all(|c| !c.is_lowercase())
}

const ABBREVIATIONS: &[&str] = &[
    "e.g.", "i.e.", "etc.", "approx.", "vs.", "cf.", "st.", "fig.", "no.", "m.", "mm.", "n.",
    "nn.", "a.", "aa.", "v.", "vv.", "lig.", "ca.",
];

/// Byte positions just after each sentence end in `s`.
fn sentence_ends(s: &str) -> Vec<usize> {
    let mut out = Vec::new();
    let chars: Vec<(usize, char)> = s.char_indices().collect();
    for (k, &(i, c)) in chars.iter().enumerate() {
        if !matches!(c, '.' | '!' | '?') {
            continue;
        }
        let end = i + c.len_utf8();
        // Must be followed by whitespace then an upper-case letter/digit/quote, or end.
        let next = chars.get(k + 1).map(|x| x.1);
        let ok_next = match next {
            None => true,
            Some(n) if n.is_whitespace() => chars[k + 1..]
                .iter()
                .map(|x| x.1)
                .find(|ch| !ch.is_whitespace())
                .is_none_or(|ch| {
                    ch.is_uppercase() || ch.is_ascii_digit() || ch == '(' || ch == '"'
                }),
            _ => false,
        };
        if !ok_next {
            continue;
        }
        if c == '.' {
            let word_start = s[..i]
                .rfind(|ch: char| ch.is_whitespace() || ch == '(')
                .map_or(0, |p| p + 1);
            let word = s[word_start..end].to_lowercase();
            if ABBREVIATIONS.contains(&word.as_str()) {
                continue;
            }
            // Single capital initial ("J. Smith").
            let w = &s[word_start..i];
            if w.chars().count() == 1 && w.chars().all(|ch| ch.is_uppercase()) {
                continue;
            }
        }
        out.push(end);
    }
    out
}

/// First one or two sentences of a Z-Anatomy definition (English Wikipedia
/// text): skips the upper-case title line, the trailing source URL and any
/// `== Section ==` part; at most `max` characters, cut at a sentence end
/// (a single over-long sentence is cut at a word boundary with "…").
/// Returns `(summary, source_url)`.
pub fn definition_summary(def: &str, max: usize) -> Option<(String, Option<String>)> {
    let mut url = None;
    let mut body: Vec<&str> = Vec::new();
    let mut started = false;
    for line in def.lines() {
        let l = line.trim();
        if l.is_empty() {
            continue;
        }
        if l.starts_with("http://") || l.starts_with("https://") {
            url.get_or_insert_with(|| l.to_string());
            continue;
        }
        if l.starts_with("==") {
            if started {
                break;
            }
            continue;
        }
        if !started && is_title_line(l) {
            continue;
        }
        started = true;
        body.push(l);
    }
    // URL can only be the trailing one even after a section break.
    if url.is_none() {
        url = def
            .lines()
            .rev()
            .map(str::trim)
            .find(|l| l.starts_with("http"))
            .map(str::to_string);
    }
    let text = body.join(" ");
    let text = text.split_whitespace().collect::<Vec<_>>().join(" ");
    if text.is_empty() {
        return None;
    }
    let ends = sentence_ends(&text);
    let mut cut = None;
    for (n, &e) in ends.iter().enumerate() {
        if n >= 2 || text[..e].chars().count() > max {
            break;
        }
        cut = Some(e);
    }
    let summary = match cut {
        Some(e) => text[..e].trim().to_string(),
        None if text.chars().count() <= max => text.clone(),
        None => {
            let limit: usize = text
                .char_indices()
                .nth(max.saturating_sub(1))
                .map_or(text.len(), |(i, _)| i);
            let at = text[..limit].rfind(' ').unwrap_or(limit);
            format!("{}…", text[..at].trim_end_matches([',', ';', ':', ' ']))
        }
    };
    Some((summary, url))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn capitalisation_and_names() {
        assert_eq!(capitalise("femore"), "Femore");
        assert_eq!(capitalise("òmero"), "Òmero");
        assert_eq!(capitalise(""), "");
        assert_eq!(
            strip_muscolo("Muscolo bicipite brachiale"),
            "Bicipite brachiale"
        );
        assert_eq!(
            strip_muscolo("Muscoli intercostali esterni"),
            "Intercostali esterni"
        );
        assert_eq!(strip_muscolo("Muscolo"), "Muscolo");
        assert_eq!(strip_muscolo("capo lungo"), "Capo lungo");
        assert_eq!(readable_en("(Adductor minimus)"), "Adductor minimus");
        assert_eq!(
            clean_wiki_artifacts("The femur (, pl. femurs or femora ), or thigh bone"),
            "The femur (pl. femurs or femora), or thigh bone"
        );
        assert_eq!(
            clean_wiki_artifacts("long saphenous vein\"; ) is"),
            "long saphenous vein\") is"
        );
        assert_eq!(
            clean_wiki_artifacts(
                "a ( ) b
 c ."
            ),
            "a b c."
        );
    }

    #[test]
    fn sentence_trimming() {
        let def = "ADDUCTOR MAGNUS (MUSCLE)\n\n\nThe adductor magnus is a large triangular muscle, situated on the medial side of the thigh.\n\nIt consists of two parts. \n\nThe portion which arises from the ramus is called e.g. the pubofemoral portion.\n\n== Structure ==\n\nMore.\n\n\n\nhttps://en.wikipedia.org/wiki/Adductor_magnus_muscle";
        let (s, url) = definition_summary(def, 350).unwrap();
        assert_eq!(
            s,
            "The adductor magnus is a large triangular muscle, situated on the medial side of the thigh. It consists of two parts."
        );
        assert_eq!(
            url.as_deref(),
            Some("https://en.wikipedia.org/wiki/Adductor_magnus_muscle")
        );
        // Max length respected at a sentence end.
        let (s, _) = definition_summary(def, 100).unwrap();
        assert!(s.ends_with("thigh."), "{s}");
        // Abbreviations do not end sentences.
        let (s, _) = definition_summary(
            "X\n\nIt runs e.g. Along the m. Biceps. Second one. Third.",
            350,
        )
        .unwrap();
        assert_eq!(s, "It runs e.g. Along the m. Biceps. Second one.");
        // A single over-long sentence is cut at a word boundary.
        let long = format!("TITLE\n\n{} end.", "word ".repeat(200));
        let (s, _) = definition_summary(&long, 50).unwrap();
        assert!(s.ends_with('…') && s.chars().count() <= 50, "{s}");
        // Only a title and URL -> nothing.
        assert!(definition_summary("TITLE\n\nhttps://x", 350).is_none());
    }
}

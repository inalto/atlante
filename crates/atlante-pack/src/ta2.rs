//! `TA2.csv` from Z-Anatomy: one record per line, the whole line wrapped in
//! double quotes, fields separated by `;`:
//! `TA2ID;English;Latin;Français;Español;Portugues;Italiano;Parsi`.

use crate::keys::normalize_key;
use std::collections::HashMap;

#[derive(Debug, Clone, PartialEq, Default)]
pub struct Ta2Entry {
    pub id: String,
    pub english: String,
    pub latin: String,
    pub italian: String,
}

#[derive(Debug, Default)]
pub struct Ta2 {
    /// Normalised English name -> entry (first occurrence wins).
    pub by_key: HashMap<String, Ta2Entry>,
    /// TA2 id -> normalised English key.
    pub key_by_id: HashMap<String, String>,
}

/// Splits one CSV line into fields. Strips the outer quotes, un-doubles
/// `""`, trims every field.
pub fn parse_line(line: &str) -> Vec<String> {
    let mut l = line.trim_end_matches(['\r', '\n']).trim();
    if l.len() >= 2 && l.starts_with('"') && l.ends_with('"') {
        l = &l[1..l.len() - 1];
    }
    l.split(';')
        .map(|f| f.replace("\"\"", "\"").trim().to_string())
        .collect()
}

impl Ta2 {
    pub fn parse(text: &str) -> Ta2 {
        let text = text.strip_prefix('\u{feff}').unwrap_or(text);
        let mut t = Ta2::default();
        for (i, line) in text.lines().enumerate() {
            if line.trim().is_empty() {
                continue;
            }
            let f = parse_line(line);
            if i == 0 && f.first().is_some_and(|h| h.eq_ignore_ascii_case("TA2ID")) {
                continue;
            }
            if f.len() < 7 || f[1].is_empty() {
                continue;
            }
            let e = Ta2Entry {
                id: f[0].clone(),
                english: f[1].clone(),
                latin: f[2].clone(),
                italian: f[6].clone(),
            };
            let key = normalize_key(&e.english);
            t.key_by_id
                .entry(e.id.clone())
                .or_insert_with(|| key.clone());
            t.by_key.entry(key).or_insert(e);
        }
        t
    }

    pub fn load(path: &std::path::Path) -> anyhow::Result<Ta2> {
        let bytes = std::fs::read(path)?;
        Ok(Ta2::parse(&String::from_utf8_lossy(&bytes)))
    }

    pub fn get(&self, key: &str) -> Option<&Ta2Entry> {
        self.by_key.get(key)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    const SAMPLE: &str = "\u{feff}\"TA2ID;English;Latin;Français;Español;Portugues;Italiano;Parsi\"\r\n\
\"1360;Femur;Os femoris;Fémur;Hueso Fémur;Fêmur;Femore;x\"\r\n\
\"2464;Biceps brachii muscle;Musculus biceps brachii;Muscle biceps brachial;Músculo;Músculo;Muscolo bicipite brachiale;y\"\r\n\
\"2465;Long head of biceps brachii;Caput longum musculi bicipitis brachii;a;b;c;Capo lungo del muscolo bicipite brachiale;z\"\r\n\
\"9999;Biceps brachii;Dup;a;b;c;Dup;z\"\r\n\
\"bad line\"\r\n\
\n";

    #[test]
    fn parses_quoted_semicolon_lines() {
        assert_eq!(
            parse_line("\"1;General terms;Termini generales;a;b;c;Termini generali;p\""),
            vec![
                "1",
                "General terms",
                "Termini generales",
                "a",
                "b",
                "c",
                "Termini generali",
                "p"
            ]
        );
        assert_eq!(parse_line("\"a;\"\"q\"\";c\"\r"), vec!["a", "\"q\"", "c"]);
        let t = Ta2::parse(SAMPLE);
        assert_eq!(t.by_key.len(), 3);
        let b = t.get("biceps brachii").unwrap();
        assert_eq!(b.latin, "Musculus biceps brachii");
        assert_eq!(b.italian, "Muscolo bicipite brachiale");
        assert_eq!(b.id, "2464"); // first occurrence wins
        assert_eq!(t.get("femur").unwrap().italian, "Femore");
        assert_eq!(
            t.get("long head of biceps brachii").unwrap().latin,
            "Caput longum musculi bicipitis brachii"
        );
        assert_eq!(
            t.key_by_id.get("2465").unwrap(),
            "long head of biceps brachii"
        );
        assert_eq!(t.key_by_id.get("9999").unwrap(), "biceps brachii");
    }
}

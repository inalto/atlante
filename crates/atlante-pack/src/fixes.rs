//! Declared corrections of the raw exports: `data/curated/corrections/*.json`,
//! one list of [`Fix`] per file, applied before anything else reads the
//! objects. A rule that finds nothing to correct stops the build, so a typo
//! or a renamed export never passes in silence.
//!
//! An object exported for one body only ("Urinary bladder (female)") shares
//! its base with the other body's. A rule that names the base is about the
//! ordinary object: on such a variant it sets the names and the group, which
//! belong to the shared entry, and fills in what the variant leaves open. It
//! never moves it to the other body, drops it, or changes its side, parent or
//! description. A rule with the full object name does everything.

use crate::raw::{Overrides, RawObject};
use anyhow::Context;
use serde::Deserialize;
use std::collections::HashSet;
use std::path::Path;

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fix {
    /// Object name (`"Jejunum"`, `"Testis.l"`) or base (all sides).
    pub object: String,
    /// Why (source, measurement); not used by the build.
    #[serde(default)]
    pub why: Option<String>,
    /// Leaves the object out.
    #[serde(default)]
    pub drop: bool,
    /// New base name (it becomes the key and the English name).
    #[serde(default)]
    pub base: Option<String>,
    /// `"l"`, `"r"` or `"n"` (unpaired).
    #[serde(default)]
    pub side: Option<String>,
    #[serde(default)]
    pub name_it: Option<String>,
    #[serde(default)]
    pub name_la: Option<String>,
    /// English name of the mesh-less group it belongs to.
    #[serde(default)]
    pub group: Option<String>,
    /// Object name of the parent structure.
    #[serde(default)]
    pub parent: Option<String>,
    #[serde(default)]
    pub set: Overrides,
}

/// Reads every rule file of `dir` in name order; no folder, no rules.
pub fn load(dir: &Path) -> anyhow::Result<Vec<Fix>> {
    let mut out = Vec::new();
    if !dir.is_dir() {
        return Ok(out);
    }
    let mut files: Vec<_> = std::fs::read_dir(dir)?
        .filter_map(|e| e.ok().map(|e| e.path()))
        .filter(|p| p.extension().is_some_and(|x| x == "json"))
        .collect();
    files.sort();
    for f in files {
        let text = std::fs::read_to_string(&f).with_context(|| f.display().to_string())?;
        let list: Vec<Fix> = serde_json::from_str(text.trim_start_matches('\u{feff}'))
            .with_context(|| f.display().to_string())?;
        out.extend(list);
    }
    Ok(out)
}

/// Applies the rules in order; returns how many objects changed.
pub fn apply(rules: &[Fix], objects: &mut Vec<RawObject>) -> anyhow::Result<usize> {
    let mut changed = 0;
    // As exported: a rule that gives an object a body does not count.
    let variants: HashSet<String> = objects
        .iter()
        .filter(|o| o.set.body.is_some())
        .map(|o| o.name.clone())
        .collect();
    for r in rules {
        let by_base = |o: &RawObject| o.name != r.object && variants.contains(&o.name);
        let named = |o: &RawObject| o.name == r.object || o.base == r.object;
        // An attachment patch is only meant by a rule that drops it and
        // finds no structure of that name.
        let patch = r.drop && !objects.iter().any(|o| !o.is_attachment() && named(o));
        let hit = |o: &RawObject| o.is_attachment() == patch && named(o);
        let n = objects
            .iter()
            .filter(|o| hit(o) && !(r.drop && by_base(o)))
            .count();
        anyhow::ensure!(n > 0, "correction of an unknown object: {}", r.object);
        changed += n;
        if r.drop {
            objects.retain(|o| !hit(o) || by_base(o));
            continue;
        }
        if let Some(new) = &r.base {
            // The attachment patches follow their muscle.
            let old: Vec<String> = objects
                .iter()
                .filter(|o| hit(o))
                .map(|o| o.base.clone())
                .collect();
            for o in objects.iter_mut().filter(|o| o.is_attachment()) {
                if o.attach_of.as_ref().is_some_and(|a| old.contains(a)) {
                    o.attach_of = Some(new.clone());
                }
            }
        }
        for o in objects.iter_mut().filter(|o| hit(o)) {
            let variant = by_base(o);
            if let Some(b) = &r.base {
                o.base = b.clone();
            }
            if let Some(s) = r.side.as_ref().filter(|_| !variant) {
                anyhow::ensure!(
                    matches!(s.as_str(), "l" | "r" | "n"),
                    "{}: side {s}",
                    r.object
                );
                o.side = (s != "n").then(|| s.clone());
            }
            for (to, from) in [
                (&mut o.name_it, &r.name_it),
                (&mut o.name_la, &r.name_la),
                (&mut o.group, &r.group),
            ] {
                if from.is_some() {
                    to.clone_from(from);
                }
            }
            if variant {
                let own = std::mem::replace(&mut o.set, r.set.clone());
                o.set.merge(&own);
            } else {
                if r.parent.is_some() {
                    o.parent.clone_from(&r.parent);
                }
                o.set.merge(&r.set);
            }
        }
    }
    Ok(changed)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn obj(name: &str, base: &str, kind: &str) -> RawObject {
        serde_json::from_value(serde_json::json!({
            "name": name, "base": base, "kind": kind, "vcount": 0, "tcount": 0, "offset": 0,
        }))
        .unwrap()
    }

    fn rules(v: serde_json::Value) -> Vec<Fix> {
        serde_json::from_value(v).unwrap()
    }

    #[test]
    fn renames_drops_and_overrides() {
        let mut o = vec![
            obj("A.l", "A", "mesh"),
            obj("A.r", "A", "mesh"),
            obj("B", "B", "mesh"),
            obj("A.ol", "A.o", "attachment_origin"),
        ];
        o[3].attach_of = Some("A".into());
        let r = rules(serde_json::json!([
            {"object": "B", "drop": true},
            {"object": "A.l", "side": "n"},
            {"object": "A", "base": "C", "set": {"region": "Collo", "tissue": "Fat"}},
        ]));
        assert_eq!(apply(&r, &mut o).unwrap(), 4);
        assert_eq!(o.len(), 3);
        assert!(o[..2]
            .iter()
            .all(|x| x.base == "C" && x.set.region.as_deref() == Some("Collo")));
        assert_eq!(o[0].side, None);
        assert_eq!(o[2].attach_of.as_deref(), Some("C"));
    }

    #[test]
    fn a_rule_by_base_respects_the_variant_of_the_other_body() {
        use atlante_core::Body;
        let mut o = vec![obj("A.l", "A", "mesh"), obj("A (female).l", "A", "mesh")];
        o[1].set.body = Some(Body::Female);
        o[1].side = Some("l".into());
        o[1].set.desc_it = Some("hers".into());
        let r = rules(serde_json::json!([
            {"object": "A", "set": {"body": "male"}},
            {"object": "A", "name_it": "Nome", "parent": "P", "side": "n",
             "set": {"desc_it": "his", "region": "Pelvi"}},
            {"object": "A (female).l", "parent": "Q"},
            {"object": "A", "drop": true},
        ]));
        apply(&r[..3], &mut o).unwrap();
        assert_eq!(
            (o[0].set.body, o[1].set.body),
            (Some(Body::Male), Some(Body::Female))
        );
        // The body given by a rule does not shield an ordinary object.
        assert_eq!(o[0].set.desc_it.as_deref(), Some("his"));
        assert_eq!(o[1].set.desc_it.as_deref(), Some("hers"));
        assert_eq!(
            (o[0].side.as_deref(), o[1].side.as_deref()),
            (None, Some("l"))
        );
        assert_eq!(
            (o[0].parent.as_deref(), o[1].parent.as_deref()),
            (Some("P"), Some("Q"))
        );
        assert!(o.iter().all(|x| x.name_it.as_deref() == Some("Nome")));
        assert!(o.iter().all(|x| x.set.region.as_deref() == Some("Pelvi")));
        // Dropping the base spares the variant, and needs something else to drop.
        let mut p = vec![obj("A.l", "A", "mesh"), o.remove(1)];
        apply(&r[3..], &mut p).unwrap();
        assert_eq!(
            p.iter().map(|x| x.name.as_str()).collect::<Vec<_>>(),
            ["A (female).l"]
        );
        assert!(apply(&r[3..], &mut p).is_err());
    }

    #[test]
    fn unknown_objects_and_fields_are_errors() {
        let mut o = vec![obj("A", "A", "mesh")];
        let r = rules(serde_json::json!([{"object": "Z", "drop": true}]));
        assert!(apply(&r, &mut o).is_err());
        assert!(serde_json::from_str::<Vec<Fix>>(r#"[{"object":"A","nome":"x"}]"#).is_err());
    }
}

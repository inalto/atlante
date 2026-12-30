//! Inputs: the raw Blender export manifest and the Wikidata/Wikipedia files.

use serde::Deserialize;
use std::collections::HashMap;
use std::path::Path;

#[derive(Debug, Clone, Deserialize)]
pub struct Manifest {
    #[serde(default)]
    pub units: Option<String>,
    #[serde(default)]
    pub axes: Option<String>,
    pub objects: Vec<RawObject>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct RawObject {
    pub name: String,
    pub base: String,
    #[serde(default)]
    pub side: Option<String>,
    pub kind: String,
    #[serde(default)]
    pub collections: Vec<String>,
    #[serde(default)]
    pub parent: Option<String>,
    #[serde(default)]
    pub attach_of: Option<String>,
    pub vcount: u32,
    pub tcount: u32,
    pub offset: u64,
    #[serde(default)]
    pub definition: Option<String>,
    #[serde(default)]
    pub material: Option<String>,
    #[serde(default)]
    pub regions: Vec<String>,
    /// Materials the faces really use, most used first.
    #[serde(default)]
    pub materials: Vec<String>,
    /// Offset in `tissue.raw` of the per-vertex share of the secondary tissue.
    #[serde(default)]
    pub tissue: Option<u64>,
    /// How many vertices have a share there (default: all). The vertices a
    /// cut added after those of the original have none.
    #[serde(default)]
    pub tissue_count: Option<u32>,
    /// Italian note shown as description (e.g. geometry from another source).
    #[serde(default)]
    pub note_it: Option<String>,
    /// Attribution of the geometry / note (source, licence).
    #[serde(default)]
    pub note_source: Option<String>,
    /// Names of structures that no terminology file has (original models);
    /// they replace the TA2 / translated ones.
    #[serde(default)]
    pub name_it: Option<String>,
    #[serde(default)]
    pub name_la: Option<String>,
    /// English name of the mesh-less group this object belongs to.
    #[serde(default)]
    pub group: Option<String>,
    /// Objects of the exports loaded before this one that it takes the
    /// place of (names, with side suffix).
    #[serde(default)]
    pub replaces: Vec<String>,
    /// What the general rules would get wrong for this object.
    #[serde(default)]
    pub set: Overrides,
}

/// Values that win over the ones worked out by [`crate::classify`] and over
/// the terminology files.
#[derive(Debug, Clone, Default, PartialEq, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Overrides {
    /// One of [`crate::classify::REGIONS`].
    #[serde(default)]
    pub region: Option<String>,
    #[serde(default)]
    pub system: Option<atlante_core::System>,
    #[serde(default)]
    pub tissue: Option<atlante_core::Tissue>,
    /// `"male"` or `"female"`: the only body that has it.
    #[serde(default)]
    pub body: Option<atlante_core::Body>,
    /// Description, with the attribution that goes with it.
    #[serde(default)]
    pub desc_it: Option<String>,
    #[serde(default)]
    pub desc_source: Option<String>,
}

impl Overrides {
    /// Takes every value `o` has.
    pub fn merge(&mut self, o: &Overrides) {
        self.region = o.region.clone().or(self.region.take());
        self.system = o.system.or(self.system);
        self.tissue = o.tissue.or(self.tissue);
        self.body = o.body.or(self.body);
        self.desc_it = o.desc_it.clone().or(self.desc_it.take());
        self.desc_source = o.desc_source.clone().or(self.desc_source.take());
    }
}

impl RawObject {
    pub fn is_attachment(&self) -> bool {
        self.kind.starts_with("attachment")
    }
}

/// Loads `dir/manifest.json` + `dir/meshes.raw`, then appends every extra
/// export (same contract, e.g. `build-data/raw_bp3d`) with offsets shifted.
pub fn load_merged(
    dir: &Path,
    extra: &[std::path::PathBuf],
) -> anyhow::Result<(Manifest, Vec<u8>)> {
    use anyhow::Context;
    let mut man = load_manifest(&dir.join("manifest.json"))
        .with_context(|| format!("manifest in {}", dir.display()))?;
    let mut bytes = std::fs::read(dir.join("meshes.raw")).context("meshes.raw")?;
    for d in extra {
        let m = load_manifest(&d.join("manifest.json"))
            .with_context(|| format!("manifest in {}", d.display()))?;
        let b = std::fs::read(d.join("meshes.raw"))
            .with_context(|| format!("meshes.raw in {}", d.display()))?;
        let shift = bytes.len() as u64;
        bytes.extend_from_slice(&b);
        for o in &m.objects {
            for r in &o.replaces {
                let n = man.objects.len();
                man.objects.retain(|x| x.name != *r);
                anyhow::ensure!(
                    man.objects.len() < n,
                    "{}: {} replaces {r}, which is not loaded",
                    d.display(),
                    o.name
                );
            }
        }
        for mut o in m.objects {
            anyhow::ensure!(
                !man.objects.iter().any(|x| x.name == o.name),
                "{}: object {} already loaded (main export or an earlier --extra-raw)",
                d.display(),
                o.name
            );
            o.offset += shift;
            man.objects.push(o);
        }
    }
    Ok((man, bytes))
}

/// Share of the secondary tissue (tendon, cartilage, ...) by exact vertex
/// position, from `dir/tissue.raw`; empty when the export has none. Call it
/// before objects are split. By position, because splitting and decimation
/// drop and reorder vertices but never move them.
pub fn secondary_tissue(
    dir: &Path,
    objects: &[RawObject],
    raw: &[u8],
) -> anyhow::Result<HashMap<[u32; 3], u8>> {
    let mut out = HashMap::new();
    let path = dir.join("tissue.raw");
    if !path.exists() {
        return Ok(out);
    }
    let share = std::fs::read(&path)?;
    for o in objects {
        let Some(at) = o.tissue else { continue };
        let n = o.tissue_count.unwrap_or(o.vcount).min(o.vcount) as usize;
        let s = share
            .get(at as usize..at as usize + n)
            .ok_or_else(|| anyhow::anyhow!("{}: outside tissue.raw", o.name))?;
        let m = crate::mesh::read_raw(raw, o.offset, o.vcount, o.tcount)?;
        for (p, &s) in m.positions.iter().zip(s) {
            if s > 0 {
                out.insert(crate::uv::key(p), s);
            }
        }
    }
    Ok(out)
}

/// Objects the Z-Anatomy export files in the wrong place (checked against
/// their position): (object base, collection path below "Central nervous
/// system", Blender parent base; the parent takes the object's side).
type CollectionFix = (&'static str, &'static [&'static str], &'static str);
const COLLECTION_FIX: &[CollectionFix] = &[
    // Basis pedunculi (crus cerebri) is the ventral midbrain, filed by the
    // export under the superior cerebellar peduncle; the mesh lies on and in
    // front of the midbrain, not on the cerebellum.
    (
        "Base of peduncle",
        &["Brain", "Brainstem", "Midbrain", "Cerebral peduncle"],
        "Midbrain",
    ),
    // Exported with the top-level collection only; the mesh sits in the
    // caudal midbrain, just below the oculomotor nucleus.
    (
        "Nucleus of trochlear nerve",
        &[
            "Brain",
            "Brainstem",
            "Midbrain",
            "Cerebral peduncle",
            "Tegmentum of midbrain",
            "Grey matter of tegmentum of midbrain",
        ],
        "Midbrain",
    ),
];

/// Repairs the export's hierarchy: objects that lost their collection path
/// take the one of their other-side twin (e.g. the right medulla
/// oblongata), [`COLLECTION_FIX`] entries get their path, and a left
/// object whose Blender parent is the right twin of something (or the
/// reverse) is moved to the same-side parent. Returns one line per change.
pub fn fix_hierarchy(objects: &mut [RawObject]) -> Vec<String> {
    let mut log = Vec::new();
    let by_name: HashMap<String, usize> = objects
        .iter()
        .enumerate()
        .map(|(i, o)| (o.name.clone(), i))
        .collect();
    let twin = |name: &str| -> Option<String> {
        let (stem, side) = name.rsplit_once('.')?;
        let other = match side {
            "l" => "r",
            "r" => "l",
            _ => return None,
        };
        Some(format!("{stem}.{other}"))
    };
    for i in 0..objects.len() {
        let o = &objects[i];
        if o.is_attachment() {
            continue;
        }
        if let Some((_, path, parent)) = COLLECTION_FIX.iter().find(|(b, _, _)| *b == o.base) {
            let Some(top) = o.collections.first().cloned() else {
                continue;
            };
            let mut c = vec![
                top,
                "Nervous system".to_string(),
                "Central nervous system".to_string(),
            ];
            c.extend(path.iter().map(|s| s.to_string()));
            if objects[i].collections != c {
                log.push(format!(
                    "{}: collections -> {}",
                    objects[i].name,
                    path.join(" > ")
                ));
                objects[i].collections = c;
            }
            let p = match objects[i].name.rsplit_once('.').map(|x| x.1) {
                Some(side @ ("l" | "r")) => format!("{parent}.{side}"),
                _ => parent.to_string(),
            };
            if objects[i].parent.is_none() && by_name.contains_key(&p) {
                log.push(format!("{}: parent -> {p}", objects[i].name));
                objects[i].parent = Some(p);
            }
            continue;
        }
        if o.collections.len() == 1 {
            if let Some(&t) = twin(&o.name).as_deref().and_then(|n| by_name.get(n)) {
                if objects[t].collections.len() > 1 && objects[t].collections[0] == o.collections[0]
                {
                    let c = objects[t].collections.clone();
                    log.push(format!("{}: collections from {}", o.name, objects[t].name));
                    objects[i].collections = c;
                }
            }
        }
    }
    for o in objects.iter_mut() {
        let (Some(p), Some(side)) = (o.parent.clone(), o.name.rsplit_once('.').map(|x| x.1)) else {
            continue;
        };
        if !matches!(side, "l" | "r") || p.ends_with(&format!(".{side}")) {
            continue;
        }
        if let Some(tp) = twin(&p).filter(|t| by_name.contains_key(t)) {
            log.push(format!("{}: parent {} -> {}", o.name, p, tp));
            o.parent = Some(tp);
        }
    }
    log
}

pub fn load_manifest(path: &Path) -> anyhow::Result<Manifest> {
    let text = std::fs::read_to_string(path)?;
    let m: Manifest = serde_json::from_str(text.strip_prefix('\u{feff}').unwrap_or(&text))?;
    if let Some(u) = &m.units {
        anyhow::ensure!(u == "m", "manifest units '{u}', expected 'm'");
    }
    if let Some(a) = &m.axes {
        anyhow::ensure!(a == "blender", "manifest axes '{a}', expected 'blender'");
    }
    Ok(m)
}

#[derive(Debug, Clone, Deserialize)]
pub struct WdMuscle {
    pub qid: String,
    #[serde(default)]
    pub label_en: Option<String>,
    #[serde(default)]
    pub ta2: Option<String>,
}

#[derive(Debug, Clone, Deserialize)]
pub struct WikiExtract {
    pub title: String,
    pub url: String,
    pub extract: String,
    #[serde(default)]
    pub license: Option<String>,
}

/// Italian Wikipedia intros joined to structure keys.
#[derive(Debug, Default)]
pub struct Wiki {
    /// normalised key -> extract
    pub by_key: HashMap<String, WikiExtract>,
}

impl Wiki {
    /// Joins `muscles.json` to `wikipedia_it.json`. Keys come from the TA2
    /// id (via `ta2_key`), then from the normalised English label.
    pub fn load(dir: &Path, ta2_key: &HashMap<String, String>) -> anyhow::Result<Wiki> {
        let muscles: Vec<WdMuscle> =
            serde_json::from_str(&std::fs::read_to_string(dir.join("muscles.json"))?)?;
        let extracts: HashMap<String, WikiExtract> =
            serde_json::from_str(&std::fs::read_to_string(dir.join("wikipedia_it.json"))?)?;
        let mut w = Wiki::default();
        for m in &muscles {
            let Some(ex) = extracts.get(&m.qid) else {
                continue;
            };
            if ex.extract.trim().is_empty() {
                continue;
            }
            let mut keys = Vec::new();
            if let Some(k) = m.ta2.as_ref().and_then(|id| ta2_key.get(id)) {
                keys.push(k.clone());
            }
            if let Some(l) = &m.label_en {
                keys.push(crate::keys::normalize_key(l));
            }
            for k in keys {
                w.by_key.entry(k).or_insert_with(|| ex.clone());
            }
        }
        Ok(w)
    }

    /// `(text, source)` for a key.
    pub fn desc(&self, key: &str) -> Option<(String, String)> {
        let e = self.by_key.get(key)?;
        let text = crate::text::clean_wiki_artifacts(&e.extract);
        let lic = e.license.as_deref().unwrap_or("CC BY-SA 4.0");
        Some((
            text,
            format!("Wikipedia (it), «{}», {lic}, {}", e.title, e.url),
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn obj(name: &str, collections: &[&str], parent: Option<&str>) -> RawObject {
        let (base, side) = match name.rsplit_once('.') {
            Some((b, s @ ("l" | "r"))) => (b.to_string(), Some(s.to_string())),
            _ => (name.to_string(), None),
        };
        RawObject {
            name: name.into(),
            base,
            side,
            kind: "mesh".into(),
            collections: collections.iter().map(|s| s.to_string()).collect(),
            parent: parent.map(str::to_string),
            attach_of: None,
            vcount: 0,
            tcount: 0,
            offset: 0,
            definition: None,
            material: None,
            regions: Vec::new(),
            materials: Vec::new(),
            tissue: None,
            tissue_count: None,
            note_it: None,
            note_source: None,
            name_it: None,
            name_la: None,
            group: None,
            replaces: Vec::new(),
            set: Default::default(),
        }
    }

    const TOP: &str = "7: Nervous system & Sense organs";
    const STEM: [&str; 6] = [
        TOP,
        "Nervous system",
        "Central nervous system",
        "Brain",
        "Brainstem",
        "Medulla oblongata",
    ];

    #[test]
    fn hierarchy_fixes() {
        let mut o = vec![
            obj("Medulla oblongata.l", &STEM, None),
            obj("Medulla oblongata.r", &[TOP], None),
            obj("Nucleus ambiguus.l", &[TOP], Some("Medulla oblongata.r")),
            obj("Nucleus ambiguus.r", &[TOP], Some("Medulla oblongata.r")),
            obj("Midbrain.l", &STEM[..5], None),
            obj("Midbrain.r", &STEM[..5], None),
            obj(
                "Base of peduncle.r",
                &[
                    TOP,
                    "Nervous system",
                    "Central nervous system",
                    "Brain",
                    "Cerebellum",
                ],
                None,
            ),
        ];
        let log = fix_hierarchy(&mut o);
        assert!(!log.is_empty());
        // Lost path taken from the twin.
        assert_eq!(o[1].collections, o[0].collections);
        // A left object never hangs from the right twin of its parent.
        assert_eq!(o[2].parent.as_deref(), Some("Medulla oblongata.l"));
        assert_eq!(o[3].parent.as_deref(), Some("Medulla oblongata.r"));
        // Nuclei with only the top collection and no twin path stay as they are.
        assert_eq!(o[2].collections, vec![TOP.to_string()]);
        // Basis pedunculi belongs to the midbrain, on its own side.
        assert!(o[6].collections.iter().any(|c| c == "Midbrain"));
        assert!(!o[6].collections.iter().any(|c| c == "Cerebellum"));
        assert_eq!(o[6].parent.as_deref(), Some("Midbrain.r"));
    }
}

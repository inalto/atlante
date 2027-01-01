//! The `info` command: summary of a pack plus `Content::validate`.

use atlante_core::{Pack, System};
use std::collections::BTreeMap;
use std::path::Path;

pub fn run(path: &Path, dump_json: Option<&Path>) -> anyhow::Result<bool> {
    let pack = Pack::read_file(path)?;
    let bytes = pack.bytes().len();
    println!(
        "{}: {} bytes ({:.2} MiB)",
        path.display(),
        bytes,
        bytes as f64 / 1048576.0
    );
    for s in pack.sections() {
        println!(
            "  section {:8} offset {:>10} len {:>10} raw {:>10}",
            s.tag_str(),
            s.offset,
            s.len,
            s.raw_len
        );
    }
    let content = pack.content()?;
    if let Some(out) = dump_json {
        std::fs::write(out, serde_json::to_string_pretty(&content)?)?;
        println!("CONTENT written to {}", out.display());
    }
    let toc = pack.mesh_toc();
    let mut lod_tris = [0u64; 2];
    let mut lod_verts = [0u64; 2];
    for m in toc {
        for (i, l) in m.lods.iter().enumerate().take(2) {
            lod_tris[i] += l.triangles() as u64;
            lod_verts[i] += l.vcount as u64;
        }
    }
    println!(
        "meshes: {}  LOD0: {} tris / {} verts  LOD1: {} tris / {} verts",
        toc.len(),
        lod_tris[0],
        lod_verts[0],
        lod_tris[1],
        lod_verts[1]
    );
    println!(
        "structures: {}  muscle cards: {}  joints: {}  movements: {}  glossary: {}  credits: {}",
        content.structures.len(),
        content.muscles.len(),
        content.joints.len(),
        content
            .joints
            .iter()
            .map(|j| j.movements.len())
            .sum::<usize>(),
        content.glossary.len(),
        content.credits.len()
    );
    println!(
        "{:<16} {:>6} {:>8} {:>10} {:>10}",
        "system", "total", "no mesh", "LOD0 tris", "LOD1 tris"
    );
    for sys in System::ALL {
        let ss: Vec<_> = content.structures_in_system(sys).collect();
        let mut t = [0u64; 2];
        for s in &ss {
            for m in s
                .mesh
                .into_iter()
                .chain(s.attachments.iter().map(|a| a.mesh))
            {
                if let Some(e) = toc.get(m as usize) {
                    for (i, l) in e.lods.iter().enumerate().take(2) {
                        t[i] += l.triangles() as u64;
                    }
                }
            }
        }
        println!(
            "{:<16} {:>6} {:>8} {:>10} {:>10}",
            sys.name_it(),
            ss.len(),
            ss.iter().filter(|s| s.mesh.is_none()).count(),
            t[0],
            t[1]
        );
    }
    let mut regions: BTreeMap<String, usize> = BTreeMap::new();
    for s in &content.structures {
        *regions
            .entry(s.region.clone().unwrap_or_else(|| "(nessuna)".into()))
            .or_insert(0) += 1;
    }
    println!("regions: {regions:?}");
    let attachments: usize = content.structures.iter().map(|s| s.attachments.len()).sum();
    let desc_it = content
        .structures
        .iter()
        .filter(|s| s.desc_it.is_some())
        .count();
    let desc_en = content
        .structures
        .iter()
        .filter(|s| s.desc_en.is_some())
        .count();
    println!("attachments: {attachments}  desc_it: {desc_it}  desc_en: {desc_en}");
    // Spot checks of the parent-chain helpers.
    for key in [
        "long head of biceps brachii",
        "acromial part of deltoid",
        "femur",
    ] {
        if let Some(s) = content.structures_by_key(key).first() {
            let card = content.muscle_card_for(s.id).map(|c| c.key.clone());
            let mv = content.movements_for_structure(s.id).len();
            let chain: Vec<String> = content
                .self_and_ancestors(s.id)
                .map(|a| a.key.clone())
                .collect();
            println!("  {key}: chain {chain:?}, card {card:?}, movements {mv}");
        }
    }
    // Muscles kept for their card / movements although Z-Anatomy has no
    // model of them: informational, not an error.
    let no_model = meshless_cards(&content);
    println!(
        "senza modello 3D (schede senza mesh, non è un errore): {}",
        no_model.len()
    );
    for k in &no_model {
        println!("  - {k}");
    }
    let problems = content.validate(Some(pack.mesh_count()));
    println!("validate: {} problem(s)", problems.len());
    for p in problems.iter().take(50) {
        println!("  - {p}");
    }
    // Decode every mesh once to prove the blobs are sound.
    let mut bad = 0usize;
    for m in 0..pack.mesh_count() as u32 {
        for lod in 0..toc[m as usize].lods.len() {
            if pack.load_mesh(m, lod).is_err() {
                bad += 1;
            }
        }
    }
    println!("mesh blobs failing to decode: {bad}");
    Ok(problems.is_empty() && bad == 0)
}

/// Keys of the muscle cards whose structures have neither geometry (own or
/// descendants') nor attachment zones: the "senza modello 3D" entries.
pub fn meshless_cards(content: &atlante_core::Content) -> Vec<String> {
    content
        .muscles
        .iter()
        .filter(|m| {
            let v = content.structures_by_key(&m.key);
            !v.is_empty()
                && v.iter()
                    .all(|s| s.attachments.is_empty() && content.mesh_descendants(s.id).is_empty())
        })
        .map(|m| m.key.clone())
        .collect()
}

#[cfg(test)]
mod tests {
    use super::*;
    use atlante_core::{Content, MuscleCard, Side, Structure, StructureId, System};

    fn st(id: u32, key: &str, mesh: Option<u32>, parent: Option<u32>) -> Structure {
        Structure {
            id: StructureId(id),
            key: key.into(),
            name_it: key.into(),
            name_la: String::new(),
            name_en: key.into(),
            system: System::Muscoli,
            side: Side::None,
            region: None,
            parent: parent.map(StructureId),
            layer: 0,
            mesh,
            attachments: Vec::new(),
            desc_it: None,
            desc_en: None,
            desc_source: None,
            desc_source_en: None,
            body: None,
        }
    }

    #[test]
    fn meshless_cards_are_listed_and_valid() {
        let card = |k: &str| MuscleCard {
            key: k.into(),
            name_it: k.into(),
            ..Default::default()
        };
        let c = Content {
            structures: vec![
                st(0, "biceps brachii", None, None),
                st(1, "long head of biceps brachii", Some(0), Some(0)),
                st(2, "psoas minor", None, None),
            ],
            muscles: vec![card("biceps brachii"), card("psoas minor")],
            ..Default::default()
        };
        assert_eq!(meshless_cards(&c), vec!["psoas minor".to_string()]);
        // A mesh-less card structure is not a validation problem.
        assert!(c.validate(Some(1)).is_empty());
    }
}

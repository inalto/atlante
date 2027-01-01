//! The `build` command: raw export + curated data -> `atlante.pack` and a
//! JSON report.

use crate::classify::{self, Landmarks};
use crate::fixes;
use crate::keys::{self, normalize_key};
use crate::layers::{self, Bvh, BLOCKER};
use crate::mesh;
use crate::meshless;
use crate::names_it;
use crate::raw::{self, RawObject, Wiki};
use crate::split;
use crate::ta2::Ta2;
use crate::text;
use crate::uv;
use anyhow::Context;
use atlante_core::curated;
use atlante_core::{
    Attachment, AttachmentKind, Body, Content, MeshData, PackWriter, Side, Structure, StructureId,
    System,
};
use rayon::prelude::*;
use serde_json::json;
use std::collections::{BTreeMap, HashMap, HashSet};
use std::path::PathBuf;
use std::time::Instant;

/// Triangle budgets (DESIGN.md §7) of what the male body shows. The parts of
/// the female body are decimated at the same ratio and come on top, so that
/// they take no detail from the others; only one body is drawn at a time.
pub const LOD0_BUDGET: usize = 3_000_000;
pub const LOD1_BUDGET: usize = 800_000;
/// Maximum simplification error relative to the mesh extent.
pub const LOD0_MAX_ERROR: f32 = 0.05;
pub const LOD1_MAX_ERROR: f32 = 0.12;
/// Fixed decimation ratio of the layer-test meshes: the LOD1 ratio of the
/// export before the split parts and the BodyParts3D kidneys were added
/// (0.0965), kept constant so that new geometry does not shift the
/// measured layers of unrelated structures.
pub const LAYER_MESH_RATIO: f64 = 0.096485;
/// Per-mesh floors (meshes at or below are untouched).
pub const LOD0_FLOOR: usize = 400;
pub const LOD1_FLOOR: usize = 60;
pub const ATTACH_LOD0_FLOOR: usize = 96;
pub const ATTACH_LOD1_FLOOR: usize = 48;
/// Max characters of the English fallback description.
pub const DESC_EN_MAX: usize = 350;

#[derive(Debug, Clone)]
pub struct BuildArgs {
    pub raw: PathBuf,
    /// Additional raw exports in the same contract (e.g. BodyParts3D imports).
    pub extra_raw: Vec<PathBuf>,
    pub curated: PathBuf,
    pub wikidata: PathBuf,
    pub ta2: PathBuf,
    pub out: PathBuf,
    pub report: PathBuf,
}

/// Budget weight of a system (share of the triangle budget per raw triangle).
fn system_weight(s: System) -> f32 {
    match s {
        System::Muscoli | System::Ossa => 1.0,
        System::Organi => 1.0,
        System::Legamenti => 0.6,
        System::Regioni => 0.4,
        System::Nervi | System::Arterie | System::Vene | System::Linfatico => 0.6,
    }
}
const ATTACH_WEIGHT: f32 = 0.35;

fn sys_name(s: Option<System>) -> &'static str {
    match s {
        Some(s) => s.name_it(),
        None => "Inserzioni (patch)",
    }
}

struct Processed {
    lods: [MeshData; 2],
    tissue: atlante_core::Tissue,
    /// Mesh used by the layer (peel depth) test, see [`LAYER_MESH_RATIO`].
    occ: MeshData,
    fix: mesh::OrientFix,
    raw_tris: usize,
    aabb_min: [f32; 3],
    aabb_max: [f32; 3],
}

fn log(t0: Instant, msg: impl AsRef<str>) {
    eprintln!("[{:7.1}s] {}", t0.elapsed().as_secs_f32(), msg.as_ref());
}

/// Z-Anatomy collections left out for licence reasons. Empty by the owner's
/// decision of 09/12/2026: the "Cranial nerves" collection is included again
/// and credited as Z-Anatomy's License.txt states ("Cranial Nerves and
/// Foramina", University of Dundee, CAHID, CC BY 4.0). Note: the model's own
/// page (sketchfab.com/3d-models/a9358ee7a6dd4ea18a3622114405a4c7) shows no
/// licence, so the CC BY 4.0 rests on Z-Anatomy's statement. To exclude the
/// collection again, put "Cranial nerves" back in this list.
pub const EXCLUDED_COLLECTIONS: &[&str] = &[];

fn excluded_for_licence(o: &RawObject) -> bool {
    o.collections
        .iter()
        .any(|c| EXCLUDED_COLLECTIONS.contains(&c.as_str()))
}

fn garbage_name(base: &str) -> bool {
    base.contains('?') || !base.chars().any(|c| c.is_alphabetic())
}

pub fn run(args: &BuildArgs) -> anyhow::Result<()> {
    let t0 = Instant::now();
    log(t0, format!("reading {}", args.raw.display()));
    let (mut manifest, mut raw_bytes) = raw::load_merged(&args.raw, &args.extra_raw)?;
    let objects_in_manifest = manifest.objects.len();
    let rules = fixes::load(&args.curated.join("corrections"))?;
    let fixed = fixes::apply(&rules, &mut manifest.objects)?;
    log(
        t0,
        format!("{} corrections on {fixed} objects", rules.len()),
    );
    // Export slips: lost collection paths, misfiled objects, left parts
    // parented to the right twin.
    let hierarchy_fixes = raw::fix_hierarchy(&mut manifest.objects);
    for l in &hierarchy_fixes {
        log(t0, format!("hierarchy fix: {l}"));
    }
    let second = raw::secondary_tissue(&args.raw, &manifest.objects, &raw_bytes)?;
    log(
        t0,
        format!("{} vertices of a secondary tissue", second.len()),
    );
    // Objects made of several loose parts that are separate structures.
    let split_report = split::apply(&mut manifest.objects, &mut raw_bytes)?;
    for (from, to) in &split_report.split {
        log(t0, format!("split {from} -> {}", to.join(", ")));
    }
    for (o, why) in &split_report.kept_whole {
        log(t0, format!("left whole {o}: {why}"));
    }
    let ta2 = Ta2::load(&args.ta2).with_context(|| format!("{}", args.ta2.display()))?;
    let wiki = Wiki::load(&args.wikidata, &ta2.key_by_id)
        .with_context(|| format!("wikidata in {}", args.wikidata.display()))?;
    let mut cur = curated::load_dir(&args.curated)
        .with_context(|| format!("curated in {}", args.curated.display()))?;
    log(
        t0,
        format!(
            "{} objects, {} TA2 names, {} wiki extracts, {} muscle cards, {} joints",
            objects_in_manifest,
            ta2.by_key.len(),
            wiki.by_key.len(),
            cur.muscles.len(),
            cur.kinesiology.joints.len()
        ),
    );

    // ------------------------------------------------ select objects
    let mut skipped_garbage = Vec::new();
    let mut skipped_no_system = Vec::new();
    let mut excluded_licence = Vec::new();
    let mut objs: Vec<(&RawObject, Option<System>)> = Vec::new();
    for o in &manifest.objects {
        if garbage_name(&o.base) {
            skipped_garbage.push(o.name.clone());
            continue;
        }
        if excluded_for_licence(o) {
            excluded_licence.push(o.name.clone());
            continue;
        }
        if o.is_attachment() {
            objs.push((o, None));
            continue;
        }
        let by_rule = || classify::system_for(&o.collections, o.material.as_deref(), &o.base);
        match o.set.system.or_else(by_rule) {
            Some(s) => objs.push((o, Some(s))),
            None => skipped_no_system.push(o.name.clone()),
        }
    }

    // ------------------------------------------------ budgets
    let spec = |lod: usize| -> Vec<(usize, f32, usize)> {
        objs.iter()
            .map(|(o, s)| {
                let (w, floor) = match s {
                    Some(s) => (system_weight(*s), [LOD0_FLOOR, LOD1_FLOOR][lod]),
                    None => (ATTACH_WEIGHT, [ATTACH_LOD0_FLOOR, ATTACH_LOD1_FLOOR][lod]),
                };
                (o.tcount as usize, w, floor)
            })
            .collect()
    };
    let targets = |lod: usize, budget: usize| {
        let all = spec(lod);
        let one_body: Vec<_> = objs
            .iter()
            .zip(&all)
            .filter(|((o, _), _)| o.set.body != Some(Body::Female))
            .map(|(_, x)| *x)
            .collect();
        let ratio = mesh::allocate_ratio(&one_body, budget).1;
        (mesh::targets_for_ratio(&all, ratio), ratio)
    };
    let (t_lod0, _) = targets(0, LOD0_BUDGET);
    let (t_lod1, lod1_ratio) = targets(1, LOD1_BUDGET);
    log(t0, format!("LOD1 ratio {lod1_ratio:.6}"));
    // Layer meshes: LOD1-like, but at a fixed ratio, so adding or splitting
    // objects elsewhere (which moves the LOD1 ratio) does not change the
    // peel depth of the others.
    let t_occ = mesh::targets_for_ratio(&spec(1), LAYER_MESH_RATIO);

    // ------------------------------------------------ meshes (parallel)
    log(t0, format!("decimating {} meshes", objs.len()));
    // Attachment patches by muscle: they tell where the fibres start and end.
    let mut ends: HashMap<(String, Option<String>), uv::Ends> = HashMap::new();
    for (o, _) in objs.iter().filter(|(o, _)| o.is_attachment()) {
        let Some(of) = &o.attach_of else { continue };
        let m = mesh::read_raw(&raw_bytes, o.offset, o.vcount, o.tcount)?;
        let e = ends.entry((normalize_key(of), o.side.clone())).or_default();
        let list = if o.kind == "attachment_origin" {
            &mut e.origin
        } else {
            &mut e.insertion
        };
        list.extend(
            m.positions
                .iter()
                .map(|p| atlante_core::glam::Vec3::from(*p)),
        );
    }
    let no_ends = uv::Ends::default();
    // The skin of each body meets the shared one and its own.
    let mut joints = [mesh::Joint::default(), mesh::Joint::default()];
    for (o, _) in objs.iter().filter(|(_, s)| *s == Some(System::Regioni)) {
        let mut m = mesh::read_raw(&raw_bytes, o.offset, o.vcount, o.tcount)?;
        if mesh::orient(&mut m).closed {
            mesh::shell_normals(&mut m);
            for (b, joint) in Body::ALL.into_iter().zip(&mut joints) {
                if o.set.body.is_none_or(|x| x == b) {
                    joint.add(&m);
                }
            }
        }
    }
    let processed: Vec<Processed> = objs
        .par_iter()
        .enumerate()
        .map(|(i, (o, sys))| -> anyhow::Result<Processed> {
            let mut m = mesh::read_raw(&raw_bytes, o.offset, o.vcount, o.tcount)
                .with_context(|| o.name.clone())?;
            let fix = mesh::orient(&mut m);
            if *sys == Some(System::Regioni) && fix.closed {
                mesh::shell_normals(&mut m);
                joints[(o.set.body == Some(Body::Female)) as usize].smooth(&mut m);
            }
            let mut l0 = mesh::decimate(&m, t_lod0[i], LOD0_MAX_ERROR);
            let mut l1 = mesh::decimate(&m, t_lod1[i].min(l0.triangles()), LOD1_MAX_ERROR);
            if l1.triangles() > l0.triangles() {
                l1 = l0.clone();
            }
            let occ = if t_occ[i] == t_lod1[i] {
                l1.clone()
            } else {
                mesh::decimate(&m, t_occ[i].min(l0.triangles()), LOD1_MAX_ERROR)
            };
            let tissue = classify::tissue_for(o, *sys);
            if sys.is_some() {
                let e = ends
                    .get(&(normalize_key(&o.base), o.side.clone()))
                    .unwrap_or(&no_ends);
                let layout = classify::fibre_layout(o, tissue);
                for l in [&mut l0, &mut l1] {
                    l.surface = uv::surface(l, tissue, layout, e, &second);
                }
            }
            let bb = atlante_core::Aabb::from_points(&l0.positions);
            Ok(Processed {
                raw_tris: m.triangles(),
                lods: [l0, l1],
                tissue,
                occ,
                fix,
                aabb_min: bb.min_array(),
                aabb_max: bb.max_array(),
            })
        })
        .collect::<anyhow::Result<_>>()?;
    drop(raw_bytes);
    log(t0, "meshes done");

    // ------------------------------------------------ structures
    let card_keys: HashSet<String> = cur.muscles.iter().map(|c| normalize_key(&c.key)).collect();
    let card_name: HashMap<String, String> = cur
        .muscles
        .iter()
        .map(|c| (normalize_key(&c.key), c.name_it.clone()))
        .collect();
    let mut known: HashSet<String> = card_keys.clone();
    for j in &cur.kinesiology.joints {
        known.extend(j.bones.iter().map(|b| normalize_key(b)));
        for m in &j.movements {
            known.extend(
                m.agonists
                    .iter()
                    .chain(&m.synergists)
                    .chain(&m.antagonists)
                    .map(|k| normalize_key(k)),
            );
        }
    }
    for (o, _) in &objs {
        if let Some(a) = &o.attach_of {
            known.insert(normalize_key(a));
        }
    }
    for (c, p) in keys::COMPOSITE {
        known.insert((*c).into());
        known.insert((*p).into());
    }

    let names = Names {
        ta2: &ta2,
        card_name: &card_name,
        wiki: &wiki,
        sources: Default::default(),
    };
    let mut structures: Vec<Structure> = Vec::new();
    // structure index of each non-attachment object (by objs index)
    let mut obj_struct: Vec<Option<usize>> = vec![None; objs.len()];
    let mut desc_it_count = 0usize;
    let mut desc_en_count = 0usize;
    for (i, (o, sys)) in objs.iter().enumerate() {
        let Some(sys) = *sys else { continue };
        let key = keys::canonical_key(&normalize_key(&o.base));
        // An aliased spelling takes its display base from the canonical key,
        // so no raw Z-Anatomy marker leaks into the English name.
        let base = if key == normalize_key(&o.base) {
            o.base.clone()
        } else {
            keys_display(&key)
        };
        let mut s = names.structure(structures.len() as u32, &key, &base, sys);
        s.side = Side::from_raw(o.side.as_deref());
        s.body = o.set.body;
        if let Some(n) = &o.name_it {
            names.replace_name(&mut s, n);
        }
        if let Some(n) = &o.name_la {
            s.name_la = n.clone();
        }
        if let Some(note) = o.note_it.as_deref().filter(|n| !n.trim().is_empty()) {
            if s.desc_it.is_none() {
                s.desc_it = Some(note.to_string());
                s.desc_source = o.note_source.clone();
            }
        }
        if let Some(d) = &o.set.desc_it {
            s.desc_it = Some(d.clone());
            s.desc_source = o.set.desc_source.clone().or(o.note_source.clone());
        }
        if let Some(r) = &o.set.region {
            anyhow::ensure!(
                classify::REGIONS.contains(&r.as_str()),
                "{}: region {r}",
                o.name
            );
        }
        s.region = o
            .set
            .region
            .clone()
            .or_else(|| classify::region_from_tags(&o.regions).map(str::to_string));
        if s.desc_en.is_none() {
            if let Some((d, url)) = o
                .definition
                .as_deref()
                .and_then(|d| text::definition_summary(d, DESC_EN_MAX))
            {
                s.desc_en = Some(text::clean_wiki_artifacts(&d));
                s.desc_source_en = Some(wikipedia_en(url.as_deref()));
            }
        }
        desc_it_count += s.desc_it.is_some() as usize;
        desc_en_count += s.desc_en.is_some() as usize;
        obj_struct[i] = Some(structures.len());
        structures.push(s);
    }
    let n_mesh_structures = structures.len();

    // Landmarks and geometric regions.
    let landmarks = measure_landmarks(&objs, &obj_struct, &structures, &processed);
    let mut region_geo = 0usize;
    for (i, si) in obj_struct.iter().enumerate() {
        let Some(si) = *si else { continue };
        if structures[si].region.is_none() {
            let p = &processed[i];
            let c = [
                0.5 * (p.aabb_min[0] + p.aabb_max[0]),
                0.5 * (p.aabb_min[1] + p.aabb_max[1]),
                0.5 * (p.aabb_min[2] + p.aabb_max[2]),
            ];
            structures[si].region = Some(landmarks.region_of(c).to_string());
            region_geo += 1;
        }
    }

    // ------------------------------------------------ groups
    let mut index: HashMap<(String, Side), usize> = HashMap::new();
    for (i, s) in structures.iter().enumerate() {
        index.entry((s.key.clone(), s.side)).or_insert(i);
    }
    let mut groups_created: BTreeMap<String, usize> = BTreeMap::new();
    for (i, (o, sys)) in objs.iter().enumerate() {
        let (Some(sys), Some(si)) = (*sys, obj_struct[i]) else {
            continue;
        };
        let key = structures[si].key.clone();
        let named = o.group.as_deref().map(normalize_key);
        let Some(pk) = named.or_else(|| keys::parent_key(&key, sys, &o.collections, &known)) else {
            continue;
        };
        let gi = get_or_create_group(
            &pk,
            si,
            &mut structures,
            &mut index,
            &names,
            &mut groups_created,
            0,
        );
        if gi != si {
            structures[si].parent = Some(StructureId(gi as u32));
        }
    }

    // Blender parent hierarchy (artery branches, ...) where no group applies.
    let by_name: HashMap<&str, usize> = objs
        .iter()
        .enumerate()
        .filter_map(|(i, (o, _))| obj_struct[i].map(|s| (o.name.as_str(), s)))
        .collect();
    let mut blender_parents = 0usize;
    for (i, (o, _)) in objs.iter().enumerate() {
        let Some(si) = obj_struct[i] else { continue };
        if structures[si].parent.is_some() {
            continue;
        }
        let Some(&pi) = o.parent.as_deref().and_then(|p| by_name.get(p)) else {
            continue;
        };
        if pi != si && !is_ancestor(&structures, si, pi) {
            structures[si].parent = Some(StructureId(pi as u32));
            blender_parents += 1;
        }
    }

    // Whole organs Z-Anatomy models only as parts (heart = chambers,
    // valves...; brain = gyri, nuclei, brainstem...): side-less mesh-less
    // groups over the parts that have no parent yet, so search finds them.
    let mut organ_links: BTreeMap<&'static str, usize> = BTreeMap::new();
    for (i, (o, _)) in objs.iter().enumerate() {
        let Some(si) = obj_struct[i] else { continue };
        if structures[si].parent.is_some() {
            continue;
        }
        let Some(&(_, gkey, _)) = o
            .collections
            .iter()
            .rev()
            .find_map(|c| ORGAN_GROUPS.iter().find(|g| g.0 == c.as_str()))
        else {
            continue;
        };
        let gi = organ_group(gkey, si, &mut structures, &mut index, &names);
        if gi != si && !is_ancestor(&structures, si, gi) {
            structures[si].parent = Some(StructureId(gi as u32));
            *organ_links.entry(gkey).or_insert(0) += 1;
        }
    }

    // A split object's definition describes the whole group: give it to the
    // mesh-less group that keeps the original key.
    for (base, def) in &split_report.group_definitions {
        let key = keys::canonical_key(&normalize_key(base));
        let Some((d, url)) = text::definition_summary(def, DESC_EN_MAX) else {
            continue;
        };
        for s in structures[n_mesh_structures..]
            .iter_mut()
            .filter(|s| s.key == key && s.desc_en.is_none())
        {
            s.desc_en = Some(text::clean_wiki_artifacts(&d));
            s.desc_source_en = Some(wikipedia_en(url.as_deref()));
        }
    }

    // ------------------------------------------------ attachments
    let mut attach_unmatched: BTreeMap<String, usize> = BTreeMap::new();
    let mut attach_ok = 0usize;
    // (object index, structure index, kind)
    let mut attach_of_obj: Vec<(usize, usize, AttachmentKind)> = Vec::new();
    for (i, (o, sys)) in objs.iter().enumerate() {
        if sys.is_some() {
            continue;
        }
        let Some(a) = &o.attach_of else { continue };
        let key = normalize_key(a);
        let side = Side::from_raw(o.side.as_deref());
        let kind = if o.kind == "attachment_origin" {
            AttachmentKind::Origin
        } else {
            AttachmentKind::Insertion
        };
        let target = index
            .get(&(key.clone(), side))
            .or_else(|| index.get(&(key.clone(), Side::None)))
            .copied();
        let ti = match target {
            Some(t) => {
                attach_ok += 1;
                t
            }
            None => {
                *attach_unmatched.entry(a.clone()).or_insert(0) += 1;
                // Mesh-less holder so the zone stays selectable.
                let mut s = names.structure(structures.len() as u32, &key, a, System::Muscoli);
                s.side = side;
                let p = &processed[i];
                let c = [
                    0.5 * (p.aabb_min[0] + p.aabb_max[0]),
                    0.5 * (p.aabb_min[1] + p.aabb_max[1]),
                    0.5 * (p.aabb_min[2] + p.aabb_max[2]),
                ];
                s.region = Some(landmarks.region_of(c).to_string());
                let ni = structures.len();
                index.insert((key, side), ni);
                structures.push(s);
                ni
            }
        };
        attach_of_obj.push((i, ti, kind));
    }

    // ------------------------------------------------ layers
    log(t0, "computing layers");
    // Parts split out of one Z-Anatomy object occlude as that one object (a
    // ray through the four dorsal interossei crosses one muscle layer, as it
    // did before the split), so the split does not deepen its neighbours.
    let mut split_owner: HashMap<(String, Side), u32> = HashMap::new();
    let occluder_id = |si: usize, split_owner: &mut HashMap<(String, Side), u32>| -> u32 {
        match split::parent_of(&structures[si].key) {
            Some(pk) => *split_owner
                .entry((pk, structures[si].side))
                .or_insert(si as u32),
            None => si as u32,
        }
    };
    let mut occluders: Vec<(u32, &MeshData)> = Vec::new();
    for (i, (_, sys)) in objs.iter().enumerate() {
        let Some(si) = obj_struct[i] else { continue };
        match sys {
            Some(System::Muscoli) if keys::is_contractile(&structures[si].key) => {
                occluders.push((occluder_id(si, &mut split_owner), &processed[i].occ))
            }
            Some(System::Ossa) => occluders.push((BLOCKER, &processed[i].occ)),
            _ => {}
        }
    }
    let bvh = Bvh::build(&occluders);
    // What the other body has does not cover this one's; the shared
    // structures count the male one, as they did before there were two.
    let absent = Body::ALL.map(|b| -> HashSet<u32> {
        structures
            .iter()
            .enumerate()
            .filter(|(_, s)| s.body == Some(b.other()))
            .map(|(i, _)| i as u32)
            .collect()
    });
    let depth: Vec<(usize, u8)> = objs
        .par_iter()
        .enumerate()
        .filter_map(|(i, (_, sys))| {
            let si = obj_struct[i]?;
            let m = &processed[i].occ;
            let absent = &absent[(structures[si].body == Some(Body::Female)) as usize];
            let d = match (*sys)? {
                System::Muscoli => {
                    let own = keys::is_contractile(&structures[si].key).then(|| {
                        split::parent_of(&structures[si].key)
                            .and_then(|pk| split_owner.get(&(pk, structures[si].side)).copied())
                            .unwrap_or(si as u32)
                    });
                    layers::depth_of(&bvh, m, own, true, absent)
                }
                System::Regioni | System::Ossa | System::Legamenti => 0,
                _ => layers::depth_of(&bvh, m, None, false, absent),
            };
            Some((si, d))
        })
        .collect();
    drop(bvh);
    for (si, d) in depth {
        structures[si].layer = d;
    }
    // Heads/parts of one muscle peel together; known superficial/deep
    // pairs are ordered (gluteus maximus over medius over minimus, ...).
    // Left and right copies peel together (all systems).
    let layer_fixes = layers::mirror_layers(&mut structures[..n_mesh_structures])
        + layers::refine_muscle_layers(&mut structures[..n_mesh_structures]);
    let max_muscle = structures[..n_mesh_structures]
        .iter()
        .filter(|s| s.system == System::Muscoli)
        .map(|s| s.layer)
        .max()
        .unwrap_or(0);
    for s in &mut structures[..n_mesh_structures] {
        if matches!(s.system, System::Ossa | System::Legamenti) {
            s.layer = max_muscle + 1;
        }
    }
    // Groups and holders: min over (mesh) descendants.
    let mut group_layer: Vec<u8> = vec![u8::MAX; structures.len()];
    for (si, s) in structures.iter().enumerate().take(n_mesh_structures) {
        let mut cur = s.parent;
        let mut steps = 0;
        while let Some(p) = cur {
            let p = p.0 as usize;
            if p < n_mesh_structures || steps > 16 {
                break;
            }
            group_layer[p] = group_layer[p].min(structures[si].layer);
            cur = structures[p].parent;
            steps += 1;
        }
    }
    for (i, s) in structures.iter_mut().enumerate().skip(n_mesh_structures) {
        s.layer = if group_layer[i] == u8::MAX {
            0
        } else {
            group_layer[i]
        };
    }
    // A group whose parts are all of one body is of that body.
    let mut again = true;
    while again {
        again = false;
        for i in n_mesh_structures..structures.len() {
            let id = Some(StructureId(i as u32));
            let mut of = structures.iter().filter(|c| c.parent == id).map(|c| c.body);
            let first = of.next().flatten();
            if structures[i].body.is_none() && first.is_some() && of.all(|b| b == first) {
                structures[i].body = first;
                again = true;
            }
        }
    }
    // Groups inherit region from a child when missing.
    for i in n_mesh_structures..structures.len() {
        if structures[i].region.is_none() {
            let r = structures
                .iter()
                .find(|c| c.parent == Some(StructureId(i as u32)) && c.region.is_some())
                .and_then(|c| c.region.clone());
            structures[i].region = r;
        }
        // Skin, fat and marrow of the whole body belong to no region.
        if keys::REGIONLESS_WHOLE_BODY.contains(&structures[i].key.as_str()) {
            structures[i].region = None;
        }
    }

    // ------------------------------------------------ muscles without a model
    // Every muscle key the curated data refers to gets a structure; those
    // Z-Anatomy does not model become mesh-less, childless entries.
    let present: HashSet<String> = structures.iter().map(|s| s.key.clone()).collect();
    let mut referenced: Vec<String> = cur.muscles.iter().map(|c| normalize_key(&c.key)).collect();
    for c in &cur.muscles {
        referenced.extend(c.antagonists.iter().map(|a| normalize_key(a)));
    }
    for j in &cur.kinesiology.joints {
        for m in &j.movements {
            referenced.extend(
                m.agonists
                    .iter()
                    .chain(&m.synergists)
                    .chain(&m.antagonists)
                    .map(|k| normalize_key(k)),
            );
        }
    }
    let mut meshless_keys: Vec<String> = Vec::new();
    for key in referenced {
        if present.contains(&key) || meshless_keys.contains(&key) {
            continue;
        }
        let mut s = names.structure(structures.len() as u32, &key, &key, System::Muscoli);
        s.region = meshless::region_of(&key).map(str::to_string);
        structures.push(s);
        meshless_keys.push(key);
    }

    // ------------------------------------------------ meshes into the pack
    log(t0, "encoding pack");
    let mut writer = PackWriter::new();
    let mut tri_totals: BTreeMap<&'static str, [usize; 3]> = BTreeMap::new();
    let mut mesh_totals = [0usize; 3];
    let mut fixes = (0usize, 0usize, 0usize);
    let mut fixed_names: Vec<String> = Vec::new();
    let mut attach_by_obj: HashMap<usize, (usize, AttachmentKind)> = HashMap::new();
    for &(oi, ti, k) in &attach_of_obj {
        attach_by_obj.insert(oi, (ti, k));
    }
    for (i, (_, sys)) in objs.iter().enumerate() {
        let p = &processed[i];
        let idx = writer.add_mesh_of(&p.lods, Some(p.tissue))?;
        let e = tri_totals.entry(sys_name(*sys)).or_insert([0; 3]);
        e[0] += p.raw_tris;
        e[1] += p.lods[0].triangles();
        e[2] += p.lods[1].triangles();
        mesh_totals[0] += p.raw_tris;
        mesh_totals[1] += p.lods[0].triangles();
        mesh_totals[2] += p.lods[1].triangles();
        fixes.0 += p.fix.winding_flipped as usize;
        fixes.1 += p.fix.inverted as usize;
        fixes.2 += p.fix.closed as usize;
        if p.fix.inverted || p.fix.winding_flipped {
            fixed_names.push(objs[i].0.name.clone());
        }
        if let Some(si) = obj_struct[i] {
            structures[si].mesh = Some(idx);
        } else if let Some(&(ti, kind)) = attach_by_obj.get(&i) {
            structures[ti]
                .attachments
                .push(Attachment { kind, mesh: idx });
        }
    }

    // ------------------------------------------------ curated content
    let notes = std::mem::take(&mut cur.descriptions);
    let mut content = Content {
        structures,
        ..Default::default()
    };
    cur.apply_to(&mut content);
    let curated_desc = apply_descriptions(&mut content.structures, &notes);
    normalise_curated(&mut content);
    // The app already explains "Senza modello 3D" under the card's chips;
    // the note is not repeated in `notes_it` (it would show twice).
    for card in &mut content.muscles {
        if meshless_keys.contains(&card.key) {
            card.notes_it = meshless::without_note(card.notes_it.as_deref());
        }
    }
    let joins = join_report(&content);
    let problems = content.validate(Some(writer.mesh_count()));
    writer.set_content(content);
    let content = writer.content_mut().clone();

    if let Some(dir) = args.out.parent() {
        std::fs::create_dir_all(dir)?;
    }
    let bytes = writer.to_bytes()?;
    std::fs::write(&args.out, &bytes).with_context(|| format!("{}", args.out.display()))?;
    log(
        t0,
        format!(
            "wrote {} ({:.1} MiB)",
            args.out.display(),
            bytes.len() as f64 / 1048576.0
        ),
    );

    // ------------------------------------------------ report
    let pack = atlante_core::Pack::from_vec(bytes.clone())?;
    let section_sizes: BTreeMap<String, serde_json::Value> = pack
        .sections()
        .iter()
        .map(|s| {
            (
                s.tag_str().trim().to_string(),
                json!({"bytes": s.len, "raw_bytes": s.raw_len}),
            )
        })
        .collect();
    let mut per_system: BTreeMap<&'static str, usize> = BTreeMap::new();
    let mut groups_per_system: BTreeMap<&'static str, usize> = BTreeMap::new();
    for s in &content.structures {
        *per_system.entry(s.system.name_it()).or_insert(0) += 1;
        if s.mesh.is_none() {
            *groups_per_system.entry(s.system.name_it()).or_insert(0) += 1;
        }
    }
    let mut regions: BTreeMap<String, usize> = BTreeMap::new();
    for s in &content.structures {
        *regions
            .entry(s.region.clone().unwrap_or_else(|| "(none)".into()))
            .or_insert(0) += 1;
    }
    let mut layer_hist: BTreeMap<String, BTreeMap<u8, usize>> = BTreeMap::new();
    for s in &content.structures {
        if s.mesh.is_some() {
            *layer_hist
                .entry(s.system.name_it().to_string())
                .or_default()
                .entry(s.layer)
                .or_insert(0) += 1;
        }
    }
    let lods_per_system: BTreeMap<&str, serde_json::Value> = tri_totals
        .iter()
        .map(|(k, v)| (*k, json!({"raw": v[0], "lod0": v[1], "lod1": v[2]})))
        .collect();
    let elapsed = t0.elapsed().as_secs_f64();
    let report = json!({
        "pack": args.out.display().to_string(),
        "pack_bytes": bytes.len(),
        "sections": section_sizes,
        "build_seconds": (elapsed * 10.0).round() / 10.0,
        "objects_in_manifest": objects_in_manifest,
        "extra_raw": args.extra_raw.iter().map(|p| p.display().to_string()).collect::<Vec<_>>(),
        "split": &split_report,
        "hierarchy_fixes": &hierarchy_fixes,
        "curated_descriptions": curated_desc,
        "organ_groups": organ_links,
        "skipped_garbage_names": skipped_garbage,
        "excluded_licence": excluded_licence,
        "skipped_no_system": skipped_no_system,
        "structures": content.structures.len(),
        "structures_with_mesh": n_mesh_structures,
        "structures_per_system": per_system,
        "meshless_structures_per_system": groups_per_system,
        "groups_created": groups_created.len(),
        "group_keys": groups_created.keys().collect::<Vec<_>>(),
        "blender_parent_links": blender_parents,
        "regions": regions,
        "regions_from_geometry": region_geo,
        "landmarks": format!("{landmarks:?}"),
        "attachments_matched": attach_ok,
        "attachments_without_structure": attach_unmatched,
        "descriptions": {
            "desc_it": content.structures.iter().filter(|s| s.desc_it.is_some()).count(),
            "desc_en": content.structures.iter().filter(|s| s.desc_en.is_some()).count(),
            "desc_it_on_mesh_objects": desc_it_count,
            "desc_en_on_mesh_objects": desc_en_count,
        },
        "meshes": writer.mesh_count(),
        "triangles": {"raw": mesh_totals[0], "lod0": mesh_totals[1], "lod1": mesh_totals[2]},
        "triangles_per_system": lods_per_system,
        "orientation": {"winding_flipped": fixes.0, "inside_out_fixed": fixes.1, "closed_meshes": fixes.2, "fixed_objects": fixed_names},
        "layers_per_system": layer_hist,
        "max_muscle_layer": max_muscle,
        "layer_fixes": layer_fixes,
        "meshless_muscles": meshless_keys,
        "names_it": name_report(&names),
        "joins": joins,
        "validate_problems": problems,
    });
    if let Some(dir) = args.report.parent() {
        std::fs::create_dir_all(dir)?;
    }
    std::fs::write(&args.report, serde_json::to_string_pretty(&report)?)?;
    log(t0, format!("report: {}", args.report.display()));
    print_summary(&report);
    Ok(())
}

/// Counts of `name_it` origins per system, plus the names still in English.
fn name_report(names: &Names) -> serde_json::Value {
    let src = names.sources.borrow();
    let mut out = serde_json::Map::new();
    for (k, v) in src.iter() {
        let mut per_system: BTreeMap<&str, usize> = BTreeMap::new();
        for (_, sys) in v {
            *per_system.entry(sys).or_insert(0) += 1;
        }
        out.insert(
            k.label().into(),
            json!({"structures": v.len(), "per_system": per_system}),
        );
    }
    for k in [
        NameSource::English,
        NameSource::Latin,
        NameSource::Translated,
    ] {
        let mut list: Vec<String> = src
            .get(&k)
            .map(|v| v.iter().map(|(n, s)| format!("{s}: {n}")).collect())
            .unwrap_or_default();
        list.sort();
        list.dedup();
        out.insert(format!("{}_names", k.label()), json!(list));
    }
    serde_json::Value::Object(out)
}

fn print_summary(r: &serde_json::Value) {
    eprintln!("structures per system: {}", r["structures_per_system"]);
    eprintln!("triangles: {}", r["triangles"]);
    eprintln!("triangles per system: {}", r["triangles_per_system"]);
    eprintln!(
        "joins: {}",
        serde_json::to_string(&r["joins"]["summary"]).unwrap_or_default()
    );
    eprintln!(
        "muscles without a 3D model: {}",
        r["meshless_muscles"].as_array().map_or(0, |a| a.len())
    );
    eprintln!(
        "name_it still in English: {}",
        r["names_it"]["english_fallback"]["structures"]
            .as_u64()
            .unwrap_or(0)
    );
    eprintln!(
        "validate problems: {}",
        r["validate_problems"].as_array().map_or(0, |a| a.len())
    );
    eprintln!("pack bytes: {}", r["pack_bytes"]);
}

struct Names<'a> {
    ta2: &'a Ta2,
    card_name: &'a HashMap<String, String>,
    wiki: &'a Wiki,
    /// Where each structure's Italian name came from: one `(name, system)`
    /// per created structure, for the report.
    sources: std::cell::RefCell<BTreeMap<NameSource, Vec<(String, &'static str)>>>,
}

/// Origin of a structure's `name_it` (report statistics).
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum NameSource {
    Card,
    Split,
    Export,
    Ta2,
    Translated,
    Latin,
    English,
}

impl NameSource {
    fn label(self) -> &'static str {
        match self {
            NameSource::Card => "card",
            NameSource::Split => "split_table",
            NameSource::Export => "raw_export",
            NameSource::Ta2 => "ta2_italian",
            NameSource::Translated => "translated",
            NameSource::Latin => "latin_fallback",
            NameSource::English => "english_fallback",
        }
    }
}

impl Names<'_> {
    /// Gives a new structure the Italian name written in the raw export, and
    /// moves its entry in the statistics accordingly.
    fn replace_name(&self, s: &mut Structure, name_it: &str) {
        let system = s.system.name_it();
        let mut src = self.sources.borrow_mut();
        for list in src.values_mut() {
            if let Some(i) = list
                .iter()
                .rposition(|(n, sy)| *n == s.name_it && *sy == system)
            {
                list.remove(i);
                break;
            }
        }
        src.entry(NameSource::Export)
            .or_default()
            .push((name_it.to_string(), system));
        s.name_it = name_it.to_string();
    }

    /// New structure with names filled from curated cards / TA2 / the
    /// translation tables / Latin / English (in that order).
    fn structure(&self, id: u32, key: &str, base: &str, system: System) -> Structure {
        if let Some(p) = split::part_names(key) {
            self.sources
                .borrow_mut()
                .entry(NameSource::Split)
                .or_default()
                .push((p.it.to_string(), system.name_it()));
            let mut s = self.structure_with(id, key, system, p.it.into(), p.la.into(), p.en.into());
            if let Some((d, src)) = self.wiki.desc(key).filter(|_| system == System::Muscoli) {
                s.desc_it = Some(d);
                s.desc_source = Some(src);
            }
            return s;
        }
        let t = self.ta2.get(key);
        let name_en = t
            .map(|e| names_it::clean_en(&e.english))
            .unwrap_or_else(|| names_it::clean_en(&text::readable_en(base)));
        let name_la = names_it::latin_of(key)
            .map(str::to_string)
            .or_else(|| t.map(|e| names_it::fix_it(&e.latin)))
            .unwrap_or_default();
        let ta2_it = t.map(|e| e.italian.trim()).filter(|s| !s.is_empty());
        let (name_it, src) = match (self.card_name.get(key), ta2_it) {
            (Some(c), _) if system == System::Muscoli => (text::capitalise(c), NameSource::Card),
            (_, Some(it)) if system == System::Muscoli => (
                names_it::fix_it(&text::strip_muscolo(&names_it::fix_it(it))),
                NameSource::Ta2,
            ),
            (_, Some(it)) => (names_it::fix_it(it), NameSource::Ta2),
            _ => match names_it::italian_fallback(base)
                .or_else(|| names_it::italian_fallback(&name_en))
            {
                Some(it) => (it, NameSource::Translated),
                None if !name_la.is_empty() && !name_la.eq_ignore_ascii_case(&name_en) => {
                    (name_la.clone(), NameSource::Latin)
                }
                None => (
                    text::readable_en(&names_it::clean_en(base)),
                    NameSource::English,
                ),
            },
        };
        self.sources
            .borrow_mut()
            .entry(src)
            .or_default()
            .push((name_it.clone(), system.name_it()));
        let (desc_it, desc_source) = match self.wiki.desc(key) {
            Some((d, src)) if system == System::Muscoli => (Some(d), Some(src)),
            _ => (None, None),
        };
        let mut s = self.structure_with(
            id,
            key,
            system,
            name_it,
            name_la,
            text::capitalise(&name_en),
        );
        s.desc_it = desc_it;
        s.desc_source = desc_source;
        s
    }

    fn structure_with(
        &self,
        id: u32,
        key: &str,
        system: System,
        name_it: String,
        name_la: String,
        name_en: String,
    ) -> Structure {
        Structure {
            id: StructureId(id),
            key: key.to_string(),
            name_it,
            name_la,
            name_en,
            system,
            side: Side::None,
            region: None,
            parent: None,
            layer: 0,
            mesh: None,
            attachments: Vec::new(),
            desc_it: None,
            desc_en: None,
            desc_source: None,
            desc_source_en: None,
            body: None,
        }
    }
}

/// Organ wholes: collection name -> (collection, group key, parent group key).
pub const ORGAN_GROUPS: &[(&str, &str, Option<&str>)] = &[
    ("Heart", "heart", None),
    ("Cerebrum", "cerebrum", Some("brain")),
    ("Cerebellum", "cerebellum", Some("brain")),
    ("Brainstem", "brainstem", Some("brain")),
    ("Brain", "brain", None),
];

/// Side-less organ group `key` (created on first use, chained to its parent
/// organ group); `child` gives system and region.
fn organ_group(
    key: &str,
    child: usize,
    structures: &mut Vec<Structure>,
    index: &mut HashMap<(String, Side), usize>,
    names: &Names,
) -> usize {
    if let Some(&i) = index.get(&(key.to_string(), Side::None)) {
        return i;
    }
    let mut g = names.structure(
        structures.len() as u32,
        key,
        &keys_display(key),
        structures[child].system,
    );
    if key == "brainstem" {
        // TA2 row has a typo ("Trucus encephali").
        g.name_la = "Truncus encephali".into();
    }
    g.region = structures[child].region.clone();
    let gi = structures.len();
    structures.push(g);
    index.insert((key.to_string(), Side::None), gi);
    let parent = ORGAN_GROUPS.iter().find(|o| o.1 == key).and_then(|o| o.2);
    if let Some(pk) = parent {
        let pi = organ_group(pk, gi, structures, index, names);
        structures[gi].parent = Some(StructureId(pi as u32));
    }
    gi
}

/// Structure for (`key`, side of `child`): an existing one, or a new
/// mesh-less group chained to its own parent group.
fn get_or_create_group(
    key: &str,
    child: usize,
    structures: &mut Vec<Structure>,
    index: &mut HashMap<(String, Side), usize>,
    names: &Names,
    created: &mut BTreeMap<String, usize>,
    depth: usize,
) -> usize {
    let side = keys::group_side(key, structures[child].side);
    if let Some(&i) = index.get(&(key.to_string(), side)) {
        return i;
    }
    let base = keys_display(key);
    let mut g = names.structure(
        structures.len() as u32,
        key,
        &base,
        structures[child].system,
    );
    g.side = side;
    if key == "larynx" {
        // Named after its first part, a cartilage.
        g.system = System::Organi;
    }
    g.region = structures[child].region.clone();
    let gi = structures.len();
    structures.push(g);
    index.insert((key.to_string(), side), gi);
    *created.entry(key.to_string()).or_insert(0) += 1;
    if depth < 8 {
        if let Some(pk) = keys::group_parent_key(key) {
            let pi = get_or_create_group(&pk, gi, structures, index, names, created, depth + 1);
            if pi != gi && !is_ancestor(structures, gi, pi) {
                structures[gi].parent = Some(StructureId(pi as u32));
            }
        }
    }
    gi
}

fn keys_display(key: &str) -> String {
    text::capitalise(key)
}

/// True if `a` is `b` or an ancestor of `b`.
fn is_ancestor(structures: &[Structure], a: usize, b: usize) -> bool {
    let mut cur = Some(b);
    let mut steps = 0;
    while let Some(c) = cur {
        if c == a {
            return true;
        }
        steps += 1;
        if steps > structures.len() {
            return true; // cycle: refuse
        }
        cur = structures[c].parent.map(|p| p.0 as usize);
    }
    false
}

type BoxMinMax = ([f32; 3], [f32; 3]);

fn measure_landmarks(
    objs: &[(&RawObject, Option<System>)],
    obj_struct: &[Option<usize>],
    structures: &[Structure],
    processed: &[Processed],
) -> Landmarks {
    let mut top = f32::NEG_INFINITY;
    let mut bbs: HashMap<String, Vec<BoxMinMax>> = HashMap::new();
    for (i, (_, sys)) in objs.iter().enumerate() {
        let p = &processed[i];
        if p.lods[0].positions.is_empty() {
            continue;
        }
        top = top.max(p.aabb_max[1]);
        if *sys == Some(System::Ossa) {
            if let Some(si) = obj_struct[i] {
                bbs.entry(structures[si].key.clone())
                    .or_default()
                    .push((p.aabb_min, p.aabb_max));
            }
        }
    }
    let mut l = Landmarks::default_for_height(if top.is_finite() { top } else { 1.75 });
    let get = |k: &str| bbs.get(k).filter(|v| !v.is_empty());
    let centre = |v: &Vec<BoxMinMax>, a: usize| {
        v.iter().map(|(mn, mx)| 0.5 * (mn[a] + mx[a])).sum::<f32>() / v.len() as f32
    };
    if let Some(v) = get("atlas (c1)") {
        l.head_neck_y = centre(v, 1);
    }
    if let Some(v) = get("manubrium of sternum") {
        l.neck_thorax_y = v.iter().map(|b| b.1[1]).fold(f32::NEG_INFINITY, f32::max);
    }
    if let Some(v) = get("xiphoid process") {
        l.thorax_abdomen_y = centre(v, 1);
    }
    if let Some(v) = get("hip bone") {
        l.abdomen_pelvis_y = v.iter().map(|b| b.1[1]).fold(f32::NEG_INFINITY, f32::max);
        l.pelvis_limb_y = v.iter().map(|b| b.0[1]).fold(f32::INFINITY, f32::min);
    }
    let ribs: Vec<f32> = bbs
        .iter()
        .filter(|(k, _)| keys::bone_set(k).as_deref() == Some("ribs"))
        .flat_map(|(_, v)| v.iter().map(|(mn, mx)| mn[0].abs().max(mx[0].abs())))
        .collect();
    if !ribs.is_empty() {
        l.trunk_half_width = ribs.iter().copied().fold(0.0, f32::max);
    }
    let tv: Vec<f32> = bbs
        .iter()
        .filter(|(k, _)| keys::bone_set(k).as_deref() == Some("thoracic vertebrae"))
        .flat_map(|(_, v)| v.iter().map(|(mn, mx)| 0.5 * (mn[2] + mx[2])))
        .collect();
    if !tv.is_empty() {
        l.spine_z = tv.iter().sum::<f32>() / tv.len() as f32;
    }
    l
}

fn norm_list(v: &mut Vec<String>) {
    let mut seen = HashSet::new();
    let out: Vec<String> = v
        .iter()
        .map(|k| normalize_key(k))
        .filter(|k| seen.insert(k.clone()))
        .collect();
    *v = out;
}

/// Applies the key normalisation to every curated key.
pub fn normalise_curated(c: &mut Content) {
    for m in &mut c.muscles {
        m.key = normalize_key(&m.key);
        norm_list(&mut m.antagonists);
    }
    for j in &mut c.joints {
        norm_list(&mut j.bones);
        norm_list(&mut j.ligaments);
        for mv in &mut j.movements {
            norm_list(&mut mv.agonists);
            norm_list(&mut mv.synergists);
            norm_list(&mut mv.antagonists);
        }
    }
}

/// Join statistics between curated data and structures.
pub fn join_report(c: &Content) -> serde_json::Value {
    let keys: HashSet<&str> = c.structures.iter().map(|s| s.key.as_str()).collect();
    let cards_unmatched: Vec<&str> = c
        .muscles
        .iter()
        .map(|m| m.key.as_str())
        .filter(|k| !keys.contains(k))
        .collect();
    let mut antagonists_unmatched: Vec<String> = Vec::new();
    for m in &c.muscles {
        for a in &m.antagonists {
            if !keys.contains(a.as_str()) {
                antagonists_unmatched.push(format!("{} -> {a}", m.key));
            }
        }
    }
    let mut movements = 0usize;
    let mut movements_ok = 0usize;
    let mut movement_keys = HashSet::new();
    let mut movement_unmatched = std::collections::BTreeSet::new();
    let mut bones_unmatched = std::collections::BTreeSet::new();
    let mut ligaments = 0usize;
    let mut ligaments_unmatched = std::collections::BTreeSet::new();
    for j in &c.joints {
        for l in &j.ligaments {
            ligaments += 1;
            if !keys.contains(l.as_str()) {
                ligaments_unmatched.insert(l.clone());
            }
        }
        for b in &j.bones {
            if !keys.contains(b.as_str()) {
                bones_unmatched.insert(b.clone());
            }
        }
        for mv in &j.movements {
            movements += 1;
            let mut ok = true;
            for k in mv
                .agonists
                .iter()
                .chain(&mv.synergists)
                .chain(&mv.antagonists)
            {
                movement_keys.insert(k.clone());
                if !keys.contains(k.as_str()) {
                    ok = false;
                    movement_unmatched.insert(k.clone());
                }
            }
            movements_ok += ok as usize;
        }
    }
    // Muscle meshes whose card / movements are reachable via the parent chain.
    let mut muscle_meshes = 0usize;
    let mut with_card = 0usize;
    let mut with_movements = 0usize;
    let mut contractile_meshes = 0usize;
    let mut contractile_with_card = 0usize;
    for s in &c.structures {
        if s.system != System::Muscoli || s.mesh.is_none() {
            continue;
        }
        muscle_meshes += 1;
        let card = c.muscle_card_for(s.id).is_some();
        with_card += card as usize;
        with_movements += (!c.movements_for_structure(s.id).is_empty()) as usize;
        if keys::is_contractile(&s.key) {
            contractile_meshes += 1;
            contractile_with_card += card as usize;
        }
    }
    let cards_with_structure = c.muscles.len() - cards_unmatched.len();
    let no_model = |k: &str| -> bool {
        let v = c.structures_by_key(k);
        !v.is_empty()
            && v.iter()
                .all(|s| s.attachments.is_empty() && c.mesh_descendants(s.id).is_empty())
    };
    let cards_without_model: Vec<&str> = c
        .muscles
        .iter()
        .map(|m| m.key.as_str())
        .filter(|k| no_model(k))
        .collect();
    let mut movement_keys_without_model: Vec<&String> =
        movement_keys.iter().filter(|k| no_model(k)).collect();
    movement_keys_without_model.sort();
    let movements_with_model = c
        .joints
        .iter()
        .flat_map(|j| &j.movements)
        .filter(|mv| {
            mv.agonists
                .iter()
                .chain(&mv.synergists)
                .chain(&mv.antagonists)
                .all(|k| keys.contains(k.as_str()) && !no_model(k))
        })
        .count();
    json!({
        "summary": {
            "cards": c.muscles.len(),
            "cards_with_structure": cards_with_structure,
            "cards_join_rate": ratio(cards_with_structure, c.muscles.len()),
            "movements": movements,
            "movements_all_keys_resolved": movements_ok,
            "movements_all_keys_with_3d_model": movements_with_model,
            "cards_with_3d_model": cards_with_structure - cards_without_model.len(),
            "cards_without_3d_model": cards_without_model.len(),
            "movement_muscle_keys": movement_keys.len(),
            "movement_muscle_keys_resolved": movement_keys.len() - movement_unmatched.len(),
            "joint_ligaments": ligaments,
            "joint_ligaments_resolved": ligaments - ligaments_unmatched.len(),
            "muscle_meshes": muscle_meshes,
            "muscle_meshes_with_card": with_card,
            "muscle_meshes_with_movements": with_movements,
            "contractile_muscle_meshes": contractile_meshes,
            "contractile_muscle_meshes_with_card": contractile_with_card,
        },
        "cards_without_structure": cards_unmatched,
        "cards_without_3d_model": cards_without_model,
        "movement_keys_without_3d_model": movement_keys_without_model,
        "antagonists_without_structure": antagonists_unmatched,
        "movement_keys_without_structure": movement_unmatched,
        "joint_bones_without_structure": bones_unmatched,
        "joint_ligaments_without_structure": ligaments_unmatched,
    })
}

/// Attribution of a definition that comes with a Z-Anatomy object.
fn wikipedia_en(url: Option<&str>) -> String {
    let source = "Wikipedia (en) via Z-Anatomy, CC BY-SA 3.0";
    url.map_or(source.into(), |u| format!("{source}, {u}"))
}

/// Attribution of a curated description that gives no source of its own.
pub const CURATED_DESC_SOURCE: &str = "Atlante, testo originale (CC BY-SA 4.0)";

/// Gives the curated descriptions to every structure with the key of a note
/// (and its `body`, if the note has one). Each language has its own text and
/// source: a note fills those without a text, or all it has with `replace`.
/// Returns a report: applied / kept / unknown keys / keys without that body.
pub fn apply_descriptions(
    structures: &mut [Structure],
    notes: &[curated::StructureNote],
) -> serde_json::Value {
    let mut applied = 0usize;
    let mut kept: Vec<String> = Vec::new();
    let mut unknown: Vec<String> = Vec::new();
    let mut wrong_body: Vec<String> = Vec::new();
    for n in notes {
        let key = normalize_key(&n.key);
        let texts = [n.desc_it.trim(), n.desc_en.as_deref().unwrap_or("").trim()];
        if texts.iter().all(|t| t.is_empty()) {
            continue;
        }
        let src = n.source.as_deref().unwrap_or(CURATED_DESC_SOURCE);
        let (mut known, mut found, mut wrote_any) = (false, false, false);
        for s in structures.iter_mut().filter(|s| s.key == key) {
            known = true;
            // A text on one sex never goes to a structure both bodies share.
            if n.body.is_some() && s.body != n.body {
                continue;
            }
            found = true;
            let mut wrote = false;
            for (text, desc, source) in [
                (texts[0], &mut s.desc_it, &mut s.desc_source),
                (texts[1], &mut s.desc_en, &mut s.desc_source_en),
            ] {
                let has = desc.as_deref().is_some_and(|d| !d.trim().is_empty());
                if !text.is_empty() && (n.replace || !has) {
                    *desc = Some(text.to_string());
                    *source = Some(src.to_string());
                    wrote = true;
                }
            }
            applied += wrote as usize;
            wrote_any |= wrote;
        }
        if !known {
            unknown.push(key);
        } else if !found {
            wrong_body.push(key);
        } else if !wrote_any && !kept.contains(&key) {
            kept.push(key);
        }
    }
    json!({
        "notes": notes.len(),
        "structures_described": applied,
        "kept_existing_description": kept,
        "keys_without_structure": unknown,
        "keys_without_body": wrong_body,
    })
}

fn ratio(a: usize, b: usize) -> f64 {
    if b == 0 {
        0.0
    } else {
        ((a as f64 / b as f64) * 1000.0).round() / 1000.0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Articles with the right title on the wrong subject did get in once: the
    /// phalanx of the Greek army, the palm tree.
    #[test]
    fn curated_notes_are_about_anatomy() {
        let dir = concat!(env!("CARGO_MANIFEST_DIR"), "/../../data/curated/");
        for file in ["descriptions_it_wiki.json", "descriptions_bilingual.json"] {
            let text = std::fs::read_to_string(format!("{dir}{file}")).unwrap();
            let notes: Vec<curated::StructureNote> = serde_json::from_str(&text).unwrap();
            assert!(!notes.is_empty());
            for n in &notes {
                let src = n.source.as_deref().unwrap_or("");
                assert!(!src.is_empty(), "{}: no source", n.key);
                let all = format!("{src} {} {}", n.desc_it, n.desc_en.as_deref().unwrap_or(""));
                for bad in ["(militare)", "fanteria", "infantry", "Arecaceae"] {
                    assert!(!all.contains(bad), "{}: {bad}", n.key);
                }
            }
        }
    }

    fn st(id: u32, key: &str, side: Side) -> Structure {
        Structure {
            id: StructureId(id),
            key: key.into(),
            name_it: key.into(),
            name_la: String::new(),
            name_en: String::new(),
            system: System::Legamenti,
            side,
            region: None,
            parent: None,
            layer: 0,
            mesh: None,
            attachments: Vec::new(),
            desc_it: None,
            desc_en: Some("English".into()),
            desc_source: None,
            desc_source_en: Some("Wikipedia".into()),
            body: None,
        }
    }

    #[test]
    fn curated_descriptions() {
        let mut s = vec![
            st(0, "medial meniscus", Side::Left),
            st(1, "medial meniscus", Side::Right),
            st(2, "kidney", Side::Left),
        ];
        s[2].desc_it = Some("Modello da BodyParts3D".into());
        let notes = vec![
            curated::StructureNote {
                key: "Medial meniscus".into(),
                desc_it: " Fibrocartilagine. ".into(),
                ..Default::default()
            },
            curated::StructureNote {
                key: "kidney".into(),
                desc_it: "Organo.".into(),
                ..Default::default()
            },
            curated::StructureNote {
                key: "alar ligament".into(),
                desc_it: "x".into(),
                ..Default::default()
            },
        ];
        let r = apply_descriptions(&mut s, &notes);
        assert_eq!(r["structures_described"], 2);
        assert_eq!(r["kept_existing_description"], json!(["kidney"]));
        assert_eq!(r["keys_without_structure"], json!(["alar ligament"]));
        for m in &s[..2] {
            assert_eq!(m.desc_it.as_deref(), Some("Fibrocartilagine."));
            assert_eq!(m.desc_en.as_deref(), Some("English"));
            assert_eq!(m.desc_source.as_deref(), Some(CURATED_DESC_SOURCE));
            assert_eq!(m.desc_source_en.as_deref(), Some("Wikipedia"));
        }
        assert_eq!(s[2].desc_it.as_deref(), Some("Modello da BodyParts3D"));
    }

    #[test]
    fn bilingual_descriptions_replace_and_body_filter() {
        let mut s = vec![st(0, "hip bone", Side::Left), st(1, "hip bone", Side::Left)];
        s[0].body = Some(atlante_core::Body::Male);
        s[1].body = Some(atlante_core::Body::Female);
        let notes = vec![curated::StructureNote {
            key: "Hip bone".into(),
            desc_it: "Anca femminile ricercata.".into(),
            desc_en: Some("Researched female hip.".into()),
            replace: true,
            source: Some("Atlante bilingual research; sources cited".into()),
            body: Some(atlante_core::Body::Female),
        }];
        let r = apply_descriptions(&mut s, &notes);
        assert_eq!(r["structures_described"], 1);
        assert_eq!(r["keys_without_structure"], json!([]));
        assert_eq!(s[0].desc_en.as_deref(), Some("English"));
        assert_eq!(s[1].desc_it.as_deref(), Some("Anca femminile ricercata."));
        assert_eq!(s[1].desc_en.as_deref(), Some("Researched female hip."));
        assert_eq!(
            s[1].desc_source.as_deref(),
            Some("Atlante bilingual research; sources cited")
        );
        // Replacing one language leaves the other with its text and source.
        let mut one = notes[0].clone();
        one.desc_en = None;
        one.desc_it = "Solo italiano.".into();
        one.source = Some("altra fonte".into());
        apply_descriptions(&mut s, &[one.clone()]);
        assert_eq!(s[1].desc_source.as_deref(), Some("altra fonte"));
        assert_eq!(s[1].desc_en.as_deref(), Some("Researched female hip."));
        assert_eq!(
            s[1].desc_source_en.as_deref(),
            Some("Atlante bilingual research; sources cited")
        );
        // A text on one sex does not reach a structure of both bodies.
        let mut both = vec![st(0, "hip bone", Side::Left)];
        let r = apply_descriptions(&mut both, &[one]);
        assert_eq!(both[0].desc_it, None);
        assert_eq!(r["keys_without_body"], json!(["hip bone"]));
        assert_eq!(r["keys_without_structure"], json!([]));
        // An unknown key is still reported.
        let r2 = apply_descriptions(
            &mut s,
            &[curated::StructureNote {
                key: "nonexistent structure".into(),
                desc_it: "x".into(),
                ..Default::default()
            }],
        );
        assert_eq!(
            r2["keys_without_structure"],
            json!(["nonexistent structure"])
        );
    }

    #[test]
    fn joint_ligaments_in_join_report() {
        let mut c = Content {
            structures: vec![st(0, "medial meniscus", Side::Left)],
            joints: vec![atlante_core::Joint {
                id: "knee".into(),
                name_it: "Ginocchio".into(),
                ligaments: vec!["Medial meniscus".into(), "alar ligament".into()],
                ..Default::default()
            }],
            ..Default::default()
        };
        normalise_curated(&mut c);
        assert_eq!(
            c.joints[0].ligaments,
            vec!["medial meniscus", "alar ligament"]
        );
        let r = join_report(&c);
        assert_eq!(r["summary"]["joint_ligaments"], 2);
        assert_eq!(r["summary"]["joint_ligaments_resolved"], 1);
        assert_eq!(
            r["joint_ligaments_without_structure"],
            json!(["alar ligament"])
        );
    }
}

//! A small synthetic scene (boxes and ellipsoids in several systems, one
//! muscle with origin/insertion patches) used by tests, by the `shot`
//! example when no real pack exists, and by apps as a placeholder.

use crate::scene::ObjectKind;
use atlante_core::glam::Vec3;
use atlante_core::{
    Attachment, AttachmentKind, Content, MeshData, PackWriter, Side, Structure, StructureId, System,
};

/// Group structure without mesh (parent of all the others).
pub const GROUP: StructureId = StructureId(0);
/// Bone box at the origin (centre y = 1).
pub const BACK_BOX: StructureId = StructureId(1);
/// Muscle sphere in front of the box.
pub const FRONT_SPHERE: StructureId = StructureId(2);
/// Muscle with an origin and an insertion patch.
pub const MUSCLE_WITH_ATTACHMENTS: StructureId = StructureId(3);

/// One in-memory mesh: `(owner, kind, positions, normals, indices)`.
pub type PartMesh = (
    StructureId,
    ObjectKind,
    Vec<[f32; 3]>,
    Vec<[f32; 3]>,
    Vec<u32>,
);

fn structure(id: u32, key: &str, name: &str, system: System) -> Structure {
    Structure {
        id: StructureId(id),
        key: key.into(),
        name_it: name.into(),
        name_la: String::new(),
        name_en: key.into(),
        system,
        side: Side::None,
        region: None,
        parent: if id == 0 { None } else { Some(GROUP) },
        layer: 0,
        mesh: None,
        attachments: vec![],
        desc_it: None,
        desc_en: None,
        desc_source: None,
        desc_source_en: None,
        body: None,
    }
}

/// Makes every triangle counter-clockwise seen from the side its normals
/// point to.
fn orient(m: &mut MeshData) {
    for t in m.indices.as_chunks_mut::<3>().0 {
        let p = |i: u32| Vec3::from(m.positions[i as usize]);
        let n = Vec3::from(m.normals[t[0] as usize])
            + Vec3::from(m.normals[t[1] as usize])
            + Vec3::from(m.normals[t[2] as usize]);
        let face = (p(t[1]) - p(t[0])).cross(p(t[2]) - p(t[0]));
        if face.dot(n) < 0.0 {
            t.swap(1, 2);
        }
    }
}

/// UV ellipsoid with smooth normals.
pub fn ellipsoid(center: Vec3, radii: Vec3, rings: u32, segments: u32) -> MeshData {
    let mut m = MeshData::default();
    for i in 0..=rings {
        let phi = i as f32 / rings as f32 * std::f32::consts::PI;
        for j in 0..=segments {
            let th = j as f32 / segments as f32 * std::f32::consts::TAU;
            let u = Vec3::new(phi.sin() * th.cos(), phi.cos(), phi.sin() * th.sin());
            m.positions.push((center + u * radii).to_array());
            m.normals.push((u / (radii * radii)).normalize().to_array());
        }
    }
    let w = segments + 1;
    for i in 0..rings {
        for j in 0..segments {
            let a = i * w + j;
            let b = a + w;
            m.indices.extend_from_slice(&[a, b, a + 1, a + 1, b, b + 1]);
        }
    }
    orient(&mut m);
    m
}

/// Axis-aligned box with flat faces (split normals).
pub fn cuboid(center: Vec3, half: Vec3) -> MeshData {
    let mut m = MeshData::default();
    let axes = [Vec3::X, Vec3::Y, Vec3::Z];
    for (k, &n) in axes.iter().enumerate() {
        for s in [1.0f32, -1.0] {
            let n = n * s;
            let u = axes[(k + 1) % 3];
            let v = axes[(k + 2) % 3];
            let base = m.positions.len() as u32;
            for (a, b) in [(-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0)] {
                let p = center + (n + u * a + v * b) * half;
                m.positions.push(p.to_array());
                m.normals.push(n.to_array());
            }
            m.indices
                .extend_from_slice(&[base, base + 1, base + 2, base, base + 2, base + 3]);
        }
    }
    orient(&mut m);
    m
}

struct Part {
    owner: StructureId,
    kind: ObjectKind,
    lods: [MeshData; 2],
}

fn build() -> (Content, Vec<Part>) {
    let mut structures = vec![
        structure(0, "synthetic group", "Gruppo di prova", System::Regioni),
        structure(1, "test bone", "Osso di prova", System::Ossa),
        structure(2, "front muscle", "Muscolo anteriore", System::Muscoli),
        structure(3, "side muscle", "Muscolo laterale", System::Muscoli),
        structure(4, "test nerve", "Nervo di prova", System::Nervi),
        structure(5, "test artery", "Arteria di prova", System::Arterie),
        structure(6, "upper muscle a", "Muscolo superiore A", System::Muscoli),
        structure(7, "upper muscle b", "Muscolo superiore B", System::Muscoli),
        structure(8, "test vein", "Vena di prova", System::Vene),
    ];
    structures[3].side = Side::Left;
    let e = |c: [f32; 3], r: [f32; 3]| {
        [
            ellipsoid(Vec3::from(c), Vec3::from(r), 32, 48),
            ellipsoid(Vec3::from(c), Vec3::from(r), 12, 16),
        ]
    };
    let bx = |c: [f32; 3], h: [f32; 3]| {
        [
            cuboid(Vec3::from(c), Vec3::from(h)),
            cuboid(Vec3::from(c), Vec3::from(h)),
        ]
    };
    let s = StructureId;
    let parts = vec![
        Part {
            owner: s(1),
            kind: ObjectKind::Structure,
            lods: bx([0.0, 1.0, 0.0], [0.15, 0.3, 0.08]),
        },
        Part {
            owner: s(2),
            kind: ObjectKind::Structure,
            lods: e([0.0, 1.0, 0.2], [0.1, 0.1, 0.1]),
        },
        Part {
            owner: s(3),
            kind: ObjectKind::Structure,
            lods: e([0.28, 1.0, 0.0], [0.06, 0.24, 0.06]),
        },
        Part {
            owner: s(4),
            kind: ObjectKind::Structure,
            lods: e([-0.25, 1.0, 0.05], [0.02, 0.32, 0.02]),
        },
        Part {
            owner: s(5),
            kind: ObjectKind::Structure,
            lods: e([-0.33, 1.0, 0.0], [0.03, 0.3, 0.03]),
        },
        Part {
            owner: s(6),
            kind: ObjectKind::Structure,
            lods: e([-0.07, 1.42, 0.03], [0.08, 0.1, 0.07]),
        },
        Part {
            owner: s(7),
            kind: ObjectKind::Structure,
            lods: e([0.08, 1.42, 0.03], [0.08, 0.1, 0.07]),
        },
        Part {
            owner: s(8),
            kind: ObjectKind::Structure,
            lods: e([-0.4, 1.0, -0.02], [0.025, 0.28, 0.025]),
        },
        Part {
            owner: s(3),
            kind: ObjectKind::Origin,
            lods: e([0.28, 1.22, 0.0], [0.045, 0.035, 0.045]),
        },
        Part {
            owner: s(3),
            kind: ObjectKind::Insertion,
            lods: e([0.28, 0.78, 0.0], [0.045, 0.035, 0.045]),
        },
    ];
    (
        Content {
            structures,
            ..Default::default()
        },
        parts,
    )
}

/// The synthetic scene as in-memory meshes (LOD 0) for
/// [`crate::Scene::from_meshes`].
pub fn scene_parts() -> (Content, Vec<PartMesh>) {
    let (content, parts) = build();
    let meshes = parts
        .into_iter()
        .map(|p| {
            let [l0, _] = p.lods;
            (p.owner, p.kind, l0.positions, l0.normals, l0.indices)
        })
        .collect();
    (content, meshes)
}

/// The synthetic scene as an ATLP pack (two LODs per mesh).
pub fn pack_bytes() -> Vec<u8> {
    let (mut content, parts) = build();
    let mut w = PackWriter::new();
    for p in &parts {
        let idx = w.add_mesh(&p.lods).expect("synthetic mesh is valid");
        let st = content
            .structures
            .iter_mut()
            .find(|s| s.id == p.owner)
            .expect("owner exists");
        match p.kind {
            ObjectKind::Structure => st.mesh = Some(idx),
            ObjectKind::Origin => st.attachments.push(Attachment {
                kind: AttachmentKind::Origin,
                mesh: idx,
            }),
            ObjectKind::Insertion => st.attachments.push(Attachment {
                kind: AttachmentKind::Insertion,
                mesh: idx,
            }),
        }
    }
    w.set_content(content);
    w.to_bytes().expect("in-memory write")
}

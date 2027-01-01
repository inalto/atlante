//! Realistic look: tissue colours and the texture arrays drawn by
//! `tools/make_textures.py` (colour + cavity, normal + roughness + height,
//! studio reflection), embedded in the binary and decoded on first use.

use atlante_core::{System, Tissue};

/// Side of the tissue textures.
pub const SIZE: u32 = 512;
/// Side of the sharpest level of the reflection map, and its level count.
pub const REFLECTION_SIZE: u32 = 256;
pub const REFLECTION_LEVELS: u32 = 5;

macro_rules! layers {
    ($($name:literal $bump:literal),* $(,)?) => {
        &[$((
            include_bytes!(concat!("../../../assets/textures/", $name, "_color.png")),
            include_bytes!(concat!("../../../assets/textures/", $name, "_surface.png")),
            $bump,
        )),*]
    };
}

/// Colour PNG, surface PNG and depth of the relief (slope of the full height
/// range over 1/64 of a tile) per texture layer, in the order of the
/// constants below.
const LAYERS: &[(&[u8], &[u8], f32)] = layers!(
    "muscle" 0.34,
    "tendon" 0.20,
    "bone" 0.11,
    "cartilage" 0.04,
    "vessel" 0.08,
    "nerve" 0.15,
    "organ" 0.13,
    "skin" 0.09,
    "brain" 0.11,
    "fat" 0.34,
    "gland" 0.34,
    "serosa" 0.09,
    "capsule" 0.03,
    "lung" 0.05,
    "white" 0.05,
    "heart" 0.09,
    "tongue" 0.34,
    "marrow" 0.40,
    "weave" 0.10,
    "rugae" 0.30,
    "velvet" 0.10,
    "ovary" 0.12,
);
const MUSCLE: u8 = 0;
const TENDON: u8 = 1;
const BONE: u8 = 2;
const CARTILAGE: u8 = 3;
const VESSEL: u8 = 4;
const NERVE: u8 = 5;
const ORGAN: u8 = 6;
const SKIN: u8 = 7;
const BRAIN: u8 = 8;
const FAT: u8 = 9;
const GLAND: u8 = 10;
const SEROSA: u8 = 11;
const CAPSULE: u8 = 12;
const LUNG: u8 = 13;
const WHITE: u8 = 14;
const HEART: u8 = 15;
const TONGUE: u8 = 16;
const MARROW: u8 = 17;
const WEAVE: u8 = 18;
const RUGAE: u8 = 19;
const VELVET: u8 = 20;
const OVARY: u8 = 21;

const REFLECTION: &[u8] = include_bytes!("../../../assets/textures/reflection.png");

/// How a surface is drawn: a texture layer at true size, and how it answers
/// to light.
#[derive(Debug, Clone, Copy)]
struct Material {
    layer: u8,
    /// Side of a tile, mm (fibrous tissues: fixed by the pack instead).
    tile: f32,
    /// Weight of the same texture 3.4 times larger, close up and from afar.
    /// Zero (and no texture read) where it would draw false giant cells.
    broad: [f32; 2],
    /// Added to the roughness of the texture.
    rough: f32,
    gloss: f32,
    /// Strength of the relief and of the colours of the texture.
    bump: f32,
    contrast: f32,
    /// Light that enters the tissue and comes out reddened.
    soft: [f32; 3],
    /// Slow drift of the colour (share of it, per channel) and its size, mm.
    /// It never repeats, unlike the tiles.
    tone: [f32; 3],
    drift: f32,
}

const fn material(layer: u8, tile: f32) -> Material {
    Material {
        layer,
        tile,
        broad: [0.0, 0.0],
        rough: 0.0,
        gloss: 1.15,
        bump: 1.0,
        contrast: 1.0,
        soft: [0.040, 0.012, 0.009],
        tone: [0.05, 0.05, 0.05],
        drift: 35.0,
    }
}

/// First the tissues up to `Marrow` in the order of [`Tissue`], then the
/// variants that [`look`] picks by name and the later tissues ([`row`]). The
/// shader knows by number: 0 muscle, 2 bone, 7 skin, 8 brain, 9 tooth,
/// 17 heart, 18 tongue, 22 iris, 28 muscular wall, 30 sclera, 39 cerebellum,
/// 40 vagina, 41 genital skin.
const MATERIALS: &[Material] = &[
    // 0 muscle
    Material {
        broad: [0.30, 0.95],
        gloss: 1.0,
        soft: [0.060, 0.010, 0.006],
        tone: [0.05, 0.04, 0.04],
        drift: 60.0,
        ..material(MUSCLE, 40.0)
    },
    // 1 tendon
    Material {
        broad: [0.20, 0.70],
        soft: [0.012, 0.007, 0.004],
        tone: [0.015, 0.025, 0.035],
        ..material(TENDON, 28.0)
    },
    // 2 bone: the drift goes from cream to pinkish
    Material {
        broad: [0.25, 0.70],
        gloss: 0.55,
        soft: [0.010, 0.006, 0.004],
        tone: [0.020, -0.020, -0.035],
        drift: 26.0,
        ..material(BONE, 45.0)
    },
    // 3 cartilage
    Material {
        soft: [0.008, 0.010, 0.012],
        tone: [0.015, 0.012, 0.008],
        gloss: 1.2,
        ..material(CARTILAGE, 45.0)
    },
    // 4 artery
    Material {
        contrast: 0.55,
        tone: [0.04, 0.04, 0.04],
        drift: 18.0,
        soft: [0.030, 0.006, 0.004],
        ..material(VESSEL, 30.0)
    },
    // 5 nerve
    Material {
        broad: [0.15, 0.40],
        soft: [0.012, 0.008, 0.003],
        tone: [0.015, 0.020, 0.040],
        ..material(NERVE, 16.0)
    },
    // 6 organ: nodular capsule
    Material {
        contrast: 0.75,
        ..material(ORGAN, 30.0)
    },
    // 7 skin
    Material {
        gloss: 0.6,
        soft: [0.050, 0.016, 0.009],
        tone: [0.025, -0.020, -0.020],
        drift: 22.0,
        ..material(SKIN, 30.0)
    },
    // 8 cerebral cortex
    Material {
        gloss: 1.25,
        soft: [0.035, 0.012, 0.009],
        tone: [0.03, 0.04, 0.045],
        ..material(BRAIN, 60.0)
    },
    // 9 tooth
    Material {
        rough: -0.04,
        gloss: 1.3,
        soft: [0.010, 0.009, 0.006],
        tone: [0.01, 0.015, 0.03],
        drift: 6.0,
        ..material(CARTILAGE, 45.0)
    },
    // 10 mucosa: fine capillaries under a film of saliva
    Material {
        rough: -0.03,
        gloss: 1.3,
        contrast: 0.45,
        bump: 0.6,
        drift: 14.0,
        ..material(SEROSA, 38.0)
    },
    // 11 fat
    Material {
        gloss: 1.1,
        soft: [0.040, 0.022, 0.004],
        tone: [0.03, 0.05, 0.13],
        drift: 34.0,
        ..material(FAT, 90.0)
    },
    // 12 gland
    Material {
        tone: [0.04, 0.05, 0.07],
        ..material(GLAND, 40.0)
    },
    // 13 serosa of the gut
    Material {
        gloss: 1.25,
        tone: [0.05, 0.075, 0.075],
        drift: 30.0,
        ..material(SEROSA, 70.0)
    },
    // 14 smooth capsule
    Material {
        gloss: 1.25,
        tone: [0.06, 0.06, 0.06],
        ..material(CAPSULE, 40.0)
    },
    // 15 lung
    Material {
        gloss: 1.1,
        tone: [0.05, 0.07, 0.065],
        drift: 55.0,
        ..material(LUNG, 100.0)
    },
    // 16 white matter
    Material {
        gloss: 1.0,
        soft: [0.014, 0.009, 0.006],
        tone: [0.015, 0.025, 0.035],
        drift: 20.0,
        ..material(WHITE, 30.0)
    },
    // 17 myocardium (its fat: material 11)
    Material {
        gloss: 1.25,
        tone: [0.09, 0.08, 0.08],
        drift: 28.0,
        ..material(HEART, 60.0)
    },
    // 18 tongue
    Material {
        gloss: 1.2,
        tone: [0.03, 0.06, 0.06],
        drift: 16.0,
        ..material(TONGUE, 22.0)
    },
    // 19 marrow
    Material {
        gloss: 0.9,
        ..material(MARROW, 22.0)
    },
    // 20 vein: smoother and wetter than an artery
    Material {
        rough: -0.07,
        contrast: 0.30,
        bump: 0.5,
        soft: [0.006, 0.006, 0.016],
        tone: [0.09, 0.07, 0.05],
        drift: 14.0,
        ..material(VESSEL, 30.0)
    },
    // 21 large elastic artery, with its vasa vasorum
    Material {
        tone: [0.03, 0.05, 0.05],
        drift: 25.0,
        soft: [0.030, 0.006, 0.004],
        ..material(VESSEL, 30.0)
    },
    // 22 iris: drawn by the shader
    Material {
        rough: 0.05,
        gloss: 1.2,
        soft: [0.0; 3],
        tone: [0.0; 3],
        ..material(CARTILAGE, 45.0)
    },
    // 23 nail: lengthwise ridges
    Material {
        rough: -0.07,
        gloss: 1.0,
        contrast: 0.5,
        bump: 0.6,
        soft: [0.030, 0.010, 0.008],
        tone: [0.02, 0.05, 0.05],
        drift: 9.0,
        ..material(WHITE, 40.0)
    },
    // 24 spleen: a bluish bloom drifts over the capsule
    Material {
        rough: 0.03,
        gloss: 1.25,
        tone: [0.07, 0.11, 0.13],
        drift: 30.0,
        ..material(CAPSULE, 34.0)
    },
    // 25 kidney: finer grain than the liver
    Material {
        rough: 0.03,
        gloss: 1.2,
        tone: [0.06, 0.07, 0.06],
        drift: 26.0,
        ..material(CAPSULE, 20.0)
    },
    // 26 salivary and lacrimal glands: smaller lobules than the pancreas
    Material {
        rough: 0.02,
        tone: [0.03, 0.05, 0.07],
        drift: 16.0,
        ..material(GLAND, 26.0)
    },
    // 27 gallbladder: green bile and pinkish wall
    Material {
        rough: -0.03,
        gloss: 1.35,
        contrast: 0.55,
        soft: [0.012, 0.016, 0.010],
        tone: [0.13, 0.03, 0.04],
        drift: 16.0,
        ..material(SEROSA, 48.0)
    },
    // 28 muscular wall: bladder, uterus, oesophagus, rectum
    Material {
        rough: -0.02,
        tone: [0.05, 0.06, 0.06],
        drift: 30.0,
        ..material(WEAVE, 50.0)
    },
    // 29 dura mater
    Material {
        rough: 0.12,
        gloss: 0.9,
        contrast: 0.7,
        soft: [0.014, 0.008, 0.005],
        tone: [0.03, 0.04, 0.05],
        ..material(WEAVE, 28.0)
    },
    // 30 sclera: thin red vessels, only in front
    Material {
        rough: -0.05,
        gloss: 1.35,
        contrast: 0.45,
        bump: 0.2,
        soft: [0.010, 0.006, 0.005],
        tone: [0.015, 0.02, 0.03],
        drift: 12.0,
        ..material(BRAIN, 26.0)
    },
    // 31 porcelain: tunica albuginea, clear media of the eye, valves
    Material {
        rough: -0.02,
        gloss: 1.3,
        soft: [0.012, 0.008, 0.007],
        tone: [0.02, 0.03, 0.03],
        drift: 16.0,
        ..material(CARTILAGE, 45.0)
    },
    // 32 hair
    Material {
        gloss: 0.35,
        rough: 0.25,
        soft: [0.0; 3],
        ..material(WHITE, 20.0)
    },
    // 33 thyroid, pituitary: capsule with its veins
    Material {
        rough: 0.03,
        gloss: 1.2,
        contrast: 0.55,
        tone: [0.06, 0.07, 0.06],
        drift: 12.0,
        ..material(SEROSA, 50.0)
    },
    // 34 gastric mucosa: the strands, much larger and higher, are its folds
    Material {
        rough: -0.08,
        gloss: 1.35,
        bump: 8.0,
        contrast: 0.7,
        tone: [0.05, 0.07, 0.07],
        ..material(WEAVE, 150.0)
    },
    // 35 adult thymus: yellow fat with pinkish islands of gland
    Material {
        rough: 0.02,
        tone: [0.03, 0.07, -0.05],
        drift: 11.0,
        ..material(GLAND, 30.0)
    },
    // 36 renal pyramids: streaks of the tubules
    Material {
        rough: 0.04,
        contrast: 1.3,
        tone: [0.05, 0.08, 0.08],
        drift: 12.0,
        ..material(HEART, 34.0)
    },
    // 37 renal cortex, cut: dull, finely granular
    Material {
        rough: 0.12,
        gloss: 1.0,
        contrast: 0.22,
        bump: 0.12,
        tone: [0.04, 0.06, 0.06],
        drift: 20.0,
        ..material(MARROW, 9.0)
    },
    // 38 vermilion of the lips: dry mucosa
    Material {
        rough: 0.12,
        gloss: 0.9,
        contrast: 0.5,
        bump: 0.5,
        soft: [0.050, 0.014, 0.010],
        tone: [0.03, 0.05, 0.05],
        drift: 8.0,
        ..material(SKIN, 16.0)
    },
    // 39 cortex of the cerebellum: the folia are drawn by the shader
    Material {
        bump: 0.25,
        contrast: 0.30,
        tone: [0.03, 0.045, 0.05],
        ..material(BRAIN, 60.0)
    },
    // 40 vagina: wet folds; its outer coat is drawn as material 28
    Material {
        rough: -0.04,
        gloss: 1.35,
        soft: [0.050, 0.012, 0.011],
        tone: [0.04, 0.07, 0.06],
        drift: 14.0,
        ..material(RUGAE, 24.0)
    },
    // 41 genital skin: as material 7, which it borders; the pigment comes
    // from the secondary tissue
    Material {
        gloss: 0.6,
        soft: [0.050, 0.016, 0.009],
        tone: [0.025, -0.020, -0.020],
        drift: 22.0,
        ..material(SKIN, 30.0)
    },
    // 42 endometrium: a soft nap with the mouths of its glands
    Material {
        rough: 0.10,
        gloss: 0.80,
        soft: [0.070, 0.012, 0.012],
        tone: [0.06, 0.12, 0.10],
        drift: 9.0,
        ..material(VELVET, 16.0)
    },
    // 43 folded mucosa of the fimbriae and of the cervical canal
    Material {
        rough: -0.13,
        gloss: 1.3,
        bump: 0.6,
        contrast: 0.7,
        soft: [0.055, 0.012, 0.010],
        tone: [0.05, 0.08, 0.07],
        drift: 8.0,
        ..material(VELVET, 12.0)
    },
    // 44 uterus and tubes under the peritoneum: smooth, few vessels
    Material {
        rough: -0.04,
        gloss: 1.4,
        contrast: 0.40,
        bump: 0.6,
        soft: [0.050, 0.014, 0.012],
        tone: [0.05, 0.08, 0.07],
        drift: 24.0,
        ..material(SEROSA, 60.0)
    },
    // 45 ovary: pearly, with the scars of the ovulations
    Material {
        gloss: 1.25,
        soft: [0.018, 0.010, 0.009],
        tone: [0.02, 0.04, 0.05],
        drift: 12.0,
        ..material(OVARY, 26.0)
    },
    // 46 labia minora, prepuce of the clitoris: hairless, finely creased
    Material {
        rough: -0.14,
        gloss: 0.95,
        contrast: 1.3,
        soft: [0.055, 0.014, 0.011],
        tone: [0.05, 0.08, 0.07],
        drift: 9.0,
        ..material(SKIN, 15.0)
    },
    // 47 vestibule, hymen, glans of the clitoris, ectocervix: thin wet lining
    Material {
        rough: -0.06,
        gloss: 1.4,
        contrast: 0.40,
        bump: 0.5,
        soft: [0.055, 0.013, 0.012],
        tone: [0.04, 0.08, 0.07],
        drift: 8.0,
        ..material(SEROSA, 26.0)
    },
    // 48 erectile tissue: blood spaces between fine trabeculae
    Material {
        rough: -0.12,
        gloss: 1.2,
        contrast: 0.38,
        bump: 0.35,
        soft: [0.030, 0.006, 0.012],
        tone: [0.09, 0.07, 0.10],
        drift: 9.0,
        ..material(MARROW, 14.0)
    },
];
/// Length of the table in the uniform buffer.
pub(crate) const LOOKS: usize = 49;
const _: () = assert!(MATERIALS.len() <= LOOKS && LOOKS <= 64);

/// The table as the shader reads it (`Material` in scene.wgsl).
pub(crate) fn uniforms() -> [[[f32; 4]; 4]; LOOKS] {
    let mut out = [[[0.0; 4]; 4]; LOOKS];
    for (o, m) in out.iter_mut().zip(MATERIALS) {
        let [sr, sg, sb] = m.soft;
        let [tr, tg, tb] = m.tone;
        *o = [
            [m.layer as f32, 1000.0 / m.tile, m.broad[0], m.broad[1]],
            [m.rough, m.gloss, m.bump, m.contrast],
            [sr, sg, sb, 0.0],
            [tr, tg, tb, std::f32::consts::TAU / (m.drift * 0.001) * 0.5],
        ];
    }
    out
}

/// Words of a key and their material, for the structures that differ from
/// their tissue; the first match wins.
const LOOK_WORDS: &[(&str, u8)] = &[
    // Female genital organs. The ligaments bear the names of the organs.
    ("ligament of uterus", 1),
    ("ligament of ovary", 1),
    ("endometrium", 42),
    ("uterine cavity", 42),
    ("cervical canal", 43),
    // Not the fimbria of the hippocampus.
    ("fimbriae of uterine tube", 43),
    ("ovarian fimbria", 43),
    ("of uterine tube", 44),
    ("supravaginal part of cervix", 44),
    ("vaginal part of cervix", 47),
    ("of uterus", 44),
    ("ovary", 45),
    ("labium minus", 46),
    ("prepuce of clitoris", 46),
    ("vestibule of vagina", 47),
    ("hymen", 47),
    ("glans of clitoris", 47),
    ("body of clitoris", 31),
    ("crus of clitoris", 31),
    ("greater vestibular gland", 26),
    ("paraurethral gland", 26),
    ("upper lip", 38),
    ("lower lip", 38),
    ("renal medulla", 36),
    ("renal cortex", 37),
    ("medulla of suprarenal", 14),
    ("macula", 10),
    ("cavernosum", 31),
    ("mucosa of stomach", 34),
    ("thymus", 35),
    ("iris", 22),
    ("nail", 23),
    ("hair", 32),
    ("eyelash", 32),
    ("sclera", 30),
    ("segment of eyeball", 30),
    ("cornea", 31),
    ("lens", 31),
    ("vitreous", 31),
    ("chamber of eyeball", 31),
    ("leaflet", 31),
    ("cusp", 31),
    ("testis", 31),
    ("ventricle", 31),
    ("aqueduct", 31),
    ("central canal", 31),
    ("spleen", 24),
    ("kidney", 25),
    ("parathyroid", 14),
    ("thyroid gland", 33),
    ("lobe of thyroid", 33),
    ("isthmus of thyroid", 33),
    ("hypophys", 33),
    ("pituitary", 33),
    ("parotid gland", 26),
    ("submandibular gland", 26),
    ("sublingual gland", 26),
    ("lacrimal gland", 26),
    ("seminal", 26),
    ("choroid plexus", 26),
    ("gallbladder", 27),
    ("urinary bladder", 28),
    ("uterus", 28),
    ("esophag", 28),
    ("rectum", 28),
    ("dura", 29),
    ("pericardium", 29),
    ("falx", 29),
    ("tentorium", 29),
];

/// What is seen of the eye between the lids, and what lies behind it.
const EYE: &[&str] = &[
    "sclera",
    "iris",
    "conjunctiva",
    "cornea",
    "anterior chamber of eyeball",
    "lacrimal caruncle",
    "plica semilunaris of conjunctiva",
];
const INSIDE_EYE: &[&str] = &[
    "choroid",
    "ciliary body",
    "lens",
    "macula of retina",
    "optic disc",
    "posterior chamber of eyeball",
    "retina",
    "vitreous body",
    "zonular fibres",
];

/// Eyes and lips, by key: organs that belong to the face, so they show with
/// the skin as well, and in their natural colours in both looks.
pub fn is_face_part(key: &str) -> bool {
    EYE.contains(&key) || is_inside_eye(key) || is_lip(key)
}

pub(crate) fn is_lip(key: &str) -> bool {
    matches!(key, "upper lip" | "lower lip")
}

/// Shut in by the sclera and the iris.
pub(crate) fn is_inside_eye(key: &str) -> bool {
    INSIDE_EYE.contains(&key)
}

/// Transparent media, drawn as glass.
pub(crate) fn is_clear(key: &str) -> bool {
    matches!(
        key,
        "conjunctiva"
            | "cornea"
            | "anterior chamber of eyeball"
            | "posterior chamber of eyeball"
            | "lens"
            | "vitreous body"
    )
}

/// Grey matter inside the brain and the cord: no vessels of the surface.
const DEEP_GREY: &[&str] = &[
    "nucle",
    "nigra",
    "horn",
    "substance",
    "putamen",
    "pallid",
    "claustrum",
    "thalam",
    "amygdal",
    "hippocampus",
    "colliculus",
    "geniculate",
    "reticular",
    "septal",
    "tuber cinereum",
    "terminalis",
];

/// Lobules with the narrow parallel folds (folia) of the cerebellum.
const CEREBELLUM: &[&str] = &[
    "quadrangular lobule",
    "semilunar lobule",
    "biventral lobule",
    "gracile lobule",
    "central lobule",
    "culmen",
    "declive",
    "of vermis",
    "of cerebellum",
    "flocculus",
];

/// Bodies of the vulva that fill with blood, named by what is inside.
const ERECTILE: &[&str] = &[
    "corpus cavernosum of clitoris",
    "bulb of vestibule",
    "commissure of bulbs",
];

/// Row of [`MATERIALS`] of a tissue without a variant of its own.
fn row(tissue: Tissue) -> u8 {
    match tissue {
        Tissue::Vagina => 40,
        Tissue::GenitalSkin => 41,
        t => t as u8,
    }
}

/// Row of [`MATERIALS`] for a structure.
pub(crate) fn look(tissue: Tissue, system: System, key: &str) -> u8 {
    let k = key.to_lowercase();
    match (tissue, system) {
        (Tissue::Vessel, System::Vene) => 20,
        (Tissue::Vessel, System::Arterie) if is_large_artery(&k) => 21,
        (_, System::Organi) if ERECTILE.contains(&k.as_str()) => 48,
        // Bile and pancreatic ducts.
        (Tissue::Vessel, System::Organi) => Tissue::Mucosa as u8,
        (Tissue::Brain, System::Nervi) if DEEP_GREY.iter().any(|w| k.contains(w)) => {
            Tissue::WhiteMatter as u8
        }
        (Tissue::Brain, System::Nervi) if CEREBELLUM.iter().any(|w| k.contains(w)) => 39,
        // Names of organs are also found in those of their vessels, nerves,
        // muscles and bones; the heart has its own ventricles.
        (
            Tissue::Vessel | Tissue::Nerve | Tissue::Muscle | Tissue::Bone | Tissue::Myocardium,
            _,
        ) => row(tissue),
        // Synovial bursae: a thin sac, not a gut.
        (Tissue::Serosa, System::Legamenti) => Tissue::Mucosa as u8,
        (_, System::Ossa | System::Muscoli | System::Legamenti) => row(tissue),
        (_, System::Linfatico) if k.contains("node") => row(tissue),
        _ => LOOK_WORDS
            .iter()
            .find(|(w, _)| k.contains(w))
            .map_or(row(tissue), |(_, l)| *l),
    }
}

fn is_large_artery(key: &str) -> bool {
    [
        "aort",
        "brachiocephalic trunk",
        "pulmonary trunk",
        "common carotid",
        "common iliac",
    ]
    .iter()
    .any(|w| key.contains(w))
}

fn hex(c: u32) -> [f32; 3] {
    [16, 8, 0].map(|s| ((c >> s) & 0xFF) as f32 / 255.0)
}

/// Colour of an organ from words of its key; the first match wins, so the
/// longer names come first.
const ORGANS: &[(&str, u32)] = &[
    // Ducts and tubes that carry the name of a gland.
    ("parotid duct", 0xDDB8A6),
    ("submandibular duct", 0xDDB8A6),
    ("pancreatic duct", 0xDCC5A2),
    ("bile duct", 0x9DAE86),
    ("cystic duct", 0x9DAE86),
    ("hepatic duct", 0x9DAE86),
    // Airways before the lung.
    ("trachea", 0xE2D2C8),
    ("bronch", 0xE2CDC3),
    ("larynx", 0xCC7F7A),
    ("epiglottis", 0xE3CDB4),
    ("pleura", 0xDDBDB2),
    ("lung", 0xC9988E),
    ("lingula of", 0xC9988E),
    // Digestive system.
    ("taenia", 0xE6CFC0),
    ("omentum", 0xE8BE78),
    ("omental appendi", 0xE9B84F),
    ("epiploic", 0xE9B84F),
    ("mesocolon", 0xEBC46C),
    ("meso-appendix", 0xEBC46C),
    ("mesentery", 0xEBC46C),
    ("gallbladder", 0x8E9D8B),
    ("round ligament of liver", 0xE6CFC0),
    ("liver", 0x823D30),
    ("hepat", 0x8A4234),
    ("mucosa of stomach", 0xB8665A),
    ("stomach", 0xD79A8A),
    ("pylor", 0xD79A8A),
    ("appendix", 0xD2AC9E),
    ("caecum", 0xCFA496),
    ("colon", 0xCFA496),
    ("rectum", 0xC48A7C),
    ("anal canal", 0xC48A7C),
    ("jejunum", 0xDBA195),
    ("ileum", 0xDBA195),
    ("intestin", 0xDBA195),
    ("duodenum", 0xD99D8D),
    ("esophag", 0xC98C7C),
    ("pancrea", 0xD9B27C),
    ("spleen", 0x6E3340),
    // Mouth and pharynx.
    ("lingual tonsil", 0xC07068),
    ("tonsil", 0xB9605B),
    ("tongue", 0xCF8B8A),
    ("gingiva", 0xDE9690),
    ("hard palate", 0xD9A3A0),
    ("palate", 0xC9716C),
    ("uvula", 0xC5685F),
    ("pharynx", 0xC0655F),
    ("nasal", 0xC96F69),
    ("lip", 0xC16F67),
    ("parotid", 0xE0BB88),
    ("submandibular", 0xD3A088),
    ("sublingual", 0xD59D8B),
    ("lacrimal gland", 0xDDB08F),
    ("lacrim", 0xD9A08F),
    // Endocrine glands.
    // The cartilage of the larynx, not the gland.
    ("thyroid cartilage", 0xE0E4E3),
    ("parathyroid", 0xC08A4E),
    ("thyroid", 0x8E483C),
    ("medulla of suprarenal", 0x7C4A40),
    ("suprarenal", 0xDDA25A),
    ("adrenal", 0xDDA25A),
    ("adenohypophysis", 0xA9634A),
    ("neurohypophysis", 0xCB8068),
    ("pituitary", 0xC07A60),
    ("hypophys", 0xC07A60),
    ("pineal", 0xB98572),
    ("thymus", 0xE0B98A),
    ("lymph node", 0xB98B74),
    // Urinary and genital systems.
    ("renal pelvis", 0xDDC0AE),
    ("renal cortex", 0xB0664A),
    ("renal medulla", 0x8E3F34),
    ("kidney", 0x873E30),
    ("ureter", 0xDDB8A8),
    ("urethra", 0xCF9486),
    ("bladder", 0xD3A595),
    ("epididymis", 0xC99C8A),
    ("ductus deferens", 0xE0C6B2),
    ("ejaculatory", 0xDDBBA6),
    ("testis", 0xE4DCD3),
    ("prostate", 0xC98F7E),
    ("seminal", 0xD9B790),
    ("glans", 0xC47A76),
    // The cavernous bodies are seen in their white tunica albuginea, which
    // is thin over the spongy body.
    ("corpus cavernosum of clitoris", 0x8A3A44),
    ("corpus cavernosum", 0xDCC4BA),
    ("corpus spongiosum", 0xC68E88),
    // Smooth muscle makes these ligaments pink.
    ("ligament of uterus", 0xDBAC9C),
    ("ovarian ligament", 0xDBAC9C),
    ("ligament of ovary", 0xDDBFAE),
    ("uterosacral ligament", 0xDDBFAE),
    ("cardinal ligament", 0xDDBFAE),
    // Lining of the uterus: deep red in the cavity, paler in the neck.
    ("endometrium", 0xB04D4E),
    ("uterine cavity", 0xA84547),
    ("cervical canal", 0xC96F6A),
    ("supravaginal part of cervix", 0xD98F88),
    ("vaginal part of cervix", 0xDB9690),
    ("fimbria", 0xCC6C67),
    ("of uterine tube", 0xDC9A91),
    ("uterus", 0xD98F88),
    ("ovary", 0xE3D0C4),
    ("of vagina", 0xCB736F),
    ("vaginal fornix", 0xCB736F),
    ("hymen", 0xD0817B),
    // The folds of the broad ligament are thin peritoneum.
    ("mesometrium", 0xDFB5A8),
    ("mesosalpinx", 0xDFB5A8),
    ("mesovarium", 0xDFB5A8),
    // Blood shows through the thin coat of the bulbs, not through the tunica
    // albuginea.
    ("bulb of vestibule", 0x7B3645),
    ("commissure of bulbs", 0x7B3645),
    ("body of clitoris", 0xDCC4BA),
    ("crus of clitoris", 0xDCC4BA),
    // Eye and ear.
    ("sclera", 0xF0ECE4),
    ("segment of eyeball", 0xF0ECE4),
    ("cornea", 0xD3DEE1),
    ("lens", 0xE4E7DF),
    ("vitreous", 0xDDE6E6),
    ("chamber of eyeball", 0xD6E2E6),
    ("iris", 0x7A5230),
    ("macula", 0xA8752C),
    ("optic disc", 0xE8C39A),
    ("retina", 0xC9694C),
    ("choroid plexus", 0xB5574C),
    ("ciliary body", 0x4A2C1E),
    ("choroid", 0x4A2A1C),
    ("eyeball", 0xF0ECE4),
    ("tympanic", 0xE2D8CC),
    ("auditory tube", 0xDCC4B8),
    // Heart: valves and cords.
    ("leaflet", 0xE9DCC6),
    ("cusp", 0xE9DCC6),
    ("chordae", 0xEFE6D4),
    ("pericardium", 0xD6C5AB),
    // Thin sheets of peritoneum and of the orbit.
    ("falciform", 0xE6CDBC),
    ("triangular ligament", 0xE6CDBC),
    ("coronary ligament", 0xE6CDBC),
    ("orbital septum", 0xE6D2BE),
    ("gland", 0xD6A98C),
];

/// Colours of the central nervous system and its coverings.
const NERVOUS: &[(&str, u32)] = &[
    ("dura", 0xDCC6A4),
    ("falx", 0xDCC6A4),
    ("tentorium", 0xDCC6A4),
    ("arachnoid", 0xE6DCD2),
    ("pia mater", 0xE0C2B4),
    ("choroid plexus", 0xB5574C),
    // Spaces filled with cerebrospinal fluid.
    ("ventricle", 0xBFD0D4),
    ("aqueduct", 0xBFD0D4),
    ("central canal", 0xBFD0D4),
    ("cistern", 0xBFD0D4),
    // Tracts and cut surfaces.
    ("callosum", 0xEFE6D6),
    ("fornix", 0xEFE6D6),
    ("commissure", 0xEFE6D6),
    ("tract", 0xEFE3D0),
    ("fascicul", 0xEFE3D0),
    ("internal capsule", 0xEFE6D6),
    ("corona radiata", 0xEFE6D6),
    ("septum pellucidum", 0xE9DCCB),
    ("stria", 0xEBDDC9),
    ("peduncle", 0xE8D3BF),
    // Grey matter that shows no pial vessels.
    ("substantia nigra", 0x46393A),
    ("red nucleus", 0xCF9180),
    ("pallid", 0xDCC0A8),
    ("horn", 0xCBA594),
    ("substance", 0xCBA594),
    ("nucle", 0xCBA594),
    ("putamen", 0xC49C8A),
    ("thalam", 0xD0AD9A),
    ("colliculus", 0xDCBFAC),
    ("medulla", 0xE8D3BF),
    ("pons", 0xE8D3BF),
    ("midbrain", 0xE8D3BF),
];

fn find(list: &[(&str, u32)], key: &str) -> Option<u32> {
    list.iter().find(|(w, _)| key.contains(w)).map(|(_, c)| *c)
}

/// Natural colour of a structure (sRGB), before the texture.
pub fn natural_color(tissue: Tissue, system: System, key: &str) -> [f32; 3] {
    let k = key.to_lowercase();
    let by_name = match (tissue, system) {
        // Lymph nodes bear the names of organs. Those of the lungs hold the
        // carbon we breathe; the others are tan, with a hint of the green
        // of the atlases.
        (_, System::Linfatico) if k.contains("node") => Some(
            if ["bronch", "pulmonary", "paratracheal thoracic"]
                .iter()
                .any(|w| k.contains(w))
            {
                0x6E6560
            } else {
                0xB0987A
            },
        ),
        // Muscles of the tongue, of the pharynx; vessels of an organ.
        (Tissue::Vessel, System::Organi) => find(ORGANS, &k),
        (Tissue::Muscle | Tissue::Vessel | Tissue::Nerve | Tissue::Myocardium, _) => None,
        (Tissue::Tendon, System::Organi) => find(ORGANS, &k),
        (_, System::Organi | System::Linfatico) => find(ORGANS, &k),
        (_, System::Nervi) => find(NERVOUS, &k),
        (_, System::Regioni) => find(
            &[
                ("subcutaneous", 0xEDC25F),
                ("nipple", 0x94604A),
                ("areola", 0xA8745A),
                ("scrotum", 0xC08B72),
                ("prepuce of clitoris", 0xBC7F6E),
                ("labium minus", 0xB57669),
                ("prepuce", 0xC48C76),
                ("skin of penis", 0xCC977E),
                ("nail", 0xE3B0A2),
                ("hair", 0x4A3324),
                ("eyelash", 0x33241B),
                ("lip", 0xCF8478),
                ("angle of mouth", 0xD6917F),
                ("palm", 0xE0A48C),
                ("sole", 0xE0A48C),
                ("plantar", 0xE0A48C),
            ],
            &k,
        ),
        (Tissue::Cartilage, System::Legamenti) => find(
            // Fibrocartilage is ivory, not pearly.
            &[
                ("pulposus", 0xDDE0D8),
                ("disc", 0xE2DCCB),
                ("labrum", 0xE7DFCC),
                ("menisc", 0xE5DFD0),
            ],
            &k,
        ),
        (Tissue::Fat, System::Legamenti) => Some(0xEBC772),
        _ => None,
    };
    if let Some(c) = by_name {
        return hex(c);
    }
    hex(match (tissue, system) {
        (Tissue::Muscle, System::Organi) => 0x9E4238,
        (Tissue::Muscle, _) => 0x963D33,
        (Tissue::Tendon, _) => 0xE9DFCD,
        (Tissue::Bone, _) => 0xE4D5B7,
        (Tissue::Cartilage, _) => 0xE0E4E3,
        (Tissue::Vessel, System::Vene) => 0x546A92,
        (Tissue::Vessel, System::Linfatico) => 0x7FAE86,
        (Tissue::Vessel, _) if is_large_artery(&k) => 0xBA4B40,
        (Tissue::Vessel, _) => 0xC5433A,
        (Tissue::Nerve, _) => 0xEBD488,
        (Tissue::Skin | Tissue::GenitalSkin, _) => 0xDDAE92,
        (Tissue::Brain, _) => 0xD9AE9B,
        (Tissue::Tooth, _) => 0xEFE7D3,
        (Tissue::Mucosa | Tissue::Serosa, System::Legamenti) => 0xC6D3D3,
        (Tissue::Mucosa, _) => 0xCC7F7C,
        (Tissue::Vagina, _) => 0xCB736F,
        (Tissue::Organ, _) => 0xC98F7E,
        (Tissue::Fat, _) => 0xEDC25F,
        (Tissue::Gland, _) => 0xD6A98C,
        (Tissue::Serosa, _) => 0xDBA195,
        (Tissue::Capsule, _) => 0x8A4234,
        (Tissue::Lung, _) => 0xC9988E,
        (Tissue::WhiteMatter, _) => 0xE9DEC9,
        (Tissue::Myocardium, _) => 0x8E3A2F,
        (Tissue::Tongue, _) => 0xCF8B8A,
        (Tissue::Marrow, _) if k.contains("yellow") => 0xE3B758,
        (Tissue::Marrow, _) => 0xA34A3C,
    })
}

/// Decodes an 8-bit RGB/RGBA PNG to RGBA. The input is embedded, so errors
/// can only come from a bad build: they give a neutral grey instead.
fn decode(bytes: &[u8], w: u32, h: u32) -> Vec<u8> {
    let fallback = || [128u8, 128, 160, 255].repeat((w * h) as usize);
    let run = || -> Option<Vec<u8>> {
        let mut r = png::Decoder::new(std::io::Cursor::new(bytes))
            .read_info()
            .ok()?;
        let mut buf = vec![0; r.output_buffer_size()?];
        let i = r.next_frame(&mut buf).ok()?;
        if (i.width, i.height, i.bit_depth) != (w, h, png::BitDepth::Eight) {
            return None;
        }
        match i.color_type {
            png::ColorType::Rgba => Some(buf),
            png::ColorType::Rgb => Some(
                buf.as_chunks::<3>()
                    .0
                    .iter()
                    .flat_map(|c| [c[0], c[1], c[2], 255])
                    .collect(),
            ),
            png::ColorType::GrayscaleAlpha => Some(
                buf.as_chunks::<2>()
                    .0
                    .iter()
                    .flat_map(|c| [c[0], c[1], 0, 255])
                    .collect(),
            ),
            _ => None,
        }
    };
    run().unwrap_or_else(fallback)
}

/// Surface map of the shader (RG = bump, B = roughness, A = height) from the
/// height and roughness of the file.
fn relief(d: &[u8], n: usize, depth: f32) -> Vec<u8> {
    let h = |x: usize, y: usize| d[(y % n * n + x % n) * 4] as f32 / 255.0;
    let k = n as f32 / 128.0 * depth;
    let mut out = Vec::with_capacity(d.len());
    for y in 0..n {
        for x in 0..n {
            let dx = (h(x + 1, y) - h(x + n - 1, y)) * k;
            let dy = (h(x, y + 1) - h(x, y + n - 1)) * k;
            let len = (dx * dx + dy * dy + 1.0).sqrt();
            let snorm = |v: f32| ((0.5 - 0.5 * v / len) * 255.0).round() as u8;
            let at = (y * n + x) * 4;
            out.extend([snorm(dx), snorm(dy), d[at + 1], d[at]]);
        }
    }
    out
}

/// Next mip level (2×2 box).
fn half(src: &[u8], n: usize) -> Vec<u8> {
    let m = n / 2;
    let mut out = Vec::with_capacity(m * m * 4);
    for y in 0..m {
        for x in 0..m {
            for c in 0..4 {
                let at = |dx: usize, dy: usize| src[((y * 2 + dy) * n + x * 2 + dx) * 4 + c] as u32;
                out.push(((at(0, 0) + at(1, 0) + at(0, 1) + at(1, 1) + 2) / 4) as u8);
            }
        }
    }
    out
}

pub(crate) struct Textures {
    pub color: wgpu::TextureView,
    pub surface: wgpu::TextureView,
    pub reflection: wgpu::TextureView,
}

fn texture(device: &wgpu::Device, label: &str, size: u32, layers: u32, mips: u32) -> wgpu::Texture {
    device.create_texture(&wgpu::TextureDescriptor {
        label: Some(label),
        size: wgpu::Extent3d {
            width: size,
            height: size,
            depth_or_array_layers: layers,
        },
        mip_level_count: mips,
        sample_count: 1,
        dimension: wgpu::TextureDimension::D2,
        format: wgpu::TextureFormat::Rgba8Unorm,
        usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
        view_formats: &[],
    })
}

fn write(queue: &wgpu::Queue, t: &wgpu::Texture, layer: u32, mip: u32, n: u32, data: &[u8]) {
    queue.write_texture(
        wgpu::TexelCopyTextureInfo {
            texture: t,
            mip_level: mip,
            origin: wgpu::Origin3d {
                x: 0,
                y: 0,
                z: layer,
            },
            aspect: wgpu::TextureAspect::All,
        },
        data,
        wgpu::TexelCopyBufferLayout {
            offset: 0,
            bytes_per_row: Some(n * 4),
            rows_per_image: Some(n),
        },
        wgpu::Extent3d {
            width: n,
            height: n,
            depth_or_array_layers: 1,
        },
    );
}

fn views(color: &wgpu::Texture, surface: &wgpu::Texture, refl: &wgpu::Texture) -> Textures {
    let array = wgpu::TextureViewDescriptor {
        dimension: Some(wgpu::TextureViewDimension::D2Array),
        ..Default::default()
    };
    Textures {
        color: color.create_view(&array),
        surface: surface.create_view(&array),
        reflection: refl.create_view(&Default::default()),
    }
}

impl Textures {
    /// One-texel stand-ins, bound until the realistic look is switched on
    /// (two layers: GL needs more than one to make an array).
    pub fn placeholder(device: &wgpu::Device) -> Textures {
        let t = |layers| texture(device, "atlante material placeholder", 1, layers, 1);
        views(&t(2), &t(2), &t(1))
    }

    /// Decodes the embedded textures and uploads them with their mipmaps
    /// (about 62 MB of video memory).
    pub fn load(device: &wgpu::Device, queue: &wgpu::Queue) -> Textures {
        let mips = SIZE.ilog2() + 1;
        let n = LAYERS.len() as u32;
        let color = texture(device, "atlante tissue colour", SIZE, n, mips);
        let surface = texture(device, "atlante tissue surface", SIZE, n, mips);
        // Decoding is the slow part: one thread per tissue.
        let decoded: Vec<[Vec<u8>; 2]> = std::thread::scope(|s| {
            let jobs: Vec<_> = LAYERS
                .iter()
                .map(|(c, f, depth)| {
                    s.spawn(move || {
                        let f = decode(f, SIZE, SIZE);
                        [decode(c, SIZE, SIZE), relief(&f, SIZE as usize, *depth)]
                    })
                })
                .collect();
            jobs.into_iter()
                .map(|j| j.join().expect("texture decoder"))
                .collect()
        });
        for (layer, maps) in decoded.into_iter().enumerate() {
            for (t, mut data) in [&color, &surface].into_iter().zip(maps) {
                let mut size = SIZE;
                for mip in 0..mips {
                    write(queue, t, layer as u32, mip, size, &data);
                    if size > 1 {
                        data = half(&data, size as usize);
                        size /= 2;
                    }
                }
            }
        }
        let refl = texture(
            device,
            "atlante reflection",
            REFLECTION_SIZE,
            1,
            REFLECTION_LEVELS,
        );
        let (w, h) = (
            REFLECTION_SIZE,
            (0..REFLECTION_LEVELS).map(|l| REFLECTION_SIZE >> l).sum(),
        );
        let all = decode(REFLECTION, w, h);
        let mut top = 0usize;
        for l in 0..REFLECTION_LEVELS {
            let s = (REFLECTION_SIZE >> l) as usize;
            let level: Vec<u8> = (top..top + s)
                .flat_map(|y| {
                    let at = y * w as usize * 4;
                    all[at..at + s * 4].iter().copied()
                })
                .collect();
            write(queue, &refl, 0, l, s as u32, &level);
            top += s;
        }
        views(&color, &surface, &refl)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn embedded_textures_decode_and_tile() {
        for (i, (c, s, _)) in LAYERS.iter().enumerate() {
            for (kind, b) in [("colour", c), ("surface", s)] {
                let d = decode(b, SIZE, SIZE);
                let n = SIZE as usize;
                assert_eq!(d.len(), n * n * 4);
                // Not the fallback.
                assert!(d.chunks(4).any(|p| p != &d[..4]), "layer {i} {kind}");
                // The step over the border is no larger than a normal step.
                let step = |x0: usize, x1: usize| -> f32 {
                    (0..n)
                        .map(|y| d[(y * n + x0) * 4 + 1].abs_diff(d[(y * n + x1) * 4 + 1]) as f32)
                        .sum::<f32>()
                        / n as f32
                };
                let inside = (0..n - 1).map(|x| step(x, x + 1)).fold(0.0, f32::max);
                assert!(step(n - 1, 0) <= inside * 1.2 + 1.0, "layer {i} {kind}");
            }
        }
        let h = (0..REFLECTION_LEVELS).map(|l| REFLECTION_SIZE >> l).sum();
        let r = decode(REFLECTION, REFLECTION_SIZE, h);
        assert!(r.chunks(4).any(|p| p[0] > 200) && r.chunks(4).any(|p| p[0] < 90));
    }

    #[test]
    fn colours() {
        use System::*;
        let c = |t, s, k| natural_color(t, s, k);
        let red = c(Tissue::Muscle, Muscoli, "biceps brachii");
        assert!(red[0] > 2.0 * red[1]);
        // Veins stay blue and arteries red, as in every atlas.
        let v = c(Tissue::Vessel, Vene, "femoral vein");
        assert!(v[2] > v[0]);
        let a = c(Tissue::Vessel, Arterie, "hepatic artery");
        assert!(a[0] > 2.0 * a[2]);
        // Words inside other words, and organs that share a word.
        for (t, s, key, want) in [
            (Tissue::Capsule, Organi, "right lobe of liver", 0x823D30),
            (
                Tissue::Lung,
                Organi,
                "superior lobe of right lung",
                0xC9988E,
            ),
            (
                Tissue::Cartilage,
                Organi,
                "right main bronchus of left lung",
                0xE2CDC3,
            ),
            (
                Tissue::Capsule,
                Organi,
                "superior parathyroid gland",
                0xC08A4E,
            ),
            (Tissue::Capsule, Organi, "thyroid gland", 0x8E483C),
            (Tissue::Cartilage, Organi, "thyroid cartilage", 0xE0E4E3),
            (Tissue::Capsule, Linfatico, "spleen", 0x6E3340),
            (Tissue::Gland, Linfatico, "left lobe of thymus", 0xE0B98A),
            (Tissue::Organ, Linfatico, "splenic nodes", 0xB0987A),
            (
                Tissue::Organ,
                Linfatico,
                "superior tracheobronchial nodes",
                0x6E6560,
            ),
            (Tissue::Capsule, Organi, "testis", 0xE4DCD3),
            (Tissue::Serosa, Organi, "gallbladder", 0x8E9D8B),
            (Tissue::Serosa, Organi, "urinary bladder", 0xD3A595),
            (Tissue::Tendon, Organi, "omental taenia", 0xE6CFC0),
            (Tissue::Fat, Organi, "mesocolon", 0xEBC46C),
            (Tissue::Vessel, Organi, "bile duct", 0x9DAE86),
            (Tissue::Vessel, Organi, "pancreatic duct", 0xDCC5A2),
            (Tissue::Marrow, Organi, "renal medulla", 0x8E3F34),
            (
                Tissue::Marrow,
                Organi,
                "medulla of suprarenal gland",
                0x7C4A40,
            ),
            (Tissue::Mucosa, Organi, "choroid", 0x4A2A1C),
            (
                Tissue::Serosa,
                Legamenti,
                "subcutaneous olecranon bursa",
                0xC6D3D3,
            ),
            (Tissue::Skin, Regioni, "areola", 0xA8745A),
            (Tissue::Fat, Regioni, "subcutaneous tissue of leg", 0xEDC25F),
            (Tissue::Fat, Organi, "orbital fat body", 0xEDC25F),
            (Tissue::Brain, Nervi, "substantia nigra", 0x46393A),
            (Tissue::WhiteMatter, Nervi, "corpus callosum", 0xEFE6D6),
            (Tissue::Tendon, Nervi, "falx cerebri", 0xDCC6A4),
            (Tissue::Tooth, Regioni, "nail plate", 0xE3B0A2),
            (Tissue::Mucosa, Organi, "endometrium", 0xB04D4E),
            (Tissue::Vagina, Organi, "posterior wall of vagina", 0xCB736F),
            (Tissue::Tendon, Organi, "round ligament of uterus", 0xDBAC9C),
            (
                Tissue::Vessel,
                Organi,
                "corpus cavernosum of clitoris",
                0x8A3A44,
            ),
            (Tissue::Capsule, Organi, "ovary", 0xE3D0C4),
            (Tissue::GenitalSkin, Regioni, "labium majus", 0xDDAE92),
            (Tissue::Skin, Regioni, "labium minus", 0xB57669),
            (Tissue::Skin, Regioni, "prepuce of penis", 0xC48C76),
            (Tissue::Vessel, Organi, "bulb of vestibule", 0x7B3645),
            (
                Tissue::Capsule,
                Organi,
                "right corpus cavernosum of penis",
                0xDCC4BA,
            ),
            (Tissue::Myocardium, Organi, "left ventricle", 0x8E3A2F),
        ] {
            assert_eq!(c(t, s, key), hex(want), "{key}");
        }
    }

    #[test]
    fn looks() {
        // Every tissue has its row, every row a layer that exists.
        assert!(MATERIALS.len() >= Tissue::ALL.len());
        for (i, m) in MATERIALS.iter().enumerate() {
            assert!((m.layer as usize) < LAYERS.len(), "row {i}");
            assert!(m.tile > 1.0 && m.drift > 1.0, "row {i}");
        }
        for (w, l) in LOOK_WORDS {
            assert!((*l as usize) < MATERIALS.len(), "{w}");
        }
        // The fibrous tiles are fixed by the pack.
        for t in [Tissue::Muscle, Tissue::Tendon, Tissue::Nerve] {
            assert!((MATERIALS[t as usize].tile - t.tile() * 1000.0).abs() < 0.01);
        }
        let l = |t, s, k| look(t, s, k);
        assert_eq!(l(Tissue::Mucosa, System::Organi, "iris"), 22);
        assert_eq!(l(Tissue::Vessel, System::Vene, "great saphenous vein"), 20);
        assert_eq!(l(Tissue::Vessel, System::Arterie, "abdominal aorta"), 21);
        // The heart is not a brain ventricle, nodes are not organs.
        assert_eq!(l(Tissue::Myocardium, System::Organi, "left ventricle"), 17);
        assert_eq!(l(Tissue::Organ, System::Linfatico, "splenic nodes"), 6);
        assert_eq!(l(Tissue::Bone, System::Ossa, "nail bone"), 2);
        // Cut grey matter has no pial vessels; lips have no papillae.
        assert_eq!(l(Tissue::Brain, System::Nervi, "dentate nucleus"), 16);
        assert_eq!(l(Tissue::Brain, System::Nervi, "precentral gyrus"), 8);
        assert_eq!(l(Tissue::Brain, System::Nervi, "tonsil of cerebellum"), 39);
        assert_eq!(
            l(Tissue::Brain, System::Nervi, "superior parietal lobule"),
            8
        );
        assert_eq!(l(Tissue::Tongue, System::Organi, "upper lip"), 38);
        assert_eq!(l(Tissue::Vessel, System::Organi, "bile duct"), 10);
        assert!(
            is_face_part("cornea")
                && is_face_part("upper lip")
                && !is_face_part("suspensory ligament of eyeball")
        );
        // Female genital organs: ligaments and vessels keep their tissue.
        for (t, s, key, want) in [
            (
                Tissue::Vagina,
                System::Organi,
                "anterior wall of vagina",
                40,
            ),
            (Tissue::GenitalSkin, System::Regioni, "labium majus", 41),
            (Tissue::Mucosa, System::Organi, "endometrium", 42),
            (Tissue::Mucosa, System::Organi, "ovarian fimbria", 43),
            (Tissue::Serosa, System::Organi, "fundus of uterus", 44),
            (
                Tissue::Serosa,
                System::Organi,
                "isthmus of uterine tube",
                44,
            ),
            (
                Tissue::Serosa,
                System::Organi,
                "supravaginal part of cervix",
                44,
            ),
            (Tissue::Mucosa, System::Organi, "vaginal part of cervix", 47),
            (Tissue::Capsule, System::Organi, "ovary", 45),
            (Tissue::Skin, System::Regioni, "labium minus", 46),
            (Tissue::Vessel, System::Organi, "bulb of vestibule", 48),
            (
                Tissue::Vessel,
                System::Organi,
                "corpus cavernosum of clitoris",
                48,
            ),
            (
                Tissue::Capsule,
                System::Organi,
                "left corpus cavernosum of penis",
                31,
            ),
            (
                Tissue::Tendon,
                System::Organi,
                "round ligament of uterus",
                1,
            ),
            (
                Tissue::Tendon,
                System::Organi,
                "suspensory ligament of ovary",
                1,
            ),
            (
                Tissue::Vessel,
                System::Arterie,
                "artery of bulb of vestibule",
                4,
            ),
            (Tissue::Vessel, System::Vene, "uterine veins", 20),
            (
                Tissue::Serosa,
                System::Organi,
                "tunica vaginalis testis",
                31,
            ),
            (Tissue::Mucosa, System::Organi, "vestibular fold", 10),
        ] {
            assert_eq!(l(t, s, key), want, "{key}");
        }
        // The shader draws the outer coat of the vagina with material 28 and
        // must not see a border where the genital skin begins.
        let (a, b) = (&MATERIALS[7], &MATERIALS[41]);
        assert_eq!(format!("{a:?}"), format!("{b:?}"));
        assert_eq!(MATERIALS[28].layer, WEAVE);
        for t in Tissue::ALL {
            assert!((row(t) as usize) < MATERIALS.len(), "{t:?}");
        }
        // The table in the shader has the same length.
        let wgsl = include_str!("scene.wgsl");
        assert!(wgsl.contains(&format!("array<Material, {LOOKS}>")));
    }
}

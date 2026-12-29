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
    ($($name:literal),*) => {
        &[$((
            include_bytes!(concat!("../../../assets/textures/", $name, "_color.png")),
            include_bytes!(concat!("../../../assets/textures/", $name, "_surface.png")),
        )),*]
    };
}

/// (colour, surface) PNG per texture layer; the order is the one of
/// `layer_of` in scene.wgsl.
const LAYERS: &[(&[u8], &[u8])] = layers!(
    "muscle", "tendon", "bone", "cartilage", "vessel", "nerve", "organ", "skin", "brain"
);
const REFLECTION: &[u8] = include_bytes!("../../../assets/textures/reflection.png");

fn hex(c: u32) -> [f32; 3] {
    [16, 8, 0].map(|s| ((c >> s) & 0xFF) as f32 / 255.0)
}

/// Colour of an organ from words of its key; the first match wins.
const ORGANS: &[(&str, u32)] = &[
    ("gallbladder", 0x7C9150),
    ("bile", 0x8C9A55),
    ("liver", 0x84382C),
    ("hepat", 0x84382C),
    ("spleen", 0x74303C),
    ("kidney", 0x8F3F33),
    ("suprarenal", 0xD0A057),
    ("lung", 0xD79A95),
    ("lobe", 0xD79A95),
    ("pancrea", 0xD8AE80),
    ("trachea", 0xDCD2C8),
    ("bronch", 0xDCD2C8),
    ("larynx", 0xDCD2C8),
    ("colon", 0xCF9683),
    ("rectum", 0xCB8878),
    ("caecum", 0xCF9683),
    ("jejunum", 0xDFA592),
    ("ileum", 0xDFA592),
    ("duodenum", 0xDB9C88),
    ("intestin", 0xDFA592),
    ("stomach", 0xD4917F),
    ("esophag", 0xC98577),
    ("oesophag", 0xC98577),
    ("bladder", 0xD9A595),
    ("thyroid", 0xA6493D),
    ("ureter", 0xDDB3A0),
    ("tongue", 0xC9736B),
    ("sclera", 0xEFEAE2),
    ("cornea", 0xDCE8EC),
    ("lens", 0xE4ECEC),
    ("iris", 0x5A7A86),
    ("retina", 0xC9604A),
    ("eyeball", 0xEFEAE2),
    ("gland", 0xD6A98C),
];

/// Natural colour of a structure (sRGB), before the texture.
pub fn natural_color(tissue: Tissue, system: System, key: &str) -> [f32; 3] {
    let k = key.to_lowercase();
    if system == System::Organi && !matches!(tissue, Tissue::Muscle | Tissue::Tendon) {
        if let Some((_, c)) = ORGANS.iter().find(|(w, _)| k.contains(w)) {
            return hex(*c);
        }
    }
    hex(match (tissue, system) {
        (Tissue::Muscle, System::Organi) => 0xA04840,
        (Tissue::Muscle, _) => 0x9E3D33,
        (Tissue::Tendon, _) => 0xE4DBC8,
        (Tissue::Bone, _) => 0xE6D9BC,
        (Tissue::Cartilage, _) => 0xCFDCDF,
        (Tissue::Vessel, System::Vene) => 0x4A6CB0,
        (Tissue::Vessel, System::Linfatico) => 0x86A862,
        (Tissue::Vessel, _) => 0xC5332B,
        (Tissue::Nerve, _) => 0xEBCF72,
        (Tissue::Skin, _) => 0xDDAA8C,
        (Tissue::Brain, _) => 0xDDB0A2,
        (Tissue::Tooth, _) => 0xF2ECDD,
        (Tissue::Mucosa, System::Legamenti) => 0xB9D0D6,
        (Tissue::Mucosa, _) => 0xD79485,
        (Tissue::Organ, System::Linfatico) => 0x86A862,
        (Tissue::Organ, _) => 0xC67F70,
    })
}

/// Decodes an 8-bit RGB/RGBA PNG to RGBA. The input is embedded, so errors
/// can only come from a bad build: they give a neutral grey instead.
fn decode(bytes: &[u8], w: u32, h: u32) -> Vec<u8> {
    let fallback = || [128u8, 128, 160, 255].repeat((w * h) as usize);
    let run = || -> Option<Vec<u8>> {
        let mut r = png::Decoder::new(std::io::Cursor::new(bytes)).read_info().ok()?;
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
            _ => None,
        }
    };
    run().unwrap_or_else(fallback)
}

/// Next mip level (2×2 box).
fn half(src: &[u8], n: usize) -> Vec<u8> {
    let m = n / 2;
    let mut out = Vec::with_capacity(m * m * 4);
    for y in 0..m {
        for x in 0..m {
            for c in 0..4 {
                let at = |dx: usize, dy: usize| {
                    src[((y * 2 + dy) * n + x * 2 + dx) * 4 + c] as u32
                };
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

fn texture(
    device: &wgpu::Device,
    label: &str,
    size: u32,
    layers: u32,
    mips: u32,
) -> wgpu::Texture {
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
    /// (about 25 MB of video memory).
    pub fn load(device: &wgpu::Device, queue: &wgpu::Queue) -> Textures {
        let mips = SIZE.ilog2() + 1;
        let n = LAYERS.len() as u32;
        let color = texture(device, "atlante tissue colour", SIZE, n, mips);
        let surface = texture(device, "atlante tissue surface", SIZE, n, mips);
        // Decoding is the slow part: one thread per tissue.
        let decoded: Vec<[Vec<u8>; 2]> = std::thread::scope(|s| {
            let jobs: Vec<_> = LAYERS
                .iter()
                .map(|(c, f)| s.spawn(move || [decode(c, SIZE, SIZE), decode(f, SIZE, SIZE)]))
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
        for (i, (c, s)) in LAYERS.iter().enumerate() {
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
        let c = |t, s, k| natural_color(t, s, k);
        let red = c(Tissue::Muscle, System::Muscoli, "biceps brachii");
        assert!(red[0] > 2.0 * red[1]);
        assert_ne!(
            c(Tissue::Organ, System::Organi, "right lobe of liver"),
            c(Tissue::Organ, System::Organi, "upper lobe of right lung")
        );
        // Veins stay blue and arteries red, as in every atlas.
        let v = c(Tissue::Vessel, System::Vene, "femoral vein");
        assert!(v[2] > v[0]);
    }
}

// Atlante scene shader. WebGL2 / GLES3-level features only: uniforms, one
// RGBA8 data texture read with textureLoad, no storage buffers.

// One row of MATERIALS in material.rs.
struct Material {
    // Texture layer, tiles per metre, weight of the broad copy near and far.
    map: vec4<f32>,
    // Roughness offset, gloss, bump, colour contrast.
    light: vec4<f32>,
    // Reddened light from inside.
    soft: vec4<f32>,
    // Slow colour drift, w = its frequency (rad/m).
    tone: vec4<f32>,
};

struct Globals {
    view_proj: mat4x4<f32>,
    view: mat4x4<f32>,
    eye: vec4<f32>,
    // x, y, width, height of the viewport in target pixels.
    viewport: vec4<f32>,
    // x: 1 = encode sRGB manually (non-sRGB target), y: ghost alpha,
    // z: attachment push distance (m), w: 1 = realistic look.
    params: vec4<f32>,
    // Background, linear RGB. bg_center.xy in viewport uv, z = radius.
    bg_inner: vec4<f32>,
    bg_outer: vec4<f32>,
    bg_center: vec4<f32>,
    // Length: LOOKS in material.rs.
    materials: array<Material, 49>,
};

struct PassParams {
    // x: mode (0 opaque, 1 ghost, 2 outline hull, 3 selection stencil mark,
    // 4 clear media of the eye),
    // y: outline width (px).
    mode: vec4<f32>,
    // Outline colour, linear RGB.
    color: vec4<f32>,
};

@group(0) @binding(0) var<uniform> g: Globals;
@group(0) @binding(1) var objects: texture_2d<f32>;
@group(0) @binding(2) var tissue_color: texture_2d_array<f32>;
@group(0) @binding(3) var tissue_surface: texture_2d_array<f32>;
@group(0) @binding(4) var reflection: texture_2d<f32>;
@group(0) @binding(5) var samp: sampler;
@group(1) @binding(0) var<uniform> pass_u: PassParams;

const TEXTURE_WIDTH: u32 = 512u;
const OBJECTS_PER_ROW: u32 = 256u;
// tissue::UV_RANGE
const UV_RANGE: f32 = 32.0;
// How much nearer to the eye the skin is drawn (m).
const SKIN_LIFT: f32 = 0.0015;

struct VsIn {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec4<f32>,
    // Object id (16 bits), front-map weight (8), secondary tissue (8).
    @location(2) object: u32,
    @location(3) uv: vec4<f32>,
};

struct VsOut {
    // Invariant: the ghost depth pre-pass and the ghost colour pass must
    // compute bit-identical depths (the colour pass tests GreaterEqual).
    @builtin(position) @invariant clip: vec4<f32>,
    @location(0) n_view: vec3<f32>,
    @location(1) p_view: vec3<f32>,
    @location(2) albedo: vec4<f32>,
    // x: hovered, y: selected, z: inside a closed eye, w: attachment.
    @location(3) fx: vec4<f32>,
    // Front and back texture maps, in tiles.
    @location(4) uv: vec4<f32>,
    // x: weight of the front map, y: share of the secondary tissue.
    @location(5) mat: vec2<f32>,
    @location(6) p_model: vec3<f32>,
    @location(7) n_model: vec3<f32>,
    // Material, +64 without texture coordinates.
    @location(8) @interpolate(flat, either) tissue: u32,
};

fn srgb_to_linear(c: vec3<f32>) -> vec3<f32> {
    let lo = c / 12.92;
    let hi = pow((c + 0.055) / 1.055, vec3<f32>(2.4));
    return select(hi, lo, c <= vec3<f32>(0.04045));
}

fn linear_to_srgb(c: vec3<f32>) -> vec3<f32> {
    let c2 = clamp(c, vec3<f32>(0.0), vec3<f32>(1.0));
    let lo = c2 * 12.92;
    let hi = 1.055 * pow(c2, vec3<f32>(1.0 / 2.4)) - 0.055;
    return select(hi, lo, c2 <= vec3<f32>(0.0031308));
}

fn encode_output(c: vec3<f32>) -> vec3<f32> {
    if (g.params.x > 0.5) {
        return linear_to_srgb(c);
    }
    return c;
}

fn clipped() -> vec4<f32> {
    // Outside the clip volume on every axis: the triangle is discarded.
    return vec4<f32>(2.0, 2.0, 2.0, 1.0);
}

@vertex
fn vs_main(v: VsIn) -> VsOut {
    var out: VsOut;
    let object = v.object & 0xFFFFu;
    let coord = vec2<i32>(i32((object % OBJECTS_PER_ROW) * 2u), i32(object / OBJECTS_PER_ROW));
    let t0 = textureLoad(objects, coord, 0);
    let t1 = textureLoad(objects, coord + vec2<i32>(1, 0), 0);
    let flags = u32(round(t0.a * 255.0));
    let state = flags & 3u;
    let selected = (flags & 4u) != 0u;
    let hovered = (flags & 8u) != 0u;
    let attachment = (flags & 16u) != 0u;
    let clear = (flags & 32u) != 0u;
    let dark = (flags & 64u) != 0u;
    let skin = (flags & 128u) != 0u;
    let mode = u32(pass_u.mode.x + 0.5);

    var keep = false;
    if (mode == 0u) {
        keep = state == 0u && !clear;
    } else if (mode == 1u) {
        keep = state == 1u;
    } else if (mode == 4u) {
        keep = state == 0u && clear;
    } else {
        // 2: outline hull, 3: stencil mark of the selected silhouette.
        keep = state != 2u && selected && !attachment;
    }

    let n = normalize(v.normal.xyz);
    var p = v.position;
    if (attachment) {
        // Patches lie on bone surfaces: push them out a little, and further
        // towards the eye (no change in silhouette) so they stay on top of
        // the bone even where the decimated bone (LOD 1) bulges past the
        // decimated patch.
        p = p + n * g.params.z + normalize(g.eye.xyz - p) * (g.params.z * 4.0);
    }
    if (skin) {
        // Towards the eye, so the silhouette stays: thin fasciae that graze
        // the skin from below stay hidden.
        p = p + normalize(g.eye.xyz - p) * SKIN_LIFT;
    }
    var clip = g.view_proj * vec4<f32>(p, 1.0);
    if (mode == 2u) {
        // Inverted hull, constant width in screen space.
        let nc = (g.view_proj * vec4<f32>(n, 0.0)).xy * g.viewport.zw;
        let len = length(nc);
        if (len > 1e-6) {
            let offset_px = nc / len * pass_u.mode.y;
            clip = vec4<f32>(clip.xy + offset_px * 2.0 / g.viewport.zw * clip.w, clip.zw);
        }
    }
    if (!keep) {
        clip = clipped();
    }
    out.clip = clip;
    out.n_view = (g.view * vec4<f32>(n, 0.0)).xyz;
    out.p_view = (g.view * vec4<f32>(p, 1.0)).xyz;
    var base = srgb_to_linear(t0.rgb);
    if (t1.a > 0.5) {
        base = mix(base, srgb_to_linear(t1.rgb), 0.85);
    }
    out.albedo = vec4<f32>(base, t1.a);
    out.fx = vec4<f32>(select(0.0, 1.0, hovered), select(0.0, 1.0, selected), select(0.0, 1.0, dark), select(0.0, 1.0, attachment));
    out.uv = v.uv * UV_RANGE;
    out.mat = vec2<f32>(f32((v.object >> 16u) & 0xFFu), f32(v.object >> 24u)) / 255.0;
    out.p_model = v.position;
    out.n_model = n;
    out.tissue = u32(round(v.normal.w * 127.0));
    return out;
}

// Mild filmic curve: linear toe, soft shoulder towards 1.
fn tonemap(c: vec3<f32>) -> vec3<f32> {
    let x = max(c * 1.05, vec3<f32>(0.0));
    let shoulder = vec3<f32>(0.62);
    let over = max(x - shoulder, vec3<f32>(0.0));
    let soft = shoulder + over / (1.0 + over / (1.0 - shoulder));
    return select(x, soft, x > shoulder);
}

struct Lit {
    color: vec3<f32>,
    ndv: f32,
};

fn shade(in: VsOut) -> Lit {
    var n = normalize(in.n_view);
    let v = normalize(-in.p_view);
    // Two-sided: always shade the side facing the camera (robust to
    // inconsistent winding and open meshes).
    if (dot(n, v) < 0.0) {
        n = -n;
    }
    let ndv = clamp(dot(n, v), 0.0, 1.0);
    let albedo = in.albedo.rgb;

    // Lights fixed relative to the camera (view space: +x right, +y up, +z towards viewer).
    let key_dir = normalize(vec3<f32>(-0.45, 0.65, 0.62));
    let key_col = vec3<f32>(1.00, 0.91, 0.78) * 1.05;
    let fill_dir = normalize(vec3<f32>(0.75, -0.05, 0.55));
    let fill_col = vec3<f32>(0.55, 0.66, 0.85) * 0.38;
    let rim_dir = normalize(vec3<f32>(0.25, 0.45, -0.85));
    let rim_col = vec3<f32>(0.62, 0.76, 1.00) * 0.45;

    let hk = dot(n, key_dir) * 0.5 + 0.5;
    let hf = dot(n, fill_dir) * 0.5 + 0.5;
    // Hemispheric ambient on world up.
    let up_view = normalize((g.view * vec4<f32>(0.0, 1.0, 0.0, 0.0)).xyz);
    let hemi = dot(n, up_view) * 0.5 + 0.5;
    let ambient = mix(vec3<f32>(0.10, 0.09, 0.085), vec3<f32>(0.17, 0.19, 0.23), hemi);

    var c = albedo * (ambient + key_col * hk * hk + fill_col * hf * hf);
    // Rim: grazing light from behind.
    let rim = pow(1.0 - ndv, 3.0) * clamp(dot(n, rim_dir) * 0.5 + 0.6, 0.0, 1.0);
    c = c + rim_col * rim * mix(vec3<f32>(1.0), albedo, 0.4);
    // Very soft sheen from the key light (roughness ~0.7, no sparkle).
    let h = normalize(key_dir + v);
    let spec = pow(clamp(dot(n, h), 0.0, 1.0), 24.0) * 0.06;
    c = c + key_col * spec;
    if (in.fx.x > 0.5) {
        // Hover: +8% brightness and a light rim.
        c = c * 1.08 + vec3<f32>(0.06) * pow(1.0 - ndv, 2.0);
    }
    var out: Lit;
    out.color = c;
    out.ndv = ndv;
    return out;
}

// -------------------------------------------------------- realistic look

// Rows of MATERIALS with something of their own.
const MUSCLE: u32 = 0u;
const BONE: u32 = 2u;
const BRAIN: u32 = 8u;
const TOOTH: u32 = 9u;
const FAT: u32 = 11u;
const MYOCARDIUM: u32 = 17u;
const TONGUE: u32 = 18u;
const IRIS: u32 = 22u;
const FOLIA: u32 = 39u;
// Roof of the fourth ventricle (m, model space): the folia of the cerebellum
// lie in planes through the left-right axis at this point.
const FASTIGIUM: vec3<f32> = vec3<f32>(0.0, 1.587, -0.030);
const FOLIA_PER_TURN: f32 = 130.0;
const SCLERA: u32 = 30u;
const MUSCULAR_WALL: u32 = 28u;
const VAGINA: u32 = 40u;
const GENITAL_SKIN: u32 = 41u;
// Radii of the iris, mm.
const IRIS_PUPIL: f32 = 1.5;
const IRIS_ROOT: f32 = 6.6;

struct Texel {
    // Colour factor (1 = unchanged).
    color: vec3<f32>,
    cavity: f32,
    rough: f32,
    height: f32,
    // Slope of the bump, view space.
    slope: vec3<f32>,
};

fn texel_zero() -> Texel {
    return Texel(vec3<f32>(0.0), 0.0, 0.0, 0.0, vec3<f32>(0.0));
}

fn texel_add(a: Texel, b: Texel, w: f32) -> Texel {
    return Texel(a.color + b.color * w, a.cavity + b.cavity * w, a.rough + b.rough * w,
        a.height + b.height * w, a.slope + b.slope * w);
}

// The texture at its true size and, for the fibrous tissues, a second time
// 3.4x larger: broad bundles that still read when the whole body is on
// screen. `broad`: weight of that copy near and far.
fn sample_pair(layer: i32, broad: vec2<f32>, uv: vec2<f32>, dx: vec2<f32>, dy: vec2<f32>, tu: vec3<f32>, tv: vec3<f32>) -> Texel {
    let c1 = textureSampleGrad(tissue_color, samp, uv, layer, dx, dy);
    let s1 = textureSampleGrad(tissue_surface, samp, uv, layer, dx, dy);
    var n = s1.xy * 2.0 - 1.0;
    var t: Texel;
    t.color = c1.rgb * 2.0;
    t.cavity = c1.a;
    t.rough = s1.z;
    t.height = s1.w;
    if (broad.y > 0.0) {
        let far = smoothstep(0.012, 0.06, max(length(dx), length(dy)));
        let k = 0.294;
        let uv2 = uv * k + vec2<f32>(0.37, 0.61);
        let c2 = textureSampleGrad(tissue_color, samp, uv2, layer, dx * k, dy * k);
        let s2 = textureSampleGrad(tissue_surface, samp, uv2, layer, dx * k, dy * k);
        let w2 = mix(broad.x, broad.y, far);
        n = n + (s2.xy * 2.0 - 1.0) * w2 * 0.8;
        t.color = t.color * max(vec3<f32>(1.0) + (c2.rgb * 2.0 - 1.0) * w2, vec3<f32>(0.0));
        t.cavity = t.cavity * mix(1.0, c2.a, min(w2 * 0.7, 1.0));
    }
    t.slope = tu * n.x + tv * n.y;
    return t;
}

// Unit directions of growing u and v on the surface (view space), from
// screen derivatives; the sign fix makes it independent of which way the
// framebuffer's y axis points.
fn uv_sample(layer: i32, broad: vec2<f32>, uv: vec2<f32>, dx: vec2<f32>, dy: vec2<f32>, p1: vec3<f32>, p2: vec3<f32>, n: vec3<f32>) -> Texel {
    let a = cross(p2, n);
    let b = cross(n, p1);
    let s = select(-1.0, 1.0, dot(p1, a) >= 0.0);
    let tu = (a * dx.x + b * dy.x) * s;
    let tv = (a * dx.y + b * dy.y) * s;
    let m = inverseSqrt(max(max(dot(tu, tu), dot(tv, tv)), 1e-24));
    return sample_pair(layer, broad, uv, dx, dy, tu * m, tv * m);
}

fn view_axis(i: i32) -> vec3<f32> {
    return g.view[i].xyz;
}

fn triplanar(layer: i32, broad: vec2<f32>, p: vec3<f32>, n: vec3<f32>, dx: vec3<f32>, dy: vec3<f32>) -> Texel {
    var w = pow(abs(n), vec3<f32>(5.0));
    w = w / max(w.x + w.y + w.z, 1e-6);
    var t = texel_zero();
    if (w.x > 0.02) {
        t = texel_add(t, sample_pair(layer, broad, p.zy, dx.zy, dy.zy, view_axis(2), view_axis(1)), w.x);
    }
    if (w.y > 0.02) {
        t = texel_add(t, sample_pair(layer, broad, p.xz, dx.xz, dy.xz, view_axis(0), view_axis(2)), w.y);
    }
    if (w.z > 0.02) {
        t = texel_add(t, sample_pair(layer, broad, p.xy, dx.xy, dy.xy, view_axis(0), view_axis(1)), w.z);
    }
    return t;
}

// Smooth irregular field of space, about -1 to 1: large pale and dark areas
// that never repeat.
fn drift(p: vec3<f32>, k: f32) -> f32 {
    let q = p * k;
    let a = q + 1.3 * sin(q.yzx * 0.71 + vec3<f32>(0.0, 1.3, 4.1));
    return dot(sin(a), sin(a.zxy * 1.31 + 2.0)) * 0.75;
}

// The iris from its polar coordinates: radius (0 pupil, 1 root) and angle.
fn iris_pattern(r: f32, a: f32) -> vec3<f32> {
    // Strands: whole numbers of waves around, bent by the radius.
    let bend = 0.35 * sin(a * 9.0 + r * 7.0) + 0.25 * sin(a * 23.0 - r * 11.0);
    let strand = 0.40 * sin(a * 61.0 + bend * 3.0) + 0.35 * sin(a * 97.0 - bend * 4.0 + r * 5.0)
        + 0.25 * sin(a * 143.0 + bend * 5.0);
    // The collarette: a raised zigzag a third of the way out.
    let ring = 0.34 + 0.035 * sin(a * 13.0 + 1.0) + 0.025 * sin(a * 29.0);
    let collar = exp(-pow((r - ring) / 0.05, 2.0));
    // Crypts beside it.
    let pit = smoothstep(0.55, 0.95, sin(a * 11.0 + 2.0 * sin(a * 5.0)) * 0.6 + 0.5 * sin(a * 17.0 + 1.7))
        * exp(-pow((r - ring - 0.14) / 0.09, 2.0));
    // Contraction furrows of the outer zone.
    let furrow = smoothstep(0.75, 1.0, sin(r * 34.0 + 0.5 * sin(a * 3.0))) * smoothstep(0.5, 0.7, r);
    var v = 1.0 + 0.30 * strand + 0.45 * collar - 0.55 * pit - 0.18 * furrow;
    v = v * mix(1.0, 0.45, smoothstep(0.84, 1.0, r)) * mix(0.35, 1.0, smoothstep(0.0, 0.07, r));
    let warm = mix(vec3<f32>(1.20, 1.0, 0.75), vec3<f32>(0.92, 1.0, 1.12), smoothstep(0.25, 0.75, r));
    return warm * max(v, 0.05);
}

fn reflected(r: vec3<f32>, rough: f32) -> vec3<f32> {
    let m = 2.0 * sqrt(max(r.x * r.x + r.y * r.y + (r.z + 1.0) * (r.z + 1.0), 1e-4));
    let uv = vec2<f32>(r.x, -r.y) / m * 0.98 + 0.5;
    let c = textureSampleLevel(reflection, samp, uv, clamp(rough * 5.0, 0.0, 4.0)).rgb;
    return c * c * 4.0;
}

fn shade_real(in: VsOut) -> Lit {
    let v = normalize(-in.p_view);
    var n = normalize(in.n_view);
    if (dot(n, v) < 0.0) {
        n = -n;
    }
    // Derivatives first: they must not depend on the branches below.
    let p1 = dpdx(in.p_view);
    let p2 = dpdy(in.p_view);
    let ux = dpdx(in.uv);
    let uy = dpdy(in.uv);
    let mx = dpdx(in.p_model);
    let my = dpdy(in.p_model);

    let has_uv = in.tissue < 64u;
    let tissue = in.tissue & 63u;
    let m = g.materials[tissue];
    let layer = i32(m.map.x);
    let front = smoothstep(0.35, 0.65, in.mat.x);
    var tx = texel_zero();
    var second = in.mat.y;
    if (has_uv && tissue != IRIS) {
        // Narrow cross-fade: a wide one would show both sets of fibres.
        if (front > 0.0) {
            tx = texel_add(tx, uv_sample(layer, m.map.zw, in.uv.xy, ux.xy, uy.xy, p1, p2, n), front);
        }
        if (front < 1.0) {
            tx = texel_add(tx, uv_sample(layer, m.map.zw, in.uv.zw, ux.zw, uy.zw, p1, p2, n), 1.0 - front);
        }
    } else {
        tx = triplanar(layer, m.map.zw, in.p_model * m.map.y, normalize(in.n_model), mx * m.map.y, my * m.map.y);
    }

    // Highlighted structures keep the highlight colour on every tissue.
    let base = in.albedo.rgb;
    let marked = in.albedo.a > 0.5;
    let wander = drift(in.p_model, m.tone.w);
    var contrast = m.light.w;
    if (tissue == TONGUE) {
        // Papillae only on the back of the tongue.
        contrast = smoothstep(-0.05, 0.45, normalize(in.n_model).y);
        tx.slope = tx.slope * contrast;
        tx.rough = mix(0.15, tx.rough, contrast);
        tx.cavity = mix(1.0, tx.cavity, contrast);
    } else if (tissue == SCLERA) {
        contrast = contrast * smoothstep(0.1, 0.7, normalize(in.n_model).z);
    }
    var albedo = base * max(vec3<f32>(1.0) + (tx.color - 1.0) * contrast, vec3<f32>(0.0));
    if (!marked) {
        albedo = albedo * (vec3<f32>(1.0) + m.tone.rgb * wander);
    }
    var slope = tx.slope * m.light.z;
    var rough = tx.rough + m.light.x;
    var cavity = tx.cavity;
    var gloss = m.light.y;
    var soft = m.soft.rgb;
    if (tissue == MUSCLE) {
        // Roughness above one half marks the septa between the fascicles.
        let septum = clamp(tx.rough * 2.0 - 1.0, 0.0, 1.0) * 0.45;
        rough = min(rough, 0.5);
        if (!marked) {
            albedo = mix(albedo, vec3<f32>(0.60, 0.42, 0.27), septum);
        }
        if (second > 0.0) {
            // Fibres of the tendon reach unevenly into the belly.
            second = smoothstep(0.30, 0.72, second + (tx.height - 0.5) * 0.45);
            let grain = 0.86 + 0.18 * tx.height;
            var tendon = vec3<f32>(0.80, 0.72, 0.59) * grain;
            if (marked) { tendon = mix(tendon, base, 0.8); }
            albedo = mix(albedo, tendon, second);
            soft = soft * (1.0 - second);
            slope = slope * (1.0 - 0.45 * second);
            rough = mix(rough, 0.28, second);
        }
    } else if (tissue == BONE) {
        if (second > 0.0) {
            second = smoothstep(0.25, 0.75, second);
            var cart = vec3<f32>(0.74, 0.77, 0.75);
            if (marked) { cart = mix(cart, base, 0.8); }
            albedo = mix(albedo, cart, second);
            slope = slope * (1.0 - 0.85 * second);
            rough = mix(rough, 0.16, second);
            cavity = mix(cavity, 1.0, second);
            gloss = mix(gloss, 1.2, second);
        }
    } else if (tissue == TOOTH) {
        if (second > 0.0 && !marked) {
            // Dentine shows through at the neck, cement covers the root.
            albedo = mix(albedo, vec3<f32>(0.76, 0.63, 0.39), smoothstep(0.0, 0.5, second) * 0.6);
            albedo = mix(albedo, vec3<f32>(0.69, 0.52, 0.27), smoothstep(0.4, 0.9, second));
            rough = mix(rough, 0.45, smoothstep(0.3, 0.8, second));
        }
    } else if (tissue == BRAIN) {
        if (second > 0.0 && !marked) {
            albedo = mix(albedo, vec3<f32>(0.80, 0.71, 0.61), second * 0.85);
        }
    } else if (tissue == FOLIA) {
        let d = in.p_model - FASTIGIUM;
        let q = max(dot(d.yz, d.yz), 1e-5);
        // Waves per metre, across the folia.
        let across = vec3<f32>(0.0, -d.z, d.y) * (FOLIA_PER_TURN / 6.2831853 / q);
        // Uneven widths and a gentle bend, as in the real cortex.
        let bend = 0.9 * drift(in.p_model, 95.0);
        let at = (atan2(d.y, -d.z) / 6.2831853) * FOLIA_PER_TURN + bend;
        let wave = cos(at * 6.2831853);
        // Fades out before the folds get smaller than the pixels.
        let fine = abs(dot(across, mx)) + abs(dot(across, my));
        let seen = 1.0 - smoothstep(0.18, 0.42, fine);
        let groove = pow(clamp(0.5 - 0.5 * wave, 0.0, 1.0), 4.0) * seen;
        let dir = normalize(across);
        let side = (g.view * vec4<f32>(dir, 0.0)).xyz;
        slope = slope + (side - n * dot(side, n)) * (0.55 * sin(at * 6.2831853) * (0.35 + 0.65 * groove) * seen);
        cavity = cavity * (1.0 - 0.60 * groove);
        if (!marked) { albedo = albedo * (1.0 - 0.28 * groove); }
    } else if (tissue == MYOCARDIUM) {
        if (second > 0.02) {
            // Fat along the coronary vessels, with ragged edges.
            let f = g.materials[FAT];
            let scale = f.map.y * 1.8;
            let fat = triplanar(i32(f.map.x), vec2<f32>(0.0), in.p_model * scale, normalize(in.n_model), mx * scale, my * scale);
            let edge = second + 0.10 * drift(in.p_model, 260.0) + 0.05 * drift(in.p_model.zxy, 700.0) + (fat.height - 0.5) * 0.14;
            let share = smoothstep(0.46, 0.80, edge);
            var yellow = vec3<f32>(0.74, 0.44, 0.145) * mix(vec3<f32>(1.0), fat.color, 0.30) * (1.0 + 0.06 * wander);
            if (marked) { yellow = mix(yellow, base, 0.7); }
            albedo = mix(albedo, yellow, share * 0.94);
            slope = mix(slope, fat.slope * 0.30, share);
            rough = mix(rough, fat.rough - 0.03, share);
            cavity = mix(cavity, mix(1.0, fat.cavity, 0.5), share);
        }
    } else if (tissue == GENITAL_SKIN) {
        if (second > 0.0) {
            // Melanin darkens the furrows most and spreads in soft patches.
            let share = clamp(second * (1.0 + 0.16 * drift(in.p_model, 330.0)) + (0.5 - tx.height) * 0.16 * second, 0.0, 1.0);
            if (!marked) { albedo = albedo * mix(vec3<f32>(1.0), vec3<f32>(0.70, 0.53, 0.52), share); }
            rough = rough - 0.07 * second;
        }
    } else if (tissue == VAGINA) {
        if (second > 0.0) {
            // Outside: strands of smooth muscle and connective tissue.
            let w = g.materials[MUSCULAR_WALL];
            let coat = triplanar(i32(w.map.x), vec2<f32>(0.0), in.p_model * w.map.y, normalize(in.n_model), mx * w.map.y, my * w.map.y);
            var pale = vec3<f32>(0.61, 0.29, 0.245) * coat.color * (1.0 + 0.05 * wander);
            if (marked) { pale = mix(pale, base, 0.8); }
            albedo = mix(albedo, pale, second);
            slope = mix(slope, coat.slope * w.light.z, second);
            rough = mix(rough, coat.rough + w.light.x, second);
            cavity = mix(cavity, coat.cavity, second);
            gloss = mix(gloss, w.light.y, second);
        }
    } else if (tissue == IRIS) {
        if (has_uv && !marked) {
            // Ring layout: u = radius in tiles of 40 mm, v = turns.
            let u = mix(in.uv.z, in.uv.x, front);
            let turn = select(in.uv.w, in.uv.y, in.mat.x > 0.5);
            albedo = base * iris_pattern(clamp((u * 40.0 - IRIS_PUPIL) / (IRIS_ROOT - IRIS_PUPIL), 0.0, 1.0), turn * 6.2831853);
        }
    }

    let ng = n;
    n = normalize(n + slope);
    let ndv = clamp(dot(n, v), 0.0, 1.0);

    let key_dir = normalize(vec3<f32>(-0.45, 0.65, 0.62));
    let key_col = vec3<f32>(1.00, 0.93, 0.83) * 1.18;
    let fill_dir = normalize(vec3<f32>(0.75, -0.05, 0.55));
    let fill_col = vec3<f32>(0.60, 0.70, 0.86) * 0.30;
    let rim_dir = normalize(vec3<f32>(0.25, 0.45, -0.85));
    let rim_col = vec3<f32>(0.62, 0.76, 1.00) * 0.30;

    // Wrapped light: firmer than the flat look, so that relief shows.
    let wk = clamp((dot(n, key_dir) + 0.28) / 1.28, 0.0, 1.0);
    let hf = dot(n, fill_dir) * 0.5 + 0.5;
    let up_view = normalize(view_axis(1));
    let hemi = dot(n, up_view) * 0.5 + 0.5;
    let ambient = mix(vec3<f32>(0.115, 0.098, 0.092), vec3<f32>(0.19, 0.205, 0.235), hemi);
    // Surfaces that turn away see less of the room.
    let facing = clamp(dot(ng, v), 0.0, 1.0);
    let turned = smoothstep(0.0, 0.6, facing);
    let open = cavity * mix(0.40, 1.0, turned);
    var c = albedo * (ambient * open + key_col * wk * mix(cavity, 1.0, 0.35) * mix(0.55, 1.0, turned) + fill_col * hf * hf * open);
    // Glow at the edge between light and shadow.
    let edge = clamp(1.0 - abs(dot(ng, key_dir) + 0.05) * 1.6, 0.0, 1.0);
    if (!marked) {
        c = c + soft * edge * cavity;
    }

    // Reflections of the studio: sharper where wet, stronger at the edges.
    let far = smoothstep(0.004, 0.03, length(fwidth(in.p_model)) * 10.0);
    rough = clamp(rough + 0.10 * far, 0.06, 0.95);
    let r = reflect(-v, n);
    let fres = 0.04 + (max(1.0 - rough, 0.04) - 0.04) * pow(1.0 - ndv, 5.0);
    c = c + reflected(r, rough) * fres * gloss * open;
    let rim = pow(1.0 - ndv, 3.0) * clamp(dot(n, rim_dir) * 0.5 + 0.6, 0.0, 1.0);
    c = c + rim_col * rim * open * mix(vec3<f32>(1.0), albedo, 0.5);
    if (in.fx.x > 0.5) {
        c = c * 1.08 + vec3<f32>(0.06) * pow(1.0 - ndv, 2.0);
    }
    var out: Lit;
    out.color = c;
    out.ndv = ndv;
    return out;
}

@fragment
fn fs_opaque(in: VsOut) -> @location(0) vec4<f32> {
    if (in.fx.z > 0.5) {
        // Seen only through the pupil: the choroid swallows the light.
        return vec4<f32>(encode_output(in.albedo.rgb * 0.02), 1.0);
    }
    if (g.params.w > 0.5) {
        // Attachment patches stay flat: their colour is a legend.
        if (in.fx.w < 0.5) {
            let real = shade_real(in);
            return vec4<f32>(encode_output(tonemap(real.color)), 1.0);
        }
    }
    let lit = shade(in);
    return vec4<f32>(encode_output(tonemap(lit.color)), 1.0);
}

// Cornea, lens, humours, conjunctiva: a faint tint, a pale rim and the
// reflection of the window. Premultiplied alpha.
@fragment
fn fs_clear(in: VsOut) -> @location(0) vec4<f32> {
    let v = normalize(-in.p_view);
    var n = normalize(in.n_view);
    if (dot(n, v) < 0.0) {
        n = -n;
    }
    let ndv = clamp(dot(n, v), 0.0, 1.0);
    let key_dir = normalize(vec3<f32>(-0.45, 0.65, 0.62));
    let lit = in.albedo.rgb * (0.25 + 0.75 * clamp(dot(n, key_dir) * 0.6 + 0.4, 0.0, 1.0));
    // Inside a closed eye only the cornea catches the light.
    let open = 1.0 - in.fx.z;
    let marked = select(0.0, 0.45, in.albedo.a > 0.5);
    let alpha = clamp(0.03 + 0.50 * pow(1.0 - ndv, 3.0) + marked + 0.10 * in.fx.x, 0.0, 0.7) * open;
    var gleam = vec3<f32>(0.9) * smoothstep(0.985, 0.995, dot(n, normalize(key_dir + v)));
    if (g.params.w > 0.5) {
        let fres = 0.03 + 0.6 * pow(1.0 - ndv, 5.0);
        gleam = gleam * 0.7 + reflected(reflect(-v, n), 0.05) * fres;
    }
    return vec4<f32>(encode_output(tonemap(lit)) * alpha + encode_output(tonemap(gleam * open)), alpha);
}

@fragment
fn fs_ghost(in: VsOut) -> @location(0) vec4<f32> {
    let lit = shade(in);
    let lum = vec3<f32>(0.2126, 0.7152, 0.0722);
    // Desaturate towards a neutral tone.
    let l = dot(lit.color, lum);
    var c = mix(lit.color, vec3<f32>(l), 0.45);
    let fres = pow(1.0 - lit.ndv, 2.5);
    var a = clamp(g.params.y * (0.55 + 2.2 * fres), 0.0, 0.6);
    // A ghost must read as "faded context" on both themes, so its tone is
    // set against the background (linear, mid-gradient):
    let bg = mix(g.bg_inner.rgb, g.bg_outer.rgb, 0.5);
    let bg_l = dot(bg, lum);
    if (bg_l > 0.25) {
        // Light theme: a light ghost on a light background vanished. Use
        // a shaded, cool tone darker than the background (pencil shading)
        // and a little more opacity.
        let shade_t = clamp(l, 0.0, 1.0);
        c = bg * mix(0.38, 0.62, shade_t) * vec3<f32>(0.92, 0.96, 1.04);
        a = clamp(a * 1.7, 0.0, 0.6);
    } else {
        // Dark theme: lifted like before, and never darker than the
        // background (a shadowed ghost must not read as a dark stain).
        c = c * 1.1 + vec3<f32>(0.03);
        let floor_l = bg_l + 0.18;
        let cl = dot(c, lum);
        if (cl < floor_l) {
            c = c + vec3<f32>(floor_l - cl);
        }
    }
    return vec4<f32>(encode_output(tonemap(c)), a);
}

@fragment
fn fs_outline(in: VsOut) -> @location(0) vec4<f32> {
    return vec4<f32>(encode_output(pass_u.color.rgb), 1.0);
}

// ------------------------------------------------------------ background

struct BgOut {
    @builtin(position) clip: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

@vertex
fn vs_background(@builtin(vertex_index) i: u32) -> BgOut {
    let x = f32((i << 1u) & 2u);
    let y = f32(i & 2u);
    var out: BgOut;
    // Full-screen triangle at the far plane (depth 0 with reverse Z).
    out.clip = vec4<f32>(x * 2.0 - 1.0, 1.0 - y * 2.0, 0.0, 1.0);
    out.uv = vec2<f32>(x, y);
    return out;
}

@fragment
fn fs_background(in: BgOut) -> @location(0) vec4<f32> {
    let aspect = g.viewport.z / max(g.viewport.w, 1.0);
    var d = in.uv - g.bg_center.xy;
    d.x = d.x * aspect;
    let r = length(d) / max(g.bg_center.z, 1e-3);
    let t = smoothstep(0.0, 1.0, clamp(r, 0.0, 1.0));
    // Soft vignette past the radius.
    let vig = 1.0 - 0.12 * clamp(r - 1.0, 0.0, 1.0);
    let c = mix(g.bg_inner.rgb, g.bg_outer.rgb, t) * vig;
    // Tiny ordered dither against banding, applied in sRGB (8-bit) space.
    let p = vec2<u32>(in.clip.xy);
    let dither = (f32((p.x * 7u + p.y * 13u) % 16u) / 16.0 - 0.5) / 255.0;
    let s = linear_to_srgb(c) + vec3<f32>(dither);
    if (g.params.x > 0.5) {
        return vec4<f32>(s, 1.0);
    }
    return vec4<f32>(srgb_to_linear(max(s, vec3<f32>(0.0))), 1.0);
}

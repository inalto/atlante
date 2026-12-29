// Atlante scene shader. WebGL2 / GLES3-level features only: uniforms, one
// RGBA8 data texture read with textureLoad, no storage buffers.

struct Globals {
    view_proj: mat4x4<f32>,
    view: mat4x4<f32>,
    eye: vec4<f32>,
    // x, y, width, height of the viewport in target pixels.
    viewport: vec4<f32>,
    // x: 1 = encode sRGB manually (non-sRGB target), y: ghost alpha,
    // z: attachment push distance (m), w: unused.
    params: vec4<f32>,
    // Background, linear RGB. bg_center.xy in viewport uv, z = radius.
    bg_inner: vec4<f32>,
    bg_outer: vec4<f32>,
    bg_center: vec4<f32>,
};

struct PassParams {
    // x: mode (0 opaque, 1 ghost, 2 outline hull, 3 selection stencil mark),
    // y: outline width (px).
    mode: vec4<f32>,
    // Outline colour, linear RGB.
    color: vec4<f32>,
};

@group(0) @binding(0) var<uniform> g: Globals;
@group(0) @binding(1) var objects: texture_2d<f32>;
@group(1) @binding(0) var<uniform> pass_u: PassParams;

const TEXTURE_WIDTH: u32 = 512u;
const OBJECTS_PER_ROW: u32 = 256u;

struct VsIn {
    @location(0) position: vec3<f32>,
    @location(1) normal: vec4<f32>,
    @location(2) object: u32,
};

struct VsOut {
    // Invariant: the ghost depth pre-pass and the ghost colour pass must
    // compute bit-identical depths (the colour pass tests GreaterEqual).
    @builtin(position) @invariant clip: vec4<f32>,
    @location(0) n_view: vec3<f32>,
    @location(1) p_view: vec3<f32>,
    @location(2) albedo: vec4<f32>,
    // x: hovered, y: selected, z: world-up hemisphere factor (unused here), w: attachment.
    @location(3) fx: vec4<f32>,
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
    let coord = vec2<i32>(i32((v.object % OBJECTS_PER_ROW) * 2u), i32(v.object / OBJECTS_PER_ROW));
    let t0 = textureLoad(objects, coord, 0);
    let t1 = textureLoad(objects, coord + vec2<i32>(1, 0), 0);
    let flags = u32(round(t0.a * 255.0));
    let state = flags & 3u;
    let selected = (flags & 4u) != 0u;
    let hovered = (flags & 8u) != 0u;
    let attachment = (flags & 16u) != 0u;
    let mode = u32(pass_u.mode.x + 0.5);

    var keep = false;
    if (mode == 0u) {
        keep = state == 0u;
    } else if (mode == 1u) {
        keep = state == 1u;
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
    out.fx = vec4<f32>(select(0.0, 1.0, hovered), select(0.0, 1.0, selected), 0.0, select(0.0, 1.0, attachment));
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

@fragment
fn fs_opaque(in: VsOut) -> @location(0) vec4<f32> {
    let lit = shade(in);
    return vec4<f32>(encode_output(tonemap(lit.color)), 1.0);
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

import base64
import io
import json
import os
import numpy as np
from PIL import Image


def periodic_fbm(h, w, octaves=(4, 8, 16, 32), weights=(0.50, 0.25, 0.15, 0.10), seed=42):
    """Generate 100% seamlessly tileable 2D FBM noise in [0, 1] using bilinearly upsampled periodic grids."""
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    w_sum = 0.0
    for freq, wt in zip(octaves, weights):
        fh = max(2, int(freq))
        fw = max(2, int(freq * (w / h)))
        grid = rng.random((fh, fw), dtype=np.float32)
        # Tile 3x3 and resize middle period for seamless bicubic interpolation
        tiled = np.tile(grid, (3, 3))
        img = Image.fromarray((tiled * 255.0).astype(np.uint8), mode="L")
        up = np.asarray(img.resize((w * 3, h * 3), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
        patch = up[h : 2 * h, w : 2 * w]
        acc += patch * wt
        w_sum += wt
    acc /= max(1e-6, w_sum)
    lo, hi = acc.min(), acc.max()
    return (acc - lo) / max(1e-6, hi - lo)


def height_to_normal_gl(height, strength=3.0):
    """Convert seamless height field in [0,1] to OpenGL (+Y) tangent-space normal RGB uint8."""
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    # Note image y goes down while OpenGL texture V/tangent +Y points up -> flip dy sign
    nx = -dx
    ny = dy
    nz = np.ones_like(height, dtype=np.float32)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([(nx * inv) * 0.5 + 0.5, (ny * inv) * 0.5 + 0.5, (nz * inv) * 0.5 + 0.5], axis=-1)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


def encode_webp_data_uri(arr, quality=86, grayscale=False):
    img = Image.fromarray(arr, mode="L" if grayscale else "RGB")
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=6)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/webp;base64,{b64}", len(buf.getvalue())


def make_tile_grout_mask(h, w, nx=2, ny=2, grout_px=3):
    """Return seamless height mask in [0, 1] where 0 = recessed grout and 1 = beveled flat tile."""
    yy, xx = np.mgrid[0:h, 0:w]
    cw, ch = w / nx, h / ny
    dx = np.minimum(xx % cw, cw - (xx % cw))
    dy = np.minimum(yy % ch, ch - (yy % ch))
    d = np.minimum(dx, dy)
    # Soft beveled transition over ~grout_px * 1.8
    mask = np.clip((d - grout_px * 0.55) / (grout_px * 1.15), 0.0, 1.0)
    # Micro subtle edge wear
    wear = periodic_fbm(h, w, (12, 28), (0.6, 0.4), seed=99)
    mask = np.clip(mask - (1.0 - mask) * 0.1 * wear, 0.0, 1.0)
    # Per-tile ID hash
    tid_x = (xx // cw).astype(np.int32)
    tid_y = (yy // ch).astype(np.int32)
    return mask.astype(np.float32), (tid_x * 7 + tid_y * 13)


def gen_marble_porcelain():
    H, W = 512, 512
    mask, tid = make_tile_grout_mask(H, W, nx=2, ny=2, grout_px=3)
    warp_x = periodic_fbm(H, W, (3, 7, 15), (0.55, 0.30, 0.15), seed=101)
    warp_y = periodic_fbm(H, W, (3, 7, 15), (0.55, 0.30, 0.15), seed=102)
    base_n = periodic_fbm(H, W, (4, 10, 22, 48), (0.45, 0.30, 0.15, 0.10), seed=103)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32) / H
    # Offset coordinates per tile so veins look organically cut from different slab regions
    px = xx * 2.0 + tid * 0.37 + warp_x * 0.85
    py = yy * 2.0 + tid * 0.23 + warp_y * 0.85
    vein1 = np.abs(np.sin((px * 2.2 + py * 1.4 + warp_x * 3.1) * np.pi))
    vein1 = np.power(np.clip(1.0 - vein1, 0.0, 1.0), 4.5)
    vein2 = np.abs(np.sin((px * 4.5 - py * 3.2 + warp_y * 4.0) * np.pi))
    vein2 = np.power(np.clip(1.0 - vein2, 0.0, 1.0), 7.0)

    # Warm cream/ivory ceramic base (#e9decb) with warm taupe & ivory mineral streaks
    per_tile_shift = ((tid % 4) - 1.5) * 3.5
    cloud = (base_n - 0.5) * 18.0 + per_tile_shift
    r = 232.0 + cloud - vein1 * 34.0 + vein2 * 12.0
    g = 219.0 + cloud - vein1 * 38.0 + vein2 * 10.0
    b = 199.0 + cloud - vein1 * 42.0 + vein2 * 6.0

    # Grout tint warm sand-grey (#b8aa98)
    tile_rgb = np.stack([r, g, b], axis=-1)
    grout_rgb = np.array([175.0, 162.0, 146.0], dtype=np.float32)[None, None, :]
    rgb = tile_rgb * mask[:, :, None] + grout_rgb * (1.0 - mask[:, :, None])
    albedo = np.clip(rgb, 0, 255).astype(np.uint8)

    # Micro-polish + scuff roughness (polished glaze ~0.12-0.24, veins ~0.26, grout ~0.86)
    scuff = periodic_fbm(H, W, (6, 18, 42), (0.45, 0.35, 0.20), seed=104)
    rough = (0.11 + scuff * 0.14 + vein1 * 0.08) * mask + 0.86 * (1.0 - mask)
    rough_u8 = np.clip(rough * 255.0, 0, 255).astype(np.uint8)

    # Height for OpenGL normal: recessed grout + gentle ceramic pillow warp + fine stone pits
    micro_h = mask * 0.90 + (1.0 - mask) * 0.0 + scuff * 0.025 - vein1 * 0.02
    norm = height_to_normal_gl(micro_h, strength=5.5)
    return albedo, norm, rough_u8


def gen_carrara():
    H, W = 512, 512
    w1 = periodic_fbm(H, W, (3, 7, 16), (0.55, 0.30, 0.15), seed=201)
    w2 = periodic_fbm(H, W, (4, 9, 20), (0.55, 0.30, 0.15), seed=202)
    cloud = periodic_fbm(H, W, (4, 12, 30), (0.5, 0.35, 0.15), seed=203)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32) / H
    v_main = np.power(np.clip(1.0 - np.abs(np.sin((xx * 1.8 + yy * 1.2 + w1 * 2.8) * np.pi)), 0.0, 1.0), 5.0)
    v_gold = np.power(np.clip(1.0 - np.abs(np.sin((xx * 3.1 - yy * 2.4 + w2 * 3.4) * np.pi)), 0.0, 1.0), 9.0)

    c_var = (cloud - 0.5) * 14.0
    r = 244.0 + c_var - v_main * 52.0 - v_gold * 18.0
    g = 245.0 + c_var - v_main * 49.0 - v_gold * 32.0
    b = 247.0 + c_var - v_main * 44.0 - v_gold * 52.0
    albedo = np.clip(np.stack([r, g, b], axis=-1), 0, 255).astype(np.uint8)

    rough = np.clip((0.08 + cloud * 0.10 + v_main * 0.10) * 255.0, 0, 255).astype(np.uint8)
    norm = height_to_normal_gl(cloud * 0.03 - v_main * 0.025, strength=2.6)
    return albedo, norm, rough


def gen_wood(seed_base, base_rgb, dark_rgb, planks=4, gloss=False):
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    plank_w = W / planks
    pid = (xx // plank_w).astype(np.int32)
    dist_edge = np.minimum(xx % plank_w, plank_w - (xx % plank_w))
    seam = np.clip(dist_edge / 2.2, 0.0, 1.0)

    # Organic cathedral wood grain stretched vertically along plank
    warp = periodic_fbm(H, W, (4, 10, 24), (0.60, 0.25, 0.15), seed=seed_base)
    fibers = periodic_fbm(H, W, (12, 36, 72), (0.4, 0.35, 0.25), seed=seed_base + 1)
    u = ((xx % plank_w) / plank_w) * 2.0 - 1.0
    v = yy / H + pid * 0.31
    rings = np.sin((np.sqrt(u * u * 3.2 + 0.04) * 9.0 + warp * 5.2 + np.sin(v * 2.0 * np.pi) * 0.65) * np.pi)
    grain = np.clip(rings * 0.5 + 0.5, 0.0, 1.0)
    # Fine open wood pores
    pores = (fibers > 0.76).astype(np.float32) * 0.35

    t = np.clip(grain * 0.72 + (fibers - 0.5) * 0.25 + pores * 0.2, 0.0, 1.0)
    plank_shift = ((pid % 3) - 1.0) * 0.05
    t = np.clip(t + plank_shift, 0.0, 1.0)

    c0 = np.array(base_rgb, dtype=np.float32)
    c1 = np.array(dark_rgb, dtype=np.float32)
    rgb = c0[None, None, :] * (1.0 - t[:, :, None]) + c1[None, None, :] * t[:, :, None]
    rgb = rgb * (0.42 + 0.58 * seam[:, :, None])
    albedo = np.clip(rgb, 0, 255).astype(np.uint8)

    r_lo = 0.15 if gloss else 0.28
    r_hi = 0.34 if gloss else 0.52
    rough = (r_lo + t * (r_hi - r_lo) + pores * 0.18) * seam + 0.80 * (1.0 - seam)
    rough_u8 = np.clip(rough * 255.0, 0, 255).astype(np.uint8)

    hfield = seam * 0.55 + (1.0 - t) * 0.08 - pores * 0.12
    norm = height_to_normal_gl(hfield, strength=4.2)
    return albedo, norm, rough_u8


def gen_fabric():
    H, W = 256, 256
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    # Crisp fine woven warp & weft yarns + organic bouclé variation
    u = (xx / W) * 64.0 * np.pi * 2.0
    v = (yy / H) * 64.0 * np.pi * 2.0
    warp_thread = (np.sin(u) * 0.5 + 0.5) * (np.cos(v * 0.5) * 0.3 + 0.7)
    weft_thread = (np.cos(v) * 0.5 + 0.5) * (np.sin(u * 0.5) * 0.3 + 0.7)
    weave = np.maximum(warp_thread, weft_thread)
    macro = periodic_fbm(H, W, (4, 12, 28), (0.50, 0.30, 0.20), seed=401)
    fuzz = periodic_fbm(H, W, (32, 64), (0.55, 0.45), seed=402)

    height = weave * 0.55 + macro * 0.25 + fuzz * 0.20
    norm = height_to_normal_gl(height, strength=4.5)
    # Neutral white/warm-grey weave multiplier map (multiplies cleanly with material color)
    tint = np.clip(212.0 + (height - 0.5) * 62.0, 155, 255).astype(np.uint8)
    weave_rgb = np.stack([tint, tint, tint], axis=-1)
    rough = np.clip((0.76 + (1.0 - weave) * 0.18 + (macro - 0.5) * 0.10) * 255.0, 0, 255).astype(np.uint8)
    return weave_rgb, norm, rough


def gen_plaster():
    H, W = 256, 256
    macro = periodic_fbm(H, W, (3, 8, 16), (0.50, 0.30, 0.20), seed=501)
    stipple = periodic_fbm(H, W, (28, 56, 96), (0.40, 0.35, 0.25), seed=502)
    hfield = macro * 0.30 + stipple * 0.70
    norm = height_to_normal_gl(hfield, strength=2.4)
    rough = np.clip((0.76 + macro * 0.14 + (stipple - 0.5) * 0.08) * 255.0, 0, 255).astype(np.uint8)
    return norm, rough


def gen_striped_ceramic(bands_spec, seed_base):
    H, W = 512, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    grain_n = periodic_fbm(H, W, (6, 18, 48), (0.50, 0.30, 0.20), seed=seed_base)
    albedo = np.zeros((H, W, 3), dtype=np.float32)
    grout = np.ones((H, W), dtype=np.float32)
    y0 = 0
    for idx, (col, frac) in enumerate(bands_spec):
        y1 = H if idx == len(bands_spec) - 1 else min(H, y0 + int(round(frac * H)))
        base = np.array(col, dtype=np.float32)
        wave = np.sin((yy[y0:y1] * 0.18 + grain_n[y0:y1] * 6.5) * np.pi) * 0.5 + 0.5
        mod = (wave[:, :, None] - 0.5) * 22.0 + (grain_n[y0:y1, :, None] - 0.5) * 16.0
        albedo[y0:y1] = np.clip(base[None, None, :] + mod, 0, 255)
        grout[y0 : min(H, y0 + 2), :] = 0.0
        grout[max(0, y1 - 1) : y1, :] = 0.0
        y0 = y1
    # Vertical tile joints every 128px
    vx = xx % 128.0
    grout *= np.clip(np.minimum(vx, 128.0 - vx) / 1.8, 0.0, 1.0)

    grout_col = np.array([228.0, 222.0, 215.0], dtype=np.float32)[None, None, :]
    albedo = albedo * grout[:, :, None] + grout_col * (1.0 - grout[:, :, None])
    albedo_u8 = np.clip(albedo, 0, 255).astype(np.uint8)
    rough_u8 = np.clip(((0.12 + grain_n * 0.09) * grout + 0.85 * (1.0 - grout)) * 255.0, 0, 255).astype(np.uint8)
    norm = height_to_normal_gl(grout * 0.85 + grain_n * 0.06, strength=4.8)
    return albedo_u8, norm, rough_u8


def gen_interior_ibl():
    """High-contrast architectural interior light probe (equirectangular 512x256) for rich PMREM reflections."""
    H, W = 256, 512
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W  # [0,1] azimuth
    v = yy / H  # [0,1] top(ceiling) -> horizon -> bottom(floor)

    # Vertical gradient: off-white ceiling -> warm ambient mid -> warm beige travertine floor bounce
    ceil_w = np.clip(1.0 - v * 2.1, 0.0, 1.0)
    floor_w = np.clip((v - 0.52) * 2.1, 0.0, 1.0)
    wall_w = np.clip(1.0 - ceil_w - floor_w, 0.0, 1.0)

    r = ceil_w * 215.0 + wall_w * 110.0 + floor_w * 145.0
    g = ceil_w * 208.0 + wall_w * 102.0 + floor_w * 126.0
    b = ceil_w * 195.0 + wall_w * 95.0 + floor_w * 104.0

    # Two warm/cool window lightboxes + ceiling cove strips for crisp glossy highlights
    win1 = ((u > 0.14) & (u < 0.28) & (v > 0.22) & (v < 0.62)).astype(np.float32)
    win2 = ((u > 0.66) & (u < 0.78) & (v > 0.26) & (v < 0.58)).astype(np.float32)
    cove = ((v > 0.10) & (v < 0.15) & (((u * 6.0) % 1.0) < 0.65)).astype(np.float32)

    r = np.clip(r + win1 * 185.0 + win2 * 165.0 + cove * 120.0, 0, 255)
    g = np.clip(g + win1 * 195.0 + win2 * 150.0 + cove * 100.0, 0, 255)
    b = np.clip(b + win1 * 210.0 + win2 * 125.0 + cove * 65.0, 0, 255)
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def main():
    out_dir = r"C:\Users\Habib\Desktop\شقتي"
    out_path = os.path.join(out_dir, "pbr_textures.js")

    m_alb, m_nrm, m_rgh = gen_marble_porcelain()
    c_alb, c_nrm, c_rgh = gen_carrara()
    w_alb, w_nrm, w_rgh = gen_wood(301, (108, 66, 36), (48, 24, 11), planks=3, gloss=True)
    o_alb, o_nrm, o_rgh = gen_wood(321, (164, 122, 80), (108, 74, 42), planks=4, gloss=False)
    f_wve, f_nrm, f_rgh = gen_fabric()
    p_nrm, p_rgh = gen_plaster()
    k_alb, k_nrm, k_rgh = gen_striped_ceramic(
        [
            ((74, 49, 35), 0.14),
            ((143, 120, 104), 0.14),
            ((110, 86, 69), 0.12),
            ((207, 194, 180), 0.14),
            ((84, 56, 40), 0.14),
            ((184, 165, 148), 0.16),
            ((63, 40, 27), 0.16),
        ],
        seed_base=601,
    )
    b_alb, b_nrm, b_rgh = gen_striped_ceramic(
        [
            ((69, 45, 32), 0.125),
            ((159, 139, 124), 0.125),
            ((97, 72, 56), 0.125),
            ((210, 197, 184), 0.125),
            ((77, 51, 36), 0.125),
            ((183, 166, 151), 0.125),
            ((58, 36, 25), 0.125),
            ((201, 186, 176), 0.125),
        ],
        seed_base=611,
    )
    ibl_rgb = gen_interior_ibl()

    specs = [
        ("marble_albedo", m_alb, 84, False),
        ("marble_normal", m_nrm, 82, False),
        ("marble_rough", m_rgh, 80, True),
        ("carrara_albedo", c_alb, 84, False),
        ("carrara_normal", c_nrm, 80, False),
        ("carrara_rough", c_rgh, 78, True),
        ("walnut_albedo", w_alb, 84, False),
        ("walnut_normal", w_nrm, 82, False),
        ("walnut_rough", w_rgh, 78, True),
        ("oak_albedo", o_alb, 84, False),
        ("oak_normal", o_nrm, 82, False),
        ("oak_rough", o_rgh, 78, True),
        ("fabric_weave", f_wve, 80, False),
        ("fabric_normal", f_nrm, 80, False),
        ("fabric_rough", f_rgh, 78, True),
        ("plaster_normal", p_nrm, 78, False),
        ("plaster_rough", p_rgh, 76, True),
        ("kitchen_albedo", k_alb, 82, False),
        ("kitchen_normal", k_nrm, 80, False),
        ("kitchen_rough", k_rgh, 76, True),
        ("bath_albedo", b_alb, 82, False),
        ("bath_normal", b_nrm, 80, False),
        ("bath_rough", b_rgh, 76, True),
        ("interior_ibl", ibl_rgb, 84, False),
    ]

    bundle = {}
    total_raw = 0
    for key, arr, q, gray in specs:
        uri, sz = encode_webp_data_uri(arr, quality=q, grayscale=gray)
        bundle[key] = uri
        total_raw += sz
        print(f"  {key:16s} -> {sz/1024:6.1f} KB ({arr.shape[1]}x{arr.shape[0]})")

    js_content = (
        "// Auto-generated Multi-Channel Seamless PBR Texture Pack (NOVA ARCH 10.0 PHOTOREALISM)\n"
        f"window.NOVA_PBR_TEXTURES = {json.dumps(bundle, separators=(',', ':'))};\n"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(js_content)
    print(f"Wrote {out_path} ({os.path.getsize(out_path)/1024:.1f} KB, raw WebP {total_raw/1024:.1f} KB)")


if __name__ == "__main__":
    main()

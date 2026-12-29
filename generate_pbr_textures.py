import base64
import io
import json
import os
import urllib.request
import numpy as np
from PIL import Image, ImageOps

OUT_DIR = r"C:\Users\Habib\Desktop\شقتي"
SCRATCH_DIR = r"C:\Users\Habib\.gemini\antigravity\brain\0c17be0c-7ff9-4704-add0-a27824522a55\scratch"
CACHE_DIR = os.path.join(SCRATCH_DIR, "polyhaven_cache")
os.makedirs(CACHE_DIR, exist_ok=True)


def periodic_fbm(h, w, octaves=(4, 8, 16, 32), weights=(0.50, 0.25, 0.15, 0.10), seed=42):
    rng = np.random.default_rng(seed)
    acc = np.zeros((h, w), dtype=np.float32)
    w_sum = 0.0
    for freq, wt in zip(octaves, weights):
        fh = max(2, int(freq))
        fw = max(2, int(freq * (w / h)))
        grid = rng.random((fh, fw), dtype=np.float32)
        tiled = np.tile(grid, (3, 3))
        img = Image.fromarray((tiled * 255.0).astype(np.uint8), mode="L")
        up = np.asarray(img.resize((w * 3, h * 3), Image.Resampling.BICUBIC), dtype=np.float32) / 255.0
        acc += up[h : 2 * h, w : 2 * w] * wt
        w_sum += wt
    acc /= max(1e-6, w_sum)
    lo, hi = acc.min(), acc.max()
    return (acc - lo) / max(1e-6, hi - lo)


def height_to_normal_gl(height, strength=3.0):
    dx = (np.roll(height, -1, axis=1) - np.roll(height, 1, axis=1)) * 0.5 * strength
    dy = (np.roll(height, -1, axis=0) - np.roll(height, 1, axis=0)) * 0.5 * strength
    nx = -dx
    ny = dy
    nz = np.ones_like(height, dtype=np.float32)
    inv = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz + 1e-8)
    rgb = np.stack([(nx * inv) * 0.5 + 0.5, (ny * inv) * 0.5 + 0.5, (nz * inv) * 0.5 + 0.5], axis=-1)
    return np.clip(rgb * 255.0, 0, 255).astype(np.uint8)


def encode_webp_data_uri(arr, quality=84, grayscale=False):
    img = Image.fromarray(arr, mode="L" if grayscale else "RGB")
    buf = io.BytesIO()
    img.save(buf, format="WEBP", quality=quality, method=6)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/webp;base64,{b64}", len(buf.getvalue())


def fetch_polyhaven_asset(asset_id, map_keys=("Diffuse", "nor_gl", "Rough"), res="1k"):
    """Download real CC0 photoscanned maps from Poly Haven API with local disk caching."""
    meta_path = os.path.join(CACHE_DIR, f"{asset_id}_files.json")
    if not os.path.exists(meta_path):
        req = urllib.request.Request(f"https://api.polyhaven.com/files/{asset_id}", headers={"User-Agent": "Mozilla/5.0"})
        raw = urllib.request.urlopen(req, timeout=20).read().decode("utf-8")
        with open(meta_path, "w", encoding="utf-8") as f:
            f.write(raw)
    with open(meta_path, "r", encoding="utf-8") as f:
        meta = json.load(f)

    out = {}
    for k in map_keys:
        if k not in meta or res not in meta[k]:
            continue
        ext = "jpg" if "jpg" in meta[k][res] else next(iter(meta[k][res]))
        url = meta[k][res][ext]["url"]
        local_fn = os.path.join(CACHE_DIR, f"{asset_id}_{k}_{res}.{ext}")
        if not os.path.exists(local_fn):
            print(f"  Downloading {asset_id}/{k} ({res})...")
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            data = urllib.request.urlopen(req, timeout=30).read()
            with open(local_fn, "wb") as f:
                f.write(data)
        out[k] = local_fn
    return out


def load_resized_rgb(path, size):
    img = Image.open(path).convert("RGB").resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=np.float32)


def load_resized_gray(path, size):
    img = Image.open(path).convert("L").resize((size, size), Image.Resampling.LANCZOS)
    return np.asarray(img, dtype=np.float32)


def make_tile_grout_mask(h, w, nx=2, ny=2, grout_px=3):
    yy, xx = np.mgrid[0:h, 0:w]
    cw, ch = w / nx, h / ny
    dx = np.minimum(xx % cw, cw - (xx % cw))
    dy = np.minimum(yy % ch, ch - (yy % ch))
    d = np.minimum(dx, dy)
    mask = np.clip((d - grout_px * 0.55) / (grout_px * 1.15), 0.0, 1.0)
    return mask.astype(np.float32)


def build_real_marble_porcelain(ph_marble):
    S = 512
    # marble_01 IS authentic beige travertine/porcelain tile — preserve full natural veining & stone pores!
    raw_alb = load_resized_rgb(ph_marble["Diffuse"], S)
    raw_nrm = load_resized_rgb(ph_marble["nor_gl"], S).astype(np.uint8)
    raw_rgh = load_resized_gray(ph_marble["Rough"], S)

    # Gentle warm ivory lift (+12%) preserving full micro-contrast and real grout seams
    albedo = np.clip(raw_alb * np.array([1.14, 1.13, 1.11])[None, None, :] + 10.0, 0, 255).astype(np.uint8)
    # Remap scanned stone roughness into glossy porcelain glaze (~0.05-0.41) with matte grout seams (~0.85)
    r_norm = raw_rgh / 255.0
    rgh_mapped = np.clip(0.05 + r_norm * 0.36, 0.05, 0.85)
    rough_u8 = (rgh_mapped * 255.0).astype(np.uint8)
    return albedo, raw_nrm, rough_u8


def build_real_carrara(ph_marble):
    S = 512
    raw_alb = load_resized_rgb(ph_marble["Diffuse"], S) / 255.0
    raw_nrm = load_resized_rgb(ph_marble["nor_gl"], S).astype(np.uint8)
    raw_rgh = load_resized_gray(ph_marble["Rough"], S) / 255.0
    lum = raw_alb[:, :, 0] * 0.3 + raw_alb[:, :, 1] * 0.59 + raw_alb[:, :, 2] * 0.11
    c = np.clip(0.76 + (lum - 0.5) * 0.42, 0.35, 1.0)
    albedo = np.clip(np.stack([c * 246.0, c * 247.0, c * 250.0], axis=-1), 0, 255).astype(np.uint8)
    rough_u8 = np.clip((0.06 + raw_rgh * 0.18) * 255.0, 0, 255).astype(np.uint8)
    return albedo, raw_nrm, rough_u8


def build_real_wood(ph_wood, size=512):
    raw_alb = np.clip(load_resized_rgb(ph_wood["Diffuse"], size) / 255.0, 0.0, 1.0)
    alb = np.clip((raw_alb ** 1.08) * 255.0, 0, 255).astype(np.uint8)
    nrm = np.clip(load_resized_rgb(ph_wood["nor_gl"], size), 0, 255).astype(np.uint8)
    rgh = np.clip(load_resized_gray(ph_wood["Rough"], size), 0, 255).astype(np.uint8)
    return alb, nrm, rgh


def build_real_fabric(ph_fabric, size=256):
    # Normalize RGB weave to crisp high-contrast range (~158..255) so material colors stay true without looking flat
    raw_alb = load_resized_rgb(ph_fabric["Diffuse"], size)
    lum = raw_alb[:, :, 0] * 0.3 + raw_alb[:, :, 1] * 0.59 + raw_alb[:, :, 2] * 0.11
    lo, hi = np.percentile(lum, 2), np.percentile(lum, 98)
    norm_l = np.clip((lum - lo) / max(1.0, hi - lo), 0.0, 1.0)
    w_val = np.clip(158.0 + norm_l * 97.0, 140, 255).astype(np.uint8)
    weave = np.stack([w_val, w_val, w_val], axis=-1)
    nrm = np.clip(load_resized_rgb(ph_fabric["nor_gl"], size), 0, 255).astype(np.uint8)
    rgh = np.clip(load_resized_gray(ph_fabric["Rough"], size) * 0.5 + 115.0, 150, 250).astype(np.uint8)
    return weave, nrm, rgh


def build_real_plaster(ph_plaster, size=256):
    raw_nrm = load_resized_rgb(ph_plaster["nor_gl"], size)
    raw_rgh = load_resized_gray(ph_plaster["Rough"], size)
    # Reinforce subtle roller stipple micro-grain onto scanned plaster normal & roughness
    stipple = periodic_fbm(size, size, (16, 36, 72), (0.45, 0.35, 0.20), seed=505)
    stip_nrm = height_to_normal_gl(stipple, strength=1.8).astype(np.float32)
    nrm = np.clip(raw_nrm * 0.55 + stip_nrm * 0.45, 0, 255).astype(np.uint8)
    rgh = np.clip(raw_rgh * 0.5 + (175.0 + stipple * 55.0) * 0.5, 165, 248).astype(np.uint8)
    return nrm, rgh


def gen_striped_ceramic(bands_spec, wood_nrm_arr, seed_base):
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
        mod = (wave[:, :, None] - 0.5) * 20.0 + (grain_n[y0:y1, :, None] - 0.5) * 16.0
        albedo[y0:y1] = np.clip(base[None, None, :] + mod, 0, 255)
        grout[y0 : min(H, y0 + 2), :] = 0.0
        grout[max(0, y1 - 1) : y1, :] = 0.0
        y0 = y1
    vx = xx % 128.0
    grout *= np.clip(np.minimum(vx, 128.0 - vx) / 1.8, 0.0, 1.0)
    grout_col = np.array([228.0, 222.0, 215.0], dtype=np.float32)[None, None, :]
    albedo_u8 = np.clip(albedo * grout[:, :, None] + grout_col * (1.0 - grout[:, :, None]), 0, 255).astype(np.uint8)
    rough_u8 = np.clip(((0.12 + grain_n * 0.09) * grout + 0.85 * (1.0 - grout)) * 255.0, 0, 255).astype(np.uint8)
    grout_nrm = height_to_normal_gl(grout * 0.85, strength=4.8).astype(np.float32)
    nrm_u8 = np.clip(wood_nrm_arr.astype(np.float32) * 0.45 + grout_nrm * 0.55, 0, 255).astype(np.uint8)
    return albedo_u8, nrm_u8, rough_u8


def gen_interior_ibl():
    import cv2
    H, W = 512, 1024
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = xx / W
    v = yy / H
    ceil_w = np.clip(1.0 - v * 2.2, 0.0, 1.0)
    floor_w = np.clip((v - 0.54) * 2.2, 0.0, 1.0)
    wall_w = np.clip(1.0 - ceil_w - floor_w, 0.0, 1.0)

    r = ceil_w * 185.0 + wall_w * 42.0 + floor_w * 58.0
    g = ceil_w * 175.0 + wall_w * 38.0 + floor_w * 48.0
    b = ceil_w * 160.0 + wall_w * 35.0 + floor_w * 38.0

    # Two bright softbox daylight window rectangles
    win1 = ((u > 0.13) & (u < 0.27) & (v > 0.23) & (v < 0.60)).astype(np.float32)
    win2 = ((u > 0.65) & (u < 0.77) & (v > 0.25) & (v < 0.58)).astype(np.float32)
    # Crisp 3000K warm ceiling cove light strips
    cove = ((v > 0.09) & (v < 0.145) & (((u * 6.0) % 1.0) < 0.72)).astype(np.float32)
    # Bright recessed ceiling downlight spots
    spots = np.zeros((H, W), dtype=np.float32)
    for su in (0.10, 0.24, 0.38, 0.52, 0.68, 0.84, 0.94):
        for sv in (0.06, 0.17):
            dist2 = ((u - su) * 2.0) ** 2 + (v - sv) ** 2
            spots += np.exp(-dist2 / 0.00045)
    spots = np.clip(spots, 0.0, 1.0)

    add_r = (win1 + win2) * 220.0 + cove * 210.0 + spots * 205.0
    add_g = (win1 + win2) * 225.0 + cove * 185.0 + spots * 192.0
    add_b = (win1 + win2) * 235.0 + cove * 130.0 + spots * 165.0

    img_f = np.stack([np.clip(r + add_r, 0, 255), np.clip(g + add_g, 0, 255), np.clip(b + add_b, 0, 255)], axis=-1)
    img_f = cv2.GaussianBlur(img_f, (21, 21), sigmaX=7.5, sigmaY=7.5)
    return np.clip(img_f, 0, 255).astype(np.uint8)


def gen_wall_vertical_gi():
    S = 256
    yy, _ = np.mgrid[0:S, 0:S].astype(np.float32)
    v_top = yy / S  # 0.0 = ceiling junction, 1.0 = floor/baseboard junction
    mottle = periodic_fbm(S, S, (4, 10, 24), (0.50, 0.32, 0.18), seed=707) - 0.5

    # Vertical GI profile: warm 3000K cove top wash (0..18%), ivory plaster mid (18..82%), baseboard AO (82..100%)
    top_w = np.clip(1.0 - v_top / 0.22, 0.0, 1.0) ** 1.4
    bot_w = np.clip((v_top - 0.78) / 0.22, 0.0, 1.0) ** 1.35

    base_r = 234.0 + top_w * (255.0 - 234.0) - bot_w * (234.0 - 186.0)
    base_g = 229.0 + top_w * (245.0 - 229.0) - bot_w * (229.0 - 178.0)
    base_b = 220.0 + top_w * (224.0 - 220.0) - bot_w * (220.0 - 168.0)

    r = np.clip(base_r + mottle * 11.0, 0, 255)
    g = np.clip(base_g + mottle * 10.5, 0, 255)
    b = np.clip(base_b + mottle * 10.0, 0, 255)
    return np.stack([r, g, b], axis=-1).astype(np.uint8)


def main():
    print("Fetching real photoscanned CC0 PBR maps from Poly Haven...")
    ph_marble  = fetch_polyhaven_asset("marble_01")
    ph_walnut  = fetch_polyhaven_asset("american_walnut_veneer")
    ph_oak     = fetch_polyhaven_asset("oak_veneer_01")
    ph_fabric  = fetch_polyhaven_asset("curly_teddy_natural")
    ph_plaster = fetch_polyhaven_asset("beige_wall_001")

    m_alb, m_nrm, m_rgh = build_real_marble_porcelain(ph_marble)
    c_alb, c_nrm, c_rgh = build_real_carrara(ph_marble)
    w_alb, w_nrm, w_rgh = build_real_wood(ph_walnut, 512)
    o_alb, o_nrm, o_rgh = build_real_wood(ph_oak, 512)
    f_wve, f_nrm, f_rgh = build_real_fabric(ph_fabric, 256)
    p_nrm, p_rgh        = build_real_plaster(ph_plaster, 256)

    k_alb, k_nrm, k_rgh = gen_striped_ceramic(
        [
            ((74, 49, 35), 0.14), ((143, 120, 104), 0.14), ((110, 86, 69), 0.12),
            ((207, 194, 180), 0.14), ((84, 56, 40), 0.14), ((184, 165, 148), 0.16), ((63, 40, 27), 0.16),
        ],
        o_nrm, 601,
    )
    b_alb, b_nrm, b_rgh = gen_striped_ceramic(
        [
            ((69, 45, 32), 0.125), ((159, 139, 124), 0.125), ((97, 72, 56), 0.125), ((210, 197, 184), 0.125),
            ((77, 51, 36), 0.125), ((183, 166, 151), 0.125), ((58, 36, 25), 0.125), ((201, 186, 176), 0.125),
        ],
        o_nrm, 611,
    )
    ibl_rgb = gen_interior_ibl()
    wall_gi_rgb = gen_wall_vertical_gi()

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
        ("fabric_weave", f_wve, 82, False),
        ("fabric_normal", f_nrm, 80, False),
        ("fabric_rough", f_rgh, 78, True),
        ("plaster_normal", p_nrm, 78, False),
        ("plaster_rough", p_rgh, 76, True),
        ("wall_gi_map", wall_gi_rgb, 84, False),
        ("kitchen_albedo", k_alb, 82, False),
        ("kitchen_normal", k_nrm, 80, False),
        ("kitchen_rough", k_rgh, 76, True),
        ("bath_albedo", b_alb, 82, False),
        ("bath_normal", b_nrm, 80, False),
        ("bath_rough", b_rgh, 76, True),
        ("interior_ibl", ibl_rgb, 84, False),
    ]

    bundle = {}
    for key, arr, q, gray in specs:
        uri, sz = encode_webp_data_uri(arr, quality=q, grayscale=gray)
        bundle[key] = uri
        print(f"  {key:16s} -> {sz/1024:6.1f} KB")

    # Include Blender Cycles baked Global Illumination lightmaps (bilaterally smoothed for silky GI)
    import cv2
    for lm_key, lm_file in [("cycles_floor_lm", "cycles_floor_lm.png"), ("cycles_ceil_lm", "cycles_ceil_lm.png")]:
        lm_path = os.path.join(SCRATCH_DIR, lm_file)
        if os.path.exists(lm_path):
            bgr = cv2.imread(lm_path)
            bgr = cv2.resize(bgr, (512, 512), interpolation=cv2.INTER_AREA)
            bgr = cv2.bilateralFilter(bgr, d=9, sigmaColor=24, sigmaSpace=9)
            bgr = cv2.bilateralFilter(bgr, d=7, sigmaColor=18, sigmaSpace=7)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            im = Image.fromarray(rgb, mode="RGB")
            buf = io.BytesIO()
            im.save(buf, format="WEBP", quality=86, method=6)
            bundle[lm_key] = "data:image/webp;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            print(f"  {lm_key:16s} -> {len(buf.getvalue())/1024:6.1f} KB (Cycles GI denoised)")

    out_path = os.path.join(OUT_DIR, "pbr_textures.js")
    js_content = (
        "// Photoscanned CC0 Poly Haven PBR + Blender Cycles GI Lightmap Pack (NOVA ARCH 10.0)\n"
        f"window.NOVA_PBR_TEXTURES = {json.dumps(bundle, separators=(',', ':'))};\n"
    )
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(js_content)
    print(f"Wrote {out_path} ({os.path.getsize(out_path)/1024:.1f} KB)")


if __name__ == "__main__":
    main()

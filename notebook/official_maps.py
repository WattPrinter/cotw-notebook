"""Official in-game full-color topographic reserve maps & real per-species habitat color-band overlays.

Reads pre-bundled assets from `notebook/data/official_maps/r{id}/` first,
falls back to persistent disk cache in `%LOCALAPPDATA%\\COTWNotebook\\official_maps\\r{id}\\`,
and fetches on-demand from mathartbang.com/deca/hp/ (same official COTW in-game map tiles
and species drink/feed/rest habitat zone masks).
"""
from __future__ import annotations

from collections import deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
import io
import json
from pathlib import Path
import urllib.request
import numpy as np
from PIL import Image, ImageFilter

from . import fur_gallery, paths
from .reserves import ReserveInfo

BASE_URL = "https://mathartbang.com/deca/hp/"
HEADERS = {"User-Agent": "COTWNotebook/1.0"}

# Map our species_db codes / normalized names to DECA layer species slugs when they differ
DECA_SPECIES_ALIASES = {
    "mountainlion": "puma",
    "pronghorn": "prong_horn",
    "merriamturkey": "turkey",
    "rockymountainelk": "rocky_mountain_elk",
    "plainsbison": "plains_bison",
    "bighornsheep": "bighorn_sheep",
    "mountaingoat": "mountain_goat",
    "muledeer": "mule_deer",
    "blackbear": "black_bear",
    "whitetaildeer": "whitetail_deer",
    "blacktaildeer": "blacktail_deer",
    "reddeer": "red_deer",
    "fallowdeer": "fallow_deer",
    "roedeer": "roe_deer",
    "graywolf": "gray_wolf",
    "grizzlybear": "grizzly_bear",
    "brownbear": "brown_bear",
}

PHASE_COLORS: dict[str, tuple[int, int, int]] = {
    "drink": (255, 255, 255),  # crisp pure white for high contrast over blue water
    "feed": (72, 224, 118),    # vibrant meadow green
    "rest": (245, 178, 66),    # warm amber gold
}

PHASE_BASE_ALPHA: dict[str, float] = {
    "drink": 0.76,  # crisp bright white over blue lakes/rivers
    "feed": 0.52,
    "rest": 0.54,
}


def _fetch_bytes(rel_url: str, timeout: float = 12.0) -> bytes | None:
    url = BASE_URL + rel_url.lstrip("/")
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except Exception:
        return None


def _bundled_dir(reserve_id: int) -> Path:
    return paths.package_data_dir() / "official_maps" / f"r{reserve_id}"


def _cache_dir(reserve_id: int) -> Path:
    d = paths.data_dir() / "official_maps" / f"r{reserve_id}"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _load_layers_meta(reserve_id: int) -> list[dict] | None:
    for folder in (_bundled_dir(reserve_id), _cache_dir(reserve_id)):
        p = folder / "layers.json"
        if p.is_file():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
    raw = _fetch_bytes(f"data/r{reserve_id}/layers.json")
    if not raw:
        return None
    try:
        meta = json.loads(raw.decode("utf-8"))
        cache_p = _cache_dir(reserve_id) / "layers.json"
        cache_p.write_bytes(raw)
        return meta
    except Exception:
        return None


def _project_image_to_reserve(
    src_img: Image.Image,
    src_bounds: list[list[float]],
    reserve: ReserveInfo,
    out_size: tuple[int, int],
) -> Image.Image:
    """Crop/place an image covering src_bounds [[min_x, min_z], [max_x, max_z]]
    onto the exact coordinate frame of `reserve` at `out_size` (w, h).
    """
    sx0, sz0 = float(src_bounds[0][0]), float(src_bounds[0][1])
    sx1, sz1 = float(src_bounds[1][0]), float(src_bounds[1][1])
    sdx, sdz = sx1 - sx0, sz1 - sz0
    if sdx <= 0 or sdz <= 0:
        return src_img.resize(out_size, Image.Resampling.LANCZOS)

    sw, sh = src_img.size
    ow, oh = out_size
    # Determine where the source image lands inside the reserve's [min_x..max_x, min_z..max_z]
    rdx = reserve.max_x - reserve.min_x
    rdz = reserve.max_z - reserve.min_z

    # If src covers >= reserve (like t_topo 16384m tile map), crop directly for crispness!
    if sx0 <= reserve.min_x + 1 and sx1 >= reserve.max_x - 1 and sz0 <= reserve.min_z + 1 and sz1 >= reserve.max_z - 1:
        px0 = (reserve.min_x - sx0) / sdx * sw
        px1 = (reserve.max_x - sx0) / sdx * sw
        if reserve.flip_z:
            py0 = (sz1 - reserve.max_z) / sdz * sh
            py1 = (sz1 - reserve.min_z) / sdz * sh
        else:
            py0 = (reserve.min_z - sz0) / sdz * sh
            py1 = (reserve.max_z - sz0) / sdz * sh
        cropped = src_img.crop((int(round(px0)), int(round(py0)), int(round(px1)), int(round(py1))))
        return cropped.resize((ow, oh), Image.Resampling.LANCZOS)

    # Otherwise (like species habitat mask covering playable sub-region), composite onto transparent RGBA canvas
    canvas = Image.new("RGBA", (ow, oh), (0, 0, 0, 0))
    u0 = (sx0 - reserve.min_x) / rdx
    u1 = (sx1 - reserve.min_x) / rdx
    if reserve.flip_z:
        v0 = (reserve.max_z - sz1) / rdz
        v1 = (reserve.max_z - sz0) / rdz
    else:
        v0 = (sz0 - reserve.min_z) / rdz
        v1 = (sz1 - reserve.min_z) / rdz
    dx0, dx1 = int(round(u0 * ow)), int(round(u1 * ow))
    dy0, dy1 = int(round(v0 * oh)), int(round(v1 * oh))
    tw, th = max(1, dx1 - dx0), max(1, dy1 - dy0)
    resized = src_img.convert("RGBA").resize((tw, th), Image.Resampling.BILINEAR)
    canvas.alpha_composite(resized, (dx0, dy0))
    return canvas


def build_official_topo_map(reserve: ReserveInfo, *, zoom: int = 3, save_to: Path | None = None) -> Image.Image | None:
    """Stitch the official in-game color topographic map tiles for `reserve`."""
    meta = _load_layers_meta(reserve.reserve_id)
    if not meta:
        return None
    topo = next((m for m in meta if str(m.get("name", "")).lower().startswith("topographic") and m.get("layer_type") == "tile_map"), None)
    if not topo:
        return None
    url_tpl = str(topo["url"])
    bounds = topo["bounds"]
    z = min(zoom, int(topo.get("max_zoom") or 3))
    grid = 1 << z  # zoom 2 -> 4x4 (1024px), zoom 3 -> 8x8 (2048px)
    tile_sz = 256
    stitched = Image.new("RGB", (grid * tile_sz, grid * tile_sz), (22, 32, 26))

    coords = [(x, y) for y in range(grid) for x in range(grid)]

    def fetch_tile(xy):
        tx, ty = xy
        raw = _fetch_bytes(url_tpl.replace("{z}", str(z)).replace("{x}", str(tx)).replace("{y}", str(ty)))
        return tx, ty, raw

    ok_tiles = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        for tx, ty, raw in pool.map(fetch_tile, coords):
            if raw:
                try:
                    with Image.open(io.BytesIO(raw)) as tile:
                        stitched.paste(tile.convert("RGB"), (tx * tile_sz, ty * tile_sz))
                        ok_tiles += 1
                except Exception:
                    pass
    if ok_tiles == 0:
        return None

    # Crop to exact reserve playable coordinate bounds at crisp 1280px aspect-preserving size
    aspect = abs(reserve.max_x - reserve.min_x) / max(1.0, abs(reserve.max_z - reserve.min_z))
    if aspect >= 1.0:
        out_w, out_h = 1280, max(256, int(round(1280 / aspect)))
    else:
        out_h, out_w = 1280, max(256, int(round(1280 * aspect)))
    final_img = _project_image_to_reserve(stitched, bounds, reserve, (out_w, out_h)).convert("RGB")
    target = save_to or (_cache_dir(reserve.reserve_id) / "topo.jpg")
    target.parent.mkdir(parents=True, exist_ok=True)
    final_img.save(target, format="JPEG", quality=92)
    return final_img


@lru_cache(maxsize=24)
def get_official_topo_map(reserve: ReserveInfo, *, allow_fetch: bool = False) -> Image.Image | None:
    """Return cached/bundled official in-game color topographic map if present."""
    for folder in (_bundled_dir(reserve.reserve_id), _cache_dir(reserve.reserve_id)):
        for fn in ("topo.jpg", "topo.png"):
            p = folder / fn
            if p.is_file():
                try:
                    with Image.open(p) as im:
                        return im.convert("RGB")
                except Exception:
                    pass
    if allow_fetch:
        return build_official_topo_map(reserve)
    return None


def _match_species_layer(meta: list[dict], species_code: str, species_en: str, phase: str) -> dict | None:
    phase_word = {"drink": "drinking", "feed": "feeding", "rest": "resting"}.get(phase, "drinking")
    norm_en = fur_gallery.normalize(species_en)
    norm_code = fur_gallery.normalize(species_code)
    alias = fur_gallery.normalize(DECA_SPECIES_ALIASES.get(norm_en, DECA_SPECIES_ALIASES.get(norm_code, "")))
    candidates = {norm_en, norm_code}
    if alias:
        candidates.add(alias)

    for item in meta:
        if item.get("layer_type") != "image":
            continue
        name = str(item.get("name") or "")
        if ":" not in name:
            continue
        sp_part, kind_part = name.split(":", 1)
        if kind_part.strip().lower() != phase_word:
            continue
        sp_norm = fur_gallery.normalize(sp_part)
        if sp_norm in candidates or any(c and (c in sp_norm or sp_norm in c) for c in candidates):
            return item
    return None


def _tint_habitat_mask(mask_rgba: Image.Image, phase: str, weight: float = 1.0, hourly_shift: float | None = None) -> Image.Image:
    """Recolor a habitat zone mask into a clean translucent game-style color band.

    When `hourly_shift` (0.0 .. 1.0) is provided, applies a smooth directional/core
    density modulation so every single 1-hour step inside a multi-hour phase visibly
    evolves (arrival -> peak core -> departure shift) rather than staying static.
    """
    r_c, g_c, b_c = PHASE_COLORS.get(phase, PHASE_COLORS["drink"])
    base_a = PHASE_BASE_ALPHA.get(phase, 0.52) * max(0.0, min(1.25, weight))
    rgba = mask_rgba.convert("RGBA")
    alpha = rgba.getchannel("A")

    if hourly_shift is not None:
        # Modulate alpha smoothly across a low-res directional/radial wave so each 1h slice
        # emphasizes active sub-corridors of the species' real habitat mask.
        import math
        mw, mh = 64, 64
        # Smoothly rotating focus angle + breathing intensity per hour
        ang = hourly_shift * math.pi * 1.65
        cx = 0.5 + 0.28 * math.cos(ang)
        cy = 0.5 + 0.28 * math.sin(ang)
        mod = Image.new("L", (mw, mh))
        mdata = []
        for gy in range(mh):
            ny = (gy + 0.5) / mh
            dy2 = (ny - cy) ** 2
            for gx in range(mw):
                nx = (gx + 0.5) / mw
                dist = math.sqrt((nx - cx) ** 2 + dy2)
                # Keep full habitat visible (0.42 floor) while strongly highlighting the active hourly sector (up to 1.15)
                factor = max(0.38, min(1.18, 1.18 - dist * 1.12))
                mdata.append(int(round(factor * 200)))
        mod.putdata(mdata)
        mod_full = mod.resize(rgba.size, Image.Resampling.BILINEAR)
        from PIL import ImageChops
        # Multiply original alpha by hourly sector modulation
        scaled_a = ImageChops.multiply(alpha, mod_full)
        soft_alpha = scaled_a.point(lambda a: min(235, int(a * base_a * 1.32)) if a > 8 else 0)
    else:
        soft_alpha = alpha.point(lambda a: min(235, int(a * base_a)) if a > 12 else 0)

    tinted = Image.new("RGBA", rgba.size, (r_c, g_c, b_c, 0))
    tinted.putalpha(soft_alpha)
    return tinted


def _load_raw_habitat_mask(reserve: ReserveInfo, species_code: str, phase: str) -> Image.Image | None:
    fname = f"hab_{species_code.lower()}_{phase}.png"
    for folder in (_bundled_dir(reserve.reserve_id), _cache_dir(reserve.reserve_id)):
        p = folder / fname
        if p.is_file():
            try:
                with Image.open(p) as im:
                    return im.convert("RGBA")
            except Exception:
                pass
    return None


def hourly_phase_context(schedule: tuple[tuple[float, float, str], ...], hour: float) -> dict:
    """Compute exact 1-hour progression context (current/prev/next phases & transition weights)."""
    h_int = int(hour) % 24
    if not schedule:
        return {"hour": h_int, "cur": "rest", "prev": "feed", "next": "feed", "cur_w": 1.0, "prev_w": 0.0, "next_w": 0.0, "progress": 0.5, "stage_zh": "活跃中"}

    idx = 0
    for i, (s, e, _k) in enumerate(schedule):
        if s <= h_int < e:
            idx = i
            break
    s, e, cur_kind = schedule[idx]
    dur = max(1.0, e - s)
    elapsed = h_int - s
    remaining = e - h_int  # >= 1
    progress = (elapsed + 0.5) / dur
    prev_kind = schedule[(idx - 1) % len(schedule)][2]
    next_kind = schedule[(idx + 1) % len(schedule)][2]

    prev_w = 0.0
    next_w = 0.0
    cur_w = 1.0
    if elapsed < 1.0 and prev_kind != cur_kind:
        # First hour of phase: arriving from previous phase
        cur_w = 0.80
        prev_w = 0.42
        stage_zh = "初入过渡"
    elif remaining <= 1.0 and next_kind != cur_kind:
        # Final hour of phase: starting to migrate to next phase
        cur_w = 0.78
        next_w = 0.44
        stage_zh = "尾声迁移"
    elif progress < 0.45:
        cur_w = 0.96
        stage_zh = "渐入高峰"
    elif progress <= 0.72:
        cur_w = 1.12
        stage_zh = "全盛高峰"
    else:
        cur_w = 0.92
        stage_zh = "高峰后段"

    return {
        "hour": h_int,
        "cur": cur_kind,
        "prev": prev_kind,
        "next": next_kind,
        "cur_w": cur_w,
        "prev_w": prev_w,
        "next_w": next_w,
        "progress": progress,
        "stage_zh": stage_zh,
    }


@lru_cache(maxsize=64)
def get_drink_lake_components(
    reserve: ReserveInfo,
    species_code: str,
    species_en: str,
    *,
    allow_fetch: bool = False,
) -> tuple[np.ndarray, dict[int, str]] | None:
    """Segment lakes/water-bodies that have Drink-Zone slots for this species into labeled components.

    Returns (label_grid[360, 360] int32, {label_int: stable_lake_id_str}) or None.
    """
    raw = _load_raw_habitat_mask(reserve, species_code, "drink")
    if raw is None:
        if allow_fetch:
            build_species_habitat_band(reserve, species_code, species_en, "drink")
            raw = _load_raw_habitat_mask(reserve, species_code, "drink")
        if raw is None:
            return None

    topo = get_official_topo_map(reserve, allow_fetch=False)
    grid = 360
    drink_a = raw.convert("RGBA").getchannel("A").resize((grid, grid), Image.Resampling.BILINEAR)
    drink_bin = np.array(drink_a) > 16
    if not np.any(drink_bin):
        return None

    label_grid = np.zeros((grid, grid), dtype=np.int32)
    lake_ids: dict[int, str] = {}
    next_lbl = 1

    if topo is None:
        # Fallback if topo not loaded yet: label connected drink clusters
        visited = np.zeros((grid, grid), dtype=bool)
        ys, xs = np.where(drink_bin)
        for sy, sx in zip(ys.tolist(), xs.tolist()):
            if visited[sy, sx]:
                continue
            q = deque([(sy, sx)])
            visited[sy, sx] = True
            comp: list[tuple[int, int]] = []
            while q:
                cy, cx = q.popleft()
                comp.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < grid and 0 <= nx < grid and not visited[ny, nx] and drink_bin[ny, nx]:
                        visited[ny, nx] = True
                        q.append((ny, nx))
            mean_x = int(round(sum(x for _, x in comp) / len(comp)))
            mean_y = int(round(sum(y for y, _ in comp) / len(comp)))
            for cy, cx in comp:
                label_grid[cy, cx] = next_lbl
            lake_ids[next_lbl] = f"{mean_x}_{mean_y}"
            next_lbl += 1
        return label_grid, lake_ids

    topo_rgb = np.array(topo.convert("RGB").resize((grid, grid), Image.Resampling.BILINEAR), dtype=np.int16)
    r, g, b = topo_rgb[:, :, 0], topo_rgb[:, :, 1], topo_rgb[:, :, 2]
    water = (b > r + 14) & (b > 75) & (g > 65)

    dilated_small = np.array(
        Image.fromarray((drink_bin.astype(np.uint8) * 255)).filter(ImageFilter.MaxFilter(9))
    ) > 0
    dilated_river = np.array(
        Image.fromarray((drink_bin.astype(np.uint8) * 255)).filter(ImageFilter.MaxFilter(25))
    ) > 0

    seeds = water & dilated_small
    visited = np.zeros((grid, grid), dtype=bool)
    seed_ys, seed_xs = np.where(seeds)

    for sy, sx in zip(seed_ys.tolist(), seed_xs.tolist()):
        if visited[sy, sx]:
            continue
        comp: list[tuple[int, int]] = []
        q = deque([(sy, sx)])
        visited[sy, sx] = True
        min_x = max_x = sx
        min_y = max_y = sy
        while q:
            cy, cx = q.popleft()
            comp.append((cy, cx))
            if cx < min_x: min_x = cx
            if cx > max_x: max_x = cx
            if cy < min_y: min_y = cy
            if cy > max_y: max_y = cy
            for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                if 0 <= ny < grid and 0 <= nx < grid and not visited[ny, nx] and water[ny, nx]:
                    visited[ny, nx] = True
                    q.append((ny, nx))
        if (max_x - min_x) <= 115 and (max_y - min_y) <= 115:
            pts = comp
        else:
            pts = [(cy, cx) for cy, cx in comp if dilated_river[cy, cx]]
        if not pts:
            continue
        mean_x = int(round(sum(x for _, x in pts) / len(pts)))
        mean_y = int(round(sum(y for y, _ in pts) / len(pts)))
        for cy, cx in pts:
            label_grid[cy, cx] = next_lbl
        lake_ids[next_lbl] = f"{mean_x}_{mean_y}"
        next_lbl += 1

    # Tiny-pond fallback: label any orphan drink clusters not touching detected water
    touched = np.array(
        Image.fromarray(((label_grid > 0).astype(np.uint8) * 255)).filter(ImageFilter.MaxFilter(11))
    ) > 0
    orphan = drink_bin & (~touched)
    if np.any(orphan):
        ov = np.zeros((grid, grid), dtype=bool)
        oys, oxs = np.where(orphan)
        for sy, sx in zip(oys.tolist(), oxs.tolist()):
            if ov[sy, sx]:
                continue
            q = deque([(sy, sx)])
            ov[sy, sx] = True
            comp = []
            while q:
                cy, cx = q.popleft()
                comp.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < grid and 0 <= nx < grid and not ov[ny, nx] and orphan[ny, nx]:
                        ov[ny, nx] = True
                        q.append((ny, nx))
            mean_x = int(round(sum(x for _, x in comp) / len(comp)))
            mean_y = int(round(sum(y for y, _ in comp) / len(comp)))
            for cy, cx in comp:
                label_grid[cy, cx] = next_lbl
            lake_ids[next_lbl] = f"{mean_x}_{mean_y}"
            next_lbl += 1

    return label_grid, lake_ids


def hit_test_drink_lake(
    reserve: ReserveInfo,
    species_code: str,
    species_en: str,
    u: float,
    v: float,
) -> str | None:
    """Return the stable lake_id at normalized map coordinate (u, v), with small shore snap."""
    res = get_drink_lake_components(reserve, species_code, species_en, allow_fetch=False)
    if res is None:
        return None
    label_grid, lake_ids = res
    grid = label_grid.shape[0]
    gx = max(0, min(grid - 1, int(u * grid)))
    gy = max(0, min(grid - 1, int(v * grid)))
    lbl = int(label_grid[gy, gx])
    if lbl > 0:
        return lake_ids.get(lbl)
    # Small 5-pixel snap radius so clicking right on the shoreline still selects the lake cleanly
    best_lbl = 0
    best_d2 = 999
    for dy in range(-5, 6):
        ny = gy + dy
        if not (0 <= ny < grid):
            continue
        for dx in range(-5, 6):
            nx = gx + dx
            if not (0 <= nx < grid):
                continue
            c = int(label_grid[ny, nx])
            if c > 0:
                d2 = dx * dx + dy * dy
                if d2 < best_d2:
                    best_d2 = d2
                    best_lbl = c
    return lake_ids.get(best_lbl) if best_lbl > 0 else None


@lru_cache(maxsize=128)
def get_drink_zone_overlay(
    reserve: ReserveInfo,
    species_code: str,
    species_en: str,
    *,
    is_drink_hour: bool = True,
    allow_fetch: bool = False,
    main_lake_ids: frozenset[str] = frozenset(),
    editing: bool = False,
) -> Image.Image | None:
    """Return 3-tier blue lake overlay:
      - No drink slots: untouched original pale sky-blue lake
      - Outer lake (has drink slots): vibrant medium azure-blue (42, 148, 245)
      - Main lake (user-tagged): deep rich navy-blue (8, 24, 118)
    """
    res = get_drink_lake_components(reserve, species_code, species_en, allow_fetch=allow_fetch)
    if res is None:
        return None
    label_grid, lake_ids = res
    grid = label_grid.shape[0]

    main_labels = {lbl for lbl, lid in lake_ids.items() if lid in main_lake_ids}
    outer_mask = (label_grid > 0)
    main_mask = np.zeros((grid, grid), dtype=bool)
    for lbl in main_labels:
        main_mask |= (label_grid == lbl)
    outer_mask = outer_mask & (~main_mask)

    rgba = np.zeros((grid, grid, 4), dtype=np.uint8)
    # Tier 2: Outer spawning lake -> vibrant medium azure-blue
    outer_a = 185 if is_drink_hour else 165
    rgba[outer_mask] = (42, 148, 245, outer_a)
    # Tier 3: Main grind lake -> deep dark royal/navy blue (unmistakably darker!)
    main_a = 238 if is_drink_hour else 222
    rgba[main_mask] = (8, 24, 118, main_a)

    if editing:
        rgba[outer_mask] = (25, 176, 214, 222)
        rgba[main_mask] = (255, 193, 42, 255)
    return Image.fromarray(rgba, mode="RGBA")


def build_species_habitat_band(
    reserve: ReserveInfo,
    species_code: str,
    species_en: str,
    phase: str,
    *,
    save_to: Path | None = None,
) -> Image.Image | None:
    """Fetch and project the official species Drink/Feed/Rest habitat color band."""
    meta = _load_layers_meta(reserve.reserve_id)
    if not meta:
        return None
    layer = _match_species_layer(meta, species_code, species_en, phase)
    if not layer:
        return None
    raw = _fetch_bytes(str(layer["url"]))
    if not raw:
        return None
    try:
        with Image.open(io.BytesIO(raw)) as src:
            projected = _project_image_to_reserve(src.convert("RGBA"), layer["bounds"], reserve, (640, 640))
    except Exception:
        return None
    target = save_to or (_cache_dir(reserve.reserve_id) / f"hab_{species_code.lower()}_{phase}.png")
    target.parent.mkdir(parents=True, exist_ok=True)
    projected.save(target, format="PNG")
    return _tint_habitat_mask(projected, phase)


@lru_cache(maxsize=128)
def get_species_habitat_band(
    reserve: ReserveInfo,
    species_code: str,
    species_en: str,
    phase: str,
    *,
    allow_fetch: bool = False,
) -> Image.Image | None:
    """Return tinted translucent RGBA habitat color band for (reserve, species, phase)."""
    fname = f"hab_{species_code.lower()}_{phase}.png"
    for folder in (_bundled_dir(reserve.reserve_id), _cache_dir(reserve.reserve_id)):
        p = folder / fname
        if p.is_file():
            try:
                with Image.open(p) as im:
                    return _tint_habitat_mask(im, phase)
            except Exception:
                pass
    if allow_fetch:
        return build_species_habitat_band(reserve, species_code, species_en, phase)
    return None

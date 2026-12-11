"""Authentic game-style biome colorizer for COTW reserve maps.

Transforms grayscale terrain/contour reserve maps into rich, natural in-game
color palettes (deep turquoise lakes, lush pine/deciduous forests, meadows,
rocky mountain ridges, and snow/coastal highlights) tailored per reserve biome.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from PIL import Image, ImageEnhance

from .reserves import ReserveInfo, map_image_path

# Smooth 6-stop elevation/luminance palettes: (luminance_0_255, (R, G, B))
BIOME_PALETTES: dict[str, list[tuple[int, tuple[int, int, int]]]] = {
    "alpine": [
        (0, (14, 42, 62)),      # deep lake / water
        (48, (28, 78, 108)),    # shallow lake / river
        (92, (46, 84, 52)),     # dark spruce forest
        (134, (78, 118, 70)),   # alpine pine & valley
        (178, (132, 146, 98)),  # highland meadow / scrub
        (220, (176, 166, 144)), # rocky mountain ridge
        (255, (226, 228, 222)), # snow-dusted peaks / trails
    ],
    "temperate": [
        (0, (16, 46, 68)),
        (50, (34, 84, 110)),
        (96, (44, 86, 46)),
        (140, (86, 126, 64)),
        (184, (148, 152, 86)),
        (224, (182, 164, 124)),
        (255, (224, 214, 192)),
    ],
    "snow": [
        (0, (16, 44, 72)),
        (52, (42, 92, 130)),
        (98, (64, 96, 102)),
        (142, (118, 142, 148)),
        (184, (174, 192, 200)),
        (224, (212, 224, 232)),
        (255, (242, 248, 252)),
    ],
    "savanna": [
        (0, (20, 56, 74)),
        (46, (44, 92, 102)),
        (92, (82, 94, 48)),
        (138, (138, 126, 68)),
        (182, (178, 148, 86)),
        (222, (204, 168, 112)),
        (255, (232, 210, 174)),
    ],
    "desert": [
        (0, (24, 56, 72)),
        (48, (54, 90, 96)),
        (96, (108, 88, 58)),
        (142, (158, 118, 76)),
        (186, (192, 144, 96)),
        (224, (214, 174, 130)),
        (255, (238, 216, 186)),
    ],
    "yukon": [
        (0, (16, 46, 70)),
        (48, (32, 82, 112)),
        (94, (64, 78, 52)),
        (138, (118, 82, 62)),   # crimson plains
        (182, (148, 136, 104)),
        (222, (186, 190, 188)),
        (255, (234, 238, 240)),
    ],
    "coastal": [
        (0, (12, 48, 74)),
        (52, (26, 94, 122)),
        (96, (42, 92, 62)),
        (140, (76, 128, 78)),
        (184, (132, 152, 96)),
        (224, (174, 172, 144)),
        (255, (224, 224, 212)),
    ],
    "emerald": [
        (0, (10, 56, 82)),
        (50, (24, 112, 132)),
        (94, (44, 96, 56)),
        (138, (88, 132, 72)),
        (182, (156, 152, 92)),
        (222, (196, 174, 126)),
        (255, (232, 222, 196)),
    ],
    "autumn": [
        (0, (16, 46, 70)),
        (50, (32, 82, 108)),
        (96, (72, 82, 46)),
        (140, (138, 98, 54)),
        (184, (176, 126, 68)),
        (224, (198, 162, 116)),
        (255, (230, 214, 188)),
    ],
    "wetland": [
        (0, (14, 44, 62)),
        (54, (30, 78, 92)),
        (98, (48, 84, 56)),
        (142, (82, 112, 68)),
        (184, (128, 138, 88)),
        (224, (168, 162, 126)),
        (255, (216, 212, 190)),
    ],
    "nordic": [
        (0, (12, 44, 72)),
        (54, (28, 86, 120)),
        (98, (46, 86, 64)),
        (142, (82, 118, 82)),
        (184, (132, 146, 106)),
        (224, (174, 178, 158)),
        (255, (222, 226, 218)),
    ],
    "mediterranean": [
        (0, (18, 52, 76)),
        (48, (38, 88, 110)),
        (94, (68, 92, 52)),
        (138, (122, 128, 72)),
        (182, (168, 150, 96)),
        (222, (196, 176, 134)),
        (255, (230, 220, 196)),
    ],
    "patagonia": [
        (0, (14, 48, 74)),
        (50, (32, 90, 118)),
        (96, (54, 88, 58)),
        (140, (104, 122, 74)),
        (184, (152, 146, 104)),
        (224, (186, 176, 152)),
        (255, (228, 228, 224)),
    ],
    "himalaya": [
        (0, (16, 46, 70)),
        (48, (34, 86, 112)),
        (92, (46, 92, 54)),
        (138, (88, 124, 74)),
        (182, (144, 148, 120)),
        (222, (194, 200, 204)),
        (255, (238, 244, 248)),
    ],
    "highland": [
        (0, (14, 44, 68)),
        (52, (32, 82, 106)),
        (96, (58, 84, 56)),
        (140, (104, 108, 74)),
        (184, (146, 136, 104)),
        (224, (178, 172, 152)),
        (255, (222, 220, 212)),
    ],
}


@lru_cache(maxsize=32)
def _build_lut(biome: str) -> tuple[list[int], list[int], list[int]]:
    stops = BIOME_PALETTES.get(biome, BIOME_PALETTES["alpine"])
    r_lut = [0] * 256
    g_lut = [0] * 256
    b_lut = [0] * 256
    for idx in range(len(stops) - 1):
        x0, c0 = stops[idx]
        x1, c1 = stops[idx + 1]
        span = max(1, x1 - x0)
        for v in range(x0, x1 + 1):
            t = (v - x0) / span
            r_lut[v] = int(round(c0[0] + (c1[0] - c0[0]) * t))
            g_lut[v] = int(round(c0[1] + (c1[1] - c0[1]) * t))
            b_lut[v] = int(round(c0[2] + (c1[2] - c0[2]) * t))
    return r_lut, g_lut, b_lut


def colorize_gray_image(img: Image.Image, biome: str = "alpine") -> Image.Image:
    """Apply smooth multi-stop game-authentic biome coloration to a terrain map."""
    gray = img.convert("L")
    # Stretch slight contrast so lakes, forests, and ridges pop clearly
    gray = ImageEnhance.Contrast(gray).enhance(1.18)
    r_lut, g_lut, b_lut = _build_lut(biome)
    r = gray.point(r_lut)
    g = gray.point(g_lut)
    b = gray.point(b_lut)
    return Image.merge("RGB", (r, g, b))


@lru_cache(maxsize=24)
def load_colored_reserve_map(reserve: ReserveInfo, max_dim: int = 1280) -> Image.Image | None:
    """Load and colorize a reserve map (cached in memory)."""
    path: Path | None = map_image_path(reserve)
    if not path:
        return None
    with Image.open(path) as raw:
        colored = colorize_gray_image(raw, reserve.biome)
        w, h = colored.size
        if max(w, h) > max_dim:
            scale = max_dim / max(w, h)
            colored = colored.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
        return colored

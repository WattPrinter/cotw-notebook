"""Reserve metadata, Chinese localization, world-to-map projection, and biome palettes."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import json
import math
from pathlib import Path

from . import paths

RESERVE_ZH: dict[int, str] = {
    0: "赫希费尔登保护区",
    1: "雷顿湖区",
    2: "梅德韦德-泰加国家公园",
    3: "武宏加稀树草原",
    4: "费尔南多公园",
    6: "育空河谷",
    8: "四山谷保护区",
    9: "银岭峰",
    10: "蒂阿瓦罗阿国家公园",
    11: "阿罗约牧场",
    12: "密西西比英亩保护区",
    13: "雷翁图利海岸",
    14: "新英格兰山脉",
    16: "澳大利亚翡翠海岸",
    17: "尼泊尔桑达帕坦",
    18: "盐草地公园",
    19: "阿斯基山脊保护区",
    20: "苏格兰托尔南西恩",
    21: "秘鲁因蒂苏尤保护区",
    22: "古德奈特牧场",
}

# Reserve biome type for authentic game-like terrain coloration
RESERVE_BIOME: dict[int, str] = {
    0: "temperate",   # Hirschfelden
    1: "alpine",      # Layton Lake
    2: "snow",        # Medved-Taiga
    3: "savanna",     # Vurhonga
    4: "patagonia",   # Parque Fernando
    6: "yukon",       # Yukon Valley
    8: "mediterranean",  # Cuatro Colinas
    9: "alpine",      # Silver Ridge Peaks
    10: "coastal",    # Te Awaroa
    11: "desert",     # Rancho del Arroyo
    12: "wetland",    # Mississippi Acres
    13: "nordic",     # Revontuli Coast
    14: "autumn",     # New England
    16: "emerald",    # Emerald Coast
    17: "himalaya",   # Sundarpatan
    18: "wetland",    # Salzwiesen
    19: "alpine",     # Askiy Ridge
    20: "highland",   # Scotland
    21: "patagonia",  # Peru
    22: "desert",     # Goodnight Ranch (Texas)
}


@dataclass(frozen=True)
class ReserveInfo:
    reserve_id: int
    zh_name: str
    en_name: str
    map_file: str | None
    biome: str
    min_x: float
    max_x: float
    min_z: float
    max_z: float
    flip_z: bool

    def world_to_norm(self, x: float, z: float) -> tuple[float, float] | None:
        """Convert world (x, z) into normalized (u, v) in [0, 1] x [0, 1] on the map image."""
        if not (math.isfinite(x) and math.isfinite(z)):
            return None
        dx = self.max_x - self.min_x
        dz = self.max_z - self.min_z
        if dx == 0 or dz == 0:
            return None
        u = (x - self.min_x) / dx
        v = (self.max_z - z) / dz if self.flip_z else (z - self.min_z) / dz
        return u, v

    def norm_to_world(self, u: float, v: float) -> tuple[float, float]:
        """Convert normalized (u, v) in [0, 1] back to world (x, z)."""
        x = self.min_x + u * (self.max_x - self.min_x)
        if self.flip_z:
            z = self.max_z - v * (self.max_z - self.min_z)
        else:
            z = self.min_z + v * (self.max_z - self.min_z)
        return x, z


@lru_cache(maxsize=1)
def all_reserves() -> dict[int, ReserveInfo]:
    data_dir = paths.package_data_dir()
    res_raw = json.loads((data_dir / "reserves.json").read_text(encoding="utf-8"))
    geo_raw = json.loads((data_dir / "map_geo.json").read_text(encoding="utf-8"))
    out: dict[int, ReserveInfo] = {}
    for key, meta in res_raw.items():
        if not isinstance(meta, dict) or not meta.get("display"):
            continue
        try:
            rid = int(key)
        except ValueError:
            continue
        geo = geo_raw.get(key)
        if not isinstance(geo, dict):
            continue
        out[rid] = ReserveInfo(
            reserve_id=rid,
            zh_name=RESERVE_ZH.get(rid, meta["display"]),
            en_name=str(meta["display"]),
            map_file=meta.get("map"),
            biome=RESERVE_BIOME.get(rid, "alpine"),
            min_x=float(geo["min_x"]),
            max_x=float(geo["max_x"]),
            min_z=float(geo["min_z"]),
            max_z=float(geo["max_z"]),
            flip_z=bool(geo.get("flip_z", False)),
        )
    return out


def ordered_reserves() -> list[ReserveInfo]:
    res = all_reserves()
    # Put Silver Ridge Peaks (9) first as default favorite, then by reserve_id
    items = sorted(res.values(), key=lambda r: (0 if r.reserve_id == 9 else 1, r.reserve_id))
    return items


def get_reserve(reserve_id: int) -> ReserveInfo | None:
    return all_reserves().get(reserve_id)


def map_image_path(reserve: ReserveInfo) -> Path | None:
    if not reserve.map_file:
        return None
    p = paths.package_data_dir() / "maps" / reserve.map_file
    return p if p.is_file() else None

"""Reserve landmarks: Outposts (前哨站), Lookout Towers (瞭望塔), auto-read Tents (帐篷),
and read-only discovered Need Zones (已发现需求区).
"""
from __future__ import annotations

from functools import lru_cache
import json
import math
from pathlib import Path

from . import adf, paths, save

# Equipment hashes for equipment_tent_01 .. _05 in worlditemsdata_adf
TENT_HASHES = frozenset({0x5B9BB7F8, 0x90F1B589, 0x4DA03E55, 0x8DEC787C, 0x71A2394F})


@lru_cache(maxsize=1)
def _landmarks_table() -> dict:
    p = paths.package_data_dir() / "landmarks.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def _fallback_outposts() -> dict:
    p = paths.package_data_dir() / "outposts.json"
    try:
        return json.loads(p.read_text(encoding="utf-8")).get("outposts", {})
    except (OSError, ValueError):
        return {}


def get_outposts(reserve_id: int) -> list[dict]:
    """Return all outposts [{x, z, name}] for a reserve."""
    entry = _landmarks_table().get(str(reserve_id), {})
    pts = entry.get("outposts")
    if pts:
        return [p for p in pts if math.isfinite(p.get("x", math.nan)) and math.isfinite(p.get("z", math.nan))]
    fb = _fallback_outposts().get(str(reserve_id), [])
    return [
        {"x": float(x), "z": float(z), "name": str(name)}
        for x, z, name in fb
        if math.isfinite(x) and math.isfinite(z)
    ]


def get_lookout_towers(reserve_id: int) -> list[dict]:
    """Return all lookout towers [{x, z, name}] for a reserve."""
    entry = _landmarks_table().get(str(reserve_id), {})
    pts = entry.get("lookouts") or []
    return [p for p in pts if math.isfinite(p.get("x", math.nan)) and math.isfinite(p.get("z", math.nan))]


def read_placed_tents(save_dir: Path | None) -> tuple[dict[int, list[dict]], str | None]:
    """Read placed tents from worlditemsdata_adf (read-only).

    Returns ({reserve_id: [{x, z, name, id}]}, error_or_none).
    """
    if not save_dir:
        return {}, "未找到存档目录"
    path = Path(save_dir) / "worlditemsdata_adf"
    if not path.is_file():
        return {}, "存档中暂无已放置帐篷数据"
    try:
        before = path.stat()
        root = adf.parse_document(save.read_container(path).payload).parse_entry(0)
        after = path.stat()
        if (before.st_mtime_ns, before.st_size) != (after.st_mtime_ns, after.st_size):
            return {}, "存档正在写入，请稍后刷新"
    except Exception as exc:
        return {}, f"读取帐篷数据失败：{exc}"
    if not isinstance(root, dict) or not isinstance(root.get("WorldItems"), list):
        return {}, "放置物存档结构无法识别"
    by_reserve: dict[int, list[dict]] = {}
    for item in root["WorldItems"]:
        if not isinstance(item, dict) or not isinstance(item.get("Position"), dict):
            continue
        try:
            x = float(item["Position"]["X"])
            y = float(item["Position"].get("Y", 0.0))
            z = float(item["Position"]["Z"])
            reserve = int(item["ReserveId"])
            equipment = int(item["EquipmentHash"])
        except (KeyError, ValueError, TypeError, OverflowError):
            continue
        if not (math.isfinite(x) and math.isfinite(y) and math.isfinite(z)):
            continue
        if equipment not in TENT_HASHES or item.get("TreestandData"):
            continue
        idx = len(by_reserve.get(reserve, [])) + 1
        by_reserve.setdefault(reserve, []).append({
            "reserve": reserve,
            "x": x,
            "y": y,
            "z": z,
            "name": f"我的帐篷 #{idx}",
            "id": item.get("SaveLinkId"),
        })
    return by_reserve, None


@lru_cache(maxsize=1)
def _needzone_species_by_hash() -> dict[int, str]:
    p = paths.package_data_dir() / "needzone_types.json"
    try:
        payload = json.loads(p.read_text(encoding="utf-8"))
        return {
            int(k, 16): v["species"]
            for k, v in payload.get("types", {}).items()
            if isinstance(v, dict) and isinstance(v.get("species"), str)
        }
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def read_discovered_need_zones(save_dir: Path | None) -> dict[int, list[dict]]:
    """Read ONLY already-discovered need zones from found_need_zones_adf (zero cheat)."""
    if not save_dir:
        return {}
    path = Path(save_dir) / "found_need_zones_adf"
    if not path.is_file():
        return {}
    try:
        root = adf.parse_document(save.read_container(path).payload).parse_entry(0)
    except Exception:
        return {}
    names = _needzone_species_by_hash()
    out: dict[int, list[dict]] = {}
    for bucket in root.get("NZData", []) or []:
        reserve = bucket.get("ReserveId")
        if not isinstance(reserve, int):
            continue
        for raw in bucket.get("NeedZoneData", []) or []:
            pos = raw.get("Position") or {}
            x, z = pos.get("X"), pos.get("Z")
            if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, z)):
                continue
            start, end = raw.get("NeedZoneStartTimeHours"), raw.get("NeedZoneEndTimeHours")
            if not all(isinstance(v, (int, float)) and math.isfinite(v) and 0 <= v <= 24 for v in (start, end)):
                start = end = None
            raw_type = raw.get("NeedType")
            # COTW NeedType: 0=Feed, 1=Drink, 2=Rest (or string)
            zone_kind = {0: "feed", 1: "drink", 2: "rest"}.get(raw_type, "feed")
            animal_hash = raw.get("AnimalTypeLocalizationName")
            out.setdefault(reserve, []).append({
                "x": float(x),
                "z": float(z),
                "kind": zone_kind,
                "start": float(start) if start is not None else None,
                "end": float(end) if end is not None else None,
                "species": names.get(animal_hash),
            })
    return out


def read_game_time_of_day(save_dir: Path | None) -> float | None:
    """Read current in-game TimeOfDay (0.0 .. 24.0 hours) from playerinformation_adf (read-only)."""
    if not save_dir:
        return None
    path = Path(save_dir) / "playerinformation_adf"
    if not path.is_file():
        return None
    try:
        root = adf.parse_document(save.read_container(path).payload).parse_entry(0)
        tod = root.get("TimeOfDay") if isinstance(root, dict) else None
        if isinstance(tod, (int, float)) and math.isfinite(tod) and 0.0 <= tod <= 24.0:
            return float(tod) % 24.0
    except Exception:
        pass
    return None


def zone_active_at(zone: dict, hour: float) -> bool:
    """Return True if a need zone is active at the given 24h float hour."""
    start, end = zone.get("start"), zone.get("end")
    if start is None or end is None:
        return True
    if start == end or (start == 0 and end == 24):
        return True
    h = hour % 24.0
    if start < end:
        return start <= h < end
    return h >= start or h < end

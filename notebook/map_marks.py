"""Persistent per-(reserve, species) freehand bright-blue map marks with eraser support."""
from __future__ import annotations

import json
import math
from pathlib import Path

from . import paths


class MapMarksStore:
    """Stores freehand polylines (u, v in [0, 1]) and Main-Lake IDs per (reserve, species)."""

    def __init__(self, file_path: Path | None = None):
        self.file_path = file_path or paths.data_file("map_marks.json")
        self._data: dict[str, list[list[list[float]]]] = {}
        self._main_lakes: dict[str, list[str]] = {}
        self._death_pins: dict[str, list[dict]] = {}
        self._lake_brush: dict[str, list] = {}
        self._load()

    @staticmethod
    def _key(reserve_id: int, species_code: str) -> str:
        return f"r{int(reserve_id)}:{str(species_code).upper()}"

    @property
    def backup_path(self) -> Path:
        return self.file_path.with_name(f"{self.file_path.stem}.bak{self.file_path.suffix}")

    def _try_read_file(self, path: Path) -> bool:
        if not path.is_file():
            return False
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                if "_strokes" in raw or "_main_lakes" in raw or "_death_pins" in raw or "_lake_brush" in raw:
                    self._data = dict(raw.get("_strokes") or {})
                    self._main_lakes = dict(raw.get("_main_lakes") or {})
                    self._death_pins = dict(raw.get("_death_pins") or {})
                    self._lake_brush = dict(raw.get("_lake_brush") or {})
                else:
                    # Legacy flat format: all keys are strokes
                    self._data = raw
                    self._main_lakes = {}
                    self._death_pins = {}
                    self._lake_brush = {}
                return True
        except (OSError, ValueError):
            return False
        return False

    def _load(self) -> None:
        if self._try_read_file(self.file_path):
            return
        if self._try_read_file(self.backup_path):
            # Auto-heal primary file from rolling backup
            try:
                self._save()
            except OSError:
                pass
            return
        self._data = {}
        self._main_lakes = {}
        self._death_pins = {}
        self._lake_brush = {}

    def _save(self) -> None:
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {"_strokes": self._data, "_main_lakes": self._main_lakes, "_death_pins": self._death_pins, "_lake_brush": self._lake_brush},
            ensure_ascii=False,
        )
        # Preserve previous good file as rolling backup BEFORE overwriting primary file
        if self.file_path.is_file():
            try:
                old_text = self.file_path.read_text(encoding="utf-8")
                if old_text.strip():
                    bak_tmp = self.backup_path.with_suffix(".tmp")
                    bak_tmp.write_text(old_text, encoding="utf-8")
                    bak_tmp.replace(self.backup_path)
            except OSError:
                pass
        elif self._data or self._main_lakes or self._death_pins or self._lake_brush:
            try:
                bak_tmp = self.backup_path.with_suffix(".tmp")
                bak_tmp.write_text(payload, encoding="utf-8")
                bak_tmp.replace(self.backup_path)
            except OSError:
                pass
        tmp = self.file_path.with_suffix(".tmp")
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(self.file_path)

    def get_death_pins(self, reserve_id: int, species_code: str) -> list[dict]:
        raw = self._death_pins.get(self._key(reserve_id, species_code)) or []
        out: list[dict] = []
        for item in raw:
            if isinstance(item, dict) and "x" in item and "z" in item:
                out.append({
                    "x": float(item["x"]),
                    "z": float(item["z"]),
                    "ts": str(item.get("ts") or ""),
                })
        return out

    def add_death_pin(self, reserve_id: int, species_code: str, x: float, z: float, ts: str = "") -> dict:
        key = self._key(reserve_id, species_code)
        pin = {"x": round(float(x), 1), "z": round(float(z), 1), "ts": str(ts or "")}
        self._death_pins.setdefault(key, []).append(pin)
        self._save()
        return pin

    def remove_death_pin_at(self, reserve_id: int, species_code: str, index: int) -> bool:
        key = self._key(reserve_id, species_code)
        pins = self._death_pins.get(key)
        if not pins or not (0 <= index < len(pins)):
            return False
        pins.pop(index)
        if not pins:
            self._death_pins.pop(key, None)
        self._save()
        return True

    def clear_death_pins(self, reserve_id: int, species_code: str) -> None:
        key = self._key(reserve_id, species_code)
        if key in self._death_pins:
            self._death_pins.pop(key, None)
            self._save()

    def lake_brush_strokes(self, reserve_id: int, species_code: str) -> list:
        return list(self._lake_brush.get(self._key(reserve_id, species_code), []))

    def add_lake_brush_stroke(self, reserve_id: int, species_code: str, radius: float, points: list, *, erase: bool = False) -> None:
        self._lake_brush.setdefault(self._key(reserve_id, species_code), []).append((radius, list(points), erase))
        self._save()

    def get_main_lakes(self, reserve_id: int, species_code: str) -> set[str]:
        return set(self._main_lakes.get(self._key(reserve_id, species_code)) or [])

    def toggle_main_lake(self, reserve_id: int, species_code: str, lake_id: str) -> bool:
        """Toggle `lake_id` as Main Lake. Returns True if now marked as Main Lake, False if unmarked."""
        key = self._key(reserve_id, species_code)
        cur = set(self._main_lakes.get(key) or [])
        if lake_id in cur:
            cur.remove(lake_id)
            now_main = False
        else:
            cur.add(lake_id)
            now_main = True
        if cur:
            self._main_lakes[key] = sorted(cur)
        else:
            self._main_lakes.pop(key, None)
        self._save()
        return now_main

    def clear_main_lakes(self, reserve_id: int, species_code: str) -> None:
        key = self._key(reserve_id, species_code)
        if key in self._main_lakes:
            self._main_lakes.pop(key, None)
            self._save()

    def get_strokes(self, reserve_id: int, species_code: str) -> list[list[tuple[float, float]]]:
        raw = self._data.get(self._key(reserve_id, species_code)) or []
        out: list[list[tuple[float, float]]] = []
        for stroke in raw:
            pts = [(float(p[0]), float(p[1])) for p in stroke if isinstance(p, (list, tuple)) and len(p) >= 2]
            if pts:
                out.append(pts)
        return out

    def add_stroke(self, reserve_id: int, species_code: str, pts: list[tuple[float, float]]) -> None:
        if not pts:
            return
        # Simplify overly dense points while preserving single-dot taps and smooth curves
        cleaned: list[list[float]] = []
        for u, v in pts:
            u = max(0.0, min(1.0, float(u)))
            v = max(0.0, min(1.0, float(v)))
            if not cleaned:
                cleaned.append([round(u, 5), round(v, 5)])
            else:
                du = u - cleaned[-1][0]
                dv = v - cleaned[-1][1]
                if du * du + dv * dv >= 0.00035 * 0.00035:
                    cleaned.append([round(u, 5), round(v, 5)])
        if len(cleaned) == 1:
            # Ensure even a quick right-click tap renders as a crisp dot/short mark
            u0, v0 = cleaned[0]
            cleaned.append([round(min(1.0, u0 + 0.0005), 5), round(v0, 5)])
        key = self._key(reserve_id, species_code)
        self._data.setdefault(key, []).append(cleaned)
        self._save()

    @staticmethod
    def _pt_seg_dist2(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        if l2 <= 1e-12:
            return (px - ax) ** 2 + (py - ay) ** 2
        t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
        qx, qy = ax + t * dx, ay + t * dy
        return (px - qx) ** 2 + (py - qy) ** 2

    def erase_at(self, reserve_id: int, species_code: str, u: float, v: float, radius_uv: float) -> bool:
        """Erase stroke points/segments within `radius_uv` of (u, v). Returns True if modified."""
        key = self._key(reserve_id, species_code)
        strokes = self._data.get(key)
        if not strokes:
            return False
        r2 = max(1e-7, float(radius_uv) ** 2)
        changed = False
        new_strokes: list[list[list[float]]] = []
        for stroke in strokes:
            cur_piece: list[list[float]] = []
            for idx, pt in enumerate(stroke):
                px, py = float(pt[0]), float(pt[1])
                hit = (px - u) ** 2 + (py - v) ** 2 <= r2
                if not hit and cur_piece:
                    # Also check segment from previous surviving point to current point
                    ax, ay = cur_piece[-1][0], cur_piece[-1][1]
                    if self._pt_seg_dist2(u, v, ax, ay, px, py) <= r2:
                        # Split stroke across erased segment
                        if len(cur_piece) >= 2:
                            new_strokes.append(cur_piece)
                        cur_piece = []
                        changed = True
                if hit:
                    changed = True
                    if len(cur_piece) >= 2:
                        new_strokes.append(cur_piece)
                    cur_piece = []
                else:
                    cur_piece.append([px, py])
            if len(cur_piece) >= 2:
                new_strokes.append(cur_piece)
            elif len(cur_piece) == 1 and len(stroke) == 1:
                new_strokes.append(cur_piece)
            elif len(cur_piece) == 1:
                changed = True
        if changed:
            if new_strokes:
                self._data[key] = new_strokes
            else:
                self._data.pop(key, None)
            self._save()
        return changed

    def clear_species(self, reserve_id: int, species_code: str) -> None:
        key = self._key(reserve_id, species_code)
        if key in self._data:
            self._data.pop(key, None)
            self._save()

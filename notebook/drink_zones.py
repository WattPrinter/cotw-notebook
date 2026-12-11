"""Read discovered drinking locations from a stable pair of COTW saves."""
from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass, replace
from datetime import datetime
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import sqlite3

from . import adf, fur_gallery, paths, reserves, save, species_db


SAVE_NAME = "found_need_zones_adf"
# Cross-checked against Silver Ridge Peaks water pixels and no-drink species.
DRINK = 2


@dataclass(frozen=True)
class DrinkPoint:
    x: float
    z: float
    start: float | None
    end: float | None
    retired_at: datetime | None = None

    @property
    def location(self) -> tuple[float, float]:
        return self.x, self.z

    def hours(self) -> str:
        if self.start is None or self.end is None:
            return "时段未知"
        start, end = (_clock(value) for value in (self.start, self.end))
        return f"{start}–{end}" + ("（跨午夜）" if self.end < self.start else "")

    def sort_key(self) -> tuple[float, float, float, float]:
        return (self.x, self.z, self.start if self.start is not None else 25,
                self.end if self.end is not None else 25)


def _clock(hour: float) -> str:
    h, m = divmod(round(hour * 60), 60)
    return f"{h:02d}:{m:02d}"


@dataclass(frozen=True)
class Snapshot:
    points: dict[str, tuple[DrinkPoint, ...]]
    unresolved: int
    saved_at: datetime
    reserve_recorded: bool


class History:
    """Local history, scoped to a single account folder and reserve."""

    def __init__(self, path: Path):
        self.path = path

    def apply(
        self, directory: Path, reserve_id: int, version: int, snapshot: Snapshot,
        uncertain: set[tuple[float, float]], *, allow_retire: bool,
    ) -> Snapshot:
        account = os.path.normcase(str(directory.resolve()))
        with closing(sqlite3.connect(self.path, timeout=3)) as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS drink_history (
                account TEXT, reserve INTEGER, version INTEGER, points TEXT,
                PRIMARY KEY (account, reserve))"""
            )
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT version, points FROM drink_history WHERE account=? AND reserve=?",
                (account, reserve_id),
            ).fetchone()
            if row and version < row[0]:
                # A restored or rolled-back save must not retire points from its future.
                return snapshot
            merged = defaultdict(list, {code: list(points) for code, points in snapshot.points.items()})
            if row:
                active = {code: {p.location for p in points} for code, points in snapshot.points.items()}
                for code, records in json.loads(row[1]).items():
                    for x, z, start, end, retired in records:
                        if (x, z) in active.get(code, ()):
                            continue
                        retired_at = datetime.fromisoformat(retired) if retired else None
                        if retired_at is None and allow_retire and version > row[0] and (x, z) not in uncertain:
                            retired_at = snapshot.saved_at
                        merged[code].append(DrinkPoint(x, z, start, end, retired_at))
            data = {
                code: [[p.x, p.z, p.start, p.end, p.retired_at.isoformat() if p.retired_at else None]
                       for p in sorted(points, key=DrinkPoint.sort_key)]
                for code, points in sorted(merged.items())
            }
            encoded = json.dumps(data, separators=(",", ":"))
            if row != (version, encoded):
                db.execute(
                    "INSERT OR REPLACE INTO drink_history (account, reserve, version, points) VALUES (?, ?, ?, ?)",
                    (account, reserve_id, version, encoded),
                )
        return replace(snapshot, points={
            code: tuple(sorted(points, key=DrinkPoint.sort_key)) for code, points in merged.items()
        })


def _stamp(path: Path) -> tuple[int, int, int, int]:
    stat = path.stat()
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns


def _document(path: Path) -> dict:
    return adf.parse_document(save.read_container(path).payload).parse_entry(0)


def _number(value) -> bool:
    return type(value) in (float, int) and math.isfinite(value)


@lru_cache(maxsize=1)
def _species_hashes() -> dict[int, str]:
    raw = json.loads((paths.package_data_dir() / "species_hashes.json").read_text(encoding="utf-8"))
    return {int(key, 16): val for key, val in raw.items() if not key.startswith("_")}


def _species_codes(reserve_id: int) -> dict[int, str]:
    roster = {
        fur_gallery.normalize(species.en_name): species.code
        for species in species_db.species_for_reserve(reserve_id)
    }
    # The population tables use the desert name for the SRP bighorn; the
    # Notebook roster calls that same animal Bighorn Sheep on this reserve.
    codes = {}
    for key, name in _species_hashes().items():
        normalized = fur_gallery.normalize(name)
        if reserve_id == 9 and normalized == "desertbighornsheep":
            normalized = "bighornsheep"
        canonical = fur_gallery.ANIMAL_ALIASES.get(normalized, normalized)
        if canonical in roster:
            codes[key] = roster[canonical]
    return codes


def _resolve_points(
    reserve_id: int, rows: list[dict], population: dict,
) -> tuple[dict[str, tuple[DrinkPoint, ...]], list[tuple[float, float] | None]]:
    codes = _species_codes(reserve_id)
    reserve = reserves.get_reserve(reserve_id)
    if reserve is None:
        return {}, [None] * len(rows)
    target_ids = {
        row["NeedZoneId"] & 0xffffffff
        for row in rows if type(row.get("NeedZoneId")) is int
    }
    matches: dict[int, set[int]] = defaultdict(set)
    for animal in population["Populations"]:
        animal_id = animal["NameHashId"]
        for group in animal["Groups"]:
            for zone_id in group["NeedZonePathGuids"]:
                zone_id &= 0xffffffff
                if zone_id in target_ids:
                    matches[zone_id].add(animal_id)

    unresolved = []
    found: dict[str, set[DrinkPoint]] = defaultdict(set)
    for row in rows:
        zone_id = row.get("NeedZoneId")
        candidates = matches.get(zone_id & 0xffffffff, set()) if type(zone_id) is int else set()
        species_code = codes.get(next(iter(candidates))) if len(candidates) == 1 else None
        position = row.get("Position") or {}
        x, z = position.get("X"), position.get("Z")
        if not _number(x) or not _number(z):
            unresolved.append(None)
            continue
        if not species_code:
            unresolved.append((x, z))
            continue
        uv = reserve.world_to_norm(x, z)
        if uv is None or not all(0 <= value <= 1 for value in uv):
            unresolved.append((x, z))
            continue
        start, end = row.get("NeedZoneStartTimeHours"), row.get("NeedZoneEndTimeHours")
        if not all(_number(hour) and 0 <= hour <= 24 for hour in (start, end)) or start == end:
            start = end = None
        found[species_code].add(DrinkPoint(x, z, start, end))
    return {
        code: tuple(sorted(items, key=DrinkPoint.sort_key))
        for code, items in found.items()
    }, unresolved


class Reader:
    """Owned by one worker. A fingerprint check skips parsing unchanged saves."""

    def __init__(self, history_path: Path | None = None):
        self._history = History(history_path) if history_path else None
        self._zone_path: Path | None = None
        self._zone_stamp = None
        self._buckets: dict[int, list[dict]] = {}
        self._cache: dict[int, tuple[tuple | None, Snapshot]] = {}

    def read(self, directory: Path, reserve_id: int, *, force: bool = False) -> Snapshot:
        zone_path = directory / SAVE_NAME
        zone_stamp = _stamp(zone_path)
        if force or (zone_path, zone_stamp) != (self._zone_path, self._zone_stamp):
            buckets: dict[int, list[dict]] = defaultdict(list)
            for bucket in _document(zone_path)["NZData"]:
                rows = buckets[bucket["ReserveId"]]
                rows.extend(
                    row for row in bucket["NeedZoneData"]
                    if row.get("NeedType") == DRINK and row.get("DiscoveredGroups")
                )
            if _stamp(zone_path) != zone_stamp:
                raise OSError("need-zone file changed during read")
            self._zone_path, self._zone_stamp = zone_path, zone_stamp
            self._buckets = buckets
            self._cache.clear()

        rows = self._buckets.get(reserve_id, [])
        population_path = directory / f"animal_population_{reserve_id}"
        try:
            population_stamp = _stamp(population_path) if rows else None
        except FileNotFoundError:
            population_stamp = None

        cached = self._cache.get(reserve_id)
        if cached is not None and cached[0] == population_stamp:
            return cached[1]
        if population_stamp is None:
            points, unresolved = {}, [None] * len(rows)
        else:
            points, unresolved = _resolve_points(reserve_id, rows, _document(population_path))
            if _stamp(population_path) != population_stamp:
                raise OSError("population file changed during read")
        if _stamp(zone_path) != zone_stamp:
            raise OSError("need-zone file changed during read")
        result = Snapshot(
            points, len(unresolved), datetime.fromtimestamp(zone_stamp[-1] / 1e9),
            reserve_id in self._buckets,
        )
        if self._history is not None:
            result = self._history.apply(
                directory, reserve_id, zone_stamp[-1], result,
                {location for location in unresolved if location is not None},
                allow_retire=None not in unresolved,
            )
        self._cache[reserve_id] = population_stamp, result
        return result

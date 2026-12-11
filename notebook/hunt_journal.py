"""Lightweight SQLite hunting journal, silent save-log sync, SQL query runner,
per-species medal statistics, and dynamic relative hunting-pressure clouds.

Database file: %LOCALAPPDATA%\\COTWNotebook\\hunting_journal.db (or user_data/hunting_journal.db)
"""
from __future__ import annotations

from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha1
import json
import math
from pathlib import Path
import sqlite3
import threading
import time
from PIL import Image

from . import adf, paths, reserves, save

# Cloud colormap stops: (norm_0_to_1, (R, G, B, Alpha))
_PRESSURE_STOPS: list[tuple[float, tuple[int, int, int, int]]] = [
    (0.00, (195, 130, 255, 0)),
    (0.10, (190, 120, 255, 42)),
    (0.32, (205, 92, 235, 96)),
    (0.60, (218, 56, 178, 148)),
    (0.84, (196, 26, 114, 188)),
    (1.00, (148, 12, 72, 218)),
]

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS harvests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_uid TEXT UNIQUE,
    reserve_id INTEGER,
    reserve_name TEXT DEFAULT '',
    species_code TEXT NOT NULL,
    species_zh TEXT DEFAULT '',
    species_en TEXT DEFAULT '',
    rating REAL,
    score REAL,
    medal TEXT NOT NULL DEFAULT 'none',
    sex TEXT NOT NULL DEFAULT 'unknown',
    fur TEXT DEFAULT '',
    fur_zh TEXT DEFAULT '',
    x REAL,
    z REAL,
    harvested_at TEXT NOT NULL,
    harvested_ts REAL NOT NULL,
    source TEXT NOT NULL DEFAULT 'manual',
    note TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_harvests_species ON harvests(species_code, harvested_ts DESC);
CREATE INDEX IF NOT EXISTS idx_harvests_reserve_species ON harvests(reserve_id, species_code);
CREATE INDEX IF NOT EXISTS idx_harvests_medal ON harvests(species_code, medal);
"""

MEDAL_ZH = {
    "great_one": "传奇 G1",
    "diamond": "钻石",
    "gold": "金牌",
    "silver": "银牌",
    "bronze": "铜牌",
    "none": "无奖牌",
}

SEX_ZH = {
    "male": "雄性",
    "female": "雌性",
    "unknown": "未知",
}


def _color_for_norm(val: float) -> tuple[int, int, int, int]:
    if val <= 0.03:
        return (0, 0, 0, 0)
    if val >= 1.0:
        return _PRESSURE_STOPS[-1][1]
    for i in range(len(_PRESSURE_STOPS) - 1):
        t0, c0 = _PRESSURE_STOPS[i]
        t1, c1 = _PRESSURE_STOPS[i + 1]
        if t0 <= val <= t1:
            f = (val - t0) / max(1e-6, t1 - t0)
            return (
                int(c0[0] + (c1[0] - c0[0]) * f),
                int(c0[1] + (c1[1] - c0[1]) * f),
                int(c0[2] + (c1[2] - c0[2]) * f),
                int(c0[3] + (c1[3] - c0[3]) * f),
            )
    return _PRESSURE_STOPS[-1][1]


def _ts_to_local_str(ts: float) -> str:
    try:
        return datetime.fromtimestamp(ts, timezone.utc).astimezone().strftime("%Y-%m-%d %H:%M:%S")
    except (OSError, OverflowError, ValueError):
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _infer_medal(rating: float | None, sp_info, fur_name: str = "") -> str:
    low = (fur_name or "").lower()
    if "fabled" in low or "great one" in low:
        return "great_one"
    if rating is None or not math.isfinite(rating) or rating <= 0:
        return "none"
    if sp_info is None:
        return "none"
    if sp_info.diamond > 0 and rating >= sp_info.diamond:
        return "diamond"
    if sp_info.gold > 0 and rating >= sp_info.gold:
        return "gold"
    if sp_info.silver > 0 and rating >= sp_info.silver:
        return "silver"
    return "bronze"


class HuntJournal:
    """Thread-safe SQLite hunting journal with silent save sync & safe SQL querying."""

    def __init__(self, db_path: Path | None = None):
        self.db_path = Path(db_path) if db_path else paths.data_file("hunting_journal.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._last_log_sig: tuple[int, int] | None = None
        self._init_db()
        self._migrate_legacy_json()

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(SCHEMA_SQL)

    def _migrate_legacy_json(self) -> None:
        legacy = self.db_path.with_name("hunt_journal.json")
        if not legacy.is_file():
            return
        try:
            raw = json.loads(legacy.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        res_map = raw.get("reserves") if isinstance(raw, dict) else None
        if not isinstance(res_map, dict):
            return
        with self._lock, self._connect() as conn:
            for rid_str, sp_map in res_map.items():
                try:
                    rid = int(rid_str)
                except ValueError:
                    continue
                res = reserves.get_reserve(rid)
                rname = res.zh_name if res else f"保护区 #{rid}"
                if not isinstance(sp_map, dict):
                    continue
                for sp_code, rows in sp_map.items():
                    if not isinstance(rows, list):
                        continue
                    for idx, row in enumerate(rows):
                        if not isinstance(row, dict):
                            continue
                        x, z = row.get("x"), row.get("z")
                        ts_str = str(row.get("ts") or datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
                        uid = f"legacy:{rid}:{sp_code}:{idx}:{x}:{z}:{ts_str}"
                        conn.execute(
                            """
                            INSERT OR IGNORE INTO harvests
                            (event_uid, reserve_id, reserve_name, species_code, species_zh, species_en,
                             rating, score, medal, sex, fur, fur_zh, x, z, harvested_at, harvested_ts, source, note)
                            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'manual', ?)
                            """,
                            (
                                uid, rid, rname, sp_code.upper(), "", "",
                                row.get("score"), row.get("score"), "none", "unknown",
                                str(row.get("fur") or ""), str(row.get("fur") or ""),
                                x, z, ts_str, time.time(), str(row.get("note") or ""),
                            ),
                        )
        try:
            legacy.rename(legacy.with_suffix(".json.migrated"))
        except OSError:
            pass

    # ------------------------------------------------------------------ Write API
    def add_kill(
        self,
        reserve_id: int,
        species_code: str,
        x: float | None,
        z: float | None,
        *,
        species_zh: str = "",
        species_en: str = "",
        rating: float | None = None,
        score: float | None = None,
        medal: str = "none",
        sex: str = "unknown",
        fur: str = "",
        fur_zh: str = "",
        note: str = "",
        source: str = "manual",
        harvested_ts: float | None = None,
    ) -> dict:
        if x is not None and not math.isfinite(x):
            raise ValueError("X 坐标无效")
        if z is not None and not math.isfinite(z):
            raise ValueError("Z 坐标无效")
        code = species_code.upper()
        ts_val = float(harvested_ts) if harvested_ts is not None else time.time()
        ts_str = _ts_to_local_str(ts_val)
        res = reserves.get_reserve(reserve_id) if reserve_id is not None else None
        rname = res.zh_name if res else ""
        uid = f"manual:{ts_val:.6f}:{code}:{x}:{z}"
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO harvests
                (event_uid, reserve_id, reserve_name, species_code, species_zh, species_en,
                 rating, score, medal, sex, fur, fur_zh, x, z, harvested_at, harvested_ts, source, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid, reserve_id, rname, code, species_zh, species_en,
                    rating, score if score is not None else rating,
                    medal, sex, fur, fur_zh or fur,
                    round(float(x), 2) if x is not None else None,
                    round(float(z), 2) if z is not None else None,
                    ts_str, ts_val, source, note,
                ),
            )
            row_id = cur.lastrowid
        return {
            "id": row_id,
            "reserve_id": reserve_id,
            "species_code": code,
            "x": x,
            "z": z,
            "rating": rating,
            "medal": medal,
            "sex": sex,
            "fur": fur,
            "ts": ts_str,
            "note": note,
        }

    def undo_last(self, reserve_id: int, species_code: str) -> dict | None:
        code = species_code.upper()
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM harvests WHERE reserve_id = ? AND species_code = ? AND source = 'manual' ORDER BY id DESC LIMIT 1",
                (reserve_id, code),
            ).fetchone()
            if not row:
                return None
            conn.execute("DELETE FROM harvests WHERE id = ?", (row["id"],))
            return dict(row)

    def clear_species(self, reserve_id: int, species_code: str, *, include_auto: bool = False) -> int:
        code = species_code.upper()
        with self._lock, self._connect() as conn:
            if include_auto:
                cur = conn.execute("DELETE FROM harvests WHERE reserve_id = ? AND species_code = ?", (reserve_id, code))
            else:
                cur = conn.execute(
                    "DELETE FROM harvests WHERE reserve_id = ? AND species_code = ? AND source = 'manual'",
                    (reserve_id, code),
                )
            return cur.rowcount

    # ------------------------------------------------------------------ Silent Background Sync
    def sync_from_save(
        self,
        save_dir: Path | None,
        *,
        live_pos: tuple[float, float] | None = None,
        current_reserve_id: int | None = None,
        force: bool = False,
    ) -> int:
        """Silently sync read-only hunting_log_adf harvest history into SQLite.

        Returns the number of newly inserted harvest rows.
        """
        if not save_dir:
            return 0
        log_path = Path(save_dir) / "hunting_log_adf"
        if not log_path.is_file():
            return 0
        try:
            st = log_path.stat()
            sig = (st.st_mtime_ns, st.st_size)
            if not force and sig == self._last_log_sig:
                return 0
            root = adf.parse_document(save.read_container(log_path).payload).parse_entry(0)
            after = log_path.stat()
            if (after.st_mtime_ns, after.st_size) != sig:
                return 0
        except Exception:
            return 0

        from . import landmarks, species_db

        hash_to_name = landmarks._needzone_species_by_hash()
        sp_by_norm = {
            species_db.fur_gallery.normalize(s.en_name): s
            for s in species_db.all_species()
        }
        for alias_k, alias_v in species_db.fur_gallery.ANIMAL_ALIASES.items():
            target = sp_by_norm.get(species_db.fur_gallery.normalize(alias_v))
            if target:
                sp_by_norm[alias_k] = target

        history = root.get("HarvestHistory", []) or []
        now = time.time()
        inserted = 0
        seen_sig = Counter()

        with self._lock, self._connect() as conn:
            for raw in history:
                if not isinstance(raw, dict):
                    continue
                sp_hash = raw.get("SpeciesName")
                raw_score = raw.get("Score")
                raw_trophy = raw.get("TrophyScore")
                raw_var = raw.get("VariationName")
                raw_ts = raw.get("Timestamp")
                raw_region = raw.get("RegionName")
                raw_gender = raw.get("Gender")

                sig_payload = f"{sp_hash}|{raw_score}|{raw_trophy}|{raw_var}|{raw_ts}|{raw_region}"
                occ = seen_sig[sig_payload]
                seen_sig[sig_payload] += 1
                uid = "save:" + sha1(f"{sig_payload}:{occ}".encode("utf-8")).hexdigest()

                # Resolve species
                en_name = hash_to_name.get(sp_hash) if isinstance(sp_hash, int) else (str(sp_hash) if sp_hash else None)
                sp_info = sp_by_norm.get(species_db.fur_gallery.normalize(en_name)) if en_name else None
                sp_code = sp_info.code if sp_info else (en_name.upper().replace(" ", "_") if en_name else f"HASH_{sp_hash:08X}" if isinstance(sp_hash, int) else "UNKNOWN")
                sp_zh = sp_info.zh_name if sp_info else (en_name or sp_code)
                sp_en = sp_info.en_name if sp_info else (en_name or sp_code)

                # In hunting_log_adf: Score is the float Trophy Rating; TrophyScore is the medal enum (0..5)
                score = float(raw_score) if isinstance(raw_score, (int, float)) and math.isfinite(raw_score) else None
                effective_rating = score if (score is not None and score > 0) else None

                # Gender if present in save record
                if raw_gender in (1, "male", "Male"):
                    sex = "male"
                elif raw_gender in (2, "female", "Female"):
                    sex = "female"
                else:
                    sex = "unknown"

                fur_en = str(raw_var) if isinstance(raw_var, str) else (f"#{raw_var:08X}" if isinstance(raw_var, int) and raw_var else "")
                fur_zh = species_db._translate_fur(fur_en) if fur_en and not fur_en.startswith("#") else fur_en
                medal_enum = {0: "none", 1: "bronze", 2: "silver", 3: "gold", 4: "diamond", 5: "great_one"}
                if isinstance(raw_trophy, int) and raw_trophy in medal_enum:
                    medal = medal_enum[raw_trophy]
                else:
                    medal = _infer_medal(effective_rating, sp_info, fur_en)

                ts_val = float(raw_ts) if isinstance(raw_ts, (int, float)) and math.isfinite(raw_ts) and raw_ts > 0 else now
                ts_str = _ts_to_local_str(ts_val)

                # If this is a live brand-new harvest (within 120s), attach live player coordinates & reserve!
                is_live_recent = abs(now - ts_val) <= 120.0
                px = round(float(live_pos[0]), 2) if (is_live_recent and live_pos is not None) else None
                pz = round(float(live_pos[1]), 2) if (is_live_recent and live_pos is not None) else None
                rid = current_reserve_id if (is_live_recent and current_reserve_id is not None) else None
                res_obj = reserves.get_reserve(rid) if rid is not None else None
                rname = res_obj.zh_name if res_obj else ""

                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO harvests
                    (event_uid, reserve_id, reserve_name, species_code, species_zh, species_en,
                     rating, score, medal, sex, fur, fur_zh, x, z, harvested_at, harvested_ts, source, note)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'auto_save', '存档自动同步')
                    """,
                    (
                        uid, rid, rname, sp_code, sp_zh, sp_en,
                        effective_rating, score, medal, sex, fur_en, fur_zh,
                        px, pz, ts_str, ts_val,
                    ),
                )
                if cur.rowcount > 0:
                    inserted += 1

        self._last_log_sig = sig
        return inserted

    # ------------------------------------------------------------------ Read & Query API
    def get_kills(self, reserve_id: int, species_code: str) -> list[dict]:
        """Return coordinate-bearing kills ONLY for (reserve_id, species_code) for pressure clouds."""
        code = species_code.upper()
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, x, z, rating, medal, sex, fur, fur_zh, harvested_at AS ts, note
                FROM harvests
                WHERE reserve_id = ? AND species_code = ? AND x IS NOT NULL AND z IS NOT NULL
                ORDER BY harvested_ts ASC
                """,
                (reserve_id, code),
            ).fetchall()
            return [dict(r) for r in rows]

    def species_counts(self, reserve_id: int) -> dict[str, int]:
        """Return kill counts per species_code for the map sidebar."""
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT species_code, COUNT(*) AS cnt
                FROM harvests
                WHERE reserve_id = ? OR reserve_id IS NULL
                GROUP BY species_code
                """,
                (reserve_id,),
            ).fetchall()
            return {r["species_code"]: int(r["cnt"]) for r in rows}

    def medal_counts(self, species_code: str) -> dict[str, int]:
        """Return {bronze, silver, gold, diamond, great_one, none, total} for one species."""
        code = species_code.upper()
        counts = {"bronze": 0, "silver": 0, "gold": 0, "diamond": 0, "great_one": 0, "none": 0, "total": 0}
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT medal, COUNT(*) AS cnt FROM harvests WHERE species_code = ? GROUP BY medal",
                (code,),
            ).fetchall()
            for r in rows:
                m = r["medal"] if r["medal"] in counts else "none"
                counts[m] += int(r["cnt"])
                counts["total"] += int(r["cnt"])
        return counts

    def query_top20(self, species_code: str | None = None, limit: int = 20) -> list[dict]:
        with self._lock, self._connect() as conn:
            if species_code:
                rows = conn.execute(
                    """
                    SELECT id, harvested_at, species_zh, reserve_name, rating, medal, sex, fur_zh, x, z, source
                    FROM harvests
                    WHERE species_code = ?
                    ORDER BY harvested_ts DESC, id DESC
                    LIMIT ?
                    """,
                    (species_code.upper(), int(limit)),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT id, harvested_at, species_zh, reserve_name, rating, medal, sex, fur_zh, x, z, source
                    FROM harvests
                    ORDER BY harvested_ts DESC, id DESC
                    LIMIT ?
                    """,
                    (int(limit),),
                ).fetchall()
            return [dict(r) for r in rows]

    def run_readonly_sql(self, sql_text: str, max_rows: int = 200) -> tuple[list[str], list[tuple]]:
        """Execute a user-supplied read-only SELECT/WITH SQLite query safely."""
        cleaned = (sql_text or "").strip().rstrip(";")
        if not cleaned:
            raise ValueError("SQL 语句不能为空")
        upper = cleaned.lstrip("(").upper()
        if not (upper.startswith("SELECT") or upper.startswith("WITH") or upper.startswith("PRAGMA TABLE_INFO")):
            raise ValueError("出于安全保护，仅允许执行 SELECT / WITH 只读查询语句")
        if ";" in cleaned:
            raise ValueError("一次仅支持执行单条 SQL 查询语句")

        uri = f"file:{self.db_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        try:
            cur = conn.execute(cleaned)
            cols = [d[0] for d in (cur.description or [])]
            rows = cur.fetchmany(max_rows)
            return cols, rows
        finally:
            conn.close()


def compute_relative_pressure_grid(
    kills: list[dict],
    reserve: reserves.ReserveInfo,
    grid_w: int = 180,
    grid_h: int = 180,
    sigma_norm: float = 0.048,
) -> tuple[list[float], float]:
    """Compute a normalized [0.0 .. 1.0] dynamic relative pressure grid for one species."""
    n = grid_w * grid_h
    if not kills:
        return [0.0] * n, 0.0

    pts: list[tuple[float, float]] = []
    for k in kills:
        if k.get("x") is None or k.get("z") is None:
            continue
        uv = reserve.world_to_norm(k["x"], k["z"])
        if uv is not None:
            pts.append(uv)
    if not pts:
        return [0.0] * n, 0.0

    raw = [0.0] * n
    inv_2sig2 = 1.0 / (2.0 * sigma_norm * sigma_norm)
    cutoff_r = sigma_norm * 3.1

    for u, v in pts:
        gx0 = max(0, int((u - cutoff_r) * grid_w))
        gx1 = min(grid_w - 1, int((u + cutoff_r) * grid_w))
        gy0 = max(0, int((v - cutoff_r) * grid_h))
        gy1 = min(grid_h - 1, int((v + cutoff_r) * grid_h))
        for gy in range(gy0, gy1 + 1):
            nv = (gy + 0.5) / grid_h
            dv2 = (nv - v) ** 2
            row_off = gy * grid_w
            for gx in range(gx0, gx1 + 1):
                nu = (gx + 0.5) / grid_w
                d2 = (nu - u) ** 2 + dv2
                val = math.exp(-d2 * inv_2sig2)
                if val > 0.008:
                    raw[row_off + gx] += val

    max_val = max(raw) if raw else 0.0
    if max_val <= 1e-9:
        return [0.0] * n, 0.0
    return [v / max_val for v in raw], max_val


def render_pressure_overlay(
    kills: list[dict],
    reserve: reserves.ReserveInfo,
    width: int,
    height: int,
    *,
    grid_size: int = 160,
    sigma_norm: float = 0.048,
) -> Image.Image | None:
    if not kills or width <= 0 or height <= 0:
        return None
    norm, max_val = compute_relative_pressure_grid(kills, reserve, grid_size, grid_size, sigma_norm=sigma_norm)
    if max_val <= 0.0:
        return None
    img = Image.new("RGBA", (grid_size, grid_size), (0, 0, 0, 0))
    img.putdata([_color_for_norm(v) for v in norm])
    return img.resize((width, height), Image.Resampling.BILINEAR)

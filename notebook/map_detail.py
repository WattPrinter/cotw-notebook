"""Visible high resolution terrain tiles and bounded map rendering."""
from __future__ import annotations

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import io
import json
import math
from pathlib import Path
import time
import urllib.request

from PIL import Image

from .reserves import ReserveInfo


SLUGS = {
    0: "hirschfelden", 1: "layton-lake-district", 2: "medved-taiga",
    3: "vurhonga-savanna", 4: "parque-fernando", 6: "yukon-valley",
    8: "cuatro-colinas", 9: "silver-ridge-peaks", 10: "te-awaroa",
    11: "rancho-del-arroyo", 12: "mississippi-acres", 13: "revontuli-coast",
    14: "new-england-mountains", 16: "emerald-coast", 17: "sundarpatan",
    18: "salzwiesen-park", 19: "askiy-ridge", 20: "torr-nan-sithean",
    21: "intisuyu", 22: "goodnight-ranch",
}
TILE_SIZE = 512
MAX_ZOOM = 4
TILES_URL = "https://tiles.gamesomg.com/thehunter/"
METADATA_URL = "https://gamesomg.com/assets/data/thehunter-"
Rect = tuple[int, int, int, int]
Key = tuple[str, int, int, int]


def viewport(rect: Rect, size: tuple[int, int]) -> Rect | None:
    """Intersect a positioned image (left, top, width, height) with the canvas."""
    x, y, w, h = rect
    visible = max(x, 0), max(y, 0), min(x + w, size[0]), min(y + h, size[1])
    return visible if visible[0] < visible[2] and visible[1] < visible[3] else None


def render_piece(image: Image.Image, rect: Rect, visible: Rect, *, smooth=True) -> Image.Image:
    """Sample only the visible canvas pixels from an image in the same coordinate frame."""
    x, y, w, h = rect
    left, top, right, bottom = visible
    iw, ih = image.size
    u0, v0, u1, v1 = (left - x) * iw / w, (top - y) * ih / h, (right - x) * iw / w, (bottom - y) * ih / h
    return image.resize(
        (right - left, bottom - top),
        Image.Resampling.LANCZOS if smooth else Image.Resampling.BILINEAR,
        box=(max(0, u0), max(0, v0), min(iw, u1), min(ih, v1)),
    )


@dataclass(frozen=True)
class Grid:
    x0: float
    z0: float
    span: float

    def tiles(self, reserve: ReserveInfo, rect: Rect, visible: Rect):
        """Return the visible tile indices and their canvas rectangles."""
        left, top, width, height = rect
        px_per_x = width / (reserve.max_x - reserve.min_x)
        px_per_z = height / (reserve.max_z - reserve.min_z)
        ideal = math.ceil(math.log2(max(px_per_x, px_per_z) * self.span / TILE_SIZE))
        level = max(2, min(MAX_ZOOM, ideal))
        count = 1 << level
        steps_x, steps_y = self.span * px_per_x / count, self.span * px_per_z / count
        start_x = left + (self.x0 - reserve.min_x) * px_per_x
        start_y = top + (self.z0 - reserve.min_z) * px_per_z
        x0, y0, x1, y1 = visible
        for ty in range(max(0, math.floor((y0 - start_y) / steps_y)),
                        min(count, math.ceil((y1 - start_y) / steps_y))):
            for tx in range(max(0, math.floor((x0 - start_x) / steps_x)),
                            min(count, math.ceil((x1 - start_x) / steps_x))):
                ax, bx = (round(start_x + tx * steps_x), round(start_x + (tx + 1) * steps_x))
                ay, by = (round(start_y + ty * steps_y), round(start_y + (ty + 1) * steps_y))
                if bx > ax and by > ay:
                    yield (level, tx, ty), (ax, ay, bx - ax, by - ay)


def _download(url: str, limit: int) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "COTWNotebook/1.1"})
    with urllib.request.urlopen(request, timeout=5) as response:
        return response.read(limit + 1)


class DetailTiles:
    """Main-thread state. Workers read only public terrain and cache tiles locally."""

    def __init__(self, cache: Path):
        self.cache = cache
        self.pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="map-tiles")
        self.grids = {"goodnight-ranch": Grid(-16384, 0, 16384)}
        self.tiles: OrderedDict[Key, Image.Image] = OrderedDict()
        self.pending = {}
        self.retry = {}

    def _grid(self, slug: str) -> Grid:
        path = self.cache / slug / "world.json"
        if path.is_file():
            raw = json.loads(path.read_bytes())
        else:
            payload = _download(METADATA_URL + slug + "-map.json", 2_000_000)
            raw = json.loads(payload)["world"]
        coords = tuple(float(raw[key]) for key in ("x0", "z0", "span"))
        if not all(math.isfinite(value) and abs(value) <= 1_000_000 for value in coords) or coords[2] <= 0:
            raise ValueError("invalid terrain georeference")
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(raw), encoding="utf-8")
        return Grid(*coords)

    def _tile(self, slug: str, level: int, x: int, y: int) -> Image.Image:
        path = self.cache / slug / str(level) / f"{x}_{y}.webp"
        new = not path.is_file()
        payload = (_download(f"{TILES_URL}{slug}/topo/v1/{level}/{x}_{y}.webp", 500_000)
                   if new else path.read_bytes())
        with Image.open(io.BytesIO(payload)) as source:
            if source.size != (TILE_SIZE, TILE_SIZE):
                raise ValueError("unexpected map tile size")
            tile = source.convert("RGBA")
        if new:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(payload)
        return tile

    def _request(self, key, worker, *args):
        if key in self.pending or len(self.pending) >= 16 or time.monotonic() < self.retry.get(key, 0):
            return
        self.pending[key] = self.pool.submit(worker, *args)

    def collect(self) -> tuple[bool, bool]:
        """Collect complete I/O. Return whether the map changed and whether I/O remains."""
        changed = False
        for key, future in tuple(self.pending.items()):
            if not future.done():
                continue
            del self.pending[key]
            try:
                value = future.result()
            except Exception:
                if not future.cancelled():
                    self.retry[key] = time.monotonic() + 45
                continue
            self.retry.pop(key, None)
            if isinstance(key, str):
                self.grids[key] = value
            else:
                self.tiles[key] = value
                while len(self.tiles) > 48:
                    self.tiles.popitem(last=False)
            changed = True
        return changed, bool(self.pending)

    def paint(self, frame: Image.Image, reserve: ReserveInfo, rect: Rect, visible: Rect) -> bool:
        slug = SLUGS.get(reserve.reserve_id)
        if slug is None or reserve.flip_z:
            return False
        grid = self.grids.get(slug)
        if grid is None:
            self._request(slug, self._grid, slug)
            return False
        if not (grid.x0 <= reserve.min_x < reserve.max_x <= grid.x0 + grid.span
                and grid.z0 <= reserve.min_z < reserve.max_z <= grid.z0 + grid.span):
            return False

        placements = [((slug, *coords), dest) for coords, dest in grid.tiles(reserve, rect, visible)]
        needed = {key for key, _ in placements}
        for key, future in tuple(self.pending.items()):
            if key not in needed and future.cancel():
                del self.pending[key]
        painted = False
        for key, dest in placements:
            x, y, w, h = dest
            area = max(x, visible[0]), max(y, visible[1]), min(x + w, visible[2]), min(y + h, visible[3])
            if area[0] >= area[2] or area[1] >= area[3]:
                continue
            tile = self.tiles.get(key)
            if tile is None:
                self._request(key, self._tile, *key)
                continue
            self.tiles.move_to_end(key)
            frame.alpha_composite(render_piece(tile, dest, area), (area[0] - visible[0], area[1] - visible[1]))
            painted = True
        return painted

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)

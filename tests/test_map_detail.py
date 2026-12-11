from __future__ import annotations

import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image

from notebook import map_detail, reserves


class TestViewport(unittest.TestCase):
    def test_zoom_only_renders_visible_extent(self):
        source = Image.new("RGB", (300, 300), (10, 80, 20))
        rect = (-12000, -2400, 15500, 3500)
        crop = map_detail.viewport(rect, (700, 500))
        self.assertEqual(crop, (0, 0, 700, 500))
        self.assertEqual(map_detail.render_piece(source, rect, crop).size, (700, 500))
        self.assertIsNone(map_detail.viewport((750, 0, 20, 20), (700, 500)))

    @unittest.skipUnless(os.environ.get("COTW_DETAIL_TEST_TILES"), "requires downloaded native map samples")
    def test_real_texas_tile_load_keeps_saved_point_at_same_coordinate(self):
        # Crop a 512x512 region around the real point from the player's screenshot.
        # The entire span here is drawn at 0.5 screen pixels per world metre.
        reserve = reserves.get_reserve(22)
        point = (-9586.0, 7844.0)
        u, v = reserve.world_to_norm(*point)
        rect = (int(256 - u * 4864), int(256 - v * 4864), 4864, 4864)
        visible = (0, 0, 512, 512)
        fixture = Path(os.environ["COTW_DETAIL_TEST_TILES"])
        tile_source = Image.open(fixture / "goodnight-ranch" / "4" / "6_7.webp")
        frame = Image.new("RGBA", (512, 512))

        def resolve_fixture(url, _limit):
            name = url.rsplit("/", 1)[-1]
            level = url.rsplit("/", 2)[-2]
            return (fixture / "goodnight-ranch" / level / name).read_bytes()

        with tempfile.TemporaryDirectory() as folder, patch.object(map_detail, "_download", resolve_fixture):
            tiles = map_detail.DetailTiles(Path(folder))
            try:
                tiles.paint(frame, reserve, rect, visible)
                deadline = time.monotonic() + 3
                while tiles.pending and time.monotonic() < deadline:
                    tiles.collect()
                    time.sleep(0.02)
                self.assertTrue(tiles.paint(frame, reserve, rect, visible))
                px = round(rect[0] + u * rect[2])
                py = round(rect[1] + v * rect[3])
                self.assertEqual(frame.getpixel((px, py)), tile_source.convert("RGBA").getpixel((327, 338)))
                self.assertTrue((Path(folder) / "goodnight-ranch" / "4" / "6_7.webp").is_file())
            finally:
                tiles.close()
                tile_source.close()

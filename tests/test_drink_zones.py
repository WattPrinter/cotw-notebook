"""Drink point regression tests. Real game saves are supplied privately."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch

from PIL import Image

from notebook import drink_zones, paths, reserves


class TestCoordinates(unittest.TestCase):
    def test_project_official_world_bounds(self):
        reserve = reserves.get_reserve(9)
        self.assertEqual(reserve.world_to_norm(reserve.min_x, reserve.min_z), (0.0, 0.0))
        point = (-3524.0, -9976.0)  # Signed world coordinates exercise both axes.
        u, v = reserve.world_to_norm(*point)
        self.assertAlmostEqual(reserve.norm_to_world(u, v)[0], point[0])
        self.assertAlmostEqual(reserve.norm_to_world(u, v)[1], point[1])

    def test_display_unknown_and_overnight_windows(self):
        self.assertEqual(drink_zones.DrinkPoint(0, 0, None, None).hours(), "时段未知")
        self.assertEqual(drink_zones.DrinkPoint(0, 0, 22.5, 3).hours(), "22:30–03:00（跨午夜）")


@unittest.skipUnless(os.environ.get("COTW_DRINK_TEST_SAVE"), "requires the verified real save copy")
class TestRealDrinkZones(unittest.TestCase):
    def setUp(self):
        self.source = Path(os.environ["COTW_DRINK_TEST_SAVE"])

    def test_species_separation_and_water_alignment(self):
        reader = drink_zones.Reader()
        data = reader.read(self.source, 9)
        self.assertEqual(data.unresolved, 0)
        self.assertEqual(len(data.points["BLACK_BEAR"]), 53)
        self.assertEqual(len(data.points["PLAINS_BISON"]), 18)
        self.assertTrue(set(data.points["BLACK_BEAR"]).isdisjoint(data.points["PLAINS_BISON"]))
        self.assertTrue(all(point.hours() == "04:00–08:00" for point in data.points["BLACK_BEAR"]))
        self.assertEqual(len(reader.read(self.source, 1).points["BLACK_BEAR"]), 1)
        self.assertFalse(reader.read(self.source, 8).reserve_recorded)
        self.assertIs(reader.read(self.source, 9), data)

        texas = reader.read(self.source, 22)
        sheep = texas.points["DESERT_BIGHORN_SHEEP"]
        self.assertEqual(texas.unresolved, 0)
        self.assertEqual({(point.x, point.z) for point in sheep}, {
            (-9538.0, 8340.0), (-9650.0, 7972.0), (-9586.0, 7844.0),
            (-9538.0, 6852.0), (-9570.0, 6724.0),
        })
        self.assertTrue(all(point.hours() == "12:00–15:00" for point in sheep))
        self.assertFalse(set(sheep) & set(texas.points["ROCKY_MOUNTAIN_ELK"]))

        reserve = reserves.get_reserve(9)
        base = paths.package_data_dir() / "official_maps" / "r9" / "topo.jpg"
        with Image.open(base) as img:
            pixels = img.load()
            counts = [0, 0, 0, 0]
            bucket = next(row for row in drink_zones._document(self.source / drink_zones.SAVE_NAME)["NZData"]
                          if row["ReserveId"] == 9)
            for row in bucket["NeedZoneData"]:
                pos = row["Position"]
                u, v = reserve.world_to_norm(pos["X"], pos["Z"])
                x, y = round(u * (img.width - 1)), round(v * (img.height - 1))
                neighborhood = (pixels[i, j] for i in range(max(0, x - 6), min(img.width, x + 7))
                                for j in range(max(0, y - 6), min(img.height, y + 7)))
                if any(b > r + 10 and b > g + 5 for r, g, b in neighborhood):
                    counts[row["NeedType"]] += 1
            self.assertEqual(counts, [0, 0, 117, 0])

    def test_ui_and_autosave_replacement(self):
        import tkinter as tk
        from notebook.app import COTWNotebookApp

        older = Path(os.environ["COTW_DRINK_TEST_OLDER"])
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            for path in self.source.glob("animal_population_*"):
                shutil.copy2(path, folder / path.name)
            zone_file = folder / drink_zones.SAVE_NAME
            shutil.copy2(older, zone_file)
            with (patch.dict(os.environ, {"COTW_NOTEBOOK_DATA_DIR": str(folder / "state")}),
                  patch.object(COTWNotebookApp, "_resolve_save_dir", return_value=folder),
                  patch.object(COTWNotebookApp, "_start_player_poll"),
                  patch.object(COTWNotebookApp, "_fetch_official_topo_async"),
                  patch.object(COTWNotebookApp, "_fetch_habitat_band_async")):
                root = tk.Tk()
                app = COTWNotebookApp(root)
                try:
                    def wait_for(condition, seconds=8):
                        deadline = time.monotonic() + seconds
                        while time.monotonic() < deadline:
                            root.update()
                            if condition():
                                return
                            time.sleep(0.03)
                        self.fail(app.drink_status_var.get())

                    def select_species(code):
                        app._select_species(next(s for s in app.roster if s.code == code))

                    self.assertFalse(app.layer_pressure.get())
                    select_species("BLACK_BEAR")
                    wait_for(lambda: app.drink_count_var.get() == "现存饮水点 53")
                    self.assertEqual(sum(len(points) for points in app._drink_markers.values()), 53)
                    select_species("PLAINS_BISON")
                    self.assertEqual(app.drink_count_var.get(), "现存饮水点 18")
                    self.assertEqual(sum(len(points) for points in app._drink_markers.values()), 18)
                    app.layer_drink_points.set(False)
                    app._draw_drink_points()
                    self.assertFalse(app._drink_markers)
                    app.layer_drink_points.set(True)

                    app.reserve_var.set(reserves.get_reserve(22).zh_name)
                    app._on_reserve_change()
                    select_species("PLAINS_BISON")
                    wait_for(lambda: app.drink_count_var.get() == "现存饮水点 1")
                    select_species("DESERT_BIGHORN_SHEEP")
                    self.assertEqual(app.drink_count_var.get(), "现存饮水点 5")
                    self.assertEqual(sum(len(points) for points in app._drink_markers.values()), 5)
                    select_species("PLAINS_BISON")

                    replacement = folder / "incoming"
                    shutil.copy2(self.source / drink_zones.SAVE_NAME, replacement)
                    replacement.replace(zone_file)
                    wait_for(lambda: app.drink_count_var.get() == "现存饮水点 2")

                    with patch.object(app, "set_toast") as toast:
                        app._manual_refresh_drink_points()
                        self.assertIn("正在重新读取", app.drink_status_var.get())
                        wait_for(lambda: toast.called)
                        self.assertIn("存档无新变化", toast.call_args.args[0])
                        self.assertIn("现存 2 处", toast.call_args.args[0])

                    zone_file.write_bytes(b"interrupted write")
                    app._refresh_drink_points()
                    wait_for(lambda: "显示上次读取" in app.drink_status_var.get())
                    self.assertEqual(app.drink_count_var.get(), "现存饮水点 2")
                    shutil.copy2(self.source / drink_zones.SAVE_NAME, zone_file)
                    app._refresh_drink_points()
                    wait_for(lambda: "显示上次读取" not in app.drink_status_var.get())
                    self.assertEqual(app.drink_count_var.get(), "现存饮水点 2")

                    installed_at = zone_file.stat().st_mtime_ns
                    shutil.copy2(older, zone_file)
                    newer = installed_at + 2_000_000_000
                    os.utime(zone_file, ns=(newer, newer))
                    app._manual_refresh_drink_points()
                    wait_for(lambda: "1 处历史" in app.drink_status_var.get())
                    self.assertEqual(app.drink_count_var.get(), "现存饮水点 1")
                    canvas = app.map_canvas
                    live, = canvas.find_withtag("live_drink_shape")
                    gray, = set(canvas.find_withtag("drink_point")) - {live}
                    before = canvas.itemcget(live, "fill")
                    wait_for(lambda: canvas.itemcget(live, "fill") != before)
                    self.assertEqual(canvas.itemcget(gray, "fill"), "#a3a3a3")
                finally:
                    app._on_close()

    def test_history_survives_restart_and_restores_rediscovered_point(self):
        earlier = Path(os.environ["COTW_DRINK_TEST_OLDER"])
        current = self.source / drink_zones.SAVE_NAME
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            account = base / "account"
            account.mkdir()
            shutil.copy2(self.source / "animal_population_22", account / "animal_population_22")
            zone_file = account / drink_zones.SAVE_NAME
            db = base / "history.db"
            shutil.copy2(current, zone_file)
            version = zone_file.stat().st_mtime_ns
            original = drink_zones.Reader(db).read(account, 22)
            self.assertEqual(len(original.points["PLAINS_BISON"]), 2)
            # Replay the real older data as a new save to exercise one confirmed loss.
            shutil.copy2(earlier, zone_file)
            os.utime(zone_file, ns=(version + 2_000_000_000, version + 2_000_000_000))
            snapshot = drink_zones.Reader(db).read(account, 22)
            lost = [p for p in snapshot.points["PLAINS_BISON"] if p.retired_at]
            self.assertEqual(len(lost), 1)
            self.assertIn(lost[0].location, {p.location for p in original.points["PLAINS_BISON"]})
            self.assertEqual(drink_zones.Reader(db).read(account, 22), snapshot)

            other = base / "other-account"
            shutil.copytree(account, other)
            unrelated = drink_zones.Reader(db).read(other, 22)
            self.assertEqual(len(unrelated.points["PLAINS_BISON"]), 1)
            self.assertFalse(any(p.retired_at for p in unrelated.points["PLAINS_BISON"]))

            shutil.copy2(current, zone_file)
            os.utime(zone_file, ns=(version + 4_000_000_000, version + 4_000_000_000))
            restored = drink_zones.Reader(db).read(account, 22)
            self.assertEqual(restored.points["PLAINS_BISON"], original.points["PLAINS_BISON"])

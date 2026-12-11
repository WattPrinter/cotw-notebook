"""Comprehensive unit & GUI smoke tests for COTW Notebook (荒野手账)."""
from __future__ import annotations

import os
from pathlib import Path
import tempfile
import unittest

from notebook import (
    hunt_journal,
    landmarks,
    launcher,
    live_fov,
    map_colorizer,
    reserves,
    settings,
    species_db,
)


class TestCleanMods(unittest.TestCase):
    def test_fov_clamping(self):
        cfg = live_fov.clamp_fov_settings({"world_fov": 250, "weapon_fov": 5, "scope_fov": 40, "iron_fov": 25})
        self.assertEqual(cfg["world_fov"], 170)
        self.assertEqual(cfg["weapon_fov"], 20)
        self.assertEqual(cfg["scope_fov"], 40)
        self.assertEqual(cfg["iron_fov"], 25)

    def test_launcher_mounts_verified(self):
        from notebook import paths

        if not all(paths.find_mount_dir(name) for name in ("mount-clear-nv", "mount-fast-start")):
            self.skipTest("Optional mounts are not installed")
        vfs, notes = launcher.build_launch_args(clear_nv=True, fast_start=True)
        self.assertEqual(vfs[0], "--vfs-fs")
        self.assertNotIn("--", vfs)
        self.assertNotIn(".", vfs)
        self.assertEqual(vfs[-2:], ["--vfs-archive", "archives_win64"])
        self.assertIn("夜视去绿滤镜", notes)
        self.assertIn("跳过启动动画", notes)


class TestReservesAndLandmarks(unittest.TestCase):
    def test_silver_ridge_peaks_and_projection(self):
        srp = reserves.get_reserve(9)
        self.assertIsNotNone(srp)
        self.assertEqual(srp.zh_name, "银岭峰")
        u, v = srp.world_to_norm((srp.min_x + srp.max_x) / 2, (srp.min_z + srp.max_z) / 2)
        self.assertAlmostEqual(u, 0.5, places=4)
        self.assertAlmostEqual(v, 0.5, places=4)
        wx, wz = srp.norm_to_world(u, v)
        self.assertAlmostEqual(wx, (srp.min_x + srp.max_x) / 2, places=2)
        self.assertAlmostEqual(wz, (srp.min_z + srp.max_z) / 2, places=2)

    def test_outposts_and_lookout_towers_loaded(self):
        ops = landmarks.get_outposts(9)
        lts = landmarks.get_lookout_towers(9)
        self.assertGreater(len(ops), 5)
        self.assertGreater(len(lts), 5)

    def test_biome_colorizer_produces_real_color(self):
        srp = reserves.get_reserve(9)
        img = map_colorizer.load_colored_reserve_map(srp, max_dim=320)
        self.assertIsNotNone(img)
        self.assertEqual(img.mode, "RGB")
        # Ensure it is genuinely colored, not grayscale
        px = list(img.getdata())[::17]
        colored_pixels = sum(1 for r, g, b in px if not (r == g == b))
        self.assertGreater(colored_pixels, len(px) * 0.5)


class TestSpeciesAndFurProbabilities(unittest.TestCase):
    def test_srp_roster_furs_and_logo(self):
        roster = species_db.species_for_reserve(9)
        codes = {s.code for s in roster}
        self.assertIn("PLAINS_BISON", codes)
        self.assertIn("ROCKY_MOUNTAIN_ELK", codes)
        bison = next(s for s in roster if s.code == "PLAINS_BISON")
        self.assertEqual(bison.zh_name, "平原野牛")
        self.assertEqual(bison.animal_class, 9)
        self.assertGreater(len(bison.furs), 3)
        # Exact spawn probabilities present
        self.assertTrue(any(f.probability_pct > 0 for f in bison.furs))
        # Schedule active phases
        self.assertEqual(species_db.activity_at_hour(bison, 9.0), "drink")
        self.assertEqual(species_db.activity_at_hour(bison, 5.5), "feed")
        self.assertEqual(species_db.activity_at_hour(bison, 13.0), "rest")
        # Silhouette badge renders cleanly with hexagonal class number
        badge = species_db.render_silhouette_badge(bison.silhouette_group, size=62, animal_class=bison.animal_class)
        self.assertEqual(badge.size, (62, 62))
        # Medal icons render cleanly
        for m in ("silver", "gold", "diamond", "great_one"):
            self.assertEqual(species_db.render_medal_icon(m, size=20).size, (20, 20))
        # G1 furs included on Great One species (e.g. Black Bear on SRP)
        bear = next(s for s in roster if s.code == "BLACK_BEAR")
        g1_furs = [f for f in bear.furs if f.rarity_key == "great_one"]
        self.assertGreater(len(g1_furs), 0)
        self.assertTrue(any(f.image_path is not None and f.image_path.is_file() for f in g1_furs))


class TestPerSpeciesDynamicPressureJournal(unittest.TestCase):
    def test_sqlite_medals_top20_and_readonly_sql(self):
        with tempfile.TemporaryDirectory() as tmp:
            j = hunt_journal.HuntJournal(Path(tmp) / "hunting_journal.db")
            for i in range(25):
                medal = "diamond" if i == 0 else ("gold" if i < 5 else "silver")
                j.add_kill(9, "PLAINS_BISON", 100.0 + i, 200.0 + i, species_zh="平原野牛", rating=150.0 + i, medal=medal, sex="male", fur="Albino")
            j.add_kill(9, "BLACK_BEAR", 300.0, 400.0, species_zh="美洲黑熊", rating=24.5, medal="great_one", sex="male", fur="Fabled Glacier")

            # Per-species medal counts
            mc = j.medal_counts("PLAINS_BISON")
            self.assertEqual(mc["diamond"], 1)
            self.assertEqual(mc["gold"], 4)
            self.assertEqual(mc["silver"], 20)
            self.assertEqual(mc["great_one"], 0)
            self.assertEqual(mc["total"], 25)
            self.assertEqual(j.medal_counts("BLACK_BEAR")["great_one"], 1)

            # Default Top 20 cap
            top20 = j.query_top20("PLAINS_BISON")
            self.assertEqual(len(top20), 20)

            # Custom read-only SQL query works
            cols, rows = j.run_readonly_sql("SELECT species_code, medal FROM harvests WHERE medal IN ('diamond','great_one')")
            self.assertEqual(cols, ["species_code", "medal"])
            self.assertEqual(len(rows), 2)

            # Non-SELECT SQL is safely rejected
            with self.assertRaises(ValueError):
                j.run_readonly_sql("DELETE FROM harvests")

    def test_isolation_and_dynamic_relative_shift(self):
        srp = reserves.get_reserve(9)
        with tempfile.TemporaryDirectory() as tmp:
            j = hunt_journal.HuntJournal(Path(tmp) / "journal.db")
            ax, az = srp.norm_to_world(0.25, 0.30)
            bx, bz = srp.norm_to_world(0.75, 0.70)

            # Log 2 kills at A, 1 kill at B for PLAINS_BISON
            j.add_kill(9, "PLAINS_BISON", ax, az)
            j.add_kill(9, "PLAINS_BISON", ax + 10, az + 10)
            j.add_kill(9, "PLAINS_BISON", bx, bz)

            # Strict species isolation: ROCKY_MOUNTAIN_ELK has 0 kills
            self.assertEqual(len(j.get_kills(9, "ROCKY_MOUNTAIN_ELK")), 0)
            self.assertEqual(len(j.get_kills(9, "PLAINS_BISON")), 3)

            g1, max1 = hunt_journal.compute_relative_pressure_grid(j.get_kills(9, "PLAINS_BISON"), srp, 80, 80)
            idx_a = int(0.30 * 80) * 80 + int(0.25 * 80)
            idx_b = int(0.70 * 80) * 80 + int(0.75 * 80)
            self.assertGreater(max1, 0)
            self.assertGreater(g1[idx_a], 0.90)
            self.assertLess(g1[idx_b], 0.65)

            # Now B overtakes A with 3 more kills (total 4 at B vs 2 at A)
            for i in range(3):
                j.add_kill(9, "PLAINS_BISON", bx + i * 5, bz - i * 5)

            g2, max2 = hunt_journal.compute_relative_pressure_grid(j.get_kills(9, "PLAINS_BISON"), srp, 80, 80)
            self.assertGreater(max2, max1)
            # Dynamic relative shift: B is now the hottest core (~1.0), A lightened (<0.65)!
            self.assertGreater(g2[idx_b], 0.90)
            self.assertLess(g2[idx_a], 0.65)

            overlay = hunt_journal.render_pressure_overlay(j.get_kills(9, "PLAINS_BISON"), srp, 200, 200, grid_size=60)
            self.assertIsNotNone(overlay)
            self.assertEqual(overlay.size, (200, 200))

    def test_settings_persistence(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "settings.json"
            cfg = settings.load_settings(p)
            settings.save_settings(cfg, p)
            reloaded = settings.load_settings(p)


class TestAppSmoke(unittest.TestCase):
    def test_hotkey_edges_dual_path(self):
        from notebook.hotkey import HotkeyEdges, VK_OEM_3
        edges = HotkeyEdges(debounce_s=0.38)
        # First press triggers cleanly
        self.assertTrue(edges.sample(VK_OEM_3, True, True, True, 1.0))
        # Held key does not retrigger
        self.assertFalse(edges.sample(VK_OEM_3, True, False, True, 1.1))
        # Release then immediate press within 380ms debounce is suppressed
        self.assertFalse(edges.sample(VK_OEM_3, False, False, True, 1.15))
        self.assertFalse(edges.sample(VK_OEM_3, True, True, True, 1.2))
        # Release then press after 380ms triggers cleanly again
        self.assertFalse(edges.sample(VK_OEM_3, False, False, True, 1.3))
        self.assertTrue(edges.sample(VK_OEM_3, True, True, True, 1.5))

    def test_gui_startup_and_settings_persist(self):
        import tkinter as tk
        from notebook.app import COTWNotebookApp, SettingsModal

        with tempfile.TemporaryDirectory() as tmp:
            old_env = os.environ.get("COTW_NOTEBOOK_DATA_DIR")
            os.environ["COTW_NOTEBOOK_DATA_DIR"] = tmp
            try:
                root = tk.Tk()
                root.withdraw()
                app = COTWNotebookApp(root)
                root.update_idletasks()
                self.assertEqual(app.current_reserve.reserve_id, 9)
                self.assertIsNotNone(app.current_species)

                # Open settings, modify values, confirm save
                m1 = SettingsModal(app)
                m1.fov_vars["world_fov"].set(115)
                m1.console_key_var.set("F8")
                m1.bino_key_var.set("F9")
                m1.clear_nv_var.set(False)
                m1._confirm_save()

                # Reopen settings -> must retain saved values (never reset!)
                m2 = SettingsModal(app)
                self.assertEqual(m2.fov_vars["world_fov"].get(), 115)
                self.assertEqual(m2.console_key_var.get(), "F8")
                self.assertEqual(m2.bino_key_var.get(), "F9")
                self.assertFalse(m2.clear_nv_var.get())
                m2.destroy()

                app._on_hour_change(17.5)
                srp = app.current_reserve
                x, z = srp.norm_to_world(0.5, 0.5)
                app.journal.add_kill(srp.reserve_id, app.current_species.code, x, z)
                app._render_map()
                app._on_close()
            finally:
                if old_env is None:
                    os.environ.pop("COTW_NOTEBOOK_DATA_DIR", None)
                else:
                    os.environ["COTW_NOTEBOOK_DATA_DIR"] = old_env

    def test_map_marks_draw_erase_and_lake_highlight(self):
        from notebook import map_marks, official_maps, reserves

        with tempfile.TemporaryDirectory() as tmp:
            store = map_marks.MapMarksStore(Path(tmp) / "marks.json")
            store.add_stroke(9, "ROCKY_MOUNTAIN_ELK", [(0.20, 0.20), (0.25, 0.20), (0.30, 0.20)])
            self.assertEqual(len(store.get_strokes(9, "ROCKY_MOUNTAIN_ELK")), 1)
            # Reload from disk
            store2 = map_marks.MapMarksStore(Path(tmp) / "marks.json")
            self.assertEqual(len(store2.get_strokes(9, "ROCKY_MOUNTAIN_ELK")), 1)
            # Rolling backup exists and auto-recovers if primary file is corrupted
            self.assertTrue(store2.backup_path.is_file())
            (Path(tmp) / "marks.json").write_text("{corrupted", encoding="utf-8")
            store_recovered = map_marks.MapMarksStore(Path(tmp) / "marks.json")
            self.assertEqual(len(store_recovered.get_strokes(9, "ROCKY_MOUNTAIN_ELK")), 1)
            # Erase across stroke
            self.assertTrue(store2.erase_at(9, "ROCKY_MOUNTAIN_ELK", 0.25, 0.20, 0.08))
            self.assertEqual(len(store2.get_strokes(9, "ROCKY_MOUNTAIN_ELK")), 0)
            # Toggle Main Lake & verify persistence
            self.assertTrue(store2.toggle_main_lake(9, "ROCKY_MOUNTAIN_ELK", "120_80"))
            store3 = map_marks.MapMarksStore(Path(tmp) / "marks.json")
            self.assertIn("120_80", store3.get_main_lakes(9, "ROCKY_MOUNTAIN_ELK"))
            self.assertFalse(store3.toggle_main_lake(9, "ROCKY_MOUNTAIN_ELK", "120_80"))
            self.assertNotIn("120_80", store3.get_main_lakes(9, "ROCKY_MOUNTAIN_ELK"))
            # Death pins persistence & single/clear removal
            store3.add_death_pin(9, "BLACK_BEAR", -1234.5, 678.9, ts="12:00:00")
            store3.add_death_pin(9, "BLACK_BEAR", -1100.0, 700.0, ts="12:05:00")
            store4 = map_marks.MapMarksStore(Path(tmp) / "marks.json")
            pins = store4.get_death_pins(9, "BLACK_BEAR")
            self.assertEqual(len(pins), 2)
            self.assertAlmostEqual(pins[0]["x"], -1234.5, places=1)
            self.assertTrue(store4.remove_death_pin_at(9, "BLACK_BEAR", 0))
            self.assertEqual(len(store4.get_death_pins(9, "BLACK_BEAR")), 1)
            store4.clear_death_pins(9, "BLACK_BEAR")
            self.assertEqual(len(store4.get_death_pins(9, "BLACK_BEAR")), 0)

        r9 = reserves.get_reserve(9)
        comps = official_maps.get_drink_lake_components(r9, "ROCKY_MOUNTAIN_ELK", "Rocky Mountain Elk")
        self.assertIsNotNone(comps)
        lids = list(comps[1].values())
        self.assertGreater(len(lids), 5)
        ov = official_maps.get_drink_zone_overlay(
            r9, "ROCKY_MOUNTAIN_ELK", "Rocky Mountain Elk", main_lake_ids=frozenset(lids[:2])
        )
        self.assertIsNotNone(ov)
        self.assertEqual(ov.mode, "RGBA")

    def test_mouse_xbutton2_bino_hold_toggle_and_auto_release(self):
        from notebook.bino_toggle import BinoHoldController

        events = []
        ctrl = BinoHoldController(enabled=True, send_rmb_fn=lambda down: events.append(down))
        # Outside game -> side button does nothing
        ctrl.step(game_fg=False, btn_down=True, btn_latched=True, bare=True, cancel_pressed=False, now=1.0)
        self.assertFalse(ctrl.holding)
        self.assertEqual(events, [])
        # Release, then press side-upper button inside game -> engages RMB hold
        ctrl.step(game_fg=True, btn_down=False, btn_latched=False, bare=True, cancel_pressed=False, now=1.1)
        ctrl.step(game_fg=True, btn_down=True, btn_latched=True, bare=True, cancel_pressed=False, now=1.5)
        self.assertTrue(ctrl.holding)
        self.assertEqual(events, [True])
        # Press again -> releases RMB
        ctrl.step(game_fg=True, btn_down=False, btn_latched=False, bare=True, cancel_pressed=False, now=1.6)
        ctrl.step(game_fg=True, btn_down=True, btn_latched=True, bare=True, cancel_pressed=False, now=2.0)
        self.assertFalse(ctrl.holding)
        self.assertEqual(events, [True, False])
        # Re-engage then lose foreground -> auto-releases RMB safely
        ctrl.step(game_fg=True, btn_down=False, btn_latched=False, bare=True, cancel_pressed=False, now=2.1)
        ctrl.step(game_fg=True, btn_down=True, btn_latched=True, bare=True, cancel_pressed=False, now=2.5)
        self.assertTrue(ctrl.holding)
        ctrl.step(game_fg=False, btn_down=False, btn_latched=False, bare=True, cancel_pressed=False, now=2.6)
        self.assertFalse(ctrl.holding)
        self.assertEqual(events, [True, False, True, False])

    def test_goodnight_ranch_reserve_and_species(self):
        from notebook import official_maps, reserves, species_db

        r22 = reserves.get_reserve(22)
        self.assertIsNotNone(r22)
        self.assertEqual(r22.zh_name, "古德奈特牧场")
        self.assertEqual(r22.en_name, "Goodnight Ranch")
        # Playable center (-7586, 9108) must project cleanly inside (0.1..0.9, 0.1..0.9)
        uv = r22.world_to_norm(-7586.0, 9108.0)
        self.assertIsNotNone(uv)
        self.assertTrue(0.1 < uv[0] < 0.9 and 0.1 < uv[1] < 0.9)
        # Bundled official full-color topo map must load offline
        topo = official_maps.get_official_topo_map(r22, allow_fetch=False)
        self.assertIsNotNone(topo)
        self.assertEqual(topo.size, (1280, 1280))
        # All 16 Goodnight Ranch species must be registered, including the 3 new Texas species
        sps = species_db.species_for_reserve(22)
        codes = {s.code for s in sps}
        self.assertEqual(len(sps), 16)
        for req in ("ANKOLE_WATUSI", "PERE_DAVIDS_DEER", "SCIMITAR_HORNED_ORYX", "WHITETAIL_DEER", "FERAL_PIG"):
            self.assertIn(req, codes)
        oryx = next(s for s in sps if s.code == "SCIMITAR_HORNED_ORYX")
        self.assertEqual(oryx.zh_name, "弯角剑羚")
        self.assertEqual(oryx.animal_class, 6)
        self.assertTrue(any(f.rarity_key == "great_one" for f in oryx.furs))
        # An unlabeled species reference must never be returned as a fur sample.
        from notebook import fur_gallery
        for species in sps:
            if species.code in {"ANKOLE_WATUSI", "PERE_DAVIDS_DEER", "SCIMITAR_HORNED_ORYX"}:
                refs = fur_gallery.species_references(species.en_name)
                self.assertTrue(any(label == "游戏物种参考图" for _, label in refs),
                                f"Missing visible reference for {species.code}")
        for s in sps:
            for fur in s.furs:
                if fur.image_path:
                    self.assertNotEqual(fur.image_path.stem, fur_gallery._slug(s.en_name))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "scimitar_horned_oryx.webp").touch()
            self.assertEqual(fur_gallery.local_images(root, oryx.en_name, "Fabled Caliche", "male"), [])

    def test_partial_gallery_uses_bundled_fur_sample(self):
        from unittest.mock import patch
        from notebook import fur_gallery

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            external = root / "external"
            external.mkdir()
            bundled = root / "fur_gallery"
            bundled.mkdir()
            filename = fur_gallery.image_names("Plains Bison", "Albino", "male")[0]
            expected = bundled / filename
            expected.touch()
            with patch.object(fur_gallery.paths, "bundle_root", return_value=root):
                self.assertEqual(fur_gallery.local_images(external, "Plains Bison", "Albino", "male"),
                                 [expected])
                self.assertEqual(fur_gallery.matching_files(external, iter([filename])), [expected])


if __name__ == "__main__":
    unittest.main()

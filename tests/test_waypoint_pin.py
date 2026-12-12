from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from notebook.app import COTWNotebookApp
from notebook.map_marks import MapMarksStore


class WaypointPinTests(unittest.TestCase):
    def test_icon_click_preserves_game_coordinates(self):
        root = tk.Tk()
        self.addCleanup(root.destroy)
        root.attributes("-alpha", 0)
        app = COTWNotebookApp.__new__(COTWNotebookApp)
        app.map_canvas = tk.Canvas(root, width=400, height=300)
        app.map_canvas.pack()
        app.map_canvas.winfo_width = Mock(return_value=400)
        app.map_canvas.winfo_height = Mock(return_value=300)
        app.current_species = SimpleNamespace(code="BLACK_BEAR")
        app.current_reserve = SimpleNamespace(reserve_id=9)
        app.player_world_pos = (-7300, -10425)
        app.save_dir = Path("test")
        pos = (-7753.51953125, -10389.2705078125)
        app.live_waypoint = (app._drink_context(), pos)
        app._world_to_canvas = Mock(return_value=(140, 150))
        app._canvas_to_world = Mock(return_value=(1, 2))
        app._main_lake_mode = False
        app._show_map_click_menu = Mock()
        app.set_toast = Mock()
        app._draw_waypoint()

        def click(x, y, dragged=False):
            app._map_dragged = dragged
            app._map_drag_origin = x, y, 0, 0
            app._on_map_drag_end(SimpleNamespace(x=x, y=y))

        with TemporaryDirectory() as folder:
            path = Path(folder) / "pins.json"
            app.marks = MapMarksStore(path)
            for x, y in [(140, 126), (148, 133), (140, 133), (140, 149), (140, 150)]:
                self.assertEqual(app._waypoint_at(x, y), pos)
            click(140, 133, dragged=True)
            self.assertFalse(path.exists())
            click(148, 133)
            pin, = MapMarksStore(path).get_death_pins(9, "BLACK_BEAR")
            self.assertEqual((pin["x"], pin["z"]), pos)
            app._canvas_to_world.assert_not_called()
            click(140, 126)
            self.assertEqual(app._show_map_click_menu.call_args.kwargs, {"pin_index": 0})
            click(167, 133)
            self.assertEqual(app._show_map_click_menu.call_args.args[1], (1, 2))
            app.live_waypoint = None
            self.assertIsNone(app._waypoint_at(140, 133))

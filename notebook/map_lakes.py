"""Paint manual main-lake marks on water pixels of the displayed map."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

GRID = 640
BRUSH_RADIUS_PIXELS = 18


class WaterBrush:
    def __init__(self, image: Image.Image):
        rgb = np.asarray(image.convert("RGB").resize((GRID, GRID), Image.Resampling.BILINEAR), dtype=np.int16)
        red, green, blue = rgb.transpose(2, 0, 1)
        core = (blue >= red + 9) & (green >= red + 2) & (blue >= green - 10) & (blue >= 23)
        edge = (blue >= red + 3) & (green >= red - 2) & (blue >= green - 14) & (blue >= 17)
        near_core = np.asarray(Image.fromarray(core.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
        self.water = core | (edge & near_core)

    @staticmethod
    def _rasterize(draw, radius, points, fill):
        pixels = [(round(u * (GRID - 1)), round(v * (GRID - 1))) for u, v in points]
        brush = max(1, round(radius * GRID))
        if len(pixels) > 1:
            draw.line(pixels, fill=fill, width=brush * 2 + 1, joint="curve")
        for x, y in pixels:
            draw.ellipse((x - brush, y - brush, x + brush, y + brush), fill=fill)

    def mask(self, strokes, legacy: Image.Image | None = None) -> np.ndarray:
        if legacy is None:
            surface = Image.new("L", (GRID, GRID))
            old_marked = np.zeros((GRID, GRID), dtype=bool)
        else:
            surface = legacy.resize((GRID, GRID), Image.Resampling.NEAREST)
            old_marked = np.asarray(surface) > 0
        draw = ImageDraw.Draw(surface)
        for stroke in strokes:
            radius, points, *mode = stroke
            erase = bool(mode and mode[0])
            self._rasterize(draw, radius, points, 0 if erase else 255)
        return (self.water | old_marked) & (np.asarray(surface) > 0)

    def overlay(self, strokes, *, editing: bool, legacy: Image.Image | None = None) -> Image.Image:
        marked = self.mask(strokes, legacy)
        rgba = np.zeros((GRID, GRID, 4), dtype=np.uint8)
        if editing:
            rgba[self.water & ~marked] = (25, 176, 214, 222)
            rgba[marked] = (255, 193, 42, 255)
        else:
            rgba[marked] = (8, 24, 118, 238)
        return Image.fromarray(rgba)

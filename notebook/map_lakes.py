"""Paint manual main-lake marks on water pixels of the displayed map."""
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

BRUSH_RADIUS_PIXELS = 18


class WaterBrush:
    def __init__(self, image: Image.Image, map_rect, visible):
        left, top, self.map_width, self.map_height = map_rect
        self.origin = left - visible[0], top - visible[1]
        self.size = image.size
        rgb = np.asarray(image.convert("RGB"), dtype=np.int16)
        red, green, blue = rgb.transpose(2, 0, 1)
        core = (blue >= red + 6) & (green >= red + 1) & (blue >= green - 10) & (blue >= 20)
        edge = (blue >= red + 2) & (green >= red - 2) & (blue >= green - 14) & (blue >= 17)
        near_core = np.asarray(Image.fromarray(core.astype(np.uint8) * 255).filter(ImageFilter.MaxFilter(3))) > 0
        self.water = core | (edge & near_core)

    def _rasterize(self, draw, radius, points, fill):
        left, top = self.origin
        pixels = [(round(left + u * self.map_width), round(top + v * self.map_height)) for u, v in points]
        brush = max(1, round(radius * min(self.map_width, self.map_height)))
        if len(pixels) > 1:
            draw.line(pixels, fill=fill, width=brush * 2 + 1, joint="curve")
        for x, y in pixels:
            draw.ellipse((x - brush, y - brush, x + brush, y + brush), fill=fill)

    def mask(self, strokes, legacy: Image.Image | None = None) -> np.ndarray:
        if legacy is None:
            surface = Image.new("L", self.size)
            old_marked = np.zeros(self.water.shape, dtype=bool)
        else:
            surface = legacy.point(lambda alpha: 255 if alpha >= 128 else 0)
            old_marked = np.asarray(surface) > 0
        draw = ImageDraw.Draw(surface)
        for stroke in strokes:
            radius, points, *mode = stroke
            erase = bool(mode and mode[0])
            self._rasterize(draw, radius, points, 0 if erase else 255)
        return (self.water | old_marked) & (np.asarray(surface) > 0)

    def overlay(self, strokes, *, editing: bool, legacy: Image.Image | None = None) -> Image.Image:
        marked = self.mask(strokes, legacy)
        rgba = np.zeros((*self.water.shape, 4), dtype=np.uint8)
        if editing:
            rgba[self.water & ~marked] = (25, 176, 214, 222)
            rgba[marked] = (255, 193, 42, 255)
        else:
            rgba[marked] = (8, 24, 118, 238)
        return Image.fromarray(rgba)

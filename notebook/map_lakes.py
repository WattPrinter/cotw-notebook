"""Paint manual main-lake marks on water pixels of the displayed map."""
import numpy as np
from PIL import Image, ImageDraw

GRID = 640


class WaterBrush:
    def __init__(self, image: Image.Image):
        rgb = np.asarray(image.convert("RGB").resize((GRID, GRID), Image.Resampling.BILINEAR), dtype=np.int16)
        red, green, blue = rgb.transpose(2, 0, 1)
        self.water = (blue >= red + 13) & (green >= red + 5) & (blue > 38)

    def mask(self, strokes) -> np.ndarray:
        surface = Image.new("L", (GRID, GRID))
        draw = ImageDraw.Draw(surface)
        for radius, points in strokes:
            pixels = [(round(u * (GRID - 1)), round(v * (GRID - 1))) for u, v in points]
            brush = max(1, round(radius * GRID))
            if len(pixels) > 1:
                draw.line(pixels, fill=255, width=brush * 2 + 1, joint="curve")
            for x, y in pixels:
                draw.ellipse((x - brush, y - brush, x + brush, y + brush), fill=255)
        return self.water & (np.asarray(surface) > 0)

    def overlay(self, strokes, *, editing: bool) -> Image.Image:
        marked = self.mask(strokes)
        rgba = np.zeros((GRID, GRID, 4), dtype=np.uint8)
        if editing:
            rgba[self.water & ~marked] = (25, 176, 214, 222)
            rgba[marked] = (255, 193, 42, 255)
        else:
            rgba[marked] = (8, 24, 118, 238)
        return Image.fromarray(rgba)

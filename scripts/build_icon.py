"""Draws app/dashboard/static/screen_time.ico. Only needed after a change of the icon.

Run: .venv\\Scripts\\python scripts\\build_icon.py

Pillow comes with Streamlit. It cannot read SVG, so the shapes of icon.svg ("hourglass-high"
of Tabler Icons) are repeated here in the same 24 x 24 grid. Change both files together.
"""

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw

TARGET = Path(__file__).resolve().parent.parent / "app" / "dashboard" / "static" / "screen_time.ico"
BACKGROUND = "#3A73C0"
GRID = 24
RADIUS = 5.28  # 22 % of the grid.
# Size in pixels: scale of the hourglass and stroke width in the grid. Small icons get a
# larger hourglass with thicker lines, otherwise it cannot be recognized.
SIZES = {
    16: (0.86, 2.9),
    24: (0.84, 2.6),
    32: (0.8, 2.3),
    48: (0.76, 2.0),
    64: (0.76, 2.0),
    128: (0.76, 2.0),
    256: (0.76, 2.0),
}
_OVERSAMPLING = 8

Point = tuple[float, float]


def _arc(x: float, y: float, radius: float, first: int, last: int) -> list[Point]:
    """Degrees, clockwise on the screen, from the right."""
    step = 3 if last > first else -3
    return [
        (x + radius * math.cos(math.radians(a)), y + radius * math.sin(math.radians(a)))
        for a in range(first, last + step, step)
    ]


def _shapes() -> list[list[Point]]:
    lower = [
        *_arc(12, 18, 6, 180, 360),
        *_arc(17, 20, 1, 0, 90),
        *_arc(7, 20, 1, 90, 180),
    ]
    lower.append(lower[0])
    upper = [(x, GRID - y) for x, y in lower]
    return [lower, upper, [(6.5, 7), (17.5, 7)]]


def draw(size: int) -> Image.Image:
    scale, stroke = SIZES[size]
    unit = size * _OVERSAMPLING / GRID
    image = Image.new("RGBA", (size * _OVERSAMPLING,) * 2, (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    edge = size * _OVERSAMPLING - 1
    pen.rounded_rectangle((0, 0, edge, edge), RADIUS * unit, fill=BACKGROUND)
    half = stroke * scale * unit / 2
    for shape in _shapes():
        points = [
            tuple((GRID / 2 + (value - GRID / 2) * scale) * unit for value in point)
            for point in shape
        ]
        pen.line(points, fill="white", width=round(2 * half))
        for x, y in points:  # Round ends and joins.
            pen.ellipse((x - half, y - half, x + half, y + half), fill="white")
    return image.resize((size, size), Image.Resampling.LANCZOS)


def build(target: Path) -> None:
    images = [draw(size) for size in sorted(SIZES, reverse=True)]
    images[0].save(
        target, sizes=[image.size for image in images], append_images=images[1:]
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else TARGET)

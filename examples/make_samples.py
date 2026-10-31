"""Draw the example line drawings: uv run examples/make_samples.py"""

import math
from pathlib import Path

from PIL import Image, ImageDraw

here = Path(__file__).parent


def canvas(w, h):
    img = Image.new("L", (w, h), 255)
    return img, ImageDraw.Draw(img)


img, d = canvas(400, 360)
d.line([(40, 160), (200, 30), (360, 160)], fill=0, width=3)
d.rectangle((70, 160, 330, 340), outline=0, width=3)
d.rectangle((170, 240, 230, 340), outline=0, width=3)
d.rectangle((95, 190, 145, 240), outline=0, width=3)
d.rectangle((255, 190, 305, 240), outline=0, width=3)
img.save(here / "house.png")

img, d = canvas(440, 440)
d.polygon([(40, 290), (400, 290), (340, 350), (100, 350)], outline=0, width=3)  # hull
d.line([(220, 40), (220, 290)], fill=0, width=3)  # mast
d.polygon([(220, 50), (220, 270), (80, 270)], outline=0, width=3)  # mainsail
d.polygon([(230, 80), (230, 270), (370, 270)], outline=0, width=3)  # jib
d.line([(220, 40), (260, 55), (220, 70)], fill=0, width=3)  # flag
d.line([(x, 395 + 12 * math.sin(x / 440 * 6 * math.pi)) for x in range(10, 431, 2)], fill=0, width=3)  # water
img.save(here / "sailboat.png")

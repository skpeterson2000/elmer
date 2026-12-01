#!/usr/bin/env python3
"""Build data/sky/moon.jpg, the lunar surface the station clock's moon is drawn from.

    python3 tools/moonmap.py path/to/lroc_color_2k.jpg

The source is NASA's CGI Moon Kit (svs.gsfc.nasa.gov/4720): the LROC WAC
color mosaic from the Lunar Reconnaissance Orbiter, as an equirectangular
map, longitude -180 at the left edge, 0 in the middle, east to the right.
Credit: NASA's Scientific Visualization Studio. It is fetched once by
whoever runs this, never by a unit: the unit carries the file this writes.
"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "sky" / "moon.jpg"
SIZE = (1024, 512)


def main(source):
    image = Image.open(source).convert("RGB")
    if image.size[0] != 2 * image.size[1]:
        sys.exit(f"{source} is {image.size}, not an equirectangular 2:1 map")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    image.resize(SIZE, Image.LANCZOS).save(OUT, "JPEG", quality=88, optimize=True)
    print(f"wrote {OUT}: {SIZE[0]}x{SIZE[1]}, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

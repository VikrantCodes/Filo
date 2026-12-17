"""Visual layout inspector for Filo.

The existing audits check that elements EXIST. This one checks what the
screen actually LOOKS like, by rendering it and reducing the screenshot to
ASCII art, so the layout can be read directly.

Run with the server already listening:  python3.11 tests/inspect_layout.py
"""

from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get("FILO_TEST_BASE", "http://127.0.0.1:5000")
SHOTS = "/tmp/filo-inspect"

# A ramp from dark to light. Index 0 is darkest.
RAMP = " .:-=+*#%@"
RAMP = "@%#*+=-:. "  # reversed: light -> dark reads better as text


def ascii_art(path: str, width: int = 110, height: int = 42) -> str:
    """Reduce a PNG to a text grid using luminance."""
    from PIL import Image

    img = Image.open(path).convert("L")
    w, h = img.size
    cols = width
    rows = max(1, int(height * (h / w) * (width / max(width, 1)) * 0.5))
    # Keep the aspect ratio roughly right for a terminal cell.
    rows = max(8, int(width * (h / w) / 2.1))
    img = img.resize((cols, rows), Image.LANCZOS)
    pixels = img.load()

    lines = []
    for y in range(rows):
        line = []
        for x in range(cols):
            v = pixels[x, y]
            # Terminals are taller than wide, so stretch horizontally.
            line.append(RAMP[min(len(RAMP) - 1, v * len(RAMP) // 256)])
        lines.append("".join(line))
    return "\n".join(lines)


def region_report(path: str) -> str:
    """Report where the ink is: which bands of the page have content."""
    from PIL import Image

    img = Image.open(path).convert("L")
    w, h = img.size
    rows = []
    for y in range(0, h, max(1, h // 30)):
        band = img.crop((0, y, w, min(h, y + max(1, h // 30))))
        px = band.load()
        dark = 0
        total = 0
        for yy in range(band.size[1]):
            for xx in range(0, band.size[0], 3):
                total += 1
                if px[xx, yy] < 150:
                    dark += 1
        rows.append((y / h, dark / max(1, total)))
    return "  ".join(f"{int(p*100):3d}%:{int(v*100):2d}" for p, v in rows)


def main():
    os.makedirs(SHOTS, exist_ok=True)
    screens = [
        ("landing", "/"),
        ("create", "/create"),
        ("processing", "/processing"),
        ("hub", "/hub"),
    ]

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        for theme in ("light", "dark"):
            for name, path in screens:
                page.goto(BASE + path, wait_until="networkidle")
                page.wait_for_timeout(1200)
                page.evaluate(
                    f"document.documentElement.setAttribute('data-theme','{theme}')"
                )
                page.wait_for_timeout(400)
                shot = f"{SHOTS}/{name}-{theme}.png"
                page.screenshot(path=shot)
                print(f"\n{'=' * 118}")
                print(f"  {name.upper()}  ({theme})   {shot}")
                print("=" * 118)
                print(ascii_art(shot))
                print(f"  ink by band: {region_report(shot)}")
        browser.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

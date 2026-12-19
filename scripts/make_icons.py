"""Make the app icons (PNG) for "Add to Home Screen" from the logo in the header. Run once; the PNGs are committed.

    python3 scripts/make_icons.py

Needs Playwright for Python with Chromium (the same as scripts/record_demo.py). No other package.
Writes frontend/public/icons/: icon-192.png and icon-512.png (the logo as it is), icon-maskable-512.png (the logo
inside the safe zone on night blue, for phones that cut icons into circles or squircles), apple-touch-icon.png (180).
"""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "frontend" / "public" / "icons"
NIGHT = "#0d2152"  # the header colour (--night in frontend/src/styles.css)

# The same drawing as Logo() in frontend/src/App.tsx: a small folded blanket.
LOGO = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32" width="{size}" height="{size}">
  <rect x="1" y="1" width="30" height="30" rx="8" fill="#f5f9ff"/>
  <path d="M5 11h22M5 16h22M5 21h22" stroke="#0d2152" stroke-width="3" stroke-linecap="round"/>
  <path d="M22 5v22" stroke="#ffc243" stroke-width="3.5" stroke-linecap="round"/>
</svg>"""

# name, canvas size, logo size, background (None = transparent corners)
ICONS = [
    ("icon-192.png", 192, 192, None),
    ("icon-512.png", 512, 512, None),
    ("icon-maskable-512.png", 512, 300, NIGHT),  # the logo stays well inside the central 80 % safe zone
    ("apple-touch-icon.png", 180, 132, NIGHT),   # iOS wants no transparency; it rounds the corners itself
]


def page_for(size, logo, background):
    fill = background or "transparent"
    return (f"<!doctype html><html><body style='margin:0;width:{size}px;height:{size}px;background:{fill};"
            f"display:grid;place-items:center'>{LOGO.format(size=logo)}</body></html>")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for name, size, logo, background in ICONS:
            page = browser.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
            page.set_content(page_for(size, logo, background))
            page.screenshot(path=str(OUT / name), omit_background=background is None)
            page.close()
            print("wrote", (OUT / name).relative_to(ROOT))
        browser.close()


if __name__ == "__main__":
    main()

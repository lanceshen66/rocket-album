"""Sanity check the rendered site: pages, images, internal links."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"
data = json.loads((ROOT / "data" / "rockets.json").read_text("utf-8"))

cards = data["rockets"]
missing_pages = [r["slug"] for r in cards if not (SITE / "rocket" / f"{r['slug']}.html").exists()]
missing_img = [r["slug"] for r in cards
               if (ROOT / r["image"]).exists() is False
               and (ROOT / r["sticker"]).exists() is False]

html = (SITE / "index.html").read_text("utf-8")
links = set(re.findall(r'href="rocket/([^"]+)"', html))
broken = [l for l in links if not (SITE / "rocket" / l).exists()]

detail_broken = 0
for page in (SITE / "rocket").glob("*.html"):
    txt = page.read_text("utf-8")
    if "../assets/style.css" not in txt:
        detail_broken += 1
    for src in re.findall(r'img src="\.\./([^"]+)"', txt):
        if not (SITE / src).exists():
            detail_broken += 1

print(f"cards={len(cards)} missing_pages={len(missing_pages)} no_picture={len(missing_img)}")
print(f"index_links={len(links)} broken_links={len(broken)} detail_issues={detail_broken}")
print(f"with_photo={sum(1 for r in cards if (ROOT / r['image']).exists())}/{len(cards)} "
      f"stickers={sum(1 for r in cards if (ROOT / r['sticker']).exists())}")

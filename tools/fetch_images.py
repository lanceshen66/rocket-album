"""Fetch one picture per card and normalise it for the web.

Order of preference:
  1. the LL2 image attached to the vehicle record (already 1920px wide)
  2. a Wikimedia Commons search hit, license and author recorded
  3. nothing — the site draws a silhouette placeholder instead

Everything is resized to <=1000px on the long side and stored as WebP, with a
manifest in data/images.json so attribution never gets lost.
"""

from __future__ import annotations

import io
import json
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import quote

import requests
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "rockets.json"
PHOTO_DIR = ROOT / "assets" / "img" / "photo"
MANIFEST = ROOT / "data" / "images.json"
UA = {"User-Agent": "rocket-album/1.0 (dataset build; contact: repository owner)"}
COMMONS = "https://commons.wikimedia.org/w/api.php"
BAD_WORDS = re.compile(
    r"logo|insignia|emblem|patch|map|diagram|drawing|scheme|chart|stamp|"
    r"coin|poster|cover|icon|svg|render|model|lego|toy| cake",
    re.I,
)


def download(url: str, timeout: int = 25) -> bytes | None:
    for attempt in range(2):
        try:
            r = requests.get(url, headers=UA, timeout=timeout)
            if r.status_code == 200 and r.content:
                return r.content
        except Exception as exc:
            if attempt:
                print(f"    download failed: {exc}", file=sys.stderr)
            time.sleep(1.5)
    return None


def title_matches(name: str, title: str) -> bool:
    """Guard against Commons handing back a photo of something else."""
    def norm(s):
        return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()

    n, t = norm(name), norm(title)
    if n and n in t:
        return True
    words = [w for w in n.split() if len(w) >= 3 and w not in ("block", "the", "and")]
    if not words:
        words = [w for w in n.split() if len(w) >= 2]
    return sum(1 for w in words if w in t.split()) >= max(1, min(2, len(words)))


def commons_lookup(name: str) -> dict | None:
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"{name} rocket launch", "gsrnamespace": 6, "gsrlimit": 12,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata",
        "iiurlwidth": 1400, "iiextmetadatafilter": "LicenseShortName|Artist|Credit",
    }
    try:
        r = requests.get(COMMONS, params=params, headers=UA, timeout=45)
        pages = (r.json().get("query") or {}).get("pages") or {}
    except Exception as exc:
        print(f"    commons failed: {exc}", file=sys.stderr)
        return None

    best, best_score = None, -1
    for page in pages.values():
        info = (page.get("imageinfo") or [{}])[0]
        title, mime = page.get("title", ""), info.get("mime", "")
        if BAD_WORDS.search(title) or mime not in ("image/jpeg", "image/png"):
            continue
        if not title_matches(name, title):
            continue
        width, height = info.get("width", 0), info.get("height", 0)
        if width < 900:
            continue
        meta = info.get("extmetadata") or {}
        lic = (meta.get("LicenseShortName") or {}).get("value", "")
        if "non-free" in lic.lower() or "fair use" in lic.lower():
            continue
        score = min(width, 3000) / 100 + (40 if 0.9 < height / max(width, 1) < 3.2 else 0)
        if score > best_score:
            best_score = score
            artist = re.sub(r"<[^>]+>", "", (meta.get("Artist") or {}).get("value", ""))
            best = {
                "url": info.get("thumburl") or info.get("url"),
                "page": info.get("descriptionurl"),
                "license": lic,
                "credit": artist.strip()[:80],
                "width": width, "height": height,
            }
    return best


def save_webp(raw: bytes, slug: str, max_side: int = 1000) -> tuple[str, int, int] | None:
    try:
        img = Image.open(io.BytesIO(raw))
    except Exception:
        return None
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGB")
    img.thumbnail((max_side, max_side), Image.LANCZOS)
    if img.width < 320:
        return None
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    out = PHOTO_DIR / f"{slug}.webp"
    img.save(out, "WEBP", quality=84, method=6)
    return f"assets/img/photo/{slug}.webp", img.width, img.height


def process(rec: dict, manifest: dict) -> tuple[str, dict | None]:
    slug = rec["slug"]
    if (PHOTO_DIR / f"{slug}.webp").exists() and slug in manifest:
        return slug, manifest[slug]

    entry = None
    # a hand-pinned override always wins over auto lookup
    if rec.get("image_override") and rec.get("image_url"):
        raw = download(rec["image_url"])
        if raw:
            saved = save_webp(raw, slug)
            if saved:
                fixed = rec["image_override"]
                entry = {
                    "file": saved[0], "w": saved[1], "h": saved[2],
                    "source": "Wikimedia Commons",
                    "url": rec["image_url"],
                    "page": fixed.get("page") or rec.get("wiki"),
                    "license": fixed.get("license") or "见原图页面",
                    "credit": fixed.get("credit") or "",
                }
    if entry:
        return slug, entry

    hit = commons_lookup(rec["name"])
    if hit and hit["url"]:
        raw = download(hit["url"])
        if raw:
            saved = save_webp(raw, slug)
            if saved:
                entry = {
                    "file": saved[0], "w": saved[1], "h": saved[2],
                    "source": "Wikimedia Commons",
                    "url": hit["url"], "page": hit["page"],
                    "license": hit["license"], "credit": hit["credit"],
                }

    if not entry and rec.get("image_url"):
        raw = download(rec["image_url"])
        if raw:
            saved = save_webp(raw, slug)
            if saved:
                fixed = rec.get("image_override") or {}
                entry = {
                    "file": saved[0], "w": saved[1], "h": saved[2],
                    "source": "Wikimedia Commons" if fixed else "Launch Library 2",
                    "url": rec["image_url"],
                    "page": fixed.get("page") or rec.get("wiki"),
                    "license": fixed.get("license") or "见原图页面",
                    "credit": fixed.get("credit") or rec.get("manufacturer") or "",
                }
    return slug, entry


def main() -> int:
    only_missing = "--missing" in sys.argv
    retry = "--retry-failed" in sys.argv
    data = json.loads(DATA.read_text("utf-8"))
    manifest = json.loads(MANIFEST.read_text("utf-8")) if MANIFEST.exists() else {}

    if retry:
        todo = [r for r in data["rockets"] if not (PHOTO_DIR / f"{r['slug']}.webp").exists()]
        print(f"{len(todo)} cards without a picture, retrying LL2 sequentially", flush=True)
        fixed = 0
        for i, rec in enumerate(todo, 1):
            if not rec.get("image_url"):
                continue
            raw = download(rec["image_url"], timeout=60)
            if not raw:
                raw = download(rec["image_url"], timeout=90)
            saved = save_webp(raw, rec["slug"]) if raw else None
            if saved:
                manifest[rec["slug"]] = {
                    "file": saved[0], "w": saved[1], "h": saved[2],
                    "source": "Launch Library 2", "url": rec["image_url"],
                    "page": rec.get("wiki"), "license": "见原图页面",
                    "credit": rec.get("manufacturer") or "",
                }
                fixed += 1
                print(f"[{i}/{len(todo)}] {rec['name']} ok", flush=True)
            else:
                print(f"[{i}/{len(todo)}] {rec['name']} still missing", flush=True)
        MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
        print(f"recovered {fixed}", flush=True)
        return 0

    todo = [r for r in data["rockets"]
            if not (only_missing and (PHOTO_DIR / f"{r['slug']}.webp").exists())]
    print(f"{len(todo)} cards to process", flush=True)

    done = 0
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(process, rec, manifest): rec for rec in todo}
        for fut in as_completed(futures):
            rec = futures[fut]
            done += 1
            try:
                slug, entry = fut.result()
            except Exception as exc:
                print(f"[{done}/{len(todo)}] {rec['name']} FAILED {exc}", flush=True)
                continue
            if entry:
                manifest[slug] = entry
                print(f"[{done}/{len(todo)}] {rec['name']} <- {entry['source']} "
                      f"{entry['w']}x{entry['h']}", flush=True)
            else:
                print(f"[{done}/{len(todo)}] {rec['name']} <- NO IMAGE", flush=True)
            if done % 20 == 0:
                MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")

    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), "utf-8")
    print(f"manifest: {len(manifest)} images", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

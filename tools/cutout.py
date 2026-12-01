"""Cut the rocket out of its photo and give it a white die-cut edge.

Quality gated on purpose: a bad cutout looks worse than an honest photograph,
so anything that fails the mask checks is simply left as a photo and the site
falls back to the framed version automatically.

Usage:
    python tools/cutout.py            # all photos that have no sticker yet
    python tools/cutout.py --force    # redo everything
    python tools/cutout.py --limit 8  # smoke test on the first few
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from rembg import new_session, remove

ROOT = Path(__file__).resolve().parents[1]
PHOTO = ROOT / "assets" / "img" / "photo"
STICKER = ROOT / "assets" / "img" / "sticker"


def largest_component_share(mask: np.ndarray) -> float:
    """Share of the mask that belongs to its biggest 4-connected blob."""
    from scipy import ndimage

    labelled, count = ndimage.label(mask > 0)
    if count <= 1:
        return 1.0
    sizes = ndimage.sum(mask > 0, labelled, range(1, count + 1))
    return float(sizes.max() / sizes.sum())


def add_edge(img: Image.Image, px: int = 6) -> Image.Image:
    alpha = img.getchannel("A")
    grown = alpha.filter(ImageFilter.MaxFilter(px * 2 + 1))
    edge = Image.new("RGBA", img.size, (255, 255, 255, 0))
    edge.putalpha(grown)
    edge.paste((255, 255, 255, 255), (0, 0), grown)
    return Image.alpha_composite(edge, img)


def cut(path: Path, session) -> tuple[bool, str]:
    src = Image.open(path).convert("RGBA")
    out = remove(src, session=session, post_process_mask=True)
    arr = np.array(out.getchannel("A"))
    coverage = float((arr > 32).mean())
    if not (0.02 <= coverage <= 0.62):
        return False, f"coverage {coverage:.0%}"

    from scipy import ndimage
    labelled, _ = ndimage.label(arr > 32)
    if largest_component_share(arr) < 0.75:
        return False, "scattered mask"

    # trim to content, pad a little, cap the size
    bbox = out.getbbox()
    if not bbox:
        return False, "empty"
    out = out.crop(bbox)
    pad = int(max(out.size) * 0.04)
    canvas = Image.new("RGBA", (out.width + pad * 2, out.height + pad * 2), (255, 255, 255, 0))
    canvas.paste(out, (pad, pad), out)
    canvas.thumbnail((760, 760), Image.LANCZOS)
    canvas = add_edge(canvas)

    STICKER.mkdir(parents=True, exist_ok=True)
    canvas.save(STICKER / f"{path.stem}.webp", "WEBP", quality=86, method=6)
    return True, f"{canvas.width}x{canvas.height}"


def main() -> int:
    STICKER.mkdir(parents=True, exist_ok=True)
    force = "--force" in sys.argv
    limit = None
    if "--limit" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit") + 1])

    photos = sorted(PHOTO.glob("*.webp"))
    todo = [p for p in photos if force or not (STICKER / f"{p.stem}.webp").exists()]
    if limit:
        todo = todo[:limit]
    print(f"{len(todo)} of {len(photos)} photos to cut", flush=True)

    session = new_session("u2net")
    ok = 0
    for i, path in enumerate(todo, 1):
        try:
            good, note = cut(path, session)
        except Exception as exc:
            good, note = False, f"error {exc}"
        ok += bool(good)
        print(f"[{i}/{len(todo)}] {path.stem}: {'ok' if good else 'skip'} {note}", flush=True)

    print(f"cutouts: {ok}/{len(todo)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

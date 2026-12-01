"""Render the static site into site/.

Everything is baked into files: no fetch(), no framework, no build step beyond
this script. The result opens from disk and deploys as-is to GitHub Pages.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "rockets.json"
IMAGES = ROOT / "data" / "images.json"
TEMPLATES = ROOT / "templates"
OUT = ROOT / "site"

STATUS_ZH = {"active": "现役", "retired": "已退役", "development": "在研", "cancelled": "已取消"}


def fmt_num(v, unit="", digits=0):
    if v is None:
        return "—"
    if digits == 0:
        return f"{int(round(v)):,}{unit}"
    return f"{v:,.{digits}f}{unit}"


def main() -> int:
    data = json.loads(DATA.read_text("utf-8"))
    meta = data["meta"]
    rockets = data["rockets"]
    images = json.loads(IMAGES.read_text("utf-8")) if IMAGES.exists() else {}

    # ---- enrich
    # one tallest reference per family, so the ruler reads as five different rockets
    tallest, seen_families = [], set()
    for cand in sorted(rockets, key=lambda r: -(r["length_m"] or 0)):
        if not cand["length_m"] or cand["family"] in seen_families:
            continue
        seen_families.add(cand["family"])
        tallest.append(cand)
        if len(tallest) == 5:
            break
    for r in rockets:
        r["status_zh"] = STATUS_ZH.get(r["status"], r["status"])
        for v in r.get("variants") or []:
            v["status_zh"] = STATUS_ZH.get(v.get("status"), v.get("status") or "—")
        r["decade"] = (r["maiden"] or "")[:3] + "0" if r["maiden"] else ""
        r["decade_label"] = (r["decade"] + "s") if r["decade"] else "未首飞"

        sticker = ROOT / r["sticker"]
        photo = ROOT / r["image"]
        r["has_sticker"] = False
        if sticker.exists() and not r.get("photo_only"):
            from PIL import Image

            with Image.open(sticker) as im:
                # a landscape cutout shrinks to nothing in a portrait frame;
                # the photo card reads better in that case
                r["has_sticker"] = im.height >= im.width * 1.8
        r["img"] = (r["sticker"] if r["has_sticker"]
                    else (r["image"] if photo.exists() else None))

        img_meta = images.get(r["slug"])
        r["image_meta"] = img_meta if (img_meta and r["img"]) else None

        r["success_rate_pct"] = (
            f"{r['success_rate'] * 100:.1f}%" if r["success_rate"] is not None else "—"
        )
        cells = []
        if r["length_m"]:
            cells.append(("高度", f"{r['length_m']:.1f} m"))
        if r["diameter_m"]:
            cells.append(("直径", f"{r['diameter_m']:.1f} m"))
        if r["mass_t"]:
            cells.append(("起飞质量", fmt_num(r["mass_t"], " t", 0)))
        if r["leo_kg"]:
            cells.append(("LEO 运力", f"{r['leo_kg']/1000:,.1f} t" if r["leo_kg"] >= 1000 else f"{r['leo_kg']:,} kg"))
        if r["gto_kg"]:
            cells.append(("GTO 运力", f"{r['gto_kg']/1000:,.1f} t" if r["gto_kg"] >= 1000 else f"{r['gto_kg']:,} kg"))
        if r["thrust_kn"]:
            cells.append(("起飞推力", f"{r['thrust_kn']:,.0f} kN"))
        if r["cost_usd"]:
            cells.append(("单发成本", f"${r['cost_usd']/1e6:,.0f}M"))
        r["spec_cells"] = cells

        if r["length_m"]:
            rows = []
            peak = max([x["length_m"] or 0 for x in tallest] + [r["length_m"]]) or 1
            seen = {r["slug"]}
            rows.append({"name": r["name_zh"], "pct": r["length_m"] / peak * 100,
                         "label": f"{r['length_m']:.1f} m", "me": True})
            for other in tallest:
                if other["slug"] in seen or not other["length_m"]:
                    continue
                rows.append({"name": other["name_zh"], "pct": other["length_m"] / peak * 100,
                             "label": f"{other['length_m']:.1f} m", "me": False})
            r["ruler"] = rows
        else:
            r["ruler"] = None

    meta["total_launches"] = f"{sum(r['launches'] for r in rockets):,}"
    heights = sorted(r["length_m"] for r in rockets if r["length_m"])
    meta["median_height"] = heights[len(heights) // 2] if heights else "—"
    meta["total_configs"] = 532

    # ---- index helpers
    country_counts = Counter(
        (r["country_zh"]) for r in rockets if r["country_zh"] not in (None, "未知")
    )
    countries = [
        {"code": code, "zh": zh, "n": n}
        for code, zh, n in sorted(
            {(r["country"], r["country_zh"], country_counts.get(r["country_zh"], 0))
             for r in rockets if r["country"]},
            key=lambda x: -x[2],
        )
    ]
    decades = sorted({r["decade"] for r in rockets if r["decade"]}, reverse=True)

    # ---- stats
    def bars(counter, limit=None, unit=""):
        items = counter.most_common(limit) if limit else counter.most_common()
        top = items[0][1] if items else 1
        return [{"label": k, "value": f"{v:,}{unit}", "pct": max(2, v / top * 100)}
                for k, v in items]

    by_country = bars(country_counts, 12, " 个")
    by_decade = bars(Counter(r["decade"] + " 年代" for r in rockets if r["decade"]))
    by_decade.sort(key=lambda x: x["label"])
    top_launches = bars(Counter({r["name_zh"]: r["launches"] for r in rockets}), 15, " 次")
    top_leo = bars(Counter(
        {r["name_zh"]: round(r["leo_kg"] / 1000) for r in rockets if r["leo_kg"]}
    ), 12, " t")

    # ---- render
    env = Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html"]),
        trim_blocks=True, lstrip_blocks=True,
    )
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "rocket").mkdir(parents=True)
    (OUT / "assets").mkdir(parents=True)
    shutil.copy(TEMPLATES / "style.css", OUT / "assets" / "style.css")
    for sub in ("photo", "sticker"):
        src = ROOT / "assets" / "img" / sub
        if src.exists():
            shutil.copytree(src, OUT / "assets" / "img" / sub)

    (OUT / "index.html").write_text(
        env.get_template("index.html").render(
            root="", meta=meta, rockets=rockets, countries=countries,
            decades=decades, filter_json=json.dumps({"n": len(rockets)}, ensure_ascii=False),
        ), "utf-8")

    (OUT / "stats.html").write_text(
        env.get_template("stats.html").render(
            root="", meta=meta, by_country=by_country, by_decade=by_decade,
            top_launches=top_launches, top_leo=top_leo,
        ), "utf-8")

    (OUT / "about.html").write_text(
        env.get_template("about.html").render(root="", meta=meta), "utf-8")

    tpl = env.get_template("rocket.html")
    for r in rockets:
        (OUT / "rocket" / f"{r['slug']}.html").write_text(
            tpl.render(root="../", meta=meta, r=r), "utf-8")

    print(f"site: {len(rockets)} cards, {len(rockets)+3} pages -> {OUT}")
    print(f"images: {sum(1 for r in rockets if r['img'])} / {len(rockets)}"
          f" ({sum(1 for r in rockets if r['has_sticker'])} with cutout)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


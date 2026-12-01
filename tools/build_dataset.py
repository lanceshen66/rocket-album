"""Turn the raw LL2 snapshot into the curated card dataset.

Two-layer model, by design:
  * everything automatic lives in data/rockets.json (regenerated on every run)
  * everything human lives in data/manual/overrides.yaml (never overwritten)

Card granularity: one card per *identifiable* vehicle. Within a family we keep
the N most representative configurations (N depends on how famous the family
is) and hang every remaining configuration on the detail page as a variant.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "launchers.ll2.json"
OVERRIDES = ROOT / "data" / "manual" / "overrides.yaml"
OUT = ROOT / "data" / "rockets.json"

# ---------------------------------------------------------------- vocabulary

COUNTRIES = {
    "USA": ("美国", "US"), "RUS": ("俄罗斯", "RU"), "CHN": ("中国", "CN"),
    "FRA": ("法国", "FR"), "JPN": ("日本", "JP"), "IND": ("印度", "IN"),
    "UKR": ("乌克兰", "UA"), "ITA": ("意大利", "IT"), "IRN": ("伊朗", "IR"),
    "KOR": ("韩国", "KR"), "DEU": ("德国", "DE"), "ISR": ("以色列", "IL"),
    "PRK": ("朝鲜", "KP"), "GBR": ("英国", "GB"), "AUS": ("澳大利亚", "AU"),
    "BRA": ("巴西", "BR"), "ESP": ("西班牙", "ES"), "NZL": ("新西兰", "NZ"),
    "SGP": ("新加坡", "SG"), "TWN": ("中国台湾", "TW"), "ARG": ("阿根廷", "AR"),
    "CAN": ("加拿大", "CA"), "SWE": ("瑞典", "SE"), "NOR": ("挪威", "NO"),
    "NLD": ("荷兰", "NL"), "CHE": ("瑞士", "CH"), "BEL": ("比利时", "BE"),
    "MEX": ("墨西哥", "MX"), "KAZ": ("哈萨克斯坦", "KZ"),
}

FAMILY_ZH = {
    "Delta": "德尔塔", "Atlas": "宇宙神", "Long March": "长征", "Thor": "雷神",
    "Titan": "泰坦", "Soyuz": "联盟", "Ariane": "阿丽亚娜", "Scout": "侦察兵",
    "Proton / UR-500": "质子号", "Minotaur": "米诺陶", "Zenith": "天顶",
    "Falcon": "猎鹰", "Starship": "星舰", "H-II": "H-II", "Mu": "缪",
    "Antares": "安塔瑞斯", "R-7": "R-7", "Vulcan": "火神", "Angara": "安加拉",
    "PSLV": "PSLV", "Pegasus": "飞马座", "Kosmos": "宇宙号", "Zhuque": "朱雀",
    "H3": "H3", "Vostok": "东方号", "Vega": "织女星", "Saturn": "土星",
    "Sputnik": "卫星号", "Start": "起点", "Taepodong": "大浦洞", "GSLV": "GSLV",
    "Diamant": "钻石", "Kuaizhou": "快舟", "KSLV": "KSLV", "Tsiklon": "旋风",
    "Trailblazer": "开拓者", "Firefly Alpha": "萤火虫", "Shavit": "沙维特",
    "Terran": "人族", "Epsilon": "艾普西隆", "Space Launch System": "SLS",
    "Astra Rocket": "阿斯特拉", "Smart Dragon": "捷龙", "Athena": "雅典娜",
    "HANBIT": "HANBIT", "S-Series": "S 系列", "Little Joe": "小乔",
    "Ceres-1": "谷神星一号", "Mir": "和平", "Miura": "米乌拉", "MOMO": "MOMO",
    "Blue Scout": "蓝侦察兵", "New Glenn": "新格伦", "Kaituozhe": "开拓者",
    "Nodong": "芦洞", "Energiya": "能源号", "R-36O": "R-36O", "Redstone": "红石",
    "Rokot": "轰鸣", "Europa": "欧罗巴", "Baguette": "法棍", "ASLV": "ASLV",
    "Soyuz-5": "联盟五号", "Eris": "Eris", "Vikram": "维克拉姆", "Nova": "新星",
    "Space Shuttle": "航天飞机", "H-1": "H-1", "H-IIA": "H-IIA",
}

# Proper Chinese names for the vehicles people actually search for.
NAME_ZH = {
    "Falcon 9 Block 5": "猎鹰9号 Block 5", "Falcon 9 Block 4": "猎鹰9号 Block 4",
    "Falcon 9 v1.2": "猎鹰9号 v1.2", "Falcon 9 v1.1": "猎鹰9号 v1.1",
    "Falcon 9 v1.0": "猎鹰9号 v1.0", "Falcon Heavy": "猎鹰重型",
    "Falcon 1": "猎鹰1号",
    "Starship": "星舰", "Space Shuttle": "航天飞机",
    "Saturn V": "土星五号", "Saturn IB": "土星1B", "Saturn I": "土星一号",
    "Space Launch System (SLS)": "太空发射系统 SLS",
    "Energiya": "能源号", "Energiya/Buran": "能源号／暴风雪",
    "N1": "N1 火箭", "Soyuz U": "联盟U", "Soyuz-FG": "联盟-FG",
    "Soyuz 2.1a": "联盟2.1a", "Soyuz 2.1b": "联盟2.1b", "Soyuz 2.1v": "联盟2.1v",
    "Vostok-K": "东方-K", "Voskhod": "上升号", "Molniya-M": "闪电-M",
    "Proton-M": "质子-M", "Proton-K": "质子-K", "Proton-M Briz-M": "质子-M／微风-M",
    "Angara A5": "安加拉A5", "Angara 1.2": "安加拉1.2",
    "Long March 2F": "长征二号F", "Long March 2F/G": "长征二号F/G",
    "Long March 2C": "长征二号C", "Long March 2D": "长征二号D",
    "Long March 3B/E": "长征三号B/E", "Long March 4B": "长征四号B",
    "Long March 5": "长征五号", "Long March 5B": "长征五号B",
    "Long March 6": "长征六号", "Long March 7": "长征七号",
    "Long March 8": "长征八号", "Long March 11": "长征十一号",
    "Long March 12": "长征十二号",
    "Ariane 1": "阿丽亚娜1", "Ariane 4": "阿丽亚娜4", "Ariane 5 ECA": "阿丽亚娜5 ECA",
    "Ariane 5 G": "阿丽亚娜5 G", "Ariane 6": "阿丽亚娜6", "Ariane 62": "阿丽亚娜62",
    "Ariane 64": "阿丽亚娜64",
    "Electron": "电子号", "Neutron": "中子号", "New Glenn": "新格伦",
    "Vulcan VC2S": "火神 VC2S", "Vulcan": "火神",
    "Atlas V 551": "宇宙神V 551", "Atlas V 401": "宇宙神V 401",
    "Delta IV Heavy": "德尔塔IV 重型", "Delta II": "德尔塔II",
    "H-IIA": "H-IIA", "H-IIB": "H-IIB", "H3-22": "H3-22", "H3-24": "H3-24",
    "Epsilon": "艾普西隆", "M-V": "M-V",
    "PSLV": "PSLV", "PSLV-XL": "PSLV-XL", "GSLV Mk II": "GSLV Mk II",
    "LVM-3 (GSLV Mk III)": "LVM-3", "SSLV": "SSLV", "SLV-3": "SLV-3",
    "Vega": "织女星", "Vega-C": "织女星-C",
    "LauncherOne": "发射者一号", "Pegasus XL": "飞马座XL",
    "Antares 230+": "安塔瑞斯230+", "Minotaur I": "米诺陶一号",
    "Kuaizhou 1A": "快舟一号甲", "Kuaizhou 11": "快舟十一号",
    "Zhuque-2": "朱雀二号", "Zhuque-3": "朱雀三号",
    "Ceres-1": "谷神星一号", "Hyperbola-1": "双曲线一号",
    "Smart Dragon 3": "捷龙三号", "Tianlong-2": "天龙二号",
    "Gravity-1": "引力一号", "Kinetica 1": "力箭一号",
    "Vanguard": "先锋号", "Redstone": "红石", "Juno I": "朱诺一号",
    "Juno II": "朱诺二号", "Mercury-Redstone": "水星-红石",
    "Titan II": "泰坦II", "Titan IIIE": "泰坦IIIE", "Titan IVB": "泰坦IVB",
    "Black Arrow": "黑箭", "Diamant A": "钻石A", "Europa II": "欧罗巴二号",
    "Scout": "侦察兵", "Athena II": "雅典娜II",
    "Sputnik 8K74PS": "卫星号 8K74PS", "Voskhod": "上升号",
    "Naro-1": "罗老号", "Nuri": "世界号", "HANBIT-Nano": "HANBIT-Nano",
    "Shavit-2": "沙维特-2", "Qased": "信使", "Qaem 100": "卡伊姆100",
    "Simorgh": "凤凰", "Safir": "使者", "Unha-3": "银河三号",
    "Terran 1": "人族一号", "Terran R": "人族R", "Firefly Alpha": "萤火虫阿尔法",
    "Astra Rocket 3": "阿斯特拉火箭3", "Miura 5": "米乌拉5", "Miura 1": "米乌拉1",
    "Ariane 5 ES": "阿丽亚娜5 ES", "Ariane 5 GS": "阿丽亚娜5 GS",
    "SLS Block 1": "SLS Block 1", "Long March 10": "长征十号",
    "Long March 9": "长征九号", "Soyuz-5": "联盟五号",
}

# These always get a card, whatever the ranking says.
FAMOUS = {
    "Vanguard", "Redstone", "Juno I", "Juno II", "Sputnik 8K74PS", "Vostok-K",
    "Voskhod", "Soyuz U", "Soyuz-FG", "Soyuz 2.1a", "Soyuz 2.1b", "Proton-K",
    "Proton-M", "N1", "Energiya", "Energiya/Buran", "Zenit-2", "Tsiklon-3",
    "Molniya-M", "Kosmos-3M", "Saturn I", "Saturn IB", "Saturn V",
    "Space Shuttle", "Titan II", "Titan IIIE", "Titan IVB", "Atlas V 551",
    "Delta II", "Delta IV Heavy", "Ariane 1", "Ariane 5 ECA", "Ariane 6",
    "H-IIA", "H-IIB", "H3-22", "M-V", "Epsilon", "PSLV", "GSLV Mk II",
    "LVM-3 (GSLV Mk III)", "Vega", "Vega-C", "Falcon 1", "Falcon 9 Block 5",
    "Falcon Heavy", "Starship", "Electron", "New Glenn", "Vulcan VC2S",
    "Long March 2F", "Long March 2F/G", "Long March 3B/E", "Long March 5",
    "Long March 5B", "Long March 7", "Long March 8", "Long March 11",
    "Space Launch System (SLS)", "Antares 230+", "Pegasus XL", "LauncherOne",
    "Kuaizhou 1A", "Zhuque-2", "Ceres-1", "Gravity-1", "Kinetica 1",
    "Black Arrow", "Diamant A", "Naro-1", "Nuri", "Shavit-2", "Simorgh",
}

FAMILY_CAP = {
    "Delta": 8, "Atlas": 8, "Long March": 9, "Thor": 5, "Titan": 5,
    "Soyuz": 6, "Ariane": 6, "Scout": 2, "Proton / UR-500": 5,
    "Minotaur": 3, "Kosmos": 3, "Zenith": 2, "Starship": 2, "H-II": 3,
    "Mu": 2, "Antares": 3, "R-7": 3, "Vulcan": 3, "Angara": 3,
    "PSLV": 3, "Pegasus": 2, "Zhuque": 3, "H3": 3, "Vostok": 3,
    "Vega": 3, "Saturn": 3, "Sputnik": 2, "Start": 1, "Taepodong": 2,
    "GSLV": 3, "Diamant": 2, "Kuaizhou": 3, "KSLV": 2, "Tsiklon": 2,
    "Kosmos": 3, "Falcon": 5, "Space Shuttle": 1, "Energiya": 2,
}


# ---------------------------------------------------------------- utilities

def slugify(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = s.lower().replace("+", " plus ")
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s or "rocket"


def num(value):
    if value in (None, "", "None"):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return int(f) if f == int(f) else round(f, 2)


def zh_name(rec) -> str:
    name, family = rec["name"], rec.get("family") or ""
    if name in NAME_ZH:
        return NAME_ZH[name]
    if family in ("Long March",) and name.startswith("Long March "):
        return "长征" + name[len("Long March "):]
    base = FAMILY_ZH.get(family)
    if base and name != family:
        rest = name[len(family):].strip() if name.startswith(family) else name
        return (base + rest).strip() if rest else base
    return base or name


def _mfr_list(rec) -> list:
    mfr = rec.get("manufacturer")
    if isinstance(mfr, dict):
        return [mfr]
    if isinstance(mfr, list):
        return mfr
    return []


def _mfr_label(rec) -> str:
    for mfr in _mfr_list(rec):
        if isinstance(mfr, dict):
            return mfr.get("abbrev") or mfr.get("name") or ""
        if isinstance(mfr, str) and mfr:
            return mfr
    return ""


def country_of(rec):
    for mfr in _mfr_list(rec):
        if not isinstance(mfr, dict):
            continue
        codes = mfr.get("country_code") or []
        if isinstance(codes, str):
            codes = [codes]
        if codes:
            code = codes[0]
            zh, iso = COUNTRIES.get(code, (code, code))
            return code, zh, iso
    return None, "未知", "--"


def status_of(rec):
    launches = rec.get("total_launch_count") or 0
    if rec.get("active"):
        return "active" if launches else "development"
    return "retired" if launches else "cancelled"


def score(rec):
    launches = rec.get("total_launch_count") or 0
    s = min(launches, 400) / 40.0
    if rec.get("image_url"):
        s += 3
    if rec.get("active"):
        s += 2
    if rec.get("leo_capacity"):
        s += 0.5
    return s


def main() -> int:
    raw = json.loads(RAW.read_text("utf-8"))
    ov = yaml.safe_load(OVERRIDES.read_text("utf-8")) if OVERRIDES.exists() else {}
    ov = ov or {}
    exclusions = set(ov.get("exclude") or [])
    name_zh_extra = ov.get("zh") or {}
    image_override = ov.get("image") or {}
    family_extra = ov.get("family") or {}

    records = []
    for r in raw:
        if r["name"] in exclusions:
            continue
        code, czh, ciso = country_of(r)
        family = r.get("family") or (family_extra.get(r["name"]) or r["name"])
        records.append({
            "name": r["name"],
            "slug": slugify(r["name"]),
            "family": family or "其他",
            "family_zh": FAMILY_ZH.get(family, family or "其他"),
            "status": status_of(r),
            "active": bool(r.get("active")),
            "reusable": bool(r.get("reusable")),
            "country": code,
            "country_zh": czh,
            "country_iso": ciso,
            "manufacturer": _mfr_label(r),
            "maiden": (r.get("maiden_flight") or "")[:10] or None,
            "length_m": num(r.get("length")),
            "diameter_m": num(r.get("diameter")),
            "mass_t": num(r.get("launch_mass")),
            "leo_kg": num(r.get("leo_capacity")),
            "gto_kg": num(r.get("gto_capacity")),
            "thrust_kn": num(r.get("to_thrust")),
            "cost_usd": num(r.get("launch_cost")),
            "stages": r.get("max_stage"),
            "launches": r.get("total_launch_count") or 0,
            "success": r.get("successful_launches") or 0,
            "failure": r.get("failed_launches") or 0,
            "pending": r.get("pending_launches") or 0,
            "landings": r.get("successful_landings") or 0,
            "image_url": r.get("image_url"),
            "wiki": r.get("wiki_url"),
            "info": r.get("info_url"),
            "description": (r.get("description") or "").strip(),
        })

    # ---- prefilter: a vehicle earns its place with a picture, a flight record,
    #      or a name people know. The rest (paper rockets, one-off test beds)
    #      stays in data/raw but does not become a card.
    kept, dropped = [], []
    launched_families = {
        (r.get("family") or "") for r in records if (r.get("total_launch_count") or 0) > 0
    }
    for rec in records:
        # LL2 keeps an umbrella record per family ("Starship", "Ariane 6") next to
        # the real configurations; drop the umbrella so the card is not a duplicate.
        umbrella = rec["launches"] == 0 and rec["name"] == rec["family"]
        if umbrella and rec["family"] in launched_families:
            dropped.append(rec["name"])
            continue
        if rec["image_url"] or rec["launches"] >= 3 or rec["name"] in FAMOUS:
            kept.append(rec)
        else:
            dropped.append(rec["name"])
    records = kept

    # ---- LL2 carries several rows under the same display name (25 x "Delta II"
    #      for different sub-configurations). Keep the one with the deepest
    #      flight record, otherwise the album shows the same card over and over.
    def name_key(name: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", name.lower())

    deduped: dict[str, dict] = {}
    for rec in records:
        key = name_key(rec["name"])
        cur = deduped.get(key)
        if cur is None or (rec["launches"], bool(rec["image_url"])) > (
                cur["launches"], bool(cur["image_url"])):
            deduped[key] = rec
    records = list(deduped.values())

    # ---- pick the cards
    by_family: dict[str, list] = {}
    for rec in records:
        by_family.setdefault(rec["family"], []).append(rec)

    cards = []
    for family, members in by_family.items():
        members.sort(key=score, reverse=True)
        cap = FAMILY_CAP.get(family, 2)
        keep = [m for m in members[:cap]]
        for m in members:
            if m["name"] in FAMOUS and m not in keep:
                keep.append(m)
        if not keep:
            keep = members[:1]
        keep.sort(key=lambda m: (m["maiden"] or "9999"))
        for i, m in enumerate(keep):
            m["primary"] = True
            m["family_index"] = i
            rest = [x for x in members if x is not m]
            m["variants"] = [
                {"name": x["name"], "launches": x["launches"], "status": x["status"]}
                for x in sorted(rest, key=lambda x: -x["launches"])
            ]
            cards.append(m)

    # ---- zh names, overrides, derived fields
    used_slugs: dict[str, int] = {}
    for c in cards:
        base = c["slug"]
        if base in used_slugs:
            used_slugs[base] += 1
            c["slug"] = f"{base}-{used_slugs[base]}"
        else:
            used_slugs[base] = 1
        c["name_zh"] = name_zh_extra.get(c["name"]) or zh_name(c)
        override = image_override.get(c["name"])
        if isinstance(override, str):
            c["image_url"] = override
        elif isinstance(override, dict) and override.get("url"):
            c["image_url"] = override["url"]
            c["image_override"] = {
                "page": override.get("page"),
                "license": override.get("license"),
                "credit": override.get("credit"),
            }
        c["photo_only"] = c["name"] in set(ov.get("photo_only") or [])
        decided = c["success"] + c["failure"]
        c["success_rate"] = round(c["success"] / decided, 4) if decided else None
        c["id"] = c["slug"]
        c["image"] = f"assets/img/photo/{c['slug']}.webp"
        c["sticker"] = f"assets/img/sticker/{c['slug']}.webp"
        c.pop("primary", None)

    cards.sort(key=lambda c: (-(c["launches"] or 0), c["name"]))

    meta = {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "source": "Launch Library 2 v2.2.0 (The Space Devs)",
        "configs": len(records),
        "cards": len(cards),
        "active": sum(1 for c in cards if c["status"] == "active"),
        "retired": sum(1 for c in cards if c["status"] == "retired"),
        "development": sum(1 for c in cards if c["status"] == "development"),
        "cancelled": sum(1 for c in cards if c["status"] == "cancelled"),
        "families": len({c["family"] for c in cards}),
        "countries": len({c["country"] for c in cards if c["country"]}),
        "with_image": sum(1 for c in cards if c["image_url"]),
        "earliest": min((c["maiden"] for c in cards if c["maiden"]), default=None),
        "latest": max((c["maiden"] for c in cards if c["maiden"]), default=None),
    }
    OUT.write_text(json.dumps({"meta": meta, "rockets": cards},
                              ensure_ascii=False, indent=1), "utf-8")

    # flat export for spreadsheets
    import csv

    cols = ["slug", "name", "name_zh", "family", "family_zh", "status", "country_zh",
            "manufacturer", "maiden", "length_m", "diameter_m", "mass_t", "leo_kg",
            "gto_kg", "thrust_kn", "stages", "cost_usd", "launches", "success",
            "failure", "success_rate", "reusable", "variants"]
    with (ROOT / "data" / "rockets.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(cols)
        for c in cards:
            row = []
            for col in cols:
                val = c.get(col)
                if col == "variants":
                    val = len(c["variants"])
                row.append("" if val is None else val)
            writer.writerow(row)

    print(json.dumps(meta, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

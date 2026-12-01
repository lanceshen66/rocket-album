"""Pull the full launch-vehicle catalogue from Launch Library 2 (The Space Devs).

Free tier allows ~15 unauthenticated requests per hour; one full refresh costs
6 requests (100 records per page), so a daily schedule stays well inside it.

Usage:
    python tools/fetch_ll2.py            # refresh data/raw/launchers.ll2.json
    python tools/fetch_ll2.py --offline  # keep whatever snapshot is already there

Environment:
    LL2_TOKEN   optional, raises the rate limit (Patreon supporters)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import requests

API = "https://ll.thespacedevs.com/2.2.0/config/launcher/"
ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw" / "launchers.ll2.json"
PAGE = 100


def fetch_all() -> list[dict]:
    headers = {"User-Agent": "rocket-album/1.0 (+https://github.com/)"}
    token = os.environ.get("LL2_TOKEN")
    if token:
        headers["Authorization"] = f"Token {token}"

    records: list[dict] = []
    offset = 0
    total = None
    while True:
        resp = requests.get(
            API,
            params={"limit": PAGE, "offset": offset, "mode": "detailed"},
            headers=headers,
            timeout=60,
        )
        if resp.status_code == 429:
            wait = int(resp.headers.get("Retry-After", "60"))
            print(f"rate limited, sleeping {wait}s", file=sys.stderr)
            time.sleep(wait)
            continue
        resp.raise_for_status()
        payload = resp.json()
        total = payload["count"]
        batch = payload["results"]
        if not batch:
            break
        records.extend(batch)
        offset += PAGE
        print(f"  {len(records)}/{total}")
        if len(records) >= total:
            break
        time.sleep(1)

    return records


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="keep existing snapshot")
    args = parser.parse_args()

    if args.offline and RAW.exists():
        data = json.loads(RAW.read_text("utf-8"))
        print(f"offline: kept {len(data)} records from {RAW}")
        return 0

    try:
        records = fetch_all()
    except Exception as exc:  # network trouble must not break the site build
        if RAW.exists():
            print(f"fetch failed ({exc}); keeping existing snapshot", file=sys.stderr)
            return 0
        raise

    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(records, ensure_ascii=False, indent=1), "utf-8")
    print(f"wrote {len(records)} records -> {RAW}")
    print(datetime.now(timezone.utc).isoformat())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

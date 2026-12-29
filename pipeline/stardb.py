"""
stardb.py
=========
Reader for the StarDB export (data/stardb-export-*.json), the single input of this project.
Standard library only, so the runner can detect games without importing pandas.

Layout: {"user": {"gi": {"uids": [{"uid": .., "wishes": {banner: [pull, ..]}}]},
                  "hsr": {"uids": [{"uid": .., "warps":  {banner: [pull, ..]}}]}}}
pull:   {"id", "item_id", "type", "timestamp" (UTC), "official"}
"""

import json
import re
from pathlib import Path

if __package__:
    from .config import DATA_DIR
else:
    from config import DATA_DIR

GLOB = "stardb-export*.json"
PULLS_KEY = {"gi": "wishes", "hsr": "warps"}


def export_date(path: Path) -> str:
    """'stardb-export-29-12-2026.json' -> '2026-12-29' ('' if the name has no date)."""
    m = re.search(r"(\d{2})-(\d{2})-(\d{4})", path.name)
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else ""


def find_exports(data_dir: Path = None) -> list:
    """All exports, oldest first (date in the file name, then file mtime)."""
    return sorted((data_dir or DATA_DIR).glob(GLOB), key=lambda p: (export_date(p), p.stat().st_mtime))


def load_accounts(game: str, paths: list) -> list:
    """
    [{"uid": int, "banners": {name: [pull, ..]}, "source": file name}] in export order.
    If a UID is in several files, the newest file wins (every export is a full snapshot).
    """
    accounts = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            user = json.load(f).get("user") or {}
        for entry in (user.get(game) or {}).get("uids") or []:
            banners = entry.get(PULLS_KEY[game]) or {}
            if any(banners.values()):
                accounts[entry["uid"]] = {"uid": entry["uid"], "banners": banners, "source": path.name}
    return list(accounts.values())


def games_in_data(data_dir: Path = None) -> list:
    paths = find_exports(data_dir)
    return [g for g in PULLS_KEY if load_accounts(g, paths)]

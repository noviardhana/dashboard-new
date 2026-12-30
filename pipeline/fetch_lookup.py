"""
fetch_lookup.py
===============
Builds the id -> {name, rarity} lookup files that preprocess.py needs

Genshin Impact (--game gi)
    Items (numeric game id, as used by StarDB): EnkaNetwork/API-docs (store/gi, store/gi/locs.json, store/loc.json).
    Banners (rate-up items, for win_50_50)   : MadeBaruna/paimon-moe src/data/banners.js
    Output: data/char_full.json, data/weapon_full.json, data/gi_banners.json

Honkai: Star Rail (--game hsr)
    Source: Mar-7th/StarRailRes (index_new/en) on GitHub.
    Output: data/hsr_char_full.json, data/hsr_lc_full.json

Run again whenever a new patch adds items that show up as "unmapped" in the output of
preprocess.py. Requires internet access to raw.githubusercontent.com.

Usage:
    python -m pipeline fetch                      # both games found in data/
    python pipeline/fetch_lookup.py --game gi
    python pipeline/fetch_lookup.py --game hsr --force
"""

import argparse
import json
import re
import sys

if __package__:
    from . import achievements
    from .config import DATA_DIR
    from .utils import fetch_text, finish, get_logger, publish_lookup
else:
    import achievements
    from config import DATA_DIR
    from utils import fetch_text, finish, get_logger, publish_lookup

log = get_logger("fetch_lookup")

# ---------------------------------------------------------------------------
# Genshin Impact
# ---------------------------------------------------------------------------
ENKA_BASE = "https://raw.githubusercontent.com/EnkaNetwork/API-docs/master/store"
GI_BANNERS_URL = "https://raw.githubusercontent.com/MadeBaruna/paimon-moe/main/src/data/banners.js"
GI_SOURCES = {  # output file -> (url, minimum number of items)
    "char_full.json": (f"{ENKA_BASE}/gi/avatars.json", 50),
    "weapon_full.json": (f"{ENKA_BASE}/gi/weapons.json", 100),
}
QUALITY_RARITY = {"QUALITY_ORANGE": 5, "QUALITY_ORANGE_SP": 5, "QUALITY_PURPLE": 4}


def parse_enka(raw: dict, names: dict) -> dict:
    """Enka avatars / weapons -> {id: {name, rarity}}. Entries without a name (test data) are left out."""
    out = {}
    for key, v in raw.items():
        name = names.get(str(v.get("NameTextMapHash")))
        rarity = v.get("Rarity") or QUALITY_RARITY.get(v.get("QualityType"))
        if name and rarity and "-" not in key:   # "10000005-504" = Traveler element variants
            out[key] = {"name": name, "rarity": rarity}
    return out


_gi_names = None


def _gi_items(url: str) -> dict:
    global _gi_names
    if _gi_names is None:
        # newer names are in gi/locs.json, older ones only in loc.json
        _gi_names = {**fetch_json(f"{ENKA_BASE}/loc.json")["en"], **fetch_json(f"{ENKA_BASE}/gi/locs.json")["en"]}
    return parse_enka(fetch_json(url), _gi_names)


def parse_banners(js_text: str) -> list:
    """banners.js -> [{kind, start, end, featured}] of the character and weapon event banners."""
    out = []
    for kind, body in re.findall(r"^  (characters|weapons): \[(.*?)^  \],", js_text, re.M | re.S):
        for block in re.findall(r"^    \{(.*?)^    \},?", body, re.M | re.S):
            start = re.search(r"start: '([^']+)'", block)
            end = re.search(r"end: '([^']+)'", block)
            items = []
            for field in ("featured", "featuredRare"):
                m = re.search(field + r": \[(.*?)\]", block, re.S)
                if m:
                    items += [a or b for a, b in re.findall(r"'([^']*)'|\"([^\"]*)\"", m.group(1))]
            if start and end and items:
                out.append({"kind": kind, "start": start.group(1), "end": end.group(1), "featured": items})
    return out


def parse_hsr_banners(raw: dict) -> list:
    """index.json -> [{type, start, end, rateup, rateup4}] of the dated event banners (times are Unix seconds)."""
    return [{"type": b["gacha_type"], "start": b["start_time"], "end": b["end_time"], "rateup": b["rateup"],
             "rateup4": b.get("rateup4") or []}
            for b in raw.get("banners", []) if b.get("start_time") and b.get("end_time") and b.get("rateup")]


def fetch_gi_banners(path) -> str:
    """Same safety rule as the lookups: never replace a good file with a clearly smaller one."""
    return _save_banners(path, GI_BANNERS_URL, parse_banners, 100)


def _save_banners(path, url: str, parse, minimum: int) -> str:
    print(f"Fetching {url} ...")
    try:
        banners = parse(fetch_text(url))
    except (ConnectionError, ValueError, KeyError) as exc:
        log.error(f"{exc}")
        return "kept" if path.exists() else "failed"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    if len(banners) < max(minimum, 0.95 * len(previous)):
        log.warning(f"only {len(banners)} banner(s) parsed; {path.name} not written")
        return "kept" if previous else "failed"
    path.write_text(json.dumps(banners, indent=1), encoding="utf-8")
    print(f"  -> {len(banners)} banner(s) saved to {path}")
    return "updated"


# ---------------------------------------------------------------------------
# Honkai: Star Rail
# ---------------------------------------------------------------------------
HSR_BASE_URL = "https://raw.githubusercontent.com/Mar-7th/StarRailRes/master/index_new/en"
# Banners with their rate-up 5* and 4* (third-party list, GPL-3.0)
HSR_BANNERS_URL = "https://raw.githubusercontent.com/sorrainee/hsr-warp-banner-history/main/index.json"
HSR_SOURCES = {  # output file -> (url, minimum number of items)
    "hsr_char_full.json": (f"{HSR_BASE_URL}/characters.json", 30),
    "hsr_lc_full.json": (f"{HSR_BASE_URL}/light_cones.json", 50),
}


def fetch_json(url: str) -> dict:
    return json.loads(fetch_text(url))


def _hsr_items(url: str) -> dict:
    raw = fetch_json(url)
    return {str(k): {"name": v.get("name"), "rarity": v.get("rarity")} for k, v in raw.items()}


# ---------------------------------------------------------------------------
GAME_SOURCES = {"gi": (GI_SOURCES, _gi_items), "hsr": (HSR_SOURCES, _hsr_items)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Fetch the Genshin / Star Rail id -> name/rarity lookup.")
    parser.add_argument("--game", required=True, choices=sorted(GAME_SOURCES), help="gi or hsr")
    parser.add_argument("--force", action="store_true", help="Write the result even if it fails the sanity checks.")
    args = parser.parse_args(argv)

    sources, loader = GAME_SOURCES[args.game]
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    results = {}
    for filename, (url, min_items) in sources.items():
        print(f"Fetching {url} ...")
        out_path = DATA_DIR / filename
        try:
            lookup = loader(url)
        except (ConnectionError, ValueError) as exc:
            log.error(f"{exc}")
            results[filename] = "kept" if out_path.exists() else "failed"
            continue
        print(f"  -> {len(lookup)} item(s) found")
        results[filename] = publish_lookup(out_path, lookup, min_items, force=args.force)
    if args.game == "gi":
        results["gi_banners.json"] = fetch_gi_banners(DATA_DIR / "gi_banners.json")
    else:
        results["hsr_banners.json"] = _save_banners(DATA_DIR / "hsr_banners.json", HSR_BANNERS_URL,
                                                    lambda text: parse_hsr_banners(json.loads(text)), 100)

    results[f"achievements_lookup_{args.game}.json"] = achievements.fetch(args.game)

    code = finish(results)
    if code == 0:
        print(f"\nDone. Next, run: python -m pipeline preprocess --games {args.game}")
    return code


if __name__ == "__main__":
    sys.exit(main())

"""
preprocess.py
=============
StarDB export -> one tidy CSV per game (one row = one pull).

Input : data/stardb-export-*.json + the lookup files of fetch_lookup.py
Output: data/data_clean_gi.csv, data/data_clean_hsr.csv

The export holds only item ids, types and UTC timestamps, so these columns are COMPUTED:
    pity / pity4 / pity5  counted per banner from the first pull in the export
    win_50_50             Genshin : rate-up items of the banners running at that time (Paimon.moe banner list)
                          Star Rail: 4* by the rate-up list of hsr_banners.json (not for Collab);
                          5*: a 5* from the standard pool (config.HSR_STANDARD_5) or
                          a Celestial Invitation character off its own banner (config.HSR_INVITATION) is a loss
                          Chronicled Wish: no result (the chosen Chronicled Path is not in the export)
                          "Guaranteed" = a rate-up item right after a loss of the same rarity and banner
Time: `datetime` is converted from UTC to --tz (default Asia/Jakarta).

Usage:
    python -m pipeline preprocess [--games gi,hsr]
    python pipeline/preprocess.py --game gi --list-uid
    python pipeline/preprocess.py --game gi --uid 800000000 --mask-uid
"""

import argparse
import json
import re
import sys

import pandas as pd

if __package__:
    from . import achievements, stardb
    from .config import DATA_DIR, DEFAULT_TZ, GI_CLEAN, HSR_CLEAN, HSR_INVITATION, HSR_STANDARD_5, HSR_SWITCH_FIXES
    from .utils import env_flag, get_logger, mask_uid
else:
    import achievements
    import stardb
    from config import DATA_DIR, DEFAULT_TZ, GI_CLEAN, HSR_CLEAN, HSR_INVITATION, HSR_STANDARD_5, HSR_SWITCH_FIXES
    from utils import env_flag, get_logger, mask_uid

log = get_logger("preprocess")

# StarDB banner key -> banner name (config.py), per game
BANNERS = {
    "gi": {"character": "Character Event", "weapon": "Weapon Event", "chronicled": "Chronicled Wish", "standard": "Standard",
           "beginner": "Beginners"},
    "hsr": {"character": "Character Event", "light_cone": "Light Cone Event", "collab": "Collab Character Event",
            "collab_lc": "Collab Light Cone Event", "standard": "Standard", "departure": "Beginners"},
}
LOOKUPS = {
    "gi": {"character": "char_full.json", "weapon": "weapon_full.json"},
    "hsr": {"character": "hsr_char_full.json", "light_cone": "hsr_lc_full.json"},
}
OUT = {"gi": GI_CLEAN, "hsr": HSR_CLEAN}
GI_BANNER_FILE = DATA_DIR / "gi_banners.json"
HSR_BANNER_FILE = DATA_DIR / "hsr_banners.json"
HSR_EVENT_TYPE = {"Character Event": "11", "Light Cone Event": "12"}   # no 4* rate-up list for Collab
GI_EVENT_KIND = {"Character Event": "characters", "Weapon Event": "weapons"}
# UTC offset of the Genshin server by the first digit of the UID (Asia/TW = 8 is the default)
GI_SERVER_OFFSET = {"6": -5, "7": 1}

COLUMNS = ["game", "account", "uid", "banner_type", "banner_code", "pull_number", "datetime", "item_id",
           "item_name", "item_category", "rarity", "pity", "pity4", "pity5", "win_50_50", "official", "pull_id",
           "date", "year_month", "is_5star", "is_4star", "is_3star"]


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def slug(name: str) -> str:
    """'Angelos' Heptades' -> 'angelos_heptades' (the item keys of the Paimon.moe banner list)."""
    return re.sub(r"\s+", "_", re.sub(r"[^\w\s-]", "", name.lower()).strip())


def gi_featured(banners: list, kind: str, when_utc: pd.Timestamp, uid) -> set:
    """Rate-up slugs of every banner of `kind` running at `when_utc`; empty set = unknown."""
    server = when_utc.tz_localize(None) + pd.Timedelta(hours=GI_SERVER_OFFSET.get(str(uid)[0], 8))
    stamp = server.strftime("%Y-%m-%d %H:%M:%S")
    return {s for b in banners if b["kind"] == kind and b["start"] <= stamp <= b["end"] for s in b["featured"]}


def fix_switch_times(banners: list, fixes: dict = HSR_SWITCH_FIXES) -> list:
    """Copy of the Star Rail banners with the known wrong switch times replaced."""
    out = []
    for b in banners:
        b = dict(b)
        for day, moment in fixes.items():
            stamp = pd.Timestamp(moment).timestamp()
            if pd.Timestamp(b["start"], unit="s").strftime("%Y-%m-%d") == day:
                b["start"] = stamp
            if pd.Timestamp(b["end"], unit="s").strftime("%Y-%m-%d") == day:
                b["end"] = stamp - 1
        out.append(b)
    return out


def hsr_running(banners: list, gacha_type: str, when_utc: pd.Timestamp) -> list:
    """Star Rail banners of `gacha_type` running at `when_utc`."""
    stamp = when_utc.timestamp()
    return [b for b in banners if b["type"] == gacha_type and b["start"] <= stamp <= b["end"]]


def hsr_invitation_loss(item_id: int, when_utc: pd.Timestamp, uid, hsr_banners: list) -> bool:
    """True if this is a Celestial Invitation character obtained outside its own rate-up banner."""
    if int(item_id) not in HSR_INVITATION:
        return False
    joined = HSR_INVITATION[int(item_id)]
    offset = GI_SERVER_OFFSET.get(str(uid)[0], 8)   # HSR servers use the same offsets and UID digits
    day = (when_utc.tz_localize(None) + pd.Timedelta(hours=offset)).strftime("%Y-%m-%d")
    own = any(b["rateup"] == int(item_id) for b in hsr_running(hsr_banners, "11", when_utc))
    return day >= joined and not own


def rate_up(game: str, banner: str, item_id: int, name: str, rarity: int, when, uid, gi_banners: list, hsr_banners=()):
    """True = rate-up item, False = off-banner, None = not applicable / unknown."""
    if game == "gi":
        kind = GI_EVENT_KIND.get(banner)
        if not kind or rarity not in (4, 5):
            return None
        featured = gi_featured(gi_banners, kind, when, uid)
        # the banner list names 4* separately; a time window without them can not judge a 4*
        return slug(name) in featured if featured else None
    if rarity == 4:
        kind = HSR_EVENT_TYPE.get(banner)
        featured = {i for b in hsr_running(hsr_banners, kind, when) for i in b["rateup4"]} if kind else set()
        return int(item_id) in featured if featured else None
    if rarity != 5 or banner not in ("Character Event", "Light Cone Event",
                                     "Collab Character Event", "Collab Light Cone Event"):
        return None
    if banner == "Character Event" and hsr_invitation_loss(item_id, when, uid, hsr_banners):
        return False
    return int(item_id) not in HSR_STANDARD_5


def build_rows(game: str, account: dict, label: str, lookups: dict, tz: str, gi_banners: list, hsr_banners=()) -> list:
    rows = []
    for key, pulls in account["banners"].items():
        banner = BANNERS[game].get(key)
        if banner is None:
            if pulls:
                log.warning(f"banner '{key}' has {len(pulls)} pull(s) but is not known; it was ignored.")
            continue
        since = {4: 0, 5: 0}           # pulls since the last 4* / 5*
        lost = {4: False, 5: False}    # last decided 4* / 5* was off-banner
        seen = set()
        for p in sorted(pulls, key=lambda x: x["timestamp"]):   # stable: keeps the order inside a 10-pull
            if p["id"] in seen:
                continue
            seen.add(p["id"])
            entry = lookups.get(p["type"], {}).get(str(p["item_id"])) or {}
            rarity, name = entry.get("rarity"), entry.get("name")
            when = pd.Timestamp(p["timestamp"])
            for n in since:
                since[n] += 1
            pity4, pity5 = since[4], since[5]
            result = None
            if rarity in since:
                since[rarity] = 0
                up = rate_up(game, banner, p["item_id"], name, rarity, when, account["uid"], gi_banners, hsr_banners)
                if up is not None:
                    result = ("Guaranteed" if lost[rarity] else "Win") if up else "Lose"
                    lost[rarity] = not up
                else:
                    lost[rarity] = False
            rows.append({
                "game": game, "account": label, "uid": account["uid"], "banner_type": banner, "banner_code": None,
                "pull_number": len(seen), "datetime": when.tz_convert(tz).tz_localize(None),
                "item_id": p["item_id"], "item_name": name or p["item_id"], "item_category": p["type"],
                "rarity": rarity, "pity": {5: pity5, 4: pity4}.get(rarity), "pity4": pity4, "pity5": pity5,
                "win_50_50": result, "official": p.get("official"), "pull_id": p["id"],
            })
    return rows


def add_derived_columns(df: pd.DataFrame) -> pd.DataFrame:
    """date / year_month / is_Nstar. The star flags are computed before rarity becomes nullable Int64."""
    df["date"] = df["datetime"].dt.date
    df["year_month"] = df["datetime"].dt.to_period("M").astype(str)
    for n in (5, 4, 3):
        df[f"is_{n}star"] = df["rarity"] == n
    df["rarity"] = pd.to_numeric(df["rarity"], errors="coerce").astype("Int64")
    df["pity"] = pd.to_numeric(df["pity"], errors="coerce").astype("Int64")
    return df


def mask_uids(df: pd.DataFrame) -> pd.DataFrame:
    """Mask the uid column. Uses more digits if two different UIDs would end up with the same mask."""
    real = df["uid"].dropna().astype(str).unique()
    keep = 2
    while keep < 4 and len({mask_uid(u, keep) for u in real}) < len(real):
        keep += 1
    df = df.copy()
    df["uid"] = df["uid"].map(lambda u: mask_uid(u, keep) if pd.notna(u) else u)
    return df


def run(args) -> int:
    game = args.game
    paths = stardb.find_exports()
    if not paths:
        raise FileNotFoundError(f"No '{stardb.GLOB}' file found in {DATA_DIR}.")
    accounts = stardb.load_accounts(game, paths)
    if not accounts:
        raise ValueError(f"No pulls found for '{game}' in {', '.join(p.name for p in paths)}.")
    labels = ["main"] + [f"account{i}" for i in range(2, len(accounts) + 1)]

    print("Detected accounts:")
    for label, acc in zip(labels, accounts):
        n = sum(len(v) for v in acc["banners"].values())
        print(f"  - {label}: uid={mask_uid(acc['uid']) if args.mask_uid else acc['uid']}, pulls={n} ({acc['source']})")
    if args.list_accounts:
        return 0

    selected = list(zip(labels, accounts))
    out_path = OUT[game]
    if args.account:
        selected = [(lb, a) for lb, a in selected if str(a["uid"]) == str(args.account)]
        if not selected:
            raise ValueError(f"UID '{args.account}' not found.")
        uid = mask_uid(args.account) if args.mask_uid else args.account
        out_path = out_path.with_name(f"data_clean_{game}_{uid}.csv")

    needed = [DATA_DIR / f for f in LOOKUPS[game].values()] + ([GI_BANNER_FILE] if game == "gi" else [])
    if not all(p.exists() for p in needed):
        raise FileNotFoundError(f"Lookup files not found. Run first: python -m pipeline fetch --games {game}")
    lookups = {t: load_json(DATA_DIR / f) for t, f in LOOKUPS[game].items()}
    gi_banners = load_json(GI_BANNER_FILE) if game == "gi" else []
    hsr_banners = fix_switch_times(load_json(HSR_BANNER_FILE)) if game == "hsr" else []

    df = pd.DataFrame([r for lb, a in selected for r in build_rows(game, a, lb, lookups, args.tz, gi_banners, hsr_banners)])
    df = df.sort_values(["account", "banner_type", "datetime", "pull_number"]).reset_index(drop=True)
    unmapped = df["rarity"].isna()
    if unmapped.any():
        log.warning(f"{int(unmapped.sum())} row(s) have no lookup entry (item_id: "
                    f"{sorted(df.loc[unmapped, 'item_id'].unique())}); their pity is unreliable. "
                    f"Re-run: python -m pipeline fetch --games {game}")
    df = add_derived_columns(df)[COLUMNS]
    if args.mask_uid:
        df = mask_uids(df)

    df.to_csv(out_path, index=False, encoding="utf-8")
    print(f"\nTotal rows: {len(df):,}")
    print(f"Time range: {df['datetime'].min()} -> {df['datetime'].max()} ({args.tz})")
    print(df["banner_type"].value_counts().to_string())
    print(f"\nOutput file saved to: {out_path}")
    return 0


def parse_args(argv=None):
    ap = argparse.ArgumentParser(description="Preprocess a StarDB export into a tidy CSV.")
    ap.add_argument("--game", required=True, choices=["gi", "hsr"])
    ap.add_argument("--uid", dest="account", default=None, help="Only this UID. Default: all.")
    ap.add_argument("--list-uid", "--list", dest="list_accounts", action="store_true", help="Show the accounts, then exit.")
    ap.add_argument("--tz", default=DEFAULT_TZ, help=f"Timezone of the 'datetime' column (default: {DEFAULT_TZ}).")
    ap.add_argument("--mask-uid", action="store_true", default=env_flag("GACHA_MASK_UID"),
                    help="Mask the UID (800000000 -> 80xxxxx00). Also enabled by env GACHA_MASK_UID=1.")
    return ap.parse_args(argv)


def main(argv=None) -> int:
    args = parse_args(argv)
    code = run(args)
    if code == 0 and not args.list_accounts and not args.account:
        achievements.build_csv(args.game, args.mask_uid)
    return code


if __name__ == "__main__":
    sys.exit(main())

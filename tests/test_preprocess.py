import json

import pandas as pd
import pytest

from pipeline import preprocess, stardb
from pipeline.config import GI

CHARS = {"1": {"name": "Furina", "rarity": 5}, "2": {"name": "Diluc", "rarity": 5}}
WEAPONS = {"3": {"name": "Cool Steel", "rarity": 3}}
BANNERS = [{"kind": "characters", "start": "2025-01-01 00:00:00", "end": "2025-12-31 23:59:59", "featured": ["furina"]}]


def pull(i, item_id, kind="character", ts="2025-03-01T00:00:00Z"):
    return {"id": str(i), "item_id": item_id, "type": kind, "timestamp": ts, "official": True}


def _ts(day):
    return pd.Timestamp(day, tz="UTC").timestamp()


HSR_BANNERS = [   # Blade's rerun, with one rate-up 4*
    {"type": "11", "start": _ts("2025-07-23"), "end": _ts("2025-08-13"), "rateup": 1205, "rateup4": [1001]},
]


def rows(pulls, game="gi", banner="character", lookups=None):
    account = {"uid": 800000000, "banners": {banner: pulls}}
    lookups = lookups or {"character": CHARS, "weapon": WEAPONS}
    return preprocess.build_rows(game, account, "main", lookups, "Asia/Jakarta", BANNERS, HSR_BANNERS)


def test_pity_counts_per_banner_and_resets():
    out = rows([pull(0, 3, "weapon"), pull(1, 3, "weapon"), pull(2, 1), pull(3, 3, "weapon"), pull(4, 1)])
    assert [r["pity5"] for r in out] == [1, 2, 3, 1, 2]
    assert [r["pity"] for r in out] == [None, None, 3, None, 2]


def test_genshin_win_lose_guaranteed():
    out = rows([pull(0, 1), pull(1, 2), pull(2, 1), pull(3, 1)])
    assert [r["win_50_50"] for r in out] == ["Win", "Lose", "Guaranteed", "Win"]


def test_genshin_outside_known_banners_has_no_result():
    assert rows([pull(0, 1, ts="2030-01-01T00:00:00Z")])[0]["win_50_50"] is None


def test_star_rail_uses_the_standard_pool():
    lookups = {"character": {"1003": {"name": "Himeko", "rarity": 5}, "1310": {"name": "Firefly", "rarity": 5}}}
    out = rows([pull(0, 1003), pull(1, 1310)], game="hsr", lookups=lookups)
    assert [r["win_50_50"] for r in out] == ["Lose", "Guaranteed"]


def test_utc_is_converted_and_duplicate_ids_dropped():
    out = rows([pull(0, 3, "weapon", "2025-03-01T20:00:00Z")] * 2)
    assert len(out) == 1
    assert out[0]["datetime"] == pd.Timestamp("2025-03-02 03:00:00")


def test_newest_export_wins_per_uid(tmp_path):
    for name, n in (("stardb-export-01-02-2026.json", 2), ("stardb-export-31-01-2026.json", 1)):
        data = {"user": {"gi": {"uids": [{"uid": 1, "wishes": {"standard": [pull(i, 3) for i in range(n)]}}]}}}
        (tmp_path / name).write_text(json.dumps(data))
    paths = stardb.find_exports(tmp_path)
    assert len(stardb.load_accounts("gi", paths)[0]["banners"]["standard"]) == 2
    assert stardb.games_in_data(tmp_path) == ["gi"]


def test_masking():
    df = pd.DataFrame({"uid": [800000000, 800999900]})
    assert preprocess.mask_uids(df)["uid"].nunique() == 2


def test_star_rail_celestial_invitation():
    lookups = {"character": {"1205": {"name": "Blade", "rarity": 5}, "1310": {"name": "Firefly", "rarity": 5}}}

    def result(ts, item=1205):
        return rows([pull(0, item, ts=ts)], game="hsr", lookups=lookups)[0]["win_50_50"]

    assert result("2025-01-01T00:00:00Z") == "Win"    # before 3.2
    assert result("2025-05-01T00:00:00Z") == "Lose"
    assert result("2025-08-01T00:00:00Z") == "Win"    # his own rerun
    out = rows([pull(0, 1205, ts="2026-01-01T00:00:00Z"), pull(1, 1310, ts="2026-01-02T00:00:00Z")],
               game="hsr", lookups=lookups)
    assert [r["win_50_50"] for r in out] == ["Lose", "Guaranteed"]


def test_star_rail_four_star_rate_up():
    lookups = {"character": {"1001": {"name": "March 7th", "rarity": 4}, "1008": {"name": "Arlan", "rarity": 4}}}
    got = rows([pull(0, 1008, ts="2025-07-25T00:00:00Z"), pull(1, 1001, ts="2025-07-26T00:00:00Z"),
                pull(2, 1001, ts="2025-07-27T00:00:00Z"), pull(3, 1001, ts="2026-01-01T00:00:00Z")],
               game="hsr", lookups=lookups)
    assert [r["win_50_50"] for r in got] == ["Lose", "Guaranteed", "Win", None]


def test_star_rail_switch_time_fix():
    old = {"type": "11", "start": _ts("2025-05-21"), "end": _ts("2025-06-11 11:00"), "rateup": 1, "rateup4": [1]}
    new = {"type": "11", "start": _ts("2025-06-11 23:00"), "end": _ts("2025-07-01"), "rateup": 2, "rateup4": [2]}
    fixed = preprocess.fix_switch_times([old, new])
    when = pd.Timestamp("2025-06-11 05:00", tz="UTC")
    assert [b["rateup"] for b in preprocess.hsr_running(fixed, "11", when)] == [2]


def test_chronicled_wish_has_its_own_pity_and_no_5050():
    def pull(i):
        return {"id": i, "item_id": 1, "type": "character", "timestamp": f"2026-01-01T00:00:{i:02d}Z"}

    account = {"uid": 800000000, "banners": {"character": [pull(1)], "chronicled": [pull(2), pull(3)]}}
    lookups = {"character": {"1": {"name": "Jean", "rarity": 5}}}
    rows = preprocess.build_rows("gi", account, "main", lookups, "Asia/Jakarta", [])
    chron = [r for r in rows if r["banner_type"] == "Chronicled Wish"]
    assert [r["pity"] for r in chron] == [1, 1]
    assert all(r["win_50_50"] is None for r in chron)
    assert "Chronicled Wish" in GI.sheet_banners and GI.hard_pity["Chronicled Wish"] == 90

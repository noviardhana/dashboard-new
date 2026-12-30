from datetime import datetime, timezone

import numpy as np
import pandas as pd

from analytics.recap import period_recap
from pipeline import calculator
from pipeline.config import GI, HSR
from pipeline.luck import compute_luck
from pipeline.sync_gsheet import sync_stamp
from synth import simulate


def test_hard_pity_and_guarantee():
    curve = calculator.odds_curve(GI, "Character Event", pity=89, guaranteed=True)
    assert curve[1] == 1.0
    assert abs(calculator.odds_curve(GI, "Character Event", pity=89)[1] - 0.5) < 1e-9
    assert calculator.worst_case(GI, "Character Event") == 180
    assert calculator.worst_case(GI, "Character Event", pity=10, guaranteed=True) == 80


def test_curve_is_monotonic_and_rates_match_published():
    for cfg in (GI, HSR):
        for banner in calculator.banners(cfg):
            assert (np.diff(calculator.odds_curve(cfg, banner, copies=2)) >= -1e-12).all()
            h = calculator.hazards(cfg, banner)
            mean_pity = np.concatenate([[1.0], np.cumprod(1 - h[:-1])]).sum()
            assert abs(100 / mean_pity - cfg.expected_rate_5[banner]) < 0.1


def test_status_follows_last_five_star():
    def history(*results):
        return pd.DataFrame({"banner_type": "Character Event", "rarity": 5, "win_50_50": list(results),
                             "pull_number": range(len(results))})

    assert calculator.status_label(GI, history("Win", "Lose"), "Character Event") == "Guaranteed"
    assert calculator.status_label(GI, history("Lose", "Guaranteed"), "Character Event") == "50-50"
    assert calculator.status_label(GI, history(None), "Character Event") is None
    assert calculator.status_label(GI, history("Lose"), "Standard") is None


def test_recap_totals():
    df = simulate(n_pulls=300)
    for freq in ("M", "Y"):
        table = period_recap(df, GI, freq)
        assert table["Pulls"].sum() == len(df)
        assert table["5★"].sum() == df["is_5star"].sum()
        assert list(table["Period"]) == sorted(table["Period"], reverse=True)


def test_last_sync_is_wib():
    assert sync_stamp(datetime(2026, 12, 30, 20, 0, tzinfo=timezone.utc)) == "2026-12-31 03:00 WIB"


def test_four_star_luck_is_separate():
    rows = [("a", "Character Event", 4, 5, "Win"), ("a", "Character Event", 4, 9, "Lose")]
    df = pd.DataFrame(rows, columns=["account", "banner_type", "rarity", "pity", "win_50_50"])
    df["datetime"] = pd.Timestamp("2026-01-01")
    row = compute_luck(df, GI, 4).iloc[0]
    assert (row["n_4star"], row["win_rate_4star_pct"], row["win_rate_luck"]) == (2, 50.0, 50.0)
    assert pd.isna(compute_luck(df.assign(is_5star=False), GI).iloc[0]["luck_score"])


def test_reports_list_main_first():
    from pipeline.analytics_core import account_sort_key
    assert sorted(["account10", "main", "account2"], key=account_sort_key) == ["main", "account2", "account10"]

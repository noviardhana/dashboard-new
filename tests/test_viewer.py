import pandas as pd

from viewer_view import banner_stats, icon_url, longest_streak, pity_tier


def test_streaks_skip_guarantees():
    results = ["Win", "Lose", "Guaranteed", "Lose", "Win", "Guaranteed", "Win"]
    assert (longest_streak(results, "Win"), longest_streak(results, "Lose")) == (2, 2)


def test_banner_stats():
    b = pd.DataFrame({"pull_number": [1, 2, 3, 4], "rarity": [3, 5, 4, 3], "pity5": [1, 2, 1, 2],
                      "pity4": [1, 2, 3, 1], "win_50_50": [None, "Win", None, None]})
    s = banner_stats(b)
    assert (s["total"], s["pity5"], s["pity4"], s["avg5"], s["win_rate"]) == (4, 2, 1, 2.0, 100.0)


def test_icon_urls():
    assert icon_url("gi", "weapon", 1, "Wolf's Gravestone").endswith("/weapons/wolfs_gravestone.png")
    assert icon_url("hsr", "light_cone", 23000, "x").endswith("/light_cone/23000.png")


def test_pity_tiers():
    assert [pity_tier(p, 5, 74, 90) for p in (10, 74, 90)] == ["low", "soft", "hard"]
    assert [pity_tier(p, 4, 74, 90) for p in (8, 9, 10)] == ["low", "soft", "hard"]
    assert pity_tier(5, 3, 74, 90) == ""

"""Monthly / yearly recap (no UI dependencies)."""
import pandas as pd

from analytics.metrics import build_summary_stats
from pipeline.luck import compute_luck

FREQUENCIES = {"Monthly": "M", "Yearly": "Y"}


def period_recap(df: pd.DataFrame, cfg, freq: str = "M") -> pd.DataFrame:
    """One row per month ("M") or year ("Y") with pulls, newest first. Several accounts are pooled."""
    rows = []
    if not df.empty:
        for period, part in df.groupby(df["datetime"].dt.to_period(freq)):
            s = build_summary_stats(part, cfg)
            pooled = part.assign(account="All", banner_type=part["banner_type"].astype(object))
            luck4 = compute_luck(pooled, cfg, 4).iloc[0]["luck_score"]
            rows.append({
                "Period": str(period), "Pulls": s["total"], cfg.currency: s["total"] * cfg.pull_cost,
                "5★": s["n5"], "4★": s["n4"], "Avg 5★ pity": s["avg_pity_5"],
                "Won": s["wins"], "Lost": s["losses"], "Win rate %": s["win_rate"],
                "Luck Score": s["luck"], "Luck 4★": None if pd.isna(luck4) else float(luck4),
                "Note": "small sample" if s["luck"] is not None and s["luck_small_sample"] else "",
            })
    return pd.DataFrame(rows[::-1])

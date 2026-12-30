"""
analytics_core.py
=================
Analytics engine for Genshin Impact and Honkai: Star Rail (merged from the former
03_analytics_gi.py, 03_analytics_hsr.py and 03_radiance_check_gi.py).

Both games run through exactly the same code, so the chart style and the
Luck Score formula are identical. Only the GameConfig differs.

Insights (same order as the dashboard storytelling):
    1. Total Pull & Account Progress
    2. Timeline
    3. 5-Star Pity Distribution
    4. Win/Lose 50-50
    5. Top Character & Top Weapon / Light Cone
    6. Banner Performance
    7. Luck Score
    8. Radiance check (Genshin only)

Luck Score (identical for both games; implemented in luck.py, 50 = exactly as expected):
    pity_luck  = clip(50 + 50 * (E - pity) / (E - 1), 0, 100), averaged over 5* pulls,
                 E = 100 / consolidated 5* rate of the banner (expected_rate_5 in config.py);
                 banners without an expected rate (Beginners) are not scored
    win_luck   = 0 with no wins, 50 at the expected rate-up win rate, 100 with all wins;
                 the expected rate is taken per pull from the banner AND the pull date
                 (luck.rateup_expected): Genshin Character 50% before 5.0 (2024-08-28) and
                 55.17% from 5.0 (Capturing Radiance, community model); Weapon/Light Cone 75%.
                 Win-rate charts show Genshin Character 5* before/after 5.0 as separate rows.
    luck_score = 0.6 * pity_luck + 0.4 * win_luck   (re-weighted if one is missing)
"""

import argparse
import math
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D
from matplotlib.patches import Wedge
from matplotlib.patches import Patch

if __package__:  # imported as part of the package (dashboard.py, python -m pipeline) ...
    from . import achievements
    from .config import GAMES, OUTPUT_DIR, RADIANCE_LAUNCH, RADIANCE_P_WIN, GameConfig, default_clean_csv
    from .luck import compute_luck, rateup_era, rateup_expected
else:
    import achievements  # ... or run as a script from pipeline/
    from config import GAMES, OUTPUT_DIR, RADIANCE_LAUNCH, RADIANCE_P_WIN, GameConfig, default_clean_csv
    from luck import compute_luck, rateup_era, rateup_expected

# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------
INK = "#1F2933"
MUTED = "#6B7280"
GRID = "#E5E7EB"
AXIS = "#9CA3AF"

RARITY_COLORS = {5: "#D9A441", 4: "#8E6BBF", 3: "#6C8EBF"}
OUTCOME_COLORS = {"Win": "#4C9F70", "Lose": "#C8553D", "Guaranteed": "#E0B04A"}
LUCK_COLORS = {"pity": "#5B8FD6", "win": "#4C9F70", "score": "#D9A441"}

LOW_SAMPLE = 5  # fewer decisive Win/Lose outcomes than this -> bar is faded


@dataclass
class Context:
    cfg: GameConfig
    subtitle: str
    footer: str


def apply_theme():
    plt.rcParams.update(
        {
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": AXIS,
            "axes.linewidth": 0.8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.spines.left": False,
            "axes.labelcolor": INK,
            "axes.labelsize": 9.5,
            "axes.titlesize": 11,
            "axes.titleweight": "bold",
            "axes.titlelocation": "left",
            "axes.titlepad": 10,
            "axes.grid": True,
            "axes.grid.axis": "y",
            "axes.axisbelow": True,
            "grid.color": GRID,
            "grid.linewidth": 0.8,
            "text.color": INK,
            "xtick.color": MUTED,
            "ytick.color": MUTED,
            "xtick.labelsize": 9,
            "ytick.labelsize": 9,
            "xtick.major.size": 0,
            "ytick.major.size": 0,
            "font.family": "DejaVu Sans",   # ships with matplotlib: same look on Windows, Linux and CI
            "font.size": 10,
            "legend.frameon": False,
            "legend.fontsize": 9,
        }
    )


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def plural(word: str) -> str:
    return f"{word}es" if word.endswith(("sh", "ch", "s")) else f"{word}s"


def make_context(df: pd.DataFrame, cfg: GameConfig) -> Context:
    n_acc = df["account"].nunique()
    subtitle = (
        f"{cfg.title}   \u00b7   {len(df):,} {plural(cfg.pull_word).lower()}   \u00b7   "
        f"{n_acc} account{'s' if n_acc != 1 else ''}   \u00b7   "
        f"{df['datetime'].min():%b %Y} \u2013 {df['datetime'].max():%b %Y}"
    )
    footer = f"Source: {cfg.source_label}   \u00b7   Data through {df['datetime'].max():%d %b %Y}"
    return Context(cfg, subtitle, footer)


ACCENTS = {"GI": "#D9A441", "HSR": "#6C5CE7"}


def account_sort_key(name) -> tuple:
    """main first, then account2, account3, ... account10."""
    name = str(name)
    digits = "".join(ch for ch in name if ch.isdigit())
    return (name != "main", int(digits) if digits else 0, name)


def save_csv(df: pd.DataFrame, path: Path):
    """One style for every report: 2 decimals, dates to the second, UTF-8 with BOM so Excel reads it."""
    df.to_csv(path, index=False, float_format="%.2f", date_format="%Y-%m-%d %H:%M:%S", encoding="utf-8-sig")
    print(f"  [csv] {path}")


def finish(fig, path: Path, ctx: Context, title: str, note: str = None, bottom: float = 0.5):
    """Left-aligned title + subtitle (+ optional note) at the top, source footer at the bottom."""
    _, h = fig.get_size_inches()
    fig.text(0.004, 1 - 0.14 / h, title, ha="left", va="top", fontsize=15, fontweight="bold", color=INK)
    fig.text(0.004, 1 - 0.54 / h, ctx.subtitle, ha="left", va="top", fontsize=9.5, color=MUTED)
    top = 0.95
    if note:
        fig.text(0.004, 1 - 0.80 / h, note, ha="left", va="top", fontsize=8.5, color=MUTED, style="italic")
        top = 1.2
    for y, color, width in ((1 - (top - 0.16) / h, ACCENTS.get(ctx.cfg.key, INK), 1.8), (0.42 / h, GRID, 1.0)):
        fig.add_artist(Line2D([0.004, 0.996], [y, y], transform=fig.transFigure, color=color, linewidth=width))
    fig.text(0.004, 0.14 / h, ctx.footer, ha="left", va="bottom", fontsize=8, color=MUTED)
    fig.tight_layout(rect=(0, bottom / h, 1, 1 - top / h))
    fig.savefig(path, dpi=200, bbox_inches="tight", pad_inches=0.25)
    plt.close(fig)
    print(f"  [png] {path}")


def banner_index(cfg: GameConfig, banner: str) -> int:
    return cfg.banner_order.index(banner) if banner in cfg.banner_order else len(cfg.banner_order)


def sort_banners(cfg: GameConfig, banners):
    return sorted(banners, key=lambda b: banner_index(cfg, b))


def vgrid(ax):
    """Horizontal-bar charts: light vertical grid instead of horizontal."""
    ax.grid(axis="x", visible=True)
    ax.grid(axis="y", visible=False)


def int_axis(axis):
    axis.set_major_locator(mticker.MaxNLocator(integer=True))


def label_h(ax, bars, values, fmt="{:,.0f}", pad=4):
    for b, v in zip(bars, values):
        if pd.isna(v):
            continue
        ax.annotate(fmt.format(v), (b.get_width(), b.get_y() + b.get_height() / 2),
                    xytext=(pad, 0), textcoords="offset points", va="center", ha="left",
                    fontsize=8.5, color=INK)


def label_v(ax, bars, values, fmt="{:,.0f}", pad=3):
    for b, v in zip(bars, values):
        if pd.isna(v):
            continue
        ax.annotate(fmt.format(v), (b.get_x() + b.get_width() / 2, b.get_height()),
                    xytext=(0, pad), textcoords="offset points", va="bottom", ha="center",
                    fontsize=8.5, color=INK)


def row_label(banner: str, rarity, era: str = "") -> str:
    # int(): rarity is 5.0 (float) when the CSV has rows without a rarity mapping
    return f"{banner}  \u00b7  {int(rarity)}\u2605" + (f"\n{era}" if era else "")


def add_era(df: pd.DataFrame, cfg: GameConfig) -> pd.DataFrame:
    """Adds `era` (rate-up rule period, 5* rows only, "" otherwise) and `expected_rateup` (% per row)."""
    d = df.copy()
    d["era"] = rateup_era(d, cfg).where(d["rarity"] == 5, "")
    d["expected_rateup"] = rateup_expected(d, cfg).where(d["rarity"] == 5)
    return d


# ---------------------------------------------------------------------------
# 1. Total Pull & Account Progress
# ---------------------------------------------------------------------------
def insight_total_pull(df, outdir, ctx):
    print("\n[1] Total Pull & Account Progress")
    cfg = ctx.cfg

    agg = {}
    for col in ("uid", "adventure_rank", "world_level", "profile_key"):
        if col in df.columns:
            agg[col] = (col, "first")
    agg.update(
        total_pull=("item_id", "count"),
        pull_5star=("is_5star", "sum"),
        pull_4star=("is_4star", "sum"),
        pull_3star=("is_3star", "sum"),
        first_pull=("datetime", "min"),
        last_pull=("datetime", "max"),
    )
    summary = df.groupby("account").agg(**agg).reset_index()
    summary["pct_5star"] = (summary["pull_5star"] / summary["total_pull"] * 100).round(2)
    summary["pct_4star"] = (summary["pull_4star"] / summary["total_pull"] * 100).round(2)
    summary = summary.sort_values("account", key=lambda s: s.map(account_sort_key)).reset_index(drop=True)
    save_csv(summary, outdir / "01_total_pull_progress.csv")

    fig, (ax, ax2) = plt.subplots(1, 2, figsize=(12, 5), gridspec_kw={"width_ratios": [1, 1.7]})
    words = plural(cfg.pull_word)

    # Left: donut, share of every rarity
    counts = [int(summary[f"pull_{r}star"].sum()) for r in (5, 4, 3)]
    total = int(summary["total_pull"].sum())
    wedges, _ = ax.pie(counts, colors=[RARITY_COLORS[r] for r in (5, 4, 3)], startangle=90, counterclock=False,
                       wedgeprops={"width": 0.32, "edgecolor": "white", "linewidth": 2})
    ax.text(0, 0.08, f"{total:,}", ha="center", va="center", fontsize=22, fontweight="bold", color=INK)
    ax.text(0, -0.18, words.lower(), ha="center", va="center", fontsize=9.5, color=MUTED)
    ax.legend(wedges, [f"{r}\u2605  {c:,}  ({c / total * 100:.2f}%)" for r, c in zip((5, 4, 3), counts)],
              loc="lower center", bbox_to_anchor=(0.5, 0.0), ncol=1)
    ax.set_ylim(-1.75, 1.05)   # room for the legend inside the panel
    ax.set_title("Rarity Share")

    # Right: cumulative pulls over time, every 5* marked on the line
    ordered = df.sort_values("datetime", kind="stable")
    for i, account in enumerate(summary["account"]):
        g = ordered[ordered["account"] == account]
        g = g.assign(cumulative=np.arange(1, len(g) + 1))
        color = ("#5B8FD6", "#4C9F70", "#C9576A", "#3EB5C9")[i % 4]
        ax2.plot(g["datetime"], g["cumulative"], color=color, linewidth=2, label=f"{account}  ({len(g):,})")
        ax2.fill_between(g["datetime"], g["cumulative"], color=color, alpha=0.08)
        five = g[g["is_5star"]]
        ax2.scatter(five["datetime"], five["cumulative"], s=20, color=RARITY_COLORS[5], edgecolor="white",
                    linewidth=0.6, zorder=3, label="5\u2605 obtained" if i == 0 else None)
    ax2.set_ylim(0, summary["total_pull"].max() * 1.12)
    ax2.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    ax2.set_title(f"Account Progress: cumulative {words.lower()}")
    ax2.legend(loc="upper left")

    finish(fig, outdir / "01_total_pull_progress.png", ctx, "Total Pull & Account Progress")
    return summary


# ---------------------------------------------------------------------------
# 2. Timeline
# ---------------------------------------------------------------------------
def insight_timeline(df, outdir, ctx):
    print(f"\n[2] {ctx.cfg.pull_word} Timeline")
    cfg = ctx.cfg

    timeline = (
        df.groupby(["year_month", "banner_type"]).size().reset_index(name="pull_count").sort_values("year_month")
    )
    pivot = timeline.pivot(index="year_month", columns="banner_type", values="pull_count").fillna(0)
    pivot = pivot.reindex(columns=[b for b in cfg.banner_order if b in pivot.columns])
    # continuous month axis: months with no pulls show as empty instead of being skipped
    months = pd.period_range(pivot.index.min(), pivot.index.max(), freq="M").astype(str)
    pivot = pivot.reindex(months, fill_value=0)
    table = pivot.astype(int).assign(total=pivot.sum(axis=1).astype(int)).rename_axis("month").reset_index()
    save_csv(table, outdir / "02_timeline.csv")

    fig, ax = plt.subplots(figsize=(13, 5.4))
    x = np.arange(len(pivot))
    bottom = np.zeros(len(pivot))
    for banner in pivot.columns:
        vals = pivot[banner].to_numpy(float)
        ax.bar(x, vals, 0.75, bottom=bottom, label=banner, color=cfg.banner_colors.get(banner, "#999999"))
        bottom += vals
    if len(pivot) <= 30:
        for xi, total in zip(x, bottom):
            if total > 0:
                ax.annotate(f"{int(total):,}", (xi, total), xytext=(0, 3), textcoords="offset points",
                            ha="center", fontsize=7.5, color=MUTED)

    step = max(1, math.ceil(len(pivot) / 18))
    ticks = list(range(0, len(pivot), step))
    ax.set_xticks(ticks)
    ax.set_xticklabels([pd.Period(pivot.index[i], "M").strftime("%b '%y") for i in ticks], rotation=45, ha="right")
    ax.set_ylabel(f"{plural(cfg.pull_word)} per month")
    ax.set_ylim(0, bottom.max() * 1.12)
    ax.yaxis.set_major_formatter(mticker.FuncFormatter(lambda v, _: f"{v:,.0f}"))
    average = bottom[bottom > 0].mean()
    ax.axhline(average, color=INK, linestyle="--", linewidth=1, label=f"Average per active month ({average:.0f})")
    ax.set_title(f"Monthly {plural(cfg.pull_word)} by Banner", pad=34)
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=5, borderaxespad=0.2)
    ax.set_title(f"Monthly {plural(cfg.pull_word)} by Banner", pad=44)

    finish(fig, outdir / "02_timeline.png", ctx, f"{cfg.pull_word} Timeline")
    return timeline


# ---------------------------------------------------------------------------
# 3. 5-Star Pity Distribution
# ---------------------------------------------------------------------------
def insight_pity_distribution(df, outdir, ctx):
    print("\n[3] 5\u2605 Pity Distribution")
    cfg = ctx.cfg

    five = df[df["is_5star"]].copy()
    detail = five[["account", "banner_type", "datetime", "item_name", "item_category", "pity", "win_50_50"]].sort_values(
        ["account", "datetime"], key=lambda s: s.map(account_sort_key) if s.name == "account" else s)
    save_csv(detail, outdir / "03_pity_distribution_5star.csv")

    # only banners that have at least one 5* with a pity value (int(NaN) / hist of nothing would fail)
    with_pity = five.loc[five["pity"].notna(), "banner_type"].unique()
    banners = [b for b in cfg.banner_order if b in with_pity]
    if not banners:
        print("  [skip] No 5-star pulls found, skipping pity distribution chart.")
        save_csv(pd.DataFrame(columns=["banner_type", "count", "mean", "median", "min", "max", "std"]),
                 outdir / "03_pity_distribution_5star_summary.csv")
        return detail

    n = len(banners)
    ncols = min(3, n)
    nrows = math.ceil(n / ncols)
    fig, axes = plt.subplots(nrows, ncols, figsize=(13, 4.0 * nrows), sharey=True, squeeze=False)
    flat = axes.flatten()

    for ax, banner in zip(flat, banners):
        vals = five.loc[five["banner_type"] == banner, "pity"].dropna()
        hard = cfg.hard_pity.get(banner, cfg.default_hard_pity)
        limit = (getattr(cfg, "pull_limit", None) or {}).get(banner)
        reach = min(hard, limit) if limit else hard   # Beginners: the pull limit, not the 5* hard pity
        upper = max(reach, int(vals.max())) + 5
        color = cfg.banner_colors.get(banner, "#999999")
        ax.hist(vals, bins=range(0, upper, 5), color=color, edgecolor="white", linewidth=0.8)
        ax.axvline(vals.mean(), color=INK, linestyle="--", linewidth=1.3, label=f"mean {vals.mean():.1f}")
        if hard <= reach:
            ax.axvline(hard, color=MUTED, linestyle=":", linewidth=1.3, label=f"hard pity {hard}")
        ax.set_xlim(0, upper)
        ax.set_title(f"{banner}  (n={len(vals)})")
        ax.set_xlabel("Pity at 5\u2605")
        int_axis(ax.yaxis)
        ax.legend(loc="upper left", fontsize=8)
    for ax in flat[n:]:
        ax.set_visible(False)
    for r in range(nrows):
        axes[r][0].set_ylabel("5\u2605 count")

    finish(fig, outdir / "03_pity_distribution_5star.png", ctx, "5\u2605 Pity Distribution")

    summary = five.groupby("banner_type")["pity"].agg(["count", "mean", "median", "min", "max", "std"]).round(2)
    summary = summary.reindex(sort_banners(cfg, summary.index))
    save_csv(summary.reset_index(), outdir / "03_pity_distribution_5star_summary.csv")
    return detail


# ---------------------------------------------------------------------------
# 4. Win/Lose 50-50
# ---------------------------------------------------------------------------
def insight_win_lose(df, outdir, ctx):
    print("\n[4] Win/Lose 50-50")
    cfg = ctx.cfg

    # 5* rows of a banner whose rate-up rule changed (Genshin Character: Radiance from 5.0) are split by era
    rate_df = add_era(df[df["win_50_50"].notna()], cfg)
    summary = rate_df.groupby(["banner_type", "rarity", "era", "win_50_50"]).size().reset_index(name="count")
    wide = (summary.pivot_table(index=["banner_type", "rarity", "era"], columns="win_50_50", values="count", fill_value=0)
            .reindex(columns=["Win", "Lose", "Guaranteed"], fill_value=0).astype(int))
    wide["Total"] = wide.sum(axis=1)
    wide = wide.reset_index().rename(columns=str.lower).rename_axis(columns=None)
    wide = wide.sort_values(["banner_type", "rarity"], ascending=[True, False],
                            key=lambda s: s.map(lambda b: banner_index(cfg, b)) if s.name == "banner_type" else s)
    save_csv(wide, outdir / "04_win_lose_50_50.csv")

    # win rate = Win / (Win + Lose); Guaranteed is excluded from the rate calculation
    decisive = rate_df[rate_df["win_50_50"].isin(["Win", "Lose"])].copy()
    decisive["is_win"] = (decisive["win_50_50"] == "Win").astype(float)
    win_rate = (
        decisive.groupby(["banner_type", "rarity", "era"])
        .agg(n_decisive=("is_win", "size"), win_rate_pct=("is_win", lambda s: s.mean() * 100),
             baseline_pct=("expected_rateup", "mean"))
        .reset_index()
    )
    save_csv(win_rate, outdir / "04_win_rate_summary.csv")

    if summary.empty:
        print("  [skip] No Win/Lose data found, skipping 50-50 chart.")
        return summary

    # "before ..." sorts ahead of the era labels, so older rules come first
    keys = sorted(set(zip(summary["banner_type"], summary["rarity"], summary["era"])),
                  key=lambda k: (banner_index(cfg, k[0]), -k[1], not k[2].startswith("before"), k[2]))
    counts = summary.pivot_table(index=["banner_type", "rarity", "era"], columns="win_50_50", values="count", fill_value=0)
    wr = {(r.banner_type, r.rarity, r.era): r for r in win_rate.itertuples()}

    fig, axes = plt.subplots(1, 2, figsize=(13, 0.72 * len(keys) + 2.6), sharey=True)
    y = np.arange(len(keys))

    # Left: composition (% of 4*/5* pulls) of Win / Lose / Guaranteed
    ax = axes[0]
    left = np.zeros(len(keys))
    totals = np.array([counts.loc[k].sum() for k in keys], dtype=float)
    for outcome in ("Win", "Lose", "Guaranteed"):
        if outcome not in counts.columns:
            continue
        pct = np.array([counts.loc[k, outcome] / counts.loc[k].sum() * 100 for k in keys])
        ax.barh(y, pct, 0.62, left=left, color=OUTCOME_COLORS[outcome], label=outcome)
        for yi, (p, l0) in enumerate(zip(pct, left)):
            if p >= 9:
                ax.text(l0 + p / 2, yi, f"{p:.0f}%", ha="center", va="center", fontsize=8.5, color="white", fontweight="bold")
        left += pct
    for yi, t in enumerate(totals):
        ax.text(101.5, yi, f"n={int(t)}", va="center", ha="left", fontsize=8.5, color=MUTED, clip_on=False)
    ax.set_xlim(0, 100)
    ax.set_yticks(y)
    ax.set_yticklabels([row_label(b, r, e) for b, r, e in keys])
    ax.invert_yaxis()
    ax.xaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
    vgrid(ax)
    ax.set_title("Outcome Composition")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=3)

    # Right: win rate with the official rate-up chance marked on the 5* rows
    ax2 = axes[1]
    for yi, k in enumerate(keys):
        row = wr.get(k)
        if row is None:
            ax2.text(1, yi, "N/A", va="center", fontsize=8.5, color=MUTED)
            continue
        faded = row.n_decisive < LOW_SAMPLE
        ax2.barh(yi, row.win_rate_pct, 0.62, color=OUTCOME_COLORS["Win"], alpha=0.4 if faded else 1.0)
        ax2.text(104, yi, f"{row.win_rate_pct:.0f}%  (n={row.n_decisive})", va="center", fontsize=8.5, color=INK)
        if pd.notna(row.baseline_pct):
            ax2.plot([row.baseline_pct] * 2, [yi - 0.42, yi + 0.42], color=INK, linewidth=2)
    ax2.set_xlim(0, 128)
    ax2.set_xticks([0, 25, 50, 75, 100])
    ax2.xaxis.set_major_formatter(mticker.PercentFormatter(decimals=0))
    vgrid(ax2)
    ax2.set_title("Rate-up Win Rate  (Win vs Lose only)")
    ax2.legend(handles=[Line2D([0], [0], color=INK, linewidth=2, label="Expected 5\u2605 rate-up chance"),
                        Patch(facecolor=OUTCOME_COLORS["Win"], alpha=0.4, label=f"Fewer than {LOW_SAMPLE} outcomes")],
               loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=2)

    note = None
    if (win_rate["era"] != "").any():
        note = ("Genshin Character 5\u2605 split at 5.0 (2024-08-28): before = 50%, Radiance (5.0+) = 55.17% "
                "(community model, not official)")
    finish(fig, outdir / "04_win_lose_50_50.png", ctx, "Win / Lose 50-50", note=note)
    return summary


# ---------------------------------------------------------------------------
# 5. Top Character & Top Weapon / Light Cone
# ---------------------------------------------------------------------------
def insight_top_items(df, outdir, ctx, top_n: int = 10):
    cfg = ctx.cfg
    print(f"\n[5] Top Character & Top {cfg.gear_label}")

    def top_table(category, min_rarity):
        sub = df[(df["item_category"] == category) & (df["rarity"] >= min_rarity)]
        return (
            sub.groupby(["item_name", "rarity"]).size().reset_index(name="count_obtained")
            .sort_values(["count_obtained", "rarity", "item_name"], ascending=[False, False, True])
            .reset_index(drop=True)
        )

    top_char = top_table("character", 4)
    top_gear = top_table(cfg.gear_category, 4)
    save_csv(top_char, outdir / "05_top_character.csv")
    save_csv(top_gear, outdir / f"05_top_{cfg.gear_category}.csv")

    for category, label, table in (("character", "Character", top_char), (cfg.gear_category, cfg.gear_label, top_gear)):
        fig, axes = plt.subplots(1, 2, figsize=(13, 0.45 * top_n + 2.2))
        for ax, rarity in zip(axes, (5, 4)):
            ax.set_title(f"{rarity}\u2605 {label}s  \u00b7  times obtained", color=RARITY_COLORS[rarity])
            t = table[table["rarity"] == rarity].head(top_n).iloc[::-1]
            if t.empty:
                ax.text(0.5, 0.5, "No data", ha="center", va="center", transform=ax.transAxes, color=MUTED)
                ax.set_axis_off()
                continue
            bars = ax.barh(t["item_name"], t["count_obtained"], 0.66, color=RARITY_COLORS[rarity])
            label_h(ax, bars, t["count_obtained"])
            ax.set_ylim(len(t) - top_n - 0.5, len(t) - 0.5)   # same row height in both charts
            ax.set_xlim(0, t["count_obtained"].max() * 1.12)
            ax.set_xticks([])
            ax.grid(False)
            ax.spines["bottom"].set_visible(False)
        finish(fig, outdir / f"05_top_{category}.png", ctx, f"Top {label}s")
    return top_char, top_gear


# ---------------------------------------------------------------------------
# 6. Banner Performance
# ---------------------------------------------------------------------------
def insight_banner_performance(df, outdir, ctx):
    print("\n[6] Banner Performance")
    cfg = ctx.cfg

    perf = (
        df.groupby("banner_type")
        .agg(total_pull=("item_id", "count"), pull_5star=("is_5star", "sum"), pull_4star=("is_4star", "sum"))
        .reset_index()
    )
    perf["raw_pulls_per_5star"] = (perf["total_pull"] / perf["pull_5star"].replace(0, float("nan"))).round(1)
    # Efficiency = mean pity of the 5* obtained: unlike total pulls / 5* it leaves out the unfinished streak
    # after the last 5*, so it is not biased upward.
    pity5 = df[df["is_5star"]].groupby("banner_type")["pity"].mean().round(1).rename("pull_per_5star")
    perf = perf.merge(pity5, on="banner_type", how="left")
    rates = getattr(cfg, "expected_rate_5", None) or {}
    perf["expected_pull_per_5star"] = [round(100 / rates[b], 1) if rates.get(b) else float("nan") for b in perf["banner_type"]]
    perf["rate_5star_pct"] = (perf["pull_5star"] / perf["total_pull"] * 100).round(2)

    dec = df[df["win_50_50"].isin(["Win", "Lose"]) & (df["rarity"] == 5)]
    winrate = (
        dec.groupby("banner_type")["win_50_50"].apply(lambda s: round((s == "Win").mean() * 100, 2))
        .rename("win_rate_5star_pct").reset_index()
    )
    perf = perf.merge(winrate, on="banner_type", how="left")
    # expected = mean of the per-pull expected chance (banner + date), so a banner that mixes eras is judged fairly
    base = add_era(dec, cfg).groupby("banner_type")["expected_rateup"].mean().round(2).rename("baseline_5star_pct")
    perf = perf.merge(base, on="banner_type", how="left")
    dec_era = add_era(dec, cfg)
    by_era = (dec_era[dec_era["era"] != ""].groupby(["banner_type", "era"])
              .agg(n_decisive=("win_50_50", "size"), win_rate_5star_pct=("win_50_50", lambda s: round((s == "Win").mean() * 100, 2)),
                   expected_pct=("expected_rateup", "mean")).reset_index())
    if len(by_era):
        save_csv(by_era, outdir / "06_win_rate_by_era.csv")
    perf["_o"] = perf["banner_type"].map(lambda b: banner_index(cfg, b))
    perf = perf.sort_values("_o").drop(columns="_o").reset_index(drop=True)
    save_csv(perf, outdir / "06_banner_performance.csv")

    totals = dict(zip(perf["banner_type"], perf["total_pull"]))
    panels = [
        ("pull_per_5star", "expected_pull_per_5star", "pull_5star", "Avg pity per 5\u2605  (lower = better)", True, "{:.1f}"),
        ("win_rate_5star_pct", "baseline_5star_pct", "n_decisive", "5\u2605 Rate-up Win Rate  (higher = better)", False, "{:.0f}%"),
    ]
    decided = perf["banner_type"].map(dec.groupby("banner_type").size())
    data = perf.assign(n_decisive=decided)
    tables = [data.dropna(subset=[actual, expected]) for actual, expected, *_ in panels]
    n_rows = max(1, *(len(t) for t in tables))

    fig, axes = plt.subplots(1, 2, figsize=(13, 0.85 * n_rows + 2.8))
    for ax, rows, (actual, expected, count, title, lower_is_better, fmt) in zip(axes, tables, panels):
        ax.set_title(title)
        vgrid(ax)
        if rows.empty:
            ax.text(0.5, 0.5, "N/A", transform=ax.transAxes, ha="center", color=MUTED)
            ax.set_xticks([])
            ax.set_yticks([])
            continue
        y = np.arange(len(rows))
        ends = []
        for yi, (_, r) in zip(y, rows.iterrows()):
            v, e = r[actual], r[expected]
            diff = v - e
            good = diff <= 0 if lower_is_better else diff >= 0
            ax.plot([e, v], [yi, yi], color="#4f9d69" if good else "#d1545a", linewidth=4, zorder=2)
            ax.scatter(e, yi, s=110, facecolor="white", edgecolor=MUTED, linewidth=2, zorder=3)
            ax.scatter(v, yi, s=140, color=cfg.banner_colors.get(r["banner_type"], "#999999"), zorder=4)
            ax.annotate(f"{fmt.format(v)}  ({diff:+.1f}, n={int(r[count])})", (max(v, e), yi), xytext=(12, 0),
                        textcoords="offset points", va="center", fontsize=8.5)
            ends += [v, e]
        span = max(max(ends) - min(ends), 10)
        ax.set_xlim(min(ends) - span * 0.2, max(ends) + span * 0.7)
        if not lower_is_better:   # a win rate has no ticks above 100%
            ax.set_xticks([t for t in ax.get_xticks() if ax.get_xlim()[0] <= t <= 100])
        ax.set_yticks(y)
        ax.set_yticklabels([f"{b}\n{totals[b]:,} {plural(cfg.pull_word).lower()}" for b in rows["banner_type"]])
        ax.set_ylim(len(rows) - 0.5, -0.5)
    fig.legend(handles=[
        Line2D([0], [0], marker="o", linestyle="", color=INK, markersize=9, label="Yours (banner colour)"),
        Line2D([0], [0], marker="o", linestyle="", markerfacecolor="white", markeredgecolor=MUTED, markersize=9, label="Expected"),
        Line2D([0], [0], color="#4f9d69", linewidth=4, label="Luckier than expected"),
        Line2D([0], [0], color="#d1545a", linewidth=4, label="Unluckier"),
    ], loc="lower center", ncol=4, bbox_to_anchor=(0.5, 0.5 / fig.get_size_inches()[1]))

    finish(fig, outdir / "06_banner_performance.png", ctx, "Banner Performance", bottom=0.95)
    return perf


# ---------------------------------------------------------------------------
# 7. Luck Score  (formula lives in luck.py, shared with the dashboard)
# ---------------------------------------------------------------------------
def luck_report(df: pd.DataFrame, cfg: GameConfig) -> pd.DataFrame:
    """One tidy table: a row per account and rarity, main account first, 5★ before 4★."""
    parts = []
    for rarity in (5, 4):
        t = compute_luck(df, cfg, rarity).rename(columns={
            f"win_rate_{rarity}star_pct": "win_rate_pct", f"n_{rarity}star": "n_items"})
        t.insert(1, "rarity", rarity)
        parts.append(t)
    out = pd.concat(parts, ignore_index=True)
    return (out.sort_values(["account", "rarity"], ascending=[True, False],
                            key=lambda s: s.map(account_sort_key) if s.name == "account" else s)
            .reset_index(drop=True))


def insight_luck_score(df, outdir, ctx):
    print("\n[7] Luck Score")
    luck = luck_report(df, ctx.cfg)
    save_csv(luck, outdir / "07_luck_score.csv")

    zones = [(0, 45, "#d1545a", "Below average"), (45, 55, "#d9a441", "About average"),
             (55, 70, "#3aa99f", "Above average"), (70, 100, "#4f9d69", "Very lucky")]
    accounts = list(dict.fromkeys(luck["account"]))
    n = len(accounts)
    fig, axes = plt.subplots(4, n, figsize=(max(13, 5.5 * n), 12.0), squeeze=False,
                             gridspec_kw={"height_ratios": [3, 1, 3, 1]})

    def angle(score):   # 0 = left end of the half circle, 100 = right end
        return 180 - 1.8 * score

    for r in luck.to_dict("records"):
        i, top, rarity = accounts.index(r["account"]), 0 if r["rarity"] == 5 else 2, r["rarity"]
        ax = axes[top][i]
        ax.set_aspect("equal")
        ax.axis("off")
        ax.set_xlim(-1.3, 1.3)
        ax.set_ylim(-0.48, 1.22)
        for lo, hi, color, _ in zones:
            ax.add_patch(Wedge((0, 0), 1.0, angle(hi), angle(lo), width=0.3, facecolor=color,
                               edgecolor="white", linewidth=2))
        for tick in (0, 45, 55, 70, 100):
            a_ = np.radians(angle(tick))
            ax.text(1.13 * np.cos(a_), 1.13 * np.sin(a_), str(tick), ha="center", va="center", fontsize=8, color=MUTED)
        score = r["luck_score"]
        if pd.isna(score):
            value, verdict, color = "N/A", f"No scored {rarity}\u2605", MUTED
        else:
            a_ = np.radians(angle(min(max(score, 0), 100)))
            ax.annotate("", xy=(0.84 * np.cos(a_), 0.84 * np.sin(a_)), xytext=(0, 0),
                        arrowprops=dict(arrowstyle="wedge,tail_width=0.7", color=INK), zorder=4)
            ax.add_patch(plt.Circle((0, 0), 0.06, color=INK, zorder=5))
            value = f"{score:.1f}"
            verdict, color = next((label, c) for lo, hi, c, label in reversed(zones)
                                  if score > lo or lo == 0 or (lo == 45 and score >= 45))
            if r["small_sample"]:
                verdict, color = "Sample too small", MUTED
        ax.text(0, -0.22, value, ha="center", va="center", fontsize=28, fontweight="bold", color=INK)
        ax.text(0, -0.43, verdict, ha="center", va="center", fontsize=11, fontweight="bold", color=color)
        ax.set_title(f"{r['account']}  \u00b7  {rarity}\u2605", loc="center")

        ax = axes[top + 1][i]
        parts = [("Pity efficiency (60%)", r["avg_pity_luck"], LUCK_COLORS["pity"]),
                 ("Rate-up win luck (40%)", r["win_rate_luck"], LUCK_COLORS["win"])]
        for yi, (label, v, c) in enumerate(parts):
            ax.barh(yi, 100, 0.5, color=GRID)
            ax.barh(yi, 0 if pd.isna(v) else v, 0.5, color=c)
            ax.text(103, yi, "N/A" if pd.isna(v) else f"{v:.1f}", va="center", fontsize=10, fontweight="bold")
        ax.axvline(50, color=INK, linewidth=1.5, linestyle="--")
        ax.set_yticks([0, 1])
        ax.set_yticklabels([p_[0] for p_ in parts])
        ax.set_xlim(0, 115)
        ax.set_xticks([50])
        ax.set_xticklabels(["neutral = 50"])
        ax.set_ylim(1.5, -0.5)
        ax.grid(False)
        ax.spines["left"].set_visible(False)
        ax.spines["bottom"].set_visible(False)

    rule = "; Genshin Character 55.17% from 5.0" if ctx.cfg.key == "GI" else ""
    finish(fig, outdir / "07_luck_score.png", ctx, "Luck Score",
           note="60% pity efficiency + 40% rate-up win luck  \u00b7  5\u2605 and 4\u2605 scored separately  \u00b7  "
                f"grey verdict = fewer than 5 scored items{rule}")
    return luck


# ---------------------------------------------------------------------------
# 8. Radiance check (Genshin only; formerly 03_radiance_check_gi.py)
# ---------------------------------------------------------------------------
# "Capturing Radiance" counter model (community diagram, NOT verified against official sources):
#   a counter k = 0..3 counts lost 50/50s; chance to get the featured character at the next
#   non-guaranteed 5*:  k=0: 50%  k=1: 50%  k=2: 75%  k=3: 100%.
#   A guaranteed pull (rate=2) is not a roll and does not change the counter.
#   "Win" in the data = featured character (Radiance can't be told apart from a normal win).
# Two variants of what a win does to the counter are compared, because sources differ:
#   reset (win -> 0, long-run win rate 55.17%)  /  decrement (win -> k - 1)
# Columns: expected_model_pct = sum of per-roll chances / rolls; z = (wins - expected) / sqrt(variance),
# roughly within +-2 = normal luck; impossible_losses = losses at k=3 (chance 0%): the model
# contradicts the data (or the counter started elsewhere).
# RADIANCE_P_WIN and RADIANCE_LAUNCH (Genshin 5.0, 2024-08-28) live in config.py, shared with luck.py.
RADIANCE_MODES = ("reset", "decrement")


def _radiance_next(k: int, won: bool, mode: str) -> int:
    if won:
        return 0 if mode == "reset" else max(k - 1, 0)
    return min(k + 1, len(RADIANCE_P_WIN) - 1)


def run_radiance_model(wins: list, mode: str) -> dict:
    k, expected, var, impossible = 0, 0.0, 0.0, 0
    states = [0] * len(RADIANCE_P_WIN)
    for won in wins:
        p = RADIANCE_P_WIN[k]
        states[k] += 1
        expected += p
        var += p * (1 - p)
        if not won and p == 1.0:
            impossible += 1
        k = _radiance_next(k, won, mode)
    n = len(wins)
    actual = sum(wins)
    return {
        "model": mode, "rolls": n, "wins": actual,
        "actual_pct": round(100 * actual / n, 1),
        "expected_model_pct": round(100 * expected / n, 1),
        "z": round((actual - expected) / math.sqrt(var), 2) if var > 0 else float("nan"),
        "impossible_losses": impossible,
        **{f"rolls_at_k{i}": c for i, c in enumerate(states)},
    }


def insight_radiance(df, outdir, ctx, start: str = RADIANCE_LAUNCH):
    print("\n[8] Radiance check")
    sub = df[(df["banner_type"] == "Character Event") & (df["rarity"] == 5) & (df["datetime"] >= start)]
    sub = sub[sub["win_50_50"].isin(["Win", "Lose", "Guaranteed"])]
    if sub.empty:
        print(f"  [skip] No Character Event 5* rows with 50/50 data on/after {start}.")
        return None

    rows = []
    for acc, g in sub.sort_values(["datetime", "pull_number"]).groupby("account", sort=False):
        labels = g["win_50_50"].tolist()
        rolls = [lab == "Win" for lab in labels if lab != "Guaranteed"]
        if not rolls:
            continue
        broken = sum(1 for i, lab in enumerate(labels[:-1]) if lab == "Lose" and labels[i + 1] != "Guaranteed")
        flat50 = round(100 * sum(rolls) / len(rolls) - 50, 1)
        for mode in RADIANCE_MODES:
            rows.append({"account": acc, **run_radiance_model(rolls, mode),
                         "actual_minus_flat50_pp": flat50, "lose_not_followed_by_guaranteed": broken})
    out = pd.DataFrame(rows)
    if not out.empty:
        out = out.sort_values("account", key=lambda s: s.map(account_sort_key), kind="stable")
    if out.empty:
        print("  [skip] Only guaranteed rows, nothing to check.")
        return None
    save_csv(out, outdir / "08_radiance_check.csv")
    pd.set_option("display.width", 200, "display.max_columns", 30)
    print(out.to_string(index=False))
    return out


# ---------------------------------------------------------------------------
# Entry point (python -m pipeline analytics  /  python pipeline/analytics_core.py --game gi)
# ---------------------------------------------------------------------------
def run_all(df: pd.DataFrame, outdir: Path, cfg: GameConfig, radiance_start: str = RADIANCE_LAUNCH):
    if df.empty:
        raise ValueError("The clean CSV has no rows.")
    apply_theme()
    ctx = make_context(df, cfg)
    insight_total_pull(df, outdir, ctx)
    insight_timeline(df, outdir, ctx)
    insight_pity_distribution(df, outdir, ctx)
    insight_win_lose(df, outdir, ctx)
    insight_top_items(df, outdir, ctx)
    insight_banner_performance(df, outdir, ctx)
    insight_luck_score(df, outdir, ctx)
    if cfg.key == "GI":  # the Radiance counter only exists in Genshin
        insight_radiance(df, outdir, ctx, radiance_start)
    print(f"\nAll insights saved to: {outdir}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Analytics/EDA for Genshin Impact / Honkai: Star Rail")
    parser.add_argument("--game", required=True, choices=["gi", "hsr"], help="gi or hsr")
    parser.add_argument("--input", default=None, help="Path to the data_clean CSV (default: the game's data_clean CSV)")
    parser.add_argument("--outdir", default=None, help="Output folder (default: outputs/<game>)")
    parser.add_argument("--start", default=RADIANCE_LAUNCH, help=f"[gi] first date of the Radiance check (default {RADIANCE_LAUNCH})")
    args = parser.parse_args(argv)

    cfg = GAMES[args.game.upper()]
    input_path = Path(args.input) if args.input else default_clean_csv(cfg.key)
    if not input_path.exists():
        raise FileNotFoundError(f"File not found: {input_path}. Run first: python -m pipeline preprocess --games {args.game}")
    outdir = Path(args.outdir) if args.outdir else OUTPUT_DIR / args.game
    outdir.mkdir(parents=True, exist_ok=True)

    print(f"Reading: {input_path}")
    df = pd.read_csv(input_path)
    df["datetime"] = pd.to_datetime(df["datetime"])
    run_all(df, outdir, cfg, args.start)
    if not args.input and not args.outdir:
        achievements.report(args.game)
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
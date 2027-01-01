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

RARITY_COLORS = {5: "#d28e05", 4: "#6a4ce2", 3: "#a8b0bc"}
OUTCOME_COLORS = {"Win": "#257de0", "Lose": "#ec4647", "Guaranteed": "#c3c9d2"}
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
    for y, color, width in ((1 - (top - 0.16) / h, GRID, 1.0), (0.42 / h, GRID, 1.0)):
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
        color = ("#257de0", "#00b894", "#ee7fac", "#6a4ce2")[i % 4]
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

    groups = [(b, [b]) for b in cfg.banner_order[:2] if b in pivot.columns]
    standard = [b for b in ("Standard",) if b in pivot.columns]
    groups += [(b, [b]) for b in standard]
    other = [b for b in pivot.columns if b not in [g[0] for g in groups]]
    if other:
        groups.append(("Other (" + ", ".join(other) + ")", other))

    x = np.arange(len(pivot))
    top = max(pivot[cols].sum(axis=1).max() for _, cols in groups)
    fig, axes = plt.subplots(len(groups), 1, figsize=(13, 1.65 * len(groups) + 1.8), sharex=True, sharey=True,
                             squeeze=False)
    for ax, (name, cols) in zip(axes[:, 0], groups):
        values = pivot[cols].sum(axis=1).to_numpy(float)
        ax.bar(x, values, 0.7, color=cfg.banner_colors.get(cols[0], "#999999") if len(cols) == 1 else "#8b93a1")
        ax.set_title(f"{name}   {int(values.sum()):,}", fontsize=10, pad=4)
        if values.max() > 0:
            peak = int(values.argmax())
            ax.annotate(f"{int(values[peak]):,}", (peak, values[peak]), xytext=(0, 2), textcoords="offset points",
                        ha="center", fontsize=8, color=INK)
        ax.set_ylim(0, top * 1.18)
        ax.yaxis.set_major_locator(mticker.MaxNLocator(3, integer=True))
    step = max(1, math.ceil(len(pivot) / 18))
    ticks = list(range(0, len(pivot), step))
    axes[-1, 0].set_xticks(ticks)
    axes[-1, 0].set_xticklabels([pd.Period(pivot.index[i], "M").strftime("%b %y") for i in ticks])

    finish(fig, outdir / "02_timeline.png", ctx, f"{cfg.pull_word} Timeline (per month)")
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

    height = 0.78 * len(banners) + 2.4
    fig, ax = plt.subplots(figsize=(13, height))
    reach = 90
    for yi, banner in enumerate(banners):
        vals = five.loc[five["banner_type"] == banner, "pity"].dropna().astype(float).sort_values().to_numpy()
        hard = cfg.hard_pity.get(banner, cfg.default_hard_pity)
        color = cfg.banner_colors.get(banner, "#999999")
        # stack dots that share (nearly) the same pity so that none hides another
        seen, offsets = {}, []
        for v in vals:
            slot = int(v // 2)
            k = seen.get(slot, 0)
            seen[slot] = k + 1
            offsets.append(((k + 1) // 2) * (1 if k % 2 else -1) * 0.07)
        ax.hlines(yi, 0, hard, color=GRID, linewidth=1.2, zorder=1)
        ax.vlines(hard, yi - 0.25, yi + 0.25, color=MUTED, linewidth=2, zorder=2)
        ax.scatter(vals, yi + np.clip(offsets, -0.42, 0.42), s=46, color=color, edgecolor="white", linewidth=1,
                   zorder=3)
        ax.vlines(vals.mean(), yi - 0.4, yi + 0.4, color=INK, linewidth=2.2, zorder=4)
        ax.text(1.015, yi, f"avg {vals.mean():.1f}   n={len(vals)}", transform=ax.get_yaxis_transform(),
                va="center", fontsize=9)
        reach = max(reach, vals.max())
    ax.set_yticks(range(len(banners)))
    ax.set_yticklabels(banners, fontsize=9.5)
    ax.set_ylim(len(banners) - 0.4, -0.6)
    ax.set_xlim(0, reach + 2)
    ax.set_xlabel("Pity when the 5\u2605 appeared")
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.legend(handles=[Line2D([0], [0], marker="o", linestyle="", color=MUTED, markersize=7, label="One 5\u2605"),
                       Line2D([0], [0], marker="|", linestyle="", color=INK, markersize=14, markeredgewidth=2.2,
                              label="Average"),
                       Line2D([0], [0], marker="|", linestyle="", color=MUTED, markersize=10, markeredgewidth=2,
                              label="Hard pity")],
              loc="lower left", bbox_to_anchor=(0, 1.0), ncol=3)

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

    fig, ax = plt.subplots(figsize=(13, 0.62 * len(keys) + 2.5))
    y = np.arange(len(keys))
    left = np.zeros(len(keys))
    for outcome, ink in (("Win", "white"), ("Lose", "white"), ("Guaranteed", INK)):
        if outcome not in counts.columns:
            continue
        n_out = np.array([counts.loc[k, outcome] for k in keys])
        pct = np.array([counts.loc[k, outcome] / counts.loc[k].sum() * 100 for k in keys])
        ax.barh(y, pct, 0.56, left=left, color=OUTCOME_COLORS[outcome], label=outcome, edgecolor="white", linewidth=2)
        for yi, (p, l0, c) in enumerate(zip(pct, left, n_out)):
            if p >= 7:
                ax.text(l0 + p / 2, yi, f"{int(c)}", ha="center", va="center", fontsize=8.5, color=ink)
        left += pct
    columns = ((108, "Win rate"), (119, "Expected"), (129, "Decided"))
    for x_, head in columns:
        ax.text(x_, -0.75, head, ha="right", fontsize=8.5, color=MUTED, fontweight="bold")
    for yi, k in enumerate(keys):
        row = wr.get(k)
        rate = "-" if row is None else f"{row.win_rate_pct:.0f}%" + ("*" if row.n_decisive < LOW_SAMPLE else "")
        base = "-" if row is None or pd.isna(row.baseline_pct) else f"{row.baseline_pct:.0f}%"
        for (x_, _), text, weight in zip(columns, (rate, base, "0" if row is None else str(row.n_decisive)),
                                         ("bold", "normal", "normal")):
            ax.text(x_, yi, text, ha="right", va="center", fontsize=9.5, fontweight=weight)
    ax.set_xlim(0, 130)
    ax.set_ylim(len(keys) - 0.5, -1.0)
    ax.set_yticks(y)
    ax.set_yticklabels([row_label(b, r, e) for b, r, e in keys])
    ax.set_xticks([])
    ax.grid(False)
    ax.spines["bottom"].set_visible(False)
    ax.legend(loc="upper left", bbox_to_anchor=(0, 0.0), ncol=3)

    note = f"Numbers in bars are counts. Win rate = Win / (Win + Lose). * = fewer than {LOW_SAMPLE} decided."
    if (win_rate["era"] != "").any():
        note += " Genshin 5.0+ expected 55.17% is a community model."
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
        ax.set_xlim(0, 130 if lower_is_better else 150)   # full scale from zero; the rest holds the labels
        ax.set_xticks(range(0, 91, 15) if lower_is_better else range(0, 101, 25))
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

    zones = [(0, 45, "Below average"), (45, 55, "About average"), (55, 70, "Above average"), (70, 100, "Very lucky")]
    rows = luck.to_dict("records")
    fig, axes = plt.subplots(len(rows), 1, figsize=(13, 2.15 * len(rows) + 1.9), squeeze=False)
    for ax, r in zip(axes[:, 0], rows):
        score = r["luck_score"]
        if pd.isna(score):
            verdict = f"No scored {r['rarity']}\u2605"
        elif r["small_sample"]:
            verdict = "Sample too small"
        else:
            verdict = next(label for lo, hi, label in reversed(zones) if score > lo or lo == 0 or (lo == 45 and score >= 45))
        ax.set_title(f"{r['account']}, {r['rarity']}\u2605:  {'N/A' if pd.isna(score) else f'{score:.1f}'}  {verdict.lower()}")
        parts = [("Luck Score", score, RARITY_COLORS[r["rarity"]], 130),
                 ("Pity efficiency (60%)", r["avg_pity_luck"], MUTED, 70),
                 ("Rate-up win luck (40%)", r["win_rate_luck"], MUTED, 70)]
        for yi, (label, v, color, size) in enumerate(parts):
            ax.hlines(yi, 0, 100, color=GRID, linewidth=5, capstyle="round")
            if pd.notna(v):
                ax.hlines(yi, min(50, v), max(50, v), color=color, linewidth=5)
                ax.scatter(v, yi, s=size, color=color, edgecolor="white", linewidth=2, zorder=3)
            ax.text(103, yi, "N/A" if pd.isna(v) else f"{v:.1f}", va="center", fontsize=10)
        ax.axvline(50, color=INK, linewidth=1)
        ax.set_yticks(range(3))
        ax.set_yticklabels([p_[0] for p_ in parts])
        ax.set_ylim(2.6, -0.6)
        ax.set_xlim(-1, 110)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xticklabels(["0", "25", "50 = expected", "75", "100"])
        ax.grid(False)
        ax.spines["bottom"].set_visible(False)

    finish(fig, outdir / "07_luck_score.png", ctx, "Luck Score",
           note="60% pity efficiency + 40% rate-up win luck. Above 55 = above average, below 45 = below average.")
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
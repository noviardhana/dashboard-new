"""
achievements.py
===============
StarDB achievements (a list of completed ids per game) joined with a public achievement list.

fetch      -> data/achievements_lookup_<game>.json   {id: {category, name, desc, reward}}
preprocess -> data/achievements_<game>.csv           one row per account and achievement, with `done`
analytics  -> outputs/<game>/09_achievements.csv|png completion per category

Sources: Genshin   = Paimon.moe (category, Primogems, version).
         Star Rail = StarRailRes (title, description) + DimbreathBot/TurnBasedGameData
                     (series name, Stellar Jade, hidden).
"""

import json
import re

import pandas as pd

if __package__:
    from . import stardb
    from .config import DATA_DIR, OUTPUT_DIR
    from .utils import fetch_text, get_logger, mask_uid
else:
    import stardb
    from config import DATA_DIR, OUTPUT_DIR
    from utils import fetch_text, get_logger, mask_uid

log = get_logger("achievements")

URLS = {
    "gi": "https://raw.githubusercontent.com/MadeBaruna/paimon-moe/main/src/data/achievement/en.json",
    "hsr": "https://raw.githubusercontent.com/Mar-7th/StarRailRes/master/index_new/en/achievements.json",
}
MIN_ITEMS = {"gi": 1000, "hsr": 1000}
GAME_DATA = "https://raw.githubusercontent.com/DimbreathBot/TurnBasedGameData/main"


def lookup_path(game):
    return DATA_DIR / f"achievements_lookup_{game}.json"


def csv_path(game):
    return DATA_DIR / f"achievements_{game}.csv"


def fill_placeholders(text: str) -> str:
    """Star Rail templates: {NICKNAME} -> Trailblazer; of the per-device words keep the keyboard one."""
    text = re.sub(r"\{LAYOUT_(?:MOBILE|CONTROLLER)#[^}]*\}", "", text)
    return re.sub(r"\{LAYOUT_KEYBOARD#([^}]*)\}", r"\1", text).replace("{NICKNAME}", "Trailblazer")


def parse_hsr_meta(data: list, series: list, quests: list, rewards: list, texts: dict) -> dict:
    """{achievement id: {category, reward, hidden}} from the game config tables."""
    names = {s["SeriesID"]: texts.get(str(s["SeriesTitle"]["Hash"])) for s in series}
    reward_of = {q["QuestID"]: q.get("RewardID") for q in quests}
    jades = {r["RewardID"]: r.get("Hcoin", 0) for r in rewards}
    return {str(a["AchievementID"]): {
        "category": names.get(a["SeriesID"]) or f"Series {a['SeriesID']}",
        "reward": jades.get(reward_of.get(a["QuestID"])),
        "hidden": a.get("ShowType") == "ShowAfterFinish",
    } for a in data}


def fetch_hsr_meta() -> dict:
    def get(path):
        return json.loads(fetch_text(f"{GAME_DATA}/{path}.json"))

    return parse_hsr_meta(get("ExcelOutput/AchievementData"), get("ExcelOutput/AchievementSeries"),
                          get("ExcelOutput/QuestData"), get("ExcelOutput/RewardData"), get("TextMap/TextMapEN"))


def parse_lookup(game: str, raw: dict, meta: dict = None) -> dict:
    out = {}
    if game == "gi":
        for category in raw.values():
            for entry in category["achievements"]:
                for a in entry if isinstance(entry, list) else [entry]:   # a list = the tiers of one achievement
                    out[str(a["id"])] = {"category": category["name"], "name": a["name"], "desc": a["desc"],
                                         "reward": a.get("reward"), "hidden": None, "version": a.get("ver")}
    else:
        for key, a in raw.items():
            m = (meta or {}).get(str(key), {})
            out[str(key)] = {"category": m.get("category") or f"Series {a['series_id']}",
                             "name": fill_placeholders(a["title"]), "desc": fill_placeholders(a["desc"]),
                             "reward": m.get("reward"), "hidden": m.get("hidden"), "version": None}
    return out


def fetch(game: str) -> str:
    """"updated", "kept" or "failed". A clearly smaller download never replaces the existing file."""
    path = lookup_path(game)
    print(f"Fetching {URLS[game]} ...")
    try:
        raw = json.loads(fetch_text(URLS[game]))
        meta = fetch_hsr_meta() if game == "hsr" else None
        lookup = parse_lookup(game, raw, meta)
    except (ConnectionError, ValueError, KeyError, TypeError) as exc:
        log.error(f"{exc}")
        return "kept" if path.exists() else "failed"
    previous = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if len(lookup) < max(MIN_ITEMS[game], 0.95 * len(previous)):
        log.warning(f"only {len(lookup)} achievement(s) parsed; {path.name} not written")
        return "kept" if previous else "failed"
    path.write_text(json.dumps(lookup, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"  -> {len(lookup)} achievement(s) saved to {path}")
    return "updated"


def completed_by_uid(game: str, paths: list) -> dict:
    """{uid: set of completed ids}. StarDB keeps achievements per game, so they go to the game's UIDs
    of the same file; the newest file wins."""
    out = {}
    for path in paths:
        with open(path, encoding="utf-8") as f:
            node = (json.load(f).get("user") or {}).get(game) or {}
        done = set(node.get("achievements") or [])
        uids = [u["uid"] for u in node.get("uids") or []]
        if done and uids:
            out[uids[0]] = done
    return out


def build_table(lookup: dict, done_by_uid: dict, mask: bool = False) -> pd.DataFrame:
    rows = []
    for n, (uid, done) in enumerate(done_by_uid.items(), start=1):
        unknown = {str(i) for i in done} - set(lookup)
        if unknown:
            log.warning(f"{len(unknown)} completed achievement(s) are not in the lookup; run fetch again.")
        for key, a in lookup.items():
            rows.append({"account": "main" if n == 1 else f"account{n}", "uid": mask_uid(uid) if mask else uid,
                         "id": int(key), **a, "done": int(key) in done})
    return pd.DataFrame(rows)


def build_csv(game: str, mask: bool = False):
    done = completed_by_uid(game, stardb.find_exports())
    if not done or not lookup_path(game).exists():
        return
    df = build_table(json.loads(lookup_path(game).read_text(encoding="utf-8")), done, mask)
    df.to_csv(csv_path(game), index=False, encoding="utf-8")
    print(f"Achievements: {int(df.done.sum()):,} of {len(df):,} -> {csv_path(game)}")


def summarize(df: pd.DataFrame) -> pd.DataFrame:
    """One row per account and category."""
    d = df.assign(left_reward=df["reward"].where(~df["done"], 0))
    out = d.groupby(["account", "category"], sort=False).agg(
        done=("done", "sum"), total=("done", "size"), reward_left=("left_reward", "sum")).reset_index()
    out["pct"] = (out["done"] / out["total"] * 100).round(1)
    return out.sort_values(["account", "pct", "total"], ascending=[True, True, False],   # unfinished series first
                           key=lambda s: s.map(lambda a: (a != "main", len(a), a)) if s.name == "account" else s
                           ).reset_index(drop=True)


def report(game: str):
    if not csv_path(game).exists():
        return
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    summary = summarize(pd.read_csv(csv_path(game)))
    out = OUTPUT_DIR / game
    out.mkdir(parents=True, exist_ok=True)
    summary.to_csv(out / "09_achievements.csv", index=False, float_format="%.2f", encoding="utf-8-sig")
    draw_summary(plt, summary[summary.account == "main"], game, out / "09_achievements.png")
    print(f"  [png] {out / '09_achievements.png'}")


def draw_summary(plt, rows: pd.DataFrame, game: str, path):
    """Table graphic of the series that are not complete yet: remaining, percentage, currency left."""
    from matplotlib.patches import FancyBboxPatch

    currency = "Primogems" if game == "gi" else "Stellar Jade"
    accent = "#D9A441" if game == "gi" else "#6C5CE7"
    ink, muted, line = "#1F2933", "#6B7280", "#E5E7EB"
    todo = rows.assign(left=rows["total"] - rows["done"]).query("left > 0").sort_values(
        ["left", "category"], ascending=[False, True])
    done, total = int(rows["done"].sum()), int(rows["total"].sum())

    height = 0.46 * max(len(todo), 1) + 3.5
    fig = plt.figure(figsize=(13, height))
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 10)
    ax.set_ylim(height, 0)   # inches, top to bottom
    ax.axis("off")

    title = "Genshin Impact" if game == "gi" else "Honkai: Star Rail"
    ax.text(0.35, 0.35, "Achievements", fontsize=15, fontweight="bold", color=ink, va="top")
    ax.text(0.35, 0.72, f"{title}   \u00b7   main account", fontsize=9.5, color=muted, va="top")
    ax.plot([0.35, 9.65], [1.02] * 2, color=accent, linewidth=1.8)
    ax.plot([0.35, 9.65], [height - 0.5] * 2, color=line, linewidth=1)
    ax.text(0.35, height - 0.22, "Source: StarDB export", fontsize=8, color=muted)
    stats = [(f"{total - done:,}", "remaining"), (f"{done / total:.1%}", f"{done:,} of {total:,} completed"),
             (f"{int(rows['reward_left'].sum()):,}", f"{currency} left")]
    for i, (value, label) in enumerate(stats):
        ax.text(0.35 + i * 3.1, 1.6, value, fontsize=20, fontweight="bold", color=accent if i == 2 else ink)
        ax.text(0.35 + i * 3.1, 1.92, label, fontsize=9, color=muted)

    y = 2.5
    for x, label, align in ((0.35, "Series", "left"), (6.0, "Completed", "left"), (8.35, "Remaining", "right"),
                            (9.65, f"{currency} left", "right")):
        ax.text(x, y, label, fontsize=8.5, fontweight="bold", color=muted, ha=align)
    ax.plot([0.35, 9.65], [y + 0.14] * 2, color=ink, linewidth=1)
    if todo.empty:
        ax.text(5, y + 0.55, "Every series is complete.", ha="center", fontsize=11, color=muted)
    for n, r in enumerate(todo.itertuples()):
        cy = y + 0.45 + n * 0.46
        name = r.category if len(r.category) <= 52 else r.category[:51] + "\u2026"
        ax.text(0.35, cy, name, fontsize=9.5, color=ink, va="center")
        for width, color in ((1.05, line), (1.05 * r.pct / 100, accent)):
            ax.add_patch(FancyBboxPatch((6.0, cy - 0.045), width, 0.09, boxstyle="round,pad=0,rounding_size=0.04",
                                        linewidth=0, facecolor=color))
        ax.text(7.15, cy, f"{r.pct:.1f}%", fontsize=9, color=ink, va="center")
        ax.text(8.35, cy, f"{r.left:,}", fontsize=10, fontweight="bold", color=ink, va="center", ha="right")
        ax.text(9.65, cy, f"{int(r.reward_left):,}", fontsize=10, color=ink, va="center", ha="right")
        ax.plot([0.35, 9.65], [cy + 0.23] * 2, color=line, linewidth=0.7)
    fig.savefig(path, dpi=180, facecolor="white")
    plt.close(fig)

"""Dashboard page: wish / warp viewer, laid out like the stardb.gg viewer.

Banner cards -> statistics of the chosen banner -> icon grid (or list) of its pulls.
Item names and dates come from the clean CSV; icons are loaded by the browser from public repositories.
"""
import html
import math
import re

import pandas as pd
import streamlit as st

from analytics.accounts import ordered_accounts, uid_names
from pipeline.calculator import status_label

PAGE_SIZE = 100
PAIMON = "https://raw.githubusercontent.com/MadeBaruna/paimon-moe/main/static/images"
STARRAIL = "https://raw.githubusercontent.com/Mar-7th/StarRailRes/master/icon"
RESULT_TEXT = {"Win": "Won", "Lose": "Lost", "Guaranteed": "Guaranteed"}

RARITY_COLOURS = {5: "#f0c24b", 4: "#b79af0", 3: "#6ea8e8"}
PITY_COLOURS = {"low": "#6fd39a", "soft": "#f5a742", "hard": "#f2645e"}
RESULT_COLOURS = {"Win": "#6fd39a", "Lose": "#f2645e", "Guaranteed": "#55c2e0"}

CSS = """
<style>
.st-key-viewer_root { max-width:1050px; margin:0 auto; }
.vw-card { background:#121e2f; border:1px solid #24364d; border-radius:10px; padding:0.7rem 0.8rem; }
.vw-card.on { border-color:#f0a742; background:#17263a; box-shadow:0 0 0 1px #f0a742; }
.vw-card .title { font-size:0.8rem; font-weight:700; line-height:1.3; min-height:2.6em; }
.vw-card .total { font-size:1.45rem; font-weight:800; line-height:1.2; margin-bottom:0.45rem; }
.vw-card .total small { font-size:0.68rem; font-weight:500; color:#8fa3bb; margin-left:0.3rem; }
.vw-line { display:flex; justify-content:space-between; font-size:0.78rem; line-height:1.7; border-top:1px solid #24364d; }
.vw-badge { display:inline-block; font-size:0.65rem; border:1px solid; border-radius:5px; padding:0 0.35rem; }
.vw-5 { color:#f0c24b; } .vw-4 { color:#b79af0; }
.vw-head { font-size:0.72rem; font-weight:700; letter-spacing:0.09em; text-transform:uppercase; color:#8fa3bb;
           border-bottom:1px solid #24364d; padding-bottom:0.3rem; margin:1rem 0 0.2rem; }
.vw-stats { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:0.6rem; margin:0.2rem 0; }
@media (max-width:700px) { .vw-stats { grid-template-columns:1fr; } }
.vw-stat { display:flex; justify-content:space-between; align-items:center; gap:0.6rem; background:#121e2f;
           border:1px solid #24364d; border-radius:10px; padding:0.7rem 0.9rem; }
.vw-stat b { font-size:0.82rem; display:block; }
.vw-stat small { color:#8fa3bb; font-size:0.7rem; }
.vw-stat > span { font-size:1.3rem; font-weight:800; }
.vw-legend { display:flex; flex-wrap:wrap; gap:0.3rem 1rem; font-size:0.72rem; color:#8fa3bb; }
.vw-legend i { display:inline-block; width:0.65rem; height:0.65rem; border-radius:3px; margin-right:0.35rem; }
.vw-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(78px,1fr)); gap:0.6rem; margin:0.2rem 0 0.8rem; }
.vw-item { --c:#3a5070; position:relative; aspect-ratio:1; border:2px solid var(--c); border-radius:8px;
           background:#16253a; overflow:hidden; }
.vw-item.r5 { border-bottom:5px solid #f0c24b; } .vw-item.r4 { border-bottom:5px solid #b79af0; }
.vw-item.r3 { border-bottom:5px solid #6ea8e8; }
.vw-item .art { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; color:#d5deea; font-size:0.66rem; text-align:center; }
.vw-item span { position:absolute; background:var(--c); color:#fff; font-size:0.66rem; font-weight:800;
                line-height:1; padding:0.14rem 0.28rem; z-index:2; }
.vw-item .pity { top:0; left:0; border-radius:0 0 5px 0; color:#0b1220; }
.vw-item .no { bottom:0; right:0; border-radius:5px 0 0 0; }
.vw-item.vw-low { --c:#6fd39a; } .vw-item.vw-soft { --c:#f5a742; } .vw-item.vw-hard { --c:#f2645e; }
.vw-item.vw-low .no, .vw-item.vw-soft .no, .vw-item.vw-hard .no { color:#0b1220; }
"""

# rarity buttons in their own colour: outlined when off, filled when on (order = 3, 4, 5)
for _i, _r in enumerate((3, 4, 5), start=1):
    _sel = f'[class*="_vw_stars"] button:nth-of-type({_i})'
    _c = RARITY_COLOURS[_r]
    CSS += (f'{_sel} {{ border-color:{_c} !important; color:{_c} !important; }}\n'
            f'{_sel} p {{ color:inherit !important; font-weight:700; }}\n'
            f'{_sel}[aria-pressed="true"] '
            f'{{ background:{_c} !important; color:#0b1220 !important; }}\n')
CSS += "</style>"


def icon_url(game: str, category: str, item_id, name: str) -> str:
    """Paimon.moe names its images after a slug of the item name, StarRailRes after the game id."""
    if game == "gi":
        slug = re.sub(r"\s+", "_", re.sub(r"[^\w\s-]", "", str(name).lower()).strip())
        return f"{PAIMON}/{category}s/{slug}.png"
    return f"{STARRAIL}/{category}/{int(item_id)}.png"


def longest_streak(results, wanted: str) -> int:
    """Longest run of `wanted` among decided 50/50s; guarantees neither count nor break a run."""
    best = run = 0
    for r in results:
        if r == "Guaranteed" or pd.isna(r):
            continue
        run = run + 1 if r == wanted else 0
        best = max(best, run)
    return best


def banner_stats(b: pd.DataFrame) -> dict:
    """`b`: every pull of one account on one banner."""
    b = b.sort_values("pull_number")
    five = b[b["rarity"] == 5]
    results = five["win_50_50"].tolist()
    wins, losses = results.count("Win"), results.count("Lose")

    def since(rarity):
        hit = b.loc[b["rarity"] == rarity, "pull_number"]
        return len(b) - (int((b["pull_number"] <= hit.iloc[-1]).sum()) if len(hit) else 0)

    def mean(column, rarity):
        values = b.loc[b["rarity"] == rarity, column].dropna()
        return float(values.mean()) if len(values) else None

    return {"total": len(b), "pity5": since(5), "pity4": since(4), "avg5": mean("pity5", 5), "avg4": mean("pity4", 4),
            "win_rate": wins / (wins + losses) * 100 if wins + losses else None,
            "win_streak": longest_streak(results, "Win"), "loss_streak": longest_streak(results, "Lose")}


def pity_tier(pity, rarity, soft: int, hard: int) -> str:
    """"low" before soft pity, "soft" from it, "hard" on the guaranteed pull; "" for 3★ / no pity."""
    if pd.isna(pity) or rarity not in (4, 5):
        return ""
    if rarity == 4:
        soft, hard = 9, 10   # the 4★ rate jumps on the 9th pull, the 10th is guaranteed
    return "hard" if pity >= hard else "soft" if pity >= soft else "low"


def pity_limits(cfg, banner: str) -> tuple:
    hard = cfg.hard_pity.get(banner, cfg.default_hard_pity)
    return cfg.soft_pity.get(banner, hard - 16), hard


def list_styler(table: pd.DataFrame, soft: int, hard: int):
    """Colours the rarity, pity and 50/50 cells of the list view."""
    def paint(row):
        css = pd.Series("", index=row.index)
        css["rarity"] = f"color:{RARITY_COLOURS.get(row['rarity'], '#d5deea')}; font-weight:700"
        tier = pity_tier(row["pity"], row["rarity"], soft, hard)
        if tier:
            c = PITY_COLOURS[tier]
            css["pity"] = f"color:{c}; background-color:{c}26; font-weight:700"
        c = RESULT_COLOURS.get(row["win_50_50"])
        if c:
            css["win_50_50"] = f"color:{c}; background-color:{c}26; font-weight:700"
        return css

    return table.style.apply(paint, axis=1).format(
        {"rarity": lambda v: f"{int(v)}★", "pity": lambda v: "–" if pd.isna(v) else f"{int(v)}",
         "win_50_50": lambda v: "–" if pd.isna(v) else v})


def legend_html(results: bool) -> str:
    def chip(colour, text):
        return f'<span><i style="background:{colour}"></i>{text}</span>'

    pity = "".join(chip(PITY_COLOURS[k], t) for k, t in (("low", "Low"), ("soft", "Soft pity"), ("hard", "Hard pity")))
    wins = "<b>50/50</b>" + "".join(chip(c, n) for n, c in RESULT_COLOURS.items()) if results else ""
    return f'<div class="vw-legend"><b>Pity</b>{pity}{wins}</div>'


def tile_html(r, game: str, soft: int, hard: int) -> str:
    result = RESULT_TEXT.get(r.win_50_50)
    tip = f"{r.item_name} · {r.datetime:%d %b %Y}" + (f" · {result}" if result else "")
    tier = pity_tier(r.pity, r.rarity, soft, hard)
    url = icon_url(game, r.item_category, r.item_id, r.item_name)
    pity = "" if pd.isna(r.pity) else f'<span class="pity">{int(r.pity)}</span>'
    # alt text shows the name only when the icon can not be loaded
    return (f'<div class="vw-item r{r.rarity}{" vw-" + tier if tier else ""}" title="{html.escape(tip)}">'
            f'<img class="art" src="{url}" alt="{html.escape(str(r.item_name))}" loading="lazy">'
            f'{pity}<span class="no">#{r.pull_number}</span></div>')


def stat(label, value, note="", cls="") -> str:
    return f'<div class="vw-stat"><div><b class="{cls}">{label}</b><small>{note}</small></div><span>{value}</span></div>'


def render_viewer(cfg, path):
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="viewer_root"):
        _render(cfg, path)


def _render(cfg, path):
    k = cfg.key.lower()
    st.subheader(f"{cfg.title} · {cfg.pull_word} Viewer")
    if not path.exists():
        st.warning(f"{path.name} not found. Run: python -m pipeline all --no-sync")
        return
    df = pd.read_csv(path, parse_dates=["datetime"])
    df["rarity"] = df["rarity"].fillna(0).astype(int)   # one unmapped row would turn every rarity into 5.0
    names = uid_names(df)
    accounts, default = ordered_accounts(df)
    if len(accounts) > 1:
        account = st.selectbox("Account (UID)", accounts, index=default, format_func=names.get, key=f"{k}_vw_account")
    else:
        account = accounts[0]
    df = df[df["account"] == account]

    banners = [b for b in cfg.banner_order if b in set(df["banner_type"])]
    if not banners:
        st.info("No pulls to show.")
        return
    banner_key = f"{k}_vw_banner"
    # opening a game or switching account starts on the first banner (Character Event)
    shown = (k, account)
    if st.session_state.get("vw_shown") != shown or st.session_state.get(banner_key) not in banners:
        st.session_state["vw_shown"] = shown
        st.session_state[banner_key] = banners[0]
    selected = st.session_state[banner_key]

    def choose(name):
        st.session_state[banner_key] = name

    st.markdown('<div class="vw-head">Banners</div>', unsafe_allow_html=True)
    per_row = 3 if len(banners) > 5 else max(len(banners), 4)   # six Star Rail banners make two even rows
    for row in range(0, len(banners), per_row):
        for col, banner in zip(st.columns(per_row), banners[row:row + per_row]):
            s = banner_stats(df[df["banner_type"] == banner])
            hard = cfg.hard_pity.get(banner, cfg.default_hard_pity)
            no_pity = banner == "Beginners"   # limited banner: a running pity means nothing
            p5 = "–" if no_pity else f"{s['pity5']}/{hard}"
            p4 = "–" if no_pity else f"{s['pity4']}/{cfg.hard_pity_4}"
            status = status_label(cfg, df, banner)
            badge = ""
            if status:
                colour = RESULT_COLOURS["Guaranteed"] if status == "Guaranteed" else "#f0c24b"
                badge = f'<span class="vw-badge" style="color:{colour}; border-color:{colour}">{status}</span>'
            col.markdown(
                f'<div class="vw-card{" on" if banner == selected else ""}">'
                f'<div class="title">{banner} {badge}</div>'
                f'<div class="total">{s["total"]:,}<small>{cfg.pull_word.lower()}{"es" if cfg.pull_word.endswith("sh") else "s"}</small></div>'
                f'<div class="vw-line"><span class="vw-5">★5 pity</span><span class="vw-5">{p5}</span></div>'
                f'<div class="vw-line"><span class="vw-4">★4 pity</span><span class="vw-4">{p4}</span></div></div>',
                unsafe_allow_html=True)
            col.button("Viewing" if banner == selected else "View", key=f"{k}_vw_{banner}", width="stretch",
                       type="primary" if banner == selected else "secondary", on_click=choose, args=(banner,))

    b = df[df["banner_type"] == selected]
    s = banner_stats(b)
    number = lambda v: "-" if v is None else f"{v:.1f}"
    odds = cfg.rateup_chance.get(selected)
    name = f"{odds}/{100 - odds} Win Rate" if odds else "Rate-up Win Rate"
    st.markdown(f'<div class="vw-head">{html.escape(selected)} · Statistics</div>', unsafe_allow_html=True)
    st.markdown('<div class="vw-stats">' + "".join([
        stat(f"Lifetime {cfg.pull_word}es" if cfg.pull_word.endswith("sh") else f"Lifetime {cfg.pull_word}s",
             f"{s['total']:,}", f"{s['total'] * cfg.pull_cost:,} {cfg.currency}"),
        stat("★ 5 Luck", number(s["avg5"]), "Average pulls for a 5★", "vw-5"),
        stat("★ 4 Luck", number(s["avg4"]), "Average pulls for a 4★", "vw-4"),
        stat(name, "-" if s["win_rate"] is None else f"{s['win_rate']:.1f}%", "Guarantees not counted"),
        stat("Longest Win Streak", s["win_streak"] if odds else "-", "Most 5★ wins in a row"),
        stat("Longest Loss Streak", s["loss_streak"] if odds else "-", "Most 5★ losses in a row"),
    ]) + "</div>", unsafe_allow_html=True)

    st.markdown('<div class="vw-head">History</div>', unsafe_allow_html=True)
    c1, c2, c3 = st.columns([2, 1.2, 1])
    stars = c1.pills("Rarity", [3, 4, 5], selection_mode="multi", default=[5], format_func=lambda n: f"★ {n}",
                     key=f"{k}_vw_stars")
    order = c2.selectbox("Order", ["Newest", "Oldest"], key=f"{k}_vw_order")
    layout = c3.segmented_control("View", ["Grid", "List"], default="Grid", key=f"{k}_vw_layout")
    query = st.text_input("Search", placeholder=f"Search {cfg.pull_word.lower()} by name…", key=f"{k}_vw_query",
                          label_visibility="collapsed")

    view = b[b["rarity"].isin(stars or [3, 4, 5])]
    if query:
        view = view[view["item_name"].astype(str).str.contains(query, case=False, regex=False)]
    view = view.sort_values("pull_number", ascending=order == "Oldest")
    if view.empty:
        st.info("No pulls match this filter.")
        return

    pages = math.ceil(len(view) / PAGE_SIZE)
    page_key = f"{k}_vw_page_{account}_{selected}_{stars}_{order}_{query}"
    page = min(st.session_state.get(page_key, 1), pages)
    part = view.iloc[(page - 1) * PAGE_SIZE: page * PAGE_SIZE]
    soft, hard = pity_limits(cfg, selected)
    st.markdown(legend_html(results=layout == "List"), unsafe_allow_html=True)
    st.caption(f"Showing {(page - 1) * PAGE_SIZE + 1:,} – {(page - 1) * PAGE_SIZE + len(part):,} of {len(view):,}")

    if layout == "List":
        table = part[["pull_number", "item_name", "rarity", "pity", "win_50_50", "datetime"]].copy()
        table.insert(1, "icon", [icon_url(k, r.item_category, r.item_id, r.item_name) for r in part.itertuples()])
        st.dataframe(list_styler(table, soft, hard), hide_index=True, width="stretch", row_height=44, column_config={
            "pull_number": "No.", "icon": st.column_config.ImageColumn("Icon"), "item_name": "Name",
            "rarity": "Rarity", "pity": "Pity", "win_50_50": "50/50",
            "datetime": st.column_config.DatetimeColumn("Time", format="DD MMM YYYY HH:mm")})
    else:
        st.markdown('<div class="vw-grid">' + "".join(tile_html(r, k, soft, hard) for r in part.itertuples()) + "</div>",
                    unsafe_allow_html=True)
    if pages > 1:
        st.number_input(f"Page (of {pages})", 1, pages, step=1, key=page_key)

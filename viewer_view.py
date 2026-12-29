"""Dashboard page: wish / warp viewer, laid out like the stardb.gg viewer.

Banner cards -> statistics of the chosen banner -> icon grid (or list) of its pulls.
Item names and dates come from the clean CSV; icons are loaded by the browser from public repositories.
"""
import html
import math
import re

import pandas as pd
import streamlit as st

PAGE_SIZE = 100
PAIMON = "https://raw.githubusercontent.com/MadeBaruna/paimon-moe/main/static/images"
STARRAIL = "https://raw.githubusercontent.com/Mar-7th/StarRailRes/master/icon"
RESULT_TEXT = {"Win": "Won", "Lose": "Lost", "Guaranteed": "Guaranteed"}

CSS = """
<style>
.st-key-viewer_root { max-width:1050px; margin:0 auto; }
.vw-card { background:#121e2f; border:1px solid #24364d; border-radius:9px; padding:0.7rem 0.85rem; }
.vw-card.on { border-color:#f0a742; box-shadow:0 0 0 1px #f0a742; }
.vw-line { display:flex; justify-content:space-between; gap:0.5rem; font-size:0.84rem; line-height:1.75; }
.vw-line.head { font-weight:750; font-size:0.9rem; }
.vw-5 { color:#f0c24b; } .vw-4 { color:#b79af0; }
.vw-stats { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:0.5rem; margin:0.4rem 0 0.8rem; }
.vw-stat { display:flex; justify-content:space-between; align-items:center; gap:0.6rem; background:#121e2f;
           border:1px solid #24364d; border-radius:8px; padding:0.6rem 0.85rem; }
.vw-stat b { font-size:0.85rem; display:block; }
.vw-stat small { color:#8fa3bb; font-size:0.7rem; }
.vw-stat > span { font-size:1.05rem; font-weight:700; }
.vw-grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(76px,1fr)); gap:0.6rem; margin:0.4rem 0 0.8rem; }
.vw-item { --c:#55c2b2; position:relative; aspect-ratio:1; border:2px solid var(--c); border-radius:7px;
           background:#16253a; overflow:hidden; }
.vw-item.r5 { border-bottom:5px solid #f0c24b; } .vw-item.r4 { border-bottom:5px solid #b79af0; }
.vw-item.r3 { border-bottom:5px solid #6c8ebf; }
.vw-item .art { position:absolute; inset:0; width:100%; height:100%; object-fit:cover; color:#d5deea; font-size:0.66rem; text-align:center; }
.vw-item span { position:absolute; background:var(--c); color:#0b1220; font-size:0.66rem; font-weight:800;
                line-height:1; padding:0.14rem 0.28rem; z-index:2; }
.vw-item .pity { top:0; left:0; border-radius:0 0 5px 0; }
.vw-item .no { bottom:0; right:0; border-radius:5px 0 0 0; }
.vw-low { --c:#6fe3a5 !important; } .vw-mid { --c:#f5d34f !important; } .vw-high { --c:#f2645e !important; }
</style>
"""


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


def pity_class(pity, hard: int) -> str:
    if pd.isna(pity):
        return ""
    share = pity / hard
    return "vw-low" if share <= 0.35 else "vw-mid" if share <= 0.7 else "vw-high"


def tile_html(r, game: str, hard: int) -> str:
    result = RESULT_TEXT.get(r.win_50_50)
    tip = f"{r.item_name} · {r.datetime:%d %b %Y}" + (f" · {result}" if result else "")
    colour = pity_class(r.pity, hard if r.rarity == 5 else 10)
    url = icon_url(game, r.item_category, r.item_id, r.item_name)
    pity = "" if pd.isna(r.pity) else f'<span class="pity">{int(r.pity)}</span>'
    # alt text shows the name only when the icon can not be loaded
    return (f'<div class="vw-item r{r.rarity} {colour}" title="{html.escape(tip)}">'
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
    accounts = df["account"].unique().tolist()
    if len(accounts) > 1:
        account = st.selectbox("Account", accounts, key=f"{k}_vw_account")
    else:
        account = accounts[0]
    df = df[df["account"] == account]

    banners = [b for b in cfg.banner_order if b in set(df["banner_type"])]
    banner_key = f"{k}_vw_banner"
    if st.session_state.get(banner_key) not in banners:
        st.session_state[banner_key] = banners[0]
    selected = st.session_state[banner_key]

    def choose(name):
        st.session_state[banner_key] = name

    for row in range(0, len(banners), 3):
        for col, banner in zip(st.columns(3), banners[row:row + 3]):
            s = banner_stats(df[df["banner_type"] == banner])
            hard = cfg.hard_pity.get(banner, cfg.default_hard_pity)
            no_pity = banner == "Beginners"   # limited banner: a running pity means nothing
            p5 = "–" if no_pity else f"{s['pity5']}/{hard}"
            p4 = "–" if no_pity else f"{s['pity4']}/{cfg.hard_pity_4}"
            col.markdown(
                f'<div class="vw-card{" on" if banner == selected else ""}">'
                f'<div class="vw-line head"><span>{banner}</span><span>{s["total"]:,}</span></div>'
                f'<div class="vw-line"><span class="vw-5">★ 5 Pity</span><span class="vw-5">{p5}</span></div>'
                f'<div class="vw-line"><span class="vw-4">★ 4 Pity</span><span class="vw-4">{p4}</span></div></div>',
                unsafe_allow_html=True)
            col.button("Viewing" if banner == selected else "View", key=f"{k}_vw_{banner}", width="stretch",
                       type="primary" if banner == selected else "secondary", on_click=choose, args=(banner,))

    b = df[df["banner_type"] == selected]
    s = banner_stats(b)
    number = lambda v: "-" if v is None else f"{v:.1f}"
    odds = cfg.rateup_chance.get(selected)
    name = f"{odds}/{100 - odds} Win Rate" if odds else "Rate-up Win Rate"
    st.markdown('<div class="vw-stats">' + "".join([
        stat(f"Lifetime {cfg.pull_word}es" if cfg.pull_word.endswith("sh") else f"Lifetime {cfg.pull_word}s",
             f"{s['total']:,}", f"{s['total'] * cfg.pull_cost:,} {cfg.currency}"),
        stat("★ 5 Luck", number(s["avg5"]), "Average pulls for a 5★", "vw-5"),
        stat("★ 4 Luck", number(s["avg4"]), "Average pulls for a 4★", "vw-4"),
        stat(name, "-" if s["win_rate"] is None else f"{s['win_rate']:.1f}%", "Guarantees not counted"),
        stat("Longest Win Streak", s["win_streak"] if odds else "-", "Most 5★ wins in a row"),
        stat("Longest Loss Streak", s["loss_streak"] if odds else "-", "Most 5★ losses in a row"),
    ]) + "</div>", unsafe_allow_html=True)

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
    st.caption(f"Showing {(page - 1) * PAGE_SIZE + 1:,} – {(page - 1) * PAGE_SIZE + len(part):,} of {len(view):,}")

    if layout == "List":
        table = part[["pull_number", "item_name", "rarity", "pity", "win_50_50", "datetime"]].copy()
        table.insert(1, "icon", [icon_url(k, r.item_category, r.item_id, r.item_name) for r in part.itertuples()])
        st.dataframe(table, hide_index=True, row_height=44, column_config={
            "pull_number": "No.", "icon": st.column_config.ImageColumn("Icon"), "item_name": "Name",
            "rarity": "★", "pity": "Pity", "win_50_50": "50/50",
            "datetime": st.column_config.DatetimeColumn("Time", format="DD MMM YYYY HH:mm")})
    else:
        hard = cfg.hard_pity.get(selected, cfg.default_hard_pity)
        st.markdown('<div class="vw-grid">' + "".join(tile_html(r, k, hard) for r in part.itertuples()) + "</div>",
                    unsafe_allow_html=True)
    if pages > 1:
        st.number_input(f"Page (of {pages})", 1, pages, step=1, key=page_key)

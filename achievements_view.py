"""Dashboard page: achievement tracker from data/achievements_<game>.csv.

Layout follows the stardb.gg tracker: filter panel, search, one card per achievement, paging.
"""
import html
import math
import re

import pandas as pd
import streamlit as st

from analytics.accounts import ordered_accounts, uid_names
from pipeline.achievements import csv_path

PAGE_SIZE = 15
ALL = "All"

CSS = """
<style>
.st-key-ach_page_root { max-width:900px; margin:0 auto; }
.ach-totals { color:#9a9fa8; font-size:0.82rem; line-height:1.7; padding-bottom:1rem; }
.ach-totals b { color:#efefef; }
.ach-card { display:flex; justify-content:space-between; align-items:flex-start; gap:1rem;
            padding:0.8rem 1rem; margin-bottom:0.45rem; background:#1a1d21; border:1px solid #2d3238;
            border-radius:8px; }
.ach-title { font-weight:700; font-size:0.9rem; line-height:1.4; }
.ach-desc { color:#9a9fa8; font-size:0.78rem; line-height:1.5; margin:0.15rem 0 0.55rem; }
.ach-chips { display:flex; flex-wrap:wrap; gap:0.35rem; }
.ach-chips span { border:1px solid #3a4048; border-radius:999px; padding:0.05rem 0.6rem;
                  font-size:0.68rem; font-weight:650; color:#c7c9cd; }
.ach-chips .ach-reward { color:#d28e05; }
.ach-check { flex:none; width:1.25rem; height:1.25rem; border:1px solid #454c55; border-radius:5px;
             display:flex; align-items:center; justify-content:center; font-size:0.8rem; font-weight:800; }
.ach-check.on { background:#338ced; border-color:#338ced; color:#111315; }
</style>
"""


def clean(text) -> str:
    """Plain, HTML-safe text: game markup like <unbreak> or <color=..> is removed."""
    if pd.isna(text):
        return ""
    text = re.sub(r"</?[A-Za-z][^>]*>", "", str(text)).replace("\\n", " ")
    # the cards are rendered as markdown: these characters must not start formatting
    return re.sub(r"[$*_`~\[\]\\#|]", lambda m: f"&#{ord(m.group())};", html.escape(text, quote=False))


def card_html(r, currency: str) -> str:
    chips = []
    if r.hidden is True:
        chips.append("<span>Hidden</span>")
    if pd.notna(r.reward):
        chips.append(f'<span class="ach-reward">{int(r.reward)} {currency}</span>')
    if pd.notna(r.version):
        chips.append(f"<span>V{clean(r.version)}</span>")
    chips.append(f"<span>{clean(r.category)}</span>")
    check = '<div class="ach-check on">✓</div>' if r.done else '<div class="ach-check"></div>'
    return (f'<div class="ach-card"><div><div class="ach-title">{clean(r.name)}</div>'
            f'<div class="ach-desc">{clean(r.desc)}</div><div class="ach-chips">{"".join(chips)}</div></div>'
            f"{check}</div>")


def page_window(page: int, pages: int) -> list:
    """Up to five page numbers around the current one."""
    start = max(1, min(page - 2, pages - 4))
    return list(range(start, min(start + 4, pages) + 1))


def pager(state_key: str, page: int, pages: int, place: str):
    if pages < 2:
        return

    def go(n):
        st.session_state[state_key] = n

    with st.container(horizontal=True, gap="small", key=f"ach_pager_{place}"):
        st.button("‹", key=f"{place}_prev", disabled=page == 1, on_click=go, args=(page - 1,))
        for n in page_window(page, pages):
            st.button(str(n), key=f"{place}_{n}", type="primary" if n == page else "secondary",
                      on_click=go, args=(n,))
        st.button("›", key=f"{place}_next", disabled=page == pages, on_click=go, args=(page + 1,))
        st.button("Last", key=f"{place}_last", disabled=page == pages, on_click=go, args=(pages,))


def render_achievements(cfg):
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="ach_page_root"):
        _render(cfg)


def _render(cfg):
    k = cfg.key.lower()
    path = csv_path(k)
    st.subheader(f"{cfg.title} · Achievements")
    if not path.exists():
        st.warning(f"{path.name} not found. Run: python -m pipeline all --no-sync")
        return
    df = pd.read_csv(path, dtype={"version": str})
    names = uid_names(df)
    accounts, default = ordered_accounts(df)
    if len(accounts) > 1:
        df = df[df["account"] == st.selectbox("Account (UID)", accounts, index=default, format_func=names.get,
                                              key=f"{k}_ach_account")]
    currency = cfg.currency
    has_version = df["version"].notna().any()
    has_hidden = df["hidden"].notna().any()

    left = (~df["done"]).groupby(df["category"], sort=False).sum()

    def series_label(name):
        if name == ALL:
            return ALL
        return f"{name} ({int(left[name])} left)" if left[name] else f"{name} ✓"

    with st.container(border=True):
        cols = st.columns(3)
        series = cols[0].selectbox("Series", [ALL] + left.index.tolist(), format_func=series_label,
                                   key=f"{k}_ach_series")
        completion = cols[1].selectbox("Completion", ["Incomplete", "Completed", ALL], key=f"{k}_ach_done")
        orders = ["Default", "Title A–Z", "Highest reward"] + (["Newest version"] if has_version else [])
        order = cols[2].selectbox("Order", orders, key=f"{k}_ach_order")
        versions, hidden = [], ALL
        if has_version:
            options = sorted(df["version"].dropna().unique(), key=_version_key, reverse=True)
            versions = st.multiselect("Version", options, placeholder="All versions", key=f"{k}_ach_version")
        if has_hidden:
            hidden = st.columns(3)[0].selectbox("Hidden", [ALL, "Hidden", "Not hidden"], key=f"{k}_ach_hidden")
        st.markdown(
            f'<div class="ach-totals">Collected <b>{int(df.loc[df["done"], "reward"].sum()):,}</b> / '
            f'{int(df["reward"].sum()):,} {currency}<br>Completed <b>{int(df["done"].sum()):,}</b> / '
            f"{len(df):,} achievements</div>", unsafe_allow_html=True)

    query = st.text_input("Search", placeholder="Search achievements…", key=f"{k}_ach_query",
                          label_visibility="collapsed")

    view = df
    if series != ALL:
        view = view[view["category"] == series]
    if completion != ALL:
        view = view[view["done"] == (completion == "Completed")]
    if versions:
        view = view[view["version"].isin(versions)]
    if hidden != ALL:
        view = view[view["hidden"].eq(hidden == "Hidden")]
    if query:
        text = view["name"].fillna("") + " " + view["desc"].fillna("")
        view = view[text.str.contains(query, case=False, regex=False)]
    if order == "Title A–Z":
        view = view.sort_values("name", key=lambda s: s.str.lower(), kind="stable")
    elif order == "Highest reward":
        view = view.sort_values("reward", ascending=False, kind="stable")
    elif order == "Newest version":
        view = view.sort_values("version", key=lambda s: s.map(_version_key), ascending=False, kind="stable")

    if view.empty:
        st.info("No achievements match this filter.")
        return

    pages = math.ceil(len(view) / PAGE_SIZE)
    # a new filter starts on page 1
    state_key = f"{k}_ach_page_{series}_{completion}_{order}_{versions}_{hidden}_{query}"
    page = min(st.session_state.get(state_key, 1), pages)
    start = (page - 1) * PAGE_SIZE
    st.caption(f"Showing {start + 1:,} – {min(start + PAGE_SIZE, len(view)):,} of {len(view):,} achievements")
    pager(state_key, page, pages, "top")
    st.markdown("".join(card_html(r, currency) for r in view.iloc[start:start + PAGE_SIZE].itertuples(index=False)),
                unsafe_allow_html=True)
    pager(state_key, page, pages, "bottom")
    st.download_button("⬇ CSV", view.to_csv(index=False), f"{k}_achievements.csv", "text/csv", key=f"{k}_ach_dl")


def _version_key(v) -> tuple:
    """'5.10' sorts after '5.9'; a missing version sorts first."""
    return tuple(int(x) for x in re.findall(r"\d+", str(v))) if pd.notna(v) else ()

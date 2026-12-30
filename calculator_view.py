"""Dashboard page: chance of getting a rate-up item with the saved currency."""
import plotly.graph_objects as go
import streamlit as st

from analytics.accounts import ordered_accounts, uid_names
from analytics.data_loader import load_data
from analytics.metrics import current_pity
from pipeline import calculator


def render_calculator(cfg, path):
    k = cfg.key.lower()
    st.subheader(f"{cfg.title} · Pull Calculator")

    history, account = None, "none"
    if path.exists():
        df = load_data(path, cfg.key)
        if not df.empty:
            names = uid_names(df)
            accounts, default = ordered_accounts(df)
            account = st.selectbox("Account (UID)", accounts, index=default, format_func=names.get,
                                   key=f"{k}_calc_account")
            history = df[df["account"] == account]
    if history is None:
        st.info("No pull history found: enter pity and guarantee by hand.")

    banner = st.selectbox("Banner", calculator.banners(cfg), key=f"{k}_calc_banner")
    hard = cfg.hard_pity[banner]
    pity, state = 0, False
    if history is not None:
        pity = current_pity(history, banner, 5) or 0
        state = calculator.guarantee_state(history, banner)

    c1, c2, c3 = st.columns(3)
    currency = c1.number_input(cfg.currency, min_value=0, value=0, step=cfg.pull_cost, key=f"{k}_calc_currency")
    tickets = c2.number_input("Pull tickets", min_value=0, value=0, step=1, key=f"{k}_calc_tickets")
    copies = c3.number_input("Copies wanted", min_value=1, max_value=7, value=1, step=1, key=f"{k}_calc_copies")
    # keys carry account and banner, so the defaults follow the selection
    c4, c5 = st.columns(2)
    pity = c4.number_input("Current 5★ pity", min_value=0, max_value=hard - 1, value=min(int(pity), hard - 1),
                           key=f"{k}_calc_pity_{account}_{banner}")
    guaranteed = c5.checkbox("Next rate-up 5★ is guaranteed", value=bool(state),
                             key=f"{k}_calc_guar_{account}_{banner}")
    if state is None:
        st.warning("The guarantee status could not be read from the history. Check it in the game.")

    pulls = int(currency) // cfg.pull_cost + int(tickets)
    curve = calculator.odds_curve(cfg, banner, int(copies), int(pity), guaranteed)
    chance = float(curve[min(pulls, len(curve) - 1)])

    m1, m2 = st.columns(2)
    m1.metric("Pulls available", f"{pulls:,}")
    m2.metric("Chance of success", f"{chance * 100:.1f}%")

    rows = []
    for label, level in (("50%", 0.5), ("90%", 0.9), ("Certain", 1.0)):
        need = (calculator.worst_case(cfg, banner, int(copies), int(pity), guaranteed) if level == 1.0
                else calculator.pulls_for(curve, level))
        short = max(need - pulls, 0)
        rows.append({"Target": label, "Pulls needed": need, "Pulls short": short,
                     f"{cfg.currency} short": max(need * cfg.pull_cost - int(currency) - int(tickets) * cfg.pull_cost, 0)})
    st.dataframe(rows, hide_index=True)

    fig = go.Figure(go.Scatter(x=list(range(len(curve))), y=curve * 100, mode="lines",
                               hovertemplate="%{x} pulls: %{y:.1f}%<extra></extra>"))
    fig.add_vline(x=pulls, line_dash="dash", annotation_text="you")
    fig.update_layout(height=320, margin=dict(l=10, r=10, t=30, b=10),
                      xaxis_title="Pulls", yaxis_title="Chance (%)")
    st.plotly_chart(fig, key=f"{k}_calc_chart")

    note = "Estimate from community soft-pity values, not official rates."
    if cfg.key == "GI" and banner == "Weapon Event":
        note += " Assumes Epitomized Path is set on the wanted weapon; check its status in the game."
    if cfg.key == "GI" and banner == "Character Event":
        note += " Capturing Radiance is not included."
    st.caption(note)

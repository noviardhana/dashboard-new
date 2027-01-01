"""Textual interpretation helpers for dashboard sections and charts.

Every description states WHAT is measured, HOW it is estimated and HOW to read it, in neutral
statistical language. Wording must stay in sync with the estimators in dashboard.py:

    * Chance per Pull - discrete hazard per pull with right-censoring and Wilson 95% intervals
    * Pity CDF      - Kaplan-Meier estimate (unfinished streak is censored, not dropped)
    * Pity Trend    - moving average with a +/- 2 standard-error band around the expected value
    * Luck Score    - 60% pity efficiency + 40% rate-up win luck, 50 = as expected
"""
import html

import streamlit as st

# ----------------------------------------------------------------------------
# Section-level descriptions (shown next to each section title)
# ----------------------------------------------------------------------------
SECTION_MEANINGS = {
    "Totals & Progress": "How many pulls each account has made and how they split into 3★, 4★ and 5★.",
    "Monthly Activity": "When you pulled: monthly volume by banner, with the 5★ and 4★ obtained.",
    "Period Recap": "One row per month or year: pulls, results and luck.",
    "5★ Pity Spread": "How many pulls each 5★ took to land, per banner.",
    "Chance per Pull": "The observed chance of a 5★ on a pull, given none so far: where soft pity takes effect.",
    "5★ Timeline": "Every 5★ in date order, with the pity it took and its 50-50 outcome.",
    "4★ Pity Spread": "How many pulls each 4★ took to land, per banner.",
    "Luck Score": "One number for overall luck: 60% pity efficiency, 40% rate-up wins. 50 means as expected.",
    "50-50 Results": "How often you won, lost or were guaranteed the rate-up item.",
    "Banner Comparison": "Average pity and rate-up win rate of each banner against the expected value.",
    "Actual vs Expected 5★": "Your running 5★ count against the count the official rates predict.",
    "Pity Trend": "Moving average of your recent 5★ pity: is it improving or getting worse?",
    "Full History": "Every 5★ and 4★ pull, newest first, with filters.",
}


def section_meaning(title: str, fallback: str = "") -> str:
    if title in SECTION_MEANINGS:
        return SECTION_MEANINGS[title]
    if title.startswith("Most Obtained"):
        return "The characters and gear you received most often."
    if title.startswith("Recent 5★"):
        return "The latest 5★ on each banner, with pity and 50-50 outcome."
    return fallback


def section_header(title: str, subtitle: str = ""):
    meaning = section_meaning(title, subtitle)
    sub = f'<span class="gx-section-subtitle">{html.escape(meaning)}</span>' if meaning else ""
    st.markdown(
        f'<div class="gx-section"><span class="gx-section-title">{html.escape(title)}</span>{sub}</div>',
        unsafe_allow_html=True,
    )


# ----------------------------------------------------------------------------
# Chart-level descriptions (shown under each chart)
# ----------------------------------------------------------------------------
CHART_MEANINGS = {
    "total_pull":
        "Donut of the share of 3★, 4★ and 5★ results across all pulls in the selection.",
    "total_progress":
        "Cumulative number of pulls over time, one line per account, with a marker on every 5★.",
    "timeline":
        "Number of pulls per calendar month, stacked by banner; the label above each bar is the monthly total.",
    "timeline_5star":
        "Number of 5★ obtained per calendar month, stacked by banner; the label above each bar is the monthly total.",
    "timeline_4star":
        "Number of 4★ obtained per calendar month, stacked by banner; the label above each bar is the monthly total.",
    "pity_cdf":
        "Kaplan-Meier estimate of the cumulative share of 5★ obtained by each pity level. The unfinished streak is "
        "treated as right-censored rather than discarded; a steeper curve indicates 5★ arriving at more consistent, "
        "earlier pity.",
    "pity_timeline":
        "Each point is one 5★: the X-axis is the date and the Y-axis the pity at which it was obtained; colour "
        "encodes the 50-50 outcome.",
    "exp_cum":
        "Cumulative observed 5★ count (solid) against the cumulative expectation, i.e. the sum of the consolidated "
        "per-pull rate over all pulls (dashed).",
    "exp_gap":
        "Observed minus expected cumulative 5★. Positive values mean more 5★ than expected at that date; deviations "
        "of a few 5★ in either direction are within ordinary sampling variability.",
    "rolling":
        "Dots are the pity of each 5★; the line is the moving average over the last N 5★. The dotted line is the "
        "expected pulls per 5★ (1 ÷ consolidated rate) and the shaded band is the expected value ±2 standard errors, "
        "so a line outside the band indicates a notable deviation.",
    "wl_stack":
        "Counts of rate-up outcomes (Win, Lose, Guaranteed) for each banner and rarity.",
    "wl_rate":
        "Proportion of Wins among decisive outcomes (Win and Lose only; Guaranteed excluded). The marker is the "
        "expected rate-up probability; bars with a small n are faded because the proportion is unstable.",
    "luck":
        "Pity efficiency, rate-up win luck and the composite Luck Score per account; 50 is the neutral value and "
        "scores based on few 5★ are flagged as a small sample.",
    "banner_total":
        "Total number of pulls recorded on each banner, showing how activity is distributed.",
    "banner_eff":
        "Mean pity of the 5★ obtained on each banner (lower is better). The unfinished streak is excluded and the "
        "marker is the expected pulls per 5★ (1 ÷ consolidated rate).",
    "banner_wr":
        "Proportion of Wins among decisive 5★ rate-up outcomes per banner; the marker is the expected rate-up "
        "probability and faded bars have a small n.",
}


def chart_meaning(name: str) -> str:
    if name in CHART_MEANINGS:
        return CHART_MEANINGS[name]
    if name.startswith("pity4_"):
        return ("Empirical distribution of the pity at which each 4★ was obtained on this banner (one bar per pull); "
                "the dashed line is the mean and a tall bar at the guarantee pull reflects 4★ obtained through the guarantee.")
    if name.startswith("pity_"):
        return ("Empirical distribution of the pity at which each 5★ was obtained on this banner: histogram (5 pulls per bar) "
                "with a kernel density curve; the dashed line is the mean, the dotted line the hard pity.")
    if name.startswith("hazard_"):
        return ("Estimated probability of a 5★ on a pull given none yet (events ÷ pulls at risk), per bucket of pulls, "
                "with 95% Wilson intervals. The unfinished streak counts as at risk; faded bars have a small at-risk "
                "sample and the hard-pity pull is excluded because it is a guarantee.")
    if name.startswith("top_"):
        return "Frequency of the most commonly obtained items; bar length is the count and colour encodes rarity."
    return "Summary of the data matching the account, banner and date filters above."
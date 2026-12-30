<div align="center">

# 🎲 Gacha Analytics

### Genshin Impact & Honkai: Star Rail

Analytics, an interactive dashboard and an optional auto-updating Google Sheet built from your gacha history.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Charts-Plotly-3F4F75?logo=plotly&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

**🔗 Live app: [novi-dashboard-hoyo.streamlit.app](https://novi-dashboard-hoyo.streamlit.app/)**

[Features](#-features) · [Changelog](#-changelog) · [Quick Start](#-quick-start) · [Outputs](#-outputs) · [Automation](#-automation-github-actions) · [Troubleshooting](#-troubleshooting)

</div>

---

| Game | Source | Accounts |
|---|---|---|
| Genshin Impact | [StarDB](https://stardb.gg) export (JSON) | One per UID |
| Honkai: Star Rail | the same file | One per UID |

<details>
<summary><b>Full table of contents</b></summary>

- [Features](#-features)
- [Changelog](#-changelog)
- [Quick Start](#-quick-start)
- [Project Structure](#-project-structure)
- [Outputs](#-outputs)
- [Automation](#-automation-github-actions)
- [Google Sheets Sync](#-google-sheets-sync-optional)
- [Testing](#-testing)
- [Security & Privacy](#-security--privacy)
- [Troubleshooting](#-troubleshooting)
- [Credits](#-credits)

</details>

## ✨ Features

| Feature | Description |
|---|---|
| **Viewer** (Streamlit, default page) | Banner cards, statistics and the icon grid or list of every pull, colour-coded by pity and 50/50 result |
| **Analytics** (Streamlit) | Filters (account, banners, date range), KPIs, executive summary or account comparison, donut, dumbbell and gauge charts, CSV export |
| **Achievements** (Streamlit) | Progress per series with filters and search |
| **Reports** | PNG and CSV files per game in `outputs/` |
| **Google Sheets** (optional) | One tab per account (`GI - <uid>`, `HSR - <uid>`), one table per banner |
| **CI** | GitHub Actions rebuilds data and outputs when a new export is pushed |

## 📝 Changelog

### 2026-12-30

**Added: Genshin Chronicled Wish**

| Area | Behaviour |
|---|---|
| Data | `chronicled` pulls from the StarDB export are kept (before, they were skipped with a warning) |
| Pity | 90 hard pity, counted apart from all other banners and carried over between Chronicled Wishes |
| Luck Score | Pity luck only, using a 1.6% consolidated 5★ rate (assumed equal to Character Event) |
| 50/50 | Not judged: the export does not say which item was chosen in Chronicled Path |
| Display | Own banner in the Viewer, Analytics and PNG reports when it has pulls; own table in Google Sheets |

**Changed: Google Sheets tab names**

Star Rail tabs are now `HSR - <uid>`, like `GI - <uid>`. Existing `HSR - <account>` tabs are renamed on the next sync, matched by the UID in cell B2. `--tab-name account` restores account names for both games (`--gi-tab-name` still works).

**Fixed**

| Area | Fix |
|---|---|
| Analytics | Pity meters now follow the banner filter |
| Viewer | An item without a rarity no longer breaks the rarity styling of the other icons |
| CI | A change to `viewer_view.py` now triggers the workflow |
| Chart help | Corrected the texts of the rarity donut and the cumulative pulls chart |

## 🚀 Quick Start

**1. Install dependencies**

```bash
pip install -r requirements.txt
```

**2. Export your data** from StarDB and save it in `data/` as `stardb-export-DD-MM-YYYY.json` (one file holds both games). If a UID appears in several files, the newest file wins.

**3. Run the pipeline** from the project root:

```bash
python -m pipeline all --no-sync          # fetch -> preprocess -> analytics
streamlit run dashboard.py                # http://localhost:8501
```

### Pipeline commands

| Command | Effect |
|---|---|
| `python -m pipeline all` | All stages, including Google Sheets sync when credentials exist |
| `python -m pipeline all --dry-run` | Print what would run |
| `python -m pipeline preprocess --games gi` | One stage (`fetch`, `preprocess`, `analytics`, `sync`) and/or one game |

The console output of each run is also saved to `outputs/pipeline_log.txt` (the next run overwrites it; it can contain your UIDs).

Games are detected from the files in `data/`. CI runs the Python version in `runtime.txt` (3.13).

## 📁 Project Structure

<details>
<summary><b>Show file tree</b></summary>

```
.
├── dashboard.py              # Streamlit app: navigation and the Analytics page
├── viewer_view.py            # dashboard page: wish / warp viewer
├── achievements_view.py      # dashboard page: achievements
├── charts.py                 # reusable Plotly chart helpers
├── components.py             # reusable HTML/UI helpers (KPI cards, badges)
├── insights.py               # "what it shows" texts for sections and charts
├── analytics/                # UI-independent data layer used by the dashboard
│   ├── __init__.py
│   ├── accounts.py           # account labels (UID), order and default
│   ├── data_loader.py        # CSV loading, normalization, integrity checks
│   ├── filters.py            # account / banner / date filters
│   └── metrics.py            # current pity, rate-up stats, summary stats
├── pipeline/                 # data and analytics scripts
│   ├── __init__.py
│   ├── achievements.py       # achievement data and the 09 report
│   ├── __main__.py           # `python -m pipeline ...`
│   ├── config.py             # pity rules, banners, colours, paths, timezone
│   ├── luck.py               # Luck Score formula
│   ├── utils.py              # logging, lookup download/validation, UID masking
│   ├── stardb.py             # StarDB export reader
│   ├── fetch_lookup.py       # item names / rarity and banner lists (--game gi|hsr)
│   ├── preprocess.py         # StarDB export -> clean CSV         (--game gi|hsr)
│   ├── analytics_core.py     # clean CSV -> outputs/           (--game gi|hsr)
│   └── sync_gsheet.py        # clean CSV -> Google Sheet (optional)
├── tests/                    # pytest suite, smoke_dashboard.py
├── data/                     # exports, lookups, clean CSVs
├── outputs/                  # generated charts and tables (gi/, hsr/)
├── credentials/              # secret.toml (git-ignored)
├── requirements.txt / requirements-dev.txt
├── pytest.ini                # test paths and import paths
├── runtime.txt               # Python version used by CI
└── .github/workflows/cml.yml
```

</details>

`pipeline/` produces the data and the PNG/CSV reports; `analytics/`, `viewer_view.py`, `achievements_view.py`, `charts.py`, `components.py` and `insights.py` are used only by the dashboard. `pipeline/config.py` is the single source of truth for per-game settings.

### Stage order

```mermaid
flowchart LR
    F[fetch] --> P[preprocess] --> A[analytics] --> S[sync]
```

Each module handles both games; pick one with `--game gi|hsr` (`python -m pipeline` does this for you).

## 🧮 Computed columns

The StarDB export holds only item ids, types and UTC timestamps.

- **Pity** is counted per banner from the first pull in the export.
- **50/50, Genshin** (4★ and 5★): compared with the rate-up items of the banners running at that time (Paimon.moe banner list). Pulls outside every known banner get no result.
- **Chronicled Wish** has no 50/50 result (see [Changelog](#-changelog)).
- **50/50, Star Rail** (estimate). 4★: compared with the rate-up 4★ of the Character / Light Cone banners running at that time ([hsr-warp-banner-history](https://github.com/sorrainee/hsr-warp-banner-history), third-party, GPL-3.0; no list for Collab banners). Known wrong switch times of the list are corrected in `HSR_SWITCH_FIXES` (`pipeline/config.py`). 5★: a 5★ from the standard pool (`HSR_STANDARD_5` in `pipeline/config.py`) is a loss, and from 3.2 so is a Celestial Invitation character (`HSR_INVITATION`) obtained outside its own rate-up banner. Anything else is a win.
- **Time** is converted from UTC to `DEFAULT_TZ`.
- Adventure Rank / World Level are not in the export.

## 🖥️ Dashboard

Pick the game and the page in the sidebar. Accounts are listed by UID, lowest first, and the `main` account is selected by default. With `GACHA_MASK_UID=1`, the Viewer shows the masked UID while Analytics falls back to `main`, `account2`, ….

### Viewer

- One card per banner with the current 5★ / 4★ pity. Character Event is selected when a game or account is opened.
- Statistics of the chosen banner: pulls and currency spent, average pulls per 5★ / 4★, rate-up win rate, longest streaks.
- History as an icon grid or list, with rarity buttons, sort order and search.

| Colour | Pity | 50/50 (list view) |
|---|---|---|
| Green | Low (before soft pity) | Win |
| Orange | Soft pity | – |
| Red | Hard pity | Lose |
| Blue | – | Guaranteed |

Icons are loaded by the browser from Paimon.moe (Genshin) and StarRailRes (Star Rail), so they need an internet connection.

### Analytics

- **Executive summary:** key facts for one account, or a side-by-side table when **All accounts** is selected.
- **Total pulls:** rarity donut and cumulative pulls with a marker on every 5★.
- **Banner performance:** dumbbell charts of your average pity and win rate against the expected values (green = luckier, red = unluckier).
- **Luck Score:** one gauge per account with its two components.
- Further tabs: timeline, pity, hazard rate, 50/50, items and history.

## 🏆 Achievements

The **Achievements** page of the dashboard has filters (series, completion, version for Genshin, hidden for Star Rail, order), search and paging. Genshin data comes from Paimon.moe; Star Rail text from StarRailRes, with series names, Stellar Jade and hidden flags from DimbreathBot/TurnBasedGameData (a large download, about 60 MB). The totals count every achievement, including mutually exclusive ones, so they can be higher than on stardb.gg. Difficulty, completion percentage and Star Rail versions are not available.

## 📊 Outputs

- **Clean data:** `data/data_clean_gi.csv`, `data/data_clean_hsr.csv`
- **Analytics:** `outputs/gi/` and `outputs/hsr/`, mostly as `.csv` + `.png` pairs (the PNG reports name accounts `main`, `account2`, …):

| # | Insight |
|---|---|
| 01 | Total pulls and account progress (donut and cumulative line) |
| 02 | Timeline |
| 03 | 5★ pity distribution |
| 04 | 50/50 win/lose |
| 05 | Top items: one file for characters, one for weapons / light cones, each with 5★ and 4★ |
| 06 | Banner performance (dumbbell: yours vs expected) |
| 07 | Luck Score (gauge) |
| 08 | Radiance check (Genshin only) |
| 09 | Unfinished achievement series: remaining, percentage and Stellar Jade / Primogems left |

### Luck Score

Both components use a 0–100 scale where **50 means exactly as expected**. The formula lives in `pipeline/luck.py` and is shared by the PNG reports and the dashboard.

```text
Luck Score = 0.6 × pity luck + 0.4 × rate-up win luck
```

The score is re-weighted if one component is missing.

- **Pity luck:** per 5★, `50 + 50 × (E − pity) / (E − 1)` limited to 0–100, where `E = 100 / expected_rate_5` of the banner (62.5 for a 1.6% banner). Pull 1 scores 100, pity `E` scores 50. Banners without an `expected_rate_5` entry (Beginners) are not scored.
- **Rate-up win luck:** 0 with no wins, 50 at the banner's official rate-up chance (50% character, 75% weapon / light cone), 100 with every 50/50 won.

| Score | Dashboard label |
|---|---|
| Above 70 | Very lucky |
| 55–70 | Above average |
| 45–55 | About average |
| Below 45 | Below average |

### Banner rules (`pipeline/config.py`)

<details>
<summary><b>Show banner rules</b></summary>

- Genshin Chronicled Wish: hard pity 90, soft pity 74 (community value). Pity carries over between Chronicled Wishes; Fate Points do not and are not tracked.
- `hard_pity` is the official 5★ guarantee. `pull_limit` is the maximum number of pulls a banner allows (Beginners: 20 wishes in Genshin, 50 warps in Star Rail); it is not a pity.
- Banners in `pity_card_banners` get a pity meter; Beginners banners do not.
- Current pity, lifetime pulls and hazard-rate exposure use the full history of the selected account(s); only the historical charts follow the date filter.
- Banner efficiency (dashboard and `06_banner_performance.png`) is the mean pity of the 5★ obtained, so the unfinished streak after the last 5★ is not counted. The dashboard does not rank banners with fewer than 3 5★.
- Banners with a `pull_limit` show that limit in the pity distribution plots and in the Google Sheet summary (`limit 20 pulls`) instead of a hard-pity line.

</details>

### Module options

Modules accept extra options when run directly, for example `python pipeline/preprocess.py --game gi --uid ... --mask-uid`. Timestamps are written in `DEFAULT_TZ` (`pipeline/config.py`, default `Asia/Jakarta`).

## 🤖 Automation (GitHub Actions)

`.github/workflows/cml.yml` runs manually from the **Actions** tab, or when any of these is pushed to `main`:

- A StarDB export (`data/stardb-export*.json`)
- `pipeline/`, `analytics/`, `tests/`
- `dashboard.py`, `viewer_view.py`, `achievements_view.py`, `charts.py`, `components.py`, `insights.py`
- `requirements*.txt`, `pytest.ini`, `runtime.txt`
- The workflow file

**Workflow steps**

1. Install dependencies and run the tests (a failure stops the run before any data changes).
2. `python -m pipeline all --no-sync`: detect exports, fetch lookups, preprocess, analytics.
3. Smoke-test the dashboard (`tests/smoke_dashboard.py`).
4. Commit `data/` and `outputs/` to `main` (`[skip ci]`); the run fails if the push does not succeed.
5. Sync to Google Sheets (optional, key read from the `GCP_SERVICE_ACCOUNT_JSON` secret) and post a report as a commit comment.

Actions are pinned to a commit SHA; update the SHA by hand to upgrade an action.

| Setting | Purpose |
|---|---|
| Secrets `GSHEET_ID`, `GCP_SERVICE_ACCOUNT_JSON` | Enable the Google Sheets sync (skipped without them) |
| Variable `GACHA_MASK_UID=1` | Mask the UIDs in the clean CSVs |

In a private repository the report links to charts instead of embedding them.

### Updating data

```bash
git pull --rebase origin main
# add the new StarDB export to data/
git add data/ && git commit -m "update gacha data" && git push
```

## 📗 Google Sheets Sync (optional)

1. Create a Google Sheet and copy its ID.
2. In Google Cloud, enable the **Google Sheets API** and create a **service account** with a JSON key.
3. Share the Sheet with the service account's `client_email` as **Editor**.
4. Create `credentials/secret.toml` (git-ignored):

```toml
[gsheet]
spreadsheet_id = "<sheet id>"

[gcp_service_account]
# paste the fields of the JSON key here
```

5. Run the sync:

```bash
python pipeline/sync_gsheet.py --preprocess   # raw data -> CSV -> Sheet
python pipeline/sync_gsheet.py --dry-run      # preview, no Google access
```

> **Note:** Existing data is never deleted. A tab is replaced only after the new content is fully written, and skipped if the new export has fewer pulls (`--force` overrides).

## 🧪 Testing

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

<details>
<summary><b>Show test coverage</b></summary>

The suite covers:

- StarDB reading, pity and 50/50 computation
- Luck Score and Radiance model
- Lookup / banner parsing and validation
- UID masking and Google Sheets tab matching
- Game configs and the pipeline runner

</details>

`tests/smoke_dashboard.py` is not collected by pytest; CI runs it as a separate step.

## 🔒 Security & Privacy

> **Warning**
> - Never commit the service-account key; `credentials/` must stay in `.gitignore`.
> - The StarDB export contains your username and UIDs, and the clean CSVs contain the UIDs. Use a private repository. `--mask-uid` / `GACHA_MASK_UID=1` masks only the generated output, not the raw export in `data/`.
> - If a key leaks, delete it in Google Cloud and create a new one.

## 🔧 Troubleshooting

| Issue | Fix |
|---|---|
| "No export found" | Put `stardb-export-DD-MM-YYYY.json` in `data/` |
| `FileNotFoundError` for lookup | Run `python -m pipeline fetch` first |
| Icons are missing in the Viewer | Check the internet connection; a brand-new item may not have an image yet |
| Rows without rarity / name mapping | New item: re-run `python -m pipeline fetch`, then `preprocess` |
| `ModuleNotFoundError: pipeline` / `analytics` | Run `streamlit run dashboard.py` from the project root |
| `git push` rejected | `git pull --rebase origin main`, then push |
| `403` / `SpreadsheetNotFound` | Share the Sheet with `client_email` as Editor and enable the Sheets API |
| Streamlit Cloud "file not found" | Set the app's main file to `dashboard.py` |

## 🙏 Credits

Pull history from [StarDB](https://stardb.gg). Genshin item data from [EnkaNetwork](https://github.com/EnkaNetwork/API-docs), Genshin banners from [Paimon.moe](https://github.com/MadeBaruna/paimon-moe), Star Rail item data from [StarRailRes](https://github.com/Mar-7th/StarRailRes), Star Rail banners from [hsr-warp-banner-history](https://github.com/sorrainee/hsr-warp-banner-history) (GPL-3.0). Genshin Impact and Honkai: Star Rail are trademarks of HoYoverse/miHoYo. This is an independent, unaffiliated project.

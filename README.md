<div align="center">

# Gacha Analytics

**Genshin Impact & Honkai: Star Rail**

Pull history analytics, an interactive dashboard and an optional auto-updating Google Sheet.

![Python](https://img.shields.io/badge/Python-3.13-3776AB?logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Dashboard-Streamlit-FF4B4B?logo=streamlit&logoColor=white)
![Plotly](https://img.shields.io/badge/Charts-Plotly-3F4F75?logo=plotly&logoColor=white)
![CI](https://img.shields.io/badge/CI-GitHub_Actions-2088FF?logo=githubactions&logoColor=white)

**[Open the live app](https://novi-dashboard-hoyo.streamlit.app/)**

</div>

## Contents

- [Features](#features)
- [Quick start](#quick-start)
- [Updating data](#updating-data)
- [Dashboard](#dashboard)
- [Outputs](#outputs)
- [Calculation rules](#calculation-rules)
- [Automation](#automation)
- [Google Sheets sync](#google-sheets-sync)
- [Development](#development)
- [Security and privacy](#security-and-privacy)
- [Troubleshooting](#troubleshooting)
- [Changelog](#changelog)
- [Credits](#credits)

## Features

| Component | Description |
|---|---|
| **Viewer** (default page) | Banner cards, statistics and every pull as an icon grid or list |
| **Analytics** | Filters, KPIs, account comparison, monthly/yearly recap, charts and CSV export |
| **Calculator** | Chance of getting a rate-up item with your saved currency and tickets |
| **Achievements** | Progress per series with filters and search |
| **Reports** | PNG and CSV files per game in `outputs/` |
| **Google Sheets** (optional) | One tab per account, one table per banner |
| **GitHub Actions** | Rebuilds data and reports when a new export is pushed |

Both games are read from a single [StarDB](https://stardb.gg) export (JSON). Each UID is treated as one account.

## Quick start

Requires Python 3.13.

1. Install the dependencies:

   ```bash
   pip install -r requirements.txt
   ```

2. Export your data from StarDB and save it as `data/stardb-export-DD-MM-YYYY.json`.

3. Run the pipeline and open the dashboard from the project root:

   ```bash
   python -m pipeline all --no-sync
   streamlit run dashboard.py          # http://localhost:8501
   ```

### Pipeline commands

Stages run in this order: `fetch` → `preprocess` → `analytics` → `sync`.

| Command | Effect |
|---|---|
| `python -m pipeline all` | All stages; sync runs only when credentials exist |
| `python -m pipeline all --no-sync` | All stages except Google Sheets |
| `python -m pipeline all --dry-run` | Print what would run |
| `python -m pipeline preprocess --games gi` | One stage for one game (`gi` or `hsr`) |

- Games are detected from the files in `data/`.
- Each run is logged to `outputs/pipeline_log.txt`, which is overwritten every time and can contain your UIDs.
- Modules accept extra options when run directly, for example `python pipeline/preprocess.py --game gi --uid <uid> --mask-uid`.

## Updating data

```bash
git pull --rebase origin main
# copy the new export into data/
git add data/stardb-export*.json
git commit -m "Update gacha data"
git push
```

- GitHub Actions rebuilds `data/` and `outputs/` and commits them. Pull before your next change.
- Keep older exports that contain accounts missing from newer ones. If a UID appears in several files, the newest file wins.

## Dashboard

Choose the game and page in the sidebar. Accounts are listed by UID, lowest first, and the `main` account is selected by default.

### Viewer

- Current 5★ and 4★ pity per banner, with a **Guaranteed** / **50-50** (75-25) badge.
- Pulls, currency spent, average pity, rate-up win rate and longest streaks.
- Pull history with rarity filter, sorting and search.

| Colour | Pity | 50/50 (list view) |
|---|---|---|
| Green | Before soft pity | Win |
| Orange | Soft pity | – |
| Red | Hard pity | Lose |
| Blue | – | Guaranteed |

Icons load from Paimon.moe and StarRailRes, so an internet connection is required.

### Analytics

| Section | Content |
|---|---|
| Executive summary | Key facts for one account, or a comparison of all accounts |
| Total pulls | Rarity share and cumulative pulls |
| Recap | Pulls, currency, 5★, 4★, pity, win rate and Luck Score per month or year |
| Banner performance | Your average pity and win rate against expected values |
| Luck Score | One gauge per account with both components, for 5★ or 4★ |
| Other tabs | Timeline, pity, hazard rate, 50/50, items and history |

The pity cards also show the **Guaranteed** / **50-50** badge. It comes from the last 5★ of the banner; there is no badge if that pull could not be judged. Star Rail results are estimates.

### Calculator

Pity and guarantee are filled in from your history and can be edited. Enter your currency (160 per pull), tickets and the number of copies to see the success chance, and the pulls and currency needed for 50%, 90% and certain.

| Banner | Base rate | Ramp per pull from soft pity | Wanted item on a non-guaranteed 5★ |
|---|---|---|---|
| Character (both games, Collab) | 0.6% | +6% | 50% |
| Genshin Weapon (Epitomized Path set) | 0.7% | +7% | 37.5% |
| Light Cone (Collab too) | 0.8% | +7% | 75% |

These are community values. Capturing Radiance is not included.

### Achievements

- Filters for series, completion, order, version (Genshin) and hidden (Star Rail).
- Totals include mutually exclusive achievements, so they can be higher than on stardb.gg.
- Difficulty, completion percentage and Star Rail versions are not available.
- Fetching Star Rail achievement data downloads about 60 MB.

## Outputs

- **Clean data:** `data/data_clean_gi.csv`, `data/data_clean_hsr.csv`
- **Reports:** `outputs/gi/`, `outputs/hsr/`. PNG reports name accounts `main`, `account2`, and so on.

| No. | Report |
|---|---|
| 01 | Total pulls and account progress |
| 02 | Timeline |
| 03 | 5★ pity distribution |
| 04 | 50/50 results |
| 05 | Top characters and weapons / Light Cones |
| 06 | Banner performance |
| 07 | Luck Score, 5★ and 4★ (CSV: one row per account and rarity) |
| 08 | Radiance check (Genshin only) |
| 09 | Unfinished achievement series and remaining currency |

## Calculation rules

Per-game settings are defined in `pipeline/config.py`.

### Pity and time

- Pity is counted per banner from the first pull in the export.
- Timestamps are converted from UTC to `DEFAULT_TZ` (`Asia/Jakarta`).
- Current pity, lifetime pulls and hazard-rate exposure use the full history and ignore the date filter.
- `hard_pity` is the 5★ guarantee. `pull_limit` is a banner's pull cap (Beginners: 20 in Genshin, 50 in Star Rail).
- Beginners banners have no pity meter.
- Banner efficiency is the mean pity of obtained 5★. The dashboard does not rank banners with fewer than three 5★.
- Adventure Rank and World Level are not in the export.

### 50/50

| Banner | Rule |
|---|---|
| Genshin, Character and Weapon Event (4★, 5★) | Compared with the rate-up list from Paimon.moe. Pulls outside known banners get no result. |
| Genshin Chronicled Wish | Not judged: the chosen item is not in the export. |
| Star Rail 4★ (estimate) | Compared with the Character / Light Cone rate-up list. Not available for Collab banners. |
| Star Rail 5★ (estimate) | A standard-pool 5★ is a loss. From 3.2, so is a Celestial Invitation character obtained outside its own banner. |

The Star Rail lists are maintained in `HSR_STANDARD_5`, `HSR_INVITATION` and `HSR_SWITCH_FIXES`.

### Chronicled Wish

- Hard pity 90, soft pity 74 (community value).
- Pity is separate from other banners and carries over between Chronicled Wishes.
- Fate Points are not tracked.
- Luck Score uses pity only, with an assumed 1.6% consolidated 5★ rate.

### Luck Score

```text
Luck Score = 0.6 × pity luck + 0.4 × rate-up win luck
```

Both components range from 0 to 100, where 50 is exactly as expected. If one is missing, the score is re-weighted.

- **Pity luck:** `50 + 50 × (E − pity) / (E − 1)` per 5★, limited to 0–100, where `E = 100 / expected_rate_5`. Banners without an expected rate are not scored.
- **Win luck:** 0 with no wins, 50 at the expected rate-up chance, 100 with every 50/50 won. Genshin Character expects 50% before version 5.0 and 55.17% from 5.0 (community Capturing Radiance model).

**4★ Luck Score** is calculated the same way, but separately; it does not change the 5★ score.

| Banner | Expected 4★ rate (pity included) | 4★ rate-up chance |
|---|---|---|
| Genshin Character / Weapon | 13% / 14.5% | 50% / 75% |
| Star Rail Character / Light Cone | 13% / 14.8% | 50% / 75% |
| Standard | 13% | – |

Chronicled Wish uses 13% and Collab banners use the Star Rail values (assumed). Collab 4★ rate-up results are not available.

| Score | Label |
|---|---|
| Above 70 | Very lucky |
| Above 55 to 70 | Above average |
| 45 to 55 | About average |
| Below 45 | Below average |

## Automation

The workflow `.github/workflows/cml.yml` runs manually, or on a push to `main` that changes:

- `data/stardb-export*.json`
- `pipeline/`, `analytics/`, `tests/`
- `dashboard.py`, `viewer_view.py`, `calculator_view.py`, `achievements_view.py`, `charts.py`, `components.py`, `insights.py`
- `requirements*.txt`, `pytest.ini`, `runtime.txt` or the workflow file

| Step | Action |
|---|---|
| 1 | Install dependencies and run tests; a failure stops the run |
| 2 | Run the pipeline without sync |
| 3 | Smoke-test the dashboard (non-blocking) |
| 4 | Commit `data/` and `outputs/` with `[skip ci]` |
| 5 | Sync to Google Sheets (optional, non-blocking) |
| 6 | Post the report as a commit comment |

| Setting | Purpose |
|---|---|
| Secrets `GSHEET_ID`, `GCP_SERVICE_ACCOUNT_JSON` | Enable Google Sheets sync |
| Variable `GACHA_MASK_UID=1` | Mask UIDs in the clean CSVs |

Actions are pinned to commit SHAs and must be upgraded by hand. In private repositories, the report links to charts instead of embedding them.

## Google Sheets sync

`Last sync` is written in WIB (`DEFAULT_TZ`), also when run by GitHub Actions.

1. Create a Google Sheet and copy its ID.
2. In Google Cloud, enable the Google Sheets API and create a service account with a JSON key.
3. Share the Sheet with the account's `client_email` as **Editor**.
4. Create `credentials/secret.toml`:

   ```toml
   [gsheet]
   spreadsheet_id = "<sheet id>"

   [gcp_service_account]
   # paste the fields of the JSON key here
   ```

5. Preview, then sync:

   ```bash
   python pipeline/sync_gsheet.py --dry-run
   python pipeline/sync_gsheet.py
   ```

| Behaviour | Detail |
|---|---|
| Tab names | `GI - <uid>`, `HSR - <uid>`; use `--tab-name account` for account names |
| Safety | A tab is replaced only after the new content is written |
| Fewer pulls | The tab is skipped unless `--force` is used |
| Missing accounts | Their tabs are left untouched |

## Development

```bash
pip install -r requirements-dev.txt
python -m pytest -q
python tests/smoke_dashboard.py
```

The tests cover the calculator, recap, pity status, export reading, pity and 50/50, Luck Score, Radiance, lookup validation, UID masking, Sheets tab matching and the pipeline runner.

<details>
<summary><b>Project structure</b></summary>

```text
.
├── dashboard.py              # app navigation and Analytics page
├── viewer_view.py            # Viewer page
├── achievements_view.py      # Achievements page
├── calculator_view.py        # Calculator page
├── charts.py                 # Plotly helpers
├── components.py             # HTML/UI helpers
├── insights.py               # section and chart descriptions
├── analytics/                # dashboard data layer (accounts, loading, filters, metrics, recap)
├── pipeline/
│   ├── __main__.py           # command-line runner
│   ├── config.py             # game rules, colours, paths, timezone
│   ├── stardb.py             # export reader
│   ├── fetch_lookup.py       # item and banner lists
│   ├── preprocess.py         # export to clean CSV
│   ├── analytics_core.py     # clean CSV to reports
│   ├── achievements.py       # achievement data and report
│   ├── luck.py               # Luck Score
│   ├── calculator.py         # pull odds and 50-50 status
│   ├── sync_gsheet.py        # Google Sheets sync
│   └── utils.py              # logging, downloads, UID masking
├── tests/
├── data/                     # exports, lookups, clean CSVs
├── outputs/                  # generated reports
├── credentials/              # git-ignored
└── .github/workflows/cml.yml
```

</details>

## Security and privacy

> [!WARNING]
> - Never commit the service-account key. Keep `credentials/` in `.gitignore`, and delete the key in Google Cloud if it leaks.
> - The export contains your username and UIDs, and the clean CSVs contain UIDs. Use a private repository.
> - `--mask-uid` and `GACHA_MASK_UID=1` mask generated output only, not the raw export. With masking on, Analytics shows `main`, `account2` instead of UIDs.

## Troubleshooting

| Issue | Fix |
|---|---|
| "No export found" | Add `stardb-export-DD-MM-YYYY.json` to `data/` |
| `FileNotFoundError` for a lookup | Run `python -m pipeline fetch` |
| Rows without rarity or name | Run `fetch`, then `preprocess` |
| Missing icons | Check the connection; new items may not have an image yet |
| `ModuleNotFoundError` | Run commands from the project root |
| `git push` rejected | Run `git pull --rebase origin main`, then push |
| `git pull` blocked by unstaged changes | Commit or stash your changes first |
| `403` or `SpreadsheetNotFound` | Share the Sheet with `client_email` and enable the Sheets API |
| Streamlit Cloud "file not found" | Set the main file to `dashboard.py` |

## Changelog

### 2026-12-30

- **Changed:** reports share one header and footer style, list `main` first, and CSVs use 2 decimals (UTF-8 for Excel). `02_timeline.csv` and `04_win_lose_50_50.csv` are now one row per month / banner.
- **Added:** 4★ Luck Score in the dashboard, recap and report 07.
- **Changed:** `07_luck_score.csv` has one row per account and rarity (`rarity`, `win_rate_pct`, `n_items`).
- **Added:** pull calculator, Guaranteed / 50-50 badges, monthly and yearly recap.
- **Fixed:** `Last sync` showed UTC when synced by GitHub Actions.
- **Fixed:** Viewer no longer crashes when an account has no known banner.
- **Added:** Genshin Chronicled Wish support.
- **Changed:** Star Rail Sheets tabs are named `HSR - <uid>`; old tabs are renamed on the next sync.
- **Fixed:** pity meters follow the banner filter.
- **Fixed:** an item without rarity no longer breaks Viewer icon styling.
- **Fixed:** changes to `viewer_view.py` trigger the workflow.
- **Fixed:** two chart descriptions.

## Credits

| Data | Source |
|---|---|
| Pull history | [StarDB](https://stardb.gg) |
| Genshin items | [EnkaNetwork](https://github.com/EnkaNetwork/API-docs) |
| Genshin banners and achievements | [Paimon.moe](https://github.com/MadeBaruna/paimon-moe) |
| Star Rail items and achievement text | [StarRailRes](https://github.com/Mar-7th/StarRailRes) |
| Star Rail achievement metadata | [TurnBasedGameData](https://github.com/DimbreathBot/TurnBasedGameData) |
| Star Rail banners | [hsr-warp-banner-history](https://github.com/sorrainee/hsr-warp-banner-history) (GPL-3.0) |

Genshin Impact and Honkai: Star Rail are trademarks of HoYoverse/miHoYo. This is an independent, unaffiliated project.
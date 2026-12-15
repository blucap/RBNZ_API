# RBNZ Statistics API

A small FastAPI service that parses the Reserve Bank of New Zealand's published
statistics spreadsheets into one consistent long (tidy) format and serves them
over HTTP, so you can pull a clean time series with one request instead of
hunting through dozens of Excel files by hand.

60 tables are parsed so far (562,021 rows) across the B, C, H, J, L, M, R, S
and T series, plus the Bank Financial Strength Dashboard — exchange rates,
interest rates, household and business lending, bank liquidity, CPI/GDP/
labour market indicators, bank balance sheets/income statements, the Reserve
Bank's own balance sheet, household surveys, non-bank lending institutions,
and insurance company financials. Call `GET /tables` for the full, current
list.

## Status

This is a **personal research and teaching project**, not a guaranteed
production service. A couple of things to know before relying on it:

- **Hosted at `http://api.blucap.net:8001`.** Self-hosted on a personal
  machine, no SLA or uptime guarantee. Want your own copy with your own
  data instead? See [Running it yourself](#running-it-yourself) and
  [Populating `data/parsed`](#populating-dataparsed) below.
- **No auth, no CORS, no pagination.** Scope is personal/teaching use, so the
  API is intentionally minimal.
- Publishing this as a promoted, guaranteed-uptime public service is a
  possibility later, but that needs separate permission from RBNZ first.

## Data source & attribution

All data originates from the Reserve Bank of New Zealand's published
statistics series:
<https://www.rbnz.govt.nz/statistics/series/data-file-index-page>

RBNZ permits its statistics to be copied, distributed and adapted subject to
the conditions on its
[terms of use](https://www.rbnz.govt.nz/site-information/terms-of-use) and
[copyright](https://www.rbnz.govt.nz/site-information/copyright) pages. If
you redistribute anything derived from this API, carry that attribution and
link back to the source file with it.

## Running it yourself

```bash
uv sync
uv run uvicorn rbnz.api.app:app --reload
```

The server starts on `http://127.0.0.1:8000` and loads every
`data/parsed/*.parquet` file into memory at startup. `data/parsed/` isn't
shipped in this repo (see "Populating `data/parsed`" below) — until you
populate it, the server will exit at startup with
`RuntimeError: No parsed tables found in data/parsed`.

## Populating `data/parsed`

This repo ships the parsers, not the data itself. `rbnz/ingest.py` is the
full automated pipeline (download from RBNZ, reparse every table, restart
the API service) used to run this project's own deployment, but it assumes
two things that are specific to that deployment and won't be true for you
out of the box:

- **RBNZ's automated-access conditions.** RBNZ's site sits behind
  Cloudflare. Automated requests must carry a `User-Agent` of the form
  `RBNZ-Automated-Agent/<organisation>/<application>` and stay within
  120 requests per hour; more than that needs RBNZ's approval via the
  high-rate access form. Set the `USER_AGENT` constant in
  `rbnz/ingest.py` to your own organisation and application, and read the
  automated-access conditions in RBNZ's
  [Terms of Use](https://www.rbnz.govt.nz/about-our-site/terms-of-use)
  first. To stay within the limit, `rbnz/ingest.py` downloads only the
  files of tables that have a parser (about 75 requests a run, 10 seconds
  apart). Don't attempt to route around a Cloudflare challenge by any
  other means (fingerprint spoofing, headless-browser tricks, etc.) — if
  your requests are challenged, download manually instead (below), or get
  in touch with RBNZ.
- **Local systemd services.** `rbnz/ingest.py` restarts the systemd
  `--user` services named in `API_SERVICES` after every reparse, so a
  running API picks up the new data. The list is empty by default, so
  this step does nothing until you add your own unit names, e.g.
  `API_SERVICES = ["rbnz-api.service"]`.

The simplest way to get data locally, without any automated access, is the
manual path the pipeline itself falls back on:

1. Visit the
   [RBNZ Data file index page](https://www.rbnz.govt.nz/statistics/series/data-file-index-page)
   in a browser and download the `.xlsx` files for the tables you want (or
   all of them) into `data/raw/downthemall/`.
2. Run `uv run python -m rbnz.parsers.organize_downloads` to sort them into
   the `data/raw/<code>/<date>/<file>.xlsx` snapshot layout every parser
   expects.
3. Run each table's parser module to populate `data/parsed/`, e.g.
   `uv run python -m rbnz.parsers.b1`. Repeat for whichever tables you
   downloaded — see `rbnz/parsers/` for the full list, one module per table
   (`b1.py`, `c30.py`, `m1.py`, ...).

If you do have your own RBNZ programmatic-access arrangement, `rbnz/ingest.py`
handles all three steps (plus dedup and retry logic) in one run:
`uv run python -m rbnz.ingest`.

## API reference

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness check. |
| `GET /tables` | List every parsed table, with row/entity counts. |
| `GET /tables/{table_code}/entities` | List every entity (series) in a table, with labels, unit, and date range. |
| `GET /tables/{table_code}/data` | Bulk long-format rows for a table, optionally filtered by `entity_code` (repeatable), `start`, `end`. |
| `GET /series/{table_code}/{entity_code}` | One series' full metadata plus its data points — the one you'll use most. |

Both data endpoints accept `start`/`end` (ISO dates) and
`include_provenance=true` (adds `source_file`, `snapshot_date`,
`date_applied`, `period_precision` per row — omitted by default to keep
responses lean). Wherever `entity_code` appears in a path or query param
(`/series/{table_code}/{entity_code}`, `/tables/{table_code}/data?entity_code=...`),
it accepts either the raw `entity_code` **or** the friendly `entity_slug`
below — whichever you have to hand — and a bulk request can even mix both in
the same call.

Every entity carries:
- `entity_code` — the raw RBNZ series id (e.g. `EXR.DS11.D06`), kept for
  provenance/traceability back to the source spreadsheet.
- `entity_slug` — a friendly alternative id built from the series' own
  label/category (e.g. `USD.D`, `Income_statement.Profit_after_tax`) —
  usable anywhere `entity_code` is accepted, and generally what you want to
  type by hand. Unique within a table, not globally (the same table_code
  scope that already applies to `entity_code`).
- `entity_label` — a human-readable description, cleaned of spreadsheet
  clutter (leading reference codes, Excel formula cross-references).
- `entity_label_code` — the spreadsheet's own leading reference code split
  out on its own (e.g. `"A1"`), where the source label had one — `null`
  otherwise.
- `series_group` — the section/heading the series sits under in the source
  file.
- `institution` — populated only for the Bank Financial Strength Dashboard
  (a bank-by-bank panel); `null` everywhere else.
- `unit`, `rbnz_series_id`.

## Python examples

These use [`requests`](https://pypi.org/project/requests/),
[`pandas`](https://pypi.org/project/pandas/) and
[`matplotlib`](https://pypi.org/project/matplotlib/)
(`pip install requests pandas matplotlib` — none of these are dependencies
of this project itself, which is server-only). A shared helper:

```python
import datetime

import matplotlib.pyplot as plt
import pandas as pd
import requests

BASE_URL = "http://api.blucap.net:8001"  # -> "http://127.0.0.1:8000" if running your own copy locally

def get(path, **params):
    response = requests.get(f"{BASE_URL}{path}", params=params)
    response.raise_for_status()
    return response.json()
```

Most examples below wrap the request in a small function — one line to call,
returns the `DataFrame`, and plots it along the way — rather than repeating
the same fetch/print/plot steps inline for every series. That keeps the
variable space tidy in a notebook, and makes each one trivially reusable for
a different entity (see `fx("AUD")` right after `fx("USD")` below).

Discovering the full list of tables:

```python
df_tables = pd.DataFrame(get("/tables"))
df_tables.head()
```

Discovering what's queryable in a table (works for any `table_code`):

```python
entities = get("/tables/M1/entities")
for e in entities[:5]:
    print(e["entity_slug"], "-", e["entity_label"], f"({e['unit']})")
```

### B2 — Official Cash Rate (OCR)

```python
def ocr(entity_slug="Cash_rate.Official_Cash_Rate_OCR", freq="D"):
    data = get(f"/series/B2/{entity_slug}.{freq}")
    latest = data["data"][-1]
    date = datetime.date.fromisoformat(latest["period"])
    print(f"The latest OCR, on {date:%d %B %Y}, is {latest['value']:.2f}%.")

    df = pd.DataFrame(data["data"])
    df["period"] = pd.to_datetime(df["period"])
    df = df.set_index("period").rename(columns={"value": "OCR"})
    df.plot(title="Official Cash Rate (OCR)")
    return df

df_ocr = ocr()
# The latest OCR, on 30 July 2026, is 2.50%.
```

### B1 — exchange rates & TWI

```python
def fx(currency, freq="D"):
    data = get(f"/series/B1/{currency}.{freq}")
    latest = data["data"][-1]
    date = datetime.date.fromisoformat(latest["period"])
    print(f"The latest NZD/{currency} exchange rate, on {date:%d %B %Y}, is {latest['value']:.3f} {currency} per NZD.")

    df = pd.DataFrame(data["data"])
    df["period"] = pd.to_datetime(df["period"])
    df = df.set_index("period").rename(columns={"value": f"{currency}/NZD"})
    df.plot()
    return df

df_usd = fx("USD")
# The latest NZD/USD exchange rate, on 31 July 2026, is 0.587 USD per NZD.
```

The same function works for any currency B1 covers — just call it again:

```python
df_aud = fx("AUD")
# The latest NZD/AUD exchange rate, on 31 July 2026, is 0.835 AUD per NZD.
```

### C30 — mortgage lending by loan-to-value ratio (LVR)

Multiple points worth comparing side by side — load them into a DataFrame:

```python
lvr80 = get("/series/C30/Total_new_commitments.LVR_above_80_pct", start="2024-01-01")
print(lvr80["entity_label"], "-", lvr80["series_group"])  # LVR above 80% - Total new commitments

df = pd.DataFrame(lvr80["data"])
df["period"] = pd.to_datetime(df["period"])
print(df.tail())
```

### L1 — bank funding & mismatch ratios

```python
funding = get("/series/L1/Total_funding_and_mismatch.Total_funding")
latest = funding["data"][-1]
date = datetime.date.fromisoformat(latest["period"])
print(f"Total bank funding was NZD {latest['value']:,.0f}m as at {date:%d %B %Y}.")
# Total bank funding was NZD 622,546m as at 31 May 2026.

df = pd.DataFrame(funding["data"])
df["period"] = pd.to_datetime(df["period"])
print(df.tail())
#         period     value
# 189 2026-01-31  606679.0
# 190 2026-02-28  613165.0
# 191 2026-03-31  621688.0
# 192 2026-04-30  622769.0
# 193 2026-05-31  622546.0
```

### M1 — Consumers Price Index (CPI)

```python
def cpi_inflation():
    data = get("/series/M1/Consumers_price_index_CPI.q_q_pct")
    latest = data["data"][-1]
    date = datetime.date.fromisoformat(latest["period"])
    print(f"CPI inflation was {latest['value']}% ({data['entity_label']}) in the quarter to {date:%d %B %Y}.")

    df = pd.DataFrame(data["data"])
    df["period"] = pd.to_datetime(df["period"])
    df = df.set_index("period")
    df.plot(title="CPI Inflation (q/q%)")
    return df

df_cpi = cpi_inflation()
# CPI inflation was 1.5% (q/q%) in the quarter to 30 June 2026.
```

### M5 — GDP (quarterly)

```python
gdp = get("/series/M5/Production_based_gross_domestic_product_GDP.Real_y_y_pct")
latest = gdp["data"][-1]
date = datetime.date.fromisoformat(latest["period"])
print(f"New Zealand's real GDP grew {latest['value']}% year-on-year in the quarter to {date:%d %B %Y}.")
# New Zealand's real GDP grew 1.6% year-on-year in the quarter to 31 March 2026.

df = pd.DataFrame(gdp["data"])
df["period"] = pd.to_datetime(df["period"])
print(df.tail())
#         period  value
# 147 2025-03-31   -0.6
# 148 2025-06-30   -0.9
# 149 2025-09-30    1.1
# 150 2025-12-31    1.5
# 151 2026-03-31    1.6
```

### S10 — bank balance sheet (assets)

```python
assets = get("/series/S10/Assets.Total_assets")
latest = assets["data"][-1]
date = datetime.date.fromisoformat(latest["period"])
print(f"Total NZ registered bank assets were NZD {latest['value']:,.0f}m as at {date:%d %B %Y}.")
# Total NZ registered bank assets were NZD 773,846m as at 31 May 2026.

df = pd.DataFrame(assets["data"])
df["period"] = pd.to_datetime(df["period"])
print(df.tail())
#         period     value
# 331 2026-01-31  770305.0
# 332 2026-02-28  767670.0
# 333 2026-03-31  785621.0
# 334 2026-04-30  774932.0
# 335 2026-05-31  773846.0
```

### S20 — bank income statement summary

```python
profit = get("/series/S20/Income_statement.Profit_after_tax", include_provenance=True)
latest = profit["data"][-1]
date = datetime.date.fromisoformat(latest["period"])
print(
    f"NZ banks' profit after tax was NZD {latest['value']:,.0f}m for the quarter "
    f"to {date:%d %B %Y} (source: {latest['source_file']})."
)
# NZ banks' profit after tax was NZD 1,521m for the quarter to 31 March 2026 (source: hs20.xlsx).

df = pd.DataFrame(profit["data"])
df["period"] = pd.to_datetime(df["period"])
print(df.tail())
#         period   value source_file snapshot_date date_applied period_precision
# 135 2025-03-31  1991.0   hs20.xlsx    2026-07-25         None           quarter
# 136 2025-06-30  1872.0   hs20.xlsx    2026-07-25         None           quarter
# 137 2025-09-30  1913.0   hs20.xlsx    2026-07-25         None           quarter
# 138 2025-12-31  1976.0   hs20.xlsx    2026-07-25         None           quarter
# 139 2026-03-31  1521.0   hs20.xlsx    2026-07-25         None           quarter
```

### BFSD — Bank Financial Strength Dashboard

The Bank Financial Strength Dashboard is a panel (one row per bank per
period, see `institution` in the API reference above); the institution is
baked into both `entity_code` (as a `.<Institution>` suffix on the raw id)
and `entity_slug` (as `<metric>.<Institution>`).

Which banks are covered — `institution` on the entities listing:

```python
entities = get("/tables/BFSD/entities")
banks = sorted({e["institution"] for e in entities if e["institution"]})
print(f"{len(banks)} institutions: {', '.join(banks)}")
# 23 institutions: ANZ, ANZ Group, ASB, BNZ, BOB, BOC, BOC Group, BOI, CBA Group, CCB, CCB Group,
# Co-op, Heartland, Heartland NZ, ICBC, ICBC Group, Kiwibank, Rabo Group, Rabobank, SBS, TSB,
# WBC Group, Westpac
```

A small function makes it easy to plot any bank's CET1 (Common Equity Tier 1)
capital ratio, a key measure of financial strength, by name:

```python
def plot_bank_cet1_ratio(bank_name):
    data = get(f"/series/BFSD/CET1_capital_ratio.{bank_name}", start="2018-01-01")
    df = pd.DataFrame(data["data"])
    df["period"] = pd.to_datetime(df["period"])
    df = df.set_index("period")
    print(
        f"{data['institution']}'s CET1 capital ratio moved from "
        f"{df['value'].iloc[0]}% in {df.index[0]:%B %Y} to "
        f"{df['value'].iloc[-1]}% in {df.index[-1]:%B %Y}."
    )
    df.plot(title=f"{bank_name} CET1 Capital Ratio")
    return df

df_kiwibank = plot_bank_cet1_ratio("Kiwibank")
# Kiwibank's CET1 capital ratio moved from 13.0% in March 2018 to 11.5% in March 2026.
```

Call it again for a different bank — no need to repeat the fetch/plot logic:

```python
df_asb = plot_bank_cet1_ratio("ASB")
# ASB's CET1 capital ratio moved from 10.2% in March 2018 to 14.4% in March 2026.
```

To compare one metric across *every* bank, first find that metric's
`entity_slug` per institution from the entities listing, then pass all of
them to the bulk endpoint in one call. The bulk response only carries the
raw `entity_code`, not `institution` (bulk stays deliberately minimal — see
the note at the end of the next section), so map it back yourself before
pivoting:

```python
entities = get("/tables/BFSD/entities")
tier1 = [e for e in entities if e["entity_label"] == "Total Tier 1 capital"]

data = get("/tables/BFSD/data", entity_code=[e["entity_slug"] for e in tier1])
df = pd.DataFrame(data)
df["period"] = pd.to_datetime(df["period"])

code_to_institution = {e["entity_code"]: e["institution"] for e in tier1}
df["institution"] = df["entity_code"].map(code_to_institution)

wide = df.pivot(index="period", columns="institution", values="value")  # NZDm
print(wide.tail())
#                 ANZ      ASB      BNZ  ...  Rabobank    SBS    TSB  Westpac
# period                                 ...
# 2025-03-31  16353.6  10587.9  12624.6  ...    2423.4  512.1  775.8  10375.0
# 2025-06-30  16974.1  10856.9  12904.1  ...    2463.9  518.6  783.0  10705.1
# 2025-09-30  16919.9  11123.7  12637.0  ...    2509.7  526.7  805.8  10664.2
# 2025-12-31  17584.7  11613.7  12412.9  ...    2548.9  536.7  804.7  10925.9
# 2026-03-31  17202.4  11569.0  12729.5  ...    2591.4  546.8  804.8  10748.2
```

### Comparing multiple series at once

The bulk endpoint accepts a repeated `entity_code` parameter — `requests`
handles a list value the same way — and pivoting the result gives you one
column per series. You can pass slugs, raw codes, or a mix of both:

```python
data = get(
    "/tables/B1/data",
    entity_code=["USD.D", "AUD.D"],
    start="2026-01-01",
)

df = pd.DataFrame(data)
df["period"] = pd.to_datetime(df["period"])
wide = df.pivot(index="period", columns="entity_code", values="value")
print(wide.tail())
```

Note the bulk endpoint's response rows always carry the raw `entity_code`
(it stays deliberately minimal — no `entity_slug`/`entity_label` per row, see
the API reference above), so `wide`'s column headers will show
`EXR.DS11.D06` / `EXR.DS11.D01` even though the request itself used the
friendly slugs.

### C70 — new lending by purpose

A closing example that ties several of the patterns above together:
discover the entities in a table, filter down to the ones you actually
want (here, each lending category's `"Total"` row via `entity_label_code`),
fetch each one, and combine them into a single chart — all from one
function call:

```python
def new_lending_by_purpose():
    entities = get("/tables/C70/entities")
    categories = {
        "C": "Personal consumer new lending",
        "D": "Business new lending",
        "E": "Agriculture new lending",
        "F": "Other new lending",
    }
    totals = [e for e in entities if e["entity_label_code"] in categories and e["entity_label"] == "Total"]

    series = {}
    for e in totals:
        data = get(f"/series/C70/{e['entity_slug']}")
        df = pd.DataFrame(data["data"])
        df["period"] = pd.to_datetime(df["period"])
        series[categories[e["entity_label_code"]]] = df.set_index("period")["value"]

    combined = pd.DataFrame(series)
    combined.plot(figsize=(12, 6), title="New Lending by Purpose (C70)")
    plt.ylabel("NZDm")
    plt.tight_layout()
    return combined

lending_df = new_lending_by_purpose()
lending_df.tail()
```

### M15 — Business Expectations Survey (CPI, wage & unemployment expectations)

M15 has no RBNZ `Series Id` — `rbnz_series_id` is `null` for every row in
this table — so its `entity_slug` is built from four dimension columns
instead (`horizon`, `industry`, `business_size`, `statistic`), e.g.
`CPI_inflation.2_years.All.All.weighted_mean`. This function fetches the
same horizon/statistic across CPI, wage and unemployment expectations in
one call and plots all three as a stacked figure. It validates its own
`horizon`/`industry` inputs, and accepts either short (`"Small"`) or full
(`"Small (6-19)"`) business-size names, normalizing them to the label the
API actually uses:

```python
def plot_m15_expectations(df_m15_entities, industry="All", business_size="All", horizon=2 , statistic='weighted_mean', unit="%"):
    # Define the exact entity_slugs that were found to work, using 'All' for business_size and industry
    # as M15 entities typically do not break down by these categories in their slugs.

    if horizon in [1, 2, 5, 10]:
        if horizon == 1:
            horizon = '1_year'
        else:
            horizon = f'{horizon}_years'
    else:
        print("Horizon must be 1, 2, 5, or 10 years.")
        return
    print(f"Plotting M15 expectations for {industry} industry, {business_size} businesses, {horizon} horizon, {statistic} statistic, and {unit} unit.")

    if industry not in ['Construction', 'Manufacturing', 'Primary', 'Retail', 'Other', 'All']:
        print("Invalid industry. Please choose from 'Construction', 'Manufacturing', 'Primary', 'Retail', 'Other', or 'All'.")
        return

    business_size_map = {
        'Small': 'Small (6-19)',
        'Medium': 'Medium (20-99)',
        'Large': 'Large (100+)',
        'All': 'All',
        'Small (6-19)': 'Small (6-19)',
        'Medium (20-99)': 'Medium (20-99)',
        'Large (100+)': 'Large (100+)',
    }
    if business_size in business_size_map:
        business_size = business_size_map[business_size]
    else:
        print("Invalid business size. Please choose from 'Small', 'Medium', 'Large', or 'All'.")
        return

    expectations_to_plot = {
        'CPI inflation': {'target_slug': f'CPI_inflation.{horizon}.All.All.{statistic}', 'unit': unit},
        'Wage inflation': {'target_slug': f'Wage_inflation.{horizon}.All.All.{statistic}', 'unit': unit},
        'Unemployment rate': {'target_slug': f'Unemployment.{horizon}.All.All.{statistic}', 'unit': unit}
    }

    # Construct the main title dynamically using the actual industry and business_size parameters
    horizon_title = horizon.replace('_', '-').replace('s', '') if horizon.endswith('s') else horizon.replace('_', '-') # Convert '2_years' to '2-Year' for the title
    main_title_parts = [f'{horizon_title} Expectations']
    if industry != 'All':
        main_title_parts.append(f'for {industry} Industry')
    if business_size != 'All':
        main_title_parts.append(f'({business_size} Businesses)')
    main_title_parts.append(f'- {statistic.replace("_", " ").title()} Statistic')
    fig_suptitle = " ".join(main_title_parts)

    fig, axes = plt.subplots(3, 1, figsize=(6, 12), sharex=True)
    fig.suptitle(fig_suptitle, fontsize=16)

    all_series_dfs = [] # List to store dataframes for each series

    for i, (title, details) in enumerate(expectations_to_plot.items()):
        # Filter for exact entity_slug match and unit
        filtered_entity = df_m15_entities[
            (df_m15_entities['entity_slug'] == details['target_slug']) &
            (df_m15_entities['unit'] == details['unit'])
        ]

        if not filtered_entity.empty:
            entity_slug = filtered_entity.iloc[0]['entity_slug']
            print(f"Fetching data for {title} using entity_slug: {entity_slug}")
            series_data = get(f"/series/M15/{entity_slug}")

            df = pd.DataFrame(series_data["data"])
            df["period"] = pd.to_datetime(df["period"])
            df = df.set_index("period")
            df = df.rename(columns={'value': title}) # Rename 'value' column to the series title
            all_series_dfs.append(df)

            ax = axes[i]
            ax.plot(df.index, df[title], marker='o', linestyle='-') # Use plot(x, y) explicitly
            ax.set_title(f'{title} ({horizon_title} Horizon, {statistic.replace("_", " ").title()})') # Update individual plot title
            ax.set_ylabel(f'Value ({details["unit"]})')
            ax.grid(True, linestyle='--', alpha=0.7)
            ax.tick_params(axis='x', labelrotation=90)
        else:
            print(f"Could not find entity for {title} with target slug: {details['target_slug']}")

    plt.xlabel('Period')
    plt.tight_layout(rect=[0, 0.03, 1, 0.96]) # Adjust layout to prevent suptitle overlap
    plt.show()

    # Concatenate all series dataframes into a single one
    if all_series_dfs:
        combined_df = pd.concat(all_series_dfs, axis=1)
        return combined_df
    else:
        return pd.DataFrame() # Return an empty DataFrame if no series were found

expectations_df = plot_m15_expectations(
    pd.DataFrame(get("/tables/M15/entities")),
    industry="Construction",
    business_size="Large (100+)",
    horizon=2,
    statistic='weighted_mean',
    unit="%",
)
expectations_df.tail()
```

## License

The API server code in this repository is provided as-is for personal
research and teaching purposes. The underlying data remains subject to
RBNZ's terms of use linked above.

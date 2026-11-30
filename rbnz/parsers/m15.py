"""Parser for RBNZ M15 (Business Expectations Survey -- Tara-a-Umanga).

Structurally unlike every other table parsed so far: `hm15.xlsx` has a plain
`Sheet1` tab, not a `Data` sheet with group/label/Unit/Series Id marker rows,
and it's already close to tidy -- one row per (quarter, statistic, horizon,
business_size, industry) combination, with the `Quarter` period stored as an
ISO date *string* rather than a native date, and ten numeric measure columns
per row (a point estimate, its uncertainty stats, and quality flags) rather
than a single `value`.

There's no RBNZ Series Id at all here, so entity_code is built from the four
dimension columns plus the measure name, and each measure column becomes its
own long-format row -- ten rows per source row rather than one. This keeps
`value` meaning the same thing everywhere in the store: the one number a
(table_code, entity_code, period) triple denotes.
"""

from datetime import date
from pathlib import Path

import polars as pl
from python_calamine import CalamineWorkbook

from rbnz.parsers.common import MISSING_VALUES, assign_entity_slugs, latest_snapshot_paths
from rbnz.schema import LONG_SCHEMA

TABLE_CODE = "M15"
PERIOD_PRECISION = "quarter"

PERIOD_COLUMN_NAMES = ("time_period", "Quarter")

DIMENSION_COLUMNS = ["statistic", "horizon", "business_size", "industry"]

# (unit, human-readable label) per measure column.
MEASURES = {
    "item_response_count": ("count", "Item response count"),
    "weighted_mean": ("%", "Weighted mean"),
    "standard_error_wtd_mean": ("%", "Standard error of weighted mean"),
    "lower_confidence_interval_wtd_mean": ("%", "Lower 95% CI of weighted mean"),
    "upper_confidence_interval_wtd_mean": ("%", "Upper 95% CI of weighted mean"),
    "relative_standard_error_wtd_mean": ("ratio", "Relative standard error of weighted mean"),
    "moderate_uncertainty_flag_wtd_mean": ("flag", "Moderate uncertainty flag"),
    "high_uncertainty_flag_wtd_mean": ("flag", "High uncertainty flag"),
    "weighted_median": ("%", "Weighted median"),
    "suppression_required": ("flag", "Suppression required flag"),
}


def _slug(value: str) -> str:
    return value.replace(" ", "_")


def parse_m15_file(path: Path) -> pl.DataFrame:
    source_file = path.name
    snapshot_date = date.fromisoformat(path.parent.name)

    wb = CalamineWorkbook.from_path(str(path))
    rows = wb.get_sheet_by_name("Sheet1").to_python()
    header = rows[0]
    data_rows = rows[1:]

    col_idx = {name: header.index(name) for name in header}

    # RBNZ renamed the period column from "Quarter" (native date cells) to
    # "time_period" (ISO date strings) in the 2026-11-30 release; accept either.
    period_col = next((c for c in PERIOD_COLUMN_NAMES if c in col_idx), None)
    if period_col is None:
        raise ValueError(
            f"{path}: no period column found (expected one of {PERIOD_COLUMN_NAMES}); header={header}"
        )

    records = []
    for row in data_rows:
        quarter = row[col_idx[period_col]]
        period = quarter if isinstance(quarter, date) else date.fromisoformat(quarter)
        dims = [row[col_idx[c]] for c in DIMENSION_COLUMNS]
        entity_prefix = ".".join(_slug(d) for d in dims)
        series_name = row[col_idx["series_name"]]

        for measure_col, (unit, measure_label) in MEASURES.items():
            value = row[col_idx[measure_col]]
            if value in MISSING_VALUES:
                continue
            records.append(
                {
                    "table_code": TABLE_CODE,
                    "entity_code": f"{entity_prefix}.{measure_col}",
                    "entity_label": f"{series_name} — {measure_label}",
                    "series_group": row[col_idx["statistic"]],
                    "unit": unit,
                    "period": period,
                    "period_precision": PERIOD_PRECISION,
                    "date_applied": None,
                    "value": float(value),
                    "source_file": source_file,
                    "snapshot_date": snapshot_date,
                    "rbnz_series_id": None,
                }
            )

    return pl.DataFrame(records, schema=LONG_SCHEMA)


def parse_m15(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_m15_file(path) for path in paths]
    # entity_code is already tidy here (dimension columns + measure name,
    # e.g. "CPI_inflation.1_year.All.All.weighted_mean") -- entity_slug is
    # just an identity alias, kept for the free per-table uniqueness check.
    return assign_entity_slugs(pl.concat(frames), base_slug=lambda row: row["entity_code"])


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/m15"))
    result = parse_m15(raw_paths)
    out_path = Path("data/parsed/m15.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

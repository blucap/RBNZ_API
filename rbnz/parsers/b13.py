"""Parser for RBNZ B13 (Trade Weighted Index historical weights).

B13 ships as three era files with different currency sets and different period
column types (quarter-end date / plain year / month-end date).

No header inference: header rows are located by matching known marker text in
column 0 of the `Data` sheet, then the frame is built from the raw cell values
below that marker.
"""

from datetime import date
from pathlib import Path

import polars as pl
from python_calamine import CalamineWorkbook

from rbnz.entities import resolve_entity_code
from rbnz.parsers.common import (
    MISSING_VALUES,
    assign_entity_slugs,
    clean_entity_label,
    find_row,
    latest_snapshot_paths,
)
from rbnz.schema import LONG_SCHEMA

TABLE_CODE = "B13"

# Period-column precision per source file. The 1999-2014 file's period values
# are plain years (float); the other two are already dates, but "quarter" vs
# "month" granularity isn't derivable from the date value alone, so it's
# recorded per source file.
PERIOD_PRECISION_BY_FILE = {
    "hb13-1983-to-1998.xlsx": "quarter",
    "hb13-1999-to-2014.xlsx": "year",
    "hb13.xlsx": "month",
}


class ColumnSpec:
    def __init__(
        self, col_idx, entity_code, entity_label, entity_label_code, series_group, unit, rbnz_series_id
    ):
        self.col_idx = col_idx
        self.entity_code = entity_code
        self.entity_label = entity_label
        self.entity_label_code = entity_label_code
        self.series_group = series_group
        self.unit = unit
        self.rbnz_series_id = rbnz_series_id


def _build_column_specs(group_row, series_row, unit_row, series_id_row, n_cols):
    fact_columns = []
    date_applied_col_idx = None
    for col_idx in range(1, n_cols):
        group = group_row[col_idx]
        label = series_row[col_idx]
        if not group and not label:
            continue
        label_code, name = clean_entity_label(label)
        if group == "Date":
            date_applied_col_idx = col_idx
            continue
        entity_code = resolve_entity_code(group, name)
        unit = unit_row[col_idx] or None
        rbnz_series_id = series_id_row[col_idx] or None
        fact_columns.append(
            ColumnSpec(col_idx, entity_code, name, label_code, group, unit, rbnz_series_id)
        )
    return fact_columns, date_applied_col_idx


def _parse_period(raw_value, precision):
    if precision == "year":
        if not isinstance(raw_value, float):
            raise ValueError(f"Expected a float year value, got {raw_value!r}")
        return date(int(raw_value), 1, 1)
    if not isinstance(raw_value, date):
        raise ValueError(f"Expected a date period value, got {raw_value!r}")
    return raw_value


def parse_b13_file(path: Path) -> pl.DataFrame:
    source_file = path.name
    snapshot_date = date.fromisoformat(path.parent.name)
    precision = PERIOD_PRECISION_BY_FILE[source_file]

    wb = CalamineWorkbook.from_path(str(path))
    rows = wb.get_sheet_by_name("Data").to_python()

    group_row = rows[0]
    series_row = rows[1]
    unit_row = rows[find_row(rows, "Unit")]
    series_id_row = rows[find_row(rows, "Series Id")]
    data_start = find_row(rows, "Series Id") + 1
    data_rows = rows[data_start:]

    n_cols = len(group_row)
    fact_columns, date_applied_col_idx = _build_column_specs(
        group_row, series_row, unit_row, series_id_row, n_cols
    )

    records = []
    for row in data_rows:
        period = _parse_period(row[0], precision)
        date_applied = None
        if date_applied_col_idx is not None:
            raw_date_applied = row[date_applied_col_idx]
            if raw_date_applied not in MISSING_VALUES:
                date_applied = raw_date_applied
        for col in fact_columns:
            value = row[col.col_idx]
            if value in MISSING_VALUES:
                continue
            records.append(
                {
                    "table_code": TABLE_CODE,
                    "entity_code": col.entity_code,
                    "entity_label": col.entity_label,
                    "entity_label_code": col.entity_label_code,
                    "series_group": col.series_group,
                    "unit": col.unit,
                    "period": period,
                    "period_precision": precision,
                    "date_applied": date_applied,
                    "value": float(value),
                    "source_file": source_file,
                    "snapshot_date": snapshot_date,
                    "rbnz_series_id": col.rbnz_series_id,
                }
            )

    return pl.DataFrame(records, schema=LONG_SCHEMA)


def _validate_totals(df: pl.DataFrame, tolerance: float = 0.05) -> None:
    weights = df.filter(pl.col("series_group") == "Weights")
    totals = weights.filter(pl.col("entity_code") == "TOTAL").select("source_file", "period", "value")
    currencies = weights.filter(pl.col("entity_code") != "TOTAL")
    summed = currencies.group_by("source_file", "period").agg(pl.col("value").sum().alias("summed"))
    joined = totals.join(summed, on=["source_file", "period"], how="left")
    bad = joined.filter((pl.col("value") - pl.col("summed")).abs() > tolerance)
    if bad.height:
        raise ValueError(f"Currency weights do not sum to TOTAL within tolerance:\n{bad}")


def parse_b13(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b13_file(path) for path in paths]
    df = pl.concat(frames)
    _validate_totals(df)
    # entity_code is already friendly here (ISO currency codes via
    # resolve_entity_code, e.g. "AUD"/"TOTAL") -- entity_slug is just an
    # identity alias, kept for the free per-table uniqueness check and so
    # every table has the column populated the same way.
    return assign_entity_slugs(df, base_slug=lambda row: row["entity_code"])


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b13"))
    result = parse_b13(raw_paths)
    out_path = Path("data/parsed/b13.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

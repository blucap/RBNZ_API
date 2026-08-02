"""Parser for RBNZ C12 (Credit card lending).

Two files -- daily average balances and month-end balances -- both monthly
reporting frequency (they differ in what's measured, not in sampling rate).
Series Ids don't overlap between the two files, so they're just concatenated.
Series Id is populated and stable, used directly as entity_code -- same shape
as B1. See `rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C12"
PERIOD_PRECISION_BY_FILE = {
    "hc12-daily-average-balances.xlsx": "month",
    "hc12-month-end.xlsx": "month",
}


def parse_c12_file(path: Path) -> pl.DataFrame:
    precision = PERIOD_PRECISION_BY_FILE[path.name]
    return parse_series_id_keyed_file(path, TABLE_CODE, precision)


def parse_c12(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c12_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c12"))
    result = parse_c12(raw_paths)
    out_path = Path("data/parsed/c12.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

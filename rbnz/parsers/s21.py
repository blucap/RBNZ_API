"""Parser for RBNZ S21 (Bank income statement, detailed breakdown).

Single quarterly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1. Shares several Series Ids
with S20 (S21 is the detailed breakdown of S20's summary rows), but that's a
cross-table overlap, not a cross-file one within a single table, so no
dedup/merge logic is needed here -- the store keys everything by
(table_code, entity_code), not entity_code alone. See
`rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "S21"
PERIOD_PRECISION = "quarter"


def parse_s21_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_s21(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_s21_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/s21"))
    result = parse_s21(raw_paths)
    out_path = Path("data/parsed/s21.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

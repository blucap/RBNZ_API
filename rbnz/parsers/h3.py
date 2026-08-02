"""Parser for RBNZ H3 (Cash use).

Single quarterly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1/L1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.

A fairly new, short-history table (its data starts 2022) and, as of the
2026-07-25 snapshot, its last published period is 2025-09-30 -- RBNZ hasn't
refreshed it in almost a year even though the file is still listed on the
Data file index page. That's a real gap in RBNZ's own publication, not a
parsing issue.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "H3"
PERIOD_PRECISION = "quarter"


def parse_h3_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_h3(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_h3_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/h3"))
    result = parse_h3(raw_paths)
    out_path = Path("data/parsed/h3.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

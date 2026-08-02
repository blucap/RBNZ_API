"""Parser for RBNZ J10 (Insurance: Financial performance).

Single quarterly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1/L1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.

As of the 2026-07-25 snapshot, the file's last published period is
2022-12-31 -- RBNZ appears to have stopped updating this table since, even
though it's still listed on the Data file index page. That's a gap in
RBNZ's own publication, not a parsing issue.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "J10"
PERIOD_PRECISION = "quarter"


def parse_j10_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_j10(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_j10_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/j10"))
    result = parse_j10(raw_paths)
    out_path = Path("data/parsed/j10.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

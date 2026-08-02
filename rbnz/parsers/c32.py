"""Parser for RBNZ C32 (New mortgage lending by payment type and borrower type).

Single monthly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1. One component is
redisplayed under a second rollup heading within the file, handled generically
by `rbnz.parsers.common.parse_series_id_keyed_file` (keeps only the first
column per Series Id).
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C32"
PERIOD_PRECISION = "month"


def parse_c32_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_c32(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c32_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c32"))
    result = parse_c32(raw_paths)
    out_path = Path("data/parsed/c32.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""Parser for RBNZ M1 (Consumers price index).

Two files: current detail (`hm1.xlsx`, from 1988) and a long-run view back to
1920 (`hm1-long.xlsx`), both quarterly. They genuinely overlap on all three
of `hm1-long.xlsx`'s Series Ids (CPI index, q/q%, y/y%) -- verified zero
mismatches across 154 overlapping periods -- so they're concatenated via
`rbnz.parsers.common.merge_overlapping_series` rather than a plain concat.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    merge_overlapping_series,
    parse_series_id_keyed_file,
)

TABLE_CODE = "M1"
PERIOD_PRECISION = "quarter"


def parse_m1_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_m1(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_m1_file(path) for path in paths]
    return assign_entity_slugs(merge_overlapping_series(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/m1"))
    result = parse_m1(raw_paths)
    out_path = Path("data/parsed/m1.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

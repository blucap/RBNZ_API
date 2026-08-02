"""Parser for RBNZ S40 (Bank balance sheet -- deposits by sector).

Two files: current detail (`hs40.xlsx`) and a long-run annual-growth view for
household deposits (`hs40-long-run.xlsx`), both monthly. They genuinely
overlap on `BSCA.MAC1L1.AR8` (household deposits) -- verified zero mismatches
across 114 overlapping periods -- so they're concatenated via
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

TABLE_CODE = "S40"
PERIOD_PRECISION = "month"


def parse_s40_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_s40(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_s40_file(path) for path in paths]
    return assign_entity_slugs(merge_overlapping_series(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/s40"))
    result = parse_s40(raw_paths)
    out_path = Path("data/parsed/s40.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""Parser for RBNZ S10 (Bank balance sheet -- assets).

Three files: current detail (`hs10.xlsx`), a currency (NZD/FX) split
(`hs10m.xlsx`), and a long-run annual-growth view (`hs10-long-run.xlsx`), all
monthly. `hs10.xlsx` and `hs10-long-run.xlsx` genuinely overlap on
`BSCA.MAC1A.A` (total assets) -- verified zero mismatches across 114
overlapping periods -- so they're concatenated via
`rbnz.parsers.common.merge_overlapping_series` rather than a plain concat.
`hs10m.xlsx` doesn't overlap with either, same as C12's non-overlapping pair.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    merge_overlapping_series,
    parse_series_id_keyed_file,
)

TABLE_CODE = "S10"
PERIOD_PRECISION = "month"


def parse_s10_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_s10(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_s10_file(path) for path in paths]
    return assign_entity_slugs(merge_overlapping_series(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/s10"))
    result = parse_s10(raw_paths)
    out_path = Path("data/parsed/s10.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

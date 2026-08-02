"""Parser for RBNZ C13 (Credit card billings).

Two files -- issued-in-nz and used-in-nz -- both monthly. Unlike C12, these
genuinely overlap: both report the shared "domestic billings" series
(`CRCD.MOB10` and its derivatives), since that component belongs to both the
"issued in NZ" and "used in NZ" views. issued-in-nz's period range starts
earlier (1981) than used-in-nz (1993), and the two agree exactly on values
for every period where they overlap (verified: 391 overlapping periods, zero
mismatches), so the overlap is concatenated via
`rbnz.parsers.common.merge_overlapping_series` rather than a plain concat --
that also re-verifies the no-conflict assumption on every parse rather than
just once at investigation time.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    merge_overlapping_series,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C13"
PERIOD_PRECISION = "month"


def parse_c13_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_c13(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c13_file(path) for path in paths]
    return assign_entity_slugs(merge_overlapping_series(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c13"))
    result = parse_c13(raw_paths)
    out_path = Path("data/parsed/c13.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

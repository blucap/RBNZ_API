"""Parser for RBNZ C21 (Household net wealth).

Single quarterly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1. Some components are
redisplayed under a second rollup heading within the file (e.g. "A." and
"B1." both referencing household net financial wealth); that's handled
generically by `rbnz.parsers.common.parse_series_id_keyed_file`, which keeps
only the first column per Series Id.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C21"
PERIOD_PRECISION = "quarter"


def parse_c21_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_c21(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c21_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c21"))
    result = parse_c21(raw_paths)
    out_path = Path("data/parsed/c21.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""Parser for RBNZ H2 (Housing and Employment).

Single quarterly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1/L1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "H2"
PERIOD_PRECISION = "quarter"


def parse_h2_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_h2(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_h2_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/h2"))
    result = parse_h2(raw_paths)
    out_path = Path("data/parsed/h2.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

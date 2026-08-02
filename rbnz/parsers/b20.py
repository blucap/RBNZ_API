"""Parser for RBNZ B20 (New standard residential mortgage interest rates, average).

Single monthly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "B20"
PERIOD_PRECISION = "month"


def parse_b20_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_b20(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b20_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b20"))
    result = parse_b20(raw_paths)
    out_path = Path("data/parsed/b20.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

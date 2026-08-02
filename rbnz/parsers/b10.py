"""Parser for RBNZ B10 (Trade weighted index goods and services weights).

Single file, annual data (one row per year, dated to 31 January) going back to
1984. Unlike B13's older era files, B10 populates `Series Id` for every
column -- including the "Scale factor" and "Date weights applied" columns --
so entity_code comes directly from Series Id like B1, no name-mapping needed.
The "Date weights applied" column is the one wrinkle: it's carried as
`date_applied` rather than its own entity, via
`rbnz.parsers.common.parse_series_id_keyed_file`'s "Date" group handling.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "B10"
PERIOD_PRECISION = "year"


def parse_b10_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_b10(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b10_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b10"))
    result = parse_b10(raw_paths)
    out_path = Path("data/parsed/b10.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

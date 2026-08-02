"""Parser for RBNZ C71 (New lending fully secured by residential mortgage).

Single monthly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1/L1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.

Shares one Series Id (`NCFA.MAM1VR.T`) with C70 -- see the note in
`rbnz/parsers/c70.py`. Cross-table overlap only, no special handling needed.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C71"
PERIOD_PRECISION = "month"


def parse_c71_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_c71(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c71_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c71"))
    result = parse_c71(raw_paths)
    out_path = Path("data/parsed/c71.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

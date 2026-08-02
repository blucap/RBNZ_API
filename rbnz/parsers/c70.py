"""Parser for RBNZ C70 (New lending by purpose).

Single monthly file, no eras. Series Id is populated and stable, so it is
used directly as entity_code -- same shape as B1/L1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.

Shares one Series Id (`NCFA.MAM1VR.T`, "New lending fully secured by
residential mortgage, Total") with C71 -- a cross-*table* overlap, not a
same-file or same-table duplicate (C70 shows it as one purpose-breakdown
line item; C71 breaks the same total down further by floating/fixed). This
needs no special handling, exactly like S20/S21's cross-table overlap,
since the store keys everything by (table_code, entity_code).
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "C70"
PERIOD_PRECISION = "month"


def parse_c70_file(path: Path) -> pl.DataFrame:
    return parse_series_id_keyed_file(path, TABLE_CODE, PERIOD_PRECISION)


def parse_c70(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_c70_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/c70"))
    result = parse_c70(raw_paths)
    out_path = Path("data/parsed/c70.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

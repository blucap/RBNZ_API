"""Parser for RBNZ B2 (Wholesale interest rates).

Two frequency files (daily close, monthly close), no eras. Series Id is
populated, stable, and already frequency-specific (e.g. `INM.DP1.N` daily vs
`INM.MP1.N.nae` monthly for the OCR), so it is used directly as entity_code --
same shape as B1. See `rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
)

TABLE_CODE = "B2"

PERIOD_PRECISION_BY_FILE = {
    "hb2-daily-close.xlsx": "day",
    "hb2-monthly-close.xlsx": "month",
}


def parse_b2_file(path: Path) -> pl.DataFrame:
    precision = PERIOD_PRECISION_BY_FILE[path.name]
    return parse_series_id_keyed_file(path, TABLE_CODE, precision)


def parse_b2(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b2_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames))


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b2"))
    result = parse_b2(raw_paths)
    out_path = Path("data/parsed/b2.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

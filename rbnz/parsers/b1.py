"""Parser for RBNZ B1 (Exchange rates and TWI).

B1 ships as five files: daily and monthly frequency, each split across eras
(daily: 1973-1998, 1999-2017, current; monthly: 1973-1998, current). Unlike
B13, every B1 file populates `Series Id`, and that id is stable across a
frequency's era files (e.g. `EXR.DS11.D06` for USD appears identically in all
three daily files) and already frequency-specific (`D` vs `M` segment), so it
is used directly as the canonical `entity_code` -- no name-based mapping table
is needed the way B13 needed one. A currency whose id changes because the
underlying entity changed (Germany `EXR.DS11.D25` -> Euro Area `EXR.DS11.D03`)
naturally ends up as two distinct entities, same outcome as B13's DEM/EUR
split but without any special-casing.

No header inference: header rows are located by matching known marker text in
column 0 of the `Data` sheet. Row/column parsing itself lives in
`rbnz.parsers.common.parse_series_id_keyed_file`, shared with B2/B3/B20/B21/B30
which have the identical Series-Id-keyed shape.
"""

import re
from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    PRECISION_TAG,
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
    slugify,
)

TABLE_CODE = "B1"

PERIOD_PRECISION_BY_FILE = {
    "hb1-daily-1973-1998.xlsx": "day",
    "hb1-daily-1999-2017.xlsx": "day",
    "hb1-daily.xlsx": "day",
    "hb1-monthly-1973-1998.xlsx": "month",
    "hb1-monthly.xlsx": "month",
}

# "NZD/USD" -> "USD" -- entity_slug is built from the currency being quoted,
# not the full group/label text ("Exchange rates (quoted per NZ$)" / "United
# States dollar"), since the currency alone is what anyone querying this
# table actually wants to type. Doesn't match the TWI rows (unit "Index"),
# which fall back to the default group/label slug instead.
_CURRENCY_UNIT_RE = re.compile(r"^NZD/(\w+)$")


def _b1_base_slug(row: dict) -> str:
    match = _CURRENCY_UNIT_RE.match(row["unit"] or "")
    base = match.group(1) if match else f"{slugify(row['series_group'])}.{slugify(row['entity_label'])}"
    # Always suffix frequency, even for the currency case -- B1 carries both
    # daily and monthly series for the same currency (EXR.DS11.D06 vs
    # EXR.MS11.D06), so "USD" alone would collide. Symmetric D/M rather than
    # leaving one frequency as an unlabelled default.
    return f"{base}.{PRECISION_TAG[row['period_precision']]}"


def parse_b1_file(path: Path) -> pl.DataFrame:
    precision = PERIOD_PRECISION_BY_FILE[path.name]
    return parse_series_id_keyed_file(path, TABLE_CODE, precision)


def _validate_no_duplicate_periods(df: pl.DataFrame) -> None:
    dup = df.group_by(["entity_code", "period"]).len().filter(pl.col("len") > 1)
    if dup.height:
        raise ValueError(f"Duplicate (entity_code, period) pairs across era files:\n{dup}")


def parse_b1(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b1_file(path) for path in paths]
    df = pl.concat(frames)
    _validate_no_duplicate_periods(df)
    return assign_entity_slugs(df, base_slug=_b1_base_slug)


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b1"))
    result = parse_b1(raw_paths)
    out_path = Path("data/parsed/b1.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""Parser for RBNZ B4 (Foreign exchange turnover).

Three files split by currency denomination of the turnover figures (EUR, NZD,
USD), not by era -- each file's Series Id already carries a denomination-
specific segment (`FXT.MAT43A.*` EUR vs `FXT.MAT41A.*` NZD vs `FXT.MAT42A.*`
USD), so entity_code is used directly, same shape as B1. See
`rbnz.parsers.common.parse_series_id_keyed_file`.
"""

from pathlib import Path

import polars as pl

from rbnz.parsers.common import (
    assign_entity_slugs,
    latest_snapshot_paths,
    parse_series_id_keyed_file,
    slugify,
)

TABLE_CODE = "B4"
PERIOD_PRECISION_BY_FILE = {
    "hb4eur.xlsx": "month",
    "hb4nzd.xlsx": "month",
    "hb4usd.xlsx": "month",
}

# The default group/label slug is denomination-agnostic ("Total (daily
# average)" / "Total" reads identically whether it's the EUR, NZD or USD
# file) -- the denomination only lives in which file a row came from, so it
# has to be appended explicitly rather than derived from label text.
_DENOMINATION_BY_FILE = {"hb4eur.xlsx": "EUR", "hb4nzd.xlsx": "NZD", "hb4usd.xlsx": "USD"}


def _b4_base_slug(row: dict) -> str:
    base = f"{slugify(row['series_group'])}.{slugify(row['entity_label'])}"
    denomination = _DENOMINATION_BY_FILE.get(row["source_file"])
    return f"{base}.{denomination}" if denomination else base


def parse_b4_file(path: Path) -> pl.DataFrame:
    precision = PERIOD_PRECISION_BY_FILE[path.name]
    return parse_series_id_keyed_file(path, TABLE_CODE, precision)


def parse_b4(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_b4_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames), base_slug=_b4_base_slug)


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/b4"))
    result = parse_b4(raw_paths)
    out_path = Path("data/parsed/b4.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""In-memory data store backing the FastAPI layer.

All parsed tables share `rbnz.schema.LONG_SCHEMA`, so every `data/parsed/*.parquet`
file can be concatenated into one frame and queried generically by `table_code` /
`entity_code` -- adding a new table means re-running its parser, not touching this
module.
"""

from datetime import date
from pathlib import Path

import polars as pl

PARSED_DIR = Path("data/parsed")


def load_store(parsed_dir: Path = PARSED_DIR) -> pl.DataFrame:
    paths = sorted(parsed_dir.glob("*.parquet"))
    if not paths:
        raise RuntimeError(f"No parsed tables found in {parsed_dir}")
    return pl.concat([pl.read_parquet(p) for p in paths])


def _table_filter(table_code: str) -> pl.Expr:
    return pl.col("table_code") == table_code.upper()


def _entity_match(value: str) -> pl.Expr:
    """Match a caller-supplied id against either the raw entity_code or the
    friendly entity_slug -- callers shouldn't need to know which one they have.
    """
    return (pl.col("entity_code") == value) | (pl.col("entity_slug") == value)


def _entity_match_many(values: list[str]) -> pl.Expr:
    return pl.col("entity_code").is_in(values) | pl.col("entity_slug").is_in(values)


def list_tables(df: pl.DataFrame) -> list[dict]:
    return (
        df.group_by("table_code")
        .agg(
            pl.len().alias("row_count"),
            pl.col("entity_code").n_unique().alias("entity_count"),
        )
        .sort("table_code")
        .to_dicts()
    )


def list_entities(df: pl.DataFrame, table_code: str) -> list[dict]:
    table_df = df.filter(_table_filter(table_code))
    if table_df.height == 0:
        return []
    return (
        table_df.group_by("entity_code")
        .agg(
            pl.col("entity_slug").first(),
            pl.col("entity_label").first(),
            pl.col("entity_label_code").first(),
            pl.col("institution").first(),
            pl.col("series_group").first(),
            pl.col("unit").first(),
            pl.col("rbnz_series_id").first(),
            pl.col("period").min().alias("period_min"),
            pl.col("period").max().alias("period_max"),
            pl.len().alias("row_count"),
        )
        .sort("entity_code")
        .to_dicts()
    )


def table_exists(df: pl.DataFrame, table_code: str) -> bool:
    return df.filter(_table_filter(table_code)).height > 0


def get_series(
    df: pl.DataFrame,
    table_code: str,
    entity_code: str,
    start: date | None = None,
    end: date | None = None,
) -> pl.DataFrame:
    result = df.filter(_table_filter(table_code) & _entity_match(entity_code))
    if start is not None:
        result = result.filter(pl.col("period") >= start)
    if end is not None:
        result = result.filter(pl.col("period") <= end)
    return result.sort("period")


def get_table_data(
    df: pl.DataFrame,
    table_code: str,
    entity_codes: list[str] | None = None,
    start: date | None = None,
    end: date | None = None,
) -> pl.DataFrame:
    result = df.filter(_table_filter(table_code))
    if entity_codes:
        result = result.filter(_entity_match_many(entity_codes))
    if start is not None:
        result = result.filter(pl.col("period") >= start)
    if end is not None:
        result = result.filter(pl.col("period") <= end)
    return result.sort(["entity_code", "period"])

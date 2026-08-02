"""Helpers shared across RBNZ table parsers.

Convention: no header inference. Header rows are located by matching known
marker text in column 0 of a `Data` sheet, not by hardcoded row index or by
pandas/polars header guessing.
"""

import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

import polars as pl
from python_calamine import CalamineWorkbook

from rbnz.schema import LONG_SCHEMA

MISSING_VALUES = {"", "..", "NA", None}

# Separators collapsed to "_" when building a friendly entity_slug -- covers
# every punctuation shape actually seen across entity_label/series_group text
# (spaces, slashes, dashes, parens/brackets, commas, ampersands). "%" is
# handled separately first since "_pct" reads better than a bare "_".
_SLUG_SEPARATORS_RE = re.compile(r"[\s/\-\(\)\[\],&]+")
_SLUG_REPEATED_UNDERSCORE_RE = re.compile(r"_+")

# day/month/quarter/year are the only period_precision values any parser
# uses (grepped across every PERIOD_PRECISION[_BY_FILE] definition).
PRECISION_TAG = {"day": "D", "month": "M", "quarter": "Q", "year": "Y"}

# Leading spreadsheet reference code on a label, e.g. "A1. Australia",
# "F2.1. Cash management trusts", "12.9. Term deposit balances", "ML2. Plus
# other net adjustments...", or a bare top-level heading like "B. Currency"
# (letters only, no digit at all). Distinct from entity_code/rbnz_series_id
# (RBNZ's own series id) -- this is a label-local code the source
# spreadsheet's own formulas refer to. Not every label has one (plain totals
# like "Total assets" don't), so the whole group is optional; the code
# itself is either 1-2 letters optionally followed by digits, or a bare
# digit sequence, with optional nested ".digit" segments.
LABEL_CODE_RE = re.compile(r"^\s*((?:[A-Z]{1,2}\d*|\d+)(?:\.\d+)*)\.\s*(.*)$")

# A trailing Excel-formula cross-reference, e.g. "(A1+A2+A3+A4+A5)" on
# "A6. Total (A1+A2+A3+A4+A5)", "(F1.1+F1.2+F1.3+F1.4)", "(A-L)", or
# "(A1 to A9)" -- meaningful as a spreadsheet formula, not in a parsed label.
# Requires at least one operator (+, -, or "to") joining two or more code
# tokens, so it never matches a genuinely descriptive trailing paren like
# "(Gross)" or "(NZD)". Verified against every parenthetical actually
# present across the parsed tables (excluding BFSD/M15, which don't go
# through this helper) -- this shape and the descriptive-paren shape never
# overlap.
_CODE_TOKEN = r"[A-Z]\d*(?:\.\d+)?"
_CODE_OP = r"(?:\+|-|to)"
FORMULA_REF_RE = re.compile(rf"\s*\(\s*{_CODE_TOKEN}(?:\s*{_CODE_OP}\s*{_CODE_TOKEN})+\s*\)\s*$")


def clean_entity_label(label: str) -> tuple[str | None, str]:
    """Split a leading spreadsheet code off `label`, strip a trailing
    Excel-formula cross-reference, and unwrap a label that's entirely one
    bracketed phrase (e.g. "(Index)" -> "Index").

    Returns (label_code, cleaned_label); label_code is None when the raw
    label has no leading code.
    """
    match = LABEL_CODE_RE.match(label)
    code, description = (match.group(1), match.group(2)) if match else (None, label)
    description = FORMULA_REF_RE.sub("", description).strip()
    if description.startswith("(") and description.endswith(")"):
        description = description[1:-1].strip()
    return code, description


def slugify(text: str | None) -> str:
    """Turn a label/group string into a friendly entity_slug component.

    "%" becomes "_pct" (reads better than a bare underscore); every other
    separator (whitespace, "/", "-", brackets, ",", "&") collapses to "_",
    repeats collapse further, and leading/trailing "_" is stripped. Casing
    is left untouched -- "Food" stays "Food" -- since the source text is
    already natural English/acronyms, not something to shout in caps.
    """
    if not text:
        return ""
    text = text.replace("%", "_pct")
    text = _SLUG_SEPARATORS_RE.sub("_", text)
    text = _SLUG_REPEATED_UNDERSCORE_RE.sub("_", text)
    return text.strip("_")


def find_row(rows, marker):
    for i, row in enumerate(rows):
        if row and row[0] == marker:
            return i
    raise ValueError(f"Could not locate a row starting with {marker!r} in Data sheet")


def latest_snapshot_paths(table_dir: Path) -> list[Path]:
    """Pick, for each source filename under `table_dir`, only its most recent snapshot.

    Raw snapshot folders (`<table_dir>/<YYYY-MM-DD>/`) are immutable, but the
    same filename can recur across snapshot dates -- e.g. a full re-download
    that regrabs files unchanged since last time, or a genuine RBNZ revision.
    Parsing should reflect the latest known content per file, not concatenate
    every snapshot: older folders stay on disk for audit/reproducibility but
    are skipped here.
    """
    best_by_name: dict[str, Path] = {}
    for path in sorted(table_dir.glob("*/*.xlsx")):
        snapshot_date = date.fromisoformat(path.parent.name)
        existing = best_by_name.get(path.name)
        if existing is None or snapshot_date > date.fromisoformat(existing.parent.name):
            best_by_name[path.name] = path
    return sorted(best_by_name.values())


class SeriesIdColumn:
    def __init__(self, col_idx, series_id, label, label_code, series_group, unit):
        self.col_idx = col_idx
        self.series_id = series_id
        self.label = label
        self.label_code = label_code
        self.series_group = series_group
        self.unit = unit


def _build_series_id_columns(group_row, label_row, unit_row, series_id_row, n_cols, path):
    columns = []
    seen_series_ids = set()
    date_applied_col_idx = None
    for col_idx in range(1, n_cols):
        group = group_row[col_idx]
        label = label_row[col_idx]
        if not group and not label:
            continue
        if group == "Date":
            # A "when were these weights applied" column (e.g. B10) -- metadata
            # about the row, not a value series, so it's carried as
            # date_applied rather than emitted as its own entity.
            date_applied_col_idx = col_idx
            continue
        series_id = series_id_row[col_idx]
        if not series_id:
            raise ValueError(f"Missing Series Id for column {col_idx} ({label!r}) in {path}")
        if series_id in seen_series_ids:
            # Some tables (e.g. C21, C22, C31, C32) redisplay the same
            # component under a second rollup heading -- same Series Id,
            # identical values, just referenced from two hierarchy branches.
            # Keep the first column only; a second copy would double-count
            # the series at every period.
            continue
        seen_series_ids.add(series_id)
        unit = unit_row[col_idx] or None
        label_code, cleaned_label = clean_entity_label(label)
        columns.append(SeriesIdColumn(col_idx, series_id, cleaned_label, label_code, group, unit))
    return columns, date_applied_col_idx


def parse_series_id_keyed_file(path: Path, table_code: str, precision: str) -> pl.DataFrame:
    """Parse a `Data` sheet whose `Series Id` is directly usable as entity_code.

    Applies to any table where RBNZ's own Series Id is populated, stable, and
    already distinguishes frequency/era -- B1, B2, B3, B20, B21, B30 all share
    this shape (group row, label row, `Unit` marker row, `Series Id` marker
    row, then one row per period). No name-based entity mapping is needed the
    way B13 needed one (see rbnz/entities.py). A table may also carry a "Date"
    group column (e.g. B10's "date weights applied") -- unlike B13, B10 still
    populates a Series Id for it, but it's metadata about the row rather than
    a value series, so it's captured as `date_applied` rather than its own
    entity_code.
    """
    source_file = path.name
    snapshot_date = date.fromisoformat(path.parent.name)

    wb = CalamineWorkbook.from_path(str(path))
    rows = wb.get_sheet_by_name("Data").to_python()

    group_row = rows[0]
    label_row = rows[1]
    unit_row = rows[find_row(rows, "Unit")]
    series_id_row = rows[find_row(rows, "Series Id")]
    data_start = find_row(rows, "Series Id") + 1
    data_rows = rows[data_start:]

    n_cols = len(group_row)
    columns, date_applied_col_idx = _build_series_id_columns(
        group_row, label_row, unit_row, series_id_row, n_cols, path
    )

    records = []
    for row in data_rows:
        period = row[0]
        if not isinstance(period, date):
            raise ValueError(f"Expected a date period value, got {period!r} in {path}")
        date_applied = None
        if date_applied_col_idx is not None:
            raw_date_applied = row[date_applied_col_idx]
            if raw_date_applied not in MISSING_VALUES:
                date_applied = raw_date_applied
        for col in columns:
            value = row[col.col_idx]
            if value in MISSING_VALUES:
                continue
            records.append(
                {
                    "table_code": table_code,
                    "entity_code": col.series_id,
                    "entity_label": col.label,
                    "entity_label_code": col.label_code,
                    "series_group": col.series_group,
                    "unit": col.unit,
                    "period": period,
                    "period_precision": precision,
                    "date_applied": date_applied,
                    "value": float(value),
                    "source_file": source_file,
                    "snapshot_date": snapshot_date,
                    "rbnz_series_id": col.series_id,
                }
            )

    return pl.DataFrame(records, schema=LONG_SCHEMA)


def merge_overlapping_series(frames: list[pl.DataFrame]) -> pl.DataFrame:
    """Concat sibling files whose Series-Id-keyed columns may genuinely overlap.

    Some tables split the same underlying series across sibling files that
    share a subset of columns -- e.g. C13's issued-in-nz/used-in-nz files both
    report the "domestic billings" series, since it's shared by both views.
    Where two files agree on (entity_code, period, value), keep one row;
    where they disagree, that's a real data problem, not layout overlap, so
    raise rather than silently picking one.
    """
    df = pl.concat(frames)
    conflicts = (
        df.group_by(["entity_code", "period"])
        .agg(pl.col("value").n_unique().alias("n_values"))
        .filter(pl.col("n_values") > 1)
    )
    if conflicts.height:
        raise ValueError(f"Conflicting values for the same (entity_code, period):\n{conflicts}")
    return df.unique(subset=["entity_code", "period"], keep="first", maintain_order=True)


def _default_base_slug(row: dict) -> str:
    return f"{slugify(row['series_group'])}.{slugify(row['entity_label'])}"


def assign_entity_slugs(
    df: pl.DataFrame, base_slug: Callable[[dict], str] = _default_base_slug
) -> pl.DataFrame:
    """Add a friendly, human-typable `entity_slug` alongside the raw `entity_code`.

    Must run on a table's *fully concatenated* frame (after `pl.concat`/
    `merge_overlapping_series`), not per source file -- some collisions (e.g.
    the same currency's daily vs monthly series in B1/B2) only appear once a
    table's frequency-split files are combined.

    `base_slug(row)` defaults to `slugify(series_group).slugify(entity_label)`
    (e.g. "Food.q_q_pct", "Income_statement.Profit_after_tax"), which is
    unique on its own for most tables. Where the base slug collides across
    different entity_code values within the same table -- verified against
    every currently-parsed table, this happens only where group/label text
    genuinely doesn't capture a real distinction (same rate tenor reported
    daily and monthly, two balance-sheet lines that clean to the same label)
    -- it's disambiguated by appending, in order: a period_precision tag
    (day/month/quarter/year -> D/M/Q/Y) if that differs across the tied
    entities, else entity_label_code if present and distinct, else unit if
    distinct, else a stable numeric suffix as a last resort (not currently
    triggered by any table).
    """
    entities = df.unique(subset=["entity_code"], keep="first").select(
        "entity_code",
        "entity_label",
        "entity_label_code",
        "series_group",
        "unit",
        "institution",
        "period_precision",
        "source_file",
    )
    rows = {row["entity_code"]: row for row in entities.iter_rows(named=True)}

    groups: dict[str, list[str]] = {}
    for code, row in rows.items():
        groups.setdefault(base_slug(row), []).append(code)

    final_slug: dict[str, str] = {}
    for base, codes in groups.items():
        if len(codes) == 1:
            final_slug[codes[0]] = base
            continue

        precisions = {rows[c]["period_precision"] for c in codes}
        if len(precisions) == len(codes):
            for c in codes:
                tag = PRECISION_TAG.get(rows[c]["period_precision"], rows[c]["period_precision"])
                final_slug[c] = f"{base}.{tag}"
            continue

        label_codes = {c: rows[c]["entity_label_code"] for c in codes}
        if all(v is not None for v in label_codes.values()) and len(set(label_codes.values())) == len(codes):
            for c in codes:
                final_slug[c] = f"{base}.{slugify(label_codes[c])}"
            continue

        units = {rows[c]["unit"] for c in codes}
        if len(units) == len(codes):
            for c in codes:
                final_slug[c] = f"{base}.{slugify(rows[c]['unit'])}"
            continue

        for i, c in enumerate(sorted(codes), start=1):
            final_slug[c] = f"{base}.{i}"

    slug_df = pl.DataFrame(
        {"entity_code": list(final_slug.keys()), "entity_slug": list(final_slug.values())}
    )
    result = df.drop("entity_slug").join(slug_df, on="entity_code", how="left")

    dupes = result.group_by("entity_slug").agg(pl.col("entity_code").n_unique().alias("n")).filter(
        pl.col("n") > 1
    )
    if dupes.height:
        raise ValueError(f"entity_slug is not unique within this table:\n{dupes}")

    return result

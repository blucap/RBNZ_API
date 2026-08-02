"""Parser for the RBNZ Bank Financial Strength Dashboard.

Not part of the numbered B/C/S/L/M series -- a separate published dashboard
(`Bank-Financial-Strength-Dashboard-Data.xlsx`), not listed on the Data file
index page, so there's no RBNZ table code to inherit; "BFSD" is a name of
convenience for this project.

Structurally it's close to `parse_series_id_keyed_file`'s shape (group row,
label row, `Unit` marker row, `Series Id` marker row) but with two wrinkles
that rule that helper out:

  1. An `Institution` column (Series Id literally reads "Institution") makes
     this a panel, not a plain time series -- every period has one row per
     bank, not one row total. The same Series Id (e.g. `DBB.QIB10`, total
     capital ratio) is reported once per institution, so entity_code has to
     be Series Id + institution, not Series Id alone. The institution itself
     is carried in its own `institution` column (added to `LONG_SCHEMA`,
     null for every other table) rather than folded into entity_label, so a
     bank's data stays queryable by institution alone -- entity_label is just
     the metric description (e.g. "CET1 capital ratio"), not
     "CET1 capital ratio -- ANZ".
  2. Three columns ("Issuer credit ratings": S&P Global, Fitch, Moody's) hold
     letter-grade strings ("AA-", "A1"), not numbers -- verified these are
     the *only* non-numeric metric columns in the file. They're skipped
     rather than force-fit into the schema's Float64 `value` column.

Every label carries a leading code ("C2. CET1 capital ratio", "G1.Total
loans") that's redundant with `rbnz_series_id` -- it's stripped for
`entity_label`, which uses just the description. That strip is safe on its
own (RBNZ's Series Id already disambiguates entity_code), but the six
asset-quality sub-tables (F/G/H/J/K -- total/housing/consumer/business/
agriculture loans -- plus L, all other loans) reuse the exact same
descriptions ("Total loans", "Impaired loans", etc.) for each loan category,
so the stripped description alone would read identically across six
different entities. Confirmed by diffing every stripped label in the file:
this asset-quality set is the *only* collision family. Each is tagged with
its loan category (derived from the group text itself, e.g. "Asset quality -
housing loans" -> "Housing") so entity_label stays self-disambiguating
without relying on series_group as context.

Some descriptions also carry a trailing Excel-formula reference -- e.g.
"Total liabilities and equity (R8+R14)", "Credit risk
(E1+E2+...+E12)" -- meaningful as a spreadsheet cross-reference but not in a
parsed label, so it's stripped too (`FORMULA_REF_RE`). Confirmed every
parenthetical in the file matches this letter-digit-joined-by-+/- shape,
so this is a safe general strip rather than a per-code special case.
"""

import re
from datetime import date
from pathlib import Path

import polars as pl
from python_calamine import CalamineWorkbook

from rbnz.parsers.common import (
    MISSING_VALUES,
    assign_entity_slugs,
    find_row,
    latest_snapshot_paths,
    slugify,
)
from rbnz.schema import LONG_SCHEMA

TABLE_CODE = "BFSD"
PERIOD_PRECISION = "quarter"

INSTITUTION_MARKER = "Institution"
SKIPPED_GROUPS = {"Issuer credit ratings"}

LABEL_CODE_RE = re.compile(r"^\s*[A-Z]\d{1,2}\.\s*(.*)$")

# Trailing Excel-formula reference, e.g. "(R8+R14)" on "Total liabilities and
# equity (R8+R14)" or "(E1+E2+...+E12)" on "Credit risk (...)" -- meaningful
# in the spreadsheet (it's how R7 relates to R8/R14) but not in a parsed
# label. Confirmed every parenthetical in the file matches this
# letter-digit-joined-by-+/- shape -- nothing else uses parens in a label.
FORMULA_REF_RE = re.compile(r"\s*\([A-Z]\d+(?:[+-][A-Z]\d+)*\)\s*$")

# Loan-category tag per asset-quality sub-table group, keyed by the group
# text itself -- covers all six groups whose descriptions collide once the
# leading code is stripped, not just the four (Housing/Consumer/Business/
# Agriculture) that have their own letter-groups in the source file.
ASSET_QUALITY_TAG_BY_GROUP = {
    "Asset quality - total loans": "Total",
    "Asset quality - housing loans": "Housing",
    "Asset quality - consumer loans": "Consumer",
    "Asset quality - business loans": "Business",
    "Asset quality - agriculture loans": "Agriculture",
    "Asset quality - all other loans": "All other",
}


def _slug(value: str) -> str:
    return value.replace(" ", "_")


def _clean_label(label: str, series_group: str) -> str:
    match = LABEL_CODE_RE.match(label)
    description = (match.group(1) if match else label).strip()
    description = FORMULA_REF_RE.sub("", description).strip()
    tag = ASSET_QUALITY_TAG_BY_GROUP.get(series_group)
    return f"{description} ({tag})" if tag else description


class MetricColumn:
    def __init__(self, col_idx, series_id, label, series_group, unit):
        self.col_idx = col_idx
        self.series_id = series_id
        self.label = label
        self.series_group = series_group
        self.unit = unit


def _build_columns(group_row, label_row, unit_row, series_id_row, n_cols, institution_col_idx):
    columns = []
    for col_idx in range(1, n_cols):
        if col_idx == institution_col_idx:
            continue
        group = group_row[col_idx]
        label = label_row[col_idx]
        if not group and not label:
            continue
        if group in SKIPPED_GROUPS:
            continue
        series_id = series_id_row[col_idx]
        if not series_id:
            raise ValueError(f"Missing Series Id for column {col_idx} ({label!r})")
        unit = unit_row[col_idx] or None
        columns.append(MetricColumn(col_idx, series_id, _clean_label(label, group), group, unit))
    return columns


def parse_bfsd_file(path: Path) -> pl.DataFrame:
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

    institution_col_idx = series_id_row.index(INSTITUTION_MARKER)
    n_cols = len(group_row)
    columns = _build_columns(group_row, label_row, unit_row, series_id_row, n_cols, institution_col_idx)

    records = []
    for row in data_rows:
        period = row[0]
        if not isinstance(period, date):
            raise ValueError(f"Expected a date period value, got {period!r} in {path}")
        institution = row[institution_col_idx]
        for col in columns:
            value = row[col.col_idx]
            if value in MISSING_VALUES:
                continue
            records.append(
                {
                    "table_code": TABLE_CODE,
                    "entity_code": f"{col.series_id}.{_slug(institution)}",
                    "entity_label": col.label,
                    "institution": institution,
                    "series_group": col.series_group,
                    "unit": col.unit,
                    "period": period,
                    "period_precision": PERIOD_PRECISION,
                    "date_applied": None,
                    "value": float(value),
                    "source_file": source_file,
                    "snapshot_date": snapshot_date,
                    "rbnz_series_id": col.series_id,
                }
            )

    return pl.DataFrame(records, schema=LONG_SCHEMA)


def _bfsd_base_slug(row: dict) -> str:
    # label already disambiguates asset-quality sub-tables (see
    # ASSET_QUALITY_TAG_BY_GROUP above), so label + institution is BFSD's
    # natural unique key -- no group needed here, unlike the default recipe.
    return f"{slugify(row['entity_label'])}.{slugify(row['institution'])}"


def parse_bfsd(paths: list[Path]) -> pl.DataFrame:
    frames = [parse_bfsd_file(path) for path in paths]
    return assign_entity_slugs(pl.concat(frames), base_slug=_bfsd_base_slug)


if __name__ == "__main__":
    raw_paths = latest_snapshot_paths(Path("data/raw/bfsd"))
    result = parse_bfsd(raw_paths)
    out_path = Path("data/parsed/bfsd.parquet")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result.write_parquet(out_path)
    print(f"wrote {result.height} rows to {out_path}")

"""Long-format schema shared by parsers and writers.

One row per (entity, period, source file). Every parsed record carries
provenance (source file, snapshot date, RBNZ series code) and header rows
are located explicitly rather than inferred.
"""

import polars as pl

LONG_SCHEMA = {
    "table_code": pl.Utf8,
    "entity_code": pl.Utf8,
    "entity_slug": pl.Utf8,
    "entity_label": pl.Utf8,
    "entity_label_code": pl.Utf8,
    "institution": pl.Utf8,
    "series_group": pl.Utf8,
    "unit": pl.Utf8,
    "period": pl.Date,
    "period_precision": pl.Utf8,
    "date_applied": pl.Date,
    "value": pl.Float64,
    "source_file": pl.Utf8,
    "snapshot_date": pl.Date,
    "rbnz_series_id": pl.Utf8,
}
# `institution` is null for every table except BFSD, which is a panel
# (period x institution x metric) rather than a plain time series -- see
# rbnz/parsers/bfsd.py. Kept as a first-class column rather than folded into
# entity_label so panel data stays queryable by institution on its own.
#
# `entity_label_code` is the leading spreadsheet reference code stripped off
# entity_label (e.g. "A1", "F2.1") -- see rbnz.parsers.common.clean_entity_label.
# Null wherever the source label had no such code. This is a different code
# from entity_code/rbnz_series_id (RBNZ's own series id); it's local to the
# source spreadsheet's own formula cross-references. Null for BFSD, which
# discards this code entirely rather than keeping it (see rbnz/parsers/bfsd.py),
# and for M15, whose labels never had one.
#
# `entity_slug` is a human-friendly alternative key for the same entity, e.g.
# "USD.D" or "Income_statement.Profit_after_tax" instead of "EXR.DS11.D06" or
# "ISS.QAQD3" -- built from series_group/entity_label (or a table-specific
# recipe) by rbnz.parsers.common.assign_entity_slugs, unique within a
# table_code and usable anywhere entity_code is accepted (see rbnz/api/store.py).
# Unlike entity_label_code/institution, always populated -- entity_code stays
# the raw RBNZ id for provenance; entity_slug is purely a friendlier alias.

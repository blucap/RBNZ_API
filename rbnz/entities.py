"""Canonical entity identity for RBNZ series, decoupled from RBNZ's own series IDs.

RBNZ only populates ``Series Id`` for current-era files, so cross-era continuity
for a given currency (e.g. Australia across all three B13 files) has to be
established from the currency name itself. This table is that mapping, plus
sentinel codes for the non-currency columns every era table carries.

Extend this table when a new currency column appears in a source file; an
unmapped name raises rather than being silently dropped.
"""

TOTAL = "TOTAL"
SCALE_FACTOR = "SCALE_FACTOR"

CURRENCY_TO_ENTITY_CODE = {
    "Australia": "AUD",
    "United States": "USD",
    "Japan": "JPY",
    "United Kingdom": "GBP",
    "Germany": "DEM",
    "Euro Area": "EUR",
    "South Korea": "KRW",
    "China": "CNY",
    "Malaysia": "MYR",
    "Hong Kong": "HKD",
    "Indonesia": "IDR",
    "Thailand": "THB",
    "Singapore": "SGD",
    "Canada": "CAD",
    "Taiwan": "TWD",
    "India": "INR",
    "Philippines": "PHP",
    "Vietnam": "VND",
}


def resolve_entity_code(series_group: str, name: str) -> str:
    """Map a source label's (group, name) to a stable entity_code.

    `name` is the label text after stripping the leading "A1. " style prefix.
    Raises ValueError for an unrecognised currency name so a newly added
    currency column fails loudly instead of being silently dropped.
    """
    if series_group == "Weights":
        if name.startswith("Total"):
            return TOTAL
        try:
            return CURRENCY_TO_ENTITY_CODE[name]
        except KeyError:
            raise ValueError(
                f"Unrecognised currency name {name!r} — add it to "
                "CURRENCY_TO_ENTITY_CODE in rbnz/entities.py"
            ) from None
    if series_group == "Scale factor":
        return SCALE_FACTOR
    raise ValueError(f"resolve_entity_code called with unexpected series_group {series_group!r}")

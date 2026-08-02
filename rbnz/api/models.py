from datetime import date

from pydantic import BaseModel


class SeriesPoint(BaseModel):
    period: date
    value: float


class SeriesPointWithProvenance(SeriesPoint):
    source_file: str
    snapshot_date: date
    date_applied: date | None
    period_precision: str


class LongPoint(BaseModel):
    entity_code: str
    period: date
    value: float


class LongPointWithProvenance(LongPoint):
    source_file: str
    snapshot_date: date
    date_applied: date | None
    period_precision: str


class SeriesResponse(BaseModel):
    table_code: str
    entity_code: str
    entity_slug: str
    entity_label: str
    entity_label_code: str | None
    institution: str | None
    series_group: str
    unit: str | None
    count: int
    data: list[SeriesPoint] | list[SeriesPointWithProvenance]


class TableSummary(BaseModel):
    table_code: str
    row_count: int
    entity_count: int


class EntitySummary(BaseModel):
    entity_code: str
    entity_slug: str
    entity_label: str
    entity_label_code: str | None
    institution: str | None
    series_group: str
    unit: str | None
    rbnz_series_id: str | None
    period_min: date
    period_max: date
    row_count: int

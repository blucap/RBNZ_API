"""FastAPI serving layer for parsed RBNZ statistics.

Run locally with: uv run uvicorn rbnz.api.app:app --reload

Intentionally minimal -- no auth, no CORS, no pagination. Data is loaded once
at startup from data/parsed/*.parquet; restart the process to pick up newly
parsed tables.
"""

from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException, Query

from rbnz.api import store
from rbnz.api.models import (
    EntitySummary,
    LongPoint,
    LongPointWithProvenance,
    SeriesPoint,
    SeriesPointWithProvenance,
    SeriesResponse,
    TableSummary,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.store = store.load_store()
    yield


app = FastAPI(title="RBNZ statistics API", lifespan=lifespan)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/tables", response_model=list[TableSummary])
def tables():
    return store.list_tables(app.state.store)


@app.get("/tables/{table_code}/entities", response_model=list[EntitySummary])
def entities(table_code: str):
    result = store.list_entities(app.state.store, table_code)
    if not result:
        raise HTTPException(status_code=404, detail=f"Unknown table_code {table_code!r}")
    return result


@app.get("/tables/{table_code}/data")
def table_data(
    table_code: str,
    entity_code: list[str] | None = Query(None),
    start: date | None = None,
    end: date | None = None,
    include_provenance: bool = False,
) -> list[LongPoint] | list[LongPointWithProvenance]:
    if not store.table_exists(app.state.store, table_code):
        raise HTTPException(status_code=404, detail=f"Unknown table_code {table_code!r}")
    df = store.get_table_data(app.state.store, table_code, entity_code, start, end)
    point_model = LongPointWithProvenance if include_provenance else LongPoint
    return [point_model(**row) for row in df.to_dicts()]


@app.get("/series/{table_code}/{entity_code}", response_model=SeriesResponse)
def series(
    table_code: str,
    entity_code: str,
    start: date | None = None,
    end: date | None = None,
    include_provenance: bool = False,
):
    df = store.get_series(app.state.store, table_code, entity_code, start, end)
    if df.height == 0:
        raise HTTPException(
            status_code=404,
            detail=f"No data for table_code={table_code!r} entity_code={entity_code!r}",
        )
    point_model = SeriesPointWithProvenance if include_provenance else SeriesPoint
    first = df.row(0, named=True)
    return SeriesResponse(
        table_code=first["table_code"],
        entity_code=first["entity_code"],
        entity_slug=first["entity_slug"],
        entity_label=first["entity_label"],
        entity_label_code=first["entity_label_code"],
        institution=first["institution"],
        series_group=first["series_group"],
        unit=first["unit"],
        count=df.height,
        data=[point_model(**row) for row in df.to_dicts()],
    )

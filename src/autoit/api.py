"""Локальный API каталога. Запуск из корня проекта: python -m src.autoit.api"""
import os
from pathlib import Path
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from contextlib import contextmanager
from typing import Annotated, Literal

import psycopg
import uvicorn
from fastapi import FastAPI, HTTPException, Query
from psycopg.rows import dict_row
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .ownership import Scenario, calculate
from .import_csv import ask_password, connect

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100,
                                        pattern=r"^[^\x00]+$")]


class Filters(BaseModel):
    model_config = ConfigDict(extra="forbid")
    market_region: Text | None = None
    brand: Text | None = None
    model: Text | None = None
    body_type: Text | None = None
    transmission: Text | None = None
    fuel_type: Text | None = None
    drivetrain: Text | None = None
    min_power: int | None = Field(None, ge=0, le=2147483647, description="От, л.с.")
    max_power: int | None = Field(None, ge=0, le=2147483647, description="До, л.с.")
    sort: Literal["id", "brand", "model", "power_hp", "displacement_cc"] = "id"
    order: Literal["asc", "desc"] = "asc"
    page: int = Field(1, ge=1, le=1000000)
    page_size: int = Field(20, ge=1, le=100)


CATALOG = """
    FROM public.brands b
    JOIN public.models m ON m.brand_id = b.brand_id
    JOIN public.generations g ON g.model_id = m.model_id
    JOIN public.modifications v ON v.generation_id = g.generation_id
"""
TEXT_COLUMNS = {"market_region":"v.market_region", "brand": "b.name", "model": "m.name", "body_type": "v.body_type",
                "transmission": "v.transmission", "fuel_type": "v.fuel_type",
                "drivetrain": "v.drivetrain"}
SORT = {"id": "v.modification_id", "brand": "b.name", "model": "m.name",
        "power_hp": "v.power_hp", "displacement_cc": "v.displacement_cc"}


def search(db, filters):
    conditions, params = [], []
    for key, column in TEXT_COLUMNS.items():
        value = getattr(filters, key)
        if value is not None:
            conditions.append(f"lower({column}) = lower(%s)")
            params.append(value)
    for op, value in ((">=", filters.min_power), ("<=", filters.max_power)):
        if value is not None:
            conditions.append(f"v.power_hp {op} %s")
            params.append(value)

    source = CATALOG + (" WHERE " + " AND ".join(conditions) if conditions else "")
    direction = "DESC" if filters.order == "desc" else "ASC"
    ordering = f" ORDER BY {SORT[filters.sort]} {direction} NULLS LAST, v.modification_id"
    offset = (filters.page - 1) * filters.page_size
    total = db.execute("SELECT count(*) " + source, params).fetchone()[0]
    columns = """SELECT b.name AS brand, m.name AS model, g.generation_code,
                        g.start_year, g.end_year, b.origin_country, v.*,
                        COALESCE((SELECT json_agg(json_build_object(
                            'url', s.url, 'observed_on', s.observed_on, 'note', s.note)
                            ORDER BY s.observed_on DESC, s.source_id)
                            FROM public.modification_sources s
                            WHERE s.modification_id = v.modification_id), '[]'::json) AS sources """
    with db.cursor(row_factory=dict_row) as cur:
        cur.execute(columns + source + ordering + " LIMIT %s OFFSET %s",
                    [*params, filters.page_size, offset])
        return {"total": total, "page": filters.page, "page_size": filters.page_size,
                "items": cur.fetchall()}


def create_app(port, password):
    app = FastAPI(title="AutoIT", description="Каталог модификаций автомобилей")

    @contextmanager
    def reader():
        try:
            with connect(port, password) as db:
                # Итог и страница читаются из одного снимка данных.
                db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                db.execute("SET LOCAL statement_timeout = '5s'")
                yield db
        except (psycopg.Error, ValueError) as exc:
            raise HTTPException(503, "Каталог временно недоступен") from exc

    @app.get("/api/filter-options", summary="Доступные значения фильтров")
    def filter_options() -> dict[str, list[str]]:
        # Только фиксированные SQL-выражения из TEXT_COLUMNS.
        columns = ", ".join(
            f"array_agg(DISTINCT {col} ORDER BY {col}) FILTER (WHERE btrim({col}) <> '')"
            for col in TEXT_COLUMNS.values()
        )
        with reader() as db:
            values = db.execute("SELECT " + columns + CATALOG).fetchone()
        return {key: items or [] for key, items in zip(TEXT_COLUMNS, values)}

    @app.post("/api/ownership", summary="Рассчитать сценарий владения без сохранения")
    def ownership(scenario: Scenario):
        return calculate(scenario)

    @app.get("/health", summary="Проверить связь с каталогом")
    def health():
        with reader() as db:
            db.execute("SELECT v.modification_id " + CATALOG + " LIMIT 0")
            return {"status": "ok", "read_only": db.execute("SHOW transaction_read_only").fetchone()[0] == "on"}

    @app.get("/api/modifications", summary="Найти модификации")
    def modifications(filters: Annotated[Filters, Query()]):
        if (filters.min_power is not None and filters.max_power is not None
                and filters.min_power > filters.max_power):
            raise HTTPException(422, "min_power не может превышать max_power")
        with reader() as db:
            return search(db, filters)

    @app.get("/api/catalog/stats")
    def statistics():
        from .autodata.scale import quality
        with reader() as db:
            return quality(db)

    @app.get("/api/catalog/{kind}")
    def activity(kind: Literal["runs","conflicts","unmatched"],
                 limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        queries = {
            "runs": "SELECT * FROM public.collection_runs ORDER BY run_id DESC",
            "conflicts": """SELECT provider,url,observed_on,conflicts FROM public.autodata_observations
                            WHERE modification_id IS NULL ORDER BY received_at DESC,provider,fingerprint""",
            "unmatched": """SELECT provider,revision,row_no,reason,raw->>'url' AS url
                            FROM public.collection_review ORDER BY provider,revision,row_no"""
        }
        with reader() as db, db.cursor(row_factory=dict_row) as cur:
            cur.execute(queries[kind]+" LIMIT %s OFFSET %s",(limit,offset))
            return cur.fetchall()

    web = Path(__file__).with_name("web")
    app.mount("/assets", StaticFiles(directory=web), name="assets")

    @app.get("/", include_in_schema=False)
    def catalog():
        return FileResponse(web / "index.html", headers={
            "Content-Security-Policy": "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            "Cache-Control": "no-cache",
        })

    return app


if __name__ == "__main__":
    try:
        pg_port = int(os.getenv("AUTOIT_DB_PORT", "5432"))
        http_port = int(os.getenv("AUTOIT_HTTP_PORT", "8000"))
        secret = os.environ.pop("AUTOIT_DB_PASSWORD", None) or ask_password()
        with connect(pg_port, secret) as connection:
            connection.execute("SET TRANSACTION READ ONLY")
            connection.execute("SELECT v.modification_id " + CATALOG + " LIMIT 0")
    except (ValueError, psycopg.Error) as error:
        raise SystemExit(f"Не удалось открыть каталог — {error}") from None
    uvicorn.run(create_app(pg_port, secret), host="127.0.0.1", port=http_port, access_log=False)


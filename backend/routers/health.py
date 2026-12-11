"""Cek kesehatan server, untuk monitoring dan sebelum demo."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from .. import __version__
from ..core.clock import iso_utc
from ..schemas.common import ApiModel

router = APIRouter(tags=["Server"])


class HealthOut(ApiModel):
    status: Literal["ok", "degraded"]
    version: str
    env: str
    database: Literal["ok", "error"]
    mqtt_enabled: bool
    broker_connected: bool
    model_ready: bool
    time: str


@router.get(
    "/health",
    response_model=HealthOut,
    responses={503: {"model": HealthOut, "description": "Database tidak bisa diakses."}},
    summary="Cek kesehatan server",
)
async def health(request: Request) -> JSONResponse:
    app = request.app
    try:
        async with app.state.sessionmaker() as db:
            await db.execute(text("SELECT 1"))
        database = "ok"
    except SQLAlchemyError:
        database = "error"
    live = app.state.live
    body = HealthOut(
        status="ok" if database == "ok" else "degraded",
        version=__version__,
        env=app.state.settings.env,
        database=database,
        mqtt_enabled=live.mqtt_enabled,
        broker_connected=live.broker_connected,
        model_ready=live.model_ready,
        time=iso_utc(app.state.clock()),
    )
    return JSONResponse(body.model_dump(mode="json"), status_code=200 if database == "ok" else 503)

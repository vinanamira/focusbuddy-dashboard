"""Aplikasi FastAPI FocusBuddy.

Jalankan dari root repo:
    python -m uvicorn backend.main:app --reload --reload-dir backend

Dokumentasi API interaktif: http://localhost:8000/docs
Jalankan satu worker saja: status alat dan antrean WebSocket disimpan di memori proses.
"""

from __future__ import annotations

import logging
import secrets
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from . import __version__
from .core.clock import utcnow
from .core.errors import install_error_handlers
from .core.middleware import BodySizeLimitMiddleware
from .core.ratelimit import LoginLimiter
from .core.security import load_or_create_secret
from .core.settings import WEB_DIR, Settings, get_settings
from .db.engine import init_db, make_engine, make_sessionmaker
from .iot.focus_model import FocusModel
from .iot.hub import LiveHub
from .iot.ingest import Ingestor
from .iot.live import LiveState
from .iot.mqtt_bridge import ClientFactory, MqttBridge
from .routers import auth, health, iot, live, sessions, stats, users

log = logging.getLogger("focusbuddy.api")

DESCRIPTION = """
API untuk dashboard web FocusBuddy (`web/`) dan jalur data alat (ESP32 lewat MQTT atau HTTP).

1. Daftar atau masuk lewat **/api/auth**, lalu klik **Authorize** dan tempel `accessToken`.
2. Data alat masuk lewat MQTT (`FB_MQTT_ENABLED=true`) atau `POST /api/iot/*` dengan header `X-Device-Key`.
3. Data langsung: `GET /api/live` atau WebSocket `/api/live/ws`.
"""


def create_app(
    settings: Settings | None = None,
    *,
    clock: Callable[[], datetime] = utcnow,
    mqtt_client_factory: ClientFactory | None = None,
) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        engine = make_engine(settings.database_url)
        await init_db(engine)
        sessionmaker = make_sessionmaker(engine)
        live_state = LiveState(mqtt_enabled=settings.mqtt_enabled, broker=f"{settings.mqtt_host}:{settings.mqtt_port}")
        hub = LiveHub()
        focus = FocusModel(settings.model_path) if settings.model_enabled else None
        live_state.model_ready = bool(focus and focus.ready)
        live_state.model_error = focus.error if focus else "Model fokus dimatikan (FB_MODEL_ENABLED=false)."
        ingestor = Ingestor(
            live=live_state, hub=hub, sessionmaker=sessionmaker, clock=clock, target=settings.target, focus=focus
        )
        app.state.engine = engine
        app.state.sessionmaker = sessionmaker
        app.state.live = live_state
        app.state.hub = hub
        app.state.ingestor = ingestor
        app.state.bridge = None
        if settings.mqtt_enabled:
            bridge = MqttBridge(settings, ingestor, live_state, client_factory=mqtt_client_factory, clock=clock)
            await bridge.start()
            app.state.bridge = bridge
        try:
            yield
        finally:
            if app.state.bridge is not None:
                await app.state.bridge.stop()
            await engine.dispose()

    app = FastAPI(
        title="FocusBuddy API",
        version=__version__,
        description=DESCRIPTION,
        lifespan=lifespan,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.clock = clock
    app.state.login_limiter = LoginLimiter(settings.login_max_attempts, settings.login_window_s)
    secret = settings.secret_key.get_secret_value() or load_or_create_secret(settings.secret_key_file)
    if not secret:
        secret = secrets.token_urlsafe(48)
        log.warning(
            "Kunci token tidak bisa disimpan di %s: memakai kunci sementara. "
            "Semua orang harus masuk lagi setiap backend dijalankan ulang. Isi FB_SECRET_KEY untuk mengatasinya.",
            settings.secret_key_file,
        )
    app.state.jwt_secret = secret

    install_error_handlers(app)
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=settings.max_body_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Device-Key"],
        allow_credentials=False,  # token dikirim lewat header, bukan cookie
    )

    for module in (health, auth, users, sessions, stats, live, iot):
        app.include_router(module.router, prefix="/api")

    if settings.serve_web and WEB_DIR.is_dir():
        # Dipasang paling akhir supaya /api, /docs, dan /openapi.json tetap didahulukan.
        app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return app


app = create_app()

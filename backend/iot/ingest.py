"""Satu jalur untuk semua data alat, dari MQTT maupun HTTP:
validasi kontrak -> perbarui status langsung -> simpan ke sesi yang sedang berjalan -> siarkan ke WebSocket.

Data hanya disimpan kalau ada sesi berstatus running (lihat services.sessions.attachable).
Gagal simpan ke database tidak menghentikan status langsung: galatnya dicatat di log.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from focusbuddy.config import CLASSES, WINDOW_S

from ..core.clock import utcnow
from ..core.errors import ApiError
from ..core.settings import RoomTarget
from ..db.models import Prediction, SensorReading, SessionEvent, StudySession
from ..services import devices, sessions
from .contract import ContractError, Message, PredictionMessage, SensorMessage, VisionMessage, parse_message
from .focus_model import FocusModel, features
from .hub import LiveHub
from .live import LiveState

log = logging.getLogger("focusbuddy.iot")

AddFn = Callable[[AsyncSession, StudySession, datetime], Awaitable[list[SessionEvent]]]


@dataclass(frozen=True)
class IngestResult:
    accepted: bool
    stored: bool = False
    session_id: str | None = None


class Ingestor:
    def __init__(
        self,
        *,
        live: LiveState,
        hub: LiveHub,
        sessionmaker: async_sessionmaker[AsyncSession],
        clock: Callable[[], datetime] = utcnow,
        target: RoomTarget | None = None,
        focus: FocusModel | None = None,
    ) -> None:
        self.live = live
        self.hub = hub
        self.sessionmaker = sessionmaker
        self.clock = clock
        self.target = target or RoomTarget()
        self.focus = focus
        self._window: list[dict] = []  # fitur bacaan sensor yang belum ditebak model
        self._window_start: float | None = None
        self._window_last: float | None = None

    def reject(self, topic: str, reason: str, now: datetime | None = None) -> None:
        now = now or self.clock()
        self.live.record_invalid(topic, reason, now.timestamp())
        log.warning("Pesan %s ditolak: %s", topic, reason)

    async def handle_raw(self, topic: str, payload: bytes | str, received_at: datetime | None = None) -> IngestResult:
        now = received_at or self.clock()
        try:
            msg = parse_message(topic, payload)
        except ContractError as exc:
            self.reject(topic, str(exc), now)
            return IngestResult(accepted=False)
        return await self.handle(msg, now)

    async def handle(self, msg: Message, now: datetime | None = None) -> IngestResult:
        now = now or self.clock()
        ts = now.timestamp()
        if isinstance(msg, VisionMessage):
            self.live.apply_vision(msg, ts)
            self.hub.publish(
                "vision",
                {"label": msg.label, "scores": dict(msg.scores), "phoneVisible": self.live.phone_visible(ts)},
                at=now,
            )
            return IngestResult(accepted=True)

        if isinstance(msg, SensorMessage):
            prev_state = self.live.timer_state
            change = self.live.apply_sensor(msg, ts)
            if msg.timer_state != prev_state:
                await self._follow_device(msg.timer_state, now)  # sebelum disimpan: bacaan pertama ikut sesi baru

            async def add(db: AsyncSession, s: StudySession, at: datetime) -> list[SessionEvent]:
                return self._add_sensor(db, s, at, msg, change)

            # Pencatatan mengikuti sesi di web (Mulai sesi sampai Akhiri sesi), bukan session_active dari alat:
            # ESP32 dianggap menyala terus untuk deteksi, keputusan timer di tangan pengguna.
            result = await self._store(now, add)
            self.hub.publish(
                "sensor",
                {
                    "sensor": self.live.sensor,
                    "dock": self.live.dock,
                    "timerState": msg.timer_state,
                    "elapsedS": msg.elapsed_s,
                    "durationS": msg.duration_s,
                    "deviceSessionId": self.live.device_session_id,
                },
                at=now,
            )
            await self._predict_focus(msg, now)
            return result

        self.live.apply_prediction(msg, ts)

        async def add_pred(db: AsyncSession, s: StudySession, at: datetime) -> list[SessionEvent]:
            return await self._add_prediction(db, s, at, msg)

        result = await self._store(now, add_pred)
        self.hub.publish(
            "prediction",
            {
                "label": msg.label,
                "proba": dict(msg.proba),
                "windowStartS": msg.window_start_s,
                "deviceSessionId": msg.session_id,
            },
            at=now,
        )
        return result

    async def _predict_focus(self, msg: SensorMessage, now: datetime) -> None:
        """Model fokus di backend: kumpulkan bacaan selama WINDOW_S detik, lalu kirim rata-rata peluangnya."""
        if self.focus is None or not self.focus.ready:
            return
        if msg.light is None and msg.temperature is None and msg.humidity is None:
            return
        ts = now.timestamp()
        if self._window_last is not None and ts - self._window_last > 2 * WINDOW_S:
            self._window, self._window_start = [], None  # alat sempat berhenti: jangan campur bacaan lama
        self._window_last = ts
        if self._window_start is None:
            self._window_start = ts
        self._window.append(features(msg.light, msg.temperature, msg.humidity, msg.motion))
        if ts - self._window_start < WINDOW_S:
            return
        rows, self._window, self._window_start = self._window, [], None
        try:
            proba = await asyncio.to_thread(self.focus.mean_proba, rows)
        except Exception:
            log.exception("Model fokus gagal menebak")
            return
        pred = PredictionMessage.model_validate(
            {
                "session_id": msg.session_id,
                "window_start_s": float(msg.elapsed_s or 0),
                "label": max(CLASSES, key=lambda c: proba[c]),
                "proba": proba,
            }
        )
        await self.handle(pred, now)

    async def _follow_device(self, state: str, now: datetime) -> None:
        """Sesi mengikuti alat: kamera memulai (running), menjeda (paused), dan alat mengakhiri (idle/completed) sesi.

        Hanya dipanggil saat status alat berubah. Sesi disimpan atas nama akun alat dan terlihat di semua akun,
        karena alatnya hanya satu (lihat services/devices.py). Kabarnya dikirim ke semua akun yang membuka web.
        """
        try:
            async with self.sessionmaker() as db:
                user_id = await devices.device_user_id(db)
                s = await sessions.get_open(db, user_id)
                if state == "running":
                    if s is None:
                        if await sessions.any_open(db):  # satu meja, satu sesi: data ikut sesi yang sudah berjalan
                            return
                        s = await sessions.start_from_device(db, user_id, now)
                    elif s.status == "paused":
                        s = await sessions.resume(db, s, now)
                    else:
                        return
                    data: dict[str, object] = sessions.to_active_out(s, now).model_dump(mode="json")
                elif state == "paused":
                    if s is None or s.status != "running":
                        return
                    data = sessions.to_active_out(await sessions.pause(db, s, now), now).model_dump(mode="json")
                else:
                    if s is None:
                        return
                    await sessions.end(db, s, now, self.target)
                    data = {"id": s.id, "status": "completed"}
        except (SQLAlchemyError, ApiError):
            log.exception("Gagal mengikuti status sesi dari alat (%s)", state)
            return
        self.hub.publish("session", data, at=now)

    async def _store(self, now: datetime, add: AddFn) -> IngestResult:
        try:
            async with self.sessionmaker() as db:
                s = await sessions.attachable(db)
                if s is None:
                    return IngestResult(accepted=True)
                events = await add(db, s, now)
                await db.commit()
                # Sesi alat terlihat di semua akun, jadi kejadiannya dikirim ke semua yang membuka web.
                session_id, user_id = s.id, (None if s.method == "alat" else s.user_id)
        except SQLAlchemyError:
            log.exception("Gagal menyimpan data alat ke database")
            return IngestResult(accepted=True)
        for ev in events:
            self.hub.publish(
                "event",
                {"sessionId": session_id, "kind": ev.kind, "tS": ev.t_s, "text": ev.text, "level": ev.level},
                at=now,
                user_id=user_id,
            )
        return IngestResult(accepted=True, stored=True, session_id=session_id)

    @staticmethod
    def _add_sensor(
        db: AsyncSession, s: StudySession, now: datetime, msg: SensorMessage, change: str | None
    ) -> list[SessionEvent]:
        db.add(
            SensorReading(
                session_id=s.id,
                received_at=now,
                t_s=round(sessions.elapsed(s, now), 1),
                device_session_id=msg.session_id,
                timer_state=msg.timer_state,
                elapsed_s=msg.elapsed_s,
                light=msg.light,
                temperature=msg.temperature,
                humidity=msg.humidity,
                motion=msg.motion,
                dock=msg.dock,
            )
        )
        if msg.session_id is not None:
            s.device_session_id = msg.session_id
        events = []
        if change == "pickup":
            events.append(sessions.new_event(s, kind="pickup", text=sessions.PICKUP_TEXT, level="MODERATE", now=now))
        elif change == "return":
            events.append(sessions.new_event(s, kind="return", text=sessions.RETURN_TEXT, level="HIGH", now=now))
        db.add_all(events)
        return events

    @staticmethod
    async def _add_prediction(
        db: AsyncSession, s: StudySession, now: datetime, msg: PredictionMessage
    ) -> list[SessionEvent]:
        prev = await db.scalar(
            select(Prediction.label)
            .where(Prediction.session_id == s.id)
            .order_by(Prediction.received_at.desc(), Prediction.id.desc())
            .limit(1)
        )
        db.add(
            Prediction(
                session_id=s.id,
                received_at=now,
                t_s=round(sessions.elapsed(s, now), 1),
                window_start_s=msg.window_start_s,
                label=msg.label,
                proba=dict(msg.proba),
                features=dict(msg.features),
            )
        )
        events = []
        if prev is not None and prev != msg.label:
            text = sessions.level_change_text(msg.label, prev)
            events.append(sessions.new_event(s, kind="level", text=text, level=msg.label, now=now))
        db.add_all(events)
        return events

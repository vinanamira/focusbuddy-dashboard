"""Sesi belajar: mulai, jeda, lanjut, akhiri, riwayat, dan bentuk JSON-nya untuk web."""

from __future__ import annotations

import secrets
from collections.abc import Sequence
from dataclasses import asdict
from datetime import datetime, tzinfo

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from focusbuddy.config import CLASS_NAME, CLASSES

from ..core.clock import active_seconds, clock_text, epoch_ms, hhmm
from ..core.errors import ApiError
from ..core.settings import RoomTarget
from ..db.models import Prediction, SensorReading, SessionEvent, StudySession
from ..schemas.common import METHOD_NAME
from ..schemas.sessions import (
    ActiveSessionOut,
    ProgressEvent,
    ProgressReading,
    SessionOut,
    SessionProgressOut,
    SessionStart,
    TempStats,
)
from . import devices
from .stats import DoneSession
from .summary import PredictionPoint, ReadingPoint, summarize

PROGRESS_WINDOW_S = 300  # data sensor yang dikirim ke halaman Sesi: 5 menit terakhir
PICKUP_TEXT = "HP diangkat dari tempatnya"
RETURN_TEXT = "HP kembali ke tempatnya"


def new_session_id() -> str:
    return secrets.token_hex(8)


def elapsed(s: StudySession, now: datetime) -> float:
    return active_seconds(s.started_at, now, paused_at=s.paused_at, paused_total_s=s.paused_total_s)


def level_change_text(label: str, prev: str) -> str:
    arah = "naik" if CLASSES.index(label) > CLASSES.index(prev) else "turun"
    return f"Distraksi {arah} ke {CLASS_NAME[label].lower()}"


def new_event(s: StudySession, *, kind: str, text: str, level: str, now: datetime) -> SessionEvent:
    return SessionEvent(session_id=s.id, at=now, t_s=round(elapsed(s, now), 1), kind=kind, text=text, level=level)


def _open_conflict() -> ApiError:
    return ApiError(
        409,
        "Masih ada sesi yang belum selesai. Akhiri atau batalkan dulu sebelum mulai sesi baru.",
        "session_open",
    )


def _require_open(s: StudySession) -> None:
    if s.status == "completed":
        raise ApiError(409, "Sesi ini sudah selesai. Lihat ringkasannya di Riwayat.", "session_completed")


# ---------------------------------------------------------------------------
# Ambil data
# ---------------------------------------------------------------------------
async def visible_owners(db: AsyncSession, user_id: int) -> list[int]:
    """Akun yang sesinya terlihat oleh pengguna ini: dirinya dan akun alat (alatnya satu, dipakai bersama)."""
    return [user_id, await devices.device_user_id(db)]


async def get_open(db: AsyncSession, user_id: int) -> StudySession | None:
    return await db.scalar(
        select(StudySession)
        .where(StudySession.user_id.in_(await visible_owners(db, user_id)), StudySession.status != "completed")
        .order_by(StudySession.started_at.desc())
        .limit(1)
    )


async def any_open(db: AsyncSession) -> bool:
    return await db.scalar(select(StudySession.id).where(StudySession.status != "completed").limit(1)) is not None


async def get_owned(db: AsyncSession, user_id: int, session_id: str, *, write: bool = False) -> StudySession:
    """Sesi milik pengguna atau sesi alat. write=True: sesi alat hanya boleh diubah oleh alat, bukan dari web."""
    s = await db.get(StudySession, session_id)
    if s is None or s.user_id not in await visible_owners(db, user_id):
        # milik orang lain juga 404, supaya ID orang lain tidak bisa ditebak
        raise ApiError(404, "Sesi tidak ditemukan. Mungkin sudah dihapus atau ID-nya salah.", "session_not_found")
    if write and s.user_id != user_id:
        raise ApiError(
            409, "Sesi ini dimulai dan diatur alat, jadi tidak bisa diubah dari web.", "session_device_managed"
        )
    return s


async def attachable(db: AsyncSession) -> StudySession | None:
    """Sesi berjalan paling baru: ke sinilah data alat disimpan.

    Satu alat dipakai satu meja, jadi yang terakhir menekan Mulai Sesi dianggap sedang duduk di depannya.
    Sesi yang dijeda tidak menerima data.
    """
    return await db.scalar(
        select(StudySession)
        .where(StudySession.status == "running")
        .order_by(StudySession.started_at.desc(), StudySession.id.desc())
        .limit(1)
    )


async def events_for(db: AsyncSession, session_ids: Sequence[str]) -> dict[str, list[SessionEvent]]:
    out: dict[str, list[SessionEvent]] = {sid: [] for sid in session_ids}
    if not session_ids:
        return out
    rows = await db.scalars(
        select(SessionEvent).where(SessionEvent.session_id.in_(session_ids)).order_by(SessionEvent.at, SessionEvent.id)
    )
    for ev in rows:
        out[ev.session_id].append(ev)
    return out


async def list_done(
    db: AsyncSession,
    user_id: int,
    *,
    method: str = "all",
    limit: int = 20,
    offset: int = 0,
    start_utc: datetime | None = None,
    end_utc: datetime | None = None,
) -> tuple[list[StudySession], int]:
    conds = [StudySession.user_id.in_(await visible_owners(db, user_id)), StudySession.status == "completed"]
    if method != "all":
        conds.append(StudySession.method == method)
    if start_utc is not None:
        conds.append(StudySession.started_at >= start_utc)
    if end_utc is not None:
        conds.append(StudySession.started_at < end_utc)
    total = await db.scalar(select(func.count()).select_from(StudySession).where(*conds)) or 0
    rows = await db.scalars(
        select(StudySession).where(*conds).order_by(StudySession.started_at.desc()).limit(limit).offset(offset)
    )
    return list(rows), total


async def load_done(db: AsyncSession, user_id: int, tz: tzinfo) -> list[DoneSession]:
    rows = await db.execute(
        select(
            StudySession.started_at,
            StudySession.minutes,
            StudySession.level,
            StudySession.score,
            StudySession.temp_avg,
            StudySession.light,
        ).where(StudySession.user_id.in_(await visible_owners(db, user_id)), StudySession.status == "completed")
    )
    return [
        DoneSession(
            day=r.started_at.astimezone(tz).date(),
            minutes=r.minutes or 0,
            level=r.level,
            score=r.score,
            temp_avg=r.temp_avg,
            light=r.light,
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# Siklus hidup sesi
# ---------------------------------------------------------------------------
async def start(db: AsyncSession, user_id: int, payload: SessionStart, now: datetime) -> StudySession:
    if await get_open(db, user_id) is not None:
        raise _open_conflict()
    s = StudySession(
        id=new_session_id(),
        user_id=user_id,
        method=payload.method,
        preset=payload.preset,
        cycles_target=payload.cycles,
        buzzer=payload.buzzer,
        location=payload.location,
        status="running",
        started_at=now,
        paused_total_s=0.0,
    )
    db.add(s)
    try:
        await db.flush()
        db.add(new_event(s, kind="start", text=f"Sesi {METHOD_NAME[s.method]} dimulai", level="INFO", now=now))
        await db.commit()
    except IntegrityError:  # dua permintaan mulai bersamaan: indeks unik menolak yang kedua
        await db.rollback()
        raise _open_conflict() from None
    return s


async def start_from_device(db: AsyncSession, user_id: int, now: datetime) -> StudySession:
    """Kamera melihat pengguna duduk belajar. Alat tidak mengirim metode atau durasi, jadi dicatat sebagai sesi alat."""
    payload = SessionStart.model_construct(method="alat", preset=None, cycles=None, buzzer=False, location="Kamar")
    return await start(db, user_id, payload, now)


async def pause(db: AsyncSession, s: StudySession, now: datetime) -> StudySession:
    _require_open(s)
    if s.status == "paused":
        raise ApiError(409, "Sesi sudah dijeda. Pakai resume untuk melanjutkan.", "session_paused")
    db.add(new_event(s, kind="pause", text="Sesi dijeda", level="INFO", now=now))
    s.status = "paused"
    s.paused_at = now
    await db.commit()
    return s


def _close_pause(s: StudySession, now: datetime) -> None:
    if s.paused_at is not None:
        s.paused_total_s += max(0.0, (now - s.paused_at).total_seconds())
        s.paused_at = None


async def resume(db: AsyncSession, s: StudySession, now: datetime) -> StudySession:
    _require_open(s)
    if s.status == "running":
        raise ApiError(409, "Sesi sedang berjalan, tidak perlu dilanjutkan.", "session_running")
    _close_pause(s, now)
    s.status = "running"
    db.add(new_event(s, kind="resume", text="Sesi dilanjutkan", level="INFO", now=now))
    await db.commit()
    return s


async def end(db: AsyncSession, s: StudySession, now: datetime, target: RoomTarget) -> StudySession:
    _require_open(s)
    _close_pause(s, now)
    act = elapsed(s, now)

    readings = await db.scalars(
        select(SensorReading)
        .where(SensorReading.session_id == s.id)
        .order_by(SensorReading.received_at, SensorReading.id)
    )
    preds = await db.scalars(
        select(Prediction).where(Prediction.session_id == s.id).order_by(Prediction.received_at, Prediction.id)
    )
    pickups = await db.scalars(
        select(SessionEvent.t_s).where(SessionEvent.session_id == s.id, SessionEvent.kind == "pickup")
    )
    summary = summarize(
        active_s=act,
        preset=s.preset,
        cycles_target=s.cycles_target,
        readings=[ReadingPoint(r.t_s, r.light, r.temperature, r.humidity, r.motion, r.dock) for r in readings],
        predictions=[PredictionPoint(p.t_s, p.label, p.proba or {}) for p in preds],
        pickup_times=list(pickups),
        target=target,
    )
    for key, value in asdict(summary).items():
        setattr(s, key, value)
    s.active_s = round(act, 1)
    s.status = "completed"
    s.ended_at = now
    text = (
        f"Sesi selesai · fokus terpanjang {clock_text(summary.streak_s)}"
        if summary.streak_s is not None
        else "Sesi selesai · ringkasan tersimpan"
    )
    db.add(new_event(s, kind="end", text=text, level="INFO", now=now))
    await db.commit()
    return s


async def progress(db: AsyncSession, s: StudySession, now: datetime) -> SessionProgressOut:
    act = s.active_s if s.status == "completed" and s.active_s is not None else elapsed(s, now)
    events = (await events_for(db, [s.id]))[s.id]
    level = await db.scalar(
        select(Prediction.label)
        .where(Prediction.session_id == s.id)
        .order_by(Prediction.received_at.desc(), Prediction.id.desc())
        .limit(1)
    )
    readings = await db.scalars(
        select(SensorReading)
        .where(SensorReading.session_id == s.id, SensorReading.t_s >= act - PROGRESS_WINDOW_S)
        .order_by(SensorReading.received_at, SensorReading.id)
    )
    return SessionProgressOut(
        id=s.id,
        status=s.status,
        elapsed_s=round(act, 1),
        pickups=sum(1 for e in events if e.kind == "pickup"),
        level=level,
        events=[ProgressEvent(t_s=e.t_s, kind=e.kind, text=e.text, level=e.level) for e in events],
        readings=[
            ProgressReading(t_s=r.t_s, light=r.light, temperature=r.temperature, humidity=r.humidity, motion=r.motion)
            for r in readings
        ],
    )


async def delete(db: AsyncSession, s: StudySession) -> None:
    await db.delete(s)  # data sensor, prediksi, dan kejadian ikut terhapus (ON DELETE CASCADE)
    await db.commit()


# ---------------------------------------------------------------------------
# Bentuk JSON
# ---------------------------------------------------------------------------
def to_active_out(s: StudySession, now: datetime) -> ActiveSessionOut:
    return ActiveSessionOut(
        id=s.id,
        method=s.method,
        preset=s.preset,
        cycles=s.cycles_target,
        buzzer=s.buzzer,
        location=s.location,
        status=s.status,
        started_at=epoch_ms(s.started_at),
        paused_at=epoch_ms(s.paused_at) if s.paused_at else None,
        paused_total=int(s.paused_total_s * 1000),
        elapsed_s=round(elapsed(s, now), 1),
        device_session_id=s.device_session_id,
    )


def _round(value: float | None) -> int | None:
    return None if value is None else round(value)


def to_session_out(s: StudySession, events: Sequence[SessionEvent], tz: tzinfo) -> SessionOut:
    return SessionOut(
        id=s.id,
        date=s.started_at,
        ended_at=s.ended_at,
        start=hhmm(s.started_at, tz),
        end=hhmm(s.ended_at, tz) if s.ended_at else None,
        method=s.method,
        preset=s.preset,
        cycles=s.cycles_done,
        cycles_target=s.cycles_target,
        minutes=s.minutes or 0,
        pickups=s.pickups,
        level=s.level,
        score=s.score,
        location=s.location,
        streak=clock_text(s.streak_s) if s.streak_s is not None else None,
        temp=TempStats(avg=s.temp_avg, min=s.temp_min, max=s.temp_max),
        humidity=_round(s.humidity),
        light=_round(s.light),
        motion=s.motion,
        report=s.report or "",
        pattern=s.pattern or [],
        pattern_heights=s.pattern_heights or [],
        events=[(hhmm(e.at, tz), e.text, e.level) for e in events],
        data_source=s.data_source or "none",
    )

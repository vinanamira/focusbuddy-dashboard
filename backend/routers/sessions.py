"""Sesi belajar: mulai, jeda, lanjut, akhiri, riwayat, hapus."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Path, Query, Request, Response, status

from ..core.errors import ApiError
from ..deps import Clock, CurrentUser, DbSession, SettingsDep
from ..schemas.common import error_responses
from ..schemas.sessions import ActiveSessionOut, SessionListOut, SessionOut, SessionProgressOut, SessionStart
from ..services import sessions

router = APIRouter(prefix="/sessions", tags=["Sesi"], responses=error_responses(401))

SessionId = Annotated[str, Path(pattern=r"^[0-9a-f]{16}$", description="ID sesi, 16 karakter heksadesimal.")]


def _notify(request: Request, user_id: int, data: dict[str, object], now: datetime) -> None:
    """Kabari tab lain milik pengguna yang sama lewat WebSocket."""
    request.app.state.hub.publish("session", data, at=now, user_id=user_id)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    response_model=ActiveSessionOut,
    responses=error_responses(409, 422),
    summary="Mulai sesi",
)
async def start_session(
    payload: SessionStart, request: Request, user: CurrentUser, db: DbSession, clock: Clock
) -> ActiveSessionOut:
    now = clock()
    out = sessions.to_active_out(await sessions.start(db, user.id, payload, now), now)
    _notify(request, user.id, out.model_dump(mode="json"), now)
    return out


@router.get(
    "/active", response_model=ActiveSessionOut, responses=error_responses(404), summary="Sesi yang sedang berjalan"
)
async def active_session(user: CurrentUser, db: DbSession, clock: Clock) -> ActiveSessionOut:
    s = await sessions.get_open(db, user.id)
    if s is None:
        raise ApiError(
            404, "Belum ada sesi berjalan. Sesi mulai sendiri saat kamera melihatmu duduk belajar.", "no_active_session"
        )
    return sessions.to_active_out(s, clock())


@router.post(
    "/{session_id}/pause",
    response_model=ActiveSessionOut,
    responses=error_responses(404, 409, 422),
    summary="Jeda sesi",
)
async def pause_session(
    session_id: SessionId, request: Request, user: CurrentUser, db: DbSession, clock: Clock
) -> ActiveSessionOut:
    now = clock()
    s = await sessions.pause(db, await sessions.get_owned(db, user.id, session_id, write=True), now)
    out = sessions.to_active_out(s, now)
    _notify(request, user.id, out.model_dump(mode="json"), now)
    return out


@router.post(
    "/{session_id}/resume",
    response_model=ActiveSessionOut,
    responses=error_responses(404, 409, 422),
    summary="Lanjutkan sesi",
)
async def resume_session(
    session_id: SessionId, request: Request, user: CurrentUser, db: DbSession, clock: Clock
) -> ActiveSessionOut:
    now = clock()
    s = await sessions.resume(db, await sessions.get_owned(db, user.id, session_id, write=True), now)
    out = sessions.to_active_out(s, now)
    _notify(request, user.id, out.model_dump(mode="json"), now)
    return out


@router.post(
    "/{session_id}/end",
    response_model=SessionOut,
    responses=error_responses(404, 409, 422),
    summary="Akhiri sesi",
    description="Hitung ringkasan dari data alat yang masuk selama sesi, lalu simpan ke Riwayat.",
)
async def end_session(
    session_id: SessionId, request: Request, user: CurrentUser, db: DbSession, settings: SettingsDep, clock: Clock
) -> SessionOut:
    now = clock()
    s = await sessions.end(db, await sessions.get_owned(db, user.id, session_id, write=True), now, settings.target)
    events = await sessions.events_for(db, [s.id])
    _notify(request, user.id, {"id": s.id, "status": "completed"}, now)
    return sessions.to_session_out(s, events[s.id], settings.tz)


@router.get("", response_model=SessionListOut, responses=error_responses(422), summary="Riwayat sesi")
async def list_sessions(
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    method: Literal["all", "pomodoro", "bebas"] = "all",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0, le=100_000)] = 0,
    date_from: Annotated[date | None, Query(alias="from", description="Tanggal lokal, YYYY-MM-DD.")] = None,
    date_to: Annotated[date | None, Query(alias="to", description="Tanggal lokal, YYYY-MM-DD (ikut dihitung).")] = None,
) -> SessionListOut:
    if date_from and date_to and date_from > date_to:
        raise ApiError(422, "Tanggal 'from' harus sebelum atau sama dengan 'to'.", "validation_error")
    tz = settings.tz
    start_utc = datetime.combine(date_from, time.min, tzinfo=tz).astimezone(UTC) if date_from else None
    end_utc = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(UTC) if date_to else None
    items, total = await sessions.list_done(
        db, user.id, method=method, limit=limit, offset=offset, start_utc=start_utc, end_utc=end_utc
    )
    events = await sessions.events_for(db, [s.id for s in items])
    return SessionListOut(
        items=[sessions.to_session_out(s, events[s.id], tz) for s in items], total=total, limit=limit, offset=offset
    )


@router.get(
    "/{session_id}/progress",
    response_model=SessionProgressOut,
    responses=error_responses(404, 422),
    summary="Data sesi sejauh ini",
    description="Kejadian, jumlah HP diangkat, prediksi terakhir, dan sensor 5 menit terakhir. Dipakai halaman Sesi.",
)
async def session_progress(session_id: SessionId, user: CurrentUser, db: DbSession, clock: Clock) -> SessionProgressOut:
    return await sessions.progress(db, await sessions.get_owned(db, user.id, session_id), clock())


@router.get(
    "/{session_id}", response_model=SessionOut, responses=error_responses(404, 409, 422), summary="Ringkasan satu sesi"
)
async def get_session(session_id: SessionId, user: CurrentUser, db: DbSession, settings: SettingsDep) -> SessionOut:
    s = await sessions.get_owned(db, user.id, session_id)
    if s.status != "completed":
        raise ApiError(
            409,
            "Sesi ini masih berjalan, ringkasannya belum ada. Lihat GET /api/sessions/active.",
            "session_not_finished",
        )
    events = await sessions.events_for(db, [s.id])
    return sessions.to_session_out(s, events[s.id], settings.tz)


@router.delete(
    "/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=error_responses(404, 422),
    summary="Hapus atau batalkan sesi",
    description="Sesi selesai dihapus dari Riwayat. Sesi yang masih berjalan dibatalkan tanpa disimpan.",
)
async def delete_session(
    session_id: SessionId, request: Request, user: CurrentUser, db: DbSession, clock: Clock
) -> Response:
    s = await sessions.get_owned(db, user.id, session_id, write=True)
    await sessions.delete(db, s)
    _notify(request, user.id, {"id": session_id, "status": "deleted"}, clock())
    return Response(status_code=status.HTTP_204_NO_CONTENT)

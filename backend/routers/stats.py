"""Ringkasan Beranda dan isi lengkap FB.data untuk dashboard web."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, Request

from ..deps import Clock, CurrentUser, DbSession, SettingsDep
from ..schemas.common import error_responses
from ..schemas.live import DeviceInfo
from ..schemas.stats import DashboardOut, Range, RangeSummary, SummaryAll, TargetOut, TrendDay
from ..schemas.users import PreferencesOut, UserOut
from ..services import sessions, stats, users
from .live import device_info

router = APIRouter(tags=["Statistik"], responses=error_responses(401))


@router.get("/stats/summary", response_model=RangeSummary, responses=error_responses(422), summary="Ringkasan belajar")
async def summary(
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    clock: Clock,
    range_: Annotated[Range, Query(alias="range")] = "week",
) -> RangeSummary:
    done = await sessions.load_done(db, user.id, settings.tz)
    return RangeSummary.model_validate(stats.range_summary(done, range_, clock().astimezone(settings.tz).date()))


@router.get(
    "/stats/trend", response_model=list[TrendDay], responses=error_responses(422), summary="Menit fokus per hari"
)
async def trend(
    user: CurrentUser,
    db: DbSession,
    settings: SettingsDep,
    clock: Clock,
    days: Annotated[int, Query(ge=1, le=31)] = 7,
) -> list[TrendDay]:
    done = await sessions.load_done(db, user.id, settings.tz)
    today = clock().astimezone(settings.tz).date()
    return [TrendDay.model_validate(d) for d in stats.trend(done, today, days)]


@router.get(
    "/dashboard",
    response_model=DashboardOut,
    summary="Semua data Beranda",
    description="Isi FB.data untuk semua halaman web (dimuat web/assets/js/app.js saat halaman dibuka).",
)
async def dashboard(
    request: Request, user: CurrentUser, db: DbSession, settings: SettingsDep, clock: Clock
) -> DashboardOut:
    now = clock()
    today = now.astimezone(settings.tz).date()
    done = await sessions.load_done(db, user.id, settings.tz)
    open_s = await sessions.get_open(db, user.id)
    live = request.app.state.live
    env, _ = live.env(settings.target, now.timestamp())
    device: DeviceInfo = device_info(request, now)
    recent, _ = await sessions.list_done(db, user.id, limit=20)
    events = await sessions.events_for(db, [s.id for s in recent])
    by_key = {d.key: d for d in device.devices}
    flow = [
        {"name": by_key[k].name, "sub": f"{by_key[k].badge} · {by_key[k].detail}", "dot": by_key[k].state == "ok"}
        for k in ("sensor", "camera", "model")
    ]
    flow.append({"name": "Aplikasi FocusBuddy", "sub": "Terhubung", "dot": True})
    return DashboardOut(
        user=UserOut.model_validate(user),
        prefs=PreferencesOut.model_validate(await users.get_preferences(db, user.id)),
        active=sessions.to_active_out(open_s, now) if open_s else None,
        device=device,
        summary=SummaryAll(**{k: stats.range_summary(done, k, today) for k in ("today", "week", "all")}),
        trend7=stats.trend(done, today, 7),
        env=env,
        insight=stats.insight(done, settings.target),
        flow=flow,
        target=TargetOut(**settings.target.model_dump()),
        sensors_start=live.sensor,
        sessions=[sessions.to_session_out(s, events[s.id], settings.tz) for s in recent],
    )

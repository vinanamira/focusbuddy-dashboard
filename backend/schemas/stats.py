"""Ringkasan Beranda dan isi lengkap FB.data untuk dashboard web."""

from __future__ import annotations

import datetime as dt
from typing import Literal

from pydantic import Field

from .common import ApiModel, Level
from .live import DeviceInfo, EnvNow, SensorNow
from .sessions import ActiveSessionOut, SessionOut
from .users import PreferencesOut, UserOut

Range = Literal["today", "week", "all"]


class RangeSummary(ApiModel):
    """Bentuknya sama dengan FB.data.summary.<rentang> di web."""

    sessions: int
    focus_min: int
    avg_min: int
    avg_score: int | None = Field(description="Rata-rata skor fokus; kosong kalau belum ada sesi berdata alat.")
    streak: int = Field(description="Hari berturut-turut dengan minimal satu sesi.")
    delta: str
    title: str
    text: str


class SummaryAll(ApiModel):
    today: RangeSummary
    week: RangeSummary
    all: RangeSummary


class TrendDay(ApiModel):
    d: str = Field(description="Nama hari singkat: Sen, Sel, Rab, Kam, Jum, Sab, Min.")
    date: dt.date
    min: int = Field(description="Total menit fokus hari itu.")
    level: Level | None = Field(description="Kosong kalau tidak ada sesi berdata alat hari itu.")


class Insight(ApiModel):
    text: str
    tags: list[str]
    source: Literal["rule", "none"] = Field(description="rule = aturan sederhana (belum LLM), none = data belum cukup.")


class FlowNode(ApiModel):
    name: str
    sub: str
    dot: bool = False


class TargetOut(ApiModel):
    temp_max: float
    temp_ideal: float
    hum_min: float
    hum_max: float
    light_min: float


class DashboardOut(ApiModel):
    """Isi FB.data untuk web (dimuat web/assets/js/api.js) dalam satu panggilan."""

    user: UserOut
    prefs: PreferencesOut
    active: ActiveSessionOut | None = Field(description="Sesi yang belum selesai, kosong kalau tidak ada.")
    device: DeviceInfo
    summary: SummaryAll
    trend7: list[TrendDay]
    env: EnvNow | None
    insight: Insight
    flow: list[FlowNode]
    target: TargetOut
    sensors_start: SensorNow | None
    sessions: list[SessionOut]

"""Sesi belajar: mulai, jeda, lanjut, akhiri, riwayat."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from .common import MAX_CYCLES, ApiInput, ApiModel, EventLevel, Level, Method, Place, Preset, StartMethod


class SessionStart(ApiInput):
    """Pomodoro wajib punya preset dan cycles. Untuk Fokus Bebas keduanya diabaikan (disimpan kosong)."""

    method: StartMethod
    preset: Preset | None = None
    cycles: int | None = Field(None, ge=1, le=MAX_CYCLES, description="Target putaran Pomodoro.")
    buzzer: bool = True
    location: Place = "Kamar"

    @model_validator(mode="after")
    def _by_method(self) -> SessionStart:
        if self.method == "pomodoro":
            if self.preset is None or self.cycles is None:
                raise ValueError("Pomodoro butuh preset (25/5, 50/10, atau 15/3) dan jumlah putaran (cycles).")
        else:
            self.preset = None
            self.cycles = None
        return self


class ActiveSessionOut(ApiModel):
    """Sesi yang sedang berjalan. Bentuknya mengikuti fb-active di web (waktu dalam milidetik epoch)."""

    id: str
    method: Method
    preset: Preset | None
    cycles: int | None
    buzzer: bool
    location: str
    status: Literal["running", "paused"]
    started_at: int = Field(description="Milidetik epoch, sama dengan Date.now().")
    paused_at: int | None
    paused_total: int = Field(description="Total waktu jeda dalam milidetik.")
    elapsed_s: float = Field(description="Lama sesi berjalan tanpa jeda, dalam detik.")
    device_session_id: str | None


class TempStats(ApiModel):
    avg: float | None
    min: float | None
    max: float | None


class SessionOut(ApiModel):
    """Ringkasan sesi selesai. Bentuknya sama dengan item FB.data.sessions di web."""

    id: str
    date: datetime = Field(description="Waktu mulai (UTC).")
    ended_at: datetime | None
    start: str = Field(description="Jam mulai lokal, HH:MM.")
    end: str | None = Field(description="Jam selesai lokal, HH:MM.")
    method: Method
    preset: Preset | None
    cycles: int | None = Field(description="Putaran Pomodoro yang dijalani.")
    cycles_target: int | None
    minutes: int
    pickups: int | None = Field(
        description="Berapa kali HP diangkat dari dok. Kosong kalau alat tidak mengirim status dok."
    )
    level: Level | None = Field(description="Kosong kalau alat tidak mengirim data selama sesi.")
    score: int | None
    location: str
    streak: str | None = Field(description="Waktu fokus terpanjang tanpa HP diangkat, MM:SS.")
    temp: TempStats
    humidity: int | None
    light: int | None
    motion: int | None
    report: str
    pattern: list[Level]
    pattern_heights: list[int]
    events: list[tuple[str, str, EventLevel]] = Field(description='[["HH:MM", "teks", "LOW|MODERATE|HIGH|INFO"], ...]')
    data_source: Literal["device", "none"]


class SessionListOut(ApiModel):
    items: list[SessionOut]
    total: int
    limit: int
    offset: int


class ProgressEvent(ApiModel):
    t_s: float = Field(description="Detik sesi berjalan saat kejadian (tanpa jeda).")
    kind: str
    text: str
    level: EventLevel


class ProgressReading(ApiModel):
    t_s: float
    light: float | None
    temperature: float | None
    humidity: float | None
    motion: int | None


class SessionProgressOut(ApiModel):
    """Data sesi sejauh ini, untuk halaman Sesi saat dibuka atau di-refresh di tengah sesi."""

    id: str
    status: Literal["running", "paused", "completed"]
    elapsed_s: float
    pickups: int
    level: Level | None = Field(description="Prediksi terakhir selama sesi; kosong kalau model belum mengirim.")
    events: list[ProgressEvent]
    readings: list[ProgressReading] = Field(description="Data sensor 5 menit terakhir (waktu sesi).")

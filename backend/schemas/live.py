"""Data langsung dari alat: sensor, kamera, prediksi, status perangkat."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from .common import ApiModel, Level


class SensorNow(ApiModel):
    light: float | None
    temperature: float | None
    humidity: float | None
    motion: int | None


class VisionNow(ApiModel):
    label: str  # phone_visible | book_only | empty
    scores: dict[str, float]  # boleh tidak lengkap (fake publisher hanya mengirim phone_visible)


class PredictionNow(ApiModel):
    label: Level
    proba: dict[str, float]
    window_start_s: float
    received_at: datetime


class DeviceStatus(ApiModel):
    key: str  # broker | sensor | camera | model
    name: str
    state: Literal["ok", "warn", "down"]
    badge: str
    detail: str
    last_seen: datetime | None
    rate: float  # pesan per detik, rata-rata 10 detik terakhir


class Recommendation(ApiModel):
    kind: Literal["temperature", "humidity", "light"]
    title: str
    advice: str


class EnvNow(ApiModel):
    """Bentuknya sama dengan FB.data.env di web."""

    temp: float | None
    humidity: float | None
    light: float | None
    light_label: str | None
    status: str


class IngestStats(ApiModel):
    received: int
    invalid: int
    dropped: int
    last_error: str | None
    last_error_at: datetime | None


class LiveSnapshot(ApiModel):
    mqtt_enabled: bool
    broker_connected: bool
    online: bool  # ESP32 DevKit mengirim data beberapa detik terakhir
    device_session_id: str | None
    timer_state: Literal["idle", "running", "paused", "completed"]
    elapsed_s: float | None
    duration_s: float | None
    sensor: SensorNow | None
    dock: int | None
    phone_visible: bool | None  # mayoritas frame kamera 3 detik terakhir
    vision: VisionNow | None  # frame kamera terakhir
    prediction: PredictionNow | None
    devices: list[DeviceStatus]
    model_ready: bool  # model fokus terpasang di backend
    model_error: str | None  # kenapa model belum terpasang, untuk pemegang server
    env: EnvNow | None
    recommendations: list[Recommendation]
    stats: IngestStats
    updated_at: datetime | None


class DeviceInfo(ApiModel):
    """Bentuk dasarnya sama dengan FB.data.device di web (name, firmware, online)."""

    name: str
    firmware: str
    online: bool
    mqtt_enabled: bool
    broker_connected: bool
    devices: list[DeviceStatus]
    stats: IngestStats


class IngestOut(ApiModel):
    accepted: bool
    stored: bool  # tersimpan ke sesi yang sedang berjalan
    session_id: str | None

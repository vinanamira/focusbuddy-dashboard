"""Tabel database.

Waktu selalu disimpan dalam UTC (lihat UTCDateTime) dan diubah ke zona lokal hanya saat ditampilkan.
Belum memakai migrasi (Alembic): kalau kolom berubah saat pengembangan, hapus file
backend/data/focusbuddy.db lalu jalankan ulang backend.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Index, String, Text, text
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator

from ..core.clock import utcnow


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite tidak menyimpan zona waktu: simpan sebagai UTC polos, kembalikan sebagai UTC aware."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Datetime harus punya zona waktu. Pakai core.clock.utcnow().")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    email: Mapped[str] = mapped_column(String(254), unique=True)  # selalu huruf kecil
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20), default="Pelajar")
    # Naik setiap sandi diganti, supaya token lama otomatis tidak berlaku.
    token_version: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class DeviceLink(Base):
    """Akun pemilik alat: akun terakhir yang masuk di web. Sesi yang dimulai alat dicatat ke akun ini."""

    __tablename__ = "device_links"

    device: Mapped[str] = mapped_column(String(32), primary_key=True)  # baru satu alat: "desk"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    linked_at: Mapped[datetime] = mapped_column(UTCDateTime)


class Preference(Base):
    """Pilihan bawaan di halaman Mulai Sesi dan Akun."""

    __tablename__ = "preferences"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    buzzer: Mapped[bool] = mapped_column(default=True)
    daily: Mapped[bool] = mapped_column(default=True)  # ringkasan harian
    method: Mapped[str] = mapped_column(String(10), default="pomodoro")
    preset: Mapped[str] = mapped_column(String(5), default="25/5")
    cycles: Mapped[int] = mapped_column(default=4)


class StudySession(Base):
    __tablename__ = "study_sessions"
    __table_args__ = (
        # Satu pengguna hanya boleh punya satu sesi yang belum selesai (berjalan atau dijeda).
        Index(
            "uq_study_sessions_one_open",
            "user_id",
            unique=True,
            sqlite_where=text("status != 'completed'"),
        ),
        Index("ix_study_sessions_user_started", "user_id", "started_at"),
        Index("ix_study_sessions_status", "status"),
    )

    id: Mapped[str] = mapped_column(String(16), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    method: Mapped[str] = mapped_column(String(10))  # pomodoro | bebas | alat (dimulai alat)
    preset: Mapped[str | None] = mapped_column(String(5))  # 25/5 | 50/10 | 15/3 (hanya Pomodoro)
    cycles_target: Mapped[int | None]
    buzzer: Mapped[bool] = mapped_column(default=True)
    location: Mapped[str] = mapped_column(String(40), default="Kamar")
    status: Mapped[str] = mapped_column(String(10), default="running")  # running | paused | completed
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    paused_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    paused_total_s: Mapped[float] = mapped_column(Float, default=0.0)
    ended_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    device_session_id: Mapped[str | None] = mapped_column(String(32))  # session_id terakhir dari ESP32

    # Ringkasan, diisi saat sesi diakhiri (lihat services/summary.py)
    active_s: Mapped[float | None] = mapped_column(Float)
    minutes: Mapped[int | None]
    pickups: Mapped[int | None]
    level: Mapped[str | None] = mapped_column(String(10))
    score: Mapped[int | None]
    streak_s: Mapped[float | None] = mapped_column(Float)
    cycles_done: Mapped[int | None]
    temp_avg: Mapped[float | None] = mapped_column(Float)
    temp_min: Mapped[float | None] = mapped_column(Float)
    temp_max: Mapped[float | None] = mapped_column(Float)
    humidity: Mapped[float | None] = mapped_column(Float)
    light: Mapped[float | None] = mapped_column(Float)
    motion: Mapped[int | None]
    report: Mapped[str | None] = mapped_column(Text)
    pattern: Mapped[list[Any] | None] = mapped_column(JSON)
    pattern_heights: Mapped[list[Any] | None] = mapped_column(JSON)
    data_source: Mapped[str | None] = mapped_column(String(10))  # device | none


class SessionEvent(Base):
    """Kejadian penting selama sesi (mulai, jeda, HP diangkat, distraksi naik/turun, selesai)."""

    __tablename__ = "session_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("study_sessions.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(UTCDateTime)
    t_s: Mapped[float] = mapped_column(Float)  # detik sesi berjalan (tanpa jeda)
    kind: Mapped[str] = mapped_column(String(20))  # start | pause | resume | end | pickup | return | level
    text: Mapped[str] = mapped_column(String(200))
    level: Mapped[str] = mapped_column(String(10))  # LOW | MODERATE | HIGH | INFO


class SensorReading(Base):
    """Satu pesan focusbuddy/sensor yang masuk saat sesi berjalan."""

    __tablename__ = "sensor_readings"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("study_sessions.id", ondelete="CASCADE"), index=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)
    t_s: Mapped[float] = mapped_column(Float)
    device_session_id: Mapped[str | None] = mapped_column(String(32))
    timer_state: Mapped[str] = mapped_column(String(10))
    elapsed_s: Mapped[float | None] = mapped_column(Float)
    light: Mapped[float | None] = mapped_column(Float)
    temperature: Mapped[float | None] = mapped_column(Float)
    humidity: Mapped[float | None] = mapped_column(Float)
    motion: Mapped[int | None]
    dock: Mapped[int | None]


class Prediction(Base):
    """Satu pesan focusbuddy/prediction (per window) yang masuk saat sesi berjalan."""

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("study_sessions.id", ondelete="CASCADE"), index=True)
    received_at: Mapped[datetime] = mapped_column(UTCDateTime)
    t_s: Mapped[float] = mapped_column(Float)
    window_start_s: Mapped[float] = mapped_column(Float)
    label: Mapped[str] = mapped_column(String(10))
    proba: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    features: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

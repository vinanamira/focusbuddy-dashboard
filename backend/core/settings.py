"""Pengaturan backend.

Dibaca dari variabel lingkungan berawalan FB_ (mis. FB_SECRET_KEY) atau file backend/.env.
Contoh lengkap ada di backend/.env.example.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from focusbuddy.config import DEFAULT_BROKER, DEFAULT_PORT, FOCUS_MODEL_FILE

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent
WEB_DIR = REPO_DIR / "web"
DEFAULT_DB = BACKEND_DIR / "data" / "focusbuddy.db"
MIN_SECRET_LEN = 32


class RoomTarget(BaseModel):
    """Target ruang belajar untuk rekomendasi ruang. Nanti bisa diganti hasil analisis LLM."""

    temp_max: float = Field(25, ge=10, le=40)  # °C, di atas ini disarankan mendinginkan ruang
    temp_ideal: float = Field(24, ge=10, le=40)  # °C, ditampilkan sebagai target
    hum_min: float = Field(45, ge=0, le=100)  # %RH
    hum_max: float = Field(65, ge=0, le=100)  # %RH
    # LDR (ADC mentah) di alat tim: makin tinggi makin terang. Di bawah ini meja dianggap gelap.
    # Data notebook tim: lampu mati ±600-1000, lampu nyala ±3000. Ubah lewat FB_TARGET__LIGHT_MIN.
    light_min: float = Field(2000, ge=0, le=4095)

    @model_validator(mode="after")
    def _check_order(self) -> RoomTarget:
        if self.temp_ideal > self.temp_max:
            raise ValueError("temp_ideal harus lebih kecil atau sama dengan temp_max.")
        if self.hum_min >= self.hum_max:
            raise ValueError("hum_min harus lebih kecil dari hum_max.")
        return self


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="FB_",
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",  # FB_TARGET__TEMP_MAX=26
        extra="ignore",
    )

    env: Literal["development", "test", "production"] = "development"

    # --- Akun & token ----------------------------------------------------------
    # Kosong saat development = dibuat acak sekali lalu disimpan di secret_key_file,
    # supaya restart backend (atau container Docker) tidak membuat semua orang harus masuk lagi.
    secret_key: SecretStr = SecretStr("")
    secret_key_file: Path = BACKEND_DIR / "data" / "secret_key"
    access_token_minutes: int = Field(7 * 24 * 60, ge=5, le=30 * 24 * 60)
    password_iterations: int = Field(600_000, ge=1_000)  # PBKDF2-SHA256, rekomendasi OWASP 2023
    login_max_attempts: int = Field(5, ge=1, le=100)
    login_window_s: int = Field(300, ge=10, le=86_400)

    # --- Server ----------------------------------------------------------------
    database_url: str = f"sqlite+aiosqlite:///{DEFAULT_DB.as_posix()}"
    cors_origins: Annotated[list[str], NoDecode] = [
        "http://localhost",
        "http://127.0.0.1",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    timezone: str = "Asia/Jakarta"
    serve_web: bool = True  # sajikan folder web/ di "/" supaya web dan API satu alamat
    max_body_bytes: int = Field(64 * 1024, ge=1024, le=10 * 1024 * 1024)

    # --- Alat (IoT) ------------------------------------------------------------
    mqtt_enabled: bool = False
    mqtt_host: str = DEFAULT_BROKER
    mqtt_port: int = Field(DEFAULT_PORT, ge=1, le=65_535)
    mqtt_username: str = ""
    mqtt_password: SecretStr = SecretStr("")
    ingest_queue_size: int = Field(1000, ge=10, le=100_000)
    # Kunci untuk POST /api/iot/*. Kosong = jalur HTTP untuk alat dimatikan.
    device_key: SecretStr = SecretStr("")
    device_name: str = Field("FocusBuddy Desk", min_length=1, max_length=60)
    device_firmware: str = Field("", max_length=30)
    # Model fokus tim ML, dijalankan di backend (lihat iot/focus_model.py). Tanpa file, backend jalan tanpa tebakan.
    model_enabled: bool = True
    model_path: Path = REPO_DIR / "models" / FOCUS_MODEL_FILE

    target: RoomTarget = RoomTarget()

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [part.strip() for part in value.split(",") if part.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _check_origins(cls, value: list[str]) -> list[str]:
        for origin in value:
            if origin == "*":
                continue
            scheme_ok = origin.startswith(("http://", "https://"))
            if not scheme_ok or origin.endswith("/") or origin.count("/") != 2:
                raise ValueError(
                    f"Origin CORS '{origin}' tidak valid. Tulis seperti http://localhost:8000 "
                    "(dengan http/https, tanpa path dan tanpa / di akhir)."
                )
        return value

    @field_validator("timezone")
    @classmethod
    def _check_timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(
                f"Zona waktu '{value}' tidak dikenal. Contoh: Asia/Jakarta. Di Windows, pasang paket tzdata."
            ) from None
        return value

    @model_validator(mode="after")
    def _check_secret(self) -> Settings:
        key = self.secret_key.get_secret_value()
        hint = 'Buat dengan: python -c "import secrets; print(secrets.token_urlsafe(48))"'
        if self.env == "production":
            if len(key) < MIN_SECRET_LEN:
                raise ValueError(f"FB_SECRET_KEY wajib diisi minimal {MIN_SECRET_LEN} karakter di production. {hint}")
            if self.password_iterations < 100_000:
                raise ValueError("FB_PASSWORD_ITERATIONS minimal 100000 di production.")
        elif key and len(key) < MIN_SECRET_LEN:
            raise ValueError(
                f"FB_SECRET_KEY minimal {MIN_SECRET_LEN} karakter (atau kosongkan saat development). {hint}"
            )
        return self

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)


@lru_cache
def get_settings() -> Settings:
    return Settings()

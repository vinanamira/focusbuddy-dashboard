"""Alat bantu tes: jam palsu, pengaturan tes, dan pembuat pesan alat."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from backend.core.settings import Settings

TEST_SECRET = "kunci-rahasia-khusus-tes-yang-panjangnya-lebih-dari-32"
DEVICE_KEY = "kunci-alat-uji"
DEVICE = {"X-Device-Key": DEVICE_KEY}
PASSWORD = "rahasia123"

# 11 Des 2026 02:00 UTC = 09:00 WIB (Jumat)
START = datetime(2026, 12, 11, 2, 0, tzinfo=UTC)


class FakeClock:
    def __init__(self, start: datetime = START) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> datetime:
        self.now += timedelta(seconds=seconds)
        return self.now


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "env": "test",
        "secret_key": TEST_SECRET,
        "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}",
        "secret_key_file": tmp_path / "secret_key",
        "password_iterations": 1_000,
        "device_key": DEVICE_KEY,
        "serve_web": False,
        "login_max_attempts": 3,
        "login_window_s": 60,
        "model_enabled": False,  # tes model fokus memasang modelnya sendiri
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


# ---------------------------------------------------------------------------
# Pesan alat (bentuk sama dengan README root)
# ---------------------------------------------------------------------------
def sensor(**over: Any) -> dict[str, Any]:
    msg = {
        "session_id": "S07",
        "timer_state": "running",
        "elapsed_s": 312,
        "duration_s": 1500,
        "light": 2310,
        "temperature": 28.4,
        "humidity": 71.0,
        "motion": 0,
        "dock": 1,
    }
    msg.update(over)
    return msg


def vision(**over: Any) -> dict[str, Any]:
    msg = {"label": "phone_visible", "scores": {"phone_visible": 0.87, "book_only": 0.09, "empty": 0.04}}
    msg.update(over)
    return msg


def prediction(label: str = "LOW", **over: Any) -> dict[str, Any]:
    probas = {
        "LOW": {"LOW": 0.8, "MODERATE": 0.15, "HIGH": 0.05},
        "MODERATE": {"LOW": 0.12, "MODERATE": 0.79, "HIGH": 0.09},
        "HIGH": {"LOW": 0.05, "MODERATE": 0.15, "HIGH": 0.8},
    }
    proba = probas.get(label, probas["LOW"])
    msg = {
        "session_id": "S07",
        "window_start_s": 300,
        "label": label,
        "proba": proba,
        "features": {"phone_frames_ratio": 0.3, "dock_pickups": 1},
    }
    msg.update(over)
    return msg


def start_session(client: TestClient, headers: dict[str, str], **body: Any) -> dict[str, Any]:
    payload = {"method": "pomodoro", "preset": "25/5", "cycles": 4}
    payload.update(body)
    r = client.post("/api/sessions", json=payload, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def assert_error(r: Any, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body = r.json()
    assert body["code"] == code, body
    assert isinstance(body["detail"], str) and body["detail"]
    return body

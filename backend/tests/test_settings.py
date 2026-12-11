"""Validasi pengaturan FB_*."""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from backend.core.settings import Settings

from .helpers import make_settings


def test_defaults_are_valid(tmp_path: Path) -> None:
    s = make_settings(tmp_path)
    assert s.timezone == "Asia/Jakarta"
    assert s.target.temp_max == 25
    assert not s.mqtt_enabled


def test_dev_allows_empty_secret() -> None:
    s = Settings(_env_file=None, env="development", secret_key="")
    assert s.secret_key.get_secret_value() == ""


@pytest.mark.parametrize("secret", ["", "pendek"])
def test_production_requires_long_secret(secret: str) -> None:
    with pytest.raises(ValidationError, match="FB_SECRET_KEY"):
        Settings(_env_file=None, env="production", secret_key=secret)


def test_production_requires_strong_hashing() -> None:
    with pytest.raises(ValidationError, match="FB_PASSWORD_ITERATIONS"):
        Settings(_env_file=None, env="production", secret_key="x" * 40, password_iterations=1_000)


def test_short_secret_rejected_in_dev() -> None:
    with pytest.raises(ValidationError, match="32 karakter"):
        Settings(_env_file=None, secret_key="pendek")


def test_cors_from_comma_string(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FB_CORS_ORIGINS", " http://localhost:5500 , https://focusbuddy.my.id ,")
    s = Settings(_env_file=None)
    assert s.cors_origins == ["http://localhost:5500", "https://focusbuddy.my.id"]


@pytest.mark.parametrize("origin", ["null", "localhost:8000", "http://localhost:8000/", "http://x.id/web", "file://"])
def test_cors_rejects_bad_origin(origin: str) -> None:
    with pytest.raises(ValidationError, match="Origin CORS"):
        Settings(_env_file=None, cors_origins=[origin])


def test_unknown_timezone() -> None:
    with pytest.raises(ValidationError, match="Zona waktu"):
        Settings(_env_file=None, timezone="Mars/Olympus")


def test_nested_target_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FB_TARGET__TEMP_MAX", "27")
    assert Settings(_env_file=None).target.temp_max == 27


@pytest.mark.parametrize(
    ("target", "message"),
    [
        ({"temp_ideal": 30, "temp_max": 25}, "temp_ideal"),
        ({"hum_min": 70, "hum_max": 60}, "hum_min"),
        ({"light_min": 5000}, "light_min"),
    ],
)
def test_target_validation(target: dict[str, float], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        Settings(_env_file=None, target=target)


@pytest.mark.parametrize(
    "field", [{"mqtt_port": 0}, {"mqtt_port": 70_000}, {"access_token_minutes": 1}, {"password_iterations": 10}]
)
def test_numeric_ranges(field: dict[str, int]) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **field)

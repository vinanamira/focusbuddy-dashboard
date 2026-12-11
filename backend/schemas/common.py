"""Dasar model API.

JSON memakai camelCase (yang dipakai web/assets/js/pages/*.js), kode Python memakai snake_case.
Input boleh ditulis dengan salah satunya. Input divalidasi ketat: tipe harus pas
(mis. "4" bukan angka 4) dan kolom yang tidak dikenal ditolak.
"""

from __future__ import annotations

import unicodedata
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, StringConstraints
from pydantic.alias_generators import to_camel

from focusbuddy.config import CLASSES

Level = Literal[tuple(CLASSES)]  # type: ignore[valid-type]  # "LOW" | "MODERATE" | "HIGH"
EventLevel = Literal[(*CLASSES, "INFO")]  # type: ignore[valid-type]
# alat: sesi dimulai otomatis oleh alat (kamera melihat pengguna belajar); metode dan durasinya tidak dikirim alat.
Method = Literal["pomodoro", "bebas", "alat"]
StartMethod = Literal["pomodoro", "bebas"]  # yang bisa dipilih pengguna lewat API
Preset = Literal["25/5", "50/10", "15/3"]

PRESETS: dict[str, tuple[int, int]] = {"25/5": (25, 5), "50/10": (50, 10), "15/3": (15, 3)}  # menit fokus/istirahat
METHOD_NAME = {"pomodoro": "Pomodoro", "bebas": "Fokus Bebas", "alat": "dari alat"}
MAX_CYCLES = 12


def _no_control_chars(value: str) -> str:
    if any(unicodedata.category(ch).startswith("C") for ch in value):
        raise ValueError("Tidak boleh berisi karakter kontrol (mis. tab atau baris baru).")
    return value


def _strip(value: Any) -> Any:
    return value.strip() if isinstance(value, str) else value


def _email_rules(value: str) -> str:
    if len(value) > 254:
        raise ValueError("Email terlalu panjang, maksimal 254 karakter.")
    return value.lower()


def _not_blank(value: str) -> str:
    if not value.strip():
        raise ValueError("Kata sandi tidak boleh hanya berisi spasi.")
    return value


Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=60), AfterValidator(_no_control_chars)
]
Place = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40), AfterValidator(_no_control_chars)
]
Email = Annotated[EmailStr, BeforeValidator(_strip), AfterValidator(_email_rules)]
# Sandi tidak di-trim: spasi di awal/akhir dianggap bagian dari sandi (sama dengan form di web).
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128), AfterValidator(_not_blank)]
AnyPassword = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class ApiModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        serialize_by_alias=True,
        from_attributes=True,
    )


class ApiInput(ApiModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ErrorItem(ApiModel):
    field: str | None
    message: str


class ErrorOut(ApiModel):
    detail: str
    code: str
    errors: list[ErrorItem] | None = None


def error_responses(*codes: int) -> dict[int | str, dict[str, Any]]:
    """Dokumentasi galat di /docs."""
    return {code: {"model": ErrorOut} for code in codes}

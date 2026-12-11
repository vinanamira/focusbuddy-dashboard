"""Akun: daftar, masuk, profil, sandi, preferensi."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator
from pydantic.alias_generators import to_camel

from .common import MAX_CYCLES, AnyPassword, ApiInput, ApiModel, Email, Name, NewPassword, Preset, StartMethod


class RegisterIn(ApiInput):
    name: Name
    email: Email
    password: NewPassword


class LoginIn(ApiInput):
    email: Email
    password: AnyPassword


class UserOut(ApiModel):
    id: int
    name: str
    email: str
    role: str
    created_at: datetime


class TokenOut(ApiModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="Umur token dalam detik.")
    user: UserOut


class ProfileUpdate(ApiInput):
    # Email belum bisa diganti: butuh verifikasi lewat email dulu.
    name: Name


class PasswordChange(ApiInput):
    current_password: AnyPassword
    new_password: NewPassword

    @model_validator(mode="after")
    def _must_differ(self) -> PasswordChange:
        if self.current_password == self.new_password:
            raise ValueError("Kata sandi baru harus berbeda dari kata sandi lama.")
        return self


class PreferencesOut(ApiModel):
    buzzer: bool
    daily: bool
    method: StartMethod
    preset: Preset
    cycles: int


class PreferencesUpdate(ApiInput):
    """Ubah sebagian preferensi. Kolom yang tidak dikirim tidak berubah."""

    buzzer: bool | None = None
    daily: bool | None = None
    method: StartMethod | None = None
    preset: Preset | None = None
    cycles: int | None = Field(None, ge=1, le=MAX_CYCLES)

    @model_validator(mode="after")
    def _check(self) -> PreferencesUpdate:
        if not self.model_fields_set:
            raise ValueError(
                "Kirim minimal satu pengaturan yang mau diubah (buzzer, daily, method, preset, atau cycles)."
            )
        nulls = sorted(to_camel(k) for k in self.model_fields_set if getattr(self, k) is None)
        if nulls:
            raise ValueError(f"{', '.join(nulls)} tidak boleh null. Hapus kolomnya kalau tidak mau diubah.")
        return self

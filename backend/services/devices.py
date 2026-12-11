"""Alat FocusBuddy dipakai bersama. Alatnya hanya satu, jadi sesi yang dimulai alat terlihat di semua akun.

Sesi dari alat disimpan atas nama satu akun khusus milik alat. Akun ini tidak bisa dipakai masuk: emailnya bukan
alamat email yang sah dan kata sandinya kosong. Halaman setiap akun menampilkan sesinya sendiri ditambah sesi alat,
jadi akun baru (mis. milik tim penilai) langsung melihat data alat tanpa pengaturan apa pun.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import User

DEVICE_EMAIL = "alat-focusbuddy"  # tanpa @: tidak lolos validasi email, jadi tidak bisa didaftarkan atau dipakai masuk
DEVICE_NAME = "FocusBuddy Desk"


async def device_user_id(db: AsyncSession) -> int:
    """ID akun alat. Dibuat sekali saat pertama dibutuhkan."""
    uid = await db.scalar(select(User.id).where(User.email == DEVICE_EMAIL))
    if uid is None:
        user = User(name=DEVICE_NAME, email=DEVICE_EMAIL, password_hash="", role="Alat")
        db.add(user)
        await db.commit()
        uid = user.id
    return uid

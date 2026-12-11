"""Akun pemilik alat. Satu alat dipakai satu meja: sesi yang dimulai alat dicatat ke akun terakhir yang masuk di web."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import DeviceLink

DEVICE = "desk"  # baru ada satu alat (FocusBuddy Desk)


async def link(db: AsyncSession, user_id: int, now: datetime) -> None:
    """Jadikan akun ini pemilik alat. Dipanggil setiap kali berhasil daftar atau masuk."""
    row = await db.get(DeviceLink, DEVICE)
    if row is None:
        db.add(DeviceLink(device=DEVICE, user_id=user_id, linked_at=now))
    else:
        row.user_id, row.linked_at = user_id, now
    await db.commit()


async def owner(db: AsyncSession) -> int | None:
    return await db.scalar(select(DeviceLink.user_id).where(DeviceLink.device == DEVICE))

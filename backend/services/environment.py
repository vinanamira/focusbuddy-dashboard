"""Label kondisi ruang dan rekomendasi ruang.

Aturannya sama dengan web/assets/js/pages/sesi.js (rekomendasi) dan riwayat-detail.js (label),
supaya teks di web dan backend tidak berbeda.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import TypedDict

from ..core.settings import RoomTarget


class Rec(TypedDict):
    kind: str  # temperature | humidity | light
    title: str
    advice: str


def fmt_num(value: float, digits: int = 1) -> str:
    """Angka gaya Indonesia (koma desimal), sama dengan FB.num di web."""
    return f"{value:.{digits}f}".replace(".", ",")


def light_label(light: float, target: RoomTarget) -> str:
    """LDR di alat: makin tinggi makin terang (lampu menyala), makin rendah makin gelap."""
    return "Terang" if light >= target.light_min else "Redup"


def temp_label(temp: float) -> str:
    if temp > 27:
        return "Hangat"
    if temp >= 24:
        return "Nyaman"
    return "Sejuk"


def recommendations(
    *, temperature: float | None, humidity: float | None, light: float | None, target: RoomTarget
) -> list[Rec]:
    out: list[Rec] = []
    if temperature is not None and temperature > target.temp_max:
        out.append(
            Rec(
                kind="temperature",
                title=f"Suhu {fmt_num(temperature)} °C · target ~{fmt_num(target.temp_ideal, 0)} °C",
                advice="Turunkan suhu AC atau nyalakan kipas agar ruang lebih sejuk.",
            )
        )
    if humidity is not None and (humidity > target.hum_max or humidity < target.hum_min):
        band = f"{fmt_num(target.hum_min, 0)}–{fmt_num(target.hum_max, 0)}"  # noqa: RUF001  tanda pisah sama dengan web
        out.append(
            Rec(
                kind="humidity",
                title=f"Kelembapan {fmt_num(humidity, 0)}% · target {band}%",
                advice=(
                    "Buka ventilasi atau jendela supaya kamar tidak pengap."
                    if humidity > target.hum_max
                    else "Udara terlalu kering. Taruh segelas air atau matikan AC sebentar."
                ),
            )
        )
    if light is not None and light < target.light_min:
        out.append(
            Rec(
                kind="light",
                title=f"Cahaya {fmt_num(light, 0)} · target minimal {fmt_num(target.light_min, 0)}",
                advice="Nyalakan lampu belajar supaya meja tidak gelap.",
            )
        )
    return out


def missing_names(*, temperature: float | None, humidity: float | None, light: float | None) -> list[str]:
    """Nama sensor ruang yang nilainya kosong (mis. DHT11 gagal baca), urutannya sama dengan rekomendasi."""
    values = (("suhu", temperature), ("kelembapan", humidity), ("cahaya", light))
    return [name for name, value in values if value is None]


def join_names(names: Sequence[str]) -> str:
    """["suhu", "kelembapan", "cahaya"] -> "suhu, kelembapan, dan cahaya" (sama dengan joinNames di sesi.js)."""
    if len(names) <= 2:
        return " dan ".join(names)
    return f"{', '.join(names[:-1])}, dan {names[-1]}"


def env_status(recs: list[Rec], missing: Sequence[str] = ()) -> str:
    """Nyaman hanya kalau ketiga sensor terbaca dan tidak ada yang perlu diatur."""
    if recs:
        return "Perlu diatur"
    return "Belum lengkap" if missing else "Nyaman"


def report_text(recs: list[Rec], missing: Sequence[str] = ()) -> str:
    """Laporan lingkungan satu sesi. Sensor yang tidak terbaca disebut, bukan dianggap sesuai target."""
    gone = f"{join_names(missing).capitalize()} tidak terbaca selama sesi." if missing else ""
    if not recs:
        if not missing:
            return "Kondisi ruang sudah sesuai pola fokus terbaikmu. Pertahankan."
        present = [n for n in ("suhu", "kelembapan", "cahaya") if n not in missing]
        fix = "Cek sambungan sensornya di ESP32 DevKit."
        return f"{join_names(present).capitalize()} sudah sesuai target. {gone} {fix}"
    parts = [r["title"].split(" · ")[0] for r in recs]
    parts = [p[0].lower() + p[1:] for p in parts]
    text = f"Selama sesi, {', '.join(parts)} belum sesuai target. {recs[0]['advice']}"
    return f"{text} {gone}" if gone else text

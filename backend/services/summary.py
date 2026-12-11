"""Ringkasan satu sesi dari data alat yang tersimpan. Fungsi murni (tanpa database) supaya mudah dites.

Aturan:
- Tingkat distraksi dan skor diambil dari prediksi model (rata-rata peluang tiap kelas),
  bukan dari if-else nilai sensor.
- Kalau model belum mengirim prediksi tapi sensor ada, dipakai cadangan dari frekuensi HP diangkat
  (ambangnya sama dengan simulasi di web/assets/js/pages/sesi.js).
- Tanpa data alat sama sekali, tingkat dan skor dibiarkan kosong (None): lebih jujur daripada menebak.
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from focusbuddy.config import CLASSES, LEVEL

from ..core.settings import RoomTarget
from ..schemas.common import PRESETS
from .environment import recommendations, report_text

MAX_BARS = 11
MIN_BARS = 3
BAR_LOW, BAR_HIGH = 24, 90  # tinggi batang grafik pola (persen), sama dengan data contoh di web

NO_DEVICE_REPORT = (
    "Alat tidak mengirim data selama sesi ini, jadi distraksi dan kondisi ruang tidak bisa dihitung. "
    "Pastikan alat menyala dan tersambung ke Wi-Fi yang ada internetnya sebelum mulai sesi."
)
NO_SENSOR_REPORT = (
    "Data sensor ruang tidak masuk selama sesi, jadi kondisi ruang belum bisa dinilai. Cek sambungan ESP32 DevKit."
)


@dataclass(frozen=True)
class ReadingPoint:
    t_s: float
    light: float | None = None
    temperature: float | None = None
    humidity: float | None = None
    motion: int | None = None


@dataclass(frozen=True)
class PredictionPoint:
    t_s: float
    label: str
    proba: Mapping[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class Summary:
    minutes: int
    pickups: int
    level: str | None
    score: int | None
    streak_s: float | None
    cycles_done: int | None
    temp_avg: float | None
    temp_min: float | None
    temp_max: float | None
    humidity: float | None
    light: float | None
    motion: int | None
    report: str
    pattern: list[str]
    pattern_heights: list[int]
    data_source: str  # device | none


def minutes_of(active_s: float) -> int:
    """Menit dibulatkan ke atas mulai setengah menit, minimal 1 (sama dengan web)."""
    return max(1, int(active_s / 60 + 0.5))


def level_from_mean(mean: float) -> str:
    """Rata-rata LEVEL (1-3) ke nama kelas, dibulatkan setengah ke atas."""
    if mean < 1.5:
        return "LOW"
    if mean < 2.5:
        return "MODERATE"
    return "HIGH"


def _level_from_rate(per_min: float, low: float, high: float) -> str:
    if per_min < low:
        return "LOW"
    if per_min < high:
        return "MODERATE"
    return "HIGH"


def proba_of(p: PredictionPoint) -> dict[str, float]:
    if p.proba:
        return {c: float(p.proba.get(c, 0.0)) for c in CLASSES}
    return {c: 1.0 if c == p.label else 0.0 for c in CLASSES}


def rising_edges(values: Sequence[int | None]) -> int:
    """Jumlah gerakan PIR (0/None -> 1), sama dengan WindowAggregator di focusbuddy/features.py."""
    count, prev = 0, None
    for v in values:
        if v is None:
            continue
        if v == 1 and prev in (0, None):
            count += 1
        prev = v
    return count


def best_streak(pickup_times: Sequence[float], active_s: float) -> float:
    """Jeda terpanjang tanpa HP diangkat, termasuk dari awal sesi dan sampai akhir sesi."""
    best, prev = 0.0, 0.0
    for t in sorted(pickup_times):
        best = max(best, t - prev)
        prev = t
    return max(best, active_s - prev)


def cycles_done(preset: str | None, cycles_target: int | None, active_s: float) -> int | None:
    """Putaran Pomodoro yang dijalani, termasuk putaran yang sedang berjalan (sama dengan web)."""
    if preset not in PRESETS or cycles_target is None:
        return None
    focus_min, break_min = PRESETS[preset]
    idx = int(active_s // ((focus_min + break_min) * 60))
    return min(cycles_target, idx + 1)


def build_pattern(
    active_s: float, predictions: Sequence[PredictionPoint], pickup_times: Sequence[float]
) -> tuple[list[str], list[int]]:
    """Bagi sesi jadi 3-11 batang. Tiap batang: rata-rata prediksi, atau cadangan dari HP diangkat."""
    n = min(MAX_BARS, max(MIN_BARS, minutes_of(active_s)))
    size = active_s / n

    def bucket(t: float) -> int:
        return 0 if size <= 0 else min(n - 1, max(0, int(t / size)))

    levels: list[list[int]] = [[] for _ in range(n)]
    for p in predictions:
        levels[bucket(p.t_s)].append(LEVEL[p.label])
    lifts = [0] * n
    for t in pickup_times:
        lifts[bucket(t)] += 1

    pattern, heights = [], []
    for i in range(n):
        if levels[i]:
            mean = statistics.fmean(levels[i])
            pattern.append(level_from_mean(mean))
            heights.append(round(BAR_LOW + (mean - 1) / 2 * (BAR_HIGH - BAR_LOW)))
        else:
            rate = lifts[i] / max(size / 60, 1)
            pattern.append(_level_from_rate(rate, 0.4, 1.0))
            heights.append(min(BAR_HIGH, round(BAR_LOW + rate * 40)))
    return pattern, heights


def _stats(values: Sequence[float | None]) -> tuple[float | None, float | None, float | None]:
    clean = [v for v in values if v is not None]
    if not clean:
        return None, None, None
    return round(statistics.fmean(clean), 1), round(min(clean), 1), round(max(clean), 1)


def summarize(
    *,
    active_s: float,
    preset: str | None,
    cycles_target: int | None,
    readings: Sequence[ReadingPoint],
    predictions: Sequence[PredictionPoint],
    pickup_times: Sequence[float],
    target: RoomTarget,
) -> Summary:
    minutes = minutes_of(active_s)
    pickups = len(pickup_times)
    cycles = cycles_done(preset, cycles_target, active_s)
    has_data = bool(readings or predictions or pickup_times)

    if not has_data:
        return Summary(
            minutes=minutes,
            pickups=0,
            level=None,
            score=None,
            streak_s=None,
            cycles_done=cycles,
            temp_avg=None,
            temp_min=None,
            temp_max=None,
            humidity=None,
            light=None,
            motion=None,
            report=NO_DEVICE_REPORT,
            pattern=[],
            pattern_heights=[],
            data_source="none",
        )

    if predictions:
        probs = [proba_of(p) for p in predictions]
        mean = {c: statistics.fmean(pr[c] for pr in probs) for c in CLASSES}
        level = max(CLASSES, key=lambda c: mean[c])
        score = round(100 * (mean["LOW"] + 0.5 * mean["MODERATE"]))
    else:
        per_min = pickups / minutes
        level = _level_from_rate(per_min, 0.25, 0.6)
        score = round(100 - per_min * 45)
    score = max(0, min(100, score))

    temp_avg, temp_min, temp_max = _stats([r.temperature for r in readings])
    humidity = _stats([r.humidity for r in readings])[0]
    light = _stats([r.light for r in readings])[0]
    motions = [r.motion for r in readings]
    motion = rising_edges(motions) if any(m is not None for m in motions) else None

    if temp_avg is None and humidity is None and light is None:
        report = NO_SENSOR_REPORT
    else:
        report = report_text(recommendations(temperature=temp_avg, humidity=humidity, light=light, target=target))

    pattern, heights = build_pattern(active_s, predictions, pickup_times)
    return Summary(
        minutes=minutes,
        pickups=pickups,
        level=level,
        score=score,
        streak_s=best_streak(pickup_times, active_s),
        cycles_done=cycles,
        temp_avg=temp_avg,
        temp_min=temp_min,
        temp_max=temp_max,
        humidity=humidity,
        light=light,
        motion=motion,
        report=report,
        pattern=pattern,
        pattern_heights=heights,
        data_source="device",
    )

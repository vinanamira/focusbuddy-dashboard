"""Ringkasan Beranda (hari ini / 7 hari / semua), tren harian, dan wawasan sederhana. Fungsi murni."""

from __future__ import annotations

import statistics
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

from focusbuddy.config import CLASS_NAME, LEVEL

from ..core.settings import RoomTarget
from .environment import light_label
from .summary import level_from_mean

DAY_SHORT = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")  # date.weekday(): 0 = Senin
MIN_SESSIONS_FOR_INSIGHT = 3


@dataclass(frozen=True)
class DoneSession:
    day: date  # tanggal lokal saat sesi dimulai
    minutes: int
    level: str | None
    score: int | None
    temp_avg: float | None
    light: float | None


def day_streak(days: Iterable[date], today: date) -> int:
    """Hari berturut-turut dengan minimal satu sesi. Belum belajar hari ini tidak memutus streak kemarin."""
    have = set(days)
    cur = today if today in have else today - timedelta(days=1)
    n = 0
    while cur in have:
        n += 1
        cur -= timedelta(days=1)
    return n


def mean_level(sessions: Iterable[DoneSession]) -> str | None:
    values = [LEVEL[s.level] for s in sessions if s.level]
    return level_from_mean(statistics.fmean(values)) if values else None


def _delta(diff: int, than: str) -> str:
    if diff == 0:
        return f"Sama dengan {than}"
    return f"{diff:+d} dari {than}"


def _since(sessions: Sequence[DoneSession], today: date) -> str:
    if not sessions:
        return "Belum ada sesi"
    days = (today - min(s.day for s in sessions)).days
    if days <= 0:
        return "Sejak hari ini"
    if days < 7:
        return f"Sejak {days} hari lalu"
    return f"Sejak {days // 7} minggu lalu"


_EMPTY_TITLE = {
    "today": "Belum ada sesi hari ini",
    "week": "Belum ada sesi minggu ini",
    "all": "Belum ada sesi",
}
_LEAD = {
    "today": "Hari ini kamu menyelesaikan",
    "week": "Dalam 7 hari terakhir, kamu menyelesaikan",
    "all": "Sejak awal memakai FocusBuddy, kamu menyelesaikan",
}


def range_summary(sessions: Sequence[DoneSession], key: str, today: date) -> dict[str, object]:
    if key == "today":
        cur = [s for s in sessions if s.day == today]
        prev = [s for s in sessions if s.day == today - timedelta(days=1)]
        delta = _delta(len(cur) - len(prev), "kemarin")
    elif key == "week":
        start = today - timedelta(days=6)
        cur = [s for s in sessions if start <= s.day <= today]
        prev = [s for s in sessions if start - timedelta(days=7) <= s.day < start]
        delta = _delta(len(cur) - len(prev), "minggu lalu")
    elif key == "all":
        cur, prev = list(sessions), []
        delta = _since(sessions, today)
    else:
        raise ValueError(f"Rentang '{key}' tidak dikenal. Pakai today, week, atau all.")

    n = len(cur)
    focus = sum(s.minutes for s in cur)
    scores = [s.score for s in cur if s.score is not None]
    if n == 0:
        title = _EMPTY_TITLE[key]
        text = "Mulai satu sesi singkat, misalnya Pomodoro 15/3, nanti ringkasannya muncul di sini."
    else:
        # Judul netral: jumlah sesi saja tidak cukup untuk menilai fokus membaik.
        title = {"today": "Belajarmu hari ini", "week": "Belajarmu 7 hari terakhir", "all": "Belajarmu sejak awal"}[key]
        level = mean_level(cur)
        tail = f" dengan rata-rata distraksi {CLASS_NAME[level].lower()}." if level else "."
        text = f"{_LEAD[key]} {n} sesi belajar{tail}"
    return {
        "sessions": n,
        "focus_min": focus,
        "avg_min": round(focus / n) if n else 0,
        "avg_score": round(statistics.fmean(scores)) if scores else None,
        "streak": day_streak((s.day for s in sessions), today),
        "delta": delta,
        "title": title,
        "text": text,
    }


def trend(sessions: Sequence[DoneSession], today: date, days: int = 7) -> list[dict[str, object]]:
    out = []
    for back in range(days - 1, -1, -1):
        day = today - timedelta(days=back)
        on_day = [s for s in sessions if s.day == day]
        out.append(
            {
                "d": DAY_SHORT[day.weekday()],
                "date": day,
                "min": sum(s.minutes for s in on_day),
                "level": mean_level(on_day),
            }
        )
    return out


def insight(sessions: Sequence[DoneSession], target: RoomTarget) -> dict[str, object]:
    """Kondisi cahaya dengan skor rata-rata tertinggi. Aturan sederhana; nanti bisa diganti analisis LLM."""
    rows = [
        (light_label(s.light, target), s.score, s.temp_avg)
        for s in sessions
        if s.score is not None and s.temp_avg is not None and s.light is not None
    ]
    if len(rows) < MIN_SESSIONS_FOR_INSIGHT:
        return {
            "text": (
                f"Kondisi belajar terbaikmu bisa dihitung setelah {MIN_SESSIONS_FOR_INSIGHT} sesi dengan alat menyala."
            ),
            "tags": [],
            "source": "none",
        }
    groups: dict[str, list[tuple[int, float]]] = {}
    for label, score, temp in rows:
        groups.setdefault(label, []).append((score, temp))
    label, best = max(groups.items(), key=lambda kv: statistics.fmean(sc for sc, _ in kv[1]))
    score = round(statistics.fmean(sc for sc, _ in best))
    temp = round(statistics.fmean(t for _, t in best))
    return {
        "text": f"Skor fokusmu paling tinggi saat cahaya {label.lower()} dan suhu ruang sekitar {temp} °C.",
        "tags": [f"Cahaya {label.lower()} · {score}%", f"Suhu ~{temp} °C"],
        "source": "rule",
    }

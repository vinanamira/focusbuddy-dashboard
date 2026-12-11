"""Ringkasan Beranda, tren, dan wawasan (services/stats.py)."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from backend.core.settings import RoomTarget
from backend.services.stats import DAY_SHORT, DoneSession, day_streak, insight, mean_level, range_summary, trend

TODAY = date(2026, 12, 11)  # Jumat


def s(
    days_ago: int,
    minutes: int = 25,
    level: str | None = "LOW",
    score: int | None = 90,
    temp: float | None = 24.0,
    light: float | None = 400,
) -> DoneSession:
    return DoneSession(
        day=TODAY - timedelta(days=days_ago), minutes=minutes, level=level, score=score, temp_avg=temp, light=light
    )


class TestStreak:
    @pytest.mark.parametrize(
        ("days_ago", "streak"),
        [
            ([], 0),
            ([0], 1),
            ([0, 1, 2], 3),
            ([1, 2], 2),  # belum belajar hari ini: streak kemarin masih dihitung
            ([0, 2, 3], 1),  # bolong kemarin
            ([2, 3], 0),
            ([0, 0, 1], 2),  # dua sesi di hari yang sama dihitung satu hari
        ],
    )
    def test_day_streak(self, days_ago: list[int], streak: int) -> None:
        assert day_streak([TODAY - timedelta(days=d) for d in days_ago], TODAY) == streak


class TestRangeSummary:
    def test_empty(self) -> None:
        out = range_summary([], "week", TODAY)
        assert out["sessions"] == 0 and out["focus_min"] == 0 and out["avg_min"] == 0
        assert out["title"] == "Belum ada sesi minggu ini"
        assert out["delta"] == "Sama dengan minggu lalu"
        assert range_summary([], "all", TODAY)["delta"] == "Belum ada sesi"

    def test_today_vs_yesterday(self) -> None:
        data = [s(0, 25), s(0, 40, level="MODERATE"), s(1, 30)]
        out = range_summary(data, "today", TODAY)
        assert out["sessions"] == 2 and out["focus_min"] == 65 and out["avg_min"] == 32
        assert out["avg_score"] == 90
        assert out["delta"] == "+1 dari kemarin"
        assert out["text"] == "Hari ini kamu menyelesaikan 2 sesi belajar dengan rata-rata distraksi sedang."
        assert out["streak"] == 2

    def test_negative_delta(self) -> None:
        assert range_summary([s(1), s(1)], "today", TODAY)["delta"] == "-2 dari kemarin"

    def test_week_window_is_seven_days(self) -> None:
        data = [s(0), s(6), s(7), s(13), s(14)]
        out = range_summary(data, "week", TODAY)
        assert out["sessions"] == 2
        assert out["delta"] == "Sama dengan minggu lalu"
        assert out["title"] == "Belajarmu 7 hari terakhir"

    def test_titles_do_not_praise_from_counts(self) -> None:
        titles = {k: range_summary([s(0), s(1), s(8)], k, TODAY)["title"] for k in ("today", "week", "all")}
        assert titles == {
            "today": "Belajarmu hari ini",
            "week": "Belajarmu 7 hari terakhir",
            "all": "Belajarmu sejak awal",
        }

    @pytest.mark.parametrize(
        ("first", "text"), [(0, "Sejak hari ini"), (3, "Sejak 3 hari lalu"), (21, "Sejak 3 minggu lalu")]
    )
    def test_all_since(self, first: int, text: str) -> None:
        assert range_summary([s(first), s(0)], "all", TODAY)["delta"] == text

    def test_sessions_without_level_are_counted_but_not_rated(self) -> None:
        out = range_summary([s(0, level=None, score=None)], "today", TODAY)
        assert out["avg_score"] is None
        assert out["sessions"] == 1
        assert out["text"].endswith("1 sesi belajar.")

    def test_unknown_range(self) -> None:
        with pytest.raises(ValueError, match="today, week, atau all"):
            range_summary([], "month", TODAY)


class TestTrend:
    def test_seven_days_ending_today(self) -> None:
        out = trend([s(0, 30), s(0, 20, level="HIGH"), s(3, 15)], TODAY, 7)
        assert [d["date"] for d in out] == [TODAY - timedelta(days=i) for i in range(6, -1, -1)]
        assert out[-1]["d"] == "Jum" and out[0]["d"] == "Sab"
        assert out[-1]["min"] == 50 and out[-1]["level"] == "MODERATE"
        assert out[-4]["min"] == 15 and out[-4]["level"] == "LOW"
        assert out[0]["min"] == 0 and out[0]["level"] is None

    def test_day_names_cover_week(self) -> None:
        assert len(DAY_SHORT) == 7 and DAY_SHORT[0] == "Sen" and DAY_SHORT[6] == "Min"

    def test_mean_level_ignores_missing(self) -> None:
        assert mean_level([s(0, level=None)]) is None
        assert mean_level([s(0, level="LOW"), s(0, level="HIGH")]) == "MODERATE"  # rata-rata 2,0
        assert mean_level([s(0, level="MODERATE"), s(0, level="HIGH")]) == "HIGH"  # 2,5 dibulatkan ke atas


class TestInsight:
    def test_not_enough_data(self) -> None:
        out = insight([s(0), s(1), s(2, temp=None)], RoomTarget())
        assert out["source"] == "none" and out["tags"] == []
        assert "3 sesi" in out["text"]

    def test_picks_light_condition_with_best_score(self) -> None:
        data = [
            s(0, score=95, light=400, temp=24.2),
            s(1, score=85, light=450, temp=23.8),
            s(2, score=50, light=2200, temp=29.0),
            s(3, score=60, light=3000, temp=28.5),
        ]
        out = insight(data, RoomTarget())
        assert out["source"] == "rule"
        assert out["text"] == "Skor fokusmu paling tinggi saat cahaya redup dan suhu ruang sekitar 24 °C."
        assert out["tags"] == ["Cahaya redup · 90%", "Suhu ~24 °C"]

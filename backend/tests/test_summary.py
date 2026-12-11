"""Ringkasan satu sesi (services/summary.py) dan label/rekomendasi ruang (services/environment.py)."""

from __future__ import annotations

import pytest

from backend.core.settings import RoomTarget
from backend.services.environment import (
    env_status,
    fmt_num,
    join_names,
    light_label,
    missing_names,
    recommendations,
    report_text,
    temp_label,
)
from backend.services.summary import (
    NO_DEVICE_REPORT,
    NO_SENSOR_REPORT,
    PredictionPoint,
    ReadingPoint,
    best_streak,
    build_pattern,
    cycles_done,
    level_from_mean,
    minutes_of,
    rising_edges,
    summarize,
)

TARGET = RoomTarget()


def _summ(**kw: object):  # type: ignore[no-untyped-def]
    base: dict[str, object] = {
        "active_s": 600.0,
        "preset": None,
        "cycles_target": None,
        "readings": [],
        "predictions": [],
        "pickup_times": [],
        "target": TARGET,
    }
    base.update(kw)
    return summarize(**base)  # type: ignore[arg-type]


class TestHelpers:
    @pytest.mark.parametrize(
        ("seconds", "minutes"), [(0, 1), (10, 1), (89, 1), (90, 2), (1500, 25), (1529, 25), (1530, 26)]
    )
    def test_minutes_of(self, seconds: float, minutes: int) -> None:
        assert minutes_of(seconds) == minutes

    @pytest.mark.parametrize(
        ("mean", "level"),
        [(1.0, "LOW"), (1.49, "LOW"), (1.5, "MODERATE"), (2.49, "MODERATE"), (2.5, "HIGH"), (3.0, "HIGH")],
    )
    def test_level_from_mean_rounds_half_up(self, mean: float, level: str) -> None:
        assert level_from_mean(mean) == level

    @pytest.mark.parametrize(
        ("values", "count"),
        [
            ([], 0),
            ([0, 0], 0),
            ([1], 1),
            ([1, 1, 1], 1),
            ([0, 1, 0, 1], 2),
            ([1, None, 1], 1),
            ([None, 1, 0, None, 1], 2),
        ],
    )
    def test_rising_edges(self, values: list[int | None], count: int) -> None:
        assert rising_edges(values) == count

    def test_best_streak(self) -> None:
        assert best_streak([], 600) == 600
        assert best_streak([100, 400], 600) == 300
        assert best_streak([500, 100], 600) == 400  # urutan tidak masalah
        assert best_streak([590], 600) == 590

    @pytest.mark.parametrize(
        ("preset", "target", "active", "done"),
        [
            ("25/5", 4, 0, 1),
            ("25/5", 4, 1799, 1),
            ("25/5", 4, 1800, 2),
            ("25/5", 4, 99_999, 4),  # tidak melebihi target
            ("15/3", 2, 1080, 2),
            (None, None, 600, None),  # Fokus Bebas
            ("25/5", None, 600, None),
            ("99/1", 4, 600, None),
        ],
    )
    def test_cycles_done(self, preset: str | None, target: int | None, active: float, done: int | None) -> None:
        assert cycles_done(preset, target, active) == done


class TestPattern:
    def test_bar_count_follows_minutes(self) -> None:
        assert len(build_pattern(60, [], [])[0]) == 3
        assert len(build_pattern(7 * 60, [], [])[0]) == 7
        assert len(build_pattern(3600, [], [])[0]) == 11

    def test_predictions_drive_bars(self) -> None:
        preds = [PredictionPoint(10, "LOW"), PredictionPoint(70, "MODERATE"), PredictionPoint(130, "HIGH")]
        pattern, heights = build_pattern(180, preds, [])
        assert pattern == ["LOW", "MODERATE", "HIGH"]
        assert heights == [24, 57, 90]

    def test_pickups_are_fallback_per_bar(self) -> None:
        # 3 batang x 1 menit: 3x, 0x, 1x angkat per menit (<0,4 fokus tinggi, <1 sedang, sisanya rendah)
        pattern, heights = build_pattern(180, [], [5, 10, 20, 130])
        assert pattern == ["LOW", "HIGH", "LOW"]
        assert heights == [24, 90, 50]
        # 11 batang x ~5,5 menit: 3x angkat = 0,55 per menit
        pattern, _ = build_pattern(3600, [], [10, 20, 30])
        assert pattern[0] == "MODERATE" and pattern[1:] == ["HIGH"] * 10

    def test_point_at_end_goes_to_last_bar(self) -> None:
        pattern, _ = build_pattern(180, [PredictionPoint(180, "HIGH")], [])
        assert pattern[-1] == "HIGH"

    def test_without_dock_gaps_follow_nearest_prediction(self) -> None:
        pattern, heights = build_pattern(180, [PredictionPoint(70, "HIGH"), PredictionPoint(130, "LOW")], None)
        assert pattern == ["HIGH", "HIGH", "LOW"] and heights == [90, 90, 24]

    def test_without_dock_and_model_is_empty(self) -> None:
        assert build_pattern(600, [], None) == ([], [])

    def test_zero_length_session(self) -> None:
        pattern, heights = build_pattern(0, [PredictionPoint(0, "HIGH")], [0])
        assert len(pattern) == 3 and pattern[0] == "HIGH"
        assert all(24 <= h <= 90 for h in heights)


class TestSummarize:
    def test_no_device_data_is_honest(self) -> None:
        s = _summ(preset="25/5", cycles_target=4)
        assert s.data_source == "none"
        assert s.level is None and s.score is None and s.streak_s is None and s.pickups is None
        assert s.pattern == [] and s.report == NO_DEVICE_REPORT
        assert s.cycles_done == 1 and s.minutes == 10

    def test_level_and_score_from_mean_probability(self) -> None:
        preds = [
            PredictionPoint(10, "LOW", {"LOW": 0.9, "MODERATE": 0.1, "HIGH": 0.0}),
            PredictionPoint(20, "HIGH", {"LOW": 0.2, "MODERATE": 0.2, "HIGH": 0.6}),
            PredictionPoint(30, "LOW", {"LOW": 0.7, "MODERATE": 0.2, "HIGH": 0.1}),
        ]
        s = _summ(predictions=preds)
        assert s.level == "LOW"  # rata-rata LOW 0,6 > HIGH 0,233
        assert s.score == round(100 * ((0.7 / 3) + 0.5 * (0.5 / 3)))  # skor = peluang fokus tinggi + separuh sedang
        assert s.data_source == "device"

    def test_prediction_without_proba_counts_as_one_hot(self) -> None:
        s = _summ(predictions=[PredictionPoint(10, "HIGH"), PredictionPoint(20, "HIGH"), PredictionPoint(30, "LOW")])
        assert s.level == "HIGH" and s.score == 67

    def test_fallback_from_pickups_when_model_silent(self) -> None:
        readings = [ReadingPoint(t) for t in range(0, 600, 10)]
        low = _summ(readings=readings, pickup_times=[100])  # 0,1 per menit
        mod = _summ(readings=readings, pickup_times=[1, 2, 3, 4])  # 0,4 per menit
        high = _summ(readings=readings, pickup_times=list(range(1, 11)))  # 1 per menit
        assert (low.level, mod.level, high.level) == ("HIGH", "MODERATE", "LOW")  # jarang diangkat = fokus tinggi
        assert low.score == 96 and high.score == 55

    def test_sensor_without_dock_does_not_guess_focus(self) -> None:
        # Firmware tanpa sensor dok: 0 kali diangkat bukan berarti fokus.
        readings = [ReadingPoint(t, light=400, temperature=24, humidity=55, motion=0) for t in range(0, 600, 10)]
        s = _summ(readings=readings)
        assert s.data_source == "device"
        assert (s.level, s.score, s.pickups, s.streak_s) == (None, None, None, None)
        assert s.pattern == [] and s.light == 400

    def test_dock_without_pickups_is_high_focus(self) -> None:
        s = _summ(readings=[ReadingPoint(t, dock=1) for t in range(0, 600, 10)])
        assert (s.level, s.score, s.pickups, s.streak_s) == ("HIGH", 100, 0, 600)

    def test_predictions_without_dock(self) -> None:
        s = _summ(readings=[ReadingPoint(0, light=400)], predictions=[PredictionPoint(10, "HIGH")])
        assert s.level == "HIGH" and s.pickups is None and s.streak_s is None
        assert set(s.pattern) == {"HIGH"}

    def test_score_is_clamped(self) -> None:
        s = _summ(active_s=60, readings=[ReadingPoint(0)], pickup_times=list(range(60)))
        assert s.score == 0

    def test_environment_stats(self) -> None:
        readings = [
            ReadingPoint(0, light=500, temperature=24.0, humidity=60, motion=0),
            ReadingPoint(1, light=700, temperature=26.0, humidity=None, motion=1),
            ReadingPoint(2, light=None, temperature=None, humidity=70, motion=1),
            ReadingPoint(3, light=600, temperature=25.05, humidity=65, motion=0),
            ReadingPoint(4, motion=1),
        ]
        s = _summ(readings=readings)
        assert (s.temp_avg, s.temp_min, s.temp_max) == (25.0, 24.0, 26.0)
        assert s.humidity == 65.0 and s.light == 600.0
        assert s.motion == 2

    def test_motion_none_when_pir_never_reported(self) -> None:
        assert _summ(readings=[ReadingPoint(0, light=100)]).motion is None

    def test_report_mentions_what_is_off(self) -> None:
        s = _summ(readings=[ReadingPoint(0, light=800, temperature=28.1, humidity=77)])
        assert s.report.startswith("Selama sesi, suhu 28,1 °C, kelembapan 77%, cahaya 800 belum sesuai target.")

    def test_report_when_room_is_fine(self) -> None:
        s = _summ(readings=[ReadingPoint(0, light=2500, temperature=24, humidity=55)])
        assert s.report == "Kondisi ruang sudah sesuai pola fokus terbaikmu. Pertahankan."

    def test_report_names_unread_sensors(self) -> None:
        s = _summ(readings=[ReadingPoint(0, light=2500)])
        assert s.report == (
            "Cahaya sudah sesuai target. Suhu dan kelembapan tidak terbaca selama sesi. "
            "Cek sambungan sensornya di ESP32 DevKit."
        )
        s = _summ(readings=[ReadingPoint(0, light=800)])
        assert s.report == (
            "Selama sesi, cahaya 800 belum sesuai target. Nyalakan lampu belajar supaya meja tidak gelap. "
            "Suhu dan kelembapan tidak terbaca selama sesi."
        )

    def test_report_when_only_model_data(self) -> None:
        assert _summ(predictions=[PredictionPoint(5, "LOW")]).report == NO_SENSOR_REPORT


class TestEnvironment:
    @pytest.mark.parametrize(("value", "text"), [(1.25, "1,2"), (27.36, "27,4"), (-0.5, "-0,5")])
    def test_fmt_num(self, value: float, text: str) -> None:
        assert fmt_num(value) == text

    @pytest.mark.parametrize(
        ("light", "label"), [(0, "Redup"), (1999, "Redup"), (2000, "Terang"), (4095, "Terang")]
    )
    def test_light_label_higher_is_brighter(self, light: float, label: str) -> None:
        assert light_label(light, TARGET) == label
        assert light_label(light, RoomTarget(light_min=0)) == "Terang"

    @pytest.mark.parametrize(
        ("temp", "label"), [(20, "Sejuk"), (23.9, "Sejuk"), (24, "Nyaman"), (27, "Nyaman"), (27.1, "Hangat")]
    )
    def test_temp_label(self, temp: float, label: str) -> None:
        assert temp_label(temp) == label

    def test_no_recommendation_on_target(self) -> None:
        recs = recommendations(temperature=25, humidity=45, light=2000, target=TARGET)
        assert recs == [] and env_status(recs) == "Nyaman"

    def test_all_three_recommendations(self) -> None:
        recs = recommendations(temperature=27.4, humidity=77, light=640, target=TARGET)
        assert [r["kind"] for r in recs] == ["temperature", "humidity", "light"]
        assert recs[0]["title"] == "Suhu 27,4 °C · target ~24 °C"
        assert "ventilasi" in recs[1]["advice"]
        assert recs[2] == {
            "kind": "light",
            "title": "Cahaya 640 · target minimal 2000",
            "advice": "Nyalakan lampu belajar supaya meja tidak gelap.",
        }
        assert env_status(recs) == "Perlu diatur"

    def test_status_incomplete_when_a_sensor_is_missing(self) -> None:
        missing = missing_names(temperature=None, humidity=None, light=2500)
        assert missing == ["suhu", "kelembapan"]
        assert env_status([], missing) == "Belum lengkap"
        recs = recommendations(temperature=None, humidity=None, light=800, target=TARGET)
        assert env_status(recs, missing) == "Perlu diatur"

    @pytest.mark.parametrize(
        ("names", "text"),
        [(["suhu"], "suhu"), (["suhu", "cahaya"], "suhu dan cahaya"), (["a", "b", "c"], "a, b, dan c")],
    )
    def test_join_names(self, names: list[str], text: str) -> None:
        assert join_names(names) == text

    def test_dry_air_advice(self) -> None:
        (rec,) = recommendations(temperature=None, humidity=30, light=None, target=TARGET)
        assert "kering" in rec["advice"]

    def test_missing_values_are_skipped(self) -> None:
        assert recommendations(temperature=None, humidity=None, light=None, target=TARGET) == []

    def test_custom_target(self) -> None:
        target = RoomTarget(temp_max=30, temp_ideal=28)
        assert recommendations(temperature=29, humidity=None, light=None, target=target) == []

    def test_report_text_lowercases_first_letter(self) -> None:
        recs = recommendations(temperature=None, humidity=None, light=1000, target=TARGET)
        assert report_text(recs).startswith("Selama sesi, cahaya 1000 belum sesuai target.")

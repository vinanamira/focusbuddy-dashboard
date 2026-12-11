"""Jalur HTTP alat (/api/iot/*) dan alur lengkap: data alat masuk ke sesi lalu jadi ringkasan."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app

from .helpers import DEVICE, FakeClock, assert_error, make_settings, prediction, sensor, start_session, vision


def _post(client: TestClient, kind: str, body: Any, headers: dict[str, str] | None = DEVICE) -> Any:
    return client.post(f"/api/iot/{kind}", json=body, headers=headers or {})


class TestDeviceKey:
    @pytest.mark.parametrize(
        "headers", [None, {"X-Device-Key": ""}, {"X-Device-Key": "salah"}, {"x-device-key": "KUNCI-ALAT-UJI"}]
    )
    def test_rejected(self, client: TestClient, headers: dict[str, str] | None) -> None:
        assert_error(_post(client, "sensor", sensor(), headers), 401, "device_key_invalid")

    def test_header_name_is_case_insensitive(self, client: TestClient) -> None:
        assert _post(client, "sensor", sensor(), {"x-device-key": "kunci-alat-uji"}).status_code == 202

    def test_disabled_without_key(self, tmp_path: Path) -> None:
        with TestClient(create_app(make_settings(tmp_path, device_key=""))) as c:
            assert_error(_post(c, "sensor", sensor()), 503, "device_http_disabled")

    def test_user_token_is_not_a_device_key(self, client: TestClient, auth: dict[str, str]) -> None:
        assert_error(_post(client, "sensor", sensor(), auth), 401, "device_key_invalid")


class TestIngestHttp:
    def test_accepted_without_session(self, client: TestClient, auth: dict[str, str]) -> None:
        r = _post(client, "sensor", sensor(timer_state="idle"))  # alat belum melihat orang duduk belajar
        assert r.status_code == 202 and r.json() == {"accepted": True, "stored": False, "sessionId": None}
        live = client.get("/api/live", headers=auth).json()
        assert live["sensor"] == {"light": 2310.0, "temperature": 28.4, "humidity": 71.0, "motion": 0}
        assert live["deviceSessionId"] == "S07" and live["online"] is True

    @pytest.mark.parametrize(
        ("kind", "body", "needle"),
        [
            ("sensor", sensor(light=5000), "light"),
            ("sensor", sensor(timer_state="stop"), "timer_state"),
            ("vision", {"label": "cat"}, "label"),
            ("prediction", {**prediction("LOW"), "label": "HIGH"}, "argmax"),
            ("prediction", {"label": "LOW"}, "window_start_s"),
            ("sensor", [1, 2], "objek JSON"),
        ],
    )
    def test_invalid_payload_is_recorded(
        self, client: TestClient, auth: dict[str, str], kind: str, body: Any, needle: str
    ) -> None:
        r = assert_error(_post(client, kind, body), 422, "invalid_payload")
        assert needle in r["detail"]
        stats = client.get("/api/device", headers=auth).json()["stats"]
        assert stats["invalid"] == 1 and needle in stats["lastError"]

    def test_not_json(self, client: TestClient) -> None:
        r = client.post("/api/iot/sensor", content=b"light=2310", headers={**DEVICE, "Content-Type": "text/plain"})
        assert_error(r, 422, "invalid_payload")

    def test_body_too_large(self, client: TestClient) -> None:
        big = json.dumps(sensor(pad="x" * 70_000))
        r = client.post("/api/iot/sensor", content=big, headers={**DEVICE, "Content-Type": "application/json"})
        assert_error(r, 413, "payload_too_large")

    def test_vision_updates_phone_visible(self, client: TestClient, auth: dict[str, str]) -> None:
        for label in ("phone_visible", "phone_visible", "book_only"):
            assert _post(client, "vision", vision(label=label, scores={})).status_code == 202
        assert client.get("/api/live", headers=auth).json()["phoneVisible"] is True

    def test_prediction_shown_live(self, client: TestClient, auth: dict[str, str]) -> None:
        _post(client, "prediction", prediction("HIGH"))
        live = client.get("/api/live", headers=auth).json()
        assert live["prediction"]["label"] == "HIGH" and live["prediction"]["proba"]["HIGH"] == 0.8


class TestSessionFlow:
    """Alat mengirim data selama sesi berjalan, lalu ringkasan dihitung saat sesi diakhiri."""

    def _tick(self, client: TestClient, clock: FakeClock, seconds: float, **over: Any) -> Any:
        clock.advance(seconds)
        return _post(client, "sensor", sensor(**over))

    def test_full_session(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        sid = start_session(client, auth)["id"]
        assert self._tick(client, clock, 1, dock=1, motion=0, temperature=27.0, humidity=70, light=2400).json() == {
            "accepted": True,
            "stored": True,
            "sessionId": sid,
        }
        self._tick(client, clock, 60, dock=0, motion=1, temperature=28.0, humidity=72, light=2300)  # HP diangkat
        self._tick(client, clock, 60, dock=1, motion=0, temperature=29.0, humidity=74, light=2500)  # kembali
        clock.advance(10)
        _post(client, "prediction", prediction("LOW"))
        clock.advance(10)
        _post(client, "prediction", prediction("HIGH"))

        client.post(f"/api/sessions/{sid}/pause", headers=auth)
        r = self._tick(client, clock, 30, dock=0, temperature=40.0)  # saat dijeda: tidak disimpan
        assert r.json()["stored"] is False
        client.post(f"/api/sessions/{sid}/resume", headers=auth)
        self._tick(client, clock, 1, dock=1, temperature=28.0, humidity=72, light=2400)

        clock.advance(10 * 60)
        out = client.post(f"/api/sessions/{sid}/end", headers=auth).json()

        assert out["dataSource"] == "device"
        assert out["pickups"] == 1
        assert out["temp"] == {"avg": 28.0, "min": 27.0, "max": 29.0}  # bacaan 40 °C saat jeda tidak ikut
        assert out["humidity"] == 72 and out["light"] == 2400 and out["motion"] == 1
        # rata-rata peluang: LOW (0,8+0,05)/2 = 0,425, HIGH 0,425, MODERATE 0,15 -> seri, urutan kelas: LOW
        assert out["level"] == "LOW" and out["score"] == round(100 * (0.425 + 0.5 * 0.15))
        assert out["minutes"] == 12  # 141 dtk + 1 + 600 setelah jeda = 742 dtk
        assert len(out["pattern"]) == 11 and len(out["patternHeights"]) == 11
        assert "suhu 28,0 °C" in out["report"] and "cahaya" not in out["report"]  # 2400: lampu menyala
        texts = [e[1] for e in out["events"]]
        assert texts[:4] == [
            "Sesi Pomodoro dimulai",
            "HP diangkat dari tempatnya",
            "HP kembali ke tempatnya",
            "Fokus naik ke tinggi",
        ]
        assert texts[-1].startswith("Sesi selesai · fokus terpanjang ")
        levels = {e[1]: e[2] for e in out["events"]}
        assert levels["HP diangkat dari tempatnya"] == "MODERATE" and levels["Fokus naik ke tinggi"] == "HIGH"

    def test_data_goes_to_latest_running_session(self, client: TestClient, register: Any, clock: FakeClock) -> None:
        a = register("a@contoh.com")
        b = register("b@contoh.com")
        sid_a = start_session(client, a)["id"]
        clock.advance(5)
        sid_b = start_session(client, b)["id"]
        assert _post(client, "sensor", sensor()).json()["sessionId"] == sid_b
        client.post(f"/api/sessions/{sid_b}/pause", headers=b)
        assert _post(client, "sensor", sensor()).json()["sessionId"] == sid_a

    def test_deleting_session_removes_its_device_data(
        self, client: TestClient, auth: dict[str, str], clock: FakeClock
    ) -> None:
        sid = start_session(client, auth)["id"]
        self._tick(client, clock, 1, dock=1)
        self._tick(client, clock, 1, dock=0)
        _post(client, "prediction", prediction())
        assert client.delete(f"/api/sessions/{sid}", headers=auth).status_code == 204

        async def count() -> list[int]:
            from sqlalchemy import func, select

            from backend.db.models import Prediction, SensorReading, SessionEvent

            async with client.app.state.sessionmaker() as db:  # type: ignore[attr-defined]
                return [
                    await db.scalar(select(func.count()).select_from(m))
                    for m in (SensorReading, Prediction, SessionEvent)
                ]

        assert client.portal.call(count) == [0, 0, 0]  # type: ignore[union-attr]


class TestDashboard:
    def test_shape_matches_web_data(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        sid = start_session(client, auth)["id"]
        clock.advance(1)
        _post(client, "sensor", sensor())
        clock.advance(20 * 60)
        client.post(f"/api/sessions/{sid}/end", headers=auth)
        _post(client, "sensor", sensor())  # kondisi ruang "saat ini" hanya dari sensor yang masih terhubung

        d = client.get("/api/dashboard", headers=auth).json()
        assert set(d) == {
            "user",
            "prefs",
            "active",
            "device",
            "summary",
            "trend7",
            "env",
            "insight",
            "flow",
            "target",
            "sensorsStart",
            "sessions",
        }
        assert set(d["summary"]) == {"today", "week", "all"}
        assert d["active"] is None and d["prefs"]["preset"] == "25/5"
        assert set(d["summary"]["today"]) == {
            "sessions",
            "focusMin",
            "avgMin",
            "avgScore",
            "streak",
            "delta",
            "title",
            "text",
        }
        assert d["summary"]["today"]["avgScore"] == 100  # status dok ada, tanpa prediksi dan tanpa HP diangkat
        assert d["summary"]["today"]["sessions"] == 1 and d["summary"]["today"]["focusMin"] == 20
        assert len(d["trend7"]) == 7 and d["trend7"][-1] == {
            "d": "Jum",
            "date": "2026-12-11",
            "min": 20,
            "level": "HIGH",  # status dok ada, HP tidak pernah diangkat: fokus tinggi
        }
        assert d["env"] == {
            "temp": 28.4,
            "humidity": 71.0,
            "light": 2310.0,
            "lightLabel": "Terang",
            "status": "Perlu diatur",
        }
        assert d["target"] == {"tempMax": 25.0, "tempIdeal": 24.0, "humMin": 45.0, "humMax": 65.0, "lightMin": 2000.0}
        assert [f["name"] for f in d["flow"]] == ["ESP32 DevKit", "ESP32-CAM", "Layanan model", "Aplikasi FocusBuddy"]
        assert d["sensorsStart"]["light"] == 2310.0
        assert set(d["device"]) >= {"name", "firmware", "online"}
        assert d["sessions"][0]["id"] == sid and d["insight"]["source"] == "none"

    def test_summary_and_trend_endpoints(self, client: TestClient, auth: dict[str, str]) -> None:
        r = client.get("/api/stats/summary?range=today", headers=auth)
        assert r.status_code == 200 and r.json()["sessions"] == 0
        assert len(client.get("/api/stats/trend?days=14", headers=auth).json()) == 14
        assert_error(client.get("/api/stats/summary?range=month", headers=auth), 422, "validation_error")
        assert_error(client.get("/api/stats/trend?days=0", headers=auth), 422, "validation_error")
        assert_error(client.get("/api/stats/trend?days=32", headers=auth), 422, "validation_error")
        assert_error(client.get("/api/dashboard"), 401, "not_authenticated")


class TestProgress:
    def test_running_session(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        sid = start_session(client, auth)["id"]
        assert client.get("/api/dashboard", headers=auth).json()["active"]["id"] == sid
        empty = client.get(f"/api/sessions/{sid}/progress", headers=auth).json()
        assert empty["pickups"] == 0 and empty["level"] is None and empty["readings"] == []
        assert [e["text"] for e in empty["events"]] == ["Sesi Pomodoro dimulai"]

        clock.advance(10)
        _post(client, "sensor", sensor(dock=1, light=100))
        clock.advance(400)  # bacaan pertama jatuh di luar jendela 5 menit
        _post(client, "sensor", sensor(dock=0, light=200))
        _post(client, "prediction", prediction("MODERATE"))
        clock.advance(5)
        p = client.get(f"/api/sessions/{sid}/progress", headers=auth).json()
        assert p["status"] == "running" and p["elapsedS"] == 415.0
        assert p["pickups"] == 1 and p["level"] == "MODERATE"
        assert [r["light"] for r in p["readings"]] == [200.0]
        assert p["readings"][0]["tS"] == 410.0
        last = p["events"][-1]
        assert last == {"tS": 410.0, "kind": "pickup", "text": "HP diangkat dari tempatnya", "level": "MODERATE"}

    def test_completed_session_uses_final_length(
        self, client: TestClient, auth: dict[str, str], clock: FakeClock
    ) -> None:
        sid = start_session(client, auth)["id"]
        clock.advance(120)
        client.post(f"/api/sessions/{sid}/end", headers=auth)
        clock.advance(3600)
        p = client.get(f"/api/sessions/{sid}/progress", headers=auth).json()
        assert p["status"] == "completed" and p["elapsedS"] == 120.0

    def test_private_and_validated(self, client: TestClient, register: Any) -> None:
        a = register("a@contoh.com")
        b = register("b@contoh.com")
        sid = start_session(client, a)["id"]
        assert_error(client.get(f"/api/sessions/{sid}/progress", headers=b), 404, "session_not_found")
        assert_error(client.get("/api/sessions/xyz/progress", headers=a), 422, "validation_error")
        assert_error(client.get(f"/api/sessions/{sid}/progress"), 401, "not_authenticated")


class TestSensorOnlyFirmware:
    """Firmware tim saat ini (lewat services/mqtt_relay.py): LDR, DHT, PIR saja, tanpa status dok dan kamera."""

    def _only_sensor(self, **over: Any) -> dict[str, Any]:
        msg = sensor(**over)
        del msg["dock"]
        return msg

    def test_summary_does_not_invent_focus(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        sid = start_session(client, auth)["id"]
        for _ in range(5):
            clock.advance(1)
            _post(client, "sensor", self._only_sensor(temperature=None, humidity=None, light=2500))
        clock.advance(60)
        out = client.post(f"/api/sessions/{sid}/end", headers=auth).json()
        assert out["dataSource"] == "device"
        assert out["pickups"] is None and out["level"] is None and out["score"] is None and out["streak"] is None
        assert out["pattern"] == [] and out["light"] == 2500
        assert out["report"] == (
            "Cahaya sudah sesuai target. Suhu dan kelembapan tidak terbaca selama sesi. "
            "Cek sambungan sensornya di ESP32 DevKit."
        )
        assert out["events"][-1][1] == "Sesi selesai · ringkasan tersimpan"

    def test_room_status_incomplete_when_dht_fails(self, client: TestClient, auth: dict[str, str]) -> None:
        _post(client, "sensor", self._only_sensor(temperature=None, humidity=None, light=2500))
        env = client.get("/api/dashboard", headers=auth).json()["env"]
        assert env["status"] == "Belum lengkap" and env["temp"] is None

    def test_stale_reading_is_not_shown_as_now(
        self, client: TestClient, auth: dict[str, str], clock: FakeClock
    ) -> None:
        _post(client, "sensor", self._only_sensor())
        clock.advance(12)  # batas "Terlambat": 4 x 3 detik
        assert client.get("/api/dashboard", headers=auth).json()["env"] is not None
        clock.advance(1)
        assert client.get("/api/dashboard", headers=auth).json()["env"] is None
        live = client.get("/api/live", headers=auth).json()
        assert live["sensor"] is None and live["env"] is None and live["recommendations"] == []

    def test_web_session_decides_recording(self, client: TestClient, auth: dict[str, str]) -> None:
        # session_active=false dari alat (timer_state idle) tetap dicatat selama sesi web berjalan.
        assert _post(client, "sensor", self._only_sensor(timer_state="idle")).json()["stored"] is False
        start_session(client, auth)
        assert _post(client, "sensor", self._only_sensor(timer_state="idle")).json()["stored"] is True


class TestDeviceSessions:
    """Sesi mengikuti alat: kamera memulai dan menjeda sesi, alat mengakhirinya (keputusan tim hardware)."""

    def test_camera_starts_pauses_and_ends(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        assert _post(client, "sensor", sensor(timer_state="idle")).json()["stored"] is False
        clock.advance(1)
        first = _post(client, "sensor", sensor(timer_state="running")).json()
        act = client.get("/api/sessions/active", headers=auth).json()
        assert first["stored"] is True and act["id"] == first["sessionId"]
        assert act["method"] == "alat" and act["status"] == "running" and act["preset"] is None
        clock.advance(60)
        assert _post(client, "sensor", sensor(timer_state="paused")).json()["stored"] is False
        assert client.get("/api/sessions/active", headers=auth).json()["status"] == "paused"
        clock.advance(30)
        _post(client, "sensor", sensor(timer_state="running"))
        assert client.get("/api/sessions/active", headers=auth).json()["status"] == "running"
        clock.advance(60)
        _post(client, "sensor", sensor(timer_state="idle"))
        assert_error(client.get("/api/sessions/active", headers=auth), 404, "no_active_session")
        out = client.get(f"/api/sessions/{act['id']}", headers=auth).json()
        assert out["method"] == "alat" and out["minutes"] == 2  # 120 dtk aktif, 30 dtk jeda tidak dihitung
        texts = [e[1] for e in out["events"]]
        assert texts[:3] == ["Sesi dari alat dimulai", "Sesi dijeda", "Sesi dilanjutkan"]

    def test_every_account_sees_device_session(self, client: TestClient, register: Any, clock: FakeClock) -> None:
        # Alatnya hanya satu: sesi dari alat terlihat di semua akun, termasuk akun yang dibuat belakangan.
        a = register("a@contoh.com")
        b = register("b@contoh.com")
        sid = _post(client, "sensor", sensor(timer_state="running")).json()["sessionId"]
        assert client.get("/api/sessions/active", headers=a).json()["id"] == sid
        assert client.get("/api/dashboard", headers=b).json()["active"]["id"] == sid
        clock.advance(120)
        _post(client, "sensor", sensor(timer_state="idle"))
        c = register("penilai@contoh.com")
        items = client.get("/api/sessions", headers=c).json()["items"]
        assert [i["id"] for i in items] == [sid] and items[0]["method"] == "alat"
        assert client.get(f"/api/sessions/{sid}", headers=c).json()["minutes"] == 2

    def test_device_session_without_any_account(self, client: TestClient) -> None:
        assert _post(client, "sensor", sensor(timer_state="running")).json()["stored"] is True

    def test_web_cannot_change_device_session(self, client: TestClient, auth: dict[str, str]) -> None:
        sid = _post(client, "sensor", sensor(timer_state="running")).json()["sessionId"]
        for action in ("pause", "end"):
            assert_error(client.post(f"/api/sessions/{sid}/{action}", headers=auth), 409, "session_device_managed")
        assert_error(client.delete(f"/api/sessions/{sid}", headers=auth), 409, "session_device_managed")
        assert client.get("/api/sessions/active", headers=auth).json()["status"] == "running"

    def test_device_account_cannot_log_in(self, client: TestClient) -> None:
        _post(client, "sensor", sensor(timer_state="running"))  # akun alat dibuat di sini
        r = client.post("/api/auth/login", json={"email": "alat-focusbuddy", "password": ""})
        assert r.status_code == 422

    def test_manual_session_is_kept_when_device_starts(self, client: TestClient, auth: dict[str, str]) -> None:
        sid = start_session(client, auth)["id"]
        assert _post(client, "sensor", sensor(timer_state="running")).json()["sessionId"] == sid

"""Status langsung alat (iot/live.py) dan siaran WebSocket (iot/hub.py), tanpa server."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime

import pytest

from backend.core.settings import RoomTarget
from backend.iot.contract import PredictionMessage, SensorMessage, VisionMessage
from backend.iot.hub import LiveHub
from backend.iot.live import LiveState, ago

from .helpers import prediction, sensor

T0 = 1_000_000.0


def S(**over: object) -> SensorMessage:
    return SensorMessage.model_validate(sensor(**over))


class TestDock:
    def test_pickup_and_return(self) -> None:
        live = LiveState()
        assert live.apply_sensor(S(dock=1), T0) is None  # nilai pertama bukan perubahan
        assert live.apply_sensor(S(dock=1), T0 + 1) is None
        assert live.apply_sensor(S(dock=0), T0 + 2) == "pickup"
        assert live.apply_sensor(S(dock=None), T0 + 3) is None  # dok tidak terbaca: status lama dipertahankan
        assert live.dock == 0
        assert live.apply_sensor(S(dock=1), T0 + 4) == "return"

    def test_new_device_session_resets_dock(self) -> None:
        live = LiveState()
        live.apply_sensor(S(dock=1, session_id="A"), T0)
        assert live.apply_sensor(S(dock=0, session_id="B"), T0 + 1) is None
        assert live.device_session_id == "B"


class TestVision:
    def test_majority_of_last_three_seconds(self) -> None:
        live = LiveState()
        assert live.phone_visible(T0) is None
        for i, label in enumerate(["phone_visible", "phone_visible", "book_only"]):
            live.apply_vision(VisionMessage(label=label), T0 + i * 0.5)
        assert live.phone_visible(T0 + 1.5) is True
        live.apply_vision(VisionMessage(label="empty"), T0 + 1.6)
        assert live.phone_visible(T0 + 1.6) is True  # 2 dari 4 = 50%
        assert live.phone_visible(T0 + 10) is None  # frame lama sudah kedaluwarsa


class TestDevices:
    def test_states_by_age(self) -> None:
        live = LiveState()
        assert {d["key"]: d["state"] for d in live.devices(T0)} == {"sensor": "down", "camera": "down", "model": "down"}
        live.apply_sensor(S(), T0)
        assert live._device("focusbuddy/sensor", T0 + 2)["state"] == "ok"
        assert live._device("focusbuddy/sensor", T0 + 5)["state"] == "warn"
        assert live._device("focusbuddy/sensor", T0 + 20)["state"] == "down"
        assert live.online(T0 + 1) and not live.online(T0 + 5)

    def test_model_gets_window_grace(self) -> None:
        live = LiveState()
        live.apply_prediction(PredictionMessage.model_validate(prediction()), T0)
        assert live._device("focusbuddy/prediction", T0 + 12)["state"] == "ok"
        assert live.snapshot(T0 + 12, RoomTarget())["prediction"]["label"] == "LOW"
        assert live.snapshot(T0 + 53, RoomTarget())["prediction"] is None  # 4 x 13 dtk: tebakan lama tidak ditampilkan

    def test_broker_row_only_when_mqtt_enabled(self) -> None:
        assert "broker" not in [d["key"] for d in LiveState().devices(T0)]
        live = LiveState(mqtt_enabled=True, broker="localhost:1883")
        broker = live.devices(T0)[0]
        assert broker["key"] == "broker" and broker["state"] == "down" and broker["detail"] == "localhost:1883"
        live.set_broker(True)
        assert live.devices(T0)[0]["state"] == "ok"

    def test_detail_uses_indonesian_decimal(self) -> None:
        live = LiveState()
        for i in range(5):
            live.apply_sensor(S(), T0 + i)
        assert live._device("focusbuddy/sensor", T0 + 4)["detail"] == "Terakhir kirim baru saja, 0,5 pesan/dtk"

    @pytest.mark.parametrize(("seconds", "text"), [(0.5, "baru saja"), (12, "12 dtk lalu"), (150, "2 mnt lalu")])
    def test_ago(self, seconds: float, text: str) -> None:
        assert ago(seconds) == text


class TestSnapshot:
    def test_empty(self) -> None:
        snap = LiveState().snapshot(T0, RoomTarget())
        assert snap["sensor"] is None and snap["env"] is None and snap["recommendations"] == []
        assert snap["timer_state"] == "idle" and snap["online"] is False

    def test_env_and_recommendations(self) -> None:
        live = LiveState()
        live.apply_sensor(S(temperature=28.0, humidity=60, light=300), T0)
        snap = live.snapshot(T0, RoomTarget())
        assert snap["env"] == {
            "temp": 28.0,
            "humidity": 60.0,
            "light": 300.0,
            "light_label": "Redup",
            "status": "Perlu diatur",
        }
        assert [r["kind"] for r in snap["recommendations"]] == ["temperature", "light"]  # 300: meja gelap

    def test_invalid_counter(self) -> None:
        live = LiveState()
        live.record_invalid("focusbuddy/sensor", "light: Maksimal 4095.", T0)
        stats = live.ingest_stats()
        assert stats["invalid"] == 1 and stats["last_error"] == "focusbuddy/sensor: light: Maksimal 4095."
        assert stats["last_error_at"] == datetime.fromtimestamp(T0, UTC)


class TestHub:
    @pytest.mark.anyio
    async def test_broadcast_and_targeting(self) -> None:
        hub = LiveHub()
        a, b = hub.subscribe(1), hub.subscribe(2)
        now = datetime(2026, 12, 11, tzinfo=UTC)
        assert hub.publish("sensor", {"x": 1}, at=now) == 2
        assert hub.publish("event", {"y": 2}, at=now, user_id=2) == 1
        assert a.qsize() == 1 and b.qsize() == 2
        assert (await b.get()) == {"type": "sensor", "data": {"x": 1}, "at": "2026-12-11T00:00:00Z"}
        hub.unsubscribe(a)
        assert len(hub) == 1

    @pytest.mark.anyio
    async def test_slow_client_drops_oldest(self) -> None:
        hub = LiveHub(queue_size=3)
        q = hub.subscribe(1)
        now = datetime(2026, 12, 11, tzinfo=UTC)
        for i in range(5):
            hub.publish("n", i, at=now)
        assert [(await q.get())["data"] for _ in range(3)] == [2, 3, 4]
        assert isinstance(q, asyncio.Queue)

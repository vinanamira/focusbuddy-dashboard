"""GET /api/live, GET /api/device, dan WebSocket /api/live/ws."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from .conftest import Register
from .helpers import DEVICE, FakeClock, assert_error, sensor, start_session


def _token(headers: dict[str, str]) -> str:
    return headers["Authorization"].removeprefix("Bearer ")


class TestSnapshot:
    def test_requires_login(self, client: TestClient) -> None:
        assert_error(client.get("/api/live"), 401, "not_authenticated")
        assert_error(client.get("/api/device"), 401, "not_authenticated")

    def test_empty_snapshot(self, client: TestClient, auth: dict[str, str]) -> None:
        live = client.get("/api/live", headers=auth).json()
        assert live["sensor"] is None and live["env"] is None and live["prediction"] is None and live["vision"] is None
        assert live["timerState"] == "idle" and live["online"] is False and live["mqttEnabled"] is False
        assert [d["key"] for d in live["devices"]] == ["sensor", "camera", "model"]
        assert {d["state"] for d in live["devices"]} == {"down"}
        assert live["stats"] == {"received": 0, "invalid": 0, "dropped": 0, "lastError": None, "lastErrorAt": None}

    def test_device_goes_stale(self, client: TestClient, auth: dict[str, str], clock: FakeClock) -> None:
        client.post("/api/iot/sensor", json=sensor(), headers=DEVICE)
        assert client.get("/api/device", headers=auth).json()["online"] is True
        clock.advance(6)
        dev = client.get("/api/device", headers=auth).json()
        assert dev["online"] is False and dev["devices"][0]["state"] == "warn"
        assert dev["name"] == "FocusBuddy Desk"

    def test_recommendations(self, client: TestClient, auth: dict[str, str]) -> None:
        client.post("/api/iot/sensor", json=sensor(temperature=24, humidity=30, light=200), headers=DEVICE)
        live = client.get("/api/live", headers=auth).json()
        assert [r["kind"] for r in live["recommendations"]] == ["humidity", "light"]  # 200: meja gelap
        assert live["env"]["status"] == "Perlu diatur" and live["env"]["lightLabel"] == "Redup"


class TestWebSocket:
    def _connect(self, client: TestClient, headers: dict[str, str]) -> Any:
        ws = client.websocket_connect("/api/live/ws")
        conn = ws.__enter__()
        conn.send_json({"type": "auth", "token": _token(headers)})
        first = conn.receive_json()
        assert first["type"] == "snapshot" and "devices" in first["data"]
        return ws, conn

    @pytest.mark.parametrize(
        "first",
        [
            {"type": "auth", "token": "salah"},
            {"type": "auth"},
            {"type": "auth", "token": 123},
            {"type": "ping"},
            ["auth"],
        ],
    )
    def test_rejects_bad_auth(self, client: TestClient, first: Any) -> None:
        with client.websocket_connect("/api/live/ws") as ws:
            ws.send_json(first)
            with pytest.raises(WebSocketDisconnect) as err:
                ws.receive_json()
        assert err.value.code == 1008

    def test_rejects_non_json_auth(self, client: TestClient) -> None:
        with client.websocket_connect("/api/live/ws") as ws:
            ws.send_text("halo")
            with pytest.raises(WebSocketDisconnect) as err:
                ws.receive_json()
        assert err.value.code == 1008

    def test_auth_timeout(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("backend.routers.live.AUTH_TIMEOUT_S", 0.05)
        with client.websocket_connect("/api/live/ws") as ws, pytest.raises(WebSocketDisconnect) as err:
            ws.receive_json()
        assert err.value.code == 1008

    def test_client_leaves_before_auth(self, client: TestClient, auth: dict[str, str]) -> None:
        with client.websocket_connect("/api/live/ws") as ws:
            ws.close()
        assert client.get("/api/live", headers=auth).status_code == 200  # server tetap sehat
        assert len(client.app.state.hub) == 0  # type: ignore[attr-defined]

    def test_revoked_token_rejected(self, client: TestClient, auth: dict[str, str]) -> None:
        client.post(
            "/api/users/me/password",
            json={"currentPassword": "rahasia123", "newPassword": "sandibaru456"},
            headers=auth,
        )
        with client.websocket_connect("/api/live/ws") as ws:
            ws.send_json({"type": "auth", "token": _token(auth)})
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()

    def test_stream_ping_and_unknown(self, client: TestClient, auth: dict[str, str]) -> None:
        ws, conn = self._connect(client, auth)
        try:
            client.post("/api/iot/sensor", json=sensor(light=1000, timer_state="idle"), headers=DEVICE)
            msg = conn.receive_json()
            assert msg["type"] == "sensor" and msg["data"]["sensor"]["light"] == 1000.0
            assert msg["at"].endswith("Z")
            conn.send_json({"type": "ping"})
            assert conn.receive_json()["type"] == "pong"
            conn.send_text("bukan json")
            assert conn.receive_json()["type"] == "error"
            conn.send_bytes(b"\x00\x01")
            assert conn.receive_json()["type"] == "error"
            client.post("/api/iot/vision", json={"label": "empty"}, headers=DEVICE)
            client.post("/api/iot/vision", json={"label": "book_only", "scores": {"book_only": 0.9}}, headers=DEVICE)
            vision = conn.receive_json()
            assert vision["type"] == "vision" and vision["at"] == msg["at"]
            assert vision["data"] == {"label": "empty", "scores": {}, "phoneVisible": False}
            assert conn.receive_json()["data"]["scores"] == {"book_only": 0.9}
        finally:
            ws.__exit__(None, None, None)
        assert len(client.app.state.hub) == 0  # type: ignore[attr-defined]

    def test_session_messages_are_private(self, client: TestClient, register: Register, clock: FakeClock) -> None:
        a = register("a@contoh.com")
        b = register("b@contoh.com")
        ws, conn = self._connect(client, a)
        try:
            start_session(client, b)  # sesi milik B tidak dikirim ke A
            clock.advance(1)
            sid = start_session(client, a)["id"]
            msg = conn.receive_json()
            assert msg["type"] == "session" and msg["data"]["id"] == sid and msg["data"]["status"] == "running"

            client.post("/api/iot/sensor", json=sensor(dock=1), headers=DEVICE)
            assert conn.receive_json()["type"] == "sensor"
            client.post("/api/iot/sensor", json=sensor(dock=0), headers=DEVICE)
            event = conn.receive_json()
            assert event["type"] == "event"
            assert event["data"]["sessionId"] == sid and event["data"]["text"] == "HP diangkat dari tempatnya"
            assert conn.receive_json()["type"] == "sensor"
        finally:
            ws.__exit__(None, None, None)


def test_snapshot_keeps_last_vision_frame(client: TestClient, auth: dict[str, str]) -> None:
    client.post("/api/iot/vision", json={"label": "phone_visible", "scores": {"phone_visible": 0.87}}, headers=DEVICE)
    vision = client.get("/api/live", headers=auth).json()["vision"]
    assert vision == {"label": "phone_visible", "scores": {"phone_visible": 0.87}}

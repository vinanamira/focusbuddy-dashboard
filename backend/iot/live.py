"""Status langsung alat, disimpan di memori proses (satu worker uvicorn).

Logikanya mengikuti MqttSource di focusbuddy/sources.py, tanpa pandas dan tanpa thread:
semua perubahan terjadi di event loop asyncio. Waktu (`now`) dikirim pemanggil dalam detik epoch.
"""

from __future__ import annotations

from collections import deque
from typing import Any

from focusbuddy.config import TOPIC_PREDICTION, TOPIC_SENSOR, TOPIC_VISION, WINDOW_S

from ..core.clock import from_timestamp
from ..core.settings import RoomTarget
from ..services.environment import env_status, light_label, missing_names, recommendations
from .contract import PredictionMessage, SensorMessage, VisionMessage

VISION_WINDOW_S = 3.0  # HP dianggap terlihat kalau mayoritas frame 3 detik terakhir phone_visible
RATE_SPAN_S = 10.0

# topik -> (key, nama, batas segar dalam detik)
DEVICES: dict[str, tuple[str, str, float]] = {
    TOPIC_SENSOR: ("sensor", "ESP32 DevKit", 3.0),
    TOPIC_VISION: ("camera", "ESP32-CAM", 3.0),
    TOPIC_PREDICTION: ("model", "Layanan model", WINDOW_S + 3.0),
}


def ago(seconds: float) -> str:
    if seconds < 1.5:
        return "baru saja"
    if seconds < 60:
        return f"{seconds:.0f} dtk lalu"
    return f"{seconds / 60:.0f} mnt lalu"


class TopicStats:
    def __init__(self) -> None:
        self.last: float | None = None
        self.times: deque[float] = deque(maxlen=200)

    def hit(self, now: float) -> None:
        self.last = now
        self.times.append(now)

    def rate(self, now: float, span: float = RATE_SPAN_S) -> float:
        return sum(1 for t in self.times if now - t <= span) / span


class LiveState:
    def __init__(self, *, mqtt_enabled: bool = False, broker: str = "") -> None:
        self.mqtt_enabled = mqtt_enabled
        self.broker = broker
        self.broker_connected = False
        self.broker_error: str | None = None
        self.model_ready = False  # model fokus di backend terpasang (lihat iot/focus_model.py)
        self.model_error: str | None = None
        self.stats = {topic: TopicStats() for topic in DEVICES}
        self.received = 0
        self.invalid = 0
        self.dropped = 0  # antrean MQTT penuh
        self.last_error: str | None = None
        self.last_error_at: float | None = None

        self.device_session_id: str | None = None
        self.timer_state = "idle"
        self.elapsed_s: float | None = None
        self.duration_s: float | None = None
        self.sensor: dict[str, Any] | None = None
        self.dock: int | None = None
        self.vision: deque[tuple[float, str]] = deque(maxlen=64)
        self.vision_last: dict[str, Any] | None = None
        self.prediction: dict[str, Any] | None = None
        self.updated_at: float | None = None

    # -- data masuk -----------------------------------------------------------
    def _hit(self, topic: str, now: float) -> None:
        self.received += 1
        self.stats[topic].hit(now)
        self.updated_at = now

    def apply_sensor(self, msg: SensorMessage, now: float) -> str | None:
        """Perbarui status. Kembalikan "pickup" (HP diangkat), "return" (HP kembali), atau None."""
        self._hit(TOPIC_SENSOR, now)
        if msg.session_id is not None and msg.session_id != self.device_session_id:
            self.device_session_id = msg.session_id
            self.dock = None  # sesi alat baru: perubahan dok dari sesi sebelumnya tidak dihitung
        self.timer_state = msg.timer_state
        self.elapsed_s = msg.elapsed_s
        self.duration_s = msg.duration_s
        self.sensor = {
            "light": msg.light,
            "temperature": msg.temperature,
            "humidity": msg.humidity,
            "motion": msg.motion,
        }
        change = None
        if msg.dock is not None:
            if self.dock == 1 and msg.dock == 0:
                change = "pickup"
            elif self.dock == 0 and msg.dock == 1:
                change = "return"
            self.dock = msg.dock
        return change

    def apply_vision(self, msg: VisionMessage, now: float) -> None:
        self._hit(TOPIC_VISION, now)
        self.vision.append((now, msg.label))
        self.vision_last = {"label": msg.label, "scores": dict(msg.scores)}

    def apply_prediction(self, msg: PredictionMessage, now: float) -> None:
        self._hit(TOPIC_PREDICTION, now)
        self.prediction = {
            "label": msg.label,
            "proba": dict(msg.proba),
            "window_start_s": msg.window_start_s,
            "received_at": now,
        }

    def record_invalid(self, topic: str, reason: str, now: float) -> None:
        self.invalid += 1
        self.last_error = f"{topic}: {reason}"
        self.last_error_at = now

    def set_broker(self, connected: bool, error: str | None = None) -> None:
        self.broker_connected = connected
        self.broker_error = error

    # -- dibaca API -----------------------------------------------------------
    def phone_visible(self, now: float) -> bool | None:
        recent = [label for t, label in self.vision if now - t < VISION_WINDOW_S]
        if not recent:
            return None
        return recent.count("phone_visible") / len(recent) >= 0.5

    def _device(self, topic: str, now: float) -> dict[str, Any]:
        key, name, fresh = DEVICES[topic]
        st = self.stats[topic]
        base = {"key": key, "name": name, "last_seen": from_timestamp(st.last), "rate": round(st.rate(now), 2)}
        if st.last is None:
            return {**base, "state": "down", "badge": "Terputus", "detail": "Belum kirim data"}
        age = max(0.0, now - st.last)
        if age <= fresh:
            rate = f"{st.rate(now):.1f}".replace(".", ",")
            return {
                **base,
                "state": "ok",
                "badge": "Terhubung",
                "detail": f"Terakhir kirim {ago(age)}, {rate} pesan/dtk",
            }
        if age <= fresh * 4:
            return {**base, "state": "warn", "badge": "Terlambat", "detail": f"Terakhir kirim {ago(age)}"}
        return {**base, "state": "down", "badge": "Terputus", "detail": f"Terakhir kirim {ago(age)}"}

    def devices(self, now: float) -> list[dict[str, Any]]:
        out = []
        if self.mqtt_enabled:
            out.append(
                {
                    "key": "broker",
                    "name": "Broker MQTT",
                    "state": "ok" if self.broker_connected else "down",
                    "badge": "Terhubung" if self.broker_connected else "Terputus",
                    "detail": self.broker_error or self.broker,
                    "last_seen": None,
                    "rate": 0.0,
                }
            )
        out.extend(self._device(topic, now) for topic in DEVICES)
        return out

    def online(self, now: float) -> bool:
        return self._device(TOPIC_SENSOR, now)["state"] == "ok"

    def sensor_now(self, now: float | None) -> dict[str, Any] | None:
        """Bacaan sensor terakhir, atau None kalau ESP32 DevKit sudah dianggap terputus (bukan lagi "saat ini")."""
        if self.sensor is None or (now is not None and self._device(TOPIC_SENSOR, now)["state"] == "down"):
            return None
        return dict(self.sensor)

    def ingest_stats(self) -> dict[str, Any]:
        return {
            "received": self.received,
            "invalid": self.invalid,
            "dropped": self.dropped,
            "last_error": self.last_error,
            "last_error_at": from_timestamp(self.last_error_at),
        }

    def env(self, target: RoomTarget, now: float | None = None) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
        """Kondisi ruang saat ini (bentuk FB.data.env) dan rekomendasi ruang. Kosong kalau sensor terputus."""
        sensor = self.sensor_now(now)
        if sensor is None:
            return None, []
        temp, hum, light = sensor["temperature"], sensor["humidity"], sensor["light"]
        recs = recommendations(temperature=temp, humidity=hum, light=light, target=target)
        env = {
            "temp": temp,
            "humidity": hum,
            "light": light,
            "light_label": light_label(light, target) if light is not None else None,
            "status": env_status(recs, missing_names(temperature=temp, humidity=hum, light=light)),
        }
        return env, [dict(r) for r in recs]

    def snapshot(self, now: float, target: RoomTarget) -> dict[str, Any]:
        env, recs = self.env(target, now)
        prediction = None
        # Tebakan lama (model sudah dianggap terputus) bukan lagi "sekarang", sama seperti sensor_now.
        if self.prediction is not None and self._device(TOPIC_PREDICTION, now)["state"] != "down":
            prediction = {**self.prediction, "received_at": from_timestamp(self.prediction["received_at"])}
        return {
            "mqtt_enabled": self.mqtt_enabled,
            "broker_connected": self.broker_connected,
            "online": self.online(now),
            "device_session_id": self.device_session_id,
            "timer_state": self.timer_state,
            "elapsed_s": self.elapsed_s,
            "duration_s": self.duration_s,
            "sensor": self.sensor_now(now),
            "dock": self.dock,
            "phone_visible": self.phone_visible(now),
            "vision": dict(self.vision_last) if self.vision_last else None,
            "prediction": prediction,
            "devices": self.devices(now),
            "model_ready": self.model_ready,
            "model_error": self.model_error,
            "env": env,
            "recommendations": recs,
            "stats": self.ingest_stats(),
            "updated_at": from_timestamp(self.updated_at),
        }

"""Relay: ESP32 tim di broker publik EMQX -> broker lokal FocusBuddy (kontrak focusbuddy/sensor).

Firmware ESP32 DevKit saat ini publish ke broker.emqx.io, topik focusbuddy/stage3/icha/sensors, ±1 kali per detik:
    {"device": "ESP32", "timestamp_ms": 10000, "session_active": true,
     "light_raw": 820, "temperature": 27.5, "humidity": 65, "motion": 0}
Relay ini mengubahnya ke format focusbuddy/sensor di README lalu mengirimnya ke broker lokal, jadi backend,
inference service, dan dashboard Streamlit tidak perlu diubah. Arahnya satu: dari EMQX ke lokal saja.

    python services/mqtt_relay.py                        # broker lokal di localhost:1883
    python services/mqtt_relay.py --to-broker mosquitto  # di Docker (docker compose --profile alat up -d)

Broker publik tidak berpassword: siapa pun bisa membaca atau mengirim ke topik itu. Cukup untuk prototipe.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
import uuid
from pathlib import Path

import paho.mqtt.client as mqtt

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from focusbuddy.config import (  # noqa: E402
    DEFAULT_BROKER, DEFAULT_PORT, DEVICE_BROKER, DEVICE_PORT, TOPIC_DEVICE_SENSORS, TOPIC_SENSOR,
)

MAX_PAYLOAD_BYTES = 16 * 1024


def _number(value: object) -> float | int | None:
    # DHT11 yang gagal baca bisa mengirim null/NaN: diteruskan sebagai null, bukan diisi angka buatan.
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def _bit(value: object) -> int | None:
    if isinstance(value, bool):
        return int(value)
    return value if value in (0, 1) and isinstance(value, int) else None


class Translator:
    """Ubah payload firmware ke kontrak focusbuddy/sensor.

    Firmware tidak mengirim ID sesi: relay membuatnya sendiri ("E" + jam mulai) setiap session_active berubah
    jadi true, atau saat timestamp_ms mundur (ESP32 restart). elapsed_s dihitung dari timestamp_ms.
    """

    def __init__(self) -> None:
        self.session_id: str | None = None
        self.start_ms: int | None = None
        self.last_ms: int | None = None

    def __call__(self, data: dict) -> dict:
        active = data.get("session_active", True) not in (False, 0, "false")  # tanpa kolom ini: anggap aktif
        ms = data.get("timestamp_ms")
        ms = ms if isinstance(ms, int) and not isinstance(ms, bool) and ms >= 0 else None
        rebooted = ms is not None and self.last_ms is not None and ms < self.last_ms
        self.last_ms = ms if ms is not None else self.last_ms

        if not active:
            self.session_id = self.start_ms = None
        elif self.session_id is None or rebooted:
            self.session_id = time.strftime("E%H%M%S")
            self.start_ms = ms

        out = {
            "timer_state": "running" if active else "idle",
            "light": _number(data.get("light_raw")),
            "temperature": _number(data.get("temperature")),
            "humidity": _number(data.get("humidity")),
            "motion": _bit(data.get("motion")),
        }
        if self.session_id is not None:
            out["session_id"] = self.session_id
            if ms is not None and self.start_ms is not None:
                out["elapsed_s"] = round((ms - self.start_ms) / 1000)
        return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-broker", default=DEVICE_BROKER)
    ap.add_argument("--from-port", type=int, default=DEVICE_PORT)
    ap.add_argument("--from-topic", default=TOPIC_DEVICE_SENSORS)
    ap.add_argument("--to-broker", default=DEFAULT_BROKER)
    ap.add_argument("--to-port", type=int, default=DEFAULT_PORT)
    args = ap.parse_args()

    translate = Translator()
    stats = {"sent": 0, "bad": 0}
    suffix = uuid.uuid4().hex[:8]  # broker publik: ID tetap bisa bentrok dengan relay orang lain

    local = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"focusbuddy-relay-out-{suffix}")
    local.reconnect_delay_set(1, 30)
    local.connect_async(args.to_broker, args.to_port, keepalive=30)
    local.loop_start()

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"{args.from_broker} menolak sambungan: {reason_code}")
            return
        client.subscribe(args.from_topic, qos=0)
        print(f"Tersambung ke {args.from_broker}:{args.from_port}, menunggu pesan di {args.from_topic}")

    def on_message(client, userdata, msg):
        try:
            if len(msg.payload) > MAX_PAYLOAD_BYTES:
                raise ValueError(f"pesan terlalu besar ({len(msg.payload)} byte)")
            data = json.loads(msg.payload)
            if not isinstance(data, dict):
                raise ValueError("pesan harus berupa objek JSON")
        except (ValueError, UnicodeDecodeError) as exc:
            stats["bad"] += 1
            print(f"Pesan dilewati: {exc}")
            return
        local.publish(TOPIC_SENSOR, json.dumps(translate(data)), qos=0)
        stats["sent"] += 1

    remote = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=f"focusbuddy-relay-in-{suffix}")
    remote.on_connect = on_connect
    remote.on_disconnect = lambda *a: print(f"Sambungan ke {args.from_broker} terputus, mencoba lagi…")
    remote.on_message = on_message
    remote.reconnect_delay_set(1, 30)
    remote.connect_async(args.from_broker, args.from_port, keepalive=30)
    remote.loop_start()

    print(f"Relay {args.from_broker} -> {args.to_broker}:{args.to_port} ({TOPIC_SENSOR})")
    while True:
        time.sleep(60)
        print(f"1 menit terakhir: {stats['sent']} pesan diteruskan, {stats['bad']} dilewati")
        stats.update(sent=0, bad=0)


if __name__ == "__main__":
    main()

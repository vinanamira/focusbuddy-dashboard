"""Sumber data dashboard.

Dashboard hanya membaca `Snapshot`. Ada dua sumber yang mengisinya:
- SimulationSource: memutar ulang CSV dataset (mode simulasi, boleh menurut guideline)
- MqttSource: data langsung dari ESP32 + inference service lewat broker MQTT lokal

Begitu alat siap, cukup pindah mode di sidebar. Tampilan tidak perlu diubah.
"""

from __future__ import annotations

import json
import random
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field

import pandas as pd

from .config import (
    CLASS_NAME,
    CLASSES,
    TOPIC_PREDICTION,
    TOPIC_SENSOR,
    TOPIC_VISION,
    WINDOW_S,
)
from .model import LoadedModel

WINDOW_COLUMNS = [
    "t_s", "label", "confidence", *[f"p_{c}" for c in CLASSES],
    "phone_frames_ratio", "dock_pickups", "true_label",
]
SENSOR_COLUMNS = ["t_s", "light", "temperature", "humidity", "motion"]

# Level kejadian: "ok" (baik), "info", "warn" (perlu perhatian)
Event = tuple[float, str, str]


@dataclass
class Device:
    name: str
    icon: str
    state: str  # "ok" | "info" | "warn" | "down"
    badge: str  # teks status singkat, mis. "Terhubung"
    detail: str
    key: str = ""  # penanda simpul di diagram alur data (file, model, replay, broker, sensor, camera)


@dataclass
class Snapshot:
    mode: str
    status: str  # "ok" | "waiting" | "error"
    status_text: str
    session_id: str | None
    timer_state: str  # "idle" | "running" | "paused" | "completed"
    elapsed_s: float | None
    duration_s: float | None
    sensor_now: dict | None
    sensor_hist: pd.DataFrame
    windows: pd.DataFrame
    phone_visible_now: bool | None
    dock_now: int | None
    devices: list[Device] = field(default_factory=list)
    events: list[Event] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    updated_at: float | None = None


def _label_event(t: float, label: str, prev: str) -> Event:
    level = {"LOW": "ok", "MODERATE": "info", "HIGH": "warn"}[label]
    arah = "naik" if CLASSES.index(label) > CLASSES.index(prev) else "turun"
    return (t, f"Distraksi {arah} ke {CLASS_NAME[label].lower()}", level)


def _ago(seconds: float) -> str:
    if seconds < 1.5:
        return "baru saja"
    if seconds < 60:
        return f"{seconds:.0f} dtk lalu"
    return f"{seconds / 60:.0f} mnt lalu"


# ---------------------------------------------------------------------------
# Simulasi: putar ulang CSV
# ---------------------------------------------------------------------------
class SimulationSource:
    def __init__(
        self,
        df: pd.DataFrame,
        *,
        session: str | None,
        speed: float,
        model: LoadedModel | None,
        synthetic: bool,
        source_name: str,
        seed: int = 7,
    ) -> None:
        self.speed = speed
        self.source_name = source_name
        self.model = model
        self.notes: list[str] = []
        if synthetic:
            self.notes.append(
                "Ini data contoh buatan, hanya untuk mencoba tampilan. "
                "Unggah CSV hasil rekam sensor di sidebar untuk melihat data asli."
            )

        if session:
            plan = df[df["session_id"] == session].sort_values("window_start_s")
        else:
            plan = self._round_robin(df, seed)
        plan = plan.reset_index(drop=True).copy()
        plan["t_s"] = plan.index * WINDOW_S
        plan["true_label"] = plan["label"] if "label" in plan else None
        self.session_label = session or "Campuran"

        if model is not None:
            preds = model.predict(plan)
            for col in preds:
                plan[col] = preds[col]
        else:
            plan["confidence"] = float("nan")
            for cls in CLASSES:
                plan[f"p_{cls}"] = (plan["label"] == cls).astype(float)
            self.notes.append(
                "Model belum ada, jadi warnanya diambil dari label rekaman. "
                "Jalankan tools/train_example.py untuk melihat tebakan model."
            )

        self.plan = plan
        self.total_s = len(plan) * WINDOW_S
        events: list[Event] = [(0.0, "Sesi dimulai", "info")]
        for t, k in zip(plan["t_s"], plan["dock_pickups"]):
            if k and k > 0:
                text = "HP diangkat dari tempatnya" if k == 1 else f"HP diangkat {int(k)} kali"
                events.append((t, text, "info"))
        prev = None
        for t, label in zip(plan["t_s"], plan["label"]):
            if prev is not None and label != prev:
                events.append(_label_event(t, label, prev))
            prev = label
        self.events = sorted(events, key=lambda e: e[0])
        self.t0 = time.monotonic()

    @staticmethod
    def _round_robin(df: pd.DataFrame, seed: int) -> pd.DataFrame:
        """Gabungkan semua sesi, kelas bergantian, supaya timeline bervariasi."""
        rng = random.Random(seed)
        by_class: dict[str, list[str]] = {}
        for sid, grp in df.groupby("session_id"):
            by_class.setdefault(str(grp["label"].mode().iat[0]), []).append(sid)
        for ids in by_class.values():
            rng.shuffle(ids)
        order: list[str] = []
        while any(by_class.values()):
            for cls in CLASSES:
                if by_class.get(cls):
                    order.append(by_class[cls].pop())
        parts = [df[df["session_id"] == sid].sort_values("window_start_s") for sid in order]
        return pd.concat(parts) if parts else df.iloc[0:0]

    def restart(self) -> None:
        self.t0 = time.monotonic()

    def snapshot(self) -> Snapshot:
        elapsed = min((time.monotonic() - self.t0) * self.speed, self.total_s)
        n = int(elapsed // WINDOW_S)
        shown = self.plan.iloc[:n]
        last = shown.iloc[-1] if len(shown) else None
        done = elapsed >= self.total_s
        hist = pd.DataFrame(
            {
                "t_s": shown["t_s"],
                "light": shown["light_mean"],
                "temperature": shown["temperature"],
                "humidity": shown["humidity"],
                "motion": shown["motion_count"],
            }
        )
        devices = [
            Device("File rekaman", ":material/table_view:", "ok", "CSV",
                   f"{self.source_name}, {len(self.plan)} baris", key="file"),
            Device("Model", ":material/model_training:",
                   "ok" if self.model else "warn",
                   "Siap" if self.model else "Belum ada",
                   (self.model.note or "classifier.joblib") if self.model
                   else "Latih dulu lewat tools/train_example.py", key="model"),
            Device("Pemutaran", ":material/fast_forward:",
                   "ok" if done else "info", "Selesai" if done else f"{self.speed:g}×",
                   f"Baris {n} dari {len(self.plan)}", key="replay"),
        ]
        return Snapshot(
            mode="sim",
            status="ok",
            status_text=f"Simulasi {self.speed:g}× dari file rekaman",
            session_id=self.session_label,
            timer_state="completed" if done else "running",
            elapsed_s=elapsed,
            duration_s=float(self.total_s),
            sensor_now=None if last is None else {
                "light": last["light_mean"],
                "temperature": last["temperature"],
                "humidity": last["humidity"],
                "motion": last["motion_count"],
            },
            sensor_hist=hist,
            windows=shown.reindex(columns=WINDOW_COLUMNS),
            phone_visible_now=None if last is None else bool(last["phone_frames_ratio"] >= 0.5),
            dock_now=None if last is None else int(last["dock_ratio"] >= 0.5),
            devices=devices,
            events=[e for e in self.events if e[0] <= elapsed],
            notes=list(self.notes),
            updated_at=time.time(),
        )


# ---------------------------------------------------------------------------
# Langsung: MQTT
# ---------------------------------------------------------------------------
class _TopicStats:
    def __init__(self) -> None:
        self.last: float | None = None
        self.times: deque = deque(maxlen=200)

    def hit(self, now: float) -> None:
        self.last = now
        self.times.append(now)

    def rate(self, now: float, span: float = 10.0) -> float:
        return sum(1 for t in self.times if now - t <= span) / span


class MqttSource:
    """Berlangganan topik sensor, vision, dan prediction di broker lokal."""

    STALE_S = 5.0

    def __init__(self, host: str, port: int) -> None:
        import paho.mqtt.client as mqtt

        self.host, self.port = host, port
        self.lock = threading.Lock()
        self.connected = False
        self.error: str | None = None
        self.last_msg = 0.0
        self.stats = {t: _TopicStats() for t in (TOPIC_SENSOR, TOPIC_VISION, TOPIC_PREDICTION)}
        self._reset_session(None)

        self.client = mqtt.Client(
            mqtt.CallbackAPIVersion.VERSION2, client_id=f"focusbuddy-dash-{uuid.uuid4().hex[:6]}"
        )
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message
        self.client.reconnect_delay_set(1, 5)
        try:
            self.client.connect_async(host, port, keepalive=30)
            self.client.loop_start()
        except Exception as exc:  # noqa: BLE001
            self.error = (f"Broker {host}:{port} belum bisa dihubungi. Pastikan Mosquitto sudah jalan, "
                          f"lalu tunggu sebentar. Detail: {exc}")

    # -- state ---------------------------------------------------------------
    def _reset_session(self, session_id: str | None) -> None:
        self.session_id = session_id
        self.t0 = time.time()
        self.timer_state = "idle"
        self.elapsed_s: float | None = None
        self.duration_s: float | None = None
        self.sensor_now: dict | None = None
        self.sensor_hist: deque = deque(maxlen=4 * 3600)
        self.windows: list[dict] = []
        self.events: list[Event] = []
        self.vision_recent: deque = deque(maxlen=64)  # (waktu terima, label)
        self.dock_now: int | None = None

    # -- paho callbacks (jalan di thread paho) --------------------------------
    def _on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            self.error = f"Broker menolak sambungan ({reason_code}). Cek pengaturan listener di mosquitto.conf."
            return
        self.connected, self.error = True, None
        client.subscribe([(TOPIC_SENSOR, 0), (TOPIC_VISION, 0), (TOPIC_PREDICTION, 0)])

    def _on_disconnect(self, client, userdata, flags, reason_code, properties) -> None:
        self.connected = False

    def _on_message(self, client, userdata, msg) -> None:
        try:
            data = json.loads(msg.payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return
        now = time.time()
        with self.lock:
            self.last_msg = now
            if msg.topic in self.stats:
                self.stats[msg.topic].hit(now)
            if msg.topic == TOPIC_SENSOR:
                self._handle_sensor(data, now)
            elif msg.topic == TOPIC_VISION:
                self.vision_recent.append((now, str(data.get("label", ""))))
            elif msg.topic == TOPIC_PREDICTION:
                self._handle_prediction(data, now)

    def _handle_sensor(self, data: dict, now: float) -> None:
        sid = data.get("session_id")
        state = data.get("timer_state", "running")
        new_session = sid is not None and sid != self.session_id
        restarted = state == "running" and self.timer_state in ("idle", "completed")
        if new_session or restarted:
            self._reset_session(sid)
            self.events.append((0.0, "Sesi dimulai", "info"))
        # Jam bersama = timer di ESP32 (elapsed_s), supaya sejajar dengan window inference
        # walaupun dashboard baru dibuka di tengah sesi.
        t = float(data["elapsed_s"]) if data.get("elapsed_s") is not None else now - self.t0

        if state != self.timer_state and not (new_session or restarted):
            text = {"paused": "Sesi dijeda", "running": "Sesi dilanjutkan", "completed": "Sesi selesai"}
            if state in text:
                self.events.append((t, text[state], "ok" if state == "completed" else "info"))
        self.timer_state = state
        self.elapsed_s = t
        self.duration_s = data.get("duration_s")

        dock = data.get("dock")
        if dock is not None:
            dock = int(dock)
            if self.dock_now == 1 and dock == 0:
                self.events.append((t, "HP diangkat dari tempatnya", "info"))
            elif self.dock_now == 0 and dock == 1:
                self.events.append((t, "HP kembali ke tempatnya", "ok"))
            self.dock_now = dock

        reading = {k: data.get(k) for k in ("light", "temperature", "humidity", "motion")}
        self.sensor_now = reading
        self.sensor_hist.append({"t_s": t, **reading})

    def _handle_prediction(self, data: dict, now: float) -> None:
        label = data.get("label")
        if label not in CLASSES:
            return
        proba = data.get("proba") or {}
        feats = data.get("features") or {}
        t = float(data.get("window_start_s", now - self.t0 - WINDOW_S))
        if self.windows and self.windows[-1]["label"] != label:
            self.events.append(_label_event(t, label, self.windows[-1]["label"]))
        self.windows.append(
            {
                "t_s": t,
                "label": label,
                "confidence": max(proba.values()) if proba else float("nan"),
                **{f"p_{c}": proba.get(c, float("nan")) for c in CLASSES},
                "phone_frames_ratio": feats.get("phone_frames_ratio"),
                "dock_pickups": feats.get("dock_pickups"),
                "true_label": None,
            }
        )

    # -- untuk dashboard ------------------------------------------------------
    def _device(self, name: str, icon: str, topic: str, now: float, fresh: float, key: str) -> Device:
        st = self.stats[topic]
        if st.last is None:
            return Device(name, icon, "down", "Terputus", "Belum kirim data", key=key)
        age = now - st.last
        rate = st.rate(now)
        if age <= fresh:
            detail = f"Terakhir kirim {_ago(age)}, {rate:.1f} pesan/dtk".replace(".", ",")
            return Device(name, icon, "ok", "Terhubung", detail, key=key)
        if age <= fresh * 4:
            return Device(name, icon, "warn", "Terlambat", f"Terakhir kirim {_ago(age)}", key=key)
        return Device(name, icon, "down", "Terputus", f"Terakhir kirim {_ago(age)}", key=key)

    def snapshot(self) -> Snapshot:
        now = time.time()
        with self.lock:
            hist = pd.DataFrame(list(self.sensor_hist), columns=SENSOR_COLUMNS)
            windows = pd.DataFrame(self.windows, columns=WINDOW_COLUMNS)
            recent = [lab for t, lab in self.vision_recent if now - t < 3]
            phone_now = recent.count("phone_visible") / len(recent) >= 0.5 if recent else None
            devices = [
                Device(
                    "Broker MQTT", ":material/hub:",
                    "ok" if self.connected else "down",
                    "Terhubung" if self.connected else "Terputus",
                    f"{self.host}:{self.port}",
                    key="broker",
                ),
                self._device("ESP32 DevKit", ":material/developer_board:", TOPIC_SENSOR, now, 3, "sensor"),
                self._device("ESP32-CAM", ":material/photo_camera:", TOPIC_VISION, now, 3, "camera"),
                self._device("Layanan model", ":material/model_training:", TOPIC_PREDICTION, now,
                             WINDOW_S + 3, "model"),
            ]
            snap = Snapshot(
                mode="live",
                status="ok",
                status_text=f"Terhubung ke {self.host}:{self.port}",
                session_id=self.session_id,
                timer_state=self.timer_state,
                elapsed_s=self.elapsed_s,
                duration_s=self.duration_s,
                sensor_now=dict(self.sensor_now) if self.sensor_now else None,
                sensor_hist=hist,
                windows=windows,
                phone_visible_now=phone_now,  # mayoritas frame 3 detik terakhir
                dock_now=self.dock_now,
                devices=devices,
                events=sorted(self.events, key=lambda e: e[0]),
                updated_at=self.last_msg or None,
            )
            last_msg = self.last_msg
        if self.error:
            snap.status, snap.status_text = "error", self.error
        elif not self.connected:
            snap.status = "waiting"
            snap.status_text = f"Menghubungkan ke broker {self.host}:{self.port}…"
        elif now - last_msg > self.STALE_S:
            snap.status = "waiting"
            snap.status_text = ("Broker sudah terhubung, tapi alat belum mengirim data 5 detik terakhir. "
                                "Cek apakah ESP32 menyala dan tersambung ke Wi-Fi yang ada internetnya.")
        if snap.status == "ok" and len(hist) > 2 * WINDOW_S and windows.empty:
            snap.notes.append(
                "Data sensor sudah masuk, tapi tebakan belum ada. "
                "Jalankan services/inference_service.py."
            )
        return snap

    def close(self) -> None:
        self.client.loop_stop()
        self.client.disconnect()

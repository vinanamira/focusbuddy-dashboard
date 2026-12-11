"""Konstanta bersama: kelas, warna, fitur, dan topik MQTT.

Semua modul (dashboard, inference service, perekam dataset) membaca dari sini,
supaya nama kolom dan topik tidak beda-beda antar anggota tim.
"""

from __future__ import annotations

# --- Window -----------------------------------------------------------------
WINDOW_S = 10  # panjang satu window (detik). Ubah di sini saja kalau tim pakai 5 s.

# --- Kelas prediksi -----------------------------------------------------------
# Web dan backend: kelas = tingkat FOKUS dari model tim (focus_label, HIGH = fokus tinggi = baik).
# Dashboard Streamlit lama (app.py) masih membacanya sebagai tingkat distraksi.
CLASSES = ["LOW", "MODERATE", "HIGH"]
LEVEL = {"LOW": 1, "MODERATE": 2, "HIGH": 3}

# Teks untuk pengguna. Menggambarkan kejadian yang tercatat, bukan kondisi mental.
CLASS_NAME = {"LOW": "Rendah", "MODERATE": "Sedang", "HIGH": "Tinggi"}
CLASS_HINT = {
    "LOW": "HP jarang muncul di meja.",
    "MODERATE": "HP sesekali diambil atau terlihat.",
    "HIGH": "HP sering dipegang atau dipakai.",
}
CLASS_ICON = {
    "LOW": ":material/menu_book:",
    "MODERATE": ":material/notifications:",
    "HIGH": ":material/smartphone:",
}
# Nama warna markdown Streamlit; nilainya diatur di .streamlit/config.toml
CLASS_MD_COLOR = {"LOW": "green", "MODERATE": "yellow", "HIGH": "red"}

# Warna kelas per mode tema (dicek validator palet: lolos CVD & normal-vision, terang & gelap).
# Hijau toska = rendah, kuning = sedang, merah = tinggi. Sama dengan warna LED di alat.
CLASS_COLOR = {
    "light": {"LOW": "#0A8F7A", "MODERATE": "#C98F00", "HIGH": "#D2393B"},
    "dark": {"LOW": "#14A38A", "MODERATE": "#C99410", "HIGH": "#D9434F"},
}
SENSOR_COLOR = {"light": "#2F5BD3", "dark": "#6F9BFF"}
OLED_BEZEL = {"light": "#1B2240", "dark": "#2A3552"}

# Ekspresi wajah OLED per kelas
CLASS_FACE = {"LOW": "happy", "MODERATE": "glance", "HIGH": "worried"}

# --- Fitur per window (urutan = urutan kolom model) ---------------------------
FEATURES = [
    "phone_frames_ratio",  # proporsi frame kamera berlabel phone_visible
    "phone_score_mean",    # rata-rata confidence phone_visible
    "phone_score_max",     # confidence phone_visible tertinggi
    "book_frames_ratio",   # proporsi frame berlabel book_only
    "dock_ratio",          # proporsi waktu HP ada di dok (sensor IR)
    "dock_pickups",        # berapa kali HP diangkat dari dok (IR 1 -> 0)
    "motion_count",        # jumlah gerakan PIR (rising edge)
    "light_mean",          # rata-rata LDR (raw ADC)
    "light_std",           # variasi LDR
    "temperature",         # DHT, °C
    "humidity",            # DHT, %RH
]
META_COLUMNS = ["session_id", "window_start_s"]

# Model fokus tim ML (notebook "Sensor-Based Focus Classification"): satu bacaan sensor per baris,
# urutan = kolom model.
FOCUS_FEATURES = [
    "temperature",                # DHT, °C
    "humidity",                   # DHT, %RH
    "light_raw",                  # LDR, ADC mentah 0-4095 (makin tinggi makin terang)
    "motion",                     # PIR 0/1
    "temp_humidity_interaction",  # temperature x humidity
    "light_ratio",                # light_raw / 4095
    "motion_active",              # 1 kalau motion > 0
]
FOCUS_MODEL_FILE = "focusbuddy_focus_classifier.joblib"  # hasil joblib.dump di notebook, taruh di models/
LABEL_COLUMN = "label"

# --- MQTT ---------------------------------------------------------------------
DEFAULT_BROKER = "localhost"
DEFAULT_PORT = 1883
TOPIC_PREFIX = "focusbuddy"
TOPIC_SENSOR = f"{TOPIC_PREFIX}/sensor"          # ESP32 DevKit -> semua (±1 Hz)
TOPIC_VISION = f"{TOPIC_PREFIX}/vision"          # ESP32-CAM -> semua (1-3 Hz)
TOPIC_PREDICTION = f"{TOPIC_PREFIX}/prediction"  # inference service -> dashboard (per window)
TOPIC_COMMAND = f"{TOPIC_PREFIX}/command"        # inference service -> ESP32 DevKit (per window)

# Firmware ESP32 DevKit tim saat ini publish ke broker publik EMQX dengan format sendiri
# (light_raw, session_active, timestamp_ms). services/mqtt_relay.py menerjemahkannya ke TOPIC_SENSOR
# di broker lokal. Ganti "icha" kalau identifier topik tim berubah.
DEVICE_BROKER = "broker.emqx.io"
DEVICE_PORT = 1883
TOPIC_DEVICE_SENSORS = f"{TOPIC_PREFIX}/stage3/icha/sensors"
TOPIC_DEVICE_SESSION = f"{TOPIC_PREFIX}/stage3/icha/issession"  # status sesi dari alat (lihat mqtt_relay.py)

BUZZ_COOLDOWN_S = 60  # buzzer maksimal sekali per menit saat prediksi HIGH

# FocusBuddy AI

Asisten meja belajar untuk pelajar, dengan maskot **Buddy**, untuk Final Project Stage 3 SIC Batch 8.

- **Dashboard Streamlit** (`app.py`): dashboard lama yang saat ini ter-deploy. Sudah membaca data simulasi CSV dan MQTT asli.
- **Dashboard web** (`web/`): HTML + CSS + JS biasa, tanpa build. Tampilan sesuai desain Figma tim, desktop dan HP, mode terang/gelap. Datanya dari `backend/`.
- **Backend** (`backend/`): FastAPI + SQLite. Akun, sesi, riwayat, dan data alat langsung dari MQTT. Jalan di Docker bersama broker Mosquitto.
- **Jalur IoT** (Python): ESP32 kirim data lewat MQTT (diteruskan relay dari EMQX), backend menebak tingkat fokus dengan model tim ML. OLED, LED, dan buzzer diatur jadwal di ESP32 sendiri.

> **Web wajib ditemani backend.** Tanpa backend yang jalan, halaman aplikasi menampilkan pesan cara menyalakannya. Data contoh dan simulasi lama sudah dihapus.

```
app.py                        dashboard Streamlit yang ter-deploy (streamlit run app.py)
.streamlit/config.toml        tema Streamlit: warna, font lokal (static/fonts/)
focusbuddy/theme.py, ui.py    CSS dan potongan HTML untuk dashboard Streamlit
focusbuddy/mascot.py          maskot Buddy untuk dashboard Streamlit
docker-compose.yml            backend + broker Mosquitto + relay ESP32 dari EMQX (+ alat pura-pura dengan --profile simulasi)
docker/mosquitto.conf         listener broker untuk ESP32
web/                          dashboard web baru (dibuka lewat backend: http://localhost:8000/)
  index.html                  landing
  masuk.html, daftar.html     masuk & daftar (POST /api/auth/...)
  beranda.html                ringkasan belajar, wawasan lingkungan, tren 7 hari
  mulai-sesi.html             pilih Pomodoro (25/5, 50/10, 15/3) atau Fokus Bebas
  sesi.html                   sesi berjalan: kamera, distraksi, sensor, rekomendasi ruang, kejadian
  riwayat.html                daftar sesi per hari
  riwayat-detail.html?id=..   ringkasan satu sesi
  akun.html                   profil, perangkat, preferensi
  assets/css/app.css          token warna (terang & gelap) dan semua komponen
  assets/js/app.js            tema, sidebar + bottom nav, ikon, helper grafik
  assets/js/buddy.js          maskot Buddy (wajah piksel sama dengan OLED di alat)
  assets/js/api.js            sambungan ke backend: alamat API, token, fetch, WebSocket
  assets/js/pages/*.js        logika per halaman
focusbuddy/config.py          kelas, daftar fitur, topik MQTT (satu sumber untuk semua)
focusbuddy/sources.py         MqttSource & SimulationSource (bisa dipakai ulang untuk backend)
focusbuddy/features.py        hitung fitur per window (dipakai rekam dataset DAN inference)
focusbuddy/model.py           muat model scikit-learn
focusbuddy/pixel.py           wajah buddy + angka pixel untuk OLED
services/inference_service.py MQTT -> fitur -> model -> prediksi + perintah aktuator
services/mqtt_relay.py        teruskan data ESP32 tim dari broker publik EMQX ke broker lokal
tools/record_dataset.py       rekam dataset berlabel dari MQTT
tools/train_example.py        contoh training + format file model
tools/mqtt_fake_publisher.py  pura-pura jadi ESP32, untuk tes mode Alat
tools/export_oled_bitmaps.py  ekspor wajah ke firmware/faces_oled.h
tools/make_demo_csv.py        buat CSV contoh sintetis (hanya untuk coba)
backend/                      API FastAPI + SQLite untuk web/ dan data alat (lihat backend/README.md)
```

## Menjalankan dashboard web (Docker)

Butuh Docker Desktop. Dari folder repo:

```bat
docker compose up -d --build
```

Lalu buka http://localhost:8000/ dan daftar akun. Yang jalan:

| Container | Port | Isi |
|---|---|---|
| `backend` | 8000 | API (`/api`, dokumentasi di `/docs`) sekaligus menyajikan `web/` |
| `mosquitto` | 1883 | broker MQTT untuk ESP32 dan inference service |

- `docker compose up -d` sudah termasuk relay yang meneruskan data ESP32 tim dari broker publik EMQX (lihat [Alat tim lewat broker EMQX](#alat-tim-lewat-broker-emqx)).
- Belum punya alat? `docker compose --profile simulasi up -d` menambah container yang pura-pura jadi ESP32 (`tools/mqtt_fake_publisher.py`). Simulasi berhenti sendiri setelah 25 menit. Jangan nyalakan bersamaan dengan relay.
- Edit di `web/` langsung terlihat setelah muat ulang browser. Edit di `backend/` perlu `docker compose up -d --build`.
- Akun dan riwayat tersimpan di volume `backend-data`, jadi tetap ada setelah `docker compose down`.
- Log: `docker compose logs -f backend`. Matikan: `docker compose down`.
- Lewat Laragon (`http://localhost/focusbuddy-dashboard/web/`) juga bisa, asal container backend jalan: web otomatis memanggil API di port 8000.
- Tidak perlu internet: font dan semua skrip disimpan lokal.

## Menjalankan dashboard Streamlit & jalur IoT (Windows)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
streamlit run app.py
```

> **Jangan hapus `app.py` dulu.** Server deploy masih menjalankan `streamlit run app.py`. Pindah ke `web/` harus menunggu server diubah (mis. nginx yang menyajikan folder `web/`).

Butuh Python 3.10+.

## Data rekaman

`data/demo_synthetic_dev_only.csv` dipakai `tools/train_example.py` untuk model contoh.

> **Data contoh ini buatan (sintetis).** Hanya untuk mencoba alur. Jangan dipakai untuk training, laporan, atau video. Guideline SIC mewajibkan dataset asli dari sensor.

Format CSV dataset (satu baris = satu window 10 detik):

| Kolom | Isi |
|---|---|
| `session_id` | ID sesi rekam, mis. `S07` |
| `window_start_s` | detik ke-berapa window dimulai dalam sesi |
| `phone_frames_ratio` | proporsi frame kamera berlabel `phone_visible` (0–1) |
| `phone_score_mean`, `phone_score_max` | confidence `phone_visible` (rata-rata, tertinggi) |
| `book_frames_ratio` | proporsi frame berlabel `book_only` |
| `dock_ratio` | proporsi waktu HP ada di dok (sensor IR) |
| `dock_pickups` | berapa kali HP diangkat dari dok |
| `motion_count` | jumlah gerakan PIR |
| `light_mean`, `light_std` | LDR (ADC mentah) |
| `temperature`, `humidity` | DHT |
| `label` | `LOW`, `MODERATE`, atau `HIGH` |

## Mode Alat (MQTT)

### 1. Broker
**Pakai Docker:** `docker compose up -d` sudah menyalakan Mosquitto di port 1883 dengan pengaturan di bawah. Lewati langkah ini.

Tanpa Docker: pasang Mosquitto (mosquitto.org/download). **Mosquitto 2.x defaultnya hanya menerima koneksi dari laptop itu sendiri**, jadi ESP32 tidak bisa masuk. Buat file `mosquitto.conf`:

```
listener 1883 0.0.0.0
allow_anonymous true
```

lalu jalankan `mosquitto -c mosquitto.conf -v`. Izinkan port 1883 di Windows Firewall. ESP32 dan laptop harus di WiFi yang sama (hotspot HP juga bisa, dan tidak perlu internet).

Alternatif tanpa installer: `pip install amqtt` lalu jalankan `amqtt`.

### 2. Model fokus (di backend)
Model tim ML (notebook "FocusBuddy AI — Sensor-Based Focus Classification") dijalankan langsung oleh backend,
jadi tidak ada service tambahan yang perlu dinyalakan di server.

1. Taruh file hasil notebook, `focusbuddy_focus_classifier.joblib`, di folder `models/`.
2. Nyalakan ulang backend: `docker compose restart backend` (folder `models/` dipasang ke container, tanpa build ulang).
3. Cek https://focusbuddy.my.id/api/health atau http://localhost:8000/api/health: `modelReady` harus `true`.

- Input per bacaan sensor: `temperature`, `humidity`, `light_raw`, `motion`, ditambah `temp_humidity_interaction`,
  `light_ratio`, `motion_active` (sama dengan notebook, lihat `FOCUS_FEATURES` di `focusbuddy/config.py`).
- Tiap 10 detik backend mengirim rata-rata peluangnya sebagai satu tebakan `LOW` / `MODERATE` / `HIGH`.
- **Kelas = tingkat fokus: `HIGH` = fokus tinggi (hijau), `LOW` = fokus rendah (merah).** Skor fokus sesi =
  peluang `HIGH` + separuh peluang `MODERATE`.
- File joblib hanya pasti terbaca di versi scikit-learn yang sama dengan saat dilatih di Colab (`sklearn.__version__`).
  Kalau gagal dimuat, alasannya tertulis di `modelError` pada `/api/live`.
- Model ini dilatih dari data sintetis satu sesi (catatan di notebooknya), jadi tebakannya belum mewakili orang dan sesi nyata.
- `services/inference_service.py` (model lama berbasis kamera) jangan dinyalakan bersamaan, supaya tebakannya tidak dobel.

### 3. Dashboard
Dengan Docker, backend sudah berlangganan broker. Buka http://localhost:8000/sesi.html: kamera, sensor, dan tingkat distraksi tampil langsung. Data tersimpan ke Riwayat selama ada sesi yang dimulai dari halaman Mulai Sesi.

### Alat tim lewat broker EMQX
Firmware ESP32 DevKit tim saat ini tidak menyambung ke Mosquitto di laptop, tapi ke broker publik `broker.emqx.io`
(topik `focusbuddy/stage3/icha/sensors`, format di [Kontrak pesan MQTT](#kontrak-pesan-mqtt)). `services/mqtt_relay.py`
berlangganan topik itu, mengubah pesannya ke format `focusbuddy/sensor`, lalu mengirimnya ke broker lokal.
Backend, inference service, dan dashboard Streamlit tidak perlu diubah.

```bat
docker compose stop simulator                :: kalau simulasi sedang jalan
docker compose up -d --build
docker compose logs -f relay                 :: tiap menit: jumlah pesan yang diteruskan
```

Tanpa Docker: `python services\mqtt_relay.py` (broker lokal di `localhost:1883`).

- Relay butuh internet. Kalau log menulis `0 pesan diteruskan`, cek ESP32 menyala, tersambung Wi-Fi, dan topiknya sama.
  Identifier topik (`icha`) diatur di `TOPIC_DEVICE_SENSORS` di `focusbuddy/config.py`.
- Firmware ini belum mengirim status dok HP dan data ESP32-CAM, jadi "HP diangkat" dan kamera di dashboard belum terisi.
- **Sesi diatur alat, bukan web.** Kamera memulai sesi saat melihat pengguna duduk belajar, menjeda saat pengguna meninggalkan meja, dan alat mengakhirinya. Statusnya dikirim ke topik `focusbuddy/stage3/icha/issession` (format di [Kontrak pesan MQTT](#kontrak-pesan-mqtt)). Web hanya menampilkan statusnya, tanpa tombol Mulai/Jeda/Akhiri.
- **Alatnya hanya satu, jadi sesinya dipakai bersama.** Sesi dari alat disimpan atas nama akun khusus milik alat (tidak bisa dipakai masuk) dan terlihat di semua akun, termasuk akun baru milik tim penilai. Sesi alat tidak bisa dijeda, diakhiri, atau dihapus dari web. Data hanya disimpan selama sesi berjalan.
- LDR di alat: makin tinggi makin terang (lampu mati ±600–1000, lampu nyala ±3000). Di bawah `FB_TARGET__LIGHT_MIN` (bawaan 2000) web menyarankan menyalakan lampu belajar.
- Broker publik tidak berpassword: siapa pun bisa membaca dan mengirim ke topik itu. Cukup untuk prototipe; untuk
  demo final, arahkan firmware ke Mosquitto di laptop (`<IP laptop>:1883`) dengan format `focusbuddy/sensor`, lalu relay tidak dipakai lagi.

### Tes sebelum alat siap
```bat
python tools\train_example.py               :: model contoh dari data sintetis
python tools\mqtt_fake_publisher.py         :: terminal terpisah
python services\inference_service.py        :: terminal terpisah
```
Fake publisher mengirim format pesan yang sama persis dengan firmware nanti, jadi seluruh jalur bisa dites sekarang.

## Kontrak pesan MQTT

Semua payload JSON. ESP32 **tidak perlu jam/NTP**: waktu dicatat laptop saat pesan diterima.

**`focusbuddy/sensor`**: ESP32 DevKit → laptop, ±1 kali per detik
```json
{"session_id": "S07", "timer_state": "running", "elapsed_s": 312, "duration_s": 1500,
 "light": 2310, "temperature": 28.4, "humidity": 71.0, "motion": 0, "dock": 1}
```
`timer_state`: `idle` | `running` | `paused` | `completed`. `dock`: 1 = HP di dok (IR mendeteksi), 0 = diangkat. `motion`: status PIR saat itu (0/1).

**Format firmware saat ini** (broker `broker.emqx.io`, topik `focusbuddy/stage3/icha/sensors`), diubah oleh `services/mqtt_relay.py`:
```json
{"device": "ESP32", "timestamp_ms": 10000, "session_active": true,
 "light_raw": 820, "temperature": 27.5, "humidity": 65, "motion": 0}
```
**Status sesi** (topik `focusbuddy/stage3/icha/issession`, dikirim setiap kali berubah, QoS 1, **retained** supaya relay yang baru menyala langsung tahu status terakhir):
```json
{"state": "start"}
```
`state`: `start` (kamera melihat pengguna duduk belajar), `pause` (pengguna tidak terlihat), `stop` (sesi selesai). Nilai `true`/`false` (atau `{"issession": true}`) juga diterima sebagai aktif/selesai, tapi tanpa jeda. Relay mengubahnya jadi `timer_state` `running`/`paused`/`idle`; backend memulai, menjeda, melanjutkan, atau mengakhiri sesi alat yang terlihat di semua akun. Selama belum ada pesan di topik ini, relay memakai `session_active` dari pesan sensor (tidak ada kolomnya = tidak aktif).

`light_raw` → `light`. Relay membuat `session_id` sendiri tiap sesi aktif
dimulai atau ESP32 restart, dan menghitung `elapsed_s` dari `timestamp_ms`. Suhu/kelembapan yang `null` atau `NaN` diteruskan sebagai `null`.

**`focusbuddy/vision`**: ESP32-CAM → laptop, 1–3 kali per detik
```json
{"label": "phone_visible", "scores": {"phone_visible": 0.87, "book_only": 0.09, "empty": 0.04}}
```
`label`: `phone_visible` | `book_only` | `empty` (kelas model Edge Impulse).

**`focusbuddy/prediction`**: inference service → dashboard, tiap 10 detik
```json
{"session_id": "S07", "window_start_s": 300, "label": "MODERATE",
 "proba": {"LOW": 0.12, "MODERATE": 0.79, "HIGH": 0.09}, "features": {"phone_frames_ratio": 0.3, "...": 0}}
```

**`focusbuddy/command`**: inference service → ESP32 DevKit, tiap 10 detik
```json
{"level": "HIGH", "face": "worried", "buzz": true}
```
Rancangan awal: ESP32 menuruti pesan ini (wajah sesuai `face`, LED sesuai `level`, buzzer kalau `buzz` true). **Firmware tim saat ini tidak memakai topik ini**: OLED, LED, dan buzzer diatur jadwal di ESP32 sendiri, dan buzzer berbunyi saat waktu Pomodoro habis. Web tidak memerintah alat.

## Untuk tim hardware: wajah OLED

`firmware/faces_oled.h` berisi 5 wajah (`happy`, `glance`, `worried`, `done`, `idle`) berukuran 128×44, siap untuk `display.drawBitmap()`. Contoh pemakaian ada di `tools/export_oled_bitmaps.py`. Gambar wajahnya ada di `focusbuddy/pixel.py`. Dashboard web memakai salinan wajah yang sama di `web/assets/js/buddy.js`, jadi kalau wajah diubah, ubah di kedua file supaya OLED dan dashboard tetap sama.

| Prediksi | Wajah OLED | LED | Warna dashboard (terang / gelap) |
|---|---|---|---|
| LOW | `happy` | hijau | `#12976F` / `#1BB287` |
| MODERATE | `glance` (melirik) | kuning | `#DB9A12` / `#E2A72A` |
| HIGH | `worried` | merah | `#E0413F` / `#EA5755` |
| sesi selesai | `done` | – | – |
| belum ada sesi | `idle` | – | – |

## Untuk tim ML: rekam dataset

Label = skenario yang sedang **diperankan**, bukan hasil hitung dari kolom fitur (supaya model tidak cuma menghafal ambang).

```bat
python tools\record_dataset.py --label LOW --session S01 --minutes 3
python tools\record_dataset.py --label MODERATE --session S02 --minutes 3
python tools\record_dataset.py --label HIGH --session S03 --minutes 3
```
Target: 6 sesi per kelas × 3 menit ≈ 320 window. Acak urutan kelas dan jam rekam supaya cahaya/suhu tidak ikut "membocorkan" label. Setelah itu:

```bat
python tools\train_example.py data\dataset.csv
```
Script ini membagi train/test **per sesi**, mencetak accuracy, precision, recall, F1, dan confusion matrix, lalu menyimpan `models/classifier.joblib` dalam format yang dibaca dashboard dan inference service.

# FocusBuddy AI

Asisten meja belajar dengan maskot **Buddy**, untuk Final Project Stage 3 SIC Batch 8. Alat di meja membaca kondisi
ruang dan melihat kapan kamu duduk belajar. Web menampilkan sesi yang sedang berjalan, tingkat fokus, dan riwayatnya.

Versi yang berjalan: https://focusbuddy.my.id

## Cara sistem bekerja

```mermaid
flowchart LR
  subgraph Meja["Alat di meja"]
    CAM["ESP32-CAM<br/>status sesi"]
    DEV["ESP32 DevKit<br/>LDR · DHT11 · PIR"]
  end
  EMQX[("broker.emqx.io<br/>MQTT publik")]
  subgraph Server["Server · docker compose"]
    RELAY["relay"]
    MOSQ[("mosquitto")]
    API["backend<br/>FastAPI · SQLite · model fokus"]
  end
  WEB["Web<br/>focusbuddy.my.id"]
  DEV -- "focusbuddy/stage3/icha/sensors" --> EMQX
  CAM -- "focusbuddy/stage3/icha/issession" --> EMQX
  EMQX --> RELAY --> MOSQ --> API
  API -- "REST + WebSocket" --> WEB
```

1. **Alat mengirim data ke broker publik.** ESP32 DevKit mengirim bacaan cahaya (LDR), suhu dan kelembapan (DHT11),
   serta gerakan (PIR) ±1 kali per detik. Status sesi (`start`, `pause`, `stop`) dikirim setiap kali berubah: kamera
   memulai sesi saat melihat pengguna duduk belajar dan menjeda saat pengguna meninggalkan meja. Selama kamera belum
   tersambung, status sesi dikirim manual lewat MQTT dengan format yang sama.
2. **Relay meneruskan ke server.** Container `relay` (`services/mqtt_relay.py`) berlangganan kedua topik itu,
   menerjemahkannya ke format internal `focusbuddy/sensor`, lalu mengirimnya ke Mosquitto di server. Arahnya satu:
   server tidak mengirim apa pun ke alat. OLED, LED, dan buzzer diatur jadwal di ESP32 sendiri.
3. **Backend mengolah setiap pesan.** Pesan dicek dulu formatnya (`backend/iot/contract.py`), lalu:
   - status langsung diperbarui dan dikirim ke web lewat WebSocket;
   - perubahan status dari alat memulai, menjeda, melanjutkan, atau mengakhiri sesi;
   - selama sesi berjalan, bacaan sensor disimpan ke SQLite;
   - model fokus menebak tingkat fokus tiap 10 detik.
4. **Sesi selesai, ringkasan dibuat.** Saat alat mengirim `stop`, backend menghitung tingkat dan skor fokus (dari
   tebakan model), rata-rata suhu, kelembapan, dan cahaya, jumlah gerakan, pola fokus, serta saran kondisi ruang.
   Ringkasannya tersimpan di Riwayat.
5. **Web menampilkan hasilnya.** Web disajikan backend di alamat yang sama dengan API. Alatnya hanya satu, jadi sesi
   dari alat terlihat di semua akun, termasuk akun baru milik tim penilai. Web tidak punya tombol mulai, jeda, atau
   akhiri: semuanya mengikuti alat.

| Halaman | Isi |
|---|---|
| Beranda | ringkasan belajar, kondisi ruang saat ini, tren fokus 7 hari, status alat |
| Mulai sesi | panduan memulai sesi di alat dan kondisi meja |
| Sesi berjalan | status sesi, tingkat fokus, sensor langsung, saran kondisi ruang, kejadian sesi |
| Riwayat | daftar sesi per hari dan ringkasan tiap sesi |
| Akun | profil, status alat, preferensi |

### Tingkat fokus

Model dari tim ML (notebook "FocusBuddy AI — Sensor-Based Focus Classification") dijalankan langsung oleh backend.

- Input per bacaan sensor: `temperature`, `humidity`, `light_raw`, `motion`, ditambah `temp_humidity_interaction`,
  `light_ratio`, dan `motion_active` (daftar lengkapnya `FOCUS_FEATURES` di `focusbuddy/config.py`).
- Tiap 10 detik backend merata-ratakan peluang dari bacaan di window itu menjadi satu tebakan.
- Kelasnya `HIGH` = fokus tinggi (hijau), `MODERATE` = sedang (kuning), `LOW` = fokus rendah (merah).
- Skor fokus sesi = peluang `HIGH` + separuh peluang `MODERATE`.
- Model dilatih dari data satu sesi (lihat catatan di notebooknya), jadi tebakannya belum mewakili semua orang dan
  kondisi.

### Kondisi ruang

Bacaan sensor dibandingkan dengan target ruang belajar. Kalau ada yang di luar target, web memberi saran.

| Sensor | Target bawaan | Diatur lewat |
|---|---|---|
| Suhu | paling tinggi 25 °C (ideal 24 °C) | `FB_TARGET__TEMP_MAX`, `FB_TARGET__TEMP_IDEAL` |
| Kelembapan | 45–65% | `FB_TARGET__HUM_MIN`, `FB_TARGET__HUM_MAX` |
| Cahaya (LDR, makin tinggi makin terang) | minimal 2000 (lampu nyala ±3000, mati ±600–1000) | `FB_TARGET__LIGHT_MIN` |

Kalau sebagian sensor tidak terbaca (misalnya DHT11 gagal baca), statusnya "Belum lengkap", bukan "Nyaman".

## Deploy

### Kebutuhan server

- Linux dengan Docker dan Docker Compose.
- Koneksi keluar ke `broker.emqx.io` port 1883. Tanpa ini relay tidak tersambung dan data alat tidak pernah masuk.
- Port 8000 untuk web dan API, dibuka langsung atau lewat reverse proxy HTTPS (mis. Nginx atau Caddy). Teruskan juga
  header `Upgrade` dan `Connection` untuk WebSocket `/api/live/ws`.
- **Port 1883 jangan dibuka ke internet.** Mosquitto (`docker/mosquitto.conf`) tidak memakai kata sandi, jadi siapa
  pun bisa mengirim data palsu. Relay dan backend sudah saling terhubung di jaringan internal Docker; tutup port 1883
  di firewall server.

### Pertama kali

```bash
git clone https://github.com/vinanamira/focusbuddy-dashboard.git
cd focusbuddy-dashboard
cp backend/.env.example backend/.env
```

Isi minimal `backend/.env`:

```ini
FB_ENV=production
FB_SECRET_KEY=isi-dengan-kunci-acak-minimal-32-karakter
```

Buat kuncinya dengan `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`. Pengaturan MQTT dan lokasi
database sudah diatur di `docker-compose.yml`, jadi tidak perlu diisi di `.env`.

Taruh file model dari tim ML di `models/focusbuddy_focus_classifier.joblib`, lalu nyalakan semuanya:

```bash
docker compose up -d --build
```

### Memperbarui

```bash
git pull
docker compose up -d --build
```

- `--build` wajib setiap kali kode `backend/`, `focusbuddy/`, atau `backend/requirements.txt` berubah.
- Perubahan `web/` langsung terlihat setelah halaman dimuat ulang, karena folder `web/` dipasang ke container.
- Mengganti file model cukup `docker compose restart backend`, karena folder `models/` juga dipasang ke container.

### Container

| Container | Port | Tugas |
|---|---|---|
| `backend` | 8000 | API `/api` (dokumentasi di `/docs`), web, model fokus, database SQLite |
| `mosquitto` | 1883 | broker MQTT di server (tutup dari internet) |
| `relay` | – | meneruskan data dan status sesi alat dari `broker.emqx.io` ke `mosquitto` |

### Pengaturan

Diisi di `backend/.env` (contoh lengkap: `backend/.env.example`).

| Variabel | Bawaan | Keterangan |
|---|---|---|
| `FB_ENV` | `development` | isi `production` di server |
| `FB_SECRET_KEY` | – | wajib di production, minimal 32 karakter; kalau diganti, semua orang harus masuk ulang |
| `FB_TIMEZONE` | `Asia/Jakarta` | zona waktu jam di Riwayat |
| `FB_CORS_ORIGINS` | alamat localhost | hanya perlu kalau web dibuka dari alamat lain selain backend |
| `FB_MODEL_ENABLED` | `true` | matikan tebakan fokus tanpa menghapus file model |
| `FB_MODEL_PATH` | `models/focusbuddy_focus_classifier.joblib` | lokasi file model |
| `FB_TARGET__…` | lihat [Kondisi ruang](#kondisi-ruang) | target kondisi ruang |

Broker dan topik alat (`DEVICE_BROKER`, `TOPIC_DEVICE_SENSORS`, `TOPIC_DEVICE_SESSION`) ada di `focusbuddy/config.py`.
Kalau identifier topik tim berubah (sekarang `icha`), ubah di sana lalu jalankan `docker compose up -d --build`.

### Cek setelah deploy

1. Buka https://focusbuddy.my.id/api/health. Harus terisi `"status": "ok"`, `"database": "ok"`,
   `"mqttEnabled": true`, `"brokerConnected": true`, dan `"modelReady": true`.
2. `docker compose ps`: `backend`, `mosquitto`, dan `relay` berstatus Up.
3. `docker compose logs -f relay`: muncul "Tersambung ke broker.emqx.io:1883", lalu tiap menit "N pesan diteruskan"
   (sekitar 60 per menit saat alat menyala).
4. Saat alat menyala, buka halaman Sesi berjalan: kartu Cahaya, Suhu, Kelembapan, dan Gerakan terisi.

### Masalah umum

| Gejala | Penyebab dan cara memperbaiki |
|---|---|
| Kartu sensor kosong, tertulis "Alat belum mengirim data" | Relay tidak jalan atau belum tersambung. Jalankan `docker compose up -d`, cek `docker compose logs relay`, dan pastikan server boleh keluar ke port 1883. |
| Relay menulis "0 pesan diteruskan" | ESP32 mati, belum tersambung Wi-Fi, atau mengirim ke topik lain. Cek langsung dengan `docker compose exec mosquitto mosquitto_sub -h broker.emqx.io -t 'focusbuddy/stage3/icha/#' -v`. |
| Data sensor masuk, tapi sesi tidak mulai | Status sesi belum dikirim ke `focusbuddy/stage3/icha/issession`. Kirim `{"state": "start"}` dengan retain. |
| Sesi tertutup sendiri setelah relay restart | Status sesi dikirim tanpa retain, jadi relay yang baru menyala tidak tahu sesi sedang berjalan. Kirim status dengan retain. |
| `"modelReady": false` | File model belum ada di `models/`, atau versi scikit-learn berbeda dengan saat model dilatih. Alasannya tertulis di `modelError` pada `/api/live`. |
| Web sudah baru, tapi perilaku backend masih lama | Container backend belum dibuat ulang. Jalankan `docker compose up -d --build`. |
| Galat "FB_SECRET_KEY wajib diisi" saat backend menyala | `FB_ENV=production` tanpa `FB_SECRET_KEY` minimal 32 karakter di `backend/.env`. |

### Data dan cadangan

- Akun, sesi, dan kunci rahasia tersimpan di volume Docker `backend-data` (`/app/backend/data` di container). Data
  tetap ada setelah `docker compose down`, tapi **hilang** kalau memakai `docker compose down -v`.
- Cadangkan database: `docker compose cp backend:/app/backend/data/focusbuddy.db ./focusbuddy-backup.db`.

## Kontrak pesan MQTT

Semua payload berupa JSON. Alat tidak perlu jam atau NTP, karena waktu dicatat server saat pesan diterima. Validasinya
ada di `backend/iot/contract.py`; kalau kontrak diubah, ubah juga di sana dan kabari tim hardware.

### Dari alat (broker `broker.emqx.io`)

**`focusbuddy/stage3/icha/sensors`**: ESP32 DevKit, ±1 kali per detik

```json
{"device": "ESP32", "timestamp_ms": 10000, "session_active": true,
 "light_raw": 820, "temperature": 27.5, "humidity": 65, "motion": 0}
```

Suhu dan kelembapan yang `null` atau `NaN` (DHT11 gagal baca) disimpan kosong, tidak diisi angka buatan.

**`focusbuddy/stage3/icha/issession`**: status sesi, dikirim setiap kali berubah, QoS 1, **retained**

```json
{"state": "start"}
```

`state`: `start` (kamera melihat pengguna duduk belajar), `pause` (pengguna tidak terlihat), `stop` (sesi selesai).
Nilai `true`/`false` juga diterima sebagai mulai/selesai, tapi tanpa jeda. Selama belum ada pesan di topik ini, relay
memakai `session_active` dari pesan sensor (tidak ada kolomnya berarti tidak aktif).

### Di server (broker `mosquitto`)

**`focusbuddy/sensor`**: hasil terjemahan relay

```json
{"session_id": "E224443", "timer_state": "running", "elapsed_s": 312,
 "light": 2310, "temperature": 28.4, "humidity": 71.0, "motion": 0}
```

`timer_state`: `running` | `paused` | `idle` | `completed`. Relay membuat `session_id` sendiri setiap sesi mulai atau
ESP32 restart, dan menghitung `elapsed_s` dari `timestamp_ms`. Kolom opsional `dock` (1 = HP di dok, 0 = diangkat)
belum dikirim firmware.

**`focusbuddy/vision`**: ESP32-CAM, 1–3 kali per detik (belum dikirim firmware)

```json
{"label": "phone_visible", "scores": {"phone_visible": 0.87, "book_only": 0.09, "empty": 0.04}}
```

**`focusbuddy/prediction`**: tebakan tingkat fokus tiap 10 detik

```json
{"session_id": "E224443", "window_start_s": 300, "label": "HIGH",
 "proba": {"LOW": 0.05, "MODERATE": 0.25, "HIGH": 0.70}}
```

Model fokus di backend tidak mengirim ke topik ini: tebakannya langsung diproses di dalam backend dengan bentuk yang
sama. Topik ini hanya untuk layanan model terpisah, kalau nanti ada.

Topik `focusbuddy/command` (perintah ke alat) tidak dipakai firmware saat ini.

## Struktur repo

```
backend/                API FastAPI + SQLite, sesi, model fokus (detail endpoint: backend/README.md)
web/                    web (HTML + CSS + JS tanpa build), disajikan backend
services/mqtt_relay.py  relay dari broker.emqx.io ke mosquitto
focusbuddy/config.py    topik MQTT, kelas, dan fitur model (satu sumber untuk semua bagian)
models/                 file model fokus (.joblib)
docker-compose.yml      backend + mosquitto + relay
docker/mosquitto.conf   pengaturan broker di server
app.py                  dashboard Streamlit lama, dijalankan lokal untuk kebutuhan guideline lomba
```

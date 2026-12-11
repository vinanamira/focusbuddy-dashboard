# Backend FocusBuddy

API untuk dashboard web (`web/`) dan pintu masuk data alat (ESP32 lewat MQTT atau HTTP).
FastAPI + SQLite, tanpa Redis, dan bisa jalan tanpa internet. Cara paling mudah: Docker (lihat di bawah).

```
backend/
  main.py              create_app(): pasang router, middleware, MQTT, dan folder web/
  deps.py              dependency bersama: database, jam, pengguna yang masuk, kunci alat
  core/                pengaturan (FB_*), hash sandi + token, format galat, waktu, batas ukuran body
  db/                  tabel (models.py) dan koneksi SQLite async (engine.py)
  schemas/             bentuk request/response (JSON camelCase, dipakai web/assets/js/pages/*.js)
  services/            logika: akun, sesi, ringkasan sesi, statistik Beranda, kondisi ruang
  routers/             endpoint /api/...
  iot/                 sambungan ke alat
    contract.py        kontrak pesan MQTT (README root) sebagai model Pydantic
    ingest.py          satu jalur untuk data alat: validasi -> status langsung -> simpan ke sesi -> WebSocket
    mqtt_bridge.py     langganan broker MQTT (nyala kalau FB_MQTT_ENABLED=true)
    live.py, hub.py    status alat di memori dan siaran WebSocket
  tests/               unit test + tes API (pytest)
  Dockerfile           image backend (+ web/), dipakai docker-compose.yml di root repo
```

Kelas, fitur, dan topik MQTT diimpor dari `focusbuddy/config.py`, tidak ditulis ulang.
Karena itu backend **dijalankan dari root repo**.

## Menjalankan dengan Docker (disarankan)

Dari root repo:

```bat
docker compose up -d --build
```

Backend + dashboard web di http://localhost:8000/, broker Mosquitto di port 1883, dan MQTT sudah menyala.
Tambah `--profile simulasi` untuk alat pura-pura. Detail lain (log, volume, Laragon) ada di README root.
`backend/.env` ikut dibaca kalau ada, tapi pengaturan MQTT dan lokasi database ditetapkan di `docker-compose.yml`.

## Menjalankan tanpa Docker (Windows)

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r backend\requirements.txt
copy backend\.env.example backend\.env
python -m uvicorn backend.main:app --reload --reload-dir backend
```

- Dokumentasi API interaktif: http://localhost:8000/docs (klik **Authorize**, tempel `accessToken` dari daftar/masuk).
- Dashboard web ikut disajikan di http://localhost:8000/ (matikan dengan `FB_SERVE_WEB=false`).
- Database dibuat otomatis di `backend/data/focusbuddy.db`.
- Jalankan **satu worker** saja. Status alat dan koneksi WebSocket disimpan di memori proses.

Semua pengaturan ada di `backend/.env.example`. Yang penting:

| Variabel | Isi |
|---|---|
| `FB_SECRET_KEY` | kunci token, minimal 32 karakter. Wajib di production. Kosong saat development = dibuat acak sekali dan disimpan di `FB_SECRET_KEY_FILE` (bawaan `backend/data/secret_key`), jadi restart tidak membuat semua orang harus masuk lagi. |
| `FB_MQTT_ENABLED` | `true` untuk langganan broker (`FB_MQTT_HOST`, `FB_MQTT_PORT`) |
| `FB_DEVICE_KEY` | kunci untuk `POST /api/iot/*`. Kosong = jalur HTTP alat mati. |
| `FB_CORS_ORIGINS` | alamat web yang boleh memanggil API, pisahkan dengan koma |
| `FB_TARGET__TEMP_MAX` dst. | target ruang untuk rekomendasi |

## Menjalankan tes

```bat
pip install -r backend\requirements-dev.txt
python -m pytest backend
```

Tes memakai database sementara dan jam palsu, jadi tidak butuh broker, alat, atau internet.
Yang dites: validasi semua input (termasuk kasus negatif), kontrak MQTT, siklus sesi, ringkasan, statistik,
token, batas percobaan masuk, WebSocket, dan bridge MQTT dengan klien paho palsu.

## Endpoint

Semua di bawah `/api`. Kecuali `health`, `auth`, dan `iot`, semua butuh header `Authorization: Bearer <token>`.

| Metode | Alamat | Fungsi |
|---|---|---|
| GET | `/health` | cek server dan database |
| POST | `/auth/register`, `/auth/login` | daftar, masuk. Balasan berisi `accessToken` |
| GET, PATCH | `/users/me` | profil (yang bisa diubah: nama) |
| POST | `/users/me/password` | ganti sandi. Token lama langsung tidak berlaku |
| GET, PATCH | `/users/me/preferences` | ringkasan harian, metode, preset, putaran (`buzzer` masih diterima, tapi buzzer diatur ESP32 sendiri) |
| POST | `/sessions` | mulai sesi (Pomodoro butuh `preset` + `cycles`) |
| GET | `/sessions/active` | sesi yang sedang berjalan (bentuk `fb-active`) |
| POST | `/sessions/{id}/pause`, `/resume`, `/end` | jeda, lanjut, akhiri. `end` menghitung ringkasan |
| GET | `/sessions?method=&limit=&offset=&from=&to=` | riwayat (sesi selesai, terbaru dulu) |
| GET | `/sessions/{id}/progress` | sesi sejauh ini: kejadian, HP diangkat, prediksi terakhir, sensor 5 menit terakhir |
| GET | `/sessions/{id}` | ringkasan satu sesi (bentuk item `FB.data.sessions`) |
| DELETE | `/sessions/{id}` | hapus dari riwayat, atau batalkan sesi yang berjalan |
| GET | `/stats/summary?range=today\|week\|all`, `/stats/trend?days=7` | ringkasan Beranda, menit per hari |
| GET | `/dashboard` | seluruh isi `FB.data` dalam satu panggilan, termasuk preferensi dan sesi yang belum selesai |
| GET | `/live`, `/device` | kondisi alat sekarang, status perangkat + pesan yang ditolak |
| WS | `/live/ws` | aliran data langsung (lihat di bawah) |
| POST | `/iot/sensor`, `/iot/vision`, `/iot/prediction` | jalur HTTP untuk alat, header `X-Device-Key` |

### Aturan umum

- JSON memakai camelCase (`patternHeights`, `startedAt`). Input boleh camelCase atau snake_case.
- Input ketat: tipe harus pas (`"4"` bukan angka), kolom tak dikenal ditolak, dan `null` di PATCH ditolak.
- Galat selalu `{"detail": "...", "code": "..."}`. Untuk validasi ada `errors: [{"field", "message"}]`.
  `code` stabil untuk dicek di frontend (`email_taken`, `session_open`, `token_expired`, dll.).
- Waktu disimpan UTC. `date` dan `endedAt` berformat ISO UTC; `start`/`end` sudah jam lokal (`FB_TIMEZONE`).
- `level` dan `score` sebuah sesi bernilai `null` kalau alat tidak mengirim data selama sesi (`dataSource: "none"`).
  Backend tidak menebak.

## Data alat

Ada dua jalur, hasilnya sama karena lewat `iot/ingest.py`:

1. **MQTT** (`FB_MQTT_ENABLED=true`): backend berlangganan `focusbuddy/sensor`, `vision`, dan `prediction`.
   Broker mati tidak membuat backend gagal jalan; paho menyambung ulang sendiri.
2. **HTTP**: alat (atau skrip tes) mengirim body yang sama dengan pesan MQTT:

   ```bat
   curl -X POST http://localhost:8000/api/iot/sensor -H "X-Device-Key: <FB_DEVICE_KEY>" -H "Content-Type: application/json" -d "{\"session_id\": \"S07\", \"light\": 2310, \"temperature\": 28.4, \"humidity\": 71, \"motion\": 0, \"dock\": 1}"
   ```

Bentuk pesan mengikuti "Kontrak pesan MQTT" di README root, diperiksa oleh `iot/contract.py`.
Pesan yang tidak sesuai ditolak, dihitung, dan alasannya terlihat di `GET /api/device` (`stats.lastError`),
misalnya `focusbuddy/sensor: light: Maksimal 4095.` Kolom tambahan dari firmware diabaikan.
Kalau kontrak berubah, ubah `iot/contract.py` dan kabari tim hardware.

**Data disimpan ke sesi mana?** Ke sesi berstatus berjalan yang paling baru dimulai. Satu alat dipakai di satu meja,
jadi orang yang terakhir menekan Mulai Sesi dianggap sedang duduk di depannya. Sesi yang dijeda tidak menerima data.
Data saat tidak ada sesi hanya tampil di `/api/live`, tidak disimpan.

Saat sesi diakhiri, ringkasan dihitung dari data itu (`services/summary.py`):
tingkat distraksi dan skor dari rata-rata peluang prediksi model; kalau model belum jalan, dari frekuensi HP diangkat.

`MqttBridge.publish_command()` sudah siap untuk mengirim `focusbuddy/command`, tapi belum dipakai:
perintah ke alat saat ini dikirim `services/inference_service.py`.

### WebSocket `/api/live/ws`

```js
const ws = new WebSocket("ws://localhost:8000/api/live/ws");
ws.onopen = () => ws.send(JSON.stringify({ type: "auth", token: accessToken }));
ws.onmessage = (e) => {
  const msg = JSON.parse(e.data); // {type, data, at}
  // type: snapshot | sensor | vision | prediction | event | session | pong | error
};
```

Token dikirim sebagai pesan pertama (bukan di URL) supaya tidak tercatat di log server.
Token salah atau tidak dikirim dalam 10 detik: koneksi ditutup dengan kode 1008.
`event` dan `session` hanya dikirim ke pemilik sesinya.

## Dipakai `web/`

`web/assets/js/api.js` memegang alamat API, token (`fb-token`), dan WebSocket. Tiap halaman aplikasi memuat
`GET /api/dashboard` dulu (jadi `FB.data`), lalu:

| Halaman | Endpoint |
|---|---|
| masuk, daftar | `POST /api/auth/login`, `/register` |
| mulai-sesi | `POST /api/sessions`, `PATCH /api/users/me/preferences` |
| sesi | `GET /api/live`, `GET /api/sessions/{id}/progress`, WebSocket `/api/live/ws`, `/pause`, `/resume`, `/end` |
| riwayat | `GET /api/sessions` (100 per halaman) |
| riwayat-detail | `GET /api/sessions/{id}` |
| akun | `PATCH /api/users/me/preferences` |

Alamat API: sama dengan alamat web kalau web dibuka dari backend (`http://localhost:8000/`).
Kalau web dibuka dari folder repo lewat server lain (Laragon, `.../web/...`), API dicari di port 8000 host yang sama;
origin `http://localhost` sudah diizinkan CORS. Alamat lain bisa diisi lewat localStorage `fb-api`.

## Belum ada

- Login Google, reset sandi lewat email, ganti email (butuh layanan email).
- Migrasi database (Alembic). Kalau kolom berubah saat pengembangan, hapus `backend/data/focusbuddy.db`.
- Pasangan alat per akun. Saat ini satu alat untuk satu meja (lihat aturan "disimpan ke sesi mana").
- Wawasan berbasis LLM. `insight` di `/api/dashboard` masih aturan sederhana (`source: "rule"`).

## Deploy

Server saat ini masih menjalankan `streamlit run app.py`; jangan hapus file Streamlit.
Untuk memakai backend ini di VPS, pemegang akses VPS perlu:

1. Isi `backend/.env` dengan `FB_ENV=production` dan `FB_SECRET_KEY` acak (minimal 32 karakter).
2. Jalankan `docker compose up -d --build` (atau `python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`,
   satu worker, sebagai service).
3. Arahkan nginx ke port 8000, termasuk header `Upgrade`/`Connection` untuk WebSocket `/api/live/ws`.
4. Jangan buka port 1883 ke internet: broker di `docker/mosquitto.conf` tidak memakai sandi.

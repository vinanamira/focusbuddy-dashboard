/* Mulai Sesi: panduan. Sesi dimulai, dijeda, dan diakhiri oleh alat (kamera), bukan dari web.
 * Halaman ini menampilkan cara kerjanya, status kamera & sensor, dan kondisi meja.
 * Begitu alat memulai sesi, halaman dimuat ulang lewat WebSocket supaya langsung tampil tombol ke Sesi berjalan.
 */
FB.onReady(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const active = FB.active();

  // Status kamera & sensor dari backend (ESP32-CAM dan ESP32 DevKit)
  const dev = Object.fromEntries(FB.data.device.devices.map((d) => [d.key, d]));
  const chip = (d, ok, off) => (d && d.state === "ok" ? `<span class="chip low">${ok}</span>` : `<span class="chip">${off}</span>`);
  const chips = chip(dev.camera, "Kamera terhubung", "Kamera belum terhubung") + chip(dev.sensor, "Sensor terhubung", "Sensor belum terhubung");
  const pad = (n) => String(n).padStart(2, "0");
  const startedAt = active ? new Date(active.startedAt) : null;

  $("#hero").innerHTML = active
    ? FB.buddyHTML({ face: active.status === "paused" ? "idle" : "happy", text: "BELAJAR", badge: "ok" }) +
      `<div class="hero-body"><h2>${active.status === "paused" ? "Sesi sedang dijeda" : "Sesi sedang berjalan"}</h2>` +
      `<p>Dimulai alat pukul ${pad(startedAt.getHours())}:${pad(startedAt.getMinutes())}. Lihat datanya di halaman Sesi berjalan.</p>` +
      `<div class="chips mobile-only">${chips}</div></div><div class="hero-side desktop-only">${chips}</div>`
    : FB.buddyHTML({ face: "happy", text: "SIAP", badge: "ok" }) +
      `<div class="hero-body"><h2>Siap mulai belajar?</h2>` +
      `<p class="desktop-only">Taruh buku di meja, jauhkan HP, lalu duduk dan mulai belajar. Kamera melihatmu dan sesi mulai sendiri tanpa menyimpan gambar.</p>` +
      `<p class="mobile-only">Duduk dan mulai belajar. Sesi mulai sendiri.</p>` +
      `<div class="chips mobile-only">${chips}</div></div>` +
      `<div class="hero-side desktop-only">${chips}</div>`;
  $("#open-wrap").hidden = !active;

  const e = FB.data.env;
  if (e) {
    $("#env-text").textContent = [
      e.temp != null ? `${FB.num(e.temp)} °C` : "Suhu –",
      `Kelembapan ${e.humidity != null ? `${FB.num(e.humidity, 0)}%` : "–"}`,
      `Cahaya ${(e.lightLabel || "–").toLowerCase()}`,
    ].join(" · ");
    $("#env-badge").textContent = e.status;
    $("#env-badge").className = `badge-sm ${{ Nyaman: "low", "Perlu diatur": "mod" }[e.status] || "gray"}`;
  } else {
    $("#env-text").textContent = "Sensor ruang belum mengirim data. Sesi tetap bisa berjalan.";
    $("#env-badge").textContent = "Belum ada data";
    $("#env-badge").className = "badge-sm gray";
  }

  // Alat memulai atau mengakhiri sesi saat halaman ini terbuka: muat ulang supaya statusnya ikut berubah.
  const stream = FB.api.live(({ type }) => { if (type === "session") location.reload(); });
  window.addEventListener("pagehide", () => stream.close());
});

/* Mulai Sesi: pilih metode (Pomodoro + durasi + target siklus, atau Fokus Bebas), lalu mulai.
 * Mulai = POST /api/sessions. Pilihan terakhir disimpan sebagai preferensi (PATCH /api/users/me/preferences).
 */
FB.onReady(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const prefs = FB.prefs();
  const state = { method: prefs.method, preset: prefs.preset, cycles: prefs.cycles };
  const active = FB.active();

  // Status kamera & sensor dari backend (ESP32-CAM dan ESP32 DevKit)
  const dev = Object.fromEntries(FB.data.device.devices.map((d) => [d.key, d]));
  const chip = (d, ok, off) => (d && d.state === "ok" ? `<span class="chip low">${ok}</span>` : `<span class="chip">${off}</span>`);
  const chips = chip(dev.camera, "Kamera terhubung", "Kamera belum terhubung") + chip(dev.sensor, "Sensor terhubung", "Sensor belum terhubung");

  $("#hero").innerHTML =
    FB.buddyHTML({ face: "happy", text: `${FB.data.summary.week.sessions} SESI`, badge: "ok" }) +
    `<div class="hero-body"><h2>Siap mulai belajar?</h2>` +
    `<p class="desktop-only">Taruh buku di meja dan HP di dok. Kamera memantau meja tanpa menyimpan gambar, sensor mencatat suhu, cahaya, dan kelembapan.</p>` +
    `<p class="mobile-only">Taruh buku di meja dan HP di dok.</p>` +
    `<div class="chips mobile-only">${chips}</div></div>` +
    `<div class="hero-side desktop-only">${chips}</div>`;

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
    $("#env-text").textContent = "Sensor ruang belum mengirim data. Sesi tetap bisa dimulai.";
    $("#env-badge").textContent = "Belum ada data";
    $("#env-badge").className = "badge-sm gray";
  }

  const buzzer = $("#buzzer");
  buzzer.checked = prefs.buzzer;

  function render() {
    document.querySelectorAll(".method").forEach((m) => {
      const on = m.dataset.method === state.method;
      m.classList.toggle("on", on);
      m.setAttribute("aria-checked", on);
      m.querySelector(".pick").textContent = on ? "Dipilih" : "Pilih";
    });
    document.querySelectorAll(".preset").forEach((p) => p.classList.toggle("on", state.method === "pomodoro" && p.dataset.p === state.preset));
    document.querySelectorAll("#cycles button").forEach((b) => b.classList.toggle("on", +b.dataset.c === state.cycles));
  }

  document.querySelectorAll(".method").forEach((m) => {
    const pick = () => { state.method = m.dataset.method; render(); };
    m.addEventListener("click", pick);
    m.addEventListener("keydown", (ev) => { if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); pick(); } });
  });
  $("#presets").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-p]");
    if (b) { state.preset = b.dataset.p; state.method = "pomodoro"; ev.stopPropagation(); render(); }
  });
  $("#cycles").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-c]");
    if (b) { state.cycles = +b.dataset.c; state.method = "pomodoro"; ev.stopPropagation(); render(); }
  });
  render();

  const start = $("#start");
  if (active) {
    start.innerHTML = `${FB.icon("video")}Buka sesi yang sedang berjalan`;
    start.addEventListener("click", () => { location.href = "sesi.html"; });
    FB.toast("Masih ada sesi berjalan. Akhiri dulu sebelum mulai sesi baru.");
    return;
  }
  start.innerHTML = `${FB.icon("playFill")}Mulai sesi`;
  start.addEventListener("click", () => {
    // Fokus Bebas: backend mengabaikan preset & cycles.
    const choice = { method: state.method, preset: state.preset, cycles: state.cycles, buzzer: buzzer.checked };
    start.disabled = true;
    FB.api.post("/sessions", choice)
      .then(() => FB.api.patch("/users/me/preferences", choice).catch(() => null)) // pilihan terakhir jadi bawaan (tampil di Akun)
      .then(() => { location.href = "sesi.html"; })
      .catch((err) => {
        start.disabled = false;
        FB.toast(err.message);
        if (err.code === "session_open") setTimeout(() => { location.href = "sesi.html"; }, 1200);
      });
  });
});

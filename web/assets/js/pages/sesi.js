/* Sesi berjalan, dengan data langsung dari alat lewat backend.
 *
 * - Saat dibuka: GET /api/live (kamera, sensor, prediksi sekarang) dan, kalau ada sesi,
 *   GET /api/sessions/{id}/progress (kejadian, HP diangkat, prediksi terakhir, sensor 5 menit terakhir).
 * - Setelah itu: WebSocket /api/live/ws untuk data baru (lihat FB.api.live di api.js).
 * - Waktu sesi = elapsedS dari server + jam browser, jadi tidak terpengaruh jam laptop yang beda.
 *
 * Tiga tampilan:
 *   pomodoro  sesi dari Mulai Sesi dengan metode Pomodoro (ada siklus + rekomendasi ruang)
 *   bebas     sesi dari Mulai Sesi dengan Fokus Bebas (rekomendasi ruang, tanpa siklus)
 *   pantau    belum ada sesi: data alat tetap tampil, tapi tidak disimpan sampai sesi dimulai
 */
FB.onReady(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const { data } = FB;

  let act = FB.active();
  const mode = act ? act.method : "pantau";
  const [focusMin, breakMin] = ((act && act.preset) || "25/5").split("/").map(Number);
  const WINDOW_S = 300; // data sensor yang disimpan di halaman: 5 menit

  // ---------------------------------------------------------------- Data dari backend
  const st = {
    base: act ? act.elapsedS : 0,
    at: performance.now(),
    events: [],      // [detik sesi, teks, tingkat]
    pickups: [],     // detik sesi saat HP diangkat
    level: null,     // prediksi model terakhir (null = belum ada)
    readings: [],    // {tS, light, temperature, humidity, motion}
    sensor: null,
    dock: null,      // status dok terakhir; null = alat tidak mengirim status dok (HP diangkat tidak terukur)
    timerState: null, // status sesi di alat: running | idle | paused | completed (data hanya dicatat saat running)
    vision: null,
    phoneVisible: null,
    online: data.device.online,
  };

  function elapsed() {
    if (act && act.status === "paused") return st.base;
    return st.base + (performance.now() - st.at) / 1000;
  }
  function syncClock(elapsedS) {
    st.base = elapsedS;
    st.at = performance.now();
  }
  function keepWindow() {
    const from = elapsed() - WINDOW_S;
    st.readings = st.readings.filter((r) => r.tS >= from);
  }

  function applyLive(live) {
    st.sensor = live.sensor;
    st.dock = live.dock;
    st.timerState = live.timerState;
    st.vision = live.vision;
    st.phoneVisible = live.phoneVisible;
    st.online = live.online;
    // Tanpa sesi, tingkat = prediksi terbaru dari alat. Dengan sesi, hanya prediksi selama sesi (dari progress).
    if (!act && live.prediction) st.level = live.prediction.label;
    if (!act && live.sensor && !st.readings.length) st.readings.push(Object.assign({ tS: elapsed() }, live.sensor));
  }

  function applyProgress(p) {
    syncClock(p.elapsedS);
    act.status = p.status;
    st.level = p.level;
    st.events = p.events.map((e) => [e.tS, e.text, e.level]);
    st.pickups = p.events.filter((e) => e.kind === "pickup").map((e) => e.tS);
    st.readings = p.readings.slice();
  }

  function onMessage({ type, data: d }) {
    if (type === "snapshot") applyLive(d);
    else if (type === "sensor") {
      st.sensor = d.sensor;
      st.dock = d.dock;
      st.timerState = d.timerState;
      st.online = true;
      if (!act || act.status === "running") {
        st.readings.push(Object.assign({ tS: elapsed() }, d.sensor));
        keepWindow();
      }
    } else if (type === "vision") {
      st.vision = { label: d.label, scores: d.scores };
      st.phoneVisible = d.phoneVisible;
    } else if (type === "prediction") {
      if (!act || act.status === "running") st.level = d.label;
    } else if (type === "event") {
      if (!act || d.sessionId !== act.id) return;
      st.events.push([d.tS, d.text, d.level]);
      if (d.kind === "pickup") st.pickups.push(d.tS);
    } else if (type === "session") {
      // Sesi diubah dari tab atau perangkat lain
      if (!act) { if (d.status === "running") location.reload(); return; }
      if (d.id !== act.id) return;
      if (d.status === "completed") { location.href = `riwayat-detail.html?id=${encodeURIComponent(act.id)}`; return; }
      if (d.status === "deleted") { location.href = "mulai-sesi.html"; return; }
      Object.assign(act, d);
      syncClock(d.elapsedS);
    }
    render();
  }

  // ---------------------------------------------------------------- Tampilan statis per mode
  const subtitle = {
    pomodoro: "", // diisi tiap detik (putaran berubah)
    bebas: "Fokus Bebas",
    pantau: "Belum ada sesi · data langsung dari alat, belum disimpan",
  };
  $("#subtitle").textContent = subtitle[mode];
  $("#events-bottom").hidden = false;
  $("#rec-card").hidden = false;
  if (mode === "pomodoro") { $("#cycle-d").hidden = false; $("#cycle-m").hidden = false; }
  if (mode === "pantau") {
    $("#pause").hidden = true;
    $("#end").className = "btn btn-primary btn-sm";
    $("#end").textContent = "Mulai sesi";
  }
  $("#legend-d").innerHTML = FB.legend("sm");
  $("#legend-m").innerHTML = FB.legend("sm");
  $("#recheck").innerHTML = FB.icon("refresh") + $("#recheck").textContent;
  const tg = data.target;
  $("#rec-target").textContent = `Target: suhu paling tinggi ${FB.num(tg.tempMax, 0)} °C, kelembapan ${FB.num(tg.humMin, 0)} sampai ${FB.num(tg.humMax, 0)}%, cahaya minimal ${FB.num(tg.lightMin, 0)}.`;

  // ---------------------------------------------------------------- Render
  const cache = {};
  const setHTML = (sel, html) => {
    if (cache[sel] === html) return false;
    cache[sel] = html;
    document.querySelectorAll(sel).forEach((el) => { el.innerHTML = html; });
    return true;
  };

  function pomodoro(e) {
    const len = (focusMin + breakMin) * 60;
    const idx = Math.floor(e / len);
    const within = e % len;
    const inFocus = within < focusMin * 60;
    return {
      idx, done: idx >= act.cycles, inFocus,
      left: inFocus ? focusMin * 60 - within : len - within,
    };
  }

  /** Sampai 12 titik x 20 detik (4 menit terakhir), mulai dari titik pertama yang ada datanya.
   *  Titik kosong di tengah memakai nilai sebelumnya. */
  function sensorSeries(e, key) {
    const bins = Array.from({ length: 12 }, () => []);
    const start = e - 12 * 20;
    st.readings.forEach((r) => {
      const i = Math.floor((r.tS - start) / 20);
      if (i >= 0 && i < 12 && r[key] != null) bins[i].push(r[key]);
    });
    let vals = bins.map((b) => (b.length ? (key === "motion" ? b.filter((v) => v === 1).length : b.reduce((a, v) => a + v, 0) / b.length) : null));
    const first = vals.findIndex((v) => v != null);
    if (first < 0) return null;
    let prev = vals[first];
    vals = vals.slice(first).map((v) => (v == null ? prev : (prev = v)));
    return { vals: vals.length > 1 ? vals : [vals[0], vals[0]], from: Math.max(0, start + first * 20) }; // garis butuh minimal 2 titik
  }

  const SENSOR_DEF = [
    ["light", "Cahaya", (v) => FB.num(v, 0), "line", 0],
    ["temperature", "Suhu", (v) => `${FB.num(v)} °C`, "line", 1],
    ["humidity", "Kelembapan", (v) => `${FB.num(v, 0)}%`, "line", 0],
    ["motion", "Gerakan", (v) => FB.num(v, 0), "bar", 0],
  ];

  function recommendations(cur) {
    const t = data.target;
    const out = [];
    if (cur.temperature != null && cur.temperature > t.tempMax)
      out.push(["thermo", `Suhu ${FB.num(cur.temperature)} °C · target ~${t.tempIdeal} °C`, "Turunkan suhu AC atau nyalakan kipas agar ruang lebih sejuk."]);
    if (cur.humidity != null && (cur.humidity > t.humMax || cur.humidity < t.humMin))
      out.push(["drop", `Kelembapan ${FB.num(cur.humidity, 0)}% · target ${t.humMin}–${t.humMax}%`, cur.humidity > t.humMax ? "Buka ventilasi atau jendela supaya kamar tidak pengap." : "Udara terlalu kering. Taruh segelas air atau matikan AC sebentar."]);
    // LDR di alat: makin tinggi makin terang. Yang dihindari meja gelap (lampu belajar mati).
    if (cur.light != null && cur.light < t.lightMin)
      out.push(["sun", `Cahaya ${FB.num(cur.light, 0)} · target minimal ${t.lightMin}`, "Nyalakan lampu belajar supaya meja tidak gelap."]);
    return out;
  }

  const joinNames = (names) => (names.length <= 2 ? names.join(" dan ") : `${names.slice(0, -1).join(", ")}, dan ${names[names.length - 1]}`);
  const cap = (text) => text.charAt(0).toUpperCase() + text.slice(1);

  function renderRecs() {
    if (!st.sensor) {
      $("#rec-badge").textContent = "Belum ada data";
      $("#rec-badge").className = "badge-sm gray";
      $("#rec-lead").textContent = "Sensor ruang belum mengirim data.";
      $("#recs").innerHTML = `<div class="rec">${FB.icon("thermo")}<div><b>Menunggu sensor ruang</b><span>Pastikan ESP32 DevKit menyala dan tersambung ke Wi-Fi yang ada internetnya.</span></div></div>`;
      return;
    }
    const recs = recommendations(st.sensor);
    // Sensor yang kosong (mis. DHT11 gagal baca) disebut, bukan dianggap sudah sesuai. Sama dengan env_status di backend.
    const missing = [["suhu", "temperature"], ["kelembapan", "humidity"], ["cahaya", "light"]]
      .filter(([, key]) => st.sensor[key] == null).map(([name]) => name);
    $("#rec-badge").textContent = recs.length ? `${recs.length} perlu diatur` : missing.length ? "Belum lengkap" : "Sudah sesuai";
    $("#rec-badge").className = "badge-sm " + (recs.length ? "mod" : missing.length ? "gray" : "low");
    $("#rec-lead").textContent = recs.length ? "Kondisi saat ini belum sesuai:" : missing.length ? "Sebagian sensor ruang belum terbaca." : "Kondisi saat ini sudah sesuai.";
    const items = recs.map(([ic, b, s]) => `<div class="rec">${FB.icon(ic)}<div><b>${FB.esc(b)}</b><span>${FB.esc(s)}</span></div></div>`);
    if (missing.length) items.push(`<div class="rec">${FB.icon("thermo")}<div><b>${cap(joinNames(missing))} belum terbaca</b><span>Cek sambungan sensornya di ESP32 DevKit.</span></div></div>`);
    $("#recs").innerHTML = items.length
      ? items.join("")
      : `<div class="rec ok">${FB.icon("check")}<div><b>Ruang belajar nyaman</b><span>Pertahankan suhu, cahaya, dan kelembapan seperti sekarang.</span></div></div>`;
  }

  const LEVEL_TEXT = {
    // Sama dengan CLASS_HINT di focusbuddy/config.py: kejadian yang tercatat, bukan penilaian orangnya.
    LOW: "HP jarang muncul di meja. Tebakan model diperbarui tiap 10 detik.",
    MODERATE: "HP sesekali diambil atau terlihat. Tebakan model diperbarui tiap 10 detik.",
    HIGH: "HP sering dipegang atau dipakai. Coba taruh HP di luar jangkauan.",
  };

  function render() {
    const e = elapsed();
    const level = st.level;
    const lv = FB.lv(level);
    const paused = !!act && act.status === "paused";
    const lastLift = st.pickups.length ? st.pickups[st.pickups.length - 1] : 0;
    const tracked = st.dock != null || st.pickups.length > 0; // tanpa sensor dok, 0 kali diangkat bukan berarti fokus

    // Hero
    let title = paused ? "Sesi sedang dijeda" : "Sesi sedang berjalan";
    let sub, screen, face = lv.face;
    if (mode === "pomodoro") {
      const p = pomodoro(e);
      if (p.done) {
        title = "Semua putaran selesai";
        sub = `${act.cycles} putaran selesai. Tekan Akhiri sesi untuk menyimpan ringkasannya.`;
        screen = "00:00"; face = "done";
        $("#subtitle").textContent = `Teknik Pomodoro · ${act.cycles} dari ${act.cycles} putaran selesai`;
      } else {
        sub = `Putaran ${p.idx + 1}/${act.cycles} · ${p.inFocus ? `Fokus ${focusMin}` : `Istirahat ${breakMin}`} mnt · sisa ${FB.clock(p.left)}`;
        screen = FB.clock(p.left);
        if (!p.inFocus && !paused) title = "Waktunya istirahat";
        $("#subtitle").textContent = `Teknik Pomodoro · Putaran ${p.idx + 1} dari ${act.cycles} di ${act.location.toLowerCase()}`;
      }
      const n = act.cycles;
      const cyc =
        `<div class="h"><span>Putaran Pomodoro</span><span>${Math.min(p.idx + 1, n)}/${n}</span></div>` +
        `<div class="bars" style="--n:${n}">${Array.from({ length: n }, (_, i) => `<i class="${i < p.idx ? "done" : i === p.idx ? "now" : ""}"></i>`).join("")}</div>` +
        `<div class="lbl" style="--n:${n}">${Array.from({ length: n }, (_, i) => `<span class="${i === p.idx ? "now" : ""}">P${i + 1}${i < p.idx ? " ✓" : ""}</span>`).join("")}</div>`;
      setHTML("#cycle-d", cyc);
      setHTML("#cycle-m", cyc.replace(/>(\d+)\/(\d+)</, ">$1 dari $2<"));
    } else if (mode === "bebas") {
      sub = `Sudah berjalan ${FB.clock(e)} · tanpa batas waktu`;
      screen = FB.clock(e);
    } else {
      title = "Belum ada sesi berjalan";
      sub = st.online
        ? "Alat sudah mengirim data. Tekan Mulai sesi supaya hasilnya tersimpan di Riwayat."
        : "Alat belum mengirim data. Nyalakan alat, lalu tekan Mulai sesi.";
      screen = "--:--";
      if (!level) face = "idle";
    }
    if (paused) face = "idle";
    $("#hero-title").textContent = title;
    $("#hero-sub").textContent = sub;
    const badge = paused || !level ? "" : level === "LOW" ? "ok" : "warn";
    setHTML("#hero-buddy", FB.buddyHTML({ face, text: screen, badge, size: "sm", float: !paused }));
    $("#pause").textContent = paused ? "Lanjutkan" : "Jeda";

    // Angka ringkas
    const minis = (cls) => [
      [act ? FB.clock(e) : "–", "Berjalan", "info"],
      [act && tracked ? FB.clock(Math.max(0, e - lastLift)) : "–", "Fokus saat ini", "low"],
      [act && tracked ? `${st.pickups.length}×` : "–", "HP diangkat", "mod"],
    ].map(([v, k, c]) => `<div class="mini"${cls === "m" ? ' style="background:var(--inner);min-width:0"' : ""}><div class="v ${c}">${v}</div><div class="k">${k}</div></div>`).join("");
    setHTML("#minis-d", minis("d"));
    setHTML("#minis-m", minis("m"));

    // Tingkat distraksi (dari prediksi model)
    const pill = $("#level-pill");
    pill.className = `pill desktop-only ${lv.cls}`;
    pill.innerHTML = `<i></i>${level ? `Distraksi ${lv.name.toLowerCase()}` : "Menunggu data"}`;
    $("#level-bar").className = `level-bar ${lv.cls}`;
    $("#level-bar").textContent = lv.name;
    $("#level-text").textContent = level
      ? LEVEL_TEXT[level]
      : st.online && act && st.timerState && st.timerState !== "running"
        ? "Sesi di alat belum dimulai, jadi datanya belum dicatat. Tekan tombol sesi di ESP32."
      : st.online
        ? "Belum ada tebakan dari model. Jalankan services/inference_service.py di laptop."
        : "Alat belum mengirim data. Pastikan ESP32 menyala dan tersambung ke Wi-Fi yang ada internetnya.";

    // Kamera
    const sc = (st.vision && st.vision.scores) || {};
    const pct = (v) => (v == null ? "–" : `${Math.round(v * 100)}%`);
    $("#cam-book").textContent = `buku ${pct(sc.book_only)}`;
    $("#cam-phone").textContent = `HP ${pct(sc.phone_visible)}`;
    $("#cam-phone-box").classList.toggle("off", !st.phoneVisible);
    $("#cam-text-m").textContent = !st.vision
      ? "Kamera belum mengirim data. Gambar diproses di alat dan tidak disimpan."
      : st.phoneVisible
        ? `HP terlihat di meja (yakin ${pct(sc.phone_visible)}). Gambar diproses di alat dan tidak disimpan.`
        : `HP tidak terlihat${sc.book_only != null ? `, buku terlihat (yakin ${pct(sc.book_only)})` : ""}. Gambar diproses di alat dan tidak disimpan.`;

    // Sensor
    const m = Math.floor(e / 60);
    setHTML("#sensors", SENSOR_DEF.map(([key, name, fmt, type, d]) => {
      const res = sensorSeries(e, key);
      if (!res) {
        return `<section class="card sensor"><div class="k">${name}</div><div class="v">–</div><div class="s">Belum ada data dari alat</div></section>`;
      }
      const series = res.vals;
      const x = [`${Math.floor(res.from / 60)} mnt`, `${m} mnt`];
      const now = key === "motion" || !st.sensor || st.sensor[key] == null ? series[series.length - 1] : st.sensor[key];
      const avg = series.reduce((a, b) => a + b, 0) / series.length;
      return `<section class="card sensor"><div class="k">${name}</div><div class="v">${fmt(now)}</div>` +
        `<div class="s">Rata-rata 4 menit: ${fmt(avg)}</div>${FB.spark(series, { type, x, digits: d })}</section>`;
    }).join(""));

    // Gangguan per menit, 5 menit terakhir
    $("#legend-d").hidden = $("#legend-m").hidden = !tracked;
    if (tracked) {
      const first = Math.max(0, m - 4);
      const buckets = [];
      for (let k = first; k <= m; k++) {
        const n = st.pickups.filter((t) => t >= k * 60 && t < (k + 1) * 60).length;
        buckets.push({ h: 18 + Math.min(n, 4) * 18, level: n === 0 ? "LOW" : n === 1 ? "MODERATE" : "HIGH", label: FB.clock(k * 60) });
      }
      setHTML("#gangguan", FB.barChart(buckets));
    } else {
      setHTML("#gangguan", `<p class="card-sub">${st.online ? "HP diangkat belum bisa dihitung karena alat belum mengirim datanya." : "Muncul setelah alat mengirim data."}</p>`);
    }

    // Kejadian
    const evs = act
      ? st.events.slice().reverse().slice(0, 8).map(([t, text, lvl]) => [FB.clock(t), text, lvl])
      : [["–", "Kejadian dicatat setelah kamu menekan Mulai sesi.", "INFO"]];
    const before = cache[".events-box"];
    setHTML(".events-box", FB.events(evs, before !== undefined));

    const recAt = Math.floor(e / 20);
    if (cache.recAt !== recAt || cache.recSensor !== !!st.sensor) {
      cache.recAt = recAt;
      cache.recSensor = !!st.sensor;
      renderRecs();
    }
  }

  // ---------------------------------------------------------------- Aksi
  $("#pause").addEventListener("click", () => {
    const btn = $("#pause");
    const action = act.status === "paused" ? "resume" : "pause";
    btn.disabled = true;
    FB.api.post(`/sessions/${act.id}/${action}`)
      .then((res) => {
        Object.assign(act, res);
        syncClock(res.elapsedS);
        FB.toast(action === "resume" ? "Sesi dilanjutkan." : "Sesi dijeda. Waktunya berhenti dihitung sampai kamu lanjutkan.");
        render();
      })
      .catch((err) => FB.toast(err.message))
      .finally(() => { btn.disabled = false; });
  });

  $("#recheck").addEventListener("click", () => {
    FB.api.get("/live")
      .then((live) => {
        applyLive(live);
        renderRecs();
        FB.toast("Kondisi ruang sudah dicek ulang.");
      })
      .catch((err) => FB.toast(err.message));
  });

  $("#end").addEventListener("click", () => {
    if (!act) { location.href = "mulai-sesi.html"; return; }
    if (!confirm("Akhiri sesi sekarang? Ringkasannya akan disimpan di Riwayat.")) return;
    $("#end").disabled = true;
    FB.api.post(`/sessions/${act.id}/end`)
      .then((s) => { location.href = `riwayat-detail.html?id=${encodeURIComponent(s.id)}`; })
      .catch((err) => { $("#end").disabled = false; FB.toast(err.message); });
  });

  // ---------------------------------------------------------------- Mulai
  render();
  setInterval(render, 1000);

  const loads = [FB.api.get("/live")];
  if (act) loads.push(FB.api.get(`/sessions/${act.id}/progress`));
  Promise.all(loads)
    .then(([live, progress]) => {
      if (progress) applyProgress(progress);
      applyLive(live);
      render();
    })
    .catch((err) => FB.toast(err.message));

  let warned = false;
  const stream = FB.api.live(onMessage, (connected) => {
    if (!connected && !warned) FB.toast("Sambungan data langsung terputus. Mencoba menyambung lagi…");
    warned = !connected;
  });
  window.addEventListener("pagehide", () => stream.close());
});

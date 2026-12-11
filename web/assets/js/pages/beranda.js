/* Beranda: ringkasan belajar per rentang waktu, wawasan lingkungan, status alat, tren 7 hari, alur data. */
FB.onReady(() => {
  "use strict";
  const { data } = FB;
  const $ = (s) => document.querySelector(s);

  // Status dari backend: Nyaman | Perlu diatur | Belum lengkap (ada sensor ruang yang tidak terbaca)
  const envText = (e) => (e.status === "Belum lengkap" ? "Sebagian sensor ruang belum terbaca" : `Kondisi ruang ${e.status.toLowerCase()}`);

  function renderRange(key) {
    const s = data.summary[key];
    const e = data.env; // null kalau sensor belum mengirim data
    $("#hero").innerHTML =
      FB.buddyHTML({ face: "happy", text: `${s.sessions} SESI`, badge: "ok" }) +
      `<div class="hero-body"><h2>${FB.esc(s.title)}</h2><p>${FB.esc(s.text)}</p>` +
      `<div class="chips"><span class="chip">${s.sessions} sesi</span><span class="chip">Fokus ${FB.dur(s.focusMin)}</span>` +
      `<span class="chip">${s.streak} hari beruntun</span></div></div>`;
    $("#stats").innerHTML = [
      ["Total sesi", `${s.sessions} sesi`, s.delta, "low"],
      ["Total waktu fokus", FB.dur(s.focusMin), `Rata-rata ${s.avgMin} mnt per sesi`, ""],
      ["Kelembapan saat ini", e && e.humidity != null ? `${FB.num(e.humidity, 0)}%` : "–", e ? envText(e) : "Sensor belum mengirim data", ""],
      ["Suhu & cahaya", e && e.temp != null ? `${FB.num(e.temp)} °C` : "–", e ? `Cahaya ${FB.num(e.light, 0)} · ${e.lightLabel || "–"}` : "Nyalakan alat untuk melihat kondisi ruang", ""],
    ].map(([k, v, sub, cls]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div><div class="s ${cls}">${FB.esc(sub)}</div></div>`).join("");
  }

  $("#range").addEventListener("click", (ev) => {
    const btn = ev.target.closest("[data-r]");
    if (!btn) return;
    document.querySelectorAll("#range button").forEach((b) => b.classList.toggle("on", b === btn));
    renderRange(btn.dataset.r);
  });
  renderRange("week");

  const user = FB.user();
  $("#insight-text").textContent = data.insight.text;
  // Analisis LLM belum ada: tulis apa adanya sumber wawasannya.
  $("#insight-src").textContent = { rule: "Dari skor sesimu", none: "Data belum cukup" }[data.insight.source] || "";
  $("#insight-tags").innerHTML = data.insight.tags.map((t, i) => `<span class="chip ${i === 0 ? "low" : "soft"}">${FB.esc(t)}</span>`).join("");
  $("#insight-acc").textContent = `${FB.data.summary.all.sessions} sesi tercatat di akun ${user.name}`;

  const last = FB.sessions()[0];
  const active = FB.active();
  const rows = [
    `<div class="row"><div><b>Kamera &amp; sensor</b><small>Gambar diproses di alat</small></div><span class="badge-sm ${data.device.online ? "low" : "high"}">${data.device.online ? "Terhubung" : "Terputus"}</span></div>`,
  ];
  if (active) {
    rows.push(`<div class="row"><div><b>Sesi berjalan</b><small>${FB.METHOD[active.method]}</small></div><a class="link" href="sesi.html">Buka</a></div>`);
  }
  if (last) {
    const t = new Date(last.date);
    const today = new Date().toDateString() === t.toDateString();
    rows.push(`<div class="row"><div><b>Sesi terakhir</b><small>${today ? "Hari ini, " : ""}${last.start} · ${last.minutes} mnt</small></div>` +
      `<a class="link" href="riwayat-detail.html?id=${encodeURIComponent(last.id)}">Lihat</a></div>`);
  }
  $("#status-rows").innerHTML = rows.join("");

  $("#trend-legend").innerHTML = FB.legend();
  const maxMin = Math.max(1, ...data.trend7.map((d) => d.min));
  $("#trend").innerHTML = FB.barChart(data.trend7.map((d) => ({ h: (d.min / maxMin) * 85, level: d.level, label: d.d })));

  $("#flow").innerHTML = data.flow.map((f, i) =>
    `<div class="flow-row"><div class="row"><div><b>${FB.esc(f.name)}</b><small>${f.dot ? '<i class="dot"></i>' : ""}${FB.esc(f.sub)}</small></div></div>` +
    `<span class="arrow">${i < data.flow.length - 1 ? "→" : ""}</span></div>`).join("");

  const online = data.device.online;
  ["#device-pill", "#device-pill-m"].forEach((id) => {
    const el = $(id);
    el.className = el.className.replace(/\b(low|high)\b/g, "") + (online ? "" : " high");
    el.lastChild.textContent = online ? "Alat terhubung" : "Alat terputus";
  });
});

/* Ringkasan satu sesi: riwayat-detail.html?id=<id> (GET /api/sessions/{id}) */
FB.onReady(async () => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const id = new URLSearchParams(location.search).get("id") || "";

  function notFound(title, text) {
    $("#title").textContent = title;
    $("#when").textContent = "Mungkin sudah dihapus atau tautannya salah.";
    $("#content").innerHTML = `<div class="card empty">${FB.buddyHTML({ face: "worried", size: "sm" })}` +
      `<p>${FB.esc(text)}</p><a class="btn btn-primary" href="riwayat.html">Buka Riwayat</a></div>`;
  }

  let s;
  try {
    s = await FB.api.get(`/sessions/${encodeURIComponent(id)}`);
  } catch (err) {
    if (err.code === "session_not_finished") { location.href = "sesi.html"; return; }
    if (err.status === 404 || err.status === 422) notFound("Sesi tidak ditemukan", "Sesi ini tidak ada di riwayat. Pilih sesi lain dari daftar Riwayat.");
    else notFound("Sesi belum bisa dimuat", err.message);
    return;
  }

  const lv = FB.lv(s.level);
  const method = FB.METHOD[s.method];
  const date = new Date(s.date);
  document.title = `Ringkasan sesi ${method} · FocusBuddy`;
  $("#title").textContent = `Ringkasan sesi · ${method}`;
  $("#when").textContent = `${FB.dayName(date)} · ${s.start}–${s.end}`;

  // Judul menggambarkan kejadian yang tercatat (sama dengan CLASS_HINT di focusbuddy/config.py), bukan orangnya.
  const title = { LOW: "HP jarang muncul di meja", MODERATE: "HP sesekali diambil atau terlihat", HIGH: "HP sering dipegang atau dipakai" }[s.level]
    || (s.dataSource === "device" ? "Tingkat distraksi belum bisa dihitung" : "Data alat tidak masuk");
  const counted = s.pickups != null; // null: alat tidak mengirim status dok, jadi HP diangkat tidak terukur
  const pomo = s.method === "pomodoro";
  const sub = `${pomo ? `Pomodoro ${s.preset}` : "Fokus Bebas"} selama ${s.minutes} menit.` +
    (counted ? ` HP diangkat ${s.pickups} kali${s.streak ? `, fokus terpanjang ${s.streak}` : ""}.` : "") +
    (!s.level && s.dataSource === "device" ? " Butuh tebakan model atau sensor dok HP untuk menilai distraksi." : "");
  const chips = [`${s.minutes} menit`, pomo ? `${s.cycles} putaran` : "Fokus Bebas"]
    .concat(counted ? [`${s.pickups}× HP diangkat`] : []);
  const levelText = s.level ? `Distraksi ${lv.name.toLowerCase()}` : lv.name;
  const perMin = counted ? s.pickups / Math.max(1, s.minutes) : null;
  const lightLabel = s.light == null ? "" : s.light > 900 ? "Terang sekali" : s.light > 500 ? "Terang" : "Redup";
  const tempLabel = s.temp.avg == null ? "" : s.temp.avg > 27 ? "Hangat" : s.temp.avg >= 24 ? "Nyaman" : "Sejuk";
  const pct = (v) => (v == null ? "–" : `${v}%`);
  const deg = (v) => (v == null ? "–" : `${FB.num(v)} °C`);

  // Label jam di bawah grafik pola: dari mulai sampai selesai, 6 titik
  const [h0, m0] = s.start.split(":").map(Number);
  const span = s.minutes;
  const ticks = Array.from({ length: 6 }, (_, i) => {
    const t = h0 * 60 + m0 + Math.round((span * i) / 5);
    return `${String(Math.floor(t / 60) % 24).padStart(2, "0")}:${String(t % 60).padStart(2, "0")}`;
  });

  $("#content").innerHTML =
    `<section class="hero row-sm wrap-sm">` +
    `<div class="hero-top mobile-only full"><span>${pomo ? `Pomodoro ${s.preset}` : "Fokus Bebas"}</span><span class="badge-sm ${lv.cls}">${lv.name}</span></div>` +
    FB.buddyHTML({ face: lv.face, text: FB.clock(s.minutes * 60), badge: s.level === "LOW" ? "ok" : s.level ? "warn" : "", size: "sm" }) +
    `<div class="hero-body"><h2>${title}</h2><p>${FB.esc(sub)}</p><div class="chips desktop-only">${chips.map((c) => `<span class="chip">${FB.esc(c)}</span>`).join("")}</div></div>` +
    `<div class="hero-side desktop-only"><span class="badge-sm ${lv.cls}">${levelText}</span></div>` +
    `<div class="chips mobile-only full">${chips.map((c) => `<span class="chip">${FB.esc(c)}</span>`).join("")}</div></section>` +

    `<div class="grid g-4 stats-wrap mt">` +
    [
      ["Skor fokus", pct(s.score), levelText, lv.cls],
      ["HP diangkat", counted ? `${s.pickups}×` : "–", counted ? `${FB.num(perMin, perMin < 0.2 ? 2 : 1)}× per menit` : "Alat tidak mengirim status dok", ""],
      ["Rata-rata suhu", deg(s.temp.avg), s.temp.min == null ? "Belum ada data" : `${FB.num(s.temp.min)}–${FB.num(s.temp.max)} °C`, ""],
      ["Kelembapan", pct(s.humidity), `Cahaya ${s.light ?? "–"}`, ""],
    ].map(([k, v, sub2, c]) => `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div><div class="s ${c}">${FB.esc(sub2)}</div></div>`).join("") +
    `</div>` +

    `<div class="detail-grid mt-lg"><div class="col stack">` +
    `<section class="card o-lap"><div class="title-ic" style="margin-bottom:12px"><span class="ic-box">${FB.icon("sparkles")}</span><h3 class="card-title lg">Kondisi ruang</h3></div>` +
    `<p class="card-sub">${FB.esc(s.report)}</p>` +
    `<div class="env-grid">` +
    [["Lokasi", s.location, ""], ["Cahaya", `${s.light ?? "–"}`, lightLabel], ["Suhu", deg(s.temp.avg), tempLabel], ["Gerakan", `${s.motion ?? "–"}×`, ""]]
      .map(([k, v, e]) => `<div class="env"><small>${k}</small><b>${FB.esc(v)}</b>${e ? `<em>${e}</em>` : ""}</div>`).join("") +
    `</div></section>` +
    `<section class="card o-pola"><div class="card-head" style="flex-wrap:wrap"><div><h3 class="card-title">Pola distraksi</h3>` +
    `<p class="card-sub">Dari awal sampai akhir sesi (${s.start}–${s.end}).</p></div>${FB.legend("sm")}</div>` +
    (s.pattern.length
      ? FB.barChart(s.pattern.map((l, i) => ({ h: s.patternHeights[i], level: l })), { spreadLabels: ticks })
      : `<p class="card-sub">${s.dataSource === "device"
        ? "Belum ada pola karena selama sesi ini belum ada tebakan model maupun status dok HP."
        : "Belum ada pola karena alat tidak mengirim data selama sesi ini."}</p>`) +
    `</section></div>` +
    `<div class="col"><section class="card o-kej"><h3 class="card-title">Kejadian sesi</h3>` +
    `<p class="card-sub">Urut dari awal sesi.</p>${FB.events(s.events)}</section></div></div>`;
});

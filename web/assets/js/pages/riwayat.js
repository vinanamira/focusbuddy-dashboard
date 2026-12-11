/* Riwayat: ringkasan total, saring per metode, daftar sesi dikelompokkan per hari (GET /api/sessions). */
FB.onReady(async () => {
  "use strict";
  const $ = (s) => document.querySelector(s);

  // Ambil semua sesi selesai, 100 per halaman API.
  async function loadAll() {
    const out = [];
    for (let offset = 0; offset < 2000; offset += 100) {
      const page = await FB.api.get(`/sessions?limit=100&offset=${offset}`);
      out.push(...page.items);
      if (out.length >= page.total || !page.items.length) break;
    }
    return out;
  }
  let all;
  try {
    all = await loadAll();
  } catch (err) {
    $("#list").innerHTML = `<div class="card empty mt">${FB.buddyHTML({ face: "worried", size: "sm" })}<b>Riwayat belum bisa dimuat</b>` +
      `<p>${FB.esc(err.message)}</p></div>`;
    return;
  }

  $("#count").innerHTML = `${all.length} sesi<span class="desktop-only"> tercatat</span>`;

  const totalMin = all.reduce((s, x) => s + x.minutes, 0);
  const counted = all.filter((x) => x.pickups != null); // pickups null: alat tidak mengirim status dok
  const pickups = counted.reduce((s, x) => s + x.pickups, 0);
  const longest = Math.max(0, ...all.map((x) => x.minutes));
  const best = all.filter((s) => s.score != null && s.temp.avg != null).sort((a, b) => b.score - a.score)[0];
  $("#totals").innerHTML = [
    [FB.dur(totalMin), "Total fokus", ""],
    [counted.length ? `${pickups}×` : "–", "HP diangkat", ""],
    [`${longest} mnt`, '<span class="desktop-only">Sesi terlama</span><span class="mobile-only">Terlama</span>', "low"],
    [best ? `~${Math.round(best.temp.avg)} °C` : "–", "Suhu saat skor tertinggi", "info"],
  ].map(([v, k, c], i) => `<div class="mini${i === 3 ? " desktop-only" : ""}"><div class="v ${c}">${v}</div><div class="k">${k}</div></div>`).join("");

  function render(filter) {
    const list = all.filter((s) => filter === "all" || s.method === filter);
    if (!list.length) {
      $("#list").innerHTML = `<div class="card empty mt">${FB.buddyHTML({ face: "idle", size: "sm" })}<b>Belum ada sesi ${FB.esc(FB.METHOD[filter] || "")}</b>` +
        `<p>Ringkasan tiap sesi muncul di sini setelah sesinya kamu akhiri.</p><a class="btn btn-primary" href="mulai-sesi.html">Mulai sesi</a></div>`;
      return;
    }
    const groups = new Map();
    list.forEach((s) => {
      const key = new Date(s.date).toDateString();
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(s);
    });
    let html = "";
    groups.forEach((items, key) => {
      html += `<div class="day-head"><b>${FB.esc(FB.dayLabel(new Date(key)))}</b><span>${items.length} sesi</span></div>`;
      html += items.map((s) => {
        const lv = FB.lv(s.level);
        return `<a class="hist" href="riwayat-detail.html?id=${encodeURIComponent(s.id)}">` +
          `<span class="ic-box round ${s.method === "pomodoro" ? (s.level === "HIGH" ? "high" : "") : "low"}">${FB.icon(s.method === "pomodoro" ? "timer" : "clock")}</span>` +
          `<span class="info"><span class="t">${s.start}<span class="badge-sm gray">${FB.METHOD[s.method]}</span></span>` +
          `<small>${s.minutes} mnt${s.pickups != null ? ` · ${s.pickups}× HP diangkat` : ""}</small></span>` +
          `<span class="badge-sm ${lv.cls}">${lv.name}</span>${FB.icon("right", "chev")}</a>`;
      }).join("");
    });
    $("#list").innerHTML = html;
  }

  $("#filter").addEventListener("click", (ev) => {
    const b = ev.target.closest("[data-f]");
    if (!b) return;
    document.querySelectorAll("#filter button").forEach((x) => x.classList.toggle("on", x === b));
    render(b.dataset.f);
  });
  render("all");
});

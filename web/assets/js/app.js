/* Bagian bersama semua halaman: tema, sidebar + bottom nav, ikon, helper angka & grafik.
 *
 * Dimuat di <head> (tanpa defer) supaya tema terpasang sebelum halaman tergambar (tidak berkedip).
 * Di halaman aplikasi (<body data-nav="...">), data diambil dari GET /api/dashboard dulu (lihat api.js),
 * baru kerangka halaman dipasang dan FB.onReady(...) di script halaman dijalankan.
 * localStorage hanya untuk token, tema, dan alamat API (FB.store).
 */
(function () {
  "use strict";
  const FB = (window.FB = window.FB || {});

  // ---------------------------------------------------------------- Penyimpanan lokal
  FB.store = {
    get(key, fallback = null) {
      try {
        const raw = localStorage.getItem("fb-" + key);
        return raw === null ? fallback : JSON.parse(raw);
      } catch (e) {
        return fallback;
      }
    },
    set(key, value) {
      try { localStorage.setItem("fb-" + key, JSON.stringify(value)); } catch (e) { /* mode privat */ }
    },
    del(key) {
      try { localStorage.removeItem("fb-" + key); } catch (e) { /* mode privat */ }
    },
  };

  // ---------------------------------------------------------------- Tema: terang, gelap, atau ikut sistem
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  function applyTheme() {
    const pref = FB.store.get("theme", "light");
    const dark = pref === "dark" || (pref === "system" && media.matches);
    document.documentElement.dataset.theme = dark ? "dark" : "light";
  }
  applyTheme();
  media.addEventListener("change", applyTheme);

  // ---------------------------------------------------------------- Ikon (garis, gaya Lucide)
  const ICONS = {
    home: '<path d="m3 9 9-7 9 7v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M9 22V12h6v10"/>',
    play: '<circle cx="12" cy="12" r="10"/><path d="m10 8 6 4-6 4z"/>',
    playFill: '<path d="M7 4v16l13-8z" fill="currentColor"/>',
    video: '<path d="m16 13 5.2 3.5a.5.5 0 0 0 .8-.4V7.9a.5.5 0 0 0-.8-.4L16 10.5"/><rect x="2" y="6" width="14" height="12" rx="2"/>',
    history: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/><path d="M12 7v5l4 2"/>',
    account: '<circle cx="12" cy="12" r="10"/><circle cx="12" cy="10" r="3"/><path d="M7 20.66V19a2 2 0 0 1 2-2h6a2 2 0 0 1 2 2v1.66"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"/>',
    moon: '<path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z"/>',
    monitor: '<rect width="20" height="14" x="2" y="3" rx="2"/><path d="M8 21h8m-4-4v4"/>',
    down: '<path d="m6 9 6 6 6-6"/>',
    right: '<path d="m9 18 6-6-6-6"/>',
    back: '<path d="m12 19-7-7 7-7M19 12H5"/>',
    next: '<path d="M5 12h14m-7-7 7 7-7 7"/>',
    check: '<path d="M20 6 9 17l-5-5"/>',
    mail: '<rect width="20" height="16" x="2" y="4" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/>',
    lock: '<rect width="18" height="11" x="3" y="11" rx="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/>',
    eye: '<path d="M2.06 12.35a1 1 0 0 1 0-.7 10.75 10.75 0 0 1 19.88 0 1 1 0 0 1 0 .7 10.75 10.75 0 0 1-19.88 0"/><circle cx="12" cy="12" r="3"/>',
    eyeOff: '<path d="M10.73 5.08A10.4 10.4 0 0 1 12 5c7 0 10 7 10 7a13.2 13.2 0 0 1-1.67 2.68M6.61 6.61A13.5 13.5 0 0 0 2 12s3 7 10 7a9.7 9.7 0 0 0 5.39-1.61M2 2l20 20M14.12 14.12a3 3 0 1 1-4.24-4.24"/>',
    user: '<circle cx="12" cy="8" r="5"/><path d="M20 21a8 8 0 0 0-16 0"/>',
    undo: '<path d="M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/>',
    sparkles: '<path d="M9.94 15.5A2 2 0 0 0 8.5 14.06l-6.13-1.58a.5.5 0 0 1 0-.96L8.5 9.94A2 2 0 0 0 9.94 8.5l1.58-6.13a.5.5 0 0 1 .96 0L14.06 8.5A2 2 0 0 0 15.5 9.94l6.13 1.58a.5.5 0 0 1 0 .96L15.5 14.06a2 2 0 0 0-1.44 1.44l-1.58 6.13a.5.5 0 0 1-.96 0z"/><path d="M20 3v4m2-2h-4"/>',
    thermo: '<path d="M14 4v10.54a4 4 0 1 1-4 0V4a2 2 0 0 1 4 0Z"/><path d="M17 5h4m-4 4h3"/>',
    drop: '<path d="M12 22a7 7 0 0 0 7-7c0-2-1-3.9-3-5.5s-3.5-4-4-6.5c-.5 2.5-2 4.9-4 6.5C6 11.1 5 13 5 15a7 7 0 0 0 7 7z"/>',
    timer: '<path d="M10 2h4m-2 12 3-3"/><circle cx="12" cy="14" r="8"/>',
    clock: '<circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>',
    shield: '<path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"/><path d="m9 12 2 2 4-4"/>',
    logout: '<path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5m5 5H9"/>',
    refresh: '<path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/>',
    pause: '<rect x="6" y="5" width="4" height="14" rx="1"/><rect x="14" y="5" width="4" height="14" rx="1"/>',
  };
  FB.icon = (name, cls = "") => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ""}</svg>`;
  FB.google =
    '<svg width="20" height="20" viewBox="0 0 48 48" aria-hidden="true"><path fill="#FFC107" d="M43.6 20.5H42V20H24v8h11.3C33.7 32.7 29.2 36 24 36c-6.6 0-12-5.4-12-12s5.4-12 12-12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 12.9 4 4 12.9 4 24s8.9 20 20 20 20-8.9 20-20c0-1.3-.1-2.4-.4-3.5z"/><path fill="#FF3D00" d="m6.3 14.7 6.6 4.8C14.7 15.1 19 12 24 12c3.1 0 5.8 1.2 7.9 3.1l5.7-5.7C34 6.1 29.3 4 24 4 16.3 4 9.7 8.3 6.3 14.7z"/><path fill="#4CAF50" d="M24 44c5.2 0 9.9-2 13.4-5.2l-6.2-5.2C29.2 35.1 26.7 36 24 36c-5.2 0-9.6-3.3-11.3-7.9l-6.5 5C9.5 39.6 16.2 44 24 44z"/><path fill="#1976D2" d="M43.6 20.5H42V20H24v8h11.3c-.8 2.2-2.2 4.2-4.1 5.6l6.2 5.2C37 39.2 44 34 44 24c0-1.3-.1-2.4-.4-3.5z"/></svg>';

  // ---------------------------------------------------------------- Format angka & teks
  FB.esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  FB.num = (v, d = 1) => (v == null || isNaN(v) ? "–" : Number(v).toFixed(d).replace(".", ","));
  FB.clock = (sec) => {
    sec = Math.max(0, Math.floor(sec));
    return `${String(Math.floor(sec / 60)).padStart(2, "0")}:${String(sec % 60).padStart(2, "0")}`;
  };
  FB.dur = (min) => {
    min = Math.round(min);
    if (min < 60) return `${min} mnt`;
    return `${Math.floor(min / 60)}j ${min % 60}m`;
  };
  // Kelas = tingkat FOKUS dari model tim (HIGH = fokus tinggi = baik). Token warna CSS: --low hijau (baik),
  // --mod kuning, --high merah (perlu perhatian), jadi fokus tinggi memakai kelas "low" dan fokus rendah "high".
  FB.LEVEL = {
    LOW: { cls: "high", name: "Rendah", face: "worried" },
    MODERATE: { cls: "mod", name: "Sedang", face: "glance" },
    HIGH: { cls: "low", name: "Tinggi", face: "happy" },
    INFO: { cls: "info", name: "Info", face: "happy" },
  };
  // Sesi atau hari tanpa data alat: backend sengaja tidak menebak tingkatnya.
  FB.NO_LEVEL = { cls: "gray", name: "Belum ada data", face: "idle" };
  FB.lv = (level) => FB.LEVEL[level] || FB.NO_LEVEL;
  FB.METHOD = { pomodoro: "Pomodoro", bebas: "Fokus Bebas", alat: "Dari alat" }; // alat: sesi dimulai kamera

  const DAYS = ["Minggu", "Senin", "Selasa", "Rabu", "Kamis", "Jumat", "Sabtu"];
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
  FB.dayName = (date) => `${DAYS[date.getDay()]}, ${date.getDate()} ${MONTHS[date.getMonth()]}`;
  FB.dayLabel = (date) => {
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    const d = new Date(date);
    d.setHours(0, 0, 0, 0);
    const diff = Math.round((today - d) / 86400000);
    if (diff === 0) return "Hari ini · " + FB.dayName(d);
    if (diff === 1) return "Kemarin · " + FB.dayName(d);
    return FB.dayName(d);
  };

  // ---------------------------------------------------------------- Data pengguna & sesi (dari GET /api/dashboard)
  FB.data = null;
  FB.user = () => FB.data.user;
  FB.active = () => FB.data.active;
  FB.prefs = () => FB.data.prefs;
  FB.sessions = () => FB.data.sessions; // 20 sesi terbaru, terbaru di atas. Riwayat lengkap: GET /api/sessions

  // ---------------------------------------------------------------- Potongan HTML
  FB.buddyHTML = ({ face = "happy", text = "", mood = "none", size = "", badge = "", float = true } = {}) => {
    const bdg = badge === "ok" ? `<span class="bdg ok">${FB.icon("check")}</span>`
      : badge === "warn" ? `<span class="bdg warn">${FB.icon("pause")}</span>` : "";
    return `<div class="buddy ${size} ${float ? "float" : ""}">${FB.buddy({ face, text, mood })}${bdg}</div>`;
  };

  /** Grafik batang berwarna tingkat. items: [{h: 0-100, level, label}] */
  FB.barChart = (items, { tall = false, spreadLabels = null } = {}) => {
    const bars = items.map((it, i) =>
      `<div class="bar ${FB.lv(it.level).cls}" style="height:${Math.max(4, it.h)}%;animation-delay:${i * 40}ms" title="${FB.esc(it.label || "")} · ${FB.lv(it.level).name}"></div>`).join("");
    const labels = spreadLabels
      ? `<div class="chart-x spread">${spreadLabels.map((l) => `<span>${FB.esc(l)}</span>`).join("")}</div>`
      : `<div class="chart-x">${items.map((it) => `<span>${FB.esc(it.label || "")}</span>`).join("")}</div>`;
    return `<div class="chart ${tall ? "tall" : ""}" role="img" aria-label="Grafik batang tingkat fokus">${bars}</div>${labels}`;
  };

  FB.legend = (cls = "") =>
    `<div class="legend ${cls}">${["LOW", "MODERATE", "HIGH"].map((l) => `<span><i class="dot ${FB.LEVEL[l].cls}"></i>${FB.LEVEL[l].name}</span>`).join("")}</div>`;

  /** Grafik kecil sensor. type: "line" (garis + area) atau "bar" (batang tipis). */
  FB.spark = (values, { type = "line", ticks = null, x = ["25 mnt", "29 mnt"], digits = 0 } = {}) => {
    const lo = ticks ? ticks[ticks.length - 1] : Math.min(...values);
    const hi = ticks ? ticks[0] : Math.max(...values);
    const span = hi - lo || 1;
    const W = 100, H = 40, n = values.length;
    const y = (v) => H - ((Math.min(hi, Math.max(lo, v)) - lo) / span) * H;
    let body;
    if (type === "bar") {
      const w = W / n;
      body = values.map((v, i) => `<rect class="col" x="${i * w + w * 0.3}" y="${y(v)}" width="${w * 0.4}" height="${H - y(v)}"/>`).join("");
    } else {
      const pts = values.map((v, i) => `${(i / (n - 1)) * W},${y(v).toFixed(2)}`);
      body = `<path class="area" d="M0,${H} L${pts.join(" L")} L${W},${H}Z"/><path class="line" d="M${pts.join(" L")}"/>`;
    }
    const tickHtml = (ticks || [hi, lo]).map((t) => `<span>${FB.num(t, digits)}</span>`).join("");
    return `<div class="spark"><div class="y">${tickHtml}</div><svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">${body}</svg>` +
      `<div class="x">${x.map((l) => `<span>${l}</span>`).join("")}</div></div>`;
  };

  FB.events = (items, newest = false) =>
    `<ol class="events">${items.map(([t, text, lvl], i) =>
      `<li class="${newest && i === 0 ? "new" : ""}"><i class="dot ${FB.LEVEL[lvl] ? FB.LEVEL[lvl].cls : "info"}"></i><time>${FB.esc(t)}</time><span>${FB.esc(text)}</span></li>`).join("")}</ol>`;

  let toastTimer;
  FB.toast = (msg) => {
    let el = document.querySelector(".toast");
    if (!el) {
      el = document.createElement("div");
      el.className = "toast";
      el.setAttribute("role", "status");
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
  };

  FB.logout = () => {
    if (FB.active() && !confirm("Sesimu masih berjalan dan tetap mencatat data alat setelah kamu keluar. Keluar sekarang?")) return;
    FB.api.signOut();
    location.href = "index.html";
  };

  // ---------------------------------------------------------------- Muat data dari backend
  let markReady;
  FB.ready = new Promise((resolve) => { markReady = resolve; });
  /** Jalankan render halaman setelah FB.data siap. Dipanggil script halaman di akhir <body>,
   *  jadi sekalian memasang kerangka sebelum browser sempat menggambar halaman tanpa sidebar. */
  FB.onReady = (fn) => {
    ensureShell();
    return FB.ready.then(fn).catch((err) => {
      console.error(err);
      FB.toast("Sebagian halaman gagal ditampilkan. Muat ulang halaman ini.");
    });
  };
  FB.reload = () => FB.api.get("/dashboard").then((d) => { FB.data = d; return d; });

  function bootError(err) {
    const main = document.querySelector(".main");
    main.innerHTML = `<section class="card empty mt-lg">${FB.buddyHTML({ face: "worried", size: "sm" })}` +
      `<b>Data belum bisa dimuat</b><p>${FB.esc(err.message)}</p>` +
      `<button type="button" class="btn btn-primary" id="retry">Coba lagi</button></section>`;
    main.querySelector("#retry").addEventListener("click", () => location.reload());
  }

  // ---------------------------------------------------------------- Pindah halaman lebih cepat
  // Tahan gambar pertama sampai seluruh HTML terbaca, termasuk script halaman yang memasang sidebar (lewat FB.onReady).
  // Tanpa ini browser sempat menggambar halaman kosong tanpa sidebar saat pindah halaman (Chrome/Edge 124+).
  // Hanya bisa dipasang selagi <body> belum ada, yaitu saat app.js jalan di <head>.
  if (!document.body && "blocking" in HTMLLinkElement.prototype) {
    const hold = document.createElement("link");
    hold.rel = "expect";
    hold.href = "#fb-end"; // <i id="fb-end"> di akhir setiap HTML, setelah script halaman
    hold.setAttribute("blocking", "render");
    document.head.appendChild(hold);
  }
  // Chrome/Edge menyiapkan halaman tujuan saat kursor diarahkan ke link (prerender), jadi kliknya terasa instan.
  // sesi.html hanya di-prefetch: kalau di-prerender, halamannya membuka WebSocket di latar belakang.
  if (HTMLScriptElement.supports && HTMLScriptElement.supports("speculationrules")) {
    const rules = document.createElement("script");
    rules.type = "speculationrules";
    rules.textContent = JSON.stringify({
      prerender: [{
        where: { and: [{ selector_matches: "a[href$='.html'], a[href*='.html?']" }, { not: { selector_matches: "a[href='sesi.html']" } }] },
        eagerness: "moderate",
      }],
      prefetch: [{ where: { selector_matches: "a[href='sesi.html']" }, eagerness: "moderate" }],
    });
    document.head.appendChild(rules);
  }
  // Halaman yang disiapkan lalu baru dibuka lama kemudian: datanya sudah basi, muat ulang.
  if (document.prerendering) {
    const preparedAt = Date.now();
    document.addEventListener("prerenderingchange", () => { if (Date.now() - preparedAt > 30000) location.reload(); }, { once: true });
  }

  // ---------------------------------------------------------------- Kerangka halaman aplikasi
  function themeToggle() {
    const wrap = document.createElement("div");
    wrap.className = "theme";
    const opts = [["light", "sun", "Terang"], ["dark", "moon", "Gelap"], ["system", "monitor", "Ikut sistem"]];
    const render = () => {
      const pref = FB.store.get("theme", "light");
      const cur = opts.find((o) => o[0] === pref) || opts[0];
      wrap.innerHTML =
        `<button class="theme-btn" type="button" aria-haspopup="true" aria-label="Ganti tema">${FB.icon(cur[1])}${FB.icon("down", "chev")}</button>` +
        `<div class="theme-menu" role="menu">${opts.map(([v, ic, label]) =>
          `<button type="button" role="menuitem" data-v="${v}" class="${v === pref ? "on" : ""}">${FB.icon(ic)}${label}</button>`).join("")}</div>`;
    };
    render();
    wrap.addEventListener("click", (e) => {
      const item = e.target.closest("[data-v]");
      if (item) {
        FB.store.set("theme", item.dataset.v);
        applyTheme();
        render();
        return;
      }
      if (e.target.closest(".theme-btn")) wrap.classList.toggle("open");
    });
    document.addEventListener("click", (e) => { if (!wrap.contains(e.target)) wrap.classList.remove("open"); });
    return wrap;
  }

  // Kerangka dipasang langsung saat halaman dibuka (tanpa menunggu data), supaya pindah halaman tidak berkedip.
  // Bagian yang butuh data (kartu alat, tujuan tombol Sesi di HP) diisi fillShell() setelah GET /api/dashboard.
  function mountShell(active) {
    const items = [
      ["beranda", "beranda.html", "home", "Beranda"],
      ["mulai", "mulai-sesi.html", "play", "Mulai sesi"],
      ["sesi", "sesi.html", "video", "Sesi berjalan"],
      ["riwayat", "riwayat.html", "history", "Riwayat"],
      ["akun", "akun.html", "account", "Akun"],
    ];
    const side = document.createElement("aside");
    side.className = "sidebar";
    side.innerHTML =
      `<a class="brand" href="beranda.html"><span class="brand-logo"><img src="assets/img/buddy-logo.svg" alt=""></span><span class="brand-name">FocusBuddy</span></a>` +
      `<nav class="nav" aria-label="Menu utama">${items.map(([key, href, ic, label]) =>
        `<a href="${href}" class="${key === active ? "active" : ""}"${key === active ? ' aria-current="page"' : ""}>${FB.icon(ic)}${label}</a>`).join("")}</nav>` +
      `<div class="device-card"><i class="dot gray"></i><b data-shell="device">&nbsp;</b><br><span data-shell="user">&nbsp;</span></div>`;
    const app = document.querySelector(".app");
    app.prepend(side);

    const bottom = document.createElement("nav");
    bottom.className = "bottom-nav";
    bottom.setAttribute("aria-label", "Menu utama");
    const mob = active === "mulai" || active === "sesi" ? "sesi" : active;
    bottom.innerHTML = [["beranda", "beranda.html", "Beranda"], ["sesi", "mulai-sesi.html", "Sesi"], ["riwayat", "riwayat.html", "Riwayat"]]
      .map(([key, href, label]) => `<a href="${href}" data-key="${key}" class="${key === mob ? "active" : ""}">${label}</a>`).join("");
    document.body.appendChild(bottom);

    const actions = document.querySelector(".page-head .head-actions");
    if (actions) {
      const slot = actions.querySelector("[data-theme-slot]");
      const toggle = themeToggle();
      slot ? slot.replaceWith(toggle) : actions.appendChild(toggle);
      if (active !== "akun") {
        const acc = document.createElement("a");
        acc.href = "akun.html";
        acc.className = "icon-btn mobile-only";
        acc.setAttribute("aria-label", "Akun");
        acc.innerHTML = FB.icon("account");
        actions.appendChild(acc);
      }
    }
  }

  let shellMounted = false;
  function ensureShell() {
    const nav = document.body && document.body.dataset.nav;
    if (shellMounted || !nav || !FB.api.loggedIn() || !document.querySelector(".app")) return;
    shellMounted = true;
    mountShell(nav);
  }

  function fillShell() {
    const user = FB.user();
    const dev = FB.data.device;
    const dot = document.querySelector(".device-card .dot");
    if (dot) {
      dot.className = `dot ${dev.online ? "low" : "high"}`;
      dot.title = dev.online ? "Alat terhubung" : "Alat terputus";
      document.querySelector('[data-shell="device"]').textContent = dev.name;
      document.querySelector('[data-shell="user"]').textContent = `${user.name} · ${user.role || "Pelajar"}`;
    }
    const sesi = document.querySelector('.bottom-nav [data-key="sesi"]');
    if (sesi) sesi.href = FB.active() ? "sesi.html" : "mulai-sesi.html";
  }

  // Isi halaman ditampilkan (fade singkat, lihat app.css) setelah script halaman selesai menggambar.
  const showMain = () => document.body.classList.add("ready");

  document.addEventListener("DOMContentLoaded", () => {
    const nav = document.body.dataset.nav;
    if (nav) {
      if (!FB.api.loggedIn()) {
        FB.api.toLogin();
      } else {
        ensureShell();
        setTimeout(showMain, 4000); // jaga-jaga kalau server lambat sekali: tampilkan yang sudah ada
        FB.reload()
          .then(() => { fillShell(); markReady(); return FB.ready; }) // FB.ready selesai setelah semua FB.onReady halaman
          .catch((err) => { if (err.status !== 401) bootError(err); }) // 401: api.js sudah mengarahkan ke halaman masuk
          .finally(showMain);
      }
    }
    document.querySelectorAll("[data-theme-public]").forEach((el) => el.replaceWith(themeToggle()));
    document.querySelectorAll("[data-icon]").forEach((el) => { el.innerHTML = FB.icon(el.dataset.icon) + el.innerHTML; });
  });
})();

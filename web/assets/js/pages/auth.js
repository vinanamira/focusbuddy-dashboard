/* Masuk & Daftar lewat POST /api/auth/login dan /api/auth/register.
 * Form dicek dulu di browser (aturan sama dengan backend), lalu galat dari backend ditampilkan di kolomnya.
 */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const page = document.body.dataset.auth;

  $("#art-buddy").innerHTML = FB.buddyHTML({ face: "happy", text: page === "masuk" ? "HALO" : "BARU", size: "lg", badge: "ok" });
  $(".auth-feats").innerHTML = [
    ["video", "Kamera di meja", "Mengenali HP dan buku. Gambarnya tidak disimpan."],
    ["thermo", "Sensor ruang", "Mencatat suhu, kelembapan, dan cahaya."],
    ["sparkles", "Rekomendasi ruang", "Memberi tahu kalau ruang terlalu panas, lembap, atau gelap."],
  ].map(([ic, b, s]) => `<div><span class="ic-box">${FB.icon(ic)}</span><b>${b}</b><small>${s}</small></div>`).join("");
  $("#google").insertAdjacentHTML("afterbegin", FB.google);

  document.querySelectorAll(".eye").forEach((btn) => {
    const input = btn.parentElement.querySelector("input");
    const draw = () => { btn.innerHTML = FB.icon(input.type === "password" ? "eye" : "eyeOff"); };
    draw();
    btn.addEventListener("click", () => {
      input.type = input.type === "password" ? "text" : "password";
      btn.setAttribute("aria-label", input.type === "password" ? "Tampilkan kata sandi" : "Sembunyikan kata sandi");
      draw();
    });
  });

  const val = (id) => ($("#" + id) ? $("#" + id).value.trim() : "");
  const rules = {
    name: () => val("name").length >= 2,
    email: () => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(val("email")),
    password: () => $("#password").value.length >= 8,
    confirm: () => $("#confirm").value === $("#password").value && $("#confirm").value.length > 0,
  };
  const check = (f) => {
    const field = document.querySelector(`[data-f="${f}"]`);
    const ok = rules[f]();
    field.classList.toggle("bad", !ok);
    return ok;
  };
  // Pesan galat dari backend menggantikan sementara pesan bawaan kolom.
  function setErr(field, message) {
    const p = field.querySelector(".err");
    if (!p) return;
    if (p.dataset.orig === undefined) p.dataset.orig = p.textContent;
    p.textContent = message || p.dataset.orig;
  }
  document.querySelectorAll("[data-f] input").forEach((input) => {
    const field = input.closest("[data-f]");
    input.addEventListener("blur", () => { if (input.value) check(field.dataset.f); });
    input.addEventListener("input", () => { field.classList.remove("bad"); setErr(field, ""); });
  });

  function enter(res) {
    FB.api.signIn(res);
    const next = new URLSearchParams(location.search).get("next");
    // Hanya halaman di folder ini, supaya ?next= tidak bisa dipakai mengarahkan ke situs lain.
    location.href = next && /^[a-z-]+\.html(\?[\w=&%.-]*)?$/.test(next) ? next : "beranda.html";
  }

  function showError(err) {
    const shown = (err.errors || [])
      .map((e) => ({ el: e.field && document.querySelector(`[data-f="${e.field}"]`), message: e.message }))
      .filter((e) => e.el);
    if (err.code === "email_taken") shown.push({ el: document.querySelector('[data-f="email"]'), message: err.message });
    if (err.code === "invalid_credentials") shown.push({ el: document.querySelector('[data-f="password"]'), message: err.message });
    shown.forEach(({ el, message }) => { setErr(el, message); el.classList.add("bad"); });
    if (shown.length) shown[0].el.querySelector("input").focus();
    else FB.toast(err.message);
  }

  $("#form").addEventListener("submit", (ev) => {
    ev.preventDefault();
    const fields = [...document.querySelectorAll("[data-f]")].map((el) => el.dataset.f);
    const bad = fields.filter((f) => !check(f));
    if (bad.length) {
      document.querySelector(`[data-f="${bad[0]}"] input`).focus();
      return;
    }
    const btn = ev.target.querySelector('[type="submit"]');
    const body = { email: val("email"), password: $("#password").value };
    if (page === "daftar") body.name = val("name");
    btn.disabled = true;
    FB.api.post(page === "daftar" ? "/auth/register" : "/auth/login", body)
      .then(enter)
      .catch((err) => { btn.disabled = false; showError(err); });
  });

  $("#google").addEventListener("click", () => {
    FB.toast("Masuk dengan Google belum tersedia. Pakai email dan kata sandi dulu, ya.");
  });

  const forgot = $("#forgot");
  if (forgot) forgot.addEventListener("click", (ev) => {
    ev.preventDefault();
    FB.toast("Atur ulang kata sandi belum tersedia di versi ini.");
  });
})();

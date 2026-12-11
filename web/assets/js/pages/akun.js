/* Akun: profil, perangkat, preferensi (PATCH /api/users/me/preferences), keluar. */
FB.onReady(() => {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const user = FB.user();
  const dev = FB.data.device;
  const all = FB.data.summary.all;
  const prefs = FB.prefs();

  $("#avatar").textContent = (user.name || "?").trim().charAt(0).toUpperCase();
  $("#name").textContent = user.name;
  $("#email").textContent = user.email;

  $("#user-stats").innerHTML = [[all.sessions, "Total sesi"], [FB.dur(all.focusMin), "Total fokus"], [all.avgScore == null ? "–" : `${all.avgScore}%`, "Skor rata-rata"]]
    .map(([v, k]) => `<div class="mini"><div class="v">${v}</div><div class="k">${k}</div></div>`).join("");

  $("#device").innerHTML =
    `<div class="row"><div><b>${FB.esc(dev.name)}</b><small>Firmware ${FB.esc(dev.firmware || "–")}</small></div>` +
    `<span class="badge-sm ${dev.online ? "low" : "high"}">${dev.online ? "Terhubung" : "Terputus"}</span></div>` +
    `<div class="row"><div><b>Privasi kamera</b><small>Gambar diproses di alat dan tidak disimpan</small></div>` +
    `<span style="color:var(--low-text)" title="Aman">${FB.icon("shield")}</span></div>`;

  const methodText = prefs.method === "pomodoro"
    ? `Pomodoro · ${prefs.preset} mnt · ${prefs.cycles}× putaran`
    : "Fokus Bebas · tanpa batas waktu";
  $("#method-text").textContent = methodText;

  [["#pref-buzzer", "buzzer", "Peringatan buzzer"], ["#pref-daily", "daily", "Ringkasan harian"]].forEach(([sel, key, label]) => {
    const el = $(sel);
    el.checked = prefs[key];
    el.addEventListener("change", () => {
      const on = el.checked;
      el.disabled = true;
      FB.api.patch("/users/me/preferences", { [key]: on })
        .then(() => FB.toast(`${label} ${on ? "dinyalakan" : "dimatikan"}.`))
        .catch((err) => { el.checked = !on; FB.toast(err.message); })
        .finally(() => { el.disabled = false; });
    });
  });

  document.querySelectorAll(".logout").forEach((b) => {
    b.innerHTML = FB.icon("logout") + "Keluar";
    b.addEventListener("click", FB.logout);
  });
});

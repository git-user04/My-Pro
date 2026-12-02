import { api } from "./api.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);

async function main() {
  const user = await initLayout({ requireLogin: true });
  if (!user) return;
  $("greeting").textContent = `Hi ${user.name.split(" ")[0]}`;
  $("who").textContent = `${user.email} · ${user.city}`;

  if (!user.email_verified) {
    const box = $("verify-box");
    box.hidden = false;
    $("resend").addEventListener("click", async () => {
      try { const r = await api("/api/auth/resend-verification", { method: "POST" }); showMessage($("msg"), "ok", r.message); }
      catch (err) { showMessage($("msg"), "error", err.message); }
    });
  } else {
    $("verified-note").hidden = false;
  }
}
main();

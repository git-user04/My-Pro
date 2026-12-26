import { api, resetCsrf } from "./api.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);
const msg = (k, t) => showMessage($("msg"), k, t);

(async () => {
  const user = await initLayout({ requireLogin: true });
  if (!user) return;
  const f = $("profile-form").elements;
  f.name.value = user.name; f.city.value = user.city; f.contact_phone.value = user.contact_phone || ""; f.notify_email.checked = user.notify_email;
  $("profile-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await api("/api/me", { method: "PUT", body: { name: f.name.value, city: f.city.value, contact_phone: f.contact_phone.value, notify_email: f.notify_email.checked } }); msg("ok", "Saved."); }
    catch (err) { msg("error", err.message); }
  });
  $("password-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const p = e.target.elements;
    try { await api("/api/me/password", { method: "POST", body: { current_password: p.current_password.value, new_password: p.new_password.value } }); e.target.reset(); msg("ok", "Password changed."); }
    catch (err) { msg("error", err.message); }
  });
  $("delete-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!confirm("Delete your account? Your listings will be withdrawn. This cannot be undone.")) return;
    try { await api("/api/me", { method: "DELETE", body: { password: e.target.elements.password.value } }); resetCsrf(); location.href = "/"; }
    catch (err) { msg("error", err.message); }
  });
})();

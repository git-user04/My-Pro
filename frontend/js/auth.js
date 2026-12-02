import { api } from "./api.js";
import { initLayout, showMessage } from "./layout.js";

const page = document.body.dataset.page;
const $ = (id) => document.getElementById(id);
const msg = $("msg");

function wire(formId, handler) {
  const form = $(formId);
  if (!form) return;
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const btn = form.querySelector("button[type=submit]");
    btn.disabled = true; msg.hidden = true;
    try { await handler(Object.fromEntries(new FormData(form))); }
    catch (err) { showMessage(msg, "error", err.message); }
    finally { btn.disabled = false; }
  });
}

async function main() {
  if (["login", "register", "forgot"].includes(page)) await initLayout({ redirectIfLoggedIn: true });
  else await initLayout();

  wire("register-form", async (d) => {
    await api("/api/auth/register", { method: "POST", body: {
      name: d.name, email: d.email, password: d.password, city: d.city, accept_terms: d.accept_terms === "on" } });
    location.href = "/dashboard.html?welcome=1";
  });

  wire("login-form", async (d) => {
    await api("/api/auth/login", { method: "POST", body: { email: d.email, password: d.password } });
    location.href = "/dashboard.html";
  });

  wire("forgot-form", async (d) => {
    const r = await api("/api/auth/forgot", { method: "POST", body: { email: d.email } });
    showMessage(msg, "ok", r.message);
  });

  wire("reset-form", async (d) => {
    const token = new URLSearchParams(location.search).get("token");
    const r = await api("/api/auth/reset", { method: "POST", body: { token, password: d.password } });
    showMessage(msg, "ok", r.message + " Redirecting to log in...");
    setTimeout(() => (location.href = "/login.html"), 1500);
  });

  if (page === "verify") {
    const token = new URLSearchParams(location.search).get("token");
    try {
      if (!token) throw new Error("This link is missing its token. Open the link from your email again.");
      const r = await api(`/api/auth/verify/${encodeURIComponent(token)}`);
      showMessage(msg, "ok", r.message);
    } catch (err) { showMessage(msg, "error", err.message); }
  }
}
main();

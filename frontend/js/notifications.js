import { api } from "./api.js";
import { el, when } from "./dom.js";
import { initLayout } from "./layout.js";

const $ = (id) => document.getElementById(id);

async function load() {
  const { notifications, unread_count } = await api("/api/me/notifications?limit=50");
  $("list").replaceChildren(...notifications.map((n) => el("li", { class: `list-item ${n.read ? "" : "unread"}` },
    el("div", {}, el("a", { class: n.read ? "" : "item-title", href: n.url || "#", onclick: async (e) => {
        e.preventDefault();
        try { await api("/api/me/notifications/read", { method: "POST", body: { ids: [n.id] } }); } catch { /* still follow the link */ }
        location.href = n.url || "/notifications.html"; } }, n.text),
      el("div", { class: "muted small-text" }, when(n.created_at))),
    n.read ? null : el("span", { class: "badge required" }, "New"))));
  $("empty").hidden = notifications.length > 0;
  $("mark-all").hidden = unread_count === 0;
}

(async () => {
  if (!(await initLayout({ requireLogin: true }))) return;
  $("mark-all").addEventListener("click", async () => { await api("/api/me/notifications/read", { method: "POST", body: { all: true } }); location.reload(); });
  await load();
})();

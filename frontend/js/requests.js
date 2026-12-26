import { api } from "./api.js";
import { el, money, statusBadge, when } from "./dom.js";
import { initLayout } from "./layout.js";

const $ = (id) => document.getElementById(id);

function item(r, who) {
  return el("li", { class: "list-item" },
    el("div", { class: "row" },
      r.photo ? el("img", { class: "mini", src: `/uploads/${r.photo}`, alt: "" }) : null,
      el("div", {},
        el("a", { class: "item-title", href: `/request.html?id=${r.id}` }, r.listing.title),
        el("div", { class: "muted" }, `${who} ${r.other_first_name} · ${money(r.listing.price, r.listing.currency)}` +
          (r.offered_price != null ? ` · offered ${money(r.offered_price, r.listing.currency)}` : "") + ` · ${when(r.created_at)}`))),
    el("div", { class: "badges" }, statusBadge(r.status)));
}

(async () => {
  if (!(await initLayout({ requireLogin: true }))) return;
  const { sent, received } = await api("/api/me/requests");
  $("received").replaceChildren(...received.map((r) => item(r, "From")));
  $("received-empty").hidden = received.length > 0;
  $("sent").replaceChildren(...sent.map((r) => item(r, "To")));
  $("sent-empty").hidden = sent.length > 0;
  const open = received.filter((r) => r.status === "pending").length;
  if (open) { $("received-count").textContent = `${open} waiting for your answer`; $("received-count").hidden = false; }
})();

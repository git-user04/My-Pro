import { api } from "./api.js";
import { CONDITION_LABELS, el, money } from "./dom.js";
import { initLayout, showMessage } from "./layout.js";

const $ = (id) => document.getElementById(id);

async function act(path, method, okText, confirmText) {
  if (confirmText && !confirm(confirmText)) return;
  try { await api(path, { method }); showMessage($("msg"), "ok", okText); await load(); }
  catch (err) { showMessage($("msg"), "error", err.message); }
}

function item(l) {
  const live = ["active", "reserved"].includes(l.status);
  const buttons = [el("a", { class: "btn secondary small", href: `/listing.html?id=${l.id}` }, "View")];
  if (l.status === "active") {
    buttons.push(el("a", { class: "btn secondary small", href: `/edit-listing.html?id=${l.id}` }, "Edit"),
      el("button", { class: "btn secondary small", type: "button", onclick: () => act(`/api/listings/${l.id}/renew`, "POST", "Listing renewed for another 90 days.") }, l.expired ? "Renew" : "Extend"));
  }
  if (live) {
    buttons.push(el("button", { class: "btn small", type: "button", onclick: () => act(`/api/listings/${l.id}/sold`, "POST", "Marked as sold.", "Mark this book as sold?") }, "Mark sold"),
      el("button", { class: "btn secondary small", type: "button", onclick: () => act(`/api/listings/${l.id}`, "DELETE", "Listing withdrawn.", "Withdraw this listing? Buyers will no longer see it.") }, "Withdraw"));
  }
  return el("li", { class: "list-item" },
    el("div", { class: "row" },
      l.photo ? el("img", { class: "mini", src: `/uploads/${l.photo}`, alt: "" }) : null,
      el("div", {},
        el("a", { class: "item-title", href: `/listing.html?id=${l.id}` }, l.book.title),
        el("div", { class: "muted" }, `${money(l.price, l.currency)} · ${CONDITION_LABELS[l.condition]}`))),
    el("div", { class: "badges" },
      el("span", { class: `badge ${l.status === "active" ? "verified" : l.status === "reserved" ? "pending" : ""}` }, l.status),
      l.expired ? el("span", { class: "badge pending" }, "Expired, renew to show it again") : null,
      l.pending_requests ? el("a", { class: "badge required", href: "/requests.html" }, `${l.pending_requests} request${l.pending_requests === 1 ? "" : "s"}`) : null),
    el("div", { class: "row" }, buttons));
}

async function load() {
  const { listings } = await api("/api/me/listings");
  $("list").replaceChildren(...listings.map(item));
  $("empty").hidden = listings.length > 0;
}
(async () => { if (await initLayout({ requireLogin: true })) await load(); })();
